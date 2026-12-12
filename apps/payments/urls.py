from django.urls import include, path
from rest_framework.routers import DefaultRouter
from .views import InvoiceViewSet, PaymentViewSet, SubscriptionPlanViewSet

router = DefaultRouter()
router.register('plans', SubscriptionPlanViewSet, basename='billing-plan')
router.register('invoices', InvoiceViewSet, basename='billing-invoice')
router.register('payments', PaymentViewSet, basename='billing-payment')

urlpatterns = [path('', include(router.urls))]
