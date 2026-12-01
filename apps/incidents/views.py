from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from django_filters.rest_framework import DjangoFilterBackend

from .models import Incident, TimelineEvent, CustomerReport
from .serializers import (
    IncidentListSerializer, IncidentDetailSerializer,
    IncidentUpdateSerializer, TimelineEventSerializer,
    CustomerReportSerializer
)


class IncidentViewSet(viewsets.ModelViewSet):
    """
    GET    /api/v1/incidents/           — list incidents
    POST   /api/v1/incidents/           — create incident (admin/operator)
    GET    /api/v1/incidents/{id}/      — incident detail
    PATCH  /api/v1/incidents/{id}/      — update incident (stage, notes, etc.)
    GET    /api/v1/incidents/{id}/timeline/  — incident timeline
    POST   /api/v1/incidents/{id}/add-note/  — add internal note
    """
    queryset = Incident.objects.select_related('pop_node').prefetch_related('timeline').all()
    permission_classes = [IsAuthenticated]
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ['stage', 'severity', 'category', 'pop_node', 'is_grouped_master']
    search_fields = ['incident_number', 'title', 'region_name']

    def get_serializer_class(self):
        if self.action == 'list':
            return IncidentListSerializer
        if self.action in ['update', 'partial_update']:
            return IncidentUpdateSerializer
        return IncidentDetailSerializer

    def perform_create(self, serializer):
        from .models import TimelineEvent, IncidentStage
        incident = serializer.save()
        TimelineEvent.objects.create(
            incident=incident,
            stage=incident.stage,
            title='Incident créé',
            description=f'Incident {incident.incident_number} ouvert manuellement.',
            author=self.request.user.full_name if self.request.user.is_authenticated else 'Opérateur NOC'
        )

    @action(detail=True, methods=['get'])
    def timeline(self, request, pk=None):
        incident = self.get_object()
        events = incident.timeline.all()
        serializer = TimelineEventSerializer(events, many=True)
        return Response(serializer.data)

    @action(detail=True, methods=['post'], url_path='add-note')
    def add_note(self, request, pk=None):
        incident = self.get_object()
        note_text = request.data.get('note', '').strip()
        if not note_text:
            return Response({'error': 'note is required'}, status=status.HTTP_400_BAD_REQUEST)

        from django.utils import timezone
        author = request.user.full_name if request.user.is_authenticated else 'Opérateur NOC'
        timestamp = timezone.now().strftime('%H:%M:%S')
        note_entry = f"[{timestamp}] {author}: {note_text}"

        notes = list(incident.internal_notes)
        notes.append(note_entry)
        incident.internal_notes = notes
        incident.save(update_fields=['internal_notes'])

        return Response({'status': 'ok', 'notes': notes})

    @action(detail=False, methods=['post'], url_path='correlate')
    def correlate(self, request):
        """
        POST /api/v1/incidents/correlate/
        Trigger manual correlation of unlinked reports.
        """
        from .models import CustomerReport
        from .correlation import correlate_report

        unlinked = CustomerReport.objects.filter(incident__isnull=True, status='PENDING')
        count = 0
        for report in unlinked:
            correlate_report(report)
            count += 1

        return Response({'status': 'ok', 'reports_processed': count})
