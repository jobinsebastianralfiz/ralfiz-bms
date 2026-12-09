import io
import json
import zipfile
from datetime import timedelta
from pathlib import Path
from unittest import mock

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from employees.models import Employee, Notification
from wallet.models import XPEntry

from . import services
from .management.commands import run_practice_grader as worker
from .models import PracticeAssignment, PracticeProject, PracticeSubmission

SAMPLES = Path(__file__).parent / 'sample_packages'
GST = (SAMPLES / '01_gst-invoice-engine.zip').read_bytes()


def make_zip(files):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as z:
        for name, text in files.items():
            z.writestr(name, text)
    return buf.getvalue()


MANIFEST = {'slug': 'tiny', 'title': 'Tiny', 'module': 'tiny.py', 'pass_percentage': 50, 'max_attempts': 2}
TINY = {
    'manifest.json': json.dumps(MANIFEST),
    'README.md': '# Tiny\n\nWrite `add`.\n\n<script>alert(1)</script>',
    'starter/tiny.py': 'def add(a, b):\n    raise NotImplementedError\n',
    'tests/test_tiny.py': 'from tiny import add\n\ndef test_one():\n    assert add(1, 1) == 2\n\n'
                          'class TestMore:\n    def test_two(self):\n        assert add(2, 2) == 4\n',
    'solution/tiny.py': 'def add(a, b):\n    return a + b\n',
}


def report(names_passed):
    tests = [{'name': n, 'passed': ok, 'message': '' if ok else 'AssertionError'} for n, ok in names_passed]
    passed = sum(ok for _, ok in names_passed)
    return {'status': 'done', 'passed': passed, 'total': len(tests),
            'percentage': round(100 * passed / len(tests), 1), 'tests': tests, 'log': 'log'}


class PackageTests(TestCase):
    def test_real_package_imports_without_solution_for_interns_or_grader(self):
        p = services.import_package(GST)
        self.assertEqual((p.slug, p.module, p.version, p.pass_percentage), ('gst-invoice-engine', 'invoice.py', 1, 70))
        self.assertEqual(len(p.expected_tests), 12)  # 12 functions, 14 results (parametrised)
        self.assertTrue(p.has_solution)
        starter = zipfile.ZipFile(io.BytesIO(bytes(p.starter_zip))).namelist()
        grader = zipfile.ZipFile(io.BytesIO(bytes(p.grader_zip))).namelist()
        self.assertFalse([n for n in starter + grader if 'solution' in n])
        self.assertIn('gst-invoice-engine/starter/invoice.py', starter)
        self.assertIn('gst-invoice-engine/requirements.txt', starter)
        self.assertEqual(sorted(grader), ['manifest.json', 'tests/test_invoice.py'])

    def test_all_sample_packages_import(self):
        for z in sorted(SAMPLES.glob('*.zip')):
            p = services.import_package(z.read_bytes())
            self.assertGreaterEqual(len(p.expected_tests), 5, z.name)

    def test_reupload_makes_new_version_and_hides_old(self):
        one = services.import_package(make_zip(TINY))
        two = services.import_package(make_zip(TINY))
        one.refresh_from_db()
        self.assertEqual((two.version, one.is_active, two.is_active), (2, False, True))
        self.assertEqual(two.expected_tests, ['test_one', 'test_two'])

    def test_bad_packages_are_rejected(self):
        cases = [
            (b'not a zip', 'not a zip'),
            (make_zip({k: v for k, v in TINY.items() if k != 'manifest.json'}), 'manifest.json is missing'),
            (make_zip({**TINY, 'manifest.json': '{bad'}), 'not valid JSON'),
            (make_zip({**TINY, 'manifest.json': json.dumps({'slug': 'x', 'title': 'x'})}), 'needs: module'),
            (make_zip({**TINY, 'manifest.json': json.dumps({**MANIFEST, 'module': '../x.py'})}), 'plain .py'),
            (make_zip({**TINY, '../evil.py': 'x'}), 'Unsafe path'),
            (make_zip({k: v for k, v in TINY.items() if k != 'starter/tiny.py'}), 'starter/tiny.py is missing'),
            (make_zip({k: v for k, v in TINY.items() if k != 'tests/test_tiny.py'}), 'tests/test_*.py'),
            (make_zip({**TINY, 'manifest.json': json.dumps({**MANIFEST, 'pass_percentage': 500})}), 'between'),
        ]
        for data, msg in cases:
            with self.subTest(msg=msg), self.assertRaisesMessage(services.PackageError, msg):
                services.import_package(data)

    def test_readme_is_sanitised(self):
        html = services.readme_html(TINY['README.md'])
        self.assertIn('<h1>Tiny</h1>', html)
        self.assertNotIn('<script', html)


class FlowBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser('pp_admin', 'a@example.com', 'pw')
        cls.mentor_user = User.objects.create_user('pp_mentor', password='pw', first_name='Mentor')
        cls.mentor = Employee.objects.create(user=cls.mentor_user, employee_id='PP00', role='employee',
                                             employment_type='full_time', status='active')
        cls.user = User.objects.create_user('pp_intern', password='pw', first_name='Anu')
        cls.intern = Employee.objects.create(user=cls.user, employee_id='PP01', employment_type='intern',
                                             role='intern', status='active')
        cls.other_user = User.objects.create_user('pp_other', password='pw')
        cls.other = Employee.objects.create(user=cls.other_user, employee_id='PP02', employment_type='intern',
                                            role='intern', status='active')
        cls.project = services.import_package(make_zip(TINY))

    def setUp(self):
        self.a = services.assign(self.project, [self.intern], mentor=self.mentor, xp_reward=50)[0]

    def submit(self, code='def add(a, b):\n    return a + b\n', name='tiny.py'):
        return services.submit(self.a, name, code.encode())


class SubmissionTests(FlowBase):
    def test_wrong_name_empty_and_binary_are_rejected(self):
        for name, data, msg in [('other.py', b'x = 1', 'named tiny.py'), ('tiny.py', b'  ', 'empty'),
                                ('tiny.py', b'\xff\xfe', 'UTF-8')]:
            with self.subTest(msg=msg), self.assertRaisesMessage(services.SubmissionError, msg):
                services.submit(self.a, name, data)
        self.a.refresh_from_db()
        self.assertEqual(self.a.attempts_used, 0)

    def test_one_at_a_time_and_attempt_limit(self):
        s = self.submit()
        self.assertEqual((s.attempt_no, s.status), (1, 'queued'))
        with self.assertRaisesMessage(services.SubmissionError, 'still being checked'):
            self.submit()
        services.save_result(s, report([('test_one', False), ('test_two', False)]))
        self.submit()
        PracticeSubmission.objects.update(status='done')
        with self.assertRaisesMessage(services.SubmissionError, 'all 2 attempts'):
            self.submit()

    def test_suspicious_code_is_flagged(self):
        s = self.submit('import os\nopen("report.xml", "w")\nos._exit(0)\n')
        self.assertEqual(len(s.flags), 2)
        self.assertEqual(self.submit.__self__.a.pk, s.assignment_id)


class ResultTests(FlowBase):
    def test_pass_moves_to_passed_and_tells_mentor(self):
        s = self.submit()
        services.save_result(s, report([('test_one', True), ('test_two', True)]))
        self.a.refresh_from_db()
        s.refresh_from_db()
        self.assertEqual((s.passed, s.total, float(s.percentage)), (2, 2, 100.0))
        self.assertEqual((self.a.status, float(self.a.best_percentage)), ('passed', 100.0))
        self.assertTrue(Notification.objects.filter(employee=self.mentor, title__contains='ready for review').exists())

    def test_fail_stays_in_progress_and_best_keeps_highest(self):
        s = self.submit()
        services.save_result(s, report([('test_one', True), ('test_two', False)]))  # 50% = pass mark
        self.a.refresh_from_db()
        self.assertEqual(self.a.status, 'passed')
        a2 = services.assign(self.project, [self.other])[0]
        s2 = services.submit(a2, 'tiny.py', b'x = 1')
        services.save_result(s2, report([('test_one', False), ('test_two', False)]))
        a2.refresh_from_db()
        self.assertEqual((a2.status, float(a2.best_percentage)), ('in_progress', 0.0))

    def test_forged_report_scores_zero_and_is_flagged(self):
        s = self.submit()
        forged = report([(f't{i}', True) for i in range(2)])
        services.save_result(s, forged)
        s.refresh_from_db()
        self.a.refresh_from_db()
        self.assertEqual((s.passed, float(s.percentage), self.a.status), (0, 0.0, 'in_progress'))
        self.assertIn("does not match", s.flags[-1])

    def test_report_that_does_not_add_up_is_rejected(self):
        s = self.submit()
        bad = report([('test_one', False), ('test_two', False)])
        bad['passed'] = 2
        services.save_result(s, bad)
        s.refresh_from_db()
        self.assertEqual(s.passed, 0)

    def test_parametrised_names_match(self):
        r = report([('test_one[a]', True), ('test_one[b]', True), ('test_two', True)])
        self.assertEqual(services.check_report(self.project, r), '')


@override_settings(GRADER_URL='http://grader.test', GRADER_TOKEN='tok')
class WorkerTests(FlowBase):
    def _resp(self, data):
        r = mock.Mock()
        r.json.return_value = data
        r.raise_for_status.return_value = None
        return r

    def test_worker_grades_and_sends_no_solution(self):
        s = self.submit()
        with mock.patch.object(worker.requests, 'post',
                               return_value=self._resp(report([('test_one', True), ('test_two', True)]))) as post:
            self.assertTrue(worker.run_once())
            self.assertFalse(worker.run_once())
        files = post.call_args.kwargs['files']
        self.assertEqual(post.call_args.kwargs['headers'], {'X-Grader-Token': 'tok'})
        names = zipfile.ZipFile(io.BytesIO(files['package'][1])).namelist()
        self.assertNotIn('solution/tiny.py', names)
        self.assertEqual(files['submission'][0], 'tiny.py')
        s.refresh_from_db()
        self.assertEqual((s.status, s.passed, s.grader_tries), ('done', 2, 1))

    def test_grader_down_retries_then_gives_attempt_back(self):
        s = self.submit()
        with mock.patch.object(worker.requests, 'post', side_effect=ConnectionError('down')):
            for _ in range(services.MAX_GRADER_TRIES):
                self.assertTrue(worker.run_once())
        s.refresh_from_db()
        self.a.refresh_from_db()
        self.assertEqual((s.status, s.grader_tries, self.a.attempts_used), ('error', 3, 0))
        self.assertIn('down', s.error)

    def test_stuck_running_job_is_taken_again(self):
        s = self.submit()
        PracticeSubmission.objects.filter(pk=s.pk).update(status='running',
                                                          locked_at=timezone.now() - timedelta(minutes=11))
        self.assertEqual(worker.claim_next().pk, s.pk)
        PracticeSubmission.objects.filter(pk=s.pk).update(status='running', locked_at=timezone.now())
        self.assertIsNone(worker.claim_next())


class ReviewTests(FlowBase):
    def test_approve_adds_pending_xp_and_reopen_withdraws_it(self):
        s = self.submit()
        services.save_result(s, report([('test_one', True), ('test_two', True)]))
        services.review(self.a, 'approve', score=8, feedback='Nice')
        self.a.refresh_from_db()
        self.assertEqual((self.a.status, self.a.final_score), ('approved', 94.0))
        xp = XPEntry.objects.get(employee=self.intern)
        self.assertEqual((xp.xp, xp.status, xp.source_kind), (50, 'pending', 'practice'))
        services.review(self.a, 'changes', score=8, feedback='Redo', extra_attempts=3)
        self.a.refresh_from_db()
        xp.refresh_from_db()
        self.assertEqual((self.a.status, self.a.max_attempts, xp.status), ('needs_changes', 5, 'rejected'))

    def test_final_score_waits_for_mentor(self):
        self.assertIsNone(self.a.final_score)


class PageTests(FlowBase):
    def test_hr_upload_assign_review_pages(self):
        self.client.force_login(self.admin)
        r = self.client.post(reverse('practice_list'),
                             {'file': SimpleUploadedFile('01.zip', GST, content_type='application/zip')})
        p = PracticeProject.objects.get(slug='gst-invoice-engine')
        self.assertRedirects(r, reverse('practice_detail', args=[p.pk]))
        self.assertContains(self.client.get(reverse('practice_list')), 'GST Invoice Engine')
        page = self.client.get(reverse('practice_detail', args=[p.pk]))
        self.assertContains(page, 'Give to interns')
        self.assertNotContains(page, '<script>alert')
        r = self.client.post(reverse('practice_assign', args=[p.pk]),
                             {'employees': [self.intern.pk], 'mentor': self.mentor.pk, 'xp_reward': '30'})
        a = PracticeAssignment.objects.get(project=p, assignee=self.intern)
        self.assertEqual((a.mentor, a.xp_reward), (self.mentor, 30))
        pkg = self.client.get(reverse('practice_package', args=[p.pk]))
        self.assertIn('solution/invoice.py', zipfile.ZipFile(io.BytesIO(pkg.content)).namelist())
        services.submit(a, 'invoice.py', b'import os\nos._exit(0)\n')
        page = self.client.get(reverse('practice_assignment', args=[a.pk]))
        self.assertContains(page, 'Check this code by eye')
        self.assertContains(page, 'os._exit(0)')
        r = self.client.post(reverse('practice_assignment', args=[a.pk]), {'decision': 'approve'})
        a.refresh_from_db()
        self.assertEqual(a.status, 'in_progress')  # approving needs a score
        self.client.post(reverse('practice_assignment', args=[a.pk]), {'decision': 'approve', 'mentor_score': '7'})
        a.refresh_from_db()
        self.assertEqual(a.status, 'approved')

    def test_interns_cannot_use_hr_pages(self):
        self.client.force_login(self.user)
        for url in [reverse('practice_list'), reverse('practice_package', args=[self.project.pk]),
                    reverse('practice_assignment', args=[self.a.pk])]:
            self.assertNotEqual(self.client.get(url).status_code, 200, url)

    def test_intern_pages_and_submit(self):
        self.client.force_login(self.user)
        home = self.client.get(reverse('staff:dashboard'))
        self.assertContains(home, reverse('staff:practice_list'))
        self.assertContains(self.client.get(reverse('staff:practice_list')), 'Tiny')
        page = self.client.get(reverse('staff:practice_detail', args=[self.a.pk]))
        self.assertContains(page, 'Download starter')
        self.assertNotContains(page, '<script>alert')
        starter = self.client.get(reverse('staff:practice_starter', args=[self.a.pk]))
        self.assertNotIn('tiny/solution/tiny.py', zipfile.ZipFile(io.BytesIO(starter.content)).namelist())
        r = self.client.post(reverse('staff:practice_detail', args=[self.a.pk]),
                             {'file': SimpleUploadedFile('tiny.py', b'def add(a, b):\n    return a + b\n')})
        self.assertEqual(r.status_code, 302)
        self.assertContains(self.client.get(r.url), 'Checking your code')
        self.assertEqual(self.client.get(reverse('staff:practice_status', args=[self.a.pk])).json()['status'],
                         'queued')

    def test_intern_cannot_open_someone_elses_work(self):
        self.client.force_login(self.other_user)
        for name in ['staff:practice_detail', 'staff:practice_starter', 'staff:practice_status']:
            self.assertEqual(self.client.get(reverse(name, args=[self.a.pk])).status_code, 404, name)
        self.assertNotContains(self.client.get(reverse('staff:dashboard')), reverse('staff:practice_list'))

    def test_practice_never_shows_with_client_projects(self):
        self.client.force_login(self.user)
        self.assertNotContains(self.client.get(reverse('staff:project_list')), 'Tiny')
