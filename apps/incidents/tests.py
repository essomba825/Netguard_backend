from unittest.mock import patch

from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User, UserRole
from apps.customers.models import Customer, POPNode
from apps.incidents.models import CustomerReport, Incident, IncidentStage


class IncidentCorrelationAndAssistantTests(TestCase):
    def setUp(self):
        self.pop = POPNode.objects.create(
            name='Test POP',
            code='POP-TEST',
            latitude=3.87,
            longitude=11.52,
        )
        self.customer = Customer.objects.create(
            account_number='CLI-ONE',
            full_name='Subscriber One',
            phone_number='688000001',
            address='Yaounde',
            cpe_serial_number='CPE-ONE',
            pop_node=self.pop,
            latitude=3.87,
            longitude=11.52,
        )
        self.admin = User.objects.create_superuser(
            email='admin-test@netguard.local',
            password='test-password',
            full_name='Test Admin',
        )
        self.client = APIClient()
        self.client.force_authenticate(self.admin)

    def report(self, suffix, lat, lon):
        return CustomerReport.objects.create(
            idempotency_key=f'sim-{suffix}',
            customer=self.customer,
            client_code=f'CLI-{suffix}',
            is_online=False,
            fault_type='NO_SIGNAL',
            latitude=lat,
            longitude=lon,
            reported_at=timezone.now(),
        )

    @patch('apps.incidents.push_notifications.send_admin_push', return_value=1)
    def test_two_nearby_reports_create_collective_incident(self, mock_push):
        first = self.report('ONE', 3.8700, 11.5200)
        incident = None
        from apps.incidents.correlation import correlate_report
        incident = correlate_report(first)

        second_customer = Customer.objects.create(
            account_number='CLI-TWO',
            full_name='Subscriber Two',
            phone_number='688000002',
            address='Nearby',
            cpe_serial_number='CPE-TWO',
            pop_node=self.pop,
            latitude=3.8800,
            longitude=11.5300,
        )
        second = CustomerReport.objects.create(
            idempotency_key='sim-TWO',
            customer=second_customer,
            client_code='CLI-TWO',
            is_online=False,
            fault_type='NO_SIGNAL',
            latitude=3.8800,
            longitude=11.5300,
            reported_at=timezone.now(),
        )
        incident = correlate_report(second)

        incident.refresh_from_db()
        self.assertTrue(incident.is_grouped_master)
        self.assertGreaterEqual(incident.affected_customers_count, 2)
        mock_push.assert_called_once()

    def test_push_subscription_requires_authentication(self):
        response = APIClient().post(
            '/api/v1/incidents/push-subscribe/',
            {'subscription': {'endpoint': 'https://push.test', 'keys': {'p256dh': 'key', 'auth': 'auth'}}},
            format='json',
        )
        self.assertEqual(response.status_code, 401)

    @override_settings(GEMINI_API_KEY='test-key')
    @patch('apps.ai_proxy.views.get_gemini_model')
    def test_copilot_requires_authenticated_staff_and_uses_gemini(self, get_model):
        response = APIClient().post(
            '/api/v1/ai/copilot/',
            {'message': 'liste les incidents ouverts'},
            format='json',
        )
        self.assertEqual(response.status_code, 401)

        get_model.return_value.generate_content.return_value = type(
            'GeminiResponse',
            (),
            {'text': '{"assistantText":"Voici les incidents ouverts.","toolName":null,"toolArguments":{},"requiresConfirmation":false,"reason":"","confidence":0.9}'},
        )()
        response = self.client.post(
            '/api/v1/ai/copilot/',
            {
                'message': 'et le précédent incident ?',
                'history': [{'role': 'user', 'content': 'liste les incidents ouverts'}],
            },
            format='json',
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['provider'], 'gemini')
        self.assertEqual(response.data['assistantText'], 'Voici les incidents ouverts.')
        get_model.return_value.generate_content.assert_called_once()
        prompt = get_model.return_value.generate_content.call_args[0][0]
        self.assertIn('liste les incidents ouverts', prompt)

    @override_settings(GEMINI_API_KEY='')
    def test_copilot_reports_unconfigured_gemini_instead_of_fake_response(self):
        response = self.client.post(
            '/api/v1/ai/copilot/',
            {'message': 'liste les incidents ouverts'},
            format='json',
        )
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.data['provider'], 'unavailable')

    @override_settings(GEMINI_API_KEY='')
    def test_notification_draft_reports_unconfigured_gemini(self):
        response = self.client.post(
            '/api/v1/ai/draft-notification/',
            {'incidentNumber': 'INC-TEST', 'channel': 'SMS'},
            format='json',
        )

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.data['provider'], 'unavailable')

    def test_notification_draft_requires_staff_account(self):
        customer = User.objects.create_user(
            email='draft-customer@netguard.local',
            password='test-password',
            full_name='Customer',
        )
        response = APIClient()
        response.force_authenticate(customer)

        result = response.post(
            '/api/v1/ai/draft-notification/',
            {'incidentNumber': 'INC-TEST', 'channel': 'SMS'},
            format='json',
        )

        self.assertEqual(result.status_code, 403)

    def test_copilot_rejects_mutation_without_explicit_approval(self):
        response = self.client.post(
            '/api/v1/ai/copilot/execute/',
            {'actionId': '00000000-0000-0000-0000-000000000000', 'approved': False},
            format='json',
        )
        self.assertEqual(response.status_code, 400)

    def test_copilot_executes_read_action_with_serializable_ids(self):
        from apps.incidents.models import AICopilotAction
        incident = Incident.objects.create(
            incident_number='INC-SIM-COPILOT',
            title='Copilot read test',
            stage=IncidentStage.POSSIBLE_ISSUE,
        )
        action = AICopilotAction.objects.create(
            user=self.admin,
            incident=incident,
            request_text='liste les incidents',
            tool_name='list_open_incidents',
            tool_arguments={},
            status='PROPOSED',
        )
        response = self.client.post(
            '/api/v1/ai/copilot/execute/',
            {'actionId': str(action.id), 'approved': True},
            format='json',
        )
        self.assertEqual(response.status_code, 200)
        self.assertIsInstance(response.data['result']['incidents'][0]['id'], str)

    def test_followup_endpoint_records_admin_confirmation(self):
        incident = Incident.objects.create(
            incident_number='INC-SIM-0001',
            title='Simulation',
            stage=IncidentStage.IN_PROGRESS,
        )
        response = self.client.post(
            f'/api/v1/incidents/{incident.id}/followups/',
            {
                'channel': 'WHATSAPP',
                'rawUpdate': 'Technicien sur site',
                'question': 'Avez-vous reçu une mise à jour?',
                'answer': 'Oui',
                'aiSummary': 'Intervention confirmée',
                'aiConfidenceScore': 0.8,
            },
            format='json',
        )
        self.assertEqual(response.status_code, 201)
