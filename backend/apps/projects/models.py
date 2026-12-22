from django.db import IntegrityError, models, transaction
from django.utils import timezone

from apps.clients.models import Client


class SystemType(models.Model):
    """Тип системы: АПС, ОПС, видеонаблюдение, СКУД и домофония.
    От него зависят товары в КП и тип договора."""

    code = models.SlugField("код", max_length=30, unique=True)
    name = models.CharField("название", max_length=200)
    short_name = models.CharField("сокращение", max_length=30, blank=True)
    sort_order = models.PositiveIntegerField("порядок", default=0)

    class Meta:
        verbose_name = "тип системы"
        verbose_name_plural = "типы систем"
        ordering = ["sort_order", "name"]

    def __str__(self):
        return self.short_name or self.name


def next_project_number(date) -> str:
    """ГГММДД + порядковый номер за этот день: 2612201, 2612202, … 26122010."""
    prefix = date.strftime("%y%m%d")
    taken = Project.objects.filter(number__startswith=prefix).values_list("number", flat=True)
    suffixes = [int(n[len(prefix):]) for n in taken if n[len(prefix):].isdigit()]
    return f"{prefix}{max(suffixes, default=0) + 1}"


class Project(models.Model):
    """Объект — с него начинается работа. Смета, договор и акты создаются из объекта
    и берут из него номер, заказчика и адрес."""

    number = models.CharField(
        "номер", max_length=20, unique=True, blank=True,
        help_text="Присваивается автоматически: дата ГГММДД + порядковый номер за день.",
    )
    date = models.DateField("дата", default=timezone.localdate)
    client = models.ForeignKey(
        Client, on_delete=models.PROTECT, related_name="projects", verbose_name="заказчик"
    )
    name = models.CharField("название объекта", max_length=300, help_text="Например: Швейный цех")
    address = models.CharField("адрес объекта", max_length=300)
    # Ответственное лицо — если объект ведёт не сам заказчик (необязательно).
    contact_person = models.CharField("ФИО", max_length=200, blank=True)
    contact_position = models.CharField(
        "должность / кем приходится", max_length=200, blank=True,
        help_text="Например: завхоз, управляющий, сын владельца.",
    )
    contact_phone = models.CharField("телефон", max_length=100, blank=True)
    contact_other = models.CharField("другие контакты", max_length=300, blank=True, help_text="WhatsApp, e-mail…")
    systems = models.ManyToManyField(SystemType, blank=True, related_name="projects", verbose_name="системы")
    note = models.TextField("примечание", blank=True)
    created_at = models.DateTimeField("создан", auto_now_add=True)
    updated_at = models.DateTimeField("изменён", auto_now=True)

    class Meta:
        verbose_name = "объект"
        verbose_name_plural = "объекты"
        ordering = ["-date", "-number"]

    def __str__(self):
        return f"№{self.number} · {self.name}"

    def save(self, *args, **kwargs):
        if self.number:
            return super().save(*args, **kwargs)
        # Два объекта, созданные одновременно, могут получить один номер:
        # уникальный индекс не даст сохранить второй, тогда берём следующий.
        for _ in range(5):
            self.number = next_project_number(self.date)
            try:
                with transaction.atomic():
                    return super().save(*args, **kwargs)
            except IntegrityError:
                if not Project.objects.filter(number=self.number).exists():
                    raise  # ошибка не из-за номера
                self.number = ""
        raise IntegrityError("Не удалось присвоить номер объекту, попробуйте ещё раз.")
