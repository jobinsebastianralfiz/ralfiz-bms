from django.urls import path
from pulse import views as pulse_views
from employees import fee_views
from . import views
from website import views as website_views
from gympro_licensing import web_views as gympro_web_views
from eduflow_licensing import web_views as eduflow_web_views
from ralfpos_licensing import web_views as ralfpos_web_views
from shopmanager_licensing import web_views as shopmanager_web_views
from uat import web_views as uat_web_views
from . import agreement_web_views
from . import agreement_wording_views
from . import client_agreement_views
from . import signoff_views
from . import handover_views
from . import enrolment_web_views
from . import project_student_web_views
from . import offer_web_views
from . import resignation_web_views
from . import mcq_test_views
from . import quote_link_views

urlpatterns = [
    # Public Pages
    path('interiodesk/guide/', views.interiodesk_guide, name='interiodesk_guide'),
    path('share/feature-request/<uuid:token>/', views.public_feature_request, name='public_feature_request'),

    # Feature Requests (admin)
    path('feature-requests/', views.feature_request_list, name='feature_request_list'),
    path('feature-requests/create/', views.feature_request_create, name='feature_request_create'),
    path('feature-requests/<uuid:pk>/', views.feature_request_detail, name='feature_request_detail'),
    path('feature-requests/<uuid:pk>/regenerate/', views.feature_request_regenerate, name='feature_request_regenerate'),
    path('feature-requests/<uuid:pk>/delete/', views.feature_request_delete, name='feature_request_delete'),

    # Project Types & Features (admin)
    path('feature-requests/types/', views.project_type_list, name='project_type_list'),
    path('feature-requests/types/save/', views.project_type_save, name='project_type_save'),
    path('feature-requests/types/<uuid:pk>/delete/', views.project_type_delete, name='project_type_delete'),
    path('feature-requests/features/save/', views.project_feature_save, name='project_feature_save'),
    path('feature-requests/features/<uuid:pk>/delete/', views.project_feature_delete, name='project_feature_delete'),

    # Authentication
    path('login/', views.login_view, name='login'),
    path('logout/', views.logout_view, name='logout'),

    # Dashboard
    #
    # '/' is the light dashboard. The PULSE constellation lives at /portfolio/
    # and the original widget dashboard at /dashboard/legacy/. Accounts that
    # cannot see business figures are sent to the legacy dashboard, never to
    # '/', which would loop.
    # Visitors get the public landing page here; signed-in staff get the dashboard.
    path('', website_views.root, name='dashboard'),
    path('privacy/', website_views.legal, {'page': 'privacy'}, name='privacy'),
    path('terms/', website_views.legal, {'page': 'terms'}, name='terms'),
    path('data-deletion/', website_views.legal, {'page': 'deletion'}, name='data_deletion'),
    path('portfolio/', pulse_views.GraphDashboardView.as_view(), name='portfolio'),
    path('dashboard/legacy/', views.dashboard, name='dashboard-legacy'),
    path('dashboard/world-clock/', views.world_clock, name='world_clock'),

    # Clients
    path('clients/', views.client_list, name='client_list'),
    path('clients/create/', views.client_create, name='client_create'),
    path('clients/import/', views.client_import, name='client_import'),
    path('clients/<uuid:pk>/', views.client_detail, name='client_detail'),
    path('clients/<uuid:pk>/summary-pdf/', views.client_relationship_summary_pdf, name='client_relationship_pdf'),
    path('clients/<uuid:pk>/edit/', views.client_update, name='client_update'),
    path('clients/<uuid:pk>/delete/', views.client_delete, name='client_delete'),
    path('clients/<uuid:pk>/retailease/', views.client_update_retailease, name='client_update_retailease'),
    path('clients/<uuid:pk>/portal/create/', views.client_portal_create_account, name='client_portal_create_account'),
    path('clients/<uuid:pk>/portal/reset-password/', views.client_portal_reset_password, name='client_portal_reset_password'),
    path('clients/<uuid:pk>/portal/toggle/', views.client_portal_toggle, name='client_portal_toggle'),

    # Projects
    path('projects/', views.project_list, name='project_list'),
    path('projects/create/', views.project_create, name='project_create'),
    path('projects/import/', views.project_import, name='project_import'),
    path('projects/<uuid:pk>/', views.project_detail, name='project_detail'),
    path('projects/<uuid:pk>/edit/', views.project_update, name='project_update'),
    path('projects/<uuid:pk>/logo/', views.project_logo_upload, name='project_logo_upload'),
    path('projects/<uuid:pk>/notes/save/', views.project_note_save, name='project_note_save'),
    path('projects/<uuid:pk>/ask-github/', views.project_ask_github, name='project_ask_github'),
    path('projects/<uuid:pk>/weeks/add/', views.project_sprint_create, name='project_sprint_create'),
    path('projects/<uuid:pk>/epics/add/', views.project_epic_create, name='project_epic_create'),
    path('projects/<uuid:pk>/epics/<uuid:epic_id>/toggle/', views.project_epic_toggle, name='project_epic_toggle'),
    path('tasks/<uuid:pk>/links/add/', views.task_link_add, name='task_link_add'),
    path('tasks/<uuid:pk>/links/<uuid:link_id>/remove/', views.task_link_remove, name='task_link_remove'),
    path('projects/<uuid:pk>/weeks/<uuid:sprint_id>/<str:action>/', views.project_sprint_action, name='project_sprint_action'),
    path('projects/<uuid:pk>/notes/<uuid:note_id>/delete/', views.project_note_delete, name='project_note_delete'),
    path('projects/<uuid:pk>/files/upload/', views.project_file_upload, name='project_file_upload'),
    path('projects/<uuid:pk>/files/<uuid:file_id>/download/', views.project_file_download, name='project_file_download'),
    path('projects/<uuid:pk>/files/<uuid:file_id>/delete/', views.project_file_delete, name='project_file_delete'),
    path('projects/<uuid:pk>/links/add/', views.project_link_add, name='project_link_add'),
    path('projects/<uuid:pk>/links/<uuid:link_id>/delete/', views.project_link_delete, name='project_link_delete'),
    path('projects/<uuid:pk>/links/<uuid:link_id>/toggle/', views.project_link_toggle, name='project_link_toggle'),
    path('projects/<uuid:pk>/delete/', views.project_delete, name='project_delete'),
    path('projects/<uuid:pk>/post-update/', views.project_post_update, name='project_post_update'),
    path('projects/<uuid:pk>/delete-update/<uuid:update_pk>/', views.project_delete_update, name='project_delete_update'),
    path('projects/<uuid:pk>/reply-comment/', views.project_reply_comment, name='project_reply_comment'),
    path('projects/<uuid:pk>/completion-certificate/', views.project_completion_certificate, name='project_completion_certificate'),
    path('projects/<uuid:pk>/agreement/new/', client_agreement_views.client_agreement_new, name='client_agreement_new'),
    path('projects/<uuid:pk>/agreement/from-proposal/', client_agreement_views.client_agreement_from_proposal, name='client_agreement_from_proposal'),
    path('client-agreements/<uuid:pk>/', client_agreement_views.client_agreement_detail, name='client_agreement_detail'),
    path('client-agreements/<uuid:pk>/cancel/', client_agreement_views.client_agreement_cancel, name='client_agreement_cancel'),
    path('client-agreements/<uuid:pk>/pdf/', client_agreement_views.client_agreement_staff_pdf, name='client_agreement_staff_pdf'),
    path('signoffs/<uuid:pk>/', signoff_views.signoff_detail, name='signoff_detail'),
    path('signoffs/<uuid:pk>/cancel/', signoff_views.signoff_cancel, name='signoff_cancel'),
    path('signoffs/<uuid:pk>/pdf/', signoff_views.signoff_staff_pdf, name='signoff_staff_pdf'),
    path('projects/<uuid:pk>/handover/new/', handover_views.handover_new, name='handover_new'),
    path('handover-links/<uuid:pk>/', handover_views.handover_detail, name='handover_detail'),
    path('handover-links/<uuid:pk>/edit/', handover_views.handover_edit, name='handover_edit'),
    path('handover-links/<uuid:pk>/passcode/', handover_views.handover_passcode, name='handover_passcode'),
    path('handover-links/<uuid:pk>/cancel/', handover_views.handover_cancel, name='handover_cancel'),

    # Credentials
    path('credentials/', views.credential_list, name='credential_list'),
    path('credentials/create/', views.credential_create, name='credential_create'),
    path('credentials/<uuid:pk>/', views.credential_detail, name='credential_detail'),
    path('credentials/<uuid:pk>/edit/', views.credential_update, name='credential_update'),
    path('credentials/<uuid:pk>/delete/', views.credential_delete, name='credential_delete'),
    path('credentials/<uuid:pk>/renew/', views.credential_renew, name='credential_renew'),
    path('credentials/<uuid:pk>/share-client/', views.credential_toggle_client, name='credential_toggle_client'),
    path('credentials/expiring/', views.credential_expiry, name='credential_expiry'),

    # AMC Contracts
    path('amc/', views.amc_list, name='amc_list'),
    path('amc/create/', views.amc_create, name='amc_create'),
    path('amc/<uuid:pk>/', views.amc_detail, name='amc_detail'),
    path('amc/<uuid:pk>/edit/', views.amc_update, name='amc_update'),
    path('amc/<uuid:pk>/agreement/', views.amc_agreement, name='amc_agreement'),
    path('amc/<uuid:pk>/delete/', views.amc_delete, name='amc_delete'),
    path('amc/<uuid:pk>/record-payment/', views.amc_record_payment, name='amc_record_payment'),

    # Quotes
    path('quotes/', views.quote_list, name='quote_list'),
    path('quotes/create/', views.quote_create, name='quote_create'),
    path('quotes/<uuid:pk>/', views.quote_detail, name='quote_detail'),
    path('quotes/<uuid:pk>/edit/', views.quote_update, name='quote_update'),
    path('quotes/<uuid:pk>/pdf/', views.quote_pdf, name='quote_pdf'),
    path('quotes/<uuid:pk>/delete/', views.quote_delete, name='quote_delete'),
    path('quotes/<uuid:pk>/clone/', views.quote_clone, name='quote_clone'),
    path('quotes/<uuid:pk>/convert/', views.quote_convert, name='quote_convert'),
    path('quotes/<uuid:pk>/send-link/', quote_link_views.quote_send_link, name='quote_send_link'),
    path('quote-links/<uuid:pk>/cancel/', quote_link_views.quote_link_cancel, name='quote_link_cancel'),
    path('quote-links/<uuid:pk>/signed.pdf', quote_link_views.quote_link_signed_pdf, name='quote_link_signed_pdf'),

    # Invoices
    path('invoices/', views.invoice_list, name='invoice_list'),
    path('invoices/create/', views.invoice_create, name='invoice_create'),
    path('invoices/no-gst-ledger/', views.non_gst_ledger, name='non_gst_ledger'),
    path('invoices/backup-pdf/', views.invoices_backup_pdf, name='invoices_backup_pdf'),
    path('expenses/backup-pdf/', views.expenses_backup_pdf, name='expenses_backup_pdf'),
    path('clients/backup-pdf/', views.clients_credentials_backup_pdf, name='clients_credentials_backup_pdf'),
    path('clients/backup-xlsx/', views.clients_credentials_backup_xlsx, name='clients_credentials_backup_xlsx'),
    path('invoices/<uuid:pk>/', views.invoice_detail, name='invoice_detail'),
    path('invoices/<uuid:pk>/edit/', views.invoice_update, name='invoice_update'),
    path('invoices/<uuid:pk>/pdf/', views.invoice_pdf, name='invoice_pdf'),
    path('invoices/<uuid:pk>/delete/', views.invoice_delete, name='invoice_delete'),
    path('invoices/<uuid:pk>/clone/', views.invoice_clone, name='invoice_clone'),
    path('invoices/<uuid:pk>/split-milestones/', views.invoice_split_to_milestones, name='invoice_split_to_milestones'),
    path('invoices/<uuid:pk>/update-number/', views.invoice_update_number, name='invoice_update_number'),

    # Payments
    path('payments/', views.payment_list, name='payment_list'),
    path('invoices/mark-gst-filed/', views.invoices_mark_gst_filed, name='invoices_mark_gst_filed'),
    path('invoices/mark-gst-pending/', views.invoices_mark_gst_pending, name='invoices_mark_gst_pending'),
    path('invoices/<uuid:pk>/set-gst-status/', views.invoice_set_gst_status, name='invoice_set_gst_status'),
    path('payments/create/', views.payment_create, name='payment_create'),
    path('payments/<uuid:pk>/edit/', views.payment_edit, name='payment_edit'),
    path('payments/<uuid:pk>/delete/', views.payment_delete, name='payment_delete'),
    path('payments/<uuid:pk>/receipt/', views.payment_receipt, name='payment_receipt'),

    # Settings & Reports
    path('settings/', views.settings_view, name='settings'),
    path('settings/ai-key/', views.settings_ai_key, name='settings_ai_key'),
    path('settings/start-new-fy/', views.start_new_fy, name='start_new_fy'),
    path('settings/start-new-fy-quotes/', views.start_new_fy_quotes, name='start_new_fy_quotes'),
    path('settings/fy-wizard/', views.fy_wizard, name='fy_wizard'),
    path('settings/opening-balance/save/', views.opening_balance_save, name='opening_balance_save'),
    path('settings/opening-balance/<uuid:pk>/edit/', views.opening_balance_edit, name='opening_balance_edit'),
    path('settings/opening-balance/<uuid:pk>/delete/', views.opening_balance_delete, name='opening_balance_delete'),
    path('settings/reset-financial-data/', views.fy_reset, name='fy_reset'),
    path('reports/', views.reports_view, name='reports'),
    path('reports/monthly/', views.monthly_report_view, name='monthly_report'),
    path('reports/gst-summary/', views.gst_summary_report, name='gst_summary_report'),
    path('reports/gst-summary/export/', views.export_gst_summary, name='export_gst_summary'),
    path('reports/gst-summary/pdf/', views.gst_summary_pdf, name='gst_summary_pdf'),

    # Global Search
    path('search/', views.global_search, name='global_search'),

    # User Profile
    path('profile/', views.profile_view, name='profile'),
    path('profile/change-password/', views.change_password, name='change_password'),

    # Export to Excel
    path('export/clients/', views.export_clients, name='export_clients'),
    path('export/projects/', views.export_projects, name='export_projects'),
    path('export/invoices/', views.export_invoices, name='export_invoices'),
    path('export/quotes/', views.export_quotes, name='export_quotes'),

    # Backup & Restore
    path('backup/', views.backup_view, name='backup'),
    path('backup/download/', views.backup_download, name='backup_download'),
    path('backup/restore/', views.backup_restore, name='backup_restore'),

    # Expenses
    path('expenses/', views.expense_list, name='expense_list'),
    path('expenses/create/', views.expense_create, name='expense_create'),
    path('expenses/<uuid:pk>/edit/', views.expense_update, name='expense_update'),
    path('expenses/<uuid:pk>/delete/', views.expense_delete, name='expense_delete'),

    # Bank Accounts & Internal Transfers
    path('accounts/', views.bank_account_list, name='bank_account_list'),
    path('accounts/new/', views.bank_account_create, name='bank_account_create'),
    path('accounts/<uuid:pk>/', views.bank_account_detail, name='bank_account_detail'),
    path('accounts/<uuid:pk>/edit/', views.bank_account_update, name='bank_account_update'),
    path('transfers/', views.transfer_list, name='transfer_list'),
    path('transfers/new/', views.transfer_create, name='transfer_create'),
    path('transfers/<uuid:pk>/edit/', views.transfer_update, name='transfer_update'),
    path('transfers/<uuid:pk>/delete/', views.transfer_delete, name='transfer_delete'),

    # Company Documents (statutory / business paperwork)
    path('documents/company/', views.company_document_list, name='company_document_list'),
    path('documents/company/new/', views.company_document_create, name='company_document_create'),
    path('documents/company/<uuid:pk>/edit/', views.company_document_update, name='company_document_update'),
    path('documents/company/<uuid:pk>/delete/', views.company_document_delete, name='company_document_delete'),
    path('documents/company/<uuid:pk>/download/', views.company_document_download, name='company_document_download'),

    # Partners & Capital Contributions
    path('partners/', views.partner_list, name='partner_list'),
    path('partners/new/', views.partner_create, name='partner_create'),
    path('partners/<uuid:pk>/', views.partner_detail, name='partner_detail'),
    path('partners/<uuid:pk>/edit/', views.partner_update, name='partner_update'),
    path('partners/<uuid:pk>/delete/', views.partner_delete, name='partner_delete'),
    path('partners/<uuid:partner_pk>/contributions/new/', views.contribution_create, name='contribution_create'),
    path('contributions/<uuid:pk>/edit/', views.contribution_update, name='contribution_update'),
    path('contributions/<uuid:pk>/delete/', views.contribution_delete, name='contribution_delete'),

    # Company Assets (deposits / advances / equipment)
    path('assets/', views.asset_list, name='asset_list'),
    path('assets/new/', views.asset_create, name='asset_create'),
    path('assets/<uuid:pk>/edit/', views.asset_update, name='asset_update'),
    path('assets/<uuid:pk>/delete/', views.asset_delete, name='asset_delete'),

    # Dashboards (sticky-note Projects board + Daily Tasks)
    path('dashboards/projects/', views.projects_dashboard, name='projects_dashboard'),
    path('dashboards/projects/<uuid:pk>/status/', views.project_status_update, name='project_status_update'),
    path('dashboards/daily-tasks/', views.daily_tasks_dashboard, name='daily_tasks_dashboard'),
    path('dashboards/daily-tasks/create/', views.daily_task_create, name='daily_task_create'),
    path('dashboards/daily-tasks/<uuid:pk>/edit/', views.daily_task_edit, name='daily_task_edit'),
    path('dashboards/daily-tasks/<uuid:pk>/status/', views.daily_task_status_update, name='daily_task_status_update'),
    path('dashboards/daily-tasks/<uuid:pk>/delete/', views.daily_task_delete, name='daily_task_delete'),

    # Tasks
    path('tasks/', views.task_list, name='task_list'),
    path('tasks/board/', views.task_board, name='task_board'),
    path('tasks/from-plan/', views.task_plan_import, name='task_plan_import'),
    path('tasks/from-plan/create/', views.task_plan_create, name='task_plan_create'),
    path('tasks/create/', views.task_create, name='task_create'),
    path('tasks/<uuid:pk>/', views.task_detail, name='task_detail'),
    path('tasks/<uuid:pk>/edit/', views.task_update, name='task_update'),
    path('tasks/<uuid:pk>/delete/', views.task_delete, name='task_delete'),
    path('tasks/<uuid:pk>/status/', views.task_status_update, name='task_status_update'),
    path('tasks/<uuid:pk>/comments/add/', views.task_comment_add, name='task_comment_add'),
    path('tasks/<uuid:pk>/comments/<uuid:comment_id>/delete/', views.task_comment_delete, name='task_comment_delete'),
    path('tasks/<uuid:pk>/issues/create/', views.task_issue_create, name='task_issue_create'),
    path('tasks/<uuid:pk>/issues/<uuid:issue_id>/update/', views.task_issue_update, name='task_issue_update'),

    # Time Tracking
    path('time/', views.timeentry_list, name='timeentry_list'),
    path('time/create/', views.timeentry_create, name='timeentry_create'),
    path('time/<uuid:pk>/edit/', views.timeentry_update, name='timeentry_update'),
    path('time/<uuid:pk>/delete/', views.timeentry_delete, name='timeentry_delete'),

    # Activity Log
    path('activity-log/', views.activity_log, name='activity_log'),

    # Documents
    path('documents/upload/', views.document_upload, name='document_upload'),
    path('documents/<uuid:pk>/download/', views.document_download, name='document_download'),
    path('documents/<uuid:pk>/delete/', views.document_delete, name='document_delete'),

    # Email
    path('invoices/<uuid:pk>/send-email/', views.send_invoice_email, name='send_invoice_email'),
    path('quotes/<uuid:pk>/send-email/', views.send_quote_email, name='send_quote_email'),

    # Team Members
    path('team/', views.team_list, name='team_list'),
    path('team/create/', views.team_create, name='team_create'),
    path('team/<uuid:pk>/', views.team_detail, name='team_detail'),
    path('team/<uuid:pk>/edit/', views.team_update, name='team_update'),
    path('team/<uuid:pk>/delete/', views.team_delete, name='team_delete'),

    # Login accounts, as distinct from the profiles hanging off them.
    # Not /accounts/ - that is the bank accounts ledger.
    path('user-accounts/', views.account_list, name='account_list'),
    path('user-accounts/<int:pk>/revoke/', views.account_revoke, name='account_revoke'),
    path('user-accounts/<int:pk>/restore/', views.account_restore, name='account_restore'),
    path('user-accounts/<int:pk>/delete/', views.account_delete, name='account_delete'),

    # Team Member Dashboard & Personal Views
    path('my-dashboard/', views.team_dashboard, name='team_dashboard'),
    path('my-tasks/', views.my_tasks, name='my_tasks'),
    path('my-time/', views.my_time, name='my_time'),

    # License Management
    path('licenses/', views.license_list, name='license_list'),
    path('licenses/create/', views.license_create, name='license_create'),
    path('licenses/<uuid:pk>/', views.license_detail, name='license_detail'),
    path('licenses/<uuid:pk>/update/', views.license_update, name='license_update'),
    path('licenses/<uuid:pk>/revoke/', views.license_revoke, name='license_revoke'),
    path('licenses/sync/', views.sync_licenses, name='sync_licenses'),
    path('licenses/<uuid:pk>/deactivate/<uuid:activation_id>/', views.license_deactivate_device, name='license_deactivate_device'),
    path('licenses/<uuid:pk>/delete-activation/<uuid:activation_id>/', views.license_delete_activation, name='license_delete_activation'),
    path('licenses/keys/', views.license_keys, name='license_keys'),
    path('licenses/keys/generate/', views.license_generate_keys, name='license_generate_keys'),

    # GymPro License Management (Web Views)
    path('gympro/licenses/', gympro_web_views.gym_license_list, name='gym_license_list'),
    path('gympro/licenses/create/', gympro_web_views.gym_license_create, name='gym_license_create'),
    path('gympro/licenses/<uuid:pk>/', gympro_web_views.gym_license_detail, name='gym_license_detail'),
    path('gympro/licenses/<uuid:pk>/update/', gympro_web_views.gym_license_update, name='gym_license_update'),

    # EduFlow License Management (Web Views)
    path('eduflow/licenses/', eduflow_web_views.eduflow_license_list, name='eduflow_license_list'),
    path('eduflow/licenses/create/', eduflow_web_views.eduflow_license_create, name='eduflow_license_create'),
    path('eduflow/licenses/<uuid:pk>/', eduflow_web_views.eduflow_license_detail, name='eduflow_license_detail'),
    path('eduflow/licenses/<uuid:pk>/update/', eduflow_web_views.eduflow_license_update, name='eduflow_license_update'),
    path('ralfpos/licenses/', ralfpos_web_views.ralfpos_license_list, name='ralfpos_license_list'),
    path('ralfpos/licenses/create/', ralfpos_web_views.ralfpos_license_create, name='ralfpos_license_create'),
    path('ralfpos/licenses/<uuid:pk>/', ralfpos_web_views.ralfpos_license_detail, name='ralfpos_license_detail'),
    path('ralfpos/licenses/<uuid:pk>/update/', ralfpos_web_views.ralfpos_license_update, name='ralfpos_license_update'),
    path('shopmanager/licenses/', shopmanager_web_views.shop_license_list, name='shop_license_list'),
    path('shopmanager/licenses/create/', shopmanager_web_views.shop_license_create, name='shop_license_create'),
    path('shopmanager/licenses/<uuid:pk>/', shopmanager_web_views.shop_license_detail, name='shop_license_detail'),
    path('shopmanager/licenses/<uuid:pk>/update/', shopmanager_web_views.shop_license_update, name='shop_license_update'),

    # UAT testing
    path('uat/', uat_web_views.uat_plan_list, name='uat_plan_list'),
    path('uat/new/', uat_web_views.uat_plan_create, name='uat_plan_create'),
    path('uat/<uuid:pk>/', uat_web_views.uat_plan_detail, name='uat_plan_detail'),
    path('uat/<uuid:pk>/results/', uat_web_views.uat_plan_cases, name='uat_plan_cases'),
    path('uat/<uuid:pk>/update/', uat_web_views.uat_plan_update, name='uat_plan_update'),
    path('uat/<uuid:pk>/files/upload/', uat_web_views.uat_file_upload, name='uat_file_upload'),
    path('uat/<uuid:pk>/files/<uuid:file_id>/download/', uat_web_views.uat_file_download, name='uat_file_download'),
    path('uat/<uuid:pk>/files/<uuid:file_id>/delete/', uat_web_views.uat_file_delete, name='uat_file_delete'),
    path('uat/problems/<uuid:pk>/', uat_web_views.uat_problem_update, name='uat_problem_update'),

    # HR & Admin
    path('hr/employees/', views.emp_employee_list, name='emp_employee_list'),
    path('hr/employees/create/', views.emp_employee_create, name='emp_employee_create'),
    path('hr/employees/import/', views.emp_employee_import, name='emp_employee_import'),
    path('hr/employees/<uuid:pk>/', views.emp_employee_detail, name='emp_employee_detail'),
    path('hr/employees/<uuid:pk>/delete/', views.emp_employee_delete, name='emp_employee_delete'),
    path('hr/employees/<uuid:pk>/message/', views.emp_employee_message, name='emp_employee_message'),
    path('hr/employees/<uuid:pk>/fees/record/', fee_views.fee_record, name='fee_record'),
    path('hr/intern-fees/', fee_views.fee_overview, name='fee_overview'),
    path('hr/intern-fees/<uuid:payment_id>/delete/', fee_views.fee_delete, name='fee_delete'),
    path('hr/intern-fees/proofs/<uuid:proof_id>/', fee_views.fee_proof_file, name='fee_proof_file'),
    path('hr/intern-fees/proofs/<uuid:proof_id>/read/', fee_views.fee_proof_read, name='fee_proof_read'),
    path('hr/intern-fees/proofs/<uuid:proof_id>/verify/', fee_views.fee_proof_verify, name='fee_proof_verify'),
    path('hr/intern-fees/proofs/<uuid:proof_id>/reject/', fee_views.fee_proof_reject, name='fee_proof_reject'),
    path('hr/attendance/', views.emp_attendance_list, name='emp_attendance_list'),
    path('hr/attendance/report/', views.emp_attendance_report, name='emp_attendance_report'),
    path('hr/attendance/late-grant/', views.emp_late_checkin_grant, name='emp_late_checkin_grant'),
    path('hr/attendance/late-grant/<uuid:pk>/revoke/', views.emp_late_checkin_revoke, name='emp_late_checkin_revoke'),
    path('hr/leave/', views.emp_leave_list, name='emp_leave_list'),
    path('hr/leave/summary/', views.emp_leave_summary, name='emp_leave_summary'),
    path('hr/calendar/', views.emp_calendar, name='emp_calendar'),
    path('hr/leave/<uuid:pk>/action/', views.emp_leave_action, name='emp_leave_action'),
    path('hr/leave/<uuid:pk>/insight/', views.emp_leave_insight, name='emp_leave_insight'),
    path('hr/leave/<uuid:pk>/document/', views.emp_leave_document, name='emp_leave_document'),
    path('hr/leave/<uuid:pk>/ai-reply/', views.emp_leave_ai_reply, name='emp_leave_ai_reply'),
    path('hr/leave/types/', views.emp_leave_types, name='emp_leave_types'),
    path('hr/daily-reports/', views.emp_daily_report_list, name='emp_daily_report_list'),
    path('hr/daily-reports/<uuid:pk>/comment/', views.emp_daily_report_comment, name='emp_daily_report_comment'),
    path('hr/office-qr/', views.emp_office_qr, name='emp_office_qr'),
    path('hr/work/', views.emp_work_list, name='emp_work_list'),
    path('hr/work/create/', views.emp_work_create, name='emp_work_create'),
    path('hr/work/<uuid:pk>/', views.emp_work_detail, name='emp_work_detail'),
    path('hr/work/<uuid:pk>/delete/', views.emp_work_delete, name='emp_work_delete'),

    # Scheduled Classes
    path('hr/classes/', views.emp_class_list, name='emp_class_list'),
    path('hr/classes/create/', views.emp_class_create, name='emp_class_create'),
    path('hr/classes/<uuid:pk>/', views.emp_class_detail, name='emp_class_detail'),
    path('hr/classes/<uuid:pk>/delete/', views.emp_class_delete, name='emp_class_delete'),

    # Payroll
    path('hr/payroll/', views.emp_payroll_list, name='emp_payroll_list'),

    # Certificate Templates
    path('hr/certificate-templates/', views.certificate_template_list, name='certificate_template_list'),
    path('hr/certificate-templates/create/', views.certificate_template_create, name='certificate_template_create'),
    path('hr/certificate-templates/<uuid:pk>/', views.certificate_template_detail, name='certificate_template_detail'),
    path('hr/certificate-templates/<uuid:pk>/delete/', views.certificate_template_delete, name='certificate_template_delete'),

    # Agreements (e-signing)
    path('hr/enrolments/', enrolment_web_views.enrolment_list, name='enrolment_list'),
    path('hr/enrolments/send/', enrolment_web_views.enrolment_send, name='enrolment_send'),
    path('hr/enrolments/settings/', enrolment_web_views.enrolment_settings, name='enrolment_settings'),
    path('hr/enrolments/<uuid:pk>/', enrolment_web_views.enrolment_detail, name='enrolment_detail'),
    path('hr/enrolments/<uuid:pk>/approve/', enrolment_web_views.enrolment_approve, name='enrolment_approve'),
    path('hr/enrolments/<uuid:pk>/reject/', enrolment_web_views.enrolment_reject, name='enrolment_reject'),
    path('hr/enrolments/<uuid:pk>/cancel/', enrolment_web_views.enrolment_cancel, name='enrolment_cancel'),
    path('hr/enrolments/<uuid:pk>/extend/', enrolment_web_views.enrolment_extend, name='enrolment_extend'),
    path('hr/enrolments/<uuid:pk>/file/<str:field>/', enrolment_web_views.enrolment_file, name='enrolment_file'),
    path('hr/project-students/', project_student_web_views.project_student_list, name='project_student_list'),
    path('hr/project-students/<uuid:pk>/', project_student_web_views.project_student_detail, name='project_student_detail'),
    path('hr/project-students/<uuid:pk>/certificate/', project_student_web_views.project_student_certificate,
         name='project_student_certificate'),
    path('hr/project-students/<uuid:pk>/abstract/', project_student_web_views.project_student_abstract,
         name='project_student_abstract'),
    path('hr/project-students/<uuid:pk>/plan/draft/', project_student_web_views.project_student_plan_draft,
         name='project_student_plan_draft'),
    path('hr/project-students/<uuid:pk>/plan/', project_student_web_views.project_student_plan,
         name='project_student_plan'),
    path('hr/project-students/<uuid:pk>/board/', project_student_web_views.project_student_board,
         name='project_student_board'),
    path('hr/project-students/<uuid:pk>/github/', project_student_web_views.project_student_github,
         name='project_student_github'),
    path('hr/project-students/<uuid:pk>/chat/', project_student_web_views.project_student_chat,
         name='project_student_chat'),
    path('hr/offers/', offer_web_views.offer_list, name='offer_list'),
    path('hr/offers/terms/', offer_web_views.offer_terms, name='offer_terms'),
    path('hr/offers/<uuid:pk>/email/', offer_web_views.offer_email, name='offer_email'),
    path('hr/offers/<uuid:pk>/accepted/', offer_web_views.offer_accept_offline, name='offer_accept_offline'),
    path('hr/offers/<uuid:pk>/link/', offer_web_views.offer_link_profile, name='offer_link_profile'),
    path('hr/offers/<uuid:pk>/rejoin/', offer_web_views.offer_rejoin, name='offer_rejoin'),
    path('hr/offers/new/', offer_web_views.offer_form, name='offer_new'),
    path('hr/offers/<uuid:pk>/', offer_web_views.offer_detail, name='offer_detail'),
    path('hr/offers/<uuid:pk>/edit/', offer_web_views.offer_form, name='offer_edit'),
    path('hr/offers/<uuid:pk>/preview/', offer_web_views.offer_preview, name='offer_preview'),
    path('hr/offers/<uuid:pk>/pdf/', offer_web_views.offer_pdf, name='offer_pdf'),
    path('hr/offers/<uuid:pk>/approve/', offer_web_views.offer_approve, name='offer_approve'),
    path('hr/offers/<uuid:pk>/enrolment/', offer_web_views.offer_create_enrolment, name='offer_create_enrolment'),
    path('hr/offers/<uuid:pk>/cancel/', offer_web_views.offer_cancel, name='offer_cancel'),
    path('hr/offers/<uuid:pk>/extend/', offer_web_views.offer_extend, name='offer_extend'),
    path('hr/mcq-tests/', mcq_test_views.mcq_test_list, name='mcq_test_list'),
    path('hr/mcq-tests/sample.json', mcq_test_views.mcq_test_sample, name='mcq_test_sample'),
    path('hr/mcq-tests/<uuid:pk>/', mcq_test_views.mcq_test_detail, name='mcq_test_detail'),
    path('hr/mcq-tests/<uuid:pk>/assign/', mcq_test_views.mcq_test_assign, name='mcq_test_assign'),
    path('hr/mcq-tests/<uuid:pk>/update/', mcq_test_views.mcq_test_update, name='mcq_test_update'),
    path('hr/mcq-tests/<uuid:pk>/delete/', mcq_test_views.mcq_test_delete, name='mcq_test_delete'),
    path('hr/mcq-tests/<uuid:pk>/attempt/<uuid:aid>/', mcq_test_views.mcq_attempt, name='mcq_attempt'),
    path('hr/mcq-tests/snapshot/<uuid:sid>.jpg', mcq_test_views.mcq_snapshot, name='mcq_snapshot'),
    path('hr/resignations/', resignation_web_views.resignation_list, name='resignation_list'),
    path('hr/resignations/send/', resignation_web_views.resignation_send, name='resignation_send'),
    path('hr/resignations/<uuid:pk>/', resignation_web_views.resignation_detail, name='resignation_detail'),
    path('hr/resignations/<uuid:pk>/approve/', resignation_web_views.resignation_approve, name='resignation_approve'),
    path('hr/resignations/<uuid:pk>/reject/', resignation_web_views.resignation_reject, name='resignation_reject'),
    path('hr/resignations/<uuid:pk>/cancel/', resignation_web_views.resignation_cancel, name='resignation_cancel'),
    path('hr/resignations/<uuid:pk>/certificate/', resignation_web_views.resignation_issue_certificate, name='resignation_issue_certificate'),
    path('hr/resignations/<uuid:pk>/thanks/', resignation_web_views.resignation_send_thanks, name='resignation_send_thanks'),
    path('hr/resignations/<uuid:pk>/no-dues/save/', resignation_web_views.resignation_no_dues, name='resignation_no_dues'),
    path('hr/resignations/<uuid:pk>/extend/', resignation_web_views.resignation_extend, name='resignation_extend'),
    path('hr/resignations/<uuid:pk>/<str:kind>.pdf', resignation_web_views.resignation_pdf, name='resignation_pdf'),
    path('hr/resignations/<uuid:pk>/<str:kind>/', resignation_web_views.resignation_preview, name='resignation_preview'),
    path('hr/agreements/', agreement_web_views.agreement_list, name='agreement_list'),
    path('hr/agreements/send/', agreement_web_views.agreement_send, name='agreement_send'),
    path('hr/agreements/wording/', agreement_wording_views.wording_list, name='agreement_wording_list'),
    path('hr/agreements/wording/<uuid:pk>/', agreement_wording_views.wording_edit, name='agreement_wording_edit'),
    path('hr/agreements/batch/<uuid:batch>/', agreement_web_views.agreement_batch, name='agreement_batch'),
    path('hr/agreements/<uuid:pk>/', agreement_web_views.agreement_detail, name='agreement_detail'),
    path('hr/agreements/<uuid:pk>/pdf/', agreement_web_views.agreement_pdf, name='agreement_pdf'),
    path('hr/agreements/<uuid:pk>/due-day/', agreement_web_views.agreement_due_day, name='agreement_due_day'),
    path('hr/agreements/<uuid:pk>/new-password/', agreement_web_views.agreement_new_password, name='agreement_new_password'),
    path('hr/agreements/<uuid:pk>/cancel/', agreement_web_views.agreement_cancel, name='agreement_cancel'),
    path('hr/agreements/<uuid:pk>/resend/', agreement_web_views.agreement_resend, name='agreement_resend'),

    # Certificates
    path('hr/certificates/', views.certificate_list, name='certificate_list'),
    path('hr/certificates/create/', views.certificate_create, name='certificate_create'),
    path('hr/certificates/<uuid:pk>/', views.certificate_detail, name='certificate_detail'),
    path('hr/certificates/<uuid:pk>/delete/', views.certificate_delete, name='certificate_delete'),
    path('hr/certificates/<uuid:pk>/pdf/', views.certificate_pdf, name='certificate_pdf'),
]
