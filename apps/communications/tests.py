from django.test import TestCase
from django.core.management import call_command
from rest_framework.test import APIClient
from io import StringIO
import uuid

from apps.accounts.models import User, UserRole
from .models import GatewayDevice, GatewaySentSMSLog


class GatewaySentSMSViewTests(TestCase):
    def setUp(self):
        self.gateway = GatewayDevice.objects.create(
            name='Test gateway',
            api_token='gateway-test-token',
        )
        self.client = APIClient()
        self.url = '/api/v1/communications/gateway/outbound/sent/'
        self.headers = {'HTTP_X_GATEWAY_TOKEN': self.gateway.api_token}
        self.payload = {
            'message_id': 'android-message-123',
            'recipient_phone': '+237600000001',
            'message_body': '[NETGUARD INGENIERIE]\nCode Client: NG-001\nDiagnostic terminé.',
        }

    def test_sent_netguard_sms_is_saved_idempotently(self):
        first = self.client.post(self.url, self.payload, format='json', **self.headers)
        duplicate = self.client.post(self.url, self.payload, format='json', **self.headers)

        self.assertEqual(first.status_code, 201)
        self.assertEqual(first.data['status'], 'synced')
        self.assertEqual(duplicate.status_code, 200)
        self.assertEqual(GatewaySentSMSLog.objects.count(), 1)

    def test_carrier_failed_message_is_still_synchronized(self):
        payload = {
            **self.payload,
            'carrier_status': 'failed',
        }

        response = self.client.post(self.url, payload, format='json', **self.headers)

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data['carrier_status'], 'failed')
        self.assertEqual(GatewaySentSMSLog.objects.get().carrier_status, 'failed')

    def test_retry_updates_carrier_status_without_duplicate_log(self):
        failed_payload = {**self.payload, 'carrier_status': 'failed'}
        sent_payload = {**self.payload, 'carrier_status': 'sent'}

        first = self.client.post(self.url, failed_payload, format='json', **self.headers)
        retry = self.client.post(self.url, sent_payload, format='json', **self.headers)

        self.assertEqual(first.status_code, 201)
        self.assertEqual(retry.status_code, 200)
        self.assertEqual(GatewaySentSMSLog.objects.count(), 1)
        self.assertEqual(GatewaySentSMSLog.objects.get().carrier_status, 'sent')

    def test_non_netguard_sms_is_rejected(self):
        payload = {
            **self.payload,
            'message_body': 'Bonjour, votre rendez-vous est confirmé.',
        }

        response = self.client.post(self.url, payload, format='json', **self.headers)

        self.assertEqual(response.status_code, 400)
        self.assertEqual(GatewaySentSMSLog.objects.count(), 0)

    def test_netguard_mentions_without_the_header_are_rejected(self):
        payload = {
            **self.payload,
            'message_body': 'Message pour le service NETGUARD\nCode Client: NG-001',
        }

        response = self.client.post(self.url, payload, format='json', **self.headers)

        self.assertEqual(response.status_code, 400)
        self.assertEqual(GatewaySentSMSLog.objects.count(), 0)

    def test_netguard_reference_client_message_is_saved(self):
        payload = {
            **self.payload,
            'message_id': 'android-message-reference',
            'message_body': (
                'Bonjour,\n'
                'Je signale une anomalie de connexion détectée par NetGuard.\n'
                'Référence client : CLI-G5NXPW\n'
                'Incident : Réseau Opérationnel (SYS_NOMINAL_10G)'
            ),
        }

        response = self.client.post(self.url, payload, format='json', **self.headers)

        self.assertEqual(response.status_code, 201)
        self.assertEqual(GatewaySentSMSLog.objects.count(), 1)

    def test_netguard_ticket_message_is_saved(self):
        payload = {
            **self.payload,
            'message_id': 'android-message-ticket',
            'message_body': (
                '[NetGuard] Signalement #TKT-27831 : Réseau Opérationnel. '
                'Merci de vérifier ma connexion.'
            ),
        }

        response = self.client.post(self.url, payload, format='json', **self.headers)

        self.assertEqual(response.status_code, 201)
        self.assertEqual(GatewaySentSMSLog.objects.count(), 1)

    def test_gateway_token_is_required(self):
        response = self.client.post(self.url, self.payload, format='json')

        self.assertEqual(response.status_code, 401)
        self.assertEqual(GatewaySentSMSLog.objects.count(), 0)

    def test_gateway_registration_requires_admin_authentication(self):
        response = self.client.post(
            '/api/v1/communications/gateway/register/',
            {'name': 'Untrusted device'},
            format='json',
        )

        self.assertIn(response.status_code, (401, 403))
        self.assertEqual(GatewayDevice.objects.count(), 1)

    def test_non_staff_user_cannot_register_a_gateway(self):
        user = User.objects.create_user(
            email='gateway-customer@example.com',
            password='valid-test-password',
            full_name='Gateway Customer',
            role=UserRole.CUSTOMER,
            is_staff=False,
        )
        self.client.force_authenticate(user=user)

        response = self.client.post(
            '/api/v1/communications/gateway/register/',
            {
                'registration_id': str(uuid.uuid4()),
                'name': 'Untrusted device',
            },
            format='json',
        )

        self.assertEqual(response.status_code, 403)
        self.assertEqual(GatewayDevice.objects.count(), 1)

    def test_staff_login_registers_and_reuses_the_same_gateway(self):
        User.objects.create_user(
            email='gateway-admin@example.com',
            password='valid-test-password',
            full_name='Gateway Administrator',
            role=UserRole.ADMIN,
            is_staff=True,
        )
        login = self.client.post(
            '/api/v1/auth/login/',
            {'email': 'gateway-admin@example.com', 'password': 'valid-test-password'},
            format='json',
        )
        self.assertEqual(login.status_code, 200)
        registration_id = str(uuid.uuid4())
        registration_payload = {
            'registration_id': registration_id,
            'name': 'NetGuard SMS Gateway',
            'phone_number': '',
        }
        auth_header = {'HTTP_AUTHORIZATION': f"Bearer {login.data['access']}"}

        first = self.client.post(
            '/api/v1/communications/gateway/register/',
            registration_payload,
            format='json',
            **auth_header,
        )
        second = self.client.post(
            '/api/v1/communications/gateway/register/',
            registration_payload,
            format='json',
            **auth_header,
        )

        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 200)
        self.assertNotEqual(first.data['api_token'], second.data['api_token'])
        self.assertEqual(
            GatewayDevice.objects.filter(registration_id=registration_id).count(),
            1,
        )

    def test_provision_command_creates_a_gateway_and_emits_its_token_once(self):
        output = StringIO()

        call_command(
            'provision_gateway',
            '--name',
            'Production gateway',
            stdout=output,
        )

        device = GatewayDevice.objects.get(name='Production gateway')
        self.assertEqual(len(device.api_token), 64)
        self.assertEqual(output.getvalue().count(device.api_token), 1)

    def test_provision_command_rotates_one_device_without_creating_a_duplicate(self):
        previous_token = self.gateway.api_token
        output = StringIO()

        call_command(
            'provision_gateway',
            '--device-id',
            str(self.gateway.pk),
            '--rotate-token',
            stdout=output,
        )

        self.gateway.refresh_from_db()
        self.assertNotEqual(self.gateway.api_token, previous_token)
        self.assertEqual(GatewayDevice.objects.count(), 1)
        self.assertIn(self.gateway.api_token, output.getvalue())

    def test_provision_command_lists_devices_without_exposing_tokens(self):
        output = StringIO()

        call_command('provision_gateway', '--list', stdout=output)

        self.assertIn(str(self.gateway.pk), output.getvalue())
        self.assertNotIn(self.gateway.api_token, output.getvalue())


class GatewaySentSMSLogListViewTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.gateway = GatewayDevice.objects.create(
            name='Test gateway',
            api_token='gateway-test-token-for-list',
        )
        self.operator = User.objects.create_user(
            email='operator-list@test.local',
            password='test-password',
            full_name='Test operator',
            role=UserRole.OPERATOR,
            is_staff=True,
        )
        self.url = '/api/v1/communications/gateway/logs/'
        self.log = GatewaySentSMSLog.objects.create(
            gateway_device=self.gateway,
            source_message_id='android-message-logged',
            recipient_phone='+237600000002',
            message_body='[NETGUARD INGENIERIE]\nCode Client: NG-002',
            carrier_status='failed',
        )

    def test_staff_can_view_outbound_gateway_sms_logs(self):
        self.client.force_authenticate(user=self.operator)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]['message_id'], self.log.source_message_id)
        self.assertEqual(response.data[0]['gateway_device_name'], self.gateway.name)
        self.assertEqual(response.data[0]['carrier_status'], 'failed')

    def test_unauthenticated_user_cannot_view_gateway_sms_logs(self):
        response = self.client.get(self.url)

        self.assertIn(response.status_code, (401, 403))

    def test_non_staff_user_cannot_view_gateway_sms_logs(self):
        technician = User.objects.create_user(
            email='technician-list@test.local',
            password='test-password',
            full_name='Test technician',
            role=UserRole.TECHNICIAN,
        )
        self.client.force_authenticate(user=technician)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 403)
