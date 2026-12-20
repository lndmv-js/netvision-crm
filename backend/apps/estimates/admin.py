from django import forms
from django.contrib import admin, messages
from django.db import models

from apps.catalog.formatting import money

from .models import Estimate, EstimateLine, SystemType


@admin.register(SystemType)
class SystemTypeAdmin(admin.ModelAdmin):
    list_display = ["name", "short_name", "code", "sort_order"]
    list_editable = ["sort_order"]


class EstimateLineInline(admin.TabularInline):
    model = EstimateLine
    extra = 3
    fields = [
        "section", "position", "product", "name", "unit", "quantity",
        "sale_price", "amount_display", "supplier", "purchase_price", "margin_display",
    ]
    readonly_fields = ["amount_display", "margin_display"]
    autocomplete_fields = ["product", "supplier"]
    formfield_overrides = {
        models.CharField: {"widget": forms.TextInput(attrs={"size": 40})},
        models.DecimalField: {"widget": forms.NumberInput(attrs={"style": "width:7em"})},
        models.PositiveIntegerField: {"widget": forms.NumberInput(attrs={"style": "width:3em"})},
    }

    @admin.display(description="сумма")
    def amount_display(self, obj):
        return money(obj.amount) if obj.pk else "—"

    @admin.display(description="маржа")
    def margin_display(self, obj):
        return money(obj.margin) if obj.pk else "—"


@admin.register(Estimate)
class EstimateAdmin(admin.ModelAdmin):
    list_display = ["__str__", "date", "systems_display", "total_display", "prepayment_display", "margin_display"]
    list_filter = ["systems", "date"]
    search_fields = ["number", "client_name", "object_name", "object_address"]
    date_hierarchy = "date"
    inlines = [EstimateLineInline]
    formfield_overrides = {models.ManyToManyField: {"widget": forms.CheckboxSelectMultiple}}
    readonly_fields = [
        "materials_total_display", "labor_total_display", "total_display",
        "prepayment_display", "remainder_display",
        "purchase_total_display", "margin_display", "missing_purchase_display",
    ]
    fieldsets = [
        (None, {"fields": ["number", "date", "systems"]}),
        ("Заказчик и объект", {"fields": ["client_name", "object_name", "object_address"]}),
        ("Итоги", {"fields": [
            "materials_total_display", "labor_total_display", "total_display",
            "prepayment_percent", "prepayment_manual", "prepayment_display", "remainder_display",
        ]}),
        ("Маржа (видно только вам)", {"fields": [
            "purchase_total_display", "margin_display", "missing_purchase_display",
        ]}),
        (None, {"fields": ["note"]}),
    ]

    actions = ["fill_purchase_prices"]

    def get_queryset(self, request):
        return super().get_queryset(request).prefetch_related("lines", "systems")

    @admin.action(description="Подтянуть закупочные цены в пустые строки")
    def fill_purchase_prices(self, request, queryset):
        updated = sum(estimate.fill_missing_purchase_prices() for estimate in queryset)
        self.message_user(request, f"Обновлено строк: {updated}.")

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        estimate = form.instance
        if estimate.prepayment > estimate.total:
            messages.warning(
                request,
                f"Предоплата {money(estimate.prepayment)} сом больше итога сметы {money(estimate.total)} сом.",
            )
        if estimate.lines_without_purchase_price:
            messages.info(
                request,
                f"Строк материалов без закупочной цены: {estimate.lines_without_purchase_price}. "
                "Маржа по ним не считается.",
            )

    @admin.display(description="системы")
    def systems_display(self, obj):
        return ", ".join(str(s) for s in obj.systems.all()) or "—"

    @admin.display(description="итого по материалам")
    def materials_total_display(self, obj):
        return f"{money(obj.materials_total)} сом"

    @admin.display(description="итого по трудозатратам")
    def labor_total_display(self, obj):
        return f"{money(obj.labor_total)} сом"

    @admin.display(description="общий итог")
    def total_display(self, obj):
        return f"{money(obj.total)} сом"

    @admin.display(description="предоплата")
    def prepayment_display(self, obj):
        return f"{money(obj.prepayment)} сом"

    @admin.display(description="остаток")
    def remainder_display(self, obj):
        return f"{money(obj.remainder)} сом"

    @admin.display(description="закупка материалов")
    def purchase_total_display(self, obj):
        return f"{money(obj.purchase_total)} сом"

    @admin.display(description="маржа на материалах")
    def margin_display(self, obj):
        return f"{money(obj.materials_margin)} сом"

    @admin.display(description="строк без закупочной цены")
    def missing_purchase_display(self, obj):
        return obj.lines_without_purchase_price
