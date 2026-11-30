"""Give HR an Experience certificate template if there is no active one yet."""
from django.db import migrations

BODY = (
    'was employed with **Ralfiz Technologies** as **{position}** from **{start_date}** to **{end_date}**.\n\n'
    'During this period, {pronoun} carried out {possessive} responsibilities with sincerity and professionalism. '
    'We found {object_pronoun} to be dependable, hardworking and a valued member of our team, and '
    '{possessive} conduct throughout was good.\n\n'
    'We thank {object_pronoun} for {possessive} contribution and wish {object_pronoun} every success in '
    '{possessive} future career.'
)


def seed(apps, schema_editor):
    Template = apps.get_model('employees', 'CertificateTemplate')
    if not Template.objects.filter(certificate_type='exp', is_active=True).exists():
        Template.objects.create(name='Experience - Employee', certificate_type='exp',
                                title='EXPERIENCE CERTIFICATE', body_text=BODY, wish_text='')


class Migration(migrations.Migration):
    dependencies = [('employees', '0053_no_due_form')]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
