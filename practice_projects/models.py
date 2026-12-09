"""Practice Projects: auto-graded coding exercises for interns.

These are TRAINING exercises, not client work. Nothing here links to
core.Project / core.Task, and practice projects never appear in client project
lists, dashboards or the connector's project tools. Every name and label says
"Practice" so the two can't be confused.

Package bytes live in the database (packages are at most 5 MB), so the grading
worker, a separate Railway service with no access to the web service's volume,
can read them.
"""
import uuid

from django.conf import settings
from django.db import models


class PracticeProject(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    slug = models.SlugField(max_length=80)
    title = models.CharField(max_length=200)
    level = models.CharField(max_length=40, blank=True)
    estimated_hours = models.CharField(max_length=20, blank=True)
    module = models.CharField(max_length=100, help_text='File the intern submits, e.g. invoice.py')
    readme_md = models.TextField()
    manifest = models.JSONField()
    # Full upload, including solution/. HR download only.
    package_zip = models.BinaryField()
    # manifest + tests/ only: what the grader receives. Never contains solution/.
    grader_zip = models.BinaryField()
    # README + starter/ + tests/ + requirements.txt: what the intern downloads.
    starter_zip = models.BinaryField()
    # Test names found in tests/ at upload; a grader report with other names is rejected.
    expected_tests = models.JSONField(default=list)
    pass_percentage = models.PositiveSmallIntegerField(default=70)
    max_attempts = models.PositiveSmallIntegerField(default=10)
    timeout_seconds = models.PositiveSmallIntegerField(default=120)
    has_solution = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    version = models.PositiveIntegerField(default=1)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
                                   blank=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['title', '-version']
        verbose_name = 'practice project'
        constraints = [models.UniqueConstraint(fields=['slug', 'version'], name='uniq_practice_slug_version')]
        permissions = [('manage_practice', 'Can upload, assign and review practice projects')]

    def __str__(self):
        return f'{self.title} (v{self.version})'


class PracticeAssignment(models.Model):
    class Status(models.TextChoices):
        ASSIGNED = 'assigned', 'Assigned'
        IN_PROGRESS = 'in_progress', 'In progress'
        PASSED = 'passed', 'Passed, awaiting review'
        APPROVED = 'approved', 'Approved'
        NEEDS_CHANGES = 'needs_changes', 'Needs changes'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey(PracticeProject, on_delete=models.PROTECT, related_name='assignments')
    assignee = models.ForeignKey('employees.Employee', on_delete=models.CASCADE,
                                 related_name='practice_assignments')
    mentor = models.ForeignKey('employees.Employee', on_delete=models.SET_NULL, null=True, blank=True,
                               related_name='practice_mentoring')
    assigned_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
                                    blank=True, related_name='+')
    due_date = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.ASSIGNED)
    best_percentage = models.DecimalField(max_digits=5, decimal_places=1, default=0)
    attempts_used = models.PositiveSmallIntegerField(default=0)
    extra_attempts = models.PositiveSmallIntegerField(default=0, help_text='Granted by the mentor')
    mentor_score = models.PositiveSmallIntegerField(null=True, blank=True, help_text='0-10 code quality')
    mentor_feedback = models.TextField(blank=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    xp_reward = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'practice assignment'
        constraints = [models.UniqueConstraint(fields=['project', 'assignee'], name='uniq_practice_assignee')]

    def __str__(self):
        return f'{self.project.title} → {self.assignee}'

    @property
    def max_attempts(self):
        return self.project.max_attempts + self.extra_attempts

    @property
    def attempts_left(self):
        return max(self.max_attempts - self.attempts_used, 0)

    @property
    def final_score(self):
        """0.7 x best auto % + 0.3 x mentor score; auto % alone until the mentor scores it."""
        if self.mentor_score is None:
            return None
        w = getattr(settings, 'PRACTICE_AUTO_WEIGHT', 0.7)
        return round(float(self.best_percentage) * w + self.mentor_score * 10 * (1 - w), 1)


class PracticeSubmission(models.Model):
    class Status(models.TextChoices):
        QUEUED = 'queued', 'Queued'
        RUNNING = 'running', 'Checking'
        DONE = 'done', 'Checked'
        ERROR = 'error', 'Could not check'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    assignment = models.ForeignKey(PracticeAssignment, on_delete=models.CASCADE, related_name='submissions')
    attempt_no = models.PositiveSmallIntegerField()
    code = models.TextField()
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.QUEUED)
    passed = models.PositiveSmallIntegerField(default=0)
    total = models.PositiveSmallIntegerField(default=0)
    percentage = models.DecimalField(max_digits=5, decimal_places=1, default=0)
    result = models.JSONField(null=True, blank=True)
    # Patterns that could fake a result (writing the report, exiting early). Shown to the mentor.
    flags = models.JSONField(default=list, blank=True)
    error = models.TextField(blank=True)
    grader_tries = models.PositiveSmallIntegerField(default=0)
    submitted_at = models.DateTimeField(auto_now_add=True)
    graded_at = models.DateTimeField(null=True, blank=True)
    locked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-submitted_at']
        verbose_name = 'practice submission'
        indexes = [models.Index(fields=['status', 'submitted_at'], name='practice_sub_queue')]

    def __str__(self):
        return f'{self.assignment} #{self.attempt_no}'
