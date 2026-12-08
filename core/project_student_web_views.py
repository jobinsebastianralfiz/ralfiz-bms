"""HR screens for academic project students: who is on a project, how far
along each is, whether they are paying, and their certificates."""
from datetime import date

from django.contrib import messages
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from employees.fee_models import fee_schedule
from employees.models import CertificateTemplate, Employee, InternEnrolment
from employees.project_student_models import PROJECT_EMPLOYMENT_TYPE, AcademicProject, project_for

from .enrolment_web_views import enrolment_admin


def _students():
    return (Employee.objects.filter(employment_type=PROJECT_EMPLOYMENT_TYPE)
            .select_related('user', 'academic_project', 'enrolment')
            .prefetch_related('agreement_requests', 'fee_payments'))


@enrolment_admin
def project_student_list(request):
    show = request.GET.get('show', 'active')
    stage = request.GET.get('stage', '')
    search = request.GET.get('q', '').strip()

    qs = _students()
    if show == 'active':
        qs = qs.filter(status='active')
    if search:
        qs = qs.filter(Q(user__first_name__icontains=search) | Q(user__last_name__icontains=search)
                       | Q(employee_id__icontains=search) | Q(academic_project__title__icontains=search)
                       | Q(enrolment__college_name__icontains=search))

    rows, counts = [], {key: 0 for key in AcademicProject.STAGE_KEYS}
    owing = 0
    for emp in qs.order_by('user__first_name'):
        project = project_for(emp)
        counts[project.stage] += 1
        schedule = fee_schedule(emp)
        if schedule and schedule['outstanding']:
            owing += 1
        if stage and project.stage != stage:
            continue
        rows.append({'employee': emp, 'project': project, 'fee': schedule,
                     'agreement': emp.agreed_agreement,
                     'college': getattr(getattr(emp, 'enrolment', None), 'college_name', '')})

    waiting = InternEnrolment.objects.filter(kind=InternEnrolment.KIND_PROJECT,
                                             status=InternEnrolment.STATUS_SUBMITTED).count()
    return render(request, 'hr/project_student_list.html', {
        'rows': rows, 'counts': counts, 'owing': owing, 'waiting': waiting,
        'stages': AcademicProject.STAGE_CHOICES, 'stage': stage, 'show': show, 'search': search,
        'total': sum(counts.values()),
    })


def _parse_date(value):
    try:
        return date.fromisoformat(value) if value else None
    except ValueError:
        raise ValueError(f'"{value}" is not a valid date.')


def _mentors():
    """Anyone who can guide: active staff, team members and active non-intern employees."""
    return (User.objects.filter(is_active=True)
            .filter(Q(is_staff=True) | Q(team_profile__isnull=False)
                    | (Q(employee_profile__status='active') & ~Q(employee_profile__role='intern')))
            .distinct().order_by('first_name', 'username'))


@enrolment_admin
def project_student_detail(request, pk):
    employee = get_object_or_404(Employee.objects.select_related('user'), pk=pk,
                                 employment_type=PROJECT_EMPLOYMENT_TYPE)
    project = project_for(employee)

    if request.method == 'POST':
        try:
            submission = _parse_date(request.POST.get('submission_date', '').strip())
            viva = _parse_date(request.POST.get('viva_date', '').strip())
            project.set_stage(request.POST.get('stage') or project.stage)
        except ValueError as exc:
            messages.error(request, str(exc))
            return redirect('project_student_detail', pk=pk)
        for field in ('title', 'technology', 'abstract', 'team_members', 'college_guide', 'notes'):
            setattr(project, field, (request.POST.get(field) or '').strip())
        project.submission_date, project.viva_date = submission, viva
        project.wants_internship_certificate = bool(request.POST.get('wants_internship_certificate'))
        mentor_id = request.POST.get('mentor') or ''
        project.mentor = _mentors().filter(pk=mentor_id).first() if mentor_id.isdigit() else None
        project.save()
        messages.success(request, 'Project saved.')
        return redirect('project_student_detail', pk=pk)

    enrolment = getattr(employee, 'enrolment', None)
    templates = {kind: list(CertificateTemplate.objects.filter(certificate_type=kind, is_active=True))
                 for kind in ('project', 'inter')}
    certificates = [{'kind': kind, 'label': label, 'cert': cert, 'templates': templates[kind]}
                    for kind, label, cert in project.certificates_due()]
    return render(request, 'hr/project_student_detail.html', {
        'employee': employee,
        'project': project,
        'enrolment': enrolment,
        'fee': fee_schedule(employee),
        'agreement': employee.agreed_agreement,
        'stages': AcademicProject.STAGE_CHOICES,
        'mentors': _mentors(),
        'certificates': certificates,
        'salutation': 'Ms.' if employee.gender == 'female' else 'Mr.' if employee.gender == 'male' else '',
        'college': getattr(enrolment, 'college_name', ''),
        'recent_reports': employee.daily_reports.order_by('-date')[:5],
    })


@enrolment_admin
@require_POST
def project_student_certificate(request, pk):
    employee = get_object_or_404(Employee, pk=pk, employment_type=PROJECT_EMPLOYMENT_TYPE)
    project = project_for(employee)
    kind = request.POST.get('kind', '')
    salutation = request.POST.get('salutation', '')
    if salutation not in ('Mr.', 'Ms.', 'Mrs.'):
        messages.error(request, 'Choose Mr. or Ms. for the certificate.')
        return redirect('project_student_detail', pk=pk)
    try:
        template = CertificateTemplate.objects.filter(pk=request.POST.get('template'), is_active=True).first()
    except (ValueError, ValidationError):
        template = None
    try:
        cert = project.issue_certificate(kind, template, salutation, request.user,
                                         college_name=(request.POST.get('college_name') or '').strip())
    except ValueError as exc:
        messages.error(request, str(exc))
    else:
        messages.success(request, f'{cert.title.title()} {cert.certificate_number} issued.')
    return redirect('project_student_detail', pk=pk)
