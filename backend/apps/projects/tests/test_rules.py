from decimal import Decimal as D
from io import BytesIO, StringIO

from django.contrib.auth.models import Group, User
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from docx import Document

from apps.catalog.models import Product
from apps.estimates.models import Estimate, EstimateLine
from apps.projects.models import Project, SystemType


def text_of(data):
    doc = Document(BytesIO(data))
    parts = [p.text for p in doc.paragraphs]
    for table in doc.tables:
        for row in table.rows:
            parts.extend(c.text for c in row.cells)
    return "\n".join(parts)


class ProjectRulesTests(TestCase):
    """Статусы, системы, общая предоплата, роль координатора — на примере договора №260627."""

    def setUp(self):
        call_command("seed_initial", sample=True, stdout=StringIO())
        self.owner = User.objects.create_superuser("owner", "o@example.com", "pass12345!")
        self.client.force_login(self.owner)
        self.estimate = Estimate.objects.get(project__number="260627")
        self.project = self.estimate.project
        self.aps = SystemType.objects.get(code="aps")
        self.video = SystemType.objects.get(code="video")

    def add_video_kp(self):
        self.project.systems.add(self.video)
        second = Estimate.objects.create(project=self.project)
        second.systems.set([self.video])
        EstimateLine.objects.create(
            estimate=second, product=Product.objects.get(name="NVR HiLook (16 каналов до 8MP)"), quantity=1
        )
        return second

    def project_post(self, **changes):
        data = {
            "date": "2026-06-27", "status": self.project.status, "client": self.project.client_id,
            "systems": [s.pk for s in self.project.systems.all()], "name": self.project.name,
            "address": self.project.address, "contact_person": "", "contact_position": "",
            "contact_phone": "", "contact_other": "", "note": "",
            "kp_prepayment_percent": "70", "kp_prepayment_manual": "",
        }
        data.update(changes)
        return self.client.post(reverse("admin:projects_project_change", args=[self.project.pk]), data)

    # --- статусы -----------------------------------------------------------------
    def test_new_project_is_new_and_status_changes(self):
        self.assertEqual(self.project.status, Project.Status.NEW)
        response = self.project_post(status="kp_sent")
        self.assertEqual(response.status_code, 302)
        self.project.refresh_from_db()
        self.assertEqual(self.project.get_status_display(), "КП отправлено")
        listing = self.client.get(reverse("admin:projects_project_changelist"), {"status__exact": "kp_sent"})
        self.assertContains(listing, "Швейный цех")

    # --- системы -----------------------------------------------------------------
    def test_cannot_remove_system_used_in_kp_lines(self):
        self.project.systems.add(self.video)  # меняем АПС на видео — позиции АПС остались бы без системы
        response = self.client.post(
            reverse("admin:estimates_estimate_change", args=[self.estimate.pk]),
            {"project": self.project.pk, "systems": [self.video.pk], "date": "2026-06-27", "prepayment_percent": "70",
             "prepayment_manual": "85000", "note": "",
             "materialline-TOTAL_FORMS": "0", "materialline-INITIAL_FORMS": "0",
             "laborline-TOTAL_FORMS": "0", "laborline-INITIAL_FORMS": "0"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Нельзя снять систему")

    def test_lines_outside_systems(self):
        self.assertEqual(self.estimate.lines_outside_systems([self.aps.pk]), [])
        outside = self.estimate.lines_outside_systems([self.video.pk])
        # кабель и крепёж общие — мешают только пожарные приборы и работы АПС
        self.assertTrue(outside)
        self.assertNotIn("Кабель КСВВнг 2х0,5", [line.name for line in outside])

    def test_cannot_remove_project_system_used_by_kp(self):
        response = self.project_post(systems=[])
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "эта система в КП №260627-1")

    # --- общая предоплата --------------------------------------------------------
    def test_combined_prepayment_rounded_once(self):
        self.add_video_kp()
        self.assertEqual(self.project.kp_total, D("130000"))
        self.assertEqual(self.project.kp_prepayment, D("91000"))  # 70% от 130 000, а не 85 000 + 7 000
        data = self.client.get(reverse("admin:projects_project_kp", args=[self.project.pk])).content
        self.assertIn("91\u00a0000 (девяносто одна тысяча) сом", text_of(data))

    def test_combined_manual_prepayment_validated(self):
        self.add_video_kp()
        response = self.project_post(systems=[self.aps.pk, self.video.pk], kp_prepayment_manual="200000")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Больше общей суммы КП")
        Project.objects.filter(pk=self.project.pk).update(kp_prepayment_manual=D("200000"))
        response = self.client.get(reverse("admin:projects_project_kp", args=[self.project.pk]))
        self.assertRedirects(response, reverse("admin:projects_project_change", args=[self.project.pk]),
                             fetch_redirect_response=False)

    # --- координатор -------------------------------------------------------------
    def login_coordinator(self):
        user = User.objects.create_user("coord", password="pass12345!", is_staff=True)
        user.groups.add(Group.objects.get(name="Координатор"))
        self.client.force_login(user)

    def test_coordinator_sees_kp_without_margin(self):
        self.estimate.note = "Секрет: скидка"
        self.estimate.save()
        self.login_coordinator()
        page = self.client.get(reverse("admin:estimates_estimate_change", args=[self.estimate.pk]))
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, "Общий итог")
        for hidden in ("Маржа", "materialline-0-purchase_price", "materialline-0-supplier", "Секрет: скидка"):
            self.assertNotContains(page, hidden)
        catalog = self.client.get(reverse("admin:catalog_material_changelist"))
        self.assertEqual(catalog.status_code, 200)
        self.assertNotContains(catalog, "маржа")

    def test_coordinator_edit_keeps_purchase_prices(self):
        line = self.estimate.lines.filter(section="materials").first()
        line.purchase_price = D("400")
        line.save()
        self.login_coordinator()
        data = {"project": self.project.pk, "systems": [self.aps.pk], "date": "2026-06-27",
                "prepayment_percent": "70", "prepayment_manual": "85000",
                "laborline-TOTAL_FORMS": "0", "laborline-INITIAL_FORMS": "0", "laborline-MIN_NUM_FORMS": "0",
                "laborline-MAX_NUM_FORMS": "1000"}
        lines = list(self.estimate.lines.filter(section="materials"))
        data.update({"materialline-TOTAL_FORMS": str(len(lines)), "materialline-INITIAL_FORMS": str(len(lines)),
                     "materialline-MIN_NUM_FORMS": "0", "materialline-MAX_NUM_FORMS": "1000"})
        for i, ln in enumerate(lines):
            data.update({f"materialline-{i}-id": ln.pk, f"materialline-{i}-estimate": self.estimate.pk,
                         f"materialline-{i}-product": ln.product_id, f"materialline-{i}-name": ln.name,
                         f"materialline-{i}-unit": ln.unit, f"materialline-{i}-quantity": str(ln.quantity),
                         f"materialline-{i}-sale_price": str(ln.sale_price)})
        response = self.client.post(reverse("admin:estimates_estimate_change", args=[self.estimate.pk]), data)
        self.assertEqual(response.status_code, 302)
        line.refresh_from_db()
        self.assertEqual(line.purchase_price, D("400"))

    def test_coordinator_has_no_purchases_shops_or_company(self):
        self.login_coordinator()
        for name in ("admin:purchases_purchase_changelist", "admin:catalog_supplier_changelist",
                     "admin:documents_companyprofile_changelist"):
            with self.subTest(name=name):
                self.assertEqual(self.client.get(reverse(name)).status_code, 403)
        index = self.client.get(reverse("admin:index")).content.decode()
        self.assertNotIn("Закупки", index)
        self.assertIn("Объекты", index)

    def test_coordinator_can_search_products(self):
        self.login_coordinator()
        url = reverse("admin:autocomplete")
        response = self.client.get(url, {"app_label": "estimates", "model_name": "estimateline",
                                         "field_name": "product", "term": "Извещ", "kind": "material",
                                         "estimate": self.estimate.pk})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["results"])
