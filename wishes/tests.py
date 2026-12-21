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
        self.assertContains(page, 'https://api.whatsapp.com/send?phone=919876543210&amp;text=Dear%20Riya')

    def test_dashboard_quick_send_by_name(self):
        self.client.force_login(self.staff)
        r = self.client.post(reverse('wishes:quick'), {'name': 'Fathima', 'kind': 'staff', 'phone': '98765 43210'},
                             HTTP_X_REQUESTED_WITH='fetch')
        d = r.json()
        link = WishLink.objects.get(name='Fathima')
        self.assertEqual((link.kind, link.wish), ('staff', self.wish))
        self.assertTrue(d['url'].endswith(f'/w/{link.token}/'))
        self.assertTrue(d['wa'].startswith('https://api.whatsapp.com/send?phone=919876543210&text=Dear%20Fathima'))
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
        self.assertIn('https://api.whatsapp.com/send?phone=919847012345&amp;text=Dear%20Mr%20Joseph', page)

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

    def test_staff_list_and_add_all_staff(self):
        from core.models import TeamMember
        from employees.models import Employee
        u = User.objects.create_user('neha', first_name='Neha', last_name='K')
        Employee.objects.create(user=u, employee_id='EMP9', employment_type='permanent', phone='9800011122')
        TeamMember.objects.create(name='Rahul', phone='9800033344')
        TeamMember.objects.create(name='Gone', is_active=False)
        self.client.force_login(self.staff)
        page = self.client.get(reverse('wishes:send', args=[self.wish.pk])).content.decode()
        self.assertIn('<option value="Neha K" data-phone="9800011122">', page)
        self.assertIn('<option value="Rahul"', page)
        self.assertIn('<option value="Gone" data-phone="">former</option>', page)  # people who left can be picked too
        self.assertIn('Add all 2 staff', page)
        self.client.post(reverse('wishes:add_group', args=[self.wish.pk, 'staff']))
        self.client.post(reverse('wishes:add_group', args=[self.wish.pk, 'staff']))  # twice makes no copies
        self.assertEqual(sorted(WishLink.objects.filter(kind='staff').values_list('name', 'phone')),
                         [('Neha K', '9800011122'), ('Rahul', '9800033344')])

    def test_picking_a_client_links_them_and_never_twice(self):
        c = Client.objects.create(name='Ajith Kumar', phone='9895000000')
        self.client.force_login(self.staff)
        self.client.post(reverse('wishes:add', args=[self.wish.pk]), {'name': 'Ajith Kumar', 'kind': 'client', 'client': c.pk})
        self.client.post(reverse('wishes:add', args=[self.wish.pk]), {'name': 'Ajith Kumar', 'kind': 'client', 'client': c.pk})
        self.assertEqual(WishLink.objects.filter(client=c).count(), 1)

    def test_interns_and_project_students_are_their_own_groups(self):
        from employees.models import Employee
        for uname, etype, status in (('anu', 'intern', 'active'), ('basil', 'project', 'active'),
                                     ('chris', 'fulltime', 'active'), ('dev', 'intern', 'inactive')):
            u = User.objects.create_user(uname, first_name=uname.title())
            Employee.objects.create(user=u, employee_id=uname, employment_type=etype, status=status)
        self.client.force_login(self.staff)
        page = self.client.get(reverse('wishes:send', args=[self.wish.pk])).content.decode()
        self.assertIn('Add all 1 interns', page)
        self.assertIn('Add all 1 project students', page)
        self.assertIn('Add all 1 former interns', page)
        for g in ('staff', 'intern', 'student'):
            self.client.post(reverse('wishes:add_group', args=[self.wish.pk, g]))
        self.assertFalse(WishLink.objects.filter(name='Dev').exists())  # former ones only when asked
        self.client.post(reverse('wishes:add_group', args=[self.wish.pk, 'intern']), {'former': '1'})
        self.assertEqual(dict(WishLink.objects.exclude(name='Ajith').values_list('name', 'kind')),
                         {'Anu': 'intern', 'Basil': 'student', 'Chris': 'staff', 'Dev': 'intern'})
        self.assertEqual(self.client.post(reverse('wishes:add_group', args=[self.wish.pk, 'client'])).status_code, 404)
        self.client.logout()
        ip = self.public(WishLink.objects.get(name='Anu').token).content.decode()
        sp = self.public(WishLink.objects.get(name='Basil').token).content.decode()
        self.assertIn('learn, build and grow with us', ip)
        self.assertIn('choosing Ralfiz for your academic project', sp)
        self.assertNotIn("Let's build something", ip + sp)

    def test_people_who_left_get_the_former_message(self):
        from employees.models import Employee
        u = User.objects.create_user('dev', first_name='Dev')
        Employee.objects.create(user=u, employee_id='dev', employment_type='intern', status='inactive')
        self.client.force_login(self.staff)
        self.client.post(reverse('wishes:add_group', args=[self.wish.pk, 'intern']), {'former': '1'})
        self.client.post(reverse('wishes:add', args=[self.wish.pk]), {'name': 'Old Staff', 'kind': 'staff', 'former': '1'})
        self.client.post(reverse('wishes:add', args=[self.wish.pk]), {'name': 'Pal', 'kind': 'friend', 'former': '1'})
        self.assertEqual(dict(WishLink.objects.filter(name__in=['Dev', 'Old Staff', 'Pal']).values_list('name', 'former')),
                         {'Dev': True, 'Old Staff': True, 'Pal': False})  # 'former' only means something for our team
        self.assertIn('Former intern', self.client.get(reverse('wishes:send', args=[self.wish.pk])).content.decode())
        self.client.logout()
        page = self.public(WishLink.objects.get(name='Dev').token).content.decode()
        self.assertIn('a real pleasure to have you with us', page)
        self.assertNotIn('learn, build and grow with us', page)
        self.assertIn('Stay in touch', page)

    def test_whatsapp_button_marks_sent(self):
        self.client.force_login(self.staff)
        d = self.client.post(reverse('wishes:quick'), {'name': 'Riya'}, HTTP_X_REQUESTED_WITH='fetch').json()
        link = WishLink.objects.get(name='Riya')
        self.assertEqual(d['sent_url'], reverse('wishes:link_update', args=[self.wish.pk, link.pk]))
        r = self.client.post(d['sent_url'], {'action': 'sent'}, HTTP_X_REQUESTED_WITH='fetch')
        self.assertEqual(r.json(), {'sent': True, 'opens': 0})
        link.refresh_from_db()
        self.assertIsNotNone(link.sent_at)
        self.assertContains(self.client.get(reverse('wishes:send', args=[self.wish.pk])), 'bg-warning text-dark">Sent<')

    def test_sent_and_not_sent_tabs(self):
        self.client.force_login(self.staff)
        WishLink.objects.create(wish=self.wish, kind='general')
        opened = WishLink.objects.create(wish=self.wish, name='Opened', opens=1)
        send, upd = reverse('wishes:send', args=[self.wish.pk]), reverse('wishes:link_update', args=[self.wish.pk, self.link.pk])
        r = self.client.get(send)
        self.assertEqual((r.context['sent'], r.context['unsent']), (1, 1))  # opened counts as sent, the general link as neither
        self.assertContains(r, f'id="l{opened.pk}" data-state="sent"')
        self.assertContains(r, f'id="l{self.link.pk}" data-state="unsent"')
        self.client.post(upd, {'action': 'sent'})
        self.assertEqual(self.client.get(send).context['unsent'], 0)
        r = self.client.post(upd, {'action': 'unsent'}, HTTP_X_REQUESTED_WITH='fetch')
        self.assertEqual(r.json(), {'sent': False, 'opens': 0})
        self.client.post(upd, {'action': 'sent'})
        self.client.post(upd, {'action': 'new_token'})  # a new link has not been sent to anyone
        self.assertEqual(self.client.get(send).context['unsent'], 1)

    def test_delete_one_card_or_the_whole_greeting(self):
        general = WishLink.objects.create(wish=self.wish, kind='general')
        upd = reverse('wishes:link_update', args=[self.wish.pk, self.link.pk])
        self.client.post(upd, {'action': 'delete'})  # signed out: nothing happens
        self.assertTrue(WishLink.objects.filter(pk=self.link.pk).exists())
        self.client.force_login(self.staff)
        self.client.post(upd, {'action': 'delete'})
        self.client.post(reverse('wishes:link_update', args=[self.wish.pk, general.pk]), {'action': 'delete'})
        self.assertEqual(list(self.wish.links.all()), [general])
        self.assertEqual(self.public().status_code, 404)
        delete = reverse('wishes:delete', args=[self.wish.pk])
        for page in (reverse('wishes:list'), reverse('wishes:send', args=[self.wish.pk])):
            self.assertContains(self.client.get(page), delete)
        self.client.post(delete)
        self.assertFalse(Wish.objects.exists())

    def test_video_button_can_be_switched_off(self):
        self.assertContains(self.public(), 'Watch again')
        self.client.force_login(self.staff)
        edit = reverse('wishes:edit', args=[self.wish.pk])
        form = self.client.get(edit).context['form']
        data = {k: v for k, v in form.initial.items() if v is not None}
        self.client.post(edit, {**data, 'show_video': 'on'})
        self.assertContains(self.public(), 'wish-christmas.mp4')
        data.pop('show_video')
        self.client.post(edit, data)
        self.assertNotContains(self.public(), 'Watch again')
        self.assertNotContains(self.public(), 'wish-christmas.mp4')
