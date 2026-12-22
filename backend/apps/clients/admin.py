from django.contrib import admin

from .models import Client


@admin.register(Client)
class ClientAdmin(admin.ModelAdmin):
    """Поля зависят от типа: лишние блоки скрываются (static/clients/client_kind.js)."""

    list_display = ["name", "kind", "phone", "inn"]
    list_filter = ["kind"]
    search_fields = ["name", "phone", "inn"]
    radio_fields = {"kind": admin.HORIZONTAL}
    fieldsets = [
        (None, {"fields": ["kind", "name", "gender", "phone", "email", "address", "inn"]}),
        ("Паспорт (физлицо)", {"classes": ["kind-person"], "fields": ["passport", "passport_issued"]}),
        ("Руководитель (юрлицо)", {"classes": ["kind-company"],
                                   "fields": ["okpo", "director_name", "director_in_face", "basis"]}),
        ("Банк", {"classes": ["kind-ip", "kind-company", "kind-person"],
                  "fields": ["bank_name", "bank_account", "bank_bik", "bank_swift", "bank_extra"]}),
        (None, {"fields": ["note"]}),
    ]

    class Media:
        js = ["clients/client_kind.js"]
