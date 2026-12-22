"""Привязка категорий к системам и разбивка работ по системам.

Существующие базы: проставляем системы известным категориям, «СКУД» → «СКУД и домофония»,
работы из «Монтаж оборудования» и «Настройка и пусконаладка» переносим в категории систем.
Старые категории удаляем, только если в них ничего не осталось.
"""
from django.db import migrations

FIRE = ["aps", "ops"]
MATERIAL_SYSTEMS = {
    "Приёмно-контрольные приборы": FIRE,
    "Извещатели пожарные": FIRE,
    "Извещатели охранные": ["ops"],
    "Оповещатели и табло": FIRE,
    "Камеры видеонаблюдения": ["video"],
    "Регистраторы и сетевое оборудование": ["video"],
    "Аксессуары видеонаблюдения": ["video"],
    "СКУД и домофония": ["skud"],
}
LABOR_CATEGORIES = [
    ("Монтаж и наладка АПС / ОПС", 10, FIRE),
    ("Монтаж и наладка видеонаблюдения", 20, ["video"]),
    ("Монтаж и наладка СКУД и домофонии", 30, ["skud"]),
]
LABOR_PRODUCT_CATEGORY = {
    "Установка извещателя (датчика)": "Монтаж и наладка АПС / ОПС",
    "Установка оповещателя, табло, ИПР": "Монтаж и наладка АПС / ОПС",
    "Установка и настройка прибора": "Монтаж и наладка АПС / ОПС",
    "Установка камеры видеонаблюдения": "Монтаж и наладка видеонаблюдения",
    "Установка микрофона": "Монтаж и наладка видеонаблюдения",
    "Установка и настройка записывающего устройства": "Монтаж и наладка видеонаблюдения",
    "Установка и настройка системы видеонаблюдения": "Монтаж и наладка видеонаблюдения",
    "Установка замка": "Монтаж и наладка СКУД и домофонии",
}
OLD_LABOR = ["Монтаж оборудования", "Настройка и пусконаладка"]


def forward(apps, schema_editor):
    Category = apps.get_model("catalog", "Category")
    Product = apps.get_model("catalog", "Product")
    SystemType = apps.get_model("projects", "SystemType")

    if not Category.objects.exists():
        return  # новая база — всё заведёт seed_initial

    systems = {s.code: s for s in SystemType.objects.all()}

    def attach(category, codes):
        category.systems.set([systems[c] for c in codes if c in systems])

    if not Category.objects.filter(name="СКУД и домофония").exists():
        Category.objects.filter(name="СКУД").update(name="СКУД и домофония")

    for name, codes in MATERIAL_SYSTEMS.items():
        for category in Category.objects.filter(name=name):
            attach(category, codes)

    for name, order, codes in LABOR_CATEGORIES:
        category, _ = Category.objects.get_or_create(name=name, defaults={"kind": "labor", "sort_order": order})
        attach(category, codes)
    Category.objects.filter(name="Кабельные работы").update(sort_order=40)

    for product_name, category_name in LABOR_PRODUCT_CATEGORY.items():
        Product.objects.filter(name=product_name, category__name__in=OLD_LABOR).update(
            category=Category.objects.get(name=category_name)
        )
    for name in OLD_LABOR:
        Category.objects.filter(name=name, products__isnull=True).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("catalog", "0004_systems_and_client_name"),
        ("projects", "0004_skud_with_intercom"),
    ]
    operations = [migrations.RunPython(forward, migrations.RunPython.noop)]
