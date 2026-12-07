"""Intern fee months (Paid / Part paid / Due / Overdue / Waived), receipts and pages."""
from datetime import date, datetime
from decimal import Decimal
from unittest import mock

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from employees.agreement_models import MONEY_FEE, MONEY_STIPEND
from employees.fee_models import InternFeePayment, fee_schedule
from employees.models import AgreementRequest, AgreementTemplate, Employee

TODAY = date(2026, 12, 2)


class Base(TestCase):
    def setUp(self):
        self.hr = User.objects.create_superuser('boss', 'boss@example.com', 'pw-123456')
        user = User.objects.create_user('asha', first_name='Asha', last_name='Nair', password='pw-123456')
        self.emp = Employee.objects.create(user=user, employee_id='EMP905', employment_type='intern',
                                           role='intern', phone='9876543210', status='active',
                                           joining_date=date(2026, 9, 1))
        self.template = AgreementTemplate.objects.create(name='T', monthly_fee=Decimal('750'), money_mode=MONEY_FEE)
        self.agreement = self.make_agreement()

    def make_agreement(self, mode=MONEY_FEE, fee=Decimal('750'), signed=datetime(2026, 10, 3, 11, 0)):
        return AgreementRequest.objects.create(
            employee=self.emp, template=self.template, snapshot_json=self.template.build_snapshot(),
            snapshot_fee=fee, snapshot_money_mode=mode, status='accepted', decision='continue',
            full_name='Asha Nair', responded_at=timezone.make_aware(signed))

    def pay(self, month, amount='750', **kw):
        return InternFeePayment.objects.create(employee=self.emp, agreement=self.agreement, month=month,
                                               amount=Decimal(amount), **kw)


class ScheduleTests(Base):
    def test_months_from_signing_to_now(self):
        self.pay(date(2026, 10, 1))
        self.pay(date(2026, 11, 15), '500')  # saved as the 1st
        s = fee_schedule(self.emp, TODAY)
        self.assertEqual([(r['month'].month, r['status']) for r in s['rows']],
                         [(12, 'due'), (11, 'part'), (10, 'paid')])
        self.assertEqual(s['paid_total'], Decimal('1250'))
        self.assertEqual(s['outstanding'], Decimal('1000'))  # 250 left on Nov + all of Dec
        self.assertEqual(s['overdue_months'], 1)
        self.assertEqual(s['current']['status'], 'due')

    def test_unpaid_past_month_is_overdue_and_waived_counts_as_settled(self):
        self.pay(date(2026, 10, 1), '0', method='waived')
        s = fee_schedule(self.emp, TODAY)
        statuses = {r['month'].month: r['status'] for r in s['rows']}
        self.assertEqual(statuses, {12: 'due', 11: 'overdue', 10: 'waived'})
        self.assertEqual(s['outstanding'], Decimal('1500'))

    def test_stipend_or_no_agreement_has_no_schedule(self):
        self.agreement.status = 'cancelled'
        self.agreement.save()
        self.assertIsNone(fee_schedule(self.emp, TODAY))
        self.make_agreement(MONEY_STIPEND, Decimal('5000'))
        self.assertIsNone(fee_schedule(self.emp, TODAY))

    def test_inactive_intern_stops_at_last_payment(self):
        self.pay(date(2026, 10, 1))
        self.emp.status = 'inactive'
        self.emp.save()
        self.assertEqual([r['month'].month for r in fee_schedule(self.emp, TODAY)['rows']], [10])

    def test_receipt_numbers_run_per_year(self):
        a = self.pay(date(2026, 10, 1), paid_on=date(2026, 10, 5))
        b = self.pay(date(2026, 11, 1), paid_on=date(2026, 11, 5))
        c = self.pay(date(2026, 12, 1), paid_on=date(2027, 1, 2))
        self.assertEqual((a.receipt_number, b.receipt_number, c.receipt_number),
                         ('RT/FEE/26/0001', 'RT/FEE/26/0002', 'RT/FEE/27/0001'))


class PageTests(Base):
    def test_hr_records_a_payment_and_gets_a_receipt(self):
        self.client.force_login(self.hr)
        page = self.client.get(reverse('emp_employee_detail', args=[self.emp.pk]))
        self.assertContains(page, 'Internship fee')
        self.assertContains(page, 'Record a payment')
        r = self.client.post(reverse('fee_record', args=[self.emp.pk]),
                             {'month': '2026-10', 'amount': '750', 'paid_on': '2026-10-06',
                              'method': 'upi', 'reference': 'UPI123'})
        p = InternFeePayment.objects.get()
        self.assertEqual((p.month, p.amount, p.reference, p.recorded_by), (date(2026, 10, 1), Decimal('750'),
                                                                          'UPI123', self.hr))
        self.assertIn(f'receipt={p.pk}', r['Location'])
        page = self.client.get(r['Location'])
        self.assertContains(page, f'Receipt {p.receipt_number} is ready')
        self.assertContains(page, 'https://wa.me/919876543210?text=')
        self.assertContains(page, 'http%3A//testserver/agreement/receipt/')

    def test_amount_is_required_unless_waived(self):
        self.client.force_login(self.hr)
        self.client.post(reverse('fee_record', args=[self.emp.pk]), {'month': '2026-10', 'amount': ''})
        self.assertFalse(InternFeePayment.objects.exists())
        self.client.post(reverse('fee_record', args=[self.emp.pk]), {'month': '2026-10', 'method': 'waived'})
        self.assertTrue(InternFeePayment.objects.get().is_waived)

    def test_delete(self):
        p = self.pay(date(2026, 10, 1))
        self.client.force_login(self.hr)
        self.client.post(reverse('fee_delete', args=[p.pk]))
        self.assertFalse(InternFeePayment.objects.exists())

    def test_public_receipt_and_pdf(self):
        p = self.pay(date(2026, 10, 1), reference='UPI999')
        r = self.client.get(reverse('fee_receipt', args=[p.token]))  # no login
        self.assertContains(r, p.receipt_number)
        self.assertContains(r, '₹750')
        self.assertContains(r, 'Seven Hundred')
        self.assertContains(r, 'October 2026')
        self.assertEqual(self.client.get('/agreement/receipt/not-a-token/').status_code, 404)
        with mock.patch('employees.fee_views.render_receipt_pdf', return_value=b'%PDF-1.7 test'):
            r = self.client.get(reverse('fee_receipt_pdf', args=[p.token]))
        self.assertEqual(r['Content-Type'], 'application/pdf')
        self.assertIn('RT-FEE-26-0001', r['Content-Disposition'])

    @mock.patch('django.utils.timezone.localdate', return_value=TODAY)
    def test_overview_lists_who_is_behind(self, _today):
        self.client.force_login(self.hr)
        r = self.client.get(reverse('fee_overview'))
        self.assertContains(r, 'Asha Nair')
        self.assertContains(r, '2 months')
        self.pay(date(2026, 10, 1))
        self.pay(date(2026, 11, 1))
        self.assertNotContains(self.client.get(reverse('fee_overview') + '?show=overdue'), 'Asha Nair')

    @mock.patch('django.utils.timezone.localdate', return_value=TODAY)
    def test_intern_sees_fees_and_receipts(self, _today):
        p = self.pay(date(2026, 10, 1))
        self.client.force_login(self.emp.user)
        r = self.client.get(reverse('staff:fee_list'))
        self.assertContains(r, 'October 2026')
        self.assertContains(r, f'Receipt {p.receipt_number}')
        self.assertContains(r, 'November 2026')
        self.assertContains(r, 'Overdue')
        dash = self.client.get(reverse('staff:dashboard'))
        self.assertContains(dash, '1 month overdue')


class DashboardFeeCardTests(Base):
    """What is owed shows on the intern's Home and on the owner's dashboard at '/'."""

    @mock.patch('django.utils.timezone.localdate', return_value=TODAY)
    def test_staff_home_shows_fee_due_until_paid(self, _today):
        self.client.force_login(self.emp.user)
        r = self.client.get(reverse('staff:dashboard'))
        self.assertContains(r, 'class="sd-fee-amt">&#8377;2,250<')   # Oct, Nov, Dec at 750
        self.assertContains(r, 'Fee overdue')
        self.assertContains(r, '2 months overdue')
        self.assertContains(r, 'sv-fee-due')                            # Due pill on My fees in the menu
        for m in (date(2026, 10, 1), date(2026, 11, 1), date(2026, 12, 1)):
            self.pay(m)
        r = self.client.get(reverse('staff:dashboard'))
        self.assertNotContains(r, 'sd-fee-amt')
        self.assertNotContains(r, 'sv-fee-due')

    @mock.patch('django.utils.timezone.localdate', return_value=TODAY)
    def test_owner_dashboard_lists_who_owes(self, _today):
        self.client.force_login(self.hr)
        r = self.client.get(reverse('dashboard'))
        self.assertContains(r, 'Intern fees due')
        self.assertContains(r, 'Asha Nair')
        self.assertContains(r, '2 months overdue')
        for m in (date(2026, 10, 1), date(2026, 11, 1), date(2026, 12, 1)):
            self.pay(m)
        r = self.client.get(reverse('dashboard'))
        self.assertContains(r, 'Nobody owes a fee right now.')
