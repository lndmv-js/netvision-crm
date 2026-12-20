from decimal import Decimal as D

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from apps.catalog.models import Category, Product
from apps.clients.models import Client
from apps.estimates.models import Estimate
from apps.projects.models import Project


def inline_management(prefix, total):
    return {
        f"{prefix}-TOTAL_FORMS": str(total),
        f"{prefix}-INITIAL_FORMS": "0",
        f"{prefix}-MIN_NUM_FORMS": "0",
        f"{prefix}-MAX_NUM_FORMS": "1000",
    }


class AdminFlowTests(TestCase):
    """Сценарий Петра: объект → смета с двумя разделами → итоги."""

    def setUp(self):
        self.user = User.objects.create_superuser("owner", "o@example.com", "pass12345!")
        self.client.force_login(self.user)
        mat = Category.objects.create(name="Извещатели")
        lab = Category.objects.create(name="Монтаж", kind=Category.Kind.LABOR)
        self.detector = Product.objects.create(
            name="Датчик дымовой", category=mat, price_mode=Product.PriceMode.FIXED, fixed_price=D("570")
        )
        self.install = Product.objects.create(
            name="Установка датчика", category=lab, price_mode=Product.PriceMode.FIXED, fixed_price=D("500")
        )
        self.customer = Client.objects.create(name="ОсОО Ромашка")
        self.project = Project.objects.create(client=self.customer, name="Цех", address="Бишкек")

    def test_pages_open(self):
        for name, args in [
            ("admin:projects_project_changelist", []),
            ("admin:projects_project_add", []),
            ("admin:projects_project_change", [self.project.pk]),
            ("admin:catalog_material_changelist", []),
            ("admin:catalog_work_changelist", []),
            ("admin:catalog_material_change", [self.detector.pk]),
            ("admin:catalog_work_change", [self.install.pk]),
            ("admin:estimates_estimate_add", []),
        ]:
            with self.subTest(name=name):
                self.assertEqual(self.client.get(reverse(name, args=args)).status_code, 200)

    def test_menu_has_no_separate_estimates_or_systems(self):
        index = self.client.get(reverse("admin:index")).content.decode()
        self.assertIn(reverse("admin:projects_project_changelist"), index)
        self.assertNotIn(reverse("admin:projects_systemtype_changelist"), index)
        self.assertNotIn(reverse("admin:estimates_estimate_changelist"), index)

    def test_new_project_opens_its_card(self):
        response = self.client.post(
            reverse("admin:projects_project_add"),
            {"date": "2026-12-20", "client": self.customer.pk, "name": "Склад", "address": "Бишкек",
             "contact_person": "", "contact_phone": "", "note": "", "_save": "1"},
        )
        project = Project.objects.get(name="Склад")
        # объект из setUp создан сегодня и уже занял порядковый номер 1
        self.assertEqual(project.number, self.project.number[:6] + "2")
        self.assertRedirects(response, reverse("admin:projects_project_change", args=[project.pk]))
        self.assertContains(self.client.get(response.url), "Создать смету")

    def test_create_estimate_with_two_sections(self):
        data = {
            "project": self.project.pk,
            "date": "2026-12-20",
            "prepayment_percent": "70",
            "prepayment_manual": "",
            "note": "",
            **inline_management("materialline", 1),
            "materialline-0-product": self.detector.pk,
            "materialline-0-quantity": "12",
            **inline_management("laborline", 1),
            "laborline-0-product": self.install.pk,
            "laborline-0-quantity": "12",
        }
        response = self.client.post(reverse("admin:estimates_estimate_add"), data)
        self.assertRedirects(response, reverse("admin:projects_project_change", args=[self.project.pk]))
        estimate = Estimate.objects.get(project=self.project)
        self.assertEqual(estimate.materials_total, D("6840"))
        self.assertEqual(estimate.labor_total, D("6000"))
        self.assertEqual(estimate.total, D("12840"))
        page = self.client.get(reverse("admin:estimates_estimate_change", args=[estimate.pk]))
        self.assertContains(page, "Общий итог")
        self.assertContains(page, "12\u00a0840")

    def test_work_rejected_in_materials_table(self):
        data = {
            "project": self.project.pk,
            "date": "2026-12-20",
            "prepayment_percent": "70",
            **inline_management("materialline", 1),
            "materialline-0-product": self.install.pk,
            "materialline-0-quantity": "1",
            **inline_management("laborline", 0),
        }
        response = self.client.post(reverse("admin:estimates_estimate_add"), data)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "только товары")
        self.assertFalse(Estimate.objects.exists())

    def test_autocomplete_filters_by_section(self):
        url = reverse("admin:autocomplete")
        params = {"app_label": "estimates", "field_name": "product", "term": ""}
        materials = self.client.get(url, {**params, "model_name": "materialline"}).json()
        labor = self.client.get(url, {**params, "model_name": "laborline"}).json()
        self.assertEqual([r["text"] for r in materials["results"]], ["Датчик дымовой"])
        self.assertEqual([r["text"] for r in labor["results"]], ["Установка датчика"])

    def test_work_saved_with_fixed_price(self):
        response = self.client.post(
            reverse("admin:catalog_work_add"),
            {
                "name": "Прокладка гофры",
                "category": Category.objects.get(kind=Category.Kind.LABOR).pk,
                "unit": "метр",
                "fixed_price": "40",
                "is_active": "on",
                "note": "",
            },
        )
        self.assertEqual(response.status_code, 302)
        work = Product.objects.get(name="Прокладка гофры")
        self.assertEqual(work.price_mode, Product.PriceMode.FIXED)
        self.assertEqual(work.sale_price, D("40"))
