"""Build a printable analytical report PDF from bounded report data."""

from __future__ import annotations

import io
import math
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    Flowable,
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)


NAVY = colors.HexColor("#203F68")
TEAL = colors.HexColor("#117D75")
PALE = colors.HexColor("#EFF3F8")
INK = colors.HexColor("#20252B")
MUTED = colors.HexColor("#596574")
LINE = colors.HexColor("#D9E0E8")
FONT_REGULAR = "Helvetica"
FONT_BOLD = "Helvetica-Bold"
FONT_ITALIC = "Helvetica-Oblique"


def _register_fonts() -> tuple[str, str, str]:
    """Prefer an embedded Unicode font so French accents survive PDF export."""
    global FONT_REGULAR, FONT_BOLD, FONT_ITALIC
    if "DCAReportSans" in pdfmetrics.getRegisteredFontNames():
        return "DCAReportSans", "DCAReportSans-Bold", "DCAReportSans-Italic"
    font_sets = [
        (Path("C:/Windows/Fonts/arial.ttf"), Path("C:/Windows/Fonts/arialbd.ttf"), Path("C:/Windows/Fonts/ariali.ttf")),
        (Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
         Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
         Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Oblique.ttf")),
    ]
    for regular, bold, italic in font_sets:
        if not (regular.is_file() and bold.is_file() and italic.is_file()):
            continue
        pdfmetrics.registerFont(TTFont("DCAReportSans", str(regular)))
        pdfmetrics.registerFont(TTFont("DCAReportSans-Bold", str(bold)))
        pdfmetrics.registerFont(TTFont("DCAReportSans-Italic", str(italic)))
        pdfmetrics.registerFontFamily("DCAReportSans", normal="DCAReportSans",
                                      bold="DCAReportSans-Bold", italic="DCAReportSans-Italic",
                                      boldItalic="DCAReportSans-Bold")
        FONT_REGULAR, FONT_BOLD, FONT_ITALIC = "DCAReportSans", "DCAReportSans-Bold", "DCAReportSans-Italic"
        return FONT_REGULAR, FONT_BOLD, FONT_ITALIC
    return FONT_REGULAR, FONT_BOLD, FONT_ITALIC


def _text(value: Any, limit: int = 3000) -> str:
    raw = str(value if value is not None else "").strip()[:limit]
    return escape(raw).replace("\n", "<br/>") or "—"


def _paragraph(value: Any, style: ParagraphStyle, limit: int = 3000) -> Paragraph:
    return Paragraph(_text(value, limit), style)


def _numeric_points(chart: dict[str, Any]) -> list[tuple[str, float]]:
    result: list[tuple[str, float]] = []
    for point in chart.get("points", [])[:24]:
        if not isinstance(point, dict):
            continue
        raw = point.get("y", point.get("value"))
        if isinstance(raw, (list, tuple)):
            raw = raw[0] if raw else None
        try:
            value = float(raw)
        except (TypeError, ValueError):
            continue
        if not math.isfinite(value):
            continue
        result.append((str(point.get("x", point.get("label", "Groupe")))[:32], value))
    return result


class ReportChart(Flowable):
    """Small vector chart that stays sharp in the generated PDF."""

    def __init__(self, chart: dict[str, Any]):
        super().__init__()
        self.chart = chart
        self.points = _numeric_points(chart)
        self.height = 52 * mm
        self.width = 160 * mm

    def wrap(self, avail_width: float, avail_height: float):
        self.width = min(avail_width, 165 * mm)
        return self.width, self.height

    def draw(self):
        if len(self.points) < 2:
            self.canv.setFillColor(MUTED)
            self.canv.setFont(FONT_ITALIC, 9)
            self.canv.drawString(2, self.height / 2, "Données numériques du graphique indisponibles dans l’export.")
            return
        canvas = self.canv
        left, right, bottom, top = 34, self.width - 10, 18, self.height - 10
        values = [point[1] for point in self.points]
        min_value, max_value = min(0.0, min(values)), max(values)
        if max_value <= min_value:
            max_value = min_value + 1.0
        canvas.setStrokeColor(LINE)
        canvas.setLineWidth(0.6)
        for step in range(4):
            y = bottom + (top - bottom) * step / 3
            canvas.line(left, y, right, y)
        canvas.setStrokeColor(NAVY)
        canvas.setLineWidth(0.8)
        canvas.line(left, bottom, left, top)
        canvas.line(left, bottom, right, bottom)
        chart_type = str(self.chart.get("chart_type", "bar")).lower()
        inner_width = right - left
        slot = inner_width / len(self.points)
        if chart_type in {"line", "area"}:
            coords = []
            canvas.setStrokeColor(TEAL)
            canvas.setFillColor(TEAL)
            canvas.setLineWidth(1.8)
            for index, (label, value) in enumerate(self.points):
                x = left + slot * (index + 0.5)
                y = bottom + (value - min_value) / (max_value - min_value) * (top - bottom)
                coords.append((x, y))
                canvas.circle(x, y, 2.1, stroke=0, fill=1)
                if index:
                    canvas.line(*coords[index - 1], x, y)
        else:
            canvas.setFillColor(TEAL)
            for index, (_, value) in enumerate(self.points):
                bar_width = min(15, slot * 0.62)
                x = left + slot * index + (slot - bar_width) / 2
                height = max(0.8, (value - min_value) / (max_value - min_value) * (top - bottom))
                canvas.roundRect(x, bottom, bar_width, height, 2, stroke=0, fill=1)
        canvas.setFillColor(MUTED)
        canvas.setFont(FONT_REGULAR, 7)
        for index, (label, value) in enumerate(self.points):
            x = left + slot * (index + 0.5)
            y = bottom + (value - min_value) / (max_value - min_value) * (top - bottom)
            value_label = f"{value:,.2f}".rstrip("0").rstrip(".")
            canvas.drawCentredString(x, min(top + 1, y + 4), value_label[:12])
            if len(self.points) <= 7 and len(label) <= 11:
                canvas.drawCentredString(x, bottom - 10, label)
            elif len(self.points) <= 12:
                canvas.saveState()
                canvas.translate(x, bottom - 5)
                canvas.rotate(35)
                canvas.drawString(0, 0, label[:22])
                canvas.restoreState()
        y_label = str(self.chart.get("y_label") or "")[:64]
        if y_label:
            canvas.saveState()
            canvas.translate(7, (bottom + top) / 2)
            canvas.rotate(90)
            canvas.drawCentredString(0, 0, y_label)
            canvas.restoreState()


def build_analytical_report_pdf(report: dict[str, Any]) -> bytes:
    """Return the report as a compact, multi-page A4 PDF."""
    regular_font, bold_font, italic_font = _register_fonts()
    output = io.BytesIO()
    document = SimpleDocTemplate(
        output,
        pagesize=A4,
        rightMargin=18 * mm,
        leftMargin=18 * mm,
        topMargin=18 * mm,
        bottomMargin=18 * mm,
        title=str(report.get("title") or "Rapport d’analyse Data Cleaner AI")[:160],
        author="Data Cleaner AI",
        pageCompression=1,
    )
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(name="ReportTitle", parent=styles["Title"], fontName=bold_font,
                              fontSize=21, leading=25, textColor=NAVY, alignment=TA_LEFT, spaceAfter=6))
    styles.add(ParagraphStyle(name="ReportDeck", parent=styles["Normal"], fontName=regular_font, fontSize=9.5, leading=14,
                              textColor=MUTED, spaceAfter=7))
    styles.add(ParagraphStyle(name="SectionTitle", parent=styles["Heading2"], fontName=bold_font,
                              fontSize=14, leading=18, textColor=NAVY, spaceBefore=12, spaceAfter=7, keepWithNext=True))
    styles.add(ParagraphStyle(name="FindingTitle", parent=styles["Heading3"], fontName=bold_font,
                              fontSize=12, leading=15, textColor=NAVY, spaceBefore=4, spaceAfter=5, keepWithNext=True))
    styles.add(ParagraphStyle(name="ReportBody", parent=styles["BodyText"], fontName=regular_font, fontSize=9.2, leading=13,
                              textColor=INK, spaceAfter=4))
    styles.add(ParagraphStyle(name="ReportLabel", parent=styles["BodyText"], fontName=bold_font,
                              fontSize=8.8, leading=11, textColor=NAVY, spaceBefore=3, spaceAfter=2, keepWithNext=True))
    styles.add(ParagraphStyle(name="SmallMuted", parent=styles["BodyText"], fontName=regular_font, fontSize=7.8, leading=10,
                              textColor=MUTED, spaceAfter=2))
    styles.add(ParagraphStyle(name="TableHead", parent=styles["BodyText"], fontName=bold_font,
                              fontSize=8, leading=10, textColor=colors.white))
    story: list[Any] = []
    story.append(Paragraph(_text(report.get("title") or "Rapport d’analyse"), styles["ReportTitle"]))
    meta = " · ".join(part for part in [
        str(report.get("project_name") or ""),
        str(report.get("dataset_name") or "Dataset actif"),
        f"Version {str(report.get('version_id') or '')[:8]}" if report.get("version_id") else "",
    ] if part)
    story.append(_paragraph(meta, styles["ReportDeck"], 500))
    if report.get("scope"):
        story.append(_paragraph(report["scope"], styles["ReportDeck"], 1000))
    if report.get("sha256"):
        story.append(_paragraph(f"Empreinte SHA-256 du dataset : {report['sha256']}", styles["SmallMuted"], 180))
    story.append(Spacer(1, 3 * mm))

    findings = [item for item in report.get("findings", []) if isinstance(item, dict)][:8]
    story.append(Paragraph("Conclusions principales", styles["SectionTitle"]))
    conclusions = [
        [Paragraph(f"<b>{index}.</b> {_text(item.get('title') or 'Constat', 160)} — {_text(item.get('fact') or item.get('text') or '', 1000)}", styles["ReportBody"])]
        for index, item in enumerate(findings[:6], 1)
    ]
    if conclusions:
        table = Table(conclusions, colWidths=[174 * mm], hAlign="LEFT")
        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), PALE), ("BOX", (0, 0), (-1, -1), 0.5, LINE),
            ("INNERGRID", (0, 0), (-1, -1), 0.25, LINE),
            ("LEFTPADDING", (0, 0), (-1, -1), 8), ("RIGHTPADDING", (0, 0), (-1, -1), 8),
            ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ]))
        story.append(table)
    else:
        story.append(Paragraph("Aucun constat automatique n’est disponible pour cette vue.", styles["ReportBody"]))

    kpis = [item for item in report.get("kpis", []) if isinstance(item, dict)][:8]
    if kpis:
        story.append(Paragraph("Indicateurs clés", styles["SectionTitle"]))
        cells = [[Paragraph(_text(item.get("label") or "Indicateur", 120), styles["TableHead"])
                  for item in kpis[:4]],
                 [Paragraph(f"<b>{_text(item.get('value') or '—', 120)}</b>", styles["ReportBody"])
                  for item in kpis[:4]]]
        widths = [174 * mm / min(4, len(kpis))] * min(4, len(kpis))
        table = Table(cells, colWidths=widths, hAlign="LEFT")
        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), NAVY), ("BACKGROUND", (0, 1), (-1, -1), PALE),
            ("BOX", (0, 0), (-1, -1), 0.5, LINE), ("INNERGRID", (0, 0), (-1, -1), 0.4, LINE),
            ("LEFTPADDING", (0, 0), (-1, -1), 7), ("RIGHTPADDING", (0, 0), (-1, -1), 7),
            ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ]))
        story.append(table)

    if findings:
        story.append(Paragraph("Analyses détaillées", styles["SectionTitle"]))
        for index, item in enumerate(findings, 1):
            block: list[Any] = [Paragraph(f"{index}. {_text(item.get('title') or 'Analyse', 180)}", styles["FindingTitle"])]
            for label, key, fallback in (
                ("Fait mesuré", "fact", item.get("text") or ""),
                ("Explication possible · hypothèse", "hypothesis", "Aucune explication causale n’a été testée."),
                ("Ce qu’il faut en retenir", "takeaway", "Interpréter ce constat avec les limites de la méthode."),
            ):
                block.append(Paragraph(label, styles["ReportLabel"]))
                block.append(_paragraph(item.get(key) or fallback, styles["ReportBody"], 1800))
            certainty_text = _text(item.get("certainty") or "Constat descriptif; aucune causalité établie.", 240)
            block.append(Paragraph(f"<b>Niveau de certitude :</b> {certainty_text}", styles["SmallMuted"]))
            story.append(KeepTogether(block))

    charts = [item for item in report.get("charts", []) if isinstance(item, dict)][:8]
    if charts:
        for chart_index, chart in enumerate(charts):
            title = _text(chart.get("title") or "Graphique", 180)
            axes = " · ".join(str(chart.get(key) or "").strip() for key in ("x_label", "y_label") if chart.get(key))
            chart_block: list[Any] = []
            if chart_index == 0:
                chart_block.append(Paragraph("Graphiques", styles["SectionTitle"]))
            chart_block.extend([
                Paragraph(title, styles["FindingTitle"]),
                ReportChart(chart),
                _paragraph(axes, styles["SmallMuted"], 160),
            ])
            story.append(KeepTogether([
                *chart_block,
            ]))

    story.append(Paragraph("Niveau de certitude", styles["SectionTitle"]))
    certainty_rows = [
        [Paragraph("Statut", styles["TableHead"]), Paragraph("Éléments", styles["TableHead"])],
        [Paragraph("Faits mesurés", styles["ReportBody"]), Paragraph("Valeurs, effectifs et graphiques calculés sur la version active du dataset.", styles["ReportBody"])],
        [Paragraph("Hypothèses", styles["ReportBody"]), Paragraph("Pistes explicatives signalées comme hypothèses; elles ne sont pas démontrées par ces constats descriptifs.", styles["ReportBody"])],
        [Paragraph("Inconnu", styles["ReportBody"]), Paragraph("Causes, représentativité et éléments externes non fournis ou non testés.", styles["ReportBody"])],
    ]
    certainty = Table(certainty_rows, colWidths=[42 * mm, 132 * mm], repeatRows=1, hAlign="LEFT")
    certainty.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), NAVY), ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, PALE]),
        ("BOX", (0, 0), (-1, -1), 0.5, LINE), ("INNERGRID", (0, 0), (-1, -1), 0.35, LINE),
        ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 7),
        ("RIGHTPADDING", (0, 0), (-1, -1), 7), ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    story.append(certainty)

    story.append(Paragraph("Méthode et limites", styles["SectionTitle"]))
    if report.get("summary_text"):
        story.append(_paragraph(report["summary_text"], styles["ReportBody"], 8000))
    if report.get("profile_summary"):
        story.append(_paragraph(report["profile_summary"], styles["SmallMuted"], 1000))
    warnings = [str(value) for value in report.get("warnings", []) if str(value).strip()][:20]
    if warnings:
        story.append(Paragraph("Points de vigilance", styles["ReportLabel"]))
        for warning in warnings:
            story.append(_paragraph(f"- {warning}", styles["ReportBody"], 800))
    operations = [item for item in report.get("cleaning_operations", []) if isinstance(item, dict)][:20]
    if operations:
        story.append(Paragraph("Nettoyage et provenance", styles["ReportLabel"]))
        rows = [[Paragraph(label, styles["TableHead"]) for label in ("Opération", "Avant", "Après", "Détail")]]
        for op in operations:
            rows.append([
                _paragraph(op.get("kind") or "Opération", styles["SmallMuted"], 120),
                _paragraph(op.get("rows_before", "—"), styles["SmallMuted"], 40),
                _paragraph(op.get("rows_after", "—"), styles["SmallMuted"], 40),
                _paragraph(op.get("detail") or op.get("reason") or "—", styles["SmallMuted"], 400),
            ])
        audit = Table(rows, colWidths=[36 * mm, 20 * mm, 20 * mm, 98 * mm], repeatRows=1, hAlign="LEFT")
        audit.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), NAVY), ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, PALE]),
            ("BOX", (0, 0), (-1, -1), 0.5, LINE), ("INNERGRID", (0, 0), (-1, -1), 0.35, LINE),
            ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 5),
            ("RIGHTPADDING", (0, 0), (-1, -1), 5), ("TOPPADDING", (0, 0), (-1, -1), 5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ]))
        story.append(audit)

    profile_columns = [item for item in report.get("profile_columns", []) if isinstance(item, dict)][:30]
    if profile_columns:
        story.append(Paragraph("Profil des colonnes", styles["SectionTitle"]))
        rows = [[Paragraph(label, styles["TableHead"]) for label in ("Variable", "Type", "Manquantes", "Distinctes")]]
        for column in profile_columns:
            rows.append([
                _paragraph(column.get("name") or "Variable", styles["SmallMuted"], 160),
                _paragraph(column.get("physical_type") or "inconnu", styles["SmallMuted"], 40),
                _paragraph(column.get("missing", 0), styles["SmallMuted"], 30),
                _paragraph(column.get("distinct_count", 0), styles["SmallMuted"], 30),
            ])
        profile_table = Table(rows, colWidths=[78 * mm, 38 * mm, 29 * mm, 29 * mm], repeatRows=1, hAlign="LEFT")
        profile_table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), NAVY), ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, PALE]),
            ("BOX", (0, 0), (-1, -1), 0.5, LINE), ("INNERGRID", (0, 0), (-1, -1), 0.35, LINE),
            ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 5),
            ("RIGHTPADDING", (0, 0), (-1, -1), 5), ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ]))
        story.append(profile_table)

    def footer(canvas, _doc):
        canvas.saveState()
        page_width, _ = A4
        canvas.setStrokeColor(LINE)
        canvas.line(18 * mm, 12 * mm, page_width - 18 * mm, 12 * mm)
        canvas.setFillColor(MUTED)
        canvas.setFont(regular_font, 7.5)
        canvas.drawString(18 * mm, 8 * mm, "Data Cleaner AI · Rapport analytique")
        canvas.drawRightString(page_width - 18 * mm, 8 * mm, f"Page {_doc.page}")
        canvas.restoreState()

    document.build(story, onFirstPage=footer, onLaterPages=footer)
    return output.getvalue()
