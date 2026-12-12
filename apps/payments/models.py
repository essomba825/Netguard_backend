"""NetGuard billing: Internet invoices and manually verified Mobile Money payments."""
import secrets
import uuid
from datetime import date

from django.conf import settings
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _


def invoice_reference():
    return f"NG-INV-{secrets.token_hex(4).upper()}"


def payment_reference():
    return f"NG-PAY-{secrets.token_hex(4).upper()}"


class SubscriptionPlan(models.Model):
    """Monthly price managed by the NOC for each commercial offer."""
    code = models.CharField(max_length=30, unique=True)
    name = models.CharField(max_length=120)
    monthly_price_fcfa = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['monthly_price_fcfa', 'name']
        verbose_name = _('Subscription plan')
        verbose_name_plural = _('Subscription plans')

    def __str__(self):
        return f"{self.name} — {self.monthly_price_fcfa} FCFA/mois"


class Invoice(models.Model):
    class Status(models.TextChoices):
        OPEN = 'OPEN', _('À payer')
        PENDING = 'PENDING', _('Vérification en cours')
        PAID = 'PAID', _('Payée')
        CANCELLED = 'CANCELLED', _('Annulée')

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    customer = models.ForeignKey(
        'customers.Customer', on_delete=models.CASCADE, related_name='invoices'
    )
    plan = models.ForeignKey(
        SubscriptionPlan,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='invoices',
    )
    invoice_number = models.CharField(
        max_length=30, unique=True, default=invoice_reference
    )
    period_label = models.CharField(max_length=120, default='Abonnement Internet')
    is_recurring = models.BooleanField(default=False)
    recurrence_key = models.CharField(
        max_length=7,
        null=True,
        blank=True,
        default=None,
        help_text='Mois de facturation récurrente au format AAAA-MM.',
    )
    amount_fcfa = models.PositiveIntegerField()
    due_date = models.DateField()
    status = models.CharField(
        max_length=12, choices=Status.choices, default=Status.OPEN
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='created_invoices',
    )
    paid_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-due_date', '-created_at']
        constraints = [
            models.UniqueConstraint(
                fields=['customer', 'recurrence_key'],
                name='unique_recurring_invoice_per_customer_month',
            )
        ]
        verbose_name = _('Invoice')
        verbose_name_plural = _('Invoices')

    def __str__(self):
        return f"{self.invoice_number} — {self.customer.full_name} ({self.amount_fcfa} FCFA)"

    @property
    def confirmed_amount(self):
        return sum(
            payment.amount_fcfa
            for payment in self.payments.filter(status=Payment.Status.CONFIRMED)
        )

    @property
    def remaining_amount(self):
        return max(0, self.amount_fcfa - self.confirmed_amount)

    @property
    def days_to_due(self):
        return (self.due_date - date.today()).days

    @property
    def is_overdue(self):
        return self.status != self.Status.PAID and self.days_to_due < 0

    @property
    def reminder_message(self):
        if self.status in (self.Status.PAID, self.Status.CANCELLED):
            return ''
        days = self.days_to_due
        if days < 0:
            return (
                f"Facture {self.invoice_number} en retard de {-days} jour(s) : "
                f"{self.remaining_amount} FCFA à régulariser."
            )
        if days == 0:
            return (
                f"Facture {self.invoice_number} : {self.remaining_amount} FCFA "
                "à régler aujourd'hui."
            )
        if days <= 3:
            return (
                f"Facture {self.invoice_number} : {self.remaining_amount} FCFA "
                f"à régler avant le {self.due_date.strftime('%d/%m/%Y')}."
            )
        return ''

    def refresh_status(self):
        if self.status == self.Status.CANCELLED:
            return
        if self.remaining_amount == 0:
            self.status = self.Status.PAID
            self.paid_at = self.paid_at or timezone.now()
        elif self.payments.filter(status=Payment.Status.PENDING).exists():
            self.status = self.Status.PENDING
            self.paid_at = None
        else:
            self.status = self.Status.OPEN
            self.paid_at = None
        self.save(update_fields=['status', 'paid_at', 'updated_at'])


class Payment(models.Model):
    class Operator(models.TextChoices):
        MTN = 'MTN', _('MTN Mobile Money')
        ORANGE = 'ORANGE', _('Orange Money')

    class Status(models.TextChoices):
        PENDING = 'PENDING', _('En vérification')
        CONFIRMED = 'CONFIRMED', _('Confirmé')
        REJECTED = 'REJECTED', _('Rejeté')

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    invoice = models.ForeignKey(
        Invoice, on_delete=models.CASCADE, related_name='payments'
    )
    customer = models.ForeignKey(
        'customers.Customer', on_delete=models.CASCADE, related_name='payments'
    )
    reference = models.CharField(
        max_length=30, unique=True, default=payment_reference
    )
    amount_fcfa = models.PositiveIntegerField()
    phone_number = models.CharField(max_length=24)
    operator = models.CharField(max_length=10, choices=Operator.choices)
    status = models.CharField(
        max_length=12, choices=Status.choices, default=Status.PENDING
    )
    transaction_id = models.CharField(max_length=100, blank=True)
    note = models.TextField(blank=True)
    confirmed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='confirmed_payments',
    )
    confirmed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = _('Payment')
        verbose_name_plural = _('Payments')

    def __str__(self):
        return f"{self.reference} — {self.amount_fcfa} FCFA ({self.status})"

    @property
    def ussd_code(self):
        if self.operator == self.Operator.MTN:
            merchant = settings.NETGUARD_MTN_MERCHANT_CODE
            return f"*126*4*{merchant}*{self.amount_fcfa}#" if merchant else ''
        merchant = settings.NETGUARD_ORANGE_MERCHANT_CODE
        return f"#150*47*{merchant}*{self.amount_fcfa}#" if merchant else ''
