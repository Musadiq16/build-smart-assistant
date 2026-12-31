# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Build Smart: the architect and owner agreement as a PDF, made from the Build Smart template.

The architect page of the screen uses it when an architect sends an agreement without an
own PDF (architect.send_agreement). The format follows the PCATP "Architectural Consultancy
Agreement" (Pakistan Council of Architects and Town Planners, January 2010), simplified for
houses and small buildings: the same format as the demo agreements A001 to A003 and the blank
template in agreements/. Built-in PDF fonts only, so it works the same on every computer.
Every page says DEMO ONLY: made-up data, not a real contract and not legal advice.
"""
from datetime import datetime
from io import BytesIO

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas
from reportlab.platypus import (BaseDocTemplate, CondPageBreak, Frame, KeepTogether, PageTemplate,
                                Paragraph, Spacer, Table, TableStyle)

import markup   # phase 5, part 3: stored text is never read as markup (only the standard library)

INK = colors.HexColor("#1B1B1B")
NAVY = colors.HexColor("#1F3A5F")
GREY = colors.HexColor("#5F6670")
RULE = colors.HexColor("#B8BEC6")
TINT = colors.HexColor("#EEF2F6")
RED = colors.HexColor("#B3261E")

PAGE_W, PAGE_H = A4
MARGIN = 20 * mm
WIDTH = PAGE_W - 2 * MARGIN

# ---------- styles ----------
BODY = ParagraphStyle("body", fontName="Times-Roman", fontSize=10.5, leading=14.6, textColor=INK,
                      alignment=TA_JUSTIFY, spaceAfter=3.5)
CLAUSE = ParagraphStyle("clause", parent=BODY, leftIndent=25, bulletIndent=0,
                        bulletFontName="Times-Bold", bulletFontSize=10.5)
CLAUSE_LEFT = ParagraphStyle("clauseleft", parent=CLAUSE, alignment=TA_LEFT)
ITEM = ParagraphStyle("item", parent=BODY, leftIndent=47, bulletIndent=25, bulletFontName="Times-Roman")
STAGE = ParagraphStyle("stage", parent=BODY, leftIndent=50, bulletIndent=0,
                       bulletFontName="Times-Bold", bulletFontSize=10.5)
NOTE = ParagraphStyle("note", parent=BODY, fontName="Times-Italic", fontSize=9.6, leading=13,
                      textColor=GREY, alignment=TA_LEFT)
H1 = ParagraphStyle("h1", fontName="Helvetica-Bold", fontSize=10.6, leading=14, textColor=NAVY,
                    spaceBefore=11, spaceAfter=4.5, keepWithNext=1)
TITLE = ParagraphStyle("title", fontName="Times-Bold", fontSize=19, leading=23, textColor=INK,
                       alignment=TA_CENTER, spaceAfter=3)
SUBTITLE = ParagraphStyle("subtitle", fontName="Times-Italic", fontSize=11.5, leading=15,
                          textColor=INK, alignment=TA_CENTER, spaceAfter=7)
CENTER = ParagraphStyle("center", parent=BODY, alignment=TA_CENTER, fontSize=10, leading=13.5,
                        spaceAfter=2)
SMALL_CENTER = ParagraphStyle("smallcenter", parent=CENTER, fontName="Times-Italic", fontSize=9.4,
                              textColor=GREY)
CELL = ParagraphStyle("cell", fontName="Times-Roman", fontSize=9.8, leading=13, textColor=INK)
CELL_R = ParagraphStyle("cellr", parent=CELL, alignment=2)
LABEL = ParagraphStyle("label", fontName="Helvetica-Bold", fontSize=8.6, leading=11.5, textColor=NAVY)
HEAD = ParagraphStyle("head", fontName="Helvetica-Bold", fontSize=8.6, leading=11.5, textColor=colors.white)
HEAD_R = ParagraphStyle("headr", parent=HEAD, alignment=2)
SIGN = ParagraphStyle("sign", fontName="Times-Roman", fontSize=10.2, leading=19, textColor=INK)

BLANK = "_" * 22
BOX = "[&nbsp;&nbsp;]"


def money(n: int) -> str:
    return f"{n:,}"


def rupees_in_words(n: int) -> str:
    """Pakistani style: 1,850,000 -> 'Rupees Eighteen Lakh Fifty Thousand Only'."""
    ones = ("zero one two three four five six seven eight nine ten eleven twelve thirteen "
            "fourteen fifteen sixteen seventeen eighteen nineteen").split()
    tens = "zero ten twenty thirty forty fifty sixty seventy eighty ninety".split()

    def two(x):
        if x < 20:
            return ones[x]
        return tens[x // 10] + ("" if x % 10 == 0 else " " + ones[x % 10])

    def three(x):
        h, r = divmod(x, 100)
        out = [ones[h] + " hundred"] if h else []
        if r:
            out.append(two(r))
        return " ".join(out)

    parts = []
    crore, rest = divmod(n, 10_000_000)
    lakh, rest = divmod(rest, 100_000)
    thousand, rest = divmod(rest, 1000)
    if crore:
        parts.append(two(crore) + " crore")
    if lakh:
        parts.append(two(lakh) + " lakh")
    if thousand:
        parts.append(two(thousand) + " thousand")
    if rest:
        parts.append(three(rest))
    return "Rupees " + " ".join(parts).title() + " Only"


def long_date(text: str) -> str:
    return datetime.strptime(text[:10], "%Y-%m-%d").strftime("%d %B %Y").lstrip("0")


# ---------- what differs between kinds of building ----------
STAGES = {
    "new": [
        ("Concept design", "Visit the site, study the brief, the plot and the building byelaws, and "
         "prepare one or two concept layout options."),
        ("Preliminary design", "Develop the chosen option into floor plans, elevations and sections, "
         "with 3D views of the front elevation and an estimate of the construction cost."),
        ("Approval drawings", "Prepare the drawings and forms needed for building plan approval by "
         "{authority}{approval_extra}; submit them with the Owner; and answer the authority's comments."),
        ("Working drawings", "Architectural working drawings and details, structural drawings, electrical "
         "and plumbing drawings, a door and window schedule, and a bill of quantities (BOQ). The "
         "structural, electrical and plumbing drawings are made by engineers the Architect engages, and "
         "their fees are included in the Architect's fee."),
        ("Contractor selection", "Help the Owner get and compare quotations from contractors, and advise "
         "on the agreement with the chosen contractor."),
        ("Construction stage", "Periodic site visits at the key stages of work listed in Appendix A; check "
         "that the work follows the drawings; answer the contractor's questions on the drawings; and check "
         "the contractor's bills before the Owner pays them."),
        ("Completion", "Final inspection with the Owner, a list of defects for the contractor to correct "
         "(snag list), as-built drawings, and the completion report needed for the completion certificate "
         "from {authority_short}."),
    ],
    "renovation": [
        ("Survey and concept layout", "Visit the house, measure the floor to be renovated and record the "
         "existing walls, doors, windows and services, then prepare one or two new layout options."),
        ("Interior design", "Final layout with 3D views of the main spaces, and a schedule of materials, "
         "finishes, colours and lighting, with a cost estimate."),
        ("Working drawings and BOQ", "Demolition and new wall plan, floor and ceiling plans, electrical and "
         "lighting layout, plumbing changes, kitchen and bathroom details, and a bill of quantities (BOQ). "
         "If the work needs approval or a no objection certificate (NOC) from {authority_short}, the "
         "Architect prepares the drawings for it. If a wall to be removed is load bearing, the Architect "
         "will tell the Owner in writing, and a structural engineer must check it first."),
        ("Contractor selection", "Help the Owner get and compare quotations from contractors, and advise "
         "on the agreement with the chosen contractor."),
        ("Works stage", "Periodic site visits at the key stages listed in Appendix A; check that the work "
         "follows the drawings and the approved materials; and check the contractor's bills before the "
         "Owner pays them."),
        ("Completion", "Final inspection with the Owner, a snag list for the contractor, and handover of the "
         "final drawings."),
    ],
}

OUTPUTS = {
    "new": ["1 or 2 layout options", "Plans, elevations, sections, 3D front view, cost estimate",
            "Drawings and forms submitted to {authority_short}",
            "Architectural, structural, electrical and plumbing drawings, BOQ",
            "Comparison of quotations", "Site visits and reports in Build Smart",
            "Snag list, as-built drawings, completion report"],
    "renovation": ["Measured drawings and 1 or 2 layout options",
                   "Final layout, 3D views, materials and lighting", "Drawings for the contractor and BOQ",
                   "Comparison of quotations", "Site visits and reports in Build Smart",
                   "Snag list and final drawings"],
}

PAYMENTS = {   # (when the payment is due, percent of the fee); the PCATP form leaves these to the Parties
    "new": [("On signing (advance)", 10), ("Stage 1 approved: concept design", 10),
            ("Stage 2 approved: preliminary design", 10), ("Stage 3 done: approval drawings submitted", 10),
            ("Stage 4 done: working drawings issued", 20), ("Stage 5 done: contractor selected", 5),
            ("Stage 6: construction stage, billed in parts as the work reaches the key stages", 25),
            ("Stage 7 done: completion", 10)],
    "renovation": [("On signing (advance)", 10), ("Stage 1 approved: survey and concept layout", 15),
                   ("Stage 2 approved: interior design", 20), ("Stage 3 done: working drawings and BOQ", 25),
                   ("Stage 4 done: contractor selected", 5),
                   ("Stage 5: works stage, billed in parts during the works", 15),
                   ("Stage 6 done: completion", 10)],
}

# ---------- page furniture: header, footer, watermark, page numbers ----------
def make_canvas(doc_id: str, mark: str, footer_text: str):
    class AgreementCanvas(canvas.Canvas):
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
            page = self._pageNumber
            self.saveState()
            # watermark, light enough to read through
            self.setFillColor(RED)
            self.setFillAlpha(0.065)
            self.setFont("Helvetica-Bold", 84)
            self.translate(PAGE_W / 2, PAGE_H / 2)
            self.rotate(42)
            self.drawCentredString(0, -28, mark)
            self.restoreState()

            self.saveState()
            # header
            y = PAGE_H - 13 * mm
            self.setFont("Helvetica-Bold", 7.6)
            self.setFillColor(GREY)
            self.drawString(MARGIN, y, f"ARCHITECTURAL CONSULTANCY AGREEMENT  |  {doc_id}")
            self.setFillColor(RED)
            self.setFont("Helvetica-Bold", 8.2)
            w = self.stringWidth(mark, "Helvetica-Bold", 8.2)
            self.setStrokeColor(RED)
            self.setLineWidth(0.8)
            self.rect(PAGE_W - MARGIN - w - 8, y - 2.6, w + 8, 10.8, stroke=1, fill=0)
            self.drawString(PAGE_W - MARGIN - w - 4, y, mark)
            self.setStrokeColor(RULE)
            self.setLineWidth(0.5)
            self.line(MARGIN, y - 5.5, PAGE_W - MARGIN, y - 5.5)
            # footer
            fy = 15 * mm
            self.line(MARGIN, fy + 8.5, PAGE_W - MARGIN, fy + 8.5)
            self.setFont("Times-Roman", 8.6)
            self.setFillColor(INK)
            self.drawString(MARGIN, fy, "Initials:   Owner ____________      Architect ____________")
            self.drawRightString(PAGE_W - MARGIN, fy, f"Page {page} of {total}")
            self.setFont("Helvetica", 7.2)
            self.setFillColor(RED)
            self.drawCentredString(PAGE_W / 2, fy - 10.5, footer_text)
            self.restoreState()

    return AgreementCanvas


# ---------- building blocks ----------
def heading(number, title, source):
    ref = f'<font name="Helvetica" size="7.8" color="#5F6670">   ({source})</font>' if source else ""
    prefix = f"{number}.&nbsp;&nbsp;" if number else ""
    return Paragraph(f"{prefix}{title.upper()}{ref}", H1)


def clause(number, text):
    return Paragraph(text, CLAUSE, bulletText=number)


def item(letter, text):
    return Paragraph(text, ITEM, bulletText=f"({letter})")


def grid(rows, widths, head=True, zebra=False, bold_last=False):
    t = Table(rows, colWidths=widths, repeatRows=1 if head else 0)
    style = [("VALIGN", (0, 0), (-1, -1), "TOP"),
             ("BOX", (0, 0), (-1, -1), 0.6, RULE),
             ("INNERGRID", (0, 0), (-1, -1), 0.4, RULE),
             ("LEFTPADDING", (0, 0), (-1, -1), 5), ("RIGHTPADDING", (0, 0), (-1, -1), 5),
             ("TOPPADDING", (0, 0), (-1, -1), 3.6), ("BOTTOMPADDING", (0, 0), (-1, -1), 4.2)]
    if head:
        style.append(("BACKGROUND", (0, 0), (-1, 0), NAVY))
    if zebra:
        for r in range(2 if head else 1, len(rows), 2):
            style.append(("BACKGROUND", (0, r), (-1, r), TINT))
    if bold_last:
        style.append(("BACKGROUND", (0, len(rows) - 1), (-1, len(rows) - 1), TINT))
        style.append(("LINEABOVE", (0, len(rows) - 1), (-1, len(rows) - 1), 0.9, NAVY))
    t.setStyle(TableStyle(style))
    return t


def p(text, style=CELL):
    return Paragraph(text, style)


# ---------- the agreement ----------
def story_for(a: dict | None, cfg: dict | None, hire_id: str = ""):
    """a = the agreement row (None for the blank template); cfg = config_for(...) (None for the template)."""
    template = a is None
    kind = "new" if template else cfg["kind"]
    fill = (lambda value: value) if not template else (lambda value: BLANK)
    city = "________________" if template else cfg["city"]
    authority = ("________________ (for example the PDA in Peshawar, the CDA in Islamabad, or the TMA in "
                 "other districts of Khyber Pakhtunkhwa)") if template else cfg["authority"]
    authority_short = "the approving authority" if template else cfg["authority_short"]
    visits = "____" if template else str(cfg["visits"])
    timeline = "____ months" if template else a["timeline"]
    story = []

    # stamp paper note
    story.append(Table([[p("<i>For real use: print on non-judicial stamp paper of the value required by the "
                           "Stamp Act, 1899 as it applies in the province, have both Parties initial every page, "
                           "and have a lawyer check it.</i>", NOTE)]],
                       colWidths=[WIDTH], style=[("BOX", (0, 0), (-1, -1), 0.5, RULE),
                                                 ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F7F8FA")),
                                                 ("LEFTPADDING", (0, 0), (-1, -1), 7),
                                                 ("TOPPADDING", (0, 0), (-1, -1), 4),
                                                 ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))
    story.append(Spacer(1, 10))
    story.append(Paragraph("ARCHITECTURAL CONSULTANCY AGREEMENT", TITLE))
    story.append(Paragraph("between the Owner and the Architect", SUBTITLE))
    if template:
        story.append(Paragraph("Agreement No. ____________&nbsp;&nbsp;&nbsp;|&nbsp;&nbsp;&nbsp;"
                               "Build Smart hire request ____________", CENTER))
    else:
        story.append(Paragraph(f"Agreement No. <b>{a['agreement_id']}</b>&nbsp;&nbsp;&nbsp;|&nbsp;&nbsp;&nbsp;"
                               f"Build Smart hire request <b>{hire_id}</b>", CENTER))
    story.append(Paragraph("Format based on the PCATP Architectural Consultancy Agreement (January 2010), "
                           "simplified for houses and small buildings", SMALL_CENTER))
    story.append(Spacer(1, 9))

    if template:
        intro = ("This Agreement is between the Owner and the Architect named below (together, the "
                 "“Parties”). The Architect prepared it on ____________ and sent it to the Owner "
                 "through the Build Smart app. It takes effect on the date the Owner accepts it in the app "
                 "(the “Effective Date”).")
    else:
        intro = ("This Agreement is between the Owner and the Architect named below (together, the "
                 f"“Parties”). The Architect prepared it on {long_date(a['sent_at'])} and sent it to "
                 "the Owner through the Build Smart app. It takes effect on the date the Owner accepts it in "
                 "the app (the “Effective Date”).")
    story.append(Paragraph(intro, BODY))
    story.append(Spacer(1, 5))

    owner = "" if template else a["homeowner_name"]
    architect = "" if template else a["architect"]
    licence = BLANK if template else "DEMO (not a real number)"
    parties = [[p("THE OWNER (the Client)", HEAD), p("THE ARCHITECT", HEAD)],
               [p(f"Name: <b>{owner or BLANK}</b>"), p(f"Name: <b>{architect or BLANK}</b>")],
               [p(f"CNIC No.: {BLANK}"), p(f"PCATP licence No.: {licence}")],
               [p(f"Address: {BLANK}"), p(f"Office address: {BLANK}")],
               [p("Contact: by email (address kept in Build Smart)"),
                p("Contact: by email (address kept in Build Smart)")]]
    story.append(grid(parties, [WIDTH / 2, WIDTH / 2]))
    story.append(Spacer(1, 9))

    # key terms
    if template:
        fee_text = f"PKR {BLANK} (Rupees {BLANK} Only), lump sum"
        building = (f"{BOX} New house&nbsp;&nbsp; {BOX} Renovation or interior&nbsp;&nbsp; "
                    f"{BOX} Commercial (shops, offices)&nbsp;&nbsp; {BOX} Other: ________")
        records = "Hire request ________. Agreement ________, sent on ________"
        services = BLANK + BLANK
        project = BLANK + BLANK
        location = BLANK + BLANK
    else:
        fee = int(a["final_cost_pkr"])
        fee_text = f"<b>PKR {money(fee)}</b> ({rupees_in_words(fee)}), lump sum"
        building = cfg["building"]
        records = (f"Hire request {hire_id}. Agreement {a['agreement_id']}, sent on "
                   f"{long_date(a['sent_at'])}")
        services = a["note"]
        project = a["project_title"]
        location = cfg["location"]
    terms = [("Project", project), ("Location", location), ("Building type", building),
             ("Services (note in Build Smart)", services),
             ("Agreed fee (final cost)", fee_text),
             ("Time for the services", f"{timeline} from the Effective Date (Appendix A)"),
             ("Site visits included", f"Up to {visits} visits during the works, at no extra fee"),
             ("Payments", "In stages, as set out in Appendix B"),
             ("Approving authority", authority),
             ("Build Smart records", records)]
    rows = [[p("KEY TERMS", HEAD), p("", HEAD)]] + [[p(k.upper(), LABEL), p(v[:1].upper() + v[1:])]
                                                    for k, v in terms]
    key = grid(rows, [WIDTH * 0.30, WIDTH * 0.70])
    key.setStyle(TableStyle([("SPAN", (0, 0), (-1, 0)),
                             ("BACKGROUND", (0, 1), (0, -1), TINT)]))
    story.append(key)

    # 1. project
    story.append(heading(1, "The Project", "PCATP form 3.0"))
    description = ("________________________________ (the building, its size and its location)" if template
                   else cfg["description"])
    brief = "the rooms or spaces needed, the number of floors, the style, and any special needs" if template \
        else cfg["brief"]
    story += [clause("1.1", f"The Owner appoints the Architect for {description} (the “Project”)."),
              clause("1.2", f"The Owner will give the Architect a written brief ({brief}) and an indicative "
                            "construction budget. The Parties will confirm the brief and the budget in writing at "
                            "the end of Stage 1."),
              clause("1.3", "The construction cost (contractor, labour and materials) is paid by the Owner "
                            "directly. It is not part of the Architect's fee."),
              clause("1.4", "Build Smart is the app in which the Parties met and agreed this work. Build Smart "
                            "is not a party to this Agreement.")]

    # 2. architect
    story.append(heading(2, "The Architect", "PCATP form 1.0 and 5.7"))
    story += [clause("2.1", "The Architect confirms that they are registered and licensed by the Pakistan "
                            "Council of Architects and Town Planners (PCATP) to practise architecture under the "
                            "PCATP Ordinance, 1983 (Ordinance IX of 1983)."),
              clause("2.2", "The Architect will perform the services with reasonable skill, care and diligence, "
                            "act as a faithful adviser to the Owner, and design to the building byelaws and "
                            "regulations that apply to the Project."),
              clause("2.3", "The Architect will not take on any work or interest that conflicts with this "
                            "Project without the Owner's written consent.")]

    # 3. scope
    story.append(heading(3, "Scope of basic services", "PCATP form 5.0"))
    story.append(Paragraph("The Architect will provide the services below, stage by stage. The Owner approves "
                           "each stage in writing before the next stage starts. A short written message from "
                           "the Owner to the Architect, such as an email or a text message, is enough.", BODY))
    values = dict(authority=authority, authority_short=authority_short,
                  approval_extra="" if template else cfg["approval_extra"])
    for n, (name, text) in enumerate(STAGES[kind], 1):
        story.append(Paragraph(f"<b>{name}.</b> {text.format(**values)}", STAGE, bulletText=f"Stage {n}"))
    if template:
        story.append(Paragraph("For renovation or interior work, use the stages that apply and strike out the "
                               "others.", NOTE))
    story.append(Spacer(1, 2))
    story.append(Paragraph("Site visits are periodic. They check the general progress and quality of the work "
                           "and are not full time supervision. The contractor remains responsible for "
                           "construction methods, safety on site, and building according to the drawings.", NOTE))

    # 4. visits in Build Smart
    story.append(heading(4, "Site visits and reports in Build Smart", "special terms, PCATP form 15.0"))
    story += [clause("4.1", f"Up to {visits} site visits are included in the fee. More visits are an "
                            "Additional Service (Section 6), except a visit needed to correct the Architect's "
                            "own mistake."),
              clause("4.2", "The Owner requests each visit in the Build Smart app, with a date and a time "
                            "between 9 AM and 6 PM, for 1 to 4 hours. The Architect approves the request or "
                            "suggests another time."),
              clause("4.3", "After each visit, the Architect submits a site visit "
                            "report in Build Smart with the work completed, observations and notes, and site photos. The "
                            "Owner can download every report.")]

    # 5. owner
    documents = ("the ownership documents, the site plan of the plot, and, where needed, a soil "
                 "investigation report and a site survey") if template else cfg["documents"]
    charges = "any NOC, utility connection, soil test or other government charges"
    if not template:
        charges = cfg.get("charges", charges)
    story.append(heading(5, "The Owner's responsibilities", "PCATP form 7.0"))
    story += [clause("5.1", "Give the brief, the budget and decisions on time. The Owner will answer the "
                            "Architect's questions and give approvals within 7 days."),
              clause("5.2", f"Give the Architect copies of {documents}."),
              clause("5.3", "Give the Architect access to the site for visits."),
              clause("5.4", f"Pay the fees of {authority_short} and {charges}."),
              clause("5.5", "Appoint and pay the contractor, and give design instructions to the contractor "
                            "through the Architect, so that the drawings stay the single reference.")]

    # 6. additional services
    extra = ("________________________ (for example interior design, landscape, lift or fire fighting "
             "design)") if template else cfg["extra"]
    story.append(heading(6, "Additional services", "PCATP form 6.0"))
    story.append(Paragraph("These are not included in the fee. The Architect will do them only after the Owner "
                           "agrees in writing to the extra fee and time:", BODY))
    story += [item("a", "changes to a stage the Owner has already approved, or a change in the size, budget or "
                        "use of the building;"),
              item("b", f"more site visits than the {visits} included in Section 4.1;"),
              item("c", f"{extra};"),
              item("d", "new approval drawings needed because the law or the byelaws change after submission;"),
              item("e", "work for the Owner in a dispute, court case or arbitration.")]

    # 7. fee
    story.append(heading(7, "Fee and payments", "PCATP form 14.0"))
    if template:
        fee_clause = (f"The fee for the Basic Services is a lump sum of PKR {BLANK} (Rupees {BLANK} Only). "
                      "This is the final cost agreed in Build Smart. It changes only through a written change "
                      "under Section 6 or 8.")
    else:
        fee_clause = (f"The fee for the Basic Services is a lump sum of <b>PKR {money(fee)}</b> "
                      f"({rupees_in_words(fee)}). This is the final cost agreed in Build Smart. It changes only "
                      "through a written change under Section 6 or 8.")
    story += [Paragraph(fee_clause, CLAUSE_LEFT if template else CLAUSE, bulletText="7.1"),
              clause("7.2", "The Owner pays the fee in stages, as set out in Appendix B. At the end of each "
                            "stage the Architect sends a bill, and the Owner pays it within 7 days."),
              clause("7.3", "Reimbursable expenses are paid at cost, on top of the fee, and only with the "
                            "Owner's prior approval: authority, NOC and approval fees if the Architect pays them "
                            "for the Owner; more than 3 printed sets of drawings; and travel outside "
                            f"{city} if the Owner asks for it."),
              clause("7.4", "The Owner will not hold back any fee that is due, as a penalty or against a "
                            "claim, unless the Architect agrees or a final decision under Section 11 allows it.")]

    # 8. time
    story.append(heading(8, "Time, changes and delays", "PCATP form 10.0"))
    story += [clause("8.1", f"The Architect will complete the services within {timeline} from the Effective "
                            "Date, following the time schedule in Appendix A."),
              clause("8.2", "Any change to the scope, fee or time must be agreed in writing by both Parties. A "
                            "written message, such as an email or a text message, that both Parties confirm is "
                            "enough."),
              clause("8.3", f"If the work is delayed by the Owner (late decisions, late payments or a new "
                            f"brief), by {authority_short}, by the contractor, or by events outside the "
                            "Architect's control, the time is extended by the length of the delay. Extra work "
                            "caused by such a delay is an Additional Service.")]

    # 9. drawings
    story.append(heading(9, "Drawings, copyright and publication", "PCATP form 13.4 and 13.7"))
    story += [clause("9.1", "Once the fees due are paid, the drawings and documents made for this Project belong "
                            "to the Owner for use on this Project. The Architect may keep copies."),
              clause("9.2", "The Architect will not use these drawings for any other client without the Owner's "
                            "written consent."),
              clause("9.3", "The Architect may show photos and drawings of the Project in their portfolio, "
                            "including their Build Smart portfolio, without the Owner's personal details. For "
                            "the first two years after completion, this needs the Owner's approval.")]

    # 10. termination
    story.append(heading(10, "Suspension and termination", "PCATP form 11.0"))
    story += [clause("10.1", "If a bill is not paid within 14 days after it is due, the Architect may stop work "
                             "after giving 7 days' written notice. Work restarts when the payment is made, and "
                             "the time is extended."),
              clause("10.2", "Either Party may end this Agreement with 14 days' written notice if the other "
                             "Party seriously fails to perform it and does not correct the failure within the "
                             "notice period."),
              clause("10.3", "The Owner may end this Agreement at any time with 14 days' written notice."),
              clause("10.4", "If the Owner puts the Project on hold for more than 90 days in total, the "
                             "Architect may end this Agreement with 14 days' written notice."),
              clause("10.5", "If this Agreement ends for any reason other than the Architect's own failure, the "
                             "Owner pays for all work done up to the end date and the approved expenses.")]

    # 11. disputes
    story.append(heading(11, "Disputes", "PCATP form 16.0"))
    story += [clause("11.1", "The Parties will first try in good faith to settle any dispute between "
                             "themselves within 15 days."),
              clause("11.2", "If that fails, they will refer the dispute to a mediator they both agree on. If "
                             "they cannot agree on a mediator, either Party may ask the PCATP to nominate one. A "
                             "settlement binds the Parties only when it is written and signed by both."),
              clause("11.3", "If mediation does not settle the dispute within 30 days, either Party may refer "
                             "it to arbitration by a sole arbitrator agreed by both Parties, under the "
                             "Arbitration Act, 1940 or any law that replaces it. The arbitration will be held in "
                             f"{city}, in English."),
              clause("11.4", "Records kept in Build Smart, such as this Agreement, the consultation and hire "
                             "request records, the decisions of each Party with their dates, and the site visit "
                             "reports, may be used as evidence.")]

    # 12. general
    story.append(heading(12, "General", "PCATP form 2.0, 13.0 and 15.2"))
    story += [clause("12.1", "This Agreement and its appendices are the full agreement between the Parties. It "
                             "can be changed only in writing, signed or confirmed by both Parties."),
              clause("12.2", "Neither Party may transfer this Agreement to another person without the other "
                             "Party's written consent."),
              clause("12.3", "Notices under this Agreement are given in writing, by email (to the address kept in "
                             "Build Smart) or by letter (to the addresses above), and take effect when received. "
                             "Build Smart also records each decision of each Party with its date."),
              clause("12.4", "Bribery, fraud or false statements by either Party allow the other Party to end "
                             "this Agreement at once."),
              clause("12.5", "This Agreement is governed by the laws of Pakistan. Its language is English.")]

    # 13. acceptance
    story.append(heading(13, "Acceptance in Build Smart", "Build Smart terms"))
    story += [clause("13.1", "The Architect sends this Agreement in Build Smart with the final cost and a short "
                             "note. Before accepting, the Owner may discuss the fee and the terms with the "
                             "Architect directly. If anything changes, the Architect sends a revised "
                             "agreement."),
              clause("13.2", "The Owner accepts or rejects this Agreement in Build Smart. Acceptance in the app "
                             "is the Owner's acceptance of these terms, and the Parties may also sign the copy "
                             "below. On acceptance, Build Smart creates the project, so that the Owner can "
                             "request site visits in the app and the Architect can submit site visit reports.")]

    # appendix A
    story.append(CondPageBreak(95 * mm))
    story.append(heading("Appendix A", "Time schedule", "PCATP form 17.1"))
    times = ["________"] * len(STAGES[kind]) if template else cfg["times"]
    rows = [[p("STAGE", HEAD), p("WHAT THE OWNER GETS", HEAD), p("TARGET TIME", HEAD)]]
    for n, ((name, _), out, when) in enumerate(zip(STAGES[kind], OUTPUTS[kind], times), 1):
        rows.append([p(f"<b>{n}.</b> {name}"), p(out.format(authority_short=authority_short)), p(when)])
    story.append(grid(rows, [WIDTH * 0.27, WIDTH * 0.43, WIDTH * 0.30], zebra=True))
    story.append(Spacer(1, 4))
    key_visits = ("________________________________________________" if template else cfg["key_visits"])
    story.append(Paragraph(f"<b>Key stages for the included site visits:</b> {key_visits} "
                           "Stages may overlap where the Owner agrees.", BODY))

    # appendix B
    story.append(CondPageBreak(90 * mm))
    story.append(heading("Appendix B", "Payment schedule", "PCATP form 14.10 and 17.2"))
    rows = [[p("NO.", HEAD), p("PAYMENT IS DUE", HEAD), p("% OF FEE", HEAD_R), p("AMOUNT (PKR)", HEAD_R),
             p("TOTAL PAID", HEAD_R)]]
    paid, total_pct, total_amount = 0, 0, 0
    plan = PAYMENTS[kind]
    for n, (when, pct) in enumerate(plan, 1):
        if template:
            rows.append([p(str(n)), p(when), p("____ %", CELL_R), p("____________", CELL_R),
                         p("____ %", CELL_R)])
            continue
        amount = fee * pct // 100
        if n == len(plan):
            amount = fee - total_amount         # the last payment takes any rounding
        paid += pct
        total_pct += pct
        total_amount += amount
        rows.append([p(str(n)), p(when), p(f"{pct}%", CELL_R), p(money(amount), CELL_R), p(f"{paid}%", CELL_R)])
    if template:
        rows.append([p(""), p("<b>Total</b>"), p("<b>100%</b>", CELL_R), p(f"<b>{BLANK[:12]}</b>", CELL_R),
                     p("", CELL_R)])
    else:
        assert total_pct == 100 and total_amount == fee, (a["agreement_id"], total_pct, total_amount)
        rows.append([p(""), p("<b>Total</b>"), p("<b>100%</b>", CELL_R), p(f"<b>{money(fee)}</b>", CELL_R),
                     p("", CELL_R)])
    story.append(grid(rows, [WIDTH * 0.07, WIDTH * 0.51, WIDTH * 0.12, WIDTH * 0.17, WIDTH * 0.13],
                      zebra=True, bold_last=True))
    story.append(Spacer(1, 4))
    if template:
        story.append(Paragraph("The PCATP form leaves the stage percentages for the Parties to agree. Example "
                               "used in the Build Smart demo agreements for a new building: 10, 10, 10, 10, 20, 5, "
                               "25 and 10 (total 100).", NOTE))
    else:
        story.append(Paragraph("The PCATP form leaves the stage percentages for the Parties to agree. The "
                               "percentages above are the ones agreed for this Project.", NOTE))

    # signatures
    story.append(CondPageBreak(105 * mm))
    story.append(heading("", "Signatures", ""))
    story.append(Paragraph("Signed by the Parties in the presence of the witnesses below.", BODY))
    story.append(Spacer(1, 4))
    line = "_" * 30

    def block(title, name, id_label, id_value):
        return [p(title, HEAD),
                Paragraph(f"Signature: {line}<br/>Name: <b>{name or line}</b><br/>{id_label}: {id_value or line}"
                          f"<br/>Date: {line}", SIGN)]

    sign_rows = [[block("OWNER", owner, "CNIC No.", "")[0], block("ARCHITECT", architect, "", "")[0]],
                 [block("OWNER", owner, "CNIC No.", "")[1],
                  block("ARCHITECT", architect, "PCATP licence No.", "_" * 18 if template else "DEMO")[1]],
                 [p("WITNESS 1", HEAD), p("WITNESS 2", HEAD)],
                 [Paragraph(f"Signature: {line}<br/>Name: {line}<br/>CNIC No.: {line}", SIGN),
                  Paragraph(f"Signature: {line}<br/>Name: {line}<br/>CNIC No.: {line}", SIGN)]]
    signs = Table(sign_rows, colWidths=[WIDTH / 2, WIDTH / 2])
    signs.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.6, RULE),
                               ("INNERGRID", (0, 0), (-1, -1), 0.4, RULE),
                               ("BACKGROUND", (0, 0), (-1, 0), NAVY), ("BACKGROUND", (0, 2), (-1, 2), NAVY),
                               ("VALIGN", (0, 0), (-1, -1), "TOP"),
                               ("LEFTPADDING", (0, 0), (-1, -1), 6), ("TOPPADDING", (0, 0), (-1, -1), 4),
                               ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
    story.append(KeepTogether([signs]))
    story.append(Spacer(1, 10))
    attached = ["Copies of the CNICs of both Parties", "Copy of the Architect's PCATP licence",
                "Ownership documents and site plan of the plot", "The Owner's written brief (Stage 1)"]
    story.append(Paragraph("<b>Documents attached to this Agreement:</b>&nbsp;&nbsp;" +
                           "&nbsp;&nbsp;&nbsp;".join(f"{BOX} {d}" for d in attached), BODY))

    if not template:
        story.append(Spacer(1, 10))
        record = (f"<b>Build Smart record.</b> Agreement ID: {a['agreement_id']}. Hire request: {hire_id}. Sent "
                  f"in Build Smart: {long_date(a['sent_at'])}. Final cost in the app: PKR {money(fee)}. Timeline "
                  f"in the app: {a['timeline']}. The current status (sent, accepted or rejected) is shown in the "
                  "app.")
        story.append(Table([[p(record, NOTE)]], colWidths=[WIDTH],
                           style=[("BOX", (0, 0), (-1, -1), 0.5, RULE),
                                  ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F7F8FA")),
                                  ("LEFTPADDING", (0, 0), (-1, -1), 7), ("TOPPADDING", (0, 0), (-1, -1), 4),
                                  ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))
    return story




# ---------- the values for a new agreement ----------
KEY_VISITS = {
    "house": "setting out of the plan on the plot; excavation and footings before concrete; plinth beam and "
             "damp proof course; column and beam steel before each slab; roof slab shuttering and steel; "
             "brickwork and openings; electrical conduits and plumbing before plaster; finishing; final "
             "inspection.",
    "commercial": "setting out and excavation; foundation steel before concrete; plinth beam; column and beam "
                  "steel before each slab; each roof slab before concrete; staircase and fire exits; shop "
                  "fronts and facade; electrical and plumbing services before plaster; finishing; final "
                  "inspection.",
    "renovation": "marking of new walls and demolition; electrical and plumbing lines before walls and floors "
                  "are closed; floor and wall tiling; false ceiling and lighting; kitchen and bathroom "
                  "fittings; final inspection.",
}
KINDS = {
    "house": dict(kind="new", building="Residential: a new house",
                  description="the design and supervision of {title}",
                  brief="the number of floors and rooms, the style, and any special needs",
                  extra="interior design, furniture layout, landscape design, or more 3D views and walkthroughs",
                  documents="the ownership documents, the allotment letter or site plan of the plot, and, "
                            "where needed, a soil investigation report and a site survey",
                  approval_extra=""),
    "commercial": dict(kind="new", building="Commercial: shops, offices or another business use",
                       description="the design and supervision of {title}",
                       brief="the number of floors, shops and offices, parking, and any special needs",
                       extra="interior fit out, signage, central air conditioning, lift and fire fighting "
                             "system design, and landscape design",
                       documents="the ownership documents, the site plan of the plot, a soil investigation "
                                 "report and a site survey",
                       approval_extra=", following the parking, fire exit and setback rules of the "
                                      "building regulations"),
    "renovation": dict(kind="renovation", building="Renovation or interior design of an existing building",
                       description="the layout and interior design, and site visits during the works, for {title}",
                       brief="the rooms to change, the style and colours, and any special needs",
                       extra="work outside the agreed area, furniture design, and structural checks of load "
                             "bearing walls",
                       documents="the ownership documents and the approved building plan, if available",
                       approval_extra="", charges="any NOC or other government charges"),
}
# Who approves building plans, by the PROJECT's city. Phase 9a (P24): a homeowner may hire an architect from another
# city, so the architect's city is never used; without a known project city the agreement names no authority.
UNKNOWN_CITY = "Project city: to be confirmed"
UNKNOWN_AUTHORITY = ("the building authority of the project city", "the building authority")
AUTHORITIES = {
    "peshawar": ("the approving authority for the plot (the Peshawar Development Authority (PDA), or the "
                 "TMA outside PDA areas)", "the approving authority"),
    "islamabad": ("the Capital Development Authority (CDA)", "the CDA"),
    "abbottabad": ("the approving authority for the plot (TMA Abbottabad, or the Cantonment Board if the "
                   "plot is inside cantonment limits)", "the approving authority"),
    "karachi": ("the Sindh Building Control Authority (SBCA)", "the SBCA"),
}
ANY_AUTHORITY = ("the approving authority for the plot (the development authority or the TMA)",
                 "the approving authority")


def config_for(row: dict, building: str, city: str, other: bool = False) -> dict:
    """
    The agreement's project values, from what the architect entered on the architect page. Phase 9b-2: other=True is a
    city the app does not know (typed as Other city): the city is named, the authority is the general wording.
    """
    kind = KINDS.get(building, KINDS["house"])
    months = int(row["timeline"].split()[0])
    city = (city or "").strip()
    authority, short = (AUTHORITIES.get(city.lower(), ANY_AUTHORITY) if city and not other else UNKNOWN_AUTHORITY)
    if kind["kind"] == "renovation":
        authority += ", if approval or an NOC is needed"
        times = ["Week 1", "Weeks 2 to 3", "Weeks 4 to 5", "Week 5",
                 f"From the start of the works to the end of month {months}", f"End of month {months}"]
    elif months <= 2:
        times = ["Week 1", "Week 1", f"Week 2 ({short}'s own time is extra)",
                 "Weeks 2 to 3 (foundation and structure drawings first)", "Week 2",
                 f"From the start of work on site to the end of month {months}", f"End of month {months}"]
    else:
        times = ["Weeks 1 to 2", "Weeks 2 to 3", f"Week 3 ({short}'s own time is extra)",
                 "Weeks 3 to 6 (foundation and structure drawings first)", "Weeks 3 to 4",
                 f"From the start of work on site to the end of month {months}", f"End of month {months}"]
    title = row["project_title"]
    title = title[:1].lower() + title[1:] if title[:2] != title[:2].upper() else title
    cfg = dict(kind)
    cfg.update(city=city or "the project city", location=city or UNKNOWN_CITY,
               description=kind["description"].format(title=title), authority=authority,
               authority_short=short, visits=min(24, max(2, 2 * months)), times=times,
               key_visits=KEY_VISITS.get(building, KEY_VISITS["house"]))
    return cfg


# ---------- the three demo agreements (A001 to A003) ----------
# Their own project values, written for each demo project (agreement-gen/make_agreements.py made
# the first PDFs). Version 9: when the demo moves to today, the demo PDFs are made again with
# these values and the moved dates (tools.remake_demo_pdfs), so the PDF and the agent agree.
DEMO_PROJECTS = {
    "A001": dict(
        kind="new", city="Peshawar",
        location="Hayatabad, Peshawar, Khyber Pakhtunkhwa",
        building="Residential: a new two storey house",
        description="the design and supervision of a two storey house on a 10 marla plot in Hayatabad, Peshawar",
        brief="the number of floors and rooms, the style, and any special needs",
        authority="the Peshawar Development Authority (PDA)", authority_short="the PDA", approval_extra="",
        visits=12,
        extra="interior design, furniture layout, landscape design, or more 3D views and walkthroughs",
        times=["Weeks 1 to 2", "Weeks 2 to 3", "Week 3 (the PDA's own time is extra)",
               "Weeks 3 to 6 (foundation and structure drawings first)", "Weeks 3 to 4",
               "From the start of work on site to the end of month 6", "End of month 6"],
        key_visits="setting out of the plan on the plot; excavation and footings before concrete; plinth beam "
                   "and damp proof course; column and beam steel before each slab; roof slab shuttering and "
                   "steel; brickwork and openings; electrical conduits and plumbing before plaster; finishing; "
                   "final inspection.",
        documents="the ownership documents, the allotment letter or site plan of the plot, and, where needed, "
                  "a soil investigation report and a site survey"),
    "A002": dict(
        kind="renovation", city="Islamabad",
        location="Sector F-11, Islamabad Capital Territory",
        building="Residential: renovation and interior design of an existing house",
        description="the layout and interior design, and site visits during the works, for the renovation of "
                    "the ground floor of a 5 marla house in Sector F-11, Islamabad",
        brief="the rooms to change, the style and colours, and any special needs",
        authority="the Capital Development Authority (CDA), if approval or an NOC is needed",
        authority_short="the CDA", approval_extra="", charges="any NOC or other government charges",
        visits=6,
        extra="work on the upper floor or outside the house, furniture design, and structural checks of load "
              "bearing walls",
        times=["Week 1", "Weeks 2 to 3", "Weeks 4 to 5", "Week 5", "Weeks 6 to 12",
               "Week 13 (end of month 3)"],
        key_visits="marking of new walls and demolition; electrical and plumbing lines before walls and floors "
                   "are closed; floor and wall tiling; false ceiling and lighting; kitchen and bathroom "
                   "fittings; final inspection.",
        documents="the ownership documents and the approved building plan of the house, if available"),
    "A003": dict(
        kind="new", city="Abbottabad",
        location="Abbottabad, Khyber Pakhtunkhwa",
        building="Commercial: a plaza with shops and offices",
        description="the design and supervision of a commercial plaza with shops and offices in Abbottabad",
        brief="the number of floors, shops and offices, parking, and any special needs",
        authority="the approving authority for the plot (TMA Abbottabad, or the Cantonment Board if the plot "
                  "is inside cantonment limits)",
        authority_short="the approving authority",
        approval_extra=", following the parking, fire exit and setback rules of the building regulations",
        visits=18,
        extra="interior fit out of shops and offices, signage, central air conditioning, lift and fire "
              "fighting system design, and landscape design",
        times=["Weeks 1 to 2", "Weeks 3 to 4", "Week 5 (the authority's own time is extra)",
               "Weeks 5 to 10 (foundation and structure drawings first)", "Weeks 5 to 7",
               "From the start of work on site to the end of month 9", "End of month 9"],
        key_visits="setting out and excavation; foundation steel before concrete; plinth beam; column and beam "
                   "steel before each slab; each roof slab before concrete; staircase and fire exits; shop "
                   "fronts and facade; electrical and plumbing services before plaster; finishing; final "
                   "inspection.",
        documents="the ownership documents, the site plan of the plot, a soil investigation report and a "
                  "site survey"),
}


def make_demo(row: dict) -> bytes:
    """Version 9: a demo agreement (A001 to A003) again, with its own project values and the row's dates."""
    return make(row, cfg=DEMO_PROJECTS[row["agreement_id"]])


def make(row: dict, building: str = "house", city: str = "", cfg: dict | None = None, other: bool = False) -> bytes:
    """The agreement PDF for one agreements.csv row, as bytes. cfg: a demo project's own values."""
    # Phase 5, part 3: the row's values (the homeowner's name, the project title from the hire request note, the
    # note) and the city are stored text, so reportlab must never read a tag in them: <a href> made a link, and
    # <img src> read a picture from this computer into the PDF. Escaped once here, they show exactly as typed.
    row = {key: markup.pdf_text(value) if isinstance(value, str) else value for key, value in row.items()}
    city = markup.pdf_text(city)
    out = BytesIO()
    doc = BaseDocTemplate(out, pagesize=A4, leftMargin=MARGIN, rightMargin=MARGIN,
                          topMargin=22 * mm, bottomMargin=25 * mm,
                          title=f"Architectural Consultancy Agreement {row['agreement_id']} (DEMO ONLY)",
                          author="Build Smart capstone (made-up demo data)",
                          subject="Architect and Owner agreement. Format based on the PCATP Architectural "
                                  "Consultancy Agreement (January 2010).",
                          creator="Build Smart architect page (agreement_pdf.py)",
                          keywords=["DEMO ONLY", f"agreement {row['agreement_id']}",
                                    f"final cost PKR {row['final_cost_pkr']}", f"timeline {row['timeline']}",
                                    "format based on PCATP Architectural Consultancy Agreement 2010"]
                          # version 9: the day it was sent, so a demo PDF made again shows the moved date
                          + ([f"sent {row['sent_at'][:10]}"] if row.get("sent_at") else []))
    frame = Frame(MARGIN, 25 * mm, WIDTH, PAGE_H - 47 * mm, id="body", leftPadding=0, rightPadding=0,
                  topPadding=0, bottomPadding=0)
    doc.addPageTemplates([PageTemplate(id="page", frames=[frame])])
    footer = "DEMO ONLY. Made-up data for the Build Smart capstone project. Not a real contract and not legal advice."
    doc.build(story_for(row, cfg or config_for(row, building, city, other), row["hire_request_id"]),
              canvasmaker=make_canvas(row["agreement_id"], "DEMO ONLY", footer))
    return out.getvalue()


def make_template() -> bytes:
    """
    Phase 9c: the blank sample agreement (agreements/TEMPLATE_Architect_Owner_Agreement.pdf), as bytes. The file in git
    is made again from this function when the contract text changes, so it never keeps an old sentence.
    """
    out = BytesIO()
    doc = BaseDocTemplate(out, pagesize=A4, leftMargin=MARGIN, rightMargin=MARGIN,
                          topMargin=22 * mm, bottomMargin=25 * mm,
                          title="Architectural Consultancy Agreement (sample template, DEMO ONLY)",
                          author="Build Smart capstone (made-up demo data)",
                          subject="Architect and Owner agreement. Format based on the PCATP Architectural "
                                  "Consultancy Agreement (January 2010).",
                          creator="Build Smart architect page (agreement_pdf.py)",
                          keywords=["DEMO ONLY", "blank sample template"])
    frame = Frame(MARGIN, 25 * mm, WIDTH, PAGE_H - 47 * mm, id="body", leftPadding=0, rightPadding=0,
                  topPadding=0, bottomPadding=0)
    doc.addPageTemplates([PageTemplate(id="page", frames=[frame])])
    footer = ("DEMO ONLY. Sample template made for the Build Smart capstone project. Not legal advice. "
              "Have a lawyer check it before real use.")
    doc.build(story_for(None, None), canvasmaker=make_canvas("BLANK TEMPLATE SAMPLE", "DEMO ONLY", footer))
    return out.getvalue()
