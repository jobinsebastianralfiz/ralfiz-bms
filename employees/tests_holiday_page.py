"""Public holiday page /holidays/, and its share box on HR > Calendar."""
from datetime import date
from unittest import mock

from django.contrib.auth.models import User
from django.test import TestCase

from employees import holiday_messages, holiday_page, work_calendar
from employees.models import Employee, Holiday, HolidayMessage


class HolidayPageTests(TestCase):
    def setUp(self):
        Holiday.objects.all().delete()
        work_calendar.clear()
        p = mock.patch.object(holiday_messages.timezone, 'localdate', return_value=date(2026, 12, 22))
        p.start()
        self.addCleanup(p.stop)

    def add(self, *args):
        return Holiday.objects.create(date=date(*args[:3]), name=args[3])

    def test_days_in_a_row_show_together_without_login(self):
        self.add(2026, 11, 8, 'Deepavali')
        self.add(2026, 12, 24, 'Chritmas Holiday')
        self.add(2026, 12, 25, 'Christmas')
        r = self.client.get('/holidays/')
        m = r.context['m']
        self.assertEqual((m.title, m.theme, m.name, [d.day for d in r.context['days']]),
                         ('Merry Christmas!', 'star', 'Christmas', [24, 25]))
        self.assertContains(r, '2 days holiday: 24 and 25 December')
        self.assertContains(r, 'Monday 28 December')
        self.assertIn('noindex', r['X-Robots-Tag'])
        self.assertFalse(HolidayMessage.objects.exists())  # nothing saved by looking
        HolidayMessage.objects.create(name='Christmas', start=date(2026, 12, 24), end=date(2026, 12, 25),
                                      title='Our own words', message='Hi', theme='star')
        self.assertContains(self.client.get('/holidays/'), 'Our own words')

    def test_nothing_marked_and_the_old_year_link(self):
        self.assertContains(self.client.get('/holidays/'), 'The next holiday will be shown here soon')
        self.assertRedirects(self.client.get('/holidays/2026/'), '/holidays/')

    def test_names_are_escaped(self):
        self.add(2026, 12, 25, '</script><b>x</b>')
        self.assertNotContains(self.client.get('/holidays/'), '<b>x</b>')

    def test_motif_and_short_dates(self):
        self.assertEqual([holiday_page.motif(n) for n in ('Christmas', 'Third Onam', 'Good Friday')],
                         ['star', 'flower', 'leaf'])
        dates = lambda a, b: holiday_messages.short_dates(HolidayMessage(start=a, end=b))
        self.assertEqual(dates(date(2026, 8, 25), date(2026, 8, 28)), '25 to 28 August')
        self.assertEqual(dates(date(2026, 12, 25), date(2027, 1, 1)), '25 December to 1 January')

    def test_interns_can_open_it_and_find_it_in_the_portal(self):
        user = User.objects.create_user('hp1', password='pw')
        Employee.objects.create(user=user, employee_id='HP1', employment_type='intern', role='intern')
        self.client.force_login(user)
        self.assertEqual(self.client.get('/holidays/').status_code, 200)
        self.assertContains(self.client.get('/staff/'), 'href="/holidays/"')

    def test_hr_calendar_has_the_share_box(self):
        self.client.force_login(User.objects.create_superuser('hp2', 'a@example.com', 'pw'))
        self.assertEqual(self.client.get('/hr/calendar/').context['holiday_page_whatsapp'], '')
        self.add(2026, 12, 25, 'Christmas')
        r = self.client.get('/hr/calendar/')
        self.assertContains(r, 'http://testserver/holidays/')
        self.assertIn('Christmas', r.context['holiday_page_whatsapp'])
