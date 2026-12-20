"""Расчёт цены клиенту.

Правила (согласованы с владельцем 20.12.2026):
- базой служит закупочная цена из САМОГО ДОРОГОГО активного предложения магазинов;
- процент наценки берётся из ступени категории, в которую попадает эта цена
  (у дорогих позиций процент меньше), либо из своей наценки товара;
- итог округляется до 10 сом;
- фиксированная цена товара (и цены работ) применяется как есть.
"""
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

ROUND_STEP = Decimal("10")
HUNDRED = Decimal("100")


def round_price(value: Decimal) -> Decimal:
    """Округление до 10 сом по правилам арифметики (5 и больше — вверх)."""
    return (value / ROUND_STEP).quantize(Decimal("1"), rounding=ROUND_HALF_UP) * ROUND_STEP


def apply_markup(purchase_price: Decimal, percent: Decimal) -> Decimal:
    return round_price(purchase_price * (HUNDRED + percent) / HUNDRED)


@dataclass(frozen=True)
class PriceResult:
    """Цена клиенту и откуда она взялась. sale_price=None — цену определить нельзя."""

    sale_price: Decimal | None
    base_purchase_price: Decimal | None = None
    markup_percent: Decimal | None = None
    source: str = ""

    @property
    def margin(self) -> Decimal | None:
        """Маржа относительно самой дорогой закупки (минимальная гарантированная)."""
        if self.sale_price is None or self.base_purchase_price is None:
            return None
        return self.sale_price - self.base_purchase_price


def calculate_sale_price(product) -> PriceResult:
    from .models import Product  # локальный импорт, чтобы не было цикла

    if product.price_mode == Product.PriceMode.FIXED:
        if product.fixed_price is None:
            return PriceResult(None, source="фиксированная цена не задана")
        return PriceResult(
            product.fixed_price,
            base_purchase_price=product.max_purchase_price(),
            source="фиксированная цена",
        )

    base = product.max_purchase_price()
    if base is None:
        return PriceResult(None, source="нет предложений магазинов")

    if product.price_mode == Product.PriceMode.CUSTOM_MARKUP:
        if product.custom_markup_percent is None:
            return PriceResult(None, base, source="своя наценка не задана")
        percent = product.custom_markup_percent
        source = "своя наценка товара"
    else:
        percent = product.category.markup_percent_for(base)
        if percent is None:
            return PriceResult(None, base, source="у категории нет подходящей ступени наценки")
        source = "ступень наценки категории"

    return PriceResult(apply_markup(base, percent), base, percent, source)
