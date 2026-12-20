from decimal import Decimal


def money(value: Decimal | None, empty: str = "—") -> str:
    """50400.00 → «50 400», 12.5 → «12,50». Пробел-разделитель тысяч, как в документах."""
    if value is None:
        return empty
    value = Decimal(value)
    if value == value.to_integral_value():
        text = f"{int(value):,}"
    else:
        text = f"{value:,.2f}".replace(".", "#")
    return text.replace(",", "\u00a0").replace("#", ",")
