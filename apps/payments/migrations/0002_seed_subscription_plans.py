from django.db import migrations


PLANS = [
    ('FIBER_100', 'Fibre 100 Mbps'),
    ('FIBER_500', 'Fibre 500 Mbps'),
    ('FIBER_1G', 'Fibre 1 Gbps Ultra'),
    ('ENTERPRISE', 'Entreprise Fibre Dédiée'),
]


def create_plans(apps, schema_editor):
    SubscriptionPlan = apps.get_model('payments', 'SubscriptionPlan')
    for code, name in PLANS:
        SubscriptionPlan.objects.get_or_create(
            code=code,
            defaults={
                'name': name,
                # The NOC sets the real commercial price before invoicing.
                'monthly_price_fcfa': 0,
            },
        )


def remove_plans(apps, schema_editor):
    SubscriptionPlan = apps.get_model('payments', 'SubscriptionPlan')
    SubscriptionPlan.objects.filter(code__in=[code for code, _ in PLANS]).delete()


class Migration(migrations.Migration):
    dependencies = [
        ('payments', '0001_initial'),
    ]

    operations = [
        migrations.RunPython(create_plans, remove_plans),
    ]
