"""
Shared incident side effects.

The customer list and the map must reflect the incident lifecycle stored in
Django. A customer is only flagged when a CustomerReport explicitly links them
to the incident: we never paint every subscriber of a POP red blindly.
"""
from django.utils import timezone

from .models import IncidentStage

# Stages where the outage is real enough for a red marker.
CONFIRMED_STAGES = {
    IncidentStage.CONFIRMED,
    IncidentStage.TECH_ASSIGNED,
    IncidentStage.IN_PROGRESS,
}

# Early stages: suspected, not confirmed yet (orange marker).
SUSPECTED_STAGES = {
    IncidentStage.NO_SIGNAL,
    IncidentStage.POSSIBLE_ISSUE,
    IncidentStage.DIAGNOSTIC_RECEIVED,
}

CLOSED_STAGES = {
    IncidentStage.RESOLVED,
    IncidentStage.CLOSED,
}


def sync_affected_customers(incident):
    """
    Align every customer linked to the incident (through CustomerReport) with
    the current incident stage. Returns the number of customers touched.

    - confirmed / technician assigned / intervention -> confirmed_incident (red)
    - early stages                                    -> possible_issue (orange)
    - resolved / closed                               -> healthy, active_incident cleared
    """
    from apps.customers.models import Customer
    from apps.incidents.models import CustomerReport

    customer_ids = list(
        CustomerReport.objects.filter(incident=incident, customer__isnull=False)
        .values_list('customer_id', flat=True)
        .distinct()
    )
    if not customer_ids:
        return 0

    queryset = Customer.objects.filter(id__in=customer_ids)
    now = timezone.now()

    if incident.stage in CLOSED_STAGES:
        # Only clear customers still attached to this incident. A subscriber
        # linked to another open incident must stay red.
        return (
            queryset.filter(active_incident=incident).update(
                status=Customer.VisualStatus.HEALTHY,
                active_incident=None,
                updated_at=now,
            )
        )

    if incident.stage in CONFIRMED_STAGES:
        status = Customer.VisualStatus.CONFIRMED_INCIDENT
    elif incident.stage in SUSPECTED_STAGES:
        status = Customer.VisualStatus.POSSIBLE_ISSUE
    else:
        return 0

    return queryset.update(
        status=status,
        active_incident=incident,
        updated_at=now,
    )
