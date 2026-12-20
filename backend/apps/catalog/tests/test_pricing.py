from decimal import Decimal as D

from django.core.exceptions import ValidationError
from django.test import TestCase

from apps.catalog.models import Category, MarkupTier, PriceHistory, Product, Supplier, SupplierOffer
from apps.catalog.pricing import round_price


class RoundPriceTests(TestCase):
    def test_rounds_to_ten_half_up(self):
        self.assertEqual(round_price(D("6534")), D("6530"))
        self.assertEqual(round_price(D("6535")), D("6540"))
        self.assertEqual(round_price(D("6539.99")), D("6540"))
        self.assertEqual(round_price(D("4")), D("0"))


class SalePriceTests(TestCase):
    def setUp(self):
        self.cameras = Category.objects.create(name="Камеры")
        # Пример владельца: на дешёвое — больше процент, на дорогое — меньше.
        MarkupTier.objects.create(category=self.cameras, price_from=D("0"), percent=D("30"))
        MarkupTier.objects.create(category=self.cameras, price_from=D("5000"), percent=D("20"))
        MarkupTier.objects.create(category=self.cameras, price_from=D("15000"), percent=D("12"))
        self.a = Supplier.objects.create(name="Магазин А")
        self.b = Supplier.objects.create(name="Магазин Б")
        self.c = Supplier.objects.create(name="Магазин В")

    def product(self, **kw):
        kw.setdefault("name", "Камера")
        kw.setdefault("category", self.cameras)
        return Product.objects.create(**kw)

    def test_markup_is_taken_from_most_expensive_offer(self):
        p = self.product()
        SupplierOffer.objects.create(supplier=self.a, product=p, price=D("3800"))
        SupplierOffer.objects.create(supplier=self.b, product=p, price=D("4100"))
        info = p.sale_price_info()
        self.assertEqual(info.base_purchase_price, D("4100"))
        self.assertEqual(info.markup_percent, D("30"))
        self.assertEqual(info.sale_price, D("5330"))  # 4100 × 1,3
        self.assertEqual(info.margin, D("1230"))

    def test_inactive_offer_is_ignored(self):
        p = self.product()
        SupplierOffer.objects.create(supplier=self.a, product=p, price=D("3800"))
        SupplierOffer.objects.create(supplier=self.b, product=p, price=D("9000"), is_active=False)
        self.assertEqual(p.sale_price_info().base_purchase_price, D("3800"))

    def test_tier_depends_on_purchase_price(self):
        cheap = self.product(name="Камера 5000")
        mid = self.product(name="Регистратор 15000")
        top = self.product(name="Сервер 20000")
        SupplierOffer.objects.create(supplier=self.a, product=cheap, price=D("4999"))
        SupplierOffer.objects.create(supplier=self.a, product=mid, price=D("14999"))
        SupplierOffer.objects.create(supplier=self.a, product=top, price=D("20000"))
        self.assertEqual(cheap.sale_price_info().markup_percent, D("30"))
        self.assertEqual(mid.sale_price_info().markup_percent, D("20"))
        self.assertEqual(top.sale_price_info().markup_percent, D("12"))
        self.assertEqual(mid.sale_price, D("18000"))  # 14999 × 1,2 = 17998,8 → 18000
        self.assertEqual(top.sale_price, D("22400"))

    def test_tier_boundary_belongs_to_upper_tier(self):
        p = self.product()
        SupplierOffer.objects.create(supplier=self.a, product=p, price=D("5000"))
        self.assertEqual(p.sale_price_info().markup_percent, D("20"))

    def test_custom_markup_overrides_category(self):
        p = self.product(price_mode=Product.PriceMode.CUSTOM_MARKUP, custom_markup_percent=D("10"))
        SupplierOffer.objects.create(supplier=self.a, product=p, price=D("15000"))
        self.assertEqual(p.sale_price, D("16500"))

    def test_fixed_price_used_as_is(self):
        p = self.product(price_mode=Product.PriceMode.FIXED, fixed_price=D("7500"))
        SupplierOffer.objects.create(supplier=self.a, product=p, price=D("5000"))
        info = p.sale_price_info()
        self.assertEqual(info.sale_price, D("7500"))
        self.assertEqual(info.margin, D("2500"))

    def test_no_offers_means_no_price(self):
        self.assertIsNone(self.product().sale_price)

    def test_category_without_matching_tier(self):
        empty = Category.objects.create(name="Без наценки")
        p = self.product(category=empty)
        SupplierOffer.objects.create(supplier=self.a, product=p, price=D("100"))
        self.assertIsNone(p.sale_price)

    def test_labor_requires_fixed_price(self):
        labor = Category.objects.create(name="Работы", kind=Category.Kind.LABOR)
        p = Product(name="Монтаж", category=labor)
        with self.assertRaises(ValidationError):
            p.full_clean()


class PriceHistoryTests(TestCase):
    def test_history_written_only_on_price_change(self):
        cat = Category.objects.create(name="К")
        p = Product.objects.create(name="Т", category=cat)
        offer = SupplierOffer.objects.create(supplier=Supplier.objects.create(name="М"), product=p, price=D("100"))
        offer.is_active = False
        offer.save()
        offer.price = D("120")
        offer.save()
        self.assertEqual(
            list(PriceHistory.objects.filter(offer=offer).order_by("created_at").values_list("price", flat=True)),
            [D("100"), D("120")],
        )
