from django import forms
from django.contrib import admin, messages
from django.db import models
from django.forms.models import BaseInlineFormSet
from django.urls import reverse
from django.utils.html import format_html

from apps.catalog.formatting import money

from .models import Estimate, LaborLine, MaterialLine

NARROW = {
    models.CharField: {"widget": forms.TextInput(attrs={"size": 45})},
    models.DecimalField: {"widget": forms.NumberInput(attrs={"style": "width:7em"})},
    models.PositiveIntegerField: {"widget": forms.NumberInput(attrs={"style": "width:3em"})},
}


class SectionFormSet(BaseInlineFormSet):
    """Обе таблицы — строки одной модели; свой префикс, чтобы формы не путались."""

    @classmethod
    def get_default_prefix(cls):
        return cls.model._meta.model_name


class PlainRelatedMixin:
    """Без иконок «добавить / изменить / удалить / открыть» рядом с полями выбора."""

    def formfield_for_dbfield(self, db_field, request, **kwargs):
        field = super().formfield_for_dbfield(db_field, request, **kwargs)
        widget = getattr(field, "widget", None)
        for attr in ("can_add_related", "can_change_related", "can_delete_related", "can_view_related"):
            if hasattr(widget, attr):
                setattr(widget, attr, False)
        return field


class MaterialLineInline(PlainRelatedMixin, admin.TabularInline):
    model = MaterialLine
    formset = SectionFormSet
    extra = 3
    fields = [
        "position", "product", "name", "unit", "quantity", "sale_price", "amount_display",
        "supplier", "purchase_price", "margin_display",
    ]
    readonly_fields = ["position", "amount_display", "margin_display"]
    autocomplete_fields = ["product", "supplier"]
    formfield_overrides = NARROW

    @admin.display(description="сумма")
    def amount_display(self, obj):
        return money(obj.amount) if obj.pk else "—"

    @admin.display(description="маржа")
    def margin_display(self, obj):
        return money(obj.margin) if obj.pk else "—"


class LaborLineInline(PlainRelatedMixin, admin.TabularInline):
    model = LaborLine
    formset = SectionFormSet
    extra = 3
    fields = ["position", "product", "name", "unit", "quantity", "sale_price", "amount_display"]
    readonly_fields = ["position", "amount_display"]
    autocomplete_fields = ["product"]
    formfield_overrides = NARROW

    @admin.display(description="сумма")
    def amount_display(self, obj):
        return money(obj.amount) if obj.pk else "—"


@admin.register(Estimate)
class EstimateAdmin(admin.ModelAdmin):
    """Смета открывается из карточки объекта; в меню отдельно не показывается."""

    list_display = ["project", "date", "total_display"]
    search_fields = ["project__number", "project__name", "project__client__name"]
    autocomplete_fields = ["project"]
    inlines = [MaterialLineInline, LaborLineInline]
    readonly_fields = ["project_info"]
    actions = ["fill_purchase_prices"]

    def get_model_perms(self, request):
        return {}

    def render_change_form(self, request, context, *args, **kwargs):
        context["show_save_and_add_another"] = False
        return super().render_change_form(request, context, *args, **kwargs)

    def get_fieldsets(self, request, obj=None):
        head = ["project_info", "date"] if obj else ["project", "date"]
        return [
            (None, {"fields": head}),
            ("Оплата", {"fields": ["prepayment_percent", "prepayment_manual"]}),
            (None, {"fields": ["note"]}),
        ]

    def get_queryset(self, request):
        return (
            super().get_queryset(request)
            .select_related("project__client")
            .prefetch_related("lines", "project__systems")
        )

    def get_changeform_initial_data(self, request):
        initial = super().get_changeform_initial_data(request)
        if "project" in request.GET:
            initial["project"] = request.GET["project"]
        return initial

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        estimate = form.instance
        if estimate.prepayment > estimate.total:
            messages.warning(
                request,
                f"Предоплата {money(estimate.prepayment)} сом больше итога сметы {money(estimate.total)} сом.",
            )

    def response_post_save_change(self, request, obj):
        return self._back_to_project(obj)

    def response_post_save_add(self, request, obj):
        return self._back_to_project(obj)

    def _back_to_project(self, obj):
        from django.http import HttpResponseRedirect

        return HttpResponseRedirect(reverse("admin:projects_project_change", args=[obj.project_id]))

    @admin.action(description="Подтянуть закупочные цены в пустые строки")
    def fill_purchase_prices(self, request, queryset):
        updated = sum(estimate.fill_missing_purchase_prices() for estimate in queryset)
        self.message_user(request, f"Обновлено строк: {updated}.")

    @admin.display(description="объект")
    def project_info(self, obj):
        p = obj.project
        url = reverse("admin:projects_project_change", args=[p.pk])
        systems = ", ".join(str(s) for s in p.systems.all()) or "—"
        return format_html(
            '<a href="{}"><b>№{} · {}</b></a><br>{}<br>Заказчик: {}<br>Системы: {}',
            url, p.number, p.name, p.address, p.client, systems,
        )

    @admin.display(description="общий итог")
    def total_display(self, obj):
        return f"{money(obj.total)} сом"
