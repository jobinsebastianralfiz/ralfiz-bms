"""The partner's own portal at /partner/. Shows only that partner's projects."""
from functools import wraps

from django.contrib import messages
from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.contrib.auth.forms import PasswordChangeForm
from django.db.models import Count, Q
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from .forms import JointUpdateForm, ProjectRequestForm
from .models import BusinessPartner, PartnerTeamMember, SeasonGreeting, JointInvoice, JointInvoiceItem, JointIssue, JointPayment, JointProject, JointQuote, JointUpdate
from .views import ITEMS, invoices_for, send_invoice_pdf, send_item_file


def _company():
    from core.models import CompanySettings
    c = CompanySettings.get_settings()
    return {'company_name': c.company_name, 'company_email': c.email}


def partner_required(view):
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect(f"{reverse('bizpartners_portal:login')}?next={request.path}")
        partner, member = portal_identity(request.user)
        if partner is None:
            logout(request)
            messages.error(request, 'This account has no partner portal access.')
            return redirect('bizpartners_portal:login')
        request.partner, request.member = partner, member
        return view(request, *args, **kwargs)
    return wrapper


def portal_identity(user):
    """(partner, team member) for a portal login: the partner's own login gives member None.
    (None, None) when the login, its team place or the partner is switched off."""
    partner = getattr(user, 'business_partner_profile', None)
    if partner is not None:
        return (partner, None) if partner.is_active else (None, None)
    member = getattr(user, 'partner_member_profile', None)
    if member is not None and member.is_active and member.partner.is_active:
        return member.partner, member
    return None, None


def visible_projects(request):
    """The joint projects this login may open: all of the partner's, or a team member's ticked ones."""
    if request.member is None:
        return request.partner.projects.all()
    return request.member.projects.filter(partner=request.partner)


def can_money(request):
    return request.member is None or request.member.can_see_money


def can_access(request):
    return request.member is None or request.member.can_see_access


def _gate(test, what):
    def deco(view):
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            if not test(request):
                messages.error(request, f'{what} is not part of your access. Ask {request.partner.name} if you need it.')
                return redirect('bizpartners_portal:dashboard')
            return view(request, *args, **kwargs)
        return wrapper
    return deco


owner_only = _gate(lambda r: r.member is None, 'This page')
money_only = _gate(can_money, 'Money')


def _ctx(request, nav, **extra):
    member = getattr(request, 'member', None)
    return {'partner': request.partner, 'member': member, 'is_owner': member is None,
            'can_money': can_money(request), 'can_access': can_access(request),
            'active_nav': nav, **_company(), **extra}


def _username(login_name):
    if '@' not in login_name:
        return login_name
    p = BusinessPartner.objects.filter(email__iexact=login_name, user__isnull=False).select_related('user').first()
    if p:
        return p.user.username
    m = PartnerTeamMember.objects.filter(email__iexact=login_name).select_related('user').first()
    return m.user.username if m else login_name


def portal_login(request):
    if request.user.is_authenticated and portal_identity(request.user)[0]:
        return redirect('bizpartners_portal:dashboard')
    ctx = _company()
    if request.method == 'POST':
        name = request.POST.get('username', '').strip()
        user = authenticate(request, username=_username(name), password=request.POST.get('password', ''))
        partner = portal_identity(user)[0] if user else None
        if user is None:
            ctx.update(error='Wrong username or password.', username=name)
        elif partner is None:
            ctx.update(error='This account has no partner portal access.', username=name)
        else:
            login(request, user)
            if not request.POST.get('remember'):
                request.session.set_expiry(0)  # ends when the browser closes
            from core.security import safe_next
            return redirect(safe_next(request, request.GET.get('next'), 'bizpartners_portal:dashboard'))
    return render(request, 'bizpartners/portal/login.html', ctx)


def portal_logout(request):
    logout(request)
    return redirect('bizpartners_portal:login')


def _projects(qs):
    projects = list(qs.select_related('linked_project').prefetch_related('payments', 'expenses')
                    .annotate(open_issues=Count('issues', filter=Q(issues__is_done=False))))
    for p in projects:
        p.m = p.money()
    return projects


CARD_TONES = ('plum', 'teal', 'coral')


def _calendar(projects, payments, today):
    """Right-hand column: what falls due next, then the latest payments, grouped by date."""
    upcoming = []
    horizon = today.replace(year=today.year + 1)
    for p in projects:
        if p.status in ('completed', 'cancelled') and not p.is_fixed:
            continue
        for line in p.m.get('recurring', []):
            if line['next'] and line['next'] <= horizon:
                upcoming.append({'date': line['next'], 'title': p.title, 'what': f"{line['label']} due",
                                 'amount': line['amount'], 'tone': p.tone})
        if p.deadline and p.deadline >= today and p.status not in ('completed', 'cancelled'):
            upcoming.append({'date': p.deadline, 'title': p.title, 'what': 'Delivery deadline', 'tone': p.tone})
    upcoming.sort(key=lambda e: e['date'])
    tones = {p.pk: p.tone for p in projects}
    recent = [{'date': pay.payment_date, 'title': pay.project.title, 'what': pay.get_kind_display(),
               'amount': pay.amount, 'tone': tones.get(pay.project_id, 'plum')} for pay in payments]

    def group(events):
        out = []
        for e in events:
            if out and out[-1]['date'] == e['date']:
                out[-1]['events'].append(e)
            else:
                out.append({'date': e['date'], 'events': [e]})
        return out
    return group(upcoming[:8]), group(recent)


def _filler_cards(t, upcoming, used):
    """With fewer than four projects the card row would be mostly empty, so the
    free slots show money at a glance: what has been paid, then the next charge
    (or an invitation to start a project)."""
    out = []
    if t['fixed_projects'] and (t['fixed_due'] or t['fixed_paid']):  # "0 of 0" says nothing
        due, paid = t['fixed_due'], t['fixed_paid']
        out.append({'kind': 'paid', 'amount': paid, 'of': due, 'label': 'Paid to Ralfiz',
                    'pct': min(100, round(paid * 100 / due)) if due else 0})
    elif t['split_projects'] and (t['split_contract_value'] or t['received']):
        cv, rec = t['split_contract_value'], t['received']
        out.append({'kind': 'paid', 'amount': rec, 'of': cv, 'label': 'Received from clients',
                    'pct': min(100, round(rec * 100 / cv)) if cv else 0})
    nxt = next((e for d in upcoming for e in d['events'] if e.get('amount')), None)
    if nxt:
        nxt_date = next(d['date'] for d in upcoming if nxt in d['events'])
        out.append({'kind': 'next', 'amount': nxt['amount'], 'label': nxt['what'], 'title': nxt['title'],
                    'date': nxt_date})
    out.append({'kind': 'new'})
    tones = CARD_TONES[used:] + CARD_TONES
    out = out[:max(0, 4 - used)]
    for i, c in enumerate(out):
        c['tone'] = tones[i]
    return out


def _first_name(partner, member=None):
    """First word of the name, keeping a title: "Dr Jyothis", not just "Dr"."""
    words = (member.name if member else partner.name).split()
    if not words:
        return partner.display_name
    titled = len(words) > 1 and words[0].rstrip('.').lower() in ('dr', 'mr', 'mrs', 'ms', 'prof', 'eng')
    return ' '.join(words[:2] if titled else words[:1])


def _card_logo(card):
    if card is None:
        return ''
    if card.logo:
        return card.logo.url
    from core.models import CompanySettings
    logo = CompanySettings.get_settings().logo
    return logo.url if logo else ''


@partner_required
def dashboard(request):
    partner = request.partner
    money = can_money(request)
    projects = _projects(visible_projects(request))
    live = [p for p in projects if p.counts_for_money]
    # Running projects first, then the rest, newest first within each.
    live.sort(key=lambda p: (p.status not in JointProject.ACTIVE, p.status == 'completed'))
    for i, p in enumerate(live):
        p.tone = CARD_TONES[i % len(CARD_TONES)]
        if p.is_fixed:
            p.to_pay = p.m['fixed_balance']
        else:
            p.to_pay = -p.m['due_to_partner']
    t = partner.totals(live)
    today = timezone.localdate()
    payments = (list(JointPayment.objects.filter(project__in=[p.pk for p in live]).select_related('project')[:5])
                if money else [])
    upcoming, recent = _calendar(live, payments, today)
    if not money:  # deadlines only, no charges
        upcoming = [d for d in ({'date': d['date'], 'events': [e for e in d['events'] if not e.get('amount')]}
                                for d in upcoming) if d['events']]
    cards = live[:4]
    fillers = _filler_cards(t, upcoming, len(cards))
    if not money:
        fillers = [c for c in fillers if c['kind'] == 'new']
    if request.member is not None:
        fillers = [c for c in fillers if c['kind'] != 'new']
    # Cancelled projects stay on top while we ask for an offer, or for two months after the cancellation.
    recent_cut = today - timezone.timedelta(days=60)
    cancelled = [p for p in projects if p.is_cancelled and (p.ask_offer or (p.cancelled_on and p.cancelled_on >= recent_cut))]
    from cards.models import partner_referral_card
    card = partner_referral_card()
    return render(request, 'bizpartners/portal/dashboard.html', _ctx(
        request, 'dashboard', t=t, today=today,
        first_name=_first_name(partner, request.member),
        cards=cards, fillers=fillers, ref_card=card, cancelled=cancelled, hide_money=not money,
        ref_card_url=request.build_absolute_uri(card.get_absolute_url()) if card else '',
        ref_logo=_card_logo(card),
        **_review_ctx(request),
        greeting=SeasonGreeting.for_partner(partner, today),
        live_sites=[p for p in live if p.site_url],
        projects=live, upcoming=upcoming, recent=recent,
        recent_pays=[{**e, 'date': d['date']} for d in recent for e in d['events']][:3],
        balance=-t['due_to_partner'],
        open_invoices=[i for i in visible_invoices(request, [p.pk for p in live]) if i.is_open] if money else [],
    ))


def _review_ctx(request):
    from .models import PartnerReview
    from .review_views import ReviewForm, google_review_url, my_review
    mine = my_review(request)
    return {'my_review': mine, 'google_url': google_review_url() if mine else '',
            'form': ReviewForm(), 'rating_choices': PartnerReview.RATING_CHOICES}


@partner_required
def projects(request):
    items = _projects(visible_projects(request))
    status = request.GET.get('status', '')
    if status:
        items = [p for p in items if p.status == status]
    return render(request, 'bizpartners/portal/projects.html', _ctx(
        request, 'projects', projects=items, status=status, statuses=JointProject.STATUS_CHOICES))


@partner_required
@owner_only
def project_request(request):
    form = ProjectRequestForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        title = form.cleaned_data['title']
        # A double click must not file the request twice.
        recent = timezone.now() - timezone.timedelta(minutes=2)
        project = request.partner.projects.filter(
            requested_by_partner=True, title=title, created_at__gt=recent).first()
        if project is None:
            project = JointProject.objects.create(
                partner=request.partner, title=title, client_name=form.cleaned_data['client_name'],
                description=form.full_description(), status='lead', deal_type='fixed',
                partner_share_percent=request.partner.default_partner_share, requested_by_partner=True)
            from .issue_views import notify_project_request
            notify_project_request(project)
        messages.success(request, 'Request sent. The Ralfiz team will get back to you here.')
        return redirect('bizpartners_portal:project', pk=project.pk)
    return render(request, 'bizpartners/portal/project_request.html', _ctx(request, 'projects', form=form))


AI_PER_HOUR = 20


@partner_required
@owner_only
@require_POST
def project_request_ai(request):
    """'Write it with AI': rough notes in, a clear brief out (JSON). Saves nothing."""
    from django.core.cache import cache
    from .request_ai import RequestAIError, write_brief
    key = f'pp-request-ai:{request.user.pk}'
    used = cache.get(key, 0)
    if used >= AI_PER_HOUR:
        return JsonResponse({'detail': 'You have used the AI helper a lot this hour. Try again later, or send your own words.'}, status=429)
    cache.set(key, used + 1, 3600)
    p = request.POST
    try:
        out = write_brief(p.get('description', ''), title=p.get('title', '').strip()[:255],
                          client_name=p.get('client_name', '').strip()[:255],
                          budget=p.get('budget', '').strip()[:80], wanted_by=p.get('wanted_by', '').strip()[:20])
    except RequestAIError as exc:
        return JsonResponse({'detail': str(exc)}, status=400)
    return JsonResponse(out)


@partner_required
@never_cache  # it shows server and domain passwords: never keep a copy in a browser or proxy cache
def project_detail(request, pk):
    from .issue_views import issue_context
    project = get_object_or_404(visible_projects(request).select_related('linked_project'), pk=pk)
    money, access = can_money(request), can_access(request)
    if request.method == 'POST':
        form = JointUpdateForm(request.POST)
        if form.is_valid():
            u = form.save(commit=False)
            u.project, u.author, u.from_partner = project, request.user, True
            u.save()
            messages.success(request, 'Message sent to the Ralfiz team.')
        return redirect(reverse('bizpartners_portal:project', args=[pk]) + '#updates')
    return render(request, 'bizpartners/portal/project_detail.html', _ctx(
        request, 'projects', project=project, m=project.money() if money else {},
        invoices=invoices_for(project, visible_invoices(request, [project])) if money else [],
        quotes=project.quotes.exclude(status='draft') if money else [], payments=project.payments.all() if money else [],
        expenses=project.expenses.all() if money else [],
        credentials=project.access_list(for_partner=True) if access else [],
        hide_money=not money, hide_access=not access,
        updates=project.updates.select_related('author'), update_form=JointUpdateForm(),
        **issue_context(project, request.GET)))


@partner_required
@money_only
@require_POST
def project_offer(request, pk):
    """A cancelled project: the partner names the amount they can pay for the work done."""
    from decimal import Decimal, InvalidOperation
    project = get_object_or_404(visible_projects(request), pk=pk)
    back, anchor = reverse('bizpartners_portal:project', args=[pk]), '#cancel-offer'
    if request.POST.get('next') == 'dashboard':
        back, anchor = reverse('bizpartners_portal:dashboard'), f'#cancel-offer-{project.pk}'
    if not project.wants_offer:
        messages.error(request, 'This project is not asking for an offer any more.')
        return redirect(back)
    try:
        amount = Decimal(request.POST.get('amount', '').replace(',', '').strip())
    except InvalidOperation:
        amount = None
    if amount is None or not amount.is_finite() or amount < 0:
        messages.error(request, 'Type the amount as a number, for example 40000.')
        return redirect(back + anchor)
    if amount > project.contract_value:
        messages.error(request, f'That is more than the original amount ({project.currency} {project.contract_value:,.2f}).')
        return redirect(back + anchor)
    note = request.POST.get('note', '').strip()[:2000]
    project.offer_amount, project.offer_note, project.offered_at = amount.quantize(Decimal('0.01')), note, timezone.now()
    project.save(update_fields=['offer_amount', 'offer_note', 'offered_at'])
    JointUpdate.objects.create(
        project=project, author=request.user, from_partner=True,
        message=f'Our offer for the work done: {project.currency} {project.offer_amount:,.2f}' + (f'\n\n{note}' if note else ''))
    from .issue_views import notify_cancel_offer
    notify_cancel_offer(project)
    messages.success(request, 'Thank you. Your offer has been sent to the Ralfiz team.')
    return redirect(back + anchor)


@partner_required
@money_only
def payments(request):
    projects = visible_projects(request)
    pays = JointPayment.objects.filter(project__in=projects).select_related('project')
    t = request.partner.totals(JointProject.billable(projects).prefetch_related('payments', 'expenses'))
    return render(request, 'bizpartners/portal/payments.html', _ctx(request, 'payments', payments=pays, t=t))


@partner_required
@money_only
def quotes(request):
    qs = JointQuote.objects.filter(project__in=visible_projects(request)).exclude(status='draft').select_related('project')
    return render(request, 'bizpartners/portal/quotes.html', _ctx(request, 'quotes', quotes=qs))


def _invoices(partner):
    """What the partner may see: every invoice sent to them, and those cancelled after being sent."""
    return (JointInvoice.objects.filter(partner=partner, sent_at__isnull=False).exclude(status='draft')
            .select_related('project', 'partner').prefetch_related('items__project', 'payments'))


def visible_invoices(request, projects=None):
    """The partner's invoices this login may open, touching `projects` if given.

    A team member sees a combined invoice only when every line is for a project they can open.
    """
    qs = _invoices(request.partner)
    if projects is not None:
        qs = qs.filter(pk__in=JointInvoice.touching(projects).values('pk'))
    if request.member is None:
        return qs
    vis = visible_projects(request)
    hidden = JointInvoiceItem.objects.filter(invoice__project__isnull=True).exclude(project__in=vis)
    return qs.filter(Q(project__in=vis) | Q(project__isnull=True)).exclude(pk__in=hidden.values('invoice'))


@partner_required
@money_only
def invoices(request):
    items = list(visible_invoices(request))
    live = [i for i in items if i.status == 'sent']
    return render(request, 'bizpartners/portal/invoices.html', _ctx(
        request, 'invoices', invoices=items, count=len(live), billed=sum(i.total for i in live),
        paid=sum(i.paid for i in live), balance=sum(i.balance for i in live)))


@partner_required
@money_only
def invoice_pdf(request, pk):
    return send_invoice_pdf(request, get_object_or_404(visible_invoices(request), pk=pk))


@partner_required
def item_file(request, project_pk, kind, pk):
    if kind not in ITEMS:
        raise Http404
    if not (can_access(request) if kind == 'credential' else can_money(request)):
        raise Http404
    obj = get_object_or_404(ITEMS[kind][0], pk=pk, project_id=project_pk, project__in=visible_projects(request))
    if kind == 'quote' and obj.status == 'draft':
        raise Http404
    return send_item_file(obj, kind)


@partner_required
def change_password(request):
    form = PasswordChangeForm(request.user, request.POST or None)
    for f in form.fields.values():
        f.widget.attrs['class'] = 'form-control'
    if request.method == 'POST' and form.is_valid():
        user = form.save()
        update_session_auth_hash(request, user)
        messages.success(request, 'Password changed.')
        return redirect('bizpartners_portal:dashboard')
    return render(request, 'bizpartners/portal/password.html', _ctx(request, 'password', form=form))


# Payment kinds as the partner reads them.
YOUR_KIND = {'partner_to_ralfiz': 'You paid Ralfiz', 'ralfiz_to_partner': 'Ralfiz paid you',
             'client_to_ralfiz': 'Client paid Ralfiz', 'client_to_partner': 'Client paid you'}


@partner_required
def alerts(request):
    """What Ralfiz did since the partner last opened the bell: issues done, messages, payments.

    `seen` comes from the browser; a first visit looks back a week so the bell isn't empty
    on day one. Things the partner did themselves never count.
    """
    from .templatetags.sar import sar
    now = timezone.now()
    seen = parse_datetime(request.GET.get('seen') or '') or now - timezone.timedelta(days=7)
    seen = max(seen, now - timezone.timedelta(days=60))
    me, items = request.user, []
    projects = visible_projects(request)

    def url(project_id, anchor):
        return reverse('bizpartners_portal:project', args=[project_id]) + '#' + anchor

    done = (JointIssue.objects.filter(project__in=projects, is_done=True, done_at__gt=seen)
            .exclude(done_by=me).select_related('project').order_by('-done_at'))
    groups = {}
    for i in done[:300]:
        g = groups.setdefault(i.project_id, {'kind': 'done', 'at': i.done_at.isoformat(), 'count': 0,
                                             'project': i.project.title, 'url': url(i.project_id, 'issues'),
                                             'detail': i.title[:140]})
        g['count'] += 1
    for g in groups.values():
        g['title'] = f"Ralfiz marked {g['count']} issue{'s' if g['count'] != 1 else ''} done"
        items.append(g)

    for u in (JointUpdate.objects.filter(project__in=projects, from_partner=False, created_at__gt=seen)
              .exclude(author=me).select_related('project').order_by('-created_at')[:20]):
        items.append({'kind': 'message', 'at': u.created_at.isoformat(), 'count': 1, 'title': 'New message from Ralfiz',
                      'project': u.project.title, 'url': url(u.project_id, 'updates'), 'detail': u.message[:140]})

    money = can_money(request)
    pay_qs = JointPayment.objects.filter(project__in=projects, created_at__gt=seen) if money else JointPayment.objects.none()
    for p in (pay_qs
              .select_related('project').order_by('-created_at')[:20]):
        items.append({'kind': 'payment', 'at': p.created_at.isoformat(), 'count': 1,
                      'title': f'{YOUR_KIND.get(p.kind, p.get_kind_display())}: {request.partner.currency} {sar(p.amount)}',
                      'project': p.project.title, 'url': url(p.project_id, 'payments'),
                      'detail': p.payment_date.strftime('%d %b %Y')})

    inv_qs = visible_invoices(request, projects) if money else JointInvoice.objects.none()
    for inv in inv_qs.filter(status='sent', sent_at__gt=seen).order_by('-sent_at')[:20]:
        items.append({'kind': 'invoice', 'at': inv.sent_at.isoformat(), 'count': 1,
                      'title': f'New invoice {inv.invoice_number}: {request.partner.currency} {sar(inv.total)}',
                      'project': inv.project_label, 'url': reverse('bizpartners_portal:invoices'),
                      'detail': inv.title[:140]})

    items.sort(key=lambda r: r['at'], reverse=True)
    return JsonResponse({'now': now.isoformat(), 'count': sum(i['count'] for i in items), 'items': items[:12]})
