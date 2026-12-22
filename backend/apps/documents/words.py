"""Сумма прописью: 220000 → «двести двадцать тысяч»."""

ONES_M = ["", "один", "два", "три", "четыре", "пять", "шесть", "семь", "восемь", "девять"]
ONES_F = ["", "одна", "две"] + ONES_M[3:]
TEENS = ["десять", "одиннадцать", "двенадцать", "тринадцать", "четырнадцать", "пятнадцать",
         "шестнадцать", "семнадцать", "восемнадцать", "девятнадцать"]
TENS = ["", "", "двадцать", "тридцать", "сорок", "пятьдесят", "шестьдесят", "семьдесят", "восемьдесят", "девяносто"]
HUNDREDS = ["", "сто", "двести", "триста", "четыреста", "пятьсот", "шестьсот", "семьсот", "восемьсот", "девятьсот"]
# (формы слова, женский род)
SCALES = [
    (None, False),
    (("тысяча", "тысячи", "тысяч"), True),
    (("миллион", "миллиона", "миллионов"), False),
    (("миллиард", "миллиарда", "миллиардов"), False),
]


def plural(n: int, forms) -> str:
    if 11 <= n % 100 <= 19:
        return forms[2]
    return forms[0] if n % 10 == 1 else forms[1] if 2 <= n % 10 <= 4 else forms[2]


def _triad(n: int, female: bool) -> list[str]:
    words = [HUNDREDS[n // 100]]
    rest = n % 100
    if 10 <= rest <= 19:
        words.append(TEENS[rest - 10])
    else:
        words += [TENS[rest // 10], (ONES_F if female else ONES_M)[rest % 10]]
    return [w for w in words if w]


def number_words(n) -> str:
    n = int(n)
    if n == 0:
        return "ноль"
    if n < 0:
        return "минус " + number_words(-n)
    parts, scale = [], 0
    while n:
        n, triad = divmod(n, 1000)
        if triad:
            forms, female = SCALES[scale]
            group = _triad(triad, female)
            if forms:
                group.append(plural(triad, forms))
            parts = group + parts
        scale += 1
    return " ".join(parts)
