from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('itsupportapp', '0001_initial'),
    ]

    operations = [
        migrations.AlterField(
            model_name='machine',
            name='machine_tag',
            field=models.CharField(max_length=64),
        ),
        migrations.AlterField(
            model_name='machine',
            name='serial_number',
            field=models.CharField(max_length=64),
        ),
    ]
