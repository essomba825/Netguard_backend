from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from django_filters.rest_framework import DjangoFilterBackend
from django.db import transaction
from django.utils import timezone

from .models import Incident, IncidentStage, TimelineEvent, CustomerReport
from .services import sync_affected_customers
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
        # The NOC list is also its incident workbench: it needs notes, timeline
        # and diagnostic fields without issuing one detail request per incident.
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

        # Synchroniser la note vers l'affectation technicien active
        from apps.technicians.models import Assignment
        active_assignment = Assignment.objects.filter(incident=incident).exclude(status='CANCELLED').order_by('-created_at').first()
        if active_assignment:
            diag = dict(active_assignment.field_diagnostic_data or {})
            noc_msgs = list(diag.get('nocMessages') or [])
            noc_msgs.append({
                'id': f"noc-{int(timezone.now().timestamp() * 1000)}",
                'sender': 'NOC_DISPATCHER',
                'senderName': author,
                'text': note_text,
                'timestamp': timezone.now().isoformat(),
            })
            diag['nocMessages'] = noc_msgs
            active_assignment.field_diagnostic_data = diag
            active_assignment.save(update_fields=['field_diagnostic_data', 'updated_at'])

        return Response({'status': 'ok', 'notes': notes})

    # Single source of truth for a field/NOC status change. Both apps call this
    # endpoint so the incident, the assignment, the technician and the chat can
    # never drift apart.
    STATUS_TRANSITIONS = {
        'CONFIRMED': {
            'stage': IncidentStage.CONFIRMED,
            'assignment': None,
            'technician': None,
            'label': 'Incident confirmé',
        },
        'EN_ROUTE': {
            'stage': IncidentStage.TECH_ASSIGNED,
            'assignment': 'EN_ROUTE',
            'technician': 'traveling',
            'label': 'Technicien en route',
        },
        'ON_SITE': {
            'stage': IncidentStage.TECH_ASSIGNED,
            'assignment': 'ON_SITE',
            'technician': 'on_site',
            'label': 'Technicien sur site',
        },
        'IN_PROGRESS': {
            'stage': IncidentStage.IN_PROGRESS,
            'assignment': 'IN_PROGRESS',
            'technician': 'on_site',
            'label': 'Intervention en cours',
        },
        'RESOLVED': {
            'stage': IncidentStage.RESOLVED,
            'assignment': 'COMPLETED',
            'technician': 'available',
            'label': 'Panne résolue',
        },
    }

    @action(detail=True, methods=['post'], url_path='status')
    @transaction.atomic
    def update_status(self, request, pk=None):
        """
        POST /api/v1/incidents/{id}/status/
        Body: { "status": "EN_ROUTE" | "ON_SITE" | "IN_PROGRESS" | "RESOLVED" | "CONFIRMED",
                "note": "optionnel" }

        Updates the incident stage, the active assignment, the technician status
        and appends a chat message so the NOC and the field stay in sync.
        """
        from apps.technicians.models import Assignment, TechnicianStatus

        incident = self.get_object()
        new_status = str(request.data.get('status', '')).strip().upper()
        transition = self.STATUS_TRANSITIONS.get(new_status)
        if not transition:
            return Response(
                {'error': f'Invalid status. Allowed: {", ".join(self.STATUS_TRANSITIONS)}'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        active_assignment = (
            Assignment.objects.filter(incident=incident)
            .exclude(status__in=['CANCELLED', 'COMPLETED'])
            .order_by('-created_at')
            .first()
        )

        # A technician may only move their own assignment forward.
        if not request.user.is_staff:
            from apps.technicians.models import TechnicianProfile
            try:
                profile = TechnicianProfile.objects.get(user=request.user)
            except TechnicianProfile.DoesNotExist:
                return Response({'error': 'No technician profile found.'}, status=status.HTTP_403_FORBIDDEN)
            if not active_assignment or active_assignment.technician_id != profile.id:
                return Response({'error': 'Not your assignment.'}, status=status.HTTP_403_FORBIDDEN)
            if new_status == 'CONFIRMED':
                return Response({'error': 'Only the NOC can confirm an incident.'}, status=status.HTTP_403_FORBIDDEN)

        if incident.stage in [IncidentStage.CLOSED] and new_status != 'RESOLVED':
            return Response({'error': 'Incident is closed.'}, status=status.HTTP_409_CONFLICT)

        author = request.user.full_name if request.user.is_authenticated else 'NOC'
        note = str(request.data.get('note', '')).strip()
        old_stage = incident.stage
        old_assignment_status = active_assignment.status if active_assignment else None
        now = timezone.now()

        incident.stage = transition['stage']
        if new_status == 'CONFIRMED' and not incident.confirmed_at:
            incident.confirmed_at = now
        if new_status == 'RESOLVED':
            incident.resolved_at = now
            if active_assignment and active_assignment.technician:
                incident.assigned_technician_name = active_assignment.technician.user.full_name
        incident.save(update_fields=['stage', 'confirmed_at', 'resolved_at', 'assigned_technician_name', 'updated_at'])

        # Red on the map/list while open, green again after resolution.
        sync_affected_customers(incident)

        if active_assignment:
            if transition['assignment']:
                active_assignment.status = transition['assignment']
            if new_status == 'EN_ROUTE' and not active_assignment.started_at:
                active_assignment.started_at = now
            if new_status == 'RESOLVED' and not active_assignment.completed_at:
                active_assignment.completed_at = now
            if note:
                active_assignment.technician_notes = note
            active_assignment.save()

            technician = active_assignment.technician
            if transition['technician']:
                technician.status = transition['technician']
            if new_status == 'RESOLVED':
                technician.active_incident = None
                technician.active_incident_number = ''
                if old_assignment_status != 'COMPLETED':
                    technician.completed_interventions_count += 1
            else:
                technician.active_incident = incident
                technician.active_incident_number = incident.incident_number
            technician.save()

        changed = new_status != old_stage or (
            active_assignment and transition['assignment'] and transition['assignment'] != old_assignment_status
        )
        if changed:
            TimelineEvent.objects.create(
                incident=incident,
                stage=incident.stage,
                title=transition['label'],
                description=note or f'Statut mis à jour depuis {author}.',
                author=author,
            )

            # Mirror the change into the shared NOC <-> field conversation.
            if active_assignment:
                diag = dict(active_assignment.field_diagnostic_data or {})
                messages = list(diag.get('nocMessages') or [])
                messages.append({
                    'id': f"status-{int(now.timestamp() * 1000)}",
                    'sender': 'SYSTEM',
                    'senderName': 'NetGuard',
                    'text': f"{transition['label']}{f' — {note}' if note else ''}",
                    'timestamp': now.isoformat(),
                })
                diag['nocMessages'] = messages
                active_assignment.field_diagnostic_data = diag
                active_assignment.save(update_fields=['field_diagnostic_data', 'updated_at'])

            notes = list(incident.internal_notes or [])
            notes.append(f"[{now.strftime('%H:%M:%S')}] {author}: {transition['label']}")
            incident.internal_notes = notes
            incident.save(update_fields=['internal_notes'])

        return Response({
            'status': 'ok',
            'incident_stage': incident.stage,
            'assignment_status': active_assignment.status if active_assignment else None,
        })

    @action(detail=False, methods=['get'], url_path='push-public-key')
    def push_public_key(self, request):
        from django.conf import settings
        return Response({
            'publicKey': getattr(settings, 'WEB_PUSH_VAPID_PUBLIC_KEY', ''),
        })

    @action(detail=False, methods=['post'], url_path='push-subscribe')
    def push_subscribe(self, request):
        from .models import PushSubscription

        subscription = request.data.get('subscription') or {}
        keys = subscription.get('keys') or {}
        endpoint = str(subscription.get('endpoint') or '').strip()
        p256dh = str(keys.get('p256dh') or '').strip()
        auth = str(keys.get('auth') or '').strip()
        if not endpoint or not p256dh or not auth:
            return Response({'error': 'subscription endpoint and keys are required'}, status=status.HTTP_400_BAD_REQUEST)

        obj, created = PushSubscription.objects.update_or_create(
            endpoint=endpoint,
            defaults={
                'user': request.user,
                'p256dh': p256dh,
                'auth': auth,
            },
        )
        return Response({'status': 'subscribed', 'created': created, 'id': str(obj.id)})

    @action(detail=False, methods=['post'], url_path='push-unsubscribe')
    def push_unsubscribe(self, request):
        from .models import PushSubscription

        endpoint = str(request.data.get('endpoint') or '').strip()
        deleted, _ = PushSubscription.objects.filter(user=request.user, endpoint=endpoint).delete()
        return Response({'status': 'unsubscribed', 'deleted': bool(deleted)})

    @action(detail=True, methods=['get', 'post'], url_path='followups')
    def followups(self, request, pk=None):
        from .models import IncidentFollowUp

        incident = self.get_object()
        if request.method == 'GET':
            rows = incident.followups.select_related('created_by').order_by('-created_at')
            return Response([
                {
                    'id': str(row.id),
                    'channel': row.channel,
                    'rawUpdate': row.raw_update,
                    'question': row.question,
                    'answer': row.answer,
                    'aiSummary': row.ai_summary,
                    'aiConfidenceScore': row.ai_confidence_score,
                    'createdAt': row.created_at.isoformat(),
                }
                for row in rows
            ])

        row = IncidentFollowUp.objects.create(
            incident=incident,
            channel=str(request.data.get('channel') or 'OTHER').upper(),
            raw_update=str(request.data.get('rawUpdate') or '').strip(),
            question=str(request.data.get('question') or '').strip(),
            answer=str(request.data.get('answer') or '').strip(),
            ai_summary=str(request.data.get('aiSummary') or '').strip(),
            ai_confidence_score=float(request.data.get('aiConfidenceScore') or 0),
            created_by=request.user,
        )
        return Response({'status': 'ok', 'id': str(row.id)}, status=status.HTTP_201_CREATED)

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
