from rest_framework import serializers
from .models import Invoice, Payment, SubscriptionPlan


class SubscriptionPlanSerializer(serializers.ModelSerializer):
    class Meta:
        model = SubscriptionPlan
        fields = ['id', 'code', 'name', 'monthly_price_fcfa', 'is_active', 'updated_at']


class PaymentSerializer(serializers.ModelSerializer):
    status_label = serializers.CharField(source='get_status_display', read_only=True)
    operator_label = serializers.CharField(source='get_operator_display', read_only=True)
    invoice_number = serializers.CharField(source='invoice.invoice_number', read_only=True)
    customer_name = serializers.CharField(source='customer.full_name', read_only=True)
    ussd_code = serializers.CharField(read_only=True)

    class Meta:
        model = Payment
        fields = [
            'id', 'reference', 'invoice', 'invoice_number', 'customer',
            'customer_name', 'amount_fcfa', 'phone_number', 'operator',
            'operator_label', 'status', 'status_label', 'transaction_id',
            'note', 'ussd_code', 'confirmed_at', 'created_at',
        ]
        read_only_fields = [
            'id', 'reference', 'customer', 'status', 'confirmed_at', 'created_at'
        ]


class InvoiceSerializer(serializers.ModelSerializer):
    amount_fcfa = serializers.IntegerField(required=False, min_value=1)
    customer_name = serializers.CharField(source='customer.full_name', read_only=True)
    account_number = serializers.CharField(source='customer.account_number', read_only=True)
    plan_name = serializers.CharField(source='plan.name', read_only=True, default='')
    status_label = serializers.CharField(source='get_status_display', read_only=True)
    confirmed_amount = serializers.IntegerField(read_only=True)
    remaining_amount = serializers.IntegerField(read_only=True)
    days_to_due = serializers.IntegerField(read_only=True)
    is_overdue = serializers.BooleanField(read_only=True)
    reminder_message = serializers.CharField(read_only=True)

    class Meta:
        model = Invoice
        fields = [
            'id', 'invoice_number', 'customer', 'customer_name', 'account_number',
            'plan', 'plan_name', 'period_label', 'is_recurring', 'recurrence_key',
            'amount_fcfa', 'confirmed_amount', 'remaining_amount', 'due_date',
            'days_to_due', 'is_overdue',
            'reminder_message', 'status', 'status_label', 'paid_at', 'created_at',
        ]
        read_only_fields = [
            'id', 'invoice_number', 'status', 'paid_at', 'created_at',
            'is_recurring', 'recurrence_key',
        ]

    def validate(self, attrs):
        plan = attrs.get('plan', getattr(self.instance, 'plan', None))
        customer = attrs.get('customer', getattr(self.instance, 'customer', None))
        amount = attrs.get('amount_fcfa', getattr(self.instance, 'amount_fcfa', None))

        if self.instance is None and plan is None and customer is not None:
            plan = SubscriptionPlan.objects.filter(code=customer.plan_type).first()
            attrs['plan'] = plan
        if not amount and plan is not None:
            amount = plan.monthly_price_fcfa
            attrs['amount_fcfa'] = amount
        if not amount or amount <= 0:
            raise serializers.ValidationError({
                'amount_fcfa': 'Le montant de la facture doit être supérieur à zéro.'
            })
        return attrs


class CreateClientPaymentSerializer(serializers.Serializer):
    invoice_id = serializers.UUIDField()
    amount_fcfa = serializers.IntegerField(min_value=1)
    phone_number = serializers.CharField(max_length=24)
    operator = serializers.ChoiceField(choices=Payment.Operator.choices)

    def validate_phone_number(self, value):
        digits = ''.join(character for character in value if character.isdigit())
        national = digits[3:] if digits.startswith('237') and len(digits) == 12 else digits
        if len(national) != 9 or not national.startswith('6'):
            raise serializers.ValidationError('Utilisez un numéro mobile camerounais valide.')
        return value.strip()
