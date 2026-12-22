from django.contrib.auth.models import User
from django.db import connection
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from employees.enrolment_models import EnrolmentSettings
from employees.models import AgreementRequest, AgreementTemplate, Employee

COMMON = 'Welcome-Ralfiz-26'
OWN = 'my-Own-pass-91'


class FirstPasswordTests(TestCase):
    def setUp(self):
        self.hr = User.objects.create_superuser('boss', 'b@x.in', 'pw-123456')
        self.user = User.objects.create_user('asha', password='old-pass-77', first_name='Asha', last_name='Nair')
        self.emp = Employee.objects.create(user=self.user, employee_id='EMP902', employment_type='intern', role='intern',
                                           phone='9876543210', joining_date=timezone.localdate())
        t = AgreementTemplate.objects.create(name='T')
        self.agreement = AgreementRequest.objects.create(
            employee=self.emp, template=t, snapshot_json=t.build_snapshot(), status='accepted',
            decision='continue', full_name='Asha Nair', responded_at=timezone.now())
        self.page = reverse('agreement_detail', args=[self.agreement.pk])
        self.settings_url = reverse('enrolment_settings')

    def save_common(self, value=COMMON):
        self.client.force_login(self.hr)
        return self.client.post(self.settings_url, {'action': 'common_password', 'common_password': value})

    def give(self):
        self.save_common()
        self.client.post(reverse('agreement_new_password', args=[self.agreement.pk]))
        self.client.logout()

    def sign_in(self, password=COMMON):
        return self.client.post('/staff/login/', {'username': 'asha', 'password': password})

    def test_setting_is_checked_encrypted_and_leaves_other_options_alone(self):
        before = EnrolmentSettings.get().tracks
        for bad in ('short', 'has space 12', 'under_score_12'):
            self.save_common(bad)
            self.assertEqual(EnrolmentSettings.get().common_password, '')
        self.save_common()
        self.assertEqual(EnrolmentSettings.get().common_password, COMMON)
        self.assertEqual(EnrolmentSettings.get().tracks, before)
        with connection.cursor() as c:
            c.execute('SELECT common_password FROM employees_enrolmentsettings')
            self.assertTrue(c.fetchone()[0].startswith('enc1:'))
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password('old-pass-77'))  # nobody is reset by saving it

    def test_message_has_it_until_they_choose_their_own(self):
        self.save_common()
        self.assertNotContains(self.client.get(self.page), COMMON)
        self.give()
        self.client.force_login(self.hr)
        for _ in range(2):
            r = self.client.get(self.page)
            self.assertContains(r, f'*Password:* {COMMON}')
            self.assertContains(r, 'choose your own password the first time')
        self.client.logout()
        self.sign_in()
        self.client.post('/staff/first-password/', {'new_password': OWN, 'confirm_password': OWN})
        self.client.force_login(self.hr)
        self.assertNotContains(self.client.get(self.page), COMMON)

    def test_nothing_opens_before_choosing(self):
        self.give()
        self.sign_in()
        for url in ('/staff/', '/staff/profile/', '/crm/', '/notes/', '/academy/'):
            self.assertRedirects(self.client.get(url), '/staff/first-password/', fetch_redirect_response=False)
        self.assertEqual(self.client.get('/api/employees/profile/').status_code, 403)
        self.client.post('/logout/')
        self.client.post('/login/', {'username': 'asha', 'password': COMMON})
        self.assertRedirects(self.client.get('/staff/'), '/staff/first-password/', fetch_redirect_response=False)

    def test_choosing_opens_the_portal(self):
        self.give()
        self.sign_in()
        url = '/staff/first-password/'
        self.assertContains(self.client.get(url), 'Choose your password')
        for new, again in ((COMMON, COMMON), (OWN, 'different'), ('short', 'short'), ('12345678', '12345678')):
            self.assertEqual(self.client.post(url, {'new_password': new, 'confirm_password': again}).status_code, 400)
        self.assertRedirects(self.client.post(url, {'new_password': OWN, 'confirm_password': OWN}), '/staff/')
        self.client.logout()
        self.assertEqual(self.sign_in().status_code, 200)
        self.assertRedirects(self.sign_in(OWN), '/staff/')
        self.assertRedirects(self.client.get(url), '/staff/')

    def test_mobile_app_waits_for_it(self):
        self.give()
        login = '/api/employees/auth/login/'
        r = self.client.post(login, {'username': 'asha', 'password': COMMON})
        self.assertEqual(r.status_code, 400)
        self.assertNotIn('access', r.json())
        self.sign_in()
        self.client.post('/staff/first-password/', {'new_password': OWN, 'confirm_password': OWN})
        self.client.logout()
        self.assertEqual(self.client.post(login, {'username': 'asha', 'password': OWN}).status_code, 200)

    def test_without_a_common_password_nothing_is_forced(self):
        self.client.force_login(self.hr)
        self.client.post(reverse('agreement_new_password', args=[self.agreement.pk]))
        password = self.client.session[f'welcome_login_{self.agreement.pk}']
        self.client.logout()
        self.assertRedirects(self.sign_in(password), '/staff/')
