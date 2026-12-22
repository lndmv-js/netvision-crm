from django.db import models

from .kp_texts import compose


class CompanyProfile(models.Model):
    """Наши реквизиты для шапки и подписи документов. Запись одна, правится в админке."""

    brand = models.CharField("название в шапке", max_length=100, default="NETVISION")
    legal_name = models.CharField(
        "исполнитель", max_length=300, default="ИП Козаченко Петр Станиславович",
        help_text="Как пишем в документах.",
    )
    signer = models.CharField("подпись (Ф.И.О. кратко)", max_length=100, default="Козаченко П. С.")
    inn = models.CharField("ИНН", max_length=30, blank=True)
    address = models.CharField("адрес", max_length=300, blank=True)
    phones = models.CharField("телефоны", max_length=300, blank=True, help_text="Через запятую.")
    email = models.EmailField("e-mail", blank=True)
    website = models.CharField("сайт / Instagram", max_length=200, blank=True)
    bank_details = models.TextField("банковские реквизиты", blank=True)

    class Meta:
        verbose_name = "реквизиты для документов"
        verbose_name_plural = "реквизиты для документов"

    def __str__(self):
        return self.legal_name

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
