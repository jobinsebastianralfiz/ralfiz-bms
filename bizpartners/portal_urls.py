from django.urls import path

from . import chat_views as cv
from . import issue_views as iv
from . import portal_views as v
from . import review_views as rv
from . import team_views as tv

app_name = 'bizpartners_portal'

urlpatterns = [
    path('login/', v.portal_login, name='login'),
    path('logout/', v.portal_logout, name='logout'),
    path('', v.dashboard, name='dashboard'),
    path('projects/', v.projects, name='projects'),
    path('projects/new/', v.project_request, name='project_request'),
    path('projects/new/ai/', v.project_request_ai, name='project_request_ai'),
    path('projects/<uuid:pk>/', v.project_detail, name='project'),
    path('projects/<uuid:pk>/offer/', v.project_offer, name='project_offer'),
    path('projects/<uuid:pk>/issues/export/', iv.portal_issue_export, name='issue_export'),
    path('projects/<uuid:pk>/issues/export.md', iv.portal_issue_export_md, name='issue_export_md'),
    path('projects/<uuid:pk>/issues/pictures.zip', iv.portal_issue_pictures, name='issue_pictures'),
    path('projects/<uuid:pk>/issues/<uuid:issue_id>/pictures.zip', iv.portal_issue_pictures, name='issue_pictures_one'),
    path('projects/<uuid:pk>/issues/pictures/<uuid:image_id>/download/', iv.portal_picture_download, name='issue_picture_download'),
    path('projects/<uuid:pk>/issues/read/', iv.portal_issue_draft, name='issue_draft'),
    path('projects/<uuid:pk>/issues/add/', iv.portal_issue_add, name='issue_add'),
    path('projects/<uuid:project_pk>/<str:kind>/<uuid:pk>/file/', v.item_file, name='item_file'),
    path('alerts/', v.alerts, name='alerts'),
    path('chat/', cv.portal_chat, name='chat'),
    path('chat/poll/', cv.portal_poll, name='chat_poll'),
    path('chat/send/', cv.portal_send, name='chat_send'),
    path('chat/end/', cv.portal_end, name='chat_end'),
    path('chat/history/', cv.portal_history, name='chat_history'),
    path('chat/history/<uuid:pk>/', cv.portal_history_detail, name='chat_session'),
    path('payments/', v.payments, name='payments'),
    path('quotes/', v.quotes, name='quotes'),
    path('invoices/', v.invoices, name='invoices'),
    path('invoices/<uuid:pk>/pdf/', v.invoice_pdf, name='invoice_pdf'),
    path('review/', rv.review, name='review'),
    path('password/', v.change_password, name='password'),
    path('team/', tv.team, name='team'),
    path('team/new/', tv.team_form, name='team_create'),
    path('team/<uuid:pk>/', tv.team_form, name='team_edit'),
    path('team/<uuid:pk>/toggle/', tv.team_toggle, name='team_toggle'),
    path('team/<uuid:pk>/remove/', tv.team_remove, name='team_remove'),
]
