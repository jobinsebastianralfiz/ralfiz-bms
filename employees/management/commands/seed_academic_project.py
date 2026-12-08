"""Create or refresh the Academic Project Guidance Agreement and the Project
Certificate template. Pass --force to overwrite wording HR has since edited."""
from django.core.management.base import BaseCommand

from employees import project_student_seed as s
from employees.models import AgreementTemplate, CertificateTemplate


class Command(BaseCommand):
    help = 'Create or refresh the academic project agreement and certificate template.'

    def add_arguments(self, parser):
        parser.add_argument('--force', action='store_true')

    def handle(self, *args, **options):
        say = self.stdout.write if options.get('verbosity', 1) else (lambda *a, **k: None)
        template = AgreementTemplate.objects.filter(name=s.AGREEMENT_NAME, version=s.AGREEMENT_VERSION).first()
        if template is None:
            AgreementTemplate.objects.create(name=s.AGREEMENT_NAME, version=s.AGREEMENT_VERSION,
                                             **s.agreement_defaults())
            say(self.style.SUCCESS(f'Created "{s.AGREEMENT_NAME}".'))
        elif options['force']:
            for field, value in s.agreement_defaults().items():
                setattr(template, field, value)
            template.save()
            say(self.style.SUCCESS(f'Updated "{s.AGREEMENT_NAME}".'))
        else:
            say(self.style.WARNING(f'"{s.AGREEMENT_NAME}" exists. Pass --force to overwrite.'))

        cert = CertificateTemplate.objects.filter(name=s.CERT_NAME, certificate_type='project').first()
        if cert is None:
            CertificateTemplate.objects.create(name=s.CERT_NAME, certificate_type='project', title=s.CERT_TITLE,
                                               body_text=s.CERT_BODY, wish_text=s.CERT_WISH)
            say(self.style.SUCCESS(f'Created certificate template "{s.CERT_NAME}".'))
        elif options['force']:
            cert.title, cert.body_text, cert.wish_text = s.CERT_TITLE, s.CERT_BODY, s.CERT_WISH
            cert.save()
            say(self.style.SUCCESS(f'Updated certificate template "{s.CERT_NAME}".'))
