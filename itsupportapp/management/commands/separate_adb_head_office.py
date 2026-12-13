"""One-time migration command that separates ADB House and Head Office records."""

from django.core.management.base import BaseCommand
from django.db import transaction

from itsupportapp.models import Branch


class Command(BaseCommand):
    help = 'Separate ADB House Branch from Head Office in the branch table.'

    @transaction.atomic
    def handle(self, *args, **options):
        combined = Branch.objects.filter(
            branch_name='ADB House Branch (Head Office)'
        ).first()
        adb_house, adb_house_created = Branch.objects.get_or_create(
            branch_name='ADB House Branch',
            defaults={
                'location_type': 'Branch',
                'is_head_office': False,
                'region': (
                    combined.region
                    if combined and combined.region_id
                    else None
                ),
            },
        )

        if combined:
            adb_house.region = combined.region
            adb_house.location_type = 'Branch'
            adb_house.is_head_office = False
            adb_house.save(update_fields=[
                'region',
                'location_type',
                'is_head_office',
            ])

            from itsupportapp.models import MachineIssue
            from itsupportapp.models import Machine

            Machine.objects.filter(branch=combined).update(branch=adb_house)
            MachineIssue.objects.filter(branch=combined).update(branch=adb_house)
            combined.delete()

        head_office, head_office_created = Branch.objects.get_or_create(
            branch_name='Head Office',
            defaults={
                'location_type': 'Branch',
                'is_head_office': True,
                'region': adb_house.region,
            },
        )
        if not head_office_created:
            head_office.location_type = 'Branch'
            head_office.is_head_office = True
            head_office.region = adb_house.region
            head_office.save(update_fields=[
                'location_type',
                'is_head_office',
                'region',
            ])

        Branch.objects.filter(branch_name='Accra Main Branch').delete()

        self.stdout.write(
            self.style.SUCCESS(
                'Separated ADB House Branch and Head Office and removed Accra Main Branch.'
            )
        )
