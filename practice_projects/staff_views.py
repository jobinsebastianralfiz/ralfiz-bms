"""Practice Projects in the staff portal (/staff/practice/). Training only:
kept apart from the Projects boards, which are real client work.

The intern works in their private GitHub repo and presses "Check my latest
push"; GitHub Actions runs the tests and this page shows the result."""
from django.contrib import messages
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from employees.portal_views import _base_context, staff_required

from . import services
from .models import PracticeAssignment


def _mine(request, pk):
    """404 unless this assignment belongs to the logged-in person."""
    return get_object_or_404(PracticeAssignment.objects.select_related('project', 'mentor__user', 'assignee__user'),
                             pk=pk, assignee=request.employee)


@staff_required
def practice_list(request):
    rows = list(PracticeAssignment.objects.filter(assignee=request.employee)
                .select_related('project').defer('project__package_zip', 'project__starter_zip'))
    ctx = _base_context(request, 'practice')
    ctx.update({'rows': rows, 'today': timezone.localdate()})
    return render(request, 'staff/practice_list.html', ctx)


def _steps(a, subs):
    """The five steps of a practice project, each done / current / later."""
    pushed = bool(subs) or a.status in ('passed', 'approved', 'needs_changes')
    rows = [
        ('GitHub account', 'Make a free account at github.com and save your username here.',
         bool(a.assignee.github_username)),
        ('Accept the invite', 'GitHub emails you an invite to your private repo. Open it and press Accept.',
         pushed),
        ('Write the code', f'Clone the repo, fill in {a.project.module} and run the tests on your laptop.',
         pushed),
        ('Push and check', f'Push to GitHub, then press "Check my latest push". You need '
                           f'{a.project.pass_percentage}% of the tests to pass.',
         a.status in ('passed', 'approved')),
        ('Mentor review', 'Your mentor reads your code and approves it or asks for changes.',
         a.status == 'approved'),
    ]
    out, current_set = [], False
    for n, (title, text, done) in enumerate(rows, 1):
        state = 'done' if done else ('later' if current_set else 'now')
        current_set = current_set or state == 'now'
        out.append({'n': n, 'title': title, 'text': text, 'state': state})
    if a.status == 'needs_changes':
        for st in out:
            st['state'] = 'done' if st['n'] < 3 else ('now' if st['n'] == 3 else 'later')
        out[2]['text'] = 'Your mentor asked for changes (see their feedback). Fix your code and push again.'
    return out


@staff_required
def practice_detail(request, pk):
    a = _mine(request, pk)
    # They saved (or changed) their GitHub username since the repo was made: invite them now.
    if a.github_repo and a.assignee.github_username and a.github_invited != a.assignee.github_username:
        services.setup_repo(a)
    subs = list(a.submissions.all())
    latest = subs[0] if subs else None
    if latest and latest.status == 'queued':
        latest = services.poll(latest)
        subs[0] = latest
    tests = sorted((latest.result or {}).get('tests', []), key=lambda t: t.get('passed', False)) \
        if latest and latest.status == 'done' else []
    ctx = _base_context(request, 'practice')
    ctx.update({
        'a': a, 'p': a.project, 'subs': subs, 'latest': latest, 'tests': tests,
        'readme': services.readme_html(services.brief_md(a.project)),
        'steps': _steps(a, subs),
        'task': services.task_spec(a.project),
        'simple': services.readme_html(a.project.simple_md),
        'checking': bool(latest and latest.status == 'queued'),
        'can_check': a.status != 'approved' and a.attempts_left > 0 and bool(a.starter_sha),
        # Nothing to check until they have repo access: hide the button before then.
        'needs_github': not (a.assignee.github_username and a.github_invited),
        'rejected': bool(latest and any(f.startswith(('The test report does not', 'Push changed'))
                                        for f in latest.flags or [])),
    })
    return render(request, 'staff/practice_detail.html', ctx)


@staff_required
@require_POST
def practice_check(request, pk):
    a = _mine(request, pk)
    try:
        services.check_push(a)
    except services.SubmissionError as e:
        messages.error(request, str(e))
    else:
        messages.success(request, 'Got your latest push. GitHub is running the tests.')
    return redirect('staff:practice_detail', pk=pk)


@staff_required
def practice_status(request, pk):
    a = _mine(request, pk)
    s = a.submissions.first()
    if s is None:
        return JsonResponse({'status': 'none'})
    s = services.poll(s)
    return JsonResponse({'status': s.status, 'attempt': s.attempt_no, 'passed': s.passed,
                         'total': s.total, 'percentage': float(s.percentage)})
