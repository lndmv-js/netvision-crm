"""Договор подряда + Приложение №1 в .docx — оформление как в договоре Петра:
Times New Roman 11 pt, текст по ширине, отступ первой строки, номера пунктов жирные."""
import re
from decimal import Decimal
from io import BytesIO

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt

from apps.catalog.formatting import money
from apps.estimates.models import EstimateLine

from .kp import qty
from .models import CompanyProfile
from .words import date_words, number_words, number_words_genitive

FONT = "Times New Roman"
SIZE = Pt(11)
INDENT = Cm(0.75)
CLAUSE = re.compile(r"^(\d+(?:\.\d+)+\.?)(\s+)(.*)$")
TABLE_WIDTHS = [Cm(0.9), Cm(8.7), Cm(1.7), Cm(1.7), Cm(1.8), Cm(1.9)]


def amount(value: Decimal) -> str:
    """230725 → «230 725,00» — как суммы в договоре."""
    return f"{money(Decimal(value).quantize(Decimal('1')))},00"


def placeholder_values(contract) -> dict[str, str]:
    estimate = contract.estimate
    project = estimate.project
    client = project.client
    company = CompanyProfile.load()
    total, prepayment = estimate.total, estimate.prepayment
    sums = {
        "итого": total, "материалы": estimate.materials_total, "работы": estimate.labor_total,
        "предоплата": prepayment, "остаток": total - prepayment,
    }
    values = {
        "{номер}": contract.number,
        "{заказчик}": client.contract_party(),
        "{именуемый}": client.called,
        "{исполнитель}": company.contract_name,
        "{объект}": project.name,
        "{адрес}": project.address,
        "{срок}": str(contract.work_days),
        "{срок_прописью}": number_words_genitive(contract.work_days),
    }
    for key, value in sums.items():
        values[f"{{{key}}}"] = amount(value)
        values[f"{{{key}_прописью}}"] = number_words(value)
    return values


def _font(run, bold=None):
    run.font.name = FONT
    run.font.size = SIZE
    if bold is not None:
        run.bold = bold
    return run


def _par(doc_or_cell, *, align=WD_ALIGN_PARAGRAPH.JUSTIFY, indent=True, space_after=0):
    par = doc_or_cell.add_paragraph()
    par.alignment = align
    fmt = par.paragraph_format
    fmt.first_line_indent = INDENT if indent else None
    fmt.space_after = Pt(space_after)
    fmt.space_before = Pt(0)
    return par


def _rich(par, text, bold=False):
    """**жирный** внутри строки."""
    for i, chunk in enumerate(text.split("**")):
        if chunk:
            _font(par.add_run(chunk), bold=bold or i % 2 == 1)


def _requisites_table(doc, contract):
    client = contract.estimate.project.client
    company = CompanyProfile.load()
    table = doc.add_table(rows=3, cols=2)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    for row in table.rows:  # строка реквизитов не рвётся между страницами, подписи — с ней
        tr_pr = row._tr.get_or_add_trPr()
        tr_pr.append(OxmlElement("w:cantSplit"))
    sides = [
        ("ЗАКАЗЧИК", client.doc_title, client.requisites(), client.signer),
        ("ИСПОЛНИТЕЛЬ", company.legal_name, company.requisites(), company.signer),
    ]
    for col, (role, name, rows, signer) in enumerate(sides):
        head = table.rows[0].cells[col].paragraphs[0]
        _font(head.add_run(role), bold=True)
        cell = table.rows[1].cells[col]
        first = cell.paragraphs[0]
        _font(first.add_run(name), bold=True)
        for label, value in rows:
            par = cell.add_paragraph()
            if label:
                _font(par.add_run(f"{label}: "), bold=True)
            _font(par.add_run(value))
        for par in cell.paragraphs:
            par.paragraph_format.keep_with_next = True
        sign = table.rows[2].cells[col].paragraphs[0]
        sign.paragraph_format.space_before = Pt(14)
        _font(sign.add_run(f"{signer} ____________________"), bold=True)
        for row in table.rows:
            row.cells[col].width = Cm(8.3)


def _lines_table(doc, lines):
    table = doc.add_table(rows=1, cols=6)
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    heads = ["№", "Наименование", "Ед. измер.", "Кол-во", "Цена (сом)", "Сумма (сом)"]
    for cell, text in zip(table.rows[0].cells, heads):
        cell.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
        _font(cell.paragraphs[0].add_run(text), bold=True)
    for number, line in enumerate(lines, 1):
        cells = table.add_row().cells
        values = [str(number), line.name, line.get_unit_display() or line.unit, qty(line.quantity),
                  money(line.sale_price), money(line.amount)]
        aligns = ["c", "l", "c", "c", "r", "r"]
        for cell, value, al in zip(cells, values, aligns):
            par = cell.paragraphs[0]
            par.alignment = {"c": WD_ALIGN_PARAGRAPH.CENTER, "r": WD_ALIGN_PARAGRAPH.RIGHT}.get(al)
            _font(par.add_run(value))
    for row in table.rows:
        for cell, width in zip(row.cells, TABLE_WIDTHS):
            cell.width = width


def _total(doc, text, space_before=4):
    par = _par(doc, align=WD_ALIGN_PARAGRAPH.RIGHT, indent=False)
    par.paragraph_format.space_before = Pt(space_before)
    _font(par.add_run(text), bold=True)


def _signatures(doc, contract):
    client = contract.estimate.project.client
    company = CompanyProfile.load()
    table = doc.add_table(rows=2, cols=2)
    for col, (role, signer) in enumerate([("Заказчик:", client.signer), ("Исполнитель:", company.signer)]):
        _font(table.rows[0].cells[col].paragraphs[0].add_run(role))
        _font(table.rows[1].cells[col].paragraphs[0].add_run(f"_____________ / {signer} /"))


def build_contract(contract) -> bytes:
    estimate = contract.estimate
    values = placeholder_values(contract)

    doc = Document()
    section = doc.sections[0]
    section.page_width, section.page_height = Cm(21), Cm(29.7)
    section.left_margin, section.right_margin = Cm(3), Cm(1.25)
    section.top_margin, section.bottom_margin = Cm(1.5), Cm(1.5)
    style = doc.styles["Normal"]
    style.font.name = FONT
    style.font.size = SIZE
    style.element.rPr.rFonts.set(qn("w:eastAsia"), FONT)
    style.paragraph_format.space_after = Pt(0)

    for text in (f"ДОГОВОР ПОДРЯДА №{contract.number}", contract.subject):
        _font(_par(doc, align=WD_ALIGN_PARAGRAPH.CENTER, indent=False).add_run(text), bold=True)
    city = _par(doc, align=None, indent=False, space_after=6)
    city.paragraph_format.space_before = Pt(6)
    right = section.page_width - section.left_margin - section.right_margin
    city.paragraph_format.tab_stops.add_tab_stop(right, WD_TAB_ALIGNMENT.RIGHT)
    _font(city.add_run(f"г. Бишкек\t{date_words(contract.date)}"), bold=True)

    text = contract.text
    for key, value in values.items():
        if key != "{реквизиты}":
            text = text.replace(key, value)
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line == "{реквизиты}":
            _requisites_table(doc, contract)
            continue
        if line.startswith("## "):
            par = _par(doc, align=WD_ALIGN_PARAGRAPH.CENTER, indent=False)
            par.paragraph_format.space_before = Pt(8)
            par.paragraph_format.space_after = Pt(2)
            par.paragraph_format.keep_with_next = True
            _font(par.add_run(line[3:].strip().strip("*")), bold=True)
            continue
        listed = line.startswith(("–", "-", "—"))
        par = _par(doc, align=WD_ALIGN_PARAGRAPH.LEFT if listed else WD_ALIGN_PARAGRAPH.JUSTIFY)
        whole_bold = line.startswith("**") and line.endswith("**") and line.count("**") == 2
        body = line.strip("*") if whole_bold else line
        match = CLAUSE.match(body)
        if match:
            _font(par.add_run(match.group(1) + " "), bold=True)
            body = match.group(3)
        _rich(par, body, bold=whole_bold)

    # --- Приложение №1 -------------------------------------------------------------
    for i, text in enumerate(("Приложение №1", f"к договору №{contract.number} {contract.subject}",
                              "(Спецификация оборудования и перечень работ)")):
        par = _par(doc, align=WD_ALIGN_PARAGRAPH.CENTER, indent=False)
        par.paragraph_format.page_break_before = i == 0  # с новой страницы, без пустой
        _font(par.add_run(text), bold=True)

    lines = list(estimate.lines.order_by("position", "id"))
    sections = [
        ("1. Оборудование, материалы и комплектующие", "Итого по материалам",
         [ln for ln in lines if ln.section == EstimateLine.Section.MATERIALS], estimate.materials_total),
        ("2. Трудозатраты", "Итого по трудозатратам",
         [ln for ln in lines if ln.section == EstimateLine.Section.LABOR], estimate.labor_total),
    ]
    for title, total_label, part, part_total in sections:
        if not part:
            continue
        head = _par(doc, align=WD_ALIGN_PARAGRAPH.LEFT, indent=False, space_after=4)
        head.paragraph_format.space_before = Pt(10)
        _font(head.add_run(title), bold=True)
        _lines_table(doc, part)
        _total(doc, f"{total_label}: {money(part_total)} сом")
    _total(doc, f"Общий итог: {money(estimate.total)} сом", space_before=8)
    doc.add_paragraph()
    _signatures(doc, contract)

    buffer = BytesIO()
    doc.save(buffer)
    return buffer.getvalue()
