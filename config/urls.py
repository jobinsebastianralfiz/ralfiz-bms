import posixpath

from django.contrib import admin
from django.http import Http404
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static
from django.views.static import serve
from django.urls import re_path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView, SpectacularRedocView

from academy.public_views import robots as academy_robots
from core import handover_views, quote_link_views
from connector.files import pdf_download as connector_pdf_download
from connector.mcp import MCPView
from employees.views import CertificateVerifyView, certificate_public_pdf
from social.mcp_tools import report_download as social_report_download
from social.views import go_link as social_go_link
from website.views import book_demo as website_book_demo, video as website_video
from employees import holiday_messages
from employees.holiday_page import holiday_page, old_year_page

urlpatterns = [
    path('robots.txt', academy_robots),
    *([path(f'{settings.ADMIN_PATH}/', admin.site.urls)] if settings.ADMIN_PATH else []),
    path('api/license/', include('licensing.urls')),
    path('api/gympro/', include('gympro_licensing.urls')),
    path('api/eduflow/', include('eduflow_licensing.urls')),
    path('api/ralfpos/', include('ralfpos_licensing.urls')),
    path('api/shopmanager/', include('shopmanager_licensing.urls')),
    path('api/retailease/', include('retailease.urls')),
    path('api/interiodesk/', include('interiodesk.urls')),
    path('crm/', include('crm.urls')),
    path('api/employees/', include('employees.urls')),
    path('api/client/', include('client_portal.api_urls')),
    path('api/pulse/', include('pulse.urls')),
    path('portal/', include('client_portal.urls')),
    path('support-chat/', include('client_portal.chat_urls')),
    path('partner/', include('bizpartners.portal_urls')),
    path('business-partners/', include('bizpartners.urls')),
    path('staff/', include('employees.portal_urls')),
    path('agreement/', include('employees.agreement_urls')),
    path('client-agreement/', include('core.client_agreement_urls')),
    path('quote/<str:token>/pdf/', quote_link_views.quote_public_pdf, name='quote_public_pdf'),
    path('quote/<str:token>/', quote_link_views.quote_public, name='quote_public'),
    path('signoff/', include('core.signoff_urls')),
    path('handover/<str:token>/env/', handover_views.handover_env, name='handover_env'),
    path('handover/<str:token>/confirm/', handover_views.handover_confirm, name='handover_confirm'),
    path('handover/<str:token>/', handover_views.handover_public, name='handover_public'),
    path('enrol/', include('employees.enrolment_urls')),
    path('offer/', include('employees.offer_urls')),
    path('resign/', include('employees.resignation_urls')),
    path('hr/xp/', include('wallet.urls')),
    path('hr/practice-projects/', include('practice_projects.urls')),
    path('hr/academy-courses/', include('academy.staff_urls')),
    path('academy/', include('academy.urls')),
    path('notes/', include('notes.site_urls')),
    path('book-demo/', website_book_demo, name='book_demo'),
    path('v/site/<str:name>', website_video, name='site_video'),
    path('social/report-link/<str:token>/', social_report_download, name='social_report_link'),
    path('social/', include('social.urls')),
    path('go/<slug:slug>/', social_go_link, name='social_go_link'),

    # Short verification link. It is what the certificate QR encodes: the API
    # path is 96 characters, which pushes the code to 49 modules and leaves
    # each one under half a millimetre on the printed page. The long path
    # stays so codes already in the wild keep working.
    path('v/<uuid:verification_id>/', CertificateVerifyView.as_view(), name='certificate_verify_short'),
    path('v/<uuid:verification_id>/certificate.pdf', certificate_public_pdf, name='certificate_public_pdf'),

    # Claude connector: the MCP endpoint, plus OAuth discovery/login under
    # /.well-known/ and /oauth/. Both /mcp and /mcp/ answer so a pasted URL
    # works either way (APPEND_SLASH can't redirect a POST).
    path('mcp', MCPView.as_view(), name='mcp'),
    path('mcp/', MCPView.as_view()),
    path('mcp/pdf/<str:token>/', connector_pdf_download, name='connector_pdf'),
    path('', include('connector.oauth_urls')),

    # API Documentation
    path('api/schema/', SpectacularAPIView.as_view(), name='schema'),
    path('api/docs/', SpectacularSwaggerView.as_view(url_name='schema'), name='swagger-ui'),
    path('api/redoc/', SpectacularRedocView.as_view(url_name='schema'), name='redoc'),

    # Office holidays, open to anyone with the link (dates and names only)
    path('holidays/', holiday_page, name='holiday_page'),
    path('holidays/<int:year>/', old_year_page),

    path('holidays/m/<str:token>/', holiday_messages.message_page, name='holiday_message_page'),
    path('hr/holiday-messages/', holiday_messages.message_list, name='holiday_message_list'),
    path('hr/holiday-messages/new/', holiday_messages.message_edit, name='holiday_message_new'),
    path('hr/holiday-messages/<uuid:pk>/', holiday_messages.message_edit, name='holiday_message_edit'),
    path('hr/holiday-messages/<uuid:pk>/send/', holiday_messages.message_send, name='holiday_message_send'),
    path('hr/holiday-messages/<uuid:pk>/delete/', holiday_messages.message_delete, name='holiday_message_delete'),

    path('', include('cards.urls')),
    path('', include('wishes.urls')),
    path('', include('core.urls')),
]

# Serve static files in development
if settings.DEBUG:
    urlpatterns += static(settings.STATIC_URL, document_root=settings.STATIC_ROOT)



def public_media(request, path):
    """Serve uploaded media, except media/private/ (enrolment ID proofs and
    the like), which HR reads through login-protected views only. The path is
    normalised first, as serve() does, so ./private/ or a/../private/ can't
    slip past."""
    if posixpath.normpath(path).lstrip('/').split('/')[0].lower() == 'private':
        raise Http404
    return serve(request, path, document_root=settings.MEDIA_ROOT)


# Always serve media files (needed for uploaded logos, etc.)
urlpatterns += [
    re_path(r'^media/(?P<path>.*)$', public_media),
]
