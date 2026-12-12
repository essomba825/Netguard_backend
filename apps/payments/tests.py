from datetime import date

from django.test import override_settings
from rest_framework.test import APIClient, APITestCase

from apps.accounts.models import User, UserRole
from apps.customers.models import Customer, CustomerProfile
from .models import Invoice, Payment, SubscriptionPlan
from .services import create_initial_invoice, generate_monthly_invoices


@override_settings(
    NETGUARD_MTN_MERCHANT_CODE='024781',
    NETGUARD_ORANGE_MERCHANT_CODE='778810',
)
class BillingApiTests(APITestCase):
    def setUp(self):
        self.client_api = APIClient()
        self.admin = User.objects.create_user(
            email='billing-admin@test.local',
            password='test-password',
            full_name='Billing Admin',
            role=UserRole.ADMIN,
            is_staff=True,
        )
        self.customer = Customer.objects.create(
            account_number='BILL-CUSTOMER',
            full_name='Client Facturation',
            phone_number='655000000',
            address='Yaounde',
            cpe_serial_number='CPE-BILL-TEST',
            plan_type=Customer.PlanType.FIBER_500M,
        )
        user = User.objects.create_user(
            email='billing-client@test.local',
            password='test-password',
            full_name=self.customer.full_name,
            role=UserRole.CUSTOMER,
        )
        CustomerProfile.objects.create(
            user=user,
            customer=self.customer,
            client_code='BILL-TEST',
            city='Yaounde',
            neighborhood='Centre',
        )
        self.invoice = Invoice.objects.create(
            customer=self.customer,
            period_label='Abonnement Décembre',
            amount_fcfa=10000,
            due_date=date.today(),
        )

    def test_client_payment_is_pending_until_admin_confirmation(self):
        response = self.client_api.post(
            '/api/v1/clients/BILL-TEST/payments/',
            {
                'invoice_id': str(self.invoice.id),
                'amount_fcfa': 10000,
                'phone_number': '+237655000000',
                'operator': 'ORANGE',
            },
            format='json',
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data['status'], 'PENDING')
        self.assertEqual(response.data['ussd_code'], '#150*47*778810*10000#')
        self.invoice.refresh_from_db()
        self.assertEqual(self.invoice.status, Invoice.Status.PENDING)

        self.client_api.force_authenticate(user=self.admin)
        confirmation = self.client_api.post(
            f"/api/v1/billing/payments/{response.data['id']}/confirm/",
            {'transaction_id': 'OM-TEST-001'},
            format='json',
        )

        self.assertEqual(confirmation.status_code, 200)
        self.assertEqual(confirmation.data['status'], 'CONFIRMED')
        self.invoice.refresh_from_db()
        self.assertEqual(self.invoice.status, Invoice.Status.PAID)
        self.assertEqual(self.invoice.remaining_amount, 0)

    def test_plan_price_is_editable_and_used_for_new_invoice(self):
        plan = SubscriptionPlan.objects.create(
            code='FIBER_TEST', name='Fibre Test', monthly_price_fcfa=15000
        )
        self.client_api.force_authenticate(user=self.admin)

        response = self.client_api.post(
            '/api/v1/billing/invoices/',
            {
                'customer': str(self.customer.id),
                'plan': plan.id,
                'period_label': 'Abonnement Janvier',
                'due_date': '2027-01-31',
            },
            format='json',
        )

        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data['amount_fcfa'], 15000)

        update = self.client_api.patch(
            f'/api/v1/billing/plans/{plan.id}/',
            {'monthly_price_fcfa': 18000},
            format='json',
        )
        self.assertEqual(update.status_code, 200)
        self.assertEqual(update.data['monthly_price_fcfa'], 18000)

    def test_due_invoice_exposes_a_payment_reminder(self):
        response = self.client_api.get('/api/v1/clients/BILL-TEST/billing/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['invoices'][0]['days_to_due'], 0)
        self.assertIn("aujourd'hui", response.data['invoices'][0]['reminder_message'])

    def test_monthly_invoice_generation_is_idempotent(self):
        SubscriptionPlan.objects.update_or_create(
            code='FIBER_500',
            defaults={'name': 'Fibre 500 Mbps', 'monthly_price_fcfa': 10000, 'is_active': True},
        )

        invoice, created = create_initial_invoice(self.customer)
        self.assertTrue(created)
        self.assertTrue(invoice.is_recurring)
        self.assertEqual(invoice.amount_fcfa, 10000)
        self.assertEqual(invoice.due_date, date.today())

        _, created_again = create_initial_invoice(self.customer)
        generated_customers = generate_monthly_invoices()

        self.assertFalse(created_again)
        self.assertNotIn(self.customer, generated_customers)
        self.assertEqual(
            Invoice.objects.filter(customer=self.customer, is_recurring=True).count(),
            1,
        )

    def test_client_cannot_overpay_invoice(self):
        response = self.client_api.post(
            '/api/v1/clients/BILL-TEST/payments/',
            {
                'invoice_id': str(self.invoice.id),
                'amount_fcfa': 11000,
                'phone_number': '655000000',
                'operator': 'MTN',
            },
            format='json',
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(Payment.objects.count(), 0)
