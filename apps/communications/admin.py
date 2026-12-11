from django.contrib import admin
from .models import GatewayDevice, InboundSMSLog, GatewaySentSMSLog, NotificationLog, Announcement

@admin.register(GatewayDevice)
class GatewayDeviceAdmin(admin.ModelAdmin):
    list_display = ('name', 'phone_number', 'is_active', 'last_seen_at', 'created_at')
    list_filter = ('is_active', 'last_seen_at')
    search_fields = ('name', 'phone_number', 'api_token')
    ordering = ('-created_at',)

@admin.register(InboundSMSLog)
class InboundSMSLogAdmin(admin.ModelAdmin):
    list_display = ('sender_phone', 'gateway_device', 'received_at', 'status', 'linked_report')
    list_filter = ('status', 'received_at', 'gateway_device')
    search_fields = ('sender_phone', 'message_body')
    raw_id_fields = ('gateway_device', 'linked_report')
    ordering = ('-received_at',)


@admin.register(GatewaySentSMSLog)
class GatewaySentSMSLogAdmin(admin.ModelAdmin):
    list_display = ('recipient_phone', 'gateway_device', 'carrier_status', 'sent_at', 'source_message_id')
    list_filter = ('carrier_status', 'sent_at', 'gateway_device')
    search_fields = ('recipient_phone', 'message_body', 'source_message_id')
    raw_id_fields = ('gateway_device',)
    ordering = ('-sent_at',)


@admin.register(NotificationLog)
class NotificationLogAdmin(admin.ModelAdmin):
    list_display = (
        'recipient_contact',
        'customer_name',
        'channel',
        'status',
        'sent_at',
        'gateway_device',
        'attempts_count'
    )
    list_filter = ('channel', 'status', 'sent_at', 'gateway_device')
    search_fields = ('recipient_contact', 'customer_name', 'message_body', 'error_message', 'gateway_message_id')
    raw_id_fields = ('incident', 'customer', 'gateway_device')
    ordering = ('-sent_at',)


@admin.register(Announcement)
class AnnouncementAdmin(admin.ModelAdmin):
    list_display = ('title', 'audience', 'severity', 'status', 'target_pop', 'publish_at', 'expires_at')
    list_filter = ('audience', 'severity', 'status', 'target_pop')
    search_fields = ('title', 'body')
    raw_id_fields = ('target_pop', 'created_by')
    ordering = ('-publish_at',)
