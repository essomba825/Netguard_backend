from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView
from django.utils import timezone

from apps.incidents.models import Incident, TimelineEvent, IncidentStage
from .models import TechnicianProfile, Assignment, TechnicianStatus
from .serializers import (
    TechnicianSerializer, TechnicianStatusUpdateSerializer,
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
        technician.save()

        return Response(TechnicianSerializer(technician).data)


class AssignmentViewSet(viewsets.ModelViewSet):
    """
    POST   /api/v1/technicians/assignments/        — create assignment (admin)
    GET    /api/v1/technicians/assignments/{id}/   — get assignment detail
    PATCH  /api/v1/technicians/assignments/{id}/   — technician updates assignment
    """
    queryset = Assignment.objects.select_related(
        'incident', 'technician', 'technician__user'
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
        old_status = assignment.status
        new_status = request.data.get('status', old_status)

        # Update fields
        for field in ['status', 'technician_notes', 'resolution_notes', 'field_diagnostic_data']:
            if field in request.data:
                setattr(assignment, field, request.data[field])

        # Auto-set timestamps
        if new_status == 'ACCEPTED' and not assignment.accepted_at:
            assignment.accepted_at = timezone.now()
        if new_status in ['ON_SITE', 'IN_PROGRESS'] and not assignment.started_at:
            assignment.started_at = timezone.now()
        if new_status == 'COMPLETED' and not assignment.completed_at:
            assignment.completed_at = timezone.now()

        assignment.save()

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
