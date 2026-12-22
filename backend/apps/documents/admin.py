from django.contrib import admin
from django.core.exceptions import PermissionDenied
from django.http import HttpResponseRedirect
from django.urls import reverse

from .models import CompanyProfile


@admin.register(CompanyProfile)
class CompanyProfileAdmin(admin.ModelAdmin):
    """Одна запись: из меню сразу открывается её карточка."""

    fieldsets = [
        ("Шапка и подпись", {"fields": ["brand", "legal_name", "signer", "phones", "email", "website", "address"]}),
        ("Реквизиты", {"fields": ["inn", "bank_details"]}),
        ("КП", {"fields": ["kp_terms"]}),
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
