from django.urls import path
from .monitoring_views import MonitoringOverviewView, EventStreamView

urlpatterns = [
    path('overview/', MonitoringOverviewView.as_view(), name='monitoring-overview'),
    path('events/stream/', EventStreamView.as_view(), name='event-stream'),
]
