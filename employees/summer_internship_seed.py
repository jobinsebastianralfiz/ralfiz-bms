"""The Summer Internship Agreement: 120 hours, no stipend, a monthly fee counted from the joining date.

Shared by the migration that adds it and its tests. HR edits the wording at
/hr/agreements/wording/, so nothing here overwrites a saved agreement.
"""
from copy import deepcopy
from decimal import Decimal

from .agreement_models import LEARNING_BULLETS, default_money_copy
from .management.commands.seed_new_joinee_agreement import SECTIONS as JOINEE_SECTIONS

NAME = 'Summer Internship Agreement - 120 Hours'
VERSION = 'v1.0'
AGREEMENT_TYPE = 'summer_internship'
DEFAULT_FEE = Decimal('2500')

DURATION_BODY = 'The internship is for a total of 120 hours, completed between March and May:'
HOURS_LINE = ('At 6 hours a day (10:00 AM to 4:00 PM), 120 hours is 20 days: about 4 weeks from Monday to Friday, '
              'or about 7 weeks at 3 days a week')
WORKING_DAYS = {
    'title': 'Working Days & Hours',
    'body': 'You may choose one of these schedules when you join:',
    'bullets': [
        'Regular: Monday to Friday, 10:00 AM to 4:00 PM',
        'Flexible: fixed days of your choice, for example 3 days a week, 10:00 AM to 4:00 PM',
        'Flexible days are agreed with your coordinator before you start, and any change is agreed in advance',
        'Saturday and Sunday are holidays, along with public holidays and company-declared holidays',
    ],
    'footnote': 'You are expected to attend on all your agreed days unless you have prior permission or an '
                'approved leave.',
}
NO_STIPEND = 'No stipend, salary or allowance is paid for this internship'

INTRO = (
    'We are glad to confirm your place in the Ralfiz Technologies Summer Internship. '
    'It is a 120-hour program for students, with practical work, guidance from our team and '
    'learning materials to build your technical and professional skills.\n'
    'Please read the terms below and confirm whether you accept this internship.'
)


def _joinee(title):
    return deepcopy(next(s for s in JOINEE_SECTIONS if s['title'] == title))


def _sections():
    attendance = _joinee('Attendance & Punctuality')
    attendance['footnote'] = ('Repeated absence without prior communication may lead to the internship being '
                              'ended before 120 hours are completed.')
    conduct = _joinee('Company Policy & Professional Conduct')
    conduct['footnote'] = ('Any serious violation of company policies may result in termination of the '
                           'internship without notice.')
    sections = [
        {
            'title': 'Internship Offer',
            'body': 'Ralfiz Technologies offers you a place in its 120-hour Summer Internship. '
                    'I confirm that I would like to:',
            'bullets': [],
            'footnote': 'By accepting, you agree to follow the internship policies and guidelines set out in '
                        'this document for the whole of the internship.',
        },
        {
            'title': 'Duration: 120 Hours',
            'body': DURATION_BODY,
            'bullets': [
                'Your start date and reporting location are as communicated to you separately in writing',
                HOURS_LINE,
                'Hours are counted from your attendance on the staff portal, so check in and check out every day',
                'Hours missed through leave or absence are not counted and must be completed on later days',
                'The internship ends when you complete 120 hours. Any extension is agreed separately in writing',
            ],
            'footnote': 'Either party may end the internship early by giving reasonable notice in writing to '
                        'the other.',
        },
        {
            'title': 'Internship Fee',
            'body': 'The fee supports the learning and guidance provided during the internship:',
            'show_fee': True,
            'bullets': [],
        },
        deepcopy(WORKING_DAYS),
        attendance,
        _joinee('Work & Learning Responsibilities'),
        _joinee('Learning Materials'),
        conduct,
        _joinee('Confidentiality & Ownership of Work'),
        {
            'title': 'Completion & Certificate',
            'body': 'An internship certificate is issued when you:',
            'bullets': [
                'Complete the full 120 hours',
                'Take part satisfactorily and finish the work assigned to you',
                'Follow the internship policies and maintain professional conduct',
                'Clear any internship fee due',
            ],
            'footnote': 'This is an internship and training arrangement. It does not create a contract of '
                        'employment, or a promise of a job, with Ralfiz Technologies.',
        },
    ]
    for no, section in enumerate(sections, 1):
        section['no'] = no
    return sections


def money_copy():
    copy = default_money_copy()
    copy['fee'] = {
        # Months run from the joining date (5 April to 4 May is one month), so
        # 120 hours finished within a month are charged once.
        'from_joining': True,
        'section_title': 'Monthly Internship Fee',
        'section_body': 'The fee is monthly, counted from your joining date. If you complete the 120 hours '
                        'within one month, you pay for one month only. If the internship runs longer, the fee '
                        'is payable for each further month that starts. It covers:',
        'bullets': [*LEARNING_BULLETS, NO_STIPEND],
        'amount_note': 'for each month of the internship, counted from your joining date',
        'notice_title': 'The fee is non-refundable',
        'advance_note': "Any fee you pay is not refunded, even if you cancel or leave early. The first month's "
                        'fee, paid before you join, confirms your slot. If you tell us before your joining '
                        'date, you may move to a later date once, and the payment moves with you.',
        'agreed_note': 'Agreed to the monthly internship fee of {amount}.',
        'confirm_suffix': 'and to pay the {amount} monthly internship fee, which is not refundable',
        'confirmation_html': _confirmation(
            'and pay the monthly internship fee on time. I understand that <strong>the fee is not '
            'refundable</strong>, that <strong>no stipend is paid</strong>,'),
    }
    copy['none'] = {
        'section_title': 'Learning Support & Guidance',
        'section_body': 'This internship carries no fee and no stipend. The learning and guidance provided '
                        'includes:',
        'bullets': [*LEARNING_BULLETS, NO_STIPEND],
        'amount_note': '',
        'agreed_note': 'This internship carries no fee and no stipend.',
        'confirm_suffix': '',
    }
    return copy


def _confirmation(money):
    return (
        'By selecting <strong>Accept the internship</strong>, I confirm that I have read and understood the '
        'above terms and conditions. I agree to complete 120 hours, follow the internship policies, complete '
        f'assigned work, {money} and that this internship does not by itself create an offer of employment.'
    )


def agreement_defaults():
    free = _confirmation('and take part regularly. I understand that <strong>no stipend is paid</strong>,')
    return {
        'agreement_type': AGREEMENT_TYPE,
        'heading': 'Summer Internship Agreement',
        'eyebrow': 'SUMMER INTERNSHIP - 120 HOURS',
        'intro_html': INTRO,
        'sections': _sections(),
        'money_mode': 'fee',
        'money_copy': money_copy(),
        'monthly_fee': DEFAULT_FEE,
        'confirmation_html': free,
        'confirmation_free_html': free,
        'continue_label': 'Accept the internship',
        'decline_label': 'Decline the internship',
        'decision_heading': 'Internship Offer Decision',
        'accept_sub': 'join the 120-hour Summer Internship',
        'decline_sub': 'do not take up this internship',
        'accept_statement': 'I accept the Summer Internship offered by Ralfiz Technologies',
        'decline_statement': 'I do not wish to take up this internship',
        'accept_confirm_text': 'I confirm I have read and understood the terms, and I accept this 120-hour '
                               'internship with Ralfiz Technologies',
        'decline_heading': 'Decline the Internship',
        'decline_intro': 'You are about to inform Ralfiz Technologies that you do not wish to take up '
                         'this internship.',
        'decline_button_label': 'Confirm my decision',
        'accepted_pill': 'Accepted',
        'declined_pill': 'Declined',
        'done_accepted_html': 'Your acceptance of the Summer Internship with Ralfiz Technologies has been '
                              'recorded. Our team will be in touch about your start date and joining details.',
        'done_declined_html': 'We have noted that you do not wish to take up this internship. '
                              'Thank you for letting us know, and we wish you all the best.',
        'require_college_fields': True,
        'college_fields_optional': False,
        'is_active': True,
    }
