"""Offer letters for interns and employees.

HR fills in the position, dates and money, and the candidate (who has no login
or Employee record yet) gets a personal link to read and accept the offer. HR
then approves the acceptance, which unlocks the countersigned copy for the
candidate to download and, optionally, creates their enrolment link so the
same person moves straight on to the enrolment form. An approved employee offer
opens the Add Employee form prefilled instead.

Terms are picked from a library HR edits at /hr/offers/terms/ (OfferSettings)
and can be reworded or added to on each offer; the offer stores its own copy.
"""
import calendar
import hashlib
import json
import secrets
import uuid
from datetime import timedelta
from decimal import Decimal
from urllib.parse import quote

from django.contrib.auth.models import User
from django.db import models
from django.utils import timezone

from . import offer_presets as presets
from .agreement_models import MONEY_MODE_CHOICES, MONEY_NONE, MONEY_STIPEND, rupees_in_words
from .enrolment_models import WORK_MODE_CHOICES, InternEnrolment, duration_label

DEFAULT_TERMS = '\n'.join(presets.INTERN_TERMS)


class OfferSettings(models.Model):
    """HR's own wording, per library (intern, employee, intern_full,
    employee_full). A library that is not in here uses the built-in one."""

    terms = models.JSONField(default=dict, blank=True, help_text='{library: [{title, text, on}]}')
    letters = models.JSONField(default=dict, blank=True, help_text='{library: opening letter}')
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Offer settings'
        verbose_name_plural = 'Offer settings'

    @classmethod
    def get(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj

    def library(self, key):
        return self.terms.get(key, presets.TERMS[key])

    def letter(self, key):
        return self.letters.get(key) or presets.LETTERS[key]

    def add_terms(self, key, rows):
        new = [dict(row, on=False) for row in presets.clean_rows(rows)]
        self.terms[key] = presets.clean_rows(list(self.library(key)) + new)
        self.save()

    def reset(self, key):
        self.terms.pop(key, None)
        self.letters.pop(key, None)
        self.save()


def default_offer_expiry():
    return timezone.now() + timedelta(days=14)


def generate_offer_token():
    return secrets.token_urlsafe(32)


def _wa_digits(phone):
    digits = ''.join(ch for ch in (phone or '') if ch.isdigit())
    return '91' + digits if len(digits) == 10 else digits


def _rupees(amount):
    """₹3,06,950 - Indian grouping, paise only when there are any."""
    whole, paise = f'{amount:.2f}'.split('.')
    head, tail = whole[:-3], whole[-3:]
    while head:
        tail = f'{head[-2:]},{tail}'
        head = head[:-2]
    return f'₹{tail}' + ('' if paise == '00' else f'.{paise}')


class InternOffer(models.Model):
    STATUS_SENT = 'sent'
    STATUS_OPENED = 'opened'
    STATUS_ACCEPTED = 'accepted'
    STATUS_DECLINED = 'declined'
    STATUS_APPROVED = 'approved'
    STATUS_CANCELLED = 'cancelled'
    STATUS_CHOICES = [
        (STATUS_SENT, 'Sent'),
        (STATUS_OPENED, 'Opened'),
        (STATUS_ACCEPTED, 'Accepted - to approve'),
        (STATUS_DECLINED, 'Declined'),
        (STATUS_APPROVED, 'Approved'),
        (STATUS_CANCELLED, 'Cancelled'),
    ]
    OPEN_STATUSES = (STATUS_SENT, STATUS_OPENED)

    YEAR_CHOICES = InternEnrolment.YEAR_CHOICES

    KIND_INTERN = 'intern'
    KIND_EMPLOYEE = 'employee'
    KIND_CHOICES = [(KIND_INTERN, 'Intern'), (KIND_EMPLOYEE, 'Employee')]
    EMPLOYMENT_TYPES = [('fulltime', 'Full-time'), ('parttime', 'Part-time')]
    MONEY_SALARY = 'salary'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    token = models.CharField(max_length=64, unique=True, db_index=True, default=generate_offer_token)
    reference = models.CharField(max_length=40, blank=True, db_index=True,
                                 help_text='e.g. RT/OFR/26/0001')
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default=STATUS_SENT,
                              db_index=True)

    # ---- Candidate ----
    candidate_name = models.CharField(max_length=200)
    phone = models.CharField(max_length=20, blank=True)
    email = models.EmailField(blank=True)

    # ---- The offer ----
    kind = models.CharField(max_length=10, choices=KIND_CHOICES, default=KIND_INTERN)
    employment_type = models.CharField(max_length=10, choices=EMPLOYMENT_TYPES, default='fulltime',
                                       help_text='Employee offers only')
    probation_months = models.PositiveSmallIntegerField(null=True, blank=True, help_text='Employee offers only')
    notice_days = models.PositiveSmallIntegerField(null=True, blank=True, help_text='Employee offers only')
    working_hours = models.CharField(max_length=120, blank=True)
    LAYOUT_SHORT = 'short'
    LAYOUT_FULL = 'full'
    LAYOUT_CHOICES = [(LAYOUT_FULL, 'Full letter with Terms and Conditions pages'),
                      (LAYOUT_SHORT, 'Short letter')]
    layout = models.CharField(max_length=10, choices=LAYOUT_CHOICES, default=LAYOUT_SHORT)
    letter_date = models.DateField(null=True, blank=True, help_text='Printed date; blank = the day it was created')
    address = models.TextField(blank=True, help_text="Candidate's address, printed under their name")
    duration_text = models.CharField(max_length=60, blank=True, help_text='e.g. 45 days; overrides the months')
    intro = models.TextField(blank=True, help_text='The letter itself; blank = the standard wording')
    emailed_at = models.DateTimeField(null=True, blank=True)
    position = models.CharField(max_length=200, help_text='e.g. Flutter Developer Intern')
    department = models.CharField(max_length=20, blank=True,
                                  help_text='Employee department key, used when they enrol')
    start_date = models.DateField()
    duration_months = models.PositiveSmallIntegerField(null=True, blank=True)
    work_mode = models.CharField(max_length=10, choices=WORK_MODE_CHOICES, default='onsite')
    money_mode = models.CharField(max_length=10, choices=MONEY_MODE_CHOICES + [(MONEY_SALARY, 'Monthly salary')],
                                  default=MONEY_NONE)
    amount = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True,
                                 help_text='Monthly fee, stipend or salary')
    terms = models.TextField(default=DEFAULT_TERMS, blank=True, help_text='One term per line')

    # ---- Education (HR may prefill; the candidate confirms when accepting) ----
    is_student = models.BooleanField(default=True)
    institution_name = models.CharField(max_length=300, blank=True)
    course = models.CharField(max_length=200, blank=True)
    year_of_study = models.CharField(max_length=10, choices=YEAR_CHOICES, blank=True)

    # ---- Link ----
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name='offers_sent')
    sent_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField(default=default_offer_expiry)
    first_opened_at = models.DateTimeField(null=True, blank=True)

    # ---- Response ----
    responded_at = models.DateTimeField(null=True, blank=True)
    signed_name = models.CharField(max_length=200, blank=True)
    decline_reason = models.TextField(blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.TextField(blank=True)
    body_hash = models.CharField(max_length=64, blank=True,
                                 help_text='SHA-256 of the offer the candidate accepted')

    # ---- Approval ----
    approved_at = models.DateTimeField(null=True, blank=True)
    approved_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name='offers_approved')
    enrolment = models.OneToOneField(InternEnrolment, on_delete=models.SET_NULL, null=True,
                                     blank=True, related_name='offer')
    employee = models.ForeignKey('employees.Employee', on_delete=models.SET_NULL, null=True, blank=True,
                                 related_name='offers', help_text='Earlier profile, when they are rejoining')
    rejoined_at = models.DateTimeField(null=True, blank=True)
    hr_notes = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-sent_at']

    def __str__(self):
        return f'{self.reference} - {self.candidate_name} ({self.get_status_display()})'

    def save(self, *args, **kwargs):
        if not self.reference:  # HR may type their own, e.g. HR/OFFR/2026/07
            prefix = f'RT/OFR/{str(timezone.now().year)[-2:]}/'
            last = (InternOffer.objects.filter(reference__startswith=prefix)
                    .order_by('-reference').values_list('reference', flat=True).first())
            try:
                nxt = int(last.rsplit('/', 1)[-1]) + 1 if last else 1
            except ValueError:
                nxt = 1
            self.reference = f'{prefix}{nxt:04d}'
        super().save(*args, **kwargs)

    # ---- State ----
    @property
    def is_expired(self):
        return self.status in self.OPEN_STATUSES and timezone.now() > self.expires_at

    @property
    def is_open(self):
        return self.status in self.OPEN_STATUSES and not self.is_expired

    @property
    def is_editable(self):
        """HR may fix the offer until the candidate has answered it."""
        return self.status in self.OPEN_STATUSES

    @property
    def can_download(self):
        return self.status == self.STATUS_APPROVED

    @property
    def status_label(self):
        return 'Expired' if self.is_expired else self.get_status_display()

    @property
    def status_css(self):
        if self.is_expired:
            return 'background: var(--warning-bg); color: var(--warning);'
        return {
            self.STATUS_SENT: 'background: var(--info-bg); color: var(--info);',
            self.STATUS_OPENED: 'background: var(--info-bg); color: var(--info);',
            self.STATUS_ACCEPTED: 'background: var(--warning-bg); color: var(--warning);',
            self.STATUS_APPROVED: 'background: var(--success-bg); color: var(--success);',
            self.STATUS_DECLINED: 'background: var(--danger-bg); color: var(--danger);',
        }.get(self.status, 'background: var(--bg-hover); color: var(--text-muted);')

    @property
    def first_name(self):
        return (self.candidate_name or '').split(' ')[0] or 'there'

    @property
    def is_employee(self):
        return self.kind == self.KIND_EMPLOYEE

    @property
    def role_noun(self):
        return 'employment' if self.is_employee else 'internship'

    @property
    def an_offer_of(self):
        return 'employment' if self.is_employee else 'an internship'

    @property
    def is_full(self):
        return self.layout == self.LAYOUT_FULL

    @property
    def library_key(self):
        return f'{self.kind}_full' if self.is_full else self.kind

    @property
    def date(self):
        return self.letter_date or timezone.localtime(self.sent_at).date()

    @property
    def notice_label(self):
        return f'{self.notice_days or (30 if self.is_employee else 15)} days'

    @property
    def accepted_offline(self):
        """HR recorded a yes that came by email or on paper, so nobody typed a signature."""
        return self.status in (self.STATUS_ACCEPTED, self.STATUS_APPROVED) and not self.signed_name

    def placeholder_values(self):
        return {
            'name': self.candidate_name,
            'position': self.position,
            'company': 'Ralfiz Technologies',
            'joining_date': f'{self.start_date:%d %b %Y}',
            'duration': self.duration_label or 'the agreed period',
            'working_hours': self.working_hours or 'our regular office hours',
            'compensation': self.money_sentence,
            'salary': self.money_label,
            'notice': self.notice_label,
            'probation': duration_label(self.probation_months) or 'the agreed period',
            'location': (f'{self.location_label}, Kerala' if self.location_label != 'Remote' else 'Remote'),
            'work_mode': self.get_work_mode_display(),
            'department': self.department_label or 'assigned',
        }

    def fill(self, text):
        """Fill {placeholders}; anything we do not know is left as typed."""
        for key, value in self.placeholder_values().items():
            text = text.replace('{' + key + '}', str(value))
        return text

    @property
    def intro_text(self):
        return self.fill(self.intro or presets.LETTERS[self.library_key])

    @property
    def intro_parts(self):
        return presets.text_parts(self.intro_text)

    @property
    def term_blocks(self):
        """[{title, parts}] for headed terms; empty when they are a plain list."""
        blocks = presets.parse_terms(self.terms)
        if not any(b['title'] for b in blocks):
            return []
        return [{'title': b['title'] or 'Other', 'parts': presets.text_parts(self.fill(b['text']))} for b in blocks]

    @property
    def location_label(self):
        return 'Remote' if self.work_mode == 'remote' else 'KIMS Avenue, Perinthalmanna'

    @property
    def facts(self):
        """(label, value, small print) for the key-details grid in both letter layouts."""
        rows = [('Position', self.position, ''),
                ('Joining date' if self.is_employee else 'Start date', f'{self.start_date:%d %b %Y}', '')]
        if self.is_employee:
            rows += [('Employment', self.get_employment_type_display(), ''),
                     ('Work mode', self.get_work_mode_display(), ''),
                     ('Location', self.location_label, ''),
                     ('Salary', self.money_label, '')]
            if self.probation_months:
                rows.append(('Probation', duration_label(self.probation_months), ''))
            rows.append(('Notice period', self.notice_label, ''))
        else:
            rows += [('Duration', self.duration_label or 'As agreed',
                      f'until {self.end_date:%d %b %Y}' if self.end_date else ''),
                     ('Work mode', self.get_work_mode_display(), ''),
                     ('Location', self.location_label, ''),
                     ({'stipend': 'Stipend', 'fee': 'Internship fee'}.get(self.money_mode, 'Fee / stipend'),
                      self.money_label, '')]
        if self.working_hours:
            rows.append(('Working hours', self.working_hours, ''))
        return rows

    @property
    def department_label(self):
        from .models import Employee
        return dict(Employee.DEPARTMENT_CHOICES).get(self.department, '')

    @property
    def duration_label(self):
        return self.duration_text or duration_label(self.duration_months)

    @property
    def end_date(self):
        """Last day of the internship: start + N months - 1 day."""
        if not (self.start_date and self.duration_months) or self.duration_text:
            return None
        month = self.start_date.month - 1 + self.duration_months
        year = self.start_date.year + month // 12
        month = month % 12 + 1
        day = min(self.start_date.day, calendar.monthrange(year, month)[1])
        return self.start_date.replace(year=year, month=month, day=day) - timedelta(days=1)

    @property
    def money_amount(self):
        if self.money_mode == MONEY_NONE or not self.amount or self.amount <= 0:
            return None
        return Decimal(self.amount)

    @property
    def money_label(self):
        """One line for the key-details grid."""
        amount = self.money_amount
        if amount is None:
            return 'No fee and no stipend'
        rupees = _rupees(amount)
        if self.money_mode == self.MONEY_SALARY:
            return f'{rupees} per month'
        if self.money_mode == MONEY_STIPEND:
            return f'Stipend of {rupees} per month'
        return f'Internship fee of {rupees} per month'

    @property
    def money_words(self):
        return rupees_in_words(self.money_amount) if self.money_amount else ''

    @property
    def money_sentence(self):
        """The sentence in the letter body."""
        amount = self.money_amount
        if amount is None:
            if self.is_employee:
                return ''
            return 'This internship carries no fee and no stipend.'
        rupees = _rupees(amount)
        if self.money_mode == self.MONEY_SALARY:
            return (f'Your gross salary will be {rupees} ({self.money_words}) per month, '
                    f'which is {_rupees(amount * 12)} per year.')
        words = self.money_words
        if self.money_mode == MONEY_STIPEND:
            return (f'You will receive a monthly stipend of {rupees} ({words}), paid in arrears '
                    'for the days you attend.')
        return (f'A monthly internship fee of {rupees} ({words}) is payable by you, towards '
                'the structured training and mentoring provided.')

    @property
    def term_lines(self):
        """The plain one-line terms, as printed."""
        return [self.fill(line.strip()) for line in (self.terms or '').splitlines() if line.strip()]

    @property
    def education_line(self):
        if not self.is_student:
            return ''
        bits = [self.course, self.get_year_of_study_display() if self.year_of_study else '',
                self.institution_name]
        return ', '.join(b for b in bits if b)

    # ---- Evidence ----
    def content_snapshot(self):
        """Everything the candidate is agreeing to, for the fingerprint."""
        data = {
            'reference': self.reference,
            'candidate_name': self.candidate_name,
            'position': self.position,
            'start_date': self.start_date.isoformat() if self.start_date else '',
            'duration_months': self.duration_months,
            'work_mode': self.work_mode,
            'money_mode': self.money_mode,
            'amount': str(self.money_amount or ''),
            'terms': self.term_lines,
            'is_student': self.is_student,
            'institution_name': self.institution_name,
            'course': self.course,
            'year_of_study': self.year_of_study,
        }
        # Added only when used, so offers accepted before these fields existed
        # still produce the fingerprint they were signed with.
        if self.is_employee:
            data.update(kind=self.kind, employment_type=self.employment_type,
                        probation_months=self.probation_months, notice_days=self.notice_days)
        if self.is_full:
            data.update(layout=self.layout, notice=self.notice_label)
        if self.duration_text:
            data['duration_text'] = self.duration_text
        if self.working_hours:
            data['working_hours'] = self.working_hours
        if self.intro:
            data['intro'] = self.intro
        return data

    def compute_body_hash(self):
        payload = json.dumps(self.content_snapshot(), sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(payload.encode('utf-8')).hexdigest()

    # ---- Transitions ----
    def mark_opened(self):
        if self.first_opened_at is None:
            self.first_opened_at = timezone.now()
            if self.status == self.STATUS_SENT:
                self.status = self.STATUS_OPENED
            self.save(update_fields=['first_opened_at', 'status', 'updated_at'])

    def accept_offline(self):
        """The candidate said yes by email or on paper."""
        if self.status not in self.OPEN_STATUSES:
            raise ValueError('This offer has already been answered.')
        self.status = self.STATUS_ACCEPTED
        self.responded_at = timezone.now()
        self.save()

    def email_subject(self):
        return f'{"Employment" if self.is_employee else "Internship"} Offer Letter - Ralfiz Technologies'

    def email_body(self, request=None):
        about = presets.EMAIL_ABOUT[self.kind]
        kind = 'Employment' if self.is_employee else 'Internship'
        text = presets.EMAIL.replace('{about}', about).replace('{Kind}', kind)
        return self.fill(text).replace('{link}', self.public_url(request))

    def approve(self, by, create_enrolment=True):
        """HR countersigns an accepted offer; optionally opens their enrolment link."""
        from django.db import transaction

        if self.status != self.STATUS_ACCEPTED:
            raise ValueError('Only an accepted offer can be approved.')
        with transaction.atomic():
            self.status = self.STATUS_APPROVED
            self.approved_by = by
            self.approved_at = timezone.now()
            if create_enrolment and not self.enrolment_id and not self.is_employee and not self.employee_id:
                self.enrolment = self.build_enrolment(by)
            self.save()

    @property
    def enrolment_live(self):
        """An enrolment that still counts (a cancelled one is only kept for the record)."""
        return bool(self.enrolment_id and self.enrolment.status != 'cancelled')

    def build_enrolment(self, by):
        """An enrolment link with what the offer already knows filled in."""
        from .enrolment_models import EnrolmentSettings

        settings = EnrolmentSettings.get()
        track = ''
        matches = [t['label'] for t in settings.tracks if t.get('department') == self.department]
        if len(matches) == 1:
            track = matches[0]
        durations = {str(n) for n in settings.durations}
        return InternEnrolment.objects.create(
            invite_name=self.signed_name or self.candidate_name,
            invite_phone=self.phone,
            invite_email=self.email,
            created_by=by,
            college_name=self.institution_name if self.is_student else '',
            course=self.course if self.is_student else '',
            year_of_study=self.year_of_study if self.is_student else '',
            track=track,
            preferred_start_date=self.start_date,
            duration_months=(str(self.duration_months)
                             if str(self.duration_months) in durations else ''),
            work_mode=self.work_mode if self.work_mode in settings.work_modes else '',
        )

    # ---- Links ----
    def public_path(self):
        return f'/offer/{self.token}/'

    def public_url(self, request=None):
        return request.build_absolute_uri(self.public_path()) if request else self.public_path()

    def whatsapp_url(self, request=None):
        """Invite to read and accept. Empty when no phone."""
        digits = _wa_digits(self.phone)
        if not digits:
            return ''
        message = (
            f'Hi {self.first_name},\n\n'
            f'Congratulations! Ralfiz Technologies is pleased to offer you {self.an_offer_of} as '
            f'*{self.position}*.\n\n'
            f'Please read your offer letter and accept it here:\n{self.public_url(request)}\n\n'
            f'Kindly respond by {timezone.localtime(self.expires_at):%d %b %Y}. '
            'The link is personal to you.'
        )
        return f'https://wa.me/{digits}?text={quote(message)}'

    def approved_whatsapp_url(self, request=None):
        """After approval: the offer letter download and the enrolment link."""
        digits = _wa_digits(self.phone)
        if not digits or not self.can_download:
            return ''

        def link(path):
            return request.build_absolute_uri(path) if request else path

        lines = [
            f'Hi {self.first_name},\n',
            f'Your {self.role_noun} offer as *{self.position}* at Ralfiz Technologies is confirmed. 🎉\n',
            f'📄 Download your offer letter:\n{link(f"/offer/{self.token}/copy.pdf")}\n',
        ]
        if self.enrolment_id and self.enrolment.is_open:
            lines.append('📝 Next, please fill in your enrolment form (keep a photo and ID proof '
                         f'ready):\n{self.enrolment.public_url(request)}\n')
        lines.append('Welcome aboard!\nTeam Ralfiz Technologies')
        return f'https://wa.me/{digits}?text={quote(chr(10).join(lines))}'
