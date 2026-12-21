"""HR page to edit the wording of the agreements sent to interns.

Agreements already sent keep their own frozen copy, so a change here only
reaches links created afterwards.
"""
import re
from decimal import Decimal
from html import escape, unescape

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render

from employees.agreement_models import MONEY_FEE, MONEY_NONE, MONEY_STIPEND
from employees.models import AgreementTemplate

MODES = [
    (MONEY_FEE, 'When the intern pays a fee'),
    (MONEY_STIPEND, 'When we pay a stipend'),
    (MONEY_NONE, 'When it is free'),
]


def _to_edit(html):
    """Stored confirmation HTML -> plain text with *bold*, as on WhatsApp."""
    text = re.sub(r'</?(?:strong|b)>', '*', html or '')
    return unescape(re.sub(r'<[^>]+>', '', text))


def _to_html(text):
    return re.sub(r'\*([^*\n]+)\*', r'<strong>\1</strong>', escape(text, quote=False))


def _confirmation(template, mode):
    if mode == MONEY_NONE:
        return template.confirmation_free_html or template.confirmation_html
    return template.money_block(mode).get('confirmation_html') or template.confirmation_html


def _apply(template, post):
    """Put the posted wording on the template (not saved). Returns an error or ''."""
    def text(key):
        return (post.get(key) or '').replace('\r\n', '\n').strip()

    def lines(key):
        return [line.strip() for line in text(key).split('\n') if line.strip()]

    template.heading = text('heading')[:200]
    template.eyebrow = text('eyebrow')[:100]
    template.intro_html = text('intro')
    if not template.heading:
        return 'The title cannot be empty.'

    sections = []
    for i, old in enumerate(template.sections or []):
        section = dict(old)
        # The first section holds the accept/decline choice and the money
        # section holds the fee, so neither can be removed.
        if post.get(f's{i}_remove') and i and not section.get('show_fee'):
            continue
        if not section.get('show_fee'):
            section['title'] = text(f's{i}_title') or section.get('title', '')
            section['body'] = text(f's{i}_body')
            section['bullets'] = lines(f's{i}_bullets')
        section['footnote'] = text(f's{i}_footnote')
        box = text(f's{i}_box')
        if box:
            section['callout'] = {**(section.get('callout') or {'style': 'warn'}), 'text': box}
        else:
            section.pop('callout', None)
        sections.append(section)
    if text('new_title'):
        section = {'title': text('new_title'), 'body': text('new_body'), 'bullets': lines('new_bullets')}
        if text('new_box'):
            section['callout'] = {'style': 'warn', 'text': text('new_box')}
        sections.append(section)
    elif text('new_body') or text('new_bullets') or text('new_box'):
        return 'Give the new section a title.'
    for no, section in enumerate(sections, 1):
        section['no'] = no
    template.sections = sections

    copy = dict(template.money_copy or {})
    for mode, _label in MODES:
        block = template.money_block(mode)
        block.update({
            'section_title': text(f'{mode}_title') or block.get('section_title', ''),
            'section_body': text(f'{mode}_body'),
            'bullets': lines(f'{mode}_bullets'),
        })
        if mode != MONEY_NONE:
            block['amount_note'] = text(f'{mode}_amount_note')
        if mode == MONEY_FEE:
            block['notice_title'] = text('fee_notice_title')
            block['advance_note'] = text('fee_notice')
        confirmation = _to_html(text(f'{mode}_confirmation'))
        if mode == MONEY_NONE:
            template.confirmation_free_html = confirmation or template.confirmation_free_html
        elif confirmation:
            block['confirmation_html'] = confirmation
        copy[mode] = block
    if copy[MONEY_FEE]['notice_title'] and not copy[MONEY_FEE]['advance_note']:
        return 'Write the text for the red box, or clear its heading too.'
    template.money_copy = copy
    return ''


def _preview(request, template, mode):
    amount = template.monthly_fee or Decimal('1000')
    doc = template.build_snapshot(None if mode == MONEY_NONE else amount, money_mode=mode)
    return render(request, 'hr/agreement_wording_preview.html', {
        'doc': doc, 'sections': doc['sections'],
        'intro_lines': [p for p in (doc['intro_html'] or '').split('\n') if p.strip()],
        'mode_label': dict(MODES)[mode],
    })


@login_required
def wording_list(request):
    return render(request, 'hr/agreement_wording_list.html', {
        'templates': AgreementTemplate.objects.filter(is_active=True),
    })


@login_required
def wording_edit(request, pk):
    template = get_object_or_404(AgreementTemplate, pk=pk)
    if request.method == 'POST':
        error = _apply(template, request.POST)
        preview = request.POST.get('preview')
        if not error and preview in dict(MODES):
            return _preview(request, template, preview)
        if not error:
            template.save()
            messages.success(request, 'Wording saved. Agreements you send from now on will use it.')
            return redirect('agreement_wording_edit', pk=pk)
        messages.error(request, f'{error} Nothing was saved.')

    return render(request, 'hr/agreement_wording_edit.html', {
        'template': template,
        'sections': [{**s, 'i': i, 'fixed': i == 0, 'points': '\n'.join(s.get('bullets') or [])}
                     for i, s in enumerate(template.sections or [])],
        'modes': [{'key': key, 'label': label, **template.money_block(key),
                   'points': '\n'.join(template.money_block(key).get('bullets') or []),
                   'confirmation': _to_edit(_confirmation(template, key))} for key, label in MODES],
        'new': request.POST,
    })
