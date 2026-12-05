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
            'location_accuracy', 'location_updated_at',
            'completed_interventions_count',
            'active_incident', 'active_incident_number',
            'updated_at',
        ]
        read_only_fields = ['id', 'name', 'email', 'completed_interventions_count']


class TechnicianStatusUpdateSerializer(serializers.Serializer):
    """For PATCH /api/v1/technicians/{id}/status/"""
    status = serializers.ChoiceField(choices=TechnicianProfile.status.field.choices)
    current_latitude = serializers.FloatField(required=False, min_value=-90, max_value=90)
    current_longitude = serializers.FloatField(required=False, min_value=-180, max_value=180)


class TechnicianLocationUpdateSerializer(serializers.Serializer):
    """For PATCH /api/v1/technicians/me/location/"""
    latitude = serializers.FloatField(min_value=-90, max_value=90)
    longitude = serializers.FloatField(min_value=-180, max_value=180)
    accuracy = serializers.FloatField(required=False, allow_null=True, min_value=0)

    def validate(self, attrs):
        # 0,0 is the model's "unknown position" sentinel, not a field GPS fix.
        if attrs['latitude'] == 0 and attrs['longitude'] == 0:
            raise serializers.ValidationError('A real GPS position is required.')
        return attrs


class AssignmentSerializer(serializers.ModelSerializer):
    technician_name = serializers.CharField(source='technician.user.full_name', read_only=True)
    incident_number = serializers.CharField(source='incident.incident_number', read_only=True)
    incident_title = serializers.CharField(source='incident.title', read_only=True)
    incident_description = serializers.CharField(source='incident.description', read_only=True)
    incident_severity = serializers.CharField(source='incident.severity', read_only=True)
    incident_category = serializers.CharField(source='incident.category', read_only=True)
    incident_stage = serializers.CharField(source='incident.stage', read_only=True)
    incident_region = serializers.CharField(source='incident.region_name', read_only=True)
    incident_affected_customers = serializers.IntegerField(
        source='incident.affected_customers_count', read_only=True
    )
    incident_probable_cause = serializers.CharField(source='incident.probable_cause', read_only=True)
    incident_ai_confidence_score = serializers.FloatField(
        source='incident.ai_confidence_score', read_only=True
    )
    incident_detected_at = serializers.DateTimeField(source='incident.detected_at', read_only=True)
    incident_confirmed_at = serializers.DateTimeField(
        source='incident.confirmed_at', read_only=True, allow_null=True
    )
    incident_resolved_at = serializers.DateTimeField(
        source='incident.resolved_at', read_only=True, allow_null=True
    )
    pop_node_code = serializers.SerializerMethodField()
    pop_node_name = serializers.SerializerMethodField()
    pop_node_latitude = serializers.SerializerMethodField()
    pop_node_longitude = serializers.SerializerMethodField()
    pop_node_address = serializers.SerializerMethodField()
    status_display = serializers.CharField(source='get_status_display', read_only=True)

    @staticmethod
    def _pop_node(obj):
        return getattr(obj.incident, 'pop_node', None)

    def get_pop_node_code(self, obj):
        node = self._pop_node(obj)
        return node.code if node else None

    def get_pop_node_name(self, obj):
        node = self._pop_node(obj)
        return node.name if node else None

    def get_pop_node_latitude(self, obj):
        node = self._pop_node(obj)
        return node.latitude if node else None

    def get_pop_node_longitude(self, obj):
        node = self._pop_node(obj)
        return node.longitude if node else None

    def get_pop_node_address(self, obj):
        node = self._pop_node(obj)
        return node.address if node else None

    class Meta:
        model = Assignment
        fields = [
            'id', 'incident', 'incident_number', 'incident_title',
            'incident_description', 'incident_severity', 'incident_category',
            'incident_stage', 'incident_region', 'incident_affected_customers',
            'incident_probable_cause', 'incident_ai_confidence_score',
            'incident_detected_at', 'incident_confirmed_at', 'incident_resolved_at',
            'pop_node_code', 'pop_node_name', 'pop_node_latitude',
            'pop_node_longitude', 'pop_node_address',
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
