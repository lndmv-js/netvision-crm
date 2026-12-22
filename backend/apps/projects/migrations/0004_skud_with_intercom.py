"""СКУД и домофония — одна система: контроль доступа обычно включает домофонию."""
from django.db import migrations


def forward(apps, schema_editor):
    apps.get_model("projects", "SystemType").objects.filter(code="skud").update(
        name="СКУД и домофония", short_name="СКУД / домофония"
    )


def backward(apps, schema_editor):
    apps.get_model("projects", "SystemType").objects.filter(code="skud").update(
        name="Система контроля и управления доступом", short_name="СКУД"
    )


class Migration(migrations.Migration):
    dependencies = [("projects", "0003_contact_person")]
    operations = [migrations.RunPython(forward, backward)]
