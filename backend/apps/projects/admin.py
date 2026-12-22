from django import forms
from django.contrib import admin, messages
from django.db import models
from django.http import Http404, HttpResponseRedirect
from django.urls import path, reverse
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
    estimates = list(project.estimates.all())
    items = format_html_join(
        "",
        '<li><a href="{}">КП №{} · {} — {} сом</a> &nbsp;·&nbsp; <a href="{}">Word</a></li>',
        (
            (
                reverse("admin:estimates_estimate_change", args=[e.pk]),
                e.number,
                ", ".join(str(s) for s in e.systems.all()) or "—",
                money(e.total),
                reverse("admin:estimates_estimate_kp", args=[e.pk]),
            )
            for e in estimates
        ),
    )
    combined = ""
    if len(estimates) > 1:
        total = sum(e.total for e in estimates)
        prepayment = project.kp_prepayment
        combined = format_html(
            '<p style="margin:0 0 8px"><a href="{}"><b>Все КП одним документом (Word)</b></a> — '
            "итог {} сом, предоплата {} сом{}, остаток {} сом</p>",
            reverse("admin:projects_project_kp", args=[project.pk]),
            money(total), money(prepayment),
            " (вручную)" if project.kp_prepayment_manual is not None else f" ({project.kp_prepayment_percent.normalize():f}%)",
            money(total - prepayment),
        )
    add_url = reverse("admin:estimates_estimate_add") + f"?project={project.pk}"
    return format_html(
        '<ul style="margin:0 0 8px; padding-left:18px">{}</ul>{}<a class="addlink" href="{}">Создать КП</a>',
        items, combined, add_url,
    )


class ProjectForm(forms.ModelForm):
    class Meta:
        model = Project
        fields = "__all__"

    def clean_systems(self):
        systems = self.cleaned_data["systems"]
        if self.instance.pk:
            keep = {s.pk for s in systems}
            for estimate in self.instance.estimates.prefetch_related("systems"):
                used = [s for s in estimate.systems.all() if s.pk not in keep]
                if used:
                    raise forms.ValidationError(
                        f"Нельзя снять «{', '.join(map(str, used))}»: эта система в КП №{estimate.number}. "
                        "Сначала уберите её из КП."
                    )
        return systems

    def clean(self):
        data = super().clean()
        manual = data.get("kp_prepayment_manual")
        if self.instance.pk and manual is not None and manual > self.instance.kp_total:
            self.add_error("kp_prepayment_manual", f"Больше общей суммы КП ({money(self.instance.kp_total)} сом).")
        return data


@admin.register(Project)
class ProjectAdmin(admin.ModelAdmin):
    form = ProjectForm
    list_display = ["number", "date", "status_badge", "name", "client", "address", "systems_display", "estimates_col"]
    list_display_links = ["number", "name"]
    list_filter = ["status", "systems", "date"]
    search_fields = ["number", "name", "address", "client__name", "client__phone", "contact_person", "contact_phone"]
    date_hierarchy = "date"
    autocomplete_fields = ["client"]
    readonly_fields = ["number", "estimates_block", "documents"]
    formfield_overrides = {models.ManyToManyField: {"widget": forms.CheckboxSelectMultiple}}
    fieldsets = [
        (None, {"fields": ["number", "date", "status", "systems"]}),
        ("Заказчик", {"fields": ["client"]}),
        (
            "Ответственное лицо — если объект ведёт не сам заказчик",
            {"classes": ["collapse"], "fields": ["contact_person", "contact_position", "contact_phone", "contact_other"]},
        ),
        ("Объект", {"fields": ["name", "address", "note"]}),
        ("Коммерческие предложения", {"fields": ["estimates_block", "kp_prepayment_percent", "kp_prepayment_manual"]}),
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

    def get_urls(self):
        return [
            path("<int:pk>/kp.docx", self.admin_site.admin_view(self.kp_docx), name="projects_project_kp"),
        ] + super().get_urls()

    def kp_docx(self, request, pk):
        from apps.documents.views import kp_response

        project = self.get_queryset(request).filter(pk=pk).first()
        if project is None or not self.has_view_permission(request, project):
            raise Http404
        estimates = list(project.estimates.all())
        if not estimates:
            raise Http404
        if len(estimates) > 1 and project.kp_prepayment > project.kp_total:
            messages.error(request, "Предоплата по всем КП больше общей суммы — исправьте её в карточке объекта.")
            return HttpResponseRedirect(reverse("admin:projects_project_change", args=[project.pk]))
        return kp_response(estimates, f"КП {project.number} {project.name}.docx")

    def render_change_form(self, request, context, *args, **kwargs):
        context["show_create_kp"] = True
        return super().render_change_form(request, context, *args, **kwargs)

    def response_change(self, request, obj):
        if "_create_kp" in request.POST:
            return self._to_new_kp(obj)
        return super().response_change(request, obj)

    def _to_new_kp(self, obj):
        return HttpResponseRedirect(reverse("admin:estimates_estimate_add") + f"?project={obj.pk}")

    def response_add(self, request, obj, post_url_continue=None):
        if "_create_kp" in request.POST:
            return self._to_new_kp(obj)
        # После создания объекта сразу открываем его карточку: оттуда — «Создать КП».
        if "_addanother" not in request.POST:
            request.POST = request.POST.copy()
            request.POST["_continue"] = "1"
        return super().response_add(request, obj, post_url_continue)

    def get_fieldsets(self, request, obj=None):
        if obj is None:  # КП и документы появятся после сохранения объекта
            fieldsets = [fs for fs in self.fieldsets if fs[0] not in self.AFTER_SAVE] + [
                ("Коммерческие предложения", {"fields": ["estimates_block"]}),
            ]
            fieldsets[0] = (None, {"fields": ["number", "date", "systems"]})  # новый — всегда «Новый»
            return fieldsets
        if obj.estimates.count() > 1:  # текст общего документа — когда КП несколько
            return [
                (name, {**opts, "fields": opts["fields"] + ["kp_text"]}) if name == "Коммерческие предложения"
                else (name, opts)
                for name, opts in self.fieldsets
            ]
        return self.fieldsets

    def get_form(self, request, obj=None, **kwargs):
        if obj is not None and not obj.kp_text.strip() and obj.estimates.count() > 1:
            obj.kp_text = obj.combined_kp_text()  # пусто — собираем из шаблонов, дальше правится
            Project.objects.filter(pk=obj.pk).update(kp_text=obj.kp_text)
        form = super().get_form(request, obj, **kwargs)
        if "kp_text" in form.base_fields:
            from apps.documents.admin import placeholders_help

            field = form.base_fields["kp_text"]
            field.widget = forms.Textarea(attrs={"rows": 24})
            field.help_text = format_html("{}<br>{}", field.help_text, placeholders_help())
        return form

    class Media:
        css = {"all": ["documents/kp_text.css"]}

    STATUS_COLORS = {
        "new": "#6b7280", "kp_sent": "#2563eb", "contract": "#7c3aed", "in_progress": "#d97706",
        "handed_over": "#059669", "closed": "#374151", "refused": "#dc2626",
    }

    @admin.display(description="статус", ordering="status")
    def status_badge(self, obj):
        return format_html(
            '<span style="padding:2px 8px;border-radius:10px;color:#fff;background:{};white-space:nowrap">{}</span>',
            self.STATUS_COLORS.get(obj.status, "#6b7280"), obj.get_status_display(),
        )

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
        if obj is None or obj.pk is None:
            return "КП создаётся после сохранения объекта — нажмите «Сохранить и создать КП» внизу."
        return estimates_list(obj)

    @admin.display(description="документы объекта")
    def documents(self, obj):
        estimates = list(obj.estimates.all()) if obj.pk else []
        if not estimates:
            return format_html("<span style='color:#888'>Сначала создайте КП — договор делается на каждое КП.</span>")
        rows = []
        for estimate in estimates:
            contract = estimate.contract_or_none
            if contract:
                rows.append(format_html(
                    '<a href="{}"><b>Договор №{}</b></a> от {} · <a href="{}">Word</a>',
                    reverse("admin:documents_contract_change", args=[contract.pk]), contract.number, contract.date.strftime("%d.%m.%Y"),
                    reverse("admin:documents_contract_docx", args=[contract.pk]),
                ))
            else:
                rows.append(format_html(
                    'КП №{} — <a href="{}">создать договор</a>',
                    estimate.number, reverse("admin:estimates_estimate_contract", args=[estimate.pk]),
                ))
        rows.append(format_html("<span style='color:#888'>Акты, заявление и счета — следующие шаги.</span>"))
        return format_html_join("", "<p style='margin:0 0 6px'>{}</p>", ((r,) for r in rows))
