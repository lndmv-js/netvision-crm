"""Несколько КП на объекте: номер КП внутри объекта и свои системы у каждого КП.
У существующих смет: № 1 и системы объекта."""
from django.db import migrations, models


def forward(apps, schema_editor):
    Estimate = apps.get_model("estimates", "Estimate")
    for estimate in Estimate.objects.select_related("project"):
        estimate.systems.set(estimate.project.systems.all())


class Migration(migrations.Migration):
    dependencies = [
        ("estimates", "0006_line_position_optional"),
        ("projects", "0004_skud_with_intercom"),
    ]

    operations = [
        migrations.AddField(
            model_name="estimate",
            name="index",
            field=models.PositiveIntegerField(blank=True, default=1, editable=False, verbose_name="№ КП на объекте"),
            preserve_default=False,
        ),
        migrations.AddField(
            model_name="estimate",
            name="systems",
            field=models.ManyToManyField(
                help_text="В КП будут предлагаться только товары и работы этих систем.",
                related_name="estimates", to="projects.systemtype", verbose_name="системы",
            ),
        ),
        migrations.RunPython(forward, migrations.RunPython.noop),
    ]
