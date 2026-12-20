from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction

from apps.catalog import seed_data
from apps.catalog.models import Category, Product
from apps.estimates.models import Estimate, EstimateLine, SystemType


class Command(BaseCommand):
    help = (
        "Заводит стартовый каталог (из КП июня 2026) и типы систем. "
        "Существующие записи не перезаписывает. --sample добавляет пример сметы №260627."
    )

    def add_arguments(self, parser):
        parser.add_argument("--sample", action="store_true", help="Добавить пример сметы Алма-Атинская 597")

    @transaction.atomic
    def handle(self, *args, sample=False, **options):
        created = {"категорий": 0, "товаров и работ": 0, "типов систем": 0}

        categories = {}
        for name, kind, order in seed_data.CATEGORIES:
            obj, is_new = Category.objects.get_or_create(name=name, defaults={"kind": kind, "sort_order": order})
            categories[name] = obj
            created["категорий"] += is_new

        for name, category, unit, price, act_device, maint, note in seed_data.PRODUCTS:
            _, is_new = Product.objects.get_or_create(
                name=name,
                defaults={
                    "category": categories[category],
                    "unit": unit,
                    "price_mode": Product.PriceMode.FIXED,
                    "fixed_price": Decimal(price),
                    "is_test_act_device": act_device,
                    "maintenance_group": maint,
                    "note": note,
                },
            )
            created["товаров и работ"] += is_new

        for code, name, short, order in seed_data.SYSTEM_TYPES:
            _, is_new = SystemType.objects.get_or_create(
                code=code, defaults={"name": name, "short_name": short, "sort_order": order}
            )
            created["типов систем"] += is_new

        self.stdout.write("Создано: " + ", ".join(f"{k} — {v}" for k, v in created.items()))

        if sample:
            self._sample()

    def _sample(self):
        data = seed_data.SAMPLE_ESTIMATE
        if Estimate.objects.filter(number=data["number"]).exists():
            self.stdout.write(f"Смета №{data['number']} уже есть, пропускаю.")
            return
        estimate = Estimate.objects.create(
            number=data["number"],
            date=data["date"],
            object_name=data["object_name"],
            object_address=data["object_address"],
            prepayment_manual=Decimal(data["prepayment_manual"]),
        )
        estimate.systems.set(SystemType.objects.filter(code__in=data["systems"]))
        for section, product_name, qty, price, name in data["lines"]:
            EstimateLine.objects.create(
                estimate=estimate,
                section=section,
                product=Product.objects.get(name=product_name),
                quantity=Decimal(qty),
                sale_price=Decimal(price) if price is not None else None,
                name=name or "",
            )
        self.stdout.write(
            f"Пример сметы №{estimate.number}: материалы {estimate.materials_total}, "
            f"работы {estimate.labor_total}, итог {estimate.total}"
        )
