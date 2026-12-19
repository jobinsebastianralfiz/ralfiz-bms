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

from core.models import Client, CompanySettings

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
    return {'phone': phone, 'wa': f'https://wa.me/{phone}?text={quote(text)}' if phone else f'https://wa.me/?text={quote(text)}'}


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
    have = {l.client_id for l in links if l.client_id}
    missing = Client.objects.filter(is_active=True).exclude(pk__in=have).count()
    return render(request, 'wishes/send.html', {
        'wish': wish, 'rows': rows, 'missing': missing,
        'opened': sum(1 for l in links if l.opens), 'total': len(links)})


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
    kind = request.POST.get('kind') if request.POST.get('kind') in ('client', 'staff', 'friend') else 'friend'
    link = WishLink.objects.create(wish=wish, name=name, kind=kind, phone=request.POST.get('phone', '').strip()[:20])
    url = _public_url(request, link)
    if ajax:
        return JsonResponse({'name': name, 'url': url, 'manage': reverse('wishes:send', args=[wish.pk]), **_whatsapp(wish, link, url)})
    messages.success(request, f'Card for {name} made. Send it below.')
    return redirect(reverse('wishes:send', args=[wish.pk]) + f'#l{link.pk}')


@login_required
@require_POST
def wish_link_update(request, pk, link_pk):
    link = get_object_or_404(WishLink, pk=link_pk, wish_id=pk)
    if request.POST.get('action') == 'sent':
        link.sent_at = timezone.now()
        link.save(update_fields=['sent_at'])
        return redirect(reverse('wishes:send', args=[pk]) + f'#l{link.pk}')
    if request.POST.get('action') == 'new_token':
        from .models import new_token
        link.token, link.opens, link.first_opened_at, link.last_opened_at = new_token(), 0, None, None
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
        'paragraphs': [p.strip() for p in wish.message_for(link.kind).split('\n\n') if p.strip()],
        'show_contact': link.kind != 'staff',  # our own team does not need the 'work with us' box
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
