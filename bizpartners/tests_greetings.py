import datetime as dt

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import BusinessPartner, SeasonGreeting, country_key


def _g(**kw):
    today = timezone.localdate()
    data = {'title': 'Merry Christmas', 'message': 'Warm wishes.', 'style': 'christmas',
            'starts_on': today - dt.timedelta(days=1), 'ends_on': today + dt.timedelta(days=1)}
    data.update(kw)
    return SeasonGreeting.objects.create(**data)


class Greetings(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('ahmed', 'a@x.sa', 'pass12345')
        self.saudi = BusinessPartner.objects.create(name='Ahmed Ali', company_name='Riyadh Tech', country='KSA', user=self.user)
        self.uk = BusinessPartner.objects.create(name='Jyothis', company_name='UK Co', country='United Kingdom')

    def test_country_names_match_loosely(self):
        self.assertEqual(country_key(' Saudi  Arabia '), 'saudi arabia')
        self.assertEqual(country_key('KSA'), 'saudi arabia')
        self.assertEqual(country_key('UK'), country_key('England'))
        g = _g(countries='Saudi Arabia, UAE')
        self.assertTrue(g.matches('ksa'))
        self.assertTrue(g.matches('Dubai'))
        self.assertFalse(g.matches('United Kingdom'))
        self.assertEqual(g.partners(), [self.saudi])

    def test_own_country_wins_over_everyone_and_dates_count(self):
        everyone = _g(title='Merry Christmas')
        saudi = _g(title='Happy Founding Day', style='national', countries='Saudi Arabia')
        self.assertEqual(SeasonGreeting.for_partner(self.saudi), saudi)
        self.assertEqual(SeasonGreeting.for_partner(self.uk), everyone)
        saudi.is_active = False
        saudi.save()
        self.assertEqual(SeasonGreeting.for_partner(self.saudi), everyone)
        today = timezone.localdate()
        everyone.ends_on = today - dt.timedelta(days=1)
        everyone.starts_on = today - dt.timedelta(days=3)
        everyone.save()
        self.assertIsNone(SeasonGreeting.for_partner(self.uk))
        self.assertEqual(everyone.state(), 'ended')

    def test_dashboard_shows_greeting_with_first_name(self):
        _g(title='Eid Mubarak', style='eid', countries='Saudi Arabia', message='Blessed Eid to you.')
        _g(title='UK only', countries='UK', message='Not for Ahmed.')
        self.client.force_login(self.user)
        r = self.client.get(reverse('bizpartners_portal:dashboard'))
        self.assertContains(r, 'Eid Mubarak')
        self.assertContains(r, 'Dear Ahmed,')
        self.assertContains(r, 'class="sg eid"')
        self.assertNotContains(r, 'Not for Ahmed.')

    def test_staff_add_edit_delete_and_partners_cannot(self):
        self.client.force_login(self.user)
        self.assertNotEqual(self.client.get(reverse('bizpartners:greetings')).status_code, 200)
        staff = User.objects.create_user('boss', password='x', is_staff=True, is_superuser=True)
        self.client.force_login(staff)
        today = timezone.localdate()
        r = self.client.post(reverse('bizpartners:greeting_create'), {
            'title': 'Happy National Day', 'message': 'Proud day.', 'style': 'national', 'countries': 'Saudi Arabia',
            'starts_on': today.isoformat(), 'ends_on': today.isoformat(), 'is_active': 'on'})
        self.assertRedirects(r, reverse('bizpartners:greetings'), fetch_redirect_response=False)
        g = SeasonGreeting.objects.get()
        r = self.client.get(reverse('bizpartners:greetings'))
        self.assertContains(r, 'Showing now')
        self.assertContains(r, 'reaches 1 partner')
        r = self.client.post(reverse('bizpartners:greeting_edit', args=[g.pk]), {
            'title': 'X', 'message': 'Y', 'style': 'general', 'countries': '',
            'starts_on': today.isoformat(), 'ends_on': (today - dt.timedelta(days=1)).isoformat()})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'on or after the first day')
        self.client.post(reverse('bizpartners:greeting_delete', args=[g.pk]))
        self.assertFalse(SeasonGreeting.objects.exists())
        self.assertEqual(self.client.get(reverse('bizpartners:greeting_create')).status_code, 200)
