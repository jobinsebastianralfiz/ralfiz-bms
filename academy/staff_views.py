"""HR pages: assign Academy courses to interns, project students and employees."""
from django.contrib import messages
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from core.enrolment_web_views import enrolment_admin
from employees.models import Employee
from employees.project_student_models import is_project_student

from . import staff_courses
from .models import Track


def _people():
    return Employee.objects.select_related('user').filter(status='active').order_by('user__first_name')


def _group(e):
    if is_project_student(e):
        return 'project'
    if e.employment_type == 'intern' or e.role == 'intern':
        return 'intern'
    return 'staff'


@enrolment_admin
def course_list(request):
    staff_users = Employee.objects.filter(status='active').values('user_id')
    tracks = Track.objects.filter(is_published=True).annotate(
        staff=Count('enrollments', filter=Q(enrollments__student__user__in=staff_users), distinct=True),
        lesson_count=Count('lessons', distinct=True),
    ).order_by('sort_order')
    return render(request, 'hr/course_list.html', {'tracks': tracks})


@enrolment_admin
def course_detail(request, track_id):
    track = get_object_or_404(Track, pk=track_id, is_published=True)
    enrolled = staff_courses.enrolled_employees(track)
    have = {e.pk for e, _ in enrolled}
    free = [e for e in _people() if e.pk not in have]
    groups = [(key, label, [e for e in free if _group(e) == key])
              for key, label in (('intern', 'Interns'), ('project', 'Project students'), ('staff', 'Employees'))]
    return render(request, 'hr/course_detail.html', {
        'track': track, 'enrolled': enrolled, 'groups': [g for g in groups if g[2]],
        'lesson_count': track.lessons.count(),
    })


@enrolment_admin
@require_POST
def course_assign(request, track_id):
    track = get_object_or_404(Track, pk=track_id, is_published=True)
    ids = request.POST.getlist('employees')
    people = list(_people().filter(pk__in=ids)) if ids else []
    if not people:
        messages.error(request, 'Pick at least one person.')
        return redirect('staff_course', track_id=track.pk)
    added, already, blocked = staff_courses.assign(track, people)
    if added:
        messages.success(request, f'{track.name} assigned to {", ".join(added)}. They have been notified.')
    if already:
        messages.info(request, f'Already had it: {", ".join(already)}.')
    if blocked:
        messages.warning(request, f'Academy access is switched off for {", ".join(blocked)}; '
                                  'turn it on in Academy → Students first.')
    return redirect('staff_course', track_id=track.pk)


@enrolment_admin
@require_POST
def course_remove(request, track_id, employee_id):
    track = get_object_or_404(Track, pk=track_id)
    e = get_object_or_404(Employee, pk=employee_id)
    if staff_courses.unassign(track, e):
        messages.success(request, f'{track.name} removed for {e.full_name}. Their progress is kept '
                                  'if you assign it again.')
    return redirect('staff_course', track_id=track.pk)
