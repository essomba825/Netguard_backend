"""
NetGuard — Telemetry App Models
"""
from django.db import models
from django.utils import timezone
import uuid


class TelemetryLog(models.Model):
    """
    Continuous telemetry snapshots for network analytics & trend tracking.
    Stores historical heartbeats from customers.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    customer = models.ForeignKey(
        'customers.Customer',
        on_delete=models.CASCADE,
        related_name='telemetry_logs'
    )
    client_code = models.CharField(max_length=100, db_index=True)

    is_online = models.BooleanField(default=True)
    fault_type = models.CharField(max_length=50, blank=True)
    connection_type = models.CharField(max_length=100, blank=True)
    latency_ms = models.IntegerField(default=0)
    probe_failure_pct = models.FloatField(null=True, blank=True)
    signal_strength_pct = models.IntegerField(default=0)
    ip_address = models.CharField(max_length=50, blank=True)

    timestamp = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['-timestamp']
        verbose_name = 'Telemetry Log'
        verbose_name_plural = 'Telemetry Logs'

    def __str__(self):
        return f"{self.client_code} telemetry at {self.timestamp:%Y-%m-%d %H:%M:%S}"
