"""
Incident Correlation Service

Determines if incoming customer reports should be grouped into
a collective incident or treated as individual/isolated issues.

Logic:
- If N customers sharing the same POPNode all report issues within
  a time window → escalate to a collective incident on that POPNode.
- If only 1 customer is affected → treat as possible individual issue.
- Correlation runs automatically when a new CustomerReport arrives.
"""
from django.conf import settings
from django.utils import timezone
from datetime import timedelta
import logging
import math

logger = logging.getLogger(__name__)

COLLECTIVE_THRESHOLD = settings.NETGUARD.get('COLLECTIVE_INCIDENT_THRESHOLD', 2)
COLLECTIVE_RADIUS_METERS = settings.NETGUARD.get('COLLECTIVE_INCIDENT_RADIUS_METERS', 2000)
CORRELATION_WINDOW_MINUTES = settings.NETGUARD.get('COLLECTIVE_CORRELATION_WINDOW_MINUTES', 15)


def _distance_meters(lat1, lon1, lat2, lon2):
    """Great-circle distance between two coordinates."""
    radius_m = 6371000.0
    phi1 = math.radians(float(lat1 or 0))
    phi2 = math.radians(float(lat2 or 0))
    delta_phi = math.radians(float(lat2 or 0) - float(lat1 or 0))
    delta_lambda = math.radians(float(lon2 or 0) - float(lon1 or 0))
    a = (
        math.sin(delta_phi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(delta_lambda / 2) ** 2
    )
    return radius_m * 2 * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1 - a)))


def correlate_report(report):
    """
    Process a newly created CustomerReport.
    Attempts to link it to an existing incident or create a new one.

    Returns the Incident that was created or updated.
    """
    from apps.incidents.models import Incident, TimelineEvent, IncidentStage, CustomerReport
    from apps.customers.models import Customer
    from apps.incidents.services import sync_affected_customers

    # --- Step 1: Check if the report is already linked to an incident ---
    if report.incident:
        return report.incident

    # --- Step 2: Look for an open incident affecting the same POP node ---
    customer = report.customer
    pop_node = customer.pop_node if customer else None

    if pop_node:
        open_incident = Incident.objects.filter(
            pop_node=pop_node,
            is_grouped_master=True,
            stage__in=[
                IncidentStage.NO_SIGNAL,
                IncidentStage.POSSIBLE_ISSUE,
                IncidentStage.DIAGNOSTIC_RECEIVED,
                IncidentStage.CONFIRMED,
                IncidentStage.TECH_ASSIGNED,
                IncidentStage.IN_PROGRESS,
            ]
        ).order_by('-detected_at').first()

        if open_incident:
            # Link this report to the existing incident
            report.incident = open_incident
            report.status = 'LINKED'
            report.save(update_fields=['incident', 'status'])

            # Update affected count
            linked_count = CustomerReport.objects.filter(incident=open_incident).count()
            open_incident.affected_customers_count = linked_count
            open_incident.save(update_fields=['affected_customers_count', 'updated_at'])

            _add_timeline_event(
                open_incident,
                stage=open_incident.stage,
                title=f'Rapport client supplémentaire reçu',
                description=(
                    f"Rapport de {report.client_code} associé à cet incident. "
                    f"Total: {linked_count} client(s) affecté(s)."
                ),
                author='Moteur de Corrélation'
            )
            sync_affected_customers(open_incident)
            return open_incident

    # --- Step 3: Count recent reports from nearby geolocated customers ---
    window_start = timezone.now() - timedelta(minutes=CORRELATION_WINDOW_MINUTES)

    recent_reports = list(
        CustomerReport.objects.filter(
            reported_at__gte=window_start,
            is_online=False,
            latitude__isnull=False,
            longitude__isnull=False,
        ).exclude(id=report.id).exclude(incident__is_grouped_master=True).select_related('customer', 'customer__pop_node')
    )
    nearby_reports = [report]
    if report.latitude or report.longitude:
        nearby_reports.extend(
            candidate for candidate in recent_reports
            if (candidate.latitude or candidate.longitude)
            and _distance_meters(
                report.latitude,
                report.longitude,
                candidate.latitude,
                candidate.longitude,
            ) <= COLLECTIVE_RADIUS_METERS
        )

    report_count = len({item.id for item in nearby_reports})
    if report_count >= COLLECTIVE_THRESHOLD:
        linked_pop = pop_node or (nearby_reports[0].customer.pop_node if nearby_reports[0].customer else None)
        incident = _create_collective_incident(linked_pop, report, report_count)
        nearby_ids = [item.id for item in nearby_reports if item.id != report.id]
        if nearby_ids:
            CustomerReport.objects.filter(id__in=nearby_ids).update(
                incident=incident,
                status='LINKED',
            )
        report.incident = incident
        report.status = 'LINKED'
        report.save(update_fields=['incident', 'status'])
        sync_affected_customers(incident)
        logger.info(
            "Collective incident %s created with %s reports.",
            incident.incident_number,
            report_count,
        )
        return incident

    # --- Step 4: Create an individual possible-issue incident ---
    incident = _create_individual_incident(report)
    report.incident = incident
    report.status = 'LINKED'
    report.save(update_fields=['incident', 'status'])
    sync_affected_customers(incident)
    return incident


def _create_collective_incident(pop_node, triggering_report, report_count):
    from apps.incidents.models import Incident, TimelineEvent, IncidentStage
    from apps.incidents.push_notifications import send_admin_push

    incident = Incident.objects.create(
        title=f'Panne Collective — {pop_node.name}',
        description=(
            f'{report_count} clients connectés au nœud {pop_node.code} '
            f'signalent une perte de connectivité.'
        ),
        severity='high',
        category='UNKNOWN',
        stage=IncidentStage.INCIDENT_CONFIRMED if report_count >= 5 else IncidentStage.POSSIBLE_ISSUE,
        pop_node=pop_node,
        region_name=pop_node.address or pop_node.name,
        affected_customers_count=report_count,
        is_grouped_master=True,
        grouped_reports_count=report_count,
        confirmed_at=timezone.now() if report_count >= 5 else None,
    )

    _add_timeline_event(
        incident,
        stage=incident.stage,
        title='Incident collectif détecté par corrélation automatique',
        description=(
            f'{report_count} signalements reçus de clients du nœud {pop_node.code} '
            f'dans les {CORRELATION_WINDOW_MINUTES} dernières minutes. '
            f'Corrélation automatique déclenchée.'
        ),
        author='Moteur de Corrélation NetGuard'
    )
    send_admin_push(
        'Panne collective détectée',
        f'{report_count} signalements dans un rayon de 2 km. {incident.incident_number} nécessite confirmation.',
        {'incidentId': str(incident.id), 'incidentNumber': incident.incident_number},
    )
    return incident


def _create_individual_incident(report):
    from apps.incidents.models import Incident, IncidentStage

    customer = report.customer
    name = customer.full_name if customer else report.client_code
    pop = customer.pop_node if customer else None

    incident = Incident.objects.create(
        title=f'Signalement Client — {name}',
        description=f'Perte de connectivité signalée par {name}. Type de panne: {report.fault_type}.',
        severity='low',
        category='UNKNOWN',
        stage=IncidentStage.NO_SIGNAL if not report.is_online else IncidentStage.POSSIBLE_ISSUE,
        pop_node=pop,
        region_name=(pop.address if pop else ''),
        affected_customers_count=1,
        is_grouped_master=False,
    )

    _add_timeline_event(
        incident,
        stage=incident.stage,
        title='Signalement client reçu',
        description=(
            f'Type de panne détecté: {report.fault_type}. '
            f'Latence: {report.latency_ms}ms. '
            f'Signal: {report.signal_strength_pct}%.'
        ),
        author='Application Client NetGuard'
    )
    return incident


def _add_timeline_event(incident, stage, title, description, author='System'):
    from apps.incidents.models import TimelineEvent
    TimelineEvent.objects.create(
        incident=incident,
        stage=stage,
        title=title,
        description=description,
        author=author
    )
