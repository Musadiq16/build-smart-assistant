# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Another time for a site visit (27 December 2026). No Streamlit here, no Gemini.

The homeowner asks for a visit. The architect approves it, rejects it, or suggests another time that is free in their own calendar. Then it
is the homeowner's turn: accept that time, give another date, or cancel the request. A new date goes to the architect again. The architect
can suggest three times for one visit, so it always comes to an end.

  the architect (button)     suggest(visit_id, day, at, note)     free_starts(architect, day, hours, visit_id)
  the homeowner (site_visit tool: the page, Slack and any MCP client get the same answers)
                             accept(architect)     another(architect, date_text, at, hours)     cancel(architect)
  both                       changes(visit_id)     last_change(visit)

The visit's own row (data/site_visits.csv) always holds the time that is talked about now. A suggested time keeps the architect busy, so
nobody can book it meanwhile. data/visit_changes.csv keeps every change: who gave which new time, when, and with which words.
"""
from datetime import date, datetime, timedelta

import accounts
import activity
import architect as architect_side   # plain messages for a file that cannot be saved
import guard_rails
import records
import reply_rules
import tools
import updates
from orders import order
from tools import error

FILE = "visit_changes.csv"
SUGGESTED, CANCELLED = "suggested", "cancelled"
MOST, NOTE_MAX = 3, 200
ACCEPT, ANOTHER, CANCEL = "site_visit_accept_time", "site_visit_another_time", "site_visit_cancel_request"
STEPS = (ACCEPT, ANOTHER, CANCEL)
CALLS = {ACCEPT: ("site_visit", "accept_time"), ANOTHER: ("site_visit", "another_time"), CANCEL: ("site_visit", "cancel_request")}
ONLY_ARCHITECT = "Only the architect of this visit can do this. Nothing was saved."


# ---------- reading ----------
def changes(visit_id: str) -> list[dict]:
    """Every new time of a visit, the oldest first."""
    return [r for r in tools.read_rows(FILE) if r["visit_id"] == visit_id]


def rounds(visit_id: str) -> int:
    """How often the architect suggested another time for this visit."""
    return sum(r["by"] == "architect" for r in changes(visit_id))


def last_change(visit: dict) -> dict:
    """The newest change of a visit, or {}."""
    return (changes(visit["visit_id"]) or [{}])[-1]


def text_of(day: str, at: str) -> str:
    return f"{day} at {at}"


def free_starts(architect: str, day: date, hours: float, visit_id: str = "") -> list[str]:
    """The times ('09:00 AM', every half hour) at which a visit of so many hours fits into this day of the architect."""
    found, start = [], datetime.combine(day, tools.VISIT_START)
    while (end := start + timedelta(hours=hours)).time() <= tools.VISIT_END and end.date() == day:
        if not tools.busy_with(architect, start, end, visit_id):
            found.append(start.strftime("%I:%M %p"))
        start += timedelta(minutes=30)
    return found


def nearest_free(architect: str, start: datetime, hours: float, visit_id: str = "", count: int = 3) -> list[str]:
    """The free times nearest to the one that was asked for, on that day and the days around it: '2026-12-04 at 09:00 AM'."""
    found = []
    for step in range(8):
        for day in sorted({start.date() + timedelta(days=step), start.date() - timedelta(days=step)}):
            if tools.today() < day and len(found) < 12:
                found += [tools.slot_moment(day.isoformat(), at) for at in free_starts(architect, day, hours, visit_id)]
        if len(found) >= count and step:
            break
    return [text_of(f"{t:%Y-%m-%d}", f"{t:%I:%M %p}") for t in sorted(sorted(found, key=lambda t: abs(t - start))[:count])]


def problem_with(start: datetime | None, hours: float) -> str:
    """Why a visit cannot be at that time, whoever asks: '' when it can. (The calendar is another question: tools.busy_with.)"""
    if not start:
        return "The date or time is not clear."
    if start.date() <= tools.today():
        return f"Site visits must be at least one day ahead, so from {(tools.today() + timedelta(days=1)).isoformat()} onwards."
    if not tools.MIN_HOURS <= hours <= tools.MAX_HOURS or (hours * 2) % 1:
        return "A site visit lasts 1 to 4 hours (in half hours)."
    end = start + timedelta(hours=hours)
    if start.time() < tools.VISIT_START or end.time() > tools.VISIT_END or end.date() != start.date():
        return "Site visits run between 09:00 AM and 06:00 PM."
    return ""


# ---------- saving ----------
def _move(rows: list[dict], visit: dict, status: str, by: str, day: str = "", at: str = "", hours: str = "", note: str = "") -> dict:
    """The visit's row with its new state and time, then one row for the change. Returns the change."""
    change = {"change_id": tools.next_id(tools.read_rows(FILE), "change_id", "T"), "visit_id": visit["visit_id"],
              "homeowner_name": visit["homeowner_name"], "homeowner_id": visit["homeowner_id"], "architect": visit["architect"],
              "architect_id": visit["architect_id"], "by": by, "from_date": visit["date"], "from_time": visit["time"],
              "to_date": day, "to_time": at, "note": note, "at": tools.now_text()}
    visit["status"] = status
    if day:
        visit.update(date=day, time=at)
    if hours:
        visit["duration_hours"] = hours
    if status == "pending":   # the request as it stands now was made now: its age, and the 48 hours of its email, begin again
        visit.update(created_at=change["at"], replied_at="")
    else:
        visit["replied_at"] = change["at"]
    tools.write_rows("site_visits.csv", rows, records.columns_of(tools.DATA_DIR, "site_visits.csv"))
    tools.append_row(FILE, change)
    return change


def tell(step: str, visit: dict, change: dict, missing_only: bool = False, via: str = "") -> None:
    """The two update lines of a homeowner's step, from the records alone (tools.finish_saved writes the same ones again)."""
    event = {ACCEPT: "visit_time_accepted", ANOTHER: "visit_new_date", CANCEL: "visit_cancelled"}[step]
    old = text_of(change.get("from_date", ""), change.get("from_time", ""))
    updates.emit(event, visit, via or "screen", "tid" if missing_only else "", vid=visit["visit_id"], tid=change.get("change_id", ""),
                 when=text_of(visit["date"], visit["time"]), **({"old": old} if step == ANOTHER else {}))


def finish(step: str, visit: dict, via: str = "") -> bool:
    """The program stopped while this homeowner's step was saving (tools.finish_saved): True when the visit's row was written, after
    what was missing is added; False when nothing was saved yet."""
    if visit["status"] != {ACCEPT: "approved", ANOTHER: "pending", CANCEL: CANCELLED}[step]:
        return False
    change = last_change(visit)
    if change.get("by") == "architect":   # the visit's row stands there, the row of the change does not
        moved = step == ANOTHER
        change = {**change, "change_id": tools.next_id(tools.read_rows(FILE), "change_id", "T"), "by": "homeowner", "note": "",
                  "from_date": change["to_date"], "from_time": change["to_time"], "to_date": visit["date"] if moved else "",
                  "to_time": visit["time"] if moved else "", "at": visit["created_at"] if moved else visit["replied_at"]}
        tools.append_row(FILE, change)
    tell(step, visit, change, missing_only=True, via=via)
    return True


# ---------- the architect ----------
@activity.action("suggest_visit_time", role="architect")
@architect_side.saves_safely("suggestion")
def suggest(visit_id: str, day, at: str, note: str = "") -> dict:
    """The architect gives another time, free in their own calendar: the third answer to a request, or a new date for a visit they approved
    already and cannot come to (30 December 2026). In both cases the homeowner accepts it, gives another date or cancels."""
    me = accounts.current()
    if me is None or me.role != "architect":
        return error(ONLY_ARCHITECT)
    rows = tools.read_rows("site_visits.csv")
    visit = next((v for v in rows if v["visit_id"] == visit_id and v.get("architect_id") == me.id), None)
    if visit is None:
        return error(ONLY_ARCHITECT)
    refused = (tools.unreadable_records("site_visits.csv") or tools.unreadable_records(FILE)
               or tools.account_closed("homeowner", visit["homeowner_id"], visit["homeowner_name"]))
    if refused:
        return refused
    planned = visit["status"] == "approved"
    if visit["status"] not in ("pending", "approved"):
        return error(f"Visit request {visit_id} is already {visit['status']}. Nothing was changed.")
    if any(r["visit_id"] == visit_id for r in tools.read_rows("site_visit_reports.csv")):
        return error(f"Visit {visit_id} already has a report. Nothing was changed.")
    if rounds(visit_id) >= MOST:
        return error(f"You suggested {MOST} times for this visit already. " + ("Write the report on the day on which you were there." if planned
                                                                             else "Please approve this one or reject it with a reason."))
    hours = tools.number(visit, "duration_hours", "site_visits.csv")
    if hours is None:
        return error(f"Visit request {visit_id} has a broken duration in the records. Nothing was saved. The team was told.")
    start = tools.slot_moment(day.isoformat(), at) if isinstance(day, date) and at else None
    problem = problem_with(start, hours)
    if problem:
        return error(problem if start else "Please choose a day and one of its free times.")
    if text_of(f"{start:%Y-%m-%d}", f"{start:%I:%M %p}") == text_of(visit["date"], visit["time"]):
        return error("The visit is planned for this time already." if planned else "This is the time the homeowner asked for. Press Approve instead.")
    clash = tools.busy_with(visit["architect"], start, start + timedelta(hours=hours), visit_id)
    if clash:
        return error(f"You are busy then: {clash}. Please choose another time.")
    note = guard_rails.redact(" ".join((note or "").split()))[:NOTE_MAX]
    asked = text_of(visit["date"], visit["time"])
    change = _move(rows, visit, SUGGESTED, "architect", f"{start:%Y-%m-%d}", f"{start:%I:%M %p}", note=note)
    if planned:   # the homeowner may have asked for another time meanwhile (31 December 2026): this is the architect's answer to it
        import new_time   # here, because it needs this module
        new_time.close(new_time.VISIT, visit_id)
    architect_side.log_decision("site_visit", visit_id, visit["architect"], "suggest", "screen", note)
    when = text_of(visit["date"], visit["time"])
    updates.emit("visit_suggested", visit, vid=visit_id, tid=change["change_id"], when=when, old=asked, note=note)
    return {"ok": True, "visit_id": visit_id, "message": f"You suggested {when} for visit {visit_id}. {visit['homeowner_name']} can accept it, "
                                                         f"give another date or cancel the {'visit' if planned else 'request'}."}


# ---------- the homeowner (tools.py names these for the site_visit tool) ----------
def _no(why: str, text: str, **more) -> dict:
    """A refusal with the reason the code's own sentence needs (line)."""
    return dict(error(text), why=why, **more)


def view(visit: dict) -> dict:
    """What the card and the sentences need, from the records."""
    change = last_change(visit)
    return {"visit_id": visit["visit_id"], "architect": visit["architect"], "date": visit["date"], "time": visit["time"],
            "duration_hours": visit["duration_hours"], "purpose": visit["purpose"], "status": visit["status"],
            "asked_date": change.get("from_date", ""), "asked_time": change.get("from_time", ""),
            "note": change.get("note", "") if change.get("by") == "architect" else ""}


def code_of(visit: dict) -> str:
    """What the person answers: this visit at this time ("V003 2026-11-28 02:00 PM"). It goes along with every Yes and every press."""
    return f"{visit['visit_id']} {visit['date']} {visit['time']}"


def open_one(architect: str = "", seen: str = "") -> tuple[dict | None, dict | None, list]:
    """(the visit whose suggested time waits for this homeowner, None, all rows) or (None, why there is none, all rows). seen: what stood
    on the card or the screen (code_of): the answer is for exactly that one, or it saves nothing."""
    who, refused = tools.signed_in_homeowner()
    if refused:
        return None, refused, []
    if architect:
        architect, problem = tools.resolve_architect(architect)
        if problem:
            return None, problem, []
    refused = tools.unreadable_records("site_visits.csv") or tools.unreadable_records(FILE)
    if refused:
        return None, refused, []
    rows = tools.read_rows("site_visits.csv")
    if seen:
        visit = next((v for v in rows if v["homeowner_id"] == who.id and v["visit_id"] == seen.partition(" ")[0]), None)
        if visit is None:
            return None, _no("nothing_suggested", "No suggested time waits for the homeowner's answer."), rows
        if visit["status"] != SUGGESTED:
            return None, _no("answered", "This visit request was answered meanwhile. Nothing was saved now.", visit=view(visit)), rows
        if code_of(visit) != seen:
            return None, _no("changed", "The suggested time changed meanwhile. Nothing was saved.", visit=view(visit)), rows
        return visit, None, rows
    mine = [v for v in rows if v["homeowner_id"] == who.id and v["status"] == SUGGESTED]
    named = [v for v in mine if not architect or tools.same(v["architect"], architect)] or mine
    if not named:
        return None, _no("nothing_suggested", "No suggested time waits for the homeowner's answer."), rows
    return min(named, key=lambda v: last_change(v).get("at", "")), None, rows   # the one that has waited longest


def meant(step: str, args: dict, text: str) -> dict:
    """Two suggested times wait, and the person names the day of one of them: "cancel the visit on 4 December" means that one. Without a day
    it is the one that has waited longest. Either way the card shows which one it is before anything is saved."""
    import new_request   # here, because it needs the modules that need this one
    me = accounts.current()
    mine = [v for v in tools.read_rows("site_visits.csv") if me and v["homeowner_id"] == me.id and v["status"] == SUGGESTED]
    named = [v for v in mine if not new_request._other_day(text, v["date"])]
    return dict(args, seen=code_of(named[0])) if step in (ACCEPT, CANCEL) and len(named) == 1 < len(mine) else args


def waits() -> bool:
    """A suggested time waits for the signed-in homeowner."""
    me = accounts.current()
    return bool(me and me.role == "homeowner" and any(v["homeowner_id"] == me.id and v["status"] == SUGGESTED
                                                      for v in tools.read_rows("site_visits.csv")))


def _card(visit: dict, **more) -> dict:
    return {**tools.checked_ok(tools.find_architect_row(visit["architect"]) or {"architect": visit["architect"]}), "visit_card": {**view(visit), **more},
            "seen": code_of(visit)}


def accept(architect: str = "", via: str = "", seen: str = "") -> dict:
    visit, problem, rows = open_one(architect, seen)
    problem = problem or tools.account_closed("architect", visit["architect_id"], visit["architect"])
    if problem:
        return problem
    hours = tools.number(visit, "duration_hours", "site_visits.csv") or tools.UNCLEAR_VISIT_HOURS
    start = tools.slot_moment(visit["date"], visit["time"])
    if not start or start <= tools.current_moment():
        return _no("passed", "The suggested time has already passed. " + order("Ask for another date."), visit=view(visit))
    clash = tools.busy_with(visit["architect"], start, start + timedelta(hours=hours), visit["visit_id"])
    if clash:   # looked at once more: something may have come in between
        return _no("taken", f"{visit['architect']} is busy then: {clash}.", visit=view(visit),
                   nearest_free=nearest_free(visit["architect"], start, hours, visit["visit_id"]))
    if tools.checking.get():
        return _card(visit)
    before = view(visit)
    change = _move(rows, visit, "approved", "homeowner")
    tell(ACCEPT, visit, change, via=via)
    return {"ok": True, "visit_id": visit["visit_id"], "status": "approved", "visit": {**before, "status": "approved"}}


def another(architect: str = "", date_text: str = "", at: str = "", duration_hours=None, via: str = "", seen: str = "") -> dict:
    import new_time   # here, because it needs this module
    if not new_time.answers_suggested(architect, seen):   # no suggested time waits: they want to move a visit themselves (31 December 2026)
        return new_time.ask(new_time.VISIT, architect, date_text, at, duration_hours, via, seen)
    visit, problem, rows = open_one(architect, seen)
    if problem:
        return problem
    try:
        hours = float(duration_hours or visit["duration_hours"])
    except (TypeError, ValueError):
        hours = 0
    start = tools.slot_moment(tools.normalize_date(date_text), at)
    wrong = problem_with(start, hours)
    if wrong:
        return _no("not_possible" if start else "no_date", wrong + " " + order("Ask for a date and a time."), visit=view(visit))
    clash = tools.busy_with(visit["architect"], start, start + timedelta(hours=hours), visit["visit_id"])
    if clash:
        return _no("busy", f"{visit['architect']} is busy then: {clash}.", visit=view(visit), date=f"{start:%Y-%m-%d}", time=f"{start:%I:%M %p}",
                   nearest_free=nearest_free(visit["architect"], start, hours, visit["visit_id"]))
    day, clock = f"{start:%Y-%m-%d}", f"{start:%I:%M %p}"
    if text_of(day, clock) == text_of(visit["date"], visit["time"]) and hours == float(visit["duration_hours"] or 0):
        return _no("same", "This is the suggested time. The homeowner can accept it.", visit=view(visit))
    if tools.checking.get():
        return _card(visit, new_date=day, new_time=clock, duration_hours=f"{hours:g}")
    change = _move(rows, visit, "pending", "homeowner", day, clock, f"{hours:g}")
    tell(ANOTHER, visit, change, via=via)
    return {"ok": True, "visit_id": visit["visit_id"], "status": "pending", "visit": view(visit)}


def cancel(architect: str = "", via: str = "", seen: str = "") -> dict:
    visit, problem, rows = open_one(architect, seen)
    if problem:   # only the answer to a suggested time can be a cancel; everything else goes through the architect, as before
        return dict(problem, why="cancel_elsewhere") if problem.get("why") == "nothing_suggested" else problem
    if tools.checking.get():
        return _card(visit)
    before = view(visit)
    change = _move(rows, visit, CANCELLED, "homeowner")
    tell(CANCEL, visit, change, via=via)
    return {"ok": True, "visit_id": visit["visit_id"], "status": CANCELLED, "visit": {**before, "status": CANCELLED}}


def ensure_file() -> None:
    """At every start: a data folder from before this file gets it, empty."""
    source, path = tools.PROJECT_DIR / "demo_data" / FILE, tools.DATA_DIR / FILE
    if not path.exists() and source.is_file():
        import safe_files
        safe_files.write_text(path, source.read_text(encoding="utf-8").splitlines(keepends=True)[0])


# ---------- what the assistant says ----------
SAY = {   # {a} the architect, {when} a day and a time, {free} free times
    "card_accept": {"english": "{a} suggests {when}. Shall I accept this time for you?",
                    "roman_urdu": "{a} ne {when} ka waqt diya hai. Kya main yeh waqt aap ki taraf se qabool kar loon?",
                    "urdu_script": "{a} نے {when} کا وقت دیا ہے۔ کیا میں یہ وقت آپ کی طرف سے قبول کر لوں؟"},
    "done_accept": {"english": "The site visit with {a} is fixed: {when}. {a} gets an update.",
                    "roman_urdu": "{a} ke saath site visit tay ho gaya: {when}. {a} ko update mil jaye ga.",
                    "urdu_script": "{a} کے ساتھ سائٹ وزٹ طے ہو گیا: {when}۔ انہیں اپ ڈیٹ مل جائے گی۔"},
    "card_another": {"english": "Shall I send {a} your new date, {when}?", "roman_urdu": "Kya main {a} ko aap ki nayi tareekh, {when}, bhej doon?",
                     "urdu_script": "کیا میں {a} کو آپ کی نئی تاریخ، {when}، بھیج دوں؟"},
    "done_another": {"english": "I sent {a} your new date: {when}. It waits for their answer.",
                     "roman_urdu": "Main ne {a} ko aap ki nayi tareekh bhej di: {when}. Ab un ke jawab ka intezar hai.",
                     "urdu_script": "میں نے {a} کو آپ کی نئی تاریخ بھیج دی: {when}۔ اب ان کے جواب کا انتظار ہے۔"},
    "card_cancel": {"english": "Shall I cancel this site visit request with {a}?", "roman_urdu": "Kya main {a} ke saath yeh site visit request cancel kar doon?",
                    "urdu_script": "کیا میں {a} کے ساتھ یہ سائٹ وزٹ کی درخواست منسوخ کر دوں؟"},
    "done_cancel": {"english": "Your site visit request with {a} is cancelled. When you want a visit, just tell me a new date.",
                    "roman_urdu": "{a} ke saath aap ki site visit request cancel ho gayi. Jab visit chahiye ho, mujhe nayi tareekh bata dein.",
                    "urdu_script": "{a} کے ساتھ آپ کی سائٹ وزٹ کی درخواست منسوخ ہو گئی۔ جب وزٹ چاہیے ہو تو مجھے نئی تاریخ بتا دیں۔"},
    "nothing_suggested": {"english": "No suggested time waits for your answer now. When you want a site visit, tell me the date and the time.",
                          "roman_urdu": "Abhi koi diya hua waqt aap ke jawab ka muntazir nahi. Site visit chahiye to mujhe tareekh aur waqt batayein.",
                          "urdu_script": "ابھی کوئی دیا ہوا وقت آپ کے جواب کا منتظر نہیں۔ سائٹ وزٹ چاہیے تو مجھے تاریخ اور وقت بتائیں۔"},
    "cancel_elsewhere": {"english": "I can cancel a site visit request only while a time your architect suggested waits for your answer. To call off "
                                    "anything else, please ask your architect.",
                         "roman_urdu": "Main site visit request sirf tab cancel kar sakta hoon jab architect ka diya hua waqt aap ke jawab ka muntazir "
                                       "ho. Baqi kuch cancel karwane ke liye barah-e-karam apne architect se kahein.",
                         "urdu_script": "میں سائٹ وزٹ کی درخواست صرف تب منسوخ کر سکتا ہوں جب آرکیٹیکٹ کا دیا ہوا وقت آپ کے جواب کا منتظر ہو۔ باقی کچھ منسوخ "
                                        "کروانے کے لیے براہ کرم اپنے آرکیٹیکٹ سے کہیں۔"},
    "changed": {"english": "This changed meanwhile, so nothing was saved. {a} suggests {when} now. If it suits you, write: I accept the time.",
                "roman_urdu": "Is dauran yeh badal gaya, is liye kuch save nahi hua. Ab {a} ka diya hua waqt {when} hai. Agar theek hai to likhein: "
                              "yeh waqt qabool hai.",
                "urdu_script": "اس دوران یہ بدل گیا، اس لیے کچھ محفوظ نہیں ہوا۔ اب {a} کا دیا ہوا وقت {when} ہے۔ اگر ٹھیک ہے تو لکھیں: مجھے یہ وقت قبول ہے۔"},
    "answered": {"english": "This site visit request was answered already, so nothing was saved now. To see how it stands, write: show my site visits.",
                 "roman_urdu": "Is site visit request ka jawab pehle hi diya ja chuka hai, is liye ab kuch save nahi hua. Haalat dekhne ke liye likhein: "
                               "meri site visits dikhao.",
                 "urdu_script": "اس سائٹ وزٹ کی درخواست کا جواب پہلے ہی دیا جا چکا ہے، اس لیے اب کچھ محفوظ نہیں ہوا۔ حالت دیکھنے کے لیے لکھیں: میری "
                                "سائٹ وزٹس دکھاؤ۔"},
    "passed": {"english": "The time that {a} suggested, {when}, has passed already. Please give me another date.",
               "roman_urdu": "{a} ka diya hua waqt, {when}, guzar chuka hai. Barah-e-karam koi aur tareekh batayein.",
               "urdu_script": "{a} کا دیا ہوا وقت، {when}، گزر چکا ہے۔ براہ کرم کوئی اور تاریخ بتائیں۔"},
    "taken": {"english": "{a} is not free at {when} any more.{free} Please choose another time.",
              "roman_urdu": "{a} ab {when} ko free nahi hain.{free} Barah-e-karam koi aur waqt chunein.",
              "urdu_script": "{a} اب {when} کو فارغ نہیں ہیں۔{free} براہ کرم کوئی اور وقت چنیں۔"},
    "busy": {"english": "{a} is not free at {when}.{free} Which time shall I send?",
             "roman_urdu": "{a} {when} ko free nahi hain.{free} Kaun sa waqt bhejoon?",
             "urdu_script": "{when} کو {a} فارغ نہیں ہیں۔{free} کون سا وقت بھیجوں؟"},
    "no_date": {"english": "Which date and time shall I send to {a} instead? For example: 5 December at 11 AM.",
                "roman_urdu": "Main {a} ko kaun si tareekh aur waqt bhejoon? Misaal: 5 December ko 11 AM.",
                "urdu_script": "میں {a} کو کون سی تاریخ اور وقت بھیجوں؟ مثال: 5 دسمبر کو 11 AM۔"},
    "not_possible": {"english": "That time is not possible. A visit is from tomorrow on, between 9 AM and 6 PM, and lasts 1 to 4 hours. Which date and time "
                                "shall I send to {a}?",
                     "roman_urdu": "Yeh waqt mumkin nahi. Visit kal se aage, 9 AM aur 6 PM ke darmiyan, 1 se 4 ghante ka hota hai. Main {a} ko kaun si "
                                   "tareekh aur waqt bhejoon?",
                     "urdu_script": "یہ وقت ممکن نہیں۔ وزٹ کل سے آگے، صبح 9 سے شام 6 بجے کے درمیان، 1 سے 4 گھنٹے کا ہوتا ہے۔ میں {a} کو کون سی تاریخ اور "
                                    "وقت بھیجوں؟"},
    "same": {"english": "That is the time {a} suggested. If it suits you, write: I accept the time.",
             "roman_urdu": "Yeh wahi waqt hai jo {a} ne diya hai. Agar theek hai to likhein: main yeh waqt qabool karta hoon.",
             "urdu_script": "یہ وہی وقت ہے جو {a} نے دیا ہے۔ اگر ٹھیک ہے تو لکھیں: مجھے یہ وقت قبول ہے۔"},
}
FREE = {"english": " Free times nearby: {times}.", "roman_urdu": " Qareeb ke free auqaat: {times}.", "urdu_script": " قریب کے فارغ اوقات: {times}۔"}


DAY_AND_TIME = {"english": "{d} at {t}", "roman_urdu": "{d}, {t}", "urdu_script": "{d}، {t}"}


def spoken(day: str, at: str, language: str) -> str:
    """'4 December at 10:00 AM' in the person's language."""
    return DAY_AND_TIME[language].format(d=reply_rules.spoken_day(day, language), t=reply_rules.clock(at)) if day else ""


def free_words(times: list[str], language: str) -> str:
    """The free times as people say them, each day once: '2 December at 11:00 AM, 11:30 AM or 12:00 PM'."""
    word = {"english": "or", "roman_urdu": "ya", "urdu_script": "یا"}[language]
    days: dict = {}
    for text in times:
        day, at = text.split(" at ", 1)
        days.setdefault(day, []).append(reply_rules.clock(at))
    said = []
    for day, clocks in days.items():
        if language == "urdu_script":   # a word between two English times keeps them in their order
            together = f" {word} ".join(clocks)
        else:
            together = f" {word} ".join([", ".join(clocks[:-1]), clocks[-1]] if len(clocks) > 1 else clocks)
        said.append(DAY_AND_TIME[language].format(d=reply_rules.spoken_day(day, language), t=together))
    return (f" {word} " if language == "urdu_script" else "; ").join(said)


def line(event: dict, language: str) -> str:
    """What the person reads for the result of one of the three steps, or '' when another lock stopped it."""
    step, result = event.get("name"), event.get("result") or {}
    language = language if language in FREE else "english"
    if step not in STEPS or result.get("already_done"):
        return ""
    if step == ANOTHER:
        import new_time
        if new_time.said_here(result):
            return new_time.line(event, language)
    card = (result.get("pending") or {}).get("visit_card") if result.get("needs_confirmation") else None
    v = card or result.get("visit") or {}
    kind = f"card_{step.split('_')[2]}" if card else f"done_{step.split('_')[2]}" if result.get("ok") else result.get("why", "")
    if kind not in SAY:
        return ""
    day, at = (result.get("date"), result.get("time")) if kind == "busy" else (v.get("new_date") or v.get("date"), v.get("new_time") or v.get("time"))
    times = result.get("nearest_free") or []
    return SAY[kind][language].format(a=v.get("architect", ""), when=spoken(day, at, language),
                                      free=FREE[language].format(times=free_words(times, language)) if times else "")
