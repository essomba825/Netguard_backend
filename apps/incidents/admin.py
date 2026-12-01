from django.contrib import admin
from .models import Incident, TimelineEvent, CustomerReport

class TimelineEventInline(admin.TabularInline):
    model = TimelineEvent
    extra = 1
    readonly_fields = ('timestamp',)
    ordering = ('timestamp',)

@admin.register(Incident)
class IncidentAdmin(admin.ModelAdmin):
    list_display = (
        'incident_number',
        'title',
        'severity',
        'category',
        'stage',
        'affected_customers_count',
        'detected_at',
        'resolved_at'
    )
    list_filter = ('severity', 'category', 'stage', 'detected_at')
    search_fields = ('incident_number', 'title', 'description', 'probable_cause', 'assigned_technician_name')
    raw_id_fields = ('pop_node',)
    inlines = [TimelineEventInline]
    ordering = ('-detected_at',)

@admin.register(TimelineEvent)
class TimelineEventAdmin(admin.ModelAdmin):
    list_display = ('incident', 'stage', 'title', 'author', 'timestamp')
    list_filter = ('stage', 'author', 'timestamp')
    search_fields = ('incident__incident_number', 'title', 'description')
    raw_id_fields = ('incident',)
    ordering = ('-timestamp',)

@admin.register(CustomerReport)
class CustomerReportAdmin(admin.ModelAdmin):
    list_display = (
        'client_code',
        'customer',
        'source',
        'status',
        'is_online',
        'fault_type',
        'latency_ms',
        'reported_at',
        'incident'
    )
    list_filter = ('source', 'status', 'is_online', 'fault_type', 'reported_at')
    search_fields = ('client_code', 'ip_address', 'customer__full_name', 'idempotency_key')
    raw_id_fields = ('customer', 'incident')
    ordering = ('-reported_at',)
