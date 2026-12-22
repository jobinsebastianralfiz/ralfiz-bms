"""Public holiday page at /holidays/: a tear-off wall calendar anyone with the link can
open without signing in. It shows what HR marked in HR > Calendar and nothing else
(dates and names only, no people), so there is one list to keep."""
from calendar import Calendar
from datetime import date, timedelta
from urllib.parse import quote

from django.http import Http404
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone

from core.models import CompanySettings

from .models import Employee, Holiday
from .work_calendar import WorkCalendar

# Which drawing goes with a holiday: first match wins, anything else gets a leaf.
MOTIFS = (
    ('star', ('christmas',)),
    ('moon', ('ramzan', 'fitr', 'bakrid', 'adha', 'muharram', 'milad', 'eid')),
    ('wheel', ('republic', 'independence', 'gandhi', 'ambedkar')),
    ('flower', ('onam', 'vishu', 'pookalam')),
    ('lamp', ('deepavali', 'diwali', 'navami', 'dasami', 'dussehra', 'sivarathri', 'shivaratri',
              'krishna', 'janmashtami', 'vavu', 'pooja', 'puja')),
)


def motif(name):
    low = name.lower()
    return next((kind for kind, words in MOTIFS if any(w in low for w in words)), 'leaf')


def when_label(days):
    return {0: 'Today', 1: 'Tomorrow'}.get(days, f'{days} days to go')


def days_off_in_a_row(cal, day, employee=None):
    first = last = day
    while not cal.is_working_day(first - timedelta(days=1), employee):
        first -= timedelta(days=1)
    while not cal.is_working_day(last + timedelta(days=1), employee):
        last += timedelta(days=1)
    return (last - first).days + 1


def break_note(cal, day):
    """'3 days off in a row for interns', when the holiday joins up with a weekly off."""
    if len(cal.staff_off) > 6 or len(cal.intern_off) > 6:
        return ''  # no working days at all: nothing to join up
    interns = days_off_in_a_row(cal, day, Employee(employment_type='intern'))
    staff = days_off_in_a_row(cal, day)
    if interns >= 3 and staff == interns:
        return f'{interns} days off in a row'
    if staff >= 3 and interns >= 3:
        return f'{interns} days off in a row for interns, {staff} for staff'
    if interns >= 3:
        return f'{interns} days off in a row for interns'
    return f'{staff} days off in a row for staff' if staff >= 3 else ''


def next_holiday(today=None):
    return Holiday.objects.filter(date__gte=today or timezone.localdate()).order_by('date').first()


def share_text(url):
    """WhatsApp message HR sends to the team."""
    h = next_holiday()
    lines = ['🗓️ *Ralfiz holiday calendar*', '']
    if h:
        lines += [f'Next holiday: *{h.name}*, {h.date:%A} {h.date.day} {h.date:%B %Y}', '']
    return '\n'.join(lines + ['See all our holidays here:', url])


def share_context(request):
    url = request.build_absolute_uri(reverse('holiday_page'))
    return {'holiday_page_url': url,
            'holiday_page_whatsapp': f'https://api.whatsapp.com/send?text={quote(share_text(url))}'}


def holiday_page(request, year=None):
    today = timezone.localdate()
    if year is not None and not today.year - 1 <= year <= today.year + 1:
        raise Http404
    year = year or today.year
    cal = WorkCalendar()
    years = sorted({today.year, year} | {d.year for d in cal.holidays if d.year == today.year + 1})

    upcoming = []
    for day in sorted(d for d in cal.holidays if d >= today)[:40]:
        upcoming.append({
            'iso': day.isoformat(), 'day': day.day, 'month': f'{day:%B}', 'year': day.year,
            'weekday': f'{day:%A}', 'name': cal.holidays[day], 'motif': motif(cal.holidays[day]),
            'when': when_label((day - today).days), 'note': break_note(cal, day),
        })

    in_year = sorted(d for d in cal.holidays if d.year == year)
    months = []
    for m in range(1, 13):
        months.append({
            'name': f'{date(year, m, 1):%B}', 'current': (year, m) == (today.year, today.month),
            'weeks': [[{'day': d.day, 'date': d, 'holiday': cal.holidays.get(d), 'today': d == today,
                        'sunday': d.weekday() == 6} if d.month == m else None for d in week]
                      for week in Calendar(firstweekday=6).monthdatescalendar(year, m)],
            'holidays': [{'date': d, 'name': cal.holidays[d], 'past': d < today, 'note': break_note(cal, d)}
                         for d in in_year if d.month == m],
        })

    company = CompanySettings.get_settings()
    resp = render(request, 'hr/holiday_page.html', {
        'today': today, 'year': year, 'years': years, 'months': months, 'upcoming': upcoming,
        'next': upcoming[0] if upcoming else None, 'total': len(in_year),
        'left': sum(d >= today for d in in_year), 'company': company,
        'og_image': request.build_absolute_uri('/static/img/holidays-og.jpg'),
    })
    resp['X-Robots-Tag'] = 'noindex, nofollow'
    resp['Cache-Control'] = 'no-cache'
    resp['Content-Security-Policy'] = (
        "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
        "font-src https://fonts.gstatic.com; img-src 'self' data:; connect-src 'none'; form-action 'none'; "
        "frame-ancestors 'none'; base-uri 'none'; object-src 'none'")
    return resp
