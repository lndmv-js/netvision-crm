"""Перенос данных: смета больше не хранит заказчика, объект и системы — они теперь в объекте.

Для каждой сметы создаётся объект (номер берётся из сметы, если был), заказчик
заводится в справочнике по имени. Типы систем копируются в приложение projects.
"""
from django.db import migrations

PLACEHOLDER_CLIENT = "Заказчик не указан"


def forward(apps, schema_editor):
    OldSystemType = apps.get_model("estimates", "SystemType")
    NewSystemType = apps.get_model("projects", "SystemType")
    Client = apps.get_model("clients", "Client")
    Project = apps.get_model("projects", "Project")
    Estimate = apps.get_model("estimates", "Estimate")

    systems = {}
    for old in OldSystemType.objects.all():
        new, _ = NewSystemType.objects.get_or_create(
            code=old.code,
            defaults={"name": old.name, "short_name": old.short_name, "sort_order": old.sort_order},
        )
        systems[old.pk] = new

    for estimate in Estimate.objects.filter(project__isnull=True).order_by("date", "id"):
        client, _ = Client.objects.get_or_create(name=estimate.client_name or PLACEHOLDER_CLIENT)
        number = estimate.number
        if not number or Project.objects.filter(number=number).exists():
            # Исторические модели не видят Project.save(), поэтому номер считаем здесь.
            prefix = estimate.date.strftime("%y%m%d")
            taken = Project.objects.filter(number__startswith=prefix).values_list("number", flat=True)
            suffixes = [int(n[len(prefix):]) for n in taken if n[len(prefix):].isdigit()]
            number = f"{prefix}{max(suffixes, default=0) + 1}"
        project = Project.objects.create(
            number=number,
            date=estimate.date,
            client=client,
            name=estimate.object_name or "Объект без названия",
            address=estimate.object_address or "—",
        )
        project.systems.set([systems[s.pk] for s in estimate.systems.all()])
        estimate.project = project
        estimate.save(update_fields=["project"])


class Migration(migrations.Migration):
    dependencies = [
        ("estimates", "0003_estimate_project"),
        ("projects", "0001_initial"),
        ("clients", "0001_initial"),
    ]

    operations = [migrations.RunPython(forward, migrations.RunPython.noop)]
