"""A previous intern or employee coming back on a new offer."""
from datetime import date, timedelta

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from employees.models import Employee, EmploymentPeriod, InternOffer, ResignationRequest
from employees.rejoin import suggest_profile


class RejoinTests(TestCase):
    def setUp(self):
        self.hr = User.objects.create_superuser('boss', 'boss@example.com', 'pw-123456')
        self.user = User.objects.create_user('amal', email='amal@example.com', password='old-pass-1',
                                             first_name='Mohammed', last_name='Amal', is_active=False)
        self.emp = Employee.objects.create(user=self.user, employee_id='EMP950', employment_type='intern', role='intern',
                                           designation='Python Intern', phone='8138084692', status='inactive',
                                           joining_date=date(2026, 5, 24))
        self.res = ResignationRequest.objects.create(
            employee=self.emp, status='approved', signed_name='Mohammed Amal', reason_category='internship_complete',
            reason='My internship is over.', last_working_day=date(2026, 8, 24), relieving_date=date(2026, 8, 24),
            submitted_at=timezone.now(), approved_at=timezone.now())
        self.offer = InternOffer.objects.create(
            candidate_name='Mohammed Amal', phone='+91 81380 84692', kind='employee', employment_type='fulltime',
            position='Python Developer', department='software', start_date=date(2026, 12, 5), money_mode='salary',
            amount=25000, is_student=False, status='accepted', signed_name='Mohammed Amal', responded_at=timezone.now())
        self.client.force_login(self.hr)

    def link(self):
        self.client.post(reverse('offer_link_profile', args=[self.offer.pk]), {'employee': str(self.emp.pk)})

    def approve(self):
        self.client.post(reverse('offer_approve', args=[self.offer.pk]), {'create_enrolment': 'on'})

    def rejoin(self, **data):
        data.setdefault('joining_date', '2026-12-05')
        response = self.client.post(reverse('offer_rejoin', args=[self.offer.pk]), data)
        for obj in (self.offer, self.emp, self.user, self.res):
            obj.refresh_from_db()
        return response

    def test_phone_match_is_suggested(self):
        self.assertEqual(suggest_profile('08138084692', ''), self.emp)
        self.assertEqual(suggest_profile('', 'AMAL@example.com'), self.emp)
        self.assertIsNone(suggest_profile('', ''))
        self.assertContains(self.client.get(reverse('offer_detail', args=[self.offer.pk])), 'The phone or email matches')

    def test_whole_journey_back_to_the_dashboard(self):
        old_letter = self.client.get(reverse('relieving_letter', args=[self.res.token])).content
        old_thanks = self.client.get(reverse('resignation_thanks', args=[self.res.token])).content
        self.link()
        self.approve()
        self.assertContains(self.client.get(reverse('offer_detail', args=[self.offer.pk])), 'Activate profile')
        self.rejoin(new_password='on')
        self.assertEqual((self.emp.status, self.emp.role, self.emp.employment_type, self.emp.designation),
                         ('active', 'employee', 'fulltime', 'Python Developer'))
        self.assertEqual((self.emp.joining_date, self.emp.monthly_salary), (date(2026, 12, 5), 25000))
        self.assertEqual(Employee.objects.filter(user=self.user).count(), 1)
        period = EmploymentPeriod.objects.get()
        self.assertEqual((period.designation, period.started_on, period.ended_on),
                         ('Python Intern', date(2026, 5, 24), date(2026, 8, 24)))

        page = self.client.get(reverse('offer_detail', args=[self.offer.pk]))
        password = page.context['rejoin']['login']['password']
        self.assertContains(page, password)
        self.assertNotContains(self.client.get(reverse('offer_detail', args=[self.offer.pk])), password)
        self.assertContains(self.client.get(reverse('emp_employee_detail', args=[self.emp.pk])), 'Earlier with us')

        # Letters already issued still read exactly the same.
        self.assertEqual(self.client.get(reverse('relieving_letter', args=[self.res.token])).content, old_letter)
        self.assertEqual(self.client.get(reverse('resignation_thanks', args=[self.res.token])).content, old_thanks)

        self.client.logout()
        self.assertTrue(self.client.login(username='amal', password=password))
        self.assertEqual(self.client.get(reverse('staff:dashboard')).status_code, 200)
        # They can resign again later, and still reach the old letters.
        portal = self.client.get(reverse('staff:resignation'))
        self.assertContains(portal, 'Start my resignation')
        self.assertContains(portal, 'My letters from that time')

    def test_old_password_can_be_kept(self):
        self.link()
        self.approve()
        self.rejoin()
        self.assertTrue(self.user.check_password('old-pass-1'))

    def test_not_before_approval_not_twice_not_unlinked(self):
        self.link()
        self.rejoin()
        self.assertEqual(self.emp.status, 'inactive')
        self.client.post(reverse('offer_link_profile', args=[self.offer.pk]), {'action': 'unlink'})
        self.approve()
        self.rejoin()
        self.assertEqual(self.emp.status, 'inactive')
        self.link()
        self.rejoin()
        self.rejoin(joining_date='2027-01-01')
        self.assertEqual(self.emp.joining_date, date(2026, 12, 5))
        self.assertEqual(EmploymentPeriod.objects.count(), 1)

    def test_date_must_be_later_and_no_open_resignation(self):
        self.link()
        self.approve()
        self.rejoin(joining_date='2026-05-01')
        self.assertEqual(self.emp.status, 'inactive')
        open_one = ResignationRequest.objects.create(employee=self.emp)
        self.rejoin()
        self.assertEqual(self.emp.status, 'inactive')
        open_one.expires_at = timezone.now() - timedelta(days=1)
        open_one.save()
        self.rejoin()
        self.assertEqual(self.emp.status, 'active')
        open_one.refresh_from_db()
        self.assertEqual(open_one.status, 'cancelled')

    def test_admin_logins_can_never_be_linked(self):
        for role, staff in (('owner', False), ('employee', True)):
            user = User.objects.create_user(f'x{role}', is_staff=staff)
            emp = Employee.objects.create(user=user, employee_id=f'X{role}', employment_type='fulltime', role=role)
            self.client.post(reverse('offer_link_profile', args=[self.offer.pk]), {'employee': str(emp.pk)})
            self.offer.refresh_from_db()
            self.assertIsNone(self.offer.employee)
        self.client.post(reverse('offer_link_profile', args=[self.offer.pk]), {'employee': 'junk'})

    def test_returning_intern_gets_no_enrolment_link(self):
        InternOffer.objects.filter(pk=self.offer.pk).update(kind='intern', money_mode='none', amount=None)
        self.link()
        self.approve()
        self.offer.refresh_from_db()
        self.assertIsNone(self.offer.enrolment)
        self.rejoin()
        self.assertEqual((self.emp.role, self.emp.status), ('intern', 'active'))

    def test_current_intern_can_be_taken_on_as_employee(self):
        self.res.delete()
        Employee.objects.filter(pk=self.emp.pk).update(status='active')
        self.link()
        self.approve()
        self.client.post(reverse('offer_rejoin', args=[self.offer.pk]), {'joining_date': '2026-12-05'})
        self.assertEqual(EmploymentPeriod.objects.get().ended_on, date(2026, 12, 4))

    def test_form_prefills_from_the_profile(self):
        page = self.client.get(reverse('offer_new'), {'employee': str(self.emp.pk)})
        self.assertEqual(page.context['posted']['candidate_name'], 'Mohammed Amal')
        self.assertContains(page, f'value="{self.emp.pk}" selected')
        self.assertEqual(self.client.get(reverse('offer_new'), {'employee': 'junk'}).status_code, 200)

    def test_staff_cannot_activate(self):
        self.link()
        self.approve()
        User.objects.filter(pk=self.user.pk).update(is_active=True)
        Employee.objects.filter(pk=self.emp.pk).update(status='active')
        self.client.force_login(User.objects.get(pk=self.user.pk))
        self.rejoin()
        self.assertFalse(EmploymentPeriod.objects.exists())

    def released_with_enrolment(self):
        InternOffer.objects.filter(pk=self.offer.pk).update(kind='intern', money_mode='none', amount=None)
        self.approve()
        self.offer.refresh_from_db()
        return self.offer.enrolment

    def test_link_after_the_letter_was_released(self):
        for status in ('sent', 'submitted'):
            with self.subTest(status=status):
                InternOffer.objects.filter(pk=self.offer.pk).update(status='accepted', enrolment=None, employee=None)
                enrolment = self.released_with_enrolment()
                enrolment.status = status
                enrolment.save()
                url = reverse('offer_copy', args=[self.offer.token])
                letter = self.client.get(url).content
                page = self.client.get(reverse('offer_detail', args=[self.offer.pk]))
                self.assertContains(page, 'Linking cancels the enrolment link')
                # Picking nobody must not cancel anything.
                self.client.post(reverse('offer_link_profile', args=[self.offer.pk]), {'employee': ''})
                enrolment.refresh_from_db()
                self.assertEqual(enrolment.status, status)
                self.link()
                enrolment.refresh_from_db()
                self.assertEqual(enrolment.status, 'cancelled')
                self.assertEqual(self.client.get(url).content, letter)
                page = self.client.get(reverse('offer_detail', args=[self.offer.pk]))
                self.assertContains(page, 'Activate profile')
                self.assertNotContains(page, '+ enrolment link')
                self.assertNotContains(self.client.get(reverse('offer_done', args=[self.offer.token])), 'enrolment form')
        self.rejoin()
        self.assertEqual((self.emp.status, self.emp.role), ('active', 'intern'))

    def test_unlink_after_release_allows_a_fresh_enrolment(self):
        old = self.released_with_enrolment()
        self.link()
        self.client.post(reverse('offer_link_profile', args=[self.offer.pk]), {'action': 'unlink'})
        self.assertContains(self.client.get(reverse('offer_detail', args=[self.offer.pk])), 'Create enrolment link')
        self.client.post(reverse('offer_create_enrolment', args=[self.offer.pk]))
        self.offer.refresh_from_db()
        self.assertNotEqual(self.offer.enrolment, old)

    def test_approved_enrolment_blocks_linking(self):
        enrolment = self.released_with_enrolment()
        enrolment.status = 'approved'
        enrolment.save()
        self.assertNotContains(self.client.get(reverse('offer_detail', args=[self.offer.pk])), 'Worked here before?')
        self.link()
        self.offer.refresh_from_db()
        self.assertIsNone(self.offer.employee)
