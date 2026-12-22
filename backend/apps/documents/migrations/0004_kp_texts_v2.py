"""Тексты КП v2: «начало» и «конец» отдельно, пункты с номерами (# …).
Неизменённые тексты v1 (в шаблонах и КП) заменяются на v2; правленные вручную — не трогаем."""
from django.db import migrations

from apps.documents.migrations import _kp_texts_v1 as v1
from apps.documents.migrations import _kp_texts_v2 as v2


def forward(apps, schema_editor):
    KpTextTemplate = apps.get_model("documents", "KpTextTemplate")
    Estimate = apps.get_model("estimates", "Estimate")
    KpTextTemplate.objects.get_or_create(slot="start", defaults={"text": v2.START})
    KpTextTemplate.objects.get_or_create(slot="end", defaults={"text": v2.END})
    for template in KpTextTemplate.objects.filter(slot="system").select_related("system"):
        if template.text.strip() == v1.default_text(template.system.code).strip():
            template.text = v2.default_text(template.system.code)
            template.save(update_fields=["text"])

    def ordered_codes(estimate):
        return [s.code for s in estimate.systems.order_by("sort_order", "name")]

    for estimate in Estimate.objects.exclude(text=""):
        codes = ordered_codes(estimate)
        old = v1.merge_texts([v1.default_text(c) for c in codes])
        if estimate.text.strip() == old.strip():
            estimate.text = v2.compose(v2.START, [v2.default_text(c) for c in codes], v2.END)
            estimate.save(update_fields=["text"])


class Migration(migrations.Migration):
    dependencies = [
        ("documents", "0003_kp_text_parts"),
        ("estimates", "0011_estimate_text"),
    ]
    operations = [migrations.RunPython(forward, migrations.RunPython.noop)]
