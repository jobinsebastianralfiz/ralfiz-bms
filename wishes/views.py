import re
from datetime import date
from urllib.parse import quote

from django.contrib import messages
from django.core.cache import cache
from django.contrib.auth.decorators import login_required
from django.db.models import Case, F, When
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from core.models import Client, CompanySettings, TeamMember
from employees.models import Employee

from .forms import WishForm
from .models import Wish, WishLink


def _public_url(request, link):
    return request.build_absolute_uri(reverse('wishes:public', args=[link.token]))


def _first_name(name):
    return (name or '').strip()


def _wa_number(raw):
    digits = re.sub(r'\D', '', raw or '')
    if len(digits) == 10:  # an Indian mobile without the country code
        digits = '91' + digits
    return digits if len(digits) >= 11 else ''


def _whatsapp(wish, link, url):
    phone = _wa_number(link.phone or (link.client.whatsapp or link.client.phone if link.client else ''))
    text = wish.whatsapp_text.replace('{name}', link.name or 'friend').replace('{link}', url)
    # api.whatsapp.com keeps emoji such as the tree intact; the wa.me short form turns them into a broken box.
    base = f'https://api.whatsapp.com/send?phone={phone}&text=' if phone else 'https://api.whatsapp.com/send?text='
    return {'phone': phone, 'wa': base + quote(text)}


GROUP_TYPES = {'intern': ['intern'], 'student': ['project']}  # Employee.employment_type for each group


CURRENT = ('active', 'on_leave')


def _people(group, former=False):
    """People of one group: 'staff' (employees and team members), 'intern' or 'student'.
    former=True gives those who have left (inactive or terminated) instead of the current ones."""
    people = {}
    emps = Employee.objects.select_related('user')
    emps = emps.exclude(status__in=CURRENT) if former else emps.filter(status__in=CURRENT)
    if group in GROUP_TYPES:
        emps = emps.filter(employment_type__in=GROUP_TYPES[group])
    else:
        emps = emps.exclude(employment_type__in=sum(GROUP_TYPES.values(), []))
    for e in emps:
        people[('u', e.user_id)] = (e.user.get_full_name() or e.user.username, e.phone)
    if group == 'staff':
        interns = set(Employee.objects.filter(employment_type__in=sum(GROUP_TYPES.values(), [])).values_list('user_id', flat=True))
        for t in TeamMember.objects.filter(is_active=not former):
            if t.user_id not in interns:
                people.setdefault(('u', t.user_id) if t.user_id else ('t', t.pk), (t.name, t.phone))
    return sorted(({'name': n, 'phone': p or ''} for n, p in people.values() if n), key=lambda d: d['name'].lower())


def _pretty_phone(raw):
    d = re.sub(r'\D', '', raw or '')
    if len(d) == 10:
        return f'+91 {d[:5]} {d[5:]}'
    if len(d) == 12 and d.startswith('91'):
        return f'+91 {d[2:7]} {d[7:]}'
    return raw or ''


def _town(address):
    """'KIMS Avenue / Pattambi Road, Perinthalmanna / 679322' -> 'Perinthalmanna, Kerala'."""
    lines = [l.strip() for l in (address or '').replace('\r', '').split('\n') if l.strip() and not l.strip().isdigit()]
    return f"{lines[-1].split(',')[-1].strip()}, Kerala" if lines else ''


def current_wish():
    """The greeting the dashboard sends: the newest one still running."""
    return Wish.objects.filter(ends_on__gte=timezone.localdate()).order_by('-created_at').first()


# ---- staff -------------------------------------------------------------------------------

@login_required
def wish_list(request):
    return render(request, 'wishes/list.html', {'wishes': Wish.objects.prefetch_related('links')})


@login_required
def wish_form(request, pk=None):
    wish = get_object_or_404(Wish, pk=pk) if pk else None
    initial = {} if wish else {'ends_on': date(timezone.localdate().year + 1, 1, 15)}
    form = WishForm(request.POST or None, instance=wish, initial=initial)
    if request.method == 'POST' and form.is_valid():
        wish = form.save()
        if not wish.links.filter(client__isnull=True).exists():
            WishLink.objects.create(wish=wish, name='', kind='general')  # to share anywhere
        messages.success(request, 'Greeting saved.')
        return redirect('wishes:send', pk=wish.pk)
    return render(request, 'wishes/form.html', {'form': form, 'wish': wish})


@login_required
def wish_send(request, pk):
    wish = get_object_or_404(Wish, pk=pk)
    links = list(wish.links.select_related('client').order_by(Case(When(kind='general', then=0), default=1), F('client').asc(nulls_first=True), 'name'))
    rows = []
    for link in links:
        url = _public_url(request, link)
        rows.append({'link': link, 'url': url, **_whatsapp(wish, link, url)})
    cards = [l for l in links if l.kind != 'general']
    sent = sum(1 for l in cards if l.was_sent)
    have = {l.client_id for l in links if l.client_id}
    missing = Client.objects.filter(is_active=True).exclude(pk__in=have).count()
    groups = []
    for kind, label in (('staff', 'staff'), ('intern', 'interns'), ('student', 'project students')):
        people, gone = _people(kind), _people(kind, former=True)
        have_names = {l.name.strip().lower() for l in links if l.kind == kind}
        groups.append({'kind': kind, 'label': label, 'people': people, 'former': gone,
                       'missing': sum(1 for p in people if p['name'].strip().lower() not in have_names),
                       'missing_former': sum(1 for p in gone if p['name'].strip().lower() not in have_names)})
    clients = [{'id': c.pk, 'name': c.name, 'company': c.company_name, 'phone': c.whatsapp or c.phone}
               for c in Client.objects.filter(is_active=True).order_by('name')]
    return render(request, 'wishes/send.html', {
        'wish': wish, 'rows': rows, 'missing': missing, 'groups': groups, 'clients': clients,
        'opened': sum(1 for l in cards if l.opens), 'total': len(cards), 'sent': sent, 'unsent': len(cards) - sent})


@login_required
@require_POST
def wish_make_links(request, pk):
    """A private link for every active client that has none yet."""
    wish = get_object_or_404(Wish, pk=pk)
    have = set(wish.links.exclude(client__isnull=True).values_list('client_id', flat=True))
    new = [WishLink(wish=wish, client=c, kind='client', name=_first_name(c.name))
           for c in Client.objects.filter(is_active=True).exclude(pk__in=have)]
    WishLink.objects.bulk_create(new)
    messages.success(request, f'{len(new)} private link{"s" if len(new) != 1 else ""} made.')
    return redirect('wishes:send', pk=pk)


@login_required
@require_POST
def wish_add_group(request, pk, group):
    """A card for everyone in a group (staff, interns, project students) who has none yet."""
    if group not in WishLink.TEAM_KINDS:
        raise Http404
    wish = get_object_or_404(Wish, pk=pk)
    have = {n.strip().lower() for n in wish.links.filter(kind=group).values_list('name', flat=True)}
    former = request.POST.get('former') == '1'
    new = [WishLink(wish=wish, kind=group, name=p['name'], phone=p['phone'][:20], former=former)
           for p in _people(group, former=former) if p['name'].strip().lower() not in have]
    WishLink.objects.bulk_create(new)
    messages.success(request, f'{len(new)} card{"s" if len(new) != 1 else ""} made.')
    return redirect('wishes:send', pk=pk)


@login_required
@require_POST
def wish_quick_add(request, pk=None):
    """Type a name (and a WhatsApp number): a private card for anyone. JSON for the dashboard box."""
    wish = get_object_or_404(Wish, pk=pk) if pk else current_wish()
    ajax = request.headers.get('x-requested-with') == 'fetch'
    name = request.POST.get('name', '').strip()[:120]
    if wish is None or not name:
        msg = 'Type a name first.' if wish else 'Make a greeting first.'
        if ajax:
            return JsonResponse({'detail': msg}, status=400)
        messages.error(request, msg)
        return redirect('wishes:list')
    kind = request.POST.get('kind') if request.POST.get('kind') in ('client', 'staff', 'intern', 'student', 'friend') else 'friend'
    client = None
    if kind == 'client' and request.POST.get('client'):  # picked from our client list
        client = Client.objects.filter(pk=request.POST['client']).first()
        old = wish.links.filter(client=client).first() if client else None
        if old:
            if ajax:
                return JsonResponse({'detail': f'{name} already has a card.'}, status=400)
            messages.info(request, f'{name} already has a card. It is highlighted below.')
            return redirect(reverse('wishes:send', args=[wish.pk]) + f'#l{old.pk}')
    link = WishLink.objects.create(wish=wish, name=name, kind=kind, client=client,
                                   former=kind in WishLink.TEAM_KINDS and request.POST.get('former') == '1',
                                   phone=request.POST.get('phone', '').strip()[:20])
    url = _public_url(request, link)
    if ajax:
        return JsonResponse({'name': name, 'url': url, 'manage': reverse('wishes:send', args=[wish.pk]),
                             'sent_url': reverse('wishes:link_update', args=[wish.pk, link.pk]), **_whatsapp(wish, link, url)})
    messages.success(request, f'Card for {name} made. Send it below.')
    return redirect(reverse('wishes:send', args=[wish.pk]) + f'#l{link.pk}')


@login_required
@require_POST
def wish_link_update(request, pk, link_pk):
    link = get_object_or_404(WishLink, pk=link_pk, wish_id=pk)
    if request.POST.get('action') in ('sent', 'unsent'):
        link.sent_at = timezone.now() if request.POST['action'] == 'sent' else None
        link.save(update_fields=['sent_at'])
        if request.headers.get('x-requested-with') == 'fetch':
            return JsonResponse({'sent': link.was_sent, 'opens': link.opens})
        return redirect(reverse('wishes:send', args=[pk]) + f'#l{link.pk}')
    if request.POST.get('action') == 'delete':
        if link.kind == 'general':  # the one link to share anywhere stays; 'New link' switches the old one off
            messages.error(request, 'The general link cannot be deleted. Press New link to switch the old one off.')
        else:
            name = link.name or 'no name'
            link.delete()
            messages.success(request, f'Card for {name} deleted. Its link no longer opens.')
        return redirect('wishes:send', pk=pk)
    if request.POST.get('action') == 'new_token':
        from .models import new_token
        link.token, link.opens, link.first_opened_at, link.last_opened_at = new_token(), 0, None, None
        link.sent_at = None  # the new link still has to be sent
        link.save()
        messages.success(request, 'New link made. The old one no longer opens.')
    elif 'name' in request.POST:
        link.name = request.POST['name'].strip()[:120]
        link.save(update_fields=['name'])
        messages.success(request, 'Name saved.')
    return redirect(reverse('wishes:send', args=[pk]) + f'#l{link.pk}')


@login_required
def wish_delete(request, pk):
    wish = get_object_or_404(Wish, pk=pk)
    if request.method == 'POST':
        wish.delete()
        messages.success(request, 'Greeting deleted. Its links no longer open.')
        return redirect('wishes:list')
    return render(request, 'wishes/delete.html', {'wish': wish})


# ---- public ------------------------------------------------------------------------------

def public_wish(request, token):
    # Someone trying codes one after another gets shut out for an hour.
    ip = (request.META.get('HTTP_X_FORWARDED_FOR', '').split(',')[0].strip() or request.META.get('REMOTE_ADDR', ''))
    misses_key = f'wish-miss:{ip}'
    if cache.get(misses_key, 0) >= 30:
        return HttpResponse('Too many tries. Please use the link you were sent.', status=429, content_type='text/plain')
    link = WishLink.objects.select_related('wish').filter(token=token).first() if len(token) >= 12 else None
    if link is None:
        cache.set(misses_key, cache.get(misses_key, 0) + 1, 3600)
        raise Http404
    wish = link.wish
    preview = request.user.is_authenticated  # our own team checking the link: not counted as opened
    if not preview and not wish.is_over:
        now = timezone.now()
        WishLink.objects.filter(pk=link.pk).update(opens=F('opens') + 1, last_opened_at=now)
        WishLink.objects.filter(pk=link.pk, first_opened_at__isnull=True).update(first_opened_at=now)
    company = CompanySettings.get_settings()
    resp = render(request, 'wishes/public.html', {
        'wish': wish, 'link': link, 'name': link.name, 'company': company,
        'logo': company.logo_data_uri, 'over': wish.is_over,
        'paragraphs': [p.strip() for p in wish.message_for(link.kind, link.former).split('\n\n') if p.strip()],
        'show_contact': link.former or link.kind not in WishLink.TEAM_KINDS,  # our own people do not need the 'work with us' box
        'reply_wa': _wa_number(company.phone),
        'og_image': request.build_absolute_uri('/static/img/wish-christmas-og.jpg'),
        'phone': company.phone, 'phone_wa': _wa_number(company.phone), 'email': company.email,
        'phone_display': _pretty_phone(company.phone),
        'year': wish.created_at.year + 1 if wish.created_at.month >= 11 else wish.created_at.year,
        'city': _town(company.address),
        'page_url': request.build_absolute_uri(),
    })
    # A private page: never indexed, never cached by a proxy, the token never leaks as a referrer.
    resp['X-Robots-Tag'] = 'noindex, nofollow, noarchive'
    resp['Referrer-Policy'] = 'no-referrer'
    resp['Cache-Control'] = 'private, no-store'
    # Locked down: the card loads only our own files and Google Fonts, cannot send data anywhere,
    # cannot post a form and cannot be framed inside another site.
    resp['Content-Security-Policy'] = (
        "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
        "font-src https://fonts.gstatic.com; img-src 'self' data:; connect-src 'none'; form-action 'none'; "
        "frame-ancestors 'none'; base-uri 'none'; object-src 'none'")
    resp['X-Frame-Options'] = 'DENY'
    resp['X-Content-Type-Options'] = 'nosniff'
    return resp
