from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('communications', '0004_gatewaysentsmslog'),
    ]

    operations = [
        migrations.AddField(
            model_name='gatewaydevice',
            name='registration_id',
            field=models.UUIDField(blank=True, null=True, unique=True),
        ),
    ]
