"""
NetGuard — Technicians App Models
Covers: TechnicianProfile, Assignment (dispatching), Intervention (field work details)
"""
from django.db import models
from django.utils.translation import gettext_lazy as _
from django.utils import timezone
import uuid


class TechnicianStatus(models.TextChoices):
    AVAILABLE = 'available', _('Disponible')
    ASSIGNED = 'assigned', _('Assigné')
    TRAVELING = 'traveling', _('En Route')
    ON_SITE = 'on_site', _('Sur Site')
    BUSY = 'busy', _('Occupé')
    OFFLINE = 'offline', _('Hors Ligne')


class TechnicianProfile(models.Model):
    """
    Field technician profile. Linked to a User account with TECHNICIAN role.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.OneToOneField(
        'accounts.User', on_delete=models.CASCADE,
        related_name='technician_profile'
    )

    status = models.CharField(max_length=20, choices=TechnicianStatus.choices, default=TechnicianStatus.AVAILABLE)
    assigned_vehicle = models.CharField(max_length=100, blank=True)
    skills = models.JSONField(default=list, help_text=_('e.g. ["Fiber Splicing", "OTDR", "OLT Config"]'))
    assigned_region = models.CharField(max_length=100, blank=True)

    current_latitude = models.FloatField(default=0.0)
    current_longitude = models.FloatField(default=0.0)
    location_accuracy = models.FloatField(null=True, blank=True)
    location_updated_at = models.DateTimeField(null=True, blank=True)

    completed_interventions_count = models.IntegerField(default=0)

    # Active incident reference (denormalized for fast dispatch display)
    active_incident = models.ForeignKey(
        'incidents.Incident', on_delete=models.SET_NULL,
        null=True, blank=True, related_name='active_technicians'
    )
    active_incident_number = models.CharField(max_length=30, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = _('Technician Profile')
        verbose_name_plural = _('Technician Profiles')

    def __str__(self):
        return f"{self.user.full_name} [{self.get_status_display()}]"


class Assignment(models.Model):
    """
    Assignment record: links a technician to an incident.
    Represents the NOC decision to dispatch a technician.
    """
    class AssignmentStatus(models.TextChoices):
        DISPATCHED = 'DISPATCHED', _('Dispatché')
        ACCEPTED = 'ACCEPTED', _('Accepté par le Technicien')
        REJECTED = 'REJECTED', _('Rejeté par le Technicien')
        EN_ROUTE = 'EN_ROUTE', _('En Route')
        ON_SITE = 'ON_SITE', _('Sur Site')
        IN_PROGRESS = 'IN_PROGRESS', _('Intervention en Cours')
        COMPLETED = 'COMPLETED', _('Terminé')
        CANCELLED = 'CANCELLED', _('Annulé')

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    incident = models.ForeignKey(
        'incidents.Incident', on_delete=models.CASCADE,
        related_name='assignments'
    )
    technician = models.ForeignKey(
        TechnicianProfile, on_delete=models.CASCADE,
        related_name='assignments'
    )

    status = models.CharField(
        max_length=20, choices=AssignmentStatus.choices,
        default=AssignmentStatus.DISPATCHED
    )

    dispatch_notes = models.TextField(blank=True)
    technician_notes = models.TextField(blank=True)
    resolution_notes = models.TextField(blank=True)

    # Fibre/OTDR diagnostic data from field (technician app data)
    field_diagnostic_data = models.JSONField(default=dict, blank=True)

    estimated_arrival = models.DateTimeField(null=True, blank=True)
    accepted_at = models.DateTimeField(null=True, blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = _('Assignment')
        verbose_name_plural = _('Assignments')

    def __str__(self):
        return (
            f"Assignment {self.id}: {self.technician.user.full_name} → "
            f"{self.incident.incident_number} [{self.get_status_display()}]"
        )
