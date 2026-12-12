"""Recurring Internet subscription invoices."""
import calendar
from datetime import date

from apps.customers.models import Customer
from .models import Invoice, SubscriptionPlan

MONTHS_FR = [
    'Janvier', 'Février', 'Mars', 'Avril', 'Mai', 'Juin',
    'Juillet', 'Août', 'Septembre', 'Octobre', 'Novembre', 'Décembre',
]


def plan_for_customer(customer):
    return SubscriptionPlan.objects.filter(
        code=customer.plan_type,
        is_active=True,
        monthly_price_fcfa__gt=0,
    ).first()


def create_monthly_invoice(customer, year, month, due_immediately=False):
    """Creates one recurring invoice per customer and month, never a duplicate."""
    plan = plan_for_customer(customer)
    if plan is None:
        return None, False

    recurrence_key = f'{year}-{month:02d}'
    registration_day = customer.created_at.day if customer.created_at else 1
    due_day = min(registration_day, calendar.monthrange(year, month)[1])
    due_date = date.today() if due_immediately else date(year, month, due_day)

    invoice, created = Invoice.objects.get_or_create(
        customer=customer,
        recurrence_key=recurrence_key,
        defaults={
            'plan': plan,
            'period_label': f'Abonnement {MONTHS_FR[month - 1]} {year}',
            'amount_fcfa': plan.monthly_price_fcfa,
            'due_date': due_date,
            'is_recurring': True,
        },
    )
    return invoice, created


def create_initial_invoice(customer):
    today = date.today()
    return create_monthly_invoice(
        customer,
        today.year,
        today.month,
        due_immediately=True,
    )


def generate_monthly_invoices(today=None):
    """Generates the current month's invoices for every configured subscriber."""
    today = today or date.today()
    created_invoices = []
    for customer in Customer.objects.all().iterator():
        _, created = create_monthly_invoice(customer, today.year, today.month)
        if created:
            created_invoices.append(customer)
    return created_invoices
