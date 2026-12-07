"""Business-partner joint projects and their issue lists for the owner screens of the mobile app.

Mounted under /api/employees/owner/joint-projects/ (JWT, owner or partner role, like the other
owner endpoints). The web pages stay the full tool; the app lists projects, follows the issue
list, adds and edits issues with pictures and ticks them Done.
"""
from django.db.models import Count, Max, Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from employees.views import IsOwnerOrPartner
from .issue_views import MAX_IMAGES, save_images
from .models import JointIssue, JointIssueImage, JointIssueSeen, JointProject, partner_side_issues

NEVER_SEEN_DAYS = 7   # before someone first opens a project, partner issues from the last week count as new


def _since(user, project_id, seen):
    return seen.get(project_id) or timezone.now() - timezone.timedelta(days=NEVER_SEEN_DAYS)


def _seen_map(user):
    return dict(JointIssueSeen.objects.filter(user=user).values_list('project_id', 'seen_at'))


def _new_counts(user, projects):
    """{project_id: partner issues added since this person last opened it}."""
    seen = _seen_map(user)
    out = {}
    rows = (partner_side_issues(JointIssue.objects.filter(project__in=projects))
            .values_list('project_id', 'created_at'))
    for pid, at in rows:
        if at > _since(user, pid, seen):
            out[pid] = out.get(pid, 0) + 1
    return out


def _person(u):
    if not u:
        return ''
    return u.get_full_name() or u.username


def _image(request, im):
    return {'id': str(im.pk), 'url': request.build_absolute_uri(
        f'/api/employees/owner/joint-issues/pictures/{im.pk}/')}


def _issue(request, i, partner_users):
    """partner_users: {user_id: name to show} for the partner's own logins."""
    return {
        'id': str(i.pk), 'number': i.number, 'page': i.page, 'section': i.section, 'title': i.title,
        'action': i.action, 'notes': i.notes, 'source': i.source, 'source_display': i.get_source_display(),
        'is_done': i.is_done, 'done_at': i.done_at, 'done_by': _person(i.done_by),
        'added_by': partner_users.get(i.created_by_id) or _person(i.created_by),
        'added_by_partner': i.created_by_id in partner_users,
        'created_at': i.created_at, 'updated_at': i.updated_at,
        'images': [_image(request, im) for im in i.images.all()],
    }


def _partner_users(project):
    """{user_id: name} for the partner's login and their team logins, named as staff know them."""
    partner = project.partner
    names = {uid: f'{name} ({partner.display_name})' for uid, name in partner.team.values_list('user_id', 'name')}
    if partner.user_id:
        names[partner.user_id] = partner.name or partner.display_name
    return names


def _project(p, counts=None, new=0):
    c = counts or {}
    return {
        'id': str(p.pk), 'title': p.title, 'client_name': p.client_name,
        'partner': p.partner.display_name, 'partner_country': p.partner.country,
        'status': p.status, 'status_display': p.get_status_display(), 'progress': p.progress,
        'deadline': p.deadline, 'live_url': p.live_url,
        'requested_by_partner': p.requested_by_partner,
        'issues_total': c.get('total', 0), 'issues_open': c.get('open', 0),
        'issues_done': c.get('total', 0) - c.get('open', 0),
        'new_issues': new, 'last_issue_at': c.get('last'),
        'updated_at': p.updated_at,
    }


@extend_schema(tags=['Owner - Business partners'])
class JointProjectListView(APIView):
    """Joint projects with issue counts. Projects with new partner issues come first, then
    the ones with open issues. ?status=active|all|<status> (default: everything not cancelled)."""
    permission_classes = [IsOwnerOrPartner]

    def get(self, request):
        qs = JointProject.objects.select_related('partner').annotate(
            n_total=Count('issues'), n_open=Count('issues', filter=Q(issues__is_done=False)),
            last=Max('issues__created_at'))
        st = request.query_params.get('status', '')
        if st == 'active':
            qs = qs.filter(status__in=JointProject.ACTIVE)
        elif st and st != 'all':
            qs = qs.filter(status=st)
        elif not st:
            qs = qs.exclude(status='cancelled')
        projects = list(qs)
        new = _new_counts(request.user, projects)
        rows = [_project(p, {'total': p.n_total, 'open': p.n_open, 'last': p.last}, new.get(p.pk, 0))
                for p in projects]
        rows.sort(key=lambda r: (-r['new_issues'], -r['issues_open'], r['title'].lower()))
        return Response({
            'results': rows,
            'totals': {'projects': len(rows), 'open_issues': sum(r['issues_open'] for r in rows),
                       'new_issues': sum(r['new_issues'] for r in rows)},
            'statuses': [{'value': v, 'label': l} for v, l in JointProject.STATUS_CHOICES],
        })


@extend_schema(tags=['Owner - Business partners'])
class JointIssueAlertsView(APIView):
    """Badge for the app: partner issues not yet seen, across all projects."""
    permission_classes = [IsOwnerOrPartner]

    def get(self, request):
        projects = list(JointProject.objects.exclude(status='cancelled'))
        new = _new_counts(request.user, projects)
        return Response({'new_issues': sum(new.values()), 'projects': len([v for v in new.values() if v])})


@extend_schema(tags=['Owner - Business partners'])
class JointProjectIssuesView(APIView):
    """GET: the project and its issues, newest first (?status=open|done, ?page=, ?q=). Opening it
    marks the project seen for this login. POST (multipart or JSON): add one issue, `images` files."""
    permission_classes = [IsOwnerOrPartner]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get(self, request, pk):
        from .issue_views import _filtered, _pages, _summary
        project = get_object_or_404(JointProject.objects.select_related('partner'), pk=pk)
        new = _new_counts(request.user, [project]).get(project.pk, 0)
        since = _since(request.user, project.pk, _seen_map(request.user))
        issues = list(_filtered(project, request.query_params).select_related('created_by').order_by('-number'))
        partner_users = _partner_users(project)
        summary = _summary(project)
        rows = []
        for i in issues:
            row = _issue(request, i, partner_users)
            row['is_new'] = row['added_by_partner'] and i.created_at > since
            rows.append(row)
        JointIssueSeen.objects.update_or_create(user=request.user, project=project,
                                                defaults={'seen_at': timezone.now()})
        return Response({
            'project': _project(project, {'total': summary['total'], 'open': summary['open']}, new),
            'summary': summary, 'pages': _pages(project), 'issues': rows,
            'sources': [{'value': v, 'label': l} for v, l in JointIssue.SOURCE_CHOICES],
            'max_images': MAX_IMAGES,
        })

    def post(self, request, pk):
        project = get_object_or_404(JointProject, pk=pk)
        d = request.data
        title = (d.get('title') or '').strip()
        if not title:
            return Response({'title': ['Write the issue first.']}, status=status.HTTP_400_BAD_REQUEST)
        issue = JointIssue.add_many(project, [{
            'page': d.get('page', ''), 'section': d.get('section', ''), 'title': title,
            'action': d.get('action', ''), 'notes': d.get('notes', ''), 'source': d.get('source') or 'ralfiz',
            'is_done': str(d.get('is_done', '')).lower() in ('1', 'true', 'on')}], user=request.user)[0]
        skipped = save_images(request, issue)
        issue.refresh_from_db()
        return Response({'issue': _issue(request, issue, _partner_users(project)), 'progress': project.progress,
                         'skipped': skipped}, status=status.HTTP_201_CREATED)


@extend_schema(tags=['Owner - Business partners'])
class JointIssueDetailView(APIView):
    """PATCH: change any of page, section, title, action, notes, source, is_done; send `images` files
    to add pictures and `remove_image` ids to drop them. Returns the issue and the project's new % done."""
    permission_classes = [IsOwnerOrPartner]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def patch(self, request, pk, issue_id):
        issue = get_object_or_404(JointIssue.objects.select_related('project__partner'), pk=issue_id, project_id=pk)
        d = request.data
        if 'title' in d:
            title = (d.get('title') or '').strip()
            if not title:
                return Response({'title': ['The issue cannot be empty.']}, status=status.HTTP_400_BAD_REQUEST)
            issue.title = title[:500]
        for name, size in (('page', 80), ('section', 120)):
            if name in d:
                setattr(issue, name, (d.get(name) or '').strip()[:size])
        for name in ('action', 'notes'):
            if name in d:
                setattr(issue, name, (d.get(name) or '').strip())
        if d.get('source') in dict(JointIssue.SOURCE_CHOICES):
            issue.source = d['source']
        if 'is_done' in d:
            issue.set_done(str(d.get('is_done')).lower() in ('1', 'true', 'on'), request.user)
        issue.save()
        removed = d.getlist('remove_image') if hasattr(d, 'getlist') else (d.get('remove_image') or [])
        for img in issue.images.filter(pk__in=[r for r in removed if r]):
            img.delete()
        skipped = save_images(request, issue)
        pct = JointIssue.sync_progress(issue.project)
        issue = JointIssue.objects.select_related('done_by', 'created_by').prefetch_related('images').get(pk=issue.pk)
        return Response({'issue': _issue(request, issue, _partner_users(issue.project)), 'progress': pct,
                         'skipped': skipped})


@extend_schema(tags=['Owner - Business partners'])
class JointIssuePictureView(APIView):
    """The picture file itself (the app sends its token, so pictures are never public)."""
    permission_classes = [IsOwnerOrPartner]

    def get(self, request, image_id):
        im = get_object_or_404(JointIssueImage, pk=image_id)
        try:
            return FileResponse(im.image.open('rb'))
        except (FileNotFoundError, OSError):
            raise Http404('That picture is missing.')
