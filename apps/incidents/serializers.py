from rest_framework import serializers
from .models import Incident, TimelineEvent, CustomerReport


class TimelineEventSerializer(serializers.ModelSerializer):
    class Meta:
        model = TimelineEvent
        fields = ['id', 'stage', 'title', 'description', 'author', 'timestamp']


class IncidentListSerializer(serializers.ModelSerializer):
    """Lightweight serializer for list views."""
    pop_node_code = serializers.SerializerMethodField()
    stage_display = serializers.CharField(source='get_stage_display', read_only=True)
    severity_display = serializers.CharField(source='get_severity_display', read_only=True)
    category_display = serializers.CharField(source='get_category_display', read_only=True)

    class Meta:
        model = Incident
        fields = [
            'id', 'incident_number', 'title', 'severity', 'severity_display',
            'category', 'category_display', 'stage', 'stage_display',
            'pop_node', 'pop_node_code', 'region_name',
            'affected_customers_count', 'is_grouped_master',
            'assigned_technician_name',
            'detected_at', 'confirmed_at', 'resolved_at', 'updated_at',
        ]

    def get_pop_node_code(self, obj):
        return obj.pop_node.code if obj.pop_node else None


class IncidentDetailSerializer(serializers.ModelSerializer):
    """Full serializer including timeline and affected customer IDs."""
    timeline = TimelineEventSerializer(many=True, read_only=True)
    pop_node_code = serializers.SerializerMethodField()
    stage_display = serializers.CharField(source='get_stage_display', read_only=True)
    severity_display = serializers.CharField(source='get_severity_display', read_only=True)
    category_display = serializers.CharField(source='get_category_display', read_only=True)
    affected_customer_ids = serializers.SerializerMethodField()

    class Meta:
        model = Incident
        fields = [
            'id', 'incident_number', 'title', 'description',
            'severity', 'severity_display', 'category', 'category_display',
            'stage', 'stage_display', 'pop_node', 'pop_node_code', 'region_name',
            'affected_customers_count', 'affected_customer_ids',
            'probable_cause', 'ai_confidence_score',
            'is_grouped_master', 'grouped_reports_count',
            'internal_notes', 'assigned_technician_name',
            'detected_at', 'confirmed_at', 'resolved_at',
            'created_at', 'updated_at',
            'timeline',
        ]

    def get_pop_node_code(self, obj):
        return obj.pop_node.code if obj.pop_node else None

    def get_affected_customer_ids(self, obj):
        return list(
            obj.directly_affected_customers.values_list('id', flat=True)
        )


class IncidentUpdateSerializer(serializers.ModelSerializer):
    """Serializer for PATCH updates to an incident."""
    class Meta:
        model = Incident
        fields = [
            'stage', 'severity', 'category', 'title', 'description',
            'probable_cause', 'ai_confidence_score', 'region_name',
            'internal_notes', 'confirmed_at', 'resolved_at',
        ]

    def validate_stage(self, value):
        return value

    def update(self, instance, validated_data):
        from apps.incidents.models import TimelineEvent
        from django.utils import timezone

        old_stage = instance.stage
        new_stage = validated_data.get('stage', old_stage)

        instance = super().update(instance, validated_data)

        # Auto-set timestamps on stage transitions
        if new_stage == 'INCIDENT_CONFIRMED' and not instance.confirmed_at:
            instance.confirmed_at = timezone.now()
            instance.save(update_fields=['confirmed_at'])

        if new_stage == 'RESOLVED' and not instance.resolved_at:
            instance.resolved_at = timezone.now()
            instance.save(update_fields=['resolved_at'])

        # Log stage change to timeline
        if new_stage != old_stage:
            request = self.context.get('request')
            author = request.user.full_name if request and request.user.is_authenticated else 'Opérateur NOC'
            TimelineEvent.objects.create(
                incident=instance,
                stage=new_stage,
                title=f'Statut mis à jour: {instance.get_stage_display()}',
                description=f'Changement de statut de {old_stage} à {new_stage}.',
                author=author
            )

        return instance


class CustomerReportSerializer(serializers.ModelSerializer):
    class Meta:
        model = CustomerReport
        fields = [
            'id', 'idempotency_key', 'client_code', 'source', 'status',
            'is_online', 'fault_type', 'connection_type',
            'latency_ms', 'signal_strength_pct', 'ip_address',
            'latitude', 'longitude', 'incident',
            'customer_description', 'reported_at',
        ]
        read_only_fields = ['id', 'status', 'incident', 'created_at']
