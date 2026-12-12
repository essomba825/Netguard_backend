from django.contrib import admin
from .models import Invoice, Payment, SubscriptionPlan


@admin.register(SubscriptionPlan)
class SubscriptionPlanAdmin(admin.ModelAdmin):
    list_display = ('name', 'code', 'monthly_price_fcfa', 'is_active', 'updated_at')
    list_editable = ('monthly_price_fcfa', 'is_active')
    search_fields = ('name', 'code')


@admin.register(Invoice)
class InvoiceAdmin(admin.ModelAdmin):
    list_display = (
        'invoice_number', 'customer', 'plan', 'period_label', 'amount_fcfa',
        'remaining_amount', 'due_date', 'status', 'is_recurring', 'created_at',
    )
    list_filter = ('status', 'plan', 'due_date')
    search_fields = ('invoice_number', 'customer__full_name', 'customer__account_number')
    raw_id_fields = ('customer', 'created_by')
    readonly_fields = ('invoice_number', 'paid_at', 'created_at', 'updated_at')


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = (
        'reference', 'customer', 'invoice', 'amount_fcfa', 'operator',
        'phone_number', 'status', 'transaction_id', 'created_at',
    )
    list_filter = ('status', 'operator', 'created_at')
    search_fields = ('reference', 'transaction_id', 'phone_number', 'customer__full_name')
    raw_id_fields = ('customer', 'invoice', 'confirmed_by')
    readonly_fields = ('reference', 'created_at', 'updated_at')
