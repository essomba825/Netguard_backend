from rest_framework import serializers
from .models import TechnicianProfile, Assignment


class TechnicianSerializer(serializers.ModelSerializer):
    """Used by both admin (list all technicians) and technician (own profile)."""
    name = serializers.CharField(source='user.full_name', read_only=True)
    email = serializers.CharField(source='user.email', read_only=True)
    phone_number = serializers.CharField(source='user.phone_number', read_only=True)
    vehicle_reg = serializers.CharField(source='user.vehicle_reg', read_only=True)
    vehicle_model = serializers.CharField(source='user.vehicle_model', read_only=True)
    toolkit_id = serializers.CharField(source='user.toolkit_id', read_only=True)
    status_display = serializers.CharField(source='get_status_display', read_only=True)

    class Meta:
        model = TechnicianProfile
        fields = [
            'id', 'name', 'email', 'phone_number',
            'vehicle_reg', 'vehicle_model', 'toolkit_id',
            'status', 'status_display', 'assigned_vehicle',
            'skills', 'assigned_region',
            'current_latitude', 'current_longitude',
            'completed_interventions_count',
            'active_incident', 'active_incident_number',
            'updated_at',
        ]
        read_only_fields = ['id', 'name', 'email', 'completed_interventions_count']


class TechnicianStatusUpdateSerializer(serializers.Serializer):
    """For PATCH /api/v1/technicians/{id}/status/"""
    status = serializers.ChoiceField(choices=TechnicianProfile.status.field.choices)
    current_latitude = serializers.FloatField(required=False)
    current_longitude = serializers.FloatField(required=False)


class AssignmentSerializer(serializers.ModelSerializer):
    technician_name = serializers.CharField(source='technician.user.full_name', read_only=True)
    incident_number = serializers.CharField(source='incident.incident_number', read_only=True)
    incident_title = serializers.CharField(source='incident.title', read_only=True)
    status_display = serializers.CharField(source='get_status_display', read_only=True)

    class Meta:
        model = Assignment
        fields = [
            'id', 'incident', 'incident_number', 'incident_title',
            'technician', 'technician_name',
            'status', 'status_display',
            'dispatch_notes', 'technician_notes', 'resolution_notes',
            'field_diagnostic_data',
            'estimated_arrival', 'accepted_at', 'started_at', 'completed_at',
            'created_at', 'updated_at',
        ]
        read_only_fields = ['id', 'created_at']


class CreateAssignmentSerializer(serializers.Serializer):
    """POST /api/v1/technicians/assignments/"""
    incident_id = serializers.UUIDField()
    technician_id = serializers.UUIDField()
    dispatch_notes = serializers.CharField(required=False, default='')
    estimated_arrival = serializers.DateTimeField(required=False, allow_null=True)
