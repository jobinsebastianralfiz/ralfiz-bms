import django.db.models.deletion
from django.db import migrations, models


def fill_partner(apps, schema_editor):
    JointInvoice = apps.get_model('bizpartners', 'JointInvoice')
    for inv in JointInvoice.objects.select_related('project').filter(partner__isnull=True):
        inv.partner_id = inv.project.partner_id
        inv.save(update_fields=['partner'])


class Migration(migrations.Migration):

    dependencies = [
        ('bizpartners', '0016_jointissueseen'),
    ]

    operations = [
        migrations.AddField(
            model_name='jointinvoice',
            name='partner',
            field=models.ForeignKey(null=True, on_delete=django.db.models.deletion.CASCADE, related_name='invoices',
                                    to='bizpartners.businesspartner'),
        ),
        migrations.RunPython(fill_partner, migrations.RunPython.noop),
        migrations.AlterField(
            model_name='jointinvoice',
            name='partner',
            field=models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='invoices',
                                    to='bizpartners.businesspartner'),
        ),
        migrations.AlterField(
            model_name='jointinvoice',
            name='project',
            field=models.ForeignKey(blank=True, help_text='Blank for a combined invoice covering several projects.',
                                    null=True, on_delete=django.db.models.deletion.CASCADE, related_name='invoices',
                                    to='bizpartners.jointproject'),
        ),
        migrations.AddField(
            model_name='jointinvoiceitem',
            name='project',
            field=models.ForeignKey(blank=True, help_text='On a combined invoice, the project this line is for.',
                                    null=True, on_delete=django.db.models.deletion.SET_NULL,
                                    related_name='invoice_lines', to='bizpartners.jointproject'),
        ),
    ]
