"""Academic project students: project enrolment link -> approve into a project
student -> ₹2,500 agreement and fees -> staff-portal project card -> certificates."""
import shutil
import tempfile
from datetime import date, datetime
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from employees.models import (AcademicProject, AgreementRequest, AgreementTemplate, CertificateTemplate,
                              Employee, InternEnrolment)
from employees.project_student_seed import AGREEMENT_NAME
from employees.test_enrolment import form_data, pdf, png

TMP_MEDIA = tempfile.mkdtemp(prefix='project-test-')


def project_form(**overrides):
    data = form_data(track=None, duration_months=None, track_other=None, skills=None,
                     project_title='Smart Canteen Ordering System', project_technology='Python Django',
                     team_members='Rahul K\nSneha P', college_guide='Dr. Biju',
                     submission_date='2027-03-15', wants_internship_certificate='1')
    data.update(overrides)
    return data


@override_settings(MEDIA_ROOT=TMP_MEDIA)
class ProjectEnrolmentTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TMP_MEDIA, ignore_errors=True)

    def setUp(self):
        self.hr = User.objects.create_superuser('boss', 'boss@example.com', 'pw-123456')
        self.client.force_login(self.hr)
        self.client.post(reverse('enrolment_send'), {'name': 'Anjali', 'phone': '9876543210', 'kind': 'project'})
        self.enrolment = InternEnrolment.objects.get()
        self.url = reverse('enrolment_form', args=[self.enrolment.token])
        self.client.logout()

    def submit(self, **overrides):
        data = project_form(**overrides)
        data.setdefault('photo', png())
        data.setdefault('id_proof', pdf())
        return self.client.post(self.url, {k: v for k, v in data.items() if v is not None})

    def test_hr_picks_academic_project_when_sending(self):
        self.assertEqual(self.enrolment.kind, 'project')
        self.assertIn('academic%20project%20enrolment', self.enrolment.whatsapp_url())

    def test_form_asks_about_the_project_not_an_internship_area(self):
        response = self.client.get(self.url)
        self.assertContains(response, 'Academic Project Enrolment')
        self.assertContains(response, 'name="project_title"')
        self.assertContains(response, 'name="wants_internship_certificate"')
        self.assertContains(response, 'I also want an Internship Certificate')
        self.assertNotContains(response, 'name="track"')
        self.assertNotContains(response, 'name="duration_months"')

    def test_submission_stores_project_and_opt_in(self):
        response = self.submit()
        self.assertRedirects(response, reverse('enrolment_done', args=[self.enrolment.token]))
        e = InternEnrolment.objects.get()
        self.assertEqual(e.status, 'submitted')
        self.assertEqual((e.project_title, e.project_technology, e.college_guide, e.submission_date),
                         ('Smart Canteen Ordering System', 'Python Django', 'Dr. Biju', date(2027, 3, 15)))
        self.assertTrue(e.wants_internship_certificate)
        self.assertEqual(e.track, 'Academic Project')

    def test_opt_in_is_optional_and_title_may_be_undecided(self):
        response = self.submit(wants_internship_certificate=None, project_title='', submission_date='')
        self.assertEqual(response.status_code, 302)
        e = InternEnrolment.objects.get()
        self.assertFalse(e.wants_internship_certificate)
        self.assertIsNone(e.submission_date)

    def test_register_number_required_for_certificates(self):
        response = self.submit(register_number='')
        self.assertEqual(response.status_code, 400)

    def test_approve_creates_project_student(self):
        self.submit()
        self.client.force_login(self.hr)
        detail = self.client.get(reverse('enrolment_detail', args=[self.enrolment.pk]))
        self.assertContains(detail, 'Academic Project Student')
        self.assertContains(detail, 'Opted in')
        self.client.post(reverse('enrolment_approve', args=[self.enrolment.pk]), {
            'username': 'anjali', 'password': 'secret-1', 'joining_date': '2026-12-08',
            'department': 'software', 'designation': 'Academic Project Student'})
        emp = Employee.objects.get(user__username='anjali')
        self.assertEqual((emp.employment_type, emp.role), ('project', 'intern'))
        project = emp.academic_project
        self.assertEqual(project.title, 'Smart Canteen Ordering System')
        self.assertTrue(project.wants_internship_certificate)
        self.assertEqual(project.team_list, ['Rahul K', 'Sneha P'])


class AgreementTemplateTests(TestCase):
    def test_seeded_with_2500_monthly_fee(self):
        t = AgreementTemplate.objects.get(name=AGREEMENT_NAME)
        self.assertEqual((t.agreement_type, t.monthly_fee, t.money_mode), ('academic_project', Decimal('2500'), 'fee'))
        snap = t.build_snapshot()
        titles = [s['title'] for s in snap['sections']]
        self.assertIn('Monthly Project Guidance Fee', titles)
        self.assertIn('Certificates', titles)
        self.assertEqual(snap['fee_in_words'], 'Rupees Two Thousand Five Hundred only')
        self.assertIn('project guidance fee', snap['money_note'])

    def test_project_certificate_template_seeded(self):
        self.assertTrue(CertificateTemplate.objects.filter(certificate_type='project', is_active=True).exists())


class ProjectStudentPortalTests(TestCase):
    def setUp(self):
        self.hr = User.objects.create_superuser('boss', 'boss@example.com', 'pw-123456')
        user = User.objects.create_user('anjali', first_name='Anjali', last_name='Menon', password='pw-123456')
        self.emp = Employee.objects.create(user=user, employee_id='EMP950', employment_type='project',
                                           role='intern', phone='9876543210', status='active', gender='female',
                                           joining_date=date(2026, 10, 1))
        self.project = AcademicProject.objects.create(employee=self.emp, title='Smart Canteen',
                                                      technology='Python Django')
        template = AgreementTemplate.objects.get(name=AGREEMENT_NAME)
        self.agreement = AgreementRequest.objects.create(
            employee=self.emp, template=template, snapshot_json=template.build_snapshot(),
            snapshot_fee=Decimal('2500'), snapshot_money_mode='fee', status='accepted', decision='continue',
            full_name='Anjali Menon', responded_at=timezone.make_aware(datetime(2026, 11, 3, 11, 0)))

    def test_money_label_and_welcome_speak_of_project_guidance(self):
        self.assertEqual(self.agreement.money_label, '₹2,500 / month project guidance fee, paid by the student')
        self.assertEqual(self.agreement.money_label_for_person, '₹2,500 / month project guidance fee')
        msg = self.agreement.welcome_message()
        self.assertIn('project guidance fee (₹2,500/month)', msg)
        self.assertIn('My project', msg)
        self.assertNotIn('Check in on time every working day', msg)
        self.agreement.fee_due_day = 10
        self.assertIn('₹2,500/month, by the 10th of each month', self.agreement.welcome_message())

    def test_staff_home_shows_project_card_and_fee(self):
        self.client.force_login(self.emp.user)
        response = self.client.get(reverse('staff:dashboard'))
        self.assertContains(response, 'My academic project')
        self.assertContains(response, 'Smart Canteen')
        self.assertContains(response, 'project guidance fee')
        self.assertContains(response, reverse('staff:my_project'))
        self.assertNotContains(response, 'Your Bootcamp')
        self.assertNotContains(response, reverse('staff:lead_list'))

    def test_project_home_replaces_intern_home(self):
        self.client.force_login(self.emp.user)
        response = self.client.get(reverse('staff:dashboard'))
        self.assertTemplateUsed(response, 'staff/project_home.html')
        self.assertContains(response, 'Choose your topic with your mentor')
        self.assertContains(response, 'Getting started')
        self.assertContains(response, 'Register your face for attendance')
        for hidden in ('staff:work_list', 'staff:payslip_list', 'staff:resignation'):
            self.assertNotContains(response, f'href="{reverse(hidden)}"')

    def test_intern_home_unchanged(self):
        user = User.objects.create_user('ravi2', password='pw-123456')
        Employee.objects.create(user=user, employee_id='EMP952', employment_type='intern', role='intern',
                                status='active')
        self.client.force_login(user)
        response = self.client.get(reverse('staff:dashboard'))
        self.assertTemplateNotUsed(response, 'staff/project_home.html')
        self.assertContains(response, f'href="{reverse("staff:work_list")}"')

    def test_student_edits_own_project(self):
        self.client.force_login(self.emp.user)
        page = self.client.get(reverse('staff:my_project'))
        self.assertContains(page, 'Project Certificate')
        self.assertNotContains(page, 'Internship Certificate</span>')
        self.client.post(reverse('staff:my_project'), {'title': 'Canteen App', 'technology': 'Flutter',
                                                       'abstract': 'Orders', 'team_members': ''})
        self.project.refresh_from_db()
        self.assertEqual((self.project.title, self.project.technology), ('Canteen App', 'Flutter'))

    def test_completed_project_is_read_only_for_student(self):
        self.project.set_stage('completed')
        self.project.save()
        self.client.force_login(self.emp.user)
        self.client.post(reverse('staff:my_project'), {'title': 'Changed'})
        self.project.refresh_from_db()
        self.assertEqual(self.project.title, 'Smart Canteen')

    def test_ordinary_intern_has_no_project_page(self):
        user = User.objects.create_user('ravi', password='pw-123456')
        Employee.objects.create(user=user, employee_id='EMP951', employment_type='intern', role='intern',
                                status='active')
        self.client.force_login(user)
        self.assertRedirects(self.client.get(reverse('staff:my_project')), reverse('staff:dashboard'),
                             fetch_redirect_response=False)
        self.assertNotContains(self.client.get(reverse('staff:dashboard')), 'My academic project')

    def test_hr_list_and_detail(self):
        self.client.force_login(self.hr)
        listing = self.client.get(reverse('project_student_list'))
        self.assertContains(listing, 'Anjali Menon')
        self.assertContains(listing, 'Smart Canteen')
        detail = self.client.get(reverse('project_student_detail', args=[self.emp.pk]))
        self.assertContains(detail, '2,500')
        self.client.post(reverse('project_student_detail', args=[self.emp.pk]), {
            'title': 'Smart Canteen', 'stage': 'report', 'submission_date': '2027-03-15', 'viva_date': '',
            'wants_internship_certificate': '1', 'mentor': str(self.hr.pk)})
        self.project.refresh_from_db()
        self.assertEqual((self.project.stage, self.project.submission_date, self.project.mentor),
                         ('report', date(2027, 3, 15), self.hr))
        self.assertTrue(self.project.wants_internship_certificate)

    def test_interns_cannot_open_hr_pages(self):
        self.client.force_login(self.emp.user)
        response = self.client.get(reverse('project_student_list'))
        self.assertNotEqual(response.status_code, 200)

    def test_certificates_project_always_internship_only_if_opted_in(self):
        self.client.force_login(self.hr)
        project_tpl = CertificateTemplate.objects.get(certificate_type='project')
        inter_tpl = CertificateTemplate.objects.create(name='Internship', certificate_type='inter',
                                                       title='INTERNSHIP CERTIFICATE', body_text='x')
        url = reverse('project_student_certificate', args=[self.emp.pk])
        self.client.post(url, {'kind': 'inter', 'salutation': 'Ms.', 'template': inter_tpl.pk})
        self.project.refresh_from_db()
        self.assertIsNone(self.project.internship_certificate)

        self.client.post(url, {'kind': 'project', 'salutation': 'Ms.', 'template': project_tpl.pk,
                               'college_name': 'MES College'})
        self.project.refresh_from_db()
        cert = self.project.project_certificate
        self.assertEqual((cert.certificate_type, cert.course_name, cert.college_name, cert.status),
                         ('project', 'Smart Canteen', 'MES College', 'published'))
        self.assertIn('/project/', cert.certificate_number)
        # Issuing again does not number a second certificate.
        self.client.post(url, {'kind': 'project', 'salutation': 'Ms.', 'template': project_tpl.pk})
        self.assertEqual(self.project.__class__.objects.get(pk=self.project.pk).project_certificate_id, cert.pk)

        self.project.wants_internship_certificate = True
        self.project.save()
        self.client.post(url, {'kind': 'inter', 'salutation': 'Ms.', 'template': inter_tpl.pk})
        self.project.refresh_from_db()
        self.assertEqual(self.project.internship_certificate.certificate_type, 'inter')

        self.client.force_login(self.emp.user)
        page = self.client.get(reverse('staff:my_project'))
        self.assertContains(page, f'/v/{cert.verification_id}/certificate.pdf')


class FeeDueDayTests(TestCase):
    """HR picks the day of the month the fee is due by; after it the month is Overdue."""

    def setUp(self):
        from unittest import mock
        self.hr = User.objects.create_superuser('boss', 'boss@example.com', 'pw-123456')
        user = User.objects.create_user('anjali', first_name='Anjali', password='pw-123456')
        self.emp = Employee.objects.create(user=user, employee_id='EMP960', employment_type='project',
                                           role='intern', status='active', joining_date=date(2026, 11, 1))
        self.template = AgreementTemplate.objects.get(name=AGREEMENT_NAME)
        self.agreement = AgreementRequest.objects.create(
            employee=self.emp, template=self.template, snapshot_json=self.template.build_snapshot(),
            snapshot_fee=Decimal('2500'), snapshot_money_mode='fee', status='accepted', decision='continue',
            full_name='Anjali', responded_at=timezone.make_aware(datetime(2026, 12, 1, 11, 0)), fee_due_day=10)

    def schedule(self, day):
        from employees.fee_models import fee_schedule
        return fee_schedule(self.emp, today=date(2026, 12, day))

    def test_due_until_the_day_then_overdue(self):
        self.assertEqual(self.schedule(10)['current']['status'], 'due')
        late = self.schedule(11)
        self.assertEqual((late['current']['status'], late['overdue_months']), ('overdue', 1))
        self.assertEqual(late['due_date'], date(2026, 12, 10))

    def test_no_due_day_keeps_month_end_rule(self):
        self.agreement.fee_due_day = None
        self.agreement.save()
        self.assertEqual(self.schedule(28)['current']['status'], 'due')

    def test_send_page_sets_due_day_and_agreement_shows_it(self):
        self.client.force_login(self.hr)
        self.client.post(reverse('agreement_send'), {
            'employees': [self.emp.pk], 'template': self.template.pk, 'default_fee': '2500',
            'default_money_mode': 'fee', 'fee_due_day': '5', 'expiry_days': '14'})
        sent = AgreementRequest.objects.filter(employee=self.emp, status='pending').get()
        self.assertEqual(sent.fee_due_day, 5)
        page = self.client.get(f'/agreement/{sent.token}/')
        self.assertContains(page, 'by the 5th of each month')

    def test_hr_changes_due_day(self):
        self.client.force_login(self.hr)
        url = reverse('agreement_due_day', args=[self.agreement.pk])
        self.client.post(url, {'fee_due_day': '15'})
        self.agreement.refresh_from_db()
        self.assertEqual(self.agreement.fee_due_day, 15)
        self.client.post(url, {'fee_due_day': '31'})
        self.agreement.refresh_from_db()
        self.assertEqual(self.agreement.fee_due_day, 15)
        self.client.post(url, {'fee_due_day': ''})
        self.agreement.refresh_from_db()
        self.assertIsNone(self.agreement.fee_due_day)
