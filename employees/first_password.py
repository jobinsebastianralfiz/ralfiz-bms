"""The common first password, and choosing your own at the first sign-in.

HR may set one common password (Enrolments > Form options) that goes out in the
welcome message. Everyone who gets it knows everyone else's, so it only opens one
page: "choose your own password". Until that is done:

* web sessions are flagged at login and FirstPasswordMiddleware sends every
  other page there (the flag lives in the session, so normal requests cost no
  extra query);
* the mobile app login is refused (EmployeeTokenSerializer).
"""
import secrets

from django import forms
from django.contrib import messages
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.signals import user_logged_in
from django.dispatch import receiver
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters

SESSION_FLAG = 'must_change_password'
#: No 0/O, 1/l/I: the password is read off a phone and typed by hand.
PASSWORD_ALPHABET = 'abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789'
OPEN_PREFIXES = ('/staff/first-password/', '/staff/logout/', '/logout/', '/staff/manifest.webmanifest',
                 '/staff/sw.js', '/holidays/', '/static/', '/favicon')


def common_password():
    from .enrolment_models import EnrolmentSettings
    return EnrolmentSettings.get().common_password


def new_first_password():
    """(password, is_common): the common one when HR has set it, else a random one."""
    common = common_password()
    return (common, True) if common else (''.join(secrets.choice(PASSWORD_ALPHABET) for _ in range(10)), False)


def set_must_change(employee, value):
    if employee.must_change_password != value:
        employee.must_change_password = value
        employee.save(update_fields=['must_change_password'])


def must_change(user):
    employee = getattr(user, 'employee_profile', None)
    return bool(employee and employee.must_change_password)


@receiver(user_logged_in, dispatch_uid='first-password-flag')
def _flag_session(sender, request, user, **kwargs):
    if request is None or not hasattr(request, 'session'):
        return
    if must_change(user):
        request.session[SESSION_FLAG] = True
    else:
        request.session.pop(SESSION_FLAG, None)


class FirstPasswordMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if (request.session.get(SESSION_FLAG) and not request.path.startswith(OPEN_PREFIXES)
                and request.user.is_authenticated):
            if request.path.startswith(('/api/', '/notes/api/', '/mcp')):
                return JsonResponse({'detail': 'Choose your own password first.'}, status=403)
            return redirect('staff:first_password')
        return self.get_response(request)


class FirstPasswordForm(forms.Form):
    new_password = forms.CharField(strip=False)
    confirm_password = forms.CharField(strip=False)

    def __init__(self, user, *args, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)

    def clean_new_password(self):
        value = self.cleaned_data['new_password']
        if self.user.check_password(value) or value == common_password():
            raise forms.ValidationError('Choose a password different from the one we sent you.')
        validate_password(value, self.user)
        return value

    def clean(self):
        data = super().clean()
        if data.get('new_password') and data['new_password'] != data.get('confirm_password'):
            self.add_error('confirm_password', 'The two passwords do not match.')
        return data


@login_required(login_url='staff:login')
@never_cache
@sensitive_post_parameters()
def first_password(request):
    if not must_change(request.user):
        request.session.pop(SESSION_FLAG, None)
        return redirect('staff:dashboard')
    form = FirstPasswordForm(request.user, request.POST or None)
    if request.method == 'POST' and form.is_valid():
        request.user.set_password(form.cleaned_data['new_password'])
        request.user.save(update_fields=['password'])
        set_must_change(request.user.employee_profile, False)
        request.session.pop(SESSION_FLAG, None)
        update_session_auth_hash(request, request.user)
        messages.success(request, 'Your password is saved. Use it from now on.')
        return redirect('staff:dashboard')
    from .portal_views import ASSET_V
    return render(request, 'staff/first_password.html', {'form': form, 'asset_v': ASSET_V},
                  status=400 if form.errors else 200)
