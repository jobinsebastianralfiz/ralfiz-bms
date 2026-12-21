"""Monthly internship fee: what each intern on a fee agreement has paid, month
by month, with a numbered receipt for every payment.

The fee and the start month come from the intern's accepted agreement
(Employee.agreed_agreement). Payments are kept apart from invoices and the
GST ledger: they are receipts to the intern, not tax invoices.
"""
import calendar
import secrets
import uuid
from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.db import models, transaction
from django.utils import timezone


def _token():
    return secrets.token_urlsafe(24)


def month_start(day):
    return day.replace(day=1)


def next_month(day):
    return date(day.year + (day.month == 12), day.month % 12 + 1, 1)


class InternFeePayment(models.Model):
    METHOD_CHOICES = [
        ('upi', 'UPI'),
        ('cash', 'Cash'),
        ('bank_transfer', 'Bank transfer'),
        ('other', 'Other'),
        ('waived', 'Waived (no payment due)'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    token = models.CharField(max_length=64, unique=True, default=_token,
                             help_text='Secret in the receipt link sent to the intern')
    receipt_number = models.CharField(max_length=30, unique=True, blank=True)
    employee = models.ForeignKey('employees.Employee', on_delete=models.PROTECT, related_name='fee_payments')
    agreement = models.ForeignKey('employees.AgreementRequest', on_delete=models.SET_NULL, null=True,
                                  blank=True, related_name='fee_payments')
    month = models.DateField(help_text='The fee month this pays for (first day of the month)')
    amount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0'))
    paid_on = models.DateField(default=timezone.localdate)
    method = models.CharField(max_length=15, choices=METHOD_CHOICES, default='upi')
    reference = models.CharField(max_length=100, blank=True, help_text='UPI / transaction reference')
    notes = models.CharField(max_length=300, blank=True)
    recorded_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-month', '-paid_on', '-created_at']
        indexes = [models.Index(fields=['employee', 'month'])]

    def __str__(self):
        return f'{self.receipt_number} {self.employee} {self.month:%b %Y}'

    @property
    def is_waived(self):
        return self.method == 'waived'

    @property
    def is_advance(self):
        """The first month's fee, paid before joining to confirm the slot."""
        joining = self.employee.joined_on
        return bool(not self.is_waived and joining and self.paid_on < joining and self.month == month_start(joining))

    def save(self, *args, **kwargs):
        self.month = month_start(self.month)
        if self.receipt_number:
            return super().save(*args, **kwargs)
        # Numbered per calendar year: RT/FEE/26/0001. The row lock keeps two
        # payments saved at the same moment from taking the same number.
        with transaction.atomic():
            prefix = f'RT/FEE/{str(self.paid_on.year)[-2:]}/'
            last = (InternFeePayment.objects.select_for_update().filter(receipt_number__startswith=prefix)
                    .order_by('-receipt_number').values_list('receipt_number', flat=True).first())
            try:
                nxt = int(last.rsplit('/', 1)[-1]) + 1 if last else 1
            except ValueError:
                nxt = 1
            self.receipt_number = f'{prefix}{nxt:04d}'
            return super().save(*args, **kwargs)

    def receipt_path(self):
        return f'/agreement/receipt/{self.token}/'

    def whatsapp_url(self, request=None):
        from urllib.parse import quote
        digits = self.employee.whatsapp_number
        link = request.build_absolute_uri(self.receipt_path()) if request else self.receipt_path()
        first = (self.employee.user.first_name or self.employee.full_name).split(' ')[0]
        if self.is_waived:
            body = f'Your internship fee for *{self.month:%B %Y}* has been waived.'
        else:
            amount = f'{self.amount:.2f}'.rstrip('0').rstrip('.')
            body = f'We have received *₹{amount}* towards your internship fee for *{self.month:%B %Y}*. Thank you!'
            if self.is_advance:
                body += f'\n\n✅ Your slot is confirmed. You join on *{self.employee.joined_on:%d %B %Y}*.'
        message = (f'Hi {first},\n\n{body}\n\n'
                   f'🧾 Receipt {self.receipt_number}:\n{link}\n\n- Team Ralfiz Technologies')
        base = f'https://wa.me/{digits}' if digits else 'https://wa.me/'
        return f'{base}?text={quote(message)}'


def move_advance(employee, old_joining, new_joining):
    """A booked student's joining date changed: the advance follows to the new joining month."""
    old, new = month_start(old_joining), month_start(new_joining)
    if old_joining <= timezone.localdate() or old == new:
        return 0
    FeePaymentProof.objects.filter(employee=employee, month=old).update(month=new)
    return InternFeePayment.objects.filter(employee=employee, month=old).update(month=new)


STATUS_LOOK = {  # key -> (label, colour)
    'paid': ('Paid', '#15803d'),
    'waived': ('Waived', '#64748b'),
    'part': ('Part paid', '#b45309'),
    'due': ('Due', '#2563eb'),
    'overdue': ('Overdue', '#dc2626'),
}


def fee_schedule(employee, today=None):
    """Month-by-month fee status for one person, newest month first.

    Months run from the month the fee agreement was accepted, or the joining
    month when that is later, to this month (or to the last payment, once the
    person is no longer active). Someone booked to join later owes the joining
    month's fee now, as the advance that confirms the slot ('booking' row). A month is
    Paid when its payments reach the fee, Part paid below that, Due while it is
    the current month and Overdue once it has passed. Returns None when the
    person has no fee agreement and no payments.
    """
    today = today or timezone.localdate()
    agreement = employee.agreed_agreement
    on_fee = bool(agreement and agreement.needs_payment)
    payments = list(employee.fee_payments.all())
    if not on_fee and not payments:
        return None

    joining = employee.joined_on
    booked = bool(joining and joining > today)
    fee = agreement.snapshot_fee if on_fee else None
    once = bool(on_fee and agreement.fee_once)
    by_month = {}
    for p in payments:
        by_month.setdefault(p.month, []).append(p)

    months = set(by_month)
    if once:
        # One payment for the whole internship: a single row for the joining
        # month, holding every payment made towards it.
        first = month_start(joining if joining and not employee.past_periods.exists()
                            else agreement.signed_date or today)
        towards = [p for p in payments if p.month >= first]
        by_month = {m: got for m, got in by_month.items() if m < first}
        if towards:
            by_month[first] = towards
        months = set(by_month)
        if employee.status == 'active':
            months.add(first)
    elif on_fee:
        signed = (timezone.localtime(agreement.responded_at).date() if agreement.responded_at
                  else agreement.signed_date or employee.joining_date or today)
        first = month_start(signed)
        # Not for someone who rejoined: their agreement may cover the earlier period too.
        if joining and month_start(joining) > first and not employee.past_periods.exists():
            first = month_start(joining)
        last = max(month_start(today), first) if booked else month_start(today)
        if agreement.fee_from_joining and joining and not booked and not employee.past_periods.exists():
            # Joined on the 5th: May's fee starts on 5 May, not on the 1st.
            first = month_start(joining)
            starts = min(joining.day, calendar.monthrange(today.year, today.month)[1])
            if last > first and today.day < starts:
                last = month_start(last - timedelta(days=1))
        if employee.status != 'active':
            last = max(by_month) if by_month else first
        m = next_month(last) if booked and employee.status != 'active' else first  # a dropped booking owes nothing
        while m <= last:
            months.add(m)
            m = next_month(m)

    rows, paid_total, outstanding, overdue = [], Decimal('0'), Decimal('0'), 0
    this_month = month_start(today)
    # With a due day set (e.g. the 10th), this month's fee is overdue once that
    # day has passed; without one it stays Due until the month ends.
    due_day = agreement.fee_due_day if on_fee else None
    past_due_day = bool(due_day and today.day > due_day and not booked)
    for m in sorted(months, reverse=True):
        got = by_month.get(m, [])
        amount = sum((p.amount for p in got if not p.is_waived), Decimal('0'))
        paid_total += amount
        if any(p.is_waived for p in got):
            key = 'waived'
        elif fee is None:
            key = 'paid' if got else 'due'
        elif amount >= fee:
            key = 'paid'
        elif amount > 0:
            key = 'part'
        else:
            key = 'due' if m > this_month or (m == this_month and not past_due_day) else 'overdue'
        if fee is not None and key in ('part', 'due', 'overdue'):
            outstanding += fee - amount
            overdue += m < this_month or (m == this_month and past_due_day)
        label, colour = STATUS_LOOK[key]
        advance = booked and m == month_start(joining)
        if advance:
            label = {'paid': 'Advance paid', 'due': 'Advance due'}.get(key, label)
        rows.append({'month': m, 'status': key, 'label': label, 'colour': colour, 'paid': amount,
                     'balance': (fee - amount) if fee is not None and key in ('part', 'due', 'overdue') else None,
                     'payments': got, 'is_current': m == this_month})
    current = next((r for r in rows if r['is_current']), None)
    booking = next((r for r in rows if booked and r['month'] == month_start(joining)), None)
    return {'fee': fee, 'once': once, 'agreement': agreement if on_fee else None, 'rows': rows, 'paid_total': paid_total,
            'due_day': due_day,
            'due_date': this_month.replace(day=due_day) if due_day else None,
            'outstanding': outstanding, 'overdue_months': overdue, 'current': current, 'booking': booking}


def fee_proof_path(instance, filename):
    import os
    ext = os.path.splitext(filename)[1].lower()
    if ext not in ('.png', '.jpg', '.jpeg', '.webp', '.heic', '.pdf'):
        ext = '.jpg'
    return f'fee_proofs/{timezone.now():%Y/%m}/{uuid.uuid4().hex}{ext}'


def _private():
    from .enrolment_models import private_storage
    return private_storage()


class FeePaymentProof(models.Model):
    """An intern says "I paid": a payment screenshot from the staff portal.
    Staff check it against the bank, then Verify (which makes the numbered
    receipt) or Reject with a reason. The intern is told either way."""
    STATUS_CHOICES = [('pending', 'Waiting for verification'), ('verified', 'Verified'), ('rejected', 'Rejected')]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee = models.ForeignKey('employees.Employee', on_delete=models.CASCADE, related_name='fee_proofs')
    month = models.DateField(help_text='The fee month it pays for (first day of the month)')
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    paid_on = models.DateField(default=timezone.localdate)
    reference = models.CharField(max_length=100, blank=True, help_text='UPI / UTR number')
    screenshot = models.FileField(upload_to=fee_proof_path, storage=_private, max_length=200)
    note = models.CharField(max_length=300, blank=True)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default='pending')
    reject_reason = models.CharField(max_length=300, blank=True)
    payment = models.OneToOneField(InternFeePayment, on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name='proof')
    reviewed_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    reviewed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.employee} {self.month:%b %Y} ₹{self.amount} ({self.status})'

    def save(self, *args, **kwargs):
        self.month = month_start(self.month)
        return super().save(*args, **kwargs)

    @property
    def is_pdf(self):
        return self.screenshot.name.lower().endswith('.pdf')


def pending_proofs():
    return FeePaymentProof.objects.filter(status='pending').select_related('employee__user')
