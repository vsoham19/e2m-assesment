import io
from typing import Any
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas as pdfcanvas
from reportlab.platypus import (
    Image,
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)
from reportlab.platypus.flowables import HRFlowable

INK = colors.HexColor("#1f2933")
MUTED = colors.HexColor("#52606d")
ACCENT = colors.HexColor("#0f5f59")
RULE = colors.HexColor("#cfd8de")
LIGHT_RULE = colors.HexColor("#e3e8ec")

PAGE_MARGIN_X = 15 * mm
PAGE_MARGIN_TOP = 14 * mm
PAGE_MARGIN_BOTTOM = 19 * mm
IMAGE_MAX_HEIGHT = 225.0


def _escape(value: Any) -> str:
    return escape(str(value))


class _NumberedCanvas(pdfcanvas.Canvas):
    def __init__(
        self,
        *args,
        footer_reference: str = "",
        footer_margin_x: float = PAGE_MARGIN_X,
        **kwargs,
    ):
        self._footer_reference = footer_reference
        self._footer_margin_x = footer_margin_x
        self._saved_page_states: list[dict[str, Any]] = []
        super().__init__(*args, **kwargs)

    def showPage(self):  # noqa: N802 - ReportLab API
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        total_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self._draw_footer(total_pages)
            super().showPage()
        super().save()

    def _draw_footer(self, total_pages: int) -> None:
        page_width = self._pagesize[0]
        margin_x = self._footer_margin_x
        self.saveState()
        self.setStrokeColor(RULE)
        self.setLineWidth(0.4)
        self.line(margin_x, 12.5 * mm, page_width - margin_x, 12.5 * mm)
        self.setFont("Helvetica", 7)
        self.setFillColor(MUTED)
        self.drawString(margin_x, 8.5 * mm, self._footer_reference)
        self.drawRightString(
            page_width - margin_x, 8.5 * mm, f"Page {self._pageNumber} of {total_pages}"
        )
        self.restoreState()


def _styles() -> dict[str, ParagraphStyle]:
    def style(name: str, **kwargs) -> ParagraphStyle:
        return ParagraphStyle(name, **kwargs)

    return {
        "title": style("ReportTitle", fontName="Helvetica-Bold", fontSize=19, leading=22, textColor=INK),
        "meta_label": style("ReportMetaLabel", fontName="Helvetica", fontSize=6.6, leading=8.5, textColor=MUTED),
        "meta_value": style("ReportMetaValue", fontName="Helvetica", fontSize=9, leading=11.5, textColor=INK),
        "meta_reference": style("ReportMetaReference", fontName="Helvetica-Bold", fontSize=9.5, leading=11.5, textColor=INK),
        "summary_label": style("ReportSummaryLabel", fontName="Helvetica", fontSize=6.8, leading=8.5, textColor=MUTED),
        "summary_total": style("ReportSummaryTotal", fontName="Helvetica-Bold", fontSize=15, leading=18, textColor=INK),
        "summary_value": style("ReportSummaryValue", fontName="Helvetica-Bold", fontSize=10.5, leading=13.5, textColor=INK),
        "summary_materials": style("ReportSummaryMaterials", fontName="Helvetica", fontSize=8.5, leading=11.5, textColor=INK),
        "caption": style("ReportCaption", fontName="Helvetica-Oblique", fontSize=7.6, leading=10, textColor=MUTED, alignment=TA_CENTER),
        "section": style("ReportSection", fontName="Helvetica-Bold", fontSize=10.5, leading=13, textColor=ACCENT),
        "group": style("ReportGroup", fontName="Helvetica-Bold", fontSize=9, leading=11.5, textColor=INK),
        "th_left": style("ReportThLeft", fontName="Helvetica-Bold", fontSize=6.7, leading=8.4, textColor=INK),
        "th_right": style("ReportThRight", fontName="Helvetica-Bold", fontSize=6.7, leading=8.4, textColor=INK, alignment=TA_RIGHT),
        "cell_left": style("ReportCellLeft", fontName="Helvetica", fontSize=7.1, leading=9.2, textColor=INK),
        "cell_right": style("ReportCellRight", fontName="Helvetica", fontSize=7.1, leading=9.2, textColor=INK, alignment=TA_RIGHT),
        "rate_right": style("ReportRateRight", fontName="Helvetica", fontSize=6.6, leading=8.6, textColor=INK, alignment=TA_RIGHT),
        "subtotal": style("ReportSubtotal", fontName="Helvetica-Bold", fontSize=7.3, leading=9.5, textColor=INK),
        "subtotal_right": style("ReportSubtotalRight", fontName="Helvetica-Bold", fontSize=7.3, leading=9.5, textColor=INK, alignment=TA_RIGHT),
        "totals_label": style("ReportTotalsLabel", fontName="Helvetica", fontSize=8.3, leading=11, textColor=INK, alignment=TA_RIGHT),
        "totals_amount": style("ReportTotalsAmount", fontName="Helvetica", fontSize=8.3, leading=11, textColor=INK, alignment=TA_RIGHT),
        "grand_label": style("ReportGrandLabel", fontName="Helvetica-Bold", fontSize=9, leading=12, textColor=INK, alignment=TA_RIGHT),
        "grand_amount": style("ReportGrandAmount", fontName="Helvetica-Bold", fontSize=9, leading=12, textColor=INK, alignment=TA_RIGHT),
        "body": style("ReportBody", fontName="Helvetica", fontSize=8.3, leading=11.4, textColor=INK),
        "bullet": style("ReportBullet", fontName="Helvetica", fontSize=8.3, leading=11.4, textColor=INK, leftIndent=9, firstLineIndent=-9, spaceAfter=1.2),
        "note": style("ReportNote", fontName="Helvetica", fontSize=7.3, leading=9.8, textColor=MUTED),
        "disclaimer": style("ReportDisclaimer", fontName="Helvetica-Oblique", fontSize=7.5, leading=10, textColor=MUTED),
    }


def _image_block(path: str, caption: str, max_width: float, styles) -> list:
    reader = ImageReader(str(path))
    width_px, height_px = reader.getSize()
    scale = min(max_width / float(width_px), IMAGE_MAX_HEIGHT / float(height_px))
    image = Image(str(path), width=width_px * scale, height=height_px * scale)
    image.hAlign = "CENTER"
    return [image, Spacer(1, 3), Paragraph(_escape(caption), styles["caption"])]


def _group_table(group: dict[str, Any], content_width: float, styles) -> Table:
    header = [
        Paragraph("Item", styles["th_left"]),
        Paragraph("Description", styles["th_left"]),
        Paragraph("Quantity", styles["th_right"]),
        Paragraph("Unit", styles["th_left"]),
        Paragraph("Unit rate", styles["th_right"]),
        Paragraph("Material amount", styles["th_right"]),
        Paragraph("Labour amount", styles["th_right"]),
        Paragraph("Line total", styles["th_right"]),
    ]
    rows: list[list] = [header]
    for item in group["items"]:
        rates = item["unit_rate"]
        rate_text = (
            f"{rates['material']:,.2f} / {_escape(rates['material_unit'])}<br/>"
            f"+ {rates['labour']:,.2f} / sq ft labour"
        )
        rows.append(
            [
                Paragraph(str(item["item_no"]), styles["cell_left"]),
                Paragraph(_escape(item["description"]), styles["cell_left"]),
                Paragraph(f"{item['quantity']:,}", styles["cell_right"]),
                Paragraph(_escape(item["unit"]), styles["cell_left"]),
                Paragraph(rate_text, styles["rate_right"]),
                Paragraph(f"{item['material_amount']:,.2f}", styles["cell_right"]),
                Paragraph(f"{item['labour_amount']:,.2f}", styles["cell_right"]),
                Paragraph(f"{item['line_total']:,.2f}", styles["cell_right"]),
            ]
        )
    subtotal_index = len(rows)
    rows.append(
        [
            Paragraph(f"Subtotal — {_escape(group['title'])}", styles["subtotal"]),
            "",
            "",
            "",
            "",
            "",
            "",
            Paragraph(f"{group['subtotal']:,.2f}", styles["subtotal_right"]),
        ]
    )
    fractions = (0.05, 0.25, 0.085, 0.07, 0.17, 0.125, 0.125, 0.125)
    table = Table(rows, colWidths=[content_width * f for f in fractions], repeatRows=1)
    commands: list[tuple] = [
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 3),
        ("RIGHTPADDING", (0, 0), (-1, -1), 3),
        ("TOPPADDING", (0, 0), (-1, -1), 3.2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3.2),
        ("LINEBELOW", (0, 0), (-1, 0), 0.7, ACCENT),
        ("LINEABOVE", (0, subtotal_index), (-1, subtotal_index), 0.6, INK),
        ("SPAN", (0, subtotal_index), (-2, subtotal_index)),
        ("TOPPADDING", (0, subtotal_index), (-1, subtotal_index), 5),
    ]
    for row_index in range(1, subtotal_index - 1):
        commands.append(("LINEBELOW", (0, row_index), (-1, row_index), 0.3, LIGHT_RULE))
    table.setStyle(TableStyle(commands))
    return table


def build_report_pdf(data: dict[str, Any]) -> bytes:
    buffer = io.BytesIO()
    page_width, _page_height = A4
    margin_x = PAGE_MARGIN_X
    content_width = page_width - 2 * margin_x
    styles = _styles()

    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=margin_x,
        rightMargin=margin_x,
        topMargin=PAGE_MARGIN_TOP,
        bottomMargin=PAGE_MARGIN_BOTTOM,
        title=data["title"],
        author="House Renovation Prototype",
        subject="Exterior renovation estimate",
    )

    story: list = []

    # Header: title, accent rule, reference / date / project / design grid.
    story.append(Paragraph(_escape(data["title"]), styles["title"]))
    story.append(Spacer(1, 4))
    story.append(HRFlowable(width="100%", thickness=1.1, color=ACCENT, spaceBefore=0, spaceAfter=7))
    design_name = data["design"]["name"] if data.get("design") else "—"
    meta_rows = [
        [
            Paragraph("REFERENCE", styles["meta_label"]),
            Paragraph(_escape(data["reference"]), styles["meta_reference"]),
            Paragraph("DATE", styles["meta_label"]),
            Paragraph(_escape(data["date"]), styles["meta_value"]),
        ],
        [
            Paragraph("PROJECT", styles["meta_label"]),
            Paragraph(_escape(data["project"]), styles["meta_value"]),
            Paragraph("DESIGN", styles["meta_label"]),
            Paragraph(_escape(design_name), styles["meta_value"]),
        ],
    ]
    meta_table = Table(meta_rows, colWidths=[content_width * f for f in (0.14, 0.36, 0.11, 0.39)])
    meta_table.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                ("TOPPADDING", (0, 0), (-1, -1), 1),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ]
        )
    )
    story.append(meta_table)
    story.append(Spacer(1, 9))

    # Summary strip: grand total, total area covered, materials used.
    summary = data["summary"]
    materials_text = ", ".join(summary["materials"]) if summary["materials"] else "None"
    summary_cells = [
        [
            Paragraph("GRAND TOTAL (INR)", styles["summary_label"]),
            Spacer(1, 2),
            Paragraph(f"{summary['grand_total']:,.2f}", styles["summary_total"]),
        ],
        [
            Paragraph("TOTAL AREA COVERED", styles["summary_label"]),
            Spacer(1, 2),
            Paragraph(f"{summary['total_area_sqm']:,.2f} sq m", styles["summary_value"]),
        ],
        [
            Paragraph("MATERIALS USED", styles["summary_label"]),
            Spacer(1, 2),
            Paragraph(_escape(materials_text), styles["summary_materials"]),
        ],
    ]
    summary_table = Table(
        [summary_cells], colWidths=[content_width * f for f in (0.30, 0.24, 0.46)]
    )
    summary_table.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 12),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
            ]
        )
    )
    story.append(
        KeepTogether(
            [
                HRFlowable(width="100%", thickness=0.6, color=RULE, spaceBefore=0, spaceAfter=5),
                summary_table,
                Spacer(1, 5),
                HRFlowable(width="100%", thickness=0.6, color=RULE, spaceBefore=0, spaceAfter=0),
            ]
        )
    )
    story.append(Spacer(1, 10))

    # Before / after images, stacked full width with short captions.
    images = data["images"]
    story.append(
        KeepTogether(
            [
                *_image_block(images["before"], images["before_caption"], content_width, styles),
                Spacer(1, 8),
                *_image_block(images["after"], images["after_caption"], content_width, styles),
            ]
        )
    )
    story.append(Spacer(1, 13))

    # Scope of work grouped by material category; each heading stays with its table.
    groups = data["groups"]
    if groups:
        for index, group in enumerate(groups):
            block: list = []
            if index == 0:
                block.extend([Paragraph("Scope of Work", styles["section"]), Spacer(1, 4)])
            block.extend(
                [
                    Paragraph(_escape(group["title"]), styles["group"]),
                    Spacer(1, 2),
                    _group_table(group, content_width, styles),
                ]
            )
            story.append(KeepTogether(block))
            story.append(Spacer(1, 10))
    else:
        story.append(
            KeepTogether(
                [
                    Paragraph("Scope of Work", styles["section"]),
                    Spacer(1, 3),
                    Paragraph("No items with a material were included in this estimate.", styles["body"]),
                ]
            )
        )
        story.append(Spacer(1, 10))

    # Totals block, right aligned, with rate basis note.
    totals_rows = [
        [
            Paragraph(_escape(row["title"]), styles["totals_label"]),
            Paragraph(f"{row['amount']:,.2f}", styles["totals_amount"]),
        ]
        for row in data["totals"]
    ]
    totals_rows.append(
        [
            Paragraph("Grand total (INR)", styles["grand_label"]),
            Paragraph(f"{data['grand_total']:,.2f}", styles["grand_amount"]),
        ]
    )
    totals_table = Table(totals_rows, colWidths=[155, 95], hAlign="RIGHT")
    totals_table.setStyle(
        TableStyle(
            [
                ("ALIGN", (0, 0), (-1, -1), "RIGHT"),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 3),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 2.5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
                ("LINEABOVE", (0, len(totals_rows) - 1), (-1, len(totals_rows) - 1), 0.7, INK),
                ("TOPPADDING", (0, len(totals_rows) - 1), (-1, len(totals_rows) - 1), 5),
            ]
        )
    )
    note = (
        f"Amounts in {data['currency']}. Unit rates: version {data['rates_version']} — "
        f"{data['rates_label']}"
    )
    story.append(
        KeepTogether(
            [
                Paragraph("Totals", styles["section"]),
                Spacer(1, 4),
                totals_table,
                Spacer(1, 5),
                Paragraph(_escape(note), styles["note"]),
            ]
        )
    )
    story.append(Spacer(1, 13))

    # Measurement basis.
    basis = data["measurement_basis"]
    story.append(
        KeepTogether(
            [
                Paragraph("Measurement Basis", styles["section"]),
                Spacer(1, 3),
                Paragraph(_escape(basis["reference_text"]), styles["body"]),
                Spacer(1, 1),
                Paragraph(_escape(basis["scale_text"]), styles["body"]),
                Spacer(1, 1),
                Paragraph(_escape(basis["statement"]), styles["body"]),
            ]
        )
    )
    story.append(Spacer(1, 13))

    # Not included.
    story.append(
        KeepTogether(
            [
                Paragraph("Not Included", styles["section"]),
                Spacer(1, 3),
                *[
                    Paragraph(f"• {_escape(item)}", styles["bullet"])
                    for item in data["not_included"]
                ],
            ]
        )
    )
    story.append(Spacer(1, 12))

    # Disclaimer.
    story.append(
        KeepTogether(
            [
                HRFlowable(width="100%", thickness=0.5, color=RULE, spaceBefore=0, spaceAfter=5),
                Paragraph(f"<b>Disclaimer:</b> {_escape(data['disclaimer'])}", styles["disclaimer"]),
            ]
        )
    )

    reference = data["reference"]
    doc.build(
        story,
        canvasmaker=lambda *args, **kwargs: _NumberedCanvas(
            *args,
            footer_reference=reference,
            footer_margin_x=margin_x,
            **kwargs,
        ),
    )
    return buffer.getvalue()
