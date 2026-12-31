# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
The architect's drawings, between the architect and the homeowner of a project (27 December 2026). No Streamlit here, no Gemini.

After the agreement the architect draws in four stages, and the owner approves each one before the next one starts (agreement,
section 3). Before this, the app had no place for it. Now: one PDF for each stage. The homeowner approves it or asks for changes; then
the architect answers every change and sends the next version. Every version stays, and both can open and download all of them.

Nobody reads the drawing here. The app and the assistant repeat only what the two people wrote: the title, the stage, the version, the
note, the changes and the answers.

  the homeowner (the site_visit tool: the page, Slack and any MCP client get the same answers)
    show(architect, version, stage)   the newest drawing or the asked one, what is open, and whether the architect was asked
    ask(architect, words)             "please send me the drawing": one open request for the stage that is next
    ask_changes(architect, wishes)    what should change, one line each, in the person's own words
    approve(architect)                only a drawing the person has opened
  the architect (buttons only)
    send(project_id, checked, title, note, answers)     promise(request_id, day)
  both
    project_of(me, project_id)   of_project(project_id)   unread(me)   pdf(drawing_id)   mark_opened(drawing_id)

The records are data/drawings.csv and data/drawing_requests.csv. The PDFs stand in drawings/ (never in git) with a name the app makes;
pdf() gives one only to its homeowner, its architect and the admin.
"""
import csv
import io
import json
import re
import secrets
from contextlib import suppress
from datetime import date, datetime, timedelta

import pypdfium2 as pdfium
from PIL import Image, ImageChops

import accounts
import activity
import architect as architect_side   # plain messages for a file that cannot be saved
import guard_rails
import portfolio_check
import safe_files
import tools
import updates
from tools import error

FILE, REQUESTS = "drawings.csv", "drawing_requests.csv"
FOLDER = "drawings"
FILE_NAME = re.compile(r"drawings/[0-9a-f]{32}\.pdf")
WAITING, CHANGES, APPROVED = "waiting", "changes", "approved"
STAGES = {   # the names of the four stages in the three languages; the agreement calls them stage 1 to 4 too
    1: {"english": "Concept", "roman_urdu": "Concept", "urdu_script": "ابتدائی خاکہ"},
    2: {"english": "Plans and 3D", "roman_urdu": "Plans aur 3D", "urdu_script": "نقشے اور 3D"},
    3: {"english": "For the authority", "roman_urdu": "Authority ke liye", "urdu_script": "اتھارٹی کے لیے"},
    4: {"english": "For the builder", "roman_urdu": "Builder ke liye", "urdu_script": "بلڈر کے لیے"},
}
WIDE = 1600                # pixels of the picture of a sheet
ANSWER_DAYS = 7            # the agreement asks for an approval within 7 days (5.1); silence never counts as one
TITLE_MAX, NOTE_MAX, WISH_MAX, WISHES_MAX, WORDS_MAX = 80, 300, 200, 10, 300
ONLY_ARCHITECT = "Only the architect of this project can do this. Nothing was sent."


# ---------- reading ----------
def rows() -> list[dict]:
    return tools.read_rows(FILE)


def requests() -> list[dict]:
    """A request is over with the first drawing of its stage, also when that could not be written down (another program held the file)."""
    found = tools.read_rows(REQUESTS)
    if any(q["status"] == "open" for q in found):
        sent = {(r["project_id"], r["stage"]): r["sent_at"] for r in reversed(rows())}
        for q in found:
            if q["status"] == "open" and (q["project_id"], q["stage"]) in sent:
                q.update(status="closed", closed_at=sent[q["project_id"], q["stage"]])
    return found


def stage_name(stage, language: str = "english") -> str:
    return STAGES.get(int(stage or 0), {}).get(language if language in updates.LANGUAGES else "english", "")


def number(row: dict, key: str) -> int:
    return int(row[key]) if str(row.get(key) or "").isdecimal() else 0


def listed(row: dict | None, key: str) -> list[str]:
    """The changes or the answers of a drawing. A value that cannot be read is an empty list."""
    try:
        found = json.loads((row or {}).get(key) or "[]")
    except ValueError:
        return []
    return [str(x) for x in found] if isinstance(found, list) else []


def projects_of(me, active_only: bool = False) -> list[dict]:
    """The projects of a homeowner or an architect, the newest last."""
    if me is None or me.role not in ("homeowner", "architect"):
        return []
    return [p for p in tools.read_rows("projects.csv") if p.get(f"{me.role}_id") == me.id and (p["status"] == "active" or not active_only)]


def project_of(me, project_id: str) -> dict | None:
    if me is not None and me.role == "admin":
        return next((p for p in tools.read_rows("projects.csv") if p["project_id"] == project_id), None)
    return next((p for p in projects_of(me) if p["project_id"] == project_id), None)


def of_project(project_id: str) -> list[dict]:
    """Every drawing of a project, oldest first."""
    return sorted((r for r in rows() if r["project_id"] == project_id), key=lambda r: (number(r, "stage"), number(r, "version")))


def newest(project_id: str, stage: int = 0) -> dict | None:
    found = [r for r in of_project(project_id) if not stage or number(r, "stage") == stage]
    return found[-1] if found else None


def open_stage(project_id: str) -> int:
    """The stage that is worked on: the first one without an approved drawing. 5 when all four are approved."""
    done = {number(r, "stage") for r in of_project(project_id) if r["status"] == APPROVED}
    return next((stage for stage in STAGES if stage not in done), len(STAGES) + 1)


def open_request(project_id: str, stage: int) -> dict | None:
    return next((q for q in requests() if q["project_id"] == project_id and number(q, "stage") == stage and q["status"] == "open"), None)


def is_newest(row: dict) -> bool:
    last = newest(row["project_id"], number(row, "stage"))
    return bool(last) and last["drawing_id"] == row["drawing_id"]


def by_id(drawing_id: str, me=None) -> dict | None:
    """A drawing, only for its homeowner, its architect and the admin."""
    me = me or accounts.current()
    row = next((r for r in rows() if r["drawing_id"] == drawing_id), None)
    if row is None or me is None:
        return None
    return row if me.role == "admin" or (me.role in ("homeowner", "architect") and me.id and row.get(f"{me.role}_id") == me.id) else None


def pdf(drawing_id: str, me=None) -> bytes:
    """The PDF of a drawing. OSError when it is not theirs or not there."""
    row = by_id(drawing_id, me)
    if row is None or not FILE_NAME.fullmatch(row.get("pdf_file") or ""):
        raise OSError("there is no such drawing")
    return (tools.FILES_DIR / row["pdf_file"]).read_bytes()


def there(row: dict) -> bool:
    """Is its PDF on this computer?"""
    return bool(FILE_NAME.fullmatch(row.get("pdf_file") or "")) and (tools.FILES_DIR / row["pdf_file"]).is_file()


def picture(data: bytes, wide: int = WIDE) -> bytes:
    """Page 1 of a PDF as a PNG, without its empty edges: a large sheet in a PDF viewer shows only a corner of it."""
    with portfolio_check._one_at_a_time:
        document = pdfium.PdfDocument(data)
        try:
            page = document[0]
            image = page.render(scale=wide / max(page.get_size())).to_pil().convert("RGB")
        finally:
            document.close()
    drawn = ImageChops.difference(image, Image.new("RGB", image.size, "white")).getbbox()
    if drawn:
        edge = wide // 60
        image = image.crop((max(drawn[0] - edge, 0), max(drawn[1] - edge, 0), min(drawn[2] + edge, image.width), min(drawn[3] + edge, image.height)))
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


def file_name(row: dict) -> str:
    """'Ground floor plan, version 1 (old).pdf'"""
    title = " ".join(re.sub(r"[^\w .-]", " ", row["title"]).split()) or "Drawing"
    return f"{title}, version {row['version']}{'' if is_newest(row) else ' (old)'}.pdf"


def unread(me) -> int:
    """The red number. Homeowner: newest drawings that were not opened yet. Architect: requests without an answer, and changes that wait
    for a new version."""
    if me is None:
        return 0
    if me.role == "homeowner":
        return sum(1 for r in newest_ones() if r["homeowner_id"] == me.id and not r["opened_at"])
    if me.role == "architect":
        return len(waiting_requests(me)) + len(waiting_changes(me))
    return 0


def newest_ones() -> list[dict]:
    """The newest version of every stage of every project."""
    found = {}
    for row in sorted(rows(), key=lambda r: number(r, "version")):
        found[row["project_id"], row["stage"]] = row
    return list(found.values())


def waits_for_architect(request: dict) -> bool:
    """An open request that has neither a drawing nor a day, or whose day has passed."""
    return request["status"] == "open" and (not request["day"] or request["day"] < tools.today().isoformat())


def waiting_requests(me) -> list[dict]:
    """The requests that wait for this architect."""
    return [q for q in requests() if q["project_id"] in _active(me) and waits_for_architect(q)]


def waiting_changes(me) -> list[dict]:
    """The drawings of this architect whose changes wait for the next version."""
    return [r for r in newest_ones() if r["project_id"] in _active(me) and r["status"] == CHANGES]


def _active(me) -> set:
    return {p["project_id"] for p in projects_of(me, active_only=True)}


def answer_by(row: dict) -> str:
    """The day until which the agreement asks for the answer, as 2027-01-03."""
    with suppress(ValueError):
        return (date.fromisoformat(row["sent_at"][:10]) + timedelta(days=ANSWER_DAYS)).isoformat()
    return ""


# ---------- what a step says ----------
def view(row: dict) -> dict:
    """One drawing for the assistant and the card: only what the two people wrote about it."""
    before = [r for r in of_project(row["project_id"]) if number(r, "stage") == number(row, "stage") and number(r, "version") == number(row, "version") - 1]
    asked = listed(before[0], "changes") if before else []
    return {"drawing_id": row["drawing_id"], "title": row["title"], "version": number(row, "version"), "stage": number(row, "stage"),
            "stage_name": stage_name(row["stage"]), "architect": row["architect"], "note": row["note"], "status": row["status"],
            "sent_on": row["sent_at"][:10], "answer_by": answer_by(row) if row["status"] == WAITING else "",
            "decided_on": row["decided_at"][:10], "changes_asked": listed(row, "changes"), "newest": is_newest(row),
            "answers": [{"change": wish, "answer": said} for wish, said in zip(asked, listed(row, "answers"))]}


def _no(why: str, text: str, **more) -> dict:
    """A refusal with the reason the code's own sentence needs (drawing_words.py)."""
    return dict(error(text), why=why, **more)


def _homeowner():
    who, refused = tools.signed_in_homeowner()
    return who, refused


def _project(who, architect: str) -> tuple[dict | None, dict | None]:
    """(the active project, None) or (None, why not). An architect's name chooses between several."""
    active = projects_of(who, active_only=True)
    if architect:
        name, problem = tools.resolve_architect(architect)
        if problem:
            return None, problem
        own = [p for p in active if tools.same(p["architect"], name)]
        if own:
            return own[-1], None
        if active:
            return None, _no("other_architect", f"Drawings come from the person's own project architect: {', '.join(p['architect'] for p in active)}.",
                             architects=[p["architect"] for p in active])
    if len(active) > 1:
        return None, _no("which", f"There is more than one project: {', '.join(p['architect'] for p in active)}. Ask which architect is meant.",
                         architects=[p["architect"] for p in active])
    if not active:
        return None, _no("no_project", "The person has no active project. Drawings come after the agreement is accepted.")
    return active[0], None


def _state(project: dict) -> dict:
    """Where the drawings of a project stand."""
    stage = open_stage(project["project_id"])
    asked = open_request(project["project_id"], stage)
    return {"architect": project["architect"], "project_id": project["project_id"], "stage": stage, "stage_name": stage_name(stage),
            "asked_on": asked["sent_at"][:10] if asked else "", "promised": asked["day"] if asked else ""}


# ---------- the homeowner's steps (tools.py names them for the site_visit tool) ----------
def show(architect: str = "", version=None, stage=None) -> dict:
    who, refused = _homeowner()
    if refused:
        return refused
    project, problem = _project(who, architect)
    if problem:
        if problem.get("why") != "no_project" or not projects_of(who):
            return problem
        project = projects_of(who)[-1]   # a project that is complete keeps its drawings
    not_read = tools.unreadable_note(who, (FILE,))
    all_of_them, state = of_project(project["project_id"]), _state(project)
    if not all_of_them:
        return {"ok": True, "drawings": [], **state, **({"records_not_readable": not_read} if not_read else {})}
    wanted = [r for r in all_of_them if (stage in (None, "") or number(r, "stage") == int(stage)) and (
        version in (None, "") or number(r, "version") == int(version))]
    if not wanted:
        return _no("no_version", "There is no such version.", versions=[view(r) for r in all_of_them], **state)
    row = wanted[-1]
    if there(row):   # a file that is gone: nobody has seen it, so nobody can approve it yet
        mark_opened(row["drawing_id"])
    return {"ok": True, "drawing": view(row), "drawings": [view(r) for r in all_of_them], **state}


def mark_opened(drawing_id: str) -> None:
    """The homeowner has the drawing in front of them: the red number and the update go, everywhere."""
    me = accounts.current()
    row = by_id(drawing_id, me)
    if row is None or me.role != "homeowner" or row["opened_at"]:
        return
    with suppress(OSError), tools.data_lock():   # a file that is held now: it stays unread, and the drawing is shown all the same
        everything = rows()
        next(r for r in everything if r["drawing_id"] == drawing_id)["opened_at"] = tools.now_text()
        _save(everything)
        for line in updates.unread(me):   # the news of it, and "it comes by Saturday", which is over now
            values = updates.values_of(line)
            if (line.get("event") in ("drawing_sent", "remind_drawing") and values.get("gid") == drawing_id) or (
                    line.get("event") == "drawing_day" and values.get("a") == row["architect"] and values.get("stage") == row["stage"]):
                updates.mark_read(me, line["notification_id"])


def one_line(text, most: int) -> str:
    """Free text on one line, without a phone, card or ID number."""
    return guard_rails.redact(" ".join(str(text or "").split()))[:most].strip()


def ask(architect: str = "", words: str = "", via: str = "") -> dict:
    who, refused = _homeowner()
    if refused:
        return refused
    project, problem = _project(who, architect)
    if problem:
        return problem
    refused = (tools.unreadable_records(FILE) or tools.unreadable_records(REQUESTS)
               or tools.account_closed("architect", project["architect_id"], project["architect"]))
    if refused:
        return refused
    state, last = _state(project), newest(project["project_id"])
    if state["stage"] > len(STAGES):
        return _no("all_done", "All four stages are approved.", **state)
    if last and number(last, "stage") == state["stage"]:
        return _no("waits_for_you" if last["status"] == WAITING else "changes_sent", "The drawing of this stage is there already.", drawing=view(last), **state)
    if state["asked_on"]:
        return _no("asked", f"{project['architect']} was already asked on {state['asked_on']}.", **state)
    words = one_line(words, WORDS_MAX)
    if tools.checking.get():
        return {**tools.checked_ok(tools.find_architect_row(project["architect"]) or {"architect": project["architect"]}),
                "drawing_card": {**state, "words": words}}
    row = {"request_id": tools.next_id(requests(), "request_id", "Q"), "project_id": project["project_id"], "homeowner_name": who.name,
           "homeowner_id": who.id, "architect": project["architect"], "architect_id": project["architect_id"], "stage": str(state["stage"]),
           "words": words, "status": "open", "day": "", "sent_at": tools.now_text(), "answered_at": "", "closed_at": ""}
    tools.append_row(REQUESTS, row)
    tell("site_visit_ask_drawing", row, via=via)
    return {"ok": True, "request_id": row["request_id"], **state}


def wishes_of(text) -> list[str]:
    """The changes, one on each line, without numbers in front and without doubles."""
    found = []
    for line in str(text or "").splitlines():
        line = one_line(re.sub(r"^\s*(?:\d+[.)]|[-*•])\s*", "", line), WISH_MAX)
        if line and line.lower() not in (f.lower() for f in found):
            found.append(line)
    return found


def to_decide(architect: str, seen: str = "") -> tuple[dict | None, dict | None]:
    """(the drawing that waits for this homeowner's answer, None) or (None, why there is none). seen: the drawing on the card that was
    answered (its ID, and every version has one of its own): the answer is for exactly that one, or it saves nothing."""
    who, refused = _homeowner()
    if refused:
        return None, refused
    if seen:
        refused = tools.unreadable_records(FILE)
        row = None if refused else by_id(seen, who)
        if row is not None and row["status"] == WAITING and is_newest(row):
            return row, None
        now = newest(row["project_id"]) if row else None
        if now and now["status"] != WAITING:
            return None, _no("changes_sent" if now["status"] == CHANGES else "approved_before", "This drawing was answered already.", drawing=view(now),
                             **_state(project_of(who, row["project_id"])))
        return None, refused or _no("changed", "This drawing was answered meanwhile, or there is a newer one. Nothing was saved.",
                                    **({"drawing": view(now)} if now else {}))
    project, problem = _project(who, architect)
    if problem:
        return None, problem
    refused = tools.unreadable_records(FILE)
    if refused:
        return None, refused
    last, state = newest(project["project_id"]), _state(project)
    if last is None:
        return None, _no("nothing_yet", f"{project['architect']} has not sent a drawing yet.", **state)
    if last["status"] != WAITING:
        return None, _no("changes_sent" if last["status"] == CHANGES else "approved_before", "This drawing was answered already.", drawing=view(last), **state)
    return last, None


def ask_changes(architect: str = "", wishes: str = "", via: str = "", seen: str = "") -> dict:
    row, problem = to_decide(architect, seen)
    if problem:
        return problem
    wishes = wishes_of(wishes)
    if not wishes:
        return _no("no_changes", "The person has not said what should change. Ask them.", drawing=view(row))
    if len(wishes) > WISHES_MAX:
        return _no("too_many", f"At most {WISHES_MAX} changes in one list.", drawing=view(row))
    if not row["opened_at"]:
        return _no("not_seen", "The person has not opened this drawing yet.", drawing=view(row))
    if tools.checking.get():
        return {**tools.checked_ok(tools.find_architect_row(row["architect"]) or {"architect": row["architect"]}),
                "drawing_card": {**view(row), "changes": wishes}, "seen": row["drawing_id"]}
    return _decide(row["drawing_id"], CHANGES, wishes, via)


def approve(architect: str = "", via: str = "", seen: str = "") -> dict:
    row, problem = to_decide(architect, seen)
    if problem:
        return problem
    if not row["opened_at"]:
        return _no("not_seen", "The person has not opened this drawing yet.", drawing=view(row))
    if tools.checking.get():
        return {**tools.checked_ok(tools.find_architect_row(row["architect"]) or {"architect": row["architect"]}), "drawing_card": view(row),
                "seen": row["drawing_id"]}
    return _decide(row["drawing_id"], APPROVED, [], via)


def _decide(drawing_id: str, status: str, wishes: list[str], via: str) -> dict:
    everything = rows()
    row = next(r for r in everything if r["drawing_id"] == drawing_id)
    row.update(status=status, decided_at=tools.now_text(), changes=json.dumps(wishes, ensure_ascii=False) if wishes else "")
    _save(everything)
    tell("site_visit_drawing_changes" if status == CHANGES else "site_visit_approve_drawing", row, via=via)
    return {"ok": True, "drawing_id": drawing_id, "drawing": view(row)}


def _save(everything: list[dict]) -> None:
    tools.write_rows(FILE, everything, tools.records.columns_of(tools.DATA_DIR, FILE))


def tell(step: str, row: dict, missing_only: bool = False, via: str = "") -> None:
    """The two update lines of a homeowner's step, made from its record alone (tools.finish_saved writes the same ones again). via:
    "button" for the page, so that Gemini reads of it (updates.OWN_NEWS): a typed one is in the chat already."""
    stage, via = str(row["stage"]), via or "screen"
    if step == "site_visit_ask_drawing":
        updates.emit("drawing_asked", row, via, "qid" if missing_only else "", qid=row["request_id"], stage=stage, words=row["words"])
    elif step == "site_visit_drawing_changes":
        updates.emit("drawing_changes", row, via, "gid" if missing_only else "", gid=row["drawing_id"], title=row["title"],
                     version=row["version"], count=str(len(listed(row, "changes"))))
    else:
        updates.emit("drawing_approved", row, via, "gid" if missing_only else "", gid=row["drawing_id"], title=row["title"],
                     version=row["version"], stage=stage)


# ---------- the architect's buttons ----------
def _own_project(project_id: str):
    """(the architect, their active project, None) or (None, None, why not)."""
    me = accounts.current()
    if me is None or me.role != "architect":
        return None, None, error(ONLY_ARCHITECT)
    project = next((p for p in projects_of(me, active_only=True) if p["project_id"] == project_id), None)
    return (me, project, None) if project else (None, None, error(ONLY_ARCHITECT))


@activity.action("send_drawing", role="architect")
@architect_side.saves_safely("drawing")
def send(project_id: str, checked: dict, title: str, note: str = "", answers=()) -> dict:
    """
    One PDF for the stage that is open. checked: what portfolio_check.prepare made of the uploaded file (the copy without scripts, links
    and private details); nothing else is ever saved. answers: one for each change of the version before.
    """
    me, project, problem = _own_project(project_id)
    if problem:
        return problem
    refused = tools.unreadable_records(FILE) or tools.account_closed("homeowner", project["homeowner_id"], project["homeowner_name"])
    if refused:
        return refused
    stage, last = open_stage(project_id), newest(project_id)
    if stage > len(STAGES):
        return error("All four stages are approved. There is nothing more to send here.")
    before = last if last and number(last, "stage") == stage else None
    if before and before["status"] == WAITING:
        return error(f"Version {before['version']} waits for the answer of {project['homeowner_name']}. You can send the next one after it.")
    if not portfolio_check.went_through(checked):
        return error("This PDF is not checked yet. Please choose the file again.")
    title, note = one_line(title, TITLE_MAX), one_line(note, NOTE_MAX)
    if len(title) < 3:
        return error("Please give the drawing a title, for example Ground floor plan.")
    wishes = listed(before, "changes")
    answers = [one_line(a, WISH_MAX) for a in answers or ()]
    if len(answers) != len(wishes) or not all(answers):
        return error("Please answer every change the homeowner asked for.")
    row = {"drawing_id": tools.next_id(rows(), "drawing_id", "G"), "project_id": project_id, "homeowner_name": project["homeowner_name"],
           "homeowner_id": project["homeowner_id"], "architect": project["architect"], "architect_id": me.id, "stage": str(stage),
           "version": str(number(before, "version") + 1 if before else 1), "title": title, "note": note,
           "pdf_file": f"{FOLDER}/{secrets.token_hex(16)}.pdf", "pages": str(checked["pages"]), "status": WAITING, "sent_at": tools.now_text(),
           "opened_at": "", "decided_at": "", "changes": "", "answers": json.dumps(answers, ensure_ascii=False) if answers else ""}
    asked = open_request(project_id, stage)
    path = tools.FILES_DIR / row["pdf_file"]
    path.parent.mkdir(parents=True, exist_ok=True)
    safe_files.write_bytes(path, checked["pdf"])
    try:
        tools.append_row(FILE, row)
    except OSError:   # no row, so no file either
        with suppress(OSError):
            path.unlink()
        raise
    if asked:
        with suppress(OSError):   # held by another program: requests() knows it all the same
            _close_request(asked["request_id"])
    updates.emit("drawing_sent", row, gid=row["drawing_id"], title=title, version=row["version"], stage=str(stage), qid=asked["request_id"] if asked else "")
    for line in updates.unread(me) if before else ():   # the changes that were asked in the version before are answered now
        if line.get("event") in ("drawing_changes", "remind_drawing_changes") and updates.values_of(line).get("gid") == before["drawing_id"]:
            updates.mark_read(me, line["notification_id"])
    return {"ok": True, "drawing_id": row["drawing_id"],
            "message": f"{title}, version {row['version']}, is sent to {project['homeowner_name']}. They see it on their Drawings page and get an update."}


def _close_request(request_id: str) -> None:
    everything = requests()
    next(q for q in everything if q["request_id"] == request_id).update(status="closed", closed_at=tools.now_text())
    tools.write_rows(REQUESTS, everything, tools.records.columns_of(tools.DATA_DIR, REQUESTS))


@activity.action("drawing_day", role="architect")
@architect_side.saves_safely("day")
def promise(request_id: str, day) -> dict:
    """The drawing is not ready: the architect names a day. The homeowner reads it at once."""
    me = accounts.current()
    if me is None or me.role != "architect":
        return error(ONLY_ARCHITECT)
    everything = requests()
    row = next((q for q in everything if q["request_id"] == request_id and q["architect_id"] == me.id), None)
    if row is None:
        return error(ONLY_ARCHITECT)
    if row["status"] != "open":
        return error("This request is closed already: the drawing was sent.")
    if not isinstance(day, date) or isinstance(day, datetime) or not tools.today() <= day <= tools.today() + timedelta(days=365):
        return error("Please choose a day from today on.")
    row.update(day=day.isoformat(), answered_at=tools.now_text())
    tools.write_rows(REQUESTS, everything, tools.records.columns_of(tools.DATA_DIR, REQUESTS))
    updates.emit("drawing_day", row, qid=request_id, stage=row["stage"], when=day.isoformat())
    return {"ok": True, "request_id": request_id, "message": f"{row['homeowner_name']} reads that the drawing comes by {day.isoformat()}."}


# ---------- the demo ----------
def clear_files() -> int:
    """The demo reset puts the two record files back first; the PDFs that stand in no record any more go here. Only files with a name
    the app makes."""
    folder, count, keep = tools.FILES_DIR / FOLDER, 0, {r["pdf_file"] for r in rows()}
    if folder.is_dir():
        for path in sorted(folder.iterdir()):
            name = f"{FOLDER}/{path.name}"
            if path.is_file() and FILE_NAME.fullmatch(name) and name not in keep:
                with suppress(OSError):
                    path.unlink()
                    count += 1
    return count


def ensure_files() -> None:
    """At every start: a data folder from before the drawings gets the two record files, with the drawings of the demo project when that
    project is there, in the days of its story; and the PDFs of the demo project get their place (drawings/ is not in git)."""
    for name in (FILE, REQUESTS):
        source, path = tools.PROJECT_DIR / "demo_data" / name, tools.DATA_DIR / name
        if path.exists() or not source.is_file():
            continue
        story = tools.demo_story_day()
        lines = tools.move_dates(source.read_bytes().decode("utf-8"), (story - tools.DEMO_DAY).days if story else 0).splitlines(keepends=True)
        there = [f",{p['project_id']},{p['homeowner_name']},{p['homeowner_id']},{p['architect']},{p['architect_id']}," for p in tools.read_rows("projects.csv")]
        safe_files.write_text(path, "".join([lines[0], *(line for line in lines[1:] if any(part in line for part in there))]))
    put_demo_files()


def put_demo_files() -> None:
    """The drawings of the demo project: their rows are in demo_data/, their PDFs in demo_drawings/ under the drawing's ID. At every start
    and after a reset, one that is missing gets its place back."""
    with open(tools.PROJECT_DIR / "demo_data" / FILE, newline="", encoding="utf-8") as f:
        demo = list(csv.DictReader(f))
    for row in demo:
        source, path = tools.PROJECT_DIR / "demo_drawings" / f"{row['drawing_id']}.pdf", tools.FILES_DIR / row["pdf_file"]
        if FILE_NAME.fullmatch(row["pdf_file"]) and source.is_file() and not (path.is_file() and path.read_bytes() == source.read_bytes()):
            path.parent.mkdir(parents=True, exist_ok=True)
            safe_files.write_bytes(path, source.read_bytes())

