"""HR > Holiday Messages: pick a holiday, edit the ready-made wording, then share the
page on WhatsApp or put it on the staff portal Home. The page is at /holidays/m/<token>/."""
import logging
from datetime import timedelta
from urllib.parse import quote

from django import forms
from django.contrib import messages
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from core.enrolment_web_views import enrolment_admin
from core.models import CompanySettings

from .holiday_message_models import HolidayMessage
from .holiday_page import motif
from .models import Employee, Holiday, Notification
from .work_calendar import WorkCalendar, is_intern

log = logging.getLogger(__name__)
KIND = 'holiday_message'

# Ready wording: first match wins. HR edits it before sending.
WORDING = (
    (('christmas', 'chritmas', 'xmas'), 'Merry Christmas!',
     'Wishing you and your family a day full of joy, good food and time together. Thank you for all your hard work this year.'),
    (('good friday', 'maundy'), 'A peaceful {name}',
     'Wishing you and your family a quiet and peaceful day.'),
    (('easter',), 'Happy Easter!', 'Wishing you and your family a day of hope and happiness.'),
    (('onam',), 'Happy Onam!',
     'Wishing you a colourful pookalam, a grand sadya and a happy time with your family.'),
    (('vishu',), 'Happy Vishu!', 'May your Vishukkani bring you a bright and prosperous year.'),
    (('deepavali', 'diwali'), 'Happy Deepavali!',
     'May the lamps bring light and happiness to your home. Have a safe and joyful day.'),
    (('muharram', 'samadhi', 'vavu'), '{name}', 'Our office is closed for {name}. Wishing you a peaceful day.'),
    (('ramzan', 'fitr', 'bakrid', 'adha', 'eid'), 'Eid Mubarak!',
     'Wishing you and your family peace, happiness and a wonderful celebration.'),
    (('republic',), 'Happy Republic Day!', 'Proud of our country and the people who build it every day. Jai Hind!'),
    (('independence',), 'Happy Independence Day!', 'Celebrating our freedom together. Jai Hind!'),
    (('may day',), 'Happy May Day!', 'Thank you for the work you do every day. Today, take a well-earned rest.'),
)


def wording(name):
    low = name.lower()
    for words, title, text in WORDING:
        if any(w in low for w in words):
            return title.format(name=name)[:80], text.format(name=name)
    return f'Happy {name}!'[:80], f'Our office is closed for {name}. Enjoy the day with your family.'


def closed_run(day, holidays):
    """First and last day when holidays follow one another, such as the four Onam days."""
    first = last = day
    while first - timedelta(days=1) in holidays:
        first -= timedelta(days=1)
    while last + timedelta(days=1) in holidays:
        last += timedelta(days=1)
    return first, last


def run_name(start, end, holidays):
    """One name for holidays in a row: the festival among them, spelt properly."""
    names = [holidays[start + timedelta(days=n)] for n in range((end - start).days + 1)]
    name = next((n for n in names if motif(n) != 'leaf'), names[0])
    if motif(name) == 'star':
        return 'Christmas'
    return 'Onam' if len(names) > 1 and 'onam' in name.lower() else name


def nice(day):
    return f'{day:%A} {day.day} {day:%B}'


def closed_text(m):
    return nice(m.start) if m.start == m.end else f'{nice(m.start)} to {nice(m.end)}'


def back_lines(m):
    """[('Interns', 'Monday 28 December'), ...], one line when everybody is back the same day."""
    cal = WorkCalendar()

    def back(employee=None):
        day = m.end + timedelta(days=1)
        for _ in range(60):
            if cal.is_working_day(day, employee):
                return day
            day += timedelta(days=1)
        return m.end + timedelta(days=1)

    interns, staff = back(Employee(employment_type='intern')), back()
    if m.audience == 'interns' or (m.audience == 'all' and interns == staff):
        return [('Back at work', nice(interns))]
    if m.audience == 'staff':
        return [('Back at work', nice(staff))]
    return [('Interns are back', nice(interns)), ('Staff are back', nice(staff))]


def unmarked_days(m):
    """Closed days the Holiday Calendar still counts as working days for somebody it is for."""
    cal = WorkCalendar()
    who = {'interns': [Employee(employment_type='intern')], 'staff': [None]}.get(
        m.audience, [Employee(employment_type='intern'), None])
    days = (m.start + timedelta(days=n) for n in range(m.days))
    return [d for d in days if any(cal.is_working_day(d, e) for e in who)]


def people_for(m):
    people = Employee.objects.filter(status='active').exclude(role__in=('owner', 'partner')).select_related('user')
    return [e for e in people if m.audience == 'all' or is_intern(e) == (m.audience == 'interns')]


def page_url(request, m):
    return request.build_absolute_uri(reverse('holiday_message_page', args=[m.token]))


def short_dates(m):
    """'24 and 25 December', '25 December to 1 January', '25 December'."""
    a, b = m.start, m.end
    if a == b:
        return f'{a.day} {a:%B}'
    first = f'{a.day}' if a.month == b.month else f'{a.day} {a:%B}'
    return f'{first} {"and" if m.days == 2 else "to"} {b.day} {b:%B}'


def message_text(m, url):
    """The WhatsApp message."""
    lines = [f'*{m.title}*', '', m.message, '', f'🗓️ *Office closed:* {closed_text(m)}']
    lines += [f'💼 *{label}:* {day}' for label, day in back_lines(m)]
    return '\n'.join(lines + ['', 'Open your holiday card:', url, '', '*Team Ralfiz Technologies* 💙'])


def whatsapp_url(request, m):
    return 'https://api.whatsapp.com/send?text=' + quote(message_text(m, page_url(request, m)))


class HolidayMessageForm(forms.ModelForm):
    class Meta:
        model = HolidayMessage
        fields = ['name', 'start', 'end', 'title', 'message', 'theme', 'audience']
        widgets = {'start': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
                   'end': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
                   'message': forms.Textarea(attrs={'rows': 4})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for f in self.fields.values():
            f.widget.attrs['class'] = 'form-control'

    def clean(self):
        data = super().clean()
        start, end = data.get('start'), data.get('end')
        if start and end and not start <= end <= start + timedelta(days=31):
            self.add_error('end', 'Must be on or after the first closed day, and within a month of it.')
        return data


@enrolment_admin
def message_list(request):
    today = timezone.localdate()
    made = list(HolidayMessage.objects.all()[:50])
    holidays = dict(Holiday.objects.filter(date__gte=today - timedelta(days=30)).values_list('date', 'name'))
    upcoming, seen = [], set()
    for day in sorted(d for d in holidays if d >= today):
        run = closed_run(day, holidays)
        if run in seen:
            continue
        seen.add(run)
        upcoming.append({'date': run[0], 'end': run[1], 'name': run_name(*run, holidays), 'days': (day - today).days,
                         'made': any(m.start <= run[0] <= m.end for m in made)})
    return render(request, 'hr/holiday_message_list.html', {'upcoming': upcoming[:8], 'made': made, 'today': today})


@enrolment_admin
def message_edit(request, pk=None):
    m = get_object_or_404(HolidayMessage, pk=pk) if pk else None
    initial = {}
    if m is None:
        holidays = dict(Holiday.objects.values_list('date', 'name'))
        day = next((d for d in holidays if d.isoformat() == request.GET.get('date')), None)
        if day:
            start, end = closed_run(day, holidays)
            name = run_name(start, end, holidays)
            title, text = wording(name)
            initial = {'name': name, 'start': start, 'end': end, 'title': title, 'message': text, 'theme': motif(name)}
    form = HolidayMessageForm(request.POST or None, instance=m, initial=initial)
    if request.method == 'POST' and form.is_valid():
        obj = form.save(commit=False)
        if m is None:
            obj.created_by = request.user
        obj.save()
        messages.success(request, 'Holiday message saved. Check the page, then send it.')
        return redirect('holiday_message_edit', pk=obj.pk)
    ctx = {'form': form, 'm': m}
    if m:
        saved = HolidayMessage.objects.get(pk=m.pk)  # a rejected form must not leak into the link or the text
        ctx.update(url=page_url(request, saved), whatsapp=whatsapp_url(request, saved), people=len(people_for(saved)),
                   audience=saved.get_audience_display(), unmarked=unmarked_days(saved))
    return render(request, 'hr/holiday_message_form.html', ctx)


def _portal_notes(m):
    return Notification.objects.filter(data__kind=KIND, data__message_id=str(m.pk))


@enrolment_admin
@require_POST
def message_send(request, pk):
    """Put it on the staff portal Home of everyone it is for. Sending again replaces the earlier one."""
    from .utils import send_push_notification
    m = get_object_or_404(HolidayMessage, pk=pk)
    people = people_for(m)
    if not people:
        messages.error(request, 'There is nobody active to send this to.')
        return redirect('holiday_message_edit', pk=m.pk)
    body = '\n'.join([m.message, '', f'Office closed: {closed_text(m)}.']
                     + [f'{label}: {day}.' for label, day in back_lines(m)])
    data = {'kind': KIND, 'message_id': str(m.pk), 'page_url': reverse('holiday_message_page', args=[m.token])}
    _portal_notes(m).delete()
    Notification.objects.bulk_create([
        Notification(employee=e, title=m.title, body=body, notification_type='announcement', data=data) for e in people])
    m.sent_at, m.sent_count = timezone.now(), len(people)
    m.save(update_fields=['sent_at', 'sent_count'])
    for e in people:
        try:
            send_push_notification(e, m.title, m.message[:180], data)
        except Exception:  # noqa: BLE001 - a push failure must not stop the rest
            log.exception('Holiday message push failed for %s', e.pk)
    messages.success(request, f'Sent. It is now on the staff portal Home of {len(people)} '
                              f'{"person" if len(people) == 1 else "people"}.')
    return redirect('holiday_message_edit', pk=m.pk)


@enrolment_admin
@require_POST
def message_delete(request, pk):
    m = get_object_or_404(HolidayMessage, pk=pk)
    _portal_notes(m).delete()
    m.delete()
    messages.success(request, 'Holiday message deleted. Its link no longer opens.')
    return redirect('holiday_message_list')


def message_page(request, token):
    m = HolidayMessage.objects.filter(token=token).first()
    if m is None:
        raise Http404
    return festive_page(request, m)


def next_break(today=None):
    """The holiday on now or coming next, all its days together: HR's own message for it
    when there is one for everybody, else ready wording. Not saved. None when nothing is marked."""
    today = today or timezone.localdate()
    holidays = dict(Holiday.objects.values_list('date', 'name'))
    day = min((d for d in holidays if d >= today), default=None)
    if day is None:
        return None
    start, end = closed_run(day, holidays)
    mine = HolidayMessage.objects.filter(audience='all', start__lte=day, end__gte=day).order_by('-created_at').first()
    if mine:
        return mine
    name = run_name(start, end, holidays)
    title, text = wording(name)
    return HolidayMessage(name=name, start=start, end=end, title=title, message=text, theme=motif(name))


def festive_page(request, m):
    ctx = {'m': m, 'scene': f'hr/holiday_scenes/{m.theme}.html', 'company': CompanySettings.get_settings()}
    if m.start:
        days = [m.start + timedelta(days=n) for n in range(m.days)]
        ctx.update(closed=closed_text(m), closed_short=short_dates(m), back=back_lines(m), long=len(days) > 4,
                   days=days if len(days) <= 4 else [days[0], days[-1]])
    if m.theme == 'star':
        ctx['og_image'] = request.build_absolute_uri('/static/img/wish-christmas-og.jpg')
    resp = render(request, 'hr/holiday_message_page.html', ctx)
    resp['X-Robots-Tag'] = 'noindex, nofollow'
    resp['Referrer-Policy'] = 'no-referrer'
    resp['Cache-Control'] = 'private, no-cache'
    resp['Content-Security-Policy'] = (
        "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
        "font-src https://fonts.gstatic.com; img-src 'self' data:; connect-src 'none'; form-action 'none'; "
        "frame-ancestors 'none'; base-uri 'none'; object-src 'none'")
    return resp
