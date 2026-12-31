# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Checks an architect's PDF and makes the copy that homeowners see (25 December 2026). pypdfium2 and Pillow, no Gemini: nothing
of the file leaves this computer.

  prepare(data) -> {"ok": True, "pdf": bytes, "pages": 23, "covered": [2], "picture_pages": [5], "seal": ...}
                or {"ok": False, "why": "too_big" | "not_pdf" | "password" | "pages" | "broken"}   (WHY has the sentences)

The copy holds only what a page shows: no scripts, no attached files, no links, no hidden program data. A page whose text shows
a phone number, an email, a web address, a date of birth or an ID number becomes a picture with that line painted over, so
nothing stays under the paint. A page the app cannot read (a picture) is named in picture_pages: the architect must look at it.
The seal says that these bytes came out of this check: portfolio_store.use_pdf saves nothing without it.
"""
import hashlib
import hmac
import io
import re
import secrets
import threading

import pypdfium2 as pdfium
import pypdfium2.raw as raw
from PIL import Image, ImageDraw, ImageFont

import guard_rails

MAX_MB, MAX_PAGES, LONG_SIDE = 30, 100, 3000   # MB as the upload box counts them: 1024 x 1024
LABEL = "Private details hidden by Build Smart"
WHY = {"too_big": f"This file is bigger than {MAX_MB} MB. Export a smaller PDF and try again.",
       "not_pdf": "This file is not a PDF.",
       "password": "This PDF has a password. Save it without a password and try again.",
       "pages": f"A portfolio can have 1 to {MAX_PAGES} pages.",
       "broken": "This PDF cannot be opened. Export it again and try once more."}
EMAIL_RE = re.compile(r"[\w.+-]+ ?@ ?[\w-]+(?: ?\. ?\w{2,})+")
WEB_RE = re.compile(r"\b(?:https?://|www\.)\S+|\b(?:linkedin|behance|instagram|facebook|issuu)\.\w+/\S+", re.IGNORECASE)
PRIVATE = [EMAIL_RE, WEB_RE,
           re.compile(r"[\w.+-]*(?:gmail|hotmail|yahoo|outlook|icloud) ?\. ?com", re.IGNORECASE),   # an email whose @ was read wrongly
           re.compile(r"\bd\. ?o\. ?b\b[^\r\n]{0,30}|\bdate of birth\b[^\r\n]{0,30}", re.IGNORECASE),
           re.compile(r"(?<![\d.])(?:(?:\+ ?|00)\d{1,3}[ ().-]{0,3}\d{2,4}|\(?0\d{2,3}\)?)[ .-]{0,2}\d{3,4}[ .-]?\d{3,5}(?!\d)"),
           re.compile(r"\b[A-Z]{2}\d{7}\b"),   # a passport
           # the chat's own patterns for phone and ID numbers
           guard_rails.CNIC_RE, guard_rails.THIRTEEN_RE, guard_rails.MOBILE_RE, guard_rails.LANDLINE_RE, guard_rails.INTERNATIONAL_RE]

_one_at_a_time = threading.RLock()   # PDFium is not safe for two threads at once
_key = secrets.token_bytes(32)       # new at every start: a copy kept in a browser session is then checked again


def _seal(pdf: bytes, pages: int) -> str:
    return hmac.new(_key, hashlib.sha256(pdf).digest() + str(pages).encode(), hashlib.sha256).hexdigest()


def went_through(found) -> bool:
    """True only for an ok answer of prepare(), unchanged."""
    return (isinstance(found, dict) and found.get("ok") is True and isinstance(found.get("pdf"), bytes)
            and hmac.compare_digest(str(found.get("seal", "")), _seal(found["pdf"], found.get("pages"))))


def _text(text_page) -> str:
    """The page's text with one character for each place in the PDF, so a hit is painted where it stands."""
    text = text_page.get_text_range()
    if len(text) != text_page.count_chars():
        codes = (raw.FPDFText_GetUnicode(text_page, i) for i in range(text_page.count_chars()))
        text = "".join(chr(c) if c and c < 0xD800 or 0xDFFF < c < 0x10000 else " " for c in codes)
    return text.translate(guard_rails.DIGITS)   # Urdu digits are read too


def private_boxes(page) -> list:
    """The places (left, bottom, right, top) of private details in the page's own text."""
    text_page = page.get_textpage()
    text, boxes = _text(text_page), []
    for rule in PRIVATE:
        for hit in rule.finditer(text):
            for i in range(text_page.count_rects(hit.start(), hit.end() - hit.start())):
                boxes.append(text_page.get_rect(i))
    text_page.close()
    return boxes


def is_scan(page) -> bool:
    """True when one picture fills most of the page: its text, if any, was added by a scanner and can sit a bit off."""
    width, height = page.get_size()
    for item in page.get_objects(filter=[raw.FPDF_PAGEOBJ_IMAGE], max_depth=2):
        left, bottom, right, top = item.get_bounds()
        if (right - left) * (top - bottom) > 0.6 * width * height:
            return True
    return False


def _unreadable(page) -> bool:
    """A page that shows something, but has no text the app can search: a scan, or letters turned into drawings."""
    text_page = page.get_textpage()
    words = len(text_page.get_text_range().split())
    text_page.close()
    if words >= 5:
        return False
    return is_scan(page) or (words == 0 and raw.FPDFPage_CountObjects(page) > 0)


def painted(page, boxes) -> bytes:
    """The page as a JPEG with every box painted over in the colour around it."""
    width, height = page.get_size()
    bitmap = page.render(scale=min(LONG_SIDE / max(width, height), 300 / 72))
    place, image, scan = bitmap.get_posconv(page), bitmap.to_pil().convert("RGB"), is_scan(page)
    draw, labels = ImageDraw.Draw(image), []
    for left, bottom, right, top in boxes:
        (x0, y0), (x1, y1) = place.to_bitmap(left, top), place.to_bitmap(right, bottom)
        x0, x1, y0, y1 = min(x0, x1), max(x0, x1), min(y0, y1), max(y0, y1)
        up = max(6, (y1 - y0) if scan else (y1 - y0) // 4)
        side = max(6, 4 * (y1 - y0) if scan else (y1 - y0) // 3)
        x0, y0, x1, y1 = max(0, x0 - 6), max(0, y0 - up), min(image.width - 1, x1 + side), min(image.height - 1, y1 + up)
        if x1 <= x0 or y1 <= y0:
            continue   # outside the page: not in the picture at all
        edge = [image.getpixel((x, y)) for x in range(x0, x1, 3) for y in (y0, y1)] or [(255, 255, 255)]
        colour = tuple(sorted(c[i] for c in edge)[len(edge) // 2] for i in range(3))
        draw.rectangle((x0, y0, x1, y1), fill=colour)
        labels.append((x0, y0, x1, y1, colour))
    if labels:   # one label, in the biggest box
        x0, y0, x1, y1, colour = max(labels, key=lambda b: (b[2] - b[0]) * (b[3] - b[1]))
        size = int(min((y1 - y0) * 0.5, 1.6 * (x1 - x0) / len(LABEL)))
        if size >= 8:
            ink = (90, 90, 90) if sum(colour) > 420 else (205, 205, 205)
            draw.text((x0 + 6, (y0 + y1) / 2), LABEL, font=ImageFont.load_default(size), fill=ink, anchor="lm")
    out = io.BytesIO()
    image.save(out, "JPEG", quality=88)
    return out.getvalue()


def _add_picture(copy, page, boxes) -> None:
    """A page with private details is never copied, only its painted picture."""
    width, height = page.get_size()
    new = copy.new_page(width, height)
    picture = pdfium.PdfImage.new(copy)
    picture.load_jpeg(io.BytesIO(painted(page, boxes)), inline=True)
    picture.set_matrix(pdfium.PdfMatrix().scale(width, height))
    new.insert_obj(picture)
    new.gen_content()
    new.close()


def _add_pages(copy, source, numbers: list, size: tuple) -> None:
    """
    Pages of one size, each drawn on a new empty page. A plain import takes a page's scripts (/AA) and hidden program data
    along; drawing two on a sheet does not. So every page is drawn beside an empty one and the empty half is cut off. All
    pages go in one call, so a picture used on many pages is still stored once.
    """
    width, height = size
    part = pdfium.PdfDocument.new()
    part.import_pages(source, numbers)
    for n in range(len(numbers)):
        part.new_page(width, height, index=2 * n + 1).close()
    sheets = pdfium.PdfDocument(raw.FPDF_ImportNPagesToOne(part, 2 * width, height, 2, 1))
    for page in sheets:
        page.set_mediabox(0, 0, width, height)
        page.set_cropbox(0, 0, width, height)
        page.close()
    copy.import_pages(sheets)
    sheets.close()
    part.close()


def prepare(data: bytes) -> dict:
    if len(data) > MAX_MB * 1024 * 1024:
        return {"ok": False, "why": "too_big"}
    if b"%PDF-" not in data[:1024]:
        return {"ok": False, "why": "not_pdf"}
    with _one_at_a_time:
        return _prepare(data)


def _prepare(data: bytes) -> dict:
    try:
        source = pdfium.PdfDocument(data)
    except pdfium.PdfiumError as problem:
        return {"ok": False, "why": "password" if "password" in str(problem).lower() else "broken"}
    try:
        pages = len(source)
        if not 1 <= pages <= MAX_PAGES:
            return {"ok": False, "why": "pages", "pages": pages}
        boxes, picture_pages, sizes = {}, [], []
        for number in range(pages):
            page = source[number]
            while raw.FPDFPage_GetAnnotCount(page) > 0 and raw.FPDFPage_RemoveAnnot(page, 0):
                pass   # links, buttons and attached files go before anything is copied
            sizes.append(page.get_size())
            found = private_boxes(page)
            if found:
                boxes[number] = found
            if _unreadable(page):
                picture_pages.append(number + 1)
            page.close()
        copy, number = pdfium.PdfDocument.new(), 0
        while number < pages:
            if number in boxes:
                page = source[number]
                _add_picture(copy, page, boxes[number])
                page.close()
                number += 1
                continue
            run = [number]
            while (run[-1] + 1 < pages and run[-1] + 1 not in boxes
                   and all(abs(a - b) < 0.01 for a, b in zip(sizes[run[-1] + 1], sizes[number]))):
                run.append(run[-1] + 1)
            _add_pages(copy, source, run, sizes[number])
            number = run[-1] + 1
        out = io.BytesIO()
        copy.save(out)
        pdf = out.getvalue()
        if len(copy) != pages or any(mark in pdf for mark in (b"/JavaScript", b"/EmbeddedFile")):
            return {"ok": False, "why": "broken"}   # never expected: better no file than one with a script
        copy.close()
        source.close()
    except Exception:   # whatever a strange file does to PDFium or Pillow, the architect gets a plain sentence
        return {"ok": False, "why": "broken"}
    return {"ok": True, "pdf": pdf, "pages": pages, "covered": [n + 1 for n in sorted(boxes)], "picture_pages": picture_pages,
            "seal": _seal(pdf, pages)}
