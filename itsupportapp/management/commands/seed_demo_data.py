"""Seed repeatable demonstration officers and sample machine issues."""

from django.core.management.base import BaseCommand
from django.utils.crypto import get_random_string

from itsupportapp.models import (
    Branch,
    HardwareType,
    ITSupportOfficer,
    IssueOfficerActivity,
    Machine,
    MachineIssue,
    Region,
)
from itsupportapp.management.commands.seed_branch_network import ADB_BRANCH_NETWORK


HARDWARE_TYPES = (
    'Printer',
    'System Unit',
    'Scanner',
    'Desktop',
    'Laptop',
    'Monitor',
    'Others',
)

OFFICERS = (
    {
        'name': 'Kwame Boateng',
        'email': 'k.boateng@adb.com.gh',
        'role': 'Head Office & Branches',
    },
    {
        'name': 'Abena Mensah',
        'email': 'a.mensah@adb.com.gh',
        'role': 'Regional Support',
    },
)

ISSUES = (
    {
        'issue_id': 'ISS-9008',
        'branch': 'Accra New Town',
        'officer': 'k.boateng@adb.com.gh',
        'machine_tag': 'ADB-MON-0162',
        'serial_number': 'CN0K421M88',
        'hardware_type': 'Monitor',
        'status': MachineIssue.Status.RECORDED,
        'summary': 'Monitor flickers intermittently and loses display signal.',
    },
    {
        'issue_id': 'ISS-9007',
        'branch': 'Takoradi Harbour',
        'officer': 'a.mensah@adb.com.gh',
        'machine_tag': 'ADB-DSK-0248',
        'serial_number': 'DL7010TK88V',
        'hardware_type': 'System Unit',
        'status': MachineIssue.Status.RECORDED,
        'summary': 'System unit does not boot past BIOS.',
    },
    {
        'issue_id': 'ISS-9006',
        'branch': 'ADB House Branch',
        'department': 'Credit & Risk',
        'officer': 'k.boateng@adb.com.gh',
        'machine_tag': 'ADB-SCN-0104',
        'serial_number': 'CN8820SCN4',
        'hardware_type': 'Scanner',
        'status': MachineIssue.Status.IN_PROGRESS,
        'summary': 'Scanner document feeder pulls multiple sheets.',
    },
    {
        'issue_id': 'ISS-9005',
        'branch': 'Kumasi Adum',
        'officer': 'a.mensah@adb.com.gh',
        'machine_tag': 'ADB-LPT-0412',
        'serial_number': '5CD3248K9M',
        'hardware_type': 'Laptop',
        'status': MachineIssue.Status.DISPATCH,
        'summary': 'Laptop battery drains quickly and cooling fan is noisy.',
        'dispatch_note': 'Replaced the battery and cleaned the cooling fan.',
    },
)


class Command(BaseCommand):
    help = 'Create repeatable sample branches, hardware, officers, and issues.'

    def handle(self, *args, **options):
        created_credentials = []

        for region_name, locations in ADB_BRANCH_NETWORK.items():
            region, _ = Region.objects.get_or_create(region_name=region_name)
            for branch_name, location_type in locations:
                Branch.objects.get_or_create(
                    branch_name=branch_name,
                    defaults={
                        'region': region,
                        'location_type': location_type,
                        'is_head_office': (
                            branch_name == 'Head Office'
                        ),
                    },
                )

        for type_name in HARDWARE_TYPES:
            HardwareType.objects.get_or_create(type_name=type_name)

        for officer_data in OFFICERS:
            officer, created = ITSupportOfficer.objects.get_or_create(
                email=officer_data['email'],
                defaults={
                    'name': officer_data['name'],
                    'role': officer_data['role'],
                },
            )
            if created:
                password = get_random_string(20)
                officer.set_password(password)
                officer.save(update_fields=['password'])
                created_credentials.append((officer.email, password))

        for issue_data in ISSUES:
            branch = Branch.objects.get(branch_name=issue_data['branch'])
            hardware_type = HardwareType.objects.get(
                type_name=issue_data['hardware_type']
            )
            officer = ITSupportOfficer.objects.get(
                email=issue_data['officer']
            )
            machine, _ = Machine.objects.get_or_create(
                machine_tag=issue_data['machine_tag'],
                defaults={
                    'serial_number': issue_data['serial_number'],
                    'hardware_type': hardware_type,
                    'branch': branch,
                    'department': issue_data.get('department', ''),
                },
            )
            issue, created = MachineIssue.objects.get_or_create(
                issue_id=issue_data['issue_id'],
                defaults={
                    'machine': machine,
                    'branch': branch,
                    'department': issue_data.get('department', ''),
                    'recorded_by_officer': officer,
                    'progressed_by_officer': (
                        officer
                        if issue_data['status'] != MachineIssue.Status.RECORDED
                        else None
                    ),
                    'dispatched_by_officer': (
                        officer
                        if issue_data['status'] == MachineIssue.Status.DISPATCH
                        else None
                    ),
                    'issue_status': issue_data['status'],
                    'summary': issue_data['summary'],
                    'dispatch_note': issue_data.get('dispatch_note', ''),
                },
            )
            if not created:
                issue.recorded_by_officer = officer
                issue.issue_status = issue_data['status']
                issue.progressed_by_officer = (
                    officer
                    if issue_data['status'] != MachineIssue.Status.RECORDED
                    else None
                )
                issue.dispatched_by_officer = (
                    officer
                    if issue_data['status'] == MachineIssue.Status.DISPATCH
                    else None
                )
                issue.save(
                    update_fields=[
                        'recorded_by_officer',
                        'issue_status',
                        'progressed_by_officer',
                        'dispatched_by_officer',
                    ]
                )
            IssueOfficerActivity.objects.get_or_create(
                issue=issue,
                officer=officer,
                defaults={'stage_touched': issue.issue_status},
            )

        if created_credentials:
            self.stdout.write(self.style.WARNING('New demo login credentials:'))
            for email, password in created_credentials:
                self.stdout.write(f'{email}: {password}')
        else:
            self.stdout.write('Demo officer accounts already exist; passwords unchanged.')

        self.stdout.write(self.style.SUCCESS('Demo data is ready.'))
