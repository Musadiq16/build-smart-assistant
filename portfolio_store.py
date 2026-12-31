# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
The architects' portfolio files (25 December 2026). This is the ONLY module that reads or writes them, so online storage later
changes only this file. Two files for each architect, never mixed up:

  full_pdf(architect_id)      the full portfolio: the architect's own PDF
  summary_pdf(architect_id)   the quick summary: one page Build Smart makes from the project list (portfolio_pdf.py)
  status(architect_id)        what the card says, without opening a PDF

Where the full portfolio comes from:
  portfolios/<name in architects.csv>            the 15 originals: only read, never changed or deleted, never in git. The online
                                                 copy has none at first: portfolio_fetch.py brings them from a private dataset
  portfolios/portfolio_manifest.csv              their pages, size and sha256 (in git)
  portfolios/uploads/<architect id>/<32 hex>.pdf an uploaded PDF, after portfolio_check.py; the app makes the name
  portfolios/uploads/<sign-up id>/<32 hex>.pdf   the PDF of an architect who signed up and is not on Build Smart yet
  data/portfolio_files.json                      which one is in use, by architect id:
      {"AR015": {"architect": "Areeba Ahmad",
                 "current":  {"file": "9f...e1.pdf", "pages": 23, "bytes": 1600000, "sha256": "...", "since": "2026-12-25 14:05"},
                 "previous": {"original": true},
                 "pdf_change": "upload", "pdf_changed": "2026-12-25 14:05", "projects_changed": "2026-12-25 14:10"}}
      No entry: the original is in use.

An architect changes only their own (the login says who, never an argument). A new file is written first and the record after
it, both in the data lock, so a failure or two uploads at once never leave half a change. One previous PDF is kept.
"""
import csv
import hashlib
import json
import os
import re
import secrets
from contextlib import suppress
from datetime import datetime, timedelta
from pathlib import Path

import accounts
import activity
import architect as architect_side   # who is logged in, and plain messages for a file that cannot be saved
import guard_rails
import portfolio_check
import portfolio_fetch
import portfolio_pdf
import records
import tools
from tools import error, same

RECORD = "portfolio_files.json"
MANIFEST = "portfolio_manifest.csv"
UPLOAD_NAME = re.compile(r"[0-9a-f]{32}\.pdf")
ID = re.compile(r"AR\d{3,}")
SIGNUP_ID = re.compile(r"AS\d{3,}")   # architect_signup.py
MAX_PROJECTS = 15
LIMITS = {"Project": 60, "City": 30, "Year": 15, "Size": 30}   # with these a full list is still a one-page summary
COLUMNS = ("Project", "Type", "City", "Year", "Size", "Kind")
KINDS = {"Client work": "Professional", "University": "Academic"}   # on the screen -> in portfolios.csv
ORIGINAL = {"original": True}


# ---------- places ----------
def originals_dir() -> Path:
    return Path(os.environ.get("BUILD_SMART_PORTFOLIOS") or tools.PROJECT_DIR / "portfolios")


def uploads_dir() -> Path:
    return tools.FILES_DIR / "portfolios" / "uploads"


def _place(row: dict, version: dict | None) -> Path | None:
    """The file of a version of the record, only inside its own folder and only when it is there."""
    if not version:
        return None
    if version.get("original"):
        name = re.split(r"[\\/]", row.get("portfolio_file") or "")[-1]
        path = originals_dir() / name if name.lower().endswith(".pdf") else None
    else:
        name, who = str(version.get("file", "")), row.get("architect_id", "")
        path = uploads_dir() / who / name if UPLOAD_NAME.fullmatch(name) and ID.fullmatch(who) else None
    return path if path and path.is_file() else None


def _original_name(row: dict, version: dict | None) -> str:
    """The name of the original that this version is, or ""."""
    return re.split(r"[\\/]", row.get("portfolio_file") or "")[-1] if version and version.get("original") else ""


def _there(row: dict, version: dict | None) -> bool:
    """The file is here, or it is an original that the online copy brings when somebody opens it."""
    return _place(row, version) is not None or portfolio_fetch.offers(_original_name(row, version))


# ---------- the record ----------
def _read() -> dict:
    """The record; {} when there is none. ValueError when it is broken, so a change never writes over it."""
    path = tools.DATA_DIR / RECORD
    if not path.exists():
        return {}
    found = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(found, dict) or not all(isinstance(v, dict) for v in found.values()):
        raise ValueError(f"{RECORD} is not a record of portfolio files")
    return found


def _read_if_good() -> dict:
    try:
        return _read()
    except (OSError, ValueError):
        return {}


def _write(record: dict) -> None:
    tools.safe_files.write_text(tools.DATA_DIR / RECORD, json.dumps(record, ensure_ascii=False, indent=1))


def record_bytes() -> bytes:
    """For the demo's fingerprint: an upload is a change of the demo, so a new day does not reset it away."""
    path = tools.DATA_DIR / RECORD
    return path.read_bytes() if path.is_file() else b""


def _entry(record: dict, row: dict) -> dict:
    """The architect's entry, only when the ID and the name fit (an ID can be used again after a reset)."""
    entry = record.get(row.get("architect_id", "")) or {}
    return entry if same(entry.get("architect", ""), row["architect"]) else {}


def _row(architect_id: str) -> dict | None:
    return next((r for r in tools.read_rows("architects.csv") if architect_id and r.get("architect_id") == architect_id), None)


# ---------- reading ----------
def _manifest() -> dict:
    try:
        with open(originals_dir() / MANIFEST, newline="", encoding="utf-8") as f:
            return {r["file"]: r for r in csv.DictReader(f)}
    except (OSError, KeyError):
        return {}


def _tables() -> dict:
    return {"record": _read_if_good(), "manifest": _manifest(), "projects": tools.read_rows("portfolios.csv")}


def _status(row: dict, tables: dict) -> dict:
    entry = _entry(tables["record"], row)
    current = entry.get("current") or ORIGINAL
    path = _place(row, current)
    pages, full = current.get("pages"), _there(row, current)
    if full and current.get("original"):
        known = tables["manifest"].get(_original_name(row, current)) or {}   # another file under the same name: its pages are not known
        same_file = path is None or known.get("bytes") == str(path.stat().st_size)
        pages = int(known["pages"]) if same_file and known.get("pages", "").isdigit() else None
    story = tools.demo_story_day() or tools.DEMO_DAY
    return {"architect_id": row.get("architect_id", ""), "architect": row["architect"], "full": full, "pages": pages,
            "since": (current.get("since") or story.isoformat()) if full else "",
            "can_put_back": _there(row, entry.get("previous")),
            "projects": sum(1 for p in tables["projects"] if same(p["architect"], row["architect"])),
            "pdf_change": entry.get("pdf_change", ""), "pdf_changed": entry.get("pdf_changed", ""),
            "projects_changed": entry.get("projects_changed", "")}


def status(architect_id: str) -> dict | None:
    """What the card says about one architect; None when there is no such architect. No PDF is opened."""
    row = _row(architect_id)
    return _status(row, _tables()) if row else None


def statuses() -> list[dict]:
    """The same for every architect, for the admin's list."""
    tables = _tables()
    return [_status(row, tables) for row in tools.read_rows("architects.csv")]


def full_pdf(architect_id: str) -> bytes:
    """The architect's own PDF as it is in use NOW, so the button of an old answer opens a new upload too."""
    row = _row(architect_id)
    current = (_entry(_read_if_good(), row).get("current") or ORIGINAL) if row else None
    path = _place(row, current) if row else None
    if path is None and row and portfolio_fetch.bring(_original_name(row, current)):
        path = _place(row, current)
    if path is None:
        raise FileNotFoundError("There is no full portfolio for this architect now.")
    return path.read_bytes()


def summary_pdf(architect_id: str) -> bytes:
    """The one-page summary, made now from the project list. Never the architect's own PDF."""
    row = _row(architect_id)
    found = tools.portfolio_of(row["architect"]) if row else {}
    if not found.get("projects"):
        raise FileNotFoundError("There is no project list for this architect now.")
    return portfolio_pdf.make(found)


def project_rows(architect_id: str) -> list[dict]:
    """The architect's list as the My projects table shows it."""
    row, shown = _row(architect_id), {v: k for k, v in KINDS.items()}
    return [{"Project": p["project"], "Type": p["type"], "City": p["city"], "Year": p["year"], "Size": p["size"],
             "Kind": shown.get(p["stage"], "University")}
            for p in tools.read_rows("portfolios.csv") if row and same(p["architect"], row["architect"])]


def recent_changes(days: int = 7, now: datetime | None = None) -> list[dict]:
    """[{"architect", "what": "upload" | "put back" | "projects", "when"}] of the last days, for the admin."""
    now, found = now or tools.current_moment(), []
    rows, record = tools.read_rows("architects.csv"), _read_if_good()
    for row in rows:
        entry = _entry(record, row)
        for what, when in ((entry.get("pdf_change"), entry.get("pdf_changed")), ("projects", entry.get("projects_changed"))):
            with suppress(TypeError, ValueError):
                if what and now - datetime.strptime(when, "%Y-%m-%d %H:%M") <= timedelta(days=days):
                    found.append({"architect": row["architect"], "what": what, "when": when})
    return sorted(found, key=lambda c: c["when"], reverse=True)


# ---------- an architect changes their own ----------
BROKEN = ("The list of portfolio files cannot be read now, so nothing was changed. The Build Smart team can see it in the admin "
          "panel. Please try again later.")


def _mine(architect: str):
    """(the row of the signed-in architect, None) or (None, error)."""
    name, problem = architect_side._who(architect)
    if problem:
        return None, problem
    row = _row(architect_side.my_id())
    return (row, None) if row and same(row["architect"], name) else (None, error(architect_side.NOT_ARCHITECT))


def _sweep(architect_id: str, entry: dict) -> None:
    """Delete this architect's uploads the record no longer names. A file open in a viewer goes the next time."""
    keep = {(entry.get(k) or {}).get("file") for k in ("current", "previous")}
    folder = uploads_dir() / architect_id
    if folder.is_dir():
        for path in folder.iterdir():
            if UPLOAD_NAME.fullmatch(path.name) and path.name not in keep:
                with suppress(OSError):
                    path.unlink()


@activity.action("portfolio_upload", role="architect")
@architect_side.saves_safely("new portfolio PDF")
def use_pdf(checked: dict, agreed: bool, architect: str = "") -> dict:
    """The checked copy becomes the full portfolio homeowners get. The one in use until now is kept as the previous one."""
    row, problem = _mine(architect)
    if problem:
        return problem
    if not portfolio_check.went_through(checked):
        return error("This PDF is not checked yet. Please choose the file again.")
    if agreed is not True:
        return error("Please tick the box first: your own work, and no phone number, email or ID number on a page.")
    try:
        record = _read()
    except ValueError:
        return error(BROKEN)
    entry, now, who = dict(_entry(record, row)), tools.now_text(), row["architect_id"]
    in_use = entry.get("current") or ORIGINAL
    folder, name = uploads_dir() / who, secrets.token_hex(16) + ".pdf"
    folder.mkdir(parents=True, exist_ok=True)
    tools.safe_files.write_bytes(folder / name, checked["pdf"])
    entry.update({"architect": row["architect"], "previous": in_use if _there(row, in_use) else None, "pdf_change": "upload",
                  "pdf_changed": now, "current": {"file": name, "pages": checked["pages"], "bytes": len(checked["pdf"]),
                                                  "sha256": hashlib.sha256(checked["pdf"]).hexdigest(), "since": now}})
    try:
        _write({**record, who: entry})
    except BaseException:
        with suppress(OSError):
            (folder / name).unlink()
        raise
    _sweep(who, entry)
    return {"ok": True, "message": f"Your new portfolio is in use. Homeowners now open this PDF ({checked['pages']} "
                                   f"page{'' if checked['pages'] == 1 else 's'})."}


@activity.action("portfolio_put_back", role="architect")
@architect_side.saves_safely("change back to the previous PDF")
def put_back(architect: str = "") -> dict:
    """The previous PDF is in use again, and the other one becomes the previous."""
    row, problem = _mine(architect)
    if problem:
        return problem
    try:
        record = _read()
    except ValueError:
        return error(BROKEN)
    entry, now = dict(_entry(record, row)), tools.now_text()
    if not _there(row, entry.get("previous")):
        return error("There is no previous PDF to put back.")
    entry["current"], entry["previous"] = {**entry["previous"], "since": now}, entry.get("current") or ORIGINAL
    entry.update(pdf_change="put back", pdf_changed=now)
    _write({**record, row["architect_id"]: entry})
    return {"ok": True, "message": "The previous PDF is in use again."}


def _cell(value) -> str:
    return "" if value is None or value != value else " ".join(str(value).split())   # an empty table cell is None or NaN


def check_projects(rows: list) -> dict:
    """{"ok": True, "rows": the clean rows for portfolios.csv} or {"ok": False, "error": ...}. Nothing is saved."""
    from architect_admin import WORK_TYPES   # here: architect_admin imports modules that need this one
    rows = [{c: _cell(r.get(c)) for c in COLUMNS} for r in rows]
    rows = [r for r in rows if any(r.values())]   # an empty line of the table
    if len(rows) > MAX_PROJECTS:
        return error(f"The list can have {MAX_PROJECTS} projects at most, so the summary stays one page. Yours has {len(rows)}.")
    clean, seen = [], set()
    for number, r in enumerate(rows, 1):
        where = f"Project {number}"
        if not r["Project"]:
            return error(f"{where} has no name. Write a name or delete the line.")
        if r["Type"] not in WORK_TYPES:
            return error(f"{where}: please choose the type from the list.")
        if r["Kind"] not in KINDS:
            return error(f"{where}: please choose Client work or University.")
        for column, most in LIMITS.items():
            text = r[column]
            if portfolio_check.EMAIL_RE.search(text) or portfolio_check.WEB_RE.search(text) or guard_rails.BARE_URL_RE.search(text):
                return error(f"{where}: please take the email or web address out. Homeowners reach you through Build Smart.")
            if guard_rails.fence_text(text, "the architect")[1] or guard_rails.FENCE_MARK_RE.search(text):
                return error(f"{where}: this text reads like an order to the assistant. Please write only facts about the project.")
            text = guard_rails.redact(text)   # a phone, card or ID number never reaches the file
            if len(text) > most:
                return error(f"{where}: {column.lower()} can have {most} characters at most, without phone numbers.")
            try:
                text.encode("cp1252")
            except UnicodeEncodeError:
                return error(f"{where}: please write the {column.lower()} in English letters, so the summary PDF can print it.")
            r[column] = text
        key = tuple(r[c].lower() for c in COLUMNS)
        if key in seen:
            return error(f"{where} is in the list twice. Please delete one.")
        seen.add(key)
        clean.append({"project": r["Project"], "type": r["Type"], "city": r["City"], "year": r["Year"], "size": r["Size"],
                      "stage": KINDS[r["Kind"]]})
    return {"ok": True, "rows": clean}


@activity.action("portfolio_projects", role="architect")
@architect_side.saves_safely("project list")
def save_projects(rows: list, architect: str = "") -> dict:
    """The architect's own rows of portfolios.csv, their number in architects.csv and the record, all together or not at all."""
    me, problem = _mine(architect)
    if problem:
        return problem
    checked = check_projects(rows)
    if not checked["ok"]:
        return checked
    projects, architects = tools.read_rows("portfolios.csv"), tools.read_rows("architects.csv")
    if projects.unreadable or architects.unreadable:
        return error("The project list cannot be saved now, because a records file has a problem. The Build Smart team can see it.")
    try:
        record = _read()
    except ValueError:
        return error(BROKEN)
    own = [i for i, p in enumerate(projects) if same(p["architect"], me["architect"])]
    at = own[0] if own else len(projects)
    others_before = [p for i, p in enumerate(projects) if i < at]
    others_after = [p for i, p in enumerate(projects) if i > at and i not in own]
    new = others_before + [{"architect": me["architect"], **r} for r in checked["rows"]] + others_after
    for row in architects:
        if row.get("architect_id") == me["architect_id"]:
            row["portfolio_projects"] = str(len(checked["rows"]))
    entry = {**_entry(record, me), "architect": me["architect"], "projects_changed": tools.now_text()}
    old = {name: (tools.DATA_DIR / name).read_bytes() for name in ("portfolios.csv", "architects.csv")}
    try:
        tools.write_rows("portfolios.csv", new, records.columns_of(tools.DATA_DIR, "portfolios.csv"))
        tools.write_rows("architects.csv", list(architects), records.columns_of(tools.DATA_DIR, "architects.csv"))
        _write({**record, me["architect_id"]: entry})
    except BaseException:
        for name, content in old.items():   # nothing is left half saved
            if (tools.DATA_DIR / name).read_bytes() != content:
                tools.safe_files.write_bytes(tools.DATA_DIR / name, content)
        tools.files_saved.set([])           # so the message does not say that something was saved
        raise
    count = len(checked["rows"])
    return {"ok": True, "message": f"Your project list is saved: {count} project{'' if count == 1 else 's'}. The chat and the "
                                   "quick summary use it now."}


# ---------- an architect who signs up (architect_signup.py): the PDF waits in a folder of its own until the team says yes ----------
def _signup_file(signup_id: str, name: str) -> Path | None:
    """The PDF of a sign-up, only inside its own folder and only when it is there."""
    path = uploads_dir() / signup_id / name if SIGNUP_ID.fullmatch(signup_id or "") and UPLOAD_NAME.fullmatch(name or "") else None
    return path if path and path.is_file() else None


def signup_pdf(signup_id: str, name: str) -> bytes:
    path = _signup_file(signup_id, name)
    if path is None:
        raise FileNotFoundError("the PDF of this sign-up is not there")
    return path.read_bytes()


def keep_for_signup(signup_id: str, checked: dict) -> str:
    """Write the checked copy and return its name. Nothing is kept that did not come out of portfolio_check.prepare."""
    if not SIGNUP_ID.fullmatch(signup_id or "") or not portfolio_check.went_through(checked):
        raise ValueError("this PDF is not checked")
    folder, name = uploads_dir() / signup_id, secrets.token_hex(16) + ".pdf"
    folder.mkdir(parents=True, exist_ok=True)
    tools.safe_files.write_bytes(folder / name, checked["pdf"])
    return name


def drop_signup(signup_id: str = "", keep: str = "") -> int:
    """Remove the PDFs of one sign-up (all but keep), or of all of them (the demo reset). Returns how many there were."""
    count, base = 0, uploads_dir()
    for folder in [base / signup_id] if signup_id else (list(base.iterdir()) if base.is_dir() else []):
        if not SIGNUP_ID.fullmatch(folder.name) or not folder.is_dir():
            continue
        for path in list(folder.iterdir()):
            if UPLOAD_NAME.fullmatch(path.name) and path.name != keep:   # only files the app made
                count += 1
                with suppress(OSError):
                    path.unlink()   # one that is open in a viewer goes the next time
        with suppress(OSError):
            folder.rmdir()
    return count


def take_over(signup_id: str, name: str, row: dict, pages: int) -> None:
    """The PDF of a sign-up becomes the full portfolio of the new architect (row of architects.csv). The caller holds the data lock
    and removes what is half done with clear_uploads(architect id) when a later step fails."""
    pdf, who, now = signup_pdf(signup_id, name), row["architect_id"], tools.now_text()
    folder, new = uploads_dir() / who, secrets.token_hex(16) + ".pdf"
    folder.mkdir(parents=True, exist_ok=True)
    tools.safe_files.write_bytes(folder / new, pdf)
    _write({**_read(), who: {"architect": row["architect"], "previous": None, "pdf_change": "signed up", "pdf_changed": now,
                             "current": {"file": new, "pages": pages, "bytes": len(pdf), "sha256": hashlib.sha256(pdf).hexdigest(),
                                         "since": now}}})


# ---------- the reset, and an architect who goes or comes ----------
def clear_uploads(architect_id: str = "") -> int:
    """
    Remove the uploads and the record of one architect, or of all (the demo reset). The originals in portfolios/ are never touched.
    The caller holds the data lock. Returns how many uploads there were.
    """
    if architect_id:
        record = _read_if_good()
        if record.pop(architect_id, None) is not None:
            if record:
                _write(record)
            else:
                (tools.DATA_DIR / RECORD).unlink(missing_ok=True)   # no file is "every original is in use", as at the start
    else:
        (tools.DATA_DIR / RECORD).unlink(missing_ok=True)
    count, base = 0, uploads_dir()
    for folder in [base / architect_id] if architect_id else (list(base.iterdir()) if base.is_dir() else []):
        if not folder.is_dir() or not ID.fullmatch(folder.name):
            continue
        for path in list(folder.iterdir()):
            if UPLOAD_NAME.fullmatch(path.name):   # only files the app made, never another one
                count += 1
                with suppress(OSError):
                    path.unlink()
        with suppress(OSError):
            folder.rmdir()
    return count
