from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import TechnicianViewSet, AssignmentViewSet

router = DefaultRouter()
router.register('assignments', AssignmentViewSet, basename='assignment')
router.register('', TechnicianViewSet, basename='technician')

urlpatterns = [
    path('', include(router.urls)),
]
