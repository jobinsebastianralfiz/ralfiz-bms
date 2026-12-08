"""Monthly internship fee: what each intern on a fee agreement has paid, month
by month, with a numbered receipt for every payment.

The fee and the start month come from the intern's accepted agreement
(Employee.agreed_agreement). Payments are kept apart from invoices and the
GST ledger: they are receipts to the intern, not tax invoices.
"""
import secrets
import uuid
from datetime import date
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
        message = (f'Hi {first},\n\n{body}\n\n'
                   f'🧾 Receipt {self.receipt_number}:\n{link}\n\n- Team Ralfiz Technologies')
        base = f'https://wa.me/{digits}' if digits else 'https://wa.me/'
        return f'{base}?text={quote(message)}'


STATUS_LOOK = {  # key -> (label, colour)
    'paid': ('Paid', '#15803d'),
    'waived': ('Waived', '#64748b'),
    'part': ('Part paid', '#b45309'),
    'due': ('Due', '#2563eb'),
    'overdue': ('Overdue', '#dc2626'),
}


def fee_schedule(employee, today=None):
    """Month-by-month fee status for one person, newest month first.

    Months run from the month the fee agreement was accepted to this month
    (or to the last payment, once the person is no longer active). A month is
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

    fee = agreement.snapshot_fee if on_fee else None
    by_month = {}
    for p in payments:
        by_month.setdefault(p.month, []).append(p)

    months = set(by_month)
    if on_fee:
        signed = (timezone.localtime(agreement.responded_at).date() if agreement.responded_at
                  else agreement.signed_date or employee.joining_date or today)
        first = month_start(signed)
        last = month_start(today)
        if employee.status != 'active':
            last = max(by_month) if by_month else first
        m = first
        while m <= last:
            months.add(m)
            m = next_month(m)

    rows, paid_total, outstanding, overdue = [], Decimal('0'), Decimal('0'), 0
    this_month = month_start(today)
    # With a due day set (e.g. the 10th), this month's fee is overdue once that
    # day has passed; without one it stays Due until the month ends.
    due_day = agreement.fee_due_day if on_fee else None
    past_due_day = bool(due_day and today.day > due_day)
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
        rows.append({'month': m, 'status': key, 'label': label, 'colour': colour, 'paid': amount,
                     'balance': (fee - amount) if fee is not None and key in ('part', 'due', 'overdue') else None,
                     'payments': got, 'is_current': m == this_month})
    current = next((r for r in rows if r['is_current']), None)
    return {'fee': fee, 'agreement': agreement if on_fee else None, 'rows': rows, 'paid_total': paid_total,
            'due_day': due_day,
            'due_date': this_month.replace(day=due_day) if due_day else None,
            'outstanding': outstanding, 'overdue_months': overdue, 'current': current}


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
