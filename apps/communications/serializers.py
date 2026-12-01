from rest_framework import serializers
from .models import NotificationLog, CommunicationChannel, GatewayDevice, InboundSMSLog, DeliveryStatus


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
    name = serializers.CharField(max_length=150)
    phone_number = serializers.CharField(max_length=30, required=False, allow_blank=True, default='')


class InboundSMSSerializer(serializers.Serializer):
    sender_phone = serializers.CharField(max_length=30)
    message_body = serializers.CharField()
    timestamp = serializers.DateTimeField(required=False)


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
