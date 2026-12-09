"""Grade queued practice-project submissions.

Run as its own Railway service from this repo:
    python manage.py run_practice_grader
It polls the database (no Redis), so several copies can run side by side:
skip_locked means two workers never take the same submission.

Needs GRADER_URL and GRADER_TOKEN. Package and code bytes come from the
database, so this service needs no access to the web service's volume.
"""
import logging
import time
from datetime import timedelta

import requests
from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import close_old_connections, transaction
from django.db.models import F, Q
from django.utils import timezone

from practice_projects import services
from practice_projects.models import PracticeSubmission

log = logging.getLogger(__name__)
STALE_AFTER = timedelta(minutes=10)


def claim_next():
    """Lock the oldest queued submission (or one stuck 'running' for 10+ minutes)."""
    stale = timezone.now() - STALE_AFTER
    with transaction.atomic():
        s = (PracticeSubmission.objects.select_for_update(skip_locked=True)
             .filter(Q(status='queued') | Q(status='running', locked_at__lt=stale))
             .order_by('submitted_at').first())
        if s is None:
            return None
        PracticeSubmission.objects.filter(pk=s.pk).update(
            status='running', locked_at=timezone.now(), grader_tries=F('grader_tries') + 1)
    return PracticeSubmission.objects.select_related('assignment__project').get(pk=s.pk)


def grade(s):
    p = s.assignment.project
    r = requests.post(
        f'{settings.GRADER_URL.rstrip("/")}/grade',
        headers={'X-Grader-Token': settings.GRADER_TOKEN},
        files={'package': ('package.zip', bytes(p.grader_zip), 'application/zip'),
               'submission': (p.module, s.code.encode('utf-8'), 'text/x-python')},
        timeout=p.timeout_seconds + 30,
    )
    r.raise_for_status()
    data = r.json()
    if not isinstance(data, dict) or 'passed' not in data or 'total' not in data:
        raise ValueError('Grader answered without a score')
    return data


def run_once():
    """Grade one submission. Returns False when the queue is empty."""
    s = claim_next()
    if s is None:
        return False
    try:
        data = grade(s)
    except Exception as e:  # noqa: BLE001 - any failure here is ours, not the intern's
        log.warning('Grading %s failed (try %s): %s', s.pk, s.grader_tries, e)
        services.grading_failed(s, e)
        return True
    services.save_result(s, data)
    return True


class Command(BaseCommand):
    help = 'Grade queued practice-project submissions (runs forever; --once for one pass)'

    def add_arguments(self, parser):
        parser.add_argument('--once', action='store_true', help='Grade what is queued now, then stop')

    def handle(self, *args, **opts):
        if not (settings.GRADER_URL and settings.GRADER_TOKEN):
            self.stderr.write('GRADER_URL and GRADER_TOKEN must be set.')
            if opts['once']:
                return
        self.stdout.write('Practice grader worker started')
        while True:
            close_old_connections()
            try:
                busy = settings.GRADER_URL and settings.GRADER_TOKEN and run_once()
            except Exception:  # noqa: BLE001 - keep the worker alive
                log.exception('Practice grader loop error')
                busy = False
            if opts['once'] and not busy:
                return
            if not busy:
                time.sleep(3)
