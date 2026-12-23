"""Handover links: the staff pages that make and track one, and the public page
the client opens with the link plus a passcode. See handover_models.py."""
import logging
import time
from datetime import datetime, time as clock

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.text import slugify
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods, require_POST

from bizpartners.models import JointCredential, JointProject

from .handover_models import (
    MAX_FAILED_ATTEMPTS, UNLOCK_SECONDS, HandoverEvent, HandoverLink, default_handover_expiry,
    generate_passcode,
)
from .handover_steps import parse_steps
from .models import Credential, Project
from .security import client_ip

logger = logging.getLogger(__name__)
RELATED = ('project__client', 'joint_project__partner')


def _log(link, kind, request, user=None):
    HandoverEvent.objects.create(
        link=link, kind=kind, user=user, ip_address=client_ip(request) or None,
        user_agent=request.META.get('HTTP_USER_AGENT', '')[:300])


def _notify_owners(link, title, body):
    """Tell the owners. Never blocks the client's page."""
    try:
        from employees.models import Employee, Notification
        from employees.utils import send_push_notification
        for owner in Employee.objects.filter(status='active', role__in=('owner', 'partner')):
            Notification.objects.create(
                employee=owner, title=title, body=body, notification_type='general',
                data={'kind': 'handover', 'handover_id': str(link.pk)})
            send_push_notification(owner, title, body)
    except Exception:  # noqa: BLE001
        logger.exception('Could not notify owners about handover %s', link.pk)


# ---------------------------------------------------------------------------
# Staff
# ---------------------------------------------------------------------------

class HandoverForm(forms.ModelForm):
    expires_on = forms.DateField(label='Closes on')

    class Meta:
        model = HandoverLink
        fields = ['title', 'repo_url', 'instructions', 'env_text', 'credentials', 'joint_credentials', 'max_views']

    def __init__(self, *args, project, **kwargs):
        super().__init__(*args, **kwargs)
        # Only this project's credentials: another client's can never be ticked.
        if isinstance(project, JointProject):
            vault = (Credential.objects.filter(project_id=project.linked_project_id, is_active=True)
                     if project.linked_project_id else Credential.objects.none())
            joint = project.credentials.all()
        else:
            vault, joint = Credential.objects.filter(project=project), JointCredential.objects.none()
        self.fields['credentials'].queryset = vault
        self.fields['joint_credentials'].queryset = joint
        self.fields['max_views'].min_value = 1
        # Spaces and blank lines at the ends of a pasted file are the user's own.
        self.fields['env_text'].strip = False

    def clean_max_views(self):
        value = self.cleaned_data['max_views']
        if value == 0:
            raise forms.ValidationError('Use 1 or more, or leave it blank for no limit.')
        return value

    def clean_expires_on(self):
        day = self.cleaned_data['expires_on']
        if day < timezone.localdate():
            raise forms.ValidationError('Choose today or a later date.')
        return day

    def clean(self):
        data = super().clean()
        if not self.errors and not (data.get('credentials') or data.get('joint_credentials') or (data.get('env_text') or '').strip()
                                    or data.get('instructions')):
            raise forms.ValidationError('Add at least one credential, the .env contents or the installation steps.')
        return data

    def save(self, commit=True):
        self.instance.expires_at = timezone.make_aware(
            datetime.combine(self.cleaned_data['expires_on'], clock(23, 59, 59)))
        return super().save(commit)


def _form_page(request, project, link):
    """`project` is a core Project or a bizpartners JointProject."""
    joint = isinstance(project, JointProject)
    name = project.title if joint else project.name
    # Used for the page's names and links before anything is saved.
    shell = link or (HandoverLink(joint_project=project) if joint else HandoverLink(project=project))
    initial = {'expires_on': timezone.localdate(link.expires_at if link else default_handover_expiry())}
    if link is None:
        initial.update(title=f'{name} handover'[:200],
                       repo_url=project.code_repo_url if joint else project.github_repo)
    form = HandoverForm(request.POST or None, instance=link, project=project, initial=initial)
    if request.method == 'POST' and form.is_valid():
        creating = link is None
        with transaction.atomic():
            form.instance.joint_project = project if joint else None
            form.instance.project = None if joint else project
            if creating:
                form.instance.created_by = request.user
            saved = form.save()
            _log(saved, 'created' if creating else 'edited', request, request.user)
        messages.success(request, 'Handover link is ready. Send the link and the passcode separately.'
                         if creating else 'Handover details saved. The link and passcode are the same.')
        return redirect('handover_detail', pk=saved.pk)

    def choices(field):
        ticked = {str(v) for v in (form[field].value() or [])}
        return [(field, c, str(c.pk) in ticked) for c in form.fields[field].queryset]

    return render(request, 'handover/form.html', {
        'form': form, 'link': link, 'shell': shell, 'joint': joint, 'project': project,
        'credentials': choices('joint_credentials') + choices('credentials'),
    }, status=400 if form.errors else 200)


@login_required
@never_cache
@sensitive_post_parameters()
def handover_new(request, pk):
    return _form_page(request, get_object_or_404(Project.objects.select_related('client'), pk=pk), None)


@login_required
@never_cache
@sensitive_post_parameters()
def handover_new_joint(request, pk):
    project = get_object_or_404(JointProject.objects.select_related('partner', 'linked_project'), pk=pk)
    return _form_page(request, project, None)


@login_required
@never_cache
@sensitive_post_parameters()
def handover_edit(request, pk):
    link = get_object_or_404(HandoverLink.objects.select_related(*RELATED), pk=pk)
    if link.status != HandoverLink.STATUS_ACTIVE:
        messages.error(request, 'This link is closed. Create a new one instead.')
        return redirect('handover_detail', pk=pk)
    return _form_page(request, link.target, link)


@login_required
@never_cache
def handover_detail(request, pk):
    link = get_object_or_404(HandoverLink.objects.select_related(*RELATED, 'created_by'), pk=pk)
    return render(request, 'handover/detail.html', {
        'link': link, 'url': link.public_url(request),
        'mailto_url': link.mailto_url(request), 'whatsapp_url': link.passcode_whatsapp_url(),
        'events': link.events.select_related('user')[:50],
        'history': link.target.handover_links.exclude(pk=link.pk),
        'max_failed': MAX_FAILED_ATTEMPTS,
    })


@login_required
@require_POST
def handover_passcode(request, pk):
    """A new passcode: unlocks a locked link and shuts out anyone using the old one."""
    link = get_object_or_404(HandoverLink, pk=pk, status=HandoverLink.STATUS_ACTIVE)
    link.passcode = generate_passcode()
    link.failed_attempts = 0
    link.save(update_fields=['passcode', 'failed_attempts', 'updated_at'])
    _log(link, 'passcode', request, request.user)
    messages.success(request, 'New passcode made. The old one no longer works.')
    return redirect('handover_detail', pk=pk)


@login_required
@require_POST
def handover_cancel(request, pk):
    link = get_object_or_404(HandoverLink, pk=pk, status=HandoverLink.STATUS_ACTIVE)
    link.status = HandoverLink.STATUS_CANCELLED
    link.save(update_fields=['status', 'updated_at'])
    _log(link, 'cancelled', request, request.user)
    messages.success(request, 'Link cancelled. The client can no longer open it.')
    return redirect('handover_detail', pk=pk)


# ---------------------------------------------------------------------------
# Public - no login; needs the secret link and the passcode
# ---------------------------------------------------------------------------

def _private(response):
    """Keep the page out of caches, search engines and other sites' logs.
    same-origin, not no-referrer: the latter makes browsers send Origin: null,
    which fails Django's CSRF check on every form here."""
    response['Cache-Control'] = 'no-store, private'
    response['Referrer-Policy'] = 'same-origin'
    response['X-Robots-Tag'] = 'noindex, nofollow, noarchive'
    return response


def _session_key(link):
    return f'handover:{link.pk}'


def _is_unlocked(request, link):
    saved = request.session.get(_session_key(link)) or {}
    return (link.is_live and saved.get('key') == link.unlock_key
            and 0 <= time.time() - saved.get('at', 0) < UNLOCK_SECONDS)


def _is_our_staff(request):
    return request.user.is_authenticated and (request.user.is_staff or request.user.is_superuser)


def _get_link(token):
    return get_object_or_404(HandoverLink.objects.select_related(*RELATED), token=token)


def _closed(request, link):
    return _private(render(request, 'handover/closed.html', {'link': link}))


def _try_passcode(request, token):
    """Returns (link, ok). The row is locked so parallel guesses are all counted."""
    preview = _is_our_staff(request)
    with transaction.atomic():
        get_object_or_404(HandoverLink.objects.select_for_update(), token=token)
        link = _get_link(token)
        if not link.can_unlock:
            return link, False
        if not link.check_passcode(request.POST.get('passcode', '')[:50]):
            link.failed_attempts += 1
            link.save(update_fields=['failed_attempts', 'updated_at'])
            _log(link, 'wrong', request)
            if link.is_locked:
                _log(link, 'locked', request)
            return link, False
        link.failed_attempts = 0
        # Our own staff checking the page is not the client opening it.
        if not preview:
            link.view_count += 1
            _log(link, 'opened', request)
        link.save(update_fields=['failed_attempts', 'view_count', 'updated_at'])
    request.session[_session_key(link)] = {'key': link.unlock_key, 'at': int(time.time())}
    if not preview and link.view_count == 1:
        _notify_owners(link, 'Handover page opened',
                       f'{link.recipient.name} opened "{link.title}" for the first time.')
    return link, True


@require_http_methods(['GET', 'POST'])
@sensitive_post_parameters('passcode')
def handover_public(request, token):
    link = _get_link(token)
    if request.method == 'POST':
        link, ok = _try_passcode(request, token)
        if ok:
            return _private(redirect('handover_public', token=token))
        if link.is_live and link.is_locked and link.failed_attempts == MAX_FAILED_ATTEMPTS:
            _notify_owners(link, 'Handover page locked',
                           f'"{link.title}" was locked after {MAX_FAILED_ATTEMPTS} wrong passcodes.')
        if not link.can_unlock:
            return _closed(request, link)
        return _private(render(request, 'handover/passcode.html', {
            'link': link, 'error': True, 'left': MAX_FAILED_ATTEMPTS - link.failed_attempts}, status=403))

    if _is_unlocked(request, link):
        return _private(render(request, 'handover/view.html', {
            'link': link, 'credentials': link.logins(), 'steps': parse_steps(link.instructions), 'minutes': UNLOCK_SECONDS // 60,
            'preview': _is_our_staff(request)}))
    if not link.can_unlock:
        return _closed(request, link)
    return _private(render(request, 'handover/passcode.html', {'link': link}))


def handover_env(request, token):
    link = _get_link(token)
    if not _is_unlocked(request, link) or not link.env_text:
        return _private(redirect('handover_public', token=token))
    if not _is_our_staff(request):
        _log(link, 'env', request)
    # Browsers drop the dot from a file called ".env", so give it a real name.
    response = HttpResponse(link.env_text.replace('\r\n', '\n'), content_type='text/plain; charset=utf-8')
    response['Content-Disposition'] = f'attachment; filename="{slugify(link.project_name) or "project"}.env"'
    response['X-Content-Type-Options'] = 'nosniff'
    return _private(response)


@require_POST
def handover_confirm(request, token):
    link = _get_link(token)
    # A staff preview must not close the client's link.
    if not _is_unlocked(request, link) or _is_our_staff(request):
        return _private(redirect('handover_public', token=token))
    now = timezone.now()
    closed = HandoverLink.objects.filter(pk=link.pk, status=HandoverLink.STATUS_ACTIVE).update(
        status=HandoverLink.STATUS_CONFIRMED, confirmed_at=now, updated_at=now)
    request.session.pop(_session_key(link), None)
    if closed:
        _log(link, 'confirmed', request)
        _notify_owners(link, 'Handover received',
                       f'{link.recipient.name} saved everything from "{link.title}". The link is closed.')
    return _private(redirect('handover_public', token=token))
