from rest_framework import viewsets, status
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated, IsAdminUser, AllowAny
from django.db.models import Q
from django.utils import timezone
from django_filters.rest_framework import DjangoFilterBackend
import hashlib
import time

from apps.accounts.models import UserRole
from apps.incidents.models import Incident, CustomerReport
from apps.incidents.correlation import correlate_report
from apps.customers.models import Customer, CustomerProfile
from .models import (
    NotificationLog, GatewayDevice, InboundSMSLog, GatewaySentSMSLog,
    DeliveryStatus, Announcement,
)
from .serializers import (
    NotificationLogSerializer, SendBroadcastSerializer,
    GatewayDeviceSerializer, GatewayRegisterSerializer,
    InboundSMSSerializer, GatewaySentSMSSerializer, GatewaySentSMSLogSerializer,
    OutboundSMSPendingSerializer,
    OutboundStatusUpdateSerializer,
    AnnouncementSerializer, ClientAnnouncementSerializer,
)
from .adapters import CommunicationGateway


def get_authenticated_gateway(request):
    """
    Helper function to validate Gateway token from headers:
    - X-Gateway-Token: <token>
    - Authorization: Bearer <token>
    """
    token = request.headers.get('X-Gateway-Token')
    if not token:
        auth_header = request.headers.get('Authorization', '')
        if auth_header.startswith('Bearer '):
            token = auth_header.split(' ')[1]

    if not token:
        return None

    try:
        device = GatewayDevice.objects.get(api_token=token, is_active=True)
        device.last_seen_at = timezone.now()
        device.save(update_fields=['last_seen_at'])
        return device
    except GatewayDevice.DoesNotExist:
        return None


class NotificationHistoryViewSet(viewsets.ReadOnlyModelViewSet):
    """
    GET /api/v1/communications/history/
    Retrieve previous communications log.
    """
    queryset = NotificationLog.objects.select_related('incident', 'customer').all().order_by('-sent_at')
    serializer_class = NotificationLogSerializer
    permission_classes = [IsAuthenticated]


class SendBroadcastView(APIView):
    """
    POST /api/v1/communications/send/

    Dispatches a direct communication broadcast (SMS/WhatsApp/Push/Email) to one
    or all subscribers affected by a particular incident.
    """
    permission_classes = [IsAdminUser]

    def post(self, request):
        serializer = SendBroadcastSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        data = serializer.validated_data
        incident_id = data['incident_id']
        channel = data['channel']
        message_body = data['message']
        audience = data['audience']

        try:
            incident = Incident.objects.get(id=incident_id)
        except Incident.DoesNotExist:
            return Response({'error': 'Incident not found.'}, status=status.HTTP_404_NOT_FOUND)

        # 1. Identify recipient lists
        recipients = []
        customer_id = data.get('customer_id')

        if customer_id:
            try:
                cust = Customer.objects.get(id=customer_id)
                contact = data.get('recipient_contact') or (
                    cust.phone_number if channel in ['SMS', 'WHATSAPP'] else cust.email
                )
                recipients.append((cust, contact))
            except Customer.DoesNotExist:
                return Response({'error': 'Customer not found.'}, status=status.HTTP_404_NOT_FOUND)
        else:
            affected_customers = Customer.objects.filter(active_incident=incident)
            if audience == 'B2B':
                affected_customers = affected_customers.filter(
                    plan_type=Customer.PlanType.ENTERPRISE
                )
            elif audience == 'B2C':
                affected_customers = affected_customers.exclude(
                    plan_type=Customer.PlanType.ENTERPRISE
                )
            for cust in affected_customers:
                contact = cust.phone_number if channel in ['SMS', 'WHATSAPP'] else cust.email
                recipients.append((cust, contact))

            if not recipients:
                return Response(
                    {'error': 'No affected customers match the selected audience.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        # 2. Dispatch communications via selected channel adapter
        logs = []
        for customer, contact in recipients:
            delivery_status = CommunicationGateway.dispatch(channel, contact, message_body)

            log = NotificationLog.objects.create(
                incident=incident,
                customer=customer,
                customer_name=customer.full_name if customer else "Abonnés affectés",
                channel=channel,
                recipient_contact=contact,
                message_body=message_body,
                status=delivery_status
            )
            logs.append(log)

        return Response(
            NotificationLogSerializer(logs, many=True).data,
            status=status.HTTP_201_CREATED
        )


class IsAdminOrOperator(IsAuthenticated):
    def has_permission(self, request, view):
        return super().has_permission(request, view) and (
            request.user.role in [UserRole.ADMIN, UserRole.OPERATOR]
        )


class AnnouncementViewSet(viewsets.ModelViewSet):
    """
    GET/POST /api/v1/communications/announcements/
    GET/PATCH/DELETE /api/v1/communications/announcements/{id}/

    Announcements published from the NOC toward the NetGuard customer app.
    """
    queryset = Announcement.objects.select_related('target_pop', 'created_by').all()
    serializer_class = AnnouncementSerializer
    permission_classes = [IsAdminOrOperator]
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ['status', 'audience', 'severity', 'target_pop']
    search_fields = ['title', 'body']

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)


class ClientAnnouncementsView(APIView):
    """
    GET /api/v1/clients/{code}/announcements/

    Public endpoint used by the NetGuard Android app to retrieve active
    announcements matching the subscriber's segment and POP.
    """
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request, code):
        now = timezone.now()
        active = Announcement.objects.select_related('target_pop').filter(
            status=Announcement.Status.PUBLISHED,
            publish_at__lte=now,
        ).filter(
            Q(expires_at__isnull=True) | Q(expires_at__gt=now)
        )

        profile = CustomerProfile.objects.select_related('customer').filter(
            client_code=code.upper()
        ).first()
        customer = profile.customer if profile else None
        if not customer and profile and profile.user:
            customer = getattr(profile.user, 'customer_account', None)

        if customer:
            audience_filter = Q(audience=Announcement.Audience.ALL)
            if customer.plan_type == Customer.PlanType.ENTERPRISE:
                audience_filter |= Q(audience=Announcement.Audience.B2B)
            else:
                audience_filter |= Q(audience=Announcement.Audience.B2C)
            if customer.pop_node_id:
                audience_filter |= Q(
                    audience=Announcement.Audience.POP,
                    target_pop_id=customer.pop_node_id,
                )
            active = active.filter(audience_filter)
        else:
            # Unlinked devices still receive general announcements only.
            active = active.filter(audience=Announcement.Audience.ALL)

        announcements = list(active.order_by('-publish_at')[:30])
        return Response({
            'client_code': code,
            'count': len(announcements),
            'server_time': now.isoformat(),
            'results': ClientAnnouncementSerializer(announcements, many=True).data,
        })


# ============================================================================
# Gateway API Views (Android SMS Gateway Bridge)
# ============================================================================

class GatewayRegisterView(APIView):
    """
    POST /api/v1/communications/gateway/register/

    Registers an Android gateway for an authenticated staff user. Re-registering
    the same installation rotates its gateway token instead of creating duplicates.
    """
    permission_classes = [IsAdminUser]

    def post(self, request):
        serializer = GatewayRegisterSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        data = serializer.validated_data
        token = GatewayDevice.generate_token()

        device, created = GatewayDevice.objects.get_or_create(
            registration_id=data['registration_id'],
            defaults={
                'name': data['name'],
                'phone_number': data.get('phone_number', ''),
                'api_token': token,
                'is_active': True,
                'last_seen_at': timezone.now(),
            },
        )
        if not created:
            token = GatewayDevice.generate_token()
            device.name = data['name']
            device.phone_number = data.get('phone_number', '')
            device.api_token = token
            device.is_active = True
            device.last_seen_at = timezone.now()
            device.save(update_fields=[
                'name', 'phone_number', 'api_token', 'is_active', 'last_seen_at', 'updated_at',
            ])

        return Response({
            'status': 'registered',
            'device_id': str(device.id),
            'name': device.name,
            'api_token': token,
            'message': 'Gateway device registered successfully. Save the api_token.'
        }, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)


class GatewayInboundView(APIView):
    """
    POST /api/v1/communications/gateway/inbound/

    Called by the Gateway app when a physical customer SMS is received.
    Parses sender phone, creates CustomerReport, and triggers Incident Correlation!
    """
    permission_classes = [AllowAny]
    authentication_classes = []  # Gateway uses its own token auth via get_authenticated_gateway()

    def post(self, request):
        gateway_device = get_authenticated_gateway(request)
        if not gateway_device:
            return Response({'error': 'Invalid or missing Gateway Token'}, status=status.HTTP_401_UNAUTHORIZED)

        serializer = InboundSMSSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        data = serializer.validated_data
        sender_phone = data['sender_phone'].strip()
        message_body = data['message_body'].strip()
        received_at = data.get('timestamp') or timezone.now()

        # Log raw inbound SMS
        inbound_log = InboundSMSLog.objects.create(
            gateway_device=gateway_device,
            sender_phone=sender_phone,
            message_body=message_body,
            received_at=received_at,
            status=InboundSMSLog.InboundStatus.PENDING
        )

        # Lookup customer by phone number
        customer = Customer.objects.filter(phone_number__icontains=sender_phone[-8:]).first()
        client_code = customer.android_profile.client_code if customer and hasattr(customer, 'android_profile') else f"SMS-{sender_phone[-6:]}"

        # Deduplicate idempotency key
        time_bucket = int(time.time() / 300)
        hash_input = f"{client_code}:SMS:{message_body[:20]}:{time_bucket}"
        idempotency_key = hashlib.md5(hash_input.encode('utf-8')).hexdigest()

        # Create CustomerReport with source='SMS'
        report, created = CustomerReport.objects.get_or_create(
            idempotency_key=idempotency_key,
            defaults={
                'customer': customer,
                'client_code': client_code,
                'source': CustomerReport.ReportSource.SMS,
                'status': CustomerReport.ReportStatus.PENDING,
                'is_online': False,
                'fault_type': 'PANNE_SIGNALEE_SMS',
                'customer_description': message_body,
                'latitude': customer.latitude if customer else 0.0,
                'longitude': customer.longitude if customer else 0.0,
                'reported_at': received_at
            }
        )

        # Trigger Correlation engine!
        incident = correlate_report(report)

        inbound_log.status = InboundSMSLog.InboundStatus.PROCESSED
        inbound_log.linked_report = report
        inbound_log.save(update_fields=['status', 'linked_report'])

        return Response({
            'status': 'processed',
            'inbound_log_id': str(inbound_log.id),
            'customer_identified': customer.full_name if customer else None,
            'linked_incident_number': incident.incident_number if incident else None,
            'message': 'Inbound SMS received and linked to incident engine.'
        }, status=status.HTTP_201_CREATED)


class GatewaySentSMSView(APIView):
    """
    POST /api/v1/communications/gateway/outbound/sent/

    Records a NetGuard SMS after Android confirms that it was sent.
    """
    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        gateway_device = get_authenticated_gateway(request)
        if not gateway_device:
            return Response(
                {'error': 'Invalid or missing Gateway Token'},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        serializer = GatewaySentSMSSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        data = serializer.validated_data
        log, created = GatewaySentSMSLog.objects.get_or_create(
            gateway_device=gateway_device,
            source_message_id=data['message_id'],
            defaults={
                'recipient_phone': data['recipient_phone'].strip(),
                'message_body': data['message_body'],
                'carrier_status': data['carrier_status'],
                'sent_at': timezone.now(),
            },
        )
        if not created and (
            log.recipient_phone != data['recipient_phone'].strip()
            or log.message_body != data['message_body']
        ):
            return Response(
                {'error': 'This message ID was already synchronized with different content.'},
                status=status.HTTP_409_CONFLICT,
            )
        elif log.carrier_status != data['carrier_status']:
            log.carrier_status = data['carrier_status']
            log.save(update_fields=['carrier_status'])

        return Response(
            {
                'status': 'synced',
                'message_id': data['message_id'],
                'carrier_status': log.carrier_status,
            },
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


class GatewaySentSMSLogListView(APIView):
    """GET /api/v1/communications/gateway/logs/ — recent outbound gateway SMS."""
    permission_classes = [IsAdminUser]

    def get(self, request):
        logs = GatewaySentSMSLog.objects.select_related('gateway_device').order_by('-sent_at')[:100]
        return Response(GatewaySentSMSLogSerializer(logs, many=True).data)


class GatewayPendingOutboundView(APIView):
    """
    GET /api/v1/communications/gateway/outbound/pending/

    Called by the Gateway app to fetch queued SMS messages ready for dispatch.
    Also re-queues messages stuck in 'processing' for > 2 minutes (stale retry).
    """
    permission_classes = [AllowAny]
    authentication_classes = []  # Gateway uses its own token auth via get_authenticated_gateway()

    def get(self, request):
        gateway_device = get_authenticated_gateway(request)
        if not gateway_device:
            return Response({'error': 'Invalid or missing Gateway Token'}, status=status.HTTP_401_UNAUTHORIZED)

        # Re-queue messages that have been 'processing' for over 2 minutes
        # (the gateway app crashed or a timeout occurred before reporting back)
        # Uses sent_at as a proxy — stale if queued > 2 min ago and still processing.
        stale_cutoff = timezone.now() - timezone.timedelta(minutes=2)
        stale_count = NotificationLog.objects.filter(
            channel='SMS',
            status='processing',
            sent_at__lt=stale_cutoff
        ).update(status='queued', gateway_device=None)
        if stale_count:
            import logging
            logging.getLogger(__name__).warning(
                f"Re-queued {stale_count} stale 'processing' SMS messages for gateway retry."
            )

        # Fetch up to 20 pending SMS notifications
        pending = NotificationLog.objects.filter(
            channel='SMS',
            status='queued'
        ).order_by('sent_at')[:20]

        # Update status to 'processing'
        p_ids = [p.id for p in pending]
        NotificationLog.objects.filter(id__in=p_ids).update(
            status='processing',
            gateway_device=gateway_device
        )

        return Response(OutboundSMSPendingSerializer(pending, many=True).data)



class GatewayOutboundStatusView(APIView):
    """
    POST /api/v1/communications/gateway/outbound/<uuid:pk>/status/

    Called by the Gateway app to report delivery status (sent/failed) of an outbound SMS.
    """
    permission_classes = [AllowAny]
    authentication_classes = []  # Gateway uses its own token auth via get_authenticated_gateway()

    def post(self, request, pk):
        return self._handle_status_update(request, pk)

    def patch(self, request, pk):
        return self._handle_status_update(request, pk)

    def _handle_status_update(self, request, pk):
        gateway_device = get_authenticated_gateway(request)
        if not gateway_device:
            return Response({'error': 'Invalid or missing Gateway Token'}, status=status.HTTP_401_UNAUTHORIZED)

        try:
            notif = NotificationLog.objects.get(id=pk)
        except NotificationLog.DoesNotExist:
            return Response({'error': 'Notification not found.'}, status=status.HTTP_404_NOT_FOUND)

        serializer = OutboundStatusUpdateSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        data = serializer.validated_data
        notif.status = data['status']
        if 'error_message' in data and data['error_message']:
            notif.error_message = data['error_message']
        if 'gateway_message_id' in data and data['gateway_message_id']:
            notif.gateway_message_id = data['gateway_message_id']
        notif.attempts_count += 1
        notif.save()

        return Response({'status': 'updated', 'message_id': str(notif.id), 'delivery_status': notif.status})
