import django.db.models.deletion
import django.utils.timezone
import uuid
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('communications', '0003_gatewaydevice_notificationlog_attempts_count_and_more'),
    ]

    operations = [
        migrations.CreateModel(
            name='GatewaySentSMSLog',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('source_message_id', models.CharField(max_length=100)),
                ('recipient_phone', models.CharField(max_length=30)),
                ('message_body', models.TextField()),
                ('sent_at', models.DateTimeField(default=django.utils.timezone.now)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('gateway_device', models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name='sent_messages',
                    to='communications.gatewaydevice',
                )),
            ],
            options={
                'ordering': ['-sent_at'],
            },
        ),
        migrations.AddConstraint(
            model_name='gatewaysentsmslog',
            constraint=models.UniqueConstraint(
                fields=('gateway_device', 'source_message_id'),
                name='unique_gateway_sent_sms_source',
            ),
        ),
    ]
