"""Joint projects + issue lists for the mobile app's owner screens (bizpartners/app_api.py)."""
import io
import tempfile
from datetime import timedelta
from decimal import Decimal as D
from unittest import mock

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone
from PIL import Image
from rest_framework.test import APIClient

from employees.models import Employee, Notification
from .models import BusinessPartner, JointIssue, JointIssueImage, JointProject, PartnerTeamMember

API = '/api/employees/owner/'


def _png(name='shot.png'):
    buf = io.BytesIO()
    Image.new('RGB', (40, 30), (200, 0, 0)).save(buf, 'PNG')
    return SimpleUploadedFile(name, buf.getvalue(), content_type='image/png')


@override_settings(MEDIA_ROOT=tempfile.mkdtemp())
class JointIssueApi(TestCase):
    def setUp(self):
        boss = User.objects.create_user('boss', password='pw-123456')
        self.owner = Employee.objects.create(user=boss, employee_id='OWN1', role='owner', status='active',
                                             phone='9000000001')
        intern_user = User.objects.create_user('intern', password='pw-123456')
        Employee.objects.create(user=intern_user, employee_id='INT1', role='intern', status='active',
                                phone='9000000002')
        self.puser = User.objects.create_user('ahmed', password='pw-123456')
        self.partner = BusinessPartner.objects.create(name='Ahmed', company_name='Riyadh Tech', user=self.puser)
        self.project = JointProject.objects.create(partner=self.partner, title='Alameriah Website',
                                                   client_name='Alameriah', status='in_progress',
                                                   contract_value=D('1000'))
        self.quiet = JointProject.objects.create(partner=self.partner, title='Quiet App', status='in_progress')
        self.api = APIClient()
        self.api.force_authenticate(boss)
        self.intern_api = APIClient()
        self.intern_api.force_authenticate(intern_user)

    def by_partner(self, title, user=None, **kw):
        return JointIssue.add_many(self.project, [{'title': title, **kw}], user=user or self.puser)[0]

    def test_only_owners_and_partners_get_in(self):
        self.assertEqual(self.intern_api.get(API + 'joint-projects/').status_code, 403)
        self.assertEqual(self.api.get(API + 'joint-projects/').status_code, 200)

    def test_list_counts_and_new_badge_clears_when_opened(self):
        self.by_partner('Logo blurry')
        self.by_partner('Typo', is_done=True)
        JointIssue.add_many(self.project, [{'title': 'Staff note'}])        # added by Ralfiz: never "new"
        member_user = User.objects.create_user('pm', password='pw-123456')
        PartnerTeamMember.objects.create(partner=self.partner, user=member_user, name='PM')
        self.by_partner('Menu broken', user=member_user)                      # partner's team login counts
        r = self.api.get(API + 'joint-projects/').json()
        first = r['results'][0]
        self.assertEqual(first['title'], 'Alameriah Website')
        self.assertEqual((first['issues_total'], first['issues_open'], first['issues_done']), (4, 3, 1))
        self.assertEqual(first['new_issues'], 3)
        self.assertEqual(first['partner'], 'Riyadh Tech')
        self.assertEqual(r['totals']['new_issues'], 3)
        self.assertEqual(self.api.get(API + 'joint-projects/alerts/').json()['new_issues'], 3)

        d = self.api.get(f'{API}joint-projects/{self.project.pk}/issues/').json()
        self.assertEqual([i['number'] for i in d['issues']], [4, 3, 2, 1])   # newest first
        self.assertEqual([i['is_new'] for i in d['issues']], [True, False, True, True])
        self.assertTrue(d['issues'][0]['added_by_partner'])
        self.assertEqual(d['issues'][0]['added_by'], 'PM (Riyadh Tech)')
        self.assertEqual(d['issues'][3]['added_by'], 'Ahmed')
        self.assertEqual(d['summary']['open'], 3)
        # opened: nothing is new any more, until the partner adds another
        self.assertEqual(self.api.get(API + 'joint-projects/alerts/').json()['new_issues'], 0)
        self.by_partner('Footer wrong')
        self.assertEqual(self.api.get(API + 'joint-projects/').json()['results'][0]['new_issues'], 1)

    def test_filters(self):
        self.by_partner('Logo blurry', page='Home')
        self.by_partner('Typo', page='About', is_done=True)
        url = f'{API}joint-projects/{self.project.pk}/issues/'
        self.assertEqual([i['title'] for i in self.api.get(url, {'status': 'open'}).json()['issues']], ['Logo blurry'])
        self.assertEqual([i['title'] for i in self.api.get(url, {'page': 'About'}).json()['issues']], ['Typo'])
        self.assertEqual([i['title'] for i in self.api.get(url, {'q': 'logo'}).json()['issues']], ['Logo blurry'])

    def test_add_with_picture_tick_done_and_progress(self):
        url = f'{API}joint-projects/{self.project.pk}/issues/'
        self.assertEqual(self.api.post(url, {'title': ' '}, format='multipart').status_code, 400)
        r = self.api.post(url, {'title': 'Button misaligned', 'page': 'Home', 'images': [_png()]}, format='multipart')
        self.assertEqual(r.status_code, 201)
        issue = r.json()['issue']
        self.assertEqual((issue['number'], issue['source'], len(issue['images'])), (1, 'ralfiz', 1))
        self.assertFalse(issue['added_by_partner'])
        pic = self.api.get(issue['images'][0]['url'])
        self.assertEqual(pic.status_code, 200)
        self.assertEqual(b''.join(pic.streaming_content)[:4], b'\x89PNG')
        self.assertEqual(self.intern_api.get(issue['images'][0]['url']).status_code, 403)

        self.by_partner('Second')
        r = self.api.patch(f"{url}{issue['id']}/", {'is_done': True}, format='json').json()
        self.assertTrue(r['issue']['is_done'])
        self.assertEqual(r['issue']['done_by'], 'boss')
        self.assertEqual(r['progress'], 50)
        self.project.refresh_from_db()
        self.assertEqual(self.project.progress, 50)

        r = self.api.patch(f"{url}{issue['id']}/", {'notes': 'Fixed on staging', 'title': 'Button misaligned on Home',
                                                    'remove_image': issue['images'][0]['id']}, format='multipart')
        body = r.json()['issue']
        self.assertEqual((body['notes'], body['title'], body['images']), ('Fixed on staging', 'Button misaligned on Home', []))
        self.assertFalse(JointIssueImage.objects.exists())
        self.assertEqual(self.api.patch(f"{url}{issue['id']}/", {'title': ''}, format='json').status_code, 400)

    def test_partner_issues_and_project_requests_notify_with_project_id(self):
        self.client.force_login(self.puser)
        with mock.patch('employees.utils.send_push_notification') as push:
            self.client.post(f'/partner/projects/{self.project.pk}/issues/add/', {'title': 'Slider stuck'})
        n = Notification.objects.get(employee=self.owner)
        self.assertEqual(n.data, {'kind': 'joint_issues', 'project_id': str(self.project.pk)})
        if push.called:
            self.assertEqual(push.call_args.args[3]['project_id'], str(self.project.pk))

        from .issue_views import notify_project_request
        with mock.patch('employees.utils.send_push_notification') as push:
            notify_project_request(self.quiet)
        n = Notification.objects.filter(employee=self.owner).latest('created_at')
        self.assertEqual(n.data['kind'], 'joint_project_request')
        self.assertIn('asked for a new project', n.title)
        push.assert_called_once()
