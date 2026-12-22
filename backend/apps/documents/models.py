from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone

from .kp_texts import compose


class CompanyProfile(models.Model):
    """Наши реквизиты для шапки и подписи документов. Запись одна, правится в админке."""

    brand = models.CharField("название в шапке", max_length=100, default="NETVISION")
    legal_name = models.CharField(
        "исполнитель", max_length=300, default="ИП Козаченко Петр Станиславович",
        help_text="Как пишем в документах.",
    )
    contract_name = models.CharField(
        "исполнитель в договорах", max_length=300,
        default="Индивидуальный предприниматель Козаченко Петр Станиславович",
        help_text="Как в преамбуле договора.",
    )
    signer = models.CharField("подпись (Ф.И.О. кратко)", max_length=100, default="Козаченко П. С.")
    inn = models.CharField("ИНН", max_length=30, blank=True)
    okpo = models.CharField("ОКПО", max_length=30, blank=True)
    address = models.CharField("юридический адрес", max_length=300, blank=True)
    phones = models.CharField("телефоны", max_length=300, blank=True, help_text="Через запятую.")
    email = models.EmailField("e-mail", blank=True)
    website = models.CharField("сайт / Instagram", max_length=200, blank=True)
    bank_name = models.CharField("банк", max_length=200, blank=True)
    bank_account = models.CharField("расчётный счёт", max_length=50, blank=True)
    bank_bik = models.CharField("БИК", max_length=20, blank=True)
    bank_details = models.TextField("другие реквизиты", blank=True, help_text="Каждая строка — в реквизиты договора.")

    class Meta:
        verbose_name = "реквизиты для документов"
        verbose_name_plural = "реквизиты для документов"

    def __str__(self):
        return self.legal_name

    def requisites(self) -> list[tuple[str, str]]:
        rows = [
            ("Юр. адрес", self.address), ("ИНН", self.inn), ("ОКПО", self.okpo),
            ("Расчётный счёт", self.bank_account), ("БИК", self.bank_bik), ("Банк", self.bank_name),
        ]
        rows += [("", line.strip()) for line in self.bank_details.splitlines() if line.strip()]
        rows.append(("Тел.", self.phones))
        return [(label, value) for label, value in rows if value]

    @classmethod
    def load(cls) -> "CompanyProfile":
        obj = cls.objects.order_by("pk").first()
        return obj or cls.objects.create()


class KpTextTemplate(models.Model):
    """Кусок текста под таблицами КП. Текст КП = начало + тексты его систем + конец;
    подставляется в новое КП, там его можно поправить."""

    class Slot(models.TextChoices):
        START = "start", "Начало (для всех КП)"
        SYSTEM = "system", "Система"
        END = "end", "Конец (для всех КП)"

    slot = models.CharField("часть", max_length=10, choices=Slot.choices, default=Slot.SYSTEM)
    system = models.OneToOneField(
        "projects.SystemType", on_delete=models.CASCADE, related_name="kp_text", verbose_name="система",
        null=True, blank=True,
    )
    text = models.TextField("текст", blank=True)

    class Meta:
        verbose_name = "текст КП"
        verbose_name_plural = "тексты КП"
        constraints = [
            models.UniqueConstraint(fields=["slot"], condition=~models.Q(slot="system"), name="kp_text_one_start_end"),
            models.CheckConstraint(
                condition=models.Q(slot="system", system__isnull=False) | (~models.Q(slot="system") & models.Q(system__isnull=True)),
                name="kp_text_system_only_for_system_slot",
            ),
        ]

    def __str__(self):
        return str(self.system) if self.slot == self.Slot.SYSTEM else self.get_slot_display()


def kp_text_for(systems) -> str:
    """Текст для КП по системам: начало + тексты систем (по порядку систем) + конец."""
    by_slot = {t.slot: t.text for t in KpTextTemplate.objects.exclude(slot=KpTextTemplate.Slot.SYSTEM)}
    system_texts = (
        KpTextTemplate.objects.filter(system__in=systems)
        .order_by("system__sort_order", "system__name")
        .values_list("text", flat=True)
    )
    return compose(by_slot.get("start", ""), system_texts, by_slot.get("end", ""))


class ContractTemplate(models.Model):
    """Шаблон договора для системы. Новый договор копирует текст, дальше правится отдельно."""

    system = models.OneToOneField(
        "projects.SystemType", on_delete=models.CASCADE, related_name="contract_template", verbose_name="система"
    )
    subject = models.CharField(
        "предмет (под заголовком)", max_length=300,
        help_text="Строка под «ДОГОВОР ПОДРЯДА №…»: «на установку автоматической пожарной сигнализации».",
    )
    text = models.TextField("текст договора")

    class Meta:
        verbose_name = "шаблон договора"
        verbose_name_plural = "шаблоны договоров"
        ordering = ["system__sort_order", "system__name"]

    def __str__(self):
        return f"Договор: {self.system}"


class Contract(models.Model):
    """Договор подряда — один на КП, номер = номер КП. Суммы и предоплата — из КП."""

    estimate = models.OneToOneField(
        "estimates.Estimate", on_delete=models.CASCADE, related_name="contract", verbose_name="КП"
    )
    date = models.DateField("дата договора", default=timezone.localdate)
    work_days = models.PositiveIntegerField(
        "срок работ, календарных дней", default=25, validators=[MinValueValidator(1), MaxValueValidator(999)]
    )
    subject = models.CharField("предмет (под заголовком)", max_length=300)
    text = models.TextField(
        "текст договора", blank=True,
        help_text="Скопирован из шаблона системы — можно править под этот договор. "
                  "Очистите поле и сохраните — текст возьмётся из шаблона заново.",
    )
    created_at = models.DateTimeField("создан", auto_now_add=True)

    class Meta:
        verbose_name = "договор"
        verbose_name_plural = "договоры"
        ordering = ["-date", "-pk"]

    def __str__(self):
        return f"Договор №{self.number}"

    @property
    def number(self) -> str:
        return self.estimate.number

    @staticmethod
    def template_for(estimate) -> "ContractTemplate | None":
        return (
            ContractTemplate.objects.filter(system__in=estimate.systems.all())
            .order_by("system__sort_order", "system__name").first()
        )

    @classmethod
    def create_for(cls, estimate) -> "Contract":
        template = cls.template_for(estimate)
        if template is None:
            systems = ", ".join(str(s) for s in estimate.systems.all())
            raise ValueError(f"Нет шаблона договора для «{systems}». Добавьте его в «Документы → Шаблоны договоров».")
        return cls.objects.create(estimate=estimate, subject=template.subject, text=template.text)

    def fill_text_from_template(self) -> bool:
        if self.text.strip():
            return False
        template = self.template_for(self.estimate)
        if template is None:
            return False
        self.text = template.text
        self.subject = self.subject or template.subject
        Contract.objects.filter(pk=self.pk).update(text=self.text, subject=self.subject)
        return True
