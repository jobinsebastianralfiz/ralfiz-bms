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
                     'unread': project.messages.filter(from_student=True, read_at__isnull=True).count(),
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
        if project.board_id:
            from .academic_project_services import ensure_board
            ensure_board(project)  # keeps the board's name, deadline and lead (mentor) in step
        messages.success(request, 'Project saved.')
        return redirect('project_student_detail', pk=pk)

    from django.utils import timezone

    from .academic_project_services import board_summary, github_token
    # The office has now seen what the student wrote.
    project.messages.filter(from_student=True, read_at__isnull=True).update(read_at=timezone.now())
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
        'chat': list(project.messages.select_related('sender')[:200]),
        'board': board_summary(project),
        'github_ready': bool(github_token()),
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


# ---------------------------------------------------------------- abstract, plan, board, GitHub, chat

def _student(pk):
    employee = get_object_or_404(Employee.objects.select_related('user'), pk=pk,
                                 employment_type=PROJECT_EMPLOYMENT_TYPE)
    return employee, project_for(employee)


def serve_abstract(project):
    import mimetypes
    from pathlib import Path

    from django.http import FileResponse, Http404
    f = project.abstract_file
    if not f:
        raise Http404
    name = project.abstract_file_name or f'abstract{Path(f.name).suffix}'
    response = FileResponse(f.open('rb'), content_type=mimetypes.guess_type(f.name)[0] or 'application/octet-stream',
                            filename=name)
    response['X-Content-Type-Options'] = 'nosniff'
    return response


@enrolment_admin
def project_student_abstract(request, pk):
    return serve_abstract(_student(pk)[1])


@enrolment_admin
@require_POST
def project_student_plan_draft(request, pk):
    """Ask Claude for a weekly sprint plan from the abstract; it waits for review."""
    from django.utils import timezone

    from .academic_plan_ai import PlanAIError, draft_plan
    from .academic_project_services import plan_window
    employee, project = _student(pk)
    start, end = plan_window(project)
    try:
        project.plan_draft = draft_plan(project, start, end)
    except PlanAIError as exc:
        messages.error(request, str(exc))
        return redirect('project_student_detail', pk=pk)
    project.plan_drafted_at = timezone.now()
    project.save(update_fields=['plan_draft', 'plan_drafted_at', 'updated_at'])
    return redirect('project_student_plan', pk=pk)


@enrolment_admin
def project_student_plan(request, pk):
    """Review the AI's sprint plan: edit or untick, then put it on the student's board."""
    from .academic_project_services import create_plan_on_board, parse_draft_dates
    employee, project = _student(pk)
    draft = project.plan_draft
    if not draft:
        messages.info(request, 'No plan waiting for review. Draft one with AI first.')
        return redirect('project_student_detail', pk=pk)
    sprints = parse_draft_dates(draft)

    if request.method == 'POST':
        if request.POST.get('discard'):
            project.plan_draft = None
            project.save(update_fields=['plan_draft', 'updated_at'])
            messages.success(request, 'Draft plan discarded.')
            return redirect('project_student_detail', pk=pk)
        chosen = []
        for i, sp in enumerate(sprints):
            if not request.POST.get(f'sprint_{i}'):
                continue
            tasks = []
            for j, t in enumerate(sp['tasks']):
                title = (request.POST.get(f'title_{i}_{j}') or '').strip()
                if request.POST.get(f'task_{i}_{j}') and title:
                    tasks.append({**t, 'title': title,
                                  'description': (request.POST.get(f'desc_{i}_{j}') or '').strip()})
            chosen.append({**sp, 'name': (request.POST.get(f'name_{i}') or sp['name']).strip(),
                           'goal': (request.POST.get(f'goal_{i}') or '').strip(), 'tasks': tasks})
        if not chosen:
            messages.error(request, 'Tick at least one week to add.')
            return redirect('project_student_plan', pk=pk)
        count = create_plan_on_board(project, chosen, request.user)
        messages.success(request, f'{len(chosen)} week{"s" if len(chosen) != 1 else ""} and {count} task'
                                  f'{"s" if count != 1 else ""} added to {employee.full_name}\'s board.')
        return redirect('project_student_detail', pk=pk)

    return render(request, 'hr/project_student_plan.html', {
        'employee': employee, 'project': project, 'sprints': sprints,
        'task_total': sum(len(s['tasks']) for s in sprints),
    })


@enrolment_admin
@require_POST
def project_student_board(request, pk):
    from django.urls import reverse

    from .academic_project_services import ensure_board
    board = ensure_board(_student(pk)[1])
    return redirect(f"{reverse('task_board')}?project={board.pk}")


@enrolment_admin
@require_POST
def project_student_github(request, pk):
    """Save the repository and invite the student to it as a collaborator."""
    from django.utils import timezone

    from .academic_project_services import GitHubError, invite_collaborator, parse_repo
    employee, project = _student(pk)
    repo = (request.POST.get('github_repo') or '').strip().rstrip('/')
    if repo:
        try:
            owner, name = parse_repo(repo)
        except GitHubError as exc:
            messages.error(request, str(exc))
            return redirect(f"{reverse_detail(pk)}#github")
        repo = f'https://github.com/{owner}/{name}'
    project.github_repo = repo
    project.save(update_fields=['github_repo', 'updated_at'])
    if project.board_id:
        project.board.github_repo = repo
        project.board.save(update_fields=['github_repo', 'updated_at'])
    if request.POST.get('invite') and repo:
        try:
            result = invite_collaborator(repo, employee.github_username)
        except GitHubError as exc:
            messages.error(request, str(exc))
        else:
            project.github_invited_at = timezone.now()
            project.github_invited_as = employee.github_username
            project.save(update_fields=['github_invited_at', 'github_invited_as', 'updated_at'])
            messages.success(request, f'@{employee.github_username} invited to {repo}. They accept the invite '
                                      'from their GitHub email or notifications.' if result == 'invited'
                             else f'@{employee.github_username} already has access to {repo}.')
    else:
        messages.success(request, 'Repository saved.' if repo else 'Repository removed.')
    return redirect(f"{reverse_detail(pk)}#github")


def reverse_detail(pk):
    from django.urls import reverse
    return reverse('project_student_detail', args=[pk])


@enrolment_admin
@require_POST
def project_student_chat(request, pk):
    from employees.project_student_models import ProjectChatMessage

    from .academic_project_services import notify_chat
    employee, project = _student(pk)
    body = (request.POST.get('body') or '').strip()[:4000]
    if body:
        msg = ProjectChatMessage.objects.create(project=project, sender=request.user, body=body)
        notify_chat(msg, request)
    return redirect(f"{reverse_detail(pk)}#chat")
