# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
A portfolio summary PDF (phase 7a-4), made with reportlab from the portfolio result the chat showed (the answer of
find_architects, action portfolio). It is made in memory when a person presses Open summary or its Download, so nothing is
written into the project folder.

Every page carries the DEMO ONLY mark, like the agreements and the reports, and says that Build Smart made the
summary from the architect's portfolio data. It holds no phone number, email or website. It is never the architect's own
portfolio PDF: that is another file with other buttons and another name (portfolio_store.py, portfolio_ui.py).
"""
import re
from io import BytesIO

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

import markup

PAGE_W, PAGE_H = A4
MARGIN = 18 * mm
WIDTH = PAGE_W - 2 * MARGIN
INK = colors.HexColor("#1f2937")
GREY = colors.HexColor("#6b7280")
BLUE = colors.HexColor("#1d4ed8")
RED = colors.HexColor("#dc2626")
LIGHT = colors.HexColor("#d1d5db")
BAND = colors.HexColor("#eff6ff")

MADE_BY = "Build Smart made this summary from the architect's portfolio data."
DEMO_LINE = "DEMO ONLY: Build Smart capstone demo. Rates and ratings are demo values."

TITLE = ParagraphStyle("title", fontName="Helvetica-Bold", fontSize=18, leading=22, textColor=INK)
HEADING = ParagraphStyle("heading", fontName="Helvetica-Bold", fontSize=12, leading=16, textColor=BLUE,
                         spaceBefore=8, spaceAfter=4)
BODY = ParagraphStyle("body", fontName="Helvetica", fontSize=10, leading=14, textColor=INK, alignment=TA_LEFT)
CELL = ParagraphStyle("cell", parent=BODY, fontSize=8.5, leading=11)
HEAD_CELL = ParagraphStyle("head", parent=CELL, fontName="Helvetica-Bold")


class SummaryCanvas(canvas.Canvas):
    """Draws the DEMO ONLY mark and the two footer lines on every page once all pages are known."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._pages = []

    def showPage(self):
        self._pages.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        total = len(self._pages)
        for state in self._pages:
            self.__dict__.update(state)
            self._furniture(total)
            super().showPage()
        super().save()

    def _furniture(self, total):
        self.saveState()                               # DEMO ONLY, light enough to read through
        self.setFillColor(RED)
        self.setFillAlpha(0.06)
        self.setFont("Helvetica-Bold", 78)
        self.translate(PAGE_W / 2, PAGE_H / 2)
        self.rotate(42)
        self.drawCentredString(0, -26, "DEMO ONLY")
        self.restoreState()
        self.saveState()
        self.setStrokeColor(LIGHT)
        self.line(MARGIN, 21 * mm, PAGE_W - MARGIN, 21 * mm)
        self.setFont("Helvetica", 8)
        self.setFillColor(GREY)
        self.drawString(MARGIN, 16 * mm, MADE_BY)
        self.drawRightString(PAGE_W - MARGIN, 16 * mm, f"Page {self._pageNumber} of {total}")
        self.setFillColor(RED)
        self.drawString(MARGIN, 11.5 * mm, DEMO_LINE)
        self.restoreState()


def file_name(architect: str) -> str:
    """The summary: 'Ar. Fahad' -> 'Portfolio_summary_Ar_Fahad.pdf'."""
    return "Portfolio_summary_" + re.sub(r"[^A-Za-z0-9]+", "_", architect or "").strip("_") + ".pdf"


def full_file_name(architect: str) -> str:
    """The architect's own PDF: 'Ar. Fahad' -> 'Full_portfolio_Ar_Fahad.pdf', never the name of the uploaded file."""
    return "Full_portfolio_" + re.sub(r"[^A-Za-z0-9]+", "_", architect or "").strip("_") + ".pdf"


def _p(value, style=BODY) -> Paragraph:
    """Stored text in a Paragraph: escaped, so no tag in it is read."""
    return Paragraph(markup.pdf_text(value), style)


def _table(rows: list, widths: list, style: list) -> Table:
    table = Table(rows, colWidths=widths, repeatRows=1)
    table.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 3),
                               ("BOTTOMPADDING", (0, 0), (-1, -1), 3), *style]))
    return table


def make(portfolio: dict) -> bytes:
    """
    The summary PDF of one ok find_architects_portfolio result, as bytes. The card says one page, so a long project list gets
    smaller letters and less space until it fits (15 projects at most: portfolio_store.MAX_PROJECTS).
    """
    first = None
    for size in (CELL.fontSize, 7.5, 6.5, 5.5):
        data, pages = _make(portfolio, size)
        if pages == 1:
            return data
        first = first or data
    return first   # a list no architect can save (portfolios.csv edited by hand): several pages in normal letters


def _make(portfolio: dict, size: float) -> tuple[bytes, int]:
    """(the PDF, its number of pages) with the project table in letters of this size."""
    normal = size == CELL.fontSize
    cell = CELL if normal else ParagraphStyle("small", parent=CELL, fontSize=size, leading=size + 1.5)
    head = HEAD_CELL if normal else ParagraphStyle("small head", parent=cell, fontName="Helvetica-Bold")
    tight = [] if normal else [("TOPPADDING", (0, 0), (-1, -1), 1.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5),
                               ("LEFTPADDING", (0, 0), (-1, -1), 3), ("RIGHTPADDING", (0, 0), (-1, -1), 3)]
    name = portfolio["architect"]
    taking = "Yes" if portfolio.get("taking_new_projects") else "No, shown for reference only"
    facts = [
        ("Title", portfolio.get("title", "")),
        ("City", portfolio.get("city", "")),
        ("Years of experience", portfolio.get("years_experience", "")),
        ("Kinds of work", ", ".join(portfolio.get("work_types") or [])),
        ("Rating", portfolio.get("rating", "")),
        ("Rate", f"PKR {portfolio.get('rate_pkr_per_sqft', 0):,.0f} per sq ft. Rates may vary and can be "
                 "negotiated with the architect."),
        ("Taking new projects", taking),
        ("Projects", f"{portfolio.get('professional_projects', 0)} built or real client work, "
                     f"{portfolio.get('academic_projects', 0)} university or academic"),
    ]
    story = [_p(f"Portfolio summary: {name}", TITLE), Spacer(1, 6),
             _table([[_p(k, HEAD_CELL), _p(v, CELL)] for k, v in facts], [42 * mm, WIDTH - 42 * mm],
                    [("LINEBELOW", (0, 0), (-1, -1), 0.4, LIGHT)]),
             _p("Projects", HEADING)]
    header = ["Project", "Type", "City", "Year", "Size", "Real or university work"]
    rows = [[_p(h, head) for h in header]]
    for project in portfolio.get("projects") or []:
        rows.append([_p(project.get(key, ""), cell) for key in ("project", "type", "city", "year", "size", "stage")])
    widths = [w * mm for w in (49, 24, 24, 18, 22)]
    widths.append(WIDTH - sum(widths))
    story.append(_table(rows, widths, [("BACKGROUND", (0, 0), (-1, 0), BAND),
                                       ("LINEBELOW", (0, 0), (-1, -1), 0.4, LIGHT), *tight]))
    story += [Spacer(1, 10), _p("Build Smart does not rank architects; you compare and decide.")]
    out = BytesIO()
    # invariant: the same portfolio gives the same bytes on every screen refresh
    doc = SimpleDocTemplate(out, pagesize=A4, leftMargin=MARGIN, rightMargin=MARGIN, topMargin=18 * mm,
                            bottomMargin=26 * mm, invariant=1, title=f"Portfolio summary {name} (DEMO ONLY)",
                            author="Build Smart capstone", subject=MADE_BY)
    doc.build(story, canvasmaker=SummaryCanvas)
    return out.getvalue(), doc.page
