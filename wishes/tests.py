from datetime import date, timedelta

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from core.models import Client

from .models import Wish, WishLink


class WishTests(TestCase):
    def setUp(self):
        cache.clear()
        self.staff = User.objects.create_superuser('boss', 'b@x.in', 'pass12345')
        self.wish = Wish.objects.create(ends_on=timezone.localdate() + timedelta(days=20))
        self.link = WishLink.objects.create(wish=self.wish, name='Ajith', kind='client')

    def public(self, token=None):
        return self.client.get(reverse('wishes:public', args=[token or self.link.token]))

    def test_public_card_is_private_and_counts_opens(self):
        r = self.public()
        self.assertContains(r, 'Dear Ajith,')
        self.assertContains(r, 'Merry Christmas')
        self.assertEqual(r['X-Robots-Tag'], 'noindex, nofollow, noarchive')
        self.assertEqual(r['Referrer-Policy'], 'no-referrer')
        self.assertIn('no-store', r['Cache-Control'])
        self.public()
        self.link.refresh_from_db()
        self.assertEqual(self.link.opens, 2)
        self.assertIsNotNone(self.link.first_opened_at)

    def test_wrong_or_short_tokens_404(self):
        self.assertEqual(len(self.link.token), 12)
        self.assertEqual(self.public('x' * 24).status_code, 404)
        self.assertEqual(self.public(self.link.token[:10]).status_code, 404)

    def test_staff_preview_is_not_counted(self):
        self.client.force_login(self.staff)
        self.public()
        self.link.refresh_from_db()
        self.assertEqual(self.link.opens, 0)

    def test_new_token_kills_the_old_link(self):
        old = self.link.token
        self.client.force_login(self.staff)
        self.client.post(reverse('wishes:link_update', args=[self.wish.pk, self.link.pk]), {'action': 'new_token'})
        self.client.logout()
        self.assertEqual(self.public(old).status_code, 404)
        self.link.refresh_from_db()
        self.assertEqual(self.public().status_code, 200)

    def test_after_the_season_shows_thanks(self):
        self.wish.ends_on = timezone.localdate() - timedelta(days=1)
        self.wish.save()
        self.assertContains(self.public(), 'The season has passed')

    def test_contact_box_shows_our_details(self):
        from core.models import CompanySettings
        c = CompanySettings.get_settings()
        c.phone, c.email = '9895663498', 'info@ralfiz.com'
        c.save()
        r = self.public()
        for text in ('+91 98956 63498', 'info@ralfiz.com', 'ralfiz.com', 'https://wa.me/919895663498'):
            self.assertContains(r, text)

    def test_make_links_for_every_active_client_once(self):
        Client.objects.create(name='Riya', email='r@x.in', whatsapp='9876543210')
        Client.objects.create(name='Old', email='o@x.in', is_active=False)
        self.client.force_login(self.staff)
        url = reverse('wishes:make_links', args=[self.wish.pk])
        self.client.post(url)
        self.client.post(url)
        self.assertEqual(self.wish.links.filter(kind='client', client__isnull=False).count(), 1)
        page = self.client.get(reverse('wishes:send', args=[self.wish.pk]))
        self.assertContains(page, 'https://wa.me/919876543210?text=Dear%20Riya')

    def test_dashboard_quick_send_by_name(self):
        self.client.force_login(self.staff)
        r = self.client.post(reverse('wishes:quick'), {'name': 'Fathima', 'kind': 'staff', 'phone': '98765 43210'},
                             HTTP_X_REQUESTED_WITH='fetch')
        d = r.json()
        link = WishLink.objects.get(name='Fathima')
        self.assertEqual((link.kind, link.wish), ('staff', self.wish))
        self.assertTrue(d['url'].endswith(f'/w/{link.token}/'))
        self.assertTrue(d['wa'].startswith('https://wa.me/919876543210?text=Dear%20Fathima'))
        self.assertEqual(self.client.post(reverse('wishes:quick'), {'name': ''}, HTTP_X_REQUESTED_WITH='fetch').status_code, 400)

    def test_public_page_open_to_signed_out_visitors_only_staff_pages_need_login(self):
        self.assertEqual(self.public().status_code, 200)
        self.assertEqual(self.client.get(reverse('wishes:send', args=[self.wish.pk])).status_code, 302)

    def test_add_anyone_by_name_from_the_send_page(self):
        """Someone not in our client list (a well-wisher) gets their own card, listed by name."""
        self.client.force_login(self.staff)
        r = self.client.post(reverse('wishes:add', args=[self.wish.pk]), {'name': 'Mr Joseph', 'kind': 'friend', 'phone': '9847012345'})
        link = WishLink.objects.get(name='Mr Joseph')
        self.assertIsNone(link.client)
        self.assertRedirects(r, reverse('wishes:send', args=[self.wish.pk]) + f'#l{link.pk}', fetch_redirect_response=False)
        page = self.client.get(reverse('wishes:send', args=[self.wish.pk])).content.decode()
        self.assertIn('Add a person', page)
        self.assertIn('<strong>Mr Joseph</strong>', page)
        self.assertIn('Friend / well-wisher', page)
        self.assertIn('https://wa.me/919847012345?text=Dear%20Mr%20Joseph', page)

    def test_old_long_links_still_open(self):
        old = WishLink.objects.create(wish=self.wish, name='Old', token='A' * 24)
        self.assertEqual(self.client.get(f'/wish/{old.token}/').status_code, 200)

    def test_guessing_codes_gets_shut_out(self):
        for _ in range(30):
            self.public('z' * 12)
        self.assertEqual(self.public('z' * 12).status_code, 429)
        self.assertEqual(self.public().status_code, 429)  # even a real code, from that address, for an hour

    def test_card_page_is_locked_down(self):
        r = self.public()
        csp = r['Content-Security-Policy']
        for rule in ("connect-src 'none'", "form-action 'none'", "frame-ancestors 'none'", "default-src 'self'"):
            self.assertIn(rule, csp)
        self.assertEqual(r['X-Frame-Options'], 'DENY')
        self.assertNotIn('sessionid', r.cookies)  # opening a card never starts a session
        self.assertEqual(self.client.get(reverse('wishes:send', args=[self.wish.pk])).status_code, 302)  # nothing else opens

    def test_friends_and_staff_get_their_own_message(self):
        friend = WishLink.objects.create(wish=self.wish, name='Joseph', kind='friend')
        staff = WishLink.objects.create(wish=self.wish, name='Fathima', kind='staff')
        client_page = self.public().content.decode()
        friend_page = self.public(friend.token).content.decode()
        staff_page = self.public(staff.token).content.decode()
        self.assertIn('trusting us with your work', client_page)
        self.assertIn('warm part of our journey', friend_page)
        self.assertNotIn('your work this year', friend_page)
        self.assertIn("Let's catch up", friend_page)
        self.assertIn('proud to have you on the team', staff_page)
        self.assertNotIn("Let's build something", staff_page)
        self.wish.message_friend = ''
        self.wish.save()
        self.assertIn('trusting us with your work', self.public(friend.token).content.decode())
