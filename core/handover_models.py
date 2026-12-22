"""Handover links: a project's secrets and installation steps on one private page.

The code itself goes to the client through GitHub; the passwords, the .env file
and the installation instructions go through a link that needs a separate
passcode, expires, and can be closed. Secrets are encrypted at rest with the
same key as the credential vault (core/fields.py). Vault credentials are linked,
not copied, so there is only ever one stored copy of a password.

A link belongs to a normal project (sent to its client) or to a business-partner
joint project (sent to the partner). A joint project offers its own logins plus
those of the BMS project it is linked to.
"""
import secrets
import uuid
from datetime import timedelta
from urllib.parse import quote

from django.contrib.auth.models import User
from django.db import models
from django.urls import reverse
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac

from employees.agreement_models import generate_token

from .fields import EncryptedTextField

DEFAULT_EXPIRY_DAYS = 7
MAX_FAILED_ATTEMPTS = 5
UNLOCK_SECONDS = 30 * 60
# No 0/O, 1/I/L: the passcode is read out on the phone.
PASSCODE_ALPHABET = '23456789ABCDEFGHJKMNPQRSTUVWXYZ'


def default_handover_expiry():
    return timezone.now() + timedelta(days=DEFAULT_EXPIRY_DAYS)


def generate_passcode():
    code = ''.join(secrets.choice(PASSCODE_ALPHABET) for _ in range(8))
    return f'{code[:4]}-{code[4:]}'


def clean_passcode(value):
    return ''.join(ch for ch in str(value or '').upper() if ch.isalnum())


class HandoverLink(models.Model):
    """One private handover page for one project."""

    STATUS_ACTIVE = 'active'
    STATUS_CONFIRMED = 'confirmed'
    STATUS_CANCELLED = 'cancelled'
    STATUS_CHOICES = [
        (STATUS_ACTIVE, 'Active'),
        (STATUS_CONFIRMED, 'Received'),
        (STATUS_CANCELLED, 'Cancelled'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    token = models.CharField(max_length=64, unique=True, default=generate_token)
    passcode = EncryptedTextField(default=generate_passcode)
    # Exactly one of these two is set (see the constraint below).
    project = models.ForeignKey('core.Project', on_delete=models.CASCADE, null=True, blank=True,
                                related_name='handover_links')
    joint_project = models.ForeignKey('bizpartners.JointProject', on_delete=models.CASCADE, null=True,
                                      blank=True, related_name='handover_links')
    title = models.CharField(max_length=200)

    repo_url = models.URLField(blank=True)
    instructions = EncryptedTextField(blank=True)
    env_text = EncryptedTextField(blank=True)
    credentials = models.ManyToManyField('core.Credential', blank=True, related_name='handover_links')
    joint_credentials = models.ManyToManyField('bizpartners.JointCredential', blank=True,
                                               related_name='handover_links')

    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default=STATUS_ACTIVE)
    expires_at = models.DateTimeField(default=default_handover_expiry)
    max_views = models.PositiveIntegerField(null=True, blank=True, help_text='Blank = no limit')
    view_count = models.PositiveIntegerField(default=0)
    failed_attempts = models.PositiveIntegerField(default=0)
    confirmed_at = models.DateTimeField(null=True, blank=True)

    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name='handover_links_created')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [models.CheckConstraint(
            name='handover_one_project',
            condition=(models.Q(project__isnull=False, joint_project__isnull=True)
                       | models.Q(project__isnull=True, joint_project__isnull=False)))]

    def __str__(self):
        return f'{self.title} ({self.status_label})'

    # ---- Whose project, and who receives it ----
    @property
    def target(self):
        return self.joint_project if self.joint_project_id else self.project

    @property
    def project_name(self):
        return self.joint_project.title if self.joint_project_id else self.project.name

    @property
    def recipient(self):
        """The client or the business partner: both have name, email, phone and whatsapp."""
        return self.joint_project.partner if self.joint_project_id else self.project.client

    @property
    def project_url(self):
        if self.joint_project_id:
            return reverse('bizpartners:project', args=[self.joint_project_id]) + '#access'
        return reverse('project_detail', args=[self.project_id]) + '#credentials'

    @property
    def new_url(self):
        name = 'bizpartners:handover_new' if self.joint_project_id else 'handover_new'
        return reverse(name, args=[self.joint_project_id or self.project_id])

    def logins(self):
        """Both kinds of credential in one shape for the public page."""
        rows = []
        for c in self.joint_credentials.all():
            rows.append({'name': c.name, 'kind': c.get_kind_display(), 'host': c.url,
                         'username': c.username, 'password': c.password,
                         # The partner already sees these notes in the portal, unless the login is hidden there.
                         'notes': c.notes if c.shared_with_partner else ''})
        for c in self.credentials.all():
            server = f'{c.ip_address or ""}{":" if c.ip_address and c.port else ""}{c.port or ""}'
            rows.append({'name': c.name, 'kind': c.get_credential_type_display(), 'provider': c.provider,
                         'host': c.url, 'server': server, 'username': c.username,
                         'password': c.password, 'ssh_key': c.ssh_key})
        for row in rows:
            row['is_web'] = (row['host'] or '').startswith(('http://', 'https://'))
        return rows

    # ---- State ----
    @property
    def is_expired(self):
        return self.status == self.STATUS_ACTIVE and timezone.now() > self.expires_at

    @property
    def is_locked(self):
        return self.failed_attempts >= MAX_FAILED_ATTEMPTS

    @property
    def is_used_up(self):
        return self.max_views is not None and self.view_count >= self.max_views

    @property
    def is_live(self):
        """Someone who has already unlocked the page may keep reading it."""
        return self.status == self.STATUS_ACTIVE and not self.is_expired

    @property
    def can_unlock(self):
        return self.is_live and not self.is_locked and not self.is_used_up

    @property
    def status_label(self):
        if self.status == self.STATUS_ACTIVE:
            if self.is_expired:
                return 'Expired'
            if self.is_locked:
                return 'Locked'
            if self.is_used_up:
                return 'All openings used'
            return 'Opened' if self.view_count else 'Not opened yet'
        return self.get_status_display()

    @property
    def status_css(self):
        if self.status == self.STATUS_CONFIRMED:
            return 'background: var(--success-bg); color: var(--success);'
        if self.can_unlock:
            return 'background: var(--info-bg); color: var(--info);'
        if self.is_live and self.is_locked:
            return 'background: var(--danger-bg); color: var(--danger);'
        return 'background: var(--bg-hover); color: var(--text-muted);'

    # ---- Passcode ----
    def check_passcode(self, value):
        return constant_time_compare(clean_passcode(value), clean_passcode(self.passcode))

    @property
    def unlock_key(self):
        """Kept in the visitor's session; a new passcode makes old ones useless."""
        return salted_hmac('handover-unlock', f'{self.pk}:{clean_passcode(self.passcode)}').hexdigest()

    # ---- Links ----
    def public_path(self):
        return f'/handover/{self.token}/'

    def public_url(self, request):
        return request.build_absolute_uri(self.public_path())

    def mailto_url(self, request):
        client = self.recipient
        if not client.email:
            return ''
        body = (f'Hi {client.name},\n\nThe installation steps and access details for '
                f'{self.project_name} are on this private page:\n{self.public_url(request)}\n\n'
                'It needs a passcode, which we will send you separately. The page closes on '
                f'{timezone.localtime(self.expires_at):%d %b %Y}, so please save everything before then.\n\n'
                'Thank you,\nRalfiz Technologies')
        return f'mailto:{client.email}?subject={quote(self.title)}&body={quote(body)}'

    def passcode_whatsapp_url(self):
        """Only the passcode: the link must travel by a different route."""
        client = self.recipient
        digits = ''.join(ch for ch in (client.whatsapp or client.phone or '') if ch.isdigit())
        if not digits:
            return ''
        if digits.startswith('00'):
            digits = digits[2:]
        if self.joint_project_id and client.country.strip().lower() != 'india':
            # A partner abroad saved without a country code: let WhatsApp ask who
            # to send to rather than guess and give a stranger the passcode.
            if digits.startswith('0') or len(digits) <= 10:
                digits = ''
        elif len(digits) == 10:
            digits = '91' + digits
        message = (f'Hi {client.name}, the passcode for your {self.project_name} handover page is '
                   f'{self.passcode}. The link is in your email. Please do not forward this message.')
        return f'https://wa.me/{digits}?text={quote(message)}'


class HandoverEvent(models.Model):
    """Who did what with a handover link. Never holds a secret or a tried passcode."""

    KIND_CHOICES = [
        ('created', 'Link created'),
        ('edited', 'Details edited'),
        ('passcode', 'New passcode made'),
        ('opened', 'Opened with the passcode'),
        ('wrong', 'Wrong passcode'),
        ('locked', 'Locked after too many wrong passcodes'),
        ('env', '.env file downloaded'),
        ('confirmed', 'Confirmed everything is saved'),
        ('cancelled', 'Link cancelled'),
    ]

    link = models.ForeignKey(HandoverLink, on_delete=models.CASCADE, related_name='events')
    kind = models.CharField(max_length=12, choices=KIND_CHOICES)
    user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', '-id']

    def __str__(self):
        return f'{self.get_kind_display()} - {self.created_at:%d %b %Y %H:%M}'
