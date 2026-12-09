import json
from pathlib import Path

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from employees.models import Employee, Notification

from .models import Domain, Enrollment, Lesson, Student, Track
from .sanitize import clean_html


class StaffCourseTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser('sc_admin', 'a@example.com', 'pw')
        cls.track = Track.objects.create(id='sctest', code='SC', name='Learn Things', level='Beginner',
                                         status='Live', outline_date='', order_hint='', blurb='', tool='',
                                         guide_url='https://example.com', note='', category='development')
        dom = Domain.objects.create(id='scd0', track=cls.track, name='Start', weight='')
        cls.lesson = Lesson.objects.create(id='sc1', track=cls.track, domain=dom, num='1.1', title='First',
                                           minutes=10, content_html='<p>Hi</p>', lab_steps=['Do it'])
        people = {}
        for key, etype, role in (('intern', 'intern', 'intern'), ('project', 'project', 'intern'),
                                 ('staff', 'full_time', 'employee')):
            u = User.objects.create_user(f'sc_{key}', password='pw', first_name=key.title())
            people[key] = Employee.objects.create(user=u, employee_id=f'SC-{key}', employment_type=etype,
                                                  role=role, status='active')
        cls.people = people

    def assign(self, *keys):
        self.client.force_login(self.admin)
        return self.client.post(reverse('staff_course_assign', args=[self.track.pk]),
                                {'employees': [str(self.people[k].pk) for k in keys]}, follow=True)

    def test_hr_assigns_to_intern_project_student_and_employee(self):
        self.client.force_login(self.admin)
        page = self.client.get(reverse('staff_course', args=[self.track.pk]))
        self.assertContains(page, 'All interns')
        self.assertContains(page, 'All project students')
        self.assertContains(page, 'All employees')
        r = self.assign('intern', 'project', 'staff')
        self.assertContains(r, 'They have been notified')
        for e in self.people.values():
            self.assertTrue(Enrollment.objects.filter(student__user=e.user, track=self.track).exists())
            self.assertTrue(Notification.objects.filter(employee=e, title='New course for you').exists())
        self.assertContains(r, 'Not started')
        # Assigning again does not duplicate or re-notify.
        r = self.assign('intern')
        self.assertContains(r, 'Already had it')
        self.assertEqual(Notification.objects.filter(employee=self.people['intern']).count(), 1)

    def test_learner_sees_course_on_staff_portal_and_academy(self):
        self.assign('staff')
        self.client.force_login(self.people['staff'].user)
        home = self.client.get(reverse('staff:dashboard'))
        self.assertContains(home, 'All courses')
        self.assertContains(home, 'Learn Things')
        lst = self.client.get(reverse('staff:courses'))
        self.assertContains(lst, 'Learn Things')
        self.assertContains(lst, reverse('academy:track', args=[self.track.pk]))
        self.assertEqual(self.client.get(reverse('academy:track', args=[self.track.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse('academy:lesson', args=[self.lesson.pk])).status_code, 200)
        # Still a staff user: the staff portal is not taken over by the Academy.
        self.assertEqual(self.client.get(reverse('staff:dashboard')).status_code, 200)

    def test_unassigned_staff_have_no_courses_link(self):
        self.client.force_login(self.people['intern'].user)
        self.assertNotContains(self.client.get(reverse('staff:dashboard')), 'All courses')

    def test_remove_and_blocked_access(self):
        self.assign('intern')
        self.client.post(reverse('staff_course_remove', args=[self.track.pk, self.people['intern'].pk]))
        self.assertFalse(Enrollment.objects.filter(track=self.track).exists())
        Student.objects.filter(user=self.people['project'].user).delete()
        Student.objects.create(user=self.people['project'].user, status='inactive')
        r = self.assign('project')
        self.assertContains(r, 'Academy access is switched off')
        self.assertFalse(Enrollment.objects.filter(track=self.track).exists())

    def test_non_admin_cannot_assign(self):
        self.client.force_login(self.people['staff'].user)
        self.client.post(reverse('staff_course_assign', args=[self.track.pk]),
                         {'employees': [str(self.people['intern'].pk)]})
        self.assertFalse(Enrollment.objects.exists())


class ClaudeCoursePackageTests(TestCase):
    def test_package_is_complete_and_clean(self):
        t = json.loads((Path(__file__).parent / 'content' / 'claude.json').read_text(encoding='utf-8'))
        lessons = [l for d in t['domains'] for l in d['lessons']]
        self.assertEqual(len(lessons), 18)
        self.assertEqual(len({l['id'] for l in lessons}), 18)
        self.assertTrue(all(len(l['id']) <= 20 for l in lessons))
        self.assertEqual(sum(len(l['quiz']) for l in lessons), 53)
        for l in lessons:
            _, dropped = clean_html(l['contentHtml'])
            self.assertEqual(dropped, set(), l['id'])
            self.assertNotIn('[!', l['contentHtml'], l['id'])
            self.assertNotIn('data-widget', l['contentHtml'], l['id'])
            for q in l['quiz']:
                self.assertLess(q['answer'], len(q['options']))
