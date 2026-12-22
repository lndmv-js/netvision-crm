from urllib.parse import urlencode

from django import forms
from django.contrib import admin, messages
from django.contrib.admin.widgets import AutocompleteSelect
from django.db import models
from django.forms.models import BaseInlineFormSet
from django.http import Http404, HttpResponseRedirect
from django.urls import path, reverse
from django.utils.html import format_html

from apps.projects.models import Project, SystemType

from apps.catalog.formatting import money

from .models import SECTION_KIND, Estimate, LaborLine, MaterialLine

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


TEXT_FIELDSET = "Текст под таблицами (идёт в КП)"
MARGIN_PERM = "estimates.view_margin"
OWNER_ONLY_LINE_FIELDS = {"supplier", "purchase_price", "margin_display"}


def can_view_margin(request) -> bool:
    return request.user.has_perm(MARGIN_PERM)


class EstimateAutocomplete(AutocompleteSelect):
    """Автодополнение товара, которое передаёт поиску раздел таблицы (товары или работы)
    и номер КП (только позиции его систем).

    Передаём явно: Django подставляет в запрос имя модели поля — для обеих таблиц
    это общая «estimateline», по нему раздел не определить."""

    def __init__(self, *args, params=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.params = {k: v for k, v in (params or {}).items() if v}

    def get_url(self):
        url = super().get_url()
        return f"{url}?{urlencode(self.params)}" if self.params else url


class ProductBySystemMixin:
    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "product":
            params = {
                "kind": SECTION_KIND[self.model.SECTION],
                "estimate": request.resolver_match.kwargs.get("object_id"),
            }
            kwargs["widget"] = EstimateAutocomplete(db_field, self.admin_site, params=params)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)


class MaterialLineInline(ProductBySystemMixin, PlainRelatedMixin, admin.TabularInline):
    model = MaterialLine
    formset = SectionFormSet
    extra = 3
    fields = [
        "position", "product", "name", "unit", "quantity", "sale_price", "amount_display",
        "supplier", "purchase_price", "margin_display",
    ]
    readonly_fields = ["position", "amount_display", "margin_display"]
    autocomplete_fields = ["product", "supplier"]

    def get_fields(self, request, obj=None):
        fields = super().get_fields(request, obj)
        if can_view_margin(request):
            return fields
        return [f for f in fields if f not in OWNER_ONLY_LINE_FIELDS]
    formfield_overrides = NARROW

    @admin.display(description="сумма")
    def amount_display(self, obj):
        return money(obj.amount) if obj.pk else "—"

    @admin.display(description="маржа")
    def margin_display(self, obj):
        return money(obj.margin) if obj.pk else "—"


class LaborLineInline(ProductBySystemMixin, PlainRelatedMixin, admin.TabularInline):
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


class EstimateForm(forms.ModelForm):
    class Meta:
        model = Estimate
        fields = "__all__"

    def clean_systems(self):
        systems = self.cleaned_data["systems"]
        if self.instance.pk:
            outside = self.instance.lines_outside_systems([s.pk for s in systems])
            if outside:
                names = ", ".join(line.name for line in outside[:3])
                more = f" и ещё {len(outside) - 3}" if len(outside) > 3 else ""
                raise forms.ValidationError(
                    f"Нельзя снять систему: в КП есть её позиции ({len(outside)} шт.): {names}{more}. "
                    "Сначала удалите эти строки."
                )
        return systems


@admin.register(Estimate)
class EstimateAdmin(PlainRelatedMixin, admin.ModelAdmin):
    """КП открывается из карточки объекта; в меню отдельно не показывается.
    Сначала выбираются системы, после сохранения — таблицы с товарами этих систем."""

    form = EstimateForm

    class Media:
        css = {"all": ["documents/kp_text.css"]}

    list_display = ["__str__", "date", "total_display"]
    search_fields = ["project__number", "project__name", "project__client__name"]
    autocomplete_fields = ["project"]
    inlines = [MaterialLineInline, LaborLineInline]
    readonly_fields = ["project_info", "number_display"]
    formfield_overrides = {models.ManyToManyField: {"widget": forms.CheckboxSelectMultiple}}
    actions = ["fill_purchase_prices"]

    def get_model_perms(self, request):
        return {}

    def get_urls(self):
        return [
            path("<int:pk>/kp.docx", self.admin_site.admin_view(self.kp_docx), name="estimates_estimate_kp"),
            path("<int:pk>/contract/", self.admin_site.admin_view(self.open_contract), name="estimates_estimate_contract"),
        ] + super().get_urls()

    def open_contract(self, request, pk):
        """Договор КП: открыть, а если его нет — создать из шаблона системы."""
        from apps.documents.models import Contract

        estimate = self.get_queryset(request).filter(pk=pk).first()
        if estimate is None or not request.user.has_perm("documents.view_contract"):
            raise Http404
        contract = Contract.objects.filter(estimate=estimate).first()
        if contract is None:
            if not request.user.has_perm("documents.add_contract"):
                raise Http404
            try:
                contract = Contract.create_for(estimate)
            except ValueError as error:
                messages.error(request, str(error))
                return HttpResponseRedirect(reverse("admin:estimates_estimate_change", args=[pk]))
            messages.success(request, f"Договор №{contract.number} создан из шаблона. Проверьте дату и срок.")
        return HttpResponseRedirect(reverse("admin:documents_contract_change", args=[contract.pk]))

    def kp_docx(self, request, pk):
        from apps.documents.views import kp_response

        estimate = self.get_queryset(request).filter(pk=pk).first()
        if estimate is None or not self.has_view_permission(request, estimate):
            raise Http404
        return kp_response([estimate], f"КП {estimate.number}.docx")

    def get_inlines(self, request, obj):
        return self.inlines if obj else []  # строки — после выбора систем

    def render_change_form(self, request, context, *args, **kwargs):
        context["show_save_and_add_another"] = False
        context["can_view_margin"] = can_view_margin(request)
        context["text_fieldset"] = TEXT_FIELDSET
        return super().render_change_form(request, context, *args, **kwargs)

    def get_fieldsets(self, request, obj=None):
        if obj is None:
            return [(None, {"fields": ["project", "systems", "date"]})]
        fieldsets = [
            (None, {"fields": ["number_display", "project_info", "systems", "date"]}),
            ("Оплата", {"fields": ["prepayment_percent", "prepayment_manual"]}),
            (TEXT_FIELDSET, {"fields": ["text"]}),  # в шаблоне выводится под таблицами и итогами
        ]
        if can_view_margin(request):  # примечание — внутренняя заметка владельца
            fieldsets.append(("Примечание (видно только вам, в документы не попадает)", {"fields": ["note"]}))
        return fieldsets

    def get_actions(self, request):
        actions = super().get_actions(request)
        if not can_view_margin(request):
            actions.pop("fill_purchase_prices", None)
        return actions

    def get_form(self, request, obj=None, **kwargs):
        form = super().get_form(request, obj, **kwargs)
        project = obj.project if obj else self._project_from_request(request)
        if project is not None and "systems" in form.base_fields:
            own = project.systems.all()
            # В КП — только системы объекта (если в карточке они отмечены).
            form.base_fields["systems"].queryset = own if own.exists() else SystemType.objects.all()
        if "text" in form.base_fields:
            from apps.documents.admin import placeholders_help

            form.base_fields["text"].widget = forms.Textarea(attrs={"rows": 24, "style": "width:100%;max-width:960px"})
            form.base_fields["text"].help_text = format_html(
                "{}<br>{}", form.base_fields["text"].help_text, placeholders_help()
            )
        return form

    @staticmethod
    def _project_from_request(request):
        project_id = request.GET.get("project") or request.POST.get("project")
        if project_id and str(project_id).isdigit():
            return Project.objects.filter(pk=project_id).first()
        return None

    def get_queryset(self, request):
        return (
            super().get_queryset(request)
            .select_related("project__client")
            .prefetch_related("lines", "systems")
        )

    def get_changeform_initial_data(self, request):
        initial = super().get_changeform_initial_data(request)
        project = self._project_from_request(request)
        if project is not None:
            initial["project"] = project.pk
            systems = project.systems.all()
            if systems.count() == 1:
                initial["systems"] = list(systems)
        return initial

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        estimate = form.instance
        estimate.fill_text_from_templates()  # пустой текст — берём из шаблонов систем
        if estimate.prepayment > estimate.total:
            messages.warning(
                request,
                f"Предоплата {money(estimate.prepayment)} сом больше итога КП {money(estimate.total)} сом.",
            )

    def response_add(self, request, obj, post_url_continue=None):
        # После выбора систем сразу открываем КП: там таблицы товаров и работ.
        return HttpResponseRedirect(reverse("admin:estimates_estimate_change", args=[obj.pk]))

    def response_post_save_change(self, request, obj):
        return HttpResponseRedirect(reverse("admin:projects_project_change", args=[obj.project_id]))

    @admin.action(description="Подтянуть закупочные цены в пустые строки")
    def fill_purchase_prices(self, request, queryset):
        updated = sum(estimate.fill_missing_purchase_prices() for estimate in queryset)
        self.message_user(request, f"Обновлено строк: {updated}.")

    @admin.display(description="КП №")
    def number_display(self, obj):
        return obj.number

    @admin.display(description="объект")
    def project_info(self, obj):
        p = obj.project
        url = reverse("admin:projects_project_change", args=[p.pk])
        return format_html(
            '<a href="{}"><b>№{} · {}</b></a><br>{}<br>Заказчик: {}',
            url, p.number, p.name, p.address, p.client,
        )

    @admin.display(description="общий итог")
    def total_display(self, obj):
        return f"{money(obj.total)} сом"
