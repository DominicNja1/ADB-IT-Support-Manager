"""Regression tests for the branches, authentication, and issue workflow."""

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.contrib.staticfiles.finders import find
from django.test import TestCase

from .models import Branch, Machine, MachineIssue, Region


class ADBBranchNetworkTests(TestCase):
    def test_seed_branch_network_creates_all_locations_with_regions(self):
        call_command('seed_branch_network')

        self.assertEqual(Region.objects.count(), 10)
        self.assertEqual(
            Branch.objects.filter(region__isnull=False).count(),
            90,
        )
        self.assertEqual(
            Branch.objects.filter(location_type='Branch', region__isnull=False).count(),
            87,
        )
        self.assertEqual(
            Branch.objects.filter(location_type='Agency', region__isnull=False).count(),
            3,
        )

    def test_authenticated_session_returns_all_database_branches(self):
        call_command('seed_branch_network')
        user = get_user_model().objects.create_user(
            email='branches@example.com',
            name='Branch Test Officer',
            role='IT Support',
            password='test-password',
        )
        self.client.force_login(user)

        response = self.client.get('/api/session/')

        self.assertEqual(response.status_code, 200)
        branch_names = {branch['name'] for branch in response.json()['branches']}
        self.assertEqual(len(branch_names), 90)
        self.assertIn('Head Office', branch_names)
        self.assertIn('ADB House Branch', branch_names)


class HomePageTests(TestCase):
    def test_home_page_renders_template_and_static_assets(self):
        response = self.client.get('/')

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'index.html')
        self.assertContains(response, '/static/css/styles.css')
        self.assertContains(response, '/static/js/app.js')
        self.assertContains(
            response,
            'data-nav="issue" class="nav-tab is-active">DASHBOARD',
        )
        self.assertNotContains(response, 'data-nav="add-issue"')
        self.assertContains(
            response,
            'id="btn-add-issue-from-dashboard" class="btn btn-primary"',
        )
        self.assertContains(response, 'data-branch-dropdown="record-branch"')
        self.assertContains(response, 'class="branch-dropdown-search"')
        self.assertTrue(find('css/styles.css'))
        self.assertTrue(find('js/app.js'))

    def test_required_static_asset_urls_return_successfully(self):
        for asset in ('css/styles.css', 'js/app.js'):
            with self.subTest(asset=asset):
                response = self.client.get(f'/static/{asset}')
                self.assertEqual(response.status_code, 200)


class RepeatedMachineIssueTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            email='officer@example.com',
            name='Test Officer',
            role='IT Support',
            password='test-password',
        )
        self.client.force_login(self.user)

    def test_machine_tag_and_serial_number_can_be_reused(self):
        payload = {
            'machine_tag': 'ADB-LPT-0412',
            'serial_number': '5CD3248K9M',
            'branch': 'Head Office',
            'department': 'Finance',
            'hardware_type': 'Laptop',
            'summary': 'Battery replacement',
        }

        first_response = self.client.post('/api/issues/create/', payload)
        second_response = self.client.post(
            '/api/issues/create/',
            {**payload, 'summary': 'Screen replacement'},
        )

        self.assertEqual(first_response.status_code, 201)
        self.assertEqual(second_response.status_code, 201)
        self.assertEqual(
            Machine.objects.filter(
                machine_tag='ADB-LPT-0412',
                serial_number='5CD3248K9M',
            ).count(),
            1,
        )

    def test_database_officer_login_returns_issues_from_database(self):
        create_response = self.client.post(
            '/api/issues/create/',
            {
                'machine_tag': 'ADB-LPT-0412',
                'serial_number': '5CD3248K9M',
                'branch': 'Head Office',
                'department': 'Finance',
                'hardware_type': 'Laptop',
                'summary': 'Battery replacement',
            },
        )
        self.assertEqual(create_response.status_code, 201)
        issue_id = create_response.json()['issue']['id']

        self.client.logout()
        login_response = self.client.post(
            '/api/login/',
            {'identifier': self.user.email, 'password': 'test-password'},
        )

        self.assertEqual(login_response.status_code, 200)
        self.assertEqual(login_response.json()['officer']['email'], self.user.email)
        self.assertEqual(
            [issue['id'] for issue in login_response.json()['issues']],
            [issue_id],
        )

    def test_login_rejects_an_officer_not_in_the_database(self):
        response = self.client.post(
            '/api/login/',
            {
                'identifier': 'not-in-database@example.com',
                'password': 'test-password',
            },
        )

        self.assertEqual(response.status_code, 401)

    def test_issue_captures_jira_and_all_stage_times(self):
        create_response = self.client.post(
            '/api/issues/create/',
            {
                'machine_tag': 'ADB-LPT-0901',
                'serial_number': 'SN-0901',
                'branch': 'Head Office',
                'department': 'IT Operations',
                'hardware_type': 'Laptop',
                'summary': 'Laptop will not boot',
                'jira_reference': 'ITSM-1234',
            },
        )
        self.assertEqual(create_response.status_code, 201)
        issue_id = create_response.json()['issue']['id']
        issue = MachineIssue.objects.get(issue_id=issue_id)

        self.assertEqual(issue.jira_reference, 'ITSM-1234')
        self.assertIsNotNone(issue.recorded_at)
        self.assertIsNone(issue.progress_at)
        self.assertIsNone(issue.dispatch_at)

        progress_response = self.client.post(
            f'/api/issues/{issue_id}/status/',
            {'status': 'Issue in Progress'},
        )
        self.assertEqual(progress_response.status_code, 200)
        issue.refresh_from_db()
        self.assertIsNotNone(issue.progress_at)
        self.assertEqual(issue.progressed_by_officer, self.user)

        dispatch_response = self.client.post(
            f'/api/issues/{issue_id}/status/',
            {
                'status': 'Dispatch',
                'dispatch_note': 'Replaced the motherboard',
                'waybill_number': 'WB-2026-001234',
            },
        )
        self.assertEqual(dispatch_response.status_code, 200)
        issue.refresh_from_db()

        self.assertIsNotNone(issue.dispatch_at)
        serialized = dispatch_response.json()['issue']
        self.assertEqual(serialized['jiraReference'], 'ITSM-1234')
        self.assertIsNotNone(serialized['recordedAt'])
        self.assertIsNotNone(serialized['progressAt'])
        self.assertIsNotNone(serialized['dispatchAt'])
        self.assertEqual(serialized['waybillNumber'], 'WB-2026-001234')
        self.assertEqual(serialized['progressBy'], self.user.name)
        self.assertEqual(serialized['dispatchedBy'], self.user.name)

