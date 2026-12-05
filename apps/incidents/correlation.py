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

logger = logging.getLogger(__name__)

COLLECTIVE_THRESHOLD = settings.NETGUARD.get('COLLECTIVE_INCIDENT_THRESHOLD', 3)
CORRELATION_WINDOW_MINUTES = 30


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

    # --- Step 3: Count recent reports from nearby customers (same POP node) ---
    window_start = timezone.now() - timedelta(minutes=CORRELATION_WINDOW_MINUTES)

    if pop_node:
        recent_reports = CustomerReport.objects.filter(
            customer__pop_node=pop_node,
            reported_at__gte=window_start,
            is_online=False,
            incident__isnull=True,
        ).exclude(id=report.id)

        report_count = recent_reports.count() + 1  # +1 for the current report

        if report_count >= COLLECTIVE_THRESHOLD:
            # Escalate to collective incident
            incident = _create_collective_incident(pop_node, report, report_count)
            # Link all recent unlinked reports
            recent_reports.update(incident=incident, status='LINKED')
            report.incident = incident
            report.status = 'LINKED'
            report.save(update_fields=['incident', 'status'])
            sync_affected_customers(incident)
            logger.info(
                f"Collective incident {incident.incident_number} created "
                f"for POP {pop_node.code} with {report_count} reports."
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
