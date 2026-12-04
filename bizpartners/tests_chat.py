from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import BusinessPartner, PartnerChatMessage, PartnerChatSession


class ChatBase(TestCase):
    def setUp(self):
        self.puser = User.objects.create_user('ahmed', 'a@x.sa', 'pass12345')
        self.partner = BusinessPartner.objects.create(name='Ahmed', company_name='Riyadh Tech', email='a@x.sa', user=self.puser)
        self.other = BusinessPartner.objects.create(name='Other', user=User.objects.create_user('other', 'o@x.sa', 'pass12345'))
        self.staff = User.objects.create_superuser('boss', 'b@x.in', 'pass12345', first_name='Jobin')

    def as_partner(self, user=None):
        self.client.force_login(user or self.puser)

    def as_staff(self):
        self.client.force_login(self.staff)


class SessionModelTests(ChatBase):
    def test_messages_share_a_session_until_it_ends(self):
        a = PartnerChatSession.post(self.partner, self.puser, 'Hi', from_partner=True)
        b = PartnerChatSession.post(self.partner, self.staff, 'Hello', from_partner=False)
        self.assertEqual(a.session_id, b.session_id)
        a.session.end(user=self.staff)
        c = PartnerChatSession.post(self.partner, self.puser, 'Again', from_partner=True)
        self.assertNotEqual(c.session_id, a.session_id)
        self.assertEqual(PartnerChatSession.objects.count(), 2)
        self.assertEqual(PartnerChatSession.objects.get(pk=a.session_id).end_label, 'Ended by Jobin')

    def test_idle_session_closes_itself(self):
        m = PartnerChatSession.post(self.partner, self.puser, 'Hi', from_partner=True)
        s = m.session
        s.last_message_at = timezone.now() - timezone.timedelta(hours=PartnerChatSession.IDLE_HOURS, minutes=1)
        s.save()
        self.assertIsNone(PartnerChatSession.current(self.partner))
        s.refresh_from_db()
        self.assertEqual(s.ended_at, s.last_message_at)
        self.assertIn('no messages', s.end_label)
        self.assertNotEqual(PartnerChatSession.post(self.partner, self.puser, 'Later', True).session_id, s.pk)

    def test_transcript(self):
        PartnerChatSession.post(self.partner, self.puser, 'Need the invoice\nfor May', from_partner=True)
        PartnerChatSession.post(self.partner, self.staff, 'Sent', from_partner=False)
        t = PartnerChatSession.objects.get().transcript()
        self.assertIn('Chat with Riyadh Tech', t)
        self.assertIn('Ahmed:\n    Need the invoice\n    for May', t)
        self.assertIn('Jobin:\n    Sent', t)


class PartnerSideTests(ChatBase):
    def test_partner_chats_ends_and_reads_history(self):
        self.as_partner()
        self.assertContains(self.client.get(reverse('bizpartners_portal:dashboard')), 'Chat with us')
        r = self.client.post(reverse('bizpartners_portal:chat_send'), {'body': 'Salaam'})
        self.assertEqual(r.status_code, 200)
        sid = r.json()['session']
        PartnerChatSession.post(self.partner, self.staff, 'Hi Ahmed', from_partner=False)
        d = self.client.get(reverse('bizpartners_portal:chat_poll')).json()
        self.assertEqual(d['session'], sid)
        self.assertEqual([m['body'] for m in d['messages']], ['Salaam', 'Hi Ahmed'])
        self.assertEqual(d['unread'], 1)
        self.client.get(reverse('bizpartners_portal:chat_poll') + '?open=1')
        self.assertEqual(self.client.get(reverse('bizpartners_portal:chat_poll')).json()['unread'], 0)

        self.client.post(reverse('bizpartners_portal:chat_end'))
        d = self.client.get(reverse('bizpartners_portal:chat_poll')).json()
        self.assertIsNone(d['session'])
        self.assertEqual(d['messages'], [])
        s = PartnerChatSession.objects.get(pk=sid)
        self.assertTrue(s.ended_by_partner)
        self.assertEqual(s.end_label, 'Ended by Ahmed')

        hist = self.client.get(reverse('bizpartners_portal:chat_history'))
        self.assertContains(hist, 'Ended by Ahmed')
        self.assertContains(self.client.get(reverse('bizpartners_portal:chat_session', args=[sid])), 'Hi Ahmed')

    def test_partner_cannot_read_another_partners_session(self):
        m = PartnerChatSession.post(self.other, self.other.user, 'Private', from_partner=True)
        self.as_partner()
        self.assertEqual(self.client.get(reverse('bizpartners_portal:chat_session', args=[m.session_id])).status_code, 404)
        self.assertEqual(self.client.get(reverse('bizpartners_portal:chat_poll')).json()['messages'], [])

    def test_partner_cannot_reach_staff_chat(self):
        self.as_partner()
        r = self.client.get(reverse('bizpartners:chat_logs'))
        self.assertNotEqual(r.status_code, 200)

    def test_empty_message_refused(self):
        self.as_partner()
        self.assertEqual(self.client.post(reverse('bizpartners_portal:chat_send'), {'body': '  '}).status_code, 400)
        self.assertFalse(PartnerChatMessage.objects.exists())


class StaffSideTests(ChatBase):
    def test_inbox_reply_end_and_logs(self):
        PartnerChatSession.post(self.partner, self.puser, 'When is go-live?', from_partner=True)
        self.as_staff()
        alerts = self.client.get(reverse('support_chat:alerts') + '?after=2000-01-01T00:00:00Z').json()
        self.assertEqual(alerts['partner_unread'], 1)
        self.assertIn('Riyadh Tech (partner)', [i['client'] for i in alerts['items']])

        page = self.client.get(reverse('bizpartners:chat'))
        self.assertContains(page, 'Riyadh Tech')
        self.assertContains(page, 'End chat')
        self.client.get(reverse('bizpartners:chat_poll', args=[self.partner.pk]) + '?open=1')
        self.assertEqual(PartnerChatMessage.objects.filter(read_at__isnull=True).count(), 0)
        r = self.client.post(reverse('bizpartners:chat_send', args=[self.partner.pk]), {'body': 'Friday'})
        self.assertEqual(r.status_code, 200)
        self.client.post(reverse('bizpartners:chat_end', args=[self.partner.pk]))
        s = PartnerChatSession.objects.get()
        self.assertEqual(s.end_label, 'Ended by Jobin')

        logs = self.client.get(reverse('bizpartners:chat_logs'))
        self.assertContains(logs, 'Ended by Jobin')
        self.assertContains(self.client.get(reverse('bizpartners:chat_logs') + f'?partner={self.partner.pk}'), 'Riyadh Tech')
        self.assertEqual(self.client.get(reverse('bizpartners:chat_logs') + '?partner=nope').status_code, 404)
        detail = self.client.get(reverse('bizpartners:chat_log', args=[s.pk]))
        self.assertContains(detail, 'When is go-live?')
        self.assertContains(detail, 'Friday')
        dl = self.client.get(reverse('bizpartners:chat_log_download', args=[s.pk]))
        self.assertEqual(dl['Content-Type'], 'text/plain; charset=utf-8')
        self.assertIn(b'Friday', dl.content)

    def test_staff_can_start_a_chat(self):
        self.as_staff()
        self.assertContains(self.client.get(reverse('bizpartners:chat')), 'Start a chat with a partner')
        self.client.post(reverse('bizpartners:chat_send', args=[self.other.pk]), {'body': 'Hi'})
        self.assertFalse(PartnerChatSession.objects.get().started_by_partner)
