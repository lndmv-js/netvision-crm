"""Коммерческое предложение в Word (.docx) из одного или нескольких КП объекта.

Несколько КП (например, АПС и видеонаблюдение) собираются в один документ:
у каждого свой раздел с двумя таблицами, внизу — общий итог и предоплата.
"""
from decimal import Decimal
from io import BytesIO
from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

from apps.catalog.formatting import money
from apps.estimates.models import EstimateLine

from .kp_texts import TO_PLACEHOLDERS
from .models import CompanyProfile
from .words import number_words

LOGO = Path(__file__).parent / "static_files" / "logo.png"
FONT = "Calibri"
# Размеры как в образце КП Петра: заголовок 12 pt, всё остальное 11 pt, текст чёрный.
TITLE_SIZE = 12
TEXT_SIZE = 11
GREY = RGBColor(0x6B, 0x72, 0x80)
HEAD_FILL = "E5E7EB"

# ширины колонок таблицы: №, наименование, ед., кол-во, цена, сумма (всего 18 см)
WIDTHS = [Cm(1.0), Cm(9.2), Cm(1.5), Cm(1.6), Cm(2.2), Cm(2.5)]


def qty(value: Decimal) -> str:
    """12.00 → «12», 2.50 → «2,5»."""
    text = f"{value.normalize():f}"
    return text.replace(".", ",")


def systems_title(estimates) -> str:
    names = []
    for estimate in estimates:
        for system in estimate.systems.all():
            if system.name not in names:
                names.append(system.name)
    return ", ".join(names)


# --- мелкие помощники python-docx -----------------------------------------
def _shade(cell, fill):
    props = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill)
    props.append(shd)


def _no_borders(table):
    borders = OxmlElement("w:tblBorders")
    for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
        el = OxmlElement(f"w:{side}")
        el.set(qn("w:val"), "nil")
        borders.append(el)
    table._tbl.tblPr.append(borders)


def _write(cell_or_par, text, *, bold=False, size=TEXT_SIZE, color=None, align=None, new_par=False):
    par = cell_or_par
    if hasattr(cell_or_par, "paragraphs"):  # ячейка
        par = cell_or_par.add_paragraph() if new_par else cell_or_par.paragraphs[0]
    run = par.add_run(text)
    run.bold = bold
    run.font.size = Pt(size)
    if color is not None:
        run.font.color.rgb = color
    if align is not None:
        par.alignment = align
    par.paragraph_format.space_after = Pt(0)
    return par


def _set_widths(table):
    for row in table.rows:
        for cell, width in zip(row.cells, WIDTHS):
            cell.width = width


# --- части документа --------------------------------------------------------
def _header(doc, company):
    table = doc.add_table(rows=1, cols=2)
    _no_borders(table)
    left, right = table.rows[0].cells
    left.width, right.width = Cm(8), Cm(10)
    left.paragraphs[0].add_run().add_picture(str(LOGO), width=Cm(6.5))
    lines = [company.legal_name, company.phones, company.email, company.website, company.address]
    first = True
    for line in filter(None, lines):
        _write(right, line, color=GREY, align=WD_ALIGN_PARAGRAPH.RIGHT, new_par=not first,
               bold=first)
        first = False


def _lines_table(doc, title, total_label, lines, *, with_specs):
    _write(doc.add_paragraph(), title, bold=True).paragraph_format.space_before = Pt(8)
    table = doc.add_table(rows=1, cols=6)
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    for cell, text in zip(table.rows[0].cells, ["№", "Наименование", "Ед.", "Кол-во", "Цена, сом", "Сумма, сом"]):
        _shade(cell, HEAD_FILL)
        _write(cell, text, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER)
    for number, line in enumerate(lines, 1):
        cells = table.add_row().cells
        _write(cells[0], str(number), align=WD_ALIGN_PARAGRAPH.CENTER)
        _write(cells[1], line.name)
        specs = line.product.specs.strip() if with_specs and line.product_id else ""
        if specs:
            _write(cells[1], specs, color=GREY, new_par=True)
        _write(cells[2], line.get_unit_display() or line.unit, align=WD_ALIGN_PARAGRAPH.CENTER)
        _write(cells[3], qty(line.quantity), align=WD_ALIGN_PARAGRAPH.CENTER)
        _write(cells[4], money(line.sale_price), align=WD_ALIGN_PARAGRAPH.RIGHT)
        _write(cells[5], money(line.amount), align=WD_ALIGN_PARAGRAPH.RIGHT)
    total = sum((ln.amount for ln in lines), Decimal("0"))
    row = table.add_row().cells
    merged = row[0].merge(row[4])
    _write(merged, total_label, bold=True, align=WD_ALIGN_PARAGRAPH.RIGHT)
    _write(row[5], money(total), bold=True, align=WD_ALIGN_PARAGRAPH.RIGHT)
    _set_widths(table)


def _total_line(doc, label, value, *, bold=True):
    """«Общий итог: 17 000 сом» — справа, сразу под таблицей, подпись рядом с суммой."""
    par = doc.add_paragraph()
    par.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    par.paragraph_format.space_before = Pt(6)
    _write(par, f"{label}: {money(value)} сом", bold=bold)
    return par


TO_LABELS = {  # группа ТО → как пишем в КП
    "smoke": "извещатели пожарные дымовые",
    "heat": "извещатели пожарные тепловые",
    "manual": "извещатели пожарные ручные (ИПР)",
}


def _placeholder_values(estimates, total, prepayment) -> dict[str, str]:
    to_counts: dict[str, Decimal] = {}
    for estimate in estimates:
        for line in estimate.lines.select_related("product"):
            group = line.product.maintenance_group if line.product_id else ""
            if group and line.section == EstimateLine.Section.MATERIALS:
                to_counts[group] = to_counts.get(group, Decimal("0")) + line.quantity
    to_lines = [f"{TO_LABELS.get(g, g)} — {qty(to_counts[g])} шт;" for g in TO_LABELS if g in to_counts]
    return {
        "{итого}": money(total),
        "{итого_прописью}": number_words(total),
        "{материалы}": money(sum((e.materials_total for e in estimates), Decimal("0"))),
        "{работы}": money(sum((e.labor_total for e in estimates), Decimal("0"))),
        "{предоплата}": money(prepayment),
        "{предоплата_прописью}": number_words(prepayment),
        "{то_список}": "\n".join(
            ["В состав оборудования, подлежащего техническому обслуживанию, входят:", *to_lines]
        ) if to_lines else "",
        "{то_всего}": qty(sum(to_counts.values(), Decimal("0"))) if to_counts else "",
    }


GAP = Pt(8)  # отступ между абзацами, как пустая строка в образце


def _text_block(doc, text, values):
    """Текст под таблицами: «# » — пункт с номером, **…** — жирный, остальное — абзацы."""
    lines = []
    for raw in text.splitlines():
        if any(key in raw for key in TO_PLACEHOLDERS) and not values["{то_всего}"]:
            continue  # нет извещателей для ТО — строки про них не выводим
        for key, value in values.items():
            raw = raw.replace(key, value)
        lines.extend(ln.strip() for ln in raw.splitlines())
    lines = [ln for ln in lines if ln]

    number = 0
    for i, line in enumerate(lines):
        numbered = line.startswith("# ")
        bullet = line.startswith("- ")
        par = doc.add_paragraph(style="List Bullet") if bullet else doc.add_paragraph()
        fmt = par.paragraph_format
        par.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        fmt.line_spacing = 1.08
        if numbered:
            number += 1
            line = line[2:].strip()
            fmt.space_before = Pt(14 if i else 18)
            _write(par, f"{number}. ", bold=True)
        elif bullet:
            line = line[2:].strip()
        # заголовок пункта прижат к своему абзацу, остальное — с отступом после
        next_plain = i + 1 < len(lines) and not lines[i + 1].startswith("# ")
        for k, chunk in enumerate(line.split("**")):
            if chunk:
                _write(par, chunk, bold=k % 2 == 1)
        fmt.space_after = Pt(2) if numbered and next_plain else GAP  # _write обнуляет отступ


def build_kp(estimates) -> bytes:
    """Собирает КП в .docx. estimates — КП одного объекта (одно или несколько)."""
    estimates = list(estimates)
    if not estimates:
        raise ValueError("Нет КП для документа.")
    project = estimates[0].project
    company = CompanyProfile.load()

    doc = Document()
    section = doc.sections[0]
    section.page_width, section.page_height = Cm(21), Cm(29.7)
    section.left_margin = section.right_margin = Cm(1.5)
    section.top_margin = section.bottom_margin = Cm(1.5)
    style = doc.styles["Normal"]
    style.font.name = FONT
    style.element.rPr.rFonts.set(qn("w:eastAsia"), FONT)
    style.font.size = Pt(TEXT_SIZE)
    style.element.rPr.rFonts.set(qn("w:cs"), FONT)

    _header(doc, company)

    numbers = ", ".join(e.number for e in estimates)
    title = doc.add_paragraph()
    title.paragraph_format.space_before = Pt(14)
    _write(title, "КОММЕРЧЕСКОЕ ПРЕДЛОЖЕНИЕ", bold=True, size=TITLE_SIZE, align=WD_ALIGN_PARAGRAPH.CENTER)
    sub = doc.add_paragraph()
    _write(sub, f"№ {numbers} от {max(e.date for e in estimates):%d.%m.%Y}",
           align=WD_ALIGN_PARAGRAPH.CENTER)
    what = systems_title(estimates)
    if what:
        _write(doc.add_paragraph(), f"на монтаж: {what}", align=WD_ALIGN_PARAGRAPH.CENTER)

    info = doc.add_paragraph()
    info.paragraph_format.space_before = Pt(8)
    for label, value in (("Заказчик: ", project.client.name), ("Объект: ", project.name), ("Адрес: ", project.address)):
        _write(info, label, bold=True)
        _write(info, value + "\n")

    several = len(estimates) > 1
    for estimate in estimates:
        lines = list(estimate.lines.select_related("product").order_by("position", "id"))
        if several:
            head = doc.add_paragraph()
            head.paragraph_format.space_before = Pt(12)
            names = ", ".join(s.name for s in estimate.systems.all()) or f"КП {estimate.number}"
            _write(head, names.upper(), bold=True)
        materials = [ln for ln in lines if ln.section == EstimateLine.Section.MATERIALS]
        labor = [ln for ln in lines if ln.section == EstimateLine.Section.LABOR]
        if materials:
            _lines_table(doc, "Материалы и оборудование", "Итого по материалам", materials, with_specs=True)
        if labor:
            _lines_table(doc, "Трудозатраты", "Итого по трудозатратам", labor, with_specs=False)
        if several:
            _total_line(doc, f"Итого по разделу «{names}»", estimate.total, bold=False)

    total = sum((e.total for e in estimates), Decimal("0"))
    # Одно КП — его предоплата; несколько — одна предоплата объекта от общей суммы.
    prepayment = estimates[0].prepayment if not several else project.kp_prepayment
    if several and {e.pk for e in estimates} != {e.pk for e in project.estimates.all()}:
        from apps.estimates.models import calc_prepayment  # выбрана часть КП — считаем от их суммы

        prepayment = calc_prepayment(total, project.kp_prepayment_percent)
    _total_line(doc, "Общий итог", total).paragraph_format.space_before = Pt(10)

    # Текст под таблицами: у каждого КП свой; в общем документе — подряд, повторы один раз.
    text = project.combined_kp_text() if several else estimates[0].text
    values = _placeholder_values(estimates, total, prepayment)
    if text.strip():
        _text_block(doc, text, values)

    sign = doc.add_paragraph()
    sign.paragraph_format.space_before = Pt(28)
    _write(sign, f"{company.signer}  ____________________")

    buffer = BytesIO()
    doc.save(buffer)
    return buffer.getvalue()
