"""HR > Holiday Messages: write, share, put on the staff portal, public page."""
from datetime import date

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from employees import holiday_messages as hm
from employees import work_calendar
from employees.models import Employee, Holiday, HolidayMessage, Notification


class HolidayMessageTests(TestCase):
    def setUp(self):
        Holiday.objects.all().delete()
        work_calendar.clear()
        self.client.force_login(User.objects.create_superuser('hm', 'h@example.com', 'pw'))
        self.intern = self.person('hi', 'intern', 'intern')
        self.staff = self.person('hs', 'full_time', 'employee')

    def person(self, name, kind, role):
        return Employee.objects.create(user=User.objects.create_user(name, password='pw'), employee_id=name,
                                       employment_type=kind, role=role)

    def make(self, **kw):
        return HolidayMessage.objects.create(**{'name': 'Christmas', 'start': date(2026, 12, 25), 'end': date(2026, 12, 25),
                                                'title': 'Merry Christmas!', 'message': 'Enjoy', 'theme': 'star', **kw})

    def test_form_is_filled_from_the_holiday_and_saves(self):
        for d, n in ((25, 'First Onam'), (26, 'Thiruvonam'), (27, 'Third Onam')):
            Holiday.objects.create(date=date(2026, 8, d), name=n)
        url = reverse('holiday_message_new')
        r = self.client.get(url + '?date=2026-08-26')
        i = r.context['form'].initial
        self.assertEqual((i['start'].day, i['end'].day, i['title'], i['theme']), (25, 27, 'Happy Onam!', 'flower'))
        r = self.client.post(url, {**i, 'start': '2026-08-25', 'end': '2026-08-27', 'audience': 'all'})
        m = HolidayMessage.objects.get()
        self.assertRedirects(r, reverse('holiday_message_edit', args=[m.pk]))
        r = self.client.post(url, {**i, 'start': '2026-08-25', 'end': '2026-08-20', 'audience': 'all'})
        self.assertEqual((r.status_code, HolidayMessage.objects.count()), (200, 1))

    def test_back_dates_follow_each_groups_weekly_off(self):
        self.assertEqual(hm.back_lines(self.make()), [('Interns are back', 'Monday 28 December'),
                                                     ('Staff are back', 'Saturday 26 December')])
        self.assertEqual(hm.back_lines(self.make(audience='interns')), [('Back at work', 'Monday 28 December')])

    def test_longer_closure_warns_about_days_not_in_the_calendar(self):
        Holiday.objects.create(date=date(2026, 12, 25), name='Christmas')
        m = self.make(end=date(2026, 12, 29))
        self.assertEqual([d.day for d in hm.unmarked_days(m)], [26, 28, 29])  # staff work Saturdays
        m.audience = 'interns'
        self.assertEqual([d.day for d in hm.unmarked_days(m)], [28, 29])
        self.assertContains(self.client.get(reverse('holiday_message_edit', args=[m.pk])), 'Not in the Holiday Calendar yet')
        self.assertContains(self.client.get(reverse('holiday_message_page', args=[m.token])), '5 days holiday')

    def test_public_page_every_theme_and_escaping(self):
        self.client.logout()
        for theme, _ in HolidayMessage.THEMES:
            m = self.make(theme=theme, message='<b>x</b>')
            r = self.client.get(reverse('holiday_message_page', args=[m.token]))
            self.assertContains(r, 'days holiday' if m.days > 1 else 'Holiday:')
            self.assertNotContains(r, '<b>x</b>')
        self.assertEqual(self.client.get('/holidays/m/nope/').status_code, 404)

    def test_send_puts_one_card_on_home_for_the_right_people(self):
        m = self.make(audience='interns')
        for _ in range(2):  # sending again replaces, never doubles
            self.client.post(reverse('holiday_message_send', args=[m.pk]))
        self.assertEqual(list(Notification.objects.values_list('employee', flat=True)), [self.intern.pk])
        self.client.force_login(self.intern.user)
        self.assertContains(self.client.get('/staff/'), f'/holidays/m/{m.token}/')
        self.assertEqual(self.client.get(f'/holidays/m/{m.token}/').status_code, 200)
        self.client.post(reverse('holiday_message_send', args=[m.pk]))
        self.assertEqual(Notification.objects.count(), 1)  # an intern cannot send
        self.assertNotEqual(self.client.get(reverse('holiday_message_list')).status_code, 200)

    def test_delete_takes_it_off_the_portal(self):
        m = self.make()
        self.client.post(reverse('holiday_message_send', args=[m.pk]))
        self.assertEqual(Notification.objects.count(), 2)
        self.client.post(reverse('holiday_message_delete', args=[m.pk]))
        self.assertFalse(HolidayMessage.objects.exists() or Notification.objects.exists())

    def test_list_groups_days_in_a_row(self):
        self.assertEqual(hm.closed_run(date(2026, 8, 26), {date(2026, 8, 25): '', date(2026, 8, 26): ''}),
                         (date(2026, 8, 25), date(2026, 8, 26)))
        self.assertEqual(self.client.get(reverse('holiday_message_list')).status_code, 200)
