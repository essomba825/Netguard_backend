from rest_framework import serializers
from .models import Customer, POPNode, CustomerProfile


# Models that were used as temporary placeholders during provisioning.
# They should be flagged so the admin replaces them with the real equipment.
PLACEHOLDER_CPE_MODELS = {
    'z2359',
    'pixel 8',
    'huawei hg8245h / nokia g-140w-c',
}


class POPNodeSerializer(serializers.ModelSerializer):
    class Meta:
        model = POPNode
        fields = '__all__'


class CustomerSerializer(serializers.ModelSerializer):
    pop_node_code = serializers.SerializerMethodField()
    pop_node_name = serializers.SerializerMethodField()
    active_incident_number = serializers.SerializerMethodField()
    missing_fields = serializers.SerializerMethodField()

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
            'missing_fields',
            'updated_at',
        ]
        extra_kwargs = {
            'cpe_serial_number': {
                'validators': [],
                'required': True,
                'allow_blank': False,
                'error_messages': {
                    'blank': "Le numéro de série du CPE est obligatoire.",
                    'required': "Le numéro de série du CPE est obligatoire.",
                },
            },
        }

    def get_pop_node_code(self, obj):
        return obj.pop_node.code if obj.pop_node else None

    def get_pop_node_name(self, obj):
        return obj.pop_node.name if obj.pop_node else None

    def get_active_incident_number(self, obj):
        return obj.active_incident.incident_number if obj.active_incident else None

    def get_missing_fields(self, obj):
        """Fields the NOC should complete to keep the customer record usable."""
        missing = []
        if not obj.pop_node_id:
            missing.append('POP')

        cpe_model = (obj.cpe_model or '').strip()
        cpe_serial = (obj.cpe_serial_number or '').strip()
        if (
            not cpe_model
            or not cpe_serial
            or cpe_model.lower() in PLACEHOLDER_CPE_MODELS
        ):
            missing.append('CPE')

        if not (obj.plan_type or '').strip():
            missing.append('Offre')

        return missing

    def validate_cpe_serial_number(self, value):
        value = (value or '').strip()
        if not value:
            raise serializers.ValidationError(
                "Le numéro de série du CPE est obligatoire."
            )
        queryset = Customer.objects.filter(cpe_serial_number__iexact=value)
        if self.instance is not None:
            queryset = queryset.exclude(pk=self.instance.pk)
        if queryset.exists():
            raise serializers.ValidationError(
                "Ce numéro de série CPE est déjà attribué à un autre client."
            )
        return value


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
