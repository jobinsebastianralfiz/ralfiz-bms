"""HR side of Practice Projects, mounted at /hr/practice-projects/ (training only, not client projects)."""
from django.urls import path

from . import hr_views as v

urlpatterns = [
    path('', v.project_list, name='practice_list'),
    path('<uuid:pk>/', v.project_detail, name='practice_detail'),
    path('<uuid:pk>/assign/', v.project_assign, name='practice_assign'),
    path('<uuid:pk>/toggle/', v.project_toggle, name='practice_toggle'),
    path('<uuid:pk>/simple/', v.project_simple, name='practice_simple'),
    path('<uuid:pk>/package.zip', v.project_package, name='practice_package'),
    path('<uuid:pk>/starter.zip', v.project_starter, name='practice_starter'),
    path('work/<uuid:pk>/', v.assignment_detail, name='practice_assignment'),
]
