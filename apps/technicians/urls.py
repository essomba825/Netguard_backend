from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import TechnicianViewSet, AssignmentViewSet

# Explicit routes FIRST: the router's catch-all detail route
# `^(?P<pk>[^/.]+)/$` would otherwise shadow `me/...` actions that contain
# more than one path segment (e.g. me/claim, me/available-incidents).
technician_view = TechnicianViewSet.as_view({
    'get': 'me',
})
my_assignments_view = TechnicianViewSet.as_view({
    'get': 'my_assignments',
})
available_incidents_view = TechnicianViewSet.as_view({
    'get': 'available_incidents',
})
claim_incident_view = TechnicianViewSet.as_view({
    'post': 'claim_incident',
})

router = DefaultRouter()
router.register('assignments', AssignmentViewSet, basename='assignment')
router.register('', TechnicianViewSet, basename='technician')

urlpatterns = [
    path('me/available-incidents/', available_incidents_view, name='technician-available-incidents'),
    path('me/claim/', claim_incident_view, name='technician-claim'),
    path('me/assignments/', my_assignments_view, name='technician-my-assignments'),
    path('me/', technician_view, name='technician-me'),
    path('', include(router.urls)),
]
