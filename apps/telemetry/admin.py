from django.contrib import admin
from .models import TelemetryLog

@admin.register(TelemetryLog)
class TelemetryLogAdmin(admin.ModelAdmin):
    list_display = (
        'client_code',
        'customer',
        'is_online',
        'fault_type',
        'connection_type',
        'latency_ms',
        'probe_failure_pct',
        'signal_strength_pct',
        'timestamp'
    )
    list_filter = ('is_online', 'fault_type', 'connection_type', 'timestamp')
    search_fields = ('client_code', 'ip_address', 'customer__full_name')
    readonly_fields = ('id', 'timestamp')
    date_hierarchy = 'timestamp'
    ordering = ('-timestamp',)
