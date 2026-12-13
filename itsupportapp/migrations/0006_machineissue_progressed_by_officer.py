import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('itsupportapp', '0005_machineissue_dispatched_by_officer_and_more'),
    ]

    operations = [
        migrations.AddField(
            model_name='machineissue',
            name='progressed_by_officer',
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name='progressed_machine_issues',
                to=settings.AUTH_USER_MODEL,
            ),
        ),
    ]
