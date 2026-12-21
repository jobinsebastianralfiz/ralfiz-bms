"""Add the 120-hour Summer Internship Agreement (one-time fee, no stipend)."""
from django.db import migrations, models


def seed(apps, schema_editor):
    from employees import summer_internship_seed as s

    AgreementTemplate = apps.get_model('employees', 'AgreementTemplate')
    if not AgreementTemplate.objects.filter(agreement_type=s.AGREEMENT_TYPE).exists():
        AgreementTemplate.objects.create(name=s.NAME, version=s.VERSION, **s.agreement_defaults())


class Migration(migrations.Migration):
    dependencies = [('employees', '0064_new_joinee_non_refundable')]
    operations = [
        migrations.AlterField(
            model_name='agreementtemplate', name='agreement_type',
            field=models.CharField(choices=[
                ('internship_continuation', 'Internship Continuation'),
                ('internship_new_joinee', 'Internship - New Joinee'),
                ('academic_project', 'Academic Project Guidance'),
                ('summer_internship', 'Summer Internship'),
                ('other', 'Other'),
            ], default='internship_continuation', max_length=30)),
        migrations.RunPython(seed, migrations.RunPython.noop),
    ]
