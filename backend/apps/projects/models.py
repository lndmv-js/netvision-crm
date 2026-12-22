from decimal import Decimal

from django.core.validators import MaxValueValidator, MinValueValidator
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

    class Status(models.TextChoices):
        # Черновой список — уточняется у Петра. Меняется вручную в карточке объекта.
        NEW = "new", "Новый"
        KP_SENT = "kp_sent", "КП отправлено"
        CONTRACT = "contract", "Договор"
        IN_PROGRESS = "in_progress", "В работе"
        HANDED_OVER = "handed_over", "Сдан"
        CLOSED = "closed", "Закрыт"
        REFUSED = "refused", "Отказ"

    number = models.CharField(
        "номер", max_length=20, unique=True, blank=True,
        help_text="Присваивается автоматически: дата ГГММДД + порядковый номер за день.",
    )
    date = models.DateField("дата", default=timezone.localdate)
    status = models.CharField("статус", max_length=20, choices=Status.choices, default=Status.NEW)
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
    # Предоплата для общего документа из нескольких КП (и потом для договора):
    # одна сумма от общего итога, округление один раз.
    kp_prepayment_percent = models.DecimalField(
        "предоплата по всем КП, %", max_digits=5, decimal_places=2, default=Decimal("70"),
        validators=[MinValueValidator(Decimal("0")), MaxValueValidator(Decimal("100"))],
    )
    kp_prepayment_manual = models.DecimalField(
        "предоплата по всем КП вручную, сом", max_digits=12, decimal_places=2, null=True, blank=True,
        validators=[MinValueValidator(Decimal("0"))],
        help_text="Если заполнено, заменяет расчёт по проценту.",
    )
    kp_text = models.TextField(
        "текст под таблицами общего КП", blank=True,
        help_text="Для документа «Все КП одним документом». Пусто — собирается из «Тексты КП» "
                  "по системам всех КП (начало, системы, конец).",
    )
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

    # --- все КП объекта вместе ----------------------------------------------
    @property
    def kp_total(self) -> Decimal:
        return sum((e.total for e in self.estimates.all()), Decimal("0"))

    @property
    def kp_prepayment(self) -> Decimal:
        if self.kp_prepayment_manual is not None:
            return self.kp_prepayment_manual
        from apps.estimates.models import calc_prepayment

        return calc_prepayment(self.kp_total, self.kp_prepayment_percent)

    def combined_kp_text(self) -> str:
        if self.kp_text.strip():
            return self.kp_text
        from apps.documents.models import kp_text_for
        from apps.projects.models import SystemType

        return kp_text_for(SystemType.objects.filter(estimates__project=self).distinct())

    @property
    def kp_remainder(self) -> Decimal:
        return self.kp_total - self.kp_prepayment
