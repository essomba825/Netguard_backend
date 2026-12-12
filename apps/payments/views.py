from datetime import date

from django.db import transaction
from django.utils import timezone
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import UserRole
from apps.customers.models import CustomerProfile
from .models import Invoice, Payment, SubscriptionPlan
from .services import generate_monthly_invoices
from .serializers import (
    CreateClientPaymentSerializer,
    InvoiceSerializer,
    PaymentSerializer,
    SubscriptionPlanSerializer,
)


class IsAdminOrOperator(IsAuthenticated):
    def has_permission(self, request, view):
        return super().has_permission(request, view) and (
            request.user.role in [UserRole.ADMIN, UserRole.OPERATOR]
        )


class StaffWriteViewSet(viewsets.ModelViewSet):
    def get_permissions(self):
        if self.action in ['list', 'retrieve']:
            return [IsAuthenticated()]
        return [IsAdminOrOperator()]


class SubscriptionPlanViewSet(StaffWriteViewSet):
    queryset = SubscriptionPlan.objects.all()
    serializer_class = SubscriptionPlanSerializer


class InvoiceViewSet(StaffWriteViewSet):
    queryset = Invoice.objects.select_related('customer', 'plan').prefetch_related('payments')
    serializer_class = InvoiceSerializer
    filterset_fields = ['status', 'customer', 'plan']
    search_fields = ['invoice_number', 'customer__full_name', 'customer__account_number']

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

    @action(detail=False, methods=['post'], url_path='generate-monthly')
    def generate_monthly(self, request):
        created_customers = generate_monthly_invoices()
        return Response({
            'created': len(created_customers),
            'customers': [customer.account_number for customer in created_customers],
        })


class PaymentViewSet(StaffWriteViewSet):
    queryset = Payment.objects.select_related('invoice', 'customer', 'confirmed_by')
    serializer_class = PaymentSerializer
    filterset_fields = ['status', 'operator', 'customer', 'invoice']
    search_fields = ['reference', 'transaction_id', 'phone_number', 'customer__full_name']

    @action(detail=True, methods=['post'])
    def confirm(self, request, pk=None):
        with transaction.atomic():
            payment = Payment.objects.select_for_update().select_related('invoice').get(pk=pk)
            if payment.status == Payment.Status.CONFIRMED:
                return Response(
                    {'detail': 'Ce paiement est déjà confirmé.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            payment.status = Payment.Status.CONFIRMED
            payment.transaction_id = request.data.get('transaction_id', payment.transaction_id)
            payment.note = request.data.get('note', payment.note)
            payment.confirmed_by = request.user
            payment.confirmed_at = timezone.now()
            payment.save()
            payment.invoice.refresh_status()
        return Response(PaymentSerializer(payment).data)

    @action(detail=True, methods=['post'])
    def reject(self, request, pk=None):
        with transaction.atomic():
            payment = Payment.objects.select_for_update().select_related('invoice').get(pk=pk)
            if payment.status == Payment.Status.CONFIRMED:
                return Response(
                    {'detail': 'Un paiement confirmé ne peut pas être rejeté.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            payment.status = Payment.Status.REJECTED
            payment.note = request.data.get('note', payment.note)
            payment.confirmed_by = request.user
            payment.confirmed_at = timezone.now()
            payment.save()
            payment.invoice.refresh_status()
        return Response(PaymentSerializer(payment).data)


def customer_for_client_code(code):
    profile = CustomerProfile.objects.select_related('customer', 'user').filter(
        client_code=code.upper()
    ).first()
    return profile.customer if profile else None


class ClientBillingView(APIView):
    """Invoices and payment history available to the Android customer app."""
    permission_classes = []
    authentication_classes = []

    def get(self, request, code):
        customer = customer_for_client_code(code)
        if customer is None:
            return Response({'client_code': code.upper(), 'invoices': [], 'payments': []})

        invoices = Invoice.objects.filter(customer=customer).exclude(
            status=Invoice.Status.CANCELLED
        ).select_related('plan').prefetch_related('payments')[:12]
        payments = Payment.objects.filter(customer=customer).select_related('invoice')[:30]
        return Response({
            'client_code': code.upper(),
            'invoices': InvoiceSerializer(invoices, many=True).data,
            'payments': PaymentSerializer(payments, many=True).data,
        })


class ClientPaymentCreateView(APIView):
    """Registers a payment intention; staff must confirm the actual transaction."""
    permission_classes = []
    authentication_classes = []

    def post(self, request, code):
        customer = customer_for_client_code(code)
        if customer is None:
            return Response(
                {'detail': 'Client introuvable.'}, status=status.HTTP_404_NOT_FOUND
            )

        serializer = CreateClientPaymentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        try:
            invoice = Invoice.objects.get(pk=data['invoice_id'], customer=customer)
        except Invoice.DoesNotExist:
            return Response(
                {'detail': 'Facture introuvable pour ce client.'},
                status=status.HTTP_404_NOT_FOUND,
            )

        if invoice.status in (Invoice.Status.PAID, Invoice.Status.CANCELLED):
            return Response(
                {'detail': 'Cette facture est déjà clôturée.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if data['amount_fcfa'] > invoice.remaining_amount:
            return Response(
                {'detail': f"Le montant dépasse le reste à payer ({invoice.remaining_amount} FCFA)."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        pending_today = Payment.objects.filter(
            customer=customer,
            status=Payment.Status.PENDING,
            created_at__date=date.today(),
        ).count()
        if pending_today >= 3:
            return Response(
                {'detail': 'Trois demandes de paiement sont déjà en vérification aujourd’hui.'},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )

        with transaction.atomic():
            payment = Payment.objects.create(
                invoice=invoice,
                customer=customer,
                amount_fcfa=data['amount_fcfa'],
                phone_number=data['phone_number'],
                operator=data['operator'],
            )
            invoice.refresh_status()

        return Response(PaymentSerializer(payment).data, status=status.HTTP_201_CREATED)
