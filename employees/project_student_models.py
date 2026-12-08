"""Academic project students: final-year BCA / BSc CS students who pay a
monthly fee for project guidance, report guidance and viva preparation.

A project student is an Employee with employment_type='project' and
role='intern', so the staff portal, login confinement, agreements, monthly
fees and receipts all work for them exactly as for interns. What is
different lives here: the project itself, how far along it is, and which
certificates they get (the project certificate always, the internship
certificate only if they opted in).
"""
import uuid
from pathlib import Path

from django.contrib.auth.models import User
from django.db import models
from django.utils import timezone

PROJECT_EMPLOYMENT_TYPE = 'project'
ABSTRACT_EXTS = ('.pdf', '.docx')


def _private():
    from .enrolment_models import private_storage
    return private_storage()


def abstract_path(instance, filename):
    return f'academic_projects/{instance.pk}/abstract{Path(filename).suffix.lower()[:6]}'


class AcademicProject(models.Model):
    STAGE_SYNOPSIS = 'synopsis'
    STAGE_DEVELOPMENT = 'development'
    STAGE_REPORT = 'report'
    STAGE_VIVA = 'viva'
    STAGE_COMPLETED = 'completed'
    STAGE_CHOICES = [
        (STAGE_SYNOPSIS, 'Topic & synopsis'),
        (STAGE_DEVELOPMENT, 'Project development'),
        (STAGE_REPORT, 'Project report'),
        (STAGE_VIVA, 'Viva preparation'),
        (STAGE_COMPLETED, 'Completed'),
    ]
    STAGE_KEYS = [k for k, _ in STAGE_CHOICES]
    #: What the student should be doing now, shown on their Home.
    STAGE_TIPS = {
        STAGE_SYNOPSIS: 'Choose your topic with your mentor and write the synopsis for your college.',
        STAGE_DEVELOPMENT: 'Build your project one module at a time and show your mentor at every session.',
        STAGE_REPORT: 'Write your project report chapter by chapter, in your university format.',
        STAGE_VIVA: 'Practise explaining your project and answering the likely viva questions.',
        STAGE_COMPLETED: 'Your project is complete. Well done! Your certificates are below.',
    }

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee = models.OneToOneField('employees.Employee', on_delete=models.CASCADE,
                                    related_name='academic_project')

    title = models.CharField(max_length=300, blank=True, help_text='Blank until the topic is decided')
    technology = models.CharField(max_length=200, blank=True, help_text='e.g. Python Django, PHP MySQL, Flutter')
    abstract = models.TextField(blank=True)
    team_members = models.TextField(blank=True, help_text='Other students on the same project, one per line')
    college_guide = models.CharField(max_length=200, blank=True, help_text='Internal guide at the college')
    mentor = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True,
                               related_name='mentored_projects', help_text='Our guide for this project')

    stage = models.CharField(max_length=12, choices=STAGE_CHOICES, default=STAGE_SYNOPSIS)
    submission_date = models.DateField(null=True, blank=True, help_text='College report submission date')
    viva_date = models.DateField(null=True, blank=True)
    completed_on = models.DateField(null=True, blank=True)

    wants_internship_certificate = models.BooleanField(
        default=False, help_text='Opted in: also gets an internship certificate, on top of the project one.')
    project_certificate = models.ForeignKey('employees.Certificate', on_delete=models.SET_NULL, null=True,
                                            blank=True, related_name='+')
    internship_certificate = models.ForeignKey('employees.Certificate', on_delete=models.SET_NULL, null=True,
                                               blank=True, related_name='+')

    abstract_file = models.FileField(upload_to=abstract_path, storage=_private, blank=True, max_length=200,
                                     help_text='The abstract or synopsis as a PDF or Word file')
    abstract_file_name = models.CharField(max_length=200, blank=True)

    #: The student's own board in Projects (tasks + weekly sprints), made on first use.
    board = models.OneToOneField('core.Project', on_delete=models.SET_NULL, null=True, blank=True,
                                 related_name='academic_project')
    #: The AI's sprint plan, waiting for a mentor to review before it goes on the board.
    plan_draft = models.JSONField(null=True, blank=True)
    plan_drafted_at = models.DateTimeField(null=True, blank=True)
    plan_created_at = models.DateTimeField(null=True, blank=True)

    github_repo = models.URLField(blank=True, help_text='https://github.com/owner/repo')
    github_invited_at = models.DateTimeField(null=True, blank=True)
    github_invited_as = models.CharField(max_length=39, blank=True)

    notes = models.TextField(blank=True, help_text='Internal notes, never shown to the student')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.employee} - {self.title or "Project not named yet"}'

    @property
    def title_or_placeholder(self):
        return self.title or 'Topic not decided yet'

    @property
    def stage_index(self):
        return self.STAGE_KEYS.index(self.stage) if self.stage in self.STAGE_KEYS else 0

    @property
    def percent(self):
        return round(self.stage_index * 100 / (len(self.STAGE_KEYS) - 1))

    def steps(self):
        """Every stage with done / current flags, for the progress stepper."""
        at = self.stage_index
        return [{'key': k, 'label': label, 'done': i < at or self.stage == self.STAGE_COMPLETED,
                 'current': i == at and self.stage != self.STAGE_COMPLETED}
                for i, (k, label) in enumerate(self.STAGE_CHOICES)]

    @property
    def current_tip(self):
        return self.STAGE_TIPS.get(self.stage, '')

    @property
    def team_list(self):
        return [line.strip() for line in (self.team_members or '').splitlines() if line.strip()]

    @property
    def days_to_submission(self):
        if not self.submission_date:
            return None
        return (self.submission_date - timezone.localdate()).days

    def set_stage(self, stage):
        if stage not in self.STAGE_KEYS:
            raise ValueError('Unknown stage.')
        self.stage = stage
        if stage == self.STAGE_COMPLETED and not self.completed_on:
            self.completed_on = timezone.localdate()
        elif stage != self.STAGE_COMPLETED:
            self.completed_on = None

    # ---- Certificates ----
    def certificates_due(self):
        """(kind, label, certificate or None) for every certificate this student gets."""
        rows = [('project', 'Project Certificate', self._live(self.project_certificate))]
        if self.wants_internship_certificate:
            rows.append(('inter', 'Internship Certificate', self._live(self.internship_certificate)))
        return rows

    @staticmethod
    def _live(cert):
        return cert if cert and cert.status == 'published' else None

    def issue_certificate(self, kind, template, salutation, by, college_name=''):
        """Publish the project or internship certificate from the student's records.

        Re-issuing returns the one already published; one reverted to draft is
        published again rather than numbered a second time.
        """
        from .models import Certificate

        field = {'project': 'project_certificate', 'inter': 'internship_certificate'}.get(kind)
        if not field:
            raise ValueError('Unknown certificate.')
        if kind == 'inter' and not self.wants_internship_certificate:
            raise ValueError('This student did not opt in to the internship certificate.')
        existing = getattr(self, field)
        if existing and existing.status == 'published':
            return existing
        if existing and existing.status == 'draft':
            existing.status = 'published'
            existing.save(update_fields=['status'])
            return existing
        if template is None or template.certificate_type != kind:
            raise ValueError('Choose a certificate template of the right type.')

        emp = self.employee
        enrolment = getattr(emp, 'enrolment', None)
        start = emp.joining_date
        end = self.completed_on or timezone.localdate()
        if kind == 'project':
            course = self.title or 'Academic Project'
            position = 'Academic Project Student'
        else:
            course = self.technology or 'Software Development'
            position = f'{self.technology} Intern' if self.technology else 'Software Development Intern'
        cert = Certificate(
            template=template,
            certificate_type=kind,
            title=template.title,
            salutation=salutation,
            gender='female' if salutation in ('Ms.', 'Mrs.') else 'male',
            student_name=emp.full_name,
            register_number=getattr(enrolment, 'register_number', '') or '',
            college_name=(college_name or getattr(enrolment, 'college_name', '') or '')[:300],
            course_name=course[:200],
            position=position[:200],
            start_date=start,
            end_date=end,
            duration_days=(end - start).days + 1 if start and end and end >= start else None,
            mode={'onsite': 'offline', 'remote': 'online', 'hybrid': 'hybrid'}.get(emp.work_mode, 'offline'),
            body_text=template.body_text,
            wish_text=template.wish_text,
            date_of_issuance=timezone.localdate(),
            issued_by=by,
            status='published',
        )
        cert.save()
        if not emp.gender:
            emp.gender = cert.gender
            emp.save(update_fields=['gender'])
        setattr(self, field, cert)
        self.save(update_fields=[field, 'updated_at'])
        return cert


class ProjectChatMessage(models.Model):
    """One message in a project student's chat with their mentor and the office."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey(AcademicProject, on_delete=models.CASCADE, related_name='messages')
    sender = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name='+')
    from_student = models.BooleanField(default=False)
    body = models.TextField()
    read_at = models.DateTimeField(null=True, blank=True, help_text='When the other side first saw it')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at']

    def __str__(self):
        return f'{self.project.employee}: {self.body[:40]}'

    @property
    def sender_name(self):
        if self.from_student:
            return self.project.employee.full_name
        if self.sender:
            return self.sender.get_full_name() or self.sender.username
        return 'Ralfiz Technologies'


def is_project_student(employee):
    return bool(employee) and employee.employment_type == PROJECT_EMPLOYMENT_TYPE


def project_for(employee):
    """The student's AcademicProject, created on first use (HR may have made a
    project student by hand on the employee form rather than through enrolment)."""
    if not is_project_student(employee):
        return None
    project, _ = AcademicProject.objects.get_or_create(employee=employee)
    return project
