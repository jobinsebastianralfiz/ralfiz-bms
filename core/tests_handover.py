from datetime import timedelta

from django.contrib.auth.models import User
from django.db import connection
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from core.handover_models import MAX_FAILED_ATTEMPTS, UNLOCK_SECONDS, HandoverLink
from core.handover_steps import parse_steps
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

    def test_steps_become_sections_and_command_boxes(self):
        parts = parse_steps('A. RUN IT\n1. Get the code:\n   git clone x\n   cd x\n   Then wait.\n\n'
                            '2. Open it\n\nLOCKED OUT?\nAsk us.\n- one\n- two')
        self.assertEqual([p['title'] for p in parts], ['A. Run it', 'Locked out?'])
        first, second = parts[0]['blocks']
        self.assertEqual((first['number'], first['title'], second['number']), ('1', 'Get the code:', '2'))
        self.assertEqual([(b['kind'], b['lines']) for b in first['blocks']],
                         [('code', ['git clone x', 'cd x']), ('text', ['Then wait.'])])
        self.assertEqual([(b['kind'], b['lines']) for b in parts[1]['blocks']],
                         [('text', ['Ask us.']), ('bullets', ['one', 'two'])])
        self.assertEqual(parse_steps(''), [])
        self.assertEqual([p['title'] for p in parse_steps('B. PUT IT LIVE ON CLOUDFLARE\nGITHUB AND DNS')],
                         ['B. Put it live on Cloudflare', 'GitHub and DNS'])
        HandoverLink.objects.filter(pk=self.link.pk).update(instructions='1. Go\n   echo "<b>&"')
        self.link.refresh_from_db()
        self.unlock()
        self.assertContains(self.client.get(self.url), '<pre id="cmd1">echo &quot;&lt;b&gt;&amp;&quot;</pre>')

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


class JointHandoverTests(TestCase):
    """Handover links on business-partner projects."""

    def setUp(self):
        from bizpartners.models import BusinessPartner, JointCredential, JointProject
        self.staff = User.objects.create_user('owner', password='pw', is_staff=True, is_superuser=True)
        self.puser = User.objects.create_user('partner', password='pw')
        bms = Project.objects.create(client=Client.objects.create(name='Inner Client'), name='Inner')
        self.vault = Credential.objects.create(project=bms, credential_type='hosting', name='BMS host', password='bms-pw')
        self.partner = BusinessPartner.objects.create(user=self.puser, name='Sam', email='sam@example.com',
                                                      phone='0501234567')
        self.joint = JointProject.objects.create(partner=self.partner, title='Pad Site', linked_project=bms,
                                                 repo_url='https://github.com/example/pad')
        make = JointCredential.objects.create
        self.shared = make(project=self.joint, name='Panel', url='panel.example.com', password='joint-pw', notes='port 2222')
        self.hidden = make(project=self.joint, name='Internal', password='hid-pw', notes='private remark',
                           shared_with_partner=False)
        other = JointProject.objects.create(partner=self.partner, title='Other')
        self.foreign = make(project=other, name='Foreign', password='x')
        self.new_url = reverse('bizpartners:handover_new', args=[self.joint.pk])
        self.data = {'title': 'Pad handover', 'expires_on': timezone.localdate() + timedelta(days=3)}

    def test_create_send_and_open(self):
        self.client.force_login(self.staff)
        r = self.client.get(self.new_url)
        for text in ('Panel', 'Internal', 'BMS host', 'https://github.com/example/pad'):
            self.assertContains(r, text)
        self.assertNotContains(r, 'Foreign')
        self.assertEqual(self.client.post(self.new_url, {**self.data, 'joint_credentials': [self.foreign.pk]}).status_code, 400)
        r = self.client.post(self.new_url, {**self.data, 'credentials': [self.vault.pk],
                                            'joint_credentials': [self.shared.pk, self.hidden.pk]}, follow=True)
        link = HandoverLink.objects.get()
        self.assertEqual((link.joint_project, link.project), (self.joint, None))
        self.assertContains(r, link.passcode)
        self.assertContains(r, 'mailto:sam@example.com')
        self.assertTrue(link.passcode_whatsapp_url().startswith('https://wa.me/?text='))
        self.assertContains(self.client.get(reverse('handover_edit', args=[link.pk])), 'checked', count=3)
        self.assertContains(self.client.get(reverse('bizpartners:project', args=[self.joint.pk])),
                            reverse('handover_detail', args=[link.pk]))
        self.client.force_login(self.puser)
        self.client.post(link.public_path(), {'passcode': link.passcode})
        r = self.client.get(link.public_path())
        for text in ('install and run Pad Site', 'joint-pw', 'hid-pw', 'bms-pw', 'port 2222', 'panel.example.com'):
            self.assertContains(r, text)
        self.assertNotContains(r, 'private remark')
        self.assertNotContains(r, 'href="panel.example.com"')
        self.client.post(link.public_path() + 'confirm/')
        link.refresh_from_db()
        self.assertEqual((link.status, link.view_count), ('confirmed', 1))

    def test_partner_login_cannot_make_or_see_the_staff_side(self):
        self.client.force_login(self.puser)
        self.assertEqual(self.client.get(self.new_url).status_code, 302)
        r = self.client.get(reverse('bizpartners_portal:project', args=[self.joint.pk]))
        self.assertContains(r, 'Panel')
        self.assertNotContains(r, 'handover link')

    def test_whatsapp_number_with_country_code_is_used(self):
        self.partner.whatsapp = '+966 50 123 4567'
        link = HandoverLink(joint_project=self.joint)
        self.joint.partner = self.partner
        self.assertTrue(link.passcode_whatsapp_url().startswith('https://wa.me/966501234567?'))
