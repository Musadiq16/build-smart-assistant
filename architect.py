# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Build Smart: the architect side, for the demo screen. No AI here.

The architect answers requests and writes visit reports here. The agent is only the homeowner's
assistant, so this module plays the architect's part for the demo: the same
records, fixed rules in Python, and a notification to the homeowner for every decision.
The architect page of the screen (architect_page.py) calls these functions when a person
clicks Accept, Reject, Approve or Send.

Every function returns {"ok": True, "message": ...} or {"ok": False, "error": ...}, like the
agent's tools, and never writes anything when a rule says no.
"""
import contextlib
import functools
from datetime import date, timedelta
from pathlib import Path

import accounts
import activity
import error_path
import safe_files
import tools
import updates   # phase 9b-2: the notices between a homeowner and an architect
from tools import (append_row, error, find_architect_row, locked, next_id, notify, now_text, read_rows,
                   same, slot_moment, today, write_rows)

MAX_NOTE = 450                       # the app's agreement note box: 0/450 characters
MAX_PDF_BYTES = 10 * 1024 * 1024     # 10 MB, like the homework form's upload limit
MIN_FEE, MAX_FEE = 10_000, 100_000_000
MIN_MONTHS, MAX_MONTHS = 1, 36


def file_problem(what: str, relative: str, problem: Exception) -> dict:
    """
    Phase 5: a PDF or photo that could not be made or saved. "Open in another program" only when the
    old file could not be replaced (safe_files.FileInUse); every other failure gets the general message.
    Both are recorded in the error path. Nothing was sent, so the architect can press the button again.
    """
    in_use = isinstance(problem, safe_files.FileInUse)
    error_path.record("file_in_use" if in_use else "file_not_saved",
                      f"{relative}: {type(problem).__name__}: {problem}", saved=False)
    if in_use:
        text = (f"The {what} could not be saved, because the old file {relative} is open in another program "
                "(for example a PDF viewer). Close it and press the button again. Nothing was sent.")
    else:
        text = (f"The {what} could not be saved ({type(problem).__name__}). Nothing was sent. Please press the "
                "button again. If it happens again, the team can see the error in the admin panel (Errors tab).")
    return {"ok": False, "error": text, "failed": True}


def records_problem(what: str, problem: OSError, saved: list[str]) -> dict:
    """
    Phase 9b (F20): a records file (CSV) could not be saved, for example because it is open in Excel. A plain
    message instead of a crash of the page, recorded once in the error path, and it says what was saved before.
    """
    in_use = isinstance(problem, PermissionError)   # safe_files.FileInUse is one
    file_name = Path(str(getattr(problem, "filename", "") or "")).name
    file_name = file_name if file_name.endswith(".csv") else "a records file"
    before = (f" Saved before the problem: {', '.join(saved)}. Check the item before you press again."
              if saved else " Nothing was saved.")
    error_path.record("file_in_use" if in_use else "file_not_saved",
                      f"{what}: {file_name}: {type(problem).__name__}: {problem}",
                      "The architect was told in plain words" + (" what was saved." if saved else "."),
                      saved=bool(saved))
    if in_use:
        text = (f"The {what} could not be saved, because {file_name} is open in another program (for example "
                f"Excel). Close it and press the button again.{before}")
    else:
        text = (f"The {what} could not be saved ({type(problem).__name__}).{before} If it happens again, the team "
                "can see the error in the admin panel (Errors tab).")
    return {"ok": False, "error": text, "failed": True}


def saves_safely(what: str):
    """
    Phase 9b (F20): an architect-side action whose records file cannot be saved (open in Excel, or another file
    problem) returns a plain error instead of a Python traceback on the page or the email approval page. Put it
    under @activity.action, so the activity log records the action as failed.
    """
    def wrap(func):
        @functools.wraps(func)
        def run(*args, **kwargs):
            token = tools.files_saved.set([])
            try:
                return func(*args, **kwargs)
            except OSError as problem:
                return records_problem(what, problem, list(tools.files_saved.get()))
            finally:
                tools.files_saved.reset(token)
        return run
    return wrap


NOT_ARCHITECT = "Please sign in as an architect first. Nothing was changed."


def _who(architect: str = ""):
    """
    Phase 9b (S1): (the signed-in architect's name as saved, None) or (None, error). The architect is the login of this
    session. A name passed in is only a check: if it names someone else, nothing happens (X cannot act as Y).
    """
    me = accounts.current()
    if me is None or me.role != "architect":
        return None, error(NOT_ARCHITECT)
    row = next((r for r in read_rows("architects.csv") if r.get("architect_id") == me.id), None)
    if not row:
        return None, error("This login has no architect on Build Smart. Please tell the Build Smart team.")
    if architect and not same(architect, row["architect"]):
        return None, error("That is not your account. Nothing was changed.")
    return row["architect"], None


def my_id() -> str:
    """The signed-in architect's ID ('' when nobody is)."""
    me = accounts.current()
    return me.id if me is not None and me.role == "architect" else ""


def _save(file_name: str, rows: list[dict]) -> None:
    if rows:   # phase 9b (F9): an empty list has no columns to write (the file is left as it is)
        write_rows(file_name, rows, list(rows[0].keys()))


DECISION_FIELDS = ["decision_id", "kind", "item_id", "architect", "architect_id", "decision", "via", "reason",
                   "decided_at"]


@locked   # review fix B1: read, check, new ID and write in one lock
def log_decision(kind: str, item_id: str, architect: str, decision: str, via: str, reason: str = "") -> None:
    """
    Version 7: every decision of the architect, and where it was made: on the architect side of
    the app ("screen") or with the buttons in the email ("email"). The record of who said yes.
    """
    if not (tools.DATA_DIR / "decisions.csv").exists():  # an older data folder
        write_rows("decisions.csv", [], DECISION_FIELDS)
    append_row("decisions.csv", {"decision_id": next_id(read_rows("decisions.csv"), "decision_id", "D"),
                                 "kind": kind, "item_id": item_id, "architect": architect,
                                 "architect_id": my_id(), "decision": decision, "via": via if via in ("screen", "email") else "screen",
                                 "reason": reason, "decided_at": now_text()})


def _mine(rows: list[dict], key: str, item_id: str, architect: str):
    """(the row, None) or (None, error) for an item that must belong to this architect."""
    found = [r for r in rows if same(r[key], item_id)]
    row = found[0] if found else None
    if not row:
        return None, error(f"There is no request {item_id}.")
    if len(found) > 1:   # phase 5, part 2: a duplicate ID made by hand: nobody answers it until the file is fixed
        return None, error(f"{item_id} appears twice in {key.split('_')[0]} records, so it cannot be answered now. "
                           "Nothing was saved. The Build Smart team can see it in the admin panel (Data check).")
    if row.get("architect_id") != my_id() or not my_id():   # phase 9b: by ID, never by name
        return None, error(f"Request {item_id} is not yours. Nothing was changed.")
    return row, None


def _closed(row: dict) -> dict | None:
    """The refusal when the team has closed the account of this homeowner. Rejecting still works, so nothing stays on the list."""
    return tools.account_closed("homeowner", row["homeowner_id"], row["homeowner_name"])


def _for_the_architect(refused: dict) -> dict:
    """A refusal of tools.py ends with what Gemini shall say in the chat; here a person reads it, so that line goes."""
    return dict(refused, error=refused["error"].replace(tools.TELL_KINDLY, "Please try again later."))


def _tell(row: dict, event: str, via: str = "screen", **values) -> None:
    """
    The two notices of an action of the architect (phase 9b-2, updates.py): a new one for the homeowner of this record and a
    "done" one, already read, for the architect. Saved with their IDs (phase 9b), never found again by name.
    """
    updates.emit(event, row, via=via, **values)


def saved_notice(homeowner: str) -> str:
    """
    Phase 9a (P26): what really happens after an answer, and no more. A line is saved in notifications.csv; nothing is sent by email or
    SMS. Phase 9b-2: the homeowner sees it in their Updates list, at the top of the chat as New updates when they log in,
    and with a toast if they are logged in at that moment.
    """
    return f"{homeowner} sees it as a new update in the chat."


def months_text(months: int) -> str:
    return f"{months} month" if months == 1 else f"{months} months"


# ---------- what is waiting for this architect ----------

WAITING = ("consultations", "new_times", "hire_requests", "agreements_to_send", "visit_requests", "reports_to_write")


def _tables() -> dict:
    """The files the architect side lists, read once."""
    return {"consultations": read_rows("consultations.csv"), "hires": read_rows("hire_requests.csv"),
            "agreements": read_rows("agreements.csv"), "visits": read_rows("site_visits.csv"),
            "reports": read_rows("site_visit_reports.csv"), "notifications": read_rows("notifications.csv"),
            "confirmations": read_rows("meeting_confirmations.csv"), "time_changes": read_rows("time_changes.csv")}


def _inbox_from(name: str, t: dict) -> dict:
    """The signed-in architect's inbox (name as saved), from files already read. Rows are the architect's by ID."""
    import new_time   # here, because it needs this module
    me = my_id()
    has_agreement = {a["hire_request_id"] for a in t["agreements"] if a["status"] in ("sent", "accepted")}
    reported = {r["visit_id"] for r in t["reports"]}
    mine = [v for v in t["visits"] if v.get("architect_id") == me]
    approved = [v for v in mine if v["status"] == "approved" and v["visit_id"] not in reported]
    return {"ok": True, "architect": name,
            "consultations": [c for c in t["consultations"]
                              if c.get("architect_id") == me and c["status"] == "pending"],
            # 31 December 2026: another time that a homeowner asks for, for a meeting or a visit that is fixed already
            "new_times": [c for c in t["time_changes"] if c.get("architect_id") == me and new_time.is_open(c)],
            # Phase 9a: every accepted consultation with no confirmation yet. Only the architect's confirmation opens
            # hiring (a past date no longer does), and the button works from the meeting's start time.
            "meetings_to_confirm": [c for c in t["consultations"]
                                    if c.get("architect_id") == me and c["status"] == "accepted"
                                    and not tools.confirmation_of(c, t["confirmations"])],
            # Phase 9a: the meetings this architect confirmed, newest first, so the confirmation is visible
            "confirmed_meetings": [m for m in reversed(t["confirmations"]) if m.get("architect_id") == me][:10],
            "hire_requests": [h for h in t["hires"] if h.get("architect_id") == me and h["status"] == "pending"],
            "agreements_to_send": [h for h in t["hires"] if h.get("architect_id") == me
                                   and h["status"] == "accepted" and h["request_id"] not in has_agreement],
            "visit_requests": [v for v in mine if v["status"] == "pending"],
            "reports_to_write": [v for v in approved if date.fromisoformat(v["date"]) <= today()],
            # Approved visits whose day is still ahead. They do not wait for anybody, but an architect who has been there already
            # can write the report (30 December 2026).
            "upcoming_visits": sorted((v for v in approved if date.fromisoformat(v["date"]) > today()),
                                      key=lambda v: (v["date"], v["visit_id"])),   # the nearest day first
            "notifications": [n for n in t["notifications"]
                              if n["to_role"] == "architect" and n.get("to_id") == me
                              and n.get("direction") != "done"][-5:]}


def inbox(architect: str = "") -> dict:
    """Everything the signed-in architect has to answer or send, as the architect side of the app lists it."""
    name, problem = _who(architect)
    if problem:
        return problem
    return _inbox_from(name, _tables())


def how_many(box: dict) -> int:
    """How many things wait in this inbox. A visit whose homeowner asks for another time is one thing, also when its day has come."""
    asked = {w["item_id"] for w in box["new_times"]}
    return sum(len(box[k]) for k in WAITING) - sum(v["visit_id"] in asked for v in box["reports_to_write"])


def waiting_count(architect: str = "") -> int:
    box = inbox(architect)
    return how_many(box) if box.get("ok") else 0


# ---------- consultations (the architect accepts or rejects) ----------

@activity.action("answer_consultation", role="architect")   # phase 4: logged, in the data lock (B1)
@saves_safely("answer to the consultation")   # phase 9b (F20): a CSV open in Excel is a plain message
def answer_consultation(architect: str, consultation_id: str, decision: str, via: str = "screen") -> dict:
    name, problem = _who(architect)
    if problem:
        return problem
    if decision not in ("accept", "reject"):
        return error("The decision must be accept or reject.")
    rows = read_rows("consultations.csv")
    c, problem = _mine(rows, "consultation_id", consultation_id, name)
    if problem:
        return problem
    if c["status"] != "pending":
        return error(f"Consultation {consultation_id} was already {c['status']}.")
    if decision == "accept" and (closed := _closed(c)):
        return closed
    when = f"{c['date']} at {c['time']}"
    if decision == "accept" and tools.is_past(c["date"], c["time"]):
        return error(f"The meeting time ({when}) has already passed, so it cannot be accepted. "
                     "Reject it, and the homeowner can book a new time.")
    c["status"] = "accepted" if decision == "accept" else "rejected"
    _save("consultations.csv", rows)
    freed = False
    if decision == "reject":
        # The slot opens again for other homeowners, if it is still ahead.
        slots = read_rows("consultation_slots.csv")
        for s in slots:
            if same(s["architect"], name) and s["date"] == c["date"] and s["time"] == c["time"] \
                    and s["status"] == "booked" and not tools.is_past(s["date"], s["time"]):
                s["status"] = "free"
                freed = True
        if freed:   # phase 9b (F9): an empty slot file crashed here, after the rejection was saved
            _save("consultation_slots.csv", slots)
    _tell(c, "consultation_accepted" if decision == "accept" else "consultation_rejected", via, when=when,
          cid=consultation_id)
    log_decision("consultation", consultation_id, name, decision, via)
    if decision == "accept":
        after = (" After the meeting, press Meeting held (from the meeting's start time): only then can the "
                 "homeowner send a hire request.")
    elif freed:
        after = " The time slot is free again."
    elif tools.is_past(c["date"], c["time"]):
        after = " The meeting time has passed, so its slot is not opened again."
    else:
        after = ""
    return {"ok": True, "message": f"Consultation {consultation_id} with {c['homeowner_name']} on {when} "
                                   f"is {c['status']}. {saved_notice(c['homeowner_name'])}" + after}


@activity.action("mark_meeting_held", role="architect")   # phase 4: logged, in the data lock (B1)
@saves_safely("note that the meeting was held")   # phase 9b (F20): a CSV open in Excel is a plain message
def mark_meeting_held(architect: str, consultation_id: str, via: str = "screen") -> dict:
    """
    Phase 9a (P22, P23): the architect's confirmation that the consultation meeting took place. It is the only thing that
    opens hiring. It is saved as a row in meeting_confirmations.csv (the consultation, who confirmed and when), and the
    consultation keeps its own status ("accepted"). Only the consultation's own architect can confirm it, and only from
    the meeting's start time (the app's time, so a demo date works), never days ahead.
    """
    name, problem = _who(architect)
    if problem:
        return problem
    rows = read_rows("consultations.csv")
    c, problem = _mine(rows, "consultation_id", consultation_id, name)
    if problem:
        return problem
    if tools.confirmation_of(c):
        return error(f"The meeting {consultation_id} was already confirmed as held. Nothing was changed.")
    if c["status"] != "accepted":
        return error(f"Consultation {consultation_id} is {c['status']}. Only an accepted consultation "
                     "can be marked as held.")
    if not tools.is_past(c["date"], c["time"]):
        return error(f"The meeting {consultation_id} is on {c['date']} at {c['time']}. Meeting held can be pressed "
                     "from the meeting's start time, after you have met the homeowner. Nothing was saved.")
    refused = tools.unreadable_records("meeting_confirmations.csv")
    if refused:
        return _for_the_architect(refused)
    confirmations = read_rows("meeting_confirmations.csv")
    confirmation_id = next_id(confirmations, "confirmation_id", "M")
    append_row("meeting_confirmations.csv", {
        "confirmation_id": confirmation_id, "consultation_id": c["consultation_id"],
        "homeowner_name": c["homeowner_name"], "homeowner_id": c["homeowner_id"], "architect": c["architect"],
        "architect_id": c["architect_id"], "meeting_date": c["date"],
        "meeting_time": c["time"], "confirmed_by": name, "confirmed_at": now_text(),
        "via": via if via in ("screen", "email") else "screen"})
    _tell(c, "meeting_held", via, cid=consultation_id)
    log_decision("consultation", consultation_id, name, "meeting held", via)
    return {"ok": True, "confirmation_id": confirmation_id,
            "message": f"The meeting {consultation_id} with {c['homeowner_name']} is confirmed as held "
                       f"({confirmation_id}). {saved_notice(c['homeowner_name'])} They can now send a hire request."}


# ---------- hire requests ----------

@activity.action("answer_hire_request", role="architect")   # phase 4: logged, in the data lock (B1)
@saves_safely("answer to the hire request")   # phase 9b (F20): a CSV open in Excel is a plain message
def answer_hire_request(architect: str, request_id: str, decision: str, via: str = "screen") -> dict:
    name, problem = _who(architect)
    if problem:
        return problem
    if decision not in ("accept", "reject"):
        return error("The decision must be accept or reject.")
    rows = read_rows("hire_requests.csv")
    h, problem = _mine(rows, "request_id", request_id, name)
    if problem:
        return problem
    if h["status"] != "pending":
        return error(f"Hire request {request_id} was already {h['status']}.")
    if decision == "accept" and (closed := _closed(h)):
        return closed
    h["status"] = "accepted" if decision == "accept" else "rejected"
    _save("hire_requests.csv", rows)
    log_decision("hire_request", request_id, name, decision, via)
    if decision == "accept":
        _tell(h, "hire_accepted", via, hid=request_id)
        return {"ok": True, "message": f"Hire request {request_id} from {h['homeowner_name']} is accepted. "
                                       "Next: send the agreement."}
    _tell(h, "hire_rejected", via, hid=request_id)
    return {"ok": True, "message": f"Hire request {request_id} from {h['homeowner_name']} is rejected. "
                                   f"{saved_notice(h['homeowner_name'])}"}


# ---------- the agreement (upload the agreement, set the price, add a note) ----------

def file_name_for(item_id: str, homeowner: str) -> str:
    """A001 + 'Hamid Raza' -> 'A001_Hamid_Raza.pdf' (letters and digits only)."""
    words = "".join(ch if ch.isalnum() else " " for ch in homeowner).split()
    return f"{item_id}_{'_'.join(words) or 'homeowner'}.pdf"


def check_agreement(architect: str, request_id: str, title: str, final_cost_pkr, months,
                    note: str = "") -> dict:
    """The rules for a new agreement. {"ok": True, ...the clean values} or an error."""
    name, problem = _who(architect)
    if problem:
        return problem
    hires = read_rows("hire_requests.csv")
    h, problem = _mine(hires, "request_id", request_id, name)
    if problem:
        return problem
    if h["status"] != "accepted":
        return error(f"Hire request {request_id} is {h['status']}. Accept it before sending an agreement.")
    refused = (_closed(h) or tools.unreadable_records("agreements.csv")   # part 2b: one agreement per hire request needs this file
               or tools.unreadable_match("agreements.csv", {"hire_request_id": request_id}, ("sent", "accepted")))
    if refused:   # part 3 (gap 1): a row of this hire request that could not be read counts too
        return _for_the_architect(refused)
    for a in read_rows("agreements.csv"):
        if a["hire_request_id"] == request_id and a["status"] in ("sent", "accepted"):
            return error(f"Agreement {a['agreement_id']} for this hire request is already {a['status']}.")
    title = " ".join((title or "").split())
    if not title:
        return error("The project title is missing.")
    if len(title) > 100:
        return error("The project title is longer than 100 characters.")
    if final_cost_pkr in (None, ""):   # 30 December 2026: the form starts empty, so nobody sends a cost or a time they did not choose
        return error("Write the final cost in rupees, for example 480000.")
    if months in (None, ""):
        return error("Choose the timeline in months.")
    try:
        fee = int(str(final_cost_pkr).replace(",", "").strip())
    except ValueError:
        return error("The final cost must be a whole number of rupees, like 480000.")
    if not MIN_FEE <= fee <= MAX_FEE:
        return error(f"The final cost must be between {MIN_FEE:,} and {MAX_FEE:,} PKR.")
    try:
        months = int(months)
    except (TypeError, ValueError):
        return error("The timeline must be a number of months.")
    if not MIN_MONTHS <= months <= MAX_MONTHS:
        return error(f"The timeline must be {MIN_MONTHS} to {MAX_MONTHS} months.")
    note = (note or "").strip()
    if len(note) > MAX_NOTE:
        return error(f"The note is longer than {MAX_NOTE} characters.")
    return {"ok": True, "architect": name, "hire": h, "title": title, "fee": fee, "months": months,
            "note": note}


@activity.action("send_agreement", role="architect")   # phase 4: logged, in the data lock (B1)
@saves_safely("agreement")   # phase 9b (F20): a CSV open in Excel is a plain message
def send_agreement(architect: str, request_id: str, title: str, final_cost_pkr, months,
                   note: str = "", pdf_bytes: bytes | None = None, building: str | None = "house") -> dict:
    """
    Send the agreement to the homeowner: a new row in agreements.csv (status sent) and its PDF.
    pdf_bytes is the architect's own PDF. Without it, the PDF is made from the Build Smart
    template (the PCATP agreement format, see agreement_pdf.py) with these values.
    """
    checked = check_agreement(architect, request_id, title, final_cost_pkr, months, note)
    if not checked.get("ok"):
        return checked
    if pdf_bytes is None and not building:
        return error("Choose the kind of building. The agreement PDF names it.")
    if pdf_bytes is not None:
        if not pdf_bytes.startswith(b"%PDF"):
            return error("The uploaded file is not a PDF.")
        if len(pdf_bytes) > MAX_PDF_BYTES:
            return error("The PDF is larger than 10 MB.")
    name, h = checked["architect"], checked["hire"]
    rows = read_rows("agreements.csv")
    agreement_id = next_id(rows, "agreement_id", "A")
    relative = f"agreements/{file_name_for(agreement_id, h['homeowner_name'])}"
    path = tools.FILES_DIR / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    row = {"agreement_id": agreement_id, "homeowner_name": h["homeowner_name"], "homeowner_id": h["homeowner_id"],
           "architect": name, "architect_id": h["architect_id"],
           "hire_request_id": request_id, "project_title": checked["title"],
           "final_cost_pkr": str(checked["fee"]), "timeline": months_text(checked["months"]),
           "note": checked["note"], "pdf_file": relative, "status": "sent", "sent_at": now_text(),
           "delivered_at": "", "decided_at": ""}
    try:
        if pdf_bytes is None:
            import agreement_pdf  # only needed here, so the agent itself never loads the PDF library
            # Phase 9a (P24): the project's city is not the architect's city (a homeowner may hire from another
            # city), so the agreement never takes a city or an authority from the architect.
            # Phase 9b-2: the city is the one the homeowner gave in the hire request. A city outside the list gets the
            # general wording ("the building authority of the project city").
            pdf_bytes = agreement_pdf.make(row, building, h.get("project_city", ""),
                                           other=tools.is_other_city(h.get("project_city", "")))
        safe_files.write_bytes(path, pdf_bytes)   # phase 5: a temporary file, then one replace
    except Exception as problem:  # noqa: BLE001  (any PDF problem: nothing is sent, and the screen goes on)
        return file_problem("agreement PDF", relative, problem)
    try:
        append_row("agreements.csv", row)
    except OSError:   # phase 9b (F20): no agreement row, so its new PDF is removed again (no file left behind)
        with contextlib.suppress(OSError):
            path.unlink()
        raise
    _tell(h, "agreement_sent", aid=agreement_id, hid=h["request_id"], fee=f"{checked['fee']:,}", timeline=row["timeline"])
    return {"ok": True, "agreement_id": agreement_id, "pdf_file": relative,
            "message": f"Agreement {agreement_id} is sent to {h['homeowner_name']}: {checked['fee']:,} PKR, "
                       f"{row['timeline']}. The homeowner can open it in the chat and accept or reject it."}


# ---------- site visit requests ----------

def visit_passed(visit: dict) -> bool:
    """A visit whose day has passed (or whose date cannot be read): it can only be rejected. Phase 9c: the screen and
    the email's page use it too, so they offer no Approve that would be refused."""
    start = slot_moment(visit.get("date", ""), visit.get("time", ""))
    return not start or start.date() < today()


@activity.action("answer_visit", role="architect")   # phase 4: logged, in the data lock (B1)
@saves_safely("answer to the site visit request")   # phase 9b (F20): a CSV open in Excel is a plain message
def answer_visit(architect: str, visit_id: str, decision: str, reason: str = "",
                 via: str = "screen", seen: str = "") -> dict:
    """
    Approve or reject a site visit request. Version 7: the same rules whether the architect answers
    on the architect side of the app (via "screen") or with the buttons in the email (via "email");
    the first answer counts, because only a pending request can be answered.
    seen (27 December 2026): the visit and the date that stood on the screen (visit_time.code_of). A homeowner can have given a
    new date meanwhile; then nothing is saved. An email of the old date has its own check (email_approval.py).
    """
    name, problem = _who(architect)
    if problem:
        return problem
    if decision not in ("approve", "reject"):
        return error("The decision must be approve or reject.")
    rows = read_rows("site_visits.csv")
    v, problem = _mine(rows, "visit_id", visit_id, name)
    if problem:
        return problem
    if v["status"] != "pending":
        state = v["status"]
        return error(f"Visit request {visit_id} is already {state}.")
    if decision == "approve" and (closed := _closed(v)):
        return closed
    start = slot_moment(v["date"], v["time"])
    when = f"{v['date']} at {v['time']}"
    if seen and seen != f"{visit_id} {v['date']} {v['time']}":
        return error(f"This request changed meanwhile: {v['homeowner_name']} asks for {when} now. Nothing was saved. Please look at it again.")
    reason = " ".join((reason or "").split())
    if len(reason) > 200:
        return error("The reason is longer than 200 characters.")
    if decision == "approve":
        if visit_passed(v):
            return error(f"The visit date ({when}) has passed. Suggest another time, or reject it.")
        hours = tools.number(v, "duration_hours", "site_visits.csv")
        if hours is None:   # review fix L6: this request's own duration is broken
            return error(f"Visit request {visit_id} has a broken duration in the records, so it cannot be "
                         "approved now. Nothing was saved. The team was told.")
        end = start + timedelta(hours=hours)
        # Phase 5, part 3 (gap 2): the same holds as the slot calendar (tools.visit_times), so an approved visit row
        # that could not be read (a broken time, status or date) still blocks its time. A broken duration counts as
        # 3 hours busy (phase 5, part 2).
        # 27 December 2026: also a time this architect suggested to somebody and that still waits for the answer.
        for hold in tools.visit_times(name, ("approved", "suggested"), leave_out=visit_id, visits=rows):
            if hold["start"] < end and start < hold["end"]:
                other = (f"{hold['visit_id']} on {hold['date']} at {hold['time']}" if hold["read"]
                         else tools.unread_visit_text(hold))
                return error(f"You already have an approved visit then, or a time you suggested: {other}. Suggest another time for this one, or "
                             "reject it with a reason.")
    v["status"] = "approved" if decision == "approve" else "rejected"
    v["replied_at"] = now_text()
    _save("site_visits.csv", rows)
    log_decision("site_visit", visit_id, name, decision, via, reason)
    by_email = " (answered with the buttons in the email)" if via == "email" else ""
    if decision == "approve":
        _tell(v, "visit_approved", via, when=when, vid=visit_id)
        return {"ok": True, "message": f"Visit {visit_id} on {when} is approved{by_email}. "
                                       f"{saved_notice(v['homeowner_name'])}" + (" After the visit, create the report on the architect side."
                                                                                if via == "email" else "")}
    _tell(v, "visit_rejected", via, when=when, vid=visit_id, reason=reason)
    return {"ok": True, "message": f"Visit {visit_id} on {when} is rejected{by_email}. "
                                   f"{saved_notice(v['homeowner_name'])}" + (" Your reason stands there too." if reason else "")}


# ---------- the site visit report (the app's Send Report screen) ----------

REPORT_TYPES = ["Site Visit", "Progress Inspection", "Quality Assessment"]
PHASES = ["Site preparation", "Foundation", "Plinth", "Structural Work", "Roofing Work", "Brickwork",
          "Plumbing and Electrical", "Finishing", "Handover"]
MAX_PHOTOS = 6
PHOTO_TYPES = (".jpg", ".jpeg", ".png")
PHOTO_FORMATS = ("JPEG", "PNG")   # what is really in the file, whatever its name says: no other reader is ever started
MAX_PIXELS = 100_000_000   # a small file can hold a giant picture that fills the memory when the PDF is made


def check_photos(photos) -> str:
    """'' if the photos are fine, else what is wrong. photos: [(file name, bytes), ...]."""
    if len(photos) > MAX_PHOTOS:
        return f"Add at most {MAX_PHOTOS} photos."
    from PIL import Image  # comes with Streamlit
    from io import BytesIO
    for name, data in photos:
        if not name.lower().endswith(PHOTO_TYPES):
            return f"{name} is not a JPG or PNG photo."
        if len(data) > MAX_PDF_BYTES:
            return f"{name} is larger than 10 MB."
        try:
            with Image.open(BytesIO(data), formats=PHOTO_FORMATS) as im:
                if im.width * im.height > MAX_PIXELS:
                    return f"{name} has more than {MAX_PIXELS // 1_000_000} million pixels. Please add a smaller copy of it."
                im.verify()
        except Exception:
            return f"{name} is not a photo that can be opened."
    return ""


def visit_days(v: dict) -> tuple:
    """(the first, the last) day on which an approved visit can have taken place: from the day it was asked for until today."""
    planned = date.fromisoformat(v["date"])
    try:
        asked = date.fromisoformat((v.get("created_at") or "")[:10])
    except ValueError:
        asked = planned
    return min(asked, planned, today()), today()


def visit_to_report(architect: str, visit_id: str, day: str = "", hours: str = "") -> tuple:
    """
    (the architect's name, every visit, this visit, every report, None), or (..., error): a report is written by the architect of
    an approved visit, when they have been there, and once. The draft (report_drafts.py) follows the same rule.

    30 December 2026: the architect says on which day they were there and for how long, as in the design's Send Report form. So a
    report never waits for the planned day, and nobody else decides a date. Without a day it is the planned one, once that has come.
    The visit in the answer has this day and duration; nothing is saved here.
    """
    nothing = (None, [], None, [])
    name, problem = _who(architect)
    if problem:
        return *nothing, problem
    visits = read_rows("site_visits.csv")
    v, problem = _mine(visits, "visit_id", visit_id, name)
    if problem:
        return *nothing, problem
    if v["status"] != "approved":
        return *nothing, error(f"Visit {visit_id} is {v['status']}. A report is written for an approved visit.")
    first, last = visit_days(v)
    try:
        when = date.fromisoformat(str(day or v["date"]))
        number = float(hours or 0)
    except ValueError:
        return *nothing, error("Choose the day of the visit and how long it took.")
    if when > last:
        return *nothing, error("The day of the visit cannot be in the future. Choose the day on which you were there." if day
                               else f"The visit is on {v['date']}. Write the report on or after that day.")
    if when < first:
        return *nothing, error(f"{v['homeowner_name']} asked for this visit on {first.isoformat()}, so its day cannot be earlier.")
    if hours and (not tools.MIN_HOURS <= number <= tools.MAX_HOURS or (number * 2) % 1):
        return *nothing, error("A site visit lasts 1 to 4 hours, in half hours.")
    refused = (tools.unreadable_records("site_visit_reports.csv")   # part 2b: one report per visit needs this file
               or tools.unreadable_match("site_visit_reports.csv", {"visit_id": visit_id}))
    if refused:   # part 3 (gap 1): a report row of this visit that could not be read counts too
        return *nothing, _for_the_architect(refused)
    reports = read_rows("site_visit_reports.csv")
    if any(r["visit_id"] == visit_id for r in reports):
        return *nothing, error(f"Visit {visit_id} already has a report.")
    v["date"] = when.isoformat()
    if hours:
        v["duration_hours"] = f"{number:g}"
    return name, visits, v, reports, None


def one_line(text: str) -> str:
    return " ".join((text or "").split())


def last_report(visit: dict) -> dict | None:
    """The newest report of the same project. What was done then stands beside the field for the work that is done now."""
    mine = [r for r in read_rows("site_visit_reports.csv") if r.get("project_id") == visit["project_id"] and r.get("architect_id") == visit["architect_id"]]
    return max(mine, key=lambda r: (r.get("inspection_date") or r["submitted_on"], r["report_id"]), default=None)


def report_problem(report_type: str, completed_pct, phase: str, observations: str, written: bool = True, next_steps: str = "") -> dict | None:
    """What is wrong with the fields of a report, or None. written: a report needs its observations, a draft does not yet."""
    if report_type not in REPORT_TYPES:
        return error(f"The report type must be one of: {', '.join(REPORT_TYPES)}.")
    try:
        pct = int(completed_pct)
    except (TypeError, ValueError):
        return error("Completed work must be a whole number from 0 to 100.")
    if not 0 <= pct <= 100:
        return error("Completed work must be from 0 to 100 percent.")
    if phase not in PHASES:
        return error(f"The phase must be one of: {', '.join(PHASES)}.")
    observations = one_line(observations)
    if written and not observations:
        return error("Write the observations and notes: what you checked and found.")
    if len(observations) > MAX_NOTE:
        return error(f"The observations are longer than {MAX_NOTE} characters.")
    if len(one_line(next_steps)) > MAX_NOTE:
        return error(f"What to do next is longer than {MAX_NOTE} characters.")
    return None


def _ready_report(architect: str, visit_id: str, report_type: str, completed_pct, phase: str, observations: str, photos, inspection_date: str,
                  duration_hours: str, next_steps: str) -> tuple:
    """((name, every visit, this visit, the photos, the files they get, the row of the report), None) or (None, error). The one check of a
    report, for looking at its PDF and for sending it, so what the architect has looked at is what the homeowner gets."""
    name, visits, v, reports, problem = visit_to_report(architect, visit_id, inspection_date, duration_hours)
    problem = problem or report_problem(report_type, completed_pct, phase, observations, next_steps=next_steps)
    if problem:
        return None, problem
    photos = list(photos or [])
    wrong = check_photos(photos)
    if wrong:
        return None, error(wrong)
    report_id = next_id(reports, "report_id", "R")
    photo_files = [f"reports/photos/{report_id}_{n}{file_name[file_name.rfind('.'):].lower()}"
                   for n, (file_name, _) in enumerate(photos, 1)]
    row = {"report_id": report_id, "visit_id": visit_id, "project_id": v["project_id"],
           "homeowner_id": v["homeowner_id"], "architect": name, "architect_id": v["architect_id"],
           "submitted_on": today().isoformat(), "report_type": report_type, "inspection_date": v["date"],
           "duration_hours": v["duration_hours"], "completed_work_pct": str(int(completed_pct)), "phase": phase,
           "observations": one_line(observations), "photos": str(len(photos)), "photo_files": ";".join(photo_files),
           "pdf_file": f"reports/{file_name_for(report_id, v['homeowner_name'])}", "sent_to": v["homeowner_name"],
           "next_steps": one_line(next_steps)}
    return (name, visits, v, photos, photo_files, row), None


def preview_report(architect: str, visit_id: str, report_type: str, completed_pct, phase: str, observations: str, photos=(),
                   inspection_date: str = "", duration_hours: str = "", next_steps: str = "") -> dict:
    """The PDF as the homeowner would get it, after the same checks as sending it (30 December 2026: the architect looks at the report
    before it goes out). Nothing is saved and nobody is told."""
    ready, problem = _ready_report(architect, visit_id, report_type, completed_pct, phase, observations, photos, inspection_date, duration_hours, next_steps)
    if problem:
        return problem
    row, files = ready[-1], [data for _, data in ready[3]]
    try:
        import report_pdf   # only here, so the agent itself never loads the PDF library
        return {"ok": True, "pdf": report_pdf.make(row, files)}
    except Exception as problem:  # noqa: BLE001  (for example a photo that cannot be drawn)
        return file_problem("site visit report", row["pdf_file"], problem)


@activity.action("submit_report", role="architect")   # phase 4: logged, in the data lock (B1)
@saves_safely("site visit report")   # phase 9b (F20): a CSV open in Excel is a plain message
def submit_report(architect: str, visit_id: str, report_type: str, completed_pct, phase: str,
                  observations: str, photos=(), inspection_date: str = "", duration_hours: str = "", next_steps: str = "") -> dict:
    """
    Send the visit report to the homeowner, as "Submit to Client" in the design: a new row in
    site_visit_reports.csv, the report PDF in the app's format (report_pdf.py) with the photos,
    and the visit is done, on the day and with the duration the architect gave (visit_to_report).
    """
    ready, problem = _ready_report(architect, visit_id, report_type, completed_pct, phase, observations, photos, inspection_date, duration_hours, next_steps)
    if problem:
        return problem
    name, visits, v, photos, photo_files, row = ready
    report_id = row["report_id"]
    (tools.FILES_DIR / "reports" / "photos").mkdir(parents=True, exist_ok=True)
    # Phase 5: every photo and the PDF go to a temporary file first, then one replace. If one fails, the
    # photos this report already saved are removed again, an old PDF stays, and nothing is sent.
    written, current = [], ""
    try:
        for relative, (_, data) in zip(photo_files, photos):
            current = relative
            safe_files.write_bytes(tools.FILES_DIR / relative, data)
            written.append(tools.FILES_DIR / relative)
        current = row["pdf_file"]
        import report_pdf  # only needed here, so the agent itself never loads the PDF library
        safe_files.write_bytes(tools.FILES_DIR / current,
                               report_pdf.make(row, [tools.FILES_DIR / f for f in photo_files]))
    except Exception as problem:  # noqa: BLE001  (any file problem: nothing is sent, and the screen goes on)
        for saved_photo in written:
            with contextlib.suppress(OSError):
                saved_photo.unlink()
        return file_problem("site visit report", current, problem)
    try:
        append_row("site_visit_reports.csv", row)
    except OSError:   # phase 9b (F20): no report row, so its new PDF and photos are removed again
        for saved_file in [*written, tools.FILES_DIR / row["pdf_file"]]:
            with contextlib.suppress(OSError):
                saved_file.unlink()
        raise
    v["status"] = "done"
    _save("site_visits.csv", visits)
    _tell(v, "report_sent", rid=report_id, vid=visit_id, day=row["inspection_date"])
    import report_drafts   # here, because report_drafts needs this module
    report_drafts.drop(visit_id)
    return {"ok": True, "report_id": report_id, "pdf_file": row["pdf_file"],
            "message": f"Report {report_id} for visit {visit_id} is sent to {row['sent_to']}: "
                       f"{row['completed_work_pct']}% of the work is done, phase {phase}, {len(photos)} photo"
                       f"{'' if len(photos) == 1 else 's'}. The homeowner can open it in the chat."}
