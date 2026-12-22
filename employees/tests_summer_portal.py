"""Summer interns get a short staff portal: no leads, bootcamp, wallet, payslips or resignation."""
from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from academy import staff_courses
from academy.models import Track
from employees.models import AgreementRequest, AgreementTemplate, Employee

HIDDEN = ('lead_list', 'bootcamp', 'wallet', 'payslip_list', 'resignation', 'assessment_list')
KEPT = ('attendance', 'work_list', 'daily_report', 'leave', 'class_list', 'fee_list', 'profile')


class SummerPortalTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('sum1', password='pw', first_name='Sum')
        self.emp = Employee.objects.create(user=self.user, employee_id='SUM1', employment_type='intern', role='intern')
        self.client.force_login(self.user)

    def agree(self, summer, status='accepted'):
        t = (AgreementTemplate.objects.get(agreement_type='summer_internship') if summer
             else AgreementTemplate.objects.exclude(agreement_type='summer_internship').first())
        snap = {**t.build_snapshot(), 'agreement_type': t.agreement_type}
        return AgreementRequest.objects.create(employee=self.emp, template=t, snapshot_json=snap, status=status,
                                               decision='continue', responded_at=timezone.now())

    def links(self, names):
        html = self.client.get(reverse('staff:dashboard')).content.decode()
        return [n for n in names if f'href="{reverse("staff:" + n)}"' in html]

    def test_summer_intern_sees_the_short_portal(self):
        self.agree(summer=True)
        self.assertEqual(self.links(HIDDEN), [])
        self.assertEqual(self.links(KEPT), list(KEPT))

    def test_other_interns_keep_the_full_portal(self):
        self.agree(summer=False)
        self.assertEqual(self.links(HIDDEN), list(HIDDEN))

    def test_no_agreement_or_a_cancelled_summer_one_is_not_summer(self):
        self.assertFalse(self.emp.is_summer_intern)
        self.agree(summer=True, status='cancelled')
        self.assertFalse(Employee.objects.get(pk=self.emp.pk).is_summer_intern)

    def test_courses_appear_once_hr_assigns_one(self):
        self.agree(summer=True)
        self.assertEqual(self.links(['courses']), [])
        track = Track.objects.create(id='django', name='Django bootcamp', is_published=True)
        staff_courses.assign(track, [self.emp])
        r = self.client.get(reverse('staff:dashboard'))
        self.assertEqual(self.links(['courses']), ['courses'])
        self.assertEqual([c['track'].pk for c in r.context['my_courses']], ['django'])
