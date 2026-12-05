"""
NetGuard — Monitoring Views
Serves aggregated dashboard metrics and real-time Server-Sent Events (SSE) stream.
"""
from django.views import View
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated, AllowAny
from django.http import StreamingHttpResponse
from django.db.models import Count
import json
import time

from apps.customers.models import Customer
from apps.incidents.models import Incident, IncidentStage
from apps.technicians.models import TechnicianProfile, TechnicianStatus, Assignment


class MonitoringOverviewView(APIView):
    """
    GET /api/v1/monitoring/overview/

    Aggregates active telemetry metrics for the admin NOC dashboard in real-time.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        total_subscribers = Customer.objects.count()
        status_counts = Customer.objects.values('status').annotate(count=Count('status'))

        status_dict = {
            'healthy': 0,
            'warning': 0,
            'possible_issue': 0,
            'confirmed_incident': 0
        }
        for item in status_counts:
            st = item['status']
            if st in status_dict:
                status_dict[st] = item['count']

        active_incidents = Incident.objects.exclude(
            stage__in=[IncidentStage.RESOLVED, IncidentStage.CLOSED]
        ).count()

        available_techs = TechnicianProfile.objects.filter(
            status=TechnicianStatus.AVAILABLE
        ).count()

        ongoing_interventions = Assignment.objects.filter(
            status__in=['ACCEPTED', 'EN_ROUTE', 'ON_SITE', 'IN_PROGRESS']
        ).count()

        resolved_incidents = Incident.objects.filter(
            resolved_at__isnull=False, detected_at__isnull=False
        )
        mttr_minutes = [
            (inc.resolved_at - inc.detected_at).total_seconds() / 60
            for inc in resolved_incidents
        ]
        average_mttr = round(sum(mttr_minutes) / len(mttr_minutes)) if mttr_minutes else 0
        # Snapshot availability derived from real customer telemetry statuses.
        network_sla = round(
            (status_dict['healthy'] / total_subscribers) * 100, 2
        ) if total_subscribers else 0

        # Build metrics dictionary matching NetworkMetrics type in frontend
        metrics = {
            'totalSubscribers': total_subscribers,
            'healthyCount': status_dict['healthy'],
            'warningCount': status_dict['warning'],
            'possibleCount': status_dict['possible_issue'],
            'confirmedCount': status_dict['confirmed_incident'],
            'activeIncidentsCount': active_incidents,
            'availableTechniciansCount': available_techs,
            'ongoingInterventionsCount': ongoing_interventions,
            'averageMttrMinutes': average_mttr,
            'networkSlaPercent': network_sla
        }

        return Response(metrics)


class EventStreamView(View):
    """
    GET /api/v1/monitoring/events/stream/

    Provides a Server-Sent Events (SSE) text stream for real-time dashboard updates
    without manual client refreshes.

    Uses a plain Django View (not DRF APIView): DRF content negotiation rejects
    `Accept: text/event-stream` with 406 because no renderer supports it.
    """

    def get(self, request):
        def event_generator():
            while True:
                # 1. Fetch current counts
                active_incidents = Incident.objects.exclude(
                    stage__in=[IncidentStage.RESOLVED, IncidentStage.CLOSED]
                ).count()

                healthy_count = Customer.objects.filter(status='healthy').count()
                critical_count = Customer.objects.filter(status='confirmed_incident').count()

                # Generate brief event payload
                payload = {
                    'type': 'TELEMETRY_TICK',
                    'timestamp': int(time.time()),
                    'activeIncidentsCount': active_incidents,
                    'healthyCount': healthy_count,
                    'criticalCount': critical_count,
                }

                yield f"data: {json.dumps(payload)}\n\n"
                time.sleep(10)  # tick every 10 seconds

        response = StreamingHttpResponse(event_generator(), content_type='text/event-stream')
        response['Cache-Control'] = 'no-cache'
        response['X-Accel-Buffering'] = 'no'  # disable proxy buffering
        return response
