from decimal import Decimal as D
from io import BytesIO, StringIO

from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from docx import Document

from apps.catalog.models import Product
from apps.documents.kp import build_kp, qty
from apps.documents.models import CompanyProfile
from apps.estimates.models import Estimate, EstimateLine
from apps.projects.models import Project, SystemType


def doc_text(data: bytes) -> str:
    doc = Document(BytesIO(data))
    parts = [p.text for p in doc.paragraphs]
    for table in doc.tables:
        for row in table.rows:
            parts.extend(cell.text for cell in row.cells)
    return "\n".join(parts)


class KpDocumentTests(TestCase):
    def setUp(self):
        call_command("seed_initial", sample=True, stdout=StringIO())
        self.estimate = Estimate.objects.get(project__number="260627")
        self.project = self.estimate.project

    def test_single_kp_matches_contract_totals(self):
        text = doc_text(build_kp([self.estimate]))
        self.assertIn("КОММЕРЧЕСКОЕ ПРЕДЛОЖЕНИЕ", text)
        self.assertIn("№ 260627-1", text)
        self.assertIn("Автоматическая пожарная сигнализация", text)
        self.assertIn("Швейный цех", text)
        self.assertIn("50\u00a0400", text)   # материалы
        self.assertIn("70\u00a0600", text)   # работы
        self.assertIn("121\u00a0000 сом", text)
        self.assertIn("85\u00a0000 сом", text)
        self.assertIn("36\u00a0000 сом", text)

    def test_client_name_and_specs_in_document(self):
        product = Product.objects.get(name="Извещатель пожарный дымовой ИП212-141")
        product.client_name = "Датчик дыма адресный"
        product.specs = "Площадь контроля до 85 м²"
        product.save()
        line = self.estimate.lines.get(product=product)
        line.name = ""  # заново возьмёт название для клиента
        line.save()
        text = doc_text(build_kp([self.estimate]))
        self.assertIn("Датчик дыма адресный", text)
        self.assertIn("Площадь контроля до 85 м²", text)

    def test_several_kp_in_one_document(self):
        video = SystemType.objects.get(code="video")
        second = Estimate.objects.create(project=self.project)
        second.systems.set([video])
        EstimateLine.objects.create(
            estimate=second, product=Product.objects.get(name="NVR HiLook (16 каналов до 8MP)"), quantity=1
        )
        text = doc_text(build_kp([self.estimate, second]))
        self.assertIn("№ 260627-1, 260627-2", text)
        self.assertIn("СИСТЕМА ВИДЕОНАБЛЮДЕНИЯ", text)
        self.assertIn("130\u00a0000 сом", text)  # 121 000 + 9 000

    def test_terms_and_company_from_profile(self):
        company = CompanyProfile.load()
        company.phones = "+996 555 000 000"
        company.kp_terms = "Срок монтажа — 10 дней\nГарантия на монтаж — 6 месяцев"
        company.save()
        text = doc_text(build_kp([self.estimate]))
        self.assertIn("+996 555 000 000", text)
        self.assertIn("Гарантия на монтаж — 6 месяцев", text)
        self.assertIn("Козаченко П. С.", text)

    def test_qty_format(self):
        self.assertEqual(qty(D("12.00")), "12")
        self.assertEqual(qty(D("2.50")), "2,5")
        self.assertEqual(qty(D("250")), "250")


class KpDownloadTests(TestCase):
    def setUp(self):
        call_command("seed_initial", sample=True, stdout=StringIO())
        self.client.force_login(User.objects.create_superuser("owner", "o@example.com", "pass12345!"))
        self.estimate = Estimate.objects.get(project__number="260627")

    def test_download_one_and_all(self):
        for url in (
            reverse("admin:estimates_estimate_kp", args=[self.estimate.pk]),
            reverse("admin:projects_project_kp", args=[self.estimate.project_id]),
        ):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)
                self.assertIn("wordprocessingml", response["Content-Type"])
                self.assertIn("attachment", response["Content-Disposition"])
                self.assertIn("121\u00a0000", doc_text(response.content))

    def test_download_requires_login(self):
        self.client.logout()
        response = self.client.get(reverse("admin:estimates_estimate_kp", args=[self.estimate.pk]))
        self.assertEqual(response.status_code, 302)

    def test_company_profile_opens_from_menu(self):
        response = self.client.get(reverse("admin:documents_companyprofile_changelist"))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.client.get(response.url).status_code, 200)

    def test_save_and_create_kp(self):
        customer = self.estimate.project.client
        response = self.client.post(
            reverse("admin:projects_project_add"),
            {"date": "2026-12-22", "client": customer.pk, "name": "Склад", "address": "Бишкек",
             "contact_person": "", "contact_position": "", "contact_phone": "", "contact_other": "",
             "note": "", "_create_kp": "1"},
        )
        project = Project.objects.get(name="Склад")
        self.assertRedirects(response, reverse("admin:estimates_estimate_add") + f"?project={project.pk}")
