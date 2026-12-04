"""Resignations: HR link or staff portal -> person signs with a reason ->
HR approves -> person downloads the resignation and the relieving letter."""
from datetime import date, timedelta

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from employees.models import Employee, ResignationRequest


class ResignationTests(TestCase):
    def setUp(self):
        self.hr = User.objects.create_superuser('boss', 'boss@example.com', 'pw-123456')
        self.user = User.objects.create_user('asha', password='pw-123456', first_name='Asha', last_name='Nair')
        self.emp = Employee.objects.create(user=self.user, employee_id='EMP901', employment_type='intern',
                                           role='intern', designation='Flutter Intern', phone='9876543210',
                                           joining_date=date(2026, 8, 1), status='active')

    def send(self):
        self.client.force_login(self.hr)
        self.client.post(reverse('resignation_send'), {'employee': self.emp.pk})
        self.client.logout()
        return ResignationRequest.objects.get()

    def sign(self, res, **overrides):
        data = {'reason_category': 'higher_studies', 'reason': 'My final exams start next month.',
                'last_working_day': '2026-11-30', 'signed_name': 'Asha Nair', 'agree': 'on'}
        data.update(overrides)
        return self.client.post(reverse('resignation_form', args=[res.token]), data)

    def test_hr_link_sign_approve_download(self):
        res = self.send()
        self.assertTrue(res.reference.startswith('RT/RES/'))
        page = self.client.get(reverse('resignation_form', args=[res.token]))
        self.assertContains(page, 'Flutter Intern')

        response = self.sign(res)
        self.assertRedirects(response, reverse('resignation_done', args=[res.token]))
        res.refresh_from_db()
        self.assertEqual(res.status, ResignationRequest.STATUS_SUBMITTED)
        self.assertEqual(res.reason_category, 'higher_studies')
        self.assertEqual(len(res.body_hash), 64)

        # Letters stay locked until HR approves.
        self.assertRedirects(self.client.get(reverse('relieving_letter', args=[res.token])),
                             reverse('resignation_done', args=[res.token]))

        self.client.force_login(self.hr)
        self.client.post(reverse('resignation_approve', args=[res.pk]),
                         {'relieving_date': '2026-12-05', 'relieving_note': 'Worked on client apps.'})
        res.refresh_from_db()
        self.assertEqual(res.status, ResignationRequest.STATUS_APPROVED)
        self.assertEqual(res.final_date, date(2026, 12, 5))
        self.emp.refresh_from_db()
        self.assertEqual(self.emp.status, 'active')  # not deactivated unless asked
        self.assertContains(self.client.get(reverse('resignation_detail', args=[res.pk])), 'Send both letters')

        self.client.logout()
        relieving = self.client.get(reverse('relieving_letter', args=[res.token]))
        self.assertContains(relieving, 'RELIEVING LETTER')
        self.assertContains(relieving, '05 Dec 2026')
        self.assertContains(relieving, 'Worked on client apps.')
        self.assertNotContains(relieving, 'Signed from IP')
        self.assertNotContains(relieving, 'SHA-256')
        self.assertNotContains(relieving, 'Signed electronically')
        letter = self.client.get(reverse('resignation_letter', args=[res.token]))
        self.assertContains(letter, 'Signed electronically')
        self.assertNotContains(letter, 'SHA-256')
        self.assertContains(letter, 'My final exams start next month.')
        self.assertContains(letter, 'Accepted by')
        self.assertContains(self.client.get(reverse('resignation_done', args=[res.token])),
                            'Download relieving letter')

    def test_form_validation(self):
        res = self.send()
        response = self.sign(res, reason_category='', reason='short', signed_name='', agree='',
                             last_working_day='2020-01-01')
        self.assertEqual(response.status_code, 400)
        for msg in ('Choose the main reason', 'a little more', 'before your joining date',
                    'Type your full name'):
            self.assertContains(response, msg, status_code=400)

    def test_approve_can_deactivate_login(self):
        res = self.send()
        self.sign(res)
        self.client.force_login(self.hr)
        self.client.post(reverse('resignation_approve', args=[res.pk]),
                         {'relieving_date': '2026-11-30', 'deactivate': 'on'})
        self.emp.refresh_from_db()
        self.user.refresh_from_db()
        self.assertEqual(self.emp.status, 'inactive')
        self.assertFalse(self.user.is_active)

    def test_reject_shows_reason(self):
        res = self.send()
        self.sign(res)
        self.client.force_login(self.hr)
        self.client.post(reverse('resignation_reject', args=[res.pk]), {'reason': 'Talk to your mentor'})
        self.client.logout()
        done = self.client.get(reverse('resignation_done', args=[res.token]))
        self.assertContains(done, 'Talk to your mentor')
        self.assertNotContains(done, 'Download relieving letter')

    def test_intern_starts_from_staff_portal(self):
        self.client.force_login(self.user)
        page = self.client.get(reverse('staff:resignation'))
        self.assertContains(page, 'Start my resignation')
        response = self.client.post(reverse('staff:resignation'))
        res = ResignationRequest.objects.get()
        self.assertEqual(res.source, 'self')
        self.assertRedirects(response, res.public_path())
        # Posting again reuses the same open request.
        self.client.post(reverse('staff:resignation'))
        self.assertEqual(ResignationRequest.objects.count(), 1)

    def test_hr_send_reuses_open_request(self):
        self.send()
        self.send()
        self.assertEqual(ResignationRequest.objects.count(), 1)

    def test_expired_link_closed(self):
        res = self.send()
        ResignationRequest.objects.filter(pk=res.pk).update(expires_at=timezone.now() - timedelta(days=1))
        self.assertContains(self.client.get(reverse('resignation_form', args=[res.token])), 'expired')

    def test_interns_cannot_reach_hr_pages(self):
        self.client.force_login(self.user)
        self.assertIn(self.client.get(reverse('resignation_list')).status_code, (302, 403))


class ThankYouCardTests(TestCase):
    def setUp(self):
        self.hr = User.objects.create_superuser('boss', 'boss@example.com', 'pw-123456')
        user = User.objects.create_user('asha', first_name='Asha', last_name='Nair')
        self.emp = Employee.objects.create(user=user, employee_id='EMP903', employment_type='intern',
                                           role='intern', designation='Flutter Intern', phone='9876543210',
                                           joining_date=date(2026, 8, 1), status='active')
        self.res = ResignationRequest.objects.create(
            employee=self.emp, status=ResignationRequest.STATUS_SUBMITTED, signed_name='Asha Nair',
            reason_category='higher_studies', reason='Exams next month.', last_working_day=date(2026, 11, 30),
            submitted_at=timezone.now())

    def approve(self):
        self.res.approve(self.hr, relieving_date=date(2026, 11, 30))

    def test_card_locked_until_approved(self):
        self.assertRedirects(self.client.get(reverse('resignation_thanks', args=[self.res.token])),
                             reverse('resignation_done', args=[self.res.token]))

    def test_card_shows_name_tenure_note_and_office_invite(self):
        self.approve()
        page = self.client.get(reverse('resignation_thanks', args=[self.res.token]))
        self.assertContains(page, 'Thank you,')
        self.assertContains(page, 'Asha Nair')
        self.assertContains(page, '3 months with us')
        self.assertContains(page, 'Our doors are always open')
        self.assertContains(page, self.res.default_thanks_note)

    def test_tenure_label(self):
        self.res.relieving_date = date(2027, 10, 15)
        self.assertEqual(self.res.tenure_label, '1 year 2 months')
        self.res.relieving_date = date(2026, 8, 20)
        self.assertEqual(self.res.tenure_label, '2 weeks')

    def test_hr_saves_note_and_sends_on_whatsapp(self):
        self.approve()
        self.client.force_login(self.hr)
        detail = self.client.get(reverse('resignation_detail', args=[self.res.pk]))
        self.assertContains(detail, 'Send thank-you card')
        response = self.client.post(reverse('resignation_send_thanks', args=[self.res.pk]),
                                    {'thanks_note': 'You were brilliant, Asha.', 'action': 'send'})
        self.assertTrue(response['Location'].startswith('https://wa.me/919876543210?text='))
        self.assertIn('thanks', response['Location'])
        self.res.refresh_from_db()
        self.assertEqual(self.res.thanks_note, 'You were brilliant, Asha.')
        self.assertIsNotNone(self.res.thanks_sent_at)
        self.client.logout()
        self.assertContains(self.client.get(reverse('resignation_thanks', args=[self.res.token])),
                            'You were brilliant, Asha.')
        self.assertContains(self.client.get(reverse('resignation_done', args=[self.res.token])),
                            'Open your thank-you card')

    def test_save_only_does_not_mark_sent(self):
        self.approve()
        self.client.force_login(self.hr)
        self.client.post(reverse('resignation_send_thanks', args=[self.res.pk]),
                         {'thanks_note': 'Draft', 'action': 'save'})
        self.res.refresh_from_db()
        self.assertEqual(self.res.thanks_note, 'Draft')
        self.assertIsNone(self.res.thanks_sent_at)

    def test_cannot_send_before_approval(self):
        self.client.force_login(self.hr)
        self.client.post(reverse('resignation_send_thanks', args=[self.res.pk]), {'action': 'send'})
        self.res.refresh_from_db()
        self.assertIsNone(self.res.thanks_sent_at)


class ResignationCertificateTests(TestCase):
    def setUp(self):
        from employees.models import CertificateTemplate
        self.hr = User.objects.create_superuser('boss', 'boss@example.com', 'pw-123456')
        user = User.objects.create_user('asha', first_name='Asha', last_name='Nair')
        self.emp = Employee.objects.create(user=user, employee_id='EMP904', employment_type='intern',
                                           role='intern', designation='Flutter Intern', phone='9876543210',
                                           joining_date=date(2026, 8, 1), status='active', work_mode='remote')
        self.template = CertificateTemplate.objects.create(
            name='Internship - Student', certificate_type='inter', title='INTERNSHIP CERTIFICATE',
            body_text='This is to certify that {salutation} {student_name} worked as {position} '
                      'from {start_date} to {end_date}. {pronoun_cap} was diligent.')
        self.res = ResignationRequest.objects.create(
            employee=self.emp, status=ResignationRequest.STATUS_SUBMITTED, signed_name='Asha Nair',
            reason_category='internship_complete', reason='My internship period is over.',
            last_working_day=date(2026, 11, 30), submitted_at=timezone.now())
        self.client.force_login(self.hr)

    def approve(self, **extra):
        data = {'relieving_date': '2026-11-30'}
        data.update(extra)
        return self.client.post(reverse('resignation_approve', args=[self.res.pk]), data)

    def test_approve_issues_filled_certificate(self):
        self.assertContains(self.client.get(reverse('resignation_detail', args=[self.res.pk])),
                            'Also issue the internship certificate')
        self.approve(issue_certificate='on', cert_template=str(self.template.pk), salutation='Ms.')
        self.res.refresh_from_db()
        cert = self.res.certificate
        self.assertEqual(cert.status, 'published')
        self.assertEqual(cert.student_name, 'Asha Nair')
        self.assertEqual(cert.position, 'Flutter Intern')
        self.assertEqual((cert.start_date, cert.end_date), (date(2026, 8, 1), date(2026, 11, 30)))
        self.assertEqual(cert.duration_days, 122)
        self.assertEqual(cert.mode, 'online')
        self.assertEqual(cert.gender, 'female')
        self.assertTrue(cert.certificate_number.startswith('RT/PR/'))
        self.assertIn('She was diligent', cert.render_body_html())
        self.assertIn('certificate.pdf', self.res.approved_whatsapp_url())
        self.client.logout()
        self.assertContains(self.client.get(reverse('resignation_done', args=[self.res.token])),
                            'Download internship certificate')

    def test_approve_without_ticking_issues_nothing(self):
        self.approve(cert_template=str(self.template.pk), salutation='Ms.')
        self.res.refresh_from_db()
        self.assertIsNone(self.res.certificate)
        self.assertNotIn('certificate.pdf', self.res.approved_whatsapp_url())
        self.assertRedirects(self.client.get(reverse('resignation_certificate_pdf', args=[self.res.token])),
                             reverse('resignation_done', args=[self.res.token]))

    def test_issue_later_needs_salutation_and_only_once(self):
        self.approve()
        url = reverse('resignation_issue_certificate', args=[self.res.pk])
        self.client.post(url, {'cert_template': str(self.template.pk), 'salutation': ''})
        self.res.refresh_from_db()
        self.assertIsNone(self.res.certificate)
        self.client.post(url, {'cert_template': str(self.template.pk), 'salutation': 'Mr.'})
        self.client.post(url, {'cert_template': str(self.template.pk), 'salutation': 'Mr.'})
        self.res.refresh_from_db()
        self.assertEqual(self.res.certificate.gender, 'male')
        from employees.models import Certificate
        self.assertEqual(Certificate.objects.count(), 1)

    def test_issued_certificate_can_be_edited_while_published(self):
        self.approve(issue_certificate='on', cert_template=str(self.template.pk), salutation='Ms.')
        self.res.refresh_from_db()
        cert = self.res.certificate
        number = cert.certificate_number
        page = self.client.get(reverse('certificate_detail', args=[cert.pk]))
        self.assertNotContains(page, '<fieldset disabled')
        self.assertContains(page, 'Save Changes')
        self.client.post(reverse('certificate_detail', args=[cert.pk]), {
            'certificate_type': cert.certificate_type, 'title': cert.title, 'salutation': 'Ms.',
            'student_name': 'Asha M Nair', 'gender': 'female', 'college_name': 'MES College',
            'course_name': cert.course_name, 'position': cert.position, 'mode': cert.mode,
            'start_date': str(cert.start_date), 'end_date': str(cert.end_date),
            'body_text': cert.body_text, 'wish_text': cert.wish_text,
            'date_of_issuance': str(cert.date_of_issuance)})
        cert.refresh_from_db()
        self.assertEqual(cert.student_name, 'Asha M Nair')
        self.assertEqual(cert.status, 'published')
        self.assertEqual(cert.certificate_number, number)

    def test_reverted_certificate_is_republished_not_duplicated(self):
        self.approve(issue_certificate='on', cert_template=str(self.template.pk), salutation='Ms.')
        self.res.refresh_from_db()
        cert = self.res.certificate
        cert.status = 'draft'
        cert.save()
        self.assertContains(self.client.get(reverse('resignation_detail', args=[self.res.pk])), 'Edit and publish')
        self.client.post(reverse('resignation_issue_certificate', args=[self.res.pk]),
                         {'cert_template': str(self.template.pk), 'salutation': 'Ms.'})
        from employees.models import Certificate
        self.assertEqual(Certificate.objects.count(), 1)
        cert.refresh_from_db()
        self.assertEqual(cert.status, 'published')

    def test_cannot_issue_before_approval(self):
        self.client.post(reverse('resignation_issue_certificate', args=[self.res.pk]),
                         {'cert_template': str(self.template.pk), 'salutation': 'Ms.'})
        self.res.refresh_from_db()
        self.assertIsNone(self.res.certificate)

    def test_college_comes_from_form_or_enrolment(self):
        from employees.models import InternEnrolment
        InternEnrolment.objects.create(full_name='Asha Nair', phone='9876543210', college_name='MES College',
                                       register_number='MES123', employee=self.emp)
        self.assertEqual(self.res.certificate_college, 'MES College')
        self.approve(issue_certificate='on', cert_template=str(self.template.pk), salutation='Ms.',
                     college_name='MES College of Engineering, Kuttippuram')
        self.res.refresh_from_db()
        self.assertEqual(self.res.certificate.college_name, 'MES College of Engineering, Kuttippuram')
        self.assertEqual(self.res.certificate.register_number, 'MES123')

    def test_ticked_certificate_without_title_blocks_approval(self):
        self.approve(issue_certificate='on', cert_template=str(self.template.pk), salutation='')
        self.res.refresh_from_db()
        self.assertEqual(self.res.status, ResignationRequest.STATUS_SUBMITTED)

    def test_title_comes_from_employee_gender_and_is_saved_back(self):
        self.assertEqual(self.res.default_salutation, '')
        self.approve(issue_certificate='on', cert_template=str(self.template.pk), salutation='Ms.')
        self.emp.refresh_from_db()
        self.assertEqual(self.emp.gender, 'female')

        self.emp.gender = 'male'
        self.emp.save()
        self.res.refresh_from_db()
        self.assertEqual(self.res.default_salutation, 'Mr.')
        page = self.client.get(reverse('resignation_detail', args=[self.res.pk]))
        self.assertEqual(page.status_code, 200)


class EmployeeExitTests(TestCase):
    """Experience certificate and no-due form."""

    def setUp(self):
        from employees.models import CertificateTemplate
        self.hr = User.objects.create_superuser('boss', 'boss@example.com', 'pw-123456')
        user = User.objects.create_user('meera', first_name='Meera', last_name='Krishnan')
        self.emp = Employee.objects.create(user=user, employee_id='EMP905', employment_type='fulltime',
                                           role='employee', designation='Flutter Developer', phone='9876543210',
                                           joining_date=date(2024, 6, 3), status='active', gender='female')
        self.template = CertificateTemplate.objects.get(certificate_type='exp')  # seeded by migration 0054
        self.res = ResignationRequest.objects.create(
            employee=self.emp, status=ResignationRequest.STATUS_SUBMITTED, signed_name='Meera Krishnan',
            reason_category='new_job', reason='Joining another company.',
            last_working_day=date(2026, 11, 30), submitted_at=timezone.now())
        self.client.force_login(self.hr)

    def save_dues(self, **extra):
        data = {f'status_{key}': 'cleared' for key, _ in ResignationRequest.NO_DUE_ITEMS}
        data.update(extra)
        self.client.post(reverse('resignation_no_dues', args=[self.res.pk]), data)
        self.res.refresh_from_db()

    def sign_dues(self, **extra):
        data = {'signed_name': 'Meera Krishnan', 'agree': 'on'}
        data.update(extra)
        response = self.client.post(reverse('no_dues', args=[self.res.token]), data)
        self.res.refresh_from_db()
        return response

    def test_experience_certificate_on_approval(self):
        self.assertContains(self.client.get(reverse('resignation_detail', args=[self.res.pk])),
                            'Also issue the experience certificate')
        self.client.post(reverse('resignation_approve', args=[self.res.pk]),
                         {'relieving_date': '2026-11-30', 'issue_certificate': 'on', 'salutation': 'Ms.',
                          'cert_template': str(self.template.pk)})
        self.res.refresh_from_db()
        cert = self.res.certificate
        self.assertIn('/exp/', cert.certificate_number)
        body = cert.render_body_html()
        self.assertIn('Flutter Developer', body)
        self.assertIn('3rd June 2024', body)
        self.assertIn('she carried out her', body)
        self.assertNotIn('{', body)
        self.assertIn('Experience certificate', self.res.approved_whatsapp_url().replace('%20', ' '))
        self.assertContains(self.client.get(reverse('resignation_done', args=[self.res.token])),
                            'Download experience certificate')

    def test_intern_template_is_refused_for_an_employee(self):
        from employees.models import CertificateTemplate
        intern = CertificateTemplate.objects.create(name='I', certificate_type='inter', title='X', body_text='y')
        self.client.post(reverse('resignation_approve', args=[self.res.pk]),
                         {'relieving_date': '2026-11-30', 'issue_certificate': 'on', 'salutation': 'Ms.',
                          'cert_template': str(intern.pk)})
        self.res.refresh_from_db()
        self.assertIsNone(self.res.certificate)

    def test_no_dues_cannot_be_signed_while_something_is_pending(self):
        self.save_dues(status_laptop='pending')
        self.assertEqual([r['key'] for r in self.res.no_dues_pending], ['laptop'])
        self.assertRedirects(self.sign_dues(), reverse('resignation_done', args=[self.res.token]))
        self.assertFalse(self.res.no_dues_signed)

    def test_no_dues_clear_sign_lock_reopen(self):
        self.assertFalse(self.res.no_dues_ready)
        self.save_dues(status_advances='na', remarks_laptop='MacBook Air returned')
        self.assertTrue(self.res.no_dues_ready)
        self.assertContains(self.client.get(reverse('resignation_detail', args=[self.res.pk])), 'Send to sign')
        self.assertContains(self.client.get(reverse('no_dues', args=[self.res.token])), 'MacBook Air returned')
        self.assertEqual(self.sign_dues(signed_name='', agree='').status_code, 400)
        self.sign_dues()
        self.assertTrue(self.res.no_dues_signed)
        self.assertContains(self.client.get(reverse('no_dues', args=[self.res.token])), 'NO DUE FORM')

        self.save_dues(remarks_laptop='changed after signing')
        self.assertNotIn('changed after signing', str(self.res.no_dues))

        self.client.post(reverse('resignation_no_dues', args=[self.res.pk]), {'action': 'reopen'})
        self.res.refresh_from_db()
        self.assertFalse(self.res.no_dues_signed or self.res.no_dues_ready)
        self.assertIn('MacBook Air returned', str(self.res.no_dues))

    def test_no_dues_shows_open_work_and_relieving_letter_mentions_it(self):
        from employees.models import WorkAssignment
        WorkAssignment.objects.create(title='Open job').assigned_to.add(self.emp)
        self.assertContains(self.client.get(reverse('resignation_detail', args=[self.res.pk])),
                            '1 open work assignment')
        self.save_dues()
        self.sign_dues()
        self.client.post(reverse('resignation_approve', args=[self.res.pk]), {'relieving_date': '2026-11-30'})
        self.res.refresh_from_db()
        self.assertContains(self.client.get(reverse('relieving_letter', args=[self.res.token])),
                            'no-due form has been signed')
        self.assertIn('no-dues.pdf', self.res.approved_whatsapp_url())

    def test_thank_you_note_is_not_the_intern_one(self):
        self.assertNotIn('learned', self.res.default_thanks_note)

    def test_only_hr_can_clear(self):
        self.client.force_login(self.emp.user)
        self.save_dues()
        self.assertEqual(self.res.no_dues, [])
