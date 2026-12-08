"""Shipped wording for academic project students: the Academic Project
Guidance Agreement (₹2,500 a month) and the Project Certificate template.

Migration 0060 creates both on deploy if absent; the
`seed_academic_project` command refreshes them (--force overwrites HR edits).
"""
from decimal import Decimal

AGREEMENT_TYPE = 'academic_project'
AGREEMENT_NAME = 'Academic Project Guidance Agreement'
AGREEMENT_VERSION = 'v1.0'
DEFAULT_FEE = Decimal('2500.00')

INTRO = (
    "Dear Student,\n"
    "Thank you for choosing Ralfiz Technologies for your final year academic project. We will guide "
    "you from start to finish: choosing and building the project, writing the project report, and "
    "preparing for your viva.\n"
    "Please read the terms below and confirm that you accept them."
)

GUIDANCE_BULLETS = [
    'Help choosing a project topic and preparing the synopsis',
    'Project guidance: design, development, testing and review sessions with our mentors',
    'Report creation guidance: structure, chapters, diagrams and formatting to your university format',
    'Viva preparation: explaining your project, likely questions and a mock viva',
    'Learning materials and references relevant to your project',
]

SECTIONS = [
    {
        'no': 1,
        'title': 'Academic Project Guidance',
        'body': 'Ralfiz Technologies offers you guidance for your final year academic project, covering:',
        'bullets': GUIDANCE_BULLETS,
        'footnote': 'By accepting, you agree to follow the guidelines set out in this document until '
                    'your project is completed.',
    },
    {
        'no': 2,
        'title': 'Monthly Project Guidance Fee',
        'body': 'The fee covers the project, report and viva guidance described above.',
        'show_fee': True,
        'bullets': [],
    },
    {
        'no': 3,
        'title': 'Your Own Work',
        'body': 'This is your academic project, and the guidance is there to help you do it yourself. '
                'You are expected to:',
        'bullets': [
            'Build, understand and be able to explain every part of your project',
            'Write your project report in your own words, using the guidance given',
            'Follow your college and university rules on academic honesty',
            'Keep your college guide informed as your college requires',
        ],
        'callout': {
            'style': 'warn',
            'text': 'Ralfiz Technologies guides you; it does not write the project or the report for you. '
                    'You remain responsible for what you submit to your college.',
        },
    },
    {
        'no': 4,
        'title': 'Sessions & Attendance',
        'body': 'Guidance sessions are scheduled with you in advance. You are expected to:',
        'bullets': [
            'Attend the sessions scheduled for you, on time',
            'Inform your mentor in advance when you cannot attend',
            'Complete the work agreed at each session before the next one',
            'Mark your attendance and post short updates on the staff portal on the days you attend',
        ],
        'footnote': 'Sessions missed without notice are not repeated, and the fee for the month still applies.',
    },
    {
        'no': 5,
        'title': 'Duration',
        'body': 'Guidance runs from the date you accept this agreement until your project report is '
                'submitted and your viva is over, or until either side ends it in writing.',
        'bullets': [
            'The monthly fee applies for every month, or part of a month, in which guidance is given',
            'You may stop at any time by informing us in writing; fees already paid are not refunded',
        ],
    },
    {
        'no': 6,
        'title': 'Certificates',
        'body': 'On satisfactory completion of your project, and once all fees are paid:',
        'bullets': [
            'You receive a Project Certificate from Ralfiz Technologies',
            'You also receive an Internship Certificate if you opted for it when you enrolled',
            'Every certificate carries a QR code so your college or an employer can verify it online',
        ],
        'footnote': 'Certificates are issued only for work actually carried out with our guidance.',
    },
    {
        'no': 7,
        'title': 'Ownership & Confidentiality',
        'body': 'Your project is yours to submit for your degree. Learning materials, code samples and '
                'documents we share are for your learning only.',
        'bullets': [
            'Do not redistribute, publish or sell materials provided by Ralfiz Technologies',
            'Keep any company or client information you see confidential, during and after the project',
        ],
    },
    {
        'no': 8,
        'title': 'Conduct',
        'body': 'While at our office or on our channels you are expected to:',
        'bullets': [
            'Communicate respectfully with mentors, staff and other students',
            'Follow office rules and the instructions of your mentor',
            'Use company devices and networks only for your project work',
        ],
        'footnote': 'Serious misconduct may end the guidance without notice, and no certificate will be issued.',
    },
]

MONEY_COPY = {
    'fee': {
        'section_title': 'Monthly Project Guidance Fee',
        'section_body': 'The fee covers the project, report and viva guidance described in section 1.',
        'bullets': [],
        'amount_note': 'payable monthly by the student',
        'agreed_note': 'Agreed to the monthly project guidance fee of {amount}.',
        'confirm_suffix': 'and to pay the {amount} monthly project guidance fee',
    },
    'none': {
        'section_title': 'Project Guidance',
        'section_body': 'This project guidance carries no monthly fee.',
        'bullets': [],
        'amount_note': '',
        'agreed_note': 'This project guidance carries no monthly fee.',
        'confirm_suffix': '',
    },
}

CONFIRMATION = (
    'By selecting <strong>Accept project guidance</strong>, I confirm that I have read and understood the '
    'terms above. I will do my own project work, attend the sessions scheduled for me, and pay the '
    'monthly project guidance fee on time.'
)
CONFIRMATION_FREE = (
    'By selecting <strong>Accept project guidance</strong>, I confirm that I have read and understood the '
    'terms above. I will do my own project work and attend the sessions scheduled for me.'
)


def agreement_defaults():
    return {
        'agreement_type': AGREEMENT_TYPE,
        'heading': 'Academic Project Guidance Agreement',
        'eyebrow': 'FINAL YEAR PROJECT · BCA / BSc COMPUTER SCIENCE',
        'intro_html': INTRO,
        'sections': SECTIONS,
        'money_mode': 'fee',
        'money_copy': MONEY_COPY,
        'monthly_fee': DEFAULT_FEE,
        'fee_in_words': 'Rupees Two Thousand Five Hundred only',
        'fee_note': 'payable monthly by the student',
        'confirmation_html': CONFIRMATION,
        'confirmation_free_html': CONFIRMATION_FREE,
        'continue_label': 'Accept project guidance',
        'decline_label': 'Decline',
        'decision_heading': 'Your Decision',
        'accept_sub': 'start my project with Ralfiz Technologies',
        'decline_sub': 'do not take up project guidance',
        'accept_statement': 'I accept academic project guidance from Ralfiz Technologies',
        'decline_statement': 'I do not wish to take up academic project guidance',
        'accept_confirm_text': 'I confirm I have read and understood the terms, and I accept academic '
                               'project guidance from Ralfiz Technologies',
        'decline_heading': 'Decline Project Guidance',
        'decline_intro': 'You are about to inform Ralfiz Technologies that you do not wish to take up '
                         'academic project guidance.',
        'decline_button_label': 'Confirm my decision',
        'accepted_pill': 'Accepted',
        'declined_pill': 'Declined',
        'done_accepted_html': 'Your acceptance has been recorded. Welcome aboard! Your mentor will be in '
                              'touch to fix your first project session.',
        'done_declined_html': 'We have noted that you do not wish to take up project guidance. Thank you '
                              'for letting us know, and all the best for your project.',
        'require_college_fields': True,
        'college_fields_optional': False,
        'is_active': True,
    }


CERT_NAME = 'Academic Project - Student'
CERT_TITLE = 'PROJECT CERTIFICATE'
# {course_name} carries the project title on project certificates (see
# AcademicProject.issue_certificate), so the body names the project, not the degree.
CERT_BODY = (
    'This is to certify that **{salutation} {student_name}** of '
    '**{college_name}** has successfully completed the academic project titled **"{course_name}"** at '
    '**Ralfiz Technologies** from **{start_date}** to **{end_date}**, under our guidance.\n\n'
    'During this period, {pronoun} designed, developed and documented the project with sincerity, and '
    '{possessive} conduct throughout was good.'
)
CERT_WISH = 'We wish {pronoun} success in {possessive} future academic and professional endeavors.'
