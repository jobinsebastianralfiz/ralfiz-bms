"""Built-in wording for offer letters: the opening letter and the terms, for
interns and employees, in a short one-page layout and a full layout with a
separate Terms and Conditions section.

{placeholders} are filled from the offer when the letter is printed, so a
duration or notice period typed once reads the same everywhere.
"""

PLACEHOLDERS = ('name', 'position', 'company', 'joining_date', 'duration', 'working_hours', 'compensation',
                'salary', 'notice', 'probation', 'location', 'work_mode', 'department')

LETTERS = {
    'intern': (
        'We are pleased to offer you an internship at {company} as {position}. We were impressed by your '
        'interest and enthusiasm, and we look forward to helping you build practical skills on real projects.'),
    'employee': (
        'We are pleased to offer you employment at {company} as {position}. We were impressed by your skills '
        'and experience, and we believe you will make a strong contribution to our team.'),
    'intern_full': '\n\n'.join((
        'With reference to your application and the subsequent interview, we are pleased to offer you an '
        'internship position at {company} as {position}. Your initial posting will be: {location}.',
        'Your internship will be effective from {joining_date}. Your working hours are {working_hours}.',
        'During the internship period, you will work on real projects under the guidance of experienced mentors. '
        'This internship is designed to provide practical industry exposure and enhance your technical and '
        'professional skills.',
        'The internship will be for a duration of {duration} from the date of joining. {compensation} Based on '
        'your performance and the company’s requirements, the Management may consider extending your internship '
        'or offering a permanent position.',
        'We are excited to welcome you to the Ralfiz team and are confident that your contributions will be '
        'valuable. We look forward to working with you and hope this internship provides you with a rewarding '
        'and enriching experience.')),
    'employee_full': '\n\n'.join((
        'With reference to your application and the subsequent interview, we are pleased to offer you the '
        'position of {position} at {company}. Your initial posting will be: {location}.',
        'Your employment will be effective from {joining_date}. Your working hours are {working_hours}.',
        '{compensation}',
        'You will report to your manager in the {department} team, and your responsibilities will be explained to '
        'you on joining. They may change from time to time in line with the needs of the company.',
        'We are excited to welcome you to the Ralfiz team and are confident that your contributions will be '
        'valuable. We look forward to a long and rewarding association with you.')),
}


def _t(title, text, on=True):
    return {'title': title, 'text': text, 'on': on}


def _plain(on, off):
    return [_t('', x) for x in on] + [_t('', x, False) for x in off]


INTERN_TERMS = (
    'This internship is a learning programme and is not an offer of employment.',
    'You will follow office timings and mark your attendance every working day through the '
    'Ralfiz staff portal.',
    'Leave must be applied for through the staff portal and approved in advance.',
    'You will keep all client, project and company information confidential, during and after '
    'the internship.',
    'Work you create during the internship belongs to Ralfiz Technologies and its clients.',
    'An internship certificate is issued on successful completion, subject to attendance and '
    'performance.',
    'Ralfiz Technologies may end the internship early for misconduct or repeated unapproved '
    'absence.',
    'This offer is subject to you completing the enrolment form with a valid ID proof.',
)

DOCUMENTS = (
    'Please bring the following documents on your joining day:\n\n'
    '- Copies of all educational certificates mentioned in your application or bio-data\n'
    '- Proof of previous employment or salary details (if applicable)\n'
    '- Relieving certificate from previous employer (if applicable)\n'
    '- Two recent passport-size photographs\n'
    '- Valid ID proof and address proof\n'
    '- Bank account details (if applicable)')

TERMS = {
    'intern': _plain(INTERN_TERMS, (
        'You may be asked to bring your own laptop.',
        'The internship fee is not refundable once the internship has started.',
        'A stipend, where offered, depends on attendance and performance.',
        'Good performance may lead to an offer of employment, which is not guaranteed.',
        'You will not take up another internship or job during this period without written approval.',
    )),
    'employee': _plain((
        'Your salary is paid monthly, after statutory deductions where they apply and adjustment for unpaid leave.',
        'Your employment is confirmed in writing after a satisfactory probation period, where one applies.',
        'After confirmation, either side may end the employment by giving {notice} notice in writing.',
        'You will follow office timings and mark your attendance every working day through the Ralfiz staff portal.',
        'Leave must be applied for through the staff portal and approved in advance, as per company policy.',
        'You will keep all client, project and company information confidential, during and after your employment.',
        'Work you create during your employment belongs to Ralfiz Technologies and its clients.',
        'On leaving, you will hand over your work and return all company property before final settlement.',
        'Ralfiz Technologies may end the employment without notice for serious misconduct.',
        'This offer is subject to verification of your ID, education and previous employment documents.',
    ), (
        'During probation, either side may end the employment by giving 15 days notice in writing.',
        'You will not take up other paid work without written approval.',
        'For 12 months after leaving, you will not solicit our clients or staff.',
        'Your salary is reviewed once a year, based on performance.',
        'A laptop is provided for work and remains company property.',
        'You may be asked to work from a client site or another office when needed.',
    )),
    'intern_full': [
        _t('Confidentiality Agreement',
           'You will be required to sign a confidentiality agreement, committing to maintain the confidentiality of '
           'all company information, client data, project details, and proprietary materials obtained during the '
           'internship period.'),
        _t('Code of Conduct',
           'Adherence to the company’s code of conduct, policies, and professional ethics is mandatory at all times. '
           'Any violation of company policies or misconduct may result in disciplinary action, including immediate '
           'termination of the internship.'),
        _t('Working Hours', 'Your regular working hours will be {working_hours}.'),
        _t('Compensation',
           '{compensation}\n\nBased on satisfactory performance, commitment, and organizational requirements, the '
           'management may consider offering an extension or a permanent position at {company}.'),
        _t('Leave and Reporting',
           '- You are entitled to 2 casual leaves during the internship period.\n'
           '- Any leave taken without prior approval or proper reporting will be treated as unauthorized leave.\n'
           '- Unauthorized or repeated unreported leave may lead to disciplinary action or immediate termination of '
           'the internship.\n'
           '- All leave requests must be communicated to and approved by the reporting manager in advance.'),
        _t('Termination',
           'This internship is a temporary training and learning arrangement. Either party may terminate the '
           'internship at any time, with or without cause.\n\n'
           'The company reserves the right to terminate the internship immediately in cases involving:\n\n'
           '- Unsatisfactory performance\n- Misconduct or policy violations\n'
           '- Unauthorized absence or unreported leave\n- Breach of confidentiality or company rules'),
        _t('Notice Period',
           'If you intend to leave the internship before its scheduled completion, we request that you provide a '
           'minimum notice period of {notice}.\n\nFailure to provide adequate notice may affect future references, '
           'certification, or consideration for employment opportunities at {company}.'),
        _t('Joining Documents', DOCUMENTS),
        _t('Long-Term Association',
           'We encourage a productive and successful internship experience. Based on your performance, dedication, '
           'and the company’s requirements, there may be opportunities for internship extension or a permanent role '
           'within {company} in the future.'),
        _t('Intellectual Property',
           'All code, designs, documents and other work you create during the internship belong to {company} and '
           'its clients.', False),
        _t('Internship Certificate',
           'An internship certificate is issued on successful completion, subject to attendance and performance.', False),
        _t('Laptop and Equipment', 'You may be asked to bring your own laptop. Company equipment must be returned '
           'in good condition on your last day.', False),
    ],
    'employee_full': [
        _t('Confidentiality Agreement',
           'You will be required to sign a confidentiality agreement, committing to maintain the confidentiality of '
           'all company information, client data, project details, and proprietary materials, during and after your '
           'employment.'),
        _t('Code of Conduct',
           'Adherence to the company’s code of conduct, policies, and professional ethics is mandatory at all times. '
           'Any violation of company policies or misconduct may result in disciplinary action, including termination '
           'of employment.'),
        _t('Working Hours', 'Your regular working hours will be {working_hours}.'),
        _t('Probation', 'You will be on probation for {probation} from the date of joining. Your employment is '
           'confirmed in writing on satisfactory completion of the probation period.'),
        _t('Compensation', '{compensation}\n\nSalary is paid monthly, after statutory deductions where they apply '
           'and adjustment for unpaid leave.'),
        _t('Leave and Reporting',
           '- Leave must be applied for through the staff portal and approved by your reporting manager in advance.\n'
           '- Any leave taken without prior approval or proper reporting will be treated as unauthorized leave.\n'
           '- Repeated unauthorized leave may lead to disciplinary action.'),
        _t('Intellectual Property',
           'All code, designs, documents and other work you create during your employment belong to {company} and '
           'its clients.'),
        _t('Termination and Notice Period',
           'After confirmation, either party may end the employment by giving {notice} notice in writing.\n\n'
           'The company reserves the right to terminate the employment immediately in cases involving:\n\n'
           '- Serious misconduct or policy violations\n- Breach of confidentiality\n'
           '- False information in your application or documents'),
        _t('Joining Documents', DOCUMENTS),
        _t('Exit Formalities', 'On leaving, you will hand over your work, return all company property and complete '
           'the no-due form before final settlement.'),
        _t('Other Employment', 'You will not take up other paid work without written approval.', False),
        _t('Salary Review', 'Your salary is reviewed once a year, based on your performance.', False),
        _t('Background Verification', 'This offer is subject to verification of your ID, education and previous '
           'employment documents.', False),
    ],
}

EMAIL = '''Dear {name},

Greetings from {company}.

We are pleased to inform you that you have been selected for the position of {position} at {company}.

Please find attached your {Kind} Offer Letter along with the terms and conditions. We request you to review the document carefully and confirm your acceptance online:
{link}

You may also confirm by replying to this email.

{about}

We are excited to welcome you to our team. If you have any questions or require further clarification, please feel free to contact us.

Congratulations once again, and welcome aboard!

Regards,
{company}'''

EMAIL_ABOUT = {
    'intern': 'Your internship will provide you with practical exposure and real-world project experience under the '
              'guidance of our team, and we look forward to supporting you throughout your learning journey at {company}.',
    'employee': 'We believe your skills and experience will make a strong contribution to our work, and we look '
                'forward to growing together.',
}


# ---- Terms are stored as text: one per line, or "## Title" sections ----

def clean_rows(rows):
    """Valid, de-duplicated [{title, text, on}] from whatever the browser posted."""
    clean, seen = [], set()
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            continue
        title = ' '.join(str(row.get('title') or '').split())[:120]
        text = str(row.get('text') or '').replace('\r', '').strip()[:4000]
        key = (title.casefold(), text.casefold())
        if text and key not in seen:
            seen.add(key)
            clean.append(_t(title, text, bool(row.get('on'))))
    return clean[:80]


def parse_terms(terms):
    """[{title, text}] from the stored text."""
    terms = (terms or '').replace('\r', '')
    if not any(line.startswith('##') for line in terms.split('\n')):
        return [{'title': '', 'text': line.strip()} for line in terms.split('\n') if line.strip()]
    blocks = []
    for line in terms.split('\n'):
        if line.startswith('##'):
            blocks.append([line[2:].strip(), []])
        else:
            if not blocks:
                blocks.append(['', []])
            blocks[-1][1].append(line)
    return [{'title': title, 'text': '\n'.join(lines).strip()} for title, lines in blocks
            if title or '\n'.join(lines).strip()]


def text_parts(text):
    """Split a section into paragraphs and bullet lists for the templates."""
    parts = []
    for line in text.split('\n'):
        line = line.strip()
        if line[:2] in ('- ', '• ', '* '):
            if not parts or 'items_list' not in parts[-1]:
                parts.append({'items_list': []})
            parts[-1]['items_list'].append(line[2:].strip())
        elif line:
            parts.append({'p': line})
    return parts
