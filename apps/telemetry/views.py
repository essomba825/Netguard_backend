from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import AllowAny
from rest_framework import status
from django.utils import timezone
import time
import hashlib

from apps.customers.models import CustomerProfile, Customer
from apps.incidents.models import CustomerReport
from apps.incidents.correlation import correlate_report
from .models import TelemetryLog
from .serializers import TelemetryHeartbeatSerializer


class TelemetryHeartbeatView(APIView):
    """
    POST /api/v1/telemetry/heartbeat/

    Accepts telemetry updates from customer mobile devices.
    Updates the subscriber's live status and triggers incident correlation
    if a fault/outage is reported.
    """
    permission_classes = [AllowAny]
    authentication_classes = []  # Mobile app uses client_code auth, no JWT needed

    def post(self, request):
        serializer = TelemetryHeartbeatSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        data = serializer.validated_data
        client_code = data['client_code'].upper()

        # 1. Retrieve the client profile and associated customer record
        try:
            profile = CustomerProfile.objects.select_related('customer').get(client_code=client_code)
            customer = profile.customer
        except CustomerProfile.DoesNotExist:
            return Response({
                'status': 'error',
                'ack': False,
                'message': f'Client profile {client_code} not found on server.'
            }, status=status.HTTP_404_NOT_FOUND)

        if not customer:
            return Response({
                'status': 'error',
                'ack': False,
                'message': f'Client {client_code} is registered but not linked to a subscriber account.'
            }, status=status.HTTP_400_BAD_REQUEST)

        # 2. Update current customer live metrics
        customer.is_online = data['is_online']
        customer.last_ping_ms = float(data['latency_ms'])
        customer.packet_loss_percentage = 100.0 if not data['is_online'] else (10.0 if data['latency_ms'] > 200 else 0.0)
        customer.last_seen_at = timezone.now()

        # Update visual status state machine
        if not data['is_online']:
            # If signal lost, check if we have a confirmed active incident or if it is suspected
            if customer.active_incident:
                customer.status = Customer.VisualStatus.CONFIRMED_INCIDENT
            else:
                customer.status = Customer.VisualStatus.POSSIBLE_ISSUE
        else:
            if data['latency_ms'] > 200 or data['signal_strength_pct'] < 30:
                customer.status = Customer.VisualStatus.WARNING
            else:
                customer.status = Customer.VisualStatus.HEALTHY
                # If they were linked to an incident, clear it once healthy again
                if customer.active_incident and customer.active_incident.stage == 'RESOLVED':
                    customer.active_incident = None

        # Try to infer optical power (simulated field mapping)
        if not data['is_online']:
            customer.last_optical_power_dbm = -35.0  # signal lost
        else:
            # map signal strength percent to dbm (-30 to -15 range)
            pct = data['signal_strength_pct']
            customer.last_optical_power_dbm = -30.0 + (pct / 100.0) * 15.0

        customer.save()

        # 3. Log historical telemetry record for analytics
        TelemetryLog.objects.create(
            customer=customer,
            client_code=client_code,
            is_online=data['is_online'],
            fault_type=data.get('fault_type', ''),
            connection_type=data.get('connection_type', ''),
            latency_ms=data['latency_ms'],
            signal_strength_pct=data['signal_strength_pct'],
            ip_address=data.get('ip_address', ''),
            timestamp=timezone.now()
        )

        # 4. If offline/fault detected, trigger incident report and correlation
        if not data['is_online'] and data.get('fault_type'):
            # Generate a 5-minute bucketed idempotency key to prevent flood of heartbeats
            # creating duplicate reports from the same customer
            time_bucket = int(time.time() / 300)  # 5 minute window
            hash_input = f"{client_code}:{data['fault_type']}:{time_bucket}"
            idempotency_key = hashlib.md5(hash_input.encode('utf-8')).hexdigest()

            # Create CustomerReport if not already exists (idempotent check)
            report, created = CustomerReport.objects.get_or_create(
                idempotency_key=idempotency_key,
                defaults={
                    'customer': customer,
                    'client_code': client_code,
                    'source': CustomerReport.ReportSource.ANDROID_APP,
                    'status': CustomerReport.ReportStatus.PENDING,
                    'is_online': False,
                    'fault_type': data['fault_type'],
                    'connection_type': data.get('connection_type', ''),
                    'latency_ms': data['latency_ms'],
                    'signal_strength_pct': data['signal_strength_pct'],
                    'ip_address': data.get('ip_address', ''),
                    'latitude': profile.latitude,
                    'longitude': profile.longitude,
                    'reported_at': timezone.now()
                }
            )

            if created:
                # Trigger correlation flow
                incident = correlate_report(report)
                # Link customer to the incident
                customer.active_incident = incident
                customer.save(update_fields=['active_incident'])

        return Response({
            'status': 'ok',
            'ack': True,
            'server_timestamp': int(time.time() * 1000)
        })
