"""Field report as a downloadable PDF or Excel file.

Both files are built from the same data as the field report page
(services.reports.get_field_report) and use the active language, so they read
the same as the page the user downloaded them from.
"""

from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

from django.utils import timezone
from django.utils.formats import date_format, number_format
from django.utils.text import slugify
from django.utils.translation import gettext, pgettext

FONT_DIR = Path(__file__).resolve().parent.parent / "fonts"
PDF_FONT = "NotoSans"
PDF_FONT_BOLD = "NotoSans-Bold"

# Keys of the per-cultivation report shown as number columns, in column order.
NUMBER_KEYS = (
    "total_quantity_kg", "yield_kg_per_ha", "discarded_quantity_kg",
    "total_revenue", "total_costs", "profit",
)


def export_filename(field, season_year, extension):
    """field-report-<name>-<season>.<ext>, ASCII only (Cyrillic names fall back to the id)."""
    # slugify drops "ł", which has no decomposed form, so map it to "l" first.
    name = slugify(field.name.replace("ł", "l").replace("Ł", "L")) or str(field.pk)
    season = str(season_year) if season_year else "all-seasons"
    return f"field-report-{name}-{season}.{extension}"


def _season_label(season_year):
    if season_year:
        return gettext("Season %(year)s") % {"year": season_year}
    return gettext("All seasons")


def _generated_on():
    return gettext("Generated on %(date)s") % {
        "date": date_format(timezone.localdate(), "SHORT_DATE_FORMAT")
    }


def _summary_rows(totals):
    """(label, value, unit) rows of the key figures, in the order of the page."""
    return [
        (gettext("Revenue"), totals["total_revenue"], "zł"),
        (gettext("Work costs"), totals["work_costs"], "zł"),
        (gettext("Spraying costs"), totals["spraying_costs"], "zł"),
        (gettext("Harvest costs"), totals["harvest_costs"], "zł"),
        (gettext("Total costs"), totals["total_costs"], "zł"),
        (gettext("Profit/loss"), totals["profit"], "zł"),
        (gettext("Harvested in total"), totals["total_quantity_kg"], "kg"),
        (pgettext("harvested quantity", "Sold"), totals["sold_quantity_kg"], "kg"),
        (gettext("In storage"), totals["stored_quantity_kg"], "kg"),
        (gettext("Losses / disposal"), totals["discarded_quantity_kg"], "kg"),
        (gettext("Yield per hectare"), totals["yield_kg_per_ha"], "kg/ha"),
    ]


PROFIT_ROW = 5  # index of "Profit/loss" in _summary_rows


def _cultivation_headers():
    return [
        gettext("Season year"),
        gettext("Crop (plant)"),
        gettext("Crop group"),
        gettext("Harvested (kg)"),
        gettext("Yield (kg/ha)"),
        gettext("Losses (kg)"),
        gettext("Revenue (zł)"),
        gettext("Costs (zł)"),
        gettext("Profit (zł)"),
    ]


def _cultivation_texts(item):
    cultivation = item["cultivation"]
    return [
        cultivation.season_year,
        cultivation.crop.name,
        cultivation.crop.get_category_display(),
    ]


# --- Excel -----------------------------------------------------------------


def build_field_report_xlsx(report, season_year):
    """Return the report as .xlsx bytes.

    Recorded amounts are values; what is worked out from them (total costs,
    profit, yield, the totals row) is an Excel formula, so the sheet stays
    right if a number is corrected by hand.
    """
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    field = report["field"]
    money = "#,##0.00;[Red]-#,##0.00"
    quantity = "#,##0.00"
    base = Font(name="Arial", size=10)
    bold = Font(name="Arial", size=10, bold=True)
    muted = Font(name="Arial", size=9, italic=True, color="666666")

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = gettext("Field report")[:31]

    def put(row, column, value, font=base, number=None):
        cell = sheet.cell(row=row, column=column, value=value)
        cell.font = font
        if number:
            cell.number_format = number
        return cell

    put(1, 1, gettext("Field report: %(name)s") % {"name": field.name}, Font(name="Arial", size=14, bold=True))
    put(2, 1, _season_label(season_year))
    put(3, 1, gettext("Field area (ha)"))
    put(3, 2, field.area_ha or 0, number=quantity)
    put(4, 1, _generated_on(), muted)

    # Key figures: rows 7..17. Total costs, profit and yield are formulas.
    put(6, 1, gettext("Key figures"), bold)
    start = 7
    for offset, (label, value, unit) in enumerate(_summary_rows(report["totals"])):
        row = start + offset
        put(row, 1, label)
        put(row, 2, value, number=money if unit == "zł" else quantity)
        put(row, 3, unit)
    revenue, works, sprays, harvest, costs, profit, harvested = range(start, start + 7)
    sheet[f"B{costs}"] = f"=B{works}+B{sprays}+B{harvest}"
    sheet[f"B{profit}"] = f"=B{revenue}-B{costs}"
    sheet[f"B{start + 10}"] = f"=IF($B$3>0,B{harvested}/$B$3,0)"
    sheet[f"A{profit}"].font = bold
    sheet[f"B{profit}"].font = bold

    # One row per cultivation, then a totals row.
    row = start + 12
    put(row, 1, gettext("Cultivations of the field"), bold)
    row += 1
    for column, header in enumerate(_cultivation_headers(), start=1):
        cell = put(row, column, header, bold)
        cell.fill = PatternFill("solid", fgColor="E8EFE4")
        cell.border = Border(bottom=Side(style="thin", color="999999"))
        cell.alignment = Alignment(wrap_text=True, vertical="center")
    sheet.freeze_panes = sheet.cell(row=row + 1, column=1)

    items = report["cultivation_reports"]
    first = row + 1
    for item in items:
        row += 1
        for column, value in enumerate(_cultivation_texts(item), start=1):
            put(row, column, value)
        for column, key in enumerate(NUMBER_KEYS, start=4):
            put(row, column, item[key], number=money if column >= 7 else quantity)
        sheet[f"E{row}"] = f"=IF($B$3>0,D{row}/$B$3,0)"
        sheet[f"I{row}"] = f"=G{row}-H{row}"
    last = row

    row += 1
    if items:
        put(row, 1, gettext("Total"), bold)
        for column in range(4, 10):
            letter = get_column_letter(column)
            formula = f"=SUM({letter}{first}:{letter}{last})"
            if letter == "E":
                formula = f"=IF($B$3>0,D{row}/$B$3,0)"
            put(row, column, formula, bold, money if column >= 7 else quantity)
    else:
        put(row, 1, gettext("The field has no cultivations in the chosen period."), muted)

    for column, width in enumerate([26, 18, 16, 14, 14, 13, 15, 15, 15], start=1):
        sheet.column_dimensions[get_column_letter(column)].width = width

    # Formulas have no cached values until a spreadsheet program computes them.
    workbook.calculation.fullCalcOnLoad = True
    buffer = BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


# --- PDF -------------------------------------------------------------------


def _register_pdf_fonts():
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    if PDF_FONT not in pdfmetrics.getRegisteredFontNames():
        # Noto Sans has the Polish and Ukrainian letters the built-in PDF fonts lack.
        pdfmetrics.registerFont(TTFont(PDF_FONT, str(FONT_DIR / "NotoSans-Regular.ttf")))
        pdfmetrics.registerFont(TTFont(PDF_FONT_BOLD, str(FONT_DIR / "NotoSans-Bold.ttf")))


def _number(value):
    return number_format(value, 2, use_l10n=True, force_grouping=True)


def build_field_report_pdf(report, season_year):
    """Return the report as PDF bytes: A4 landscape, key figures, then the cultivations."""
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_RIGHT
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    _register_pdf_fonts()
    field = report["field"]
    totals = report["totals"]
    ink = colors.HexColor("#1F2A1C")
    soft = colors.HexColor("#5B6657")
    line = colors.HexColor("#C9D2C4")
    head = colors.HexColor("#E8EFE4")
    loss = colors.HexColor("#A33A2A")

    text = ParagraphStyle("text", fontName=PDF_FONT, fontSize=9.5, leading=13, textColor=ink)
    small = ParagraphStyle("small", parent=text, fontSize=8.5, leading=11, textColor=soft)
    heading = ParagraphStyle("heading", parent=text, fontName=PDF_FONT_BOLD, fontSize=12, leading=16, spaceBefore=8, spaceAfter=6)
    title = ParagraphStyle("title", parent=text, fontName=PDF_FONT_BOLD, fontSize=18, leading=23, spaceAfter=4)
    cell = ParagraphStyle("cell", parent=text, fontSize=8.5, leading=11)
    cell_bold = ParagraphStyle("cell_bold", parent=cell, fontName=PDF_FONT_BOLD)
    num = ParagraphStyle("num", parent=cell, alignment=TA_RIGHT)
    num_bold = ParagraphStyle("num_bold", parent=cell_bold, alignment=TA_RIGHT)
    num_loss = ParagraphStyle("num_loss", parent=num_bold, textColor=loss)

    def p(value, style=cell):
        return Paragraph(escape(str(value)), style)

    table_style = [
        ("BACKGROUND", (0, 0), (-1, 0), head),
        ("LINEBELOW", (0, 0), (-1, -1), 0.4, line),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]

    report_title = gettext("Field report: %(name)s") % {"name": field.name}
    buffer = BytesIO()
    document = SimpleDocTemplate(
        buffer,
        pagesize=landscape(A4),
        leftMargin=15 * mm, rightMargin=15 * mm, topMargin=14 * mm, bottomMargin=14 * mm,
        title=report_title,
        author="Farmer App",
    )
    story = [
        p("Farmer App", small),
        p(report_title, title),
        p(
            f"{_season_label(season_year)} · "
            + gettext("Field area: %(area)s ha") % {"area": _number(field.area_ha or 0)},
            text,
        ),
        p(_generated_on(), small),
        Spacer(1, 4 * mm),
        p(gettext("Key figures"), heading),
    ]

    summary = [[p(gettext("Item"), cell_bold), p(gettext("Amount"), num_bold)]]
    for index, (label, value, unit) in enumerate(_summary_rows(totals)):
        if index == PROFIT_ROW:
            summary.append([
                p(label, cell_bold),
                p(f"{_number(value)} {unit}", num_loss if value < 0 else num_bold),
            ])
        else:
            summary.append([p(label), p(f"{_number(value)} {unit}", num)])
    summary_table = Table(summary, colWidths=[70 * mm, 45 * mm], hAlign="LEFT")
    summary_table.setStyle(TableStyle(table_style))
    story += [summary_table, Spacer(1, 4 * mm), p(gettext("Cultivations of the field"), heading)]

    items = report["cultivation_reports"]
    if items:
        rows = [[p(h, cell_bold if i < 3 else num_bold) for i, h in enumerate(_cultivation_headers())]]
        for item in items:
            rows.append(
                [p(v) for v in _cultivation_texts(item)]
                + [p(_number(item[key]), num) for key in NUMBER_KEYS]
            )
        rows.append(
            [p(gettext("Total"), cell_bold), p(""), p("")]
            + [p(_number(totals[key]), num_bold) for key in NUMBER_KEYS]
        )
        widths = [22, 44, 34, 26, 26, 24, 28, 28, 28]
        table = Table(rows, colWidths=[w * mm for w in widths], repeatRows=1, hAlign="LEFT")
        table.setStyle(TableStyle(table_style + [("LINEABOVE", (0, -1), (-1, -1), 0.8, ink)]))
        story.append(table)
    else:
        story.append(p(gettext("The field has no cultivations in the chosen period."), text))

    document.build(story)
    return buffer.getvalue()
