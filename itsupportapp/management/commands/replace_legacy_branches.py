"""One-time migration command that remaps obsolete branch names."""

from django.core.management.base import BaseCommand
from django.db import transaction

from itsupportapp.models import Branch, Machine, MachineIssue


LEGACY_BRANCH_MAPPINGS = {
    'Accra Main Branch': 'Accra New Town',
    'Kumasi Adum Branch': 'Kumasi Adum',
    'Tema Harbour Branch': 'Tema Main',
    'Takoradi Market Circle Branch': 'Takoradi',
}


class Command(BaseCommand):
    help = 'Remap legacy branches to the ADB branch network and remove old branches.'

    @transaction.atomic
    def handle(self, *args, **options):
        remapped_machines = 0
        remapped_issues = 0
        deleted_branches = 0

        for old_name, new_name in LEGACY_BRANCH_MAPPINGS.items():
            old_branch = Branch.objects.filter(branch_name=old_name).first()
            if not old_branch:
                continue

            new_branch = Branch.objects.filter(branch_name=new_name).first()
            if not new_branch:
                self.stderr.write(
                    f'Skipping {old_name}: target branch {new_name} does not exist.'
                )
                continue

            machine_count = Machine.objects.filter(branch=old_branch).update(
                branch=new_branch
            )
            issue_count = MachineIssue.objects.filter(branch=old_branch).update(
                branch=new_branch
            )
            remapped_machines += machine_count
            remapped_issues += issue_count

            if not Machine.objects.filter(branch=old_branch).exists() and not (
                MachineIssue.objects.filter(branch=old_branch).exists()
            ):
                old_branch.delete()
                deleted_branches += 1

        legacy_remaining = list(
            Branch.objects.filter(
                branch_name__in=LEGACY_BRANCH_MAPPINGS
            ).values_list('branch_name', flat=True)
        )
        if legacy_remaining:
            raise RuntimeError(
                'Legacy branches remain referenced: '
                + ', '.join(sorted(legacy_remaining))
            )

        self.stdout.write(
            self.style.SUCCESS(
                f'Remapped {remapped_machines} machines and '
                f'{remapped_issues} issues; deleted {deleted_branches} old branches.'
            )
        )
