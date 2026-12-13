"""Seed the canonical ADB Ghana branch and agency network."""

from django.core.management.base import BaseCommand

from itsupportapp.models import Branch, Region


ADB_BRANCH_NETWORK = {
    'Greater Accra Region': (
        ('Abeka La-Paz', 'Branch'),
        ('Accra New Town', 'Branch'),
        ('Achimota', 'Branch'),
        ('Adabraka', 'Branch'),
        ('ADB House Branch', 'Branch'),
        ('Head Office', 'Branch'),
        ('Ashaiman', 'Branch'),
        ('Cedi House', 'Branch'),
        ('Danquah Circle', 'Branch'),
        ('Dansoman', 'Branch'),
        ('Gulf House', 'Branch'),
        ('International Banking', 'Branch'),
        ('Kaneshie', 'Branch'),
        ('Korkordzor', 'Branch'),
        ('Madina', 'Branch'),
        ('Makola', 'Branch'),
        ('Nima', 'Branch'),
        ('Nungua', 'Branch'),
        ('Osu', 'Branch'),
        ('Ridge', 'Branch'),
        ('Ring Road Central (RRC)', 'Branch'),
        ('Spintex Road', 'Branch'),
        ('Tema Main', 'Branch'),
        ('Tema Meridian', 'Branch'),
        ('Teshie', 'Branch'),
        ('Tema-Mankoadze Agency', 'Agency'),
    ),
    'Ashanti Region': (
        ('BKWA', 'Branch'),
        ('Ejisu', 'Branch'),
        ('Kumasi Adum', 'Branch'),
        ('Kumasi Amakom', 'Branch'),
        ('Kumasi Asokwa', 'Branch'),
        ('Kumasi Central Market', 'Branch'),
        ('Kumasi New Edubiase', 'Branch'),
        ('Kumasi Nhyiaeso', 'Branch'),
        ('Kumasi Prempeh II Street', 'Branch'),
        ('Obuasi', 'Branch'),
        ('Ejisu Market Agency', 'Agency'),
    ),
    'Brong-Ahafo Region': (
        ('Atebubu', 'Branch'),
        ('Berekum', 'Branch'),
        ('Dormaa Ahenkro', 'Branch'),
        ('Goaso', 'Branch'),
        ('Kenyasi', 'Branch'),
        ('Kwapong', 'Branch'),
        ('Nkoranza', 'Branch'),
        ('Sunyani', 'Branch'),
        ('Techiman', 'Branch'),
    ),
    'Central Region': (
        ('Agona Swedru', 'Branch'),
        ('Assin Fosu', 'Branch'),
        ('Cape Coast Main', 'Branch'),
        ('Kasoa', 'Branch'),
        ('Mankessim', 'Branch'),
        ('UCC (University of Cape Coast)', 'Branch'),
        ('Winneba', 'Branch'),
    ),
    'Eastern Region': (
        ('Abuakwa South', 'Branch'),
        ('Asiakwa', 'Branch'),
        ('Kade', 'Branch'),
        ('Koforidua', 'Branch'),
        ('Nkawkaw', 'Branch'),
        ('Suhum', 'Branch'),
    ),
    'Northern Region': (
        ('Bole', 'Branch'),
        ('Buipe', 'Branch'),
        ('Savelugu', 'Branch'),
        ('Tamale Aboabo', 'Branch'),
        ('Tamale Kaladan', 'Branch'),
        ('Tamale Kaladan Executive Banking', 'Branch'),
        ('Tamale Main', 'Branch'),
        ('Walewale', 'Branch'),
        ('Yendi', 'Branch'),
    ),
    'Upper East Region': (
        ('Bawku', 'Branch'),
        ('Bolgatanga', 'Branch'),
        ('Navrongo', 'Branch'),
    ),
    'Upper West Region': (
        ('Tumu', 'Branch'),
        ('Wa', 'Branch'),
    ),
    'Volta Region': (
        ('Denu', 'Branch'),
        ('Ho', 'Branch'),
        ('Hohoe', 'Branch'),
        ('Juapong', 'Branch'),
        ('Kpando', 'Branch'),
        ('Kpeve', 'Branch'),
        ('Nkwanta', 'Branch'),
        ('Sogakope', 'Branch'),
        ('Vakpo Agency', 'Agency'),
    ),
    'Western Region': (
        ('Agona Nkwanta', 'Branch'),
        ('Bonsu Nkwanta', 'Branch'),
        ('Enchi', 'Branch'),
        ('Grel-Apemanim (GREL)', 'Branch'),
        ('Sefwi Essam', 'Branch'),
        ('Sefwi Wiawso', 'Branch'),
        ('Takoradi', 'Branch'),
        ('Takoradi Harbour', 'Branch'),
    ),
}


class Command(BaseCommand):
    help = 'Seed all ADB Ghana branches and agencies with their regions.'

    def handle(self, *args, **options):
        created_regions = 0
        created_locations = 0
        updated_locations = 0

        for region_name, locations in ADB_BRANCH_NETWORK.items():
            region, region_created = Region.objects.get_or_create(
                region_name=region_name
            )
            if region_created:
                created_regions += 1

            for location_name, location_type in locations:
                location, location_created = Branch.objects.get_or_create(
                    branch_name=location_name,
                    defaults={
                        'region': region,
                        'location_type': location_type,
                        'is_head_office': location_name == 'Head Office',
                    },
                )
                if location_created:
                    created_locations += 1
                else:
                    changes = {}
                    if location.region_id != region.region_id:
                        changes['region'] = region
                    if location.location_type != location_type:
                        changes['location_type'] = location_type
                    is_head_office = location_name == 'Head Office'
                    if location.is_head_office != is_head_office:
                        changes['is_head_office'] = is_head_office
                    if changes:
                        for field, value in changes.items():
                            setattr(location, field, value)
                        location.save(update_fields=list(changes))
                        updated_locations += 1

        total_locations = sum(
            len(locations) for locations in ADB_BRANCH_NETWORK.values()
        )
        self.stdout.write(
            self.style.SUCCESS(
                f'Seeded {total_locations} locations: '
                f'{created_locations} created, '
                f'{updated_locations} updated, '
                f'{created_regions} regions created.'
            )
        )
