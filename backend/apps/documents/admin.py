from django import forms
from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.db.models import Case, When
from django.http import Http404, HttpResponseRedirect
from django.urls import path, reverse
from django.utils.html import format_html, format_html_join

from apps.catalog.formatting import money

from .contract_texts import PLACEHOLDERS as CONTRACT_PLACEHOLDERS
from .kp_texts import PLACEHOLDERS
from .models import CompanyProfile, Contract, ContractTemplate, KpTextTemplate


@admin.register(CompanyProfile)
class CompanyProfileAdmin(admin.ModelAdmin):
    """Одна запись: из меню сразу открывается её карточка."""

    fieldsets = [
        ("Шапка и подпись", {"fields": ["brand", "legal_name", "contract_name", "signer", "phones", "email", "website"]}),
        ("Реквизиты", {"fields": ["address", "inn", "okpo", "bank_name", "bank_account", "bank_bik", "bank_details"]}),
    ]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def changelist_view(self, request, extra_context=None):
        if not self.has_view_or_change_permission(request):
            raise PermissionDenied
        obj = CompanyProfile.load()
        return HttpResponseRedirect(reverse("admin:documents_companyprofile_change", args=[obj.pk]))


def placeholders_help() -> str:
    return format_html(
        "{}{}",
        format_html(
            "Текст КП = «Начало» + тексты систем КП + «Конец».<br>"
            "<code># текст</code> — пункт с номером (1., 2., 3. — номера ставятся сами); "
            "<code>**текст**</code> — жирный; обычная строка — абзац. Метки заменяются при выгрузке КП:"
        ),
        format_html_join("", "<br><code>{}</code> — {}", PLACEHOLDERS.items()),
    )


SLOT_ORDER = Case(When(slot="start", then=0), When(slot="system", then=1), default=2)


@admin.register(KpTextTemplate)
class KpTextTemplateAdmin(admin.ModelAdmin):
    """Начало и конец — для всех КП, между ними — тексты систем КП."""

    list_display = ["__str__", "start"]
    list_display_links = ["__str__"]

    class Media:
        css = {"all": ["documents/kp_text.css"]}

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(_o=SLOT_ORDER).order_by("_o", "system__sort_order")

    def get_fields(self, request, obj=None):
        return ["text"] if obj else ["slot", "system", "text"]

    def has_delete_permission(self, request, obj=None):
        return False

    def get_form(self, request, obj=None, **kwargs):
        form = super().get_form(request, obj, **kwargs)
        field = form.base_fields["text"]
        field.widget = forms.Textarea(attrs={"rows": 24})
        field.help_text = placeholders_help()
        return form

    @admin.display(description="начало текста")
    def start(self, obj):
        first = next((ln for ln in obj.text.splitlines() if ln.strip()), "")
        return first[:100]


def contract_help() -> str:
    return format_html(
        "{}{}",
        format_html(
            "<code>## 1. ЗАГОЛОВОК</code> — раздел; <code>1.5. текст</code> — пункт, номер жирным "
            "(номера пишите сами — на них ссылаются «п. 1.14»); <code>**текст**</code> — жирный. Метки:"
        ),
        format_html_join("", "<br><code>{}</code> — {}", CONTRACT_PLACEHOLDERS.items()),
    )


@admin.register(ContractTemplate)
class ContractTemplateAdmin(admin.ModelAdmin):
    list_display = ["system", "subject"]

    class Media:
        css = {"all": ["documents/kp_text.css"]}

    def get_readonly_fields(self, request, obj=None):
        return ["system"] if obj else []

    def get_form(self, request, obj=None, **kwargs):
        form = super().get_form(request, obj, **kwargs)
        form.base_fields["text"].widget = forms.Textarea(attrs={"rows": 30})
        form.base_fields["text"].help_text = contract_help()
        return form


@admin.register(Contract)
class ContractAdmin(admin.ModelAdmin):
    """Договор создаётся кнопкой «Договор» в КП; здесь — дата, срок и правка текста."""

    list_display = ["__str__", "date", "client", "project", "total"]
    search_fields = ["estimate__project__number", "estimate__project__name", "estimate__project__client__name"]
    date_hierarchy = "date"
    fields = ["info", "date", "work_days", "subject", "text"]
    readonly_fields = ["info"]

    class Media:
        css = {"all": ["documents/kp_text.css"]}

    def has_add_permission(self, request):
        return False

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("estimate__project__client")

    def get_urls(self):
        return [
            path("<int:pk>/contract.docx", self.admin_site.admin_view(self.docx), name="documents_contract_docx"),
        ] + super().get_urls()

    def docx(self, request, pk):
        from .contract import build_contract
        from .views import docx_response

        contract = self.get_queryset(request).filter(pk=pk).first()
        if contract is None or not self.has_view_permission(request, contract):
            raise Http404
        return docx_response(build_contract(contract), f"Договор {contract.number}.docx")

    def get_form(self, request, obj=None, **kwargs):
        form = super().get_form(request, obj, **kwargs)
        if "text" in form.base_fields:
            form.base_fields["text"].widget = forms.Textarea(attrs={"rows": 30})
            form.base_fields["text"].help_text = format_html(
                "{}<br>{}", form.base_fields["text"].help_text, contract_help()
            )
        return form

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        obj.fill_text_from_template()

    def render_change_form(self, request, context, *args, **kwargs):
        context["show_save_and_add_another"] = False
        return super().render_change_form(request, context, *args, **kwargs)

    def change_view(self, request, object_id, form_url="", extra_context=None):
        contract = self.get_object(request, object_id)
        if contract and request.method == "GET":
            missing = contract.estimate.project.client.missing_for_contract()
            if missing:
                messages.warning(request, "У заказчика не заполнено: " + ", ".join(missing)
                                 + ". В договоре на этих местах будет пусто.")
        return super().change_view(request, object_id, form_url, extra_context)

    @admin.display(description="заказчик")
    def client(self, obj):
        return obj.estimate.project.client

    @admin.display(description="объект")
    def project(self, obj):
        return obj.estimate.project.name

    @admin.display(description="сумма, сом")
    def total(self, obj):
        return money(obj.estimate.total)

    @admin.display(description="договор")
    def info(self, obj):
        e, p = obj.estimate, obj.estimate.project
        return format_html(
            '<a href="{}"><b>Скачать договор (Word)</b></a><br><br>'
            '№{} · <a href="{}">КП №{}</a> · объект <a href="{}">№{} {}</a><br>Заказчик: {}<br>'
            "Сумма {} сом: материалы {}, работы {}; предоплата {}, остаток {}",
            reverse("admin:documents_contract_docx", args=[obj.pk]),
            obj.number, reverse("admin:estimates_estimate_change", args=[e.pk]), e.number,
            reverse("admin:projects_project_change", args=[p.pk]), p.number, p.name, p.client,
            money(e.total), money(e.materials_total), money(e.labor_total), money(e.prepayment),
            money(e.total - e.prepayment),
        )
