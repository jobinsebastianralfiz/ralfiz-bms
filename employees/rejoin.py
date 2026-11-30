"""Bringing a previous intern or employee back on a new offer.

Their old profile and login are reused, so attendance, payslips, tests and
certificates stay in one place. The period they are coming back from is kept
as an EmploymentPeriod, and its resignation letters are frozen first: those
letters read the profile, which is about to say something new.
"""
from datetime import timedelta

from django.db import models, transaction
from django.utils import timezone


class EmploymentPeriod(models.Model):
    """An earlier stint, written when the person is taken on again."""
    employee = models.ForeignKey('employees.Employee', on_delete=models.CASCADE, related_name='past_periods')
    employment_type = models.CharField(max_length=10)
    designation = models.CharField(max_length=100, blank=True)
    department = models.CharField(max_length=20, blank=True)
    monthly_salary = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    started_on = models.DateField()
    ended_on = models.DateField(null=True, blank=True)
    offer = models.OneToOneField('employees.InternOffer', on_delete=models.SET_NULL, null=True, blank=True,
                                 related_name='closed_period', help_text='The offer that brought them back')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-started_on']

    @property
    def type_label(self):
        from .models import Employee
        return dict(Employee.EMPLOYMENT_TYPE_CHOICES).get(self.employment_type, self.employment_type)


def rejoin_candidates():
    """Profiles an offer may be linked to. Never an admin login: accepting an
    offer must not be a way to switch one of those back on or reset it."""
    from .models import Employee
    return (Employee.objects.select_related('user').filter(role__in=('intern', 'employee'))
            .exclude(user__is_superuser=True).exclude(user__is_staff=True)
            .order_by('user__first_name', 'employee_id'))


def suggest_profile(phone, email):
    """The one profile with this phone or email. Nothing when it is ambiguous."""
    digits = ''.join(c for c in phone or '' if c.isdigit())[-10:]
    email = (email or '').strip().lower()
    found = [e for e in rejoin_candidates()
             if (len(digits) == 10 and ''.join(c for c in e.phone or '' if c.isdigit())[-10:] == digits)
             or (email and (e.user.email or '').lower() == email)]
    return found[0] if len(found) == 1 else None


def last_day_before(employee, new_start):
    """When the period now ending finished, or None when nobody recorded it."""
    res = (employee.resignations.filter(status='approved', snapshot_joined_on=None)
           .order_by('-approved_at').first())
    if res and res.final_date and employee.joining_date <= res.final_date:
        return min(res.final_date, new_start - timedelta(days=1))
    return new_start - timedelta(days=1) if employee.status in ('active', 'on_leave') else None


@transaction.atomic
def rejoin(offer, joining_date, password=''):
    """Reopen the linked profile on the terms of an approved offer.

    Raises ValueError with a message HR can act on.
    """
    from .models import Employee
    from .offer_models import InternOffer

    offer = InternOffer.objects.select_for_update().get(pk=offer.pk)
    if offer.status != InternOffer.STATUS_APPROVED:
        raise ValueError('Approve the offer before activating the profile.')
    if offer.rejoined_at:
        raise ValueError('The profile has already been activated for this offer.')
    if not offer.employee_id:
        raise ValueError('Link the offer to their earlier profile first.')
    emp = rejoin_candidates().filter(pk=offer.employee_id).first()
    if emp is None:
        raise ValueError('That profile cannot be used: it is an admin, owner or partner login.')
    if joining_date <= emp.joining_date:
        raise ValueError(f'The new joining date must be after their earlier one ({emp.joining_date:%d %b %Y}).')
    if any(not r.is_expired for r in emp.resignations.filter(status__in=('sent', 'opened', 'submitted'))):
        raise ValueError('They have an open resignation. Approve or cancel it first.')

    EmploymentPeriod.objects.create(
        employee=emp, employment_type=emp.employment_type, designation=emp.designation,
        department=emp.department, monthly_salary=emp.monthly_salary, started_on=emp.joining_date,
        ended_on=last_day_before(emp, joining_date), offer=offer)
    for res in emp.resignations.filter(snapshot_joined_on=None):
        if res.status in res.OPEN_STATUSES:  # expired links: a fresh start needs a fresh one
            res.status = res.STATUS_CANCELLED
        res.freeze()

    emp.employment_type = offer.employment_type if offer.is_employee else 'intern'
    emp.role = 'employee' if offer.is_employee else 'intern'
    emp.designation = offer.position[:100]
    emp.department = offer.department or emp.department
    emp.work_mode = offer.work_mode
    emp.monthly_salary = offer.amount if offer.money_mode in ('salary', 'stipend') else None
    emp.hourly_rate = None
    emp.joining_date = joining_date
    emp.status = 'active'
    emp.phone = offer.phone or emp.phone
    emp.address = offer.address or emp.address
    emp.save()

    user = emp.user
    user.is_active = True
    if offer.email and not user.email:
        user.email = offer.email
    if password:
        user.set_password(password)
    user.save()
    team = getattr(user, 'team_profile', None)
    if team is not None and not team.is_active:
        team.is_active = True
        team.save(update_fields=['is_active'])

    offer.rejoined_at = timezone.now()
    offer.save(update_fields=['rejoined_at', 'updated_at'])
    return Employee.objects.get(pk=emp.pk)


@transaction.atomic
def link_profile(offer, profile):
    """Link an offer to an earlier profile, cancelling an enrolment it no longer needs.

    The offer keeps its cancelled enrolment, so a letter already released still
    reads the same. Returns True when an enrolment was cancelled.
    """
    from .enrolment_models import InternEnrolment
    cancelled = False
    if offer.enrolment_id:
        enrolment = InternEnrolment.objects.select_for_update().get(pk=offer.enrolment_id)
        if enrolment.status == InternEnrolment.STATUS_APPROVED:
            raise ValueError('Their enrolment is already approved, so a new profile exists for this offer.')
        if enrolment.status in (*InternEnrolment.OPEN_STATUSES, InternEnrolment.STATUS_SUBMITTED):
            enrolment.status = InternEnrolment.STATUS_CANCELLED
            enrolment.save(update_fields=['status', 'updated_at'])
            cancelled = True
    offer.employee = profile
    offer.save(update_fields=['employee', 'updated_at'])
    return cancelled
