"""Say plainly, in a red box under the fee, that the fee is non-refundable in the new
joinee agreement, and stop the fee version confirming a stipend. Only wording still
as we shipped it is replaced; agreements already sent keep their own copy."""
from django.db import migrations

OLD_NOTE = (
    "The advance confirms your slot and is counted as your first month's fee. It is not refunded if "
    'you cancel. If you tell us before your joining date, you may move to a later date once, and the '
    'advance moves with you.'
)
OLD_SUFFIX = 'and to pay the applicable {amount} monthly internship fee'


def update(apps, schema_editor):
    from employees.management.commands import seed_new_joinee_agreement as s

    AgreementTemplate = apps.get_model('employees', 'AgreementTemplate')
    for template in AgreementTemplate.objects.filter(agreement_type='internship_new_joinee'):
        copy = dict(template.money_copy or {})
        fee = dict(copy.get('fee') or {})
        if fee.get('advance_note') in (None, '', OLD_NOTE, s.ADVANCE_NOTE):
            fee['advance_note'] = s.ADVANCE_NOTE
        fee.setdefault('notice_title', s.NOTICE_TITLE)
        if fee.get('confirm_suffix', OLD_SUFFIX) == OLD_SUFFIX:
            fee['confirm_suffix'] = s.CONFIRM_SUFFIX
        if template.confirmation_html == s.CONFIRMATION:
            fee.setdefault('confirmation_html', s.CONFIRMATION_FEE)
        copy['fee'] = fee
        template.money_copy = copy
        template.save(update_fields=['money_copy'])


class Migration(migrations.Migration):
    dependencies = [('employees', '0063_new_joinee_advance_note')]
    operations = [migrations.RunPython(update, migrations.RunPython.noop)]
