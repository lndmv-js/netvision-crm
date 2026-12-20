from django.db import models


class Client(models.Model):
    """Заказчик. Реквизиты для договоров (директор, основание, банк) добавим вместе с модулем договоров."""

    class Kind(models.TextChoices):
        PERSON = "person", "Физическое лицо"
        ENTREPRENEUR = "ip", "ИП"
        COMPANY = "company", "Юридическое лицо (ОсОО и др.)"

    kind = models.CharField("тип", max_length=20, choices=Kind.choices, default=Kind.PERSON)
    name = models.CharField("название / ФИО", max_length=300)
    phone = models.CharField("телефон", max_length=100, blank=True)
    email = models.EmailField("email", blank=True)
    address = models.CharField("адрес", max_length=300, blank=True)
    inn = models.CharField("ИНН", max_length=20, blank=True)
    note = models.TextField("примечание", blank=True)
    created_at = models.DateTimeField("создан", auto_now_add=True)

    class Meta:
        verbose_name = "заказчик"
        verbose_name_plural = "заказчики"
        ordering = ["name"]

    def __str__(self):
        return self.name
