from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework import status
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenRefreshView
from django.conf import settings
from django.db import transaction
import requests
import logging

from .models import User, UserRole

logger = logging.getLogger(__name__)
from .serializers import (
    RegisterCustomerSerializer, LoginSerializer,
    UserSerializer, TokenResponseSerializer
)


class RegisterCustomerView(APIView):
    """
    POST /api/v1/auth/register-customer/

    Called by the Android app when a user registers for the first time.
    Accepts the client_code from the Android app as a stable identifier.
    If the client_code already exists, returns the existing account (idempotent).
    """
    permission_classes = [AllowAny]
    # Allow legacy anonymous registration while accepting a JWT after Google login.
    def post(self, request):
        serializer = RegisterCustomerSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        data = serializer.validated_data
        client_code = data['client_code']

        # Check if customer with this client_code already exists
        # We store client_code in the username/extra field via the Customer profile
        from apps.customers.models import CustomerProfile
        existing = CustomerProfile.objects.filter(client_code=client_code).first()

        if existing:
            user = existing.user
            if request.user.is_authenticated and user != request.user:
                return Response(
                    {'detail': 'This client code is already linked to another account.'},
                    status=status.HTTP_409_CONFLICT
                )
            refresh = RefreshToken.for_user(user)
            return Response({
                'status': 'ok',
                'message': 'Client already registered.',
                'client_code': client_code,
                'is_active': user.is_active,
                'access': str(refresh.access_token),
                'refresh': str(refresh),
            }, status=status.HTTP_200_OK)

        # Reuse the verified Google identity already present in Django, regardless
        # of its current role. Keep existing staff roles and identity fields intact.
        user = request.user if request.user.is_authenticated else None
        email = user.email if user else f"{client_code.lower()}@netguard.local"
        if user is None:
            user = User.objects.create_user(
                email=email,
                password=data['phone'],
                full_name=data['client_name'],
                role=UserRole.CUSTOMER,
                phone_number=data['phone'],
                region=f"{data['city']}, {data['neighborhood']}"
            )
        elif user.role == UserRole.CUSTOMER:
            user.full_name = data['client_name']
            user.phone_number = data['phone']
            user.region = f"{data['city']}, {data['neighborhood']}"
            user.save(update_fields=['full_name', 'phone_number', 'region', 'updated_at'])

        # Create the NOC-visible Customer record (required for telemetry heartbeats)
        import uuid as _uuid
        from apps.customers.models import Customer
        customer = Customer.objects.create(
            user=user,
            account_number=client_code,
            full_name=data['client_name'],
            phone_number=data['phone'],
            email=email,
            address=f"{data['neighborhood']}, {data['city']}",
            latitude=data['latitude'],
            longitude=data['longitude'],
            cpe_serial_number=f"CPE-{client_code}",
            cpe_model=data.get('device_model', 'Android App'),
            status=Customer.VisualStatus.HEALTHY,
            is_online=True,
        )

        # Create CustomerProfile linked to both user and customer
        CustomerProfile.objects.create(
            user=user,
            customer=customer,
            client_code=client_code,
            city=data['city'],
            neighborhood=data['neighborhood'],
            latitude=data['latitude'],
            longitude=data['longitude'],
            device_model=data.get('device_model', 'Android App'),
            monitored_wifi_ssids=','.join(data.get('monitored_wifi_ssids', []))
        )

        # First subscription invoice. Missing plan pricing must never block signup.
        try:
            from apps.payments.services import create_initial_invoice
            create_initial_invoice(customer)
        except Exception:
            logger.exception('Unable to create initial invoice for %s', client_code)

        refresh = RefreshToken.for_user(user)
        return Response({
            'status': 'created',
            'message': f'Client {client_code} registered successfully.',
            'client_code': client_code,
            'is_active': True,
            'access': str(refresh.access_token),
            'refresh': str(refresh),
        }, status=status.HTTP_201_CREATED)


class GoogleLoginView(APIView):
    """Exchange a Firebase ID token for NetGuard's Django JWT session."""
    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        id_token = request.data.get('id_token')
        if not isinstance(id_token, str) or not id_token.strip():
            return Response({'detail': 'id_token is required.'}, status=status.HTTP_400_BAD_REQUEST)
        if not settings.FIREBASE_WEB_API_KEY:
            return Response({'detail': 'Google authentication is not configured on this backend.'}, status=status.HTTP_503_SERVICE_UNAVAILABLE)

        try:
            verification = requests.post(
                f'https://identitytoolkit.googleapis.com/v1/accounts:lookup?key={settings.FIREBASE_WEB_API_KEY}',
                json={'idToken': id_token.strip()}, timeout=8
            )
            verification.raise_for_status()
            payload = verification.json()
            firebase_user = (payload.get('users') or [])[0]
        except (requests.RequestException, ValueError, IndexError, KeyError):
            return Response({'detail': 'The Google/Firebase credential is invalid or expired.'}, status=status.HTTP_401_UNAUTHORIZED)

        provider_ids = {item.get('providerId') for item in firebase_user.get('providerUserInfo', [])}
        email = (firebase_user.get('email') or '').strip().lower()
        if 'google.com' not in provider_ids or not firebase_user.get('emailVerified') or not email:
            return Response({'detail': 'A verified Google account is required.'}, status=status.HTTP_403_FORBIDDEN)

        display_name = (firebase_user.get('displayName') or email.split('@')[0]).strip()[:200]
        with transaction.atomic():
            user = User.objects.filter(email__iexact=email).first()
            if user is None:
                user = User.objects.create_user(email=email, password=None, full_name=display_name, role=UserRole.CUSTOMER)
            elif user.role == UserRole.CUSTOMER and user.full_name != display_name:
                user.full_name = display_name
                user.save(update_fields=['full_name', 'updated_at'])

        refresh = RefreshToken.for_user(user)
        profile = getattr(user, 'customer_profile', None)
        return Response({
            'access': str(refresh.access_token),
            'refresh': str(refresh),
            'user': UserSerializer(user).data,
            'client_code': profile.client_code if profile else None,
            'profile_complete': profile is not None,
        }, status=status.HTTP_200_OK)


class LoginView(APIView):
    """
    POST /api/v1/auth/login/

    Email + password login for staff web apps and Android gateway provisioning.
    Returns JWT access + refresh tokens and user profile.
    """
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        user = serializer.validated_data['user']
        refresh = RefreshToken.for_user(user)

        return Response({
            'access': str(refresh.access_token),
            'refresh': str(refresh),
            'user': UserSerializer(user).data,
        })


class MeView(APIView):
    """
    GET /api/v1/auth/me/

    Returns the currently authenticated user's profile.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(UserSerializer(request.user).data)

    def patch(self, request):
        serializer = UserSerializer(request.user, data=request.data, partial=True)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
