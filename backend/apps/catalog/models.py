from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Max, Q
from django.utils import timezone

from .pricing import PriceResult, calculate_sale_price

MONEY = {"max_digits": 12, "decimal_places": 2}
NON_NEGATIVE = [MinValueValidator(Decimal("0"))]


class Category(models.Model):
    class Kind(models.TextChoices):
        MATERIAL = "material", "Материалы и оборудование"
        LABOR = "labor", "Работы"

    name = models.CharField("название", max_length=200, unique=True)
    kind = models.CharField("тип", max_length=20, choices=Kind.choices, default=Kind.MATERIAL)
    systems = models.ManyToManyField(
        "projects.SystemType", blank=True, related_name="categories", verbose_name="системы",
        help_text="В КП каких систем показывать. Ничего не отмечено — во всех (кабель, крепёж).",
    )
    sort_order = models.PositiveIntegerField("порядок", default=0)

    class Meta:
        verbose_name = "категория"
        verbose_name_plural = "категории"
        ordering = ["-kind", "sort_order", "name"]  # сначала материалы, потом работы

    def __str__(self):
        return self.name

    def markup_percent_for(self, purchase_price: Decimal) -> Decimal | None:
        """Процент наценки для закупочной цены: ступень с наибольшим «от», не превышающим цену."""
        tier = (
            self.markup_tiers.filter(price_from__lte=purchase_price)
            .order_by("-price_from")
            .first()
        )
        return tier.percent if tier else None


class MarkupTier(models.Model):
    """Ступень наценки: «закупка от N сом — X%». Одна ступень с 0 = единый процент на категорию."""

    category = models.ForeignKey(
        Category, on_delete=models.CASCADE, related_name="markup_tiers", verbose_name="категория"
    )
    price_from = models.DecimalField(
        "закупка от, сом", **MONEY, default=Decimal("0"), validators=NON_NEGATIVE
    )
    percent = models.DecimalField(
        "наценка, %", max_digits=6, decimal_places=2, validators=NON_NEGATIVE
    )

    class Meta:
        verbose_name = "ступень наценки"
        verbose_name_plural = "ступени наценки"
        ordering = ["category", "price_from"]
        constraints = [
            models.UniqueConstraint(fields=["category", "price_from"], name="uniq_tier_per_category_price")
        ]

    def __str__(self):
        return f"{self.category}: от {self.price_from} — {self.percent}%"


class Unit(models.TextChoices):
    PCS = "шт", "шт"
    METER = "метр", "метр"
    SET = "компл.", "компл."


class Product(models.Model):
    """Наша единая позиция каталога. Именно она попадает в сметы и документы."""

    class PriceMode(models.TextChoices):
        CATEGORY_MARKUP = "category", "Наценка категории (ступени)"
        CUSTOM_MARKUP = "custom", "Своя наценка товара"
        FIXED = "fixed", "Фиксированная цена"

    class MaintenanceGroup(models.TextChoices):
        NONE = "", "Не подлежит ТО"
        SMOKE = "smoke", "Извещатель дымовой"
        HEAT = "heat", "Извещатель тепловой"
        MANUAL = "manual", "Извещатель ручной (ИПР)"

    name = models.CharField(
        "наименование (для нас)", max_length=300, unique=True,
        help_text="Как в прайсе магазина, с моделью — чтобы найти и купить.",
    )
    client_name = models.CharField(
        "наименование для клиента", max_length=300, blank=True,
        help_text="Так товар будет назван в КП и договоре. Пусто — как для нас.",
    )
    specs = models.TextField(
        "характеристики для клиента", blank=True,
        help_text="Что важно заказчику: разрешение, дальность ИК, угол обзора…",
    )
    category = models.ForeignKey(
        Category, on_delete=models.PROTECT, related_name="products", verbose_name="категория"
    )
    unit = models.CharField("ед. изм.", max_length=10, choices=Unit.choices, default=Unit.PCS)

    price_mode = models.CharField(
        "как считать цену", max_length=20, choices=PriceMode.choices, default=PriceMode.CATEGORY_MARKUP
    )
    custom_markup_percent = models.DecimalField(
        "своя наценка, %", max_digits=6, decimal_places=2, null=True, blank=True, validators=NON_NEGATIVE
    )
    fixed_price = models.DecimalField(
        "фиксированная цена, сом", **MONEY, null=True, blank=True, validators=NON_NEGATIVE
    )

    is_test_act_device = models.BooleanField(
        "прибор для акта испытаний",
        default=False,
        help_text="Попадает в перечень оборудования акта проверки работоспособности.",
    )
    maintenance_group = models.CharField(
        "группа ТО", max_length=20, choices=MaintenanceGroup.choices, blank=True, default=""
    )
    is_active = models.BooleanField("активен", default=True)
    note = models.TextField("примечание", blank=True)
    created_at = models.DateTimeField("создан", auto_now_add=True)
    updated_at = models.DateTimeField("изменён", auto_now=True)

    class Meta:
        verbose_name = "товар / работа"
        verbose_name_plural = "товары и работы"
        ordering = ["-category__kind", "category__sort_order", "name"]

    def __str__(self):
        return self.name

    @property
    def document_name(self) -> str:
        """Название в документах для клиента."""
        return self.client_name or self.name

    def clean(self):
        errors = {}
        if self.price_mode == self.PriceMode.FIXED and self.fixed_price is None:
            errors["fixed_price"] = "Укажите фиксированную цену."
        if self.price_mode == self.PriceMode.CUSTOM_MARKUP and self.custom_markup_percent is None:
            errors["custom_markup_percent"] = "Укажите свою наценку."
        if (
            self.category_id
            and self.category.kind == Category.Kind.LABOR
            and self.price_mode != self.PriceMode.FIXED
        ):
            errors["price_mode"] = "У работ нет закупочной цены: используйте фиксированную цену."
        if errors:
            raise ValidationError(errors)

    def max_purchase_price(self) -> Decimal | None:
        return self.offers.filter(is_active=True).aggregate(m=Max("price"))["m"]

    def sale_price_info(self) -> PriceResult:
        return calculate_sale_price(self)

    @property
    def sale_price(self) -> Decimal | None:
        return self.sale_price_info().sale_price


class Supplier(models.Model):
    name = models.CharField("название", max_length=200, unique=True)
    phone = models.CharField("телефон", max_length=100, blank=True)
    address = models.CharField("адрес", max_length=300, blank=True)
    note = models.TextField("примечание", blank=True)
    is_active = models.BooleanField("активен", default=True)

    class Meta:
        verbose_name = "магазин"
        verbose_name_plural = "магазины"
        ordering = ["name"]

    def __str__(self):
        return self.name


class SupplierOffer(models.Model):
    """Позиция в прайсе магазина. product пуст — строка импорта ещё не сопоставлена с каталогом."""

    supplier = models.ForeignKey(
        Supplier, on_delete=models.CASCADE, related_name="offers", verbose_name="магазин"
    )
    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="offers",
        null=True,
        blank=True,
        verbose_name="товар каталога",
    )
    supplier_sku = models.CharField("артикул магазина", max_length=100, blank=True)
    supplier_name = models.CharField("название у магазина", max_length=300, blank=True)
    price = models.DecimalField("закупочная цена, сом", **MONEY, validators=NON_NEGATIVE)
    price_updated_at = models.DateField("цена актуальна на", default=timezone.localdate)
    is_active = models.BooleanField("активно", default=True)

    class Meta:
        verbose_name = "цена магазина"
        verbose_name_plural = "цены магазинов"
        ordering = ["product", "-price"]
        constraints = [
            models.UniqueConstraint(
                fields=["supplier", "product"],
                condition=Q(product__isnull=False),
                name="uniq_offer_per_supplier_product",
            )
        ]

    def __str__(self):
        return f"{self.supplier}: {self.product or self.supplier_name} — {self.price}"

    def save(self, *args, **kwargs):
        previous_price = None
        if self.pk:
            previous_price = (
                SupplierOffer.objects.filter(pk=self.pk).values_list("price", flat=True).first()
            )
        super().save(*args, **kwargs)
        if previous_price != self.price:
            PriceHistory.objects.create(offer=self, price=self.price, recorded_on=self.price_updated_at)


class PriceHistory(models.Model):
    offer = models.ForeignKey(
        SupplierOffer, on_delete=models.CASCADE, related_name="history", verbose_name="предложение"
    )
    price = models.DecimalField("цена, сом", **MONEY)
    recorded_on = models.DateField("дата")
    created_at = models.DateTimeField("записано", auto_now_add=True)

    class Meta:
        verbose_name = "изменение цены"
        verbose_name_plural = "история цен"
        ordering = ["-recorded_on", "-created_at"]

    def __str__(self):
        return f"{self.recorded_on}: {self.price}"


class KindManager(models.Manager):
    def __init__(self, kind):
        super().__init__()
        self.kind = kind

    def get_queryset(self):
        return super().get_queryset().filter(category__kind=self.kind)


class Material(Product):
    """Товары (материалы и оборудование) — отдельный раздел меню."""

    objects = KindManager(Category.Kind.MATERIAL)

    class Meta:
        proxy = True
        verbose_name = "товар"
        verbose_name_plural = "товары"


class Work(Product):
    """Работы — отдельный раздел меню. Цена всегда фиксированная."""

    objects = KindManager(Category.Kind.LABOR)

    class Meta:
        proxy = True
        verbose_name = "работа"
        verbose_name_plural = "работы"

    def clean(self):
        self.price_mode = Product.PriceMode.FIXED
        super().clean()

    def save(self, *args, **kwargs):
        self.price_mode = Product.PriceMode.FIXED
        super().save(*args, **kwargs)
