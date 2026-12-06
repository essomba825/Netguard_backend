"""
NetGuard — Incidents App Models
The central domain of the NetGuard ecosystem.
Covers: Incident, TimelineEvent, CustomerReport (reports from the Android app).
"""
from django.db import models
from django.utils.translation import gettext_lazy as _
from django.utils import timezone
import uuid


class IncidentStage(models.TextChoices):
    NO_SIGNAL = 'NO_SIGNAL_DETECTED', _('No Signal Detected')
    POSSIBLE_ISSUE = 'POSSIBLE_ISSUE_DETECTED', _('Possible Issue Detected')
    DIAGNOSTIC_RECEIVED = 'DIAGNOSTIC_RECEIVED', _('Diagnostic Received')
    CONFIRMED = 'INCIDENT_CONFIRMED', _('Incident Confirmed')
    TECH_ASSIGNED = 'TECHNICIAN_ASSIGNED', _('Technician Assigned')
    IN_PROGRESS = 'INTERVENTION_IN_PROGRESS', _('Intervention In Progress')
    RESOLVED = 'RESOLVED', _('Resolved')
    CLOSED = 'CLOSED', _('Closed')


class IncidentSeverity(models.TextChoices):
    LOW = 'low', _('Low (Isolated)')
    MEDIUM = 'medium', _('Medium (Neighbourhood)')
    HIGH = 'high', _('High (Regional)')
    CRITICAL = 'critical', _('Critical (Major Trunk / Core Cut)')


class IncidentCategory(models.TextChoices):
    FIBER_CUT = 'FIBER_CUT', _('Fibre Cable Cut / Physical Damage')
    EQUIPMENT_FAILURE = 'EQUIPMENT_FAILURE', _('OLT / Switch Hardware Failure')
    POWER_OUTAGE = 'POWER_OUTAGE', _('Power Grid Outage at Node')
    CONFIGURATION_ERROR = 'CONFIG_ERROR', _('BGP / VLAN Configuration Issue')
    OPTICAL_ATTENUATION = 'OPTICAL_ATTENUATION', _('High Optical Fibre Attenuation')
    CUSTOMER_PREMISE = 'CUSTOMER_PREMISE', _('Customer Router / Wiring Issue')
    UNKNOWN = 'UNKNOWN', _('Unknown / Under Investigation')


class Incident(models.Model):
    """
    Central incident record.
    Incidents are the source of truth for all operational activity.
    They may aggregate multiple customer reports.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    incident_number = models.CharField(
        max_length=30, unique=True,
        help_text=_('e.g. INC-CMR-2026-00001')
    )
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)

    severity = models.CharField(max_length=20, choices=IncidentSeverity.choices, default=IncidentSeverity.MEDIUM)
    category = models.CharField(max_length=30, choices=IncidentCategory.choices, default=IncidentCategory.UNKNOWN)
    stage = models.CharField(max_length=35, choices=IncidentStage.choices, default=IncidentStage.POSSIBLE_ISSUE)

    # Network infrastructure
    pop_node = models.ForeignKey(
        'customers.POPNode', on_delete=models.SET_NULL,
        null=True, blank=True, related_name='incidents'
    )
    region_name = models.CharField(max_length=100, blank=True)

    # Affected customers count (denormalized for fast dashboard display)
    affected_customers_count = models.IntegerField(default=1)

    # AI / correlation
    probable_cause = models.TextField(blank=True)
    ai_confidence_score = models.FloatField(default=0.0)
    is_grouped_master = models.BooleanField(
        default=False,
        help_text=_('True if this incident was created by aggregating multiple customer reports')
    )
    grouped_reports_count = models.IntegerField(default=1)

    # Internal notes (admin only)
    internal_notes = models.JSONField(default=list, blank=True)

    # Assigned technician (denormalized from the Intervention record for fast access)
    assigned_technician_name = models.CharField(max_length=150, blank=True)

    # Timestamps
    detected_at = models.DateTimeField(default=timezone.now)
    confirmed_at = models.DateTimeField(null=True, blank=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-detected_at']
        verbose_name = _('Incident')
        verbose_name_plural = _('Incidents')

    def __str__(self):
        return f"{self.incident_number}: {self.title} [{self.get_stage_display()}]"

    def generate_incident_number(self):
        """Generate a unique incident number based on the current year and count."""
        from django.db.models import Max
        import datetime
        year = datetime.datetime.now().year
        prefix = f"INC-CMR-{year}-"
        last = Incident.objects.filter(
            incident_number__startswith=prefix
        ).aggregate(Max('incident_number'))['incident_number__max']

        if last:
            seq = int(last.split('-')[-1]) + 1
        else:
            seq = 1
        return f"{prefix}{seq:05d}"

    def save(self, *args, **kwargs):
        if not self.incident_number:
            self.incident_number = self.generate_incident_number()
        super().save(*args, **kwargs)


class TimelineEvent(models.Model):
    """
    Immutable audit log entry for an incident lifecycle stage change.
    Captures who did what and when.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    incident = models.ForeignKey(Incident, on_delete=models.CASCADE, related_name='timeline')

    stage = models.CharField(max_length=35, choices=IncidentStage.choices)
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    author = models.CharField(max_length=150, default='System')

    timestamp = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['timestamp']
        verbose_name = _('Timeline Event')
        verbose_name_plural = _('Timeline Events')

    def __str__(self):
        return f"[{self.incident.incident_number}] {self.timestamp:%H:%M} — {self.title}"


class CustomerReport(models.Model):
    """
    A report submitted by a customer (via the Android app or web).
    Reports are the raw input that feeds the incident correlation engine.

    Idempotency: a report from the same client_code within
    REPORT_IDEMPOTENCY_WINDOW_SECONDS is de-duplicated.
    """
    class ReportSource(models.TextChoices):
        ANDROID_APP = 'ANDROID', _('Android App')
        WEB_APP = 'WEB', _('Web App')
        PHONE = 'PHONE', _('Phone Call')
        SMS = 'SMS', _('SMS')
        OPERATOR = 'OPERATOR', _('Operator Manual')

    class ReportStatus(models.TextChoices):
        PENDING = 'PENDING', _('Pending Review')
        ACKNOWLEDGED = 'ACKNOWLEDGED', _('Acknowledged')
        LINKED = 'LINKED', _('Linked to Incident')
        CLOSED = 'CLOSED', _('Closed / Resolved')

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)

    # Stable idempotency key sent by the Android app
    idempotency_key = models.CharField(max_length=200, unique=True, db_index=True)

    customer = models.ForeignKey(
        'customers.Customer', on_delete=models.SET_NULL,
        null=True, blank=True, related_name='reports'
    )
    client_code = models.CharField(max_length=100, blank=True, db_index=True)

    source = models.CharField(max_length=20, choices=ReportSource.choices, default=ReportSource.ANDROID_APP)
    status = models.CharField(max_length=20, choices=ReportStatus.choices, default=ReportStatus.PENDING)

    # What the customer app detected
    is_online = models.BooleanField(default=False)
    fault_type = models.CharField(max_length=50, blank=True)
    connection_type = models.CharField(max_length=100, blank=True)
    latency_ms = models.IntegerField(default=0)
    signal_strength_pct = models.IntegerField(default=0)
    ip_address = models.CharField(max_length=50, blank=True)

    # Location at time of report
    latitude = models.FloatField(default=0.0)
    longitude = models.FloatField(default=0.0)

    # Linked to an incident (set by the correlation engine)
    incident = models.ForeignKey(
        Incident, on_delete=models.SET_NULL,
        null=True, blank=True, related_name='customer_reports'
    )

    customer_description = models.TextField(blank=True)
    reported_at = models.DateTimeField(default=timezone.now)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-reported_at']
        verbose_name = _('Customer Report')
        verbose_name_plural = _('Customer Reports')

    def __str__(self):
        return f"Report [{self.id}] from {self.client_code} — {self.fault_type} at {self.reported_at:%H:%M}"


class PushSubscription(models.Model):
    """Browser Web Push subscription owned by an NOC user."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        'accounts.User',
        on_delete=models.CASCADE,
        related_name='push_subscriptions',
    )
    endpoint = models.TextField(unique=True)
    p256dh = models.TextField()
    auth = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Push subscription — {self.user.email}"


class IncidentFollowUp(models.Model):
    """Admin follow-up workflow generated from a report or external channel."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    incident = models.ForeignKey(
        Incident,
        on_delete=models.CASCADE,
        related_name='followups',
    )
    channel = models.CharField(
        max_length=20,
        choices=(
            ('SMS', 'SMS'),
            ('WHATSAPP', 'WhatsApp'),
            ('PHONE', 'Appel'),
            ('APP', 'Application'),
            ('OTHER', 'Autre'),
        ),
        default='OTHER',
    )
    raw_update = models.TextField(blank=True)
    question = models.TextField(blank=True)
    answer = models.TextField(blank=True)
    ai_summary = models.TextField(blank=True)
    ai_confidence_score = models.FloatField(default=0.0)
    created_by = models.ForeignKey(
        'accounts.User',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='incident_followups',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)


class AICopilotAction(models.Model):
    """Audited, human-approved command proposed or executed by the NOC copilot."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        'accounts.User',
        on_delete=models.CASCADE,
        related_name='ai_copilot_actions',
    )
    incident = models.ForeignKey(
        Incident,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='ai_actions',
    )
    request_text = models.TextField()
    tool_name = models.CharField(max_length=50)
    tool_arguments = models.JSONField(default=dict)
    status = models.CharField(
        max_length=20,
        choices=(
            ('PROPOSED', 'Proposed'),
            ('APPROVED', 'Approved'),
            ('EXECUTED', 'Executed'),
            ('REJECTED', 'Rejected'),
            ('FAILED', 'Failed'),
        ),
        default='PROPOSED',
    )
    result = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
