from django.urls import path
from .views import TelemetryHeartbeatView

urlpatterns = [
    path('heartbeat/', TelemetryHeartbeatView.as_view(), name='telemetry-heartbeat'),
]
