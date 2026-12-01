"""
NetGuard — Customers App Models
Covers: POPNode (network infrastructure), Customer (subscriber account), CustomerProfile (Android app registration data)
"""
from django.db import models
from django.utils.translation import gettext_lazy as _
import uuid


class POPNode(models.Model):
    """
    Point of Presence (POP) / Central Office / OLT node.
    This is the network infrastructure element to which customers are attached.
    Multiple customers on the same POPNode can be correlated into a collective incident.
    """
    class NodeType(models.TextChoices):
        CORE_DATACENTER = 'CORE', _('Core Datacenter')
        CENTRAL_OFFICE = 'CO', _('Central Office')
        OLT_SUBSTATION = 'OLT', _('OLT Substation')
        FIBER_DISTRIBUTION_HUB = 'FDH', _('Fiber Distribution Hub')
        TOWER_CELL_SITE = 'TOWER', _('Cell Site / Tower')

    class NodeStatus(models.TextChoices):
        OPERATIONAL = 'OPERATIONAL', _('Operational')
        DEGRADED = 'DEGRADED', _('Degraded')
        CRITICAL = 'CRITICAL', _('Critical Outage')
        MAINTENANCE = 'MAINTENANCE', _('Scheduled Maintenance')

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=150)
    code = models.CharField(max_length=50, unique=True)
    node_type = models.CharField(max_length=10, choices=NodeType.choices, default=NodeType.OLT_SUBSTATION)
    status = models.CharField(max_length=20, choices=NodeStatus.choices, default=NodeStatus.OPERATIONAL)

    capacity_gbps = models.DecimalField(max_digits=8, decimal_places=2, default=10.0)
    connected_subscribers_count = models.IntegerField(default=0)

    latitude = models.FloatField(default=0.0)
    longitude = models.FloatField(default=0.0)
    address = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['code']
        verbose_name = _('POP Node')
        verbose_name_plural = _('POP Nodes')

    def __str__(self):
        return f"{self.code} — {self.name} [{self.get_status_display()}]"


class Customer(models.Model):
    """
    ISP subscriber account.
    Linked to a User account and a POPNode.
    """
    class VisualStatus(models.TextChoices):
        HEALTHY = 'healthy', _('🟢 Healthy')
        WARNING = 'warning', _('🟡 Warning')
        POSSIBLE_ISSUE = 'possible_issue', _('🟠 Possible Issue')
        CONFIRMED_INCIDENT = 'confirmed_incident', _('🔴 Confirmed Incident')

    class PlanType(models.TextChoices):
        FIBER_100M = 'FIBER_100', _('Fibre 100 Mbps')
        FIBER_500M = 'FIBER_500', _('Fibre 500 Mbps')
        FIBER_1G = 'FIBER_1G', _('Fibre 1 Gbps Ultra')
        ENTERPRISE = 'ENTERPRISE', _('Entreprise Fibre Dédiée')

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)

    # Link to auth user (nullable: customers can exist before self-registration)
    user = models.OneToOneField(
        'accounts.User',
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='customer_account'
    )

    account_number = models.CharField(max_length=50, unique=True)
    full_name = models.CharField(max_length=200)
    phone_number = models.CharField(max_length=30)
    email = models.EmailField(blank=True)
    address = models.TextField()

    pop_node = models.ForeignKey(
        POPNode, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='customers'
    )

    cpe_serial_number = models.CharField(
        max_length=100, unique=True,
        help_text=_('ONT / Modem Serial Number')
    )
    cpe_model = models.CharField(max_length=100, default='Huawei HG8245H / Nokia G-140W-C')

    plan_type = models.CharField(max_length=30, choices=PlanType.choices, default=PlanType.FIBER_500M)
    status = models.CharField(max_length=25, choices=VisualStatus.choices, default=VisualStatus.HEALTHY)

    latitude = models.FloatField(default=0.0)
    longitude = models.FloatField(default=0.0)

    # Live telemetry values (updated by heartbeat)
    last_ping_ms = models.FloatField(default=12.5)
    last_optical_power_dbm = models.FloatField(default=-19.5)
    packet_loss_percentage = models.FloatField(default=0.0)
    is_online = models.BooleanField(default=True)
    last_seen_at = models.DateTimeField(null=True, blank=True)

    # Active incident reference (set when customer is affected by an incident)
    active_incident = models.ForeignKey(
        'incidents.Incident',
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='directly_affected_customers'
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['account_number']
        verbose_name = _('Customer')
        verbose_name_plural = _('Customers')

    def __str__(self):
        return f"{self.account_number} — {self.full_name} [{self.get_status_display()}]"


class CustomerProfile(models.Model):
    """
    Extended profile created when a customer registers via the Android app.
    Stores mobile-app-specific data (client_code, device, WiFi SSIDs).
    """
    user = models.OneToOneField(
        'accounts.User',
        on_delete=models.CASCADE,
        related_name='customer_profile'
    )
    customer = models.OneToOneField(
        Customer,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='android_profile'
    )

    # Stable identifier generated by the Android app
    client_code = models.CharField(max_length=100, unique=True, db_index=True)

    city = models.CharField(max_length=100)
    neighborhood = models.CharField(max_length=100)
    latitude = models.FloatField(default=0.0)
    longitude = models.FloatField(default=0.0)

    device_model = models.CharField(max_length=200, blank=True)
    monitored_wifi_ssids = models.TextField(
        blank=True,
        help_text=_('Comma-separated list of monitored WiFi SSIDs')
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Profile [{self.client_code}] — {self.user.full_name}"
