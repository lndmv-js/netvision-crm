from django import forms
from django.contrib import admin
from django.db import models
from django.db.models import Count, Q
from django.utils.html import format_html, format_html_join

from .formatting import money
from .models import Category, MarkupTier, Material, PriceHistory, Product, Supplier, SupplierOffer, Work


class MarkupTierInline(admin.TabularInline):
    model = MarkupTier
    extra = 1


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ["name", "kind", "systems_display", "tiers_display", "products_count", "sort_order"]
    list_editable = ["sort_order"]
    list_filter = ["kind", "systems"]
    search_fields = ["name"]
    fields = ["name", "kind", "systems", "sort_order"]
    inlines = [MarkupTierInline]
    formfield_overrides = {models.ManyToManyField: {"widget": forms.CheckboxSelectMultiple}}

    def get_queryset(self, request):
        return (
            super().get_queryset(request)
            .annotate(_products=Count("products"))
            .prefetch_related("markup_tiers", "systems")
        )

    @admin.display(description="системы")
    def systems_display(self, obj):
        return ", ".join(str(s) for s in obj.systems.all()) or "все"

    @admin.display(description="ступени наценки")
    def tiers_display(self, obj):
        tiers = list(obj.markup_tiers.all())
        if not tiers:
            return "—"
        return "; ".join(f"от {money(t.price_from)} — {t.percent.normalize():f}%" for t in tiers)

    @admin.display(description="товаров", ordering="_products")
    def products_count(self, obj):
        return obj._products


class SupplierOfferInline(admin.TabularInline):
    model = SupplierOffer
    extra = 1
    fields = ["supplier", "supplier_sku", "supplier_name", "price", "price_updated_at", "is_active", "margin_display"]
    readonly_fields = ["margin_display"]
    autocomplete_fields = ["supplier"]

    @admin.display(description="маржа при закупке здесь")
    def margin_display(self, obj):
        if not obj.pk or obj.product_id is None:
            return "—"
        sale = obj.product.sale_price
        if sale is None:
            return "—"
        return f"{money(sale - obj.price)} сом"


# Откуда пришёл запрос автодополнения → какие позиции показывать.
AUTOCOMPLETE_KIND = {
    "materialline": Category.Kind.MATERIAL,
    "laborline": Category.Kind.LABOR,
    "purchaseline": Category.Kind.MATERIAL,
    "supplieroffer": Category.Kind.MATERIAL,
}


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    """Общий список скрыт из меню (там «Товары» и «Работы»), но нужен для автодополнения в сметах."""

    search_fields = ["name", "client_name"]

    def get_model_perms(self, request):
        return {}

    def get_search_results(self, request, queryset, search_term):
        kind = request.GET.get("kind")
        if kind not in Category.Kind.values:
            kind = AUTOCOMPLETE_KIND.get(request.GET.get("model_name", ""))
        if kind:
            queryset = queryset.filter(category__kind=kind)
        queryset = queryset.filter(is_active=True)
        duplicates = False
        estimate_id = request.GET.get("estimate", "")
        if estimate_id.isdigit():
            from apps.estimates.models import Estimate

            systems = Estimate.objects.filter(pk=estimate_id).values_list("systems", flat=True)
            # Товары систем КП + общие категории (без систем: кабель, крепёж).
            queryset = queryset.filter(
                Q(category__systems__in=list(systems)) | Q(category__systems__isnull=True)
            )
            duplicates = True
        queryset, more_duplicates = super().get_search_results(request, queryset, search_term)
        return queryset, duplicates or more_duplicates


@admin.register(Material)
class MaterialAdmin(admin.ModelAdmin):
    list_display = [
        "name", "category", "unit", "price_mode",
        "sale_price_display", "max_purchase_display", "margin_display", "offers_count", "is_active",
    ]
    list_filter = ["category__systems", "category", "price_mode", "is_test_act_device", "maintenance_group", "is_active"]
    search_fields = ["name", "client_name"]
    inlines = [SupplierOfferInline]
    readonly_fields = ["price_breakdown", "created_at", "updated_at"]
    fieldsets = [
        (None, {"fields": ["name", "category", "unit", "is_active"]}),
        ("Для клиента (в КП и договоре)", {"fields": ["client_name", "specs"]}),
        ("Цена клиенту", {"fields": ["price_mode", "custom_markup_percent", "fixed_price", "price_breakdown"]}),
        ("Для документов", {"fields": ["is_test_act_device", "maintenance_group"]}),
        (None, {"fields": ["note", "created_at", "updated_at"]}),
    ]

    OWNER_ONLY = {"max_purchase_display", "margin_display", "offers_count", "price_breakdown"}

    def get_queryset(self, request):
        return (
            super().get_queryset(request)
            .select_related("category")
            .annotate(_offers=Count("offers"))
        )

    @staticmethod
    def _owner(request):
        return request.user.has_perm("estimates.view_margin")

    def get_list_display(self, request):
        fields = super().get_list_display(request)
        return fields if self._owner(request) else [f for f in fields if f not in self.OWNER_ONLY]

    def get_fieldsets(self, request, obj=None):
        fieldsets = super().get_fieldsets(request, obj)
        if self._owner(request):
            return fieldsets
        # координатор: цена клиенту без закупок и расчёта
        return [
            (name, {**opts, "fields": [f for f in opts["fields"] if f not in self.OWNER_ONLY]})
            for name, opts in fieldsets
        ]

    def get_inlines(self, request, obj):
        return self.inlines if self._owner(request) else []

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "category":
            kwargs["queryset"] = Category.objects.filter(kind=Category.Kind.MATERIAL)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    @admin.display(description="цена клиенту")
    def sale_price_display(self, obj):
        return money(obj.sale_price)

    @admin.display(description="закупка (макс.)")
    def max_purchase_display(self, obj):
        return money(obj.max_purchase_price())

    @admin.display(description="маржа (мин.)")
    def margin_display(self, obj):
        return money(obj.sale_price_info().margin)

    @admin.display(description="магазинов", ordering="_offers")
    def offers_count(self, obj):
        return obj._offers

    @admin.display(description="расчёт цены")
    def price_breakdown(self, obj):
        if not obj.pk:
            return "Сохраните товар, чтобы увидеть расчёт."
        info = obj.sale_price_info()
        head = format_html(
            "<b>{} сом</b> — {}{}{}",
            money(info.sale_price),
            info.source,
            format_html("; база (самая дорогая закупка): {} сом", money(info.base_purchase_price))
            if info.base_purchase_price is not None else "",
            format_html("; наценка {}%", info.markup_percent.normalize()) if info.markup_percent is not None else "",
        )
        offers = obj.offers.filter(is_active=True).select_related("supplier").order_by("price")
        if not offers or info.sale_price is None:
            return head
        rows = format_html_join(
            "",
            "<tr><td>{}</td><td>{}</td><td>{}</td><td>{}</td></tr>",
            (
                (
                    o.supplier.name,
                    money(o.price),
                    money(info.sale_price - o.price),
                    f"{((info.sale_price - o.price) / o.price * 100):.1f}%" if o.price else "—",
                )
                for o in offers
            ),
        )
        return format_html(
            "{}<table style='margin-top:8px'><tr><th>магазин</th><th>закупка</th>"
            "<th>маржа, сом</th><th>наценка факт.</th></tr>{}</table>",
            head,
            rows,
        )


@admin.register(Work)
class WorkAdmin(admin.ModelAdmin):
    list_display = ["name", "category", "unit", "price_display", "is_active"]
    list_filter = ["category", "is_active"]
    search_fields = ["name"]
    fields = ["name", "category", "unit", "fixed_price", "is_active", "note"]

    def get_form(self, request, obj=None, **kwargs):
        form = super().get_form(request, obj, **kwargs)
        form.base_fields["fixed_price"].required = True
        form.base_fields["fixed_price"].label = "цена, сом"
        return form

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "category":
            kwargs["queryset"] = Category.objects.filter(kind=Category.Kind.LABOR)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def save_model(self, request, obj, form, change):
        obj.price_mode = Product.PriceMode.FIXED
        super().save_model(request, obj, form, change)

    @admin.display(description="цена")
    def price_display(self, obj):
        return f"{money(obj.fixed_price)} сом"


@admin.register(Supplier)
class SupplierAdmin(admin.ModelAdmin):
    list_display = ["name", "phone", "address", "offers_count", "is_active"]
    search_fields = ["name"]
    list_filter = ["is_active"]

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(_offers=Count("offers"))

    @admin.display(description="позиций в прайсе", ordering="_offers")
    def offers_count(self, obj):
        return obj._offers


class PriceHistoryInline(admin.TabularInline):
    model = PriceHistory
    extra = 0
    can_delete = False
    readonly_fields = ["recorded_on", "price", "created_at"]

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(SupplierOffer)
class SupplierOfferAdmin(admin.ModelAdmin):
    """Цены вводятся в карточке товара; отдельный список скрыт из меню (понадобится для импорта прайсов)."""

    def get_model_perms(self, request):
        return {}

    list_display = ["product", "supplier", "supplier_sku", "price", "price_updated_at", "is_active"]
    list_filter = ["supplier", "is_active", ("product", admin.EmptyFieldListFilter)]
    search_fields = ["product__name", "supplier_name", "supplier_sku"]
    autocomplete_fields = ["supplier", "product"]
    inlines = [PriceHistoryInline]
