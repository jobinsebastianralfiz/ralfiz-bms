from decimal import Decimal as D

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from core.models import Invoice

from .models import BusinessPartner, JointInvoice, JointPayment, JointProject


class JointInvoiceTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('ahmed', password='pass12345')
        self.partner = BusinessPartner.objects.create(name='Ahmed', company_name='Riyadh Tech', user=self.user)
        self.project = JointProject.objects.create(partner=self.partner, title='Nous', status='in_progress',
                                                   deal_type='fixed', contract_value=D('2900'))
        self.staff = User.objects.create_superuser('boss', 'b@x.in', 'pass12345')
        self.client.force_login(self.staff)

    def data(self, *lines, **extra):
        d = {'title': 'First half', 'status': 'sent', 'issue_date': '2026-12-01', 'discount': '0',
             'items-TOTAL_FORMS': str(len(lines)), 'items-INITIAL_FORMS': '0'}
        for n, (desc, qty, price) in enumerate(lines):
            d.update({f'items-{n}-description': desc, f'items-{n}-quantity': qty, f'items-{n}-unit_price': price})
        return {**d, **extra}

    def make(self, *lines, **extra):
        url = reverse('bizpartners:bill_create', args=[self.project.pk])
        r = self.client.post(url, self.data(*(lines or [('Build', '2', '500.50')]), **extra))
        self.assertEqual(r.status_code, 302, getattr(r, 'context', None) and r.context['form'].errors)
        return JointInvoice.objects.get(invoice_number=JointInvoice.objects.order_by('-created_at')[0].invoice_number)

    def test_create_number_total_and_books_untouched(self):
        before = self.project.money()
        a, b = self.make(), self.make(discount='1')
        self.assertEqual((a.invoice_number, b.invoice_number), ('PI-0001', 'PI-0002'))
        self.assertEqual((a.total, b.total), (D('1001.00'), D('1000.00')))
        self.assertEqual(Invoice.all_objects.count(), 0)
        self.assertEqual(self.project.money(), before)

    def test_needs_a_line_and_a_sane_discount(self):
        url = reverse('bizpartners:bill_create', args=[self.project.pk])
        self.assertContains(self.client.post(url, self.data(('x', '1', '0'))), 'Add at least one line')
        self.assertContains(self.client.post(url, self.data(('x', '1', '5'), discount='5')), 'must be less')
        self.assertFalse(JointInvoice.objects.exists())

    def test_edit_replaces_lines(self):
        inv = self.make(('a', '1', '10'), ('b', '1', '20'))
        a, b = inv.items.all()
        url = reverse('bizpartners:bill_edit', args=[self.project.pk, inv.pk])
        self.assertEqual(self.client.get(url).status_code, 200)
        self.client.post(url, self.data(('a', '1', '15'), ('b', '1', '20'), **{
            'items-INITIAL_FORMS': '2', 'items-0-id': a.pk, 'items-1-id': b.pk, 'items-1-DELETE': 'on'}))
        inv = JointInvoice.objects.get()
        self.assertEqual((inv.total, inv.items.count(), inv.invoice_number), (D('15'), 1, 'PI-0001'))

    def test_payment_settles_it(self):
        inv = self.make()
        url = reverse('bizpartners:item_create', args=[self.project.pk, 'payment'])
        self.assertContains(self.client.get(f'{url}?invoice={inv.pk}'), 'value="1001.00"')
        self.assertEqual(self.client.get(f'{url}?invoice=junk').status_code, 404)
        pay = {'kind': 'ralfiz_to_partner', 'paid_currency': 'INR', 'paid_amount': '10000', 'exchange_rate': '20',
               'payment_date': '2026-12-01', 'method': 'bank_transfer', 'invoice': str(inv.pk)}
        self.assertContains(self.client.post(url, pay), 'Only money paid to Ralfiz')
        self.client.post(url, {**pay, 'kind': 'partner_to_ralfiz'})
        inv = JointInvoice.objects.get()
        self.assertEqual((inv.paid, inv.balance, inv.state), (D('500'), D('501'), 'partial'))
        JointPayment.objects.create(project=self.project, kind='client_to_ralfiz', amount=D('501'), invoice=inv)
        self.assertEqual(JointInvoice.objects.get().state, 'paid')

    def test_overdue(self):
        self.assertEqual(self.make(due_date='2020-01-01').state, 'overdue')

    def test_only_drafts_are_deleted(self):
        sent, draft = self.make(), self.make(status='draft')
        for inv in (sent, draft):
            self.client.post(reverse('bizpartners:bill_delete', args=[self.project.pk, inv.pk]))
        self.assertEqual(JointInvoice.objects.get(), sent)

    def test_portal_sees_sent_not_draft_and_only_its_own(self):
        sent = self.make()
        draft = self.make(status='draft')
        other = BusinessPartner.objects.create(name='Other')
        theirs = JointInvoice.objects.create(
            project=JointProject.objects.create(partner=other, title='Secret'), title='x')
        self.client = self.client_class()  # drop the staff session and its flash messages
        self.client.force_login(self.user)
        for name, args in (('invoices', []), ('project', [self.project.pk]), ('dashboard', [])):
            r = self.client.get(reverse(f'bizpartners_portal:{name}', args=args))
            self.assertContains(r, sent.invoice_number)
            self.assertNotContains(r, draft.invoice_number)
            self.assertNotContains(r, theirs.invoice_number)
            self.assertNotContains(r, 'New invoice')
        for inv in (draft, theirs):
            url = reverse('bizpartners_portal:invoice_pdf', args=[inv.pk])
            self.assertEqual(self.client.get(url).status_code, 404)
        titles = [i['title'] for i in self.client.get(reverse('bizpartners_portal:alerts')).json()['items']]
        self.assertIn('New invoice PI-0001: SAR 1,001.00', titles)
        # The staff pages stay closed to the partner.
        r = self.client.get(reverse('bizpartners:bill_create', args=[self.project.pk]))
        self.assertRedirects(r, reverse('bizpartners_portal:dashboard'))

    def test_live_site_shows_on_dashboard_list_and_project(self):
        pages = [('dashboard', []), ('projects', []), ('project', [self.project.pk])]
        client = self.client_class()
        client.force_login(self.user)
        for name, args in pages:
            self.assertNotContains(client.get(reverse(f'bizpartners_portal:{name}', args=args)), 'nous.example')
        self.project.live_url = 'https://nous.example'
        self.project.save()
        for name, args in pages:
            self.assertContains(client.get(reverse(f'bizpartners_portal:{name}', args=args)), 'href="https://nous.example"')

    def test_partner_starts_a_new_project(self):
        client = self.client_class()
        client.force_login(self.user)
        url = reverse('bizpartners_portal:project_request')
        r = client.get(reverse('bizpartners_portal:dashboard'))
        self.assertContains(r, f'href="{url}"')
        self.assertNotContains(r, 'New%20project%20enquiry')
        self.assertContains(client.post(url, {'title': 'x'}), 'This field is required')
        before = self.partner.totals()
        data = {'title': 'Clinic app', 'description': 'Bookings', 'budget': '5000', 'wanted_by': '2027-01-31',
                'status': 'completed', 'contract_value': '1'}
        for _ in range(2):  # a double click files it once
            r = client.post(url, data)
        p = JointProject.objects.get(title='Clinic app')
        self.assertRedirects(r, reverse('bizpartners_portal:project', args=[p.pk]))
        self.assertEqual((p.partner, p.status, p.contract_value), (self.partner, 'lead', 0))
        self.assertEqual(p.description, 'Bookings\n\nBudget: 5000\nNeeded by: 31 Jan 2027')
        self.assertEqual(self.partner.totals()['due_to_partner'], before['due_to_partner'])
        q = '2020-01-01T00:00:00Z'
        d = self.client.get(reverse('bizpartners:issue_alerts'), {'after': q, 'seen': q}).json()
        self.assertEqual([i['title'] for i in d['items']], ['Clinic app'])
        self.assertEqual(d['bell']['count'], 1)
