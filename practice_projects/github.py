"""GitHub side of Practice Projects.

Each intern gets a private repo in the Ralfiz GitHub organisation with the
starter, the tests and a test workflow. GitHub Actions runs the tests on every
push (intern code never runs on our servers); BMS reads the JUnit report the
workflow uploads.

Needs GITHUB_TOKEN: a fine-grained token on the organisation with
Administration, Contents and Workflows read/write and Actions read.
"""
import base64
import hashlib
import io
import os
import re
import xml.etree.ElementTree as ET
import zipfile

import requests
from django.conf import settings

API = 'https://api.github.com'
WORKFLOW_PATH = '.github/workflows/practice-tests.yml'
ARTIFACT_NAME = 'practice-report'
MAX_ARTIFACT = 2 * 1024 * 1024
GITIGNORE = 'venv/\n.venv/\n__pycache__/\n*.pyc\n.pytest_cache/\nreport.xml\n'

# Files that would let a push change how the tests run (pytest config, plugins,
# or a module that shadows pytest itself). A push containing any of them scores 0.
BLOCKED_NAMES = {'conftest.py', 'pytest.ini', 'tox.ini', 'setup.cfg', 'pyproject.toml',
                 'sitecustomize.py', 'usercustomize.py'}
BLOCKED_TOP = {'pytest.py', '_pytest', 'py.py', 'pluggy', 'iniconfig', 'pytest', '.pth'}


class GitHubError(Exception):
    pass


def org():
    return getattr(settings, 'PRACTICE_GITHUB_ORG', '') or 'Ralfiz-Technologies'


def token():
    return os.getenv('GITHUB_TOKEN', '').strip()


def api(method, path, json=None, params=None, ok=(200, 201, 204)):
    """Call the GitHub REST API; returns (status, parsed JSON or None)."""
    t = token()
    if not t:
        raise GitHubError('GITHUB_TOKEN is not set on the server. Add it in Railway (ralfiz-bms → Variables).')
    try:
        r = requests.request(method, f'{API}{path}', json=json, params=params, timeout=25, headers={
            'Authorization': f'Bearer {t}', 'Accept': 'application/vnd.github+json',
            'X-GitHub-Api-Version': '2022-11-28'})
    except requests.RequestException:
        raise GitHubError('Could not reach GitHub. Try again in a minute.')
    if r.status_code not in ok:
        msg = ''
        try:
            msg = r.json().get('message', '')
        except ValueError:
            pass
        if r.status_code in (401, 403):
            raise GitHubError(f'GitHub refused ({r.status_code}): {msg or "check the token permissions"}.')
        raise GitHubError(f'GitHub error {r.status_code}: {msg or "unexpected answer"}.', r.status_code)
    if r.status_code == 204 or not r.content:
        return r.status_code, None
    return r.status_code, r.json()


def download(url):
    """Fetch an artifact zip. GitHub answers with a redirect to signed storage;
    requests drops the Authorization header on that cross-host hop."""
    try:
        r = requests.get(url, timeout=30, stream=True, headers={
            'Authorization': f'Bearer {token()}', 'Accept': 'application/vnd.github+json'})
        r.raise_for_status()
        data = r.raw.read(MAX_ARTIFACT + 1, decode_content=True)
    except requests.RequestException as e:
        raise GitHubError(f'Could not download the test report: {e}')
    if len(data) > MAX_ARTIFACT:
        raise GitHubError('The test report is too large.')
    return data


def blob_sha(data):
    """The id git gives a file's content, so BMS can tell if a pushed file changed."""
    return hashlib.sha1(b'blob %d\x00' % len(data) + data).hexdigest()


def workflow_yaml(timeout_seconds):
    minutes = max(5, -(-int(timeout_seconds) // 60) + 4)  # tests + time to install
    return f"""# Runs the practice tests on every push. Do not edit: Ralfiz BMS checks this file.
name: Practice tests
on:
  push:
  workflow_dispatch:
permissions:
  contents: read
jobs:
  tests:
    runs-on: ubuntu-latest
    timeout-minutes: {minutes}
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: '3.12'
      - name: Install
        run: pip install -r requirements.txt
      - name: Run the tests
        run: python -m pytest -q -p no:cacheprovider --junitxml=report.xml tests
        env:
          PYTHONPATH: .
      - uses: actions/upload-artifact@v4
        if: always()
        with:
          name: {ARTIFACT_NAME}
          path: report.xml
          if-no-files-found: warn
          retention-days: 30
"""


def repo_files(project, zf):
    """Everything that goes in a new intern repo: path -> bytes."""
    m = project.manifest
    files = {'README.md': zf.read('README.md'), project.module: zf.read(f'starter/{project.module}')}
    for n in zf.namelist():
        if n.startswith('tests/') and not n.endswith('/'):
            files[n] = zf.read(n)
    reqs = m.get('requirements') or ['pytest']
    files['requirements.txt'] = ('\n'.join(map(str, reqs if isinstance(reqs, list) else ['pytest'])) + '\n').encode()
    files['.gitignore'] = GITIGNORE.encode()
    files[WORKFLOW_PATH] = workflow_yaml(project.timeout_seconds).encode()
    return files


def protected_files(files):
    """Tests and the workflow must stay exactly as BMS pushed them."""
    return {p: blob_sha(d) for p, d in files.items() if p.startswith(('tests/', '.github/'))}


def repo_name(project, employee):
    who = re.sub(r'[^a-z0-9]+', '-', (employee.employee_id or employee.user.username).lower()).strip('-')
    return f'practice-{project.slug}-{who}'[:90]


def create_repo(name, description):
    """Create a private repo in the org; on a name clash add -2, -3..."""
    for n in [name] + [f'{name}-{i}' for i in range(2, 6)]:
        try:
            _, data = api('POST', f'/orgs/{org()}/repos', json={
                'name': n, 'private': True, 'description': description[:300], 'has_issues': False,
                'has_wiki': False, 'has_projects': False, 'auto_init': False})
            return data['full_name']
        except GitHubError as e:
            if len(e.args) > 1 and e.args[1] == 422:
                continue
            raise
    raise GitHubError('A repository with this name already exists.')


def put_files(full_name, files):
    """Add the files one commit each (the API can't commit to an empty repo in one go).
    The workflow goes last so only one test run happens on the starter. Returns the last commit."""
    order = sorted(files, key=lambda p: (p == WORKFLOW_PATH, p))
    sha = ''
    for path in order:
        _, data = api('PUT', f'/repos/{full_name}/contents/{path}', json={
            'message': f'Starter: {path}', 'content': base64.b64encode(files[path]).decode()})
        sha = data['commit']['sha']
    return sha


def invite(full_name, username):
    """Returns 'invited' or 'already'."""
    status, _ = api('PUT', f'/repos/{full_name}/collaborators/{username}', json={'permission': 'push'})
    return 'invited' if status == 201 else 'already'


def head_commit(full_name):
    _, data = api('GET', f'/repos/{full_name}/commits/HEAD')
    return data['sha'], (data.get('commit') or {}).get('message', '')[:200]


def check_tree(full_name, sha, protected, module):
    """Problems with a pushed commit that would make its score untrustworthy."""
    _, data = api('GET', f'/repos/{full_name}/git/trees/{sha}', params={'recursive': '1'})
    blobs = {t['path']: t['sha'] for t in data.get('tree', []) if t.get('type') == 'blob'}
    problems = []
    for path, want in protected.items():
        if blobs.get(path) != want:
            problems.append(f'{path} was changed or removed')
    for path in blobs:
        top, name = path.split('/', 1)[0], path.rsplit('/', 1)[-1]
        if path.startswith(('tests/', '.github/')) and path not in protected:
            problems.append(f'{path} was added')
        elif name in BLOCKED_NAMES or top in BLOCKED_TOP or name.endswith('.pth'):
            problems.append(f'{path} is not allowed (it changes how the tests run)')
    if module not in blobs:
        problems.append(f'{module} is missing')
    return problems


def file_at(full_name, path, sha):
    try:
        _, data = api('GET', f'/repos/{full_name}/contents/{path}', params={'ref': sha})
    except GitHubError:
        return ''
    try:
        return base64.b64decode(data.get('content', '')).decode('utf-8', errors='replace')
    except (ValueError, TypeError):
        return ''


def find_run(full_name, sha):
    """The practice-tests run for this commit, or None if GitHub hasn't started one yet."""
    _, data = api('GET', f'/repos/{full_name}/actions/runs', params={'head_sha': sha, 'per_page': 20})
    runs = [r for r in data.get('workflow_runs', []) if r.get('path', '').endswith(WORKFLOW_PATH)]
    return max(runs, key=lambda r: r['id']) if runs else None


def read_report(full_name, run_id):
    """Download the run's JUnit report. Returns a score dict, or None if the run left no report."""
    _, data = api('GET', f'/repos/{full_name}/actions/runs/{run_id}/artifacts')
    art = next((a for a in data.get('artifacts', []) if a.get('name') == ARTIFACT_NAME and not a.get('expired')), None)
    if art is None:
        return None
    raw = download(art['archive_download_url'])
    try:
        z = zipfile.ZipFile(io.BytesIO(raw))
        xml = z.read('report.xml')
    except (zipfile.BadZipFile, KeyError):
        return None
    return parse_junit(xml)


def parse_junit(xml):
    root = ET.fromstring(xml)
    tests = []
    for case in root.iter('testcase'):
        bad = case.find('failure')
        if bad is None:
            bad = case.find('error')
        skipped = case.find('skipped') is not None
        msg = ''
        if bad is not None and bad.get('message'):
            msg = bad.get('message').strip().splitlines()[0][:300] if bad.get('message').strip() else ''
        tests.append({'name': case.get('name'), 'passed': bad is None and not skipped, 'message': msg})
    passed = sum(t['passed'] for t in tests)
    return {'passed': passed, 'total': len(tests),
            'percentage': round(100 * passed / len(tests), 1) if tests else 0.0, 'tests': tests}
