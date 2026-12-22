from django.contrib import admin
from django.core.exceptions import PermissionDenied
from django.http import HttpResponseRedirect
from django.urls import reverse

from django import forms
from django.db.models import Case, When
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
