from decimal import Decimal as D

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from apps.catalog.models import Category, Product
from apps.clients.models import Client
from apps.estimates.models import Estimate
from apps.projects.models import Project, SystemType


def inline_management(prefix, total):
    return {
        f"{prefix}-TOTAL_FORMS": str(total),
        f"{prefix}-INITIAL_FORMS": "0",
        f"{prefix}-MIN_NUM_FORMS": "0",
        f"{prefix}-MAX_NUM_FORMS": "1000",
    }


class AdminFlowTests(TestCase):
    """Сценарий Петра: объект → КП (системы → два раздела) → итоги."""

    def setUp(self):
        self.user = User.objects.create_superuser("owner", "o@example.com", "pass12345!")
        self.client.force_login(self.user)
        self.aps = SystemType.objects.create(code="aps", name="АПС", short_name="АПС")
        self.video = SystemType.objects.create(code="video", name="Видеонаблюдение")
        mat = Category.objects.create(name="Извещатели")
        mat.systems.set([self.aps])
        cams = Category.objects.create(name="Камеры")
        cams.systems.set([self.video])
        cable = Category.objects.create(name="Кабель")  # без систем — во всех КП
        lab = Category.objects.create(name="Монтаж", kind=Category.Kind.LABOR)
        lab.systems.set([self.aps])
        fixed = {"price_mode": Product.PriceMode.FIXED}
        self.detector = Product.objects.create(
            name="ИП212-141", client_name="Датчик дымовой", category=mat, fixed_price=D("570"), **fixed
        )
        self.camera = Product.objects.create(name="Камера 4MP", category=cams, fixed_price=D("5000"), **fixed)
        self.cable = Product.objects.create(name="Кабель КСВВ", category=cable, fixed_price=D("20"), **fixed)
        self.install = Product.objects.create(
            name="Установка датчика", category=lab, fixed_price=D("500"), **fixed
        )
        self.customer = Client.objects.create(name="ОсОО Ромашка")
        self.project = Project.objects.create(client=self.customer, name="Цех", address="Бишкек")
        self.project.systems.set([self.aps, self.video])

    def add_estimate(self, systems):
        response = self.client.post(
            reverse("admin:estimates_estimate_add") + f"?project={self.project.pk}",
            {"project": self.project.pk, "systems": [s.pk for s in systems], "date": "2026-12-20"},
        )
        estimate = Estimate.objects.latest("pk")
        self.assertRedirects(response, reverse("admin:estimates_estimate_change", args=[estimate.pk]))
        return estimate

    def post_lines(self, estimate, materials, labor):
        data = {
            "project": self.project.pk,
            "systems": [s.pk for s in estimate.systems.all()],
            "date": "2026-12-20",
            "prepayment_percent": "70",
            "prepayment_manual": "",
            "note": "",
            **inline_management("materialline", len(materials)),
            **inline_management("laborline", len(labor)),
        }
        for prefix, rows in (("materialline", materials), ("laborline", labor)):
            for i, (product, qty) in enumerate(rows):
                data[f"{prefix}-{i}-product"] = product.pk
                data[f"{prefix}-{i}-quantity"] = str(qty)
        return self.client.post(reverse("admin:estimates_estimate_change", args=[estimate.pk]), data)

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
            {"date": self.project.date.isoformat(), "client": self.customer.pk, "name": "Склад", "address": "Бишкек",
             "contact_person": "", "contact_phone": "", "note": "", "_save": "1"},
        )
        project = Project.objects.get(name="Склад")
        # объект из setUp создан сегодня и уже занял порядковый номер 1
        self.assertEqual(project.number, self.project.number[:6] + "2")
        self.assertRedirects(response, reverse("admin:projects_project_change", args=[project.pk]))
        self.assertContains(self.client.get(response.url), "Создать КП")

    def test_create_estimate_with_two_sections(self):
        estimate = self.add_estimate([self.aps])
        self.assertEqual(estimate.number, f"{self.project.number}-1")
        response = self.post_lines(estimate, [(self.detector, 12)], [(self.install, 12)])
        self.assertRedirects(response, reverse("admin:projects_project_change", args=[self.project.pk]))
        self.assertEqual(estimate.materials_total, D("6840"))
        self.assertEqual(estimate.labor_total, D("6000"))
        self.assertEqual(estimate.total, D("12840"))
        # в КП попадает название для клиента, а не из прайса
        self.assertEqual(estimate.lines.get(product=self.detector).name, "Датчик дымовой")
        page = self.client.get(reverse("admin:estimates_estimate_change", args=[estimate.pk]))
        self.assertContains(page, "Общий итог")
        self.assertContains(page, "12\u00a0840")
        card = self.client.get(reverse("admin:projects_project_change", args=[self.project.pk]))
        self.assertContains(card, f"КП №{estimate.number}")

    def test_several_estimates_on_one_project(self):
        first = self.add_estimate([self.aps])
        second = self.add_estimate([self.video])
        self.assertEqual([first.index, second.index], [1, 2])
        self.assertEqual(second.number, f"{self.project.number}-2")

    def test_estimate_systems_limited_to_project(self):
        SystemType.objects.create(code="skud", name="СКУД")
        page = self.client.get(reverse("admin:estimates_estimate_add") + f"?project={self.project.pk}")
        self.assertContains(page, "Видеонаблюдение")
        self.assertNotContains(page, "СКУД")

    def test_work_rejected_in_materials_table(self):
        estimate = self.add_estimate([self.aps])
        response = self.post_lines(estimate, [(self.install, 1)], [])
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "только товары")
        self.assertFalse(estimate.lines.exists())

    def test_autocomplete_filters_by_section(self):
        url = reverse("admin:autocomplete")
        params = {"app_label": "estimates", "field_name": "product", "term": ""}
        materials = self.client.get(url, {**params, "model_name": "materialline"}).json()
        labor = self.client.get(url, {**params, "model_name": "laborline"}).json()
        self.assertEqual(
            sorted(r["text"] for r in materials["results"]), ["ИП212-141", "Кабель КСВВ", "Камера 4MP"]
        )
        self.assertEqual([r["text"] for r in labor["results"]], ["Установка датчика"])

    def test_autocomplete_filters_by_estimate_systems(self):
        url = reverse("admin:autocomplete")
        params = {"app_label": "estimates", "field_name": "product", "term": "", "model_name": "materialline"}
        aps = self.add_estimate([self.aps])
        video = self.add_estimate([self.video])
        found = lambda e: sorted(r["text"] for r in self.client.get(url, {**params, "estimate": e.pk}).json()["results"])
        self.assertEqual(found(aps), ["ИП212-141", "Кабель КСВВ"])
        self.assertEqual(found(video), ["Кабель КСВВ", "Камера 4MP"])
        # поиск и по названию для клиента
        hits = self.client.get(url, {**params, "estimate": aps.pk, "term": "дымовой"}).json()["results"]
        self.assertEqual([r["text"] for r in hits], ["ИП212-141"])

    def test_estimate_page_passes_its_id_to_autocomplete(self):
        estimate = self.add_estimate([self.aps])
        page = self.client.get(reverse("admin:estimates_estimate_change", args=[estimate.pk]))
        self.assertContains(page, f"estimate={estimate.pk}")

    def test_real_widgets_search_their_own_section(self):
        """Поиск ровно с теми параметрами, что отправит выпадающий список на странице КП."""
        import re
        from urllib.parse import parse_qsl, urlsplit

        estimate = self.add_estimate([self.aps])
        html = self.client.get(reverse("admin:estimates_estimate_change", args=[estimate.pk])).content.decode()

        def search(prefix):
            tag = re.search(rf'<select[^>]*name="{prefix}-0-product"[^>]*>', html).group(0)
            attrs = dict(re.findall(r'([\w-]+)="([^"]*)"', tag))
            url = attrs["data-ajax--url"].replace("&amp;", "&")
            params = dict(parse_qsl(urlsplit(url).query))
            params.update(term="", app_label=attrs["data-app-label"], model_name=attrs["data-model-name"],
                          field_name=attrs["data-field-name"])
            results = self.client.get(urlsplit(url).path, params).json()["results"]
            return sorted(r["text"] for r in results)

        self.assertEqual(search("materialline"), ["ИП212-141", "Кабель КСВВ"])
        self.assertEqual(search("laborline"), ["Установка датчика"])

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


    # --- текст под таблицами: из шаблонов систем, правится в КП, выводится ниже итогов ---
    def test_text_filled_from_templates_and_editable(self):
        from apps.documents.models import KpTextTemplate

        KpTextTemplate.objects.update_or_create(slot="start", defaults={"text": "# Предоплата **{предоплата}** сом"})
        KpTextTemplate.objects.update_or_create(slot="end", defaults={"text": "# Срок действия"})
        KpTextTemplate.objects.create(system=self.video, text="Про камеры")
        KpTextTemplate.objects.create(system=self.aps, text="Про пожарку")
        estimate = self.add_estimate([self.aps, self.video])
        estimate.refresh_from_db()
        # начало, системы по порядку, конец
        self.assertEqual(estimate.text, "# Предоплата **{предоплата}** сом\nПро пожарку\nПро камеры\n# Срок действия")

        page = self.client.get(reverse("admin:estimates_estimate_change", args=[estimate.pk])).content.decode()
        self.assertIn('name="text"', page)
        self.assertIn("{то_список}", page)  # подсказка по меткам
        self.assertLess(page.index("Итоги"), page.index('name="text"'))  # поле ниже таблиц и итогов
        self.assertLess(page.index('id="materialline-group"'), page.index('name="text"'))

        estimate.text = "Свой текст"
        estimate.save()
        self.client.get(reverse("admin:estimates_estimate_change", args=[estimate.pk]))
        estimate.refresh_from_db()
        self.assertEqual(estimate.text, "Свой текст")  # открыть КП — текст не трогает

    def test_templates_page_for_owner_only(self):
        url = reverse("admin:documents_kptexttemplate_changelist")
        self.assertEqual(self.client.get(url).status_code, 200)
