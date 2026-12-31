# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
UI part 2: "Your project" in the homeowner's sidebar, five steps: Consultation, Meeting held, Hire request, Agreement, Site visits.

  records_of(me)                    this homeowner's own rows, by the account id; None while some of them cannot be read
  five_steps(records, language)     the records in, the five steps out

No Streamlit here, no Gemini, and nothing is saved: every state and every line comes from the records at that moment, through
the functions the rest of the app uses. updates_ui.py draws the steps above the Updates list and looks at the records again
with it, so both move when the other side acts.

One project is shown: the one that is furthest on; of two that are equal, the one with the newest record. A step that went
back (rejected, or nobody answered in time) counts less than the same step that goes on. A finished project stays until
something new is open.
"""
from datetime import datetime

import architect
import friendly_time
import new_time
import reply_rules
import tools
import updates

LANGUAGES = ("english", "roman_urdu", "urdu_script")
FILES = ("consultations.csv", "meeting_confirmations.csv", "hire_requests.csv", "agreements.csv", "projects.csv", "site_visits.csv",
         "site_visit_reports.csv", new_time.FILE)
STAMPS = ("created_at", "confirmed_at", "sent_at", "decided_at", "started_on", "replied_at", "submitted_on")   # when a row was written
REASON_LENGTH = 60   # a visit's reason is free text: the line stays short, the full reason is in the Updates list
NAME_LENGTH = 24     # a name up to this long is never cut at the end of a line; a longer one may be, or it would not fit the sidebar

HEADING = ("Your project", "Aap ka project", "آپ کا پروجیکٹ")
NOT_READ = ("Some of your records cannot be read right now. The Build Smart team was told.",
            "Aap ke kuch records abhi parhe nahi ja sakte. Build Smart team ko bata diya gaya hai.",
            "آپ کے کچھ ریکارڈ ابھی پڑھے نہیں جا سکتے۔ بلڈ سمارٹ کی ٹیم کو بتا دیا گیا ہے۔")
TITLES = (("Consultation", "Consultation", "مشاورت"), ("Meeting held", "Architect se meeting", "آرکیٹیکٹ سے میٹنگ"),
          ("Hire request", "Hire request", "ہائر کی درخواست"), ("Agreement", "Agreement", "معاہدہ"),
          ("Site visits", "Site visits", "سائٹ وزٹ"))
WHY = {   # the four fixed reasons of a rejected agreement, in short
    "price": ("over my budget", "budget se zyada", "بجٹ سے زیادہ"),
    "timeline": ("the timeline is too long", "muddat bohat lambi", "مدت بہت لمبی"),
    "personal": ("a personal reason", "zaati wajah", "ذاتی وجہ"),
    "other": ("another reason", "koi aur wajah", "کوئی اور وجہ"),
}
LINES = {   # {a} the architect, {when} a day with its time, {day} a day
    # Consultation
    "choose": ("Choose an architect and a time. Ask me in the chat.", "Architect aur waqt chunein. Chat mein mujh se kahein.",
               "آرکیٹیکٹ اور وقت چنیں۔ چیٹ میں مجھ سے کہیں۔"),
    "consultation_waits": ("{when}. Waiting for {a} to answer.", "{when}. {a} ke jawab ka intezar hai.",
                           "{when}۔ {a} کے جواب کا انتظار ہے۔"),
    "consultation_expired": ("{a} did not answer before {when}. Choose a new time in the chat.",
                             "{a} ne {when} tak jawab nahi diya. Chat mein naya waqt chunein.",
                             "{a} نے {when} تک جواب نہیں دیا۔ چیٹ میں نیا وقت چنیں۔"),
    "consultation_rejected": ("{a} rejected {when}. Choose another time or architect in the chat.",
                              "{a} ne {when} ki consultation radd kar di. Chat mein doosra waqt ya architect chunein.",
                              "{a} نے {when} کی مشاورت مسترد کر دی۔ چیٹ میں دوسرا وقت یا آرکیٹیکٹ چنیں۔"),
    "consultation_done": ("{when}, accepted", "{when}, qabool", "{when}، قبول"),
    # Meeting held
    "meeting_later": ("After the consultation, the architect confirms it", "Consultation ke baad architect is ki tasdeeq karte hain",
                      "مشاورت کے بعد آرکیٹیکٹ اس کی تصدیق کرتے ہیں"),
    "meeting_ahead": ("Meet on {when}. After it, {a} confirms the meeting.", "{when} ko milein. Us ke baad {a} tasdeeq karein ge.",
                      "{when} کو ملیں۔ اس کے بعد {a} تصدیق کریں گے۔"),
    # 31 December 2026: another time that the person asked for waits for the architect (new_time.py); the last one when the old time has passed
    "meeting_asked": ("Meet on {when}. You asked for {new} instead: waiting for {a}.", "{when} ko milein. Aap ne is ke bajaye {new} maanga hai: {a} ke jawab ka "
                      "intezar hai.", "{when} کو ملیں۔ آپ نے اس کے بجائے {new} مانگا ہے: {a} کے جواب کا انتظار ہے۔"),
    "visit_asked": ("Next visit: {when}. You asked for {new} instead: waiting for {a}.", "Agla visit: {when}. Aap ne is ke bajaye {new} maanga hai: {a} ke jawab ka "
                    "intezar hai.", "اگلا وزٹ: {when}۔ آپ نے اس کے بجائے {new} مانگا ہے: {a} کے جواب کا انتظار ہے۔"),
    "asked_late": ("You asked for {new}. Waiting for {a} to answer.", "Aap ne {new} maanga hai. {a} ke jawab ka intezar hai.",
                   "آپ نے {new} مانگا ہے۔ {a} کے جواب کا انتظار ہے۔"),
    "meeting_waits": ("Waiting for {a} to confirm it", "{a} ki tasdeeq ka intezar hai", "{a} کی تصدیق کا انتظار ہے"),
    "meeting_done": ("Confirmed by {a}{at}", "{a} ne tasdeeq kar di{at}", "{a} نے تصدیق کر دی{at}"),
    # Hire request
    "hire_later": ("Opens after the meeting is confirmed", "Meeting ki tasdeeq ke baad khulti hai", "میٹنگ کی تصدیق کے بعد کھلتی ہے"),
    "hire_open": ("Open now. Ask me in the chat to send it.", "Ab khuli hai. Bhejne ke liye chat mein mujh se kahein.",
                  "اب کھلی ہے۔ بھیجنے کے لیے چیٹ میں مجھ سے کہیں۔"),
    "hire_waits": ("Waiting for {a} to answer", "{a} ke jawab ka intezar hai", "{a} کے جواب کا انتظار ہے"),
    "hire_rejected": ("{a} rejected it. Send a new one or choose another architect.",
                      "{a} ne radd kar di. Nayi bhejein ya doosra architect chunein.",
                      "{a} نے مسترد کر دی۔ نئی بھیجیں یا دوسرا آرکیٹیکٹ چنیں۔"),
    "hire_done": ("Accepted by {a}", "{a} ne qabool kar li", "{a} نے قبول کر لی"),
    # Agreement
    "agreement_later": ("The architect sends it, you accept or reject it", "Architect bhejte hain, aap qabool ya radd karte hain",
                        "آرکیٹیکٹ بھیجتے ہیں، آپ قبول یا مسترد کرتے ہیں"),
    "agreement_next": ("{a} sends it next. Then you accept or reject it.", "Ab {a} bhejein ge. Phir aap qabool ya radd karein.",
                       "اب {a} بھیجیں گے۔ پھر آپ قبول یا مسترد کریں۔"),
    "agreement_waits": ("{terms}Accept or reject it.", "{terms}Qabool ya radd karein.", "{terms}قبول یا مسترد کریں۔"),
    "agreement_rejected": ("You rejected it{why}. {a} can send a new one.", "Aap ne radd kiya{why}. {a} naya bhej sakte hain.",
                           "آپ نے مسترد کیا{why}۔ {a} نیا بھیج سکتے ہیں۔"),
    "agreement_done": ("Accepted by you, the project is active", "Aap ne qabool kiya, project jari hai",
                       "آپ نے قبول کیا، پروجیکٹ جاری ہے"),
    "agreement_accepted": ("Accepted by you", "Aap ne qabool kiya", "آپ نے قبول کیا"),
    # Site visits
    "visits_later": ("Open when the project is active", "Project shuru hone par khulte hain", "پروجیکٹ شروع ہونے پر کھلتے ہیں"),
    "visits_open": ("Open now. Ask me in the chat for a visit.", "Ab khule hain. Visit ke liye chat mein mujh se kahein.",
                    "اب کھلے ہیں۔ وزٹ کے لیے چیٹ میں مجھ سے کہیں۔"),
    "visit_next": ("Next visit: {when}", "Agla visit: {when}", "اگلا وزٹ: {when}"),
    "visit_waits": ("{when}. Waiting for {a} to approve it.", "{when}. {a} ki manzoori ka intezar hai.",
                    "{when}۔ {a} کی منظوری کا انتظار ہے۔"),
    "visit_expired": ("{a} did not answer before {when}. Ask me in the chat for a new time.",
                      "{a} ne {when} tak jawab nahi diya. Chat mein naye waqt ke liye kahein.",
                      "{a} نے {when} تک جواب نہیں دیا۔ چیٹ میں نئے وقت کے لیے کہیں۔"),
    "visit_rejected": ("{a} rejected {when}{why}. Ask me in the chat for another time.",
                       "{a} ne {when} ka visit radd kar diya{why}. Chat mein doosre waqt ke liye kahein.",
                       "{a} نے {when} کا وزٹ مسترد کر دیا{why}۔ چیٹ میں دوسرے وقت کے لیے کہیں۔"),
    "visit_suggested": ("{a} suggests {when}. Accept this time or give another date.", "{a} ne {when} ka waqt diya hai. Qabool karein ya koi aur tareekh "
                        "dein.", "{a} نے {when} کا وقت دیا ہے۔ قبول کریں یا کوئی اور تاریخ دیں۔"),
    "visit_suggestion_passed": ("{a} suggested {when}, and that time has passed. Give another date.", "{a} ne {when} ka waqt diya tha, woh guzar chuka "
                                "hai. Koi aur tareekh dein.", "{a} نے {when} کا وقت دیا تھا، وہ گزر چکا ہے۔ کوئی اور تاریخ دیں۔"),
    "visit_cancelled": ("You cancelled the visit of {when}. Ask me in the chat for a new one.", "Aap ne {when} ka visit cancel kiya. Naye visit ke liye "
                        "chat mein kahein.", "آپ نے {when} کا وزٹ منسوخ کیا۔ نئے وزٹ کے لیے چیٹ میں کہیں۔"),
    "report_waits": ("Waiting for {a} to send the report of {day}", "{a} se {day} ke visit ki report ka intezar hai",
                     "{a} سے {day} کے وزٹ کی رپورٹ کا انتظار ہے"),
    "report_ready": ("The report of {day} is ready. Ask me in the chat for a new visit.",
                     "{day} ki report tayyar hai. Naye visit ke liye chat mein kahein.",
                     "{day} کی رپورٹ تیار ہے۔ نئے وزٹ کے لیے چیٹ میں کہیں۔"),
    "visit_done": ("The visit of {day} is done. Ask me in the chat for a new one.",
                   "{day} ka visit ho gaya. Naye visit ke liye chat mein kahein.",
                   "{day} کا وزٹ ہو گیا۔ نئے وزٹ کے لیے چیٹ میں کہیں۔"),
    "project_complete": ("The project is complete", "Project mukammal hai", "پروجیکٹ مکمل ہے"),
}
LATER = ("choose", "meeting_later", "hire_later", "agreement_later", "visits_later")

# The look of the steps, for app.py's one style block: fixed text only. The colours of the marks, and for Urdu the line between
# the steps and the text under a step on the right side.
STYLE = """<style>
[class*="st-key-pstep_done"] summary [data-testid="stIconMaterial"] { color: #16A34A; }
[class*="st-key-pstep_now"] summary [data-testid="stIconMaterial"] { color: #1A73E8; }
[class*="st-key-pstep_stopped"] summary [data-testid="stIconMaterial"] { color: #B45309; }
[class*="st-key-pstep_later"] summary [data-testid="stIconMaterial"] { color: #9AA1AE; }
.st-key-pstep_rtl, .st-key-pstep_rtl [data-testid="stMarkdownContainer"],
.st-key-pstep_rtl [data-testid="stCaptionContainer"] { direction: rtl; text-align: right; }
.st-key-pstep_rtl [data-testid="stExpanderStepConnector"] { left: auto; right: 12px; }
.st-key-pstep_rtl [data-testid="stExpanderDetails"] { padding-left: 0; padding-right: 36px; }
</style>"""


def records_of(me) -> dict | None:
    """This homeowner's own rows of every file, and the reasons of what was rejected (from their own notices). None while a file or
    a row of theirs cannot be read: then the steps would show a record that is there as missing."""
    try:
        if tools.unreadable_note(me, FILES):
            return None
        found = {name: tools.rows_of(name, me) for name in FILES}
        notices = updates.feed(me)
    except (OSError, KeyError, ValueError):
        return None
    why = {}
    for line in notices:
        values = updates.values_of(line)
        if line.get("event") == "agreement_rejected":
            why[values.get("aid")] = values.get("why")
        elif line.get("event") == "visit_rejected":
            why[values.get("vid")] = values.get("reason")
    return dict(found, why=why)


def five_steps(records: dict, language: str = "english") -> dict:
    """
    {"architect": the name for the title ("" without records),
     "steps": five of {"state", "title", "line", "agreement", "report", "visit"}}

    state: done, now (the open step), stopped (it went back: rejected, or nobody answered in time) or later. Exactly one step is
    now or stopped, except in a complete project, where all five are done. The line of that step says what is next and who has to
    act. agreement: the id of the agreement that waits for the person (View agreement), else "". report: the id of the visit whose
    report is ready (View report), else "". visit: the id of the visit for which the architect suggested another time (Answer), else "".
    The texts are plain: the screen escapes them (markup.screen_text) like every stored text.
    """
    way = _furthest(_ways(records))
    return {"architect": way["architect"], "steps": steps_of(way, records.get("why") or {}, language)}


def all_ways(records: dict) -> list[dict]:
    """Every way this person is on, the one of five_steps first, then the newest first (project_status.py)."""
    ways = _ways(records)
    if not ways:
        return []
    first = _furthest(ways)
    return [first, *sorted((way for way in ways if way is not first), key=lambda way: way["newest"], reverse=True)]


def steps_of(way: dict, why: dict, language: str = "english") -> list[dict]:
    """The five steps of one way, as five_steps gives them. why: the reasons of what was rejected (records_of)."""
    n = LANGUAGES.index(language) if language in LANGUAGES else 0
    language = LANGUAGES[n]

    def line(key: str, row: dict) -> str:
        day = lambda time_text="": friendly_time.whole(friendly_time.appointment(row.get("date"), time_text, language))   # noqa: E731
        return LINES[key][n].format_map({
            "a": whole_name(way["architect"]), "when": day(row.get("time")), "day": day(), "at": _at(row, language),
            "new": friendly_time.whole(friendly_time.appointment(row["new_date"], row["new_time"], language)) if row.get("new_date") else "",
            "terms": _terms(row, n, language) if key == "agreement_waits" else "", "why": _why(key, row, why, n)})

    confirmed, agreed = way.get("meeting") or {}, "agreement_accepted" if way["done"] == 5 else "agreement_done"
    finished = [line("consultation_done", way["consultation"]) if way.get("consultation") else line("hire_done", {}),
                line("meeting_done", confirmed), line("hire_done", {}), line(agreed, {}), line("project_complete", {})]
    steps = []
    for number, title in enumerate(TITLES):
        if number < way["done"]:
            state, text = "done", finished[number]
        elif number == way["done"]:
            state, text = way["state"], line(way["line"], way["about"])
        else:
            state, text = "later", LINES[LATER[number]][n]
        waits = number == way["done"] and way["line"] == "agreement_waits"
        ready = number == way["done"] and way["line"] == "report_ready"
        suggested = number == way["done"] and way["line"] in ("visit_suggested", "visit_suggestion_passed")
        steps.append({"state": state, "title": title[n], "line": text, "agreement": way["about"]["agreement_id"] if waits else "",
                      "report": way["about"]["visit_id"] if ready else "", "visit": way["about"]["visit_id"] if suggested else ""})
    return steps


def waiting_line(key: str, row: dict, language: str = "english") -> str:
    """The line of one agreement or one suggested time that waits for the person, without the other steps (start_cards.py)."""
    n = LANGUAGES.index(language) if language in LANGUAGES else 0
    when = friendly_time.whole(friendly_time.appointment(row.get("date"), row.get("time") or "", LANGUAGES[n]))
    return LINES[key][n].format_map({"a": whole_name(row["architect"]), "when": when, "terms": _terms(row, n, LANGUAGES[n]) if key == "agreement_waits" else ""})


# ---------- which project ----------
def _ways(records: dict) -> list[dict]:
    """
    Every way this person is on: one for each hire request (with its newest agreement, its project and the visits), and one for each
    consultation that led to none. A later record proves the steps before it, so a way also starts at an agreement or a project
    whose earlier row was deleted by hand.
    """
    consultations, confirmations, hires, projects = (records.get(name) or [] for name in (
        "consultations.csv", "meeting_confirmations.csv", "hire_requests.csv", "projects.csv"))
    agreements = tools.newest_first(records.get("agreements.csv") or [])
    ways, used = [], set()

    def find(rows, key, value):
        return next((r for r in rows if value and r.get(key) == value), None)

    def add(hire=None, agreement=None, project=None):
        meeting = find(confirmations, "confirmation_id", (hire or {}).get("meeting_confirmation_id"))
        consultation = find(consultations, "consultation_id", (meeting or {}).get("consultation_id"))
        used.add((hire or {}).get("request_id"))
        used.add((agreement or {}).get("hire_request_id"))
        used.add((consultation or {}).get("consultation_id"))
        ways.append(_way(records, consultation, meeting, hire, agreement, project))

    for project in projects:
        agreement = find(agreements, "agreement_id", project["agreement_id"])
        add(find(hires, "request_id", (agreement or {}).get("hire_request_id")), agreement, project)
    for agreement in agreements:   # the newest first: an older one of the same hire request says nothing any more
        if agreement["hire_request_id"] not in used:
            add(find(hires, "request_id", agreement["hire_request_id"]), agreement)
    for hire in hires:
        if hire["request_id"] not in used:
            add(hire)
    for consultation in consultations:
        if consultation["consultation_id"] in used:
            continue
        meeting = tools.confirmation_of(consultation, confirmations)
        # The hiring rule: one request to an architect at a time. While one waits, another meeting with that architect opens
        # nothing; and what came before the last request to that architect is not the news any more.
        asked = [h for h in hires if tools.same(h["architect"], consultation["architect"])]
        if any(h["status"] == "pending" for h in asked) or any(_newest(h) >= _newest(meeting or consultation) for h in asked):
            continue
        ways.append(_way(records, consultation, meeting))
    return ways


def _way(records: dict, consultation=None, meeting=None, hire=None, agreement=None, project=None) -> dict:
    visits = [v for v in records.get("site_visits.csv") or [] if project and v["project_id"] == project["project_id"]]
    reports = {r["visit_id"]: r for r in records.get("site_visit_reports.csv") or []}
    done, state, line, about = _open_step(consultation, meeting, hire, agreement, project, visits, reports, records.get(new_time.FILE) or [])
    rows = [r for r in (consultation, meeting, hire, agreement, project, *visits, *(reports.get(v["visit_id"]) for v in visits)) if r]
    return {"architect": (project or agreement or hire or consultation)["architect"], "consultation": consultation, "meeting": meeting,
            "hire": hire, "agreement": agreement, "project": project, "done": done, "state": state, "line": line, "about": about, "newest": _newest(*rows)}


def _furthest(ways: list[dict]) -> dict:
    """The one way that is shown (see the top of this file). Ways that are equal in everything: the later one in the records."""
    ranked = sorted(ways, key=lambda way: (way["done"], way["state"] == "now", way["newest"]))   # the furthest one is the last
    running = [way for way in ranked if way["done"] < 5]
    complete = [way for way in ranked if way["done"] == 5]
    if complete and not (running and running[-1]["state"] == "now"):
        return complete[-1]
    return running[-1] if running else {"architect": "", "done": 0, "state": "now", "line": "choose", "about": {}, "newest": ""}


def _newest(*rows) -> str:
    """The latest time saved with these rows ('2026-12-22 09:00')."""
    return max((str(row.get(name) or "") for row in rows for name in STAMPS), default="")


# ---------- the open step ----------
def _with_wish(kind: str, item: dict, wishes: list[dict]) -> dict:
    """The row of a meeting or a visit, with the other time the person asked for, while that waits for the architect (new_time.py)."""
    wish = next((w for w in wishes if w["kind"] == kind and w["item_id"] == item[new_time.KINDS[kind][1]] and new_time.is_open(w, item)), None)
    return {**item, "new_date": wish["to_date"], "new_time": wish["to_time"]} if wish else item


def _open_step(consultation, meeting, hire, agreement, project, visits, reports, wishes=()) -> tuple[int, str, str, dict]:
    """(how many steps are done, the state of the open one, its line, the row the line is about), from the latest record."""
    if project and project["status"] in tools.PROJECT_DONE:
        return 5, "done", "project_complete", project
    if project:
        return 4, *_visits_step([_with_wish(new_time.VISIT, v, wishes) for v in visits], reports)
    if agreement:
        return {"sent": (3, "now", "agreement_waits", agreement),
                "rejected": (3, "stopped", "agreement_rejected", agreement),
                "accepted": (4, "now", "visits_later", agreement)}[agreement["status"]]   # accepted: its project is not in the records
    if hire:
        return {"pending": (2, "now", "hire_waits", hire),
                "rejected": (2, "stopped", "hire_rejected", hire),
                "accepted": (3, "now", "agreement_next", hire)}[hire["status"]]
    if meeting:
        return 2, "now", "hire_open", meeting
    passed = tools.time_passed(consultation["date"], consultation["time"])
    if consultation["status"] == "pending":
        return 0, *(("stopped", "consultation_expired") if passed else ("now", "consultation_waits")), consultation
    if consultation["status"] == "rejected":
        return 0, "stopped", "consultation_rejected", consultation
    about = _with_wish(new_time.MEETING, consultation, wishes)
    if about.get("new_date"):
        return 1, "now", "asked_late" if passed else "meeting_asked", about
    return 1, "now", "meeting_waits" if passed else "meeting_ahead", consultation   # accepted (or the old word held)


def _visits_step(visits: list[dict], reports: dict) -> tuple[str, str, dict]:
    """The site visits of an active project: a time the architect suggested, else the next approved one, else the one that waits for an
    answer, else the latest news."""
    start = lambda v: tools.slot_moment(v["date"], v["time"]) or datetime.max   # noqa: E731
    open_ones = sorted((v for v in visits if v["visit_id"] not in reports), key=start)
    suggested = next((v for v in open_ones if v["status"] == "suggested"), None)   # 27 December 2026: it waits for this person
    if suggested:
        passed = tools.time_passed(suggested["date"], suggested["time"])
        return ("stopped", "visit_suggestion_passed", suggested) if passed else ("now", "visit_suggested", suggested)
    for status, line, over in (("approved", "visit_next", lambda v: tools.time_passed(v["date"], v["time"])),
                               ("pending", "visit_waits", architect.visit_passed)):
        ahead = [v for v in open_ones if v["status"] == status and (not over(v) or v.get("new_date"))]
        if ahead:
            wished = ("asked_late" if over(ahead[0]) else "visit_asked") if ahead[0].get("new_date") else line
            return "now", wished, ahead[0]
    if not visits:
        return "now", "visits_open", {}
    latest = sorted(visits, key=lambda v: _newest(v, reports.get(v["visit_id"]) or {}))[-1]
    if latest["visit_id"] in reports:
        return "now", "report_ready", latest
    return (*{"approved": ("now", "report_waits"), "pending": ("stopped", "visit_expired"), "rejected": ("stopped", "visit_rejected"),
              "done": ("now", "visit_done"), "cancelled": ("now", "visit_cancelled")}[latest["status"]], latest)


# ---------- the values of a line ----------
def whole_name(name: str) -> str:
    """The name with spaces that do not break ("Ar. Fahad" was cut after "Ar."), unless it is too long for one line."""
    return friendly_time.whole(name) if len(name) <= NAME_LENGTH else name


def _at(row: dict, language: str) -> str:
    """' (Today, 7:20 PM)': when the architect confirmed the meeting; '' when it is not saved."""
    said = friendly_time.moment(row.get("confirmed_at"), language)
    return f" ({friendly_time.whole(said)})" if said else ""


def _terms(row: dict, n: int, language: str) -> str:
    """'700,000 PKR, 6 months. ' of an agreement; a value that cannot be read is left out."""
    cost = tools.number(row, "final_cost_pkr", "agreements.csv", whole=True)
    timeline = reply_rules._timeline(row.get("timeline"), language, dict.fromkeys(LANGUAGES, "{t}"))
    parts = [("{cost} PKR", "{cost} PKR", "{cost} روپے")[n].format(cost=f"{cost:,}")] if cost is not None else []
    parts += [friendly_time.whole(timeline)] if timeline else []
    comma, stop = ("، ", "۔ ") if language == "urdu_script" else (", ", ". ")
    return comma.join(parts) + stop if parts else ""


def _why(key: str, row: dict, why: dict, n: int) -> str:
    """': over my budget' of a rejected agreement (a fixed reason only), or ': ' and the architect's own words for a rejected visit."""
    if key == "agreement_rejected":
        said = WHY.get(str(why.get(row["agreement_id"]) or ""), ("", "", ""))[n]
    elif key == "visit_rejected":
        said = " ".join(str(why.get(row["visit_id"]) or "").split())
        if len(said) > REASON_LENGTH:
            said = said[:REASON_LENGTH].rsplit(" ", 1)[0].rstrip(" ,.;:") + "..."
            return f": {said}"
        said = said.rstrip(" .۔")
    else:
        return ""
    return f": {said}" if said else ""
