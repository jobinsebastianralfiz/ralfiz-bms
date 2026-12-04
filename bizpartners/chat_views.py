"""Live chat between a business partner (/partner/chat/) and the Ralfiz team (/business-partners/chat/).

Same engine as the client support chat (static/js/support-chat.js, polling, no websockets),
but every conversation is a PartnerChatSession: it ends when either side presses End chat or
after PartnerChatSession.IDLE_HOURS of silence, and each session stays in the chat logs.
"""
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db.models import Count, Max, Q
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.views.decorators.http import require_POST

from client_portal.chat_views import staff_required
from .models import BusinessPartner, PartnerChatMessage, PartnerChatSession
from .portal_views import _ctx, partner_required

MAX_LEN = 4000


def _after(request):
    return parse_datetime(request.GET.get('after') or '')


def _body(request):
    return (request.POST.get('body') or '').strip()[:MAX_LEN]


def _feed(session, after):
    if session is None:
        return []
    qs = session.messages.select_related('sender', 'partner')
    if after:
        qs = qs.filter(created_at__gt=after)
    return [m.as_dict() for m in qs]


def partner_unread(partner):
    return PartnerChatMessage.objects.filter(partner=partner, from_partner=False, read_at__isnull=True).count()


# ─── Partner side ───────────────────────────────────────────────

@partner_required
def portal_chat(request):
    return render(request, 'bizpartners/portal/chat.html', _ctx(request, 'chat'))


@partner_required
def portal_poll(request):
    partner = request.partner
    session = PartnerChatSession.current(partner)
    if request.GET.get('open') == '1':
        PartnerChatMessage.objects.filter(partner=partner, from_partner=False, read_at__isnull=True).update(read_at=timezone.now())
    return JsonResponse({'session': str(session.pk) if session else None,
                         'messages': _feed(session, _after(request)),
                         'unread': partner_unread(partner)})


@partner_required
@require_POST
def portal_send(request):
    body = _body(request)
    if not body:
        return JsonResponse({'detail': 'Write a message first.'}, status=400)
    m = PartnerChatSession.post(request.partner, request.user, body, from_partner=True)
    return JsonResponse({'message': m.as_dict(), 'session': str(m.session_id)})


@partner_required
@require_POST
def portal_end(request):
    s = PartnerChatSession.current(request.partner)
    if s:
        s.end(user=request.user, by_partner=True)
    return JsonResponse({'ended': bool(s)})


@partner_required
def portal_history(request):
    sessions = _my_sessions(request).annotate(n=Count('messages')).filter(n__gt=0).select_related('ended_by', 'partner')
    return render(request, 'bizpartners/portal/chat_history.html', _ctx(request, 'chat', sessions=sessions))


def _my_sessions(request):
    """The partner sees every chat; a team member only the chats they wrote in."""
    qs = request.partner.chat_sessions.all()
    if getattr(request, 'member', None) is not None:
        qs = qs.filter(pk__in=PartnerChatMessage.objects.filter(sender=request.user).values('session_id'))
    return qs


@partner_required
def portal_history_detail(request, pk):
    s = get_object_or_404(_my_sessions(request), pk=pk)
    return render(request, 'bizpartners/portal/chat_session.html',
                  _ctx(request, 'chat', s=s, msgs=s.messages.select_related('sender', 'partner')))


# ─── Staff side ─────────────────────────────────────────────────

def _conversations():
    return (BusinessPartner.objects.filter(chat_messages__isnull=False)
            .annotate(last_at=Max('chat_messages__created_at'),
                      unread=Count('chat_messages', filter=Q(chat_messages__from_partner=True,
                                                             chat_messages__read_at__isnull=True)))
            .order_by('-last_at'))


@staff_required
def inbox(request, partner_id=None):
    convos = list(_conversations())
    for p in convos:
        p.last_message = p.chat_messages.order_by('-created_at').first()
        p.open_session = PartnerChatSession.objects.filter(partner=p, ended_at__isnull=True).exists()
    current = get_object_or_404(BusinessPartner, pk=partner_id) if partner_id else (convos[0] if convos else None)
    session = PartnerChatSession.current(current) if current else None
    startable = (BusinessPartner.objects.filter(user__isnull=False, is_active=True)
                 .exclude(pk__in=[p.pk for p in convos]).order_by('company_name', 'name'))
    return render(request, 'bizpartners/chat_inbox.html', {
        'convos': convos, 'current': current, 'session': session, 'startable': startable,
        'idle_hours': PartnerChatSession.IDLE_HOURS,
    })


@staff_required
def staff_poll(request, partner_id):
    partner = get_object_or_404(BusinessPartner, pk=partner_id)
    session = PartnerChatSession.current(partner)
    if request.GET.get('open') == '1':
        PartnerChatMessage.objects.filter(partner=partner, from_partner=True, read_at__isnull=True).update(read_at=timezone.now())
    last_ours = (session.messages.filter(from_partner=False).order_by('-created_at').first() if session else None)
    return JsonResponse({'session': str(session.pk) if session else None,
                         'messages': _feed(session, _after(request)),
                         'seen': bool(last_ours and last_ours.read_at)})


@staff_required
@require_POST
def staff_send(request, partner_id):
    partner = get_object_or_404(BusinessPartner, pk=partner_id)
    body = _body(request)
    if not body:
        return JsonResponse({'detail': 'Write a message first.'}, status=400)
    m = PartnerChatSession.post(partner, request.user, body, from_partner=False)
    return JsonResponse({'message': m.as_dict(), 'session': str(m.session_id)})


@staff_required
@require_POST
def staff_end(request, partner_id):
    partner = get_object_or_404(BusinessPartner, pk=partner_id)
    s = PartnerChatSession.current(partner)
    if s:
        s.end(user=request.user)
    if request.headers.get('Accept', '').startswith('application/json'):
        return JsonResponse({'ended': bool(s)})
    if s:
        messages.success(request, f'Chat with {partner.display_name} ended and saved to the chat logs.')
    return redirect('bizpartners:chat_thread', partner_id=partner.pk)


@staff_required
def logs(request):
    sessions = (PartnerChatSession.objects.annotate(n=Count('messages')).filter(n__gt=0)
                .select_related('partner', 'ended_by'))
    partner = None
    if request.GET.get('partner'):
        try:
            partner = BusinessPartner.objects.get(pk=request.GET['partner'])
        except (BusinessPartner.DoesNotExist, ValidationError):
            raise Http404
        sessions = sessions.filter(partner=partner)
    return render(request, 'bizpartners/chat_logs.html', {
        'sessions': sessions[:500], 'partner': partner,
        'partners': BusinessPartner.objects.filter(chat_sessions__isnull=False).distinct().order_by('company_name', 'name'),
    })


@staff_required
def log_detail(request, pk):
    s = get_object_or_404(PartnerChatSession.objects.select_related('partner', 'ended_by'), pk=pk)
    return render(request, 'bizpartners/chat_log_detail.html',
                  {'s': s, 'msgs': s.messages.select_related('sender', 'partner')})


@staff_required
def log_download(request, pk):
    s = get_object_or_404(PartnerChatSession.objects.select_related('partner'), pk=pk)
    resp = HttpResponse(s.transcript(), content_type='text/plain; charset=utf-8')
    name = f'chat-{s.partner.display_name}-{timezone.localtime(s.started_at):%Y-%m-%d-%H%M}.txt'
    safe = ''.join(c if c.isalnum() or c in '-_.' else '-' for c in name)
    resp['Content-Disposition'] = f'attachment; filename="{safe}"'
    return resp


def staff_alert_items(after):
    """New partner messages since `after`, grouped per partner, for the staff chime (support_chat alerts)."""
    new = (PartnerChatMessage.objects.filter(from_partner=True, created_at__gt=after,
                                             created_at__gte=timezone.now() - timezone.timedelta(days=1))
           .select_related('partner').order_by('created_at'))
    groups = {}
    for m in new:
        g = groups.setdefault(m.partner_id, {'client': f'{m.partner.display_name} (partner)', 'count': 0, 'text': '',
                                             'url': f'/business-partners/chat/{m.partner_id}/'})
        g['count'] += 1
        g['text'] = m.body[:140]
    return list(groups.values())
