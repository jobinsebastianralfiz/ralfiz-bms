"""Agreed monthly payment on the intern's HR page and dashboard, and HR messages
that land on the staff dashboard (with a WhatsApp button on the HR side)."""
from decimal import Decimal
from unittest import mock

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from employees.agreement_models import MONEY_FEE, MONEY_NONE, MONEY_STIPEND
from employees.models import AgreementRequest, AgreementTemplate, Employee, Notification

PUSH = 'employees.utils.send_push_notification'


class Base(TestCase):
    def setUp(self):
        self.hr = User.objects.create_superuser('boss', 'boss@example.com', 'pw-123456')
        user = User.objects.create_user('asha', first_name='Asha', last_name='Nair', password='pw-123456')
        self.emp = Employee.objects.create(user=user, employee_id='EMP903', employment_type='intern',
                                           role='intern', phone='98765 43210', status='active',
                                           joining_date=timezone.localdate())
        self.template = AgreementTemplate.objects.create(name='T', monthly_fee=Decimal('750'), money_mode=MONEY_FEE)

    def agreement(self, mode=MONEY_FEE, fee=Decimal('750'), status='accepted'):
        return AgreementRequest.objects.create(
            employee=self.emp, template=self.template, snapshot_json=self.template.build_snapshot(),
            snapshot_fee=fee, snapshot_money_mode=mode, status=status, full_name='Asha Nair')


class AgreedPaymentTests(Base):
    def test_labels_for_each_mode(self):
        self.assertEqual(self.agreement().money_label, '₹750 / month fee, paid by the intern')
        self.assertEqual(self.agreement(MONEY_STIPEND, Decimal('5000')).money_label,
                         '₹5,000 / month stipend, paid by Ralfiz')
        self.assertEqual(self.agreement(MONEY_NONE, None).money_label, 'Free internship: no fee, no stipend')
        old = self.agreement('', Decimal('750'))  # sent before money modes existed
        self.assertEqual(old.money_mode, MONEY_FEE)

    def test_accepted_agreement_wins_over_a_newer_unsigned_one(self):
        self.agreement(MONEY_FEE, Decimal('750'), 'accepted')
        self.agreement(MONEY_FEE, Decimal('999'), 'pending')
        self.assertEqual(self.emp.agreed_agreement.snapshot_fee, Decimal('750'))
        self.agreement(MONEY_FEE, Decimal('111'), 'cancelled')
        self.assertEqual(self.emp.agreed_agreement.snapshot_fee, Decimal('750'))

    def test_hr_page_and_dashboard_show_it(self):
        self.agreement()
        self.client.force_login(self.hr)
        r = self.client.get(reverse('emp_employee_detail', args=[self.emp.pk]))
        self.assertContains(r, 'Agreed monthly payment')
        self.assertContains(r, '₹750 / month fee, paid by the intern')
        self.client.force_login(self.emp.user)
        r = self.client.get(reverse('staff:dashboard'))
        self.assertContains(r, '₹750 / month internship fee')

    def test_no_agreement_no_line(self):
        self.client.force_login(self.emp.user)
        self.assertNotContains(self.client.get(reverse('staff:dashboard')), 'sd-agreed')


class HRMessageTests(Base):
    @mock.patch(PUSH, return_value=False)
    def test_send_shows_on_dashboard_until_got_it(self, push):
        self.client.force_login(self.hr)
        page = self.client.get(reverse('emp_employee_detail', args=[self.emp.pk]))
        self.assertContains(page, 'data-wa="https://wa.me/919876543210"')
        r = self.client.post(reverse('emp_employee_message', args=[self.emp.pk]),
                             {'body': 'Please bring your college ID tomorrow.\nThanks'})
        self.assertRedirects(r, reverse('emp_employee_detail', args=[self.emp.pk]) + '#message',
                             fetch_redirect_response=False)
        note = Notification.objects.get()
        self.assertEqual(note.employee, self.emp)
        self.assertEqual(note.data['kind'], 'hr_message')
        push.assert_called_once()
        self.assertContains(self.client.get(reverse('emp_employee_detail', args=[self.emp.pk])), 'Not seen yet')

        self.client.force_login(self.emp.user)
        dash = self.client.get(reverse('staff:dashboard'))
        self.assertContains(dash, 'class="sd-msg"')
        self.assertContains(dash, 'Please bring your college ID tomorrow.<br>Thanks')
        self.client.post(reverse('staff:message_seen', args=[note.pk]))
        self.assertNotContains(self.client.get(reverse('staff:dashboard')), 'class="sd-msg"')
        note.refresh_from_db()
        self.assertTrue(note.is_read)

    def test_empty_message_is_refused(self):
        self.client.force_login(self.hr)
        self.client.post(reverse('emp_employee_message', args=[self.emp.pk]), {'body': '   '})
        self.assertFalse(Notification.objects.exists())

    @mock.patch(PUSH, side_effect=RuntimeError('fcm down'))
    def test_push_failure_keeps_the_message(self, push):
        self.client.force_login(self.hr)
        self.client.post(reverse('emp_employee_message', args=[self.emp.pk]), {'body': 'Hello'})
        self.assertEqual(Notification.objects.count(), 1)

    def test_cannot_mark_someone_elses_message(self):
        other_user = User.objects.create_user('ravi', password='pw-123456')
        other = Employee.objects.create(user=other_user, employee_id='EMP904', employment_type='intern',
                                        role='intern', status='active', joining_date=timezone.localdate())
        note = Notification.objects.create(employee=other, title='Message from Ralfiz', body='x',
                                           data={'kind': 'hr_message'})
        self.client.force_login(self.emp.user)
        self.client.post(reverse('staff:message_seen', args=[note.pk]))
        note.refresh_from_db()
        self.assertFalse(note.is_read)

    def test_no_phone_no_whatsapp_button(self):
        self.emp.phone = ''
        self.emp.save()
        self.client.force_login(self.hr)
        page = self.client.get(reverse('emp_employee_detail', args=[self.emp.pk]))
        self.assertNotContains(page, 'Send + WhatsApp')
        self.assertContains(page, 'Add a phone number')
