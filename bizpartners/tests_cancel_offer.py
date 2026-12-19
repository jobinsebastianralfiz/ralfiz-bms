import json
from decimal import Decimal as D
from types import SimpleNamespace
from unittest import mock

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import BusinessPartner, JointIssue, JointProject, JointUpdate


def fake_reply(payload, stop='end_turn'):
    return SimpleNamespace(stop_reason=stop, content=[SimpleNamespace(type='text', text=json.dumps(payload))])


@override_settings(CACHES={'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}})
class CancelMessageAndOffer(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user('ahmed', password='pass12345')
        self.partner = BusinessPartner.objects.create(name='Ahmed', company_name='Riyadh Tech', user=self.user)
        self.p = JointProject.objects.create(partner=self.partner, title='Nous', status='in_progress', progress=60,
                                             deal_type='fixed', contract_value=D('2900'))
        self.staff = User.objects.create_superuser('boss', 'b@x.in', 'pass12345')
        self.client.force_login(self.staff)
        self.partner_client = self.client_class()
        self.partner_client.force_login(self.user)

    def edit(self, **extra):
        data = {'title': 'Nous', 'status': 'cancelled', 'progress': '60', 'deal_type': 'fixed',
                'contract_value': '2900', 'partner_share_percent': '50', 'amc_cycle': 'yearly',
                'server_cycle': 'yearly', 'cancel_note': JointProject.DEFAULT_CANCEL_NOTE, **extra}
        r = self.client.post(reverse('bizpartners:project_edit', args=[self.p.pk]), data)
        self.p.refresh_from_db()
        return r

    def portal(self):
        return self.partner_client.get(reverse('bizpartners_portal:project', args=[self.p.pk]))

    def offer(self, amount, note=''):
        return self.partner_client.post(reverse('bizpartners_portal:project_offer', args=[self.p.pk]),
                                        {'amount': amount, 'note': note})

    def test_edit_page_shows_standard_message_and_claude_button(self):
        r = self.client.get(reverse('bizpartners:project_edit', args=[self.p.pk]))
        self.assertContains(r, 'Our message to the partner')
        self.assertContains(r, 'truly disappointed')
        self.assertContains(r, 'Draft with Claude')
        self.assertContains(r, 'Ask the partner what amount they can offer')

    def test_unchanged_standard_message_is_stored_blank_and_own_words_kept(self):
        self.edit()
        self.assertEqual(self.p.cancel_note, '')
        self.assertContains(self.portal(), 'truly disappointed')
        self.edit(cancel_note='Sorry to see this one stop.\n\nThe code stays safe with us.')
        self.assertContains(self.portal(), 'Sorry to see this one stop.')
        self.assertNotContains(self.portal(), 'truly disappointed')

    @mock.patch('bizpartners.cancel_ai._client')
    def test_claude_drafts_both_texts_and_saves_nothing(self, client):
        JointIssue.add_many(self.p, [{'title': 'Login screen'}])
        JointIssue.objects.update(is_done=True)
        client.return_value.beta.messages.create.return_value = fake_reply(
            {'reason': 'The original amount was SAR 2,900.00; SAR 1,200.00 covers the work done.',
             'note': 'We are disappointed...'})
        r = self.client.post(reverse('bizpartners:project_cancel_ai', args=[self.p.pk]),
                             {'contract_value': '2900', 'cancel_amount': '1200', 'notes': 'login done', 'ask_offer': '1'})
        self.assertEqual(r.status_code, 200)
        self.assertIn('SAR 1,200.00', r.json()['reason'])
        content = client.return_value.beta.messages.create.call_args.kwargs['messages'][0]['content']
        for text in ('Original amount for Ralfiz: SAR 2,900.00', 'Amount charged now for the work done: SAR 1,200.00',
                     '- Login screen', '<notes>\nlogin done', 'Invite the partner to offer an amount: yes'):
            self.assertIn(text, content)
        self.p.refresh_from_db()
        self.assertEqual((self.p.cancel_reason, self.p.cancel_note), ('', ''))

    def test_claude_error_comes_back_in_plain_words(self):
        from .cancel_ai import CancelAIError
        with mock.patch('bizpartners.cancel_ai._client', side_effect=CancelAIError('AI drafting needs a Claude API key.')):
            r = self.client.post(reverse('bizpartners:project_cancel_ai', args=[self.p.pk]), {'cancel_amount': ''})
        self.assertEqual((r.status_code, r.json()['detail']), (400, 'AI drafting needs a Claude API key.'))

    def test_partner_offers_an_amount_and_staff_see_it(self):
        self.edit()
        self.assertNotContains(self.portal(), 'What amount can you offer')
        self.assertEqual(self.offer('1000').status_code, 302)
        self.p.refresh_from_db()
        self.assertIsNone(self.p.offer_amount)  # not asked: refused

        self.edit(ask_offer='on')
        self.assertContains(self.portal(), 'What amount can you offer for the work done?')
        self.offer('5000')
        self.p.refresh_from_db()
        self.assertIsNone(self.p.offer_amount)  # more than the original
        self.offer('1,000', note='Client paid us little.')
        self.p.refresh_from_db()
        self.assertEqual((self.p.offer_amount, self.p.offer_note), (D('1000.00'), 'Client paid us little.'))
        self.assertTrue(JointUpdate.objects.filter(project=self.p, from_partner=True, message__contains='SAR 1,000.00').exists())
        self.assertContains(self.portal(), 'You offered SAR 1,000.00')
        self.assertEqual(self.p.money()['fixed_due'], D('0'))  # an offer alone charges nothing

        edit_page = self.client.get(reverse('bizpartners:project_edit', args=[self.p.pk]))
        self.assertContains(edit_page, 'Riyadh Tech offered SAR 1,000.00')
        self.assertContains(edit_page, 'Use this amount')
        self.assertContains(self.client.get(reverse('bizpartners:project', args=[self.p.pk])), 'They offered SAR 1,000.00')

        self.edit(ask_offer='on', cancel_amount='1000')  # staff agree it
        self.assertEqual(self.p.money()['fixed_due'], D('1000'))

    def test_reopening_the_project_stops_asking(self):
        self.edit(ask_offer='on')
        self.edit(status='in_progress', ask_offer='on')
        self.assertFalse(self.p.ask_offer)

    def test_agreed_offer_replaces_the_form(self):
        self.edit(ask_offer='on')
        self.offer('1000')
        self.edit(ask_offer='on', cancel_amount='1000')
        page = self.portal()
        self.assertContains(page, 'Agreed: SAR 1,000.00 for the work done')
        self.assertNotContains(page, 'Update my offer')

    def test_dashboard_shows_the_cancelled_card_and_offer_box(self):
        dash = reverse('bizpartners_portal:dashboard')
        self.assertNotContains(self.partner_client.get(dash), 'Your client cancelled this project')
        self.edit(ask_offer='on')
        page = self.partner_client.get(dash)
        self.assertContains(page, 'Your client cancelled this project')
        self.assertContains(page, 'truly disappointed')
        self.assertContains(page, 'What amount can you offer for the work done?')
        r = self.partner_client.post(reverse('bizpartners_portal:project_offer', args=[self.p.pk]),
                                     {'amount': '900', 'next': 'dashboard'})
        self.assertEqual(r.url, f'{dash}#cancel-offer-{self.p.pk}')
        self.assertContains(self.partner_client.get(dash), 'You offered SAR 900.00')

    def test_dashboard_banner_text_follows_the_offer(self):
        dash = reverse('bizpartners_portal:dashboard')
        self.edit(ask_offer='on')
        page = self.partner_client.get(dash)
        self.assertContains(page, 'Nous was cancelled by your client')
        self.assertContains(page, 'Please tell us what amount you can offer')
        self.assertContains(page, 'View &amp; offer')
        self.offer('900')
        self.assertContains(self.partner_client.get(dash), 'You offered SAR 900.00. We will confirm')
