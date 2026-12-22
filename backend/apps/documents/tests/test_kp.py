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
        self.assertIn("Итого по материалам", text)
        self.assertIn("Итого по трудозатратам", text)
        # предоплата — только строкой текста, без отдельного блока и остатка
        self.assertIn("Необходимая предоплата 85\u00a0000 (восемьдесят пять тысяч) сом.", text)
        self.assertNotIn("Остаток", text)
        self.assertNotIn("{", text)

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

    def test_numbered_items_and_bold_amount(self):
        doc = Document(BytesIO(build_kp([self.estimate])))
        texts = [p.text for p in doc.paragraphs]
        first = next(p for p in doc.paragraphs if "Необходимая предоплата" in p.text)
        self.assertEqual(first.text, "1. Необходимая предоплата 85\u00a0000 (восемьдесят пять тысяч) сом.")
        self.assertEqual([r.text for r in first.runs if r.bold], ["1. ", "85\u00a0000 (восемьдесят пять тысяч)"])
        numbered = [t.split(".")[0] for t in texts if t[:2].rstrip(".").isdigit() and ". " in t[:4]]
        self.assertEqual(numbered, ["1", "2", "3", "4", "5"])
        self.assertIn("5. Срок действия коммерческого предложения", texts)
        self.assertIn("Общий итог: 121\u00a0000 сом", texts)
        self.assertEqual(texts[-1], "Козаченко П. С.  ____________________")
        self.assertFalse(any(p.style.name == "List Bullet" for p in doc.paragraphs))

    def test_no_maintenance_devices_hides_their_lines(self):
        self.estimate.lines.filter(product__maintenance_group__gt="").delete()
        text = doc_text(build_kp([self.estimate]))
        self.assertNotIn("входят:", text)
        self.assertNotIn("Общее количество устройств", text)
        self.assertIn("Техническое обслуживание системы автоматической пожарной сигнализации", text)

    def test_two_systems_in_one_kp_keep_order(self):
        ops = SystemType.objects.get(code="ops")
        self.project.systems.add(ops)
        self.estimate.systems.add(ops)
        self.estimate.fill_text_from_templates(force=True)
        text = doc_text(build_kp([self.estimate]))
        self.assertLess(text.index("охранно-пожарной"), text.index("Дополнительные условия"))
        self.assertEqual(text.count("Срок действия коммерческого предложения"), 1)

    def test_company_from_profile(self):
        company = CompanyProfile.load()
        company.phones = "+996 555 000 000"
        company.save()
        text = doc_text(build_kp([self.estimate]))
        self.assertIn("+996 555 000 000", text)
        self.assertIn("Козаченко П. С.", text)

    def test_text_from_aps_template_with_maintenance_devices(self):
        text = doc_text(build_kp([self.estimate]))
        self.assertIn("Техническое обслуживание системы автоматической пожарной сигнализации", text)
        self.assertIn("извещатели пожарные дымовые — 12 шт;", text)
        self.assertIn("извещатели пожарные тепловые — 12 шт;", text)
        self.assertIn("извещатели пожарные ручные (ИПР) — 2 шт;", text)
        self.assertIn("подлежащих техническому обслуживанию: 26 шт.", text)

    def test_edited_text_and_bold_and_bullets(self):
        self.estimate.text = "- **Срок монтажа** 10 дней, итого {итого} ({итого_прописью})\nОбычная строка"
        self.estimate.save()
        doc = Document(BytesIO(build_kp([self.estimate])))
        par = next(p for p in doc.paragraphs if p.text.startswith("Срок монтажа"))
        self.assertEqual(par.text, "Срок монтажа 10 дней, итого 121\u00a0000 (сто двадцать одна тысяча)")
        self.assertEqual(par.style.name, "List Bullet")
        self.assertTrue(par.runs[0].bold)
        self.assertFalse(par.runs[1].bold)
        self.assertIn("Обычная строка", [p.text for p in doc.paragraphs])

    def test_several_kp_text_without_repeats(self):
        video = SystemType.objects.get(code="video")
        second = Estimate.objects.create(project=self.project)
        second.systems.set([video])
        second.fill_text_from_templates()
        EstimateLine.objects.create(
            estimate=second, product=Product.objects.get(name="NVR HiLook (16 каналов до 8MP)"), quantity=1
        )
        text = doc_text(build_kp([self.estimate, second]))
        self.assertEqual(text.count("Необходимая предоплата"), 1)
        self.assertIn("Необходимая предоплата 91\u00a0000", text)  # одна предоплата от общей суммы
        self.assertEqual(text.count("Срок действия коммерческого предложения"), 1)
        self.assertIn("Гарантия на выполненные монтажные работы системы видеонаблюдения", text)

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
