from rest_framework import serializers
from .models import Customer, POPNode, CustomerProfile


class POPNodeSerializer(serializers.ModelSerializer):
    class Meta:
        model = POPNode
        fields = '__all__'


class CustomerSerializer(serializers.ModelSerializer):
    pop_node_code = serializers.SerializerMethodField()
    pop_node_name = serializers.SerializerMethodField()
    active_incident_number = serializers.SerializerMethodField()

    class Meta:
        model = Customer
        fields = [
            'id', 'account_number', 'full_name', 'phone_number', 'email',
            'address', 'pop_node', 'pop_node_code', 'pop_node_name',
            'cpe_serial_number', 'cpe_model', 'plan_type',
            'status', 'latitude', 'longitude',
            'last_ping_ms', 'last_optical_power_dbm', 'packet_loss_percentage',
            'is_online', 'last_seen_at',
            'active_incident', 'active_incident_number',
            'updated_at',
        ]

    def get_pop_node_code(self, obj):
        return obj.pop_node.code if obj.pop_node else None

    def get_pop_node_name(self, obj):
        return obj.pop_node.name if obj.pop_node else None

    def get_active_incident_number(self, obj):
        return obj.active_incident.incident_number if obj.active_incident else None


class CustomerStatusSerializer(serializers.ModelSerializer):
    """Lightweight serializer for the Android GET /clients/{code}/status/ endpoint."""
    client_code = serializers.SerializerMethodField()

    class Meta:
        model = Customer
        fields = [
            'id', 'client_code', 'account_number', 'full_name',
            'status', 'is_online', 'active_incident',
            'last_ping_ms', 'last_optical_power_dbm', 'packet_loss_percentage',
            'last_seen_at',
        ]

    def get_client_code(self, obj):
        if hasattr(obj, 'android_profile'):
            return obj.android_profile.client_code
        return None
