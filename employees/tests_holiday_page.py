"""Public holiday page /holidays/, and its share box on HR > Calendar."""
from datetime import date
from unittest import mock

from django.contrib.auth.models import User
from django.test import TestCase

from employees import holiday_page, work_calendar
from employees.models import Employee, Holiday


class HolidayPageTests(TestCase):
    def setUp(self):
        Holiday.objects.all().delete()
        work_calendar.clear()
        p = mock.patch.object(holiday_page.timezone, 'localdate', return_value=date(2026, 12, 22))
        p.start()
        self.addCleanup(p.stop)

    def add(self, *args):
        return Holiday.objects.create(date=date(*args[:3]), name=args[3])

    def test_opens_without_login_on_the_next_holiday(self):
        self.add(2026, 12, 25, 'Christmas')
        self.add(2026, 11, 8, 'Deepavali')
        r = self.client.get('/holidays/')
        self.assertEqual(r.status_code, 200)
        self.assertEqual((r.context['next']['name'], r.context['next']['when']), ('Christmas', '3 days to go'))
        self.assertEqual((r.context['total'], r.context['left']), (2, 1))
        self.assertIn('noindex', r['X-Robots-Tag'])
        # Friday: interns are off Saturday and Sunday too, staff only Sunday
        self.assertEqual(r.context['next']['note'], '3 days off in a row for interns')

    def test_empty_calendar_and_next_year(self):
        r = self.client.get('/holidays/')
        self.assertContains(r, 'No more holidays marked yet')
        self.assertEqual(r.context['years'], [2026])
        self.add(2027, 1, 26, 'Republic Day')
        r = self.client.get('/holidays/')
        self.assertEqual(r.context['years'], [2026, 2027])
        self.assertEqual(r.context['next']['name'], 'Republic Day')
        self.assertContains(self.client.get('/holidays/2027/'), 'Holidays in 2027')
        self.assertEqual(self.client.get('/holidays/2035/').status_code, 404)

    def test_names_are_escaped(self):
        self.add(2026, 12, 25, '</script><b>x</b>')
        self.assertNotContains(self.client.get('/holidays/'), '<b>x</b>')

    def test_when_label_and_motif(self):
        self.assertEqual([holiday_page.when_label(n) for n in (0, 1, 2)], ['Today', 'Tomorrow', '2 days to go'])
        self.assertEqual([holiday_page.motif(n) for n in ('Christmas', 'Third Onam', 'Good Friday')],
                         ['star', 'flower', 'leaf'])

    def test_interns_can_open_it_and_find_it_in_the_portal(self):
        user = User.objects.create_user('hp1', password='pw')
        Employee.objects.create(user=user, employee_id='HP1', employment_type='intern', role='intern')
        self.client.force_login(user)
        self.assertEqual(self.client.get('/holidays/').status_code, 200)
        self.assertContains(self.client.get('/staff/'), 'href="/holidays/"')

    def test_hr_calendar_has_the_share_box(self):
        self.add(2026, 12, 25, 'Christmas')
        self.client.force_login(User.objects.create_superuser('hp2', 'a@example.com', 'pw'))
        r = self.client.get('/hr/calendar/')
        self.assertContains(r, 'http://testserver/holidays/')
        self.assertIn('Christmas', r.context['holiday_page_whatsapp'])
