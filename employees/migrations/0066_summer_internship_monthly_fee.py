"""The summer internship fee is monthly, counted from the joining date, not one payment,
runs from March to May, and is Monday to Friday or on flexible days.
Only wording still as 0065 shipped it is replaced; agreements already sent keep theirs."""
from django.db import migrations

OLD = {
    'section_title': 'Internship Fee',
    'section_body': 'The fee is one payment for the whole 120 hours. It is not charged every month. '
                    'It covers:',
    'amount_note': 'one payment for the full 120 hours',
    'advance_note': 'The fee you pay is not refunded, even if you cancel or leave early. Paying it before '
                    'you join confirms your slot. If you tell us before your joining date, you may move to '
                    'a later date once, and the payment moves with you.',
    'agreed_note': 'Agreed to the one-time internship fee of {amount}.',
    'confirm_suffix': 'and to pay the one-time internship fee of {amount}, which is not refundable',
}

OLD_HOURS_LINE = 'At 6 hours a day (10:00 AM to 4:00 PM), 120 hours is about 20 working days'


def update(apps, schema_editor):
    from employees import summer_internship_seed as s

    new = s.money_copy()['fee']
    for template in apps.get_model('employees', 'AgreementTemplate').objects.filter(
            agreement_type=s.AGREEMENT_TYPE):
        copy = dict(template.money_copy or {})
        fee = dict(copy.get('fee') or {})
        fee.pop('once', None)
        fee['from_joining'] = True
        for key, old in OLD.items():
            if fee.get(key) == old:
                fee[key] = new[key]
        fee['confirmation_html'] = (fee.get('confirmation_html') or '').replace(
            'and pay the internship fee. I', 'and pay the monthly internship fee on time. I')
        copy['fee'] = fee
        template.money_copy = copy
        sections = [dict(section) for section in template.sections or []]
        for section in sections:
            if section.get('body') == 'The internship is for a total of 120 hours:':
                section['body'] = s.DURATION_BODY
                section['bullets'] = [s.HOURS_LINE if b == OLD_HOURS_LINE else b for b in section.get('bullets', [])]
            elif 'Working days are Monday to Saturday' in section.get('bullets', []):
                section.update(s.WORKING_DAYS)
        template.sections = sections
        template.save(update_fields=['money_copy', 'sections'])


class Migration(migrations.Migration):
    dependencies = [('employees', '0065_summer_internship_agreement')]
    operations = [migrations.RunPython(update, migrations.RunPython.noop)]
