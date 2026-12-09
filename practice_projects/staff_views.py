"""Practice Projects in the staff portal (/staff/practice/). Training only:
kept apart from the Projects boards, which are real client work."""
from django.contrib import messages
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from employees.portal_views import _base_context, staff_required

from . import services
from .models import PracticeAssignment


def _mine(request, pk):
    """404 unless this assignment belongs to the logged-in person."""
    return get_object_or_404(PracticeAssignment.objects.select_related('project', 'mentor__user'),
                             pk=pk, assignee=request.employee)


@staff_required
def practice_list(request):
    rows = list(PracticeAssignment.objects.filter(assignee=request.employee)
                .select_related('project').defer('project__package_zip', 'project__grader_zip',
                                                 'project__starter_zip'))
    ctx = _base_context(request, 'practice')
    ctx.update({'rows': rows, 'today': timezone.localdate()})
    return render(request, 'staff/practice_list.html', ctx)


@staff_required
def practice_detail(request, pk):
    a = _mine(request, pk)
    if request.method == 'POST':
        f = request.FILES.get('file')
        if not f:
            messages.error(request, f'Choose your {a.project.module} to submit.')
            return redirect('staff:practice_detail', pk=pk)
        if f.size > services.MAX_SUBMISSION:
            messages.error(request, 'The file is larger than 200 KB.')
            return redirect('staff:practice_detail', pk=pk)
        try:
            services.submit(a, f.name, f.read())
        except services.SubmissionError as e:
            messages.error(request, str(e))
        else:
            messages.success(request, 'Submitted. Your code is being checked.')
        return redirect('staff:practice_detail', pk=pk)
    subs = list(a.submissions.all())
    latest = subs[0] if subs else None
    tests = sorted((latest.result or {}).get('tests', []), key=lambda t: t.get('passed', False)) \
        if latest and latest.status == 'done' else []
    ctx = _base_context(request, 'practice')
    ctx.update({
        'a': a, 'p': a.project, 'subs': subs, 'latest': latest, 'tests': tests,
        'readme': services.readme_html(a.project.readme_md),
        'checking': bool(latest and latest.status in ('queued', 'running')),
        'can_submit': a.status != 'approved' and a.attempts_left > 0,
    })
    return render(request, 'staff/practice_detail.html', ctx)


@staff_required
def practice_starter(request, pk):
    a = _mine(request, pk)
    resp = HttpResponse(bytes(a.project.starter_zip), content_type='application/zip')
    resp['Content-Disposition'] = f'attachment; filename="{a.project.slug}-starter.zip"'
    resp['Cache-Control'] = 'private, no-store'
    return resp


@staff_required
def practice_status(request, pk):
    a = _mine(request, pk)
    s = a.submissions.first()
    if s is None:
        return JsonResponse({'status': 'none'})
    return JsonResponse({'status': s.status, 'attempt': s.attempt_no, 'passed': s.passed,
                         'total': s.total, 'percentage': float(s.percentage)})
