"""
NetGuard Backend — Root URL Configuration
Routes standard resource boundaries and maps client endpoints exactly as expected
by the Android and React frontend applications.
"""
from django.contrib import admin
from django.urls import path, include
from apps.accounts.views import RegisterCustomerView
from apps.customers.views import ClientStatusView
from apps.communications.views import ClientAnnouncementsView
from apps.payments.views import ClientBillingView, ClientPaymentCreateView
from apps.telemetry.views import TelemetryHeartbeatView

admin.site.site_header = "NetGuard — Administration"
admin.site.site_title = "NetGuard Admin"
admin.site.index_title = "Tableau de bord d'administration"

urlpatterns = [
    path('admin/', admin.site.urls),

    # --- Android API Direct Mapping (no auth required) ---
    path('api/v1/clients/register/', RegisterCustomerView.as_view(), name='android-register'),
    path('api/v1/clients/<str:code>/status/', ClientStatusView.as_view(), name='android-status'),
    path('api/v1/clients/<str:code>/announcements/', ClientAnnouncementsView.as_view(), name='android-announcements'),
    path('api/v1/clients/<str:code>/billing/', ClientBillingView.as_view(), name='android-billing'),
    path('api/v1/clients/<str:code>/payments/', ClientPaymentCreateView.as_view(), name='android-payment-create'),
    path('api/v1/telemetry/heartbeat/', TelemetryHeartbeatView.as_view(), name='android-heartbeat'),

    # --- Standard REST API ---
    path('api/v1/', include([
        path('', include('apps.core.urls')),
        path('auth/', include('apps.accounts.urls')),
        path('customers/', include('apps.customers.urls')),
        path('incidents/', include('apps.incidents.urls')),
        path('technicians/', include('apps.technicians.urls')),
        path('telemetry/', include('apps.telemetry.urls')),
        path('communications/', include('apps.communications.urls')),
        path('billing/', include('apps.payments.urls')),
        path('monitoring/', include('apps.core.monitoring_urls')),
        path('ai/', include('apps.ai_proxy.urls')),
    ])),
]
"""
URL Mapping Reference:
---------------------
Android Client App calls:
- POST /api/v1/clients/register/        -> RegisterCustomerView
- POST /api/v1/auth/login/              -> Staff login and Django JWT
- POST /api/v1/auth/google/             -> Firebase Google token exchange for Django JWT
- POST /api/v1/communications/gateway/register/ -> Staff-authenticated gateway provisioning
- POST /api/v1/telemetry/heartbeat/     -> TelemetryHeartbeatView
- GET  /api/v1/clients/{code}/status/   -> ClientStatusView
- GET  /api/v1/clients/{code}/announcements/ -> ClientAnnouncementsView

NOC Dashboard calls:
- GET  /api/v1/monitoring/overview/     -> MonitoringOverviewView
- GET  /api/v1/monitoring/events/stream/ -> EventStreamView (SSE)
- GET/POST/PATCH /api/v1/incidents/     -> IncidentViewSet
- GET/PATCH /api/v1/technicians/        -> TechnicianViewSet
- GET/POST/PATCH/DELETE /api/v1/communications/announcements/ -> AnnouncementViewSet

Technician App calls:
- GET  /api/v1/technicians/me/assignments/ -> my_assignments
- PATCH /api/v1/technicians/assignments/{id}/ -> update status/resolution
"""
