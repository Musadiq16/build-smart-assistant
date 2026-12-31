# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Report a problem, and what the Build Smart team does about it (27 December 2026). No Streamlit and no Gemini here. The instructor's
point of 24 December 2026: how does the admin learn that somebody breaks the rules, and what can the admin do then?

A homeowner or an architect (the login says who):
  people()                         whom they may report: only people they have a record with, so no stranger is ever accused
  report(about_id, kind, text)     about one of these people, or about the app (about_id "")

The Build Smart team (the admin):
  waiting(), answered()            the reports, the oldest first, and the ones that have an answer
  facts(row)                       what the records say about the two, and earlier reports and warnings
  answer(report_id, action, to_person, to_reporter)     action: "none", "warning" or "block"
  act(role, account_id, action, to_person)              a warning or a block without a report
  unblock(role, account_id)

A warning is an update the person reads. A block closes the account: no login, open pages end, no Slack, no link in an email; an
architect takes no new projects meanwhile, so the search and the booking leave them out by the rule they had before. Nothing is
deleted, and everybody with something open with that person gets an update. unblock() gives everything back.

Reports stand in data/problem_reports.csv. What a person writes goes to the team only, never to Gemini and never to the other person.
"""
import re
from datetime import datetime, timedelta

import accounts
import activity
import architect as architect_side   # plain messages for a file that cannot be saved
import guard_rails
import records
import safe_files
import tools
import updates

FILE = "problem_reports.csv"
COLUMNS = ["report_id", "from_role", "from_id", "from_name", "about_role", "about_id", "about_name", "kind", "text", "created_at",
           "status", "action", "to_person", "to_reporter", "decided_at"]
KINDS = ("Rude or offensive words", "Did not come to a meeting or a visit", "Wrong or false information", "Money outside the agreement",
         "Something else")
ACTIONS = {"none": "No rule was broken", "warning": "Warning", "block": "Account blocked"}
OPEN, ANSWERED = "open", "answered"
TEXT_MIN, TEXT_MAX, ANSWER_MAX, PER_DAY = 10, 500, 300, 5
WITH_BOTH = ("consultations.csv", "hire_requests.csv", "agreements.csv", "projects.csv", "site_visits.csv")   # both people stand in each row
ROLES = {"homeowner": ("homeowner_id", "homeowner_name"), "architect": ("architect_id", "architect")}

NOT_YOU = "Please log in first. Nothing was sent."
ONLY_TEAM = "Only the Build Smart team can do this."


def _error(text: str) -> dict:
    return {"ok": False, "error": text}


def _other(role: str) -> str:
    return "architect" if role == "homeowner" else "homeowner"


def _me():
    who = accounts.current()
    return who if who is not None and who.role in ROLES else None


def _admin():
    who = accounts.current()
    return who if who is not None and who.role == "admin" else None


def _rows() -> list[dict]:
    return accounts._read(FILE)


def _save(rows: list[dict]) -> None:
    accounts._write(FILE, rows, COLUMNS)


def _clean(text: str) -> str:
    """Free text: one line, without a phone, card or ID number."""
    return guard_rails.redact(" ".join(str(text or "").split()))


def _sentence(text: str) -> str:
    return text if text.endswith((".", "!", "?", "۔", "؟")) else text + "."


# ---------- the person ----------
def people(me=None) -> list[tuple[str, str]]:
    """[(ID, name)] of everybody this person has a record with, by name."""
    me = me or _me()
    if me is None:
        return []
    own, (other_id, other_name) = ROLES[me.role][0], ROLES[_other(me.role)]
    found = {r[other_id]: r[other_name] for name in WITH_BOTH for r in tools.read_rows(name) if r.get(own) == me.id and r.get(other_id)}
    return sorted(found.items(), key=lambda pair: pair[1].lower())


@architect_side.saves_safely("report")
def report(about_id: str, kind: str, text: str, now: datetime | None = None) -> dict:
    """{"ok": True, "report_id"} or {"ok": False, "error"}."""
    me, now = _me(), now or datetime.now()
    if me is None:
        return _error(NOT_YOU)
    known = dict(people(me))
    if about_id is None or about_id and about_id not in known:   # None: nothing was chosen; "" is the app
        return _error("Please choose who it is about.")
    if kind not in KINDS:
        return _error("Please choose what happened.")
    text = _clean(text)
    if not TEXT_MIN <= len(text) <= TEXT_MAX:
        return _error(f"Please write what happened, in {TEXT_MIN} to {TEXT_MAX} characters.")
    with tools.data_lock():
        rows = _rows()
        mine = [r for r in rows if (r["from_role"], r["from_id"]) == (me.role, me.id)]
        if about_id and any(r["about_id"] == about_id and r["status"] == OPEN for r in mine):
            return _error("You already told us about this person. The Build Smart team is looking at it.")
        if sum((accounts._moment(r["created_at"]) or datetime.min) > now - timedelta(hours=24) for r in mine) >= PER_DAY:
            return _error(f"You can send {PER_DAY} reports in 24 hours at most. Please try again tomorrow.")
        number = max([int(r["report_id"][1:]) for r in rows if re.fullmatch(r"B\d+", r["report_id"])] or [0]) + 1
        row = {**dict.fromkeys(COLUMNS, ""), "report_id": f"B{number:03d}", "from_role": me.role, "from_id": me.id, "from_name": me.name,
               "about_role": _other(me.role) if about_id else "app", "about_id": about_id, "about_name": known.get(about_id, ""),
               "kind": kind, "text": text, "created_at": accounts._stamp(now), "status": OPEN}
        _save(rows + [row])
        activity.record("problem_report", role=me.role, name=me.name, account_id=me.id, record_id=row["report_id"], reason=kind)
    return {"ok": True, "report_id": row["report_id"]}


# ---------- the Build Smart team: reading ----------
def waiting() -> list[dict]:
    with accounts._lock():
        return [r for r in _rows() if r["status"] == OPEN]


def answered() -> list[dict]:
    with accounts._lock():
        return [r for r in reversed(_rows()) if r["status"] == ANSWERED]


def warnings_of(role: str, account_id: str) -> int:
    return sum(r["action"] == "warning" and (r["about_role"], r["about_id"]) == (role, account_id) for r in _rows())


def _open_with(role: str, account_id: str) -> dict:
    """{other ID: (name, [what is open])}: everybody who waits for this person or works with them."""
    own, (other_id, other_name) = ROLES[role][0], ROLES[_other(role)]
    today = tools.today().isoformat()
    live = {"consultations.csv": lambda r: r["status"] in ("pending", "accepted") and r["date"] >= today, "hire_requests.csv": lambda r: r["status"] == "pending",
            "agreements.csv": lambda r: r["status"] == "sent", "projects.csv": lambda r: r["status"] == "active",
            "site_visits.csv": lambda r: r["status"] in ("pending", "approved", "suggested") and r["date"] >= today}
    words = {"consultations.csv": ("consultation", "consultation_id"), "hire_requests.csv": ("hire request", "request_id"),
             "agreements.csv": ("agreement", "agreement_id"), "projects.csv": ("active project", "project_id"), "site_visits.csv": ("site visit", "visit_id")}
    found: dict = {}
    for name, is_open in live.items():
        for r in tools.read_rows(name):
            if r.get(own) == account_id and is_open(r):
                found.setdefault(r[other_id], (r[other_name], []))[1].append(f"{words[name][0]} {r[words[name][1]]}")
    return found


def facts(row: dict) -> list[tuple[str, str]]:
    """What the records say, so that nobody has to be believed: (label, value) pairs for the admin's card."""
    if not row["about_id"]:
        return []
    h_id, a_id = (row["from_id"], row["about_id"]) if row["from_role"] == "homeowner" else (row["about_id"], row["from_id"])
    counts = []
    for name, word in (("consultations.csv", "consultation"), ("hire_requests.csv", "hire request"), ("agreements.csv", "agreement"), ("projects.csv", "project"),
                       ("site_visits.csv", "site visit")):
        both = [r for r in tools.read_rows(name) if (r.get("homeowner_id"), r.get("architect_id")) == (h_id, a_id)]
        if both:
            last = both[-1]
            counts.append(f"{len(both)} {word}{'' if len(both) == 1 else 's'} (last: {last[records_id(name)]}, {last['status']})")
    who = (row["about_role"], row["about_id"])
    before = sum((r["about_role"], r["about_id"]) == who and r["report_id"] != row["report_id"] for r in _rows())
    still = _open_with(*who)
    return [("Between the two", "; ".join(counts) or "no record"),
            ("Open with others", "; ".join(f"{name}: {', '.join(items)}" for name, items in still.values()) or "nothing"),
            ("Reports before", str(before)), ("Warnings before", str(warnings_of(*who)))]


def records_id(name: str) -> str:
    return next(column for column, kind in records.SCHEMAS[name].items() if kind == "id")


# ---------- the Build Smart team: acting ----------
def _identity(role: str, account_id: str):
    """The homeowner or the architect with this ID, or None."""
    if role == "homeowner":
        row = accounts.homeowner_by_id(account_id)
        return accounts.homeowner_identity(row) if row else None
    row = next((r for r in accounts.roster() if role == "architect" and account_id and r["architect_id"] == account_id), None)
    return accounts.Identity("architect", row["architect_id"], row["architect"]) if row else None


def _tell(event: str, who, **values) -> None:
    """One update for one person. The event has a line for each role: <event>_homeowner and <event>_architect."""
    row = {"homeowner_name": who.name, "homeowner_id": who.id} if who.role == "homeowner" else {"architect": who.name, "architect_id": who.id}
    updates.emit(f"{event}_{who.role}", row, **values)


def _set_taking(architect_id: str, value: str) -> str:
    """available_for_projects of one architect; returns what it was."""
    rows, before = tools.read_rows("architects.csv"), ""
    for r in rows:
        if r.get("architect_id") == architect_id:
            before, r["available_for_projects"] = r["available_for_projects"], value
    tools.write_rows("architects.csv", list(rows), records.columns_of(tools.DATA_DIR, "architects.csv"))
    return before


def _all_or_nothing(change) -> None:
    """change() writes several files. When one cannot be written, every one is put back as it was. The caller holds the data lock."""
    paths = [tools.DATA_DIR / name for name in ("architects.csv", FILE, accounts.BLOCKED, "notifications.csv")]
    old = {p: p.read_bytes() if p.exists() else None for p in paths}
    try:
        change()
    except BaseException:
        tools.files_saved.set(safe_files.put_back(old))   # so the message does not say that something was saved
        raise


def _do(who, action: str, text: str) -> None:
    """The warning or the block itself."""
    if action == "warning":
        _tell("warning", who, text=_sentence(text))
        return
    taking = _set_taking(who.id, "no") if who.role == "architect" else ""
    accounts.block(who, text, taking)
    for other_id in _open_with(who.role, who.id):
        other = _identity(_other(who.role), other_id)
        if other:
            pair = {who.role: who, other.role: other}
            updates.emit(f"{who.role}_blocked", {"homeowner_name": pair["homeowner"].name, "homeowner_id": pair["homeowner"].id,
                                                 "architect": pair["architect"].name, "architect_id": pair["architect"].id})


def _checked(who, action: str, text: str) -> str:
    """'' when this warning or block can be given, else why not."""
    if who is None:
        return "This account is not on Build Smart any more."
    if accounts.blocked(who):
        return f"The account of {who.name} is blocked already."
    if not TEXT_MIN <= len(text) <= ANSWER_MAX:
        return f"Please write to {who.name} why, in {TEXT_MIN} to {ANSWER_MAX} characters."
    return ""


@architect_side.saves_safely("answer")
def answer(report_id: str, action: str, to_person: str = "", to_reporter: str = "", now: datetime | None = None) -> dict:
    """The team's answer to one report. to_person: what the warned or blocked person reads. to_reporter: what the reporter reads."""
    if _admin() is None:
        return _error(ONLY_TEAM)
    if action not in ACTIONS:
        return _error("Please choose what to do.")
    to_person, to_reporter = _clean(to_person) if action != "none" else "", _clean(to_reporter)
    if not TEXT_MIN <= len(to_reporter) <= ANSWER_MAX:
        return _error(f"Please write an answer to the person who told you, in {TEXT_MIN} to {ANSWER_MAX} characters.")
    with tools.data_lock():
        rows = _rows()
        row = next((r for r in rows if r["report_id"] == report_id and r["status"] == OPEN), None)
        if row is None:
            return _error("This report has an answer already.")
        who = _identity(row["about_role"], row["about_id"]) if action != "none" else None
        problem = "This report is about the app, so there is nobody to warn or to block." if action != "none" and not row["about_id"] \
            else _checked(who, action, to_person) if action != "none" else ""
        if problem:
            return _error(problem)
        row.update(status=ANSWERED, action=action, to_person=to_person, to_reporter=to_reporter, decided_at=accounts._stamp(now or datetime.now()))

        def change():
            _save(rows)
            if who:
                _do(who, action, to_person)
            reporter = _identity(row["from_role"], row["from_id"])
            if reporter:
                _tell("report_answered", reporter, bid=report_id, text=_sentence(to_reporter))
        _all_or_nothing(change)
        activity.record("admin_report_answer", role="admin", name="Admin", record_id=report_id, reason=ACTIONS[action])
        if who:
            _log(action, who)
    return {"ok": True, "message": _said(who, action) if who else f"{report_id} is answered."}


def _said(who, action: str) -> str:
    return f"{who.name} reads your warning at the next login." if action == "warning" else f"The account of {who.name} is blocked."


def _log(action: str, who) -> None:
    activity.record("admin_" + action, role="admin", name="Admin", record_id=who.id, reason=f"{who.role} {who.name}")


@architect_side.saves_safely("change")
def act(role: str, account_id: str, action: str, to_person: str) -> dict:
    """A warning or a block without a report: the team saw it itself."""
    if _admin() is None:
        return _error(ONLY_TEAM)
    if action not in ("warning", "block"):
        return _error("Please choose a warning or a block.")
    text = _clean(to_person)
    with tools.data_lock():
        who = _identity(role, account_id)
        problem = _checked(who, action, text)
        if problem:
            return _error(problem)
        now = accounts._stamp(datetime.now())
        rows = _rows()
        number = max([int(r["report_id"][1:]) for r in rows if re.fullmatch(r"B\d+", r["report_id"])] or [0]) + 1
        row = {**dict.fromkeys(COLUMNS, ""), "report_id": f"B{number:03d}", "from_role": "admin", "from_id": "admin", "from_name": "the team",
               "about_role": role, "about_id": account_id, "about_name": who.name, "kind": KINDS[-1], "created_at": now, "status": ANSWERED,
               "action": action, "to_person": text, "decided_at": now}   # so the next report shows what was before

        def change():
            _save(rows + [row])
            _do(who, action, text)
        _all_or_nothing(change)
        _log(action, who)
    return {"ok": True, "message": _said(who, action)}


@architect_side.saves_safely("change")
def unblock(role: str, account_id: str) -> dict:
    if _admin() is None:
        return _error(ONLY_TEAM)
    with tools.data_lock():
        found = next((r for r in accounts._read(accounts.BLOCKED) if (r["role"], r["id"]) == (role, account_id)), None)
        if found is None:
            return _error("This account is open already.")
        who = accounts.Identity(role, account_id, found["name"])

        def change():
            if role == "architect" and found["taking_before"]:
                _set_taking(account_id, found["taking_before"])
            accounts.unblock(role, account_id)
            _tell("unblocked", who)
        _all_or_nothing(change)
        _log("unblock", who)
    return {"ok": True, "message": f"The account of {who.name} is open again."}


# ---------- the demo reset ----------
def clear() -> int:
    """Every report and every block goes (tools.reset_demo_data, in the data lock). Returns how many reports there were."""
    count = len(_rows())
    for name in (FILE, accounts.BLOCKED):
        (tools.DATA_DIR / name).unlink(missing_ok=True)
    return count


def record_bytes() -> bytes:
    """For the demo's fingerprint: a report or a block is a change of the demo, so a new day does not take it away."""
    return b"".join((tools.DATA_DIR / name).read_bytes() for name in (FILE, accounts.BLOCKED) if (tools.DATA_DIR / name).is_file())
