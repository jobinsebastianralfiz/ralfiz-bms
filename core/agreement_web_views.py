"""HR screens for agreement e-signing: select people, generate links, track responses."""
import uuid
from datetime import timedelta
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from employees.agreement_models import MONEY_FEE, MONEY_MODE_CHOICES, clean_due_day
from employees.models import AgreementRequest, AgreementTemplate, Employee

from employees.first_password import common_password, new_first_password, set_must_change

from .enrolment_web_views import can_manage_enrolments, enrolment_admin


def _posted_money(request, employee, template):
    """The arrangement for one recipient: (mode, amount).

    Both come from their own box, else the batch default, else the template's.
    Blank or 0 for the amount means a free internship whichever mode was
    picked - a stipend of zero is not a stipend.
    """
    raw = request.POST.get(f'fee_{employee.id}')
    if raw is None or raw.strip() == '':
        raw = request.POST.get('default_fee', '')

    mode = request.POST.get(f'money_mode_{employee.id}') or ''
    if not mode.strip():
        mode = request.POST.get('default_money_mode', '') or template.money_mode

    if raw.strip() == '':
        return template.resolve_money(money_mode=mode)
    try:
        return template.resolve_money(Decimal(raw), money_mode=mode)
    except (InvalidOperation, ValueError):
        return template.resolve_money(money_mode=mode)


@login_required
def agreement_list(request):
    """Dashboard of every agreement sent, with status counters."""
    qs = AgreementRequest.objects.select_related('employee__user', 'template')

    status_filter = request.GET.get('status', '')
    search = request.GET.get('q', '').strip()

    now = timezone.now()
    if status_filter == 'expired':
        qs = qs.filter(status__in=AgreementRequest.OPEN_STATUSES, expires_at__lt=now)
    elif status_filter == 'open':
        qs = qs.filter(status__in=AgreementRequest.OPEN_STATUSES, expires_at__gte=now)
    elif status_filter:
        qs = qs.filter(status=status_filter)

    if search:
        qs = qs.filter(
            Q(employee__user__first_name__icontains=search)
            | Q(employee__user__last_name__icontains=search)
            | Q(employee__employee_id__icontains=search)
            | Q(reference__icontains=search)
        )

    all_requests = AgreementRequest.objects.all()
    open_qs = all_requests.filter(status__in=AgreementRequest.OPEN_STATUSES)
    counters = {
        'awaiting': open_qs.filter(expires_at__gte=now).count(),
        'accepted': all_requests.filter(status=AgreementRequest.STATUS_ACCEPTED).count(),
        'declined': all_requests.filter(status=AgreementRequest.STATUS_DECLINED).count(),
        'expired': open_qs.filter(expires_at__lt=now).count(),
    }

    return render(request, 'hr/agreement_list.html', {
        'agreements': qs[:300],
        'counters': counters,
        'status_filter': status_filter,
        'search': search,
        'statuses': AgreementRequest.STATUS_CHOICES,
        'has_template': AgreementTemplate.objects.filter(is_active=True).exists(),
    })


@login_required
def agreement_send(request):
    """Pick people, generate one signing link each."""
    templates = AgreementTemplate.objects.filter(is_active=True)

    if request.method == 'POST':
        employee_ids = request.POST.getlist('employees')
        template_id = request.POST.get('template')
        try:
            expiry_days = int(request.POST.get('expiry_days', 14))
        except (TypeError, ValueError):
            expiry_days = 14
        expiry_days = max(1, min(expiry_days, 180))

        if not employee_ids:
            messages.error(request, 'Select at least one person to send the agreement to.')
            return redirect('agreement_send')

        template = get_object_or_404(AgreementTemplate, pk=template_id)
        employees = Employee.objects.select_related('user').filter(id__in=employee_ids)

        due_day = clean_due_day(request.POST.get('fee_due_day'))
        batch = uuid.uuid4()
        expires_at = timezone.now() + timedelta(days=expiry_days)
        # Snapshots are cached per distinct arrangement: most sends use one or two.
        snapshots = {}

        created = 0
        for employee in employees:
            # Interns are on different arrangements - some pay us a monthly
            # fee, some are paid a stipend, some neither - so it is per person.
            mode, fee = _posted_money(request, employee, template)
            if (mode, fee) not in snapshots:
                snapshots[(mode, fee)] = template.build_snapshot(
                    fee_override=fee, money_mode=mode)

            # An older open link for the same person would let them answer twice.
            AgreementRequest.objects.filter(
                employee=employee, status__in=AgreementRequest.OPEN_STATUSES,
            ).update(status=AgreementRequest.STATUS_SUPERSEDED)

            AgreementRequest.objects.create(
                employee=employee,
                template=template,
                snapshot_json=snapshots[(mode, fee)],
                snapshot_version=template.version,
                snapshot_fee=fee,
                snapshot_money_mode=mode,
                fee_due_day=due_day if mode == MONEY_FEE and fee else None,
                sent_by=request.user,
                expires_at=expires_at,
                batch=batch,
            )
            created += 1

        messages.success(request, f'Generated {created} agreement link{"s" if created != 1 else ""}.')
        return redirect('agreement_batch', batch=batch)

    employees = Employee.objects.select_related('user').filter(status='active')

    type_filter = request.GET.get('type', 'intern')
    if type_filter == 'intern':
        employees = employees.filter(Q(employment_type='intern') | Q(role='intern')).exclude(
            employment_type='project')
        # The project students' agreement is not for interns, so it goes last.
        templates = sorted(templates, key=lambda t: t.agreement_type == 'academic_project')
    elif type_filter == 'project':
        # Academic project students: their own agreement (₹2,500/month) comes first.
        employees = employees.filter(employment_type='project')
        templates = sorted(templates, key=lambda t: t.agreement_type != 'academic_project')
    elif type_filter == 'staff':
        employees = employees.exclude(Q(employment_type__in=('intern', 'project')) | Q(role='intern'))

    # Show what each person's latest agreement did, so HR doesn't re-send blindly.
    latest = {}
    for req in AgreementRequest.objects.filter(
        employee__in=employees
    ).select_related('employee').order_by('employee_id', '-sent_at'):
        latest.setdefault(req.employee_id, req)

    rows = [{'employee': e, 'latest': latest.get(e.id)} for e in employees]

    return render(request, 'hr/agreement_send.html', {
        'rows': rows,
        'templates': templates,
        'type_filter': type_filter,
        'money_modes': MONEY_MODE_CHOICES,
    })


@login_required
def agreement_batch(request, batch):
    """Result page: copy / WhatsApp each generated link."""
    agreements = AgreementRequest.objects.select_related('employee__user').filter(batch=batch)
    if not agreements:
        messages.error(request, 'That batch of links no longer exists.')
        return redirect('agreement_list')

    rows = [{
        'agreement': a,
        'url': a.public_url(request),
        'whatsapp': a.whatsapp_url(request),
    } for a in agreements]

    return render(request, 'hr/agreement_batch.html', {
        'rows': rows,
        'batch': batch,
        'no_phone_count': sum(1 for r in rows if not r['whatsapp']),
    })


def _can_reset_login(agreement):
    """Only a plain intern/employee login. Anyone who can open the business side
    (owner, partner, admin, team member) changes their own password."""
    emp = agreement.employee
    user = emp.user
    return (agreement.can_welcome and emp.status == 'active' and user.is_active
            and emp.role not in ('owner', 'partner')
            and not (user.is_staff or user.is_superuser or hasattr(user, 'team_profile')))


@enrolment_admin
@require_POST
def agreement_new_password(request, pk):
    """Make a new staff-portal password so the welcome message can carry it."""
    agreement = get_object_or_404(AgreementRequest.objects.select_related('employee__user'), pk=pk)
    if not _can_reset_login(agreement):
        messages.error(request, 'A new password cannot be made for this login from here.')
    else:
        user = agreement.employee.user
        password, is_common = new_first_password()
        user.set_password(password)
        user.save(update_fields=['password'])
        set_must_change(agreement.employee, is_common)
        name = agreement.employee.full_name
        if is_common:
            messages.success(request, f'{name} now has the common password, and must choose their own at the first sign-in.')
        else:
            # Shown once on the next page load, then gone, like the enrolment login.
            request.session[f'welcome_login_{agreement.pk}'] = password
            messages.success(request, f'New password made for {name}. '
                                      'Send the welcome message now: the password is shown only once.')
    return redirect(reverse('agreement_detail', args=[pk]) + '#welcome')


@login_required
@never_cache
def agreement_detail(request, pk):
    agreement = get_object_or_404(
        AgreementRequest.objects.select_related('employee__user', 'template', 'sent_by'), pk=pk
    )
    password = request.session.pop(f'welcome_login_{agreement.pk}', '') if agreement.can_welcome else ''
    can_reset = can_manage_enrolments(request.user) and _can_reset_login(agreement)
    common = common_password() if can_reset else ''
    # The common password can go in every time, for as long as it still opens this login.
    uses_common = bool(not password and common and agreement.employee.must_change_password
                       and agreement.employee.user.check_password(common))
    if uses_common:
        password = common
    # Both versions go to the page, so the tick box never reloads it (a one-time password would be lost).
    welcome_versions = {
        key: {'text': agreement.welcome_message(request, password, steps),
              'whatsapp': agreement.welcome_whatsapp_url(request, password, steps)}
        for key, steps in (('with_steps', True), ('without_steps', False))
    } if agreement.can_welcome else {}
    from academy.staff_courses import to_finish_before_joining
    return render(request, 'hr/agreement_detail.html', {
        'joins_later': agreement.employee.is_booked,
        'courses_first': to_finish_before_joining(agreement.employee) if agreement.can_welcome else [],
        'welcome_versions': welcome_versions, 'welcome_steps': not agreement.employee.is_booked,
        'welcome_password': password, 'uses_common': uses_common, 'has_common': bool(common),
        'can_reset_login': can_reset,
        'agreement': agreement,
        'doc': agreement.snapshot_json or {},
        'url': agreement.public_url(request),
        'whatsapp': agreement.whatsapp_url(request),
        'welcome_text': agreement.welcome_message(request, password) if agreement.can_welcome else '',
        'welcome_whatsapp': agreement.welcome_whatsapp_url(request, password),
        'payment_whatsapp': agreement.payment_whatsapp_url(request),
        'payment_url': request.build_absolute_uri(agreement.payment_path()) if agreement.needs_payment else '',
        'payment_account': agreement.payment_account() if agreement.needs_payment else None,
        'history': AgreementRequest.objects.filter(
            employee=agreement.employee
        ).exclude(pk=agreement.pk).order_by('-sent_at')[:10],
    })


@login_required
def agreement_cancel(request, pk):
    agreement = get_object_or_404(AgreementRequest, pk=pk)
    if request.method != 'POST':
        return redirect('agreement_detail', pk=pk)

    if agreement.has_responded:
        messages.error(request, 'This agreement has already been answered and cannot be cancelled.')
    else:
        agreement.status = AgreementRequest.STATUS_CANCELLED
        agreement.save(update_fields=['status', 'updated_at'])
        messages.success(request, 'Agreement link cancelled. It no longer opens.')
    return redirect('agreement_detail', pk=pk)


@login_required
def agreement_resend(request, pk):
    """Issue a fresh link. The old record is kept intact for the audit trail."""
    old = get_object_or_404(AgreementRequest.objects.select_related('employee'), pk=pk)
    if request.method != 'POST':
        return redirect('agreement_detail', pk=pk)

    template = old.template or AgreementTemplate.objects.filter(is_active=True).first()
    if template is None:
        messages.error(request, 'No active agreement template to send.')
        return redirect('agreement_detail', pk=pk)

    # Keep whatever arrangement this person was already on.
    mode, fee = template.resolve_money(old.snapshot_fee, money_mode=old.snapshot_money_mode)
    new = AgreementRequest.objects.create(
        employee=old.employee,
        template=template,
        snapshot_json=template.build_snapshot(fee_override=fee, money_mode=mode),
        snapshot_version=template.version,
        snapshot_fee=fee,
        snapshot_money_mode=mode,
        fee_due_day=old.fee_due_day if mode == MONEY_FEE and fee else None,
        sent_by=request.user,
        batch=uuid.uuid4(),
    )

    if not old.has_responded:
        old.status = AgreementRequest.STATUS_SUPERSEDED
        old.superseded_by = new
        old.save(update_fields=['status', 'superseded_by', 'updated_at'])

    messages.success(request, f'New link generated for {old.employee.full_name}.')
    return redirect('agreement_batch', batch=new.batch)


@login_required
@require_POST
def agreement_due_day(request, pk):
    """Change the day of the month a person's fee is due by (blank clears it)."""
    from employees.project_student_models import PROJECT_EMPLOYMENT_TYPE
    agreement = get_object_or_404(AgreementRequest.objects.select_related('employee'), pk=pk)
    raw = (request.POST.get('fee_due_day') or '').strip()
    day = clean_due_day(raw)
    if raw and day is None:
        messages.error(request, 'Enter a day from 1 to 28, or leave it blank.')
    else:
        agreement.fee_due_day = day
        agreement.save(update_fields=['fee_due_day'])
        messages.success(request, f'Fee now due by the {agreement.due_day_label} of each month.' if day
                         else 'Due day cleared: the fee is due by the end of each month.')
    if agreement.employee.employment_type == PROJECT_EMPLOYMENT_TYPE:
        return redirect('project_student_detail', pk=agreement.employee_id)
    return redirect(f"{reverse('emp_employee_detail', args=[agreement.employee_id])}#fees")


@login_required
def agreement_pdf(request, pk):
    """HR download of a signed copy. Falls back to the printable page when
    WeasyPrint's native libraries aren't available."""
    from employees.agreement_views import (
        _pdf_filename, render_agreement_pdf,
    )

    agreement = get_object_or_404(
        AgreementRequest.objects.select_related('employee__user'), pk=pk
    )
    if not agreement.has_responded:
        messages.error(request, 'That agreement has not been signed yet.')
        return redirect('agreement_detail', pk=pk)

    pdf = render_agreement_pdf(agreement, base_url=request.build_absolute_uri('/'))
    if pdf is None:
        return redirect('agreement_copy', token=agreement.token)

    response = HttpResponse(pdf, content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename="{_pdf_filename(agreement)}"'
    return response
