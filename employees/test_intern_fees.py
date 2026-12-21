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


def _shot(name='paid.png'):
    import io
    from PIL import Image
    from django.core.files.uploadedfile import SimpleUploadedFile
    buf = io.BytesIO()
    Image.new('RGB', (30, 60), (0, 120, 0)).save(buf, 'PNG')
    return SimpleUploadedFile(name, buf.getvalue(), content_type='image/png')


class PaymentProofTests(Base):
    """The intern uploads a payment screenshot; staff verify (receipt) or reject; both sides are told."""

    def setUp(self):
        import tempfile
        from django.test import override_settings
        super().setUp()
        self._media = override_settings(MEDIA_ROOT=tempfile.mkdtemp())
        self._media.enable()
        self.addCleanup(self._media.disable)
        owner_user = User.objects.create_user('owner1', password='pw-123456')
        self.owner = Employee.objects.create(user=owner_user, employee_id='OWN9', role='owner', status='active',
                                             phone='9000000009')
        self.push = mock.patch('employees.utils.send_push_notification').start()
        self.addCleanup(mock.patch.stopall)

    def upload(self, **kw):
        data = {'month': '2026-10', 'amount': '750', 'paid_on': '2026-12-01', 'reference': 'UTR123',
                'screenshot': _shot()}
        data.update(kw)
        self.client.force_login(self.emp.user)
        return self.client.post(reverse('staff:fee_proof_upload'), data)

    @mock.patch('django.utils.timezone.localdate', return_value=TODAY)
    def test_upload_tells_owners_and_home_waits(self, _today):
        from employees.fee_models import FeePaymentProof
        from employees.models import Notification
        self.client.force_login(self.emp.user)
        page = self.client.get(reverse('staff:fee_list'))
        self.assertContains(page, 'Send for verification')
        self.assertContains(page, 'value="2026-10" selected')            # oldest unpaid month first
        self.assertEqual(self.upload(screenshot='').status_code, 302)
        self.assertFalse(FeePaymentProof.objects.exists())               # no screenshot, nothing saved
        self.upload()
        proof = FeePaymentProof.objects.get()
        self.assertEqual((proof.month, proof.amount, proof.status), (date(2026, 10, 1), Decimal('750'), 'pending'))
        n = Notification.objects.get(employee=self.owner)
        self.assertEqual(n.data['kind'], 'fee_proof')
        self.assertIn('Asha Nair paid', n.title)
        self.push.assert_called()
        # Only part of what is owed (2,250) is covered: still asked to pay, with a note.
        home = self.client.get(reverse('staff:dashboard'))
        self.assertContains(home, 'is being checked')
        self.assertContains(home, "I've paid: upload")
        # Screenshots covering everything: the banner switches to "checking".
        self.upload(month='2026-11', amount='1500')
        home = self.client.get(reverse('staff:dashboard'))
        self.assertContains(home, 'Checking your payment')
        self.assertNotContains(home, 'Fee overdue')

    @mock.patch('django.utils.timezone.localdate', return_value=TODAY)
    def test_staff_verify_makes_receipt_and_tells_intern(self, _today):
        from employees.fee_models import FeePaymentProof
        from employees.models import Notification
        self.upload()
        proof = FeePaymentProof.objects.get()
        self.client.force_login(self.hr)
        page = self.client.get(reverse('emp_employee_detail', args=[self.emp.pk]))
        self.assertContains(page, 'Payment screenshot to verify')
        self.assertContains(page, 'ref <b>UTR123</b>')
        self.assertContains(self.client.get(reverse('fee_overview')), 'Payment screenshots to verify')
        self.assertContains(self.client.get(reverse('dashboard')), '1 payment screenshot to verify')
        shot = self.client.get(reverse('fee_proof_file', args=[proof.pk]))
        self.assertEqual(b''.join(shot.streaming_content)[:4], b'\x89PNG')

        r = self.client.post(reverse('fee_proof_verify', args=[proof.pk]), {'amount': '750'})
        payment = InternFeePayment.objects.get()
        self.assertIn(f'receipt={payment.pk}', r['Location'])
        self.assertEqual((payment.month, payment.amount, payment.reference, payment.recorded_by),
                         (date(2026, 10, 1), Decimal('750'), 'UTR123', self.hr))
        proof.refresh_from_db()
        self.assertEqual((proof.status, proof.payment), ('verified', payment))
        n = Notification.objects.get(employee=self.emp, data__kind='fee_receipt')
        self.assertIn(payment.receipt_number, n.body)
        # The intern sees it on Home and in My fees.
        self.client.force_login(self.emp.user)
        home = self.client.get(reverse('staff:dashboard'))
        self.assertContains(home, 'Payment verified')
        self.assertContains(home, f'Download receipt {payment.receipt_number}')
        self.assertContains(self.client.get(reverse('staff:fee_list')), f'Receipt {payment.receipt_number}')
        # Verifying twice does nothing more.
        self.client.force_login(self.hr)
        self.client.post(reverse('fee_proof_verify', args=[proof.pk]))
        self.assertEqual(InternFeePayment.objects.count(), 1)

    @mock.patch('django.utils.timezone.localdate', return_value=TODAY)
    def test_reject_tells_intern_why(self, _today):
        from employees.fee_models import FeePaymentProof
        self.upload()
        proof = FeePaymentProof.objects.get()
        self.client.force_login(self.hr)
        self.client.post(reverse('fee_proof_reject', args=[proof.pk]), {'reason': 'Not in the bank yet.'})
        proof.refresh_from_db()
        self.assertEqual((proof.status, proof.reject_reason), ('rejected', 'Not in the bank yet.'))
        self.assertFalse(InternFeePayment.objects.exists())
        self.client.force_login(self.emp.user)
        home = self.client.get(reverse('staff:dashboard'))
        self.assertContains(home, 'Payment not verified')
        self.assertContains(home, 'Not in the bank yet.')
        self.assertContains(home, 'Upload again')

    def test_interns_cannot_open_the_hr_side(self):
        from employees.fee_models import FeePaymentProof
        self.upload()
        proof = FeePaymentProof.objects.get()
        self.client.force_login(self.emp.user)
        r = self.client.post(reverse('fee_proof_verify', args=[proof.pk]))
        self.assertNotEqual(r.status_code, 200)
        proof.refresh_from_db()
        self.assertEqual(proof.status, 'pending')


class ProofReadByClaudeTests(PaymentProofTests):
    """Staff press "Read with Claude": the screenshot goes to the API, the reply fills the form + flags mismatches."""

    def fake_claude(self, **found):
        import json
        reply = {'amount': '750', 'paid_on': '2026-12-01', 'paid_time': '10:15', 'reference': 'UTR123',
                 'status': 'success', 'payee_name': 'Ralfiz', 'payee_upi': '', 'payer_name': 'Asha Nair',
                 'payer_upi': 'asha@okaxis', 'app': 'Google Pay', 'doubts': []}
        reply.update(found)
        resp = mock.Mock(stop_reason='end_turn', content=[mock.Mock(type='text', text=json.dumps(reply))])
        client = mock.Mock()
        client.beta.messages.create.return_value = resp
        p = mock.patch('employees.fee_proof_ai.anthropic.Anthropic', return_value=client)
        p.start()
        mock.patch('core.ai_keys.anthropic_api_key', return_value='sk-test').start()
        return client

    def read(self):
        from employees.fee_models import FeePaymentProof
        proof = FeePaymentProof.objects.get()
        self.client.force_login(self.hr)
        return self.client.post(reverse('fee_proof_read', args=[proof.pk])).json()

    @mock.patch('django.utils.timezone.localdate', return_value=TODAY)
    def test_matching_screenshot_is_ok(self, _today):
        self.upload()
        client = self.fake_claude()
        d = self.read()
        self.assertTrue(d['ok'], d['warnings'])
        self.assertEqual(d['fill'], {'amount': '750', 'paid_on': '2026-12-01', 'reference': 'UTR123'})
        content = client.beta.messages.create.call_args.kwargs['messages'][0]['content']
        self.assertEqual(content[0]['type'], 'image')
        self.assertEqual(content[0]['source']['media_type'], 'image/png')

    @mock.patch('django.utils.timezone.localdate', return_value=TODAY)
    def test_mismatches_are_flagged(self, _today):
        self.upload(reference='')
        self.pay(date(2026, 9, 1), reference='999888777666')
        self.fake_claude(amount='500', paid_on='2026-11-28', reference='999888777666', status='pending',
                         doubts=['The amount font looks different.'])
        d = self.read()
        self.assertFalse(d['ok'])
        text = ' '.join(d['warnings'])
        for bit in ('pending', '₹750 but the screenshot shows ₹500', 'Less than the monthly fee',
                    'says 28 Nov 2026', 'already used', 'Claude: The amount font'):
            self.assertIn(bit, text)
        self.assertEqual(d['fill']['reference'], '999888777666')

    def test_no_key_is_a_plain_error(self):
        self.upload()
        mock.patch('core.ai_keys.anthropic_api_key', return_value='').start()
        d = self.read()
        self.assertIn('Settings > AI', d['error'])

    @mock.patch('django.utils.timezone.localdate', return_value=TODAY)
    def test_verify_uses_the_corrected_date_and_reference(self, _today):
        from employees.fee_models import FeePaymentProof
        self.upload(reference='')
        proof = FeePaymentProof.objects.get()
        self.client.force_login(self.hr)
        page = self.client.get(reverse('emp_employee_detail', args=[self.emp.pk]))
        self.assertContains(page, 'Read with Claude')
        self.client.post(reverse('fee_proof_verify', args=[proof.pk]),
                         {'amount': '750', 'paid_on': '2026-11-30', 'reference': '412345678901'})
        p = InternFeePayment.objects.get()
        self.assertEqual((p.paid_on, p.reference), (date(2026, 11, 30), '412345678901'))

    def test_interns_cannot_read(self):
        from employees.fee_models import FeePaymentProof
        self.upload()
        client = self.fake_claude()
        self.client.force_login(self.emp.user)
        r = self.client.post(reverse('fee_proof_read', args=[FeePaymentProof.objects.get().pk]))
        self.assertNotEqual(r.status_code, 200)
        client.beta.messages.create.assert_not_called()


@mock.patch('django.utils.timezone.localdate', return_value=TODAY)
class BookingTests(Base):
    """Slot booked now with one month's fee in advance, joining on a later day."""
    def setUp(self):
        super().setUp()
        Employee.objects.filter(pk=self.emp.pk).update(joining_date=date(2027, 2, 1))
        self.emp = Employee.objects.get(pk=self.emp.pk)
        self.client.force_login(self.hr)

    def months(self, today=TODAY):
        s = fee_schedule(Employee.objects.get(pk=self.emp.pk), today)
        return s, [(r['month'], r['status']) for r in s['rows']]

    def test_only_the_joining_month_is_owed_until_they_join(self, _t):
        s, rows = self.months()
        self.assertEqual(rows, [(date(2027, 2, 1), 'due')])  # signed in October: no Oct, Nov, Dec
        self.assertEqual((s['outstanding'], s['overdue_months'], s['booking']['label']), (Decimal('750'), 0, 'Advance due'))

    def test_advance_covers_the_first_month(self, _t):
        p = self.pay(date(2027, 2, 1), paid_on=TODAY)
        s, rows = self.months()
        self.assertEqual((rows, s['outstanding'], s['booking']['label']), ([(date(2027, 2, 1), 'paid')], 0, 'Advance paid'))
        self.assertTrue(p.is_advance)
        self.assertContains(self.client.get(reverse('fee_receipt', args=[p.token])), 'paid in advance to confirm the slot')
        _, rows = self.months(date(2027, 3, 5))
        self.assertEqual(rows, [(date(2027, 3, 1), 'due'), (date(2027, 2, 1), 'paid')])

    def test_joining_later_this_month_is_not_overdue(self, _t):
        Employee.objects.filter(pk=self.emp.pk).update(joining_date=date(2026, 12, 28))
        AgreementRequest.objects.update(fee_due_day=1)
        s, rows = self.months()
        self.assertEqual((rows, s['overdue_months']), ([(date(2026, 12, 1), 'due')], 0))

    def test_dropped_booking_owes_nothing(self, _t):
        Employee.objects.filter(pk=self.emp.pk).update(status='inactive')
        self.assertEqual(self.months()[0]['outstanding'], 0)

    def test_rejoined_person_keeps_earlier_months(self, _t):
        from employees.rejoin import EmploymentPeriod
        EmploymentPeriod.objects.create(employee=self.emp, employment_type='intern', started_on=date(2026, 9, 1))
        self.assertIn((date(2026, 10, 1), 'overdue'), self.months()[1])

    def test_advance_follows_a_changed_joining_date(self, _t):
        self.pay(date(2027, 2, 1), paid_on=TODAY)
        self.client.post(reverse('emp_employee_detail', args=[self.emp.pk]), {'action': 'edit_info', 'joining_date': '2027-03-01'})
        self.assertEqual(self.months()[1], [(date(2027, 3, 1), 'paid')])

    def summer(self, **changes):
        t = AgreementTemplate.objects.get(agreement_type='summer_internship')
        doc = t.build_snapshot(Decimal('750'), money_mode='fee')
        AgreementRequest.objects.update(snapshot_json={**doc, **changes})

    def test_summer_fee_months_run_from_the_joining_date(self, _t):
        self.summer()
        Employee.objects.filter(pk=self.emp.pk).update(joining_date=date(2027, 1, 31))
        paid, feb, mar = (date(2027, m, 1) for m in (1, 2, 3))
        self.pay(paid, paid_on=TODAY)
        self.assertEqual(self.months()[1], [(paid, 'paid')])
        self.assertEqual(self.months(date(2027, 2, 27))[1], [(paid, 'paid')])  # still the first month
        self.assertEqual(self.months(date(2027, 2, 28))[1], [(feb, 'due'), (paid, 'paid')])  # no 31st: last day
        self.assertEqual(self.months(date(2027, 3, 30))[1], [(feb, 'overdue'), (paid, 'paid')])
        self.assertEqual(self.months(date(2027, 3, 31))[1][0], (mar, 'due'))

    def test_summer_fee_counts_the_first_month_when_signed_late(self, _t):
        self.summer()
        Employee.objects.filter(pk=self.emp.pk).update(joining_date=date(2026, 9, 20))  # signed 3 October
        self.assertEqual([m.month for m, _ in self.months(date(2026, 10, 10))[1]], [9])

    def test_one_time_fee_is_never_charged_again(self, _t):
        self.summer(fee_once=True)
        self.assertEqual(self.months()[1], [(date(2027, 2, 1), 'due')])
        s, rows = self.months(date(2027, 4, 5))  # still unpaid two months later: one fee, not three
        self.assertEqual((rows, s['outstanding']), ([(date(2027, 2, 1), 'overdue')], Decimal('750')))
        self.pay(date(2027, 2, 1), amount=Decimal('500'), paid_on=TODAY)
        self.pay(date(2027, 3, 1), amount=Decimal('250'), paid_on=date(2027, 3, 2))  # the rest, a month later
        s, rows = self.months(date(2027, 4, 5))
        self.assertEqual((rows, s['outstanding'], s['paid_total']), ([(date(2027, 2, 1), 'paid')], 0, Decimal('750')))

    def test_one_time_fee_dropped_booking_and_pages(self, _t):
        self.summer(fee_once=True)
        self.assertContains(self.client.get(reverse('emp_employee_detail', args=[self.emp.pk])), '750 one-time')
        self.assertContains(self.client.get(reverse('fee_overview')), 'one-time')
        a = AgreementRequest.objects.first()
        self.assertContains(self.client.get(a.payment_path()), 'one-time')
        from urllib.parse import unquote
        if a.employee.phone:
            self.assertNotIn('month', unquote(a.payment_whatsapp_url()))
        p = self.pay(date(2027, 2, 1), paid_on=TODAY)
        InternFeePayment.objects.filter(pk=p.pk).update(agreement=a)
        page = self.client.get(reverse('fee_receipt', args=[p.token]))
        self.assertContains(page, 'one-time internship fee')
        self.assertNotContains(page, 'first month')
        InternFeePayment.objects.all().delete()
        Employee.objects.filter(pk=self.emp.pk).update(status='inactive')
        self.assertEqual(self.months()[0]['outstanding'], 0)

    def test_pages(self, _t):
        self.assertContains(self.client.get(reverse('fee_overview')), 'Advance due')
        from employees.daily_report_api import AdminDailyReportMissingView  # noqa: F401
        self.assertNotIn(self.emp, self.client.get(reverse('emp_daily_report_list')).context['missing_today'])
        self.client.force_login(self.emp.user)
        home = self.client.get(reverse('staff:dashboard'))
        self.assertContains(home, 'You join on 1 February 2027')
        self.assertContains(home, 'Advance fee for February 2027')

    def test_enrolment_page_records_the_advance(self, _t):
        from employees.models import InternEnrolment
        e = InternEnrolment.objects.create(invite_name='Asha', full_name='Asha Nair', status='approved', employee=self.emp)
        url = reverse('enrolment_detail', args=[e.pk])
        self.assertContains(self.client.get(url), 'Save advance + make receipt')
        self.client.post(reverse('fee_record', args=[self.emp.pk]), {'month': '2027-02', 'amount': '750', 'paid_on': '2026-12-02'})
        self.assertContains(self.client.get(url), 'Advance paid')
        self.assertContains(self.client.get(reverse('enrolment_list')), 'Joins 1 Feb 2027')
