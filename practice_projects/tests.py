import base64
import io
import json
import zipfile
from datetime import timedelta
from pathlib import Path
from unittest import mock

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from employees.models import Employee, Notification
from wallet.models import XPEntry

from . import github as gh
from . import services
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
GOOD = b'def add(a, b):\n    return a + b\n'


def junit(cases):
    """cases: [(name, passed)] -> JUnit XML like pytest writes."""
    body = ''.join(f'<testcase classname="tests.test_tiny" name="{n}">'
                   + ('' if ok else '<failure message="AssertionError: assert 3 == 2">x</failure>')
                   + '</testcase>' for n, ok in cases)
    return f'<testsuites><testsuite name="pytest">{body}</testsuite></testsuites>'


class FakeGitHub:
    """Just enough of the GitHub API for practice repos: repos, contents,
    collaborators, commits, trees, Actions runs and artifacts."""

    def __init__(self):
        self.repos = {}      # full_name -> {'commits': [(sha, files, message)], 'collabs': set()}
        self.runs = {}       # (full_name, sha) -> run
        self.reports = {}    # run id -> artifact zip
        self.n = 0
        self.fail = None     # GitHubError raised on every call while set

    def commit(self, repo, changes, message='work', remove=(), replace=False):
        r = self.repos[repo]
        files = {} if replace or not r['commits'] else dict(r['commits'][-1][1])
        files.update(changes)
        for p in remove:
            files.pop(p, None)
        self.n += 1
        sha = f'{self.n:040x}'
        r['commits'].append((sha, files, message))
        return sha

    def files_at(self, repo, sha):
        return next(f for s, f, _ in self.repos[repo]['commits'] if s == sha)

    def finish(self, repo, sha, cases, status='completed', report=True):
        self.n += 1
        rid = self.n
        self.runs[(repo, sha)] = {'id': rid, 'status': status, 'path': gh.WORKFLOW_PATH}
        if report:
            self.reports[rid] = make_zip({'report.xml': junit(cases)})
        return rid

    def api(self, method, path, json=None, params=None, ok=None):
        if self.fail:
            raise self.fail
        parts = path.strip('/').split('/')
        if method == 'POST' and parts[0] == 'orgs':
            full = f'{parts[1]}/{json["name"]}'
            if full in self.repos:
                raise gh.GitHubError('name already exists', 422)
            self.repos[full] = {'commits': [], 'collabs': set()}
            return 201, {'full_name': full}
        full = f'{parts[1]}/{parts[2]}'
        rest = parts[3:]
        r = self.repos[full]
        if method == 'PUT' and rest[0] == 'contents':
            sha = self.commit(full, {'/'.join(rest[1:]): base64.b64decode(json['content'])}, json['message'])
            return 201, {'commit': {'sha': sha}}
        if method == 'PUT' and rest[0] == 'collaborators':
            new = rest[1] not in r['collabs']
            r['collabs'].add(rest[1])
            return (201 if new else 204), None
        if rest == ['commits', 'HEAD']:
            sha, _, msg = r['commits'][-1]
            return 200, {'sha': sha, 'commit': {'message': msg}}
        if rest[:2] == ['git', 'trees']:
            files = self.files_at(full, rest[2])
            return 200, {'tree': [{'path': p, 'type': 'blob', 'sha': gh.blob_sha(d)} for p, d in files.items()]}
        if rest[0] == 'contents':
            files = self.files_at(full, params['ref'])
            p = '/'.join(rest[1:])
            if p not in files:
                raise gh.GitHubError('Not Found', 404)
            return 200, {'content': base64.b64encode(files[p]).decode()}
        if rest == ['actions', 'runs']:
            run = self.runs.get((full, params['head_sha']))
            return 200, {'workflow_runs': [run] if run else []}
        if rest[:2] == ['actions', 'runs'] and rest[3] == 'artifacts':
            rid = int(rest[2])
            arts = [{'name': gh.ARTIFACT_NAME, 'expired': False, 'archive_download_url': f'art:{rid}'}] \
                if rid in self.reports else []
            return 200, {'artifacts': arts}
        raise AssertionError(f'unexpected call {method} {path}')

    def download(self, url):
        return self.reports[int(url.split(':')[1])]


class GitHubMixin:
    def setUp(self):
        super().setUp()
        self.gh = FakeGitHub()
        for name, fn in [('api', self.gh.api), ('download', self.gh.download)]:
            p = mock.patch.object(gh, name, fn)
            p.start()
            self.addCleanup(p.stop)


class PackageTests(TestCase):
    def test_real_package_imports_and_protects_tests_and_workflow(self):
        p = services.import_package(GST)
        self.assertEqual((p.slug, p.module, p.version, p.pass_percentage), ('gst-invoice-engine', 'invoice.py', 1, 70))
        self.assertEqual(len(p.expected_tests), 12)  # 12 functions, 14 results (parametrised)
        self.assertTrue(p.has_solution)
        self.assertEqual(sorted(p.protected_files), [gh.WORKFLOW_PATH, 'tests/test_invoice.py'])
        starter = zipfile.ZipFile(io.BytesIO(bytes(p.starter_zip))).namelist()
        self.assertFalse([n for n in starter if 'solution' in n])

    def test_repo_files_never_include_the_solution(self):
        p = services.import_package(GST)
        zf = zipfile.ZipFile(io.BytesIO(GST))
        files = gh.repo_files(p, zf)
        self.assertEqual(sorted(files), [gh.WORKFLOW_PATH, '.gitignore', 'README.md',
                                         'invoice.py', 'requirements.txt', 'tests/test_invoice.py'])
        self.assertEqual(files['invoice.py'], zf.read('starter/invoice.py'))
        self.assertIn(b'timeout-minutes: 6', files[gh.WORKFLOW_PATH])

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

    def test_parse_junit(self):
        r = gh.parse_junit(junit([('test_one', True), ('test_two[x]', False)]).encode())
        self.assertEqual((r['passed'], r['total'], r['tests'][1]['message']), (1, 2, 'AssertionError: assert 3 == 2'))


class FlowBase(GitHubMixin, TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser('pp_admin', 'a@example.com', 'pw')
        cls.mentor_user = User.objects.create_user('pp_mentor', password='pw', first_name='Mentor')
        cls.mentor = Employee.objects.create(user=cls.mentor_user, employee_id='PP00', role='employee',
                                             employment_type='full_time', status='active')
        cls.user = User.objects.create_user('pp_intern', password='pw', first_name='Anu')
        cls.intern = Employee.objects.create(user=cls.user, employee_id='PP01', employment_type='intern',
                                             role='intern', status='active', github_username='anu-dev')
        cls.other_user = User.objects.create_user('pp_other', password='pw')
        cls.other = Employee.objects.create(user=cls.other_user, employee_id='PP02', employment_type='intern',
                                            role='intern', status='active')
        cls.project = services.import_package(make_zip(TINY))

    def setUp(self):
        super().setUp()
        self.a = services.assign(self.project, [self.intern], mentor=self.mentor, xp_reward=50)[0]
        self.repo = self.a.github_repo

    def push(self, code=GOOD, extra=None, remove=()):
        return self.gh.commit(self.repo, {'tiny.py': code, **(extra or {})}, 'my work', remove=remove)

    def check(self):
        return services.check_push(self.a)


class RepoTests(FlowBase):
    def test_assign_creates_private_repo_with_starter_and_invites(self):
        self.assertEqual(self.repo, 'Ralfiz-Technologies/practice-tiny-pp01')
        sha, files, message = self.gh.repos[self.repo]['commits'][-1]
        self.assertEqual(sorted(files), [gh.WORKFLOW_PATH, '.gitignore', 'README.md',
                                         'requirements.txt', 'tests/test_tiny.py', 'tiny.py'])
        self.assertEqual(message, f'Starter: {gh.WORKFLOW_PATH}')  # workflow last: one run on the starter
        self.assertEqual(self.a.starter_sha, sha)
        self.assertEqual((self.a.github_invited, self.gh.repos[self.repo]['collabs']), ('anu-dev', {'anu-dev'}))

    def test_name_clash_gets_a_suffix(self):
        self.gh.repos['Ralfiz-Technologies/practice-tiny-pp02'] = {'commits': [], 'collabs': set()}
        a = services.assign(self.project, [self.other])[0]
        self.assertEqual((a.github_repo, a.github_invited), ('Ralfiz-Technologies/practice-tiny-pp02-2', ''))

    def test_github_failure_is_saved_and_retry_finishes_it(self):
        self.gh.fail = gh.GitHubError('GitHub refused (403): Resource not accessible.')
        a = services.assign(self.project, [self.other])[0]
        self.assertIn('403', a.github_error)
        self.assertEqual(a.github_repo, '')
        self.gh.fail = None
        self.assertTrue(services.setup_repo(a))
        a.refresh_from_db()
        self.assertEqual((a.github_error, bool(a.starter_sha)), ('', True))

    def test_saving_username_later_invites_on_next_visit(self):
        a = services.assign(self.project, [self.other])[0]
        self.assertEqual(a.github_invited, '')
        self.other.github_username = 'sam-codes'
        self.other.save()
        self.client.force_login(self.other_user)
        self.client.get(reverse('staff:practice_detail', args=[a.pk]))
        a.refresh_from_db()
        self.assertEqual(a.github_invited, 'sam-codes')


class CheckTests(FlowBase):
    def test_starter_only_and_repeat_pushes_are_refused(self):
        with self.assertRaisesMessage(services.SubmissionError, 'only the starter'):
            self.check()
        sha = self.push()
        self.check()
        PracticeSubmission.objects.update(status='done')
        with self.assertRaisesMessage(services.SubmissionError, 'already checked'):
            self.check()
        self.a.refresh_from_db()
        self.assertEqual(self.a.attempts_used, 1)
        self.assertEqual(PracticeSubmission.objects.get().commit_sha, sha)

    def test_waits_for_github_then_scores(self):
        sha = self.push()
        s = self.check()
        self.assertEqual(s.status, 'queued')
        self.push(b'def add(a, b):\n    return b + a\n')
        with self.assertRaisesMessage(services.SubmissionError, 'still waiting'):
            self.check()
        self.gh.finish(self.repo, sha, [('test_one', True), ('test_two', True)])
        s = services.poll(s, force=True)
        self.a.refresh_from_db()
        self.assertEqual((s.status, s.passed, s.total, float(s.percentage)), ('done', 2, 2, 100.0))
        self.assertEqual(s.code, GOOD.decode())
        self.assertEqual((self.a.status, float(self.a.best_percentage)), ('passed', 100.0))
        self.assertTrue(Notification.objects.filter(employee=self.mentor, title__contains='ready for review').exists())
        self.assertEqual(services.poll(s, force=True).passed, 2)  # scoring twice does nothing

    def test_run_still_in_progress_keeps_waiting(self):
        sha = self.push()
        self.gh.finish(self.repo, sha, [], status='in_progress', report=False)
        s = self.check()
        self.assertEqual((s.status, bool(s.run_id)), ('queued', True))

    def test_check_limit(self):
        for i in range(2):
            sha = self.push(GOOD + f'# {i}\n'.encode())
            self.gh.finish(self.repo, sha, [('test_one', False), ('test_two', False)])
            self.check()
        self.push(GOOD + b'# 3\n')
        with self.assertRaisesMessage(services.SubmissionError, 'all 2 checks'):
            self.check()

    def test_changed_protected_files_score_zero(self):
        starter = self.gh.files_at(self.repo, self.a.starter_sha)
        cases = [
            ('edited test', {'tests/test_tiny.py': b'def test_one(): pass\ndef test_two(): pass\n'}, ()),
            ('removed workflow', {}, (gh.WORKFLOW_PATH,)),
            ('added test', {'tests/test_extra.py': b'def test_x(): pass\n'}, ()),
            ('conftest', {'conftest.py': b'# plugin\n'}, ()),
            ('nested conftest', {'lib/conftest.py': b'# plugin\n'}, ()),
            ('pytest settings', {'pyproject.toml': b'[tool.pytest.ini_options]\n'}, ()),
            ('shadow pytest', {'pytest.py': b'raise SystemExit(0)\n'}, ()),
            ('pth file', {'evil.pth': b'import os\n'}, ()),
        ]
        for label, extra, remove in cases:
            with self.subTest(label):
                PracticeSubmission.objects.all().delete()
                PracticeAssignment.objects.filter(pk=self.a.pk).update(attempts_used=0)
                self.gh.commit(self.repo, dict(starter), replace=True)  # back to the starter
                sha = self.push(GOOD + f'# {label}\n'.encode(), extra, remove)
                self.gh.finish(self.repo, sha, [('test_one', True), ('test_two', True)])
                s = self.check()
                self.assertEqual((s.status, s.passed), ('done', 0))
                self.assertTrue(s.flags[-1].startswith('Push changed protected files'), s.flags)

    def test_extra_own_files_are_fine(self):
        sha = self.push(extra={'helpers.py': b'X = 1\n', 'notes/todo.md': b'- x\n'})
        self.gh.finish(self.repo, sha, [('test_one', True), ('test_two', True)])
        self.assertEqual(self.check().passed, 2)

    def test_forged_report_scores_zero(self):
        sha = self.push(b'import os\nopen("report.xml", "w")\nos._exit(0)\n')
        self.gh.finish(self.repo, sha, [('t0', True), ('t1', True)])
        s = self.check()
        self.assertEqual((s.passed, s.total), (0, 2))
        self.assertIn('does not match', s.flags[-1])
        self.assertIn('mentions the test report file', s.flags)

    def test_run_without_report(self):
        sha = self.push(b'def add(a, b:\n')
        self.gh.finish(self.repo, sha, [], report=False)
        s = self.check()
        self.assertEqual((s.status, s.passed, s.total), ('done', 0, 2))
        self.assertIn('did not run', s.result['log'])

    def test_no_result_after_30_minutes_gives_the_check_back(self):
        self.push()
        s = self.check()
        PracticeSubmission.objects.filter(pk=s.pk).update(submitted_at=timezone.now() - timedelta(minutes=31))
        s.refresh_from_db()
        s = services.poll(s, force=True)
        self.a.refresh_from_db()
        self.assertEqual((s.status, self.a.attempts_used), ('error', 0))

    def test_github_down_keeps_waiting(self):
        self.push()
        s = self.check()
        self.gh.fail = gh.GitHubError('Could not reach GitHub.')
        services.poll(s, force=True)
        s.refresh_from_db()
        self.assertEqual((s.status, s.error), ('queued', 'Could not reach GitHub.'))

    def test_parametrised_names_match(self):
        data = {'passed': 3, 'total': 3, 'tests': [{'name': n, 'passed': True}
                                                   for n in ['test_one[a]', 'test_one[b]', 'test_two']]}
        self.assertEqual(services.check_report(self.project, data), '')


class ReviewTests(FlowBase):
    def test_approve_adds_pending_xp_and_reopen_withdraws_it(self):
        sha = self.push()
        self.gh.finish(self.repo, sha, [('test_one', True), ('test_two', True)])
        self.check()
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
        self.assertContains(page, 'Upload a new version')
        self.assertContains(page, 'Give to interns')
        self.assertNotContains(page, '<script>alert')
        self.client.post(reverse('practice_assign', args=[p.pk]),
                         {'employees': [self.intern.pk], 'mentor': self.mentor.pk, 'xp_reward': '30'})
        a = PracticeAssignment.objects.get(project=p, assignee=self.intern)
        self.assertEqual((a.mentor, a.xp_reward, a.github_repo),
                         (self.mentor, 30, 'Ralfiz-Technologies/practice-gst-invoice-engine-pp01'))
        pkg = self.client.get(reverse('practice_package', args=[p.pk]))
        self.assertIn('solution/invoice.py', zipfile.ZipFile(io.BytesIO(pkg.content)).namelist())
        sha = self.gh.commit(a.github_repo, {'invoice.py': b'import os\nos._exit(0)\n'})
        self.gh.finish(a.github_repo, sha, [])
        services.check_push(a)
        page = self.client.get(reverse('practice_assignment', args=[a.pk]))
        self.assertContains(page, 'Check this code by eye')
        self.assertContains(page, 'os._exit(0)')
        self.assertContains(page, f'/commit/{sha}')
        self.client.post(reverse('practice_assignment', args=[a.pk]), {'decision': 'approve'})
        a.refresh_from_db()
        self.assertEqual(a.status, 'in_progress')  # approving needs a score
        self.client.post(reverse('practice_assignment', args=[a.pk]), {'decision': 'approve', 'mentor_score': '7'})
        a.refresh_from_db()
        self.assertEqual(a.status, 'approved')

    def test_hr_retry_button(self):
        self.gh.fail = gh.GitHubError('GitHub refused (403): no.')
        a = services.assign(self.project, [self.other])[0]
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(reverse('practice_assignment', args=[a.pk])), 'Retry')
        self.gh.fail = None
        self.client.post(reverse('practice_assignment', args=[a.pk]), {'action': 'repo'})
        a.refresh_from_db()
        self.assertTrue(a.starter_sha)

    def test_interns_cannot_use_hr_pages(self):
        self.client.force_login(self.user)
        for url in [reverse('practice_list'), reverse('practice_package', args=[self.project.pk]),
                    reverse('practice_assignment', args=[self.a.pk])]:
            self.assertNotEqual(self.client.get(url).status_code, 200, url)

    def test_intern_pages_and_check(self):
        self.client.force_login(self.user)
        self.assertContains(self.client.get(reverse('staff:dashboard')), reverse('staff:practice_list'))
        self.assertContains(self.client.get(reverse('staff:practice_list')), 'Tiny')
        page = self.client.get(reverse('staff:practice_detail', args=[self.a.pk]))
        self.assertContains(page, f'git clone https://github.com/{self.repo}.git')
        self.assertContains(page, 'Check my latest push')
        self.assertNotContains(page, '<script>alert')
        r = self.client.post(reverse('staff:practice_check', args=[self.a.pk]))
        self.assertContains(self.client.get(r.url), 'only the starter')
        sha = self.push()
        r = self.client.post(reverse('staff:practice_check', args=[self.a.pk]))
        self.assertContains(self.client.get(r.url), 'GitHub is running the tests')
        status = reverse('staff:practice_status', args=[self.a.pk])
        PracticeSubmission.objects.update(checked_at=None)
        self.assertEqual(self.client.get(status).json()['status'], 'queued')
        self.gh.finish(self.repo, sha, [('test_one', True), ('test_two', False)])
        PracticeSubmission.objects.update(checked_at=None)
        self.assertEqual(self.client.get(status).json()['passed'], 1)
        self.assertContains(self.client.get(reverse('staff:practice_detail', args=[self.a.pk])), '1 of 2 tests passed')

    def test_intern_without_username_is_asked_for_it(self):
        a = services.assign(self.project, [self.other])[0]
        self.client.force_login(self.other_user)
        self.assertContains(self.client.get(reverse('staff:practice_detail', args=[a.pk])), 'Save your GitHub username')

    def test_intern_cannot_open_someone_elses_work(self):
        self.client.force_login(self.other_user)
        for name in ['staff:practice_detail', 'staff:practice_status']:
            self.assertEqual(self.client.get(reverse(name, args=[self.a.pk])).status_code, 404, name)
        self.assertEqual(self.client.post(reverse('staff:practice_check', args=[self.a.pk])).status_code, 404)
        self.assertNotContains(self.client.get(reverse('staff:dashboard')), reverse('staff:practice_list'))

    def test_practice_never_shows_with_client_projects(self):
        self.client.force_login(self.user)
        self.assertNotContains(self.client.get(reverse('staff:project_list')), 'Tiny')


class HomeCardTests(FlowBase):
    def test_home_shows_open_practice_and_hides_approved(self):
        self.client.force_login(self.user)
        home = self.client.get(reverse('staff:dashboard'))
        self.assertContains(home, 'All practice')
        self.assertContains(home, reverse('staff:practice_detail', args=[self.a.pk]))
        self.assertContains(home, 'Not started')
        PracticeAssignment.objects.filter(pk=self.a.pk).update(status='approved')
        self.assertNotContains(self.client.get(reverse('staff:dashboard')), 'All practice')


class GuideTests(FlowBase):
    def test_steps_follow_progress(self):
        self.client.force_login(self.user)
        page = self.client.get(reverse('staff:practice_detail', args=[self.a.pk]))
        self.assertContains(page, 'How it works')
        self.assertContains(page, 'New to Git and GitHub?')
        states = [s['state'] for s in page.context['steps']]
        self.assertEqual(states, ['done', 'now', 'later', 'later', 'later'])  # username saved, nothing pushed
        PracticeAssignment.objects.filter(pk=self.a.pk).update(status='passed')
        states = [s['state'] for s in self.client.get(
            reverse('staff:practice_detail', args=[self.a.pk])).context['steps']]
        self.assertEqual(states, ['done', 'done', 'done', 'done', 'now'])  # pushing implies the invite was accepted

    def test_brief_drops_run_and_submit_and_old_paths(self):
        from types import SimpleNamespace
        p = SimpleNamespace(module='invoice.py', readme_md=(
            '# X\n\nOpen `starter/invoice.py`.\n\n## Run the tests\ncd apps/01\n\n'
            '## Submit\npush it\n\n## Scoring\n70%\n'))
        md = services.brief_md(p)
        self.assertIn('Open `invoice.py`', md)
        self.assertNotIn('apps/01', md)
        self.assertNotIn('push it', md)
        self.assertIn('## Scoring', md)

    def test_check_button_hidden_until_github_username(self):
        self.client.force_login(self.user)
        url = reverse('staff:practice_detail', args=[self.a.pk])
        self.assertContains(self.client.get(url), 'fa-github"></i> Check my latest push')
        Employee.objects.filter(pk=self.intern.pk).update(github_username='')
        page = self.client.get(url)
        self.assertNotContains(page, 'fa-github"></i> Check my latest push')
        self.assertContains(page, 'Save your GitHub username in step 1 first')

    def test_task_lists_todo_functions_from_starter(self):
        self.client.force_login(self.user)
        page = self.client.get(reverse('staff:practice_detail', args=[self.a.pk]))
        task = page.context['task']
        self.assertTrue(task and task['todo'])
        self.assertContains(page, 'Your task: write')
        self.assertContains(page, task['todo'][0]['name'].split('.')[-1])

    def test_task_spec_reads_methods_and_skips_given(self):
        from types import SimpleNamespace
        src = ('class Shop:\n    def ready(self):\n        return True\n'
               '    def total(self, qty: int) -> int:\n        """Sum it."""\n        raise NotImplementedError("TODO")\n'
               '@app.get("/x")\ndef x():\n    raise NotImplementedError\n')
        data = make_zip({'starter/m.py': src})
        t = services.task_spec(SimpleNamespace(package_zip=data, module='m.py'))
        self.assertEqual([f['name'] for f in t['todo']], ['Shop.total', 'x'])
        self.assertEqual(t['given'], 1)
        self.assertEqual(t['todo'][0]['signature'], 'def total(self, qty: int) -> int')
        self.assertEqual(t['todo'][0]['doc'], 'Sum it.')
        self.assertTrue(t['todo'][1]['signature'].startswith('@app.get'))


class SimpleWordsTests(FlowBase):
    def test_known_slugs_have_text_and_lists_render(self):
        from . import simple_words
        for slug in simple_words.SIMPLE:
            html = services.readme_html(simple_words.for_project(slug, 'm.py'))
            self.assertIn('<ol>', html, slug)
            self.assertIn('Start here', html, slug)

    def test_readme_section_wins_and_is_left_out_of_the_brief(self):
        readme = '# T\n\n## In simple words\nA calculator.\n\n## Scoring\n70%\n'
        self.assertEqual(services.simple_from_readme(readme), 'A calculator.')
        from types import SimpleNamespace
        self.assertNotIn('A calculator', services.brief_md(SimpleNamespace(readme_md=readme, module='m.py')))

    def test_hr_edits_and_intern_sees_it_first(self):
        self.client.force_login(self.admin)
        self.client.post(reverse('practice_simple', args=[self.project.pk]), {'simple_md': 'Adds **two** numbers.'})
        self.project.refresh_from_db()
        self.assertEqual(self.project.simple_md, 'Adds **two** numbers.')
        self.client.force_login(self.user)
        page = self.client.get(reverse('staff:practice_detail', args=[self.a.pk])).content.decode()
        self.assertIn('Adds <strong>two</strong> numbers.', page)
        self.assertLess(page.index('In simple words'), page.index('How it works'))

    def test_intern_cannot_edit(self):
        self.client.force_login(self.user)
        self.client.post(reverse('practice_simple', args=[self.project.pk]), {'simple_md': 'hacked'})
        self.project.refresh_from_db()
        self.assertNotEqual(self.project.simple_md, 'hacked')
