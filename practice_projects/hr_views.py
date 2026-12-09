"""HR screens for Practice Projects (/hr/practice-projects/): upload a package
zip, give it to interns, review their code. Training only: these are not
client projects and never appear with them."""
from django.contrib import messages
from django.db.models import Count, Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.dateparse import parse_date
from django.views.decorators.http import require_POST

from core.enrolment_web_views import enrolment_admin
from employees.models import Employee

from . import services
from .models import PracticeAssignment, PracticeProject


def _people():
    return Employee.objects.select_related('user').filter(status='active').order_by('user__first_name')


def _is_intern(e):
    return e.employment_type == 'intern' or e.role == 'intern'


def _zip_response(data, filename):
    resp = HttpResponse(bytes(data), content_type='application/zip')
    resp['Content-Disposition'] = f'attachment; filename="{filename}"'
    resp['Cache-Control'] = 'private, no-store'
    return resp


@enrolment_admin
def project_list(request):
    if request.method == 'POST':
        f = request.FILES.get('file')
        if not f:
            messages.error(request, 'Choose a package .zip to upload.')
            return redirect('practice_list')
        if f.size > services.MAX_PACKAGE:
            messages.error(request, 'The package is larger than 5 MB.')
            return redirect('practice_list')
        try:
            p = services.import_package(f.read(), request.user)
        except services.PackageError as e:
            messages.error(request, f'Could not use this package: {e}')
            return redirect('practice_list')
        note = f' (version {p.version}; earlier versions are hidden, people who have them keep them)' \
            if p.version > 1 else ''
        messages.success(request, f'"{p.title}" uploaded with {len(p.expected_tests)} tests{note}. '
                                  f'Now give it to interns.')
        return redirect('practice_detail', pk=p.pk)

    show_old = request.GET.get('all') == '1'
    qs = PracticeProject.objects.defer('package_zip', 'starter_zip').annotate(
        given=Count('assignments'),
        passed=Count('assignments', filter=Q(assignments__status='passed')),
        approved=Count('assignments', filter=Q(assignments__status='approved')),
    )
    if not show_old:
        qs = qs.filter(Q(is_active=True) | Q(given__gt=0))
    return render(request, 'hr/practice_list.html', {'projects': qs, 'show_old': show_old})


@enrolment_admin
def project_detail(request, pk):
    p = get_object_or_404(PracticeProject.objects.defer('package_zip', 'starter_zip'), pk=pk)
    given = list(p.assignments.select_related('assignee__user', 'mentor__user').order_by('assignee__user__first_name'))
    have = {a.assignee_id for a in given}
    people = list(_people())
    newer = PracticeProject.objects.filter(slug=p.slug, version__gt=p.version).order_by('-version').first()
    return render(request, 'hr/practice_detail.html', {
        'p': p, 'given': given, 'readme': services.readme_html(p.readme_md), 'newer': newer,
        'simple': services.readme_html(p.simple_md),
        'available_interns': [e for e in people if e.pk not in have and _is_intern(e)],
        'available_staff': [e for e in people if e.pk not in have and not _is_intern(e)],
        'mentors': [e for e in people if not _is_intern(e)],
    })


@enrolment_admin
@require_POST
def project_assign(request, pk):
    p = get_object_or_404(PracticeProject, pk=pk)
    ids = request.POST.getlist('employees')
    people = list(_people().filter(pk__in=ids)) if ids else []
    if not people:
        messages.error(request, 'Pick at least one person.')
        return redirect('practice_detail', pk=pk)
    mentor = _people().filter(pk=request.POST.get('mentor') or None).first() if request.POST.get('mentor') else None
    xp = request.POST.get('xp_reward', '').strip()
    made = services.assign(p, people, by=request.user, mentor=mentor,
                           due_date=parse_date(request.POST.get('due_date') or ''),
                           xp_reward=int(xp) if xp.isdigit() else 0)
    messages.success(request, f'Given to {len(made)} {"person" if len(made) == 1 else "people"}. '
                              f'It is under Practice on their staff portal now.')
    return redirect('practice_detail', pk=pk)


@enrolment_admin
@require_POST
def project_toggle(request, pk):
    p = get_object_or_404(PracticeProject, pk=pk)
    p.is_active = not p.is_active
    p.save(update_fields=['is_active', 'updated_at'])
    messages.success(request, f'"{p.title}" is {"shown" if p.is_active else "hidden"} in the upload list.')
    return redirect('practice_detail', pk=pk)


@enrolment_admin
@require_POST
def project_simple(request, pk):
    """Edit the plain-language "In simple words" text interns see first."""
    p = get_object_or_404(PracticeProject, pk=pk)
    p.simple_md = (request.POST.get('simple_md') or '').strip()[:20000]
    p.save(update_fields=['simple_md', 'updated_at'])
    messages.success(request, 'Saved. Interns with this project see the new text now.')
    return redirect('practice_detail', pk=pk)


@enrolment_admin
def project_package(request, pk):
    """The full upload, solution included. HR only."""
    p = get_object_or_404(PracticeProject, pk=pk)
    return _zip_response(p.package_zip, f'{p.slug}-v{p.version}.zip')


@enrolment_admin
def project_starter(request, pk):
    p = get_object_or_404(PracticeProject, pk=pk)
    return _zip_response(p.starter_zip, f'{p.slug}-starter.zip')


@enrolment_admin
def assignment_detail(request, pk):
    a = get_object_or_404(PracticeAssignment.objects.select_related(
        'project', 'assignee__user', 'mentor__user'), pk=pk)
    subs = list(a.submissions.all())
    chosen = subs[0] if subs else None
    want = request.GET.get('attempt')
    if want and want.isdigit():
        chosen = next((s for s in subs if s.attempt_no == int(want)), chosen)
    if request.method == 'POST' and request.POST.get('action') == 'repo':
        if services.setup_repo(a):
            messages.success(request, f'GitHub repo ready: {a.github_repo}'
                                      + (f' (invited {a.github_invited}).' if a.github_invited else
                                         '. The intern still has to save their GitHub username.'))
        else:
            messages.error(request, f'GitHub: {a.github_error}')
        return redirect('practice_assignment', pk=pk)
    if request.method == 'POST' and request.POST.get('action') == 'poll' and subs and subs[0].status == 'queued':
        services.poll(subs[0], force=True)
        return redirect('practice_assignment', pk=pk)
    if request.method == 'POST':
        decision = request.POST.get('decision')
        raw = (request.POST.get('mentor_score') or '').strip()
        score = int(raw) if raw.isdigit() else None
        if score is not None and score > 10:
            messages.error(request, 'Score is out of 10.')
            return redirect('practice_assignment', pk=pk)
        if decision == 'approve' and score is None:
            messages.error(request, 'Give a code-quality score (0-10) before approving.')
            return redirect('practice_assignment', pk=pk)
        extra = (request.POST.get('extra_attempts') or '0').strip()
        try:
            services.review(a, decision, score=score, feedback=(request.POST.get('feedback') or '').strip(),
                            extra_attempts=int(extra) if extra.isdigit() else 0, by=request.user)
        except ValueError as e:
            messages.error(request, str(e))
            return redirect('practice_assignment', pk=pk)
        messages.success(request, 'Approved.' if decision == 'approve' else 'Sent back for changes.')
        return redirect('practice_assignment', pk=pk)
    tests = sorted((chosen.result or {}).get('tests', []), key=lambda t: t.get('passed', False)) if chosen else []
    return render(request, 'hr/practice_assignment.html', {
        'a': a, 'subs': subs, 's': chosen, 'tests': tests,
        'code_lines': chosen.code.splitlines() if chosen else [],
        'rejected': bool(chosen and any(f.startswith(('The test report does not', 'Push changed')) for f in chosen.flags or [])
                         and chosen.status == 'done'),
    })
