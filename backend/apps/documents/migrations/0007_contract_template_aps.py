"""Шаблон договора АПС из договора Петра; координатору — договоры (без шаблонов)."""
from django.contrib.auth.management import create_permissions
from django.db import migrations

from apps.documents.migrations import _contract_texts_v1 as v1


def forward(apps, schema_editor):
    SystemType = apps.get_model("projects", "SystemType")
    ContractTemplate = apps.get_model("documents", "ContractTemplate")
    for code, (subject, text) in v1.DEFAULT_TEMPLATES.items():
        system = SystemType.objects.filter(code=code).first()
        if system:
            ContractTemplate.objects.get_or_create(system=system, defaults={"subject": subject, "text": text})

    app_config = apps.get_app_config("documents")
    app_config.models_module = True
    create_permissions(app_config, apps=apps, verbosity=0)
    app_config.models_module = None
    Group = apps.get_model("auth", "Group")
    Permission = apps.get_model("auth", "Permission")
    group = Group.objects.filter(name="Координатор").first()
    if group:
        group.permissions.add(*Permission.objects.filter(
            content_type__app_label="documents", codename__in=["view_contract", "add_contract", "change_contract"]
        ))


class Migration(migrations.Migration):
    dependencies = [
        ("documents", "0006_contracts"),
        ("estimates", "0010_coordinator_group"),
    ]
    operations = [migrations.RunPython(forward, migrations.RunPython.noop)]
