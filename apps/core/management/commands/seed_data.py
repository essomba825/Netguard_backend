"""
NetGuard Data Seeder Management Command
"""
from django.core.management.base import BaseCommand
from django.contrib.auth import get_user_model
from django.utils import timezone
from apps.accounts.models import UserRole
from apps.customers.models import Customer, POPNode, CustomerProfile
from apps.incidents.models import Incident, IncidentStage, IncidentSeverity, IncidentCategory, TimelineEvent
from apps.technicians.models import Assignment, TechnicianProfile, TechnicianStatus
import uuid

User = get_user_model()


class Command(BaseCommand):
    help = 'Seeds initial demonstration data for the NetGuard ecosystem'

    def handle(self, *args, **options):
        self.stdout.write('Seeding database with NetGuard operational data...')

        # -------------------------------------------------------------------
        # 1. Users & Profiles
        # -------------------------------------------------------------------
        self.stdout.write('Creating user accounts...')

        # Admin
        admin_user, created = User.objects.get_or_create(
            email='admin@netguard.local',
            defaults={
                'full_name': 'Administrateur NOC principal',
                'role': UserRole.ADMIN,
                'is_staff': True,
                'is_superuser': True
            }
        )
        if created:
            admin_user.set_password('admin123')
            admin_user.save()

        # NOC Operator / Dispatcher
        dispatcher, created = User.objects.get_or_create(
            email='dispatcher@netguard.local',
            defaults={
                'full_name': 'Emmanuel Mbarga (NOC Dispatcher)',
                'role': UserRole.OPERATOR,
                'is_staff': True
            }
        )
        if created:
            dispatcher.set_password('dispatch123')
            dispatcher.save()

        # Field Technician 1
        tech_user_1, created = User.objects.get_or_create(
            email='tech1@netguard.local',
            defaults={
                'full_name': 'Jean-Paul Mbarga',
                'role': UserRole.TECHNICIAN,
                'phone_number': '+237 6 77 11 22 33',
                'region': 'Zone Littoral (Douala)',
                'vehicle_reg': 'Renault Kangoo TS-402-FT',
                'vehicle_model': 'Fourgonnette Atelier Fibre N°04',
                'toolkit_id': 'Kit Splicing Sumitomo T-72C #04 + OTDR Viavi SmartOTDR'
            }
        )
        if created:
            tech_user_1.set_password('tech123')
            tech_user_1.save()

        # Field Technician 2
        tech_user_2, created = User.objects.get_or_create(
            email='tech2@netguard.local',
            defaults={
                'full_name': 'Alexandre Mercer',
                'role': UserRole.TECHNICIAN,
                'phone_number': '+237 6 77 44 55 66',
                'region': 'Zone Centre (Yaoundé)',
                'vehicle_reg': 'Toyota Hilux CE-109-AA',
                'vehicle_model': 'Unité Mobile Épissure N°12',
                'toolkit_id': 'Cliveuse Fujikura CT50 + OTDR EXFO MAX-730C'
            }
        )
        if created:
            tech_user_2.set_password('tech123')
            tech_user_2.save()

        # -------------------------------------------------------------------
        # 2. Technician Profiles
        # -------------------------------------------------------------------
        self.stdout.write('Creating technician profiles...')
        tech_profile_1, _ = TechnicianProfile.objects.get_or_create(
            user=tech_user_1,
            defaults={
                'status': TechnicianStatus.AVAILABLE,
                'assigned_vehicle': 'Fourgonnette Atelier Fibre N°04',
                'skills': ["Fiber Splicing", "OTDR Testing", "Drop Cable Repair"],
                'assigned_region': 'Zone Littoral (Douala)',
                'current_latitude': 4.0483,
                'current_longitude': 9.6925
            }
        )

        tech_profile_2, _ = TechnicianProfile.objects.get_or_create(
            user=tech_user_2,
            defaults={
                'status': TechnicianStatus.AVAILABLE,
                'assigned_vehicle': 'Unité Mobile Épissure N°12',
                'skills': ["High Capacity Trunk Splicing", "OLT Configuration", "Reflectometry"],
                'assigned_region': 'Zone Centre (Yaoundé)',
                'current_latitude': 3.8667,
                'current_longitude': 11.5167
            }
        )

        # -------------------------------------------------------------------
        # 3. POP Nodes
        # -------------------------------------------------------------------
        self.stdout.write('Seeding POP Nodes...')
        pop1, _ = POPNode.objects.get_or_create(
            code='POP-YDE-CORE',
            defaults={
                'name': 'Datacenter Central Yaoundé Bastos',
                'node_type': POPNode.NodeType.CORE_DATACENTER,
                'status': POPNode.NodeStatus.OPERATIONAL,
                'connected_subscribers_count': 18400,
                'capacity_gbps': 100.0,
                'latitude': 3.8920,
                'longitude': 11.5150,
                'address': 'Avenue Rosa Parks, Bastos, Yaoundé'
            }
        )

        pop2, _ = POPNode.objects.get_or_create(
            code='POP-YDE-CENTRE',
            defaults={
                'name': 'Central Optique Yaoundé Centre-Ville (OLT-01)',
                'node_type': POPNode.NodeType.CENTRAL_OFFICE,
                'status': POPNode.NodeStatus.DEGRADED,
                'connected_subscribers_count': 4250,
                'capacity_gbps': 20.0,
                'latitude': 3.8667,
                'longitude': 11.5167,
                'address': 'Boulevard du 20 Mai, Centre-Ville, Yaoundé'
            }
        )

        pop3, _ = POPNode.objects.get_or_create(
            code='POP-YDE-MVAN',
            defaults={
                'name': 'Sous-station Fibre Yaoundé Mvan-Ekounou (OLT-02)',
                'node_type': POPNode.NodeType.OLT_SUBSTATION,
                'status': POPNode.NodeStatus.OPERATIONAL,
                'connected_subscribers_count': 2800,
                'capacity_gbps': 10.0,
                'latitude': 3.8450,
                'longitude': 11.5100,
                'address': 'Carrefour Mvan, Yaoundé'
            }
        )

        # -------------------------------------------------------------------
        # 4. Customers
        # -------------------------------------------------------------------
        self.stdout.write('Seeding customer accounts...')
        cust1, _ = Customer.objects.get_or_create(
            account_number='CUST-CM-8801',
            defaults={
                'full_name': 'Société Camerounaise de Banque (SCB)',
                'phone_number': '+237 6 99 10 20 30',
                'email': 'noc@scb-cameroun.cm',
                'address': 'Place de l\'Indépendance, Centre-Ville, Yaoundé',
                'pop_node': pop2,
                'cpe_serial_number': 'ONT-HW-99210',
                'cpe_model': 'Huawei HG8245H5',
                'plan_type': Customer.PlanType.ENTERPRISE,
                'status': Customer.VisualStatus.HEALTHY,
                'latitude': 3.8680,
                'longitude': 11.5180,
                'last_ping_ms': 12.4,
                'last_optical_power_dbm': -18.4,
                'is_online': True
            }
        )

        cust2, _ = Customer.objects.get_or_create(
            account_number='CUST-CM-8802',
            defaults={
                'full_name': 'Hôtel Hilton Yaoundé',
                'phone_number': '+237 2 22 23 30 00',
                'email': 'it@hilton-yde.com',
                'address': 'Boulevard du 20 Mai, Centre-Ville, Yaoundé',
                'pop_node': pop2,
                'cpe_serial_number': 'ONT-NK-44122',
                'cpe_model': 'Nokia G-240W-A',
                'plan_type': Customer.PlanType.ENTERPRISE,
                'status': Customer.VisualStatus.HEALTHY,
                'latitude': 3.8655,
                'longitude': 11.5160,
                'last_ping_ms': 14.1,
                'last_optical_power_dbm': -19.2,
                'is_online': True
            }
        )

        # -------------------------------------------------------------------
        # 5. Template Customer Profiles for Android App simulation
        # -------------------------------------------------------------------
        # Automatically register a customer profile matching client code 'DEMO-CLIENT-001'
        # so the user can immediately test the Android application heartbeat
        demo_user, created = User.objects.get_or_create(
            email='demo_client@netguard.local',
            defaults={
                'full_name': 'Abonné Démo NetGuard',
                'role': UserRole.CUSTOMER,
                'phone_number': '+237 6 55 55 55 55',
                'region': 'Douala, Akwa'
            }
        )
        if created:
            demo_user.set_password('demo123')
            demo_user.save()

        # Link this user to cust1 for demonstration link
        cust1.user = demo_user
        cust1.save()

        CustomerProfile.objects.get_or_create(
            user=demo_user,
            defaults={
                'customer': cust1,
                'client_code': 'DEMO-CLIENT-001',
                'city': 'Douala',
                'neighborhood': 'Akwa',
                'latitude': 4.0483,
                'longitude': 9.6925,
                'device_model': 'Simulator Mode',
                'monitored_wifi_ssids': 'Camtel_Home_Optic,NetGuard_WiFi'
            }
        )

        # -------------------------------------------------------------------
        # 6. Template Incident
        # -------------------------------------------------------------------
        self.stdout.write('Seeding incidents...')
        incident, _ = Incident.objects.get_or_create(
            incident_number='INC-CMR-2026-00001',
            defaults={
                'title': 'Rupture de Câble Optique Principal — Boulevard du 20 Mai',
                'description': 'Panne collective provoquée par des travaux de terrassement sur le câble de transport.',
                'severity': IncidentSeverity.HIGH,
                'category': IncidentCategory.FIBER_CUT,
                'stage': IncidentStage.TECH_ASSIGNED,
                'pop_node': pop2,
                'region_name': 'Centre-Ville, Yaoundé',
                'affected_customers_count': 12,
                'probable_cause': 'Sectionnement physique de câble optique 144 FO.',
                'ai_confidence_score': 0.95,
                'is_grouped_master': True,
                'grouped_reports_count': 4,
                'internal_notes': ["Câble d'alimentation sectionné près du rond-point.", "Technicien en route avec soudeuse optique."],
                'assigned_technician_name': 'Alexandre Mercer',
                'detected_at': timezone.now() - timezone.timedelta(hours=2)
            }
        )

        # Keep the incident and the technician work order consistent: an
        # incident marked as assigned must always have an active Assignment.
        assignment = Assignment.objects.filter(
            incident=incident,
            technician=tech_profile_2,
        ).exclude(status=Assignment.AssignmentStatus.CANCELLED).first()
        if not assignment:
            assignment = Assignment.objects.create(
                incident=incident,
                technician=tech_profile_2,
                status=Assignment.AssignmentStatus.ACCEPTED,
                dispatch_notes='Affectation initiale NOC — intervention fibre sur le Boulevard du 20 Mai.',
                accepted_at=timezone.now() - timezone.timedelta(hours=1.5),
            )

        if assignment.status in [
            Assignment.AssignmentStatus.ACCEPTED,
            Assignment.AssignmentStatus.EN_ROUTE,
            Assignment.AssignmentStatus.ON_SITE,
            Assignment.AssignmentStatus.IN_PROGRESS,
        ]:
            tech_profile_2.status = TechnicianStatus.ASSIGNED
            tech_profile_2.active_incident = incident
            tech_profile_2.active_incident_number = incident.incident_number
            tech_profile_2.save(update_fields=['status', 'active_incident', 'active_incident_number', 'updated_at'])

        # Add timeline events
        TimelineEvent.objects.get_or_create(
            incident=incident,
            stage=IncidentStage.POSSIBLE_ISSUE,
            defaults={
                'title': 'Alarmes de perte de signal reçues',
                'description': 'Perte de porteuse optique signalée sur 4 ONTs simultanément.',
                'author': 'Système de Supervision',
                'timestamp': timezone.now() - timezone.timedelta(hours=2)
            }
        )

        TimelineEvent.objects.get_or_create(
            incident=incident,
            stage=IncidentStage.CONFIRMED,
            defaults={
                'title': 'Incident confirmé collectivement',
                'description': 'Outage groupé validé par la cellule de supervision NOC.',
                'author': 'Emmanuel Mbarga (NOC Dispatcher)',
                'timestamp': timezone.now() - timezone.timedelta(hours=1.8)
            }
        )

        self.stdout.write(self.style.SUCCESS('Successfully seeded NetGuard data!'))
