"""Add the advance-fee terms to the new joinee agreement (shown only when the intern
pays a fee), leaving every other word HR may have edited alone. Creates the
agreement when it was never seeded. Agreements already sent keep their own copy."""
from django.db import migrations


def add_note(apps, schema_editor):
    from employees.management.commands import seed_new_joinee_agreement as s

    AgreementTemplate = apps.get_model('employees', 'AgreementTemplate')
    found = AgreementTemplate.objects.filter(agreement_type='internship_new_joinee')
    if not found.exists():
        AgreementTemplate.objects.create(name=s.NAME, version=s.VERSION, **s.agreement_defaults())
        return
    for template in found:
        copy = dict(template.money_copy or {})
        fee = dict(copy.get('fee') or {})
        if fee.get('advance_note'):
            continue
        fee['advance_note'] = s.ADVANCE_NOTE
        copy['fee'] = fee
        template.money_copy = copy
        template.save(update_fields=['money_copy'])


class Migration(migrations.Migration):
    dependencies = [('employees', '0062_academic_project_board_chat_github')]
    operations = [migrations.RunPython(add_note, migrations.RunPython.noop)]
