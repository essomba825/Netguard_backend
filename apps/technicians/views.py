from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView
from django.core.exceptions import ValidationError
from django.utils import timezone

from apps.incidents.models import Incident, TimelineEvent, IncidentStage
from .models import TechnicianProfile, Assignment, TechnicianStatus
from .serializers import (
    TechnicianSerializer, TechnicianStatusUpdateSerializer,
    TechnicianLocationUpdateSerializer,
    AssignmentSerializer, CreateAssignmentSerializer
)


class TechnicianViewSet(viewsets.ModelViewSet):
    """
    GET    /api/v1/technicians/              — list all technicians (admin)
    GET    /api/v1/technicians/{id}/         — technician detail
    PATCH  /api/v1/technicians/{id}/status/  — update technician status
    GET    /api/v1/technicians/me/           — current technician's own profile
    GET    /api/v1/technicians/me/assignments/ — current technician's assignments
    """
    queryset = TechnicianProfile.objects.select_related('user', 'active_incident').all()
    serializer_class = TechnicianSerializer
    permission_classes = [IsAuthenticated]

    @action(detail=False, methods=['get'], url_path='me')
    def me(self, request):
        """Return the authenticated technician's own profile."""
        try:
            profile = TechnicianProfile.objects.get(user=request.user)
        except TechnicianProfile.DoesNotExist:
            return Response({'error': 'No technician profile found.'}, status=status.HTTP_404_NOT_FOUND)
        return Response(TechnicianSerializer(profile).data)

    @action(detail=False, methods=['get'], url_path='me/assignments')
    def my_assignments(self, request):
        """Return the current technician's assignments (their work orders)."""
        try:
            profile = TechnicianProfile.objects.get(user=request.user)
        except TechnicianProfile.DoesNotExist:
            return Response([], status=status.HTTP_200_OK)

        assignments = Assignment.objects.filter(
            technician=profile
        ).exclude(
            status__in=['CANCELLED', 'COMPLETED']
        ).select_related('incident', 'incident__pop_node').order_by('-created_at')

        serializer = AssignmentSerializer(assignments, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=['get'], url_path='me/available-incidents')
    def available_incidents(self, request):
        """Return active unassigned incidents so technicians can claim them."""
        open_incidents = Incident.objects.exclude(
            stage__in=[IncidentStage.RESOLVED, IncidentStage.CLOSED]
        ).filter(
            assigned_technician_name=''
        ).exclude(
            assignments__status__in=['ACCEPTED', 'EN_ROUTE', 'ON_SITE', 'IN_PROGRESS']
        ).select_related('pop_node').order_by('-detected_at').distinct()

        data = []
        for inc in open_incidents:
            pop = inc.pop_node
            data.append({
                'id': str(inc.id),
                'incident_number': inc.incident_number,
                'title': inc.title,
                'description': inc.description,
                'severity': inc.severity,
                'category': inc.category,
                'stage': inc.stage,
                'region_name': inc.region_name,
                'affected_customers_count': inc.affected_customers_count,
                'internal_notes': inc.internal_notes or [],
                'created_at': inc.detected_at.isoformat() if inc.detected_at else timezone.now().isoformat(),
                'pop_node_code': pop.code if pop else '',
                'pop_node_address': pop.address if pop else inc.region_name,
                'pop_node_latitude': pop.latitude if pop else None,
                'pop_node_longitude': pop.longitude if pop else None,
            })
        return Response(data)

    @action(detail=False, methods=['post'], url_path='me/claim')
    def claim_incident(self, request):
        """Technician claims an unassigned incident directly from TecchnicienApp."""
        try:
            profile = TechnicianProfile.objects.get(user=request.user)
        except TechnicianProfile.DoesNotExist:
            return Response({'error': 'No technician profile found.'}, status=status.HTTP_404_NOT_FOUND)

        inc_ref = str(request.data.get('incident_id', '')).strip()
        if not inc_ref:
            return Response({'error': 'incident_id is required.'}, status=status.HTTP_400_BAD_REQUEST)

        incident = Incident.objects.filter(incident_number=inc_ref).first()
        if not incident:
            try:
                incident = Incident.objects.filter(id=inc_ref).first()
            except (ValidationError, ValueError):
                incident = None
        if not incident:
            return Response({'error': 'Incident not found.'}, status=status.HTTP_404_NOT_FOUND)

        if incident.stage in [IncidentStage.RESOLVED, IncidentStage.CLOSED]:
            return Response({'error': 'Incident is already closed.'}, status=status.HTTP_409_CONFLICT)

        if incident.assigned_technician_name and incident.assigned_technician_name != profile.user.full_name:
            return Response({'error': 'Incident is already assigned to another technician.'}, status=status.HTTP_409_CONFLICT)

        existing = Assignment.objects.filter(incident=incident, technician=profile).exclude(status='CANCELLED').first()
        if existing:
            return Response(AssignmentSerializer(existing).data)

        assignment = Assignment.objects.create(
            incident=incident,
            technician=profile,
            dispatch_notes='Prise en charge directe par le technicien terrain.',
            status='ACCEPTED',
            accepted_at=timezone.now(),
        )

        profile.status = TechnicianStatus.ASSIGNED
        profile.active_incident = incident
        profile.active_incident_number = incident.incident_number
        profile.save(update_fields=['status', 'active_incident', 'active_incident_number', 'updated_at'])

        incident.stage = IncidentStage.TECH_ASSIGNED
        incident.assigned_technician_name = profile.user.full_name
        incident.save(update_fields=['stage', 'assigned_technician_name', 'updated_at'])

        TimelineEvent.objects.create(
            incident=incident,
            stage=IncidentStage.TECH_ASSIGNED,
            title=f'Prise en charge technicien: {profile.user.full_name}',
            description=f'{profile.user.full_name} a pris en charge cet incident depuis le terrain.',
            author=profile.user.full_name,
        )

        return Response(AssignmentSerializer(assignment).data, status=status.HTTP_201_CREATED)

    @action(detail=False, methods=['patch'], url_path='me/location')
    def update_my_location(self, request):
        """
        PATCH /api/v1/technicians/me/location/
        The technician app pushes a real device GPS fix (no fabricated position).
        """
        try:
            profile = TechnicianProfile.objects.get(user=request.user)
        except TechnicianProfile.DoesNotExist:
            return Response({'error': 'No technician profile found.'}, status=status.HTTP_404_NOT_FOUND)

        serializer = TechnicianLocationUpdateSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        data = serializer.validated_data
        profile.current_latitude = data['latitude']
        profile.current_longitude = data['longitude']
        profile.location_accuracy = data.get('accuracy')
        profile.location_updated_at = timezone.now()
        profile.save(update_fields=[
            'current_latitude', 'current_longitude',
            'location_accuracy', 'location_updated_at', 'updated_at',
        ])

        return Response(TechnicianSerializer(profile).data)

    @action(detail=True, methods=['patch'], url_path='status')
    def update_status(self, request, pk=None):
        """
        PATCH /api/v1/technicians/{id}/status/
        Update technician availability status (from both admin and technician app).
        """
        technician = self.get_object()
        serializer = TechnicianStatusUpdateSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        technician.status = serializer.validated_data['status']
        if 'current_latitude' in serializer.validated_data:
            technician.current_latitude = serializer.validated_data['current_latitude']
        if 'current_longitude' in serializer.validated_data:
            technician.current_longitude = serializer.validated_data['current_longitude']
        if 'current_latitude' in serializer.validated_data or 'current_longitude' in serializer.validated_data:
            technician.location_updated_at = timezone.now()
        technician.save()

        return Response(TechnicianSerializer(technician).data)


class AssignmentViewSet(viewsets.ModelViewSet):
    """
    POST   /api/v1/technicians/assignments/        — create assignment (admin)
    GET    /api/v1/technicians/assignments/{id}/   — get assignment detail
    PATCH  /api/v1/technicians/assignments/{id}/   — technician updates assignment
    """
    queryset = Assignment.objects.select_related(
        'incident', 'incident__pop_node', 'technician', 'technician__user'
    ).all()
    serializer_class = AssignmentSerializer
    permission_classes = [IsAuthenticated]

    def create(self, request):
        serializer = CreateAssignmentSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        data = serializer.validated_data
        try:
            incident = Incident.objects.get(id=data['incident_id'])
            technician = TechnicianProfile.objects.get(id=data['technician_id'])
        except (Incident.DoesNotExist, TechnicianProfile.DoesNotExist) as e:
            return Response({'error': str(e)}, status=status.HTTP_404_NOT_FOUND)

        # Create the assignment
        assignment = Assignment.objects.create(
            incident=incident,
            technician=technician,
            dispatch_notes=data.get('dispatch_notes', ''),
            estimated_arrival=data.get('estimated_arrival'),
        )

        # Update technician status
        technician.status = TechnicianStatus.ASSIGNED
        technician.active_incident = incident
        technician.active_incident_number = incident.incident_number
        technician.save(update_fields=['status', 'active_incident', 'active_incident_number', 'updated_at'])

        # Update incident stage
        if incident.stage in [
            IncidentStage.NO_SIGNAL, IncidentStage.POSSIBLE_ISSUE,
            IncidentStage.DIAGNOSTIC_RECEIVED, IncidentStage.CONFIRMED
        ]:
            incident.stage = IncidentStage.TECH_ASSIGNED
            incident.assigned_technician_name = technician.user.full_name
            incident.save(update_fields=['stage', 'assigned_technician_name', 'updated_at'])

            TimelineEvent.objects.create(
                incident=incident,
                stage=IncidentStage.TECH_ASSIGNED,
                title=f'Technicien assigné: {technician.user.full_name}',
                description=(
                    f'{technician.user.full_name} ({technician.assigned_vehicle}) '
                    f'dispatché sur {incident.region_name}.'
                ),
                author=request.user.full_name if request.user.is_authenticated else 'NOC'
            )

        return Response(AssignmentSerializer(assignment).data, status=status.HTTP_201_CREATED)

    def partial_update(self, request, pk=None):
        """
        PATCH /api/v1/technicians/assignments/{id}/
        Technician updates their assignment (status, notes, resolution).
        """
        assignment = self.get_object()
        if not request.user.is_staff and assignment.technician.user_id != request.user.id:
            return Response({'error': 'Not your assignment.'}, status=status.HTTP_403_FORBIDDEN)

        old_status = assignment.status
        new_status = request.data.get('status', old_status)
        old_technician_notes = assignment.technician_notes

        # Merge NOC/tech chat messages by id instead of overwriting the whole list.
        # The technician app sends its full local list; the NOC may have appended a
        # message in the meantime. Last-write-wins would lose that NOC message.
        field_data = None
        if 'field_diagnostic_data' in request.data:
            field_data = dict(request.data.get('field_diagnostic_data') or {})
            if 'nocMessages' in field_data:
                merged_messages = list(
                    (assignment.field_diagnostic_data or {}).get('nocMessages') or []
                )
                seen_ids = {
                    str(m.get('id'))
                    for m in merged_messages
                    if isinstance(m, dict) and m.get('id')
                }
                for message in field_data.get('nocMessages') or []:
                    if not isinstance(message, dict):
                        continue
                    message_id = str(message.get('id') or '')
                    if not message_id:
                        message_id = f"tech-{int(timezone.now().timestamp() * 1000)}-{len(seen_ids)}"
                        message = {**message, 'id': message_id}
                    if message_id not in seen_ids:
                        merged_messages.append(message)
                        seen_ids.add(message_id)
                field_data['nocMessages'] = merged_messages

        # Update fields
        for field in ['status', 'technician_notes', 'resolution_notes', 'field_diagnostic_data']:
            if field in request.data:
                setattr(
                    assignment,
                    field,
                    field_data if field == 'field_diagnostic_data' else request.data[field]
                )

        # Auto-set timestamps
        if new_status == 'ACCEPTED' and not assignment.accepted_at:
            assignment.accepted_at = timezone.now()
        if new_status in ['ON_SITE', 'IN_PROGRESS'] and not assignment.started_at:
            assignment.started_at = timezone.now()
        if new_status == 'COMPLETED' and not assignment.completed_at:
            assignment.completed_at = timezone.now()

        assignment.save()

        # Synchroniser les notes technicien vers incident.internal_notes pour le NOC.
        # Only a genuinely new note is mirrored, otherwise every chat message that
        # carries the same technician_notes would be duplicated in the journal.
        tech_note = str(request.data.get('technician_notes', '')).strip()
        if tech_note and tech_note != (old_technician_notes or '').strip():
            inc = assignment.incident
            author = request.user.full_name if request.user.is_authenticated else assignment.technician.user.full_name
            ts = timezone.now().strftime('%H:%M:%S')
            notes = list(inc.internal_notes or [])
            notes.append(f"[{ts}] {author} (Terrain): {tech_note}")
            inc.internal_notes = notes
            inc.save(update_fields=['internal_notes'])

        # Sync technician and incident status
        technician = assignment.technician
        incident = assignment.incident

        status_map = {
            'EN_ROUTE': (TechnicianStatus.TRAVELING, IncidentStage.TECH_ASSIGNED),
            'ON_SITE': (TechnicianStatus.ON_SITE, IncidentStage.TECH_ASSIGNED),
            'IN_PROGRESS': (TechnicianStatus.ON_SITE, IncidentStage.IN_PROGRESS),
            'COMPLETED': (TechnicianStatus.AVAILABLE, IncidentStage.RESOLVED),
        }

        if new_status in status_map and new_status != old_status:
            tech_status, inc_stage = status_map[new_status]

            technician.status = tech_status
            if new_status == 'COMPLETED':
                technician.active_incident = None
                technician.active_incident_number = ''
                technician.completed_interventions_count += 1
            technician.save()

            # Only advance incident stage if not already further ahead
            stage_order = list(IncidentStage.values)
            current_idx = stage_order.index(incident.stage) if incident.stage in stage_order else 0
            new_idx = stage_order.index(inc_stage) if inc_stage in stage_order else 0

            if new_idx > current_idx:
                incident.stage = inc_stage
                if inc_stage == IncidentStage.RESOLVED:
                    incident.resolved_at = timezone.now()
                incident.save(update_fields=['stage', 'resolved_at', 'updated_at'])

            author = request.user.full_name if request.user.is_authenticated else technician.user.full_name
            TimelineEvent.objects.create(
                incident=incident,
                stage=incident.stage,
                title=f'Mise à jour technicien: {assignment.get_status_display()}',
                description=request.data.get('technician_notes', ''),
                author=author
            )

        return Response(AssignmentSerializer(assignment).data)
