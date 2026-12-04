from django.contrib.auth.models import User
from django.urls import reverse

from cards.models import DigitalCard
from .models import PartnerReview
from .tests_team import TeamBase


class PartnerReviews(TeamBase):
    def test_dashboard_shows_review_form_then_thanks(self):
        self.client.force_login(self.owner)
        r = self.client.get(reverse('bizpartners_portal:dashboard'))
        self.assertContains(r, 'How are we doing?')
        self.assertContains(r, 'Send my review')
        self.assertNotContains(r, 'pp-cal"')  # the calendar column is gone
        r = self.client.post(reverse('bizpartners_portal:review'), {'rating': '5', 'body': 'Brilliant team.', 'can_publish': 'on'})
        self.assertRedirects(r, reverse('bizpartners_portal:review'), fetch_redirect_response=False)
        rv = PartnerReview.objects.get()
        self.assertEqual((rv.partner, rv.author, rv.rating, rv.author_name, rv.can_publish),
                         (self.partner, self.owner, 5, 'Ahmed', True))
        r = self.client.get(reverse('bizpartners_portal:dashboard'))
        self.assertContains(r, 'Thank you for your review')
        self.assertContains(r, 'Brilliant team.')

    def test_writing_again_edits_the_same_review(self):
        self.client.force_login(self.owner)
        url = reverse('bizpartners_portal:review')
        self.client.post(url, {'rating': '3', 'body': 'Okay.', 'can_publish': 'on'})
        self.client.post(url, {'rating': '4', 'body': 'Better now.'})
        rv = PartnerReview.objects.get()
        self.assertEqual((rv.rating, rv.body, rv.can_publish), (4, 'Better now.', False))
        self.assertContains(self.client.get(url), 'Update my review')

    def test_rating_and_words_required(self):
        self.client.force_login(self.owner)
        r = self.client.post(reverse('bizpartners_portal:review'), {'rating': '', 'body': ''})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'Pick a star rating.')
        self.assertFalse(PartnerReview.objects.exists())
        self.client.post(reverse('bizpartners_portal:review'), {'rating': '9', 'body': 'x'})
        self.assertFalse(PartnerReview.objects.exists())

    def test_team_member_writes_their_own_review(self):
        self.add_member()
        self.client.post(reverse('bizpartners_portal:login'), {'username': 'sara@x.sa', 'password': 'Str0ng-pass-99'})
        self.client.post(reverse('bizpartners_portal:review'), {'rating': '5', 'body': 'Fast fixes.'})
        rv = PartnerReview.objects.get()
        self.assertEqual((rv.partner, rv.author_name), (self.partner, 'Sara Khan'))

    def test_google_link_offered_after_review(self):
        DigitalCard.objects.create(full_name='Ralfiz', slug='ralfiz', is_active=True,
                                   google_review_url='https://g.page/r/abc/review')
        self.client.force_login(self.owner)
        self.assertNotContains(self.client.get(reverse('bizpartners_portal:dashboard')), 'g.page/r/abc/review')
        self.client.post(reverse('bizpartners_portal:review'), {'rating': '5', 'body': 'Great.'})
        self.assertContains(self.client.get(reverse('bizpartners_portal:dashboard')), 'g.page/r/abc/review')
        self.assertContains(self.client.get(reverse('bizpartners_portal:review')), 'Review us on Google')

    def test_staff_see_reviews_partners_cannot(self):
        PartnerReview.objects.create(partner=self.partner, author=self.owner, author_name='Ahmed', rating=4, body='Solid work.')
        self.client.force_login(self.owner)
        self.assertNotEqual(self.client.get(reverse('bizpartners:reviews')).status_code, 200)
        staff = User.objects.create_user('boss', password='x', is_staff=True, is_superuser=True)
        self.client.force_login(staff)
        r = self.client.get(reverse('bizpartners:reviews'))
        self.assertContains(r, 'Solid work.')
        self.assertContains(r, '4.0')
        self.assertContains(self.client.get(reverse('bizpartners:detail', args=[self.partner.pk])), 'Solid work.')
