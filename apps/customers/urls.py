from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import CustomerViewSet, POPNodeViewSet, ClientStatusView

router = DefaultRouter()
# NOTE: 'pop-nodes' must be registered before the catch-all '' customer
# prefix, otherwise the customer detail route (^(?P<pk>[^/.]+)/$) shadows
# it and /customers/pop-nodes/ returns 404.
router.register('pop-nodes', POPNodeViewSet, basename='pop-node')
router.register('', CustomerViewSet, basename='customer')

urlpatterns = [
    # Android client status check (no auth required)
    path('clients/<str:code>/status/', ClientStatusView.as_view(), name='client-status'),
    path('', include(router.urls)),
]
