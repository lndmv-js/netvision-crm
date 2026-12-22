from django.db import models

from .kp_texts import merge_texts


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
    """Текст под таблицами КП для системы. Подставляется в новое КП, там его можно поправить."""

    system = models.OneToOneField(
        "projects.SystemType", on_delete=models.CASCADE, related_name="kp_text", verbose_name="система"
    )
    text = models.TextField("текст", blank=True)

    class Meta:
        verbose_name = "текст КП"
        verbose_name_plural = "тексты КП"
        ordering = ["system__sort_order", "system__name"]

    def __str__(self):
        return f"Текст КП: {self.system}"


def kp_text_for(systems) -> str:
    """Текст для КП по его системам: тексты систем подряд, одинаковые строки — один раз."""
    texts = [t.text for t in KpTextTemplate.objects.filter(system__in=systems)]
    return merge_texts(texts)

