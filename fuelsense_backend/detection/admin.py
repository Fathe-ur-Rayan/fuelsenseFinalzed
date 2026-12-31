from django.contrib import admin, messages
from django.utils import timezone

from .models import Station, QueueStatus, FuelPrice, UserProfile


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


@admin.register(UserProfile)
class UserProfileAdmin(admin.ModelAdmin):
    """Owner approval queue.

    Anyone can REQUEST to manage a station when they sign up, but they get no
    access to staff data or the owner dashboard until an administrator approves
    them here. Verify the person (call the station, check ownership documents)
    before approving.
    """

    list_display = [
        "user", "phone", "email", "owned_station",
        "owner_status_label", "owner_approved", "created_at",
    ]
    list_filter = ["is_station_owner", "owner_approved", "owned_station"]
    search_fields = ["phone", "email", "user__username", "user__first_name", "user__last_name"]
    readonly_fields = ["owner_approved_at", "created_at"]
    actions = ["approve_owners", "reject_owners"]

    @admin.display(description="Owner status")
    def owner_status_label(self, obj):
        return obj.owner_status

    @admin.action(description="Approve selected station owner requests")
    def approve_owners(self, request, queryset):
        count = queryset.filter(
            is_station_owner=True, owned_station__isnull=False,
        ).update(owner_approved=True, owner_approved_at=timezone.now())
        self.message_user(
            request, f"{count} station owner request(s) approved.", messages.SUCCESS,
        )

    @admin.action(description="Reject selected station owner requests")
    def reject_owners(self, request, queryset):
        count = queryset.filter(is_station_owner=True).update(
            is_station_owner=False, owner_approved=False,
            owner_approved_at=None, owned_station=None,
        )
        self.message_user(
            request, f"{count} station owner request(s) rejected.", messages.WARNING,
        )
