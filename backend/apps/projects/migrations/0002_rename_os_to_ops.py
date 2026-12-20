"""ОС → ОПС (охранно-пожарная сигнализация), как принято у нас в документах."""
from django.db import migrations


def forward(apps, schema_editor):
    SystemType = apps.get_model("projects", "SystemType")
    SystemType.objects.filter(code="os").update(
        code="ops", name="Охранно-пожарная сигнализация", short_name="ОПС"
    )


def backward(apps, schema_editor):
    SystemType = apps.get_model("projects", "SystemType")
    SystemType.objects.filter(code="ops").update(code="os", name="Охранная сигнализация", short_name="ОС")


class Migration(migrations.Migration):
    dependencies = [
        ("projects", "0001_initial"),
        ("estimates", "0004_move_estimates_to_projects"),  # туда копируются старые типы систем
    ]

    operations = [migrations.RunPython(forward, backward)]
