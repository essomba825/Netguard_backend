from rest_framework import serializers
import re
from .models import (
    NotificationLog, CommunicationChannel, GatewayDevice, InboundSMSLog,
    GatewaySentSMSLog, DeliveryStatus,
)


class NotificationLogSerializer(serializers.ModelSerializer):
    incident_number = serializers.CharField(source='incident.incident_number', read_only=True)

    class Meta:
        model = NotificationLog
        fields = [
            'id', 'incident', 'incident_number', 'customer', 'customer_name',
            'channel', 'recipient_contact', 'message_body', 'status', 'sent_at',
            'gateway_device', 'gateway_message_id', 'attempts_count', 'error_message'
        ]
        read_only_fields = ['id', 'sent_at']


class SendBroadcastSerializer(serializers.Serializer):
    incident_id = serializers.UUIDField()
    channel = serializers.ChoiceField(choices=CommunicationChannel.choices)
    message = serializers.CharField()
    recipient_contact = serializers.CharField(required=False, default='')
    customer_id = serializers.UUIDField(required=False, allow_null=True)


class GatewayDeviceSerializer(serializers.ModelSerializer):
    class Meta:
        model = GatewayDevice
        fields = ['id', 'name', 'phone_number', 'api_token', 'is_active', 'last_seen_at', 'created_at']
        read_only_fields = ['id', 'api_token', 'created_at']


class GatewayRegisterSerializer(serializers.Serializer):
    registration_id = serializers.UUIDField()
    name = serializers.CharField(max_length=150)
    phone_number = serializers.CharField(max_length=30, required=False, allow_blank=True, default='')


class InboundSMSSerializer(serializers.Serializer):
    sender_phone = serializers.CharField(max_length=30)
    message_body = serializers.CharField()
    timestamp = serializers.DateTimeField(required=False)


class GatewaySentSMSSerializer(serializers.Serializer):
    message_id = serializers.CharField(max_length=100)
    recipient_phone = serializers.CharField(max_length=30)
    message_body = serializers.CharField()
    carrier_status = serializers.ChoiceField(
        choices=('sent', 'failed'),
        required=False,
        default='sent',
    )

    def validate_message_body(self, value):
        lines = [line.strip() for line in value.lstrip().splitlines() if line.strip()]
        header = lines[0] if lines else ""
        has_netguard_header = re.match(r"^\[?NETGUARD(?:\b|\])", header, re.IGNORECASE) is not None
        has_client_code = any(
            re.match(r"^CODE\s*CLIENT\s*:", line, re.IGNORECASE)
            for line in lines[1:4]
        )
        has_reference_client = re.search(
            r"^\s*(?:RÉFÉRENCE|REFERENCE)\s+CLIENT\s*:\s*\S+",
            value,
            re.IGNORECASE | re.MULTILINE,
        ) is not None
        mentions_netguard = re.search(r"\bNETGUARD\b", value, re.IGNORECASE) is not None
        has_ticket_reference = re.search(
            r"\bSIGNALEMENT\s*#\s*TKT-[A-Z0-9-]+\b",
            value,
            re.IGNORECASE,
        ) is not None
        if not (
            (has_netguard_header and (has_client_code or has_ticket_reference))
            or (mentions_netguard and has_reference_client)
        ):
            raise serializers.ValidationError(
                "Only recognized NetGuard client reports can be synchronized."
            )
        return value


class GatewaySentSMSLogSerializer(serializers.ModelSerializer):
    message_id = serializers.CharField(source='source_message_id', read_only=True)
    gateway_device_name = serializers.CharField(source='gateway_device.name', read_only=True)

    class Meta:
        model = GatewaySentSMSLog
        fields = [
            'message_id', 'gateway_device_name', 'recipient_phone',
            'message_body', 'carrier_status', 'sent_at',
        ]


class OutboundSMSPendingSerializer(serializers.ModelSerializer):
    message_id = serializers.UUIDField(source='id', read_only=True)
    recipient = serializers.CharField(source='recipient_contact', read_only=True)
    message = serializers.CharField(source='message_body', read_only=True)

    class Meta:
        model = NotificationLog
        fields = ['message_id', 'recipient', 'message', 'sent_at']


class OutboundStatusUpdateSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=[('sent', 'Sent'), ('delivered', 'Delivered'), ('failed', 'Failed')])
    error_message = serializers.CharField(required=False, allow_blank=True, default='')
    gateway_message_id = serializers.CharField(required=False, allow_blank=True, default='')
