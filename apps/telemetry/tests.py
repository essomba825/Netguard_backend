from django.test import SimpleTestCase, TestCase
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.customers.models import Customer, CustomerProfile
from apps.telemetry.models import TelemetryLog
from apps.telemetry.serializers import TelemetryHeartbeatSerializer


class TelemetryHeartbeatSerializerTests(SimpleTestCase):
    def payload(self, **overrides):
        return {
            'client_code': 'CLI-TEST',
            'is_online': True,
            **overrides,
        }

    def test_accepts_measured_probe_failure_percentage(self):
        serializer = TelemetryHeartbeatSerializer(
            data=self.payload(probe_failure_pct=12.5)
        )

        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertEqual(serializer.validated_data['probe_failure_pct'], 12.5)

    def test_rejects_probe_failure_outside_percentage_range(self):
        for value in (-0.1, 100.1):
            with self.subTest(value=value):
                serializer = TelemetryHeartbeatSerializer(
                    data=self.payload(probe_failure_pct=value)
                )
                self.assertFalse(serializer.is_valid())

    def test_allows_legacy_clients_without_packet_loss_measurement(self):
        serializer = TelemetryHeartbeatSerializer(data=self.payload())

        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertNotIn('probe_failure_pct', serializer.validated_data)


class TelemetryHeartbeatViewTests(TestCase):
    def setUp(self):
        user = User.objects.create_user(
            email='telemetry-test@netguard.local',
            password='test-password',
            full_name='Telemetry Test',
        )
        self.customer = Customer.objects.create(
            account_number='CLI-TELEMETRY',
            full_name='Telemetry Test',
            phone_number='688000010',
            address='Yaounde',
            cpe_serial_number='CPE-TELEMETRY',
            packet_loss_percentage=7.5,
        )
        CustomerProfile.objects.create(
            user=user,
            customer=self.customer,
            client_code='CLI-TELEMETRY',
            city='Yaounde',
            neighborhood='Test',
        )
        self.client = APIClient()

    def test_saves_measured_probe_failures_without_claiming_packet_loss(self):
        response = self.client.post(
            '/api/v1/telemetry/heartbeat/',
            {
                'client_code': 'CLI-TELEMETRY',
                'is_online': True,
                'fault_type': 'DEGRADED',
                'latency_ms': 300,
                'probe_failure_pct': 1.5,
                'signal_strength_pct': 80,
            },
            format='json',
        )

        self.assertEqual(response.status_code, 200)
        self.customer.refresh_from_db()
        self.assertEqual(self.customer.packet_loss_percentage, 7.5)
        self.assertEqual(
            TelemetryLog.objects.get(customer=self.customer).probe_failure_pct,
            1.5,
        )

    def test_legacy_heartbeat_does_not_overwrite_packet_loss_with_a_guess(self):
        response = self.client.post(
            '/api/v1/telemetry/heartbeat/',
            {
                'client_code': 'CLI-TELEMETRY',
                'is_online': True,
                'latency_ms': 300,
                'signal_strength_pct': 80,
            },
            format='json',
        )

        self.assertEqual(response.status_code, 200)
        self.customer.refresh_from_db()
        self.assertEqual(self.customer.packet_loss_percentage, 7.5)
