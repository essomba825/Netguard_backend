from rest_framework import viewsets, generics
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated, AllowAny
from rest_framework import status
from django_filters.rest_framework import DjangoFilterBackend

from apps.accounts.models import UserRole
from .models import Customer, POPNode, CustomerProfile
from .serializers import CustomerSerializer, POPNodeSerializer, CustomerStatusSerializer


class IsAdminOrOperator(IsAuthenticated):
    def has_permission(self, request, view):
        return super().has_permission(request, view) and (
            request.user.role in [UserRole.ADMIN, UserRole.OPERATOR]
        )


class POPNodeViewSet(viewsets.ModelViewSet):
    """
    GET/POST /api/v1/customers/pop-nodes/
    GET/PATCH/DELETE /api/v1/customers/pop-nodes/{id}/
    """
    queryset = POPNode.objects.all().order_by('code')
    serializer_class = POPNodeSerializer
    permission_classes = [IsAuthenticated]

    def get_permissions(self):
        if self.action in ['create', 'update', 'partial_update', 'destroy']:
            return [IsAdminOrOperator()]
        return [IsAuthenticated()]


class CustomerViewSet(viewsets.ModelViewSet):
    """
    GET /api/v1/customers/          — list all customers (admin/operator)
    GET /api/v1/customers/{id}/     — customer detail
    """
    queryset = Customer.objects.select_related('pop_node', 'active_incident').all()
    serializer_class = CustomerSerializer
    permission_classes = [IsAuthenticated]
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ['status', 'pop_node', 'is_online']
    search_fields = ['account_number', 'full_name', 'phone_number']

    def get_permissions(self):
        if self.action in ['create', 'update', 'partial_update', 'destroy']:
            return [IsAdminOrOperator()]
        return [IsAuthenticated()]


class ClientStatusView(APIView):
    """
    GET /api/v1/clients/{code}/status/

    Called by the Android app to check the customer's current status.
    Uses client_code (Android app identifier) to look up the Customer.
    """
    permission_classes = [AllowAny]  # Android app may not yet have a token
    authentication_classes = []  # Public endpoint, no JWT interference

    def get(self, request, code):
        try:
            profile = CustomerProfile.objects.select_related(
                'customer', 'customer__active_incident',
                'user', 'user__customer_account'
            ).get(client_code=code.upper())
        except CustomerProfile.DoesNotExist:
            return Response(
                {'status': 'not_found', 'message': 'Client not registered.'},
                status=status.HTTP_404_NOT_FOUND
            )

        # Resolve customer: prefer direct FK, fallback to user's customer_account
        customer = profile.customer
        if not customer and profile.user:
            customer = getattr(profile.user, 'customer_account', None)

        if not customer:
            return Response({
                'status': 'ok',
                'message': 'Registered but not yet linked to a customer account.',
                'client_code': code,
                'is_active': True,
            })

        return Response(CustomerStatusSerializer(customer).data)
