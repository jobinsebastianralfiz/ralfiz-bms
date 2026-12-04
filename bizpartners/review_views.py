"""Reviews: partners rate working with Ralfiz (/partner/review/), staff read them (/business-partners/reviews/).

One review per login; writing again edits it. After saving, the partner is offered our
Google review link (from the business cards) so they can post the same words there.
"""
from django import forms
from django.contrib import messages
from django.db.models import Avg, Count
from django.shortcuts import redirect, render

from client_portal.chat_views import staff_required
from .models import PartnerReview
from .portal_views import _ctx, partner_required


class ReviewForm(forms.ModelForm):
    class Meta:
        model = PartnerReview
        fields = ['rating', 'body', 'can_publish']
        widgets = {
            'rating': forms.RadioSelect,
            'body': forms.Textarea(attrs={'rows': 5, 'class': 'form-control', 'maxlength': 2000,
                                          'placeholder': 'How has it been working with Ralfiz? What went well, and what could we do better?'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['rating'].choices = PartnerReview.RATING_CHOICES  # no empty "---------" choice
        self.fields['rating'].error_messages['required'] = 'Pick a star rating.'


def my_review(request):
    return PartnerReview.objects.filter(partner=request.partner, author=request.user).first()


def google_review_url():
    """Our Google review link, from the partner card first, else any live card that has one."""
    from cards.models import DigitalCard, partner_referral_card
    card = partner_referral_card()
    if card and card.google_review_url:
        return card.google_review_url
    other = (DigitalCard.objects.filter(is_active=True).exclude(google_review_url='')
             .order_by('-show_to_partners', '-views').first())
    return other.google_review_url if other else ''


def _author_name(request):
    member = getattr(request, 'member', None)
    if member is not None:
        return member.name
    return request.partner.name or request.user.get_full_name() or request.user.username


@partner_required
def review(request):
    mine = my_review(request)
    form = ReviewForm(request.POST or None, instance=mine)
    if request.method == 'POST' and form.is_valid():
        r = form.save(commit=False)
        r.partner, r.author, r.author_name = request.partner, request.user, _author_name(request)[:120]
        r.save()
        messages.success(request, 'Thank you for your review.' if mine is None else 'Your review is updated. Thank you.')
        return redirect('bizpartners_portal:review')
    return render(request, 'bizpartners/portal/review.html', _ctx(
        request, 'review', form=form, mine=mine, google_url=google_review_url(),
        rating_choices=PartnerReview.RATING_CHOICES))


@staff_required
def staff_reviews(request):
    reviews = PartnerReview.objects.select_related('partner', 'author')
    summary = reviews.aggregate(avg=Avg('rating'), n=Count('id'))
    return render(request, 'bizpartners/reviews.html', {'reviews': reviews, 'summary': summary})
