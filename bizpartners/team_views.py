"""The partner's own team on the portal (/partner/team/): their staff who manage projects.

Only the partner's own login manages the team. Each member gets a login of their own and
sees just the projects ticked for them; money and passwords are separate ticks.
"""
from django import forms
from django.contrib import messages
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import ProtectedError
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from .models import PartnerTeamMember
from .portal_views import _ctx, owner_only, partner_required


class TeamMemberForm(forms.ModelForm):
    username = forms.CharField(max_length=150, required=False,
                               help_text='What they type to sign in. Left blank, their email is used.')
    password = forms.CharField(widget=forms.PasswordInput(render_value=False), required=False, strip=False,
                               help_text='At least 8 characters. Share it with them yourself.')

    class Meta:
        model = PartnerTeamMember
        fields = ['name', 'role', 'email', 'phone', 'projects', 'can_see_money', 'can_see_access']
        labels = {'can_see_money': 'Can see money', 'can_see_access': 'Can see server and domain passwords',
                  'projects': 'Projects they can open'}
        widgets = {'projects': forms.CheckboxSelectMultiple}

    def __init__(self, *args, partner, **kwargs):
        super().__init__(*args, **kwargs)
        self.partner = partner
        self.fields['projects'].queryset = partner.projects.exclude(status='cancelled').order_by('title')
        self.fields['projects'].label_from_instance = lambda p: p.title
        editing = not self.instance._state.adding
        if editing:
            self.fields['username'].initial = self.instance.user.username
            self.fields['password'].help_text = 'Leave blank to keep their password.'
        for name, f in self.fields.items():
            if not isinstance(f.widget, (forms.CheckboxInput, forms.CheckboxSelectMultiple)):
                f.widget.attrs.setdefault('class', 'form-control')

    def clean_username(self):
        username = (self.cleaned_data.get('username') or self.data.get('email') or '').strip()
        if not username:
            raise ValidationError('Give a username or an email.')
        taken = User.objects.filter(username__iexact=username)
        if not self.instance._state.adding:
            taken = taken.exclude(pk=self.instance.user_id)
        if taken.exists():
            raise ValidationError('That username is already used. Try another one.')
        return username

    def clean_password(self):
        pw = self.cleaned_data.get('password') or ''
        if not pw and self.instance._state.adding:
            raise ValidationError('Set a password for their first sign-in.')
        if pw:
            validate_password(pw)
        return pw

    @transaction.atomic
    def save(self, commit=True):
        member = super().save(commit=False)
        member.partner = self.partner
        first, _, last = member.name.strip().partition(' ')
        user = User(is_staff=False, is_superuser=False) if member._state.adding else member.user
        user.username = self.cleaned_data['username']
        user.email, user.first_name, user.last_name = member.email, first[:150], last[:150]
        if self.cleaned_data.get('password'):
            user.set_password(self.cleaned_data['password'])
        user.is_active = member.is_active
        user.save()
        member.user = user
        member.save()
        self.save_m2m()
        return member


@partner_required
@owner_only
def team(request):
    members = request.partner.team.select_related('user').prefetch_related('projects')
    return render(request, 'bizpartners/portal/team.html', _ctx(request, 'team', members=members))


@partner_required
@owner_only
def team_form(request, pk=None):
    member = get_object_or_404(PartnerTeamMember, pk=pk, partner=request.partner) if pk else None
    form = TeamMemberForm(request.POST or None, instance=member, partner=request.partner)
    if request.method == 'POST' and form.is_valid():
        saved = form.save()
        messages.success(request, f'{saved.name} saved. They sign in at the partner portal as "{saved.user.username}".'
                         if member is None else f'{saved.name} updated.')
        return redirect('bizpartners_portal:team')
    return render(request, 'bizpartners/portal/team_form.html', _ctx(request, 'team', form=form, editing=member))


@partner_required
@owner_only
@require_POST
def team_toggle(request, pk):
    member = get_object_or_404(PartnerTeamMember, pk=pk, partner=request.partner)
    member.is_active = not member.is_active
    member.save(update_fields=['is_active'])
    member.user.is_active = member.is_active
    member.user.save(update_fields=['is_active'])
    messages.success(request, f"{member.name} can {'sign in again' if member.is_active else 'no longer sign in'}.")
    return redirect('bizpartners_portal:team')


@partner_required
@owner_only
@require_POST
def team_remove(request, pk):
    member = get_object_or_404(PartnerTeamMember, pk=pk, partner=request.partner)
    name = member.name
    try:
        member.user.delete()  # takes the member with it; their issues and messages stay
    except ProtectedError:  # the login is tied to records elsewhere: switch it off instead
        member.user.is_active = False
        member.user.save(update_fields=['is_active'])
        member.delete()
    messages.success(request, f'{name} removed from your team.')
    return redirect('bizpartners_portal:team')
