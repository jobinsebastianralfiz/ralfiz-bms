"""Project students: abstract upload, mentor chat, AI sprint plan onto a task
board, GitHub collaborator invites."""
import io
import shutil
import tempfile
from datetime import date
from unittest import mock

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from core.academic_plan_ai import PlanAIError, abstract_content, clean_plan, week_ranges
from core.academic_project_services import GitHubError, invite_collaborator, parse_repo
from core.models import ProjectSprint, Task, TeamMember
from employees.models import AcademicProject, Employee, Notification
from employees.portal_views import staff_projects
from employees.project_student_models import ProjectChatMessage

TMP_MEDIA = tempfile.mkdtemp(prefix='project-tools-test-')
PDF = b'%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF'


def docx_bytes(text):
    import docx
    d = docx.Document()
    d.add_paragraph(text)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


@override_settings(MEDIA_ROOT=TMP_MEDIA)
class ProjectToolsBase(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TMP_MEDIA, ignore_errors=True)

    def setUp(self):
        self.hr = User.objects.create_superuser('boss', 'boss@example.com', 'pw-123456')
        Employee.objects.create(user=self.hr, employee_id='EMP001', role='owner', status='active')
        self.user = User.objects.create_user('anjali', 'anjali@example.com', 'pw-123456',
                                             first_name='Anjali', last_name='Menon')
        self.emp = Employee.objects.create(user=self.user, employee_id='EMP950', employment_type='project',
                                           role='intern', phone='9876543210', status='active',
                                           joining_date=date(2026, 10, 1), github_username='anjali-dev')
        self.project = AcademicProject.objects.create(
            employee=self.emp, title='Smart Canteen', technology='Python Django',
            abstract='A canteen ordering app with menu, cart, orders and admin reports.',
            submission_date=date(2027, 3, 15))


class AbstractUploadTests(ProjectToolsBase):
    def test_student_uploads_pdf_and_both_sides_download_it(self):
        self.client.force_login(self.user)
        r = self.client.post(reverse('staff:my_project'), {
            'title': 'Smart Canteen', 'technology': 'Django', 'abstract': '', 'team_members': '',
            'abstract_file': SimpleUploadedFile('My Abstract.pdf', PDF, content_type='application/pdf')})
        self.assertEqual(r.status_code, 302)
        self.project.refresh_from_db()
        self.assertEqual(self.project.abstract_file_name, 'My Abstract.pdf')
        self.assertIn('/private/', self.project.abstract_file.path)
        r = self.client.get(reverse('staff:my_project_abstract'))
        self.assertEqual(b''.join(r.streaming_content), PDF)
        self.client.force_login(self.hr)
        r = self.client.get(reverse('project_student_abstract', args=[self.emp.pk]))
        self.assertEqual(r.status_code, 200)

    def test_wrong_type_or_fake_pdf_is_refused(self):
        self.client.force_login(self.user)
        for name, data in (('a.exe', b'MZ..'), ('a.pdf', b'<html>not a pdf')):
            self.client.post(reverse('staff:my_project'), {
                'title': 'X', 'abstract_file': SimpleUploadedFile(name, data)})
            self.project.refresh_from_db()
            self.assertFalse(self.project.abstract_file)

    def test_docx_text_goes_to_the_ai(self):
        self.project.abstract = ''
        self.project.abstract_file.save('a.docx', SimpleUploadedFile('a.docx', docx_bytes('Hostel mess billing')))
        blocks = abstract_content(self.project)
        self.assertIn('Hostel mess billing', blocks[-1]['text'])

    def test_pdf_goes_to_the_ai_as_a_document(self):
        self.project.abstract_file.save('a.pdf', SimpleUploadedFile('a.pdf', PDF))
        blocks = abstract_content(self.project)
        self.assertEqual(blocks[0]['type'], 'document')
        self.assertIn('<abstract>', blocks[-1]['text'])

    def test_no_abstract_means_no_plan(self):
        self.project.abstract = ''
        with self.assertRaises(PlanAIError):
            abstract_content(self.project)


class ChatTests(ProjectToolsBase):
    def test_student_message_reaches_owner_and_reply_reaches_student(self):
        self.client.force_login(self.user)
        self.client.post(reverse('staff:my_project_chat'), {'body': 'Sir, my login page gives an error'})
        msg = ProjectChatMessage.objects.get()
        self.assertTrue(msg.from_student)
        self.assertTrue(Notification.objects.filter(employee__user=self.hr, title__contains='project message').exists())

        self.client.force_login(self.hr)
        r = self.client.get(reverse('project_student_detail', args=[self.emp.pk]))
        self.assertContains(r, 'my login page gives an error')
        msg.refresh_from_db()
        self.assertIsNotNone(msg.read_at)
        self.client.post(reverse('project_student_chat', args=[self.emp.pk]), {'body': 'Check the CSRF token'})
        self.assertTrue(Notification.objects.filter(employee=self.emp, title__startswith='New message').exists())

        self.client.force_login(self.user)
        r = self.client.get(reverse('staff:my_project'))
        self.assertContains(r, 'mp-badge')
        r = self.client.get(reverse('staff:my_project_chat'))
        self.assertContains(r, 'Check the CSRF token')
        self.assertFalse(self.project.messages.filter(from_student=False, read_at__isnull=True).exists())

    def test_regular_intern_has_no_project_chat(self):
        user = User.objects.create_user('ravi', password='pw-123456')
        Employee.objects.create(user=user, employee_id='EMP951', employment_type='intern', role='intern',
                                status='active')
        self.client.force_login(user)
        self.assertEqual(self.client.post(reverse('staff:my_project_chat'), {'body': 'hi'}).status_code, 302)
        self.assertFalse(ProjectChatMessage.objects.exists())


AI_PLAN = {'sprints': [
    {'name': 'Week 1: Analysis', 'goal': 'Synopsis approved',
     'tasks': [{'title': 'Write the synopsis', 'description': 'Two pages.', 'label': 'Analysis', 'priority': 'high'},
               {'title': 'Draw the DFD', 'description': '', 'label': 'Design', 'priority': 'bogus'}]},
    {'name': 'Week 2: Database', 'goal': '', 'tasks': [
        {'title': 'Create the tables', 'description': '', 'label': 'Database', 'priority': 'medium'}]},
]}


class SprintPlanTests(ProjectToolsBase):
    def test_clean_plan_pins_each_sprint_to_its_week(self):
        weeks = week_ranges(date(2026, 12, 7), date(2026, 12, 20))
        plan = clean_plan(AI_PLAN, weeks)
        self.assertEqual([s['start_date'] for s in plan['sprints']], ['2026-12-07', '2026-12-14'])
        self.assertEqual(plan['sprints'][0]['tasks'][1]['priority'], 'medium')

    def test_draft_review_and_create_on_board(self):
        self.client.force_login(self.hr)
        weeks = week_ranges(date(2026, 12, 7), date(2026, 12, 20))
        with mock.patch('core.academic_plan_ai.draft_plan', return_value=clean_plan(AI_PLAN, weeks)):
            r = self.client.post(reverse('project_student_plan_draft', args=[self.emp.pk]))
        self.assertRedirects(r, reverse('project_student_plan', args=[self.emp.pk]))
        r = self.client.get(r.url)
        self.assertContains(r, 'Write the synopsis')

        r = self.client.post(reverse('project_student_plan', args=[self.emp.pk]), {
            'sprint_0': '1', 'name_0': 'Week 1: Analysis', 'goal_0': 'Synopsis approved',
            'task_0_0': '1', 'title_0_0': 'Write the synopsis (edited)', 'desc_0_0': 'Two pages.',
            'title_0_1': 'Draw the DFD',  # unticked
            'sprint_1': '1', 'name_1': 'Week 2: Database', 'task_1_0': '1', 'title_1_0': 'Create the tables'})
        self.assertEqual(r.status_code, 302)
        self.project.refresh_from_db()
        self.assertIsNone(self.project.plan_draft)
        board = self.project.board
        self.assertEqual(board.deadline, date(2027, 3, 15))
        sprints = list(ProjectSprint.objects.filter(project=board).order_by('order'))
        self.assertEqual([s.status for s in sprints], ['active', 'planned'])
        tasks = Task.objects.filter(project=board)
        self.assertEqual(sorted(tasks.values_list('title', 'status')),
                         [('Create the tables', 'backlog'), ('Write the synopsis (edited)', 'todo')])
        member = TeamMember.match_employee(self.emp)
        self.assertTrue(all(t.assigned_to_id == member.pk for t in tasks))
        self.assertIn(board, staff_projects(self.emp)[0])

        self.client.force_login(self.user)
        r = self.client.get(reverse('staff:my_project'))
        self.assertContains(r, 'Write the synopsis (edited)')
        self.assertNotContains(r, 'Create the tables')  # still in the backlog
        r = self.client.get(reverse('staff:project_board', args=[board.pk]))
        self.assertEqual(r.status_code, 200)

    def test_ai_error_is_shown_not_raised(self):
        self.client.force_login(self.hr)
        with mock.patch('core.academic_plan_ai.draft_plan', side_effect=PlanAIError('The AI is busy right now.')):
            r = self.client.post(reverse('project_student_plan_draft', args=[self.emp.pk]), follow=True)
        self.assertContains(r, 'The AI is busy right now.')

    def test_student_cannot_reach_hr_plan_pages(self):
        self.client.force_login(self.user)
        r = self.client.post(reverse('project_student_plan_draft', args=[self.emp.pk]))
        self.assertNotEqual(r.status_code, 200)
        self.project.refresh_from_db()
        self.assertIsNone(self.project.plan_draft)


class GitHubTests(ProjectToolsBase):
    def test_parse_repo(self):
        self.assertEqual(parse_repo('https://github.com/ralfiz/canteen.git'), ('ralfiz', 'canteen'))
        with self.assertRaises(GitHubError):
            parse_repo('https://gitlab.com/a/b')

    @mock.patch.dict('os.environ', {'GITHUB_TOKEN': ''})
    def test_no_token_explains_what_to_do(self):
        with self.assertRaisesMessage(GitHubError, 'GITHUB_TOKEN'):
            invite_collaborator('https://github.com/ralfiz/canteen', 'anjali-dev')

    @mock.patch.dict('os.environ', {'GITHUB_TOKEN': 'tok'})
    def test_invite_from_detail_page(self):
        self.client.force_login(self.hr)
        with mock.patch('core.academic_project_services.requests.put') as put:
            put.return_value.status_code = 201
            r = self.client.post(reverse('project_student_github', args=[self.emp.pk]),
                                 {'github_repo': 'github.com/ralfiz/canteen/', 'invite': '1'}, follow=True)
        url = put.call_args.args[0]
        self.assertEqual(url, 'https://api.github.com/repos/ralfiz/canteen/collaborators/anjali-dev')
        self.assertEqual(put.call_args.kwargs['headers']['Authorization'], 'Bearer tok')
        self.assertContains(r, 'invited to https://github.com/ralfiz/canteen')
        self.project.refresh_from_db()
        self.assertEqual(self.project.github_invited_as, 'anjali-dev')
        self.assertIsNotNone(self.project.github_invited_at)

    @mock.patch.dict('os.environ', {'GITHUB_TOKEN': 'tok'})
    def test_github_refusal_is_explained(self):
        self.client.force_login(self.hr)
        with mock.patch('core.academic_project_services.requests.put') as put:
            put.return_value.status_code = 403
            r = self.client.post(reverse('project_student_github', args=[self.emp.pk]),
                                 {'github_repo': 'https://github.com/ralfiz/canteen', 'invite': '1'}, follow=True)
        self.assertContains(r, 'admin rights')
        self.project.refresh_from_db()
        self.assertIsNone(self.project.github_invited_at)
