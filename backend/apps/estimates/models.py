from decimal import ROUND_CEILING, Decimal

from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone

from apps.catalog.models import MONEY, NON_NEGATIVE, Product, Supplier, SupplierOffer, Unit

ZERO = Decimal("0")
CENT = Decimal("0.01")
PREPAYMENT_STEP = Decimal("1000")


class SystemType(models.Model):
    """Тип системы: АПС, ОС, видеонаблюдение, СКУД. От него зависят тексты документов."""

    code = models.SlugField("код", max_length=30, unique=True)
    name = models.CharField("название", max_length=200)
    short_name = models.CharField("сокращение", max_length=30, blank=True)
    sort_order = models.PositiveIntegerField("порядок", default=0)

    class Meta:
        verbose_name = "тип системы"
        verbose_name_plural = "типы систем"
        ordering = ["sort_order", "name"]

    def __str__(self):
        return self.short_name or self.name


class Estimate(models.Model):
    number = models.CharField(
        "номер", max_length=50, blank=True, help_text="Схема нумерации будет согласована позже."
    )
    date = models.DateField("дата", default=timezone.localdate)
    systems = models.ManyToManyField(SystemType, blank=True, verbose_name="системы")
    client_name = models.CharField("заказчик", max_length=300, blank=True)
    object_name = models.CharField("объект", max_length=300, blank=True)
    object_address = models.CharField("адрес объекта", max_length=300, blank=True)

    prepayment_percent = models.DecimalField(
        "предоплата, % от итога",
        max_digits=5,
        decimal_places=2,
        default=Decimal("70"),
        validators=[MinValueValidator(ZERO), MaxValueValidator(Decimal("100"))],
    )
    prepayment_manual = models.DecimalField(
        "предоплата вручную, сом",
        **MONEY,
        null=True,
        blank=True,
        validators=NON_NEGATIVE,
        help_text="Если заполнено, заменяет расчёт по проценту.",
    )
    note = models.TextField("примечание", blank=True)
    created_at = models.DateTimeField("создана", auto_now_add=True)
    updated_at = models.DateTimeField("изменена", auto_now=True)

    class Meta:
        verbose_name = "смета"
        verbose_name_plural = "сметы"
        ordering = ["-date", "-id"]

    def __str__(self):
        parts = [p for p in (self.number and f"№{self.number}", self.object_name, self.client_name) if p]
        return " · ".join(parts) or f"Смета #{self.pk}"

    # --- итоги -------------------------------------------------------------
    def _lines(self, section=None):
        lines = list(self.lines.all())
        return [ln for ln in lines if section is None or ln.section == section]

    def section_total(self, section) -> Decimal:
        return sum((ln.amount for ln in self._lines(section)), ZERO)

    @property
    def materials_total(self) -> Decimal:
        return self.section_total(EstimateLine.Section.MATERIALS)

    @property
    def labor_total(self) -> Decimal:
        return self.section_total(EstimateLine.Section.LABOR)

    @property
    def total(self) -> Decimal:
        return self.section_total(None)

    @property
    def purchase_total(self) -> Decimal:
        return sum((ln.purchase_amount or ZERO for ln in self._lines()), ZERO)

    @property
    def materials_margin(self) -> Decimal:
        """Маржа на материалах: цена клиенту минус закупка (по строкам с известной закупкой)."""
        return sum(
            (ln.margin for ln in self._lines(EstimateLine.Section.MATERIALS) if ln.margin is not None),
            ZERO,
        )

    @property
    def lines_without_purchase_price(self) -> int:
        return sum(
            1
            for ln in self._lines(EstimateLine.Section.MATERIALS)
            if ln.purchase_price is None
        )

    def fill_missing_purchase_prices(self) -> int:
        """Подставляет закупку из каталога в строки, где её нет (прайс появился позже сметы).
        Уже заполненные закупочные цены не меняет. Возвращает число обновлённых строк."""
        updated = 0
        for line in self.lines.filter(purchase_price__isnull=True, product__isnull=False):
            line.purchase_price = line._catalog_purchase_price()
            if line.purchase_price is not None:
                line.save(update_fields=["purchase_price"])
                updated += 1
        return updated

    @property
    def prepayment(self) -> Decimal:
        if self.prepayment_manual is not None:
            return self.prepayment_manual
        raw = self.total * self.prepayment_percent / Decimal("100")
        return (raw / PREPAYMENT_STEP).to_integral_value(rounding=ROUND_CEILING) * PREPAYMENT_STEP

    @property
    def remainder(self) -> Decimal:
        return self.total - self.prepayment

    def clean(self):
        # Строки сохраняются после самой сметы, поэтому здесь проверяем только то,
        # что уже есть в базе. Полная проверка — в админке (formset) и в тестах.
        if self.pk and self.prepayment_manual is not None and self.prepayment_manual > self.total:
            raise ValidationError(
                {"prepayment_manual": f"Предоплата больше итога сметы ({self.total} сом)."}
            )


class EstimateLine(models.Model):
    """Строка сметы. Название, ед. изм. и цены — снимок на момент добавления:
    изменения каталога и прайсов не меняют уже составленные сметы."""

    class Section(models.TextChoices):
        MATERIALS = "materials", "Материалы и оборудование"
        LABOR = "labor", "Трудозатраты"

    estimate = models.ForeignKey(
        Estimate, on_delete=models.CASCADE, related_name="lines", verbose_name="смета"
    )
    section = models.CharField("раздел", max_length=20, choices=Section.choices, default=Section.MATERIALS)
    position = models.PositiveIntegerField("№", default=0)
    product = models.ForeignKey(
        Product, on_delete=models.SET_NULL, null=True, blank=True, verbose_name="товар / работа"
    )
    name = models.CharField(
        "наименование в документе", max_length=300, blank=True,
        help_text="Пусто — возьмётся из каталога. Можно дописать, например «(окончательный метраж по факту)».",
    )
    unit = models.CharField("ед. изм.", max_length=10, choices=Unit.choices, blank=True)
    quantity = models.DecimalField(
        "кол-во", max_digits=12, decimal_places=2, default=Decimal("1"),
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    sale_price = models.DecimalField(
        "цена клиенту, сом", **MONEY, null=True, blank=True, validators=NON_NEGATIVE,
        help_text="Пусто — возьмётся расчётная цена из каталога.",
    )
    supplier = models.ForeignKey(
        Supplier, on_delete=models.SET_NULL, null=True, blank=True, verbose_name="магазин закупки",
        help_text="Где планируем купить. Пусто — закупка считается по самому дорогому предложению.",
    )
    purchase_price = models.DecimalField(
        "закупка за ед., сом", **MONEY, null=True, blank=True, validators=NON_NEGATIVE
    )

    class Meta:
        verbose_name = "строка сметы"
        verbose_name_plural = "строки сметы"
        ordering = ["-section", "position", "id"]  # сначала материалы, потом работы

    def __str__(self):
        return self.name or str(self.product or "—")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._initial_product_id = self.product_id
        self._initial_supplier_id = self.supplier_id

    # --- подстановка из каталога ------------------------------------------
    def apply_catalog_defaults(self):
        """Заполняет пустые поля из каталога. При смене товара или магазина
        пересчитывает закупку; уже введённые цены и название не трогает."""
        product = self.product
        product_changed = self.product_id != self._initial_product_id
        supplier_changed = self.supplier_id != self._initial_supplier_id

        if product is None:
            return
        if not self.name:
            self.name = product.name
        if not self.unit:
            self.unit = product.unit
        if self.sale_price is None:
            self.sale_price = product.sale_price
        if self.purchase_price is None or product_changed or supplier_changed:
            self.purchase_price = self._catalog_purchase_price()

    def _catalog_purchase_price(self):
        if self.supplier_id:
            offer = SupplierOffer.objects.filter(
                product=self.product, supplier_id=self.supplier_id, is_active=True
            ).first()
            if offer:
                return offer.price
        return self.product.max_purchase_price()

    def clean(self):
        self.apply_catalog_defaults()
        errors = {}
        if not self.name:
            errors["name"] = "Выберите товар из каталога или впишите наименование."
        if self.sale_price is None:
            errors["sale_price"] = "Цена не определена: укажите вручную или задайте цену в каталоге."
        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        self.apply_catalog_defaults()
        if not self.position:
            last = (
                EstimateLine.objects.filter(estimate_id=self.estimate_id, section=self.section)
                .exclude(pk=self.pk)
                .aggregate(m=models.Max("position"))["m"]
            )
            self.position = (last or 0) + 1
        super().save(*args, **kwargs)
        self._initial_product_id = self.product_id
        self._initial_supplier_id = self.supplier_id

    # --- суммы ------------------------------------------------------------
    @property
    def amount(self) -> Decimal:
        return ((self.sale_price or ZERO) * self.quantity).quantize(CENT)

    @property
    def purchase_amount(self) -> Decimal | None:
        if self.purchase_price is None:
            return None
        return (self.purchase_price * self.quantity).quantize(CENT)

    @property
    def margin(self) -> Decimal | None:
        if self.purchase_amount is None:
            return None
        return self.amount - self.purchase_amount
