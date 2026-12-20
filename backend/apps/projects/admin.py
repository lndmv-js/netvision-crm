from django import forms
from django.contrib import admin
from django.db import models
from django.urls import reverse
from django.utils.html import format_html

from apps.catalog.formatting import money

from .models import Project, SystemType


@admin.register(SystemType)
class SystemTypeAdmin(admin.ModelAdmin):
    """Справочник систем в меню не показывается: системы выбираются в карточке объекта."""

    list_display = ["name", "short_name", "code", "sort_order"]
    list_editable = ["sort_order"]

    def get_model_perms(self, request):
        return {}


def estimate_link(project):
    """Ссылка «Открыть смету» или «Создать смету» для объекта."""
    estimate = getattr(project, "estimate", None)
    if estimate is not None:
        url = reverse("admin:estimates_estimate_change", args=[estimate.pk])
        return format_html('<a href="{}">Смета: {} сом</a>', url, money(estimate.total))
    url = reverse("admin:estimates_estimate_add") + f"?project={project.pk}"
    return format_html('<a class="addlink" href="{}">Создать смету</a>', url)


@admin.register(Project)
class ProjectAdmin(admin.ModelAdmin):
    list_display = ["number", "date", "name", "client", "address", "systems_display", "estimate_col"]
    list_display_links = ["number", "name"]
    list_filter = ["systems", "date"]
    search_fields = ["number", "name", "address", "client__name", "contact_person", "contact_phone"]
    date_hierarchy = "date"
    autocomplete_fields = ["client"]
    readonly_fields = ["number", "documents"]
    formfield_overrides = {models.ManyToManyField: {"widget": forms.CheckboxSelectMultiple}}
    fieldsets = [
        (None, {"fields": ["number", "date", "systems"]}),
        ("Заказчик", {"fields": ["client", "contact_person", "contact_phone"]}),
        ("Объект", {"fields": ["name", "address", "note"]}),
        ("Документы", {"fields": ["documents"]}),
    ]

    def get_queryset(self, request):
        return (
            super().get_queryset(request)
            .select_related("client", "estimate")
            .prefetch_related("systems", "estimate__lines")
        )

    def response_add(self, request, obj, post_url_continue=None):
        # После создания объекта сразу открываем его карточку: оттуда — «Создать смету».
        if "_addanother" not in request.POST:
            request.POST = request.POST.copy()
            request.POST["_continue"] = "1"
        return super().response_add(request, obj, post_url_continue)

    def get_fieldsets(self, request, obj=None):
        if obj is None:  # документы появляются после сохранения объекта
            return [fs for fs in self.fieldsets if fs[0] != "Документы"]
        return self.fieldsets

    @admin.display(description="системы")
    def systems_display(self, obj):
        return ", ".join(str(s) for s in obj.systems.all()) or "—"

    @admin.display(description="смета")
    def estimate_col(self, obj):
        return estimate_link(obj)

    @admin.display(description="документы объекта")
    def documents(self, obj):
        return format_html(
            "{}<br><span style='color:#888'>Договор и акты — следующий шаг (модуль документов).</span>",
            estimate_link(obj),
        )
