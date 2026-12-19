"""Business partners: companies Ralfiz runs joint projects with.

Not the same thing as core.Partner, which is a capital partner (an owner of
Ralfiz). A business partner brings or shares a project, the profit is split
by an agreed ratio (50/50, 60/40...), and everything is kept in the
partner's currency (SAR by default), apart from the INR/GST books.

The money on a joint project is a small ledger:

    client pays Ralfiz        client pays partner
    Ralfiz pays partner       partner pays Ralfiz      (share settlements)
    expenses, paid by either side, come off the top before the split

From that, `JointProject.money()` works out each side's share and who owes
whom right now.
"""
import os
import uuid
from decimal import ROUND_HALF_UP, Decimal

from django.contrib.auth.models import User
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q
from django.db.models.signals import post_delete
from django.dispatch import receiver
from django.utils import timezone

from core.fields import EncryptedTextField
from core.models import _private_storage

ZERO = Decimal('0')
HUNDRED = Decimal('100')

CURRENCY_CHOICES = [
    ('SAR', 'SAR - Saudi Riyal'),
    ('AED', 'AED - UAE Dirham'),
    ('QAR', 'QAR - Qatari Riyal'),
    ('KWD', 'KWD - Kuwaiti Dinar'),
    ('OMR', 'OMR - Omani Rial'),
    ('BHD', 'BHD - Bahraini Dinar'),
    ('USD', 'USD - US Dollar'),
    ('INR', 'INR - Indian Rupee'),
]

PERCENT = [MinValueValidator(ZERO), MaxValueValidator(HUNDRED)]


def _file_path(instance, filename):
    project_id = getattr(instance, 'project_id', None) or 'misc'
    kind = instance.__class__.__name__.lower()
    return f'bizpartners/{project_id}/{kind}/{uuid.uuid4().hex[:8]}_{os.path.basename(filename)}'


class BusinessPartner(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.OneToOneField(
        User, on_delete=models.SET_NULL, null=True, blank=True, related_name='business_partner_profile',
        help_text='Login for the partner portal at /partner/.')
    name = models.CharField(max_length=255, help_text='Contact person')
    company_name = models.CharField(max_length=255, blank=True)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=30, blank=True)
    whatsapp = models.CharField(max_length=30, blank=True)
    country = models.CharField(max_length=80, default='Saudi Arabia', blank=True)
    city = models.CharField(max_length=80, blank=True)
    address = models.TextField(blank=True)
    tax_number = models.CharField(max_length=40, blank=True, verbose_name='VAT / CR number')
    currency = models.CharField(max_length=3, choices=CURRENCY_CHOICES, default='SAR')
    default_partner_share = models.DecimalField(
        max_digits=5, decimal_places=2, default=Decimal('50'), validators=PERCENT,
        verbose_name="Partner's default profit share %",
        help_text='Pre-filled on each new joint project. 50 = 50/50, 40 = Ralfiz 60 / partner 40.')
    notes = models.TextField(blank=True, help_text='Internal. The partner never sees this.')
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-is_active', 'company_name', 'name']

    def __str__(self):
        return self.company_name or self.name

    @property
    def display_name(self):
        return self.company_name or self.name

    @property
    def default_ralfiz_share(self):
        return HUNDRED - self.default_partner_share

    def totals(self, projects=None):
        """Sum of money() across this partner's projects (cancelled ones left out unless work done is charged)."""
        if projects is None:
            projects = JointProject.billable(self.projects.all()).prefetch_related('payments', 'expenses')
        keys = ('contract_value', 'received', 'pending_from_client', 'expenses', 'profit',
                'partner_share', 'ralfiz_share', 'paid_to_partner', 'paid_to_ralfiz',
                'due_to_partner', 'projected_partner_share',
                'fixed_agreed', 'fixed_due', 'fixed_paid', 'fixed_balance', 'amc_due', 'server_due',
                'split_contract_value')
        out = {k: ZERO for k in keys}
        out.update(projects=0, split_projects=0, fixed_projects=0)
        for p in projects:
            m = p.money()
            out['projects'] += 1
            out['fixed_projects' if m['is_fixed'] else 'split_projects'] += 1
            for k in keys:
                out[k] += m[k]
        out['only_fixed'] = bool(out['fixed_projects'] and not out['split_projects'])
        out['mixed'] = bool(out['fixed_projects'] and out['split_projects'])
        return out


class LinkedLogin:
    """A login from the linked BMS project, shaped like a JointCredential for _access.html."""
    linked = True

    def __init__(self, kind, name, url, username, password, notes, shared_with_partner):
        self.kind_label, self.name, self.url, self.username = kind, name, url, username
        self.password, self.notes, self.shared_with_partner = password, notes, shared_with_partner

    def get_kind_display(self):
        return self.kind_label


class JointProject(models.Model):
    STATUS_CHOICES = [
        ('lead', 'Lead'),
        ('quoted', 'Quoted'),
        ('confirmed', 'Confirmed'),
        ('in_progress', 'In Progress'),
        ('review', 'Review / Testing'),
        ('completed', 'Completed'),
        ('on_hold', 'On Hold'),
        ('cancelled', 'Cancelled'),
    ]
    ACTIVE = ('confirmed', 'in_progress', 'review')
    DEAL_CHOICES = [
        ('fixed', 'Fixed amount for Ralfiz'),
        ('split', 'Profit split'),
    ]
    CYCLE_CHOICES = [
        ('monthly', 'Monthly'),
        ('quarterly', 'Quarterly'),
        ('half_yearly', 'Half-yearly'),
        ('yearly', 'Yearly'),
    ]
    CYCLE_MONTHS = {'monthly': 1, 'quarterly': 3, 'half_yearly': 6, 'yearly': 12}

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    partner = models.ForeignKey(BusinessPartner, on_delete=models.CASCADE, related_name='projects')
    title = models.CharField(max_length=255)
    client_name = models.CharField(max_length=255, blank=True, help_text='End client the work is for.')
    description = models.TextField(blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='lead')
    progress = models.PositiveSmallIntegerField(default=0, validators=[MaxValueValidator(100)],
                                                help_text='0-100, shown to the partner.')
    deal_type = models.CharField(
        max_length=10, choices=DEAL_CHOICES, default='split', verbose_name='How Ralfiz earns',
        help_text='Fixed: the partner pays Ralfiz an agreed amount, whatever they charge the client. '
                  'Split: client money minus expenses is shared by the percentages.')
    contract_value = models.DecimalField(
        max_digits=14, decimal_places=2, default=ZERO, verbose_name='Amount',
        help_text="Fixed deal: Ralfiz's agreed amount. Split deal: what the end client pays in total.")
    # Recurring charges, fixed deals only. Amount 0 = not opted.
    amc_amount = models.DecimalField(max_digits=14, decimal_places=2, default=ZERO, verbose_name='AMC amount',
                                     help_text='Per cycle. Leave 0 if there is no AMC.')
    amc_cycle = models.CharField(max_length=12, choices=CYCLE_CHOICES, default='yearly', verbose_name='AMC cycle')
    amc_start_date = models.DateField(null=True, blank=True, verbose_name='AMC starts',
                                      help_text='The first AMC period starts (and is due) on this date.')
    server_amount = models.DecimalField(max_digits=14, decimal_places=2, default=ZERO,
                                        verbose_name='Server charges',
                                        help_text='Per cycle. Leave 0 if they did not opt for our server.')
    server_cycle = models.CharField(max_length=12, choices=CYCLE_CHOICES, default='yearly',
                                    verbose_name='Server cycle')
    server_start_date = models.DateField(null=True, blank=True, verbose_name='Server starts')
    recurring_end_date = models.DateField(null=True, blank=True, verbose_name='AMC / server end',
                                          help_text='Optional. No new periods fall due after this date.')
    partner_share_percent = models.DecimalField(
        max_digits=5, decimal_places=2, default=Decimal('50'), validators=PERCENT,
        verbose_name="Partner's profit share %")
    # The client cancelled after work had started: the price drops to what the work done is worth.
    cancel_amount = models.DecimalField(
        max_digits=14, decimal_places=2, null=True, blank=True, validators=[MinValueValidator(ZERO)],
        verbose_name='Amount after cancellation',
        help_text='Only for a Cancelled project where work was already done: what is still charged. '
                  'The original Amount stays on record and the partner sees both. Blank = nothing charged.')
    cancel_reason = models.TextField(blank=True, verbose_name='Why the amount changed',
                                     help_text='Shown to the partner, e.g. "Client cancelled after the design and login screens."')
    cancelled_on = models.DateField(null=True, blank=True, verbose_name='Cancelled on')
    cancel_note = models.TextField(
        blank=True, verbose_name='Our message to the partner',
        help_text='Shown to the partner under the amounts. Blank = our standard note.')
    ask_offer = models.BooleanField(
        default=False, verbose_name='Ask the partner what amount they can offer',
        help_text='The partner gets a box to type an amount and a note. You decide the final amount here.')
    offer_amount = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True,
                                       validators=[MinValueValidator(ZERO)])
    offer_note = models.TextField(blank=True)
    offered_at = models.DateTimeField(null=True, blank=True)
    start_date = models.DateField(null=True, blank=True)
    deadline = models.DateField(null=True, blank=True)
    completed_date = models.DateField(null=True, blank=True)
    linked_project = models.ForeignKey(
        'core.Project', on_delete=models.SET_NULL, null=True, blank=True, related_name='joint_ventures',
        help_text='Optional: the internal BMS project where the team does the work.')
    repo_url = models.URLField(blank=True, verbose_name='Code repository (GitHub)',
                               help_text='Link to the code, e.g. https://github.com/ralfiz/nous-web. The partner sees it.')
    live_url = models.URLField(blank=True, verbose_name='Live site / app link', help_text='The partner sees it.')
    notes = models.TextField(blank=True, help_text='Shown to the partner.')
    internal_notes = models.TextField(blank=True, help_text='Internal. The partner never sees this.')
    requested_by_partner = models.BooleanField(default=False, editable=False,
                                               help_text='The partner asked for it from their portal.')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return self.title

    @property
    def currency(self):
        return self.partner.currency

    @property
    def open_issue_count(self):
        return self.issues.filter(is_done=False).count()

    @property
    def ralfiz_share_percent(self):
        return HUNDRED - self.partner_share_percent

    @property
    def ratio_label(self):
        def fmt(d):
            return f'{d.normalize():f}'
        return f'{fmt(self.ralfiz_share_percent)} / {fmt(self.partner_share_percent)}'

    @property
    def is_overdue(self):
        return bool(self.deadline and self.status not in ('completed', 'cancelled')
                    and timezone.localdate() > self.deadline)

    @property
    def is_fixed(self):
        return self.deal_type == 'fixed'

    @property
    def code_repo_url(self):
        """Own GitHub link, else the linked BMS project's."""
        return self.repo_url or (self.linked_project.github_repo if self.linked_project_id else '')

    @property
    def site_url(self):
        """Own live link, else the linked BMS project's."""
        return self.live_url or (self.linked_project.live_url if self.linked_project_id else '')

    def access_list(self, for_partner):
        """Logins for the Access tab: this project's own, then the active logins saved on the
        linked BMS project (read-only here, edited on that project). Dev/test logins
        (is_temporary) stay with the team and never reach the partner."""
        own = list(self.credentials.filter(shared_with_partner=True) if for_partner else self.credentials.all())
        if not self.linked_project_id:
            return own
        linked = self.linked_project.credentials.filter(is_active=True)
        if for_partner:
            linked = linked.filter(is_temporary=False)
        for c in linked.order_by('credential_type', 'name'):
            host = c.url or c.ip_address or ''
            if c.ip_address and c.port:
                host = f'{c.ip_address}:{c.port}'
            notes = '\n'.join(x for x in [c.provider and f'Provider: {c.provider}', c.notes] if x)
            own.append(LinkedLogin(c.get_credential_type_display(), c.name, host, c.username, c.password,
                                   notes, not c.is_temporary))
        return own

    @property
    def is_cancelled(self):
        return self.status == 'cancelled'

    DEFAULT_CANCEL_NOTE = (
        'We are truly disappointed to hear that this project will not go ahead. Thank you for the trust '
        'you placed in us and for the chance to work on it.\n\n'
        'The code base built so far is kept safely with us. If the client changes their mind, or you need '
        'anything picked up later, we can carry on from where we stopped. For any further help, just send '
        'us a message here.\n\n'
        'We wish you and your client all the very best.')

    @property
    def cancel_message(self):
        return self.cancel_note.strip() or self.DEFAULT_CANCEL_NOTE

    @property
    def wants_offer(self):
        """The partner is asked to name an amount for the work done."""
        return self.is_cancelled and self.ask_offer

    @property
    def has_cancel_charge(self):
        """Cancelled, but work done before that is still charged."""
        return self.is_cancelled and self.cancel_amount is not None

    @property
    def counts_for_money(self):
        """Totals leave a cancelled project out, unless it still has a charge for work done."""
        return not self.is_cancelled or self.has_cancel_charge

    @classmethod
    def billable(cls, qs=None):
        qs = cls.objects.all() if qs is None else qs
        return qs.filter(~Q(status='cancelled') | Q(cancel_amount__isnull=False))

    @property
    def agreed_amount(self):
        """The amount now in force: the reduced one after a cancellation, else the original."""
        return self.cancel_amount if self.has_cancel_charge else self.contract_value

    def _cancel_facts(self):
        return {'is_cancelled': self.is_cancelled, 'has_cancel_charge': self.has_cancel_charge,
                'original_amount': self.contract_value,
                'cancel_cut': self.contract_value - self.cancel_amount if self.has_cancel_charge else ZERO}

    @property
    def is_confirmed(self):
        """Lead and Quoted projects are not agreed yet, so nothing is owed on them."""
        return self.status not in ('lead', 'quoted')

    def periods_due(self, start, cycle, today=None):
        """How many billing periods have started by today (each is due when it starts)."""
        today = today or timezone.localdate()
        if self.recurring_end_date and self.recurring_end_date < today:
            today = self.recurring_end_date
        if not start or today < start:
            return 0
        months = (today.year - start.year) * 12 + today.month - start.month - (1 if today.day < start.day else 0)
        return months // self.CYCLE_MONTHS.get(cycle, 12) + 1

    @staticmethod
    def add_months(d, months):
        import calendar
        y, m = divmod(d.month - 1 + months, 12)
        y, m = d.year + y, m + 1
        return d.replace(year=y, month=m, day=min(d.day, calendar.monthrange(y, m)[1]))

    def next_charge_date(self, start, cycle, today=None):
        """When the next AMC/server period starts (and falls due), or None if it has ended."""
        today = today or timezone.localdate()
        if not start:
            return None
        n = self.periods_due(start, cycle, today)
        nxt = self.add_months(start, n * self.CYCLE_MONTHS.get(cycle, 12))
        if self.recurring_end_date and nxt > self.recurring_end_date:
            return None
        return nxt

    def recurring_lines(self):
        """AMC and server charges due so far, one dict each (only the opted ones)."""
        lines = []
        for key, label, amount, cycle, start in (
                ('amc', 'AMC', self.amc_amount, self.amc_cycle, self.amc_start_date),
                ('server', 'Server charges', self.server_amount, self.server_cycle, self.server_start_date)):
            if amount and amount > 0:
                n = self.periods_due(start, cycle)
                lines.append({'key': key, 'label': label, 'amount': amount, 'cycle': cycle,
                              'cycle_label': dict(self.CYCLE_CHOICES).get(cycle, cycle), 'start': start,
                              'periods': n, 'due': amount * n, 'next': self.next_charge_date(start, cycle)})
        return lines

    def _fixed_money(self, pays_by_purpose, pays):
        lines = self.recurring_lines()
        amc_due = sum((l['due'] for l in lines if l['key'] == 'amc'), ZERO)
        server_due = sum((l['due'] for l in lines if l['key'] == 'server'), ZERO)
        # Money that reached Ralfiz, from the partner or straight from the client.
        paid = pays['partner_to_ralfiz'] + pays['client_to_ralfiz'] - pays['ralfiz_to_partner']
        if not self.is_confirmed or self.is_cancelled:  # nothing recurring runs on a cancelled project
            amc_due = server_due = ZERO
            for l in lines:
                l['due'] = ZERO
            if self.is_cancelled:
                lines = []
        agreed = self.agreed_amount if self.counts_for_money else ZERO
        due = (agreed if self.is_confirmed else ZERO) + amc_due + server_due
        for l in lines:
            l['paid'] = pays_by_purpose.get(l['key'], ZERO)
        out = {k: ZERO for k in (
            'received', 'received_by_ralfiz', 'received_by_partner', 'pending_from_client', 'expenses',
            'expenses_ralfiz', 'expenses_partner', 'profit', 'partner_share', 'ralfiz_share',
            'paid_to_partner', 'paid_to_ralfiz', 'projected_profit', 'projected_partner_share',
            'projected_ralfiz_share')}
        out.update({
            'is_fixed': True,
            'is_confirmed': self.is_confirmed,
            **self._cancel_facts(),
            'contract_value': agreed,
            'split_contract_value': ZERO,
            'fixed_agreed': agreed,
            'fixed_agreed_paid': pays_by_purpose.get('development', ZERO) + pays_by_purpose.get('other', ZERO),
            'amc_due': amc_due,
            'server_due': server_due,
            'recurring_due': amc_due + server_due,
            'fixed_due': due,
            'fixed_paid': paid,
            'fixed_balance': due - paid,
            'due_to_partner': paid - due,
            'recurring': lines,
            'collected_percent': int(min(paid / due * 100, 100)) if due > 0 else 0,
        })
        return out

    def money(self):
        """Each side's share and who owes whom, from what has actually come in.

        Profit = client money received - expenses. Each side gets its share of
        that profit plus back whatever it spent on expenses. Compare that with
        what each side is holding (what the client paid it, adjusted by the
        settlements between us) and the difference is the balance:
        due_to_partner > 0 means Ralfiz owes the partner, < 0 the other way.
        """
        pays = {k: ZERO for k, _ in JointPayment.KIND_CHOICES}
        by_purpose = {}
        for pay in self.payments.all():
            pays[pay.kind] += pay.amount
            sign = -1 if pay.kind == 'ralfiz_to_partner' else (0 if pay.kind == 'client_to_partner' else 1)
            by_purpose[pay.purpose] = by_purpose.get(pay.purpose, ZERO) + sign * pay.amount
        if self.is_fixed:
            return self._fixed_money(by_purpose, pays)
        exp_ralfiz = exp_partner = ZERO
        for e in self.expenses.all():
            if e.paid_by == 'partner':
                exp_partner += e.amount
            else:
                exp_ralfiz += e.amount

        pct = self.partner_share_percent / HUNDRED
        received = pays['client_to_ralfiz'] + pays['client_to_partner']
        expenses = exp_ralfiz + exp_partner
        profit = received - expenses
        partner_share = (profit * pct).quantize(Decimal('0.01'))
        ralfiz_share = profit - partner_share
        partner_entitled = partner_share + exp_partner
        partner_holds = pays['client_to_partner'] + pays['ralfiz_to_partner'] - pays['partner_to_ralfiz']
        value = self.agreed_amount if self.counts_for_money else ZERO
        projected_profit = value - expenses
        return {
            'is_fixed': False,
            'is_confirmed': self.is_confirmed,
            **self._cancel_facts(),
            'fixed_agreed': ZERO, 'fixed_due': ZERO, 'fixed_paid': ZERO, 'fixed_balance': ZERO,
            'amc_due': ZERO, 'server_due': ZERO, 'recurring': [], 'split_contract_value': value,
            'contract_value': value,
            'received': received,
            'received_by_ralfiz': pays['client_to_ralfiz'],
            'received_by_partner': pays['client_to_partner'],
            'pending_from_client': max(value - received, ZERO) if self.is_confirmed else ZERO,
            'expenses': expenses,
            'expenses_ralfiz': exp_ralfiz,
            'expenses_partner': exp_partner,
            'profit': profit,
            'partner_share': partner_share,
            'ralfiz_share': ralfiz_share,
            'paid_to_partner': pays['ralfiz_to_partner'],
            'paid_to_ralfiz': pays['partner_to_ralfiz'],
            'due_to_partner': partner_entitled - partner_holds,
            'projected_profit': projected_profit,
            'projected_partner_share': (projected_profit * pct).quantize(Decimal('0.01')),
            'projected_ralfiz_share': projected_profit - (projected_profit * pct).quantize(Decimal('0.01')),
            'collected_percent': int(min(received / value * 100, 100)) if value else 0,
        }


class JointQuote(models.Model):
    STATUS_CHOICES = [
        ('draft', 'Draft'),
        ('sent', 'Sent to client'),
        ('accepted', 'Accepted'),
        ('rejected', 'Rejected'),
        ('expired', 'Expired'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey(JointProject, on_delete=models.CASCADE, related_name='quotes')
    quote_number = models.CharField(max_length=30, blank=True)
    title = models.CharField(max_length=255)
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    quote_date = models.DateField(default=timezone.localdate)
    valid_until = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='draft')
    details = models.TextField(blank=True, help_text='Scope, line items, terms.')
    file = models.FileField(upload_to=_file_path, storage=_private_storage, max_length=300, blank=True,
                            help_text='Optional PDF of the quote.')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-quote_date', '-created_at']

    def __str__(self):
        return self.quote_number or self.title

    def save(self, *args, **kwargs):
        if not self.quote_number:
            n = JointQuote.objects.count() + 1
            while JointQuote.objects.filter(quote_number=f'JQ-{n:04d}').exists():
                n += 1
            self.quote_number = f'JQ-{n:04d}'
        super().save(*args, **kwargs)
        self._move_project_status()

    def _move_project_status(self):
        """Sending a quote marks a Lead project Quoted; an accepted quote confirms it.

        Only moves forward from Lead/Quoted, so a project already running is never pulled back.
        """
        project = self.project
        target = {'sent': 'quoted', 'accepted': 'confirmed'}.get(self.status)
        if not target or project.status not in ('lead', 'quoted') or project.status == target:
            return
        if target == 'quoted' and project.status != 'lead':
            return
        project.status = target
        project.save(update_fields=['status', 'updated_at'])


class ConvertedAmount(models.Model):
    """Money paid in one currency, booked in the project's currency.

    A client in India pays in INR, but the project and the split are in SAR.
    We keep what was actually paid (paid_amount in paid_currency) and the rate
    used, and `amount` holds the converted value in the project's currency,
    which is what every total and the profit split use.
    """
    amount = models.DecimalField(max_digits=14, decimal_places=2, validators=[MinValueValidator(Decimal('0.01'))],
                                 help_text="In the project's currency (converted).")
    paid_currency = models.CharField(max_length=3, choices=CURRENCY_CHOICES, blank=True,
                                     help_text='Currency the money actually moved in.')
    paid_amount = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    exchange_rate = models.DecimalField(
        max_digits=14, decimal_places=4, null=True, blank=True,
        help_text="How many of the paid currency make 1 of the project's currency, e.g. 23.45 (INR per SAR).")

    class Meta:
        abstract = True

    @property
    def is_converted(self):
        return bool(self.paid_currency and self.paid_amount is not None
                    and self.paid_currency != self.project.currency)


class JointInvoice(models.Model):
    """Ralfiz's own invoice to the partner, without GST.

    In the partner's currency and in its own PI series: it never touches the
    INR invoice books (core.Invoice) or their GST / no-GST numbering. It asks
    for money but does not change what is owed; money() still comes from the
    deal and the payments. A payment can be linked to the invoice it settles.

    With no project it is a combined invoice: one bill to the partner whose
    lines each name the joint project they are for, so one payment can settle
    work on several projects. Its payments are still booked per project.
    """
    PREFIX = 'PI-'
    STATUS_CHOICES = [
        ('draft', 'Draft (partner cannot see it)'),
        ('sent', 'Sent to partner'),
        ('cancelled', 'Cancelled'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    partner = models.ForeignKey(BusinessPartner, on_delete=models.CASCADE, related_name='invoices')
    project = models.ForeignKey(JointProject, on_delete=models.CASCADE, related_name='invoices', null=True, blank=True,
                                help_text='Blank for a combined invoice covering several projects.')
    invoice_number = models.CharField(max_length=30, unique=True, editable=False)
    title = models.CharField(max_length=255)
    issue_date = models.DateField(default=timezone.localdate)
    due_date = models.DateField(null=True, blank=True, help_text='Leave blank for "on receipt".')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='sent')
    discount = models.DecimalField(max_digits=14, decimal_places=2, default=ZERO,
                                   validators=[MinValueValidator(ZERO)])
    pay_details = models.TextField(
        blank=True, verbose_name='How to pay',
        help_text='Bank details printed on the invoice, e.g. account, IBAN, SWIFT. '
                  'Blank prints the no-GST account from Settings.')
    notes = models.TextField(blank=True, help_text='Printed on the invoice.')
    sent_at = models.DateTimeField(null=True, blank=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-issue_date', '-created_at']

    def __str__(self):
        return self.invoice_number

    @classmethod
    def next_number(cls):
        used = [int(n[len(cls.PREFIX):]) for n in cls.objects.values_list('invoice_number', flat=True)
                if n[len(cls.PREFIX):].isdigit()]
        return f'{cls.PREFIX}{max(used, default=0) + 1:04d}'

    @classmethod
    def touching(cls, projects):
        """Invoices for these projects: their own, and combined ones with a line for one of them."""
        return cls.objects.filter(Q(project__in=projects) | Q(project__isnull=True, items__project__in=projects)).distinct()

    @property
    def is_combined(self):
        return self.project_id is None

    @property
    def currency(self):
        return self.partner.currency

    @property
    def line_projects(self):
        """The projects a combined invoice bills, in line order."""
        if self.project_id:
            return [self.project]
        seen = {}
        for i in self.items.all():
            if i.project_id and i.project_id not in seen:
                seen[i.project_id] = i.project
        return list(seen.values())

    @property
    def project_label(self):
        if self.project_id:
            return self.project.title
        return ', '.join(p.title for p in self.line_projects) or 'Several projects'

    def billed_for(self, project):
        if self.project_id:
            return self.total if self.project_id == project.pk else ZERO
        return sum((i.amount for i in self.items.all() if i.project_id == project.pk), ZERO)

    def balance_for(self, project):
        """What is still to pay on this invoice for one project, never more than the invoice's balance."""
        if self.project_id:
            return self.balance if self.project_id == project.pk else ZERO
        paid = sum((p.amount for p in self.payments.all() if p.project_id == project.pk), ZERO)
        return min(self.balance, max(self.billed_for(project) - paid, ZERO))

    def save(self, *args, **kwargs):
        if not self.invoice_number:
            self.invoice_number = self.next_number()
        if self.project_id and not self.partner_id:
            self.partner_id = self.project.partner_id
        if self.status == 'sent' and not self.sent_at:
            self.sent_at = timezone.now()
        super().save(*args, **kwargs)

    @property
    def subtotal(self):
        return sum((i.amount for i in self.items.all()), ZERO)

    @property
    def total(self):
        return self.subtotal - self.discount

    @property
    def paid(self):
        return sum((p.amount for p in self.payments.all()), ZERO)

    @property
    def balance(self):
        return ZERO if self.status == 'cancelled' else max(self.total - self.paid, ZERO)

    @property
    def is_open(self):
        return self.status == 'sent' and self.balance > 0

    @property
    def state(self):
        """draft / cancelled, else how far it is paid."""
        if self.status != 'sent':
            return self.status
        if self.balance <= 0:
            return 'paid'
        if self.due_date and self.due_date < timezone.localdate():
            return 'overdue'
        return 'partial' if self.paid > 0 else 'sent'

    @property
    def state_label(self):
        return {'draft': 'Draft', 'cancelled': 'Cancelled', 'paid': 'Paid', 'overdue': 'Overdue',
                'partial': 'Part paid', 'sent': 'Unpaid'}[self.state]


class JointInvoiceItem(models.Model):
    invoice = models.ForeignKey(JointInvoice, on_delete=models.CASCADE, related_name='items')
    project = models.ForeignKey(JointProject, on_delete=models.SET_NULL, null=True, blank=True,
                                related_name='invoice_lines', help_text='On a combined invoice, the project this line is for.')
    description = models.CharField(max_length=255)
    quantity = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('1'),
                                   validators=[MinValueValidator(Decimal('0.01'))])
    unit_price = models.DecimalField(max_digits=14, decimal_places=2, validators=[MinValueValidator(ZERO)])

    class Meta:
        ordering = ['id']

    def __str__(self):
        return self.description

    @property
    def amount(self):
        return (self.quantity * self.unit_price).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


class JointPayment(ConvertedAmount):
    KIND_CHOICES = [
        ('client_to_ralfiz', 'Client paid Ralfiz'),
        ('client_to_partner', 'Client paid partner'),
        ('ralfiz_to_partner', 'Ralfiz paid partner'),
        ('partner_to_ralfiz', 'Partner paid Ralfiz'),
    ]
    METHOD_CHOICES = [
        ('bank_transfer', 'Bank Transfer'),
        ('cash', 'Cash'),
        ('cheque', 'Cheque'),
        ('card', 'Card'),
        ('stc_pay', 'STC Pay'),
        ('other', 'Other'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey(JointProject, on_delete=models.CASCADE, related_name='payments')
    PURPOSE_CHOICES = [
        ('development', 'Project / development'),
        ('amc', 'AMC'),
        ('server', 'Server charges'),
        ('other', 'Other'),
    ]
    kind = models.CharField(max_length=20, choices=KIND_CHOICES, default='client_to_ralfiz')
    purpose = models.CharField(max_length=12, choices=PURPOSE_CHOICES, default='development',
                               verbose_name='Payment for')
    payment_date = models.DateField(default=timezone.localdate)
    method = models.CharField(max_length=20, choices=METHOD_CHOICES, default='bank_transfer')
    reference = models.CharField(max_length=120, blank=True, help_text='Transaction / cheque number')
    notes = models.CharField(max_length=255, blank=True)
    receipt = models.FileField(upload_to=_file_path, storage=_private_storage, max_length=300, blank=True)
    invoice = models.ForeignKey(JointInvoice, on_delete=models.SET_NULL, null=True, blank=True,
                                related_name='payments', help_text='The invoice this pays, if any.')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-payment_date', '-created_at']

    def __str__(self):
        return f'{self.get_kind_display()} {self.amount}'

    @property
    def is_client_payment(self):
        return self.kind.startswith('client_')


class JointExpense(ConvertedAmount):
    PAID_BY_CHOICES = [('ralfiz', 'Ralfiz'), ('partner', 'Partner')]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey(JointProject, on_delete=models.CASCADE, related_name='expenses')
    description = models.CharField(max_length=255)
    expense_date = models.DateField(default=timezone.localdate)
    paid_by = models.CharField(max_length=10, choices=PAID_BY_CHOICES, default='ralfiz')
    receipt = models.FileField(upload_to=_file_path, storage=_private_storage, max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-expense_date', '-created_at']

    def __str__(self):
        return self.description


class JointUpdate(models.Model):
    """A progress note on a joint project, shown to the partner."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey(JointProject, on_delete=models.CASCADE, related_name='updates')
    author = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    message = models.TextField()
    from_partner = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return self.message[:60]



class JointCredential(models.Model):
    """A login for a joint project (server, domain, hosting, admin panel...).

    Password and notes are encrypted at rest like core.Credential. Shared ones
    show in the partner's portal on the project page.
    """
    KIND_CHOICES = [
        ('server', 'Server / SSH'),
        ('domain', 'Domain'),
        ('hosting', 'Hosting / cPanel'),
        ('database', 'Database'),
        ('admin', 'Admin panel / app login'),
        ('email', 'Email account'),
        ('git', 'Git / GitHub access'),
        ('store', 'App Store / Play Console'),
        ('api', 'API key / service'),
        ('other', 'Other'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey(JointProject, on_delete=models.CASCADE, related_name='credentials')
    kind = models.CharField(max_length=12, choices=KIND_CHOICES, default='server', verbose_name='Type')
    name = models.CharField(max_length=255, help_text='e.g. "Hostinger VPS" or "nous.sa domain (GoDaddy)".')
    url = models.CharField(max_length=500, blank=True, verbose_name='URL / host / IP',
                           help_text='Login page, server IP or host name.')
    username = models.CharField(max_length=255, blank=True)
    password = EncryptedTextField(blank=True)
    notes = EncryptedTextField(blank=True, help_text='Port, SSH key, PIN, renewal date... Stored encrypted.')
    shared_with_partner = models.BooleanField(default=True, help_text='Show it in the partner portal.')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['kind', 'name']

    def __str__(self):
        return f'{self.name} ({self.get_kind_display()})'


class JointIssue(models.Model):
    """One row of a joint project's issue list: feedback the partner follows,
    laid out like the Excel tracker. Done / Not Done only. Not the task board."""
    SOURCE_CHOICES = [
        ('client', 'Client feedback'),
        ('partner', 'Partner'),
        ('ralfiz', 'Ralfiz'),
        ('review', 'Review'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey(JointProject, on_delete=models.CASCADE, related_name='issues')
    number = models.PositiveIntegerField(help_text='Running number per project, shown as #12.')
    page = models.CharField(max_length=80, blank=True)
    section = models.CharField(max_length=120, blank=True)
    title = models.CharField(max_length=500, verbose_name='Issue')
    action = models.TextField(blank=True, verbose_name='Action required')
    source = models.CharField(max_length=10, choices=SOURCE_CHOICES, default='client')
    notes = models.TextField(blank=True, help_text='Decision or note. The partner sees it.')
    is_done = models.BooleanField(default=False)
    done_at = models.DateTimeField(null=True, blank=True)
    done_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['number']
        constraints = [models.UniqueConstraint(fields=['project', 'number'], name='joint_issue_unique_number')]

    def __str__(self):
        return f'#{self.number} {self.title[:60]}'

    @property
    def status_label(self):
        return 'Done' if self.is_done else 'Not Done'

    def set_done(self, done, user=None):
        self.is_done = bool(done)
        if self.is_done:
            if not self.done_at:
                self.done_at, self.done_by = timezone.now(), user
        else:
            self.done_at = self.done_by = None

    @staticmethod
    def sync_progress(project):
        """With an issue list, the project's "% done" is the share of issues Done.
        Without one, the progress typed on the project form stays."""
        qs = JointIssue.objects.filter(project_id=project.pk)
        total = qs.count()
        if not total:
            return project.progress
        pct = round(qs.filter(is_done=True).count() * 100 / total)
        if pct != project.progress:
            JointProject.objects.filter(pk=project.pk).update(progress=pct)
            project.progress = pct
        return pct

    @classmethod
    def next_number(cls, project):
        top = cls.objects.filter(project=project).aggregate(m=models.Max('number'))['m']
        return (top or 0) + 1

    @classmethod
    def add_many(cls, project, items, source='client', user=None):
        """Create issues from dicts (page, section, title, action, notes, is_done, source, undated).
        Rows without a title are skipped. Locks the project row so two saves at once
        never take the same numbers."""
        from django.db import transaction
        sources = dict(cls.SOURCE_CHOICES)
        created = []
        with transaction.atomic():
            JointProject.objects.select_for_update().filter(pk=project.pk).first()
            n = cls.next_number(project)
            for it in items:
                title = (it.get('title') or '').strip()[:500]
                if not title:
                    continue
                issue = cls(project=project, number=n, title=title, created_by=user,
                            page=(it.get('page') or '').strip()[:80],
                            section=(it.get('section') or '').strip()[:120],
                            action=(it.get('action') or '').strip(),
                            notes=(it.get('notes') or '').strip(),
                            source=it.get('source') if it.get('source') in sources else
                            (source if source in sources else 'client'))
                issue.set_done(it.get('is_done'), user)
                if it.get('undated'):  # imported as Done: we don't know when or by whom
                    issue.done_at = issue.done_by = None
                issue.save()
                created.append(issue)
                n += 1
            if created:
                cls.sync_progress(project)
        return created


def partner_side_issues(qs=None):
    """Issues the partner or one of their team logins added (not Ralfiz staff)."""
    qs = JointIssue.objects.all() if qs is None else qs
    return qs.filter(created_by__isnull=False).filter(
        models.Q(created_by=models.F('project__partner__user'))
        | models.Q(created_by__partner_member_profile__partner=models.F('project__partner')))


class JointIssueSeen(models.Model):
    """When a staff login last opened a joint project's issue list (in the app).
    Partner issues added after it count as new on that person's badge."""
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='+')
    project = models.ForeignKey(JointProject, on_delete=models.CASCADE, related_name='+')
    seen_at = models.DateTimeField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=['user', 'project'], name='joint_issue_seen_unique')]


def joint_issue_image_path(instance, filename):
    ext = os.path.splitext(filename)[1].lower()
    if ext not in ('.png', '.jpg', '.jpeg', '.webp', '.gif'):
        ext = '.png'
    return f'joint_issues/{timezone.now():%Y/%m}/{uuid.uuid4().hex}{ext}'


class JointIssueImage(models.Model):
    """A screenshot or photo attached to an issue. Both the partner and staff see it."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    issue = models.ForeignKey(JointIssue, on_delete=models.CASCADE, related_name='images')
    image = models.ImageField(upload_to=joint_issue_image_path, max_length=200)
    uploaded_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at']

    def __str__(self):
        return f'Picture for #{self.issue.number}'



@receiver(post_delete, sender=JointIssueImage)
def _drop_issue_image_file(sender, instance, **kwargs):
    """Remove the file too, also when the issue or project is deleted."""
    if instance.image.name:
        instance.image.storage.delete(instance.image.name)



class PartnerTeamMember(models.Model):
    """Someone on the partner's own staff with a login to the partner portal.

    They see only the projects the partner ticks for them: the issue list, project
    updates and the chat. Money and server/domain passwords each need their own tick.
    They never manage the team or start new projects.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    partner = models.ForeignKey(BusinessPartner, on_delete=models.CASCADE, related_name='team')
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='partner_member_profile')
    name = models.CharField(max_length=120)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=30, blank=True)
    role = models.CharField(max_length=80, blank=True, help_text='e.g. Project manager')
    projects = models.ManyToManyField('JointProject', blank=True, related_name='team_members')
    can_see_money = models.BooleanField(default=False, help_text='Payments, invoices, quotes and the profit split.')
    can_see_access = models.BooleanField(default=False, help_text='Server, domain and app passwords on their projects.')
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-is_active', 'name']

    def __str__(self):
        return f'{self.name} ({self.partner})'


# ─── Live chat between a partner (portal) and the Ralfiz team ──────────────

class PartnerChatSession(models.Model):
    """One sitting of the partner chat, kept with its messages as a log.

    A session ends when either side presses End chat, or by itself once nobody has
    written for IDLE_HOURS. The next message after that starts a new session.
    """
    IDLE_HOURS = 2

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    partner = models.ForeignKey(BusinessPartner, on_delete=models.CASCADE, related_name='chat_sessions')
    started_at = models.DateTimeField(default=timezone.now, db_index=True)
    started_by_partner = models.BooleanField(default=True)
    last_message_at = models.DateTimeField(default=timezone.now)
    ended_at = models.DateTimeField(null=True, blank=True)
    ended_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    ended_by_partner = models.BooleanField(default=False)

    class Meta:
        ordering = ['-started_at']
        indexes = [models.Index(fields=['partner', 'ended_at'])]

    def __str__(self):
        return f'{self.partner} · {self.started_at:%d %b %Y %H:%M}'

    @property
    def is_open(self):
        return self.ended_at is None

    @property
    def idle_expired(self):
        return self.is_open and timezone.now() - self.last_message_at > timezone.timedelta(hours=self.IDLE_HOURS)

    @property
    def end_label(self):
        if self.is_open:
            return 'Open'
        if self.ended_by_partner:
            return f'Ended by {self.partner.name}'
        if self.ended_by_id:
            return f'Ended by {self.ended_by.get_full_name() or self.ended_by.username}'
        return f'Closed after {self.IDLE_HOURS} h with no messages'

    @property
    def duration(self):
        end = self.ended_at or timezone.now()
        mins = max(0, int((end - self.started_at).total_seconds() // 60))
        return f'{mins // 60} h {mins % 60} min' if mins >= 60 else f'{mins} min'

    def end(self, user=None, by_partner=False, at=None):
        if not self.is_open:
            return
        self.ended_at = at or timezone.now()
        self.ended_by = user
        self.ended_by_partner = by_partner
        self.save(update_fields=['ended_at', 'ended_by', 'ended_by_partner'])

    @classmethod
    def current(cls, partner):
        """The open session, or None. A session left idle too long is closed on the way."""
        s = cls.objects.filter(partner=partner, ended_at__isnull=True).order_by('-started_at').first()
        if s and s.idle_expired:
            s.end(at=s.last_message_at)
            return None
        return s

    @classmethod
    def post(cls, partner, user, body, from_partner):
        """Add a message to the open session, starting one if there is none."""
        now = timezone.now()
        s = cls.current(partner)
        if s is None:
            s = cls.objects.create(partner=partner, started_at=now, last_message_at=now,
                                   started_by_partner=from_partner)
        else:
            s.last_message_at = now
            s.save(update_fields=['last_message_at'])
        return PartnerChatMessage.objects.create(session=s, partner=partner, sender=user,
                                                 from_partner=from_partner, body=body, created_at=now)

    def transcript(self):
        lines = [f'Chat with {self.partner.display_name}',
                 f'Started {timezone.localtime(self.started_at):%d %b %Y, %I:%M %p}',
                 f'{self.end_label}' + (f' at {timezone.localtime(self.ended_at):%d %b %Y, %I:%M %p}' if self.ended_at else ''),
                 '']
        for m in self.messages.select_related('sender', 'partner'):
            lines.append(f'[{timezone.localtime(m.created_at):%d %b %Y %I:%M %p}] {m.sender_name}:')
            lines.extend('    ' + ln for ln in m.body.splitlines() or [''])
        return '\n'.join(lines) + '\n'


class PartnerChatMessage(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    session = models.ForeignKey(PartnerChatSession, on_delete=models.CASCADE, related_name='messages')
    partner = models.ForeignKey(BusinessPartner, on_delete=models.CASCADE, related_name='chat_messages')
    sender = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    from_partner = models.BooleanField(default=True)
    body = models.TextField(max_length=4000)
    created_at = models.DateTimeField(default=timezone.now, db_index=True)
    read_at = models.DateTimeField(null=True, blank=True, help_text="When the other side saw it.")

    class Meta:
        ordering = ['created_at']
        indexes = [models.Index(fields=['partner', 'created_at'])]

    def __str__(self):
        return f"{'Partner' if self.from_partner else 'Team'} · {self.partner} · {self.body[:40]}"

    @property
    def sender_name(self):
        if self.from_partner:
            member = getattr(self.sender, 'partner_member_profile', None) if self.sender_id else None
            return f'{member.name} ({self.partner.display_name})' if member else self.partner.name
        u = self.sender
        return (u.get_full_name() or u.username) if u else 'Ralfiz team'

    def as_dict(self):
        # from_client: the shared chat script (support-chat.js) reads this for "the outside side".
        return {'id': str(self.id), 'from_client': self.from_partner, 'body': self.body,
                'sender': self.sender_name, 'at': self.created_at.isoformat(), 'read': self.read_at is not None}


# ─── Reviews partners write about working with Ralfiz ──────────────────────

class PartnerReview(models.Model):
    """A star rating and a few words from a partner (or one of their team) about working with us.

    One review per login: writing again edits it. `can_publish` is their consent for us to
    quote it on our website and social media; without it the review stays internal.
    """
    RATING_CHOICES = [(5, 'Excellent'), (4, 'Good'), (3, 'Okay'), (2, 'Poor'), (1, 'Very poor')]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    partner = models.ForeignKey(BusinessPartner, on_delete=models.CASCADE, related_name='reviews')
    author = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='partner_reviews')
    author_name = models.CharField(max_length=120)
    rating = models.PositiveSmallIntegerField(choices=RATING_CHOICES,
                                              validators=[MinValueValidator(1), MaxValueValidator(5)])
    body = models.TextField('Your review', max_length=2000)
    can_publish = models.BooleanField('Ralfiz may share this review on its website and social media', default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-updated_at']
        constraints = [models.UniqueConstraint(fields=['partner', 'author'], name='one_review_per_partner_login')]

    def __str__(self):
        return f'{self.rating}★ from {self.author_name} ({self.partner})'

    @property
    def stars(self):
        return range(self.rating)

    @property
    def empty_stars(self):
        return range(5 - self.rating)


# ─── Season greetings on the partner dashboard ─────────────────────────────

COUNTRY_ALIASES = {
    'ksa': 'saudi arabia', 'saudi': 'saudi arabia', 'kingdom of saudi arabia': 'saudi arabia',
    'uae': 'united arab emirates', 'emirates': 'united arab emirates', 'dubai': 'united arab emirates',
    'uk': 'united kingdom', 'u.k.': 'united kingdom', 'england': 'united kingdom', 'great britain': 'united kingdom',
    'britain': 'united kingdom', 'scotland': 'united kingdom', 'wales': 'united kingdom',
    'usa': 'united states', 'us': 'united states', 'u.s.': 'united states', 'u.s.a.': 'united states',
    'united states of america': 'united states', 'america': 'united states',
    'bharat': 'india', 'kerala': 'india',
}


def country_key(name):
    """'KSA', 'Saudi Arabia ' and 'saudi' all become 'saudi arabia', so a greeting finds its partners."""
    n = ' '.join((name or '').lower().split())
    return COUNTRY_ALIASES.get(n, n)


class SeasonGreeting(models.Model):
    """A festive greeting on the partner dashboard and/or the intern/employee Home (Christmas, Eid, a national day...).

    Shown from starts_on to ends_on to partners whose country is listed, or to every
    partner when no country is listed. A greeting for their own country wins over one for all.
    """
    STYLE_CHOICES = [
        ('christmas', 'Christmas (red and green, snow)'),
        ('newyear', 'New Year (night blue and gold)'),
        ('eid', 'Eid / Ramadan (green, crescent)'),
        ('diwali', 'Diwali (warm orange, lamps)'),
        ('onam', 'Onam (Kerala green and yellow, flowers)'),
        ('national', 'National day (green, flag)'),
        ('general', 'Any festival (soft purple)'),
    ]
    STYLE_ICONS = {'christmas': 'fa-tree', 'newyear': 'fa-champagne-glasses', 'eid': 'fa-moon', 'diwali': 'fa-fire-flame-curved',
                   'onam': 'fa-spa', 'national': 'fa-flag', 'general': 'fa-gift'}

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    title = models.CharField(max_length=80, help_text='e.g. Merry Christmas, Eid Mubarak, Happy Saudi National Day')
    message = models.TextField(max_length=400, help_text='One or two warm lines. The partner\'s first name is added before it.')
    style = models.CharField(max_length=12, choices=STYLE_CHOICES, default='general')
    countries = models.CharField(max_length=400, blank=True,
                                 help_text='Countries that see it, separated by commas (e.g. Saudi Arabia, UAE). Leave blank for every partner.')
    starts_on = models.DateField('Show from')
    ends_on = models.DateField('Show until', help_text='Last day it shows.')
    image = models.ImageField('Picture', upload_to='greetings/', blank=True,
                              help_text='Optional: Santa, a lantern, fireworks... A PNG or WebP with a transparent '
                                        'background looks best. It sits on the right of the banner. Up to 4 MB.')
    EFFECT_CHOICES = [
        ('none', 'None'),
        ('snow', 'Snow falling on the greeting'),
        ('sparkles', 'Twinkling sparkles'),
        ('confetti', 'Confetti'),
        ('lanterns', 'Floating lanterns (rising glow)'),
        ('petals', 'Falling flower petals'),
    ]
    MOTION_CHOICES = [('none', 'Still'), ('float', 'Float gently'), ('sway', 'Sway / wave'), ('bounce', 'Bounce')]
    PLACE_CHOICES = [('side', 'On the right (where the picture goes)'), ('banner', 'Across the whole banner, behind the text')]

    effect = models.CharField(max_length=12, choices=EFFECT_CHOICES, default='none',
                              help_text='A light animation drawn by the browser. Turned off for people who ask their device for less motion.')
    motion = models.CharField('Picture motion', max_length=8, choices=MOTION_CHOICES, default='float')
    animation = models.FileField('Lottie animation', upload_to='greetings/', blank=True,
                                 help_text='Optional: a Lottie .json file (e.g. from lottiefiles.com, "Download → Lottie JSON"). Up to 3 MB.')
    animation_place = models.CharField('Animation plays', max_length=8, choices=PLACE_CHOICES, default='side')
    show_to_partners = models.BooleanField('Show to business partners', default=True)
    show_to_staff = models.BooleanField('Show to interns and employees', default=False,
                                        help_text='On their Home in the staff portal. Countries only apply to partners.')
    is_active = models.BooleanField('On', default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-starts_on']

    def __str__(self):
        return self.title

    def clean(self):
        from django.core.exceptions import ValidationError
        if self.starts_on and self.ends_on and self.ends_on < self.starts_on:
            raise ValidationError({'ends_on': 'The last day must be on or after the first day.'})
        if not self.show_to_partners and not self.show_to_staff:
            raise ValidationError('Tick who sees it: business partners, interns and employees, or both.')

    @property
    def icon(self):
        return self.STYLE_ICONS.get(self.style, 'fa-gift')

    @property
    def country_keys(self):
        return {country_key(c) for c in self.countries.split(',') if c.strip()}

    @property
    def for_everyone(self):
        return not self.country_keys

    def matches(self, country):
        keys = self.country_keys
        return not keys or country_key(country) in keys

    def state(self, today=None):
        today = today or timezone.localdate()
        if not self.is_active:
            return 'off'
        if today < self.starts_on:
            return 'scheduled'
        if today > self.ends_on:
            return 'ended'
        return 'showing'

    def partners(self):
        if not self.show_to_partners:
            return []
        return [p for p in BusinessPartner.objects.filter(is_active=True) if self.matches(p.country)]

    @classmethod
    def for_partner(cls, partner, today=None):
        today = today or timezone.localdate()
        live = [g for g in cls.objects.filter(is_active=True, show_to_partners=True, starts_on__lte=today, ends_on__gte=today)
                if g.matches(partner.country)]
        live.sort(key=lambda g: (g.for_everyone, -g.starts_on.toordinal()))
        return live[0] if live else None

    @classmethod
    def for_staff(cls, today=None):
        """The greeting on the intern/employee Home: the newest one running that is ticked for staff."""
        today = today or timezone.localdate()
        return (cls.objects.filter(is_active=True, show_to_staff=True, starts_on__lte=today, ends_on__gte=today)
                .order_by('-starts_on', '-created_at').first())


@receiver(post_delete, sender=SeasonGreeting)
def _drop_greeting_image(sender, instance, **kwargs):
    for f in (instance.image, instance.animation):
        if f.name:
            f.storage.delete(f.name)
