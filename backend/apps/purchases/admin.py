from django.contrib import admin

from apps.catalog.formatting import money

from .models import Purchase, PurchaseLine


class PurchaseLineInline(admin.TabularInline):
    model = PurchaseLine
    extra = 3
    autocomplete_fields = ["product"]
    fields = ["product", "quantity", "price", "amount_display", "serial_numbers"]
    readonly_fields = ["amount_display"]

    @admin.display(description="сумма")
    def amount_display(self, obj):
        return money(obj.amount) if obj.pk else "—"


@admin.register(Purchase)
class PurchaseAdmin(admin.ModelAdmin):
    list_display = ["__str__", "supplier", "estimate", "total_display"]
    list_filter = ["supplier", "date"]
    search_fields = ["document_number", "supplier__name", "lines__product__name", "lines__serial_numbers"]
    date_hierarchy = "date"
    autocomplete_fields = ["supplier", "estimate"]
    inlines = [PurchaseLineInline]
    readonly_fields = ["total_display"]

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("supplier", "estimate").prefetch_related("lines")

    @admin.display(description="сумма")
    def total_display(self, obj):
        return f"{money(obj.total)} сом" if obj.pk else "—"
