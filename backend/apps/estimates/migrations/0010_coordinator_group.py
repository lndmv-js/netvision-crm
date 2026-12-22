"""Группа «Координатор»: объекты, заказчики и КП, каталог только на просмотр.
Без закупок, магазинов, маржи, примечаний КП и реквизитов. Владелец — суперпользователь."""
from django.contrib.auth.management import create_permissions
from django.db import migrations

GROUP = "Координатор"
PERMS = {
    "clients": {"client": ["view", "add", "change"]},
    "projects": {"project": ["view", "add", "change"], "systemtype": ["view"]},
    "estimates": {
        model: ["view", "add", "change", "delete"]
        for model in ("estimate", "estimateline", "materialline", "laborline")
    },
    "catalog": {model: ["view"] for model in ("product", "material", "work", "category")},
}


def forward(apps, schema_editor):
    for app_config in apps.get_app_configs():  # права появляются только после migrate — создаём сейчас
        app_config.models_module = True
        create_permissions(app_config, apps=apps, verbosity=0)
        app_config.models_module = None
    Group = apps.get_model("auth", "Group")
    Permission = apps.get_model("auth", "Permission")
    group, _ = Group.objects.get_or_create(name=GROUP)
    wanted = []
    for app_label, models in PERMS.items():
        for model, actions in models.items():
            for action in actions:
                wanted.append(Permission.objects.get(content_type__app_label=app_label, codename=f"{action}_{model}"))
    group.permissions.set(wanted)


def backward(apps, schema_editor):
    apps.get_model("auth", "Group").objects.filter(name=GROUP).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("estimates", "0009_margin_permission"),
        ("clients", "0001_initial"),
        ("projects", "0005_status_and_combined_prepayment"),
        ("catalog", "0005_categories_by_system"),
        ("auth", "0012_alter_user_first_name_max_length"),
        ("contenttypes", "0002_remove_content_type_name"),
    ]
    operations = [migrations.RunPython(forward, backward)]
