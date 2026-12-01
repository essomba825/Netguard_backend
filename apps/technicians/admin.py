from django.contrib import admin
from .models import TechnicianProfile, Assignment

@admin.register(TechnicianProfile)
class TechnicianProfileAdmin(admin.ModelAdmin):
    list_display = (
        'user',
        'status',
        'assigned_vehicle',
        'assigned_region',
        'completed_interventions_count',
        'active_incident_number',
        'updated_at'
    )
    list_filter = ('status', 'assigned_region')
    search_fields = ('user__full_name', 'assigned_vehicle', 'active_incident_number')
    raw_id_fields = ('user', 'active_incident')
    ordering = ('user__full_name',)

@admin.register(Assignment)
class AssignmentAdmin(admin.ModelAdmin):
    list_display = (
        'incident',
        'technician',
        'status',
        'estimated_arrival',
        'accepted_at',
        'completed_at',
        'created_at'
    )
    list_filter = ('status', 'created_at')
    search_fields = (
        'incident__incident_number',
        'technician__user__full_name',
        'dispatch_notes',
        'technician_notes',
        'resolution_notes'
    )
    raw_id_fields = ('incident', 'technician')
    ordering = ('-created_at',)
