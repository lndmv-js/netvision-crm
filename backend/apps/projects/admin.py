from django import forms
from django.contrib import admin
from django.db import models
from django.urls import reverse
from django.utils.html import format_html, format_html_join

from apps.catalog.formatting import money

from .models import Project, SystemType


@admin.register(SystemType)
class SystemTypeAdmin(admin.ModelAdmin):
    """Справочник систем в меню не показывается: системы выбираются в карточке объекта."""

    list_display = ["name", "short_name", "code", "sort_order"]
    list_editable = ["sort_order"]

    def get_model_perms(self, request):
        return {}


def estimates_list(project):
    """Список КП объекта со ссылками и кнопка «Создать КП»."""
    items = format_html_join(
        "",
        '<li><a href="{}">КП №{} · {} — {} сом</a></li>',
        (
            (
                reverse("admin:estimates_estimate_change", args=[e.pk]),
                e.number,
                ", ".join(str(s) for s in e.systems.all()) or "—",
                money(e.total),
            )
            for e in project.estimates.all()
        ),
    )
    add_url = reverse("admin:estimates_estimate_add") + f"?project={project.pk}"
    return format_html(
        '<ul style="margin:0 0 8px; padding-left:18px">{}</ul><a class="addlink" href="{}">Создать КП</a>',
        items, add_url,
    )


@admin.register(Project)
class ProjectAdmin(admin.ModelAdmin):
    list_display = ["number", "date", "name", "client", "address", "systems_display", "estimates_col"]
    list_display_links = ["number", "name"]
    list_filter = ["systems", "date"]
    search_fields = ["number", "name", "address", "client__name", "client__phone", "contact_person", "contact_phone"]
    date_hierarchy = "date"
    autocomplete_fields = ["client"]
    readonly_fields = ["number", "estimates_block", "documents"]
    formfield_overrides = {models.ManyToManyField: {"widget": forms.CheckboxSelectMultiple}}
    fieldsets = [
        (None, {"fields": ["number", "date", "systems"]}),
        ("Заказчик", {"fields": ["client"]}),
        (
            "Ответственное лицо — если объект ведёт не сам заказчик",
            {"classes": ["collapse"], "fields": ["contact_person", "contact_position", "contact_phone", "contact_other"]},
        ),
        ("Объект", {"fields": ["name", "address", "note"]}),
        ("Коммерческие предложения", {"fields": ["estimates_block"]}),
        ("Документы", {"fields": ["documents"]}),
    ]
    AFTER_SAVE = {"Коммерческие предложения", "Документы"}

    def get_queryset(self, request):
        return (
            super().get_queryset(request)
            .select_related("client")
            .prefetch_related("systems", "estimates__lines", "estimates__systems")
        )

    def formfield_for_manytomany(self, db_field, request, **kwargs):
        field = super().formfield_for_manytomany(db_field, request, **kwargs)
        if db_field.name == "systems":  # список систем ведём мы, не из карточки
            field.widget.can_add_related = False
        return field

    def response_add(self, request, obj, post_url_continue=None):
        # После создания объекта сразу открываем его карточку: оттуда — «Создать смету».
        if "_addanother" not in request.POST:
            request.POST = request.POST.copy()
            request.POST["_continue"] = "1"
        return super().response_add(request, obj, post_url_continue)

    def get_fieldsets(self, request, obj=None):
        if obj is None:  # КП и документы появляются после сохранения объекта
            return [fs for fs in self.fieldsets if fs[0] not in self.AFTER_SAVE]
        return self.fieldsets

    @admin.display(description="системы")
    def systems_display(self, obj):
        return ", ".join(str(s) for s in obj.systems.all()) or "—"

    @admin.display(description="КП")
    def estimates_col(self, obj):
        estimates = list(obj.estimates.all())
        if not estimates:
            return "—"
        return f"{len(estimates)} шт. · {money(sum(e.total for e in estimates))} сом"

    @admin.display(description="КП объекта")
    def estimates_block(self, obj):
        return estimates_list(obj)

    @admin.display(description="документы объекта")
    def documents(self, obj):
        return format_html(
            "<span style='color:#888'>Договор, акт выполненных работ, акт испытаний, "
            "заявление на проверку — следующий шаг (ждём эталонные договоры).</span>"
        )
