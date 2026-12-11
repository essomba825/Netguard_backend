"""
NetGuard — Communications App Models
Covers customer notifications, gateway devices, inbound SMS logs, and message history logs.
"""
from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _
from django.utils import timezone
import uuid
import secrets


class CommunicationChannel(models.TextChoices):
    SMS = 'SMS', _('SMS Message')
    WHATSAPP = 'WHATSAPP', _('WhatsApp Business')
    EMAIL = 'EMAIL', _('Email Alert')
    APP_PUSH = 'APP_PUSH', _('ISP Mobile App Push')


class DeliveryStatus(models.TextChoices):
    QUEUED = 'queued', _('Queued')
    PROCESSING = 'processing', _('Processing')
    SENT = 'sent', _('Sent')
    DELIVERED = 'delivered', _('Delivered')
    FAILED = 'failed', _('Failed')


class GatewayDevice(models.Model):
    """
    Registered Android phone acting as an SMS Gateway bridge.
    Authenticated via bearer token.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    registration_id = models.UUIDField(unique=True, null=True, blank=True)
    name = models.CharField(max_length=150, help_text=_('Human-readable device name, e.g. Gateway Pixel 6'))
    phone_number = models.CharField(max_length=30, blank=True, help_text=_('SIM phone number in device'))
    api_token = models.CharField(max_length=128, unique=True, db_index=True)
    is_active = models.BooleanField(default=True)
    last_seen_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = _('Gateway Device')
        verbose_name_plural = _('Gateway Devices')

    def __str__(self):
        return f"{self.name} ({self.phone_number or 'No SIM'}) [{'Active' if self.is_active else 'Inactive'}]"

    @classmethod
    def generate_token(cls):
        return secrets.token_hex(32)


class InboundSMSLog(models.Model):
    """
    Log of SMS messages received by the Gateway device from customers.
    """
    class InboundStatus(models.TextChoices):
        PENDING = 'pending', _('Pending')
        PROCESSED = 'processed', _('Processed into Report')
        FAILED = 'failed', _('Failed to Process')

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    gateway_device = models.ForeignKey(
        GatewayDevice,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='inbound_messages'
    )
    sender_phone = models.CharField(max_length=30, db_index=True)
    message_body = models.TextField()
    received_at = models.DateTimeField(default=timezone.now)

    status = models.CharField(max_length=20, choices=InboundStatus.choices, default=InboundStatus.PENDING)
    linked_report = models.ForeignKey(
        'incidents.CustomerReport',
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='inbound_sms'
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-received_at']
        verbose_name = _('Inbound SMS Log')
        verbose_name_plural = _('Inbound SMS Logs')

    def __str__(self):
        return f"Inbound SMS from {self.sender_phone} via {self.gateway_device or 'Unknown'}"


class GatewaySentSMSLog(models.Model):
    """NetGuard SMS synchronized to Django, with carrier delivery tracked separately."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    gateway_device = models.ForeignKey(
        GatewayDevice,
        on_delete=models.CASCADE,
        related_name='sent_messages',
    )
    source_message_id = models.CharField(max_length=100)
    recipient_phone = models.CharField(max_length=30)
    message_body = models.TextField()
    carrier_status = models.CharField(
        max_length=8,
        choices=[('sent', 'Sent'), ('failed', 'Failed')],
        default='sent',
    )
    sent_at = models.DateTimeField(default=timezone.now)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-sent_at']
        constraints = [
            models.UniqueConstraint(
                fields=['gateway_device', 'source_message_id'],
                name='unique_gateway_sent_sms_source',
            ),
        ]

    def __str__(self):
        return f"Gateway SMS to {self.recipient_phone} at {self.sent_at:%Y-%m-%d %H:%M}"


class NotificationLog(models.Model):
    """
    Log of communications sent to subscribers regarding network incidents.
    Also acts as the queue for SMS Gateway devices when channel = 'SMS'.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    incident = models.ForeignKey(
        'incidents.Incident',
        on_delete=models.CASCADE,
        related_name='notifications'
    )
    customer = models.ForeignKey(
        'customers.Customer',
        on_delete=models.CASCADE,
        null=True, blank=True,
        related_name='notifications'
    )

    customer_name = models.CharField(max_length=200, blank=True)
    channel = models.CharField(max_length=15, choices=CommunicationChannel.choices, default=CommunicationChannel.SMS)
    recipient_contact = models.CharField(max_length=150)
    message_body = models.TextField()

    status = models.CharField(max_length=20, choices=DeliveryStatus.choices, default=DeliveryStatus.QUEUED)
    sent_at = models.DateTimeField(default=timezone.now)

    # Gateway fields
    gateway_device = models.ForeignKey(
        GatewayDevice,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='dispatched_notifications'
    )
    gateway_message_id = models.CharField(max_length=100, blank=True)
    attempts_count = models.IntegerField(default=0)
    error_message = models.TextField(blank=True)

    class Meta:
        ordering = ['-sent_at']
        verbose_name = _('Notification Log')
        verbose_name_plural = _('Notification Logs')

    def __str__(self):
        return f"{self.channel} to {self.recipient_contact} ({self.status})"


class Announcement(models.Model):
    """
    Message published from the NOC to the NetGuard customer app.
    Targeted at all subscribers, a commercial segment, or the customers of one POP.
    """
    class Audience(models.TextChoices):
        ALL = 'ALL', _('Tous les abonnés')
        B2B = 'B2B', _('Entreprises B2B')
        B2C = 'B2C', _('Résidentiels B2C')
        POP = 'POP', _('Abonnés d’un POP')

    class Severity(models.TextChoices):
        INFO = 'INFO', _('Information')
        PROMOTION = 'PROMOTION', _('Promotion')
        REMINDER = 'REMINDER', _('Rappel')
        MAINTENANCE = 'MAINTENANCE', _('Maintenance planifiée')
        WARNING = 'WARNING', _('Avertissement')
        CRITICAL = 'CRITICAL', _('Critique')

    class Status(models.TextChoices):
        DRAFT = 'draft', _('Brouillon')
        PUBLISHED = 'published', _('Publiée')
        ARCHIVED = 'archived', _('Archivée')

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    title = models.CharField(max_length=200)
    body = models.TextField()
    severity = models.CharField(
        max_length=15, choices=Severity.choices, default=Severity.INFO
    )
    audience = models.CharField(
        max_length=10, choices=Audience.choices, default=Audience.ALL
    )
    target_pop = models.ForeignKey(
        'customers.POPNode',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='announcements',
    )
    status = models.CharField(
        max_length=12, choices=Status.choices, default=Status.PUBLISHED
    )
    publish_at = models.DateTimeField(default=timezone.now)
    expires_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='announcements',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-publish_at', '-created_at']
        verbose_name = _('Announcement')
        verbose_name_plural = _('Announcements')

    def __str__(self):
        return f"{self.title} [{self.get_audience_display()}] ({self.status})"

    @property
    def is_active(self):
        now = timezone.now()
        return (
            self.status == self.Status.PUBLISHED
            and self.publish_at <= now
            and (self.expires_at is None or self.expires_at > now)
        )
