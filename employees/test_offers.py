"""Internship offer letters: HR writes the offer -> candidate accepts -> HR
approves -> candidate downloads the letter and moves on to enrolment."""
from datetime import timedelta

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from employees.models import Employee, InternOffer


def offer_data(**overrides):
    data = {
        'candidate_name': 'Anjali Menon', 'phone': '9876543210', 'email': '',
        'position': 'Flutter Developer Intern', 'department': 'software',
        'start_date': '2026-12-01', 'duration_months': '3', 'work_mode': 'onsite',
        'money_mode': 'stipend', 'amount': '3000', 'terms': 'Be on time.\nKeep secrets.',
        'is_student': 'on', 'institution_name': 'MES College', 'course': 'BCA',
        'year_of_study': '3', 'accept_days': '14',
    }
    data.update(overrides)
    return data


class OfferTests(TestCase):
    def setUp(self):
        self.hr = User.objects.create_superuser('boss', 'boss@example.com', 'pw-123456')
        self.client.force_login(self.hr)

    def create(self, **overrides):
        response = self.client.post(reverse('offer_new'), offer_data(**overrides))
        offer = InternOffer.objects.order_by('-created_at').first()
        self.assertRedirects(response, reverse('offer_detail', args=[offer.pk]))
        return offer

    def accept(self, offer, **overrides):
        data = {'decision': 'accept', 'signed_name': 'Anjali Menon', 'agree': 'on',
                'institution_name': 'MES College', 'course': 'BCA', 'year_of_study': '3'}
        data.update(overrides)
        return self.client.post(reverse('offer_view', args=[offer.token]), data)

    # ---- HR side ----
    def test_create_offer_sets_reference_and_fields(self):
        offer = self.create()
        self.assertTrue(offer.reference.startswith('RT/OFR/'))
        self.assertEqual(offer.position, 'Flutter Developer Intern')
        self.assertEqual(offer.institution_name, 'MES College')
        self.assertEqual(offer.duration_months, 3)
        self.assertEqual(str(offer.amount), '3000.00')
        self.assertIn('Stipend of', offer.money_label)
        page = self.client.get(reverse('offer_detail', args=[offer.pk]))
        self.assertContains(page, 'wa.me/919876543210')

    def test_paid_offer_needs_amount_and_free_ignores_it(self):
        response = self.client.post(reverse('offer_new'), offer_data(amount=''))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(InternOffer.objects.exists())
        offer = self.create(money_mode='none', amount='999')
        self.assertIsNone(offer.amount)
        self.assertEqual(offer.money_label, 'No fee and no stipend')

    def test_non_student_drops_college(self):
        offer = self.create(is_student='')
        self.assertFalse(offer.is_student)
        self.assertEqual(offer.institution_name, '')

    def test_interns_cannot_reach_hr_pages(self):
        user = User.objects.create_user('intern1', password='pw-123456')
        Employee.objects.create(user=user, employee_id='EMP900', employment_type='intern',
                                role='intern', joining_date=timezone.localdate())
        self.client.force_login(user)
        response = self.client.get(reverse('offer_list'))
        self.assertIn(response.status_code, (302, 403))

    # ---- Candidate side ----
    def test_candidate_sees_letter_without_login(self):
        offer = self.create()
        self.client.logout()
        page = self.client.get(reverse('offer_view', args=[offer.token]))
        self.assertContains(page, 'Offer of internship as Flutter Developer Intern')
        self.assertContains(page, 'MES College')
        offer.refresh_from_db()
        self.assertEqual(offer.status, InternOffer.STATUS_OPENED)

    def test_student_must_give_college_to_accept(self):
        offer = self.create(institution_name='', course='')
        self.client.logout()
        response = self.accept(offer, institution_name='', course='')
        self.assertEqual(response.status_code, 400)
        self.assertContains(response, 'Enter your college', status_code=400)
        offer.refresh_from_db()
        self.assertIn(offer.status, InternOffer.OPEN_STATUSES)

    def test_accept_then_approve_unlocks_download_and_enrolment(self):
        offer = self.create(institution_name='')
        self.client.logout()
        response = self.accept(offer, institution_name='Govt Polytechnic', course='Diploma CS')
        self.assertRedirects(response, reverse('offer_done', args=[offer.token]))
        offer.refresh_from_db()
        self.assertEqual(offer.status, InternOffer.STATUS_ACCEPTED)
        self.assertEqual(offer.institution_name, 'Govt Polytechnic')
        self.assertEqual(len(offer.body_hash), 64)

        # Not downloadable until HR approves.
        copy = self.client.get(reverse('offer_copy', args=[offer.token]))
        self.assertRedirects(copy, reverse('offer_done', args=[offer.token]))
        self.assertContains(self.client.get(reverse('offer_done', args=[offer.token])),
                            'awaiting approval')

        self.client.force_login(self.hr)
        self.client.post(reverse('offer_approve', args=[offer.pk]), {'create_enrolment': 'on'})
        offer.refresh_from_db()
        self.assertEqual(offer.status, InternOffer.STATUS_APPROVED)
        enrolment = offer.enrolment
        self.assertEqual(enrolment.college_name, 'Govt Polytechnic')
        self.assertEqual(enrolment.preferred_start_date.isoformat(), '2026-12-01')
        self.assertEqual(enrolment.invite_phone, '9876543210')
        detail = self.client.get(reverse('offer_detail', args=[offer.pk]))
        self.assertContains(detail, 'Send letter')

        self.client.logout()
        done = self.client.get(reverse('offer_done', args=[offer.token]))
        self.assertContains(done, 'Download offer letter')
        self.assertContains(done, enrolment.public_path())
        copy = self.client.get(reverse('offer_copy', args=[offer.token]))
        self.assertContains(copy, 'Accepted by the candidate')
        self.assertContains(copy, offer.body_hash)
        # The enrolment form arrives with the college already filled in.
        form = self.client.get(enrolment.public_path())
        self.assertContains(form, 'value="Govt Polytechnic"')

    def test_non_student_accepts_without_college(self):
        offer = self.create(is_student='')
        self.client.logout()
        response = self.accept(offer, institution_name='', course='')
        self.assertRedirects(response, reverse('offer_done', args=[offer.token]))

    def test_accept_needs_signature_and_tick(self):
        offer = self.create()
        self.client.logout()
        response = self.accept(offer, signed_name='', agree='')
        self.assertEqual(response.status_code, 400)

    def test_decline_records_reason(self):
        offer = self.create()
        self.client.logout()
        self.client.post(reverse('offer_view', args=[offer.token]),
                         {'decision': 'decline', 'decline_reason': 'Got another offer'})
        offer.refresh_from_db()
        self.assertEqual(offer.status, InternOffer.STATUS_DECLINED)
        self.assertEqual(offer.decline_reason, 'Got another offer')
        self.client.force_login(self.hr)
        response = self.client.post(reverse('offer_approve', args=[offer.pk]))
        offer.refresh_from_db()
        self.assertEqual(offer.status, InternOffer.STATUS_DECLINED)

    def test_expired_and_withdrawn_links_do_not_open(self):
        offer = self.create()
        InternOffer.objects.filter(pk=offer.pk).update(expires_at=timezone.now() - timedelta(days=1))
        self.client.logout()
        self.assertContains(self.client.get(reverse('offer_view', args=[offer.token])), 'expired')
        self.client.force_login(self.hr)
        self.client.post(reverse('offer_cancel', args=[offer.pk]))
        self.client.logout()
        self.assertContains(self.client.get(reverse('offer_view', args=[offer.token])), 'withdrawn')

    def test_cannot_edit_after_answer(self):
        offer = self.create()
        self.client.logout()
        self.accept(offer)
        self.client.force_login(self.hr)
        response = self.client.post(reverse('offer_edit', args=[offer.pk]), offer_data(position='CEO'))
        self.assertRedirects(response, reverse('offer_detail', args=[offer.pk]))
        offer.refresh_from_db()
        self.assertEqual(offer.position, 'Flutter Developer Intern')

    def test_end_date(self):
        offer = self.create(start_date='2026-11-30', duration_months='3')
        self.assertEqual(offer.end_date.isoformat(), '2027-02-27')


class EmployeeOfferTests(TestCase):
    def setUp(self):
        self.hr = User.objects.create_superuser('boss', 'boss@example.com', 'pw-123456')
        self.client.force_login(self.hr)

    def create(self, **overrides):
        data = offer_data(kind='employee', employment_type='fulltime', position='Flutter Developer',
                          amount='35000', probation_months='3', notice_days='30', money_mode='none')
        data.update(overrides)
        self.response = self.client.post(reverse('offer_new'), data)
        return InternOffer.objects.order_by('-created_at').first()

    def test_employee_letter(self):
        offer = self.create(working_hours='9:30 am to 6 pm')
        self.assertEqual((offer.money_mode, offer.is_student, offer.duration_months), ('salary', False, None))
        self.client.logout()
        page = self.client.get(reverse('offer_view', args=[offer.token]))
        for text in ('Offer of employment as Flutter Developer', '₹35,000 per month', '₹4,20,000 per year',
                     'Probation', '30 days', '9:30 am to 6 pm', 'I accept the employment'):
            self.assertContains(page, text)
        self.assertNotContains(page, 'nternship')
        self.assertIn('employment', offer.whatsapp_url())

    def test_salary_is_required(self):
        self.assertIsNone(self.create(amount=''))
        self.assertContains(self.response, 'Enter the monthly salary.')

    def test_accept_approve_then_add_employee_prefilled(self):
        offer = self.create(intro='Welcome to the mobile team.')
        self.client.logout()
        self.client.post(reverse('offer_view', args=[offer.token]),
                         {'decision': 'accept', 'signed_name': 'Anjali Menon', 'agree': 'on'})
        self.client.force_login(self.hr)
        self.client.post(reverse('offer_approve', args=[offer.pk]), {'create_enrolment': 'on'})
        offer.refresh_from_db()
        self.assertEqual(offer.status, InternOffer.STATUS_APPROVED)
        self.assertIsNone(offer.enrolment)
        self.assertEqual(offer.body_hash, offer.compute_body_hash())
        self.assertContains(self.client.get(reverse('offer_copy', args=[offer.token])), 'Welcome to the mobile team.')
        self.assertContains(self.client.get(reverse('offer_detail', args=[offer.pk])), 'Add as employee')
        form = self.client.get(reverse('emp_employee_create'), {'offer': str(offer.pk)})
        self.assertEqual(form.context['prefill']['designation'], 'Flutter Developer')
        self.client.post(reverse('emp_employee_create'), {'username': 'anjali', 'joining_date': '2026-12-01'})
        self.assertEqual(str(Employee.objects.get(user__username='anjali').joining_date), '2026-12-01')

    def test_own_term_is_kept_in_the_right_library(self):
        from employees.models import OfferSettings
        self.create(terms='Be kind.', remember_terms='[{"title": "", "text": "Be kind."}]')
        settings = OfferSettings.get()
        self.assertIn({'title': '', 'text': 'Be kind.', 'on': False}, settings.library('employee'))
        self.assertNotIn('Be kind.', [r['text'] for r in settings.library('intern')])

    def test_terms_page_saves_and_restores(self):
        from employees.models import OfferSettings
        url = reverse('offer_terms')
        self.assertEqual(self.client.get(url).status_code, 200)
        self.client.post(url, {'key': 'intern', 'rows': '[{"text": "A", "on": true}, {"text": "a"}, {"text": " "}]'})
        self.assertEqual(OfferSettings.get().library('intern'), [{'title': '', 'text': 'A', 'on': True}])
        self.client.post(url, {'key': 'intern', 'rows': '[]', 'action': 'reset'})
        self.assertGreater(len(OfferSettings.get().library('intern')), 5)
        self.client.post(url, {'key': 'intern', 'rows': 'not json'})

    def test_intern_fingerprint_did_not_change_shape(self):
        offer = self.create(kind='intern', money_mode='none')
        self.assertNotIn('kind', offer.content_snapshot())


class FullLetterTests(TestCase):
    """The multi-page letter with headed terms, and emailing it."""

    def setUp(self):
        self.hr = User.objects.create_superuser('boss', 'boss@example.com', 'pw-123456')
        self.client.force_login(self.hr)

    def create(self, **overrides):
        from employees import offer_presets as presets
        data = offer_data(layout='full', kind='intern', money_mode='none', email='amal@example.com',
                          position='Jr. Python Developer Intern', duration_text='45 days', notice_days='15',
                          working_hours='10:00 AM to 4:00 PM, Monday to Friday', reference='HR/OFFR/2026/07',
                          letter_date='2026-05-24', address='Moorkkanad, Malappuram', intro=presets.LETTERS['intern_full'],
                          terms='\n\n'.join(f"## {t['title']}\n{t['text']}" for t in presets.TERMS['intern_full'] if t['on']))
        data.update(overrides)
        self.response = self.client.post(reverse('offer_new'), data)
        return InternOffer.objects.order_by('-created_at').first()

    def test_full_letter_fills_every_placeholder(self):
        for url in ('offer_preview', 'offer_view'):
            InternOffer.objects.all().delete()
            offer = self.create()
            page = self.client.get(reverse(url, args=[offer.token if url == 'offer_view' else offer.pk]))
            for text in ('HR/OFFR/2026/07', '24 May 2026', '45 days', '10:00 AM to 4:00 PM', 'Long-Term Association',
                         'no stipend', 'notice period of 15 days', '<li>Two recent passport-size photographs</li>'):
                self.assertContains(page, text)
            self.assertNotContains(page, '{working_hours}')
            self.assertNotContains(page, '##')
        self.assertEqual(len(offer.term_blocks), 9)

    def test_every_preset_has_only_known_placeholders(self):
        import re
        from employees import offer_presets as presets
        text = ' '.join(presets.LETTERS.values()) + str(presets.TERMS)
        self.assertLessEqual(set(re.findall(r'\{(\w+)\}', text)), set(presets.PLACEHOLDERS))

    def test_typed_text_is_escaped(self):
        offer = self.create(terms='## <b>X</b>\n<script>bad()</script>')
        self.assertNotContains(self.client.get(reverse('offer_preview', args=[offer.pk])), '<script>bad')

    def test_duplicate_reference_is_refused(self):
        self.create()
        self.create()
        self.assertEqual(InternOffer.objects.count(), 1)
        self.assertContains(self.response, 'already uses this reference')

    def test_email_sends_the_letter(self):
        from unittest.mock import patch
        from django.core import mail
        from core.models import CompanySettings
        offer = self.create()
        url = reverse('offer_email', args=[offer.pk])
        body = {'to': 'amal@example.com', 'subject': 'Offer', 'body': offer.email_body()}
        self.client.post(url, body)
        self.assertEqual(len(mail.outbox), 0)  # SMTP not set up
        company = CompanySettings.get_settings()
        company.smtp_host, company.smtp_user = 'smtp.example.com', 'hr@example.com'
        company.save()
        connection = mail.get_connection('django.core.mail.backends.locmem.EmailBackend')
        with patch('core.offer_web_views.render_offer_pdf', return_value=b'%PDF') as render, \
                patch('django.core.mail.get_connection', return_value=connection):
            self.client.post(url, body)
        self.assertTrue(render.call_args.kwargs['issued'])
        self.assertEqual(mail.outbox[0].attachments[0][2], 'application/pdf')
        self.assertIn('Jr. Python Developer Intern', mail.outbox[0].body)
        self.assertIn(offer.public_path(), mail.outbox[0].body)
        offer.refresh_from_db()
        self.assertIsNotNone(offer.emailed_at)

    def test_accepted_by_reply(self):
        offer = self.create()
        self.client.post(reverse('offer_accept_offline', args=[offer.pk]))
        self.client.post(reverse('offer_approve', args=[offer.pk]), {})
        offer.refresh_from_db()
        self.assertEqual(offer.status, InternOffer.STATUS_APPROVED)
        self.assertContains(self.client.get(reverse('offer_copy', args=[offer.token])), 'Accepted by email or in person')
        self.assertEqual(self.client.get(reverse('offer_detail', args=[offer.pk])).status_code, 200)

    def test_saved_wording_is_used(self):
        self.client.post(reverse('offer_terms'), {'key': 'intern_full', 'letter': 'Our own letter.',
                                                  'rows': '[{"title": "T", "text": "- a\\n- b", "on": true}]'})
        page = self.client.get(reverse('offer_new'))
        self.assertEqual(page.context['letter_library']['intern_full'], 'Our own letter.')
        self.assertEqual(page.context['term_library']['intern_full'][0]['title'], 'T')
