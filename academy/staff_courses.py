"""Academy courses assigned by HR to staff: interns, project students and employees.

Staff are Employees, not Academy students, so assigning a course gives their
login a Student profile (if it has none) and an Enrollment in the track. They
then learn at /academy/ like any student; an active employee with a Student
profile is not confined to /academy/ (see academy.access.student_only).
The intern bootcamp (employees.bootcamp) uses the same pattern for one track.
"""
import logging

from django.urls import reverse

from .models import Enrollment, Student, Track
from .progress import track_summary

log = logging.getLogger(__name__)
BATCH = 'Staff'


def assign(track, employees):
    """Enrol each employee in the track. Returns (added, already, blocked) name lists.

    A login whose Academy access HR switched off (Student.status != active) is
    left alone and reported as blocked.
    """
    added, already, blocked = [], [], []
    for e in employees:
        student, _ = Student.objects.get_or_create(user=e.user, defaults={'batch': BATCH})
        if student.status != 'active':
            blocked.append(e.full_name)
            continue
        _, created = Enrollment.objects.get_or_create(student=student, track=track, defaults={'batch': BATCH})
        if created:
            added.append(e.full_name)
            notify(e, track)
        else:
            already.append(e.full_name)
    return added, already, blocked


def unassign(track, employee):
    return Enrollment.objects.filter(student__user=employee.user, track=track).delete()[0] > 0


def enrolled_employees(track):
    """Active employees enrolled in the track, with their progress."""
    from employees.models import Employee
    people = (Employee.objects.select_related('user')
              .filter(status='active', user__student_profile__enrollments__track=track)
              .order_by('user__first_name').distinct())
    lessons = list(track.lessons.select_related('domain'))
    return [(e, track_summary(e.user, track, lessons)) for e in people]


def tracks_for(employee):
    """Published tracks this employee is enrolled in, with progress."""
    tracks = (Track.objects.filter(is_published=True, enrollments__student__user=employee.user,
                                   enrollments__student__status='active')
              .order_by('sort_order').distinct())
    return [track_summary(employee.user, t) for t in tracks]


def to_finish_before_joining(employee):
    """Courses someone who joins on a later day should complete first ([] once they have joined)."""
    return [c for c in tracks_for(employee) if not c['completed']] if employee.is_booked else []


def notify(employee, track):
    from employees.models import Notification
    title = 'New course for you'
    body = f'{track.name}: open it from Courses on your staff portal.'
    payload = {'type': 'course', 'url': reverse('staff:courses'), 'track_id': track.pk}
    Notification.objects.create(employee=employee, title=title, body=body,
                                notification_type='general', data=payload)
    try:
        from employees.utils import send_push_notification
        send_push_notification(employee, title, body, data=payload)
    except Exception as e:  # noqa: BLE001
        log.warning('Course push failed for %s: %s', employee, e)
