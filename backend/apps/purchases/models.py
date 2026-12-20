from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone

from apps.catalog.models import MONEY, NON_NEGATIVE, Product, Supplier
from apps.estimates.models import Estimate

ZERO = Decimal("0")


class Purchase(models.Model):
    """Фактическая закупка: что, где, когда и почём куплено. Нужна для гарантии и учёта."""

    supplier = models.ForeignKey(
        Supplier, on_delete=models.PROTECT, related_name="purchases", verbose_name="магазин"
    )
    date = models.DateField("дата закупки", default=timezone.localdate)
    document_number = models.CharField("№ чека / накладной", max_length=100, blank=True)
    receipt = models.FileField("скан чека / накладной", upload_to="purchases/%Y/%m/", blank=True)
    estimate = models.ForeignKey(
        Estimate,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="purchases",
        verbose_name="под смету",
    )
    note = models.TextField("примечание", blank=True)
    created_at = models.DateTimeField("создана", auto_now_add=True)

    class Meta:
        verbose_name = "закупка"
        verbose_name_plural = "закупки"
        ordering = ["-date", "-id"]

    def __str__(self):
        doc = f" №{self.document_number}" if self.document_number else ""
        return f"{self.date:%d.%m.%Y} · {self.supplier}{doc}"

    @property
    def total(self) -> Decimal:
        return sum((ln.amount for ln in self.lines.all()), ZERO)


class PurchaseLine(models.Model):
    purchase = models.ForeignKey(
        Purchase, on_delete=models.CASCADE, related_name="lines", verbose_name="закупка"
    )
    product = models.ForeignKey(
        Product, on_delete=models.PROTECT, related_name="purchase_lines", verbose_name="товар"
    )
    quantity = models.DecimalField(
        "кол-во", max_digits=12, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))]
    )
    price = models.DecimalField("цена за ед., сом", **MONEY, validators=NON_NEGATIVE)
    serial_numbers = models.TextField(
        "серийные номера", blank=True, help_text="По одному в строке. Для гарантийных случаев."
    )

    class Meta:
        verbose_name = "позиция закупки"
        verbose_name_plural = "позиции закупки"
        ordering = ["id"]

    def __str__(self):
        return f"{self.product} × {self.quantity}"

    @property
    def amount(self) -> Decimal:
        return (self.price * self.quantity).quantize(Decimal("0.01"))
