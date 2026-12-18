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


class CombinedInvoiceTests(TestCase):
    """One invoice to the partner covering several joint projects."""

    def setUp(self):
        self.user = User.objects.create_user('ahmed', password='pass12345')
        self.partner = BusinessPartner.objects.create(name='Ahmed', company_name='Riyadh Tech', user=self.user)
        self.a = JointProject.objects.create(partner=self.partner, title='Nous', status='in_progress',
                                             deal_type='fixed', contract_value=D('2900'))
        self.b = JointProject.objects.create(partner=self.partner, title='Clinic', status='in_progress',
                                             deal_type='fixed', contract_value=D('1500'))
        other = BusinessPartner.objects.create(name='Other')
        self.foreign = JointProject.objects.create(partner=other, title='Secret')
        self.staff = User.objects.create_superuser('boss', 'b@x.in', 'pass12345')
        self.client.force_login(self.staff)

    def data(self, *lines, **extra):
        d = {'title': 'December work', 'status': 'sent', 'issue_date': '2026-12-01', 'discount': '0',
             'items-TOTAL_FORMS': str(len(lines)), 'items-INITIAL_FORMS': '0'}
        for n, (project, desc, price) in enumerate(lines):
            d.update({f'items-{n}-project': str(project.pk) if project else '', f'items-{n}-description': desc,
                      f'items-{n}-quantity': '1', f'items-{n}-unit_price': price})
        return {**d, **extra}

    def make(self, **extra):
        url = reverse('bizpartners:partner_bill_create', args=[self.partner.pk])
        r = self.client.post(url, self.data((self.a, 'Nous balance', '1000'), (self.b, 'Clinic first half', '500'),
                                            (self.a, 'Nous AMC', '200'), **extra))
        self.assertEqual(r.status_code, 302, getattr(r, 'context', None) and r.context['items'].errors)
        return JointInvoice.objects.get(project__isnull=True)

    def test_create_shows_on_partner_and_both_projects(self):
        r = self.client.get(reverse('bizpartners:partner_bill_create', args=[self.partner.pk]))
        self.assertContains(r, 'Combined invoice')
        self.assertNotContains(r, 'Secret')
        inv = self.make()
        self.assertEqual((inv.invoice_number, inv.partner, inv.total), ('PI-0001', self.partner, D('1700')))
        self.assertEqual(inv.line_projects, [self.a, self.b])
        self.assertEqual((inv.billed_for(self.a), inv.billed_for(self.b)), (D('1200'), D('500')))
        self.assertContains(self.client.get(reverse('bizpartners:detail', args=[self.partner.pk])), 'PI-0001')
        for p, share in ((self.a, '1,200.00'), (self.b, '500.00')):
            r = self.client.get(reverse('bizpartners:project', args=[p.pk]))
            self.assertContains(r, 'PI-0001')
            self.assertContains(r, f'this project SAR {share}')

    def test_every_line_needs_one_of_the_partners_projects(self):
        url = reverse('bizpartners:partner_bill_create', args=[self.partner.pk])
        self.assertContains(self.client.post(url, self.data((None, 'x', '10'))), 'This field is required')
        self.client.post(url, self.data((self.foreign, 'x', '10')))
        self.assertFalse(JointInvoice.objects.exists())

    def test_one_payment_is_booked_per_project(self):
        inv = self.make()
        url = reverse('bizpartners:partner_bill_pay', args=[self.partner.pk, inv.pk])
        r = self.client.get(url)
        self.assertContains(r, 'value="1200.00"')
        self.assertContains(r, 'value="500.00"')
        pay = {'payment_date': '2026-12-05', 'method': 'bank_transfer', 'paid_currency': 'INR',
               'exchange_rate': '23', 'purpose': 'development', 'reference': 'UTR1',
               f'p_{self.a.pk}': '1200', f'p_{self.b.pk}': '300'}
        self.assertContains(self.client.post(url, {**pay, f'p_{self.b.pk}': '501'}), 'Only SAR 500.00 is left')
        self.assertContains(self.client.post(url, {**pay, 'exchange_rate': ''}), 'Enter how many INR make 1 SAR')
        self.client.post(url, pay)
        a, b = JointPayment.objects.get(project=self.a), JointPayment.objects.get(project=self.b)
        self.assertEqual((a.amount, a.paid_amount, a.kind, a.invoice), (D('1200'), D('27600'), 'partner_to_ralfiz', inv))
        self.assertEqual((b.amount, b.reference), (D('300'), 'UTR1'))
        inv = JointInvoice.objects.get()
        self.assertEqual((inv.paid, inv.balance, inv.state), (D('1500'), D('200'), 'partial'))
        self.assertEqual((inv.balance_for(self.a), inv.balance_for(self.b)), (D('0'), D('200')))
        self.assertEqual(self.a.money()['fixed_paid'], D('1200'))
        # The rest can be paid from the project page, prefilled with what is left there.
        r = self.client.get(reverse('bizpartners:item_create', args=[self.b.pk, 'payment']) + f'?invoice={inv.pk}')
        self.assertContains(r, 'value="200.00"')

    def test_portal_partner_sees_it_member_only_with_every_project(self):
        inv = self.make()
        client = self.client_class()
        client.force_login(self.user)
        for name, args in (('invoices', []), ('project', [self.b.pk]), ('dashboard', [])):
            self.assertContains(client.get(reverse(f'bizpartners_portal:{name}', args=args)), inv.invoice_number)
        self.assertEqual(client.get(reverse('bizpartners_portal:invoice_pdf', args=[inv.pk])).status_code, 200)

        from .models import PartnerTeamMember
        mu = User.objects.create_user('pm', password='pass12345')
        m = PartnerTeamMember.objects.create(partner=self.partner, user=mu, name='PM', can_see_money=True)
        m.projects.add(self.a)
        client = self.client_class()
        client.force_login(mu)
        self.assertNotContains(client.get(reverse('bizpartners_portal:invoices')), inv.invoice_number)
        self.assertEqual(client.get(reverse('bizpartners_portal:invoice_pdf', args=[inv.pk])).status_code, 404)
        m.projects.add(self.b)
        self.assertContains(client.get(reverse('bizpartners_portal:invoices')), inv.invoice_number)

    def test_only_drafts_delete_and_draft_cannot_be_paid(self):
        inv = self.make(status='draft')
        self.assertRedirects(self.client.get(reverse('bizpartners:partner_bill_pay', args=[self.partner.pk, inv.pk])),
                             reverse('bizpartners:detail', args=[self.partner.pk]) + '#invoices')
        self.client.post(reverse('bizpartners:partner_bill_delete', args=[self.partner.pk, inv.pk]))
        self.assertFalse(JointInvoice.objects.exists())

    def test_cancel_and_combine_existing_invoices(self):
        def one(project, price, **kw):
            inv = JointInvoice.objects.create(project=project, title=project.title, **kw)
            inv.items.create(description=f'{project.title} work', unit_price=D(price))
            return inv
        x, y = one(self.a, '1000', discount=D('10')), one(self.b, '500')
        d = one(self.b, '50', status='draft')
        paid = one(self.a, '5')
        JointPayment.objects.create(project=self.a, kind='partner_to_ralfiz', amount=D('5'), invoice=paid)
        JointPayment.objects.create(project=self.a, kind='partner_to_ralfiz', amount=D('400'), invoice=x)
        url = reverse('bizpartners:partner_bill_combine', args=[self.partner.pk])
        r = self.client.get(url + f'?ids={x.pk}')
        self.assertContains(r, f'value="{x.pk}" id="c{x.pk}" checked')
        self.assertNotContains(r, paid.invoice_number)  # fully paid: left alone
        self.assertContains(self.client.post(url, {}), 'Tick at least one')
        r = self.client.post(url, {'ids': [x.pk, y.pk, d.pk], 'title': 'All of December', 'status': 'sent'})
        new = JointInvoice.objects.get(project__isnull=True)
        self.assertRedirects(r, reverse('bizpartners:partner_bill_edit', args=[self.partner.pk, new.pk]))
        self.assertEqual((new.title, new.subtotal, new.discount, new.total, new.paid, new.balance),
                         ('All of December', D('1550'), D('10'), D('1540'), D('400'), D('1140')))
        self.assertEqual(new.line_projects, [self.a, self.b])
        x.refresh_from_db(); y.refresh_from_db()
        self.assertEqual((x.status, y.status), ('cancelled', 'cancelled'))
        self.assertIn(f'Replaced by {new.invoice_number}', x.notes)
        self.assertFalse(JointInvoice.objects.filter(pk=d.pk).exists())  # a draft the partner never saw goes
        self.assertEqual(JointInvoice.objects.get(pk=paid.pk).status, 'sent')
        self.assertEqual(self.client.get(reverse('bizpartners:partner_bill_edit', args=[self.partner.pk, new.pk])).status_code, 200)


class CancellationChargeTests(TestCase):
    """Client cancels after work started: the price drops, the partner sees was / now and a kind note."""

    def setUp(self):
        self.user = User.objects.create_user('ahmed', password='pass12345')
        self.partner = BusinessPartner.objects.create(name='Ahmed', company_name='Riyadh Tech', user=self.user)
        self.p = JointProject.objects.create(partner=self.partner, title='Nous', status='in_progress',
                                             deal_type='fixed', contract_value=D('2900'))
        self.staff = User.objects.create_superuser('boss', 'b@x.in', 'pass12345')
        self.client.force_login(self.staff)

    def edit(self, **extra):
        data = {'title': 'Nous', 'status': 'cancelled', 'progress': '40', 'deal_type': 'fixed',
                'contract_value': '2900', 'partner_share_percent': '50', 'amc_cycle': 'yearly',
                'server_cycle': 'yearly', **extra}
        return self.client.post(reverse('bizpartners:project_edit', args=[self.p.pk]), data)

    def test_reduced_price_counts_and_shows_was_and_now(self):
        self.assertContains(self.edit(cancel_amount='3000'), 'not be more than the original')
        self.edit(cancel_amount='1200', cancel_reason='Client stopped after the login screens.')
        self.p.refresh_from_db()
        self.assertEqual((self.p.cancel_amount, self.p.contract_value), (D('1200'), D('2900')))
        self.assertIsNotNone(self.p.cancelled_on)
        m = self.p.money()
        self.assertEqual((m['fixed_due'], m['original_amount'], m['cancel_cut']), (D('1200'), D('2900'), D('1700')))
        self.assertEqual(self.partner.totals()['fixed_balance'], D('1200'))  # still counted though cancelled
        client = self.client_class()
        client.force_login(self.user)
        r = client.get(reverse('bizpartners_portal:project', args=[self.p.pk]))
        for text in ('Your client cancelled this project', 'SAR 2,900.00', 'SAR 1,700.00', 'SAR 1,200.00',
                     'Client stopped after the login screens.', 'code base built so far is kept safely with us',
                     'all the very best'):
            self.assertContains(r, text)
        self.assertContains(client.get(reverse('bizpartners_portal:dashboard')), 'expected SAR 2,900.00, now SAR 1,200.00')

    def test_cancelled_without_charge_drops_out_but_still_gets_the_note(self):
        self.edit()
        self.p.refresh_from_db()
        self.assertIsNone(self.p.cancel_amount)
        self.assertEqual(self.partner.totals()['projects'], 0)
        client = self.client_class()
        client.force_login(self.user)
        r = client.get(reverse('bizpartners_portal:project', args=[self.p.pk]))
        self.assertContains(r, 'truly disappointed')
        self.assertNotContains(r, 'Amount expected')

    def test_reopening_clears_the_cancellation(self):
        self.edit(cancel_amount='1200')
        self.edit(status='in_progress', cancel_amount='1200')
        self.p.refresh_from_db()
        self.assertIsNone(self.p.cancel_amount)
        self.assertEqual(self.p.money()['fixed_due'], D('2900'))
