from django.core.management.base import BaseCommand
from django.utils import timezone
from datetime import timedelta

from apps.customers.models import Customer
from apps.incidents.models import TimelineEvent
from apps.incidents.push_notifications import send_admin_push


class Command(BaseCommand):
    help = 'Notify NOC admins about isolated subscribers offline for at least 24 hours.'

    def handle(self, *args, **options):
        cutoff = timezone.now() - timedelta(hours=24)
        customers = Customer.objects.filter(
            is_online=False,
            last_seen_at__lte=cutoff,
            active_incident__isnull=False,
        ).select_related('active_incident')
        customer_count = customers.count()
        sent = 0

        for customer in customers:
            incident = customer.active_incident
            if incident.followups.filter(
                ai_summary__icontains=customer.account_number,
                created_at__gte=timezone.now() - timedelta(hours=24),
            ).exists():
                continue
            sent += send_admin_push(
                'Abonné inaccessible depuis 24 heures',
                f'{customer.account_number} — {customer.full_name} n’est plus accessible depuis plus de 24 heures.',
                {
                    'incidentId': str(incident.id),
                    'incidentNumber': incident.incident_number,
                    'customerId': str(customer.id),
                },
            )
            TimelineEvent.objects.get_or_create(
                incident=incident,
                stage=incident.stage,
                title='Suivi administrateur demandé',
                description=f'Abonné {customer.account_number} inaccessible depuis plus de 24 heures.',
                author='Assistant NetGuard',
            )

        self.stdout.write(
            self.style.SUCCESS(
                f'Checked {customer_count} isolated customer(s); push sends: {sent}.'
            )
        )
