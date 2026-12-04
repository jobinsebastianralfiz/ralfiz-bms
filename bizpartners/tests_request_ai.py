import json
from types import SimpleNamespace
from unittest import mock

from django.core.cache import cache
from django.test import override_settings
from django.urls import reverse

from .models import JointProject
from .request_ai import RequestAIError, write_brief
from .tests_team import TeamBase

URL = 'bizpartners_portal:project_request_ai'


def fake_reply(payload, stop='end_turn'):
    return SimpleNamespace(stop_reason=stop, content=[SimpleNamespace(type='text', text=json.dumps(payload))])


@override_settings(CACHES={'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}})
class WriteItWithAI(TeamBase):
    def setUp(self):
        super().setUp()
        cache.clear()

    def post(self, **data):
        base = {'title': '', 'client_name': 'Al Noor Clinic', 'description': 'app for clinic booking, whatsapp reminders, arabic',
                'budget': '', 'wanted_by': ''}
        base.update(data)
        return self.client.post(reverse(URL), base)

    @mock.patch('bizpartners.request_ai._client')
    def test_rough_notes_become_a_brief_and_nothing_is_saved(self, client):
        client.return_value.beta.messages.create.return_value = fake_reply(
            {'title': 'Clinic booking app', 'brief': 'Goal\nPatients book visits.\nMain features\n- WhatsApp reminders',
             'questions': ['Android, iPhone or both?']})
        self.client.force_login(self.owner)
        r = self.post()
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()['title'], 'Clinic booking app')
        self.assertIn('WhatsApp reminders', r.json()['brief'])
        self.assertEqual(r.json()['questions'], ['Android, iPhone or both?'])
        kw = client.return_value.beta.messages.create.call_args.kwargs
        self.assertIn('<notes>\napp for clinic booking', kw['messages'][0]['content'])
        self.assertIn('Who it is for: Al Noor Clinic', kw['messages'][0]['content'])
        self.assertEqual(JointProject.objects.filter(requested_by_partner=True).count(), 0)

    def test_too_short_is_refused_without_calling_ai(self):
        self.client.force_login(self.owner)
        with mock.patch('bizpartners.request_ai._client') as client:
            r = self.post(description='app')
        self.assertEqual(r.status_code, 400)
        self.assertIn('Write a line or two', r.json()['detail'])
        client.assert_not_called()

    def test_missing_key_reads_as_plain_words(self):
        self.client.force_login(self.owner)
        with mock.patch('bizpartners.request_ai._client', side_effect=RequestAIError('AI drafting needs a Claude API key.')):
            r = self.post()
        self.assertEqual(r.status_code, 400)
        self.assertIn('Claude API key', r.json()['detail'])

    @mock.patch('bizpartners.request_ai._client')
    def test_hourly_limit(self, client):
        client.return_value.beta.messages.create.return_value = fake_reply({'title': 'x', 'brief': 'Goal\nx', 'questions': []})
        self.client.force_login(self.owner)
        with mock.patch('bizpartners.portal_views.AI_PER_HOUR', 2):
            self.assertEqual(self.post().status_code, 200)
            self.assertEqual(self.post().status_code, 200)
            self.assertEqual(self.post().status_code, 429)

    def test_team_members_and_get_are_refused(self):
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(reverse(URL)).status_code, 405)
        self.add_member()
        self.client.post(reverse('bizpartners_portal:login'), {'username': 'sara@x.sa', 'password': 'Str0ng-pass-99'})
        self.assertNotEqual(self.post().status_code, 200)

    def test_form_page_has_the_button(self):
        self.client.force_login(self.owner)
        r = self.client.get(reverse('bizpartners_portal:project_request'))
        self.assertContains(r, 'Write it with AI')
        self.assertContains(r, reverse(URL))

    @mock.patch('bizpartners.request_ai._client')
    def test_refusal_and_empty_brief(self, client):
        client.return_value.beta.messages.create.return_value = fake_reply({}, stop='refusal')
        with self.assertRaises(RequestAIError):
            write_brief('a booking app for a clinic')
        client.return_value.beta.messages.create.return_value = fake_reply({'title': '', 'brief': ' ', 'questions': []})
        with self.assertRaises(RequestAIError):
            write_brief('a booking app for a clinic')
