from rest_framework import serializers
from .models import TelemetryLog


class TelemetryHeartbeatSerializer(serializers.Serializer):
    client_code = serializers.CharField(max_length=100)
    client_name = serializers.CharField(max_length=200, required=False, allow_blank=True)
    is_online = serializers.BooleanField()
    fault_type = serializers.CharField(max_length=50, required=False, allow_blank=True, default='')
    connection_type = serializers.CharField(max_length=100, required=False, allow_blank=True, default='')
    latency_ms = serializers.IntegerField(required=False, default=0)
    probe_failure_pct = serializers.FloatField(required=False, allow_null=True, min_value=0, max_value=100)
    signal_strength_pct = serializers.IntegerField(required=False, default=0)
    ip_address = serializers.CharField(max_length=50, required=False, allow_blank=True, default='')
    timestamp = serializers.IntegerField(required=False)
