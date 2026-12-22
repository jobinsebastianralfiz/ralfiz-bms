from django.urls import path

from core import handover_views

from . import chat_views as cv
from . import greeting_views as gv
from . import issue_views as iv
from . import review_views as rv
from . import views

app_name = 'bizpartners'

urlpatterns = [
    path('', views.partner_list, name='list'),
    path('new/', views.partner_form, name='create'),
    path('reviews/', rv.staff_reviews, name='reviews'),
    path('greetings/', gv.greeting_list, name='greetings'),
    path('greetings/new/', gv.greeting_form, name='greeting_create'),
    path('greetings/<uuid:pk>/', gv.greeting_form, name='greeting_edit'),
    path('greetings/<uuid:pk>/delete/', gv.greeting_delete, name='greeting_delete'),
    path('chat/', cv.inbox, name='chat'),
    path('chat/logs/', cv.logs, name='chat_logs'),
    path('chat/logs/<uuid:pk>/', cv.log_detail, name='chat_log'),
    path('chat/logs/<uuid:pk>/download/', cv.log_download, name='chat_log_download'),
    path('chat/<uuid:partner_id>/', cv.inbox, name='chat_thread'),
    path('chat/<uuid:partner_id>/poll/', cv.staff_poll, name='chat_poll'),
    path('chat/<uuid:partner_id>/send/', cv.staff_send, name='chat_send'),
    path('chat/<uuid:partner_id>/end/', cv.staff_end, name='chat_end'),
    path('<uuid:pk>/', views.partner_detail, name='detail'),
    path('<uuid:pk>/edit/', views.partner_form, name='edit'),
    path('<uuid:pk>/login/', views.partner_login, name='login'),
    path('<uuid:pk>/login/toggle/', views.partner_login_toggle, name='login_toggle'),
    path('<uuid:partner_pk>/projects/new/', views.project_form, name='project_create'),
    # A combined invoice: one bill to the partner, each line for one of their projects.
    path('<uuid:partner_pk>/invoice/new/', views.combined_invoice_form, name='partner_bill_create'),
    path('<uuid:partner_pk>/invoice/combine/', views.combine_invoices, name='partner_bill_combine'),
    path('<uuid:partner_pk>/invoice/<uuid:pk>/edit/', views.combined_invoice_form, name='partner_bill_edit'),
    path('<uuid:partner_pk>/invoice/<uuid:pk>/delete/', views.combined_invoice_delete, name='partner_bill_delete'),
    path('<uuid:partner_pk>/invoice/<uuid:pk>/pdf/', views.combined_invoice_pdf, name='partner_bill_pdf'),
    path('<uuid:partner_pk>/invoice/<uuid:pk>/pay/', views.combined_invoice_pay, name='partner_bill_pay'),
    path('projects/<uuid:pk>/', views.project_detail, name='project'),
    path('projects/<uuid:pk>/edit/', views.project_form, name='project_edit'),
    path('projects/<uuid:pk>/edit/cancel-ai/', views.project_cancel_ai, name='project_cancel_ai'),
    path('projects/<uuid:pk>/delete/', views.project_delete, name='project_delete'),
    path('issues/alerts/', iv.issue_alerts, name='issue_alerts'),
    # Issue list. Before the <str:kind> routes, so "issues" is never read as a kind.
    path('projects/<uuid:pk>/issues/export/', iv.issue_export, name='issue_export'),
    path('projects/<uuid:pk>/issues/export.md', iv.issue_export_md, name='issue_export_md'),
    path('projects/<uuid:pk>/issues/pictures.zip', iv.issue_pictures, name='issue_pictures'),
    path('projects/<uuid:pk>/issues/<uuid:issue_id>/pictures.zip', iv.issue_pictures, name='issue_pictures_one'),
    path('projects/<uuid:pk>/issues/pictures/<uuid:image_id>/download/', iv.picture_download, name='issue_picture_download'),
    path('projects/<uuid:pk>/issues/add/', iv.issue_save, name='issue_add'),
    path('projects/<uuid:pk>/issues/read/', iv.issue_draft, name='issue_draft'),
    path('projects/<uuid:pk>/issues/add-many/', iv.issue_add_many, name='issue_add_many'),
    path('projects/<uuid:pk>/issues/import/', iv.issue_import, name='issue_import'),
    path('projects/<uuid:pk>/issues/bulk/', iv.issue_bulk, name='issue_bulk'),
    path('projects/<uuid:pk>/issues/<uuid:issue_id>/toggle/', iv.issue_toggle, name='issue_toggle'),
    path('projects/<uuid:pk>/issues/<uuid:issue_id>/save/', iv.issue_save, name='issue_save'),
    path('projects/<uuid:pk>/issues/<uuid:issue_id>/delete/', iv.issue_delete, name='issue_delete'),
    # Invoices have lines, so they get their own form. Before the <str:kind> routes.
    # Named bill_*: the sidebar and breadcrumbs light up "Invoices" for any url name with "invoice" in it.
    path('projects/<uuid:project_pk>/invoice/new/', views.invoice_form, name='bill_create'),
    path('projects/<uuid:project_pk>/invoice/<uuid:pk>/edit/', views.invoice_form, name='bill_edit'),
    path('projects/<uuid:project_pk>/invoice/<uuid:pk>/delete/', views.invoice_delete, name='bill_delete'),
    path('projects/<uuid:project_pk>/invoice/<uuid:pk>/pdf/', views.invoice_pdf, name='bill_pdf'),
    # Before the <kind> routes, which would swallow it.
    path('projects/<uuid:pk>/handover/new/', handover_views.handover_new_joint, name='handover_new'),
    path('projects/<uuid:project_pk>/<str:kind>/new/', views.item_form, name='item_create'),
    path('projects/<uuid:project_pk>/<str:kind>/<uuid:pk>/edit/', views.item_form, name='item_edit'),
    path('projects/<uuid:project_pk>/<str:kind>/<uuid:pk>/delete/', views.item_delete, name='item_delete'),
    path('projects/<uuid:project_pk>/<str:kind>/<uuid:pk>/file/', views.item_file, name='item_file'),
]
