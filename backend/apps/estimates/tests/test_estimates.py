from decimal import Decimal as D
from io import StringIO

from django.core.management import call_command
from django.test import TestCase

from apps.catalog.models import Category, MarkupTier, Product, Supplier, SupplierOffer
from apps.estimates.models import Estimate, EstimateLine


class SampleEstimateTests(TestCase):
    """Смета из сида должна сойтись с реальным договором №260627."""

    def setUp(self):
        call_command("seed_initial", sample=True, stdout=StringIO())
        self.estimate = Estimate.objects.get(number="260627")

    def test_totals_match_contract(self):
        self.assertEqual(self.estimate.materials_total, D("50400"))
        self.assertEqual(self.estimate.labor_total, D("70600"))
        self.assertEqual(self.estimate.total, D("121000"))
        self.assertEqual(self.estimate.prepayment, D("85000"))
        self.assertEqual(self.estimate.remainder, D("36000"))

    def test_name_override_kept(self):
        line = self.estimate.lines.get(sale_price=D("25000"))
        self.assertEqual(line.name, "Установка и настройка прибора, пусконаладочные работы")

    def test_seed_is_idempotent(self):
        before = Product.objects.count()
        call_command("seed_initial", sample=True, stdout=StringIO())
        self.assertEqual(Product.objects.count(), before)
        self.assertEqual(Estimate.objects.filter(number="260627").count(), 1)


class PrepaymentTests(TestCase):
    def test_auto_prepayment_is_percent_rounded_up_to_thousand(self):
        e = Estimate.objects.create()
        EstimateLine.objects.create(estimate=e, name="X", quantity=1, sale_price=D("121000"))
        self.assertEqual(e.prepayment, D("85000"))  # 84 700 → 85 000

    def test_manual_prepayment_wins(self):
        e = Estimate.objects.create(prepayment_manual=D("50000"))
        EstimateLine.objects.create(estimate=e, name="X", quantity=1, sale_price=D("121000"))
        self.assertEqual(e.prepayment, D("50000"))


class LineSnapshotTests(TestCase):
    def setUp(self):
        cat = Category.objects.create(name="Камеры")
        MarkupTier.objects.create(category=cat, price_from=0, percent=D("30"))
        self.product = Product.objects.create(name="Камера", category=cat, unit="шт")
        self.near = Supplier.objects.create(name="Рядом")
        self.far = Supplier.objects.create(name="Далеко")
        SupplierOffer.objects.create(supplier=self.near, product=self.product, price=D("4100"))
        self.far_offer = SupplierOffer.objects.create(supplier=self.far, product=self.product, price=D("3600"))
        self.estimate = Estimate.objects.create()

    def test_defaults_from_catalog(self):
        line = EstimateLine.objects.create(estimate=self.estimate, product=self.product, quantity=2)
        self.assertEqual(line.name, "Камера")
        self.assertEqual(line.unit, "шт")
        self.assertEqual(line.sale_price, D("5330"))
        self.assertEqual(line.purchase_price, D("4100"))  # без магазина — самая дорогая
        self.assertEqual(line.margin, D("2460"))
        self.assertEqual(line.position, 1)

    def test_chosen_supplier_sets_purchase_price(self):
        line = EstimateLine.objects.create(
            estimate=self.estimate, product=self.product, quantity=2, supplier=self.far
        )
        self.assertEqual(line.purchase_price, D("3600"))
        self.assertEqual(line.margin, D("3460"))

    def test_changing_supplier_recalculates_purchase(self):
        line = EstimateLine.objects.create(estimate=self.estimate, product=self.product, quantity=1)
        line = EstimateLine.objects.get(pk=line.pk)
        line.supplier = self.far
        line.save()
        self.assertEqual(line.purchase_price, D("3600"))

    def test_snapshot_not_affected_by_later_price_change(self):
        line = EstimateLine.objects.create(estimate=self.estimate, product=self.product, quantity=1)
        self.far_offer.price = D("9000")
        self.far_offer.save()
        line = EstimateLine.objects.get(pk=line.pk)
        line.quantity = 3
        line.save()
        self.assertEqual(line.sale_price, D("5330"))
        self.assertEqual(line.purchase_price, D("4100"))

    def test_fill_missing_purchase_prices(self):
        other = Product.objects.create(
            name="Без прайса", category=self.product.category,
            price_mode=Product.PriceMode.FIXED, fixed_price=D("500"),
        )
        late = EstimateLine.objects.create(estimate=self.estimate, product=other, quantity=2)
        known = EstimateLine.objects.create(
            estimate=self.estimate, product=self.product, quantity=1, purchase_price=D("1000")
        )
        self.assertIsNone(late.purchase_price)
        SupplierOffer.objects.create(supplier=self.near, product=other, price=D("300"))
        self.assertEqual(self.estimate.fill_missing_purchase_prices(), 1)
        late.refresh_from_db()
        known.refresh_from_db()
        self.assertEqual(late.purchase_price, D("300"))
        self.assertEqual(known.purchase_price, D("1000"))

    def test_estimate_margin_and_missing_purchase(self):
        EstimateLine.objects.create(estimate=self.estimate, product=self.product, quantity=1)
        EstimateLine.objects.create(estimate=self.estimate, name="Свой товар", quantity=1, sale_price=D("100"))
        EstimateLine.objects.create(
            estimate=self.estimate, section="labor", name="Монтаж", quantity=1, sale_price=D("1500")
        )
        self.assertEqual(self.estimate.materials_margin, D("1230"))
        self.assertEqual(self.estimate.lines_without_purchase_price, 1)
        self.assertEqual(self.estimate.total, D("6930"))
