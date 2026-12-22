from django.db import models


def short_fio(full_name: str) -> str:
    """«Асанов Бакыт Маратович» → «Асанов Б. М.»"""
    parts = full_name.split()
    if len(parts) < 2:
        return full_name.strip()
    return parts[0] + " " + " ".join(f"{p[0]}." for p in parts[1:3])


class Client(models.Model):
    """Заказчик. От типа зависит, как он записан в договоре и актах."""

    class Kind(models.TextChoices):
        PERSON = "person", "Физическое лицо"
        ENTREPRENEUR = "ip", "ИП"
        COMPANY = "company", "Юридическое лицо (ОсОО и др.)"

    class Gender(models.TextChoices):
        MALE = "m", "мужской"
        FEMALE = "f", "женский"

    kind = models.CharField("тип", max_length=20, choices=Kind.choices, default=Kind.PERSON)
    name = models.CharField(
        "название / ФИО", max_length=300,
        help_text="Физлицо и ИП — ФИО полностью: «Асанов Бакыт Маратович». Юрлицо — «ОсОО «Ромашка»».",
    )
    gender = models.CharField(
        "пол", max_length=1, choices=Gender.choices, default=Gender.MALE,
        help_text="Для физлица и ИП: «именуемый» или «именуемая» в договоре.",
    )
    phone = models.CharField("телефон", max_length=100, blank=True)
    email = models.EmailField("email", blank=True)
    address = models.CharField("адрес", max_length=300, blank=True, help_text="Юрлицо — юридический адрес.")
    inn = models.CharField("ИНН / ПИН", max_length=20, blank=True)

    # физлицо
    passport = models.CharField("паспорт: серия и номер", max_length=50, blank=True)
    passport_issued = models.CharField(
        "паспорт: кем и когда выдан", max_length=200, blank=True, help_text="Например: МКК 211021 от 01.02.2020"
    )

    # юрлицо
    okpo = models.CharField("ОКПО", max_length=20, blank=True)
    director_name = models.CharField(
        "руководитель (ФИО)", max_length=200, blank=True, help_text="Для подписи: «Иванов Иван Иванович»."
    )
    director_in_face = models.CharField(
        "в лице кого", max_length=300, blank=True,
        help_text="Как в договоре после «в лице»: «директора Иванова Ивана Ивановича».",
    )
    basis = models.CharField("действует на основании", max_length=200, default="Устава", blank=True)

    # банк
    bank_name = models.CharField("банк", max_length=200, blank=True)
    bank_account = models.CharField("расчётный счёт", max_length=50, blank=True)
    bank_bik = models.CharField("БИК", max_length=20, blank=True)
    bank_swift = models.CharField("SWIFT", max_length=20, blank=True)
    bank_extra = models.TextField("другие реквизиты", blank=True, help_text="Каждая строка попадёт в реквизиты договора.")

    note = models.TextField("примечание", blank=True)
    created_at = models.DateTimeField("создан", auto_now_add=True)

    class Meta:
        verbose_name = "заказчик"
        verbose_name_plural = "заказчики"
        ordering = ["name"]

    def __str__(self):
        return self.name

    # --- как заказчик пишется в документах --------------------------------------
    @property
    def is_company(self) -> bool:
        return self.kind == self.Kind.COMPANY

    @property
    def signer(self) -> str:
        """Подпись: «Асанов Б. М.»; у юрлица — руководитель."""
        return short_fio(self.director_name if self.is_company else self.name)

    @property
    def doc_title(self) -> str:
        """Название в реквизитах и актах: «ИП Асанов Бакыт Маратович»."""
        return f"ИП {self.name}" if self.kind == self.Kind.ENTREPRENEUR else self.name

    @property
    def called(self) -> str:
        if self.is_company:
            return "именуемое"
        return "именуемая" if self.gender == self.Gender.FEMALE else "именуемый"

    @property
    def acting(self) -> str:
        return "действующая" if self.gender == self.Gender.FEMALE and not self.is_company else "действующий"

    def contract_party(self) -> str:
        """Заказчик в преамбуле договора (без «именуемый»)."""
        if self.kind == self.Kind.ENTREPRENEUR:
            return f"Индивидуальный предприниматель {self.name}"
        if self.is_company:
            text = self.name
            if self.director_in_face:
                text += f", в лице {self.director_in_face}, действующего на основании {self.basis or 'Устава'}"
            return text
        citizen = "Гражданка" if self.gender == self.Gender.FEMALE else "Гражданин"
        text = f"{citizen} Кыргызской Республики {self.name}"
        if self.passport:
            text += f", паспорт {self.passport}"
            if self.passport_issued:
                text += f", выдан {self.passport_issued}"
        return text

    def act_party(self) -> str:
        """Заказчик в акте: «ИП …, действующий на основании Свидетельства…»."""
        if self.kind == self.Kind.ENTREPRENEUR:
            return (f"ИП {self.name}, {self.acting} на основании Свидетельства о регистрации "
                    "индивидуального предпринимателя")
        return self.contract_party()

    def requisites(self) -> list[tuple[str, str]]:
        """Строки реквизитов: (подпись, значение); пустые пропускаются."""
        rows = [
            ("Юр. адрес" if self.is_company else "Адрес", self.address),
            ("ИНН" if self.kind != self.Kind.PERSON else "ПИН", self.inn),
            ("ОКПО", self.okpo if self.is_company else ""),
            ("Паспорт", " ".join(filter(None, [self.passport, self.passport_issued and f"выдан {self.passport_issued}"]))
             if self.kind == self.Kind.PERSON else ""),
            ("Банк", self.bank_name),
            ("Расчётный счёт", self.bank_account),
            ("БИК", self.bank_bik),
            ("SWIFT", self.bank_swift),
        ]
        rows += [("", line.strip()) for line in self.bank_extra.splitlines() if line.strip()]
        rows.append(("Тел.", self.phone))
        return [(label, value) for label, value in rows if value]

    def missing_for_contract(self) -> list[str]:
        need = {"адрес": self.address, "ИНН / ПИН": self.inn}
        if self.kind == self.Kind.PERSON:
            need["паспорт"] = self.passport
        if self.is_company:
            need.update({"руководитель": self.director_name, "в лице кого": self.director_in_face})
        if self.kind != self.Kind.PERSON:
            need.update({"банк": self.bank_name, "расчётный счёт": self.bank_account})
        return [label for label, value in need.items() if not value]
