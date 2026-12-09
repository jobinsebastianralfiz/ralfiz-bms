"""Practice Projects: package import, submissions, grading results, mentor review.

Intern code never runs here: each intern pushes to a private GitHub repo that
BMS created, GitHub Actions runs the tests, and BMS reads the report
(github.py). Training only, never mixed with client projects.
"""
import ast
import io
import json
import logging
import re
import zipfile
from datetime import timedelta
from decimal import Decimal

import markdown
import nh3
from django.db import transaction
from django.utils import timezone

from . import github as gh
from . import simple_words
from .models import PracticeAssignment, PracticeProject, PracticeSubmission

log = logging.getLogger(__name__)

REQUIRED_KEYS = {'slug', 'title', 'module'}
MAX_PACKAGE = 5 * 1024 * 1024
GIVE_UP_AFTER = timedelta(minutes=30)   # no result from GitHub by then: attempt given back
POLL_EVERY = timedelta(seconds=5)
SLUG_RE = re.compile(r'^[a-z0-9][a-z0-9-]{0,78}$')
MODULE_RE = re.compile(r'^[A-Za-z_][A-Za-z0-9_]*\.py$')


class PackageError(ValueError):
    pass


class SubmissionError(ValueError):
    pass


# --- Package import --------------------------------------------------------

def _int(m, key, default, lo, hi):
    try:
        v = int(m.get(key, default))
    except (TypeError, ValueError):
        raise PackageError(f'manifest.json: "{key}" must be a number')
    if not lo <= v <= hi:
        raise PackageError(f'manifest.json: "{key}" must be between {lo} and {hi}')
    return v


def _validate(zf):
    names = zf.namelist()
    for n in names:
        if n.startswith('/') or '\\' in n or '..' in n.split('/'):
            raise PackageError(f'Unsafe path in zip: {n}')
    if 'manifest.json' not in names:
        raise PackageError('manifest.json is missing (it must be at the top of the zip, not inside a folder)')
    try:
        m = json.loads(zf.read('manifest.json'))
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        raise PackageError(f'manifest.json is not valid JSON: {e}')
    if not isinstance(m, dict):
        raise PackageError('manifest.json must be a JSON object')
    missing = REQUIRED_KEYS - m.keys()
    if missing:
        raise PackageError(f'manifest.json needs: {", ".join(sorted(missing))}')
    if not SLUG_RE.match(str(m['slug'])):
        raise PackageError('manifest.json: "slug" must be lowercase letters, numbers and dashes')
    if not MODULE_RE.match(str(m['module'])):
        raise PackageError('manifest.json: "module" must be a plain .py file name, e.g. invoice.py')
    if 'README.md' not in names:
        raise PackageError('README.md is missing')
    if f'starter/{m["module"]}' not in names:
        raise PackageError(f'starter/{m["module"]} is missing')
    if not any(n.startswith('tests/test_') and n.endswith('.py') for n in names):
        raise PackageError('tests/test_*.py is missing')
    m['pass_percentage'] = _int(m, 'pass_percentage', 70, 1, 100)
    m['max_attempts'] = _int(m, 'max_attempts', 10, 1, 100)
    m['timeout_seconds'] = _int(m, 'timeout_seconds', 120, 5, 600)
    return m


def test_names(zf):
    """Test function names defined in tests/ (top level and inside Test* classes)."""
    found = []
    for n in sorted(zf.namelist()):
        if not (n.startswith('tests/') and n.endswith('.py')) or not n.rsplit('/', 1)[-1].startswith('test_'):
            continue
        try:
            tree = ast.parse(zf.read(n).decode('utf-8'))
        except (SyntaxError, UnicodeDecodeError) as e:
            raise PackageError(f'{n} could not be read: {e}')
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith('test'):
                found.append(node.name)
            elif isinstance(node, ast.ClassDef) and node.name.startswith('Test'):
                found += [f.name for f in node.body
                          if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)) and f.name.startswith('test')]
    if not found:
        raise PackageError('tests/ has no test functions')
    return found


def _rezip(zf, keep, prefix='', extra=None):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as out:
        for n in zf.namelist():
            if not n.endswith('/') and keep(n):
                out.writestr(f'{prefix}{n}', zf.read(n))
        for name, text in (extra or {}).items():
            out.writestr(f'{prefix}{name}', text)
    return buf.getvalue()


def starter_zip(zf, m):
    """README + starter/ + tests/ + requirements.txt in a folder named after the project."""
    reqs = m.get('requirements') or ['pytest']
    if not isinstance(reqs, list):
        reqs = ['pytest']
    return _rezip(zf, lambda n: n == 'README.md' or n.startswith(('starter/', 'tests/')),
                  prefix=f'{m["slug"]}/', extra={'requirements.txt': '\n'.join(map(str, reqs)) + '\n'})


@transaction.atomic
def import_package(data, user=None):
    """Store an uploaded package zip. Re-uploading a slug makes a new version;
    assignments already given keep the version they were given."""
    if len(data) > MAX_PACKAGE:
        raise PackageError('The package is larger than 5 MB')
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise PackageError('This is not a zip file')
    m = _validate(zf)
    try:
        readme = zf.read('README.md').decode('utf-8')
    except UnicodeDecodeError:
        raise PackageError('README.md must be UTF-8 text')
    expected = test_names(zf)
    latest = PracticeProject.objects.select_for_update().filter(slug=m['slug']).order_by('-version').first()
    version = latest.version + 1 if latest else 1
    PracticeProject.objects.filter(slug=m['slug']).update(is_active=False)
    p = PracticeProject(
        slug=m['slug'], title=str(m['title'])[:200], level=str(m.get('level', ''))[:40],
        estimated_hours=str(m.get('estimated_hours', ''))[:20], module=m['module'],
        readme_md=readme, simple_md=simple_from_readme(readme) or simple_words.for_project(m['slug'], m['module']),
        manifest=m, package_zip=data,
        starter_zip=starter_zip(zf, m), expected_tests=expected,
        pass_percentage=m['pass_percentage'], max_attempts=m['max_attempts'],
        timeout_seconds=m['timeout_seconds'],
        has_solution=any(n.startswith('solution/') and not n.endswith('/') for n in zf.namelist()),
        version=version, created_by=user,
    )
    p.protected_files = gh.protected_files(gh.repo_files(p, zf))
    p.save()
    return p


def readme_html(text):
    html = markdown.markdown(text or '', extensions=['fenced_code', 'tables', 'sane_lists'])
    return nh3.clean(html)


def _raises_todo(fn):
    """True if the function body raises NotImplementedError (the intern's TODO)."""
    for node in ast.walk(fn):
        if isinstance(node, ast.Raise) and node.exc is not None:
            exc = node.exc.func if isinstance(node.exc, ast.Call) else node.exc
            if isinstance(exc, ast.Name) and exc.id == 'NotImplementedError':
                return True
    return False


def task_spec(project):
    """The functions the intern has to write, read from the starter file (parsed, never run).

    Returns {"todo": [{"name", "signature", "doc"}], "given": count} or None if
    the starter can't be read. Methods are shown as Class.method; route
    decorators (FastAPI) are kept above the signature.
    """
    try:
        with zipfile.ZipFile(io.BytesIO(bytes(project.package_zip))) as zf:
            src = zf.read(f'starter/{project.module}').decode('utf-8')
        tree = ast.parse(src)
    except Exception:  # noqa: BLE001
        return None
    todo, given = [], 0

    def visit(fn, owner=None):
        nonlocal given
        if not _raises_todo(fn):
            given += 1
            return
        args = ast.unparse(fn.args)
        ret = f' -> {ast.unparse(fn.returns)}' if fn.returns else ''
        prefix = 'async def' if isinstance(fn, ast.AsyncFunctionDef) else 'def'
        decos = [f'@{ast.unparse(d)}' for d in fn.decorator_list
                 if not (isinstance(d, ast.Name) and d.id in ('staticmethod', 'classmethod', 'property'))]
        sig = '\n'.join(decos + [f'{prefix} {fn.name}({args}){ret}'])
        todo.append({'name': f'{owner}.{fn.name}' if owner else fn.name, 'signature': sig,
                     'doc': ast.get_docstring(fn) or ''})

    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            visit(node)
        elif isinstance(node, ast.ClassDef):
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    visit(item, owner=node.name)
    return {'todo': todo, 'given': given}


SIMPLE_RE = re.compile(r'(?ms)^## In simple words\s*\n(.*?)(?=^## |\Z)')


def simple_from_readme(readme):
    """The README's "## In simple words" section, if it has one."""
    m = SIMPLE_RE.search(readme or '')
    return m.group(1).strip() if m else ''


def brief_md(project):
    """The README as the intern's practice page shows it.

    The page gives the clone / test / push / check steps itself, so the README's
    own "Run the tests" and "Submit" sections are left out, and paths from the
    kit's old folder layout (starter/<module>) are given as they are in the repo.
    """
    text = (project.readme_md or '').replace(f'starter/{project.module}', project.module)
    return re.sub(r'(?ms)^## (?:Run the tests|Submit|In simple words)\b.*?(?=^## |\Z)', '', text)


# --- Assigning + GitHub repos ---------------------------------------------

def assign(project, employees, by=None, mentor=None, due_date=None, xp_reward=0):
    """Give a practice project to people (anyone who already has it is skipped)
    and make each one a private GitHub repo. A GitHub failure doesn't stop the
    assignment: it's saved on it and HR can press Retry."""
    have = set(project.assignments.values_list('assignee_id', flat=True))
    made = []
    for e in employees:
        if e.pk in have:
            continue
        a = PracticeAssignment.objects.create(project=project, assignee=e, mentor=mentor, assigned_by=by,
                                              due_date=due_date, xp_reward=max(int(xp_reward or 0), 0))
        setup_repo(a)
        notify(e, 'New practice project', f'{project.title}. Open it on your staff portal to get your GitHub repo.', a)
        made.append(a)
    return made


def setup_repo(a):
    """Create the repo with the starter (once), then invite the intern if we know
    their GitHub username. Safe to call again: it only does what's missing."""
    try:
        if not a.github_repo:
            name = gh.create_repo(gh.repo_name(a.project, a.assignee),
                                  f'Ralfiz practice project (training, not client work): {a.project.title}'
                                  f' for {a.assignee.full_name}')
            a.github_repo = name
            a.save(update_fields=['github_repo'])
        if not a.starter_sha:
            zf = zipfile.ZipFile(io.BytesIO(bytes(a.project.package_zip)))
            a.starter_sha = gh.put_files(a.github_repo, gh.repo_files(a.project, zf))
            a.save(update_fields=['starter_sha'])
        user = a.assignee.github_username
        if user and a.github_invited != user:
            gh.invite(a.github_repo, user)
            a.github_invited = user
            a.save(update_fields=['github_invited'])
    except gh.GitHubError as e:
        a.github_error = str(e.args[0] if e.args else e)[:1000]
        a.save(update_fields=['github_error'])
        log.warning('Practice repo setup failed for %s: %s', a.pk, a.github_error)
        return False
    if a.github_error:
        a.github_error = ''
        a.save(update_fields=['github_error'])
    return True


# --- Submitting ------------------------------------------------------------

# Code that could fake a result instead of passing the tests. Not proof of
# cheating (sys.exit in a CLI block is normal), so the mentor sees a warning.
FLAG_PATTERNS = [
    (r'report\.xml|junit', 'mentions the test report file'),
    (r'\bos\._exit\b|\bos\.kill\b|\bsignal\.', 'can stop the test run early'),
    (r'\b_pytest\b|\bimport pytest\b|\bfrom pytest\b|conftest', 'touches pytest itself'),
    (r'\bsys\.modules\b|\bbuiltins\b|__builtins__|\bgc\.get_objects\b', 'changes Python internals'),
    (r'\binspect\.(stack|currentframe)\b|sys\._getframe', 'inspects the calling test'),
    (r'\batexit\b', 'runs code at exit'),
    (r'\bsubprocess\b|\bsocket\b|\burllib\b|\brequests\b', 'starts programs or uses the network'),
]


def code_flags(code):
    return [label for pat, label in FLAG_PATTERNS if re.search(pat, code)]


def check_push(assignment):
    """The intern pressed "Check my latest push": take the newest commit on the
    repo as their next attempt, then ask GitHub for its test result."""
    a = assignment
    if not a.github_repo or not a.starter_sha:
        raise SubmissionError('Your GitHub repo is not ready yet. Ask HR to press Retry on your practice project.')
    try:
        sha, message = gh.head_commit(a.github_repo)
    except gh.GitHubError as e:
        raise SubmissionError(str(e.args[0] if e.args else e))
    with transaction.atomic():
        a = PracticeAssignment.objects.select_for_update().select_related('project').get(pk=a.pk)
        if a.status == PracticeAssignment.Status.APPROVED:
            raise SubmissionError('This practice project is already approved.')
        if sha == a.starter_sha:
            raise SubmissionError('Your repo still has only the starter. Commit and push your work first.')
        if a.submissions.filter(commit_sha=sha).exists():
            raise SubmissionError('This push was already checked. Push a new commit, then check again.')
        if a.submissions.filter(status='queued').exists():
            raise SubmissionError('Your previous check is still waiting for GitHub. Wait for its result.')
        if a.attempts_used >= a.max_attempts:
            raise SubmissionError(f'You have used all {a.max_attempts} checks. Ask your mentor for more.')
        a.attempts_used += 1
        if a.status == PracticeAssignment.Status.ASSIGNED:
            a.status = PracticeAssignment.Status.IN_PROGRESS
        a.save(update_fields=['attempts_used', 'status'])
        s = PracticeSubmission.objects.create(assignment=a, attempt_no=a.attempts_used, commit_sha=sha,
                                              commit_message=message)
    return poll(s, force=True)


def poll(submission, force=False):
    """Ask GitHub whether this commit's test run has finished; score it if so.
    Called from the intern's page while it waits (no background worker)."""
    s = submission
    if s.status != PracticeSubmission.Status.QUEUED:
        return s
    now = timezone.now()
    if not force and s.checked_at and now - s.checked_at < POLL_EVERY:
        return s
    PracticeSubmission.objects.filter(pk=s.pk).update(checked_at=now)
    s.checked_at = now
    a = s.assignment
    p = a.project
    try:
        run = gh.find_run(a.github_repo, s.commit_sha)
        if run and not s.run_id:
            PracticeSubmission.objects.filter(pk=s.pk).update(run_id=run['id'])
            s.run_id = run['id']
        if run is None or run.get('status') != 'completed':
            if now - s.submitted_at > GIVE_UP_AFTER:
                return give_back(s, 'GitHub did not finish the tests within 30 minutes.')
            return s
        problems = gh.check_tree(a.github_repo, s.commit_sha, p.protected_files, p.module)
        code = gh.file_at(a.github_repo, p.module, s.commit_sha)
        data = None if problems else gh.read_report(a.github_repo, run['id'])
    except gh.GitHubError as e:
        PracticeSubmission.objects.filter(pk=s.pk).update(error=str(e.args[0] if e.args else e)[:2000])
        if now - s.submitted_at > GIVE_UP_AFTER:
            return give_back(s, str(e.args[0] if e.args else e))
        return s
    flags = code_flags(code)
    if problems:
        flags.append('Push changed protected files: ' + '; '.join(problems[:5]) + '.')
        data = {'passed': 0, 'total': 0, 'tests': []}
    elif data is None:
        data = {'passed': 0, 'total': 0, 'tests': [],
                'log': 'The tests did not run (no report). Open the run on GitHub to see why.'}
    return save_result(s, data, code=code, flags=flags)


# --- Scoring a finished run ------------------------------------------------

def _base(name):
    return (name or '').split('[', 1)[0]


def check_report(project, data):
    """Intern code runs in the same process as pytest, so a push could write
    its own report. Reject reports whose tests are not
    exactly the package's tests. Returns a problem string, or ''."""
    tests = data.get('tests') or []
    if not tests:
        return ''  # nothing ran (syntax error, timeout): scored 0 anyway
    expected = set(project.expected_tests)
    got = [_base(t.get('name')) for t in tests]
    if set(got) - expected or expected - set(got):
        return 'The test report does not match this project\'s tests.'
    passed = sum(1 for t in tests if t.get('passed'))
    if data.get('passed') != passed or data.get('total') != len(tests):
        return 'The test report does not add up.'
    return ''


def _apply(s, data):
    problem = check_report(s.assignment.project, data)
    s.result = data
    s.graded_at = timezone.now()
    s.status = PracticeSubmission.Status.DONE
    s.error = ''
    if problem:
        s.passed, s.total, s.percentage = 0, len(s.assignment.project.expected_tests), Decimal('0')
        s.flags = list(s.flags or []) + [problem]
    else:
        s.passed = int(data.get('passed') or 0)
        s.total = int(data.get('total') or 0) or len(s.assignment.project.expected_tests)
        s.percentage = (Decimal(s.passed * 100) / s.total).quantize(Decimal('0.1')) if s.total else Decimal('0')


@transaction.atomic
def save_result(submission, data, code=None, flags=None):
    s = PracticeSubmission.objects.select_for_update().select_related('assignment__project').get(pk=submission.pk)
    if s.status != PracticeSubmission.Status.QUEUED:
        return s  # another request scored it first
    a = PracticeAssignment.objects.select_for_update().get(pk=s.assignment_id)
    if code is not None:
        s.code = code
    if flags is not None:
        s.flags = flags
    _apply(s, data)
    s.save()
    if s.percentage > a.best_percentage:
        a.best_percentage = s.percentage
    passed = s.percentage >= a.project.pass_percentage
    if passed and a.status in (PracticeAssignment.Status.IN_PROGRESS, PracticeAssignment.Status.NEEDS_CHANGES):
        a.status = PracticeAssignment.Status.PASSED
    a.save(update_fields=['best_percentage', 'status'])
    notify(a.assignee, f'Attempt {s.attempt_no} checked',
           f'{a.project.title}: {s.passed} of {s.total} tests passed ({s.percentage}%).'
           + (' Your mentor will review your code.' if passed else ''), a)
    if passed and a.mentor_id and a.status == PracticeAssignment.Status.PASSED:
        notify(a.mentor, 'Practice project ready for review',
               f'{a.assignee} passed {a.project.title} ({s.percentage}%).', a, for_mentor=True)
    return s


@transaction.atomic
def give_back(submission, error):
    """GitHub never gave a result: mark the check failed and return the attempt."""
    s = PracticeSubmission.objects.select_for_update().get(pk=submission.pk)
    if s.status != PracticeSubmission.Status.QUEUED:
        return s
    s.status, s.error = PracticeSubmission.Status.ERROR, str(error)[:2000]
    s.save(update_fields=['status', 'error'])
    a = PracticeAssignment.objects.select_for_update().select_related('project').get(pk=s.assignment_id)
    if a.attempts_used > 0:
        a.attempts_used -= 1
        a.save(update_fields=['attempts_used'])
    notify(a.assignee, 'Your push could not be checked',
           f'{a.project.title}: {s.error} This check was not counted, so push again and check.', a)
    return s


# --- Mentor review ---------------------------------------------------------

@transaction.atomic
def review(assignment, decision, score=None, feedback='', extra_attempts=0, by=None):
    a = PracticeAssignment.objects.select_for_update().select_related('project', 'assignee').get(pk=assignment.pk)
    if score is not None and not 0 <= score <= 10:
        raise ValueError('Score must be 0-10')
    a.mentor_score = score
    a.mentor_feedback = feedback
    a.reviewed_at = timezone.now()
    if decision == 'approve':
        a.status = PracticeAssignment.Status.APPROVED
        a.completed_at = timezone.now()
    elif decision == 'changes':
        a.status = PracticeAssignment.Status.NEEDS_CHANGES
        a.completed_at = None
        a.extra_attempts += max(int(extra_attempts or 0), 0)
    else:
        raise ValueError('Unknown decision')
    a.save()
    sync_xp(a)
    if decision == 'approve':
        notify(a.assignee, 'Practice project approved',
               f'{a.project.title} is approved.' + (f' {a.xp_reward} XP is on its way.' if a.xp_reward else ''), a)
    else:
        notify(a.assignee, 'Your mentor asked for changes',
               f'{a.project.title}: {feedback[:200] or "see the feedback on the project page."}', a)
    return a


def sync_xp(a):
    try:
        from wallet import services as wallet
        wallet.sync_source(a.assignee, a, a.status == PracticeAssignment.Status.APPROVED, a.xp_reward,
                           f'Practice: {a.project.title}')
    except Exception as e:  # noqa: BLE001 - XP must never break a review
        log.warning('Practice XP sync failed for %s: %s', a.pk, e)


# --- Notifications ---------------------------------------------------------

def notify(employee, title, body, assignment, for_mentor=False):
    if employee is None:
        return
    from django.urls import reverse

    from employees.models import Notification
    url = (reverse('practice_assignment', args=[assignment.pk]) if for_mentor
           else reverse('staff:practice_detail', args=[assignment.pk]))
    payload = {'type': 'practice', 'url': url, 'assignment_id': str(assignment.pk)}
    Notification.objects.create(employee=employee, title=title, body=body, notification_type='general',
                                data=payload)
    try:
        from employees.utils import send_push_notification
        send_push_notification(employee, title, body, data=payload)
    except Exception as e:  # noqa: BLE001
        log.warning('Practice push failed for %s: %s', employee, e)
