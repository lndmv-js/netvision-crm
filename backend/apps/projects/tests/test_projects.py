import datetime as dt

from django.test import TestCase

from apps.clients.models import Client
from apps.projects.models import Project


class NumberingTests(TestCase):
    def setUp(self):
        self.client_obj = Client.objects.create(name="Заказчик")

    def make(self, day, **kw):
        return Project.objects.create(client=self.client_obj, name="Объект", address="Бишкек", date=day, **kw)

    def test_number_is_date_plus_sequence(self):
        day = dt.date(2026, 12, 20)
        self.assertEqual(self.make(day).number, "2612201")
        self.assertEqual(self.make(day).number, "2612202")
        self.assertEqual(self.make(dt.date(2026, 12, 21)).number, "2612211")

    def test_tenth_project_of_the_day(self):
        day = dt.date(2026, 12, 20)
        numbers = [self.make(day).number for _ in range(10)]
        self.assertEqual(numbers[-1], "26122010")
        self.assertEqual(self.make(day).number, "26122011")

    def test_manual_and_legacy_numbers_respected(self):
        day = dt.date(2026, 6, 27)
        self.make(day, number="260627")  # старый номер из договора, без порядкового
        self.assertEqual(self.make(day).number, "2606271")

    def test_number_not_changed_on_resave(self):
        p = self.make(dt.date(2026, 12, 20))
        p.name = "Другое"
        p.save()
        p.refresh_from_db()
        self.assertEqual(p.number, "2612201")
