from django.contrib import admin
from django.core.exceptions import PermissionDenied
from django.http import HttpResponseRedirect
from django.urls import reverse

from django import forms
from django.utils.html import format_html, format_html_join

from .kp_texts import PLACEHOLDERS
from .models import CompanyProfile, KpTextTemplate


@admin.register(CompanyProfile)
class CompanyProfileAdmin(admin.ModelAdmin):
    """Одна запись: из меню сразу открывается её карточка."""

    fieldsets = [
        ("Шапка и подпись", {"fields": ["brand", "legal_name", "signer", "phones", "email", "website", "address"]}),
        ("Реквизиты", {"fields": ["inn", "bank_details"]}),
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
        "Строка с «- » — пункт списка, **текст** — жирный. Метки заменяются суммами при выгрузке КП:",
        format_html_join("", "<br><code>{}</code> — {}", PLACEHOLDERS.items()),
    )


@admin.register(KpTextTemplate)
class KpTextTemplateAdmin(admin.ModelAdmin):
    """Текст по системе. Новое КП берёт тексты своих систем; одинаковые строки — один раз."""

    list_display = ["system", "start"]

    class Media:
        css = {"all": ["documents/kp_text.css"]}

    fields = ["system", "text"]

    def get_readonly_fields(self, request, obj=None):
        return ["system"] if obj else []

    def has_delete_permission(self, request, obj=None):
        return False

    def get_form(self, request, obj=None, **kwargs):
        form = super().get_form(request, obj, **kwargs)
        field = form.base_fields["text"]
        field.widget = forms.Textarea(attrs={"rows": 30, "style": "width:100%;max-width:960px"})
        field.help_text = placeholders_help()
        return form

    @admin.display(description="начало текста")
    def start(self, obj):
        first = next((ln for ln in obj.text.splitlines() if ln.strip()), "")
        return first[:90]
