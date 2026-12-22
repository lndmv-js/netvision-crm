from decimal import Decimal as D
from io import BytesIO, StringIO

from django.contrib.auth.models import Group, User
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from docx import Document

from apps.clients.models import Client
from apps.documents.contract import build_contract
from apps.documents.models import CompanyProfile, Contract, ContractTemplate
from apps.documents.words import number_words_genitive
from apps.estimates.models import Estimate
from apps.projects.models import SystemType


def doc_text(data: bytes) -> str:
    doc = Document(BytesIO(data))
    parts = [p.text for p in doc.paragraphs]
    for table in doc.tables:
        for row in table.rows:
            parts.extend(cell.text for cell in row.cells)
    return "\n".join(parts)


class ClientPartyTests(TestCase):
    def test_how_each_kind_is_written(self):
        ip = Client(kind="ip", name="Асанов Бакыт Маратович")
        self.assertEqual(ip.contract_party(), "Индивидуальный предприниматель Асанов Бакыт Маратович")
        self.assertEqual(ip.signer, "Асанов Б. М.")
        self.assertEqual(ip.called, "именуемый")
        self.assertIn("действующий на основании Свидетельства", ip.act_party())

        person = Client(kind="person", name="Асанова Айгуль Маратовна", gender="f",
                        passport="ID1234567", passport_issued="МКК 211021 от 01.02.2020")
        self.assertEqual(person.contract_party(),
                         "Гражданка Кыргызской Республики Асанова Айгуль Маратовна, паспорт ID1234567, "
                         "выдан МКК 211021 от 01.02.2020")
        self.assertEqual(person.called, "именуемая")

        company = Client(kind="company", name="ОсОО «Ромашка»", director_name="Иванов Иван Иванович",
                         director_in_face="директора Иванова Ивана Ивановича")
        self.assertEqual(company.contract_party(),
                         "ОсОО «Ромашка», в лице директора Иванова Ивана Ивановича, действующего на основании Устава")
        self.assertEqual(company.signer, "Иванов И. И.")
        self.assertEqual(company.called, "именуемое")
        self.assertIn("банк", company.missing_for_contract())

    def test_days_in_genitive(self):
        self.assertEqual(number_words_genitive(25), "двадцати пяти")
        self.assertEqual(number_words_genitive(30), "тридцати")
        self.assertEqual(number_words_genitive(14), "четырнадцати")


class ContractTests(TestCase):
    def setUp(self):
        call_command("seed_initial", sample=True, stdout=StringIO())
        self.owner = User.objects.create_superuser("owner", "o@example.com", "pass12345!")
        self.client.force_login(self.owner)
        self.estimate = Estimate.objects.get(project__number="260627")
        customer = self.estimate.project.client
        customer.kind, customer.name = "ip", "Асанов Бакыт Маратович"
        customer.address, customer.inn = "г. Бишкек, ул. Ибраимова, 1", "20101199000123"
        customer.bank_name, customer.bank_account = "ОАО «Тестовый банк»", "1000000000000001"
        customer.save()
        company = CompanyProfile.load()
        company.okpo, company.inn = "11111111", "22222222222222"
        company.save()

    def open_contract(self):
        return self.client.get(reverse("admin:estimates_estimate_contract", args=[self.estimate.pk]))

    def test_created_from_kp_once(self):
        response = self.open_contract()
        contract = Contract.objects.get(estimate=self.estimate)
        self.assertRedirects(response, reverse("admin:documents_contract_change", args=[contract.pk]))
        self.assertEqual(contract.number, "260627-1")
        self.assertEqual(contract.work_days, 25)
        self.assertEqual(contract.subject, "на установку автоматической пожарной сигнализации")
        self.open_contract()
        self.assertEqual(Contract.objects.count(), 1)
        page = self.client.get(reverse("admin:documents_contract_change", args=[contract.pk]))
        self.assertContains(page, "Скачать договор (Word)")
        project_page = self.client.get(reverse("admin:projects_project_change", args=[self.estimate.project.pk]))
        self.assertContains(project_page, "Договор №260627-1")
        kp_page = self.client.get(reverse("admin:estimates_estimate_change", args=[self.estimate.pk]))
        self.assertContains(kp_page, "Договор №260627-1")

    def test_document_filled_from_kp_and_client(self):
        self.open_contract()
        contract = Contract.objects.get(estimate=self.estimate)
        text = doc_text(build_contract(contract))
        self.assertIn("ДОГОВОР ПОДРЯДА №260627-1", text)
        self.assertIn("Индивидуальный предприниматель Асанов Бакыт Маратович, именуемый в дальнейшем «Заказчик»", text)
        self.assertIn("«Швейный цех», расположенном по адресу: город Бишкек", text)
        self.assertIn("не позднее 25 (двадцати пяти) календарных дней", text)
        self.assertIn("121\u00a0000,00 (сто двадцать одна тысяча) сом", text)
        self.assertIn("85\u00a0000,00 (восемьдесят пять тысяч) сом", text)   # предоплата из КП
        self.assertIn("36\u00a0000,00 (тридцать шесть тысяч) сом", text)     # остаток
        self.assertIn("Расчётный счёт: 1000000000000001", text)
        self.assertIn("Асанов Б. М. ____________________", text)
        self.assertIn("ОКПО: 11111111", text)  # реквизиты исполнителя
        self.assertIn("Приложение №1", text)
        self.assertIn("Итого по материалам: 50\u00a0400 сом", text)
        self.assertIn("Общий итог: 121\u00a0000 сом", text)
        self.assertNotIn("{", text)

    def test_text_and_days_editable_per_contract(self):
        self.open_contract()
        contract = Contract.objects.get(estimate=self.estimate)
        url = reverse("admin:documents_contract_change", args=[contract.pk])
        data = {"date": "2026-12-20", "work_days": "30", "subject": contract.subject,
                "text": contract.text.replace("1.13. Работы выполняются", "1.13. Особое условие. Работы выполняются")}
        self.assertEqual(self.client.post(url, data).status_code, 302)
        text = doc_text(build_contract(Contract.objects.get(pk=contract.pk)))
        self.assertIn("«20» декабря 2026 г.", text)
        self.assertIn("30 (тридцати) календарных дней", text)
        self.assertIn("Особое условие", text)
        self.assertNotIn("Особое условие", ContractTemplate.objects.get(system__code="aps").text)
        data["text"] = ""  # пусто — снова из шаблона
        self.client.post(url, data)
        self.assertNotIn("Особое условие", Contract.objects.get(pk=contract.pk).text)

    def test_no_template_for_system(self):
        self.estimate.systems.set([SystemType.objects.get(code="video")])
        response = self.open_contract()
        self.assertRedirects(response, reverse("admin:estimates_estimate_change", args=[self.estimate.pk]),
                             fetch_redirect_response=False)
        self.assertFalse(Contract.objects.exists())

    def test_download(self):
        self.open_contract()
        contract = Contract.objects.get()
        response = self.client.get(reverse("admin:documents_contract_docx", args=[contract.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertIn("260627-1", response["Content-Disposition"])

    def test_coordinator_makes_contract_but_not_templates(self):
        user = User.objects.create_user("coord", password="pass12345!", is_staff=True)
        user.groups.add(Group.objects.get(name="Координатор"))
        self.client.force_login(user)
        self.assertEqual(self.open_contract().status_code, 302)
        self.assertTrue(Contract.objects.exists())
        self.assertEqual(self.client.get(reverse("admin:documents_contracttemplate_changelist")).status_code, 403)

    def test_client_form_opens(self):
        self.assertEqual(self.client.get(reverse("admin:clients_client_add")).status_code, 200)
        response = self.client.post(reverse("admin:clients_client_add"), {
            "kind": "company", "name": "ОсОО «Ромашка»", "gender": "m", "director_name": "Иванов Иван Иванович",
            "director_in_face": "директора Иванова Ивана Ивановича", "basis": "Устава",
        })
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Client.objects.get(name="ОсОО «Ромашка»").signer, "Иванов И. И.")
