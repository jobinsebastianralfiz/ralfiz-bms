from django.urls import path

from . import staff_views as v

urlpatterns = [
    path('', v.course_list, name='staff_courses_hr'),
    path('<str:track_id>/', v.course_detail, name='staff_course'),
    path('<str:track_id>/assign/', v.course_assign, name='staff_course_assign'),
    path('<str:track_id>/remove/<uuid:employee_id>/', v.course_remove, name='staff_course_remove'),
]
