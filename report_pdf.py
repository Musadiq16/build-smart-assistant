# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Build Smart: the site visit report as a PDF, in the Build Smart format.

The layout is that of the Site Inspection Report in the design: the dark title band
with the report type and a COMPLETED badge, Report Information (report type), Inspection
Details (inspection date, report ID), Work Completed ("15% of the work is done"), Observations &
Notes, and Site Photographs, two per row, with "Page 1 of 2" at the bottom. Same colours,
same sizes and the same built-in Helvetica font. Two additions: the DEMO ONLY marking, because the
demo data is made up, and What To Do Next, when the architect wrote it.

architect.submit_report() uses it for every new report; the demo reports R001 and R002 are
made with it too (uv run report_pdf.py). The photos come from the architect's upload. A demo
report without photo files shows an empty frame for each photo the app keeps.
"""
import csv
from io import BytesIO
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas

import safe_files

PAGE_W, PAGE_H = A4
LEFT, RIGHT = 40.0, PAGE_W - 40.0
WIDTH = RIGHT - LEFT
BAND = colors.HexColor("#2E3440")      # the app's colours, measured from its PDF
BLUE = colors.HexColor("#5E81AC")
LIGHT = colors.HexColor("#E5E9F0")
INK = colors.HexColor("#2E3440")
GREY = colors.HexColor("#4C566A")      # labels, the text in the boxes, captions and the page number
SUBTITLE = colors.HexColor("#E0E0E0")
RED = colors.HexColor("#B3261E")
PHOTO_W = (WIDTH - 20) / 2             # two photos per row, 16:9, like the app
PHOTO_H = PHOTO_W * 9 / 16
FOOTER_Y = 51.5                        # baseline of "Page 1 of 2", from the bottom
BOTTOM = 80.0                          # nothing but the footer goes below this line
TOP = 139.9                            # where content starts under the title band


def wrap(text: str, size: float, width: float) -> list[str]:
    lines = []
    for paragraph in (text or "").splitlines() or [""]:
        line = ""
        for word in paragraph.split():
            trial = f"{line} {word}".strip()
            if stringWidth(trial, "Helvetica", size) <= width or not line:
                line = trial
            else:
                lines.append(line)
                line = word
        lines.append(line)
    return lines


def cover(image) -> BytesIO:
    """The photo cropped to 16:9 (its middle), as the app shows it, made smaller for the PDF."""
    from PIL import Image  # comes with Streamlit
    source = BytesIO(image) if isinstance(image, (bytes, bytearray)) else image
    with Image.open(source, formats=("JPEG", "PNG")) as im:   # as architect.check_photos
        im = im.convert("RGB")
        w, h = im.size
        if w / h > 16 / 9:
            new_w = int(h * 16 / 9)
            im = im.crop(((w - new_w) // 2, 0, (w - new_w) // 2 + new_w, h))
        else:
            new_h = int(w * 9 / 16)
            im = im.crop((0, (h - new_h) // 2, w, (h - new_h) // 2 + new_h))
        im.thumbnail((1200, 675))
        out = BytesIO()
        im.save(out, "JPEG", quality=85)
    out.seek(0)
    return out


class NumberedCanvas(canvas.Canvas):
    """Writes "Page n of N" and the DEMO ONLY line on every page once all pages are known."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._saved = []

    def showPage(self):
        self._saved.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        total = len(self._saved)
        for state in self._saved:
            self.__dict__.update(state)
            self.setFont("Helvetica", 10)
            self.setFillColor(GREY)
            self.drawRightString(RIGHT, FOOTER_Y, f"Page {self._pageNumber} of {total}")
            self.setFont("Helvetica", 7.5)
            self.setFillColor(RED)
            self.drawString(LEFT, FOOTER_Y, "DEMO ONLY: made-up data for the Build Smart capstone project.")
            super().showPage()
        super().save()


class Report:
    """Draws one report page after page, the way the app's PDF flows."""

    def __init__(self, c: NumberedCanvas, report: dict):
        self.c, self.r = c, report

    def text(self, x, y_top, value, font="Helvetica", size=11, color=INK, spacing=0.0):
        """y_top: the distance from the top of the page to the baseline."""
        t = self.c.beginText()
        t.setFont(font, size)
        t.setCharSpace(spacing)
        t.setFillColor(color)
        t.setTextOrigin(x, PAGE_H - y_top)
        t.textOut(value)
        self.c.drawText(t)
        return stringWidth(value, font, size) + spacing * len(value)

    def box(self, y_top, height, fill=colors.white, stroke=LIGHT, radius=6.0):
        self.c.setFillColor(fill)
        self.c.setStrokeColor(stroke or fill)
        self.c.setLineWidth(1)
        self.c.roundRect(LEFT, PAGE_H - y_top - height, WIDTH, height, radius, stroke=1 if stroke else 0, fill=1)

    def heading(self, y_top, title):
        """A section title with the blue line under it, like "WORK COMPLETED"."""
        width = self.text(LEFT, y_top + 9.7, title, size=14, spacing=0.45)
        self.c.setFillColor(BLUE)
        self.c.rect(LEFT, PAGE_H - (y_top + 21.7), width + 2, 1.6, stroke=0, fill=1)

    def new_page(self, first=False):
        if not first:
            self.c.showPage()
        c = self.c
        c.saveState()                               # DEMO ONLY, light enough to read through
        c.setFillColor(RED)
        c.setFillAlpha(0.06)
        c.setFont("Helvetica-Bold", 78)
        c.translate(PAGE_W / 2, PAGE_H / 2)
        c.rotate(42)
        c.drawCentredString(0, -26, "DEMO ONLY")
        c.restoreState()
        c.setFillColor(BAND)                        # the title band, on every page
        c.rect(LEFT, PAGE_H - 119.5, WIDTH, 79.5, stroke=0, fill=1)
        self.text(56, 77.4, "SITE INSPECTION REPORT", size=18, color=colors.white, spacing=0.72)
        self.text(56, 96.6, self.r["report_type"].upper(), size=12, color=SUBTITLE, spacing=0.3)
        c.setFillColor(BLUE)
        c.roundRect(454.3, PAGE_H - 92.5, 84, 25.5, 12.75, stroke=0, fill=1)
        label_width = stringWidth("COMPLETED", "Helvetica", 9) + 0.5 * 9
        self.text(454.3 + (84 - label_width) / 2, 83.1, "COMPLETED", size=9, color=colors.white, spacing=0.5)

    def fits(self, y_top, height) -> bool:
        return y_top + height <= PAGE_H - BOTTOM

    def report_information(self, y):
        self.box(y, 99, fill=LIGHT, stroke=None, radius=10)
        self.text(60, y + 33.1, "REPORT INFORMATION", size=14, spacing=0.45)
        self.text(60, y + 60.6, "REPORT TYPE", size=9, color=GREY, spacing=0.4)
        self.text(60, y + 77.0, self.r["report_type"])
        return y + 99

    def inspection_details(self, y):
        self.box(y, 100.5, radius=10)
        self.text(60, y + 33.9, "INSPECTION DETAILS", size=14, spacing=0.45)
        self.text(60, y + 61.4, "INSPECTION DATE", size=9, color=GREY, spacing=0.4)
        self.text(307.6, y + 61.4, "REPORT ID", size=9, color=GREY, spacing=0.4)
        self.text(60, y + 77.7, self.r["inspection_date"])
        self.text(307.6, y + 77.7, self.r["report_id"])
        return y + 100.5

    def text_section(self, y, title, value):
        """A heading and a white box with the text in it."""
        lines = wrap(value, 11, WIDTH - 32)
        height = 32 + 14.1 * len(lines)
        if not self.fits(y, 31.9 + height):
            self.new_page()
            y = TOP
        self.heading(y, title)
        self.box(y + 31.9, height)
        for n, line in enumerate(lines):
            self.text(56, y + 59.0 + 14.1 * n, line, color=GREY)
        return y + 31.9 + height

    def photos(self, y, files: list):
        """Site Photographs: two per row, each 16:9 and cropped to fill, "Photo n" above it."""
        count = int(self.r.get("photos") or 0)
        if not self.fits(y, 40 + (19.1 + PHOTO_H if count else 16)):   # the heading never stands alone on a page
            self.new_page()
            y = TOP
        self.heading(y, "SITE PHOTOGRAPHS")
        y += 40
        if not count:
            self.text(LEFT, y + 12, "No photographs were added to this report.", color=GREY)
            return
        for n in range(count):
            if n % 2 == 0 and not self.fits(y, 19.1 + PHOTO_H):
                self.new_page()                     # the app starts a new page when a row does not fit
                y = 119.5
            x = LEFT if n % 2 == 0 else LEFT + PHOTO_W + 20
            self.text(x, y + 10.7, f"Photo {n + 1}", color=GREY)
            top = y + 19.1
            photo = files[n] if n < len(files) else None
            if photo is not None:
                self.c.drawImage(ImageReader(cover(photo)), x, PAGE_H - top - PHOTO_H, PHOTO_W, PHOTO_H)
            else:
                self.c.setFillColor(colors.HexColor("#F3F5F8"))
                self.c.setStrokeColor(LIGHT)
                self.c.rect(x, PAGE_H - top - PHOTO_H, PHOTO_W, PHOTO_H, stroke=1, fill=1)
                for k, line in enumerate(["Photo kept in the Build Smart app", "(not in this demo copy)"]):
                    w = stringWidth(line, "Helvetica", 9.5)
                    self.text(x + (PHOTO_W - w) / 2, top + PHOTO_H / 2 - 2 + 13 * k, line, size=9.5, color=GREY)
            if n % 2 == 1:
                y = top + PHOTO_H + 14


def make(report: dict, photo_files: list | None = None) -> bytes:
    """
    The report PDF as bytes. report: a site_visit_reports.csv row. photo_files: the photos
    (paths or bytes), in order; a photo without a file gets an empty frame.
    """
    out = BytesIO()
    c = NumberedCanvas(out, pagesize=A4)
    c.setTitle(f"Site Inspection Report {report['report_id']} (DEMO ONLY)")
    c.setAuthor("Build Smart capstone (made-up demo data)")
    c.setSubject("Site visit report in the Build Smart format")
    c.setCreator("Build Smart architect page (report_pdf.py)")
    # The keywords let the tests check the PDF against the data without a PDF library.
    c.setKeywords(", ".join(["DEMO ONLY", f"report {report['report_id']}", f"visit {report['visit_id']}",
                             f"work completed {report['completed_work_pct']}%"]
                            # version 9: the date too, so a demo PDF made again shows the moved date
                            + ([f"inspection {report['inspection_date']}"] if report.get("inspection_date") else [])))
    doc = Report(c, report)
    doc.new_page(first=True)
    y = doc.report_information(TOP)
    y = doc.inspection_details(y + 24.5)
    y = doc.text_section(y + 36.0, "WORK COMPLETED", f"{report['completed_work_pct']}% of the work is done")
    y = doc.text_section(y + 36.0, "OBSERVATIONS & NOTES", report["observations"])
    if report.get("next_steps"):   # 30 December 2026: a report also says what comes now, when the architect wrote it
        y = doc.text_section(y + 36.0, "WHAT TO DO NEXT", report["next_steps"])
    doc.photos(y + 40.3, list(photo_files or []))
    c.showPage()
    c.save()
    return out.getvalue()


def main():
    """Make the demo reports R001 and R002 from demo_data. They have no photo files: empty frames."""
    here = Path(__file__).parent
    for row in csv.DictReader(open(here / "demo_data" / "site_visit_reports.csv", encoding="utf-8")):
        files = [here / f for f in (row.get("photo_files") or "").split(";") if f.strip()]
        safe_files.write_bytes(here / row["pdf_file"], make(row, [f for f in files if f.exists()]))  # phase 5
        print("made", row["pdf_file"])


if __name__ == "__main__":
    import console
    console.utf8_output()   # phase 5: emoji and Urdu also through a pipe on Windows
    main()
