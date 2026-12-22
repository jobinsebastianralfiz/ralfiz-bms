from datetime import timedelta

from django.contrib.auth.models import User
from django.db import connection
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from core.handover_models import MAX_FAILED_ATTEMPTS, UNLOCK_SECONDS, HandoverLink
from core.models import Client, Credential, Project

ENV = 'SECRET_KEY=env-secret-123\nDEBUG=False\n'


class HandoverTests(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user('owner', password='pw', is_staff=True, is_superuser=True)
        self.customer = Client.objects.create(name='Anil Kumar', email='anil@example.com', phone='9876543210')
        self.project = Project.objects.create(client=self.customer, name='Billing App')
        self.cred = Credential.objects.create(project=self.project, credential_type='server', name='VPS',
                                              username='root', password='vault-pw-456', notes='internal note 789')
        self.link = HandoverLink.objects.create(project=self.project, title='Billing App handover',
                                                instructions='Run <script>alert(1)</script>', env_text=ENV)
        self.link.credentials.add(self.cred)
        self.url = self.link.public_path()

    def unlock(self, code=None):
        return self.client.post(self.url, {'passcode': code or self.link.passcode})

    def form(self, **kw):
        return {'title': 'T', 'env_text': 'A=1', 'expires_on': timezone.localdate() + timedelta(days=3), **kw}

    def assertNoSecrets(self, response):
        for text in ('env-secret-123', 'vault-pw-456', self.link.passcode):
            self.assertNotContains(response, text, status_code=response.status_code)

    def test_secrets_are_encrypted_in_the_database(self):
        with connection.cursor() as c:
            c.execute('SELECT passcode, env_text, instructions FROM core_handoverlink')
            for value in c.fetchone():
                self.assertTrue(value.startswith('enc1:'))

    def test_link_alone_shows_nothing_and_counts_nothing(self):
        r = self.client.get(self.url)
        self.assertNoSecrets(r)
        self.assertNotContains(r, 'Billing App')
        self.link.refresh_from_db()
        self.assertEqual(self.link.view_count, 0)
        self.assertRedirects(self.client.get(self.url + 'env/'), self.url)

    def test_passcode_opens_once_and_refresh_is_free(self):
        self.assertRedirects(self.unlock(self.link.passcode.lower().replace('-', ' ')), self.url)
        for _ in range(2):
            r = self.client.get(self.url)
            self.assertContains(r, 'env-secret-123')
            self.assertContains(r, 'vault-pw-456')
        self.assertNotContains(r, 'internal note 789')
        self.assertNotContains(r, '<script>alert(1)')
        self.assertIn('no-store', r['Cache-Control'])
        self.assertEqual(r['Referrer-Policy'], 'same-origin')
        self.link.refresh_from_db()
        self.assertEqual(self.link.view_count, 1)
        env = self.client.get(self.url + 'env/')
        self.assertEqual(env.content.decode(), ENV)
        self.assertIn('billing-app.env', env['Content-Disposition'])

    def test_locks_after_wrong_passcodes_until_a_new_one(self):
        for _ in range(MAX_FAILED_ATTEMPTS):
            r = self.unlock('WRONG')
        self.assertContains(r, 'locked')
        self.unlock()
        self.assertNoSecrets(self.client.get(self.url))
        old = self.link.passcode
        self.client.force_login(self.staff)
        self.client.post(reverse('handover_passcode', args=[self.link.pk]))
        self.client.logout()
        self.link.refresh_from_db()
        self.assertEqual(self.unlock(old).status_code, 403)
        self.unlock()
        self.assertContains(self.client.get(self.url), 'env-secret-123')

    def test_open_page_shuts_on_cancel_new_passcode_expiry_and_timeout(self):
        def relock():
            self.link.refresh_from_db()
            self.unlock()
            self.assertContains(self.client.get(self.url), 'env-secret-123')
        relock()
        session = self.client.session
        session[f'handover:{self.link.pk}'] = {**session[f'handover:{self.link.pk}'],
                                               'at': timezone.now().timestamp() - UNLOCK_SECONDS - 1}
        session.save()
        self.assertNoSecrets(self.client.get(self.url))
        relock()
        HandoverLink.objects.filter(pk=self.link.pk).update(passcode='AAAA-BBBB')
        self.assertNoSecrets(self.client.get(self.url))
        for change in ({'status': 'cancelled'}, {'expires_at': timezone.now() - timedelta(minutes=1)}):
            relock()
            HandoverLink.objects.filter(pk=self.link.pk).update(**change)
            self.assertNoSecrets(self.client.get(self.url))
            self.unlock()
            self.assertNoSecrets(self.client.get(self.url))
            self.assertRedirects(self.client.get(self.url + 'env/'), self.url)
            HandoverLink.objects.filter(pk=self.link.pk).update(
                status='active', expires_at=timezone.now() + timedelta(days=1))

    def test_opening_limit(self):
        HandoverLink.objects.filter(pk=self.link.pk).update(max_views=1)
        self.unlock()
        self.assertContains(self.client.get(self.url), 'env-secret-123')
        self.client.cookies.clear()
        self.assertContains(self.unlock(), 'maximum number of times')

    def test_client_confirm_closes_it(self):
        self.client.post(self.url + 'confirm/')
        self.link.refresh_from_db()
        self.assertEqual(self.link.status, 'active')
        self.unlock()
        self.assertContains(self.client.post(self.url + 'confirm/', follow=True), 'Handover complete')
        self.unlock()
        self.assertNoSecrets(self.client.get(self.url))

    def test_staff_preview_is_not_counted_and_cannot_confirm(self):
        self.client.force_login(self.staff)
        self.unlock()
        self.assertContains(self.client.get(self.url), 'viewing this as Ralfiz staff')
        self.client.post(self.url + 'confirm/')
        self.link.refresh_from_db()
        self.assertEqual((self.link.view_count, self.link.status), (0, 'active'))

    def test_staff_create_and_edit(self):
        url = reverse('handover_new', args=[self.project.pk])
        self.assertEqual(self.client.get(url).status_code, 302)
        self.client.force_login(self.staff)
        self.assertContains(self.client.get(url), 'VPS')
        r = self.client.post(url, self.form(credentials=[self.cred.pk]), follow=True)
        link = HandoverLink.objects.first()
        self.assertContains(r, link.passcode)
        self.assertEqual(link.created_by, self.staff)
        r = self.client.post(reverse('handover_edit', args=[link.pk]), self.form(env_text='B=2'))
        self.assertEqual(r.status_code, 302)
        code = link.passcode
        link.refresh_from_db()
        self.assertEqual((link.env_text, link.passcode, link.credentials.count()), ('B=2', code, 0))
        self.assertContains(self.client.get(reverse('project_detail', args=[self.project.pk])), 'Create handover link')

    def test_form_refuses_other_clients_credentials_empty_and_past_dates(self):
        other = Project.objects.create(client=self.customer, name='Other')
        foreign = Credential.objects.create(project=other, credential_type='api', name='X', password='x')
        self.client.force_login(self.staff)
        url = reverse('handover_new', args=[self.project.pk])
        for bad in ({'credentials': [foreign.pk]}, {'env_text': ''}, {'max_views': 0},
                    {'expires_on': timezone.localdate() - timedelta(days=1)}):
            self.assertEqual(self.client.post(url, self.form(**bad)).status_code, 400, bad)
        self.assertEqual(HandoverLink.objects.count(), 1)

    def test_client_portal_login_can_open_the_link_but_not_staff_pages(self):
        user = User.objects.create_user('anil', password='pw')
        self.customer.user = user
        self.customer.save()
        self.client.force_login(user)
        self.assertContains(self.client.get(self.url), 'Enter your passcode')
        self.assertRedirects(self.client.get(reverse('handover_detail', args=[self.link.pk])),
                             reverse('client_portal:portal_dashboard'), fetch_redirect_response=False)
