from django.contrib import admin
from .models import Station, QueueStatus, FuelPrice

@admin.register(Station)
class StationAdmin(admin.ModelAdmin):
    list_display = ["name", "address", "total_pumps", "is_active"]

@admin.register(QueueStatus)
class QueueAdmin(admin.ModelAdmin):
    list_display = ["station", "vehicle_count", "congestion_level", "timestamp"]
    list_filter = ["congestion_level", "station"]

@admin.register(FuelPrice)
class FuelPriceAdmin(admin.ModelAdmin):
    list_display = ["fuel_type", "price_per_liter", "effective_from", "source_url", "updated_at"]
    list_filter = ["fuel_type", "effective_from"]
    ordering = ["fuel_type", "-effective_from"]