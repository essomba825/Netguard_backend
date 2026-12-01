from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import CustomerViewSet, POPNodeViewSet, ClientStatusView

router = DefaultRouter()
router.register('', CustomerViewSet, basename='customer')
router.register('pop-nodes', POPNodeViewSet, basename='pop-node')

urlpatterns = [
    # Android client status check (no auth required)
    path('clients/<str:code>/status/', ClientStatusView.as_view(), name='client-status'),
    path('', include(router.urls)),
]
