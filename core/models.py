import uuid
import base64
import os
import re
from decimal import Decimal

from .fields import EncryptedTextField
from django.utils.functional import cached_property
from django.conf import settings
from django.core.files.storage import FileSystemStorage
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.contrib.auth.models import User
from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType
from django.utils import timezone
from datetime import timedelta


class Client(models.Model):
    """Client/Customer model"""
    PRIORITY_CHOICES = [
        ('high', 'High'),
        ('medium', 'Medium'),
        ('low', 'Low'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.OneToOneField(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='client_profile', help_text='Login account for client portal access')
    name = models.CharField(max_length=255)
    company_name = models.CharField(max_length=255, blank=True)
    email = models.EmailField()
    phone = models.CharField(max_length=20, blank=True)
    whatsapp = models.CharField(max_length=20, blank=True)
    address = models.TextField(blank=True)
    gst_number = models.CharField(max_length=20, blank=True, verbose_name='GST Number')
    priority = models.CharField(max_length=10, choices=PRIORITY_CHOICES, default='medium')
    notes = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    # RetailEase App Configuration (per-client)
    # Google OAuth Credentials
    google_client_id = models.CharField(
        max_length=200, blank=True,
        verbose_name='Google OAuth Client ID (Desktop)',
        help_text='OAuth 2.0 Client ID for Windows/Linux (Desktop type in Google Cloud Console)'
    )
    google_client_id_ios = models.CharField(
        max_length=200, blank=True,
        verbose_name='Google OAuth Client ID (iOS/macOS)',
        help_text='OAuth 2.0 Client ID for iOS & macOS (iOS type in Google Cloud Console)'
    )
    google_client_id_android = models.CharField(
        max_length=200, blank=True,
        verbose_name='Google OAuth Client ID (Android)'
    )
    google_reversed_client_id = models.CharField(
        max_length=200, blank=True,
        verbose_name='Reversed Client ID (for iOS/macOS)',
        help_text='e.g., com.googleusercontent.apps.xxxxx - Used for URL scheme callback'
    )
    google_client_secret = models.CharField(
        max_length=200, blank=True,
        verbose_name='Google OAuth Client Secret',
        help_text='Client Secret for Windows/Linux only (not needed for iOS/macOS/Android)'
    )

    # Backup Feature Flags
    retailease_google_drive_enabled = models.BooleanField(default=True, verbose_name='Google Drive Backup')
    retailease_server_backup_enabled = models.BooleanField(default=True, verbose_name='Server Backup')
    retailease_local_backup_enabled = models.BooleanField(default=True, verbose_name='Local Backup')

    # App Version Control
    retailease_min_version = models.CharField(max_length=20, default='1.0.0', verbose_name='Min App Version')
    retailease_latest_version = models.CharField(max_length=20, default='1.0.0', verbose_name='Latest App Version')
    retailease_update_url = models.URLField(blank=True, verbose_name='App Update URL')
    retailease_force_update = models.BooleanField(default=False, verbose_name='Force Update')

    # Maintenance Mode (per-client)
    retailease_maintenance_mode = models.BooleanField(default=False, verbose_name='Maintenance Mode')
    retailease_maintenance_message = models.TextField(blank=True, verbose_name='Maintenance Message')

    # Support Contact (per-client)
    retailease_support_email = models.EmailField(blank=True, verbose_name='Support Email')
    retailease_support_phone = models.CharField(max_length=20, blank=True, verbose_name='Support Phone')
    retailease_support_whatsapp = models.CharField(max_length=20, blank=True, verbose_name='Support WhatsApp')

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return self.company_name if self.company_name else self.name

    @property
    def total_revenue(self):
        return self.invoices.filter(status='paid').aggregate(
            total=models.Sum('total_amount')
        )['total'] or 0

    @property
    def pending_amount(self):
        from django.db.models import F
        return self.invoices.exclude(status__in=['paid', 'cancelled']).aggregate(
            total=models.Sum(F('total_amount') - F('amount_paid'))
        )['total'] or 0


class Project(models.Model):
    """Project model linked to client"""
    TYPE_CHOICES = [
        ('web_app', 'Web Application'),
        ('mobile_app', 'Mobile App'),
        ('full_stack', 'Full Stack'),
        ('api', 'API Development'),
        ('maintenance', 'Maintenance'),
        ('consulting', 'Consulting'),
        ('other', 'Other'),
    ]

    STATUS_CHOICES = [
        ('lead', 'Lead'),
        ('proposal', 'Proposal'),
        ('negotiation', 'Negotiation'),
        ('confirmed', 'Confirmed'),
        ('in_progress', 'In Progress'),
        ('review', 'Review'),
        ('completed', 'Completed'),
        ('on_hold', 'On Hold'),
        ('cancelled', 'Cancelled'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    client = models.ForeignKey(Client, on_delete=models.CASCADE, related_name='projects')
    name = models.CharField(max_length=255)
    project_type = models.CharField(max_length=20, choices=TYPE_CHOICES, default='web_app')
    description = models.TextField(blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='lead')
    estimated_budget = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    final_amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    start_date = models.DateField(null=True, blank=True)
    deadline = models.DateField(null=True, blank=True)
    completed_date = models.DateField(null=True, blank=True)
    tech_stack = models.CharField(max_length=255, blank=True)
    logo = models.ImageField(upload_to='project_logos/', blank=True,
                             help_text="Client's logo or a cover image, shown in the client portal.")
    github_repo = models.URLField(blank=True)
    live_url = models.URLField(blank=True)
    notes = models.TextField(blank=True)
    team_members = models.ManyToManyField('TeamMember', blank=True, related_name='assigned_projects')
    # Task board planning: one lead per project, task codes, and who may finish cards.
    team_lead = models.ForeignKey('TeamMember', on_delete=models.SET_NULL, null=True, blank=True,
                                  related_name='led_projects',
                                  help_text='Plans weeks, sees the backlog and moves any card on this board.')
    task_prefix = models.CharField(max_length=6, blank=True, default='',
                                   help_text='Short code for task numbers, e.g. ALW gives ALW-017.')
    next_task_number = models.PositiveIntegerField(default=1)
    members_can_complete = models.BooleanField(
        default=False, help_text='Members may move their own cards to Completed (otherwise only the lead).')
    # Completion & AMC fields
    warranty_period = models.IntegerField(null=True, blank=True, help_text='Warranty period in months')
    completion_notes = models.TextField(blank=True)
    deliverables = models.TextField(blank=True, help_text='List of deliverables (one per line)')
    amc_amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True, help_text='Agreed AMC amount')
    AMC_BILLING_CHOICES = [
        ('monthly', 'Monthly'),
        ('quarterly', 'Quarterly'),
        ('half_yearly', 'Half Yearly'),
        ('yearly', 'Yearly'),
    ]
    amc_billing_cycle = models.CharField(max_length=20, choices=AMC_BILLING_CHOICES, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.name} - {self.client}"

    @property
    def is_overdue(self):
        if self.deadline and self.status not in ['completed', 'cancelled']:
            return timezone.now().date() > self.deadline
        return False


class Credential(models.Model):
    """Credential vault for storing project credentials"""
    TYPE_CHOICES = [
        ('server', 'Server / SSH'),
        ('domain', 'Domain'),
        ('hosting', 'Hosting'),
        ('database', 'Database'),
        ('email', 'Email Account'),
        ('api', 'API Key'),
        ('ssl', 'SSL Certificate'),
        ('cdn', 'CDN'),
        ('cloud', 'Cloud Service'),
        ('git', 'Git Repository'),
        ('payment', 'Payment Gateway'),
        ('social', 'Social Media'),
        ('dev', 'Dev / test login'),
        ('other', 'Other'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name='credentials')
    credential_type = models.CharField(max_length=20, choices=TYPE_CHOICES)
    name = models.CharField(max_length=255)
    provider = models.CharField(max_length=100, blank=True)
    url = models.URLField(blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    username = models.CharField(max_length=255, blank=True)
    password = EncryptedTextField(blank=True)
    ssh_key = EncryptedTextField(blank=True)
    port = models.IntegerField(null=True, blank=True)
    purchase_date = models.DateField(null=True, blank=True)
    expiry_date = models.DateField(null=True, blank=True)
    auto_renew = models.BooleanField(default=False)
    renewal_cost = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    notes = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    client_visible = models.BooleanField(default=False, help_text='Share this credential with the client in their portal')
    is_temporary = models.BooleanField(default=False, help_text='A development or test login to remove or rotate at handover')
    last_renewed_date = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['expiry_date', '-created_at']

    def __str__(self):
        return f"{self.name} ({self.get_credential_type_display()})"

    @property
    def is_expired(self):
        if self.expiry_date:
            return timezone.now().date() > self.expiry_date
        return False

    @property
    def is_expiring_soon(self):
        if self.expiry_date:
            return timezone.now().date() <= self.expiry_date <= timezone.now().date() + timedelta(days=30)
        return False

    @property
    def days_until_expiry(self):
        if self.expiry_date:
            delta = self.expiry_date - timezone.now().date()
            return delta.days
        return None


class AMCContract(models.Model):
    """Recurring service contract (AMC, content updates, hosting, etc.) linked to a project"""
    BILLING_CYCLE_CHOICES = [
        ('monthly', 'Monthly'),
        ('quarterly', 'Quarterly'),
        ('half_yearly', 'Half Yearly'),
        ('yearly', 'Yearly'),
    ]
    STATUS_CHOICES = [
        ('active', 'Active'),
        ('expired', 'Expired'),
        ('cancelled', 'Cancelled'),
    ]
    CONTRACT_TYPE_CHOICES = [
        ('amc', 'AMC'),
        ('content_update', 'Content Update'),
        ('hosting', 'Hosting'),
        ('seo', 'SEO / Marketing'),
        ('support', 'Support Plan'),
        ('other', 'Other'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name='amc_contracts')
    contract_type = models.CharField(max_length=20, choices=CONTRACT_TYPE_CHOICES, default='amc')
    annual_amount = models.DecimalField(max_digits=12, decimal_places=2)
    percentage = models.DecimalField(
        max_digits=5, decimal_places=2, null=True, blank=True,
        help_text='Annual amount as a % of the project value (typically 20-25); blank for a fixed amount')
    billing_cycle = models.CharField(max_length=20, choices=BILLING_CYCLE_CHOICES, default='yearly')
    PLAN_CHOICES = [('basic', 'Basic'), ('standard', 'Standard'), ('premium', 'Premium')]
    plan = models.CharField(max_length=10, choices=PLAN_CHOICES, default='standard')
    include_gst = models.BooleanField(default=True, help_text='Charge GST on top of the fee')
    extra_hourly_rate = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True,
        help_text='Rate for work outside the AMC; blank means it is quoted per job')
    covered_system = models.TextField(
        blank=True, help_text='Schedule A, one component per line: Component | Technology | URL / ID')
    included_in_project = models.BooleanField(
        default=False, help_text='This AMC period is already paid for inside the project cost; tracked only')
    exclusions = models.JSONField(
        null=True, blank=True, help_text='Ticked EXCLUSION_CHOICES keys; null means all of them')
    extra_exclusions = models.TextField(blank=True, help_text='More exclusions, one per line')
    agreement_no = models.CharField(max_length=30, blank=True, editable=False)
    start_date = models.DateField()
    end_date = models.DateField()
    next_due_date = models.DateField()
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='active')
    auto_renew = models.BooleanField(default=False)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['next_due_date', '-created_at']

    def __str__(self):
        return f"{self.get_contract_type_display()} - {self.project.name} ({self.get_status_display()})"

    @property
    def is_overdue(self):
        return self.status == 'active' and self.next_due_date < timezone.now().date()

    @property
    def is_due_soon(self):
        today = timezone.now().date()
        return self.status == 'active' and today <= self.next_due_date <= today + timedelta(days=30)

    @property
    def days_until_due(self):
        delta = self.next_due_date - timezone.now().date()
        return delta.days

    @property
    def total_paid(self):
        from django.db.models import Sum
        return self.payments.aggregate(total=Sum('amount'))['total'] or 0

    # Schedule B of the agreement: (feature, basic, standard, premium)
    PLAN_FEATURES = [
        ('Bug fixing (Corrective)', '\u2714', '\u2714', '\u2714'),
        ('Security & dependency updates', 'Quarterly', 'Monthly', 'Monthly'),
        ('Server & uptime monitoring', '\u2014', '\u2714', '\u2714'),
        ('Database backups', 'Monthly', 'Weekly', 'Daily'),
        ('OS / App Store compliance updates', '\u2714', '\u2714', '\u2714'),
        ('Minor changes allowance', '2 hrs/month', '5 hrs/month', '10 hrs/month'),
        ('Support channel', 'Email / WhatsApp', 'Email / WhatsApp / Phone', 'Dedicated SPOC + Priority line'),
        ('Priority (after-hours) support for P1', '\u2014', '\u2014', '\u2714'),
        ('Monthly health report', '\u2014', '\u2714', '\u2714'),
        ('Staff training sessions / year', '1', '2', '4'),
        ('On-site visits / year', '\u2014', '\u2014', '2 (within Malappuram district)'),
    ]
    PLAN_TERMS = {
        'basic': {'hours': 2, 'channels': 'Email / WhatsApp', 'training': 1},
        'standard': {'hours': 5, 'channels': 'Email / WhatsApp / Phone', 'training': 2},
        'premium': {'hours': 10, 'channels': 'Email / WhatsApp / Phone / dedicated priority line', 'training': 4},
    }

    @property
    def plan_terms(self):
        return self.PLAN_TERMS.get(self.plan, self.PLAN_TERMS['standard'])

    @property
    def plan_rows(self):
        keys = [key for key, _ in self.PLAN_CHOICES]
        return [{'feature': row[0],
                 'cells': [{'value': value, 'selected': key == self.plan} for key, value in zip(keys, row[1:])]}
                for row in self.PLAN_FEATURES]

    # Schedule A components the form offers as ticks; anything else goes in the free text.
    COVERED_COMPONENTS = [
        'Website', 'Web Application', 'Admin Dashboard', 'Android App', 'iOS App',
        'Backend API', 'Database', 'Server / Hosting', 'Domain & SSL', 'Business Email',
    ]

    # Clause 5 "not covered" items: (key, form label, agreement wording).
    EXCLUSION_CHOICES = [
        ('new_features', 'Extra features',
         'Extra features: new features, modules, screens, reports, integrations, redesigns or other Enhancements.'),
        ('content_updates', 'Additional content updating',
         'Additional content updating: new pages, product or catalogue uploads, and regular text, image, '
         'banner or blog updates.'),
        ('client_changes', 'Client / third-party code changes',
         'Issues caused by changes, modifications or access to the code/server by the Client or any third party.'),
        ('third_party', 'Third-party service issues',
         'Issues arising from Third-Party Services, including outages, pricing changes, policy changes or '
         'discontinuation.'),
        ('third_party_costs', 'Hosting, domain & third-party costs',
         'Costs of hosting, servers, domains, SSL certificates, SMS/WhatsApp/email credits, payment gateway fees, '
         'app store developer accounts, paid APIs or licenses.'),
        ('data_work', 'Data entry / migration / recovery',
         'Data entry, data migration, bulk data correction or data recovery beyond available backups.'),
        ('hardware', 'Hardware & client devices',
         'Hardware, networking, printers, POS devices, or client-side device/OS issues.'),
        ('negligence', 'Hacking due to client negligence',
         'Damage due to virus attacks, hacking or misuse resulting from the Client\u2019s negligence '
         '(e.g., shared passwords, compromised admin accounts).'),
        ('onsite', 'On-site visits',
         'On-site visits, unless specified in Schedule B (on-site visits outside Perinthalmanna are chargeable '
         'with travel costs).'),
        ('training', 'Extra staff training',
         'Training for new staff beyond {training} session{plural} per year.'),
        ('major_upgrades', 'Major version upgrades',
         'Major version upgrades (e.g., framework migration, full platform rebuild).'),
    ]

    @property
    def excluded_keys(self):
        keys = [key for key, _, _ in self.EXCLUSION_CHOICES]
        return keys if self.exclusions is None else [key for key in keys if key in self.exclusions]

    @property
    def exclusion_lines(self):
        """Clause 5 wording for the ticked exclusions plus any typed ones."""
        training = self.plan_terms['training']
        ticked = set(self.excluded_keys)
        lines = [text.format(training=training, plural='' if training == 1 else 's')
                 for key, _, text in self.EXCLUSION_CHOICES if key in ticked]
        return lines + [line.strip() for line in self.extra_exclusions.splitlines() if line.strip()]

    @property
    def excludes_content_updates(self):
        return 'content_updates' in self.excluded_keys

    @property
    def covered_rows(self):
        """Schedule A rows: typed lines split on "|", else one row built from the project."""
        rows = []
        for line in (self.covered_system or '').splitlines():
            parts = [part.strip() for part in line.split('|')]
            if any(parts):
                rows.append((parts + ['', '', ''])[:3])
        if rows:
            return rows
        project = self.project
        return [[project.get_project_type_display() + ' \u2013 ' + project.name,
                 project.tech_stack, project.live_url]]

    def save(self, *args, **kwargs):
        if not self.agreement_no and self.start_date:
            year = str(self.start_date)[:4]
            prefix = f'RT/AMC/{year}/'
            used = AMCContract.objects.filter(agreement_no__startswith=prefix).values_list('agreement_no', flat=True)
            numbers = [int(no[len(prefix):]) for no in used if no[len(prefix):].isdigit()]
            self.agreement_no = f'{prefix}{max(numbers, default=0) + 1:03d}'
        super().save(*args, **kwargs)

    @property
    def cycles_per_year(self):
        return {'monthly': 12, 'quarterly': 4, 'half_yearly': 2, 'yearly': 1}.get(self.billing_cycle, 1)

    @property
    def instalment_amount(self):
        return (self.annual_amount / self.cycles_per_year).quantize(Decimal('0.01'))

    @property
    def project_value(self):
        return self.project.final_amount or self.project.estimated_budget

    @property
    def reference(self):
        return self.agreement_no or f'AMC/{str(self.pk)[:6].upper()}'

    def advance_due_date(self):
        """Advance next_due_date based on billing cycle after payment"""
        from dateutil.relativedelta import relativedelta
        cycle_map = {
            'monthly': relativedelta(months=1),
            'quarterly': relativedelta(months=3),
            'half_yearly': relativedelta(months=6),
            'yearly': relativedelta(years=1),
        }
        self.next_due_date = self.next_due_date + cycle_map[self.billing_cycle]
        if self.next_due_date > self.end_date:
            self.status = 'expired'
        self.save()


class AMCPayment(models.Model):
    """Tracks each AMC payment/renewal"""
    PAYMENT_METHOD_CHOICES = [
        ('bank_transfer', 'Bank Transfer'),
        ('upi', 'UPI'),
        ('cash', 'Cash'),
        ('card', 'Credit/Debit Card'),
        ('cheque', 'Cheque'),
        ('other', 'Other'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    amc = models.ForeignKey(AMCContract, on_delete=models.CASCADE, related_name='payments')
    payment_date = models.DateField(default=timezone.now)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    period_start = models.DateField()
    period_end = models.DateField()
    payment_method = models.CharField(max_length=20, choices=PAYMENT_METHOD_CHOICES, default='bank_transfer')
    reference = models.CharField(max_length=100, blank=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-payment_date']

    def __str__(self):
        return f"AMC Payment ₹{self.amount} - {self.amc.project.name}"


class CredentialRenewal(models.Model):
    """Tracks credential renewal history"""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    credential = models.ForeignKey(Credential, on_delete=models.CASCADE, related_name='renewal_history')
    renewed_date = models.DateField(default=timezone.now)
    old_expiry = models.DateField(null=True, blank=True)
    new_expiry = models.DateField()
    cost = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-renewed_date']

    def __str__(self):
        return f"Renewal of {self.credential.name} on {self.renewed_date}"


PAYMENT_TERMS_CHOICES = [
    ('50-50', '50% Advance, 50% on Completion'),
    ('30-30-40', '30% Advance, 30% Mid-project, 40% on Completion'),
    ('100-advance', '100% Advance'),
    ('100-completion', '100% on Completion'),
    ('custom', 'Custom'),
]


class Quote(models.Model):
    """Quotation model"""
    STATUS_CHOICES = [
        ('draft', 'Draft'),
        ('sent', 'Sent'),
        ('viewed', 'Viewed'),
        ('accepted', 'Accepted'),
        ('rejected', 'Rejected'),
        ('expired', 'Expired'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    quote_number = models.CharField(max_length=20, unique=True, editable=False)
    client = models.ForeignKey(Client, on_delete=models.CASCADE, null=True, blank=True, related_name='quotes')
    # A quote may target a CRM lead that has not been converted to a client yet.
    # When the lead converts, the client/project are created and back-linked here.
    lead = models.ForeignKey('crm.Lead', on_delete=models.SET_NULL, null=True, blank=True, related_name='quotes')
    project = models.ForeignKey(Project, on_delete=models.SET_NULL, null=True, blank=True, related_name='quotes')
    title = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='draft')
    subtotal = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    discount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    tax_rate = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    tax_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    total_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    issue_date = models.DateField(default=timezone.now)
    valid_until = models.DateField()

    # Timeline & Deliverables
    duration = models.CharField(max_length=100, blank=True, help_text='e.g., 4-6 weeks')
    start_date = models.DateField(null=True, blank=True)
    deliverables = models.TextField(blank=True)
    payment_terms = models.CharField(
        max_length=50, default='50-50', blank=True, choices=PAYMENT_TERMS_CHOICES)
    payment_terms_custom = models.TextField(
        blank=True,
        help_text='Free-text payment terms, used when payment_terms is "custom"')

    terms = models.TextField(blank=True)
    client_notes = models.TextField(blank=True, help_text='Notes visible to the client on the quote')
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    @property
    def payment_terms_display(self):
        """Human-readable payment terms.

        Templates must use this rather than ``payment_terms``, which holds a
        code like ``50-50`` -- the client portal used to show that code raw.
        """
        if self.payment_terms == 'custom':
            return self.payment_terms_custom.strip()
        return dict(PAYMENT_TERMS_CHOICES).get(self.payment_terms, self.payment_terms)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.quote_number} - {self.recipient_name}"

    def clean(self):
        from django.core.exceptions import ValidationError
        if not self.client_id and not self.lead_id:
            raise ValidationError('A quote must have either a client or a lead.')

    # ---- Recipient: falls back from client -> lead so lead-quotes render too ----
    @property
    def is_lead_quote(self):
        return self.client_id is None and self.lead_id is not None

    @property
    def recipient_name(self):
        if self.client_id:
            return self.client.name
        if self.lead_id:
            return self.lead.contact_person
        return 'No recipient'

    @property
    def recipient_company(self):
        if self.client_id:
            return self.client.company_name or self.client.name
        if self.lead_id:
            return self.lead.company_name or self.lead.contact_person
        return ''

    @property
    def recipient_email(self):
        if self.client_id:
            return self.client.email
        if self.lead_id:
            return self.lead.email
        return ''

    @property
    def recipient_phone(self):
        if self.client_id:
            return self.client.phone
        if self.lead_id:
            return self.lead.phone
        return ''

    @property
    def recipient_gst(self):
        if self.client_id:
            return self.client.gst_number
        return ''

    def save(self, *args, **kwargs):
        if not self.quote_number:
            settings = CompanySettings.get_settings()
            prefix = settings.quote_prefix
            matching_quotes = Quote.objects.filter(quote_number__startswith=prefix)
            max_number = 0
            for q in matching_quotes:
                try:
                    num = int(q.quote_number[len(prefix):])
                    if num > max_number:
                        max_number = num
                except (ValueError, IndexError):
                    continue
            new_number = max_number + 1 if max_number > 0 else settings.quote_starting_number
            self.quote_number = f'{prefix}{new_number}'
        super().save(*args, **kwargs)
        # When quote is accepted and linked to a project, set project budget
        if self.status == 'accepted' and self.project:
            self.project.estimated_budget = self.total_amount
            self.project.save(update_fields=['estimated_budget'])

    def calculate_totals(self):
        from decimal import Decimal
        # Values assigned before save() may be int/float (e.g. from API payloads);
        # coerce to Decimal so the arithmetic never mixes types.
        # Optional add-ons are offered on the side; only the core lines make the total.
        self.subtotal = sum((item.amount for item in self.items.all() if not item.is_optional), Decimal('0'))
        discount = Decimal(str(self.discount or 0))
        tax_rate = Decimal(str(self.tax_rate or 0))
        taxable_amount = self.subtotal - discount
        self.tax_amount = taxable_amount * (tax_rate / Decimal('100'))
        self.total_amount = taxable_amount + self.tax_amount
        self.save()

    @property
    def core_items(self):
        return [i for i in self.items.all() if not i.is_optional]

    @property
    def addon_items(self):
        return [i for i in self.items.all() if i.is_optional]

    @property
    def is_expired(self):
        if self.valid_until:
            return timezone.now().date() > self.valid_until
        return False

    @property
    def days_until_expiry(self):
        if self.valid_until:
            delta = self.valid_until - timezone.now().date()
            return delta.days
        return None

    @property
    def is_expiring_soon(self):
        """Returns True if quote expires within 7 days"""
        if self.valid_until and not self.is_expired:
            days = self.days_until_expiry
            return days is not None and days <= 7
        return False


class QuoteItem(models.Model):
    """Line items for quotes"""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    quote = models.ForeignKey(Quote, on_delete=models.CASCADE, related_name='items')
    description = models.CharField(max_length=500)
    details = models.TextField(blank=True)
    quantity = models.DecimalField(max_digits=10, decimal_places=2, default=1)
    unit_price = models.DecimalField(max_digits=12, decimal_places=2)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    order = models.IntegerField(default=0)
    is_optional = models.BooleanField(
        default=False, help_text='Optional add-on: listed separately for the client to pick, not in the total')

    class Meta:
        ordering = ['order']

    def save(self, *args, **kwargs):
        # API payloads may hand over strings or floats; multiply as Decimals.
        self.amount = Decimal(str(self.quantity)) * Decimal(str(self.unit_price))
        super().save(*args, **kwargs)


# No-GST invoices live in a separate ledger: they are numbered in their own
# series and left out of every total. The default managers below therefore
# only see GST invoices and their payments; `all_objects` sees both, and is
# what single-invoice pages, numbering and the no-GST ledger use.
GST_INVOICE = models.Q(tax_rate__gt=0) & ~models.Q(gst_filing_status='not_applicable')
GST_PAYMENT = models.Q(invoice__tax_rate__gt=0) & ~models.Q(invoice__gst_filing_status='not_applicable')


class GSTInvoiceManager(models.Manager):
    def get_queryset(self):
        return super().get_queryset().filter(GST_INVOICE)


class GSTPaymentManager(models.Manager):
    def get_queryset(self):
        return super().get_queryset().filter(GST_PAYMENT)


class Invoice(models.Model):
    """Invoice model"""
    STATUS_CHOICES = [
        ('draft', 'Draft'),
        ('sent', 'Sent'),
        ('viewed', 'Viewed'),
        ('partial', 'Partially Paid'),
        ('paid', 'Paid'),
        ('overdue', 'Overdue'),
        ('cancelled', 'Cancelled'),
    ]
    GST_FILING_STATUS_CHOICES = [
        ('pending', 'Pending GST filing'),
        ('filed', 'Filed in GSTR'),
        ('not_applicable', 'GST not applicable'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    invoice_number = models.CharField(max_length=20, unique=True, blank=True)
    renumbered_from = models.CharField(
        max_length=20, blank=True,
        help_text='The number this invoice had before it moved between the GST and no-GST series.'
    )
    client = models.ForeignKey(Client, on_delete=models.CASCADE, related_name='invoices')
    project = models.ForeignKey(Project, on_delete=models.SET_NULL, null=True, blank=True, related_name='invoices')
    quote = models.ForeignKey(Quote, on_delete=models.SET_NULL, null=True, blank=True, related_name='invoices')
    title = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='draft')
    gst_filing_status = models.CharField(
        max_length=20, choices=GST_FILING_STATUS_CHOICES, default='pending',
        help_text='Tracks whether this invoice has been included in a GSTR filing.'
    )
    gst_filed_at = models.DateTimeField(null=True, blank=True)
    subtotal = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    discount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    tax_rate = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    tax_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    total_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    amount_paid = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    issue_date = models.DateField(default=timezone.now)
    due_date = models.DateField(null=True, blank=True)
    terms = models.TextField(blank=True)
    client_notes = models.TextField(blank=True, help_text='Notes visible to the client on the invoice')
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = GSTInvoiceManager()
    all_objects = models.Manager()

    class Meta:
        ordering = ['-created_at']
        base_manager_name = 'all_objects'

    def __str__(self):
        return f"{self.invoice_number} - {self.client}"

    @property
    def all_payments(self):
        """Payments on this invoice, including when it is a no-GST invoice
        (the plain `payments` accessor only sees GST ones)."""
        return self.payments(manager='all_objects')

    @property
    def is_gst(self):
        """A GST invoice charges tax and is not marked "GST not applicable".

        GST and no-GST invoices are numbered in separate series, because the
        GST return needs the GST series to run without gaps.
        """
        return Decimal(str(self.tax_rate or 0)) > 0 and self.gst_filing_status != 'not_applicable'

    @cached_property
    def pay_to(self):
        """Bank and UPI details for this invoice's series (see CompanySettings.payment_details)."""
        return CompanySettings.get_settings().payment_details(gst=self.is_gst)

    @staticmethod
    def series_number(invoice_number, prefix):
        """The running number of `invoice_number` in the `prefix` series, else None."""
        match = re.fullmatch(re.escape(prefix) + r'(\d+)', invoice_number or '')
        return int(match.group(1)) if match else None

    @classmethod
    def next_number(cls, gst, exclude_pk=None):
        settings = CompanySettings.get_settings()
        if gst:
            prefix, start = settings.invoice_prefix, settings.invoice_starting_number
        else:
            prefix, start = settings.non_gst_invoice_prefix, settings.non_gst_invoice_starting_number
        numbers = cls.all_objects.filter(invoice_number__startswith=prefix)
        if exclude_pk:
            numbers = numbers.exclude(pk=exclude_pk)
        used = [cls.series_number(n, prefix) for n in numbers.values_list('invoice_number', flat=True)]
        used = [n for n in used if n is not None]
        return f'{prefix}{max(used) + 1 if used else start}'

    def save(self, *args, **kwargs):
        settings = CompanySettings.get_settings()
        other_prefix = settings.non_gst_invoice_prefix if self.is_gst else settings.invoice_prefix
        # A new invoice, or one whose GST treatment changed so that its number
        # sits in the other series, takes the next number of its own series.
        # Hand-typed numbers that fit neither series are left alone, and so are
        # invoices whose treatment did not change: no-GST invoices numbered in
        # the GST series before the series split move only via renumber_invoices.
        stored = Invoice.all_objects.filter(pk=self.pk).values('tax_rate', 'gst_filing_status').first()
        treatment_changed = stored is None or (
            ((stored['tax_rate'] or 0) > 0 and stored['gst_filing_status'] != 'not_applicable') != self.is_gst
        )
        left_series = None
        if not self.invoice_number or (
            treatment_changed and self.series_number(self.invoice_number, other_prefix) is not None
        ):
            if self.invoice_number:
                left_series = (other_prefix, self.series_number(self.invoice_number, other_prefix))
                self._check_can_leave_series(*left_series)
                self.renumbered_from = self.invoice_number
            self.invoice_number = self.next_number(self.is_gst, exclude_pk=self.pk)
            update_fields = kwargs.get('update_fields')
            if update_fields is not None:
                kwargs['update_fields'] = set(update_fields) | {'invoice_number', 'renumbered_from'}
        with transaction.atomic():
            super().save(*args, **kwargs)
            if left_series:
                self._close_gap(*left_series)

    def _later_in_series(self, prefix, number):
        later = []
        for inv in Invoice.all_objects.filter(invoice_number__startswith=prefix).exclude(pk=self.pk):
            n = self.series_number(inv.invoice_number, prefix)
            if n is not None and n > number:
                later.append((n, inv))
        return [inv for _, inv in sorted(later, key=lambda row: row[0])]

    def _check_can_leave_series(self, prefix, number):
        """Moving out of a series shifts every later invoice down one, so a
        number already reported in a GST return must not move."""
        old = Invoice.all_objects.filter(pk=self.pk).values_list('gst_filing_status', flat=True).first()
        if old == 'filed':
            raise ValidationError(
                f'{self.invoice_number} is already filed in GSTR, so it cannot move out of the GST series. '
                'Issue a credit note instead.'
            )
        filed = [i.invoice_number for i in self._later_in_series(prefix, number) if i.gst_filing_status == 'filed']
        if filed:
            raise ValidationError(
                f'Moving {self.invoice_number} out of its series would renumber invoices already filed in GSTR '
                f'({", ".join(filed)}). Issue a credit note instead.'
            )

    def _close_gap(self, prefix, number):
        # Ascending, so each invoice moves into the number just freed below it.
        for inv in self._later_in_series(prefix, number):
            Invoice.all_objects.filter(pk=inv.pk).update(
                invoice_number=f'{prefix}{number}', renumbered_from=inv.invoice_number,
            )
            number += 1

    @property
    def balance_due(self):
        return self.total_amount - self.amount_paid

    @property
    def is_overdue(self):
        if self.due_date and self.status not in ['paid', 'cancelled']:
            return timezone.now().date() > self.due_date
        return False

    @property
    def days_until_due(self):
        if self.due_date:
            delta = self.due_date - timezone.now().date()
            return delta.days
        return 0

    @property
    def cgst_amount(self):
        """Calculate CGST (half of total tax)"""
        from decimal import Decimal
        return (self.tax_amount or Decimal('0')) / 2

    @property
    def sgst_amount(self):
        """Calculate SGST (half of total tax)"""
        from decimal import Decimal
        return (self.tax_amount or Decimal('0')) / 2

    @property
    def half_tax_rate(self):
        """Half of tax rate for CGST/SGST display"""
        from decimal import Decimal
        tax_rate = self.tax_rate if self.tax_rate is not None else Decimal('0')
        return tax_rate / 2

    def calculate_totals(self):
        from decimal import Decimal
        # Values assigned before save() may be int/float/str (e.g. from API
        # payloads); coerce to Decimal so the arithmetic never mixes types.
        self.subtotal = sum((item.amount for item in self.items.all()), Decimal('0'))
        taxable_amount = self.subtotal - Decimal(str(self.discount or 0))
        tax_rate = Decimal(str(self.tax_rate or 0))
        self.tax_amount = taxable_amount * (tax_rate / Decimal('100'))
        self.total_amount = taxable_amount + self.tax_amount
        self.save()

    def update_payment_status(self):
        if self.amount_paid >= self.total_amount:
            self.status = 'paid'
        elif self.amount_paid > 0:
            self.status = 'partial'
        elif self.is_overdue:
            self.status = 'overdue'
        self.save()


class InvoiceItem(models.Model):
    """Line items for invoices"""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    invoice = models.ForeignKey(Invoice, on_delete=models.CASCADE, related_name='items')
    description = models.CharField(max_length=500)
    details = models.TextField(blank=True)
    quantity = models.DecimalField(max_digits=10, decimal_places=2, default=1)
    unit_price = models.DecimalField(max_digits=12, decimal_places=2)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    order = models.IntegerField(default=0)

    class Meta:
        ordering = ['order']

    def save(self, *args, **kwargs):
        # API payloads may hand over strings or floats; multiply as Decimals.
        self.amount = Decimal(str(self.quantity)) * Decimal(str(self.unit_price))
        super().save(*args, **kwargs)


class Payment(models.Model):
    """Payment tracking model"""
    METHOD_CHOICES = [
        ('bank_transfer', 'Bank Transfer'),
        ('upi', 'UPI'),
        ('cash', 'Cash'),
        ('cheque', 'Cheque'),
        ('card', 'Card'),
        ('paypal', 'PayPal'),
        ('other', 'Other'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    invoice = models.ForeignKey(Invoice, on_delete=models.CASCADE, related_name='payments')
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    payment_date = models.DateField(default=timezone.now)
    payment_method = models.CharField(max_length=20, choices=METHOD_CHOICES, default='bank_transfer')
    transaction_id = models.CharField(max_length=100, blank=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    objects = GSTPaymentManager()
    all_objects = models.Manager()

    class Meta:
        ordering = ['-payment_date']
        base_manager_name = 'all_objects'

    def __str__(self):
        return f"Payment of ₹{self.amount} for {self.invoice.invoice_number}"

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        self._recompute_invoice_totals()

    def delete(self, *args, **kwargs):
        invoice = self.invoice
        super().delete(*args, **kwargs)
        total_paid = invoice.all_payments.aggregate(total=models.Sum('amount'))['total'] or 0
        invoice.amount_paid = total_paid
        invoice.update_payment_status()

    def _recompute_invoice_totals(self):
        total_paid = self.invoice.all_payments.aggregate(total=models.Sum('amount'))['total'] or 0
        self.invoice.amount_paid = total_paid
        self.invoice.update_payment_status()


class CompanySettings(models.Model):
    """Singleton model for company settings"""
    company_name = models.CharField(max_length=255, default='Ralfiz Technologies')
    tagline = models.CharField(max_length=255, blank=True)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=20, blank=True)
    address = models.TextField(blank=True)
    gst_number = models.CharField(max_length=20, blank=True, verbose_name='GST Number')
    pan_number = models.CharField(max_length=20, blank=True, verbose_name='PAN Number')
    hsn_code = models.CharField(max_length=20, blank=True, verbose_name='HSN/SAC Code', help_text='HSN code for goods or SAC code for services')
    logo = models.FileField(upload_to='company/', blank=True, help_text='Accepts PNG, JPG, or SVG files')

    # Countersignature block, stamped onto signed agreements
    authorized_signature = models.FileField(
        upload_to='company/', blank=True,
        help_text='Signature image stamped on signed agreements. Transparent PNG works best.')
    company_seal = models.FileField(
        upload_to='company/', blank=True,
        help_text='Company seal or stamp shown beside the signature. Transparent PNG works best.')
    signatory_name = models.CharField(
        max_length=200, blank=True,
        help_text='Name printed under the company signature, e.g. Jobin Sebastian')
    signatory_designation = models.CharField(
        max_length=200, blank=True, default='Authorized Representative',
        help_text='Printed under the signatory name')

    # Bank Details
    bank_name = models.CharField(max_length=100, blank=True)
    bank_account_number = models.CharField(max_length=50, blank=True)
    bank_ifsc = models.CharField(max_length=20, blank=True, verbose_name='IFSC Code')
    bank_branch = models.CharField(max_length=100, blank=True)
    upi_id = models.CharField(max_length=100, blank=True, verbose_name='UPI ID')
    account_holder_name = models.CharField(max_length=200, blank=True)

    # Where payments for no-GST invoices go. Left blank, those invoices show
    # the bank details above.
    ng_account_holder_name = models.CharField(max_length=200, blank=True, verbose_name='No-GST account holder name')
    ng_bank_name = models.CharField(max_length=100, blank=True, verbose_name='No-GST bank name')
    ng_bank_account_number = models.CharField(max_length=50, blank=True, verbose_name='No-GST account number')
    ng_bank_ifsc = models.CharField(max_length=20, blank=True, verbose_name='No-GST IFSC code')
    ng_bank_branch = models.CharField(max_length=100, blank=True, verbose_name='No-GST branch')
    ng_upi_id = models.CharField(max_length=100, blank=True, verbose_name='No-GST UPI ID')

    # Default settings
    invoice_prefix = models.CharField(max_length=10, default='INVRT', help_text='Prefix for invoice numbers (e.g., INVRT)')
    invoice_starting_number = models.IntegerField(default=201, help_text='Starting number for invoices (used when no invoices exist)')
    non_gst_invoice_prefix = models.CharField(max_length=10, default='NG', help_text='Prefix for invoices without GST, which are numbered separately')
    non_gst_invoice_starting_number = models.IntegerField(default=1, help_text='Starting number for invoices without GST (used when none exist with the current prefix)')
    quote_prefix = models.CharField(max_length=10, default='QT')
    quote_starting_number = models.IntegerField(default=1, help_text='Starting number for quotes (used when no quotes exist with the current prefix)')
    default_tax_rate = models.DecimalField(max_digits=5, decimal_places=2, default=18)
    default_quote_validity_days = models.IntegerField(default=30, help_text='Default number of days a quote is valid')
    default_payment_terms = models.CharField(max_length=50, default='50-50', blank=True, help_text='Default payment terms for quotes')
    invoice_terms = models.TextField(blank=True)
    quote_terms = models.TextField(blank=True)

    # Email Settings
    smtp_host = models.CharField(max_length=255, blank=True, verbose_name='SMTP Host')
    smtp_port = models.IntegerField(default=587, verbose_name='SMTP Port')
    smtp_user = models.CharField(max_length=255, blank=True, verbose_name='SMTP Username')
    smtp_password = models.CharField(max_length=255, blank=True, verbose_name='SMTP Password')
    smtp_use_tls = models.BooleanField(default=True, verbose_name='Use TLS')
    from_email = models.EmailField(blank=True, verbose_name='From Email')

    # ============================================
    # RetailEase App Configuration
    # ============================================
    # Google OAuth for backup
    google_client_id = models.CharField(
        max_length=200, blank=True,
        verbose_name='Google OAuth Client ID (Desktop)',
        help_text='OAuth 2.0 Client ID for Windows/Linux (Desktop type in Google Cloud Console)'
    )
    google_client_id_ios = models.CharField(
        max_length=200, blank=True,
        verbose_name='Google OAuth Client ID (iOS/macOS)',
        help_text='OAuth 2.0 Client ID for iOS & macOS (iOS type in Google Cloud Console)'
    )
    google_client_id_android = models.CharField(
        max_length=200, blank=True,
        verbose_name='Google OAuth Client ID (Android)',
        help_text='OAuth 2.0 Client ID for Android (Android type in Google Cloud Console)'
    )
    google_reversed_client_id = models.CharField(
        max_length=200, blank=True,
        verbose_name='Reversed Client ID (for iOS/macOS)',
        help_text='e.g., com.googleusercontent.apps.xxxxx - Used for URL scheme callback'
    )

    # RetailEase Feature Flags
    retailease_google_drive_enabled = models.BooleanField(default=True, verbose_name='Google Drive Backup')
    retailease_server_backup_enabled = models.BooleanField(default=True, verbose_name='Server Backup')
    retailease_local_backup_enabled = models.BooleanField(default=True, verbose_name='Local Backup')

    # RetailEase App Version
    retailease_min_version = models.CharField(max_length=20, default='1.0.0', verbose_name='Min App Version')
    retailease_latest_version = models.CharField(max_length=20, default='1.0.0', verbose_name='Latest App Version')
    retailease_update_url = models.URLField(blank=True, verbose_name='App Update URL')
    retailease_force_update = models.BooleanField(default=False, verbose_name='Force Update')

    # Maintenance Mode
    retailease_maintenance_mode = models.BooleanField(default=False, verbose_name='Maintenance Mode')
    retailease_maintenance_message = models.TextField(blank=True, verbose_name='Maintenance Message')

    # Support
    retailease_support_email = models.EmailField(default='support@ralfizdigital.in', verbose_name='Support Email')
    retailease_support_phone = models.CharField(max_length=20, blank=True, verbose_name='Support Phone')
    retailease_support_whatsapp = models.CharField(max_length=20, blank=True, verbose_name='Support WhatsApp')

    # ============================================
    # InterioDesk App Configuration
    # ============================================
    interiodesk_min_version = models.CharField(max_length=20, default='1.0.0', verbose_name='InterioDesk Min Version')
    interiodesk_latest_version = models.CharField(max_length=20, default='1.0.0', verbose_name='InterioDesk Latest Version')
    interiodesk_update_url_macos = models.URLField(blank=True, verbose_name='InterioDesk Update URL (macOS)')
    interiodesk_update_url_windows = models.URLField(blank=True, verbose_name='InterioDesk Update URL (Windows)')
    interiodesk_file_macos = models.FileField(upload_to='interiodesk/releases/', blank=True, verbose_name='InterioDesk macOS Installer (.dmg)')
    interiodesk_file_windows = models.FileField(upload_to='interiodesk/releases/', blank=True, verbose_name='InterioDesk Windows Installer (.exe)')
    interiodesk_force_update = models.BooleanField(default=False, verbose_name='InterioDesk Force Update')
    interiodesk_maintenance_mode = models.BooleanField(default=False, verbose_name='InterioDesk Maintenance Mode')
    interiodesk_maintenance_message = models.TextField(blank=True, verbose_name='InterioDesk Maintenance Message')
    interiodesk_release_notes = models.TextField(blank=True, verbose_name='InterioDesk Release Notes')

    class Meta:
        verbose_name = 'Company Settings'
        verbose_name_plural = 'Company Settings'

    def __str__(self):
        return self.company_name

    def save(self, *args, **kwargs):
        # Ensure only one instance exists
        self.pk = 1
        super().save(*args, **kwargs)

    @cached_property
    def logo_data_uri(self):
        """The logo inlined as a base64 data URI, or '' if unavailable.

        PDF templates must use this rather than ``logo.url``. WeasyPrint would
        otherwise have to fetch ``/media/...`` back over HTTP while rendering,
        which silently yields no logo whenever that request cannot be made --
        and produces nothing at all when the file is missing from the media
        volume, as happened in production.

        Returns '' on any failure so templates fall back to the letter mark.
        """
        if not self.logo:
            return ''

        name = (self.logo.name or '').lower()
        mime = {
            '.png': 'image/png',
            '.jpg': 'image/jpeg',
            '.jpeg': 'image/jpeg',
            '.gif': 'image/gif',
            '.webp': 'image/webp',
            '.svg': 'image/svg+xml',
        }.get(os.path.splitext(name)[1])
        if mime is None:
            return ''

        try:
            with self.logo.open('rb') as fh:
                raw = fh.read()
        except (FileNotFoundError, OSError, ValueError):
            # File recorded in the database but absent from storage.
            return ''

        if mime == 'image/svg+xml':
            # A DOCTYPE sends the renderer off to fetch w3.org for the DTD,
            # which stalls or fails inside a container.
            raw = re.sub(rb'<!DOCTYPE[^>]*>', b'', raw)
            raw = re.sub(rb'<\?xml[^>]*\?>', b'', raw).strip()

        return 'data:%s;base64,%s' % (mime, base64.b64encode(raw).decode('ascii'))

    def payment_details(self, gst=True):
        """Bank and UPI details to print on an invoice.

        No-GST invoices use the separate no-GST account when one is entered.
        """
        if not gst and (self.ng_bank_account_number or self.ng_upi_id):
            return {
                'holder': self.ng_account_holder_name, 'bank': self.ng_bank_name,
                'account': self.ng_bank_account_number, 'ifsc': self.ng_bank_ifsc,
                'branch': self.ng_bank_branch, 'upi': self.ng_upi_id,
            }
        return {
            'holder': self.account_holder_name, 'bank': self.bank_name,
            'account': self.bank_account_number, 'ifsc': self.bank_ifsc,
            'branch': self.bank_branch, 'upi': self.upi_id,
        }

    # Claude API key for the AI features (PULSE, Social Hub, agreement and leave
    # drafts). Encrypted at rest; the owner sets it in Settings > AI. When blank the
    # ANTHROPIC_API_KEY environment variable is used (see core/ai_keys.py).
    anthropic_api_key = EncryptedTextField(blank=True)
    anthropic_key_updated_at = models.DateTimeField(null=True, blank=True)
    anthropic_key_updated_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True,
                                                 related_name='+')

    # Work calendar (HR > Calendar). Weekly off days are weekday numbers, Monday=0
    # ... Sunday=6, comma separated. Leave ending before leave_count_from is kept
    # but no longer shown or counted anywhere.
    intern_weekly_off = models.CharField(max_length=20, default='5,6', blank=True)
    staff_weekly_off = models.CharField(max_length=20, default='6', blank=True)
    leave_count_from = models.DateField(null=True, blank=True)

    @classmethod
    def get_settings(cls):
        obj, created = cls.objects.get_or_create(pk=1)
        return obj


class Expense(models.Model):
    """Expense tracking model"""
    CATEGORY_CHOICES = [
        ('travel', 'Travel'),
        ('software', 'Software & Subscriptions'),
        ('hardware', 'Hardware & Equipment'),
        ('office', 'Office Supplies'),
        ('marketing', 'Marketing & Advertising'),
        ('professional', 'Professional Services'),
        ('utilities', 'Utilities'),
        ('meals', 'Meals & Entertainment'),
        ('other', 'Other'),
    ]

    PAYMENT_METHOD_CHOICES = [
        ('bank_transfer', 'Bank Transfer'),
        ('upi', 'UPI'),
        ('cash', 'Cash'),
        ('card', 'Credit/Debit Card'),
        ('other', 'Other'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    category = models.CharField(max_length=20, choices=CATEGORY_CHOICES)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    date = models.DateField(default=timezone.now)
    vendor = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    receipt = models.FileField(upload_to='receipts/', blank=True, null=True)
    project = models.ForeignKey(Project, on_delete=models.SET_NULL, null=True, blank=True, related_name='expenses')
    is_billable = models.BooleanField(default=False)
    payment_method = models.CharField(max_length=20, choices=PAYMENT_METHOD_CHOICES, default='bank_transfer')
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-date', '-created_at']

    def __str__(self):
        return f"{self.vendor} - ₹{self.amount} ({self.get_category_display()})"


class OpeningBalance(models.Model):
    """Opening cash balances snapshot at the start of a financial year (or any cutover).

    Multiple rows allowed so each FY's opening position is preserved.
    The 'current' opening balance is the most recent row by as_of_date.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    label = models.CharField(max_length=50, help_text='e.g. "FY 2026-27"')
    as_of_date = models.DateField(help_text='Balances are effective from this date')
    cash_in_hand = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    cash_in_account = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    accounts_receivable = models.DecimalField(
        max_digits=14, decimal_places=2, default=0,
        help_text='Total outstanding from clients carried into this FY (preserved when invoices are wiped).'
    )
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-as_of_date', '-created_at']

    def __str__(self):
        return f"{self.label} ({self.as_of_date})"

    @classmethod
    def current(cls):
        return cls.objects.order_by('-as_of_date', '-created_at').first()


class BankAccount(models.Model):
    """A money bucket: cash on hand or a bank account.

    Each Payment / Expense / InternalTransfer attributes to one of these.
    There must be exactly one is_cash row and exactly one is_primary_bank
    row at any time (enforced in save()); these are the defaults used to
    place legacy Payment.payment_method / Expense.payment_method values.
    """
    ACCOUNT_TYPE_CHOICES = [
        ('cash', 'Cash on Hand'),
        ('bank', 'Bank Account'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=100, help_text='e.g. "Primary Current Account", "Joint Savings"')
    account_type = models.CharField(max_length=10, choices=ACCOUNT_TYPE_CHOICES, default='bank')
    bank_name = models.CharField(max_length=100, blank=True)
    account_number = models.CharField(max_length=40, blank=True)
    ifsc = models.CharField(max_length=20, blank=True)
    branch = models.CharField(max_length=100, blank=True)
    upi_id = models.CharField(max_length=100, blank=True)
    opening_balance = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    opening_date = models.DateField(default=timezone.now)
    is_active = models.BooleanField(default=True)
    is_primary_bank = models.BooleanField(default=False, help_text='Default bucket for non-cash Payment/Expense methods. Exactly one.')
    is_cash = models.BooleanField(default=False, help_text='Default bucket for cash Payment/Expense. Exactly one.')
    display_order = models.IntegerField(default=0)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['display_order', 'name']

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if self.is_primary_bank:
            BankAccount.objects.exclude(pk=self.pk).filter(is_primary_bank=True).update(is_primary_bank=False)
        if self.is_cash:
            BankAccount.objects.exclude(pk=self.pk).filter(is_cash=True).update(is_cash=False)
        super().save(*args, **kwargs)

    @property
    def account_number_last4(self):
        return self.account_number[-4:] if self.account_number else ''

    def resolved_payment_methods(self):
        """Which Payment.payment_method values land in this account."""
        if self.is_cash:
            return ['cash']
        if self.is_primary_bank:
            return ['bank_transfer', 'upi', 'card', 'paypal', 'cheque']
        return []

    def resolved_expense_methods(self):
        """Which Expense.payment_method values flow out of this account."""
        if self.is_cash:
            return ['cash']
        if self.is_primary_bank:
            return ['bank_transfer', 'upi', 'card']
        return []


class InternalTransfer(models.Model):
    """Movement of money between two of our own BankAccounts.

    NOT income or expense - the company's total assets are unchanged;
    only the distribution across accounts shifts. Reported separately
    from P&L for transparency.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    from_account = models.ForeignKey(BankAccount, on_delete=models.PROTECT, related_name='transfers_out')
    to_account = models.ForeignKey(BankAccount, on_delete=models.PROTECT, related_name='transfers_in')
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    date = models.DateField(default=timezone.now, help_text='Transfer date. May be future-dated for scheduled transfers.')
    reference = models.CharField(max_length=100, blank=True, help_text='UPI ref / cheque no / transaction id')
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey('auth.User', on_delete=models.SET_NULL, null=True, blank=True, related_name='internal_transfers')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-date', '-created_at']
        constraints = [
            models.CheckConstraint(
                condition=~models.Q(from_account=models.F('to_account')),
                name='internaltransfer_from_to_distinct'
            ),
            models.CheckConstraint(
                condition=models.Q(amount__gt=0),
                name='internaltransfer_amount_positive'
            ),
        ]

    def __str__(self):
        return f"{self.from_account} → {self.to_account} ₹{self.amount} ({self.date})"

    def clean(self):
        from django.core.exceptions import ValidationError
        if self.from_account_id and self.to_account_id and self.from_account_id == self.to_account_id:
            raise ValidationError('Source and destination accounts must be different.')
        if self.amount is not None and self.amount <= 0:
            raise ValidationError({'amount': 'Amount must be greater than zero.'})


class FYResetEvent(models.Model):
    """Audit record of every Financial Year reset (data wipe).

    Captures who ran the reset, when, what was wiped, and the financial
    position at that moment so the action is traceable after the
    underlying invoices/payments/expenses are gone.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    ran_at = models.DateTimeField(auto_now_add=True)
    ran_by = models.ForeignKey(
        'auth.User', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='fy_resets'
    )
    invoices_wiped = models.IntegerField(default=0)
    payments_wiped = models.IntegerField(default=0)
    expenses_wiped = models.IntegerField(default=0)
    leads_wiped = models.IntegerField(default=0)
    outstanding_receivables = models.DecimalField(
        max_digits=14, decimal_places=2, default=0,
        help_text='Sum of unpaid invoice balance_due at the moment of reset.'
    )
    opening_balance = models.ForeignKey(
        OpeningBalance, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='resets',
        help_text='Opening balance active when the reset ran (carries receivables forward).'
    )
    invoice_prefix_after = models.CharField(max_length=10, blank=True)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ['-ran_at']

    def __str__(self):
        return f"FY reset on {self.ran_at:%d %b %Y %H:%M} by {self.ran_by or 'unknown'}"


class TeamMember(models.Model):
    """Team member model for task assignment"""
    ROLE_CHOICES = [
        ('developer', 'Developer'),
        ('designer', 'Designer'),
        ('project_manager', 'Project Manager'),
        ('qa', 'QA Engineer'),
        ('devops', 'DevOps'),
        ('digital_marketing', 'Digital Marketing'),
        ('growth_outreach', 'Growth and Outreach Executive'),
        ('other', 'Other'),
    ]

    EMPLOYMENT_TYPE_CHOICES = [
        ('permanent', 'Permanent'),
        ('contract', 'Contract'),
        ('freelancer', 'Freelancer'),
        ('intern', 'Intern'),
    ]

    # Staff department -> board role, for team members made from a staff record.
    DEPARTMENT_ROLES = {'engineering': 'developer', 'software': 'developer', 'design': 'designer',
                        'marketing': 'digital_marketing', 'sales': 'growth_outreach'}

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.OneToOneField(User, on_delete=models.CASCADE, null=True, blank=True, related_name='team_profile')
    name = models.CharField(max_length=255)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=20, blank=True)
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default='developer')
    employment_type = models.CharField(max_length=20, choices=EMPLOYMENT_TYPE_CHOICES, default='permanent')
    monthly_salary = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True, help_text='For permanent employees')
    hourly_rate = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True, help_text='For freelancers')
    is_active = models.BooleanField(default=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['name']

    def __str__(self):
        return f"{self.name} ({self.get_role_display()})"

    @property
    def is_freelancer(self):
        return self.employment_type == 'freelancer'

    @property
    def is_team_member(self):
        """Check if this user is a team member (not admin)"""
        return self.user is not None and not self.user.is_superuser

    @property
    def is_intern(self):
        return self.employment_type == 'intern'

    @classmethod
    def match_employee(cls, employee, active_only=True):
        """The TeamMember that stands for a staff Employee on project boards.

        Staff logins are Employees; boards and project teams use TeamMembers.
        Linking the login itself would let it out of the staff portal
        (StaffConfinementMiddleware), so match instead: same login, else same
        email, else the one TeamMember with exactly the same name.
        """
        qs = cls.objects.filter(is_active=True) if active_only else cls.objects.all()
        member = qs.filter(user=employee.user).first()
        email = (employee.user.email or '').strip()
        if member is None and email:
            member = qs.filter(email__iexact=email).first()
        if member is None:
            by_name = list(qs.filter(name__iexact=employee.full_name.strip())[:2])
            if len(by_name) == 1:
                member = by_name[0]
        return member

    def staff_employee(self):
        """The active staff Employee this team member stands for (the reverse of
        match_employee): same login, else same email, else the one with the same name."""
        from employees.models import Employee
        staff = Employee.objects.filter(status='active').select_related('user')
        if self.user_id:
            found = staff.filter(user_id=self.user_id).first()
            if found:
                return found
        if (self.email or '').strip():
            found = staff.filter(user__email__iexact=self.email.strip()).first()
            if found:
                return found
        name = self.name.strip().lower()
        same = [e for e in staff if e.full_name.strip().lower() == name]
        return same[0] if len(same) == 1 else None

    @classmethod
    def for_employee(cls, employee):
        """Find or create the TeamMember for a staff Employee (never sets user)."""
        member = cls.match_employee(employee, active_only=False)
        if member is not None:
            if not member.is_active:
                member.is_active = True
                member.save(update_fields=['is_active', 'updated_at'])
            return member
        is_intern = employee.role == 'intern' or employee.employment_type == 'intern'
        return cls.objects.create(
            name=employee.full_name.strip(),
            email=(employee.user.email or '').strip(),
            phone=employee.phone or '',
            role=cls.DEPARTMENT_ROLES.get(employee.department, 'other'),
            employment_type='intern' if is_intern else 'contract' if employee.employment_type == 'contract' else 'permanent',
            notes=f'Added from staff record {employee.employee_id} for project teams.',
        )


class ProjectLink(models.Model):
    """A link to share on a project: a design, a preview build, the live site."""
    TYPE_CHOICES = [
        ('design', 'Design'),
        ('preview', 'Preview'),
        ('live', 'Live site'),
        ('document', 'Document'),
        ('other', 'Other'),
    ]
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey('Project', on_delete=models.CASCADE, related_name='links')
    title = models.CharField(max_length=120)
    url = models.URLField(max_length=500)
    link_type = models.CharField(max_length=10, choices=TYPE_CHOICES, default='design')
    note = models.CharField(max_length=255, blank=True)
    visible_to_client = models.BooleanField(default=True)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return self.title

    @property
    def icon(self):
        return {'design': 'fa-pen-ruler', 'preview': 'fa-eye', 'live': 'fa-globe',
                'document': 'fa-file-lines'}.get(self.link_type, 'fa-link')

    @property
    def host(self):
        from urllib.parse import urlparse
        return urlparse(self.url).netloc.removeprefix('www.')


class ProjectNote(models.Model):
    """Staff-only working notes on a project: staging links, setup steps,
    temporary development logins. The body is encrypted in the database."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey('Project', on_delete=models.CASCADE, related_name='note_entries')
    title = models.CharField(max_length=150)
    body = EncryptedTextField(blank=True)
    pinned = models.BooleanField(default=False)
    share_with_team = models.BooleanField(
        default=False, help_text='Show this note to the project team in the staff portal.')
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    updated_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-pinned', '-updated_at']

    def __str__(self):
        return self.title


class _PrivateStorage(FileSystemStorage):
    """MEDIA_ROOT/private/, which config/urls.py never serves. Follows
    MEDIA_ROOT changes (override_settings in tests) like the default storage."""
    @cached_property
    def base_location(self):
        return os.path.join(settings.MEDIA_ROOT, 'private')


def _private_storage():
    return _PrivateStorage(base_url=None)


def project_file_path(instance, filename):
    return f'project_files/{instance.project_id}/{uuid.uuid4().hex[:8]}_{os.path.basename(filename)}'


class ProjectFile(models.Model):
    """Staff-only project files: source zips, signing keystores (.jks),
    builds, assets. Stored under media/private/ and only downloadable
    through a login-protected view."""
    CATEGORY_CHOICES = [
        ('source', 'Source code'),
        ('keystore', 'Keystore / signing key'),
        ('build', 'Build (APK, IPA, installer)'),
        ('design', 'Design / assets'),
        ('document', 'Document'),
        ('other', 'Other'),
    ]
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey('Project', on_delete=models.CASCADE, related_name='files')
    file = models.FileField(upload_to=project_file_path, storage=_private_storage, max_length=300)
    name = models.CharField(max_length=255)
    category = models.CharField(max_length=10, choices=CATEGORY_CHOICES, default='other')
    note = models.CharField(max_length=255, blank=True)
    size = models.BigIntegerField(default=0)
    uploaded_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return self.name

    @property
    def icon(self):
        return {'source': 'fa-file-zipper', 'keystore': 'fa-key', 'build': 'fa-mobile-screen',
                'design': 'fa-pen-ruler', 'document': 'fa-file-lines'}.get(self.category, 'fa-file')


class Task(models.Model):
    """Task management model"""
    STATUS_CHOICES = [
        ('backlog', 'Backlog'),
        ('todo', 'To Do'),
        ('in_progress', 'In Progress'),
        ('review', 'In Review'),
        ('completed', 'Completed'),
    ]

    PRIORITY_CHOICES = [
        ('low', 'Low'),
        ('medium', 'Medium'),
        ('high', 'High'),
        ('urgent', 'Urgent'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    title = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name='tasks')
    assigned_to = models.ForeignKey(TeamMember, on_delete=models.SET_NULL, null=True, blank=True, related_name='tasks')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='todo')
    priority = models.CharField(max_length=10, choices=PRIORITY_CHOICES, default='medium')
    due_date = models.DateField(null=True, blank=True)
    completed_date = models.DateField(null=True, blank=True)
    category = models.CharField(max_length=60, blank=True, help_text='Board label, e.g. "Website Design" or "Mobile App".')
    progress = models.PositiveSmallIntegerField(default=0, help_text='Percent done, 0-100.')
    # Planning and code links (backlog & weekly planning).
    sprint = models.ForeignKey('ProjectSprint', on_delete=models.SET_NULL, null=True, blank=True,
                               related_name='tasks')
    code = models.CharField(max_length=16, blank=True, db_index=True, help_text='e.g. ALW-017')
    branch_name = models.CharField(max_length=120, blank=True)
    pr_url = models.URLField(max_length=500, blank=True, verbose_name='Pull request link')
    status_changed_at = models.DateTimeField(null=True, blank=True)
    # Jira-style: type, epic, and (for bugs) how to reproduce and which card it broke.
    ISSUE_TYPES = [('task', 'Task'), ('bug', 'Bug'), ('story', 'Story')]
    issue_type = models.CharField(max_length=10, choices=ISSUE_TYPES, default='task')
    steps_to_reproduce = models.TextField(blank=True)
    found_in = models.ForeignKey('self', on_delete=models.SET_NULL, null=True, blank=True,
                                 related_name='bugs', help_text='The card this bug was found in.')
    epic = models.ForeignKey('ProjectEpic', on_delete=models.SET_NULL, null=True, blank=True,
                             related_name='tasks')
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-priority', 'due_date', '-created_at']
        constraints = [
            models.UniqueConstraint(fields=['project', 'code'], condition=~models.Q(code=''),
                                    name='task_code_unique_per_project'),
        ]

    def __str__(self):
        return f'{self.code} {self.title}' if self.code else self.title

    @property
    def is_backlog(self):
        return self.status == 'backlog'

    @property
    def checklist_progress(self):
        """(done, total) for the Done-when checklist."""
        items = list(self.checklist.all())
        return sum(1 for c in items if c.is_done), len(items)

    @property
    def progress_percent(self):
        """Progress for the board: a finished task always reads 100%."""
        if self.status == 'completed':
            return 100
        return max(0, min(100, self.progress or 0))

    @property
    def blocked_by_open(self):
        """Cards that block this one and are not Completed yet."""
        if not hasattr(self, '_blockers'):
            self._blockers = [l.from_task for l in self.links_in.all()
                              if l.kind == 'blocks' and l.from_task.status != 'completed']
        return self._blockers

    @property
    def is_blocked(self):
        return bool(self.blocked_by_open)

    @property
    def stuck_days(self):
        """Working days (Sundays skipped) in In Progress; 0 for other columns."""
        if self.status != 'in_progress' or not self.status_changed_at:
            return 0
        from .task_rules import working_days_between
        return working_days_between(timezone.localdate(self.status_changed_at), timezone.localdate())

    @property
    def is_stuck(self):
        return self.stuck_days >= 2

    @property
    def is_overdue(self):
        if self.due_date and self.status not in ['completed', 'backlog']:
            return timezone.now().date() > self.due_date
        return False

    @property
    def client_visible_comment_count(self):
        return self.comments.filter(is_visible_to_client=True, is_deleted=False).count()

    @property
    def open_issue_count(self):
        return self.issues.filter(status__in=['open', 'in_progress']).count()

    @property
    def client_visible_issue_count(self):
        return self.issues.filter(is_visible_to_client=True).count()


class ProjectSprint(models.Model):
    """A week (sprint) of a project's plan. Its backlog cards go live when the lead starts it."""
    STATUS_CHOICES = [('planned', 'Planned'), ('active', 'Active'), ('done', 'Done')]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name='sprints')
    name = models.CharField(max_length=60)
    goal = models.CharField(max_length=255, blank=True)
    order = models.PositiveSmallIntegerField()
    start_date = models.DateField()
    end_date = models.DateField()
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default='planned')
    started_at = models.DateTimeField(null=True, blank=True)
    started_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    closed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['project', 'order']
        constraints = [
            models.UniqueConstraint(fields=['project', 'order'], name='sprint_order_unique'),
            models.UniqueConstraint(fields=['project'], condition=models.Q(status='active'),
                                    name='one_active_sprint_per_project'),
            models.CheckConstraint(condition=models.Q(end_date__gte=models.F('start_date')),
                                   name='sprint_dates_valid'),
        ]

    def __str__(self):
        return f'{self.project.name} · {self.name}'

    @property
    def label(self):
        return f'{self.name} · {self.start_date:%d %b} – {self.end_date:%d %b}'


class ProjectEpic(models.Model):
    """A feature that groups cards across weeks ("Pages & Sections"), with its own progress."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name='epics')
    name = models.CharField(max_length=80)
    color = models.CharField(max_length=7, default='#6366F1')
    description = models.TextField(blank=True)
    order = models.PositiveSmallIntegerField(default=0)
    is_closed = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['project', 'order', 'name']
        constraints = [models.UniqueConstraint(fields=['project', 'name'], name='epic_name_unique_per_project')]

    def __str__(self):
        return self.name


class TaskLink(models.Model):
    """from_task BLOCKS to_task (to_task waits until from_task is Completed), or the two relate."""
    KIND_CHOICES = [('blocks', 'Blocks'), ('relates', 'Relates to')]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    from_task = models.ForeignKey('Task', on_delete=models.CASCADE, related_name='links_out')
    to_task = models.ForeignKey('Task', on_delete=models.CASCADE, related_name='links_in')
    kind = models.CharField(max_length=10, choices=KIND_CHOICES, default='blocks')
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['from_task', 'to_task', 'kind'], name='task_link_unique'),
            models.CheckConstraint(condition=~models.Q(from_task=models.F('to_task')), name='task_link_not_self'),
        ]

    def __str__(self):
        return f'{self.from_task} {self.kind} {self.to_task}'


class TaskChecklistItem(models.Model):
    """One "Done when" line on a task."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    task = models.ForeignKey('Task', on_delete=models.CASCADE, related_name='checklist')
    text = models.CharField(max_length=255)
    is_done = models.BooleanField(default=False)
    done_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    done_at = models.DateTimeField(null=True, blank=True)
    order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ['task', 'order']

    def __str__(self):
        return self.text


class TaskAttachment(models.Model):
    """File/image attachments for tasks"""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name='attachments')
    file = models.FileField(upload_to='task_attachments/')
    name = models.CharField(max_length=255, blank=True)
    uploaded_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='task_attachments')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return self.name or self.file.name

    @property
    def file_extension(self):
        return self.file.name.split('.')[-1].lower() if self.file else ''

    @property
    def is_image(self):
        return self.file_extension in ('jpg', 'jpeg', 'png', 'gif', 'webp', 'svg')


class TaskComment(models.Model):
    """Threaded comments on tasks (Jira-style)."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name='comments')
    author = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='task_comments')
    body = models.TextField()
    parent = models.ForeignKey('self', on_delete=models.CASCADE, null=True, blank=True, related_name='replies')
    attachment = models.FileField(upload_to='task_comment_attachments/', blank=True, null=True)
    is_visible_to_client = models.BooleanField(default=False, help_text='If true, this comment appears in the client portal.')
    is_deleted = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['created_at']

    def __str__(self):
        return f'Comment by {self.author} on {self.task_id}'


class TaskIssue(models.Model):
    """Issues/bugs/blockers reported against a task."""
    SEVERITY_CHOICES = [
        ('low', 'Low'),
        ('medium', 'Medium'),
        ('high', 'High'),
        ('critical', 'Critical'),
    ]
    STATUS_CHOICES = [
        ('open', 'Open'),
        ('in_progress', 'In Progress'),
        ('resolved', 'Resolved'),
        ('closed', 'Closed'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name='issues')
    reporter = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='reported_task_issues')
    assignee = models.ForeignKey(TeamMember, on_delete=models.SET_NULL, null=True, blank=True, related_name='assigned_task_issues')
    title = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    severity = models.CharField(max_length=10, choices=SEVERITY_CHOICES, default='medium')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='open')
    is_visible_to_client = models.BooleanField(default=False)
    resolution = models.TextField(blank=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'[{self.severity}] {self.title}'

    @property
    def is_open(self):
        return self.status in ('open', 'in_progress')


class TaskActivity(models.Model):
    """Immutable activity log for a task (status changes, comments, issues)."""
    VERB_CHOICES = [
        ('created', 'Task Created'),
        ('status_changed', 'Status Changed'),
        ('priority_changed', 'Priority Changed'),
        ('assigned', 'Assigned'),
        ('commented', 'Commented'),
        ('issue_opened', 'Issue Opened'),
        ('issue_status_changed', 'Issue Status Changed'),
        ('issue_resolved', 'Issue Resolved'),
        ('attachment_added', 'Attachment Added'),
        ('sprint_started', 'Week Started'),
        ('sprint_changed', 'Week Changed'),
        ('pr_linked', 'Pull Request Linked'),
        ('checklist', 'Checklist Ticked'),
        ('edited', 'Edited'),
        ('linked', 'Linked'),
        ('unlinked', 'Unlinked'),
        ('epic_changed', 'Epic Changed'),
        ('unblocked', 'Unblocked'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name='activities')
    actor = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='task_activities')
    verb = models.CharField(max_length=32, choices=VERB_CHOICES)
    from_value = models.CharField(max_length=255, blank=True)
    to_value = models.CharField(max_length=255, blank=True)
    message = models.CharField(max_length=500, blank=True)
    is_visible_to_client = models.BooleanField(default=False)
    related_comment = models.ForeignKey(TaskComment, on_delete=models.SET_NULL, null=True, blank=True)
    related_issue = models.ForeignKey(TaskIssue, on_delete=models.SET_NULL, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name_plural = 'Task activities'

    def __str__(self):
        return f'{self.verb} on {self.task_id}'


class TimeEntry(models.Model):
    """Time tracking model"""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name='time_entries')
    task = models.ForeignKey(Task, on_delete=models.SET_NULL, null=True, blank=True, related_name='time_entries')
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='time_entries')
    description = models.TextField()
    hours = models.DecimalField(max_digits=5, decimal_places=2)
    date = models.DateField(default=timezone.now)
    is_billable = models.BooleanField(default=True)
    hourly_rate = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-date', '-created_at']
        verbose_name_plural = 'Time entries'

    def __str__(self):
        return f"{self.project.name} - {self.hours}h on {self.date}"

    @property
    def total_amount(self):
        if self.hourly_rate:
            return self.hours * self.hourly_rate
        return 0


class ActivityLog(models.Model):
    """Activity log for tracking all system changes"""
    ACTION_CHOICES = [
        ('created', 'Created'),
        ('updated', 'Updated'),
        ('deleted', 'Deleted'),
        ('viewed', 'Viewed'),
        ('sent', 'Sent'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name='activity_logs')
    action = models.CharField(max_length=20, choices=ACTION_CHOICES)
    model_name = models.CharField(max_length=100)
    object_id = models.CharField(max_length=100)
    object_repr = models.CharField(max_length=255)
    changes = models.JSONField(null=True, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    timestamp = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-timestamp']
        verbose_name_plural = 'Activity logs'

    def __str__(self):
        return f"{self.user} {self.action} {self.model_name} at {self.timestamp}"


class Document(models.Model):
    """Document attachments for clients, projects, invoices, quotes"""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    file = models.FileField(upload_to='documents/')
    name = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    uploaded_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name='uploaded_documents')

    # Generic foreign key to attach to any model
    content_type = models.ForeignKey(ContentType, on_delete=models.CASCADE)
    object_id = models.CharField(max_length=100)
    content_object = GenericForeignKey('content_type', 'object_id')

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return self.name

    @property
    def file_extension(self):
        return self.file.name.split('.')[-1].lower() if self.file else ''

    @property
    def file_size(self):
        try:
            return self.file.size
        except:
            return 0


class Partner(models.Model):
    """A partner / owner of the company. Tracks who put in capital and when."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=255)
    title = models.CharField(max_length=120, blank=True, help_text='e.g. "Managing Partner", "Founder"')
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=20, blank=True)
    join_date = models.DateField(default=timezone.now)
    is_active = models.BooleanField(default=True)
    photo = models.ImageField(upload_to='partners/', null=True, blank=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-is_active', 'name']

    def __str__(self):
        return self.name

    @property
    def total_contribution(self):
        from django.db.models import Sum
        return self.contributions.aggregate(t=Sum('amount'))['t'] or 0


class CapitalContribution(models.Model):
    """A capital injection by a partner.

    Cash and bank_transfer contributions credit the linked BankAccount
    automatically (see core.cash_position.compute_account_balance).
    Asset / in_kind contributions are recorded for capital-stack visibility
    only and do NOT affect cash position.
    """
    CONTRIBUTION_TYPE_CHOICES = [
        ('cash', 'Cash'),
        ('bank_transfer', 'Bank Transfer'),
        ('asset', 'Asset (in-kind, e.g. equipment)'),
        ('in_kind', 'Other in-kind'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    partner = models.ForeignKey(Partner, on_delete=models.CASCADE, related_name='contributions')
    date = models.DateField(default=timezone.now)
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    contribution_type = models.CharField(max_length=20, choices=CONTRIBUTION_TYPE_CHOICES, default='bank_transfer')
    bank_account = models.ForeignKey('BankAccount', on_delete=models.PROTECT, null=True, blank=True, related_name='capital_contributions', help_text='Required for cash / bank transfer types — credits this account.')
    description = models.CharField(max_length=255, blank=True)
    receipt = models.FileField(upload_to='capital_receipts/', null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-date', '-created_at']

    def __str__(self):
        return f"{self.partner.name} - ₹{self.amount} ({self.get_contribution_type_display()})"

    def affects_cash(self):
        return self.contribution_type in ('cash', 'bank_transfer')


class CompanyAsset(models.Model):
    """Non-cash company assets: rent advances, security deposits, equipment.

    Refundable deposits (rent advance, etc.) sit here until they're returned;
    they show up in the Total Assets calculation alongside cash positions but
    are NOT part of OpeningBalance (which is for FY rollover only).
    """
    ASSET_TYPE_CHOICES = [
        ('rent_deposit', 'Rent / Office Deposit'),
        ('security_deposit', 'Security Deposit'),
        ('equipment', 'Equipment'),
        ('vehicle', 'Vehicle'),
        ('other', 'Other'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=255, help_text='e.g. "Office rent advance", "Vehicle security deposit"')
    asset_type = models.CharField(max_length=20, choices=ASSET_TYPE_CHOICES, default='rent_deposit')
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    acquired_date = models.DateField(default=timezone.now)
    counterparty = models.CharField(max_length=255, blank=True, help_text='Landlord / vendor / who holds the deposit')
    expected_return_date = models.DateField(null=True, blank=True, help_text='When the deposit is expected to be refunded (leave blank for non-refundable assets)')
    is_refundable = models.BooleanField(default=True)
    is_active = models.BooleanField(default=True, help_text='Uncheck when the deposit has been refunded / asset disposed')
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-is_active', 'expected_return_date', '-created_at']

    def __str__(self):
        return f"{self.name} (₹{self.amount})"


class CompanyDocument(models.Model):
    """Company-level statutory / business documents (license, registration,
    partnership deed, rental agreement, insurance, etc.).

    Distinct from `Document` — that one attaches transactional files to
    clients/projects/invoices. This one tracks the company's own paperwork,
    with issue/expiry metadata so renewals can be flagged.
    """
    DOCUMENT_TYPE_CHOICES = [
        ('license', 'License'),
        ('registration', 'Registration'),
        ('agreement', 'Agreement'),
        ('partnership_deed', 'Partnership Deed'),
        ('insurance', 'Insurance'),
        ('other', 'Other'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    title = models.CharField(max_length=255, help_text='e.g. "GST Registration Certificate", "Office Rental Agreement"')
    document_type = models.CharField(max_length=20, choices=DOCUMENT_TYPE_CHOICES, default='other')
    file = models.FileField(upload_to='company_docs/')
    issue_date = models.DateField(null=True, blank=True)
    expiry_date = models.DateField(null=True, blank=True)
    issuer = models.CharField(max_length=255, blank=True, help_text='Authority/issuer (e.g. "GST Department", "ABC Insurance Co")')
    reference_number = models.CharField(max_length=100, blank=True, help_text='Doc / certificate / policy number')
    notes = models.TextField(blank=True)
    uploaded_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='uploaded_company_documents')

    # Optional attachment to a Partner / CompanyAsset / BankAccount (added later)
    content_type = models.ForeignKey(ContentType, on_delete=models.SET_NULL, null=True, blank=True)
    object_id = models.CharField(max_length=100, blank=True)
    content_object = GenericForeignKey('content_type', 'object_id')

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['expiry_date', '-created_at']

    def __str__(self):
        return self.title

    @property
    def is_expired(self):
        if self.expiry_date:
            return timezone.now().date() > self.expiry_date
        return False

    @property
    def is_expiring_soon(self):
        if self.expiry_date:
            return timezone.now().date() <= self.expiry_date <= timezone.now().date() + timedelta(days=30)
        return False

    @property
    def days_until_expiry(self):
        if self.expiry_date:
            return (self.expiry_date - timezone.now().date()).days
        return None

    @property
    def file_extension(self):
        return self.file.name.split('.')[-1].lower() if self.file else ''


class ProjectType(models.Model):
    """Configurable project types for client feature-request forms (Website, E-commerce, etc.)."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=80, unique=True)
    description = models.CharField(max_length=255, blank=True)
    sort_order = models.IntegerField(default=0)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['sort_order', 'name']

    def __str__(self):
        return self.name


class ProjectFeature(models.Model):
    """Feature options grouped under a ProjectType."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project_type = models.ForeignKey(ProjectType, on_delete=models.CASCADE, related_name='features')
    label = models.CharField(max_length=120)
    description = models.CharField(max_length=255, blank=True)
    sort_order = models.IntegerField(default=0)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['project_type', 'sort_order', 'label']
        unique_together = ['project_type', 'label']

    def __str__(self):
        return f"{self.project_type.name} - {self.label}"


def _gen_otp():
    import secrets
    return f"{secrets.randbelow(1000000):06d}"


class FeatureRequestLink(models.Model):
    """Shareable link for a client to select project features. OTP-gated, single-use."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    client = models.ForeignKey(Client, on_delete=models.CASCADE, related_name='feature_request_links')
    token = models.UUIDField(default=uuid.uuid4, unique=True, editable=False,
                             help_text='Opaque token used in the shareable URL')
    otp = models.CharField(max_length=6, default=_gen_otp,
                           help_text='6-digit OTP shown to the admin; shared manually with the client')
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True,
                                   related_name='created_feature_request_links')
    created_at = models.DateTimeField(auto_now_add=True)

    # Submission state
    submitted_at = models.DateTimeField(null=True, blank=True)
    selected_project_type = models.ForeignKey(ProjectType, on_delete=models.SET_NULL, null=True, blank=True,
                                              related_name='+')
    selected_features = models.ManyToManyField(ProjectFeature, blank=True, related_name='submissions')
    client_notes = models.TextField(blank=True, help_text='Free-form notes from the client')

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.client} - {'submitted' if self.is_submitted else 'pending'}"

    @property
    def is_submitted(self):
        return self.submitted_at is not None


class DailyTask(models.Model):
    """Lightweight daily to-do item, independent of project-bound Tasks.

    Used by the Daily Tasks dashboard (web + mobile owner app) for ad-hoc
    day-to-day work that may or may not be tied to a project.
    """
    STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('in_progress', 'In Progress'),
        ('done', 'Done'),
    ]
    PRIORITY_CHOICES = [
        ('low', 'Low'),
        ('medium', 'Medium'),
        ('high', 'High'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    title = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    date = models.DateField(default=timezone.localdate, help_text='The day this task is planned for')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending')
    priority = models.CharField(max_length=10, choices=PRIORITY_CHOICES, default='medium')
    assigned_to = models.ForeignKey(
        'TeamMember', on_delete=models.SET_NULL, null=True, blank=True, related_name='daily_tasks'
    )
    project = models.ForeignKey(
        'Project', on_delete=models.SET_NULL, null=True, blank=True, related_name='daily_tasks'
    )
    created_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True, related_name='created_daily_tasks'
    )
    completed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-date', 'status', '-created_at']

    def __str__(self):
        return self.title
from .client_agreement_models import ClientAgreement  # noqa: E402,F401
from .signoff_models import ProjectSignoff  # noqa: E402,F401
from .quote_link_models import QuoteLink  # noqa: E402,F401
from .handover_models import HandoverEvent, HandoverLink  # noqa: E402,F401
