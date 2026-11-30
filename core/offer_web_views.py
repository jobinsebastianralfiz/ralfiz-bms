"""HR screens for offer letters (interns and employees): write the offer, send the link,
approve the candidate's acceptance (which unlocks their download and opens
their enrolment link)."""
import json
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from employees.agreement_models import MONEY_MODE_CHOICES, MONEY_NONE
from employees.enrolment_models import WORK_MODE_CHOICES, EnrolmentSettings
from employees.models import Employee
from employees.offer_models import (DEFAULT_TERMS, InternOffer, OfferSettings, default_offer_expiry)
from employees.offer_presets import PLACEHOLDERS, clean_rows, parse_terms
from employees.offer_views import letterhead_context, offer_pdf_filename, render_offer_pdf

from .enrolment_web_views import enrolment_admin

TEXT_FIELDS = ('candidate_name', 'phone', 'email', 'position', 'department', 'work_mode',
               'money_mode', 'terms', 'institution_name', 'course', 'year_of_study',
               'kind', 'employment_type', 'working_hours', 'intro', 'layout', 'address', 'duration_text', 'reference')
#: The four wordings HR can edit: key, heading.
LIBRARIES = (('intern_full', 'Intern: full letter'), ('intern', 'Intern: short letter'),
             ('employee_full', 'Employee: full letter'), ('employee', 'Employee: short letter'))


@enrolment_admin
def offer_list(request):
    qs = InternOffer.objects.all()
    kind_filter = request.GET.get('kind', '')
    if kind_filter in dict(InternOffer.KIND_CHOICES):
        qs = qs.filter(kind=kind_filter)
    status_filter = request.GET.get('status', '')
    search = request.GET.get('q', '').strip()
    now = timezone.now()
    if status_filter == 'expired':
        qs = qs.filter(status__in=InternOffer.OPEN_STATUSES, expires_at__lt=now)
    elif status_filter == 'open':
        qs = qs.filter(status__in=InternOffer.OPEN_STATUSES, expires_at__gte=now)
    elif status_filter:
        qs = qs.filter(status=status_filter)
    if search:
        qs = qs.filter(Q(candidate_name__icontains=search) | Q(phone__icontains=search)
                       | Q(position__icontains=search) | Q(institution_name__icontains=search)
                       | Q(reference__icontains=search))
    all_rows = InternOffer.objects.all()
    counters = {
        'waiting': all_rows.filter(status__in=InternOffer.OPEN_STATUSES, expires_at__gte=now).count(),
        'to_approve': all_rows.filter(status=InternOffer.STATUS_ACCEPTED).count(),
        'approved': all_rows.filter(status=InternOffer.STATUS_APPROVED).count(),
        'declined': all_rows.filter(status=InternOffer.STATUS_DECLINED).count(),
    }
    return render(request, 'hr/offer_list.html', {
        'offers': qs[:300], 'counters': counters, 'status_filter': status_filter,
        'search': search, 'kind_filter': kind_filter, 'kinds': InternOffer.KIND_CHOICES, 'statuses': InternOffer.STATUS_CHOICES,
    })


def _form_context(offer, posted, errors):
    settings = EnrolmentSettings.get()
    return {
        'offer': offer,
        'posted': posted,
        'errors': errors,
        'departments': Employee.DEPARTMENT_CHOICES,
        'work_modes': WORK_MODE_CHOICES,
        'money_modes': MONEY_MODE_CHOICES,
        'years': InternOffer.YEAR_CHOICES,
        'position_suggestions': [f"{t['label']} Intern" for t in settings.tracks],
        'durations': list(range(1, 13)),
        'kinds': InternOffer.KIND_CHOICES,
        'employment_types': InternOffer.EMPLOYMENT_TYPES,
        'layouts': InternOffer.LAYOUT_CHOICES,
        'placeholders': PLACEHOLDERS,
        'term_library': {key: OfferSettings.get().library(key) for key, _ in LIBRARIES},
        'letter_library': {key: OfferSettings.get().letter(key) for key, _ in LIBRARIES},
        'current_terms': parse_terms(posted.get('terms')),
    }


def _initial(offer):
    if offer is None:
        return {'work_mode': 'onsite', 'money_mode': MONEY_NONE, 'is_student': 'on',
                'terms': DEFAULT_TERMS, 'department': 'software',
                'start_date': timezone.localdate().isoformat(), 'duration_months': '3',
                'kind': InternOffer.KIND_INTERN, 'employment_type': 'fulltime',
                'probation_months': '3', 'layout': InternOffer.LAYOUT_FULL,
                'letter_date': timezone.localdate().isoformat(),
                'working_hours': '10:00 AM to 4:00 PM, Monday to Friday'}
    data = {name: getattr(offer, name) or '' for name in TEXT_FIELDS}
    data.update({
        'start_date': offer.start_date.isoformat() if offer.start_date else '',
        'duration_months': str(offer.duration_months or ''),
        'amount': '' if offer.amount is None else f'{offer.amount:.2f}'.rstrip('0').rstrip('.'),
        'is_student': 'on' if offer.is_student else '',
        'accept_days': '',
        'letter_date': offer.date.isoformat(),
        'probation_months': str(offer.probation_months or ''),
        'notice_days': str(offer.notice_days or ''),
    })
    return data


def _clean(posted, offer=None):
    """Validate the HR form. Returns (cleaned values, errors)."""
    errors, clean = {}, {}
    for name in TEXT_FIELDS:
        clean[name] = (posted.get(name) or '').strip()
    if clean['kind'] not in dict(InternOffer.KIND_CHOICES):
        clean['kind'] = InternOffer.KIND_INTERN
    is_employee = clean['kind'] == InternOffer.KIND_EMPLOYEE
    if clean['employment_type'] not in dict(InternOffer.EMPLOYMENT_TYPES):
        clean['employment_type'] = 'fulltime'
    if clean['layout'] not in dict(InternOffer.LAYOUT_CHOICES):
        clean['layout'] = InternOffer.LAYOUT_SHORT
    clean['duration_text'] = '' if is_employee else clean['duration_text'][:60]
    clean['intro'] = clean['intro'].replace('\r', '')
    clean['reference'] = clean['reference'][:40]
    if clean['reference'] and (InternOffer.objects.filter(reference__iexact=clean['reference'])
                               .exclude(pk=offer.pk if offer else None).exists()):
        errors['reference'] = 'Another offer already uses this reference.'
    if not clean['reference'] and offer:
        clean['reference'] = offer.reference
    try:
        clean['letter_date'] = date.fromisoformat(posted.get('letter_date') or '')
    except ValueError:
        clean['letter_date'] = None
    clean['working_hours'] = clean['working_hours'][:120]
    if not clean['candidate_name']:
        errors['candidate_name'] = "Enter the candidate's name."
    if not clean['position']:
        errors['position'] = 'Enter the position you are offering.'
    if not clean['phone'] and not clean['email']:
        errors['phone'] = 'Enter a phone number or an email so you can send the link.'
    if clean['department'] not in dict(Employee.DEPARTMENT_CHOICES):
        clean['department'] = ''
    if clean['work_mode'] not in dict(WORK_MODE_CHOICES):
        clean['work_mode'] = 'onsite'
    if is_employee:
        clean['money_mode'] = InternOffer.MONEY_SALARY
    elif clean['money_mode'] not in dict(MONEY_MODE_CHOICES):
        clean['money_mode'] = MONEY_NONE
    if clean['year_of_study'] not in dict(InternOffer.YEAR_CHOICES):
        clean['year_of_study'] = ''
    clean['is_student'] = bool(posted.get('is_student')) and not is_employee
    if not clean['is_student']:
        clean.update(institution_name='', course='', year_of_study='')

    try:
        clean['start_date'] = date.fromisoformat(posted.get('start_date') or '')
    except ValueError:
        errors['start_date'] = 'Choose the start date.'
    months = (posted.get('duration_months') or '').strip()
    clean['duration_months'] = int(months) if months.isdigit() and 1 <= int(months) <= 24 else None

    for name, top in (('probation_months', 24), ('notice_days', 180)):
        value = (posted.get(name) or '').strip()
        clean[name] = int(value) if (is_employee or name == 'notice_days') and value.isdigit() and 1 <= int(value) <= top else None
    if is_employee:
        clean['duration_months'] = None

    amount = (posted.get('amount') or '').replace(',', '').strip()
    clean['amount'] = None
    if clean['money_mode'] != MONEY_NONE:
        try:
            clean['amount'] = Decimal(amount)
            if clean['amount'] <= 0:
                raise InvalidOperation
        except (InvalidOperation, ValueError):
            errors['amount'] = ('Enter the monthly salary.' if is_employee
                                else 'Enter the monthly amount, or choose "Free".')
    return clean, errors


@enrolment_admin
def offer_form(request, pk=None):
    offer = get_object_or_404(InternOffer, pk=pk) if pk else None
    if offer and not offer.is_editable:
        messages.error(request, 'The candidate has already answered this offer, so it can no longer be changed.')
        return redirect('offer_detail', pk=offer.pk)

    errors = {}
    posted = _initial(offer)
    if request.method == 'POST':
        posted = request.POST.dict()
        clean, errors = _clean(request.POST, offer)
        if not errors:
            offer = offer or InternOffer(created_by=request.user)
            for name, value in clean.items():
                setattr(offer, name, value)
            days = (request.POST.get('accept_days') or '').strip()
            if days.isdigit() and 1 <= int(days) <= 60:
                offer.expires_at = timezone.now() + timedelta(days=int(days))
            offer.save()
            try:
                remember = json.loads(request.POST.get('remember_terms') or '[]')
            except ValueError:
                remember = []
            if remember:
                OfferSettings.get().add_terms(offer.library_key, remember)
            messages.success(request, f'Offer {offer.reference} saved. Send it on WhatsApp or copy the link.')
            return redirect('offer_detail', pk=offer.pk)
    return render(request, 'hr/offer_form.html', _form_context(offer, posted, errors))


@enrolment_admin
def offer_detail(request, pk):
    offer = get_object_or_404(InternOffer.objects.select_related('enrolment', 'created_by', 'approved_by'), pk=pk)
    return render(request, 'hr/offer_detail.html', {
        'offer': offer,
        'url': offer.public_url(request),
        'whatsapp': offer.whatsapp_url(request),
        'email_subject': offer.email_subject(),
        'email_body': offer.email_body(request),
        'smtp_ready': _smtp_ready(),
        'approved_whatsapp': offer.approved_whatsapp_url(request),
    })


@enrolment_admin
def offer_preview(request, pk):
    """The letter as the candidate sees it; signed and stamped once approved."""
    offer = get_object_or_404(InternOffer, pk=pk)
    return render(request, 'offers/letterhead.html',
                  letterhead_context(offer, pdf_url=reverse('offer_pdf', args=[offer.pk])))


@enrolment_admin
def offer_pdf(request, pk):
    offer = get_object_or_404(InternOffer, pk=pk)
    issued = request.GET.get('signed') == '1'
    pdf = render_offer_pdf(offer, base_url=request.build_absolute_uri('/'), issued=issued)
    if pdf is None:
        return redirect('offer_preview', pk=pk)
    response = HttpResponse(pdf, content_type='application/pdf')
    response['Content-Disposition'] = f'inline; filename="{offer_pdf_filename(offer)}"'
    return response


@enrolment_admin
@require_POST
def offer_approve(request, pk):
    offer = get_object_or_404(InternOffer, pk=pk)
    try:
        offer.approve(request.user, create_enrolment=bool(request.POST.get('create_enrolment')))
    except ValueError as exc:
        messages.error(request, str(exc))
    else:
        messages.success(request, 'Offer approved. The candidate can now download their offer letter.'
                         + (' Their enrolment link is ready too.' if offer.enrolment_id else ''))
    return redirect('offer_detail', pk=pk)


@enrolment_admin
@require_POST
def offer_create_enrolment(request, pk):
    offer = get_object_or_404(InternOffer, pk=pk)
    if offer.status == InternOffer.STATUS_APPROVED and not offer.enrolment_id and not offer.is_employee:
        offer.enrolment = offer.build_enrolment(request.user)
        offer.save(update_fields=['enrolment', 'updated_at'])
        messages.success(request, 'Enrolment link created.')
    return redirect('offer_detail', pk=pk)


@enrolment_admin
@require_POST
def offer_cancel(request, pk):
    offer = get_object_or_404(InternOffer, pk=pk)
    if offer.status in InternOffer.OPEN_STATUSES + (InternOffer.STATUS_ACCEPTED,):
        offer.status = InternOffer.STATUS_CANCELLED
        offer.save(update_fields=['status', 'updated_at'])
        messages.success(request, 'Offer withdrawn. The link no longer opens.')
    else:
        messages.error(request, 'This offer can no longer be withdrawn.')
    return redirect('offer_detail', pk=pk)


@enrolment_admin
@require_POST
def offer_extend(request, pk):
    offer = get_object_or_404(InternOffer, pk=pk)
    if offer.status in InternOffer.OPEN_STATUSES:
        offer.expires_at = default_offer_expiry()
        offer.save(update_fields=['expires_at', 'updated_at'])
        messages.success(request, 'Respond-by date moved 14 days out. The same link works.')
    return redirect('offer_detail', pk=pk)


@enrolment_admin
def offer_terms(request):
    """HR's own letter wording and terms, per library."""
    settings = OfferSettings.get()
    if request.method == 'POST':
        key = request.POST.get('key')
        if key in dict(LIBRARIES):
            if request.POST.get('action') == 'reset':
                settings.reset(key)
            else:
                try:
                    rows = json.loads(request.POST.get('rows') or '')
                except ValueError:
                    messages.error(request, 'Not saved. Please try again.')
                    return redirect('offer_terms')
                settings.terms[key] = clean_rows(rows)
                settings.letters[key] = (request.POST.get('letter') or '').replace('\r', '').strip()
                settings.save()
            messages.success(request, 'Saved. New offers use this wording right away.')
        return redirect('offer_terms')
    return render(request, 'hr/offer_terms.html', {
        'groups': [{'key': key, 'label': label, 'rows': settings.library(key), 'letter': settings.letter(key)}
                   for key, label in LIBRARIES],
        'placeholders': PLACEHOLDERS,
    })


def _smtp_ready():
    from core.models import CompanySettings
    company = CompanySettings.get_settings()
    return bool(company.smtp_host and company.smtp_user)


@enrolment_admin
@require_POST
def offer_email(request, pk):
    """Email the covering message with the signed letter attached."""
    from django.core.mail import EmailMessage, get_connection

    from core.models import CompanySettings

    offer = get_object_or_404(InternOffer, pk=pk)
    to = (request.POST.get('to') or '').strip()
    subject = ' '.join((request.POST.get('subject') or offer.email_subject()).split())
    body = (request.POST.get('body') or '').strip()
    company = CompanySettings.get_settings()
    if offer.status not in InternOffer.OPEN_STATUSES:
        messages.error(request, 'This offer has already been answered or withdrawn.')
    elif not to or not body:
        messages.error(request, 'Enter the email address and the message.')
    elif not _smtp_ready():
        messages.error(request, 'Email is not set up yet. Add the SMTP details in Settings, or use Open in Gmail.')
    else:
        pdf = render_offer_pdf(offer, base_url=request.build_absolute_uri('/'), issued=True)
        if pdf is None:
            messages.error(request, 'The letter PDF could not be made, so nothing was sent.')
            return redirect('offer_detail', pk=pk)
        try:
            connection = get_connection(host=company.smtp_host, port=company.smtp_port, username=company.smtp_user,
                                        password=company.smtp_password, use_tls=company.smtp_use_tls, timeout=25)
            mail = EmailMessage(subject, body, company.from_email or company.smtp_user, [to], connection=connection)
            mail.attach(offer_pdf_filename(offer), pdf, 'application/pdf')
            mail.send()
        except Exception as exc:
            messages.error(request, f'The email was not sent: {exc}')
        else:
            offer.emailed_at = timezone.now()
            if not offer.email:
                offer.email = to
            offer.save(update_fields=['emailed_at', 'email', 'updated_at'])
            messages.success(request, f'Offer letter emailed to {to}.')
    return redirect('offer_detail', pk=pk)


@enrolment_admin
@require_POST
def offer_accept_offline(request, pk):
    offer = get_object_or_404(InternOffer, pk=pk)
    try:
        offer.accept_offline()
    except ValueError as exc:
        messages.error(request, str(exc))
    else:
        messages.success(request, 'Marked as accepted. Approve it to release the final letter.')
    return redirect('offer_detail', pk=pk)
