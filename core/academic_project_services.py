"""Behind the academic project pages: the student's task board, the AI sprint
plan going onto it, the GitHub invite, and chat notifications.

The board is an ordinary core.Project (under an internal "Academic Projects"
client) so the existing board, weekly sprints and staff-portal board views all
work for the student without a second task system.
"""
import logging
import re
from datetime import date, timedelta

import requests
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

logger = logging.getLogger(__name__)

ACADEMIC_CLIENT_NAME = 'Academic Projects'
ACADEMIC_CLIENT_EMAIL = 'academic-projects@ralfiz.invalid'


def academic_client():
    from .models import Client
    client = Client.objects.filter(name=ACADEMIC_CLIENT_NAME, email=ACADEMIC_CLIENT_EMAIL).first()
    if client is None:
        client = Client.objects.create(
            name=ACADEMIC_CLIENT_NAME, company_name='Ralfiz Academic Projects', email=ACADEMIC_CLIENT_EMAIL,
            notes='Internal client that holds project students\' task boards. Not a paying client.')
    return client


def _prefix(employee):
    letters = ''.join(w[0] for w in employee.full_name.split() if w[:1].isalpha()).upper()
    return ('P' + letters)[:4] or 'PRJ'


def mentor_member(project):
    """The mentor's TeamMember, if they have one: they lead the student's board."""
    from .models import TeamMember
    if not project.mentor_id:
        return None
    return TeamMember.objects.filter(user_id=project.mentor_id, is_active=True).first()


def ensure_board(project):
    """The student's board, made on first use and kept in step with the project."""
    from .models import Project, TeamMember
    emp = project.employee
    member = TeamMember.for_employee(emp)
    name = f'{emp.full_name} - {project.title or "Academic project"}'[:255]
    board = project.board
    if board is None:
        with transaction.atomic():
            board = Project.objects.create(
                client=academic_client(), name=name, project_type='other', status='in_progress',
                description=project.abstract or '', tech_stack=project.technology[:255],
                start_date=emp.joining_date, deadline=project.submission_date,
                github_repo=project.github_repo, task_prefix=_prefix(emp), members_can_complete=True,
                notes=f'Academic project board for {emp.employee_id}. Managed from Project Students.',
            )
            project.board = board
            project.save(update_fields=['board', 'updated_at'])
    else:
        board.name, board.deadline = name, project.submission_date
        board.tech_stack, board.github_repo = project.technology[:255], project.github_repo
        board.save(update_fields=['name', 'deadline', 'tech_stack', 'github_repo', 'updated_at'])
    board.team_members.add(member)
    lead = mentor_member(project)
    if lead and board.team_lead_id != lead.pk:
        board.team_lead = lead
        board.save(update_fields=['team_lead', 'updated_at'])
        board.team_members.add(lead)
    return board


def board_summary(project):
    """Open tasks for the student, grouped for My project: this week's sprint and counts."""
    board = project.board
    if board is None:
        return None
    tasks = list(board.tasks.exclude(status='backlog').select_related('sprint').order_by('status', 'due_date'))
    active = board.sprints.filter(status='active').first()
    done = sum(1 for t in tasks if t.status == 'completed')
    return {
        'board': board,
        'sprint': active,
        'sprints': list(board.sprints.all()),
        'tasks': [t for t in tasks if t.status != 'completed'][:12],
        'done': done,
        'total': len(tasks),
        'percent': round(done * 100 / len(tasks)) if tasks else 0,
    }


def create_plan_on_board(project, sprints, by):
    """Put the reviewed plan on the board: one ProjectSprint per week, its tasks
    assigned to the student. The first week starts now (its tasks in To Do); the
    rest wait in the backlog until the mentor starts them.

    `sprints` is [{'name', 'goal', 'start_date': date, 'end_date': date,
    'tasks': [{'title', 'description', 'label', 'priority'}]}].
    """
    from .models import ProjectSprint, Task, TeamMember
    from .task_rules import next_code

    board = ensure_board(project)
    member = TeamMember.for_employee(project.employee)
    order = (board.sprints.order_by('-order').values_list('order', flat=True).first() or 0)
    has_active = board.sprints.filter(status='active').exists()
    created = 0
    with transaction.atomic():
        for i, sp in enumerate(sprints):
            order += 1
            start_now = not has_active and i == 0
            sprint = ProjectSprint.objects.create(
                project=board, name=sp['name'][:60], goal=(sp.get('goal') or '')[:255], order=order,
                start_date=sp['start_date'], end_date=max(sp['end_date'], sp['start_date']),
                status='active' if start_now else 'planned',
                started_at=timezone.now() if start_now else None, started_by=by if start_now else None)
            for t in sp['tasks']:
                Task.objects.create(
                    project=board, sprint=sprint, title=t['title'][:255], description=t.get('description', '')[:2000],
                    category=(t.get('label') or '')[:60],
                    priority=t.get('priority') if t.get('priority') in dict(Task.PRIORITY_CHOICES) else 'medium',
                    status='todo' if start_now else 'backlog', assigned_to=member, due_date=sprint.end_date,
                    code=next_code(board), status_changed_at=timezone.now())
                created += 1
        project.plan_draft = None
        project.plan_created_at = timezone.now()
        project.save(update_fields=['plan_draft', 'plan_created_at', 'updated_at'])
    return created


# ---------------------------------------------------------------- GitHub

GITHUB_REPO_RE = re.compile(r'^(?:https?://)?(?:www\.)?github\.com/([\w.-]+)/([\w.-]+?)(?:\.git)?/?$')


class GitHubError(Exception):
    pass


def parse_repo(url):
    m = GITHUB_REPO_RE.match((url or '').strip())
    if not m:
        raise GitHubError('Enter the repository as https://github.com/owner/repo.')
    return m.group(1), m.group(2)


def github_token():
    import os
    return os.getenv('GITHUB_TOKEN', '').strip()


def invite_collaborator(repo_url, username, permission='push'):
    """Invite a GitHub user to a repository. Returns 'invited' or 'already'.

    Needs GITHUB_TOKEN (a token with admin rights on the repository) on the server.
    """
    owner, repo = parse_repo(repo_url)
    if not re.fullmatch(r'[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})', username or ''):
        raise GitHubError('The student has not saved a valid GitHub username yet.')
    token = github_token()
    if not token:
        raise GitHubError('GitHub invites need a GITHUB_TOKEN on the server. Add it in Railway, then try again.')
    try:
        resp = requests.put(
            f'https://api.github.com/repos/{owner}/{repo}/collaborators/{username}',
            json={'permission': permission}, timeout=20,
            headers={'Authorization': f'Bearer {token}', 'Accept': 'application/vnd.github+json',
                     'X-GitHub-Api-Version': '2022-11-28'})
    except requests.RequestException:
        raise GitHubError('Could not reach GitHub. Try again in a minute.')
    if resp.status_code == 201:
        return 'invited'
    if resp.status_code == 204:
        return 'already'
    if resp.status_code == 404:
        raise GitHubError('GitHub could not find that repository or user, or the token has no access to it.')
    if resp.status_code in (401, 403):
        raise GitHubError('GitHub refused the invite: the token needs admin rights on this repository.')
    if resp.status_code == 422:
        raise GitHubError('GitHub did not accept the invite (check the username and repository).')
    raise GitHubError(f'GitHub returned an error ({resp.status_code}).')


# ---------------------------------------------------------------- chat

def notify_chat(message, request=None):
    """Tell the other side about a new chat message. Never blocks the send."""
    try:
        from employees.fee_notify import _send
        from employees.models import Employee
        project = message.project
        emp = project.employee
        if message.from_student:
            title = f'{emp.full_name} sent a project message'
            data = {'kind': 'project_chat', 'employee_id': str(emp.pk),
                    'url': reverse('project_student_detail', args=[emp.pk]) + '#chat'}
            people = Employee.objects.filter(status='active', role__in=('owner', 'partner'))
            if project.mentor_id:
                people = people | Employee.objects.filter(status='active', user_id=project.mentor_id)
            for person in people.distinct():
                if person.pk != emp.pk:
                    _send(person, title, message.body[:200], data)
        else:
            _send(emp, f'New message from {message.sender_name}', message.body[:200],
                  {'kind': 'project_chat', 'url': reverse('staff:my_project_chat')})
    except Exception:  # noqa: BLE001
        logger.exception('Could not send the project chat notification for %s', message.pk)


def plan_window(project, today=None):
    """(start, end) the AI plans between: from today (or joining, if later) to
    the submission date, else 12 weeks."""
    today = today or timezone.localdate()
    start = max(today, project.employee.joining_date or today)
    start = start - timedelta(days=start.weekday())  # the Monday of that week
    end = project.submission_date if project.submission_date and project.submission_date > start + timedelta(days=13) \
        else start + timedelta(weeks=12) - timedelta(days=1)
    return start, end


def parse_draft_dates(draft):
    """Stored draft (ISO strings) to the shape create_plan_on_board takes."""
    out = []
    for sp in draft.get('sprints', []):
        try:
            out.append({**sp, 'start_date': date.fromisoformat(sp['start_date']),
                        'end_date': date.fromisoformat(sp['end_date'])})
        except (KeyError, ValueError):
            continue
    return out
