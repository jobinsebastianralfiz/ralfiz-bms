"""Public holiday page at /holidays/: anyone with the link can open it without signing in.
A festive page for the next holiday HR marked in HR > Calendar, all its days together
(see employees.holiday_messages). It shows dates and names only, no people."""
from urllib.parse import quote

from django.shortcuts import redirect
from django.urls import reverse

from .holiday_message_models import HolidayMessage

# Which picture goes with a holiday: first match wins, anything else gets the backwaters.
MOTIFS = (
    ('star', ('christmas', 'chritmas', 'xmas')),
    ('moon', ('ramzan', 'fitr', 'bakrid', 'adha', 'muharram', 'milad', 'eid')),
    ('wheel', ('republic', 'independence', 'gandhi', 'ambedkar')),
    ('flower', ('onam', 'vishu', 'pookalam')),
    ('lamp', ('deepavali', 'diwali', 'navami', 'dasami', 'dussehra', 'sivarathri', 'shivaratri',
              'krishna', 'janmashtami', 'vavu', 'pooja', 'puja')),
)


def motif(name):
    low = name.lower()
    return next((kind for kind, words in MOTIFS if any(w in low for w in words)), 'leaf')


def share_context(request):
    """The holiday page box on HR > Calendar."""
    from .holiday_messages import message_text, next_break
    url = request.build_absolute_uri(reverse('holiday_page'))
    m = next_break()
    return {'holiday_page_url': url, 'holiday_next': m,
            'holiday_page_whatsapp': 'https://api.whatsapp.com/send?text=' + quote(message_text(m, url)) if m else ''}


def holiday_page(request):
    from .holiday_messages import festive_page, next_break
    return festive_page(request, next_break() or HolidayMessage(
        title='Holidays', message='The next holiday will be shown here soon.', theme='leaf'))


def old_year_page(request, year):
    """The year calendar that was here for a day; links already shared still work."""
    return redirect('holiday_page')
