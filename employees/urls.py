from django.urls import path
from rest_framework_simplejwt.views import TokenRefreshView

from . import views
from . import task_api
from . import daily_report_api
from bizpartners import app_api as joint_api
from .auth_views import EmployeeTokenObtainView

app_name = 'employees'

urlpatterns = [
    # ---- Auth ----
    path('auth/login/', EmployeeTokenObtainView.as_view(), name='login'),
    path('auth/token/refresh/', TokenRefreshView.as_view(), name='token_refresh'),
    path('auth/change-password/', views.ChangePasswordView.as_view(), name='change_password'),
    path('auth/delete-account/', views.DeleteAccountView.as_view(), name='delete_account'),

    # ---- Public Pages ----
    path('privacy-policy/', views.privacy_policy, name='privacy_policy'),
    path('data-retention-policy/', views.data_retention_policy, name='data_retention_policy'),

    # ---- Employee App APIs ----
    path('dashboard/', views.DashboardView.as_view(), name='dashboard'),
    path('profile/', views.ProfileView.as_view(), name='profile'),
    path('profile/face/', views.FacePhotoUploadView.as_view(), name='face_photo'),
    path('device-token/', views.RegisterDeviceTokenView.as_view(), name='register_device'),

    # Attendance
    path('attendance/check-in/', views.CheckInView.as_view(), name='check_in'),
    path('attendance/check-out/', views.CheckOutView.as_view(), name='check_out'),
    path('attendance/today/', views.TodayAttendanceView.as_view(), name='today_attendance'),
    path('attendance/history/', views.AttendanceHistoryView.as_view(), name='attendance_history'),

    # Leave
    path('leave/types/', views.LeaveTypeListView.as_view(), name='leave_types'),
    path('leave/requests/', views.LeaveRequestListCreateView.as_view(), name='leave_requests'),
    path('leave/requests/<uuid:pk>/cancel/', views.LeaveRequestCancelView.as_view(), name='leave_cancel'),
    path('leave/balance/', views.LeaveBalanceView.as_view(), name='leave_balance'),
    path('leave/rules/', views.LeaveRulesView.as_view(), name='leave_rules'),

    # Work Assignments
    path('work/', views.WorkAssignmentListView.as_view(), name='work_list'),
    path('work/<uuid:pk>/', views.WorkAssignmentDetailView.as_view(), name='work_detail'),
    path('work/<uuid:pk>/status/', views.WorkStatusUpdateView.as_view(), name='work_status'),
    path('work/<uuid:pk>/update/', views.WorkUpdateCreateView.as_view(), name='work_update'),

    # Project Tasks (Jira-style board)
    path('tasks/', task_api.MyTasksView.as_view(), name='tasks_list'),
    path('tasks/<uuid:pk>/', task_api.TaskDetailView.as_view(), name='task_detail'),
    path('tasks/<uuid:pk>/status/', task_api.TaskStatusUpdateView.as_view(), name='task_status'),
    path('tasks/<uuid:pk>/comments/', task_api.TaskCommentListCreateView.as_view(), name='task_comments'),
    path('tasks/<uuid:pk>/comments/<uuid:comment_id>/', task_api.TaskCommentDeleteView.as_view(), name='task_comment_delete'),
    path('tasks/<uuid:pk>/issues/', task_api.TaskIssueListCreateView.as_view(), name='task_issues'),
    path('tasks/<uuid:pk>/issues/<uuid:issue_id>/', task_api.TaskIssueUpdateView.as_view(), name='task_issue_update'),
    path('tasks/<uuid:pk>/activity/', task_api.TaskActivityListView.as_view(), name='task_activity'),

    # Daily Reports (what I did / learned / blockers)
    path('daily-reports/', daily_report_api.MyDailyReportListCreateView.as_view(), name='daily_reports'),
    path('daily-reports/<uuid:pk>/', daily_report_api.MyDailyReportDetailView.as_view(), name='daily_report_detail'),
    path('daily-reports/<uuid:pk>/comments/', daily_report_api.DailyReportCommentCreateView.as_view(), name='daily_report_comments'),

    # Scheduled Classes (for interns)
    path('assessments/', views.MyAssessmentListView.as_view(), name='my_assessments'),
    path('classes/', views.ScheduledClassListView.as_view(), name='class_list'),
    path('classes/<uuid:pk>/', views.ScheduledClassDetailView.as_view(), name='class_detail'),

    # Payslips (employee view)
    path('payslips/', views.PayslipListView.as_view(), name='payslip_list'),
    path('payslips/<uuid:pk>/', views.PayslipDetailView.as_view(), name='payslip_detail'),

    # Notifications
    path('notifications/', views.NotificationListView.as_view(), name='notifications'),
    path('notifications/read/', views.NotificationMarkReadView.as_view(), name='notifications_read_all'),
    path('notifications/<uuid:pk>/read/', views.NotificationMarkReadView.as_view(), name='notification_read'),

    # ---- Owner/Partner APIs ----
    path('owner/dashboard/', views.OwnerDashboardView.as_view(), name='owner_dashboard'),
    path('owner/clients/', views.OwnerClientListView.as_view(), name='owner_clients'),
    path('owner/clients/<uuid:pk>/', views.OwnerClientDetailView.as_view(), name='owner_client_detail'),
    path('owner/projects/', views.OwnerProjectListView.as_view(), name='owner_projects'),
    path('owner/projects/<uuid:pk>/', views.OwnerProjectDetailView.as_view(), name='owner_project_detail'),
    path('owner/invoices/', views.OwnerInvoiceListView.as_view(), name='owner_invoices'),
    path('owner/invoices/<uuid:pk>/', views.OwnerInvoiceDetailView.as_view(), name='owner_invoice_detail'),
    path('owner/quotes/', views.OwnerQuoteListView.as_view(), name='owner_quotes'),
    path('owner/expenses/', views.OwnerExpenseListView.as_view(), name='owner_expenses'),
    path('owner/financial-report/', views.OwnerFinancialReportView.as_view(), name='owner_financial_report'),
    path('owner/attendance/', views.OwnerAttendanceView.as_view(), name='owner_attendance'),
    path('owner/attendance/force-checkout/', views.OwnerForceCheckoutView.as_view(), name='owner_force_checkout'),
    path('owner/attendance/manual-checkin/', views.OwnerManualCheckInView.as_view(), name='owner_manual_checkin'),
    path('owner/employees/', views.OwnerEmployeeListView.as_view(), name='owner_employees'),
    path('owner/employees/<uuid:pk>/', views.OwnerEmployeeDetailView.as_view(), name='owner_employee_detail'),
    path('owner/partners/', views.OwnerPartnerListView.as_view(), name='owner_partners'),
    # Business partners: joint projects and their issue lists (bizpartners/app_api.py)
    path('owner/joint-projects/', joint_api.JointProjectListView.as_view(), name='owner_joint_projects'),
    path('owner/joint-projects/alerts/', joint_api.JointIssueAlertsView.as_view(), name='owner_joint_alerts'),
    path('owner/joint-projects/<uuid:pk>/issues/', joint_api.JointProjectIssuesView.as_view(), name='owner_joint_issues'),
    path('owner/joint-projects/<uuid:pk>/issues/<uuid:issue_id>/', joint_api.JointIssueDetailView.as_view(),
         name='owner_joint_issue_detail'),
    path('owner/joint-issues/pictures/<uuid:image_id>/', joint_api.JointIssuePictureView.as_view(),
         name='owner_joint_issue_picture'),
    path('owner/company-assets/', views.OwnerCompanyAssetListView.as_view(), name='owner_company_assets'),
    path('owner/company-documents/', views.OwnerCompanyDocumentListView.as_view(), name='owner_company_documents'),

    # Owner/Partner CRUD
    path('owner/clients/create/', views.OwnerClientCreateView.as_view(), name='owner_client_create'),
    path('owner/clients/<uuid:pk>/edit/', views.OwnerClientUpdateDeleteView.as_view(), name='owner_client_edit'),
    path('owner/projects/create/', views.OwnerProjectCreateView.as_view(), name='owner_project_create'),
    path('owner/projects/<uuid:pk>/edit/', views.OwnerProjectUpdateDeleteView.as_view(), name='owner_project_edit'),

    # Owner: Projects Board & Daily Tasks (dashboards)
    path('owner/project-board/', views.OwnerProjectBoardView.as_view(), name='owner_project_board'),
    path('owner/projects/<uuid:pk>/status/', views.OwnerProjectStatusUpdateView.as_view(), name='owner_project_status'),
    path('owner/team-members/', views.OwnerTeamMemberListView.as_view(), name='owner_team_members'),
    path('owner/daily-tasks/', views.OwnerDailyTaskListCreateView.as_view(), name='owner_daily_tasks'),
    path('owner/daily-tasks/<uuid:pk>/', views.OwnerDailyTaskDetailView.as_view(), name='owner_daily_task_detail'),
    path('owner/credentials/create/', views.OwnerCredentialCreateView.as_view(), name='owner_credential_create'),
    path('owner/credentials/<uuid:pk>/edit/', views.OwnerCredentialUpdateDeleteView.as_view(), name='owner_credential_edit'),
    path('owner/invoices/create/', views.OwnerInvoiceCreateView.as_view(), name='owner_invoice_create'),
    path('owner/invoices/<uuid:pk>/edit/', views.OwnerInvoiceUpdateDeleteView.as_view(), name='owner_invoice_edit'),
    path('owner/invoices/<uuid:pk>/gst-status/', views.OwnerInvoiceGSTStatusView.as_view(), name='owner_invoice_gst_status'),
    path('owner/invoices/<uuid:pk>/pdf/', views.OwnerInvoicePDFView.as_view(), name='owner_invoice_pdf'),
    path('owner/invoices/<uuid:pk>/payments/', views.OwnerPaymentCreateView.as_view(), name='owner_payment_create'),
    path('owner/invoices/<uuid:pk>/payments/<uuid:payment_id>/', views.OwnerPaymentDeleteView.as_view(), name='owner_payment_delete'),
    path('owner/quotes/create/', views.OwnerQuoteCreateView.as_view(), name='owner_quote_create'),
    path('owner/quotes/<uuid:pk>/', views.OwnerQuoteDetailView.as_view(), name='owner_quote_detail'),
    path('owner/quotes/<uuid:pk>/edit/', views.OwnerQuoteUpdateDeleteView.as_view(), name='owner_quote_edit'),
    path('owner/quotes/<uuid:pk>/pdf/', views.OwnerQuotePDFView.as_view(), name='owner_quote_pdf'),
    path('owner/expenses/create/', views.OwnerExpenseCreateView.as_view(), name='owner_expense_create'),
    path('owner/expenses/<uuid:pk>/edit/', views.OwnerExpenseUpdateDeleteView.as_view(), name='owner_expense_edit'),

    # ---- Owner: Bank Accounts & Internal Transfers ----
    path('owner/accounts/', views.OwnerBankAccountListView.as_view(), name='owner_accounts'),
    path('owner/accounts/<uuid:pk>/', views.OwnerBankAccountDetailView.as_view(), name='owner_account_detail'),
    path('owner/transfers/', views.OwnerTransferListView.as_view(), name='owner_transfers'),
    path('owner/transfers/<uuid:pk>/', views.OwnerTransferDetailView.as_view(), name='owner_transfer_detail'),

    # ---- Owner: Dues, Credentials, AMC, Completion Certificate ----
    path('owner/dues/', views.OwnerDuesDashboardView.as_view(), name='owner_dues'),
    path('owner/credentials/', views.OwnerCredentialListView.as_view(), name='owner_credentials'),
    path('owner/credentials/expiring/', views.OwnerCredentialExpiringView.as_view(), name='owner_credentials_expiring'),
    path('owner/credentials/<uuid:pk>/renew/', views.OwnerCredentialRenewView.as_view(), name='owner_credential_renew'),
    path('owner/credentials/<uuid:pk>/history/', views.OwnerCredentialRenewalHistoryView.as_view(), name='owner_credential_history'),
    path('owner/amc/', views.OwnerAMCListView.as_view(), name='owner_amc_list'),
    path('owner/amc/create/', views.OwnerAMCCreateView.as_view(), name='owner_amc_create'),
    path('owner/amc/<uuid:pk>/', views.OwnerAMCDetailView.as_view(), name='owner_amc_detail'),
    path('owner/amc/<uuid:pk>/record-payment/', views.OwnerAMCRecordPaymentView.as_view(), name='owner_amc_record_payment'),
    path('owner/projects/<uuid:pk>/completion-certificate/', views.OwnerProjectCompletionCertificateView.as_view(), name='owner_project_completion_certificate'),

    # ---- Admin APIs ----
    path('admin/employees/', views.AdminEmployeeListView.as_view(), name='admin_employees'),
    path('admin/employees/<uuid:pk>/', views.AdminEmployeeDetailView.as_view(), name='admin_employee_detail'),
    path('admin/leaves/', views.AdminLeaveReviewView.as_view(), name='admin_leaves'),
    path('admin/leaves/<uuid:pk>/review/', views.AdminLeaveReviewView.as_view(), name='admin_leave_review'),
    path('admin/work/assign/', views.AdminWorkAssignView.as_view(), name='admin_work_assign'),
    path('admin/work/<uuid:pk>/', views.AdminWorkAssignDetailView.as_view(), name='admin_work_detail'),
    path('admin/attendance/report/', views.AdminAttendanceReportView.as_view(), name='admin_attendance_report'),
    path('admin/attendance/qr/', views.AdminGenerateQRView.as_view(), name='admin_generate_qr'),
    path('admin/notifications/send/', views.AdminSendNotificationView.as_view(), name='admin_send_notification'),

    # Admin: Daily Reports
    path('admin/daily-reports/', daily_report_api.AdminDailyReportListView.as_view(), name='admin_daily_reports'),
    path('admin/daily-reports/missing/', daily_report_api.AdminDailyReportMissingView.as_view(), name='admin_daily_reports_missing'),

    # Admin: Scheduled Classes
    path('admin/classes/', views.AdminScheduledClassListCreateView.as_view(), name='admin_class_list'),
    path('admin/classes/<uuid:pk>/', views.AdminScheduledClassDetailView.as_view(), name='admin_class_detail'),

    # Admin: Payroll
    path('admin/payroll/generate/', views.AdminPayrollGenerateView.as_view(), name='admin_payroll_generate'),
    path('admin/payroll/', views.AdminPayrollListView.as_view(), name='admin_payroll_list'),
    path('admin/payroll/<uuid:pk>/', views.AdminPayrollDetailView.as_view(), name='admin_payroll_detail'),

    # ---- Certificates ----
    path('certificates/', views.CertificateListCreateView.as_view(), name='certificate_list_create'),
    path('certificates/templates/', views.CertificateTemplateListView.as_view(), name='certificate_templates'),
    path('certificates/<uuid:pk>/', views.CertificateDetailView.as_view(), name='certificate_detail'),
    path('certificates/<uuid:pk>/pdf/', views.CertificatePDFView.as_view(), name='certificate_pdf'),
    path('certificates/verify/<uuid:verification_id>/', views.CertificateVerifyView.as_view(), name='certificate_verify'),

    # ---- CRM APIs (Leads, Activities, Demos) ----
    path('crm/dashboard/', views.CRMDashboardView.as_view(), name='crm_dashboard'),

    # Leads
    path('crm/leads/', views.CRMLeadListCreateView.as_view(), name='crm_leads'),
    path('crm/leads/check-duplicate/', views.CRMLeadCheckDuplicateView.as_view(), name='crm_lead_check_duplicate'),
    path('crm/leads/<int:pk>/', views.CRMLeadDetailView.as_view(), name='crm_lead_detail'),
    path('crm/leads/<int:pk>/status/', views.CRMLeadStatusUpdateView.as_view(), name='crm_lead_status'),
    path('crm/leads/<int:pk>/notes/', views.CRMLeadNoteCreateView.as_view(), name='crm_lead_notes'),
    path('crm/leads/<int:pk>/reference-links/', views.CRMLeadReferenceLinkListCreateView.as_view(), name='crm_lead_reference_links'),
    path('crm/leads/<int:pk>/reference-links/<int:link_id>/', views.CRMLeadReferenceLinkDeleteView.as_view(), name='crm_lead_reference_link_delete'),
    path('crm/leads/<int:pk>/quote-attachments/', views.CRMLeadQuoteAttachmentListCreateView.as_view(), name='crm_lead_quote_attachments'),
    path('crm/leads/<int:pk>/quote-attachments/<int:attachment_id>/', views.CRMLeadQuoteAttachmentDeleteView.as_view(), name='crm_lead_quote_attachment_delete'),

    # Daily Activities
    path('crm/activities/', views.CRMActivityListCreateView.as_view(), name='crm_activities'),
    path('crm/activities/weekly-summary/', views.CRMActivityWeeklySummaryView.as_view(), name='crm_activity_weekly'),
    path('crm/activities/<int:pk>/', views.CRMActivityDetailView.as_view(), name='crm_activity_detail'),
    path('crm/activities/<int:pk>/approve/', views.CRMActivityApproveView.as_view(), name='crm_activity_approve'),

    # Demos
    path('crm/demos/', views.CRMDemoListCreateView.as_view(), name='crm_demos'),
    path('crm/demos/<int:pk>/', views.CRMDemoDetailView.as_view(), name='crm_demo_detail'),
    path('crm/demos/<int:pk>/status/', views.CRMDemoStatusUpdateView.as_view(), name='crm_demo_status'),

    # CRM Follow-ups & Timeline
    path('crm/leads/<int:lead_id>/follow-ups/', views.CRMLeadFollowUpListCreateView.as_view(), name='crm_lead_follow_ups'),
    path('crm/leads/<int:lead_id>/timeline/', views.CRMLeadTimelineView.as_view(), name='crm_lead_timeline'),
    path('crm/follow-ups/<int:follow_up_id>/', views.CRMFollowUpDetailView.as_view(), name='crm_follow_up_detail'),
    path('crm/follow-ups/upcoming/', views.CRMUpcomingFollowUpsView.as_view(), name='crm_upcoming_follow_ups'),
    path('crm/leads/<int:lead_id>/create-project/', views.CRMLeadCreateProjectView.as_view(), name='crm_lead_create_project'),
    path('crm/leads/<int:lead_id>/quotes/', views.CRMLeadQuoteListCreateView.as_view(), name='crm_lead_quotes'),

    # CRM Reports
    path('crm/reports/intern-leads/', views.CRMInternLeadReportView.as_view(), name='crm_intern_lead_report'),

    # CRM Admin
    path('crm/admin/reassign-leads/', views.CRMAdminReassignLeadsView.as_view(), name='crm_admin_reassign'),
    path('crm/admin/intern-stats/', views.CRMAdminInternStatsView.as_view(), name='crm_admin_intern_stats'),
]
