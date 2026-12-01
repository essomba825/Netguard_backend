from django.contrib import admin
from .models import POPNode, Customer, CustomerProfile

@admin.register(POPNode)
class POPNodeAdmin(admin.ModelAdmin):
    list_display = ('code', 'name', 'node_type', 'status', 'connected_subscribers_count', 'capacity_gbps', 'updated_at')
    list_filter = ('node_type', 'status')
    search_fields = ('name', 'code', 'address')
    ordering = ('code',)

@admin.register(Customer)
class CustomerAdmin(admin.ModelAdmin):
    list_display = (
        'account_number',
        'full_name',
        'phone_number',
        'email',
        'pop_node',
        'plan_type',
        'status',
        'is_online',
        'last_seen_at'
    )
    list_filter = ('status', 'plan_type', 'is_online', 'pop_node')
    search_fields = ('account_number', 'full_name', 'phone_number', 'email', 'cpe_serial_number')
    raw_id_fields = ('user', 'active_incident')
    ordering = ('account_number',)

@admin.register(CustomerProfile)
class CustomerProfileAdmin(admin.ModelAdmin):
    list_display = ('client_code', 'user', 'customer', 'city', 'neighborhood', 'device_model', 'created_at')
    list_filter = ('city', 'neighborhood')
    search_fields = ('client_code', 'user__full_name', 'device_model', 'monitored_wifi_ssids')
    raw_id_fields = ('user', 'customer')
    ordering = ('-created_at',)
