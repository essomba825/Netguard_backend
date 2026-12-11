from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import (
    NotificationHistoryViewSet, SendBroadcastView, AnnouncementViewSet,
    GatewayRegisterView, GatewayInboundView, GatewaySentSMSView, GatewaySentSMSLogListView,
    GatewayPendingOutboundView, GatewayOutboundStatusView
)

router = DefaultRouter()
router.register('history', NotificationHistoryViewSet, basename='notification-history')
router.register('announcements', AnnouncementViewSet, basename='announcement')

urlpatterns = [
    path('send/', SendBroadcastView.as_view(), name='send-broadcast'),

    # Gateway API endpoints (Android SMS Gateway Bridge)
    path('gateway/register/', GatewayRegisterView.as_view(), name='gateway-register'),
    path('gateway/inbound/', GatewayInboundView.as_view(), name='gateway-inbound'),
    path('gateway/outbound/sent/', GatewaySentSMSView.as_view(), name='gateway-outbound-sent'),
    path('gateway/logs/', GatewaySentSMSLogListView.as_view(), name='gateway-sms-logs'),
    path('gateway/outbound/pending/', GatewayPendingOutboundView.as_view(), name='gateway-outbound-pending'),
    path('gateway/outbound/<uuid:pk>/status/', GatewayOutboundStatusView.as_view(), name='gateway-outbound-status'),

    path('', include(router.urls)),
]
