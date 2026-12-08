"""Seed the Academic Project Guidance Agreement (₹2,500/month) and the Project
Certificate template, so HR can use both right after deploy. Skips anything
already there; `manage.py seed_academic_project --force` refreshes them."""
from django.db import migrations


def seed(apps, schema_editor):
    from employees import project_student_seed as s

    AgreementTemplate = apps.get_model('employees', 'AgreementTemplate')
    if not AgreementTemplate.objects.filter(name=s.AGREEMENT_NAME, version=s.AGREEMENT_VERSION).exists():
        AgreementTemplate.objects.create(name=s.AGREEMENT_NAME, version=s.AGREEMENT_VERSION,
                                         **s.agreement_defaults())

    CertificateTemplate = apps.get_model('employees', 'CertificateTemplate')
    if not CertificateTemplate.objects.filter(certificate_type='project', is_active=True).exists():
        CertificateTemplate.objects.create(name=s.CERT_NAME, certificate_type='project', title=s.CERT_TITLE,
                                           body_text=s.CERT_BODY, wish_text=s.CERT_WISH)


def unseed(apps, schema_editor):
    from employees import project_student_seed as s

    AgreementTemplate = apps.get_model('employees', 'AgreementTemplate')
    template = AgreementTemplate.objects.filter(name=s.AGREEMENT_NAME, version=s.AGREEMENT_VERSION).first()
    if template and not template.requests.exists():
        template.delete()


class Migration(migrations.Migration):
    dependencies = [('employees', '0059_academic_project_students')]
    operations = [migrations.RunPython(seed, unseed)]
