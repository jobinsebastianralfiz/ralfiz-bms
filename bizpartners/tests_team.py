from decimal import Decimal as D

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from cards.models import DigitalCard, partner_referral_card
from .models import (BusinessPartner, JointCredential, JointIssue, JointPayment, JointProject, PartnerChatSession,
                     PartnerTeamMember)


class TeamBase(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user('ahmed', 'a@x.sa', 'pass12345')
        self.partner = BusinessPartner.objects.create(name='Ahmed', company_name='Riyadh Tech', email='a@x.sa', user=self.owner)
        self.mine = JointProject.objects.create(partner=self.partner, title='ERP', contract_value=D('1000'), status='in_progress')
        self.other = JointProject.objects.create(partner=self.partner, title='Secret Shop', contract_value=D('500'), status='in_progress')
        JointPayment.objects.create(project=self.mine, kind='partner_to_ralfiz', amount=D('250'))
        JointCredential.objects.create(project=self.mine, name='cPanel', username='root', password='hunter2-secret')
        JointIssue.add_many(self.mine, [{'title': 'Fix login page'}])
        JointIssue.add_many(self.other, [{'title': 'Hidden issue'}])

    def add_member(self, **kw):
        self.client.force_login(self.owner)
        data = {'name': 'Sara Khan', 'role': 'Project manager', 'email': 'sara@x.sa', 'phone': '', 'username': '',
                'password': 'Str0ng-pass-99', 'projects': [str(self.mine.pk)]}
        data.update(kw)
        r = self.client.post(reverse('bizpartners_portal:team_create'), data)
        self.client.logout()
        return r


class OwnerManagesTeam(TeamBase):
    def test_owner_adds_member_who_signs_in_with_email(self):
        r = self.add_member()
        self.assertRedirects(r, reverse('bizpartners_portal:team'), fetch_redirect_response=False)
        m = PartnerTeamMember.objects.get()
        self.assertEqual(m.user.username, 'sara@x.sa')
        self.assertEqual(m.user.first_name, 'Sara')
        self.assertFalse(m.user.is_staff)
        r = self.client.post(reverse('bizpartners_portal:login'), {'username': 'sara@x.sa', 'password': 'Str0ng-pass-99'})
        self.assertRedirects(r, reverse('bizpartners_portal:dashboard'), fetch_redirect_response=False)

    def test_weak_password_and_taken_username_refused(self):
        self.add_member(password='123')
        self.assertFalse(PartnerTeamMember.objects.exists())
        self.add_member(username='ahmed')
        self.assertFalse(PartnerTeamMember.objects.exists())

    def test_cannot_tick_another_partners_project(self):
        theirs = JointProject.objects.create(partner=BusinessPartner.objects.create(name='X'), title='Theirs', contract_value=1)
        self.add_member(projects=[str(theirs.pk)])
        self.assertFalse(PartnerTeamMember.objects.exists())

    def test_switch_off_blocks_sign_in(self):
        self.add_member()
        m = PartnerTeamMember.objects.get()
        self.client.force_login(self.owner)
        self.client.post(reverse('bizpartners_portal:team_toggle', args=[m.pk]))
        self.client.logout()
        self.assertFalse(self.client.login(username='sara@x.sa', password='Str0ng-pass-99'))

    def test_remove_keeps_their_messages(self):
        self.add_member()
        m = PartnerTeamMember.objects.get()
        PartnerChatSession.post(self.partner, m.user, 'Hello from Sara', True)
        self.client.force_login(self.owner)
        self.client.post(reverse('bizpartners_portal:team_remove', args=[m.pk]))
        self.assertFalse(PartnerTeamMember.objects.exists())
        self.assertFalse(User.objects.filter(username='sara@x.sa').exists())
        self.assertEqual(PartnerChatSession.objects.get().messages.get().body, 'Hello from Sara')


class MemberSeesOnlyTheirProjects(TeamBase):
    def setUp(self):
        super().setUp()
        self.add_member()
        self.member = PartnerTeamMember.objects.get()
        self.client.force_login(self.member.user)

    def test_dashboard_and_list_show_only_ticked_projects_and_no_money(self):
        page = self.client.get(reverse('bizpartners_portal:dashboard'))
        self.assertContains(page, 'ERP')
        self.assertNotContains(page, 'Secret Shop')
        self.assertNotContains(page, 'Payments due')
        self.assertNotContains(page, 'Start a new project')
        self.assertNotContains(page, 'My team')
        self.assertContains(page, 'Sara Khan')
        self.assertContains(page, 'Hello, Sara')
        lst = self.client.get(reverse('bizpartners_portal:projects'))
        self.assertContains(lst, 'ERP')
        self.assertNotContains(lst, 'Secret Shop')
        self.assertNotContains(lst, 'Due so far')

    def test_project_page_has_issues_but_no_money_or_passwords(self):
        page = self.client.get(reverse('bizpartners_portal:project', args=[self.mine.pk]))
        self.assertContains(page, 'Fix login page')
        self.assertNotContains(page, 'bpPanel-money')
        self.assertNotContains(page, 'bpPanel-access')
        self.assertNotContains(page, 'hunter2-secret')
        self.assertEqual(self.client.get(reverse('bizpartners_portal:project', args=[self.other.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse('bizpartners_portal:issue_export', args=[self.other.pk])).status_code, 404)

    def test_money_pages_and_team_page_are_closed(self):
        for name in ('payments', 'invoices', 'quotes', 'team', 'team_create', 'project_request'):
            r = self.client.get(reverse(f'bizpartners_portal:{name}'))
            self.assertRedirects(r, reverse('bizpartners_portal:dashboard'), fetch_redirect_response=False, msg_prefix=name)

    def test_member_can_add_an_issue_and_update(self):
        r = self.client.post(reverse('bizpartners_portal:project', args=[self.mine.pk]), {'message': 'Client approved the design'})
        self.assertEqual(r.status_code, 302)
        u = self.mine.updates.get()
        self.assertTrue(u.from_partner)
        self.assertEqual(u.author, self.member.user)

    def test_money_tick_opens_money(self):
        self.member.can_see_money = True
        self.member.save()
        self.assertEqual(self.client.get(reverse('bizpartners_portal:payments')).status_code, 200)
        page = self.client.get(reverse('bizpartners_portal:project', args=[self.mine.pk]))
        self.assertContains(page, 'bpPanel-money')
        self.assertNotContains(page, 'bpPanel-access')

    def test_member_cannot_reach_staff_pages(self):
        r = self.client.get('/business-partners/')
        self.assertRedirects(r, reverse('bizpartners_portal:dashboard'), fetch_redirect_response=False)

    def test_chat_shows_their_name_and_history_is_theirs_only(self):
        owner_chat = PartnerChatSession.post(self.partner, self.owner, 'Owner money talk', True).session
        owner_chat.end(user=self.owner, by_partner=True)
        r = self.client.post(reverse('bizpartners_portal:chat_send'), {'body': 'Sara here'})
        self.assertEqual(r.json()['message']['sender'], 'Sara Khan (Riyadh Tech)')
        hist = self.client.get(reverse('bizpartners_portal:chat_history'))
        self.assertEqual(len(hist.context['sessions']), 1)
        self.assertEqual(self.client.get(reverse('bizpartners_portal:chat_session', args=[owner_chat.pk])).status_code, 404)


class WhatsNewAndReferral(TeamBase):
    def test_owner_sees_whats_new_and_referral_card(self):
        DigitalCard.objects.create(slug='ralfiz', full_name='Ralfiz Technologies', card_type='company', phone='9999999999')
        ticked = DigitalCard.objects.create(slug='jobin', full_name='Jobin Sebastian', phone='8888888888', show_to_partners=True)
        self.client.force_login(self.owner)
        page = self.client.get(reverse('bizpartners_portal:dashboard'))
        self.assertContains(page, 'New in your portal')
        self.assertContains(page, 'Set up my team')
        self.assertContains(page, 'Refer Ralfiz to your friends and network')
        self.assertContains(page, 'Jobin Sebastian')
        self.assertContains(page, '/card/jobin/qr.png')
        self.assertEqual(self.client.get('/card/jobin/').status_code, 200)  # partner logins may open the card

    def test_card_choice(self):
        self.assertIsNone(partner_referral_card())
        a = DigitalCard.objects.create(slug='a', full_name='A', phone='1', views=5)
        self.assertEqual(partner_referral_card(), a)
        c = DigitalCard.objects.create(slug='c', full_name='C Co', phone='1', card_type='company')
        self.assertEqual(partner_referral_card(), c)
        b = DigitalCard.objects.create(slug='b', full_name='B', phone='1', show_to_partners=True)
        self.assertEqual(partner_referral_card(), b)
        a.show_to_partners = True
        a.save()
        b.refresh_from_db()
        self.assertFalse(b.show_to_partners)  # one at a time
