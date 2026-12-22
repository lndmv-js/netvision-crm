from django.db import models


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
    kp_terms = models.TextField(
        "условия в конце КП", blank=True,
        help_text="Каждый пункт с новой строки: сроки монтажа, гарантия, срок действия предложения…",
    )

    class Meta:
        verbose_name = "реквизиты для документов"
        verbose_name_plural = "реквизиты для документов"

    def __str__(self):
        return self.legal_name

    @classmethod
    def load(cls) -> "CompanyProfile":
        obj = cls.objects.order_by("pk").first()
        return obj or cls.objects.create()
