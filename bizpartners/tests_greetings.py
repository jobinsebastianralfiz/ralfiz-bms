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
            'starts_on': today.isoformat(), 'ends_on': today.isoformat(), 'is_active': 'on', 'show_to_partners': 'on'})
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


import io
import os
import tempfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from PIL import Image


def _png(name='santa.png', size=(200, 260)):
    buf = io.BytesIO()
    Image.new('RGBA', size, (0, 0, 0, 0)).save(buf, 'PNG')
    return SimpleUploadedFile(name, buf.getvalue(), content_type='image/png')


@override_settings(MEDIA_ROOT=tempfile.mkdtemp())
class GreetingPictures(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user('boss', password='x', is_staff=True, is_superuser=True)
        self.user = User.objects.create_user('ahmed', 'a@x.sa', 'pass12345')
        BusinessPartner.objects.create(name='Ahmed Ali', country='Saudi Arabia', user=self.user)
        self.today = timezone.localdate().isoformat()

    def post(self, url, **extra):
        data = {'title': 'Merry Christmas', 'message': 'Hi.', 'style': 'christmas', 'countries': '',
                'starts_on': self.today, 'ends_on': self.today, 'is_active': 'on', 'show_to_partners': 'on'}
        data.update(extra)
        return self.client.post(url, data)

    def test_upload_shows_on_dashboard_and_replacing_or_deleting_removes_the_file(self):
        self.client.force_login(self.staff)
        self.post(reverse('bizpartners:greeting_create'), image=_png())
        g = SeasonGreeting.objects.get()
        first = g.image.path
        self.assertTrue(os.path.exists(first))
        self.client.force_login(self.user)
        r = self.client.get(reverse('bizpartners_portal:dashboard'))
        self.assertContains(r, 'has-img')
        self.assertContains(r, g.image.url)
        self.client.force_login(self.staff)
        self.post(reverse('bizpartners:greeting_edit', args=[g.pk]), image=_png('lantern.png'))
        g.refresh_from_db()
        self.assertFalse(os.path.exists(first))
        second = g.image.path
        self.client.post(reverse('bizpartners:greeting_delete', args=[g.pk]))
        self.assertFalse(os.path.exists(second))

    def test_big_or_wrong_files_refused(self):
        self.client.force_login(self.staff)
        big = SimpleUploadedFile('big.png', b'x' * (4 * 1024 * 1024 + 1), content_type='image/png')
        r = self.post(reverse('bizpartners:greeting_create'), image=big)
        self.assertEqual(r.status_code, 200)
        self.assertFalse(SeasonGreeting.objects.exists())
        r = self.post(reverse('bizpartners:greeting_create'), image=SimpleUploadedFile('x.txt', b'hello', content_type='text/plain'))
        self.assertEqual(r.status_code, 200)
        self.assertFalse(SeasonGreeting.objects.exists())


LOTTIE = b'{"v":"5.7.4","fr":30,"ip":0,"op":60,"w":200,"h":200,"layers":[]}'


@override_settings(MEDIA_ROOT=tempfile.mkdtemp())
class GreetingEffects(GreetingPictures):
    def test_effect_motion_and_lottie_reach_the_dashboard(self):
        self.client.force_login(self.staff)
        self.post(reverse('bizpartners:greeting_create'), effect='snow', motion='sway', image=_png(),
                  animation=SimpleUploadedFile('star.json', LOTTIE, content_type='application/json'), animation_place='side')
        g = SeasonGreeting.objects.get()
        self.assertEqual((g.effect, g.motion, g.animation_place), ('snow', 'sway', 'side'))
        self.client.force_login(self.user)
        r = self.client.get(reverse('bizpartners_portal:dashboard'))
        self.assertContains(r, 'data-effect="snow"')
        self.assertContains(r, 'sg-img m-sway')
        self.assertContains(r, 'class="sg-lottie side" data-src="%s"' % g.animation.url)
        self.assertContains(r, 'has-two')
        self.assertContains(r, 'season-effects.js')
        anim = g.animation.path
        self.client.force_login(self.staff)
        self.client.post(reverse('bizpartners:greeting_delete', args=[g.pk]))
        self.assertFalse(os.path.exists(anim))

    def test_bad_lottie_files_refused(self):
        self.client.force_login(self.staff)
        bad = [SimpleUploadedFile('x.json', b'not json', content_type='application/json'),
               SimpleUploadedFile('x.json', b'{"hello": 1}', content_type='application/json'),
               SimpleUploadedFile('x.gif', LOTTIE, content_type='application/json'),
               SimpleUploadedFile('x.json', b'{"v":"5","w":1,"h":1,"layers":[],"assets":[{"p":"https://evil.example/a.png"}]}',
                                  content_type='application/json')]
        for f in bad:
            r = self.post(reverse('bizpartners:greeting_create'), animation=f)
            self.assertEqual(r.status_code, 200, f.name)
        self.assertFalse(SeasonGreeting.objects.exists())


class StaffGreetings(TestCase):
    """A greeting ticked for interns and employees shows on their staff-portal Home."""

    def setUp(self):
        from employees.models import Employee
        user = User.objects.create_user('asha', first_name='Asha', password='pw-123456')
        self.emp = Employee.objects.create(user=user, employee_id='EMP906', employment_type='intern',
                                           role='intern', phone='9876543211', status='active')
        self.partner_user = User.objects.create_user('ahmed', 'a@x.sa', 'pass12345')
        self.partner = BusinessPartner.objects.create(name='Ahmed Ali', company_name='Riyadh Tech', country='KSA',
                                                      user=self.partner_user)

    def test_only_staff_ticked_greetings_reach_staff(self):
        _g(title='Happy Founding Day', countries='Saudi Arabia')            # partners only (default)
        self.assertIsNone(SeasonGreeting.for_staff())
        xmas = _g(title='Merry Christmas', show_to_staff=True)
        self.assertEqual(SeasonGreeting.for_staff(), xmas)
        self.client.force_login(self.emp.user)
        r = self.client.get(reverse('staff:dashboard'))
        self.assertContains(r, 'Merry Christmas')
        self.assertContains(r, 'Dear Asha,')
        self.assertContains(r, 'season-greeting.css')
        self.assertNotContains(r, 'Happy Founding Day')

    def test_staff_only_greeting_skips_partners(self):
        g = _g(title='Happy Onam', style='onam', show_to_staff=True, show_to_partners=False)
        self.assertIsNone(SeasonGreeting.for_partner(self.partner))
        self.assertEqual(g.partners(), [])
        self.assertEqual(SeasonGreeting.for_staff(), g)

    def test_form_needs_an_audience_and_saves_staff_tick(self):
        staff = User.objects.create_superuser('boss', 'b@x.in', 'pw-123456')
        self.client.force_login(staff)
        today = timezone.localdate()
        data = {'title': 'Merry Christmas', 'message': 'Hi', 'style': 'christmas', 'countries': '',
                'starts_on': today.isoformat(), 'ends_on': today.isoformat(), 'is_active': 'on'}
        r = self.client.post(reverse('bizpartners:greeting_create'), data)
        self.assertContains(r, 'Tick who sees it')
        self.assertFalse(SeasonGreeting.objects.exists())
        r = self.client.post(reverse('bizpartners:greeting_create'), {**data, 'show_to_staff': 'on'})
        self.assertEqual(r.status_code, 302)
        g = SeasonGreeting.objects.get()
        self.assertTrue(g.show_to_staff)
        self.assertFalse(g.show_to_partners)
        self.client.get(r['Location'])
        page = self.client.get(reverse('bizpartners:greetings'))
        self.assertContains(page, 'interns and employees (1)')
