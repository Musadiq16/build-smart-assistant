# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Phase 4: the activity log (data/activity_log.csv). One row for every action in the app:

    when (the real clock), the app's date, who (role and name), what (the action), which record,
    where (chat, architect side, email link, admin panel, terminal), and the result (done, refused
    or failed) with a short reason.

Changes (a booking, an answer, a reset) and views (a search, a portfolio, a status check) are both
recorded; the Overview counts only changes. Never recorded: passwords, keys, tokens, session IDs,
whole chat messages, or the free text people type (a project note, a purpose, a question). Only IDs
and short fixed fields are kept, and every value goes through the same mask as the error log.

A change and its row are written inside the same data lock (review fix B1), so the order of the
rows is the order of the changes. If the row cannot be written (the file is open in Excel), the
change is kept and the error path records activity_not_logged for the team.

Tamper-evident: each row keeps the short hash of the row before it (prev_hash) and its own hash,
and data/.activity_head keeps the number of rows and the last hash. A row changed or removed outside
the app breaks the chain, and verify() names the first changed row.

Phase 5: the hashes are keyed. Each hash is an HMAC-SHA256 with the log key, which is made from the
app's signing secret (APPROVAL_SECRET or .approval_secret, email_approval.secret) and a fixed label,
so nobody can rebuild the hashes without the secret, and the log key can never sign an approval link.
Each row keeps the key's short ID (key_id, never the key), so the check can say "made with a different
key" instead of "a row was changed". The head file carries an HMAC of its states too, so cutting the
last rows and copying the new last hash into it is caught, and so is a deleted head file. The head is
written before and after each new row (the old and the new state, then only the new one), so a crash
between the log and the head never looks like tampering. When the head does not match the log, it is
never written again: the evidence stays until a reset.

A log with a row that has no key (made before phase 5) or another key's ID is never added to: it is
archived once, like a reset, and a keyed log starts, with a row that says why.

After a demo reset the old log is kept in data/activity_archive/ (the last 10), and the new log
starts with rows built from the demo records, so the admin panel is never empty.
"""
import contextlib
import contextvars
import csv
import functools
import hashlib
import hmac
import inspect
import json
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path

import error_path
import message_schema
import safe_files

FILE = "activity_log.csv"
HEAD_FILE = ".activity_head"
ARCHIVE_DIR = "activity_archive"
KEEP_ARCHIVES = 10
FIELDS = ["activity_id", "time", "app_date", "role", "name", "account_id", "kind", "action", "label", "record",
          "where", "result", "reason", "key_id", "prev_hash", "hash"]
# Phase 9b: account_id is new. A row with no account id (every row made before phase 9b, and every row of the system)
# is hashed as it always was, so the old log still verifies; a row with one is hashed with it, so blanking it is caught.
NEW_COLUMNS = ("account_id",)
# Phase 5: the label the log key is made with. It has spaces, and an approval link's body never does
# (it is base64), so the log key can never be the signature of a link.
KEY_LABEL = b"Build Smart activity log key, version 1"
WHY_NO_KEY = "this row was made without a key (an old log)"
WHY_OTHER_KEY = "this row was made with a different key (the app's secret changed)"
WHY_NO_HEAD = "the head file (.activity_head) is missing"
WHY_HEAD_CHANGED = "the head file (.activity_head) was changed outside the app"
WHY_END = "rows at the end were removed or added outside the app"
# Phase 9b (F3, F12): changes outside the app that are never archived by themselves (the red alarm)
WHY_KEY_REMOVED = "this row's key was removed outside the app"
WHY_COLUMNS = "this row has too few or too many columns (it was changed outside the app)"

LABELS = {
    # changes
    "consultation_book": "Booked a consultation",
    "consultation_ask_confirmation": "Asked the architect to confirm a meeting",   # class of 24 December 2026
    "hiring_send_request": "Sent a hire request",
    "hiring_decide": "Decided on the agreement",
    "site_visit_request": "Asked for a site visit",
    "site_visit_ask_drawing": "Asked the architect for a drawing", "site_visit_drawing_changes": "Asked for changes in a drawing",
    "site_visit_approve_drawing": "Approved a drawing", "send_drawing": "Sent a drawing",   # 27 December 2026, drawings.py
    "drawing_day": "Said when the drawing comes",
    "suggest_visit_time": "Suggested another time for a site visit", "site_visit_accept_time": "Accepted the suggested time of a visit",
    "site_visit_another_time": "Gave another date for a visit", "site_visit_cancel_request": "Cancelled a site visit request",   # visit_time.py
    "consultation_another_time": "Asked for another time for a meeting", "consultation_keep_time": "Took back the wish for another meeting time",   # new_time.py
    "site_visit_keep_time": "Took back the wish for another visit time", "answer_new_time": "Answered a wish for another time",
    "answer_consultation": "Answered a consultation request",
    "mark_meeting_held": "Marked the meeting as held",
    "answer_hire_request": "Answered a hire request",
    "send_agreement": "Sent an agreement",
    "answer_visit": "Answered a site visit request",
    "submit_report": "Sent a site visit report", "save_report_draft": "Saved the draft of a site visit report",   # report_drafts.py
    "portfolio_upload": "Uploaded a new portfolio PDF",
    "portfolio_put_back": "Put the previous portfolio PDF back",
    "portfolio_projects": "Changed their project list",
    "reset_demo": "Reset the demo data",
    "restore_reference_files": "Restored missing reference files from demo_data",   # phase 6
    "archive_log": "Kept the old activity log in the archive",   # phase 5
    "repair_slot": "Repaired a slot: the calendar follows consultations.csv",   # phase 5, part 2
    "read_date": "Read a date that could be read two ways",   # phase 5, part 2b
    "repair_meeting": "Moved a held meeting to the confirmation file",   # phase 9a
    "gemini_use": "Gemini calls and tokens for one message",   # phase 8a: only numbers, never the message
    "message_refused": "Refused a message: a limit on Gemini use",   # phase 8a
    "kept_inside": "Asked for the assistant's own instructions",   # kept_inside.py: who, never what was written
    # access (phase 4, step 3)
    "login": "Logged in",   # phase 9b: every login of a homeowner, an architect or the admin (never what was typed)
    "logout": "Logged out",
    "signup": "Made an account",
    "change_password": "Changed a password",
    "admin_set_login": "Made or reset an architect's login",
    "admin_reset_password": "Gave a homeowner a temporary password",
    "admin_add_architect": "Added an architect",
    "architect_signup_save": "Saved a step of the architect sign-up", "architect_signup_pdf": "Gave the portfolio PDF of the sign-up",
    "architect_signup_send": "Sent the architect sign-up to the team", "architect_signup_change": "Took the architect sign-up back",
    "architect_signup_delete": "Deleted their architect sign-up",   # 27 December 2026, architect_signup.py
    "problem_report": "Reported a problem", "admin_report_answer": "Answered a reported problem",   # 27 December 2026, conduct.py
    "admin_warning": "Gave a warning", "admin_block": "Blocked an account", "admin_unblock": "Opened a blocked account again",
    "admin_approve_signup": "Approved an architect who signed up", "admin_return_signup": "Gave an architect sign-up back",
    "admin_view_architect": "Looked at an architect (read only)",
    "signup_switch": "Turned the sign-up pause on or off", "assistant_switch": "Paused the assistant or let it answer again",
    "admin_remind": "Reminded a person about a late item",   # class of 24 December 2026: who, and about what (reminders.py)
    "slack_connected": "Connected Slack", "slack_disconnected": "Disconnected Slack",   # slack_link.py
    "idle_lock": "Locked after 30 minutes without use",
    "admin_login": "Entered the team password",   # phase 9c (older rows keep "admin password": the label is stored)
    "admin_lock": "Locked the architect side and the admin panel",
    # screens (phase 4, steps 4 and 5)
    "open_inbox": "Opened the architect inbox",
    "open_approval_link": "Opened an approval link from the email",
    "demo_date": "Changed the demo date (this session only)",
    "download_activity": "Downloaded the activity log",
    "feedback": "Rated an answer",
    # views
    "find_architects_search": "Searched for architects",
    "find_architects_free_times": "Looked at free times",
    "find_architects_portfolio": "Opened a portfolio",
    "consultation_list": "Checked their consultations",
    "hiring_list": "Checked their hire requests",
    "hiring_status": "Looked at the status of their project",
    "hiring_show_agreement": "Opened the agreement",
    "site_visit_list": "Opened site visit reports",
    "site_visit_drawings": "Opened the drawings",
    "rules_and_fees": "Searched the rulebook",
}
# The only inputs that may be shown in "record": short fixed values, never free text.
SHORT_FIELDS = ("architect", "city", "specialty", "project_type", "date_text",
                "time", "max_rate", "plot_size_sqft", "duration_hours")
RESULT_IDS = ("agreement_id", "report_id", "visit_id", "request_id", "consultation_id", "drawing_id", "project_id")
ARG_IDS = ("consultation_id", "request_id", "visit_id", "agreement_id")

_where = contextvars.ContextVar("build_smart_where", default=None)
SCREEN_OF = {"homeowner": "chat", "architect": "architect side", "applicant": "architect side", "admin": "admin panel"}
_inside = contextvars.ContextVar("build_smart_inside_action", default=False)


# ---------- where an action comes from ----------
def set_where(place) -> None:
    """The screen this session's actions come from: chat, architect side, email link, admin panel."""
    _where.set(place or None)


def _on_a_page() -> bool:
    page = sys.modules.get("streamlit")   # never loaded only for this: the MCP server and the scripts have no page
    if page is None:
        return False
    from streamlit.runtime.scriptrunner import get_script_run_ctx
    return get_script_run_ctx(suppress_warning=True) is not None


def where() -> str:
    """A window or a list that refreshes runs without the start of app.py, so nobody has said the screen there: then it is the screen of
    the person who acts (27 December 2026: a problem reported in its window stood in the log with "terminal")."""
    if _where.get() or not _on_a_page():
        return _where.get() or "terminal"
    import accounts
    me = accounts.current()
    return SCREEN_OF.get(me.role if me else "", "terminal")


@contextlib.contextmanager
def place(name: str):
    token = _where.set(name)
    try:
        yield
    finally:
        _where.reset(token)


# ---------- small helpers ----------
def clean(value, limit: int) -> str:
    """One line, masked (no key or secret), and short."""
    return message_schema.mask(" ".join(str(value or "").split()))[:limit]


def short_fields(args: dict) -> str:
    """'city=Peshawar, architect=Ar. Fahad': only the short fixed inputs, never free text."""
    parts = [f"{k.replace('date_text', 'date')}={args[k]}" for k in SHORT_FIELDS
             if k in args and args[k] not in ("", None, 0)]
    return clean(", ".join(parts), 120)


def log_key() -> bytes:
    """
    Phase 5: the key of the log's hashes, made from the app's signing secret and a fixed label. Never
    written anywhere, never shown, never logged.
    """
    import email_approval   # here, not at the top: email_approval imports this module
    return hmac.new(email_approval.secret(), KEY_LABEL, hashlib.sha256).digest()


def key_id(key: bytes | None = None) -> str:
    """The log key's short ID (8 characters), kept in every row: it tells keys apart, never the key itself."""
    return hmac.new(key or log_key(), b"key id", hashlib.sha256).hexdigest()[:8]


def row_hash(row: dict, key: bytes) -> str:
    """The row's own hash: an HMAC-SHA256 with the log key (phase 5), of every field but the hash."""
    text = json.dumps([str(row.get(f, "")) for f in FIELDS
                       if f != "hash" and not (f in NEW_COLUMNS and not row.get(f))], ensure_ascii=False)
    return hmac.new(key, text.encode("utf-8"), hashlib.sha256).hexdigest()[:16]


def _paths():
    import tools   # here, not at the top: tools.py imports this module
    return tools.DATA_DIR / FILE, tools.DATA_DIR / HEAD_FILE


def _read(path: Path) -> list[dict]:
    """
    Every row. Phase 9b (F12): a row edited by hand to too few or too many columns never gives None values or a
    None key to the rest of the code (that crashed the Overview); verify() finds such a row with _wrong_shape().
    """
    if not path.exists():
        return []
    with open(path, newline="", encoding="utf-8") as f:
        return [{k: ("" if v is None else v) for k, v in row.items() if k is not None} for row in csv.DictReader(f)]


def _wrong_shape(path: Path) -> str:
    """Phase 9b (F12): the first row with too few or too many columns (its ID, or its row number), or ''."""
    if not path.exists():
        return ""
    with open(path, newline="", encoding="utf-8") as f:
        reader = csv.reader(f)
        header = next(reader, [])
        for number, cells in enumerate(reader, 1):
            if cells and len(cells) != len(header):   # a blank line is skipped, as DictReader does
                return cells[0] if cells[0].startswith("AC") else f"row {number}"
    return ""


# ---------- the head file: the states the log may be in, with an HMAC ----------
def _state(found: list[dict]) -> list:
    """[number of rows, last hash]: what the head file keeps of the log."""
    return [len(found), found[-1].get("hash", "") if found else ""]


def _head_mac(key: bytes, states: list) -> str:
    text = json.dumps({"key_id": key_id(key), "states": states}, sort_keys=True)
    return hmac.new(key, text.encode("utf-8"), hashlib.sha256).hexdigest()[:32]


def _head(key: bytes):
    """The states the head allows, or WHY_NO_HEAD / WHY_HEAD_CHANGED."""
    path = _paths()[1]
    if not path.exists():
        return WHY_NO_HEAD
    try:
        head = json.loads(path.read_text(encoding="utf-8"))
        states = head["states"]
        good = (isinstance(states, list) and head.get("key_id") == key_id(key)
                and hmac.compare_digest(str(head.get("mac", "")), _head_mac(key, states)))
    except (OSError, ValueError, KeyError, TypeError):
        good = False
    return states if good else WHY_HEAD_CHANGED


def _write_head(key: bytes, states: list) -> None:
    safe_files.write_text(_paths()[1], json.dumps({"key_id": key_id(key), "states": states,
                                                   "mac": _head_mac(key, states)}))


def _matches_head(found: list[dict], head) -> bool:
    """True when the head allows the log as it is now (or there is no log and no head yet)."""
    if not found and head == WHY_NO_HEAD:
        return True
    return isinstance(head, list) and _state(found) in head


def _number(activity_id: str) -> int:
    digits = (activity_id or "")[2:]
    return int(digits) if digits.isdigit() else 0


def _not_mine(found: list[dict], key: bytes) -> str:
    """
    Why the log is archived and started again by itself, or ''.
    Phase 9b (F3): only a log in which no row has a key (made before phase 5). Before, one row's key cleared by hand
    (or a log made with another key) archived the log and started a new one, so the red alarm turned green by
    itself; now any other mismatch stays in the log and the alarm stays until the team acts (a demo reset).
    """
    if found and not any(r.get("key_id") for r in found):
        return "the old log had no key (an older version of the app made it)"
    return ""


# ---------- writing ----------
def _upgrade_header(path: Path, found: list[dict]) -> None:
    """
    Phase 9b: a log made before the account_id column gets the new header once, with every row as it was (an empty
    account_id changes no hash, see row_hash). A log of the wrong shape (a changed row) is left alone: the alarm stays.
    """
    if not path.exists() or _wrong_shape(path):
        return
    with open(path, newline="", encoding="utf-8") as f:
        header = next(csv.reader(f), [])
    if header and header != FIELDS and set(header) < set(FIELDS):
        safe_files.write_csv(path, found, FIELDS, extrasaction="ignore")


def _append(row: dict) -> str:
    """
    Add one row at the end of the chain. The caller holds the data lock. A log in which no row has a key is
    archived first (it never takes this row); phase 9b (F3): any other mismatch stays, and the row is added. The head gets the old and the new state
    before the row is written and only the new one after it, so a crash in between is never tampering;
    a head that did not match the log is left as it is, so the evidence stays.
    """
    path, _ = _paths()
    key = log_key()
    found = _read(path)
    why = _not_mine(found, key)
    if why:
        archive_and_restart(why)   # the old log is kept exactly as it was
        found = _read(path)
    else:
        _upgrade_header(path, found)
    keep_head = _matches_head(found, _head(key))
    row = {f: row.get(f, "") for f in FIELDS}
    row["activity_id"] = f"AC{max([_number(r.get('activity_id', '')) for r in found] or [0]) + 1:05d}"
    row["key_id"] = key_id(key)
    row["prev_hash"] = found[-1]["hash"] if found else ""
    row["hash"] = row_hash(row, key)
    new_state = [len(found) + 1, row["hash"]]
    if keep_head:
        _write_head(key, [_state(found), new_state])
    safe_files.append_csv(path, row, FIELDS)
    if keep_head:
        _write_head(key, [new_state])
    return row["activity_id"]


def _account_of(role: str, account_id: str) -> str:
    """Phase 9b: the account id of a row: the one given, else the signed-in account when the row is its own role."""
    if account_id:
        return account_id
    import accounts
    who = accounts.current()
    return who.id if who is not None and who.role == role else ""


def _name_of(role: str, name: str) -> str:
    """Phase 9b: the name of a row: the one given, else the signed-in person's when the row is their own role."""
    if name:
        return name
    import accounts
    who = accounts.current()
    return who.name if who is not None and who.role == role else ""


def _new_row(action: str, result: str, kind: str, role: str, name: str, record_id: str, reason: str,
             label: str, at: datetime | None, account_id: str = "") -> dict:
    import tools
    name = _name_of(role, name)
    return {"time": (at or datetime.now()).strftime("%Y-%m-%d %H:%M:%S"),
            "app_date": tools.today().isoformat() if tools.fixed_day() else "",
            "role": role, "name": clean(name, 60), "account_id": clean(_account_of(role, account_id), 20),
            "kind": kind, "action": action,
            "label": clean(label or LABELS.get(action, action.replace("_", " ").capitalize()), 80),
            "record": clean(record_id, 120), "where": where(), "result": result, "reason": clean(reason, 200)}


def record(action: str, result: str = "done", *, kind: str = "change", role: str = "homeowner", name: str = "",
           record_id: str = "", reason: str = "", label: str = "", at: datetime | None = None,
           account_id: str = "") -> str:
    """
    Write one row now. Returns its id, or '' when the log could not be written (the change stays).
    at: the time to write (the real clock unless a test gives its pretend clock).
    """
    import tools
    row = _new_row(action, result, kind, role, name, record_id, reason, label, at, account_id)
    try:
        with tools.data_lock():
            return _append(row)
    except (OSError, csv.Error, ValueError) as problem:
        error_path.record("activity_not_logged", f"{action} ({result}) by {row['role']} {row['name']}: {problem}",
                          "The change is kept; only its row in the activity log is missing.", saved=None)
        return ""


def _log_call(name, role, kind, args: dict, result, problem) -> None:
    if isinstance(result, dict) and result.get("checked") and result.get("ok"):
        return   # phase 9a (P21): the checks before a Yes card passed; nothing was done, so nothing is logged
    if problem is not None:
        outcome, reason = "failed", f"{type(problem).__name__}: {problem}"
    elif isinstance(result, dict) and result.get("ok") is False:
        # Phase 5: a file that could not be saved (an agreement or report PDF) failed; a rule refused
        outcome, reason = ("failed" if result.get("failed") else "refused"), result.get("error", "")
    else:
        outcome, reason = "done", ""
        if name == "hiring_decide" and args.get("reason"):   # one of the four fixed reasons of the Reject card, no free text
            import updates
            reason = updates.reason_words(args["reason"])
    import accounts
    who = accounts.current().name if accounts.current() is not None else (
        args.get("architect", "") if role == "architect" else "")   # phase 9b: the signed-in account, never a typed name
    found = ""
    if kind == "change":
        found = next((str(result[k]) for k in RESULT_IDS if isinstance(result, dict) and result.get(k)), "")
        found = found or next((str(args[k]) for k in ARG_IDS if args.get(k)), "")
        if not found and name == "hiring_decide" and isinstance(result, dict):
            match = re.search(r"\bA\d{3}\b", str(result.get("message") or result.get("error") or ""))
            found = match[0] if match else ""
    label = LABELS.get(name, "")
    if args.get("decision"):
        decision = args["decision"]
        if name == "hiring_decide":   # phase 9c (F25): 'approve' is logged as the accept it is
            import tools
            decision = tools.decision_word(decision) or decision
        label += f" ({clean(decision, 20)})"
    record(name, outcome, kind=kind, role=role, name=who, record_id=found or short_fields(args),
           reason=reason, label=label)


ASKS_BACK = ("no_date", "which")   # why (new_time.py, visit_time.py): the day and time, or which meeting, is still to be said


def action(name: str, role="homeowner", kind: str = "change"):
    """
    Record every call of this function in the activity log. A change runs inside the data lock and
    its row is written before the lock is let go; a view runs first (it may wait for Gemini, so it
    never holds the lock) and is recorded after. Calls made inside another action (the nearest free
    times a refused booking looks up) are part of that action, not rows of their own.
    role: "homeowner", "architect", or a function that returns the role (the demo reset).
    """
    def wrap(func):
        signature = inspect.signature(func)

        @functools.wraps(func)
        def run(*args, **kwargs):
            if _inside.get():
                return func(*args, **kwargs)
            try:
                bound = signature.bind(*args, **kwargs)
            except TypeError:
                return func(*args, **kwargs)   # wrong inputs: the tool says so; nothing was done
            given = dict(bound.arguments)
            who_role = role() if callable(role) else role
            import tools
            token = _inside.set(True)
            try:
                with tools.data_lock() if kind == "change" else contextlib.nullcontext():
                    try:
                        result = func(*args, **kwargs)
                    except Exception as problem:
                        _log_call(name, who_role, kind, given, None, problem)
                        raise
                    # "which day do you want?" asks the person for what is missing: nothing was tried yet, so it is no refused action
                    if kind == "change" and not (isinstance(result, dict) and result.get("why") in ASKS_BACK):
                        _log_call(name, who_role, kind, given, result, None)
                if kind != "change":
                    _log_call(name, who_role, kind, given, result, None)
                return result
            finally:
                _inside.reset(token)
        return run
    return wrap


# ---------- reading and checking ----------
def rows() -> list[dict]:
    """Every row, oldest first."""
    import tools
    with tools.data_lock():
        return _read(_paths()[0])


def verify() -> dict:
    """
    {"ok": True} when no row was changed or removed outside the app; else the first changed row and why.
    Phase 5: every hash is checked with the log key; a row with no key or another key's ID says so; the
    head file must be there, carry a good HMAC, and allow the log as it is (the last rows and the count).
    The log and the head are read in one data lock, so a row being written is never a false alarm.
    """
    import tools
    key = log_key()
    mine = key_id(key)
    with tools.data_lock():
        found, head, shape = _read(_paths()[0]), _head(key), _wrong_shape(_paths()[0])

    def bad(where_found, why):
        return {"ok": False, "first_changed": where_found, "why": why}
    if shape:   # phase 9b (F12): an edit outside the app, never a crash
        return bad(shape, WHY_COLUMNS)
    unkeyed = bool(found) and not any(r.get("key_id") for r in found)
    previous = ""
    for row in found:
        if not row.get("key_id"):   # phase 9b (F3): only a whole log without a key is the old log of phase 5
            return bad(row["activity_id"], WHY_NO_KEY if unkeyed else WHY_KEY_REMOVED)
        if row["key_id"] != mine:
            return bad(row["activity_id"], WHY_OTHER_KEY)
        if row.get("prev_hash", "") != previous:
            return bad(row["activity_id"], "a row before it was removed or changed")
        if not hmac.compare_digest(row_hash(row, key), row.get("hash", "")):
            return bad(row["activity_id"], "this row was changed")
        previous = row["hash"]
    if _matches_head(found, head):
        return {"ok": True, "first_changed": "", "why": ""}
    return bad("the end of the log", head if head in (WHY_NO_HEAD, WHY_HEAD_CHANGED) else WHY_END)


# ---------- what the admin panel shows ----------
def _time(row: dict):
    try:
        return datetime.strptime(row.get("time", ""), "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None


CHANGES_DONE = [   # (what the Overview calls it, the actions it counts): only changes that were done
    ("Consultations booked", ("consultation_book",)),
    ("Hire requests sent", ("hiring_send_request",)),
    ("Agreements sent", ("send_agreement",)),
    ("Agreements accepted", ("hiring_decide",)),
    ("Site visits asked for", ("site_visit_request",)),
    ("Site visit reports sent", ("submit_report",)),
    ("Architect answers", ("answer_consultation", "answer_hire_request", "answer_visit", "mark_meeting_held")),
]


def is_wrong_password(row: dict) -> bool:
    """A wrong password of any login: phase 9b's login rows, and the old team-password rows (action admin_login)."""
    return row.get("action") in ("admin_login", "login") and str(row.get("reason", "")).startswith("wrong password")


def failed_logins(now: datetime | None = None, hours: int = 24) -> list[dict]:
    """The wrong passwords of the last 24 hours, newest first (the Overview lists them)."""
    now = now or datetime.now()
    found = [r for r in rows() if is_wrong_password(r) and _time(r) and now - timedelta(hours=hours) <= _time(r) <= now]
    return list(reversed(found))


def overview(now: datetime | None = None) -> dict:
    """Numbers for today and this week (from Monday), counted from the log by the real clock."""
    now = now or datetime.now()
    day_start = datetime.combine(now.date(), datetime.min.time())
    week_start = day_start - timedelta(days=now.weekday())
    found = rows()

    def count(test, since):
        return sum(1 for r in found if test(r) and _time(r) and since <= _time(r) <= now)

    numbers = []
    for what, actions in CHANGES_DONE:
        def test(r, actions=actions, what=what):
            accepted_only = what != "Agreements accepted" or "accept" in r.get("label", "").lower()
            return (r.get("kind") == "change" and r.get("result") == "done" and r.get("action") in actions
                    and accepted_only)
        numbers.append({"what": what, "today": count(test, day_start), "week": count(test, week_start)})
    refused = lambda r: r.get("kind") == "change" and r.get("result") == "refused"   # noqa: E731
    wrong = is_wrong_password
    numbers.append({"what": "Refused actions", "today": count(refused, day_start), "week": count(refused, week_start)})
    numbers.append({"what": "Wrong passwords", "today": count(wrong, day_start), "week": count(wrong, week_start)})
    errors = [e for e in error_path.rows() if _time({"time": (e.get("time") or "") + ":00"})]
    error_count = lambda since: sum(1 for e in errors if since <= _time({"time": e["time"] + ":00"}) <= now)  # noqa: E731
    numbers.append({"what": "Errors recorded", "today": error_count(day_start), "week": error_count(week_start)})
    return {"numbers": numbers, "log": verify(), "failed_logins": failed_logins(now), "last_archive": last_archive(found)}


def last_archive(found: list[dict] | None = None) -> dict | None:
    """Phase 5: when the log was last archived, why, and the archive file (from its row), or None."""
    for row in reversed(found if found is not None else rows()):
        if row.get("action") == "archive_log":
            return {"time": row.get("time", ""), "why": row.get("reason", ""), "file": row.get("record", "")}
    return None


def _day(text: str):
    try:
        return datetime.strptime((text or "")[:10], "%Y-%m-%d").date()
    except ValueError:
        return None   # a broken date in a row: that row is left out of the list (lesson 10)


LATE_VISIT_HOURS = 48   # the team is told about a site visit request with no reply for this long


def needs_attention(now: datetime | None = None) -> list[str]:
    """
    What the team should look at, from fixed rules: site visit requests with no reply for 48 hours, requests pending for
    more than 3 days and agreements waiting for more than 7 (by the app's date), errors for the team,
    emails that could not be sent, and wrong passwords.
    """
    import email_approval
    import tools
    import waiting   # its age text: this line and the Waiting tab always show the same waiting time
    now = now or datetime.now()
    today, lines = tools.today(), []
    for v in tools.read_rows_if_any("site_visits.csv"):
        if v.get("status") == "pending":
            try:
                waited = tools.current_moment() - datetime.strptime(v["created_at"], "%Y-%m-%d %H:%M")
                late = waited >= timedelta(hours=LATE_VISIT_HOURS)
            except (KeyError, ValueError, TypeError):
                late = False
            if late:
                lines.append(f"{v['visit_id']}: {v['architect']} has not answered {v['homeowner_name']}'s site visit "
                             f"request for {waiting.age_text(waited.total_seconds() // 3600)}.")
    for file_name, key, kind in (("consultations.csv", "consultation_id", "consultation request"),
                                 ("hire_requests.csv", "request_id", "hire request")):
        for r in tools.read_rows_if_any(file_name):
            day = _day(r.get("created_at", ""))
            if r.get("status") == "pending" and day and (today - day).days > 3:
                lines.append(f"{r[key]}: the {kind} from {r['homeowner_name']} to {r['architect']} is still pending "
                             f"since {day.isoformat()}.")
    for a in tools.read_rows_if_any("agreements.csv"):
        day = _day(a.get("sent_at", ""))
        if a.get("status") == "sent" and day and (today - day).days > 7:
            lines.append(f"{a['agreement_id']}: sent to {a['homeowner_name']} on {day.isoformat()}, no decision yet.")
    team = [e for e in error_path.rows() if e.get("needs_team") == "yes" and _time({"time": e.get("time", "") + ":00"})
            and now - timedelta(days=7) <= _time({"time": e["time"] + ":00"}) <= now]
    if team:
        lines.append(f"{len(team)} error{'' if len(team) == 1 else 's'} for the team in the last 7 days "
                     "(see the Errors tab).")
    failed_mail = [m for m in email_approval._read_outbox() if m.get("status") == "failed"]
    if failed_mail:
        lines.append(f"{len(failed_mail)} email{'' if len(failed_mail) == 1 else 's'} to architects could not be "
                     "sent (see Demo tools, the outbox).")
    import records   # phase 5, part 2: rows edited by hand that the app could not read
    unread = {(p["file"], p["row"]) for p in records.problems()}
    if unread:
        lines.append(f"{len(unread)} row{'' if len(unread) == 1 else 's'} in the CSV files ha{'s' if len(unread) == 1 else 've'} "
                     "a problem, for example after an edit by hand (see the Data check tab).")
    wrong = failed_logins(now)
    if wrong:
        lines.append(f"{len(wrong)} wrong password{'' if len(wrong) == 1 else 's'} in the last 24 hours (listed below).")
    return lines


def filter_rows(found: list[dict], text: str = "", start=None, end=None, roles=(), actions=(), results=(),
                views: bool = False) -> list[dict]:
    """The Activity tab: search, date range and filters, newest first. Views only with 'Show views'."""
    text = (text or "").strip().lower()
    kept = []
    for r in found:
        if not views and r.get("kind") == "view":
            continue
        if roles and r.get("role") not in roles or actions and r.get("action") not in actions \
                or results and r.get("result") not in results:
            continue
        day = _day(r.get("time", ""))
        if (start and (not day or day < start)) or (end and (not day or day > end)):
            continue
        words = " ".join(str(r.get(f, "")) for f in ("activity_id", "role", "name", "account_id", "action", "label", "record",
                                                       "where", "result", "reason")).lower()
        if text and text not in words:
            continue
        kept.append(r)
    return sorted(kept, key=lambda r: (r.get("time", ""), r.get("activity_id", "")), reverse=True)


def csv_text(found: list[dict]) -> str:
    """The rows as a CSV file to download, with their hashes, so a copy can be checked later."""
    return safe_files.csv_text(found, FIELDS, extrasaction="ignore")


# ---------- after a demo reset, or on the first start ----------
def _when(text: str) -> str:
    text = (text or "").strip()
    return f"{text}:00" if len(text) == 16 else (f"{text} 00:00:00" if len(text) == 10 else text)


def rows_from_records() -> list[dict]:
    """The demo story as activity rows, using only the times that are really in the records."""
    import tools
    import records

    def read(file_name):
        # Phase 9c (F26): read without logging date readings. This runs while the new log is built, and a reading
        # logged now was overwritten by the new log (and never logged again); the next real read logs it once.
        try:
            return records.read(tools.DATA_DIR, file_name)
        except FileNotFoundError:
            return []
    found = []

    def add(when, role, name, action_name, record_id, label="", kind="change"):
        if when:
            found.append({"time": _when(when), "role": role, "name": clean(name, 60), "kind": kind,
                          "action": action_name, "label": label or LABELS.get(action_name, action_name),
                          "record": record_id, "where": "demo data", "result": "done"})
    for c in read("consultations.csv"):
        add(c.get("created_at"), "homeowner", c["homeowner_name"], "consultation_book", c["consultation_id"])
    for h in read("hire_requests.csv"):
        add(h.get("created_at"), "homeowner", h["homeowner_name"], "hiring_send_request", h["request_id"])
    for a in read("agreements.csv"):
        add(a.get("sent_at"), "architect", a["architect"], "send_agreement", a["agreement_id"])
        add(a.get("delivered_at"), "homeowner", a["homeowner_name"], "hiring_show_agreement", a["agreement_id"], kind="view")
        if a.get("status") in ("accepted", "rejected"):
            add(a.get("decided_at"), "homeowner", a["homeowner_name"], "hiring_decide", a["agreement_id"],
                f"{'Accepted' if a['status'] == 'accepted' else 'Rejected'} the agreement")
    for v in read("site_visits.csv"):
        add(v.get("created_at"), "homeowner", v["homeowner_name"], "site_visit_request", v["visit_id"])
        if v.get("status") in ("approved", "done", "rejected"):
            add(v.get("replied_at"), "architect", v["architect"], "answer_visit", v["visit_id"],
                f"{'Rejected' if v['status'] == 'rejected' else 'Approved'} a site visit request")
    for c in read("visit_changes.csv"):   # 27 December 2026
        who, name, step = (("architect", c["architect"], "suggest_visit_time") if c.get("by") == "architect" else
                           ("homeowner", c["homeowner_name"], "site_visit_another_time" if c.get("to_date") else "site_visit_accept_time"))
        add(c.get("at"), who, name, step, c["visit_id"], "" if c.get("by") == "architect" or c.get("to_date") else "Answered a suggested time")
    for c in read("time_changes.csv"):   # 31 December 2026
        meeting, done = c.get("kind") == "consultation", c.get("status")
        add(c.get("asked_at"), "homeowner", c["homeowner_name"], "consultation_another_time" if meeting else "site_visit_another_time", c["item_id"])
        if done == "withdrawn":
            add(c.get("answered_at"), "homeowner", c["homeowner_name"], "consultation_keep_time" if meeting else "site_visit_keep_time", c["item_id"])
    for r in read("site_visit_reports.csv"):
        add(r.get("submitted_on"), "architect", r["architect"], "submit_report", r["report_id"])
    kinds = {"consultation": "answer_consultation", "hire_request": "answer_hire_request",
             "site_visit": "answer_visit"}
    for d in read("decisions.csv"):
        add(d.get("decided_at"), "architect", d["architect"], kinds.get(d.get("kind"), "answer_visit"), d["item_id"],
            f"{LABELS.get(kinds.get(d.get('kind'), 'answer_visit'))} ({clean(d.get('decision'), 20)})")
    found.sort(key=lambda r: r["time"])   # stable: the same time keeps the order above
    return found


def start_from_records() -> int:
    """A new keyed log built from the records (the caller holds the data lock). Returns the number of rows."""
    path, _ = _paths()
    key = log_key()
    chain, previous = [], ""
    for number, row in enumerate(rows_from_records(), 1):
        row = {f: row.get(f, "") for f in FIELDS}
        row["activity_id"], row["key_id"], row["prev_hash"] = f"AC{number:05d}", key_id(key), previous
        row["hash"] = previous = row_hash(row, key)
        chain.append(row)
    new_state = _state(chain)
    old = _read(path)
    # The head allows the old log too until the new one is written, so a crash in between is not tampering.
    _write_head(key, ([_state(old)] if _matches_head(old, _head(key)) else []) + [new_state])
    safe_files.write_csv(path, chain, FIELDS)
    _write_head(key, [new_state])
    return len(chain)


def archive_and_restart(why: str = "a demo reset") -> int:
    """
    Keep the old log in data/activity_archive (the last 10), start from the records, and record why
    (phase 5: a demo reset, or an old log without a key; phase 9b, F3: a log made with another key is no longer
    archived by itself). The caller holds the data lock. Returns the number of rows of the new log.
    """
    path, _ = _paths()
    kept = ""
    if path.exists() and path.stat().st_size:
        folder = path.parent / ARCHIVE_DIR
        folder.mkdir(exist_ok=True)
        stamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
        target, n = folder / f"activity_{stamp}.csv", 1
        while target.exists():
            n += 1
            target = folder / f"activity_{stamp}_{n}.csv"
        safe_files.write_bytes(target, path.read_bytes())
        kept = target.name
        for old in sorted(folder.glob("activity_*.csv"))[:-KEEP_ARCHIVES]:
            old.unlink()
    count = start_from_records()
    if kept:
        _append(_new_row("archive_log", "done", "system", "system", "", kept, why, "", None))
        count += 1
    return count


def ensure_log() -> int:
    """
    On every start: no log yet (a new computer or server), so it is built from the records; or a log
    in which no row has a key (phase 5), so it is archived once and a keyed log starts. Phase 9b (F3): any other
    mismatch (another key, one row's key removed) is kept, and the admin panel shows the red alarm.
    Returns the number of rows of a new log, or 0 when the log was kept.
    """
    path, _ = _paths()
    if not path.exists():
        return start_from_records()
    why = _not_mine(_read(path), log_key())
    return archive_and_restart(why) if why else 0
