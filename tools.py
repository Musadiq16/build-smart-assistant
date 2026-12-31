# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
The tools of the Build Smart agent: five tools (phase 7a-2), each with actions; each action is one step,
a Python function in this file.

Gemini only CHOOSES a tool. The Python code in this file RUNS it.
Every safety rule (name given, slot free, hire rule) is checked here in code,
so even if Gemini makes a mistake, nothing wrong is written to the CSV files.

Version 9: the free slots are made from each architect's working hours for the next 30 days
(ensure_slot_calendar), a time that is not free gets its reason and the nearest free times,
hiring opens when the architect marks the meeting as held, and the demo story moves to today
(prepare_demo).
"""

import contextvars
import csv
import functools
import hashlib
import json
import math
import os
import re
from datetime import date, datetime, time, timedelta
from pathlib import Path

import accounts    # phase 9b: who is signed in (S1)
import activity    # phase 4: the activity log
import error_path  # version 6: where errors go
from orders import order   # marks what is said to Gemini only, so the reply check can take a copy out of a reply
import places      # 28 December 2026: which city is near which
import rag         # version 8: the rulebook search (RAG)
import records     # phase 5, part 2: CSV files edited by hand are read safely
import safe_files  # review fix B1: the file lock and safe writes
import tool_specs  # the one place where the tools and their inputs are named (also the MCP server's list)
import updates     # phase 9b-2: the notices between a homeowner and an architect (two lines for each action)

# Folder that holds the CSV files. Tests point this to a copy of the data.
DATA_DIR = Path(os.environ.get("BUILD_SMART_DATA", Path(__file__).parent / "data"))
# The project folder: agreement and report PDFs live here (agreements/, reports/).
PROJECT_DIR = Path(__file__).parent
# Where the agreements/ and reports/ folders are read and written. The project folder, unless
# a test points it to a copy (BUILD_SMART_FILES), so tests never add files to the real folders.
FILES_DIR = Path(os.environ.get("BUILD_SMART_FILES", PROJECT_DIR))

# Words that are not a real name. Gemini sometimes invents these.
FAKE_NAMES = {"", "unknown", "user", "customer", "homeowner", "client", "n/a", "none", "test"}

# Said every time a rate, a fee, a booking or a hire request comes up.
NEGOTIATION_NOTE = ("Rates are negotiable. The homeowner can discuss the final fee with the "
                    "architect before the agreement.")


# ---------- small helpers ----------

# Review fix B10: the demo date chosen in the side panel belongs to one browser session. app.py sets
# it at the start of every run of that session (each run has its own thread, so its own value).
# None: BUILD_SMART_TODAY (tests and the terminal) or the real date. REAL_DATE: the real date, even
# when BUILD_SMART_TODAY is set. A date ("2026-12-09"): that date, for this session only.
REAL_DATE = "real"
_session_day = contextvars.ContextVar("build_smart_session_day", default=None)


def set_session_day(day) -> None:
    """The demo date of this session (see above). Never changes the date of other sessions."""
    _session_day.set(day.isoformat() if isinstance(day, date) else (day or None))


def fixed_day() -> date | None:
    """The fixed date of this session or program, or None when the real date is used."""
    chosen = _session_day.get()
    if chosen == REAL_DATE:
        return None
    chosen = chosen or os.environ.get("BUILD_SMART_TODAY")
    return date.fromisoformat(chosen) if chosen else None


def program_day() -> date:
    """The date of the whole program: BUILD_SMART_TODAY (tests, terminal) or the real date, never a
    session's demo date. Shared files are cleaned up by this date (the slot calendar)."""
    fixed = os.environ.get("BUILD_SMART_TODAY")
    return date.fromisoformat(fixed) if fixed else date.today()


def today() -> date:
    """Today's date. The session's demo date or BUILD_SMART_TODAY can fix it for demos and tests."""
    return fixed_day() or date.today()



def now_text() -> str:
    """The time written on new rows. With a fixed demo date, that date at 00:00."""
    if fixed_day():
        return f"{today().isoformat()} 00:00"
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def current_moment() -> datetime:
    """Now. With a fixed demo date, the day starts at midnight, so all its slots are ahead."""
    if fixed_day():
        return datetime.combine(today(), time(0, 0))
    return datetime.now()


def normalize_time(text: str) -> str:
    """Turn '4 PM', '4pm', '4:00 pm', '04:00 PM' or '16:00' into '04:00 PM'."""
    t = (text or "").strip().upper().replace(".", "")
    m = re.fullmatch(r"(\d{1,2})(?::(\d{2}))?\s*(AM|PM)?", t)
    if not m:
        return (text or "").strip()
    hour, minute, half = int(m.group(1)), int(m.group(2) or 0), m.group(3)
    if half is None:
        if hour > 23 or minute > 59:
            return (text or "").strip()
        half = "AM" if hour < 12 else "PM"
        hour = hour % 12 or 12
    if not 1 <= hour <= 12 or minute > 59:
        return (text or "").strip()
    return f"{hour:02d}:{minute:02d} {half}"


MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug",
                                       "sep", "oct", "nov", "dec"], 1)}


def normalize_date(text: str) -> str:
    """
    Turn '2026-12-05', '2026-12-5', '5 December', 'December 5', '5 Dec 2026' or
    '05/12/2026' (day first, as in Pakistan) into '2026-12-05'. Without a year, the nearest
    such date (phase 9c, P33: on 20 December, "3 December" has passed; it is not next year).
    (A real test: the backup model sent '5 December'.)
    """
    t = (text or "").strip().lower().replace(",", " ")
    t = re.sub(r"(\d)(st|nd|rd|th)\b", r"\1", t)
    day = month = year = None
    if m := re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", t):
        year, month, day = int(m[1]), int(m[2]), int(m[3])
    elif m := re.fullmatch(r"(\d{1,2})[/.-](\d{1,2})(?:[/.-](\d{4}))?", t):
        day, month, year = int(m[1]), int(m[2]), int(m[3]) if m[3] else None
    elif m := re.fullmatch(r"(\d{1,2})\s+([a-z]+)(?:\s+(\d{4}))?", t):
        day, month, year = int(m[1]), MONTHS.get(m[2][:3]), int(m[3]) if m[3] else None
    elif m := re.fullmatch(r"([a-z]+)\s+(\d{1,2})(?:\s+(\d{4}))?", t):
        month, day, year = MONTHS.get(m[1][:3]), int(m[2]), int(m[3]) if m[3] else None
    if not day or not month:
        return (text or "").strip()
    found = []
    for each in [year] if year else [today().year - 1, today().year, today().year + 1]:
        try:
            found.append(date(each, month, day))
        except ValueError:
            continue
    if not found:
        return (text or "").strip()
    return min(found, key=lambda d: (abs((d - today()).days), -d.toordinal())).isoformat()   # a tie: the later one


def slot_moment(date_text: str, time_text: str) -> datetime | None:
    try:
        return datetime.strptime(f"{date_text} {normalize_time(time_text)}", "%Y-%m-%d %I:%M %p")
    except ValueError:
        return None


def is_past(date_text: str, time_text: str) -> bool:
    moment = slot_moment(date_text, time_text)
    return moment is None or moment <= current_moment()


def time_passed(date_text: str, time_text: str) -> bool:
    """Phase 9c: a real time that is over (unlike is_past, False for a time that cannot be read)."""
    moment = slot_moment(date_text, time_text)
    return moment is not None and moment <= current_moment()


def data_lock():
    """Review fix B1: the lock of the data folder, for threads and other programs (safe_files.py)."""
    return safe_files.locked(DATA_DIR)


def locked(func):
    """Review fix B1: the whole tool (read, check, new ID, write) runs inside the data lock."""
    @functools.wraps(func)
    def run(*args, **kwargs):
        with data_lock():
            return func(*args, **kwargs)
    return run


def read_rows(file_name: str) -> list[dict]:
    """
    The readable rows of a data file (phase 5, part 2: records.py). A file edited by hand is read the same as
    one the app wrote (BOM, spaces, letter case, dates and times as Excel saves them); a row that cannot be read
    is left out (rows.skipped), kept in the file, and listed in the admin panel. Reading never writes.
    """
    with data_lock():
        rows = records.read(DATA_DIR, file_name)
        for reading in rows.readings:
            _log_reading(file_name, reading)
        return rows


_readings_logged = set()


def _log_reading(file_name: str, reading: tuple) -> None:
    """
    Part 2b: a date that could be read two ways and was read one way (from its column, or the 90-day rule) is a
    repair, not an error: it is recorded once in the activity log (role system), never in errors.csv, so the Errors
    count stays honest. It stays visible after the next save writes the date as 2026-12-05.
    """
    excel_row, column, cell, value, how = reading
    record_id, reason = f"row {excel_row}, {column}", f"'{cell}' read as {value}: {how}"
    key = (str(DATA_DIR), file_name, record_id, cell, value)
    if key in _readings_logged:
        return
    _readings_logged.add(key)
    done = any(r.get("action") == "read_date" and r.get("name") == file_name and r.get("record") == record_id
               and r.get("reason", "").startswith(f"'{cell}' read as {value}") for r in activity.rows())
    if not done:
        activity.record("read_date", kind="change", role="system", name=file_name, record_id=record_id, reason=reason)


TELL_KINDLY = "Say this kindly in one line and offer to try again later."   # for Gemini; architect.py leaves it out


def unreadable_records(file_name: str) -> dict | None:
    """
    Part 2b: an "only one" check reads this file (one open request per architect, one agreement per hire request,
    one report per visit, a new ID that others refer to). While the file is missing, 0 bytes or lacks a needed column,
    that check cannot be made, so the write is refused politely instead of maybe making a second one. None when fine.
    """
    if not read_rows(file_name).unreadable:
        return None
    what = {"consultations.csv": "consultation", "hire_requests.csv": "hire request", "agreements.csv": "agreement",
            "projects.csv": "project", "site_visits.csv": "site visit",
            "site_visit_reports.csv": "site visit report", "drawings.csv": "drawing",
            "drawing_requests.csv": "drawing", "visit_changes.csv": "site visit", "time_changes.csv": "time change"}.get(file_name, "Build Smart")
    return error(f"The {what} records cannot be read right now, so nothing new can be saved safely (it could repeat "
                 "one that is already there). Nothing was saved. The Build Smart team can see it in the admin panel "
                 "(Data check) and will fix it. " + order(TELL_KINDLY))


RECORD_WORDS = {"consultations.csv": "consultation", "hire_requests.csv": "hire request", "agreements.csv": "agreement",
                "site_visit_reports.csv": "site visit report"}


def unreadable_match(file_name: str, wanted: dict, open_statuses=(), shown=None) -> dict | None:
    """
    Phase 5, part 3 (gap 1): the "only one" checks per row. A row of this file that could not be read, whose cells in
    `wanted` (homeowner and architect, a hire request, a visit) can be read and match, and whose status is open or
    cannot be read, may be the very one the check looks for. Then the write is refused politely, as for a whole file
    that cannot be read. None when there is no such row. Without open_statuses the file has no status (reports).
    """
    for s in read_rows(file_name).skipped:
        if not all(s.values.get(column) and same(s.values[column], value) for column, value in wanted.items()):
            continue
        if open_statuses and s.values.get("status") not in (None,) + tuple(open_statuses):
            continue   # a readable closed status (rejected) never stops a new one
        what = RECORD_WORDS.get(file_name, "Build Smart")
        return error(f"A {what} row for {' and '.join(str(v) for v in (shown or wanted.values()))} in the records could not be "
                     "read, so a new one could repeat it. Nothing was saved. The Build Smart team can see it in the "
                     "admin panel (Data check) and will fix it. " + order(TELL_KINDLY))
    return None


_warned = set()   # the broken cells already recorded, so each one is recorded once


def number(row: dict, column: str, file_name: str, whole: bool = False):
    """
    Review fix L6: the number in one CSV cell, or None when it is broken (blank, "abc", not a
    whole number where one is needed). The caller skips only that row and carries on; the broken
    cell is recorded once in the error path as bad_data, so the team can fix the file.
    """
    raw = str(row.get(column) or "").replace(",", "").strip()
    try:
        value = float(raw)
        if math.isfinite(value) and (not whole or value == int(value)):
            return int(value) if whole else value
    except ValueError:
        pass
    row_name = next(iter(row.values()), "") or "a row"
    key = (file_name, row_name, column, raw)
    if key not in _warned:
        _warned.add(key)
        error_path.record("bad_data", f"{file_name}: the {column} of {row_name} is "
                                      f"'{raw[:20]}', not a {'whole ' if whole else ''}number.",
                          "Only this row was skipped; the tool answered with the other rows.", saved=False)
    return None


# Version 9: the demo data was written for this day. Moving the demo to today adds the same number
# of days to every date in it, so the examples work on any day ("2 December" never goes stale).
DEMO_DAY = date(2026, 11, 25)
DEMO_MARK = ".demo_day"        # in data/: the day the demo was last moved to


def move_dates(text: str, days: int) -> str:
    """Add days to every date (2026-11-24, also inside 2026-11-24 15:00) in a text."""
    return re.sub(r"\b(20\d\d-\d\d-\d\d)\b",
                  lambda m: (date.fromisoformat(m[1]) + timedelta(days=days)).isoformat(), text)


def demo_fingerprint() -> str:
    """
    A short code for the demo's records as they are now (every demo CSV file except the slot
    calendar, which grows by itself each day). It changes when anyone books, accepts or sends
    anything, so a new day can tell if the demo was used since it was moved.
    """
    digest = hashlib.sha256()
    for source in sorted((PROJECT_DIR / "demo_data").glob("*.csv")):
        if source.name == "consultation_slots.csv" or source.name in accounts.ACCOUNT_FILES:
            continue   # phase 9b: sign-ups and logins are not the demo story
        path = DATA_DIR / source.name
        digest.update(source.name.encode())
        digest.update(path.read_bytes() if path.is_file() else b"missing")
    import portfolio_store           # here, because portfolio_store needs tools
    uploads = portfolio_store.record_bytes()
    if uploads:                      # an architect's upload is a change too: a new day never resets it away
        digest.update(b"portfolio files" + uploads)
    signups = accounts.data_dir() / accounts.SIGNUPS
    if signups.is_file():            # and so is an architect who signed up
        digest.update(b"architect sign-ups" + signups.read_bytes())
    import conduct
    digest.update(conduct.record_bytes())
    import report_drafts
    digest.update(report_drafts.record_bytes())
    return digest.hexdigest()[:16]


def demo_mark() -> dict:
    """The day the demo story was last moved to, and its records then. {} if never moved here."""
    try:
        mark = json.loads((DATA_DIR / DEMO_MARK).read_text(encoding="utf-8"))
        return mark if isinstance(mark, dict) and mark.get("day") else {}
    except (OSError, ValueError):
        return {}


CONFIRMATION_FIELDS = ["confirmation_id", "consultation_id", "homeowner_name", "homeowner_id", "architect", "architect_id",
                       "meeting_date", "meeting_time", "confirmed_by", "confirmed_at", "via"]


@locked
def ensure_confirmations() -> int:
    """
    Phase 9a, at start: the meeting confirmations live in meeting_confirmations.csv and nowhere else, and a consultation
    keeps its own status ("accepted"). A data folder from before this phase has no such file: it is made (empty), and a
    consultation still marked "held" gets its confirmation row (confirmed by its architect, via "before phase 9a") and is
    set back to "accepted". Each change is a repair in the activity log. Returns how many consultations were moved.
    """
    if not (DATA_DIR / "meeting_confirmations.csv").exists():
        write_rows("meeting_confirmations.csv", [], CONFIRMATION_FIELDS)
    consultations = read_rows("consultations.csv")
    held = [c for c in consultations if c["status"] == "held"]
    if consultations.unreadable or not held or read_rows("meeting_confirmations.csv").unreadable:
        return 0
    for c in held:
        if not confirmation_of(c):
            append_row("meeting_confirmations.csv", {
                "confirmation_id": next_id(read_rows("meeting_confirmations.csv"), "confirmation_id", "M"),
                "consultation_id": c["consultation_id"], "homeowner_name": c["homeowner_name"],
                "homeowner_id": c.get("homeowner_id", ""), "architect": c["architect"],
                "architect_id": c.get("architect_id", ""), "meeting_date": c["date"], "meeting_time": c["time"],
                "confirmed_by": c["architect"], "confirmed_at": now_text(), "via": "before phase 9a"})
        c["status"] = "accepted"
        activity.record("repair_meeting", kind="change", role="system", name=c["architect"],
                        record_id=c["consultation_id"], reason="status held moved to the confirmation file")
    write_rows("consultations.csv", consultations, records.columns_of(DATA_DIR, "consultations.csv"))
    return len(held)


def known_cities() -> list[str]:
    """Phase 9b: the cities the sign-up offers: where the architects work, and Lahore. "Other city" is typed by the person."""
    try:
        found = {r["city"].strip() for r in read_rows("architects.csv") if r.get("city", "").strip()}
    except (OSError, KeyError):
        found = set()
    return sorted(found | {"Lahore"})


OTHER_CITY = "Other city"   # phase 9b-2: the project city may be one the list does not know; the person types it


def clean_project_city(text) -> tuple[str, str]:
    """
    Phase 9b-2: the city of the project (the building site). Returns (city, '') or ('', what is wrong, with the next step).
    A city of the list is saved with its own spelling. Any other city is allowed when the person typed it (letters and
    spaces only, at most 40 characters): that is "Other city". The architect's city is never used.
    """
    city = " ".join(str(text or "").split())
    cities = ", ".join(known_cities())
    if not city:
        return "", ("The project city is missing. Next step: " + order("ask the person in which city the project will be built.")
                    + f" The list is {cities}, or Other city (they type the name).")
    if city.lower() == OTHER_CITY.lower():
        return "", "Other city needs the name. Next step: " + order("ask the person to type the name of the city.")
    if len(city) > 40:
        return "", "The city name is longer than 40 characters. Next step: " + order("ask for the city name only.")
    if not all((ch.isascii() and ch.isalpha()) or ch == " " for ch in city):
        return "", ("A city name has English letters and spaces only. Next step: "
                    + order("ask the person to type the name of the city in English letters, without numbers or signs."))
    known = next((c for c in known_cities() if same(c, city)), "")
    return (known or city.title()), ""


def is_other_city(city: str) -> bool:
    """True when a project city is not on the list (typed as Other city)."""
    return bool((city or "").strip()) and not any(same(c, city) for c in known_cities())


def ensure_accounts() -> int:
    """Phase 9b, at start: a data folder with no account files gets the demo accounts (and their hashes) from demo_data."""
    if all((DATA_DIR / name).exists() for name in accounts.ACCOUNT_FILES[:2]):
        return 0
    return accounts.restore_demo_accounts(PROJECT_DIR / "demo_data")


# Phase 9b: the ID columns. {file: ((ID column, the name column it comes after, who it is), ...)}
ID_COLUMNS = {
    "consultations.csv": (("homeowner_id", "homeowner_name", "homeowner"), ("architect_id", "architect", "architect")),
    "hire_requests.csv": (("homeowner_id", "homeowner_name", "homeowner"), ("architect_id", "architect", "architect")),
    "agreements.csv": (("homeowner_id", "homeowner_name", "homeowner"), ("architect_id", "architect", "architect")),
    "projects.csv": (("homeowner_id", "homeowner_name", "homeowner"), ("architect_id", "architect", "architect")),
    "site_visits.csv": (("homeowner_id", "homeowner_name", "homeowner"), ("architect_id", "architect", "architect")),
    "meeting_confirmations.csv": (("homeowner_id", "homeowner_name", "homeowner"),
                                  ("architect_id", "architect", "architect")),
    "site_visit_reports.csv": (("homeowner_id", "", "visit"), ("architect_id", "architect", "architect")),
    "decisions.csv": (("architect_id", "architect", "architect"),),
    "notifications.csv": (("to_id", "to_name", "notice"),),
}


def upgrade_ids() -> int:
    """
    Phase 9b, at start, once: a data folder from before the logins has no ID columns. For each file whose header lacks
    one, the column is added and filled by matching the saved name to ONE demo account (a name that matches none or
    more than one is left blank: the row is then listed on Data check and never matched by name). It runs only while
    the column is missing, so after this nothing is ever matched by name again. Each file is a repair in the activity log.
    Returns how many files were changed.
    """
    changed = 0
    with data_lock():
        if not (DATA_DIR / "architects.csv").is_file():
            return 0
        ensure_accounts()
        homeowners = {}
        for h in accounts._read(accounts.HOMEOWNERS):
            homeowners.setdefault(h["name"].strip().lower(), []).append(h["homeowner_id"])
        path = DATA_DIR / "architects.csv"
        with open(path, newline="", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            header, rows = list(reader.fieldnames or []), list(reader)
        if "architect_id" not in header and header:
            demo_ids = {}
            with open(PROJECT_DIR / "demo_data" / "architects.csv", newline="", encoding="utf-8-sig") as f:
                demo_ids = {r["architect"].strip().lower(): r.get("architect_id", "") for r in csv.DictReader(f)}
            for row in rows:
                row["architect_id"] = demo_ids.get(row.get("architect", "").strip().lower(), "")
            safe_files.write_csv(path, rows, header + ["architect_id"], extrasaction="ignore")
            activity.record("repair_ids", kind="change", role="system", record_id="architects.csv",
                            reason="architect_id column added (phase 9b)")
            changed += 1
        architects = {}
        with open(path, newline="", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                architects.setdefault(r["architect"].strip().lower(), []).append(r.get("architect_id", ""))

        def one(table, name):
            found = table.get((name or "").strip().lower(), [])
            return found[0] if len(found) == 1 and found[0] else ""

        visit_owner = {}
        for file, columns in ID_COLUMNS.items():
            path = DATA_DIR / file
            if not path.is_file():
                continue
            with open(path, newline="", encoding="utf-8-sig") as f:
                reader = csv.DictReader(f)
                header, rows = list(reader.fieldnames or []), list(reader)
            missing = [c for c in columns if c[0] not in header]
            if file == "site_visits.csv" and not missing:
                visit_owner = {r.get("visit_id", ""): r.get("homeowner_id", "") for r in rows}
            if not header or not missing:
                continue
            for column, after, who in missing:
                at = header.index(after) + 1 if after in header else len(header)
                header.insert(at, column)
                for row in rows:
                    if who == "homeowner":
                        row[column] = one(homeowners, row.get(after))
                    elif who == "architect":
                        row[column] = one(architects, row.get(after))
                    elif who == "visit":
                        row[column] = visit_owner.get(row.get("visit_id", ""), "")
                    else:   # a notice: the person it is for, by role
                        row[column] = one(architects if row.get("to_role") == "architect" else homeowners,
                                          row.get(after))
            if file == "site_visits.csv":
                visit_owner = {r.get("visit_id", ""): r.get("homeowner_id", "") for r in rows}
            safe_files.write_csv(path, rows, header, extrasaction="ignore")
            activity.record("repair_ids", kind="change", role="system", record_id=file,
                            reason="ID columns added and filled from the names once (phase 9b)")
            changed += 1
    return changed


def prepare_demo() -> list[str]:
    """
    Version 9, when the app or the chat starts. Returns what was done, one line each.
      - First start on this computer or server: the demo is reset and moved to today (dates,
        report and agreement PDFs, free slots for 30 days).
      - A new day, and nobody used the demo since it was moved: moved to today again.
      - A new day, but the demo was used (a booking, an acceptance...): nothing is reset, so a
        homeowner's requests are never lost overnight. The reset button moves it when wanted.
      - A fixed date (BUILD_SMART_TODAY, the demo date in the side panel, tests): never moved.
    In every case the free slots are kept 30 days ahead of the app's date.
    """
    with data_lock():   # review fix B1: two sessions starting together check and move the demo once
        return _prepare_demo()


def _prepare_demo() -> list[str]:
    fixed = fixed_day() is not None
    mark = demo_mark()
    # Review finding L5: data/ is not in git, so a fresh clone has none. It is built from demo_data on the first
    # start, also with a fixed date (BUILD_SMART_TODAY), which then never moves it again.
    # Part 2b: only a data/ with none of the data files is a fresh start. One file missing (architects.csv was the
    # test before) reset every record at the next start. A missing .demo_day with data there never resets or moves
    # the story either: the data is kept, Data check lists it, and only a manual reset starts a new story.
    fresh = not any((DATA_DIR / name).exists() for name in records.FILES)
    if not fresh:
        upgrade_ids()   # phase 9b: a data folder from before the logins gets its ID columns once, before anything reads it
    if fresh or (not fixed and mark and mark["day"] != today().isoformat()
                 and mark.get("fingerprint") == demo_fingerprint()):
        return reset_demo_data(move_to_today=True, clear_chats=False)   # phase 8b: a move to today keeps the saved chats
    restored = ensure_accounts()   # phase 9b: the account files, made from demo_data when they are missing
    import drawings                # 27 December 2026
    drawings.ensure_files()
    import visit_time
    visit_time.ensure_file()
    import new_time                # 31 December 2026
    new_time.ensure_file()
    moved = ensure_confirmations()   # phase 9a: before the slots, which follow the consultations
    added = ensure_slot_calendar()
    started = activity.ensure_log()   # phase 4: the first start on a computer with no activity log yet
    return ([f"made the account files from the demo accounts ({restored} accounts)"] if restored else []) + \
        ([f"moved {moved} held meeting(s) to meeting_confirmations.csv"] if moved else []) + \
        ([f"made {added} free consultation slots"] if added else []) + \
        ([f"started the activity log with {started} rows from the demo records"] if started else []) + \
        remake_demo_pdfs(only_missing=True)   # L5: the demo PDFs are not in git either


def demo_mark_problems(folder) -> list[dict]:
    """
    Part 2b, for the admin panel's Data check: data/.demo_day is missing while data files are there. With a fixed
    program date (BUILD_SMART_TODAY: tests, the terminal) the story never moves, so the mark is not needed then.
    """
    folder = Path(folder)
    if os.environ.get("BUILD_SMART_TODAY") or (folder / DEMO_MARK).exists():
        return []
    if not any((folder / name).exists() for name in records.FILES):
        return []
    return [{"file": DEMO_MARK, "row": None, "column": "", "value": "",
             "problem": "The file that says on which day the demo story started is missing.",
             "action": "The data is kept as it is. The story is never reset or moved by itself; only Reset demo data "
                       "(admin panel, Demo tools) starts a new story."}]


def demo_story_day() -> date | None:
    """Version 9: the day the demo story starts on (the last move), for the side panel."""
    day = demo_mark().get("day", "")
    try:
        return date.fromisoformat(day)
    except ValueError:
        return None


def reading_day() -> date:
    """
    Phase 5, part 3 (gap 3): the day a date that could be read two ways (05/12/2026) is read by, with the 90-day rule:
    the day the demo story started (data/.demo_day), or the program's date when there is no marker. Never a session's
    demo date: one file is shared by every session, so every session must read a cell the same way (part 2b used
    the session's date, so two sessions could read the same cell as two different days).
    """
    return demo_story_day() or program_day()


records.app_day = reading_day


def remake_demo_pdfs(only_missing: bool = False) -> list[str]:
    """
    Version 9: after the dates moved, the demo agreement and report PDFs are made again from the
    moved rows, so a downloaded PDF shows the same dates as the agent. A PDF that cannot be made
    is left as it was: the demo still works. Phase 5: each PDF goes to a temporary file first, then
    one replace, so one open in a viewer is kept whole; the problem is recorded in the error path.
    Review finding L5, only_missing: the demo PDFs are not in git, so a fresh clone makes the ones it lacks.
    """
    done = []
    demo_pdfs = set()
    for name in ("agreements.csv", "site_visit_reports.csv"):
        with open(PROJECT_DIR / "demo_data" / name, newline="", encoding="utf-8") as f:
            demo_pdfs |= {row.get("pdf_file") for row in csv.DictReader(f) if row.get("pdf_file")}
    if only_missing and all((FILES_DIR / p).is_file() for p in demo_pdfs):
        return done   # nothing to make: the PDF library is not even loaded
    try:
        import agreement_pdf   # only here: the chat itself never loads the PDF library
        import report_pdf
    except ImportError as problem:
        return [f"kept the demo PDFs as they were ({problem})"]

    def remake(relative: str, make) -> None:
        if only_missing and (relative not in demo_pdfs or (FILES_DIR / relative).is_file()):
            return
        try:
            (FILES_DIR / relative).parent.mkdir(parents=True, exist_ok=True)   # L5: reports/ is not in git
            safe_files.write_bytes(FILES_DIR / relative, make())
            done.append(f"made {relative} again with the new dates")
        except Exception as problem:  # noqa: BLE001  (a PDF problem must never stop the demo)
            in_use = isinstance(problem, safe_files.FileInUse)
            error_path.record("file_in_use" if in_use else "file_not_saved",
                              f"{relative}: {type(problem).__name__}: {problem}",
                              "The demo PDF was kept as it was; the demo still works.", saved=False)
            done.append(f"kept {relative} as it was ({type(problem).__name__})")

    for row in read_rows("agreements.csv"):
        if row.get("agreement_id") in agreement_pdf.DEMO_PROJECTS and row.get("pdf_file"):
            remake(row["pdf_file"], lambda row=row: agreement_pdf.make_demo(row))
    for row in read_rows("site_visit_reports.csv"):
        if row.get("pdf_file"):
            photos = [FILES_DIR / f.strip() for f in (row.get("photo_files") or "").split(";") if f.strip()]
            remake(row["pdf_file"], lambda row=row, photos=photos: report_pdf.make(row, [f for f in photos if f.exists()]))
    return done


@activity.action("reset_demo", role=lambda: "admin" if activity.where() == "admin panel" else "system")
def reset_demo_data(move_to_today: bool = False, clear_chats: bool = True) -> list[str]:
    """
    Put the demo back to its start (reset_demo.py and the screen's reset button): every CSV file
    from demo_data into data, and the files a demo made are removed: agreement and report PDFs
    that are not in demo_data, and the report photos the architect page saved. Only files with
    the names the app gives them (A004_Kamal_Shah.pdf, R003_Hamid_Raza.pdf, R003_1.jpg) are
    removed, never another file. Returns what was done, one line each.
    Version 9, move_to_today: every demo date moves by the days between DEMO_DAY and today, the
    demo report PDFs are made again with their new dates, and the slot calendar is made.
    Phase 8b: a reset someone asked for (reset_demo.py, the admin button) also clears the saved chats (data/chats/) and the
    once-only keys, because the bookings they point to are gone. The automatic move to a new day (prepare_demo) keeps them.
    """
    DATA_DIR.mkdir(exist_ok=True)   # made before the lock: the lock file lives in this folder
    with data_lock():               # review fix B1: no booking can land between two reset files
        done = _reset_demo_data(move_to_today)
    if clear_chats:                 # after the data lock is let go: no code holds the data lock and the chats lock together
        import chat_store           # here, because chat_store needs tools
        import language_choice
        import once_only
        count = chat_store.clear_all()
        once_only.clear()
        language_choice.clear()     # the demo people start again without a chosen language
        done.append(f"cleared {count} saved chat{'' if count == 1 else 's'} and the once-only keys")
    return done


def _reset_demo_data(move_to_today: bool) -> list[str]:
    demo = PROJECT_DIR / "demo_data"
    done = []
    added = accounts.added_architects()   # phase 13c: read before the files are put back
    for source in sorted(demo.glob("*.csv")):
        if source.name in accounts.ACCOUNT_FILES:
            continue   # phase 9b: the accounts are put back below, never copied over (sign-ups stay)
        safe_files.write_bytes(DATA_DIR / source.name, source.read_bytes())
        done.append(f"reset data/{source.name}")
    if added:   # their hours, slots and notices went with the files above; their logins go in restore_demo_accounts
        done.append("took out " + ", ".join(f"{a['architect']} ({a['architect_id']})" for a in added)
                    + ", added by the admin, with their working hours, slots, login and notices")
    done.append(f"put back {accounts.restore_demo_accounts(demo)} demo accounts (sign-ups kept, lockouts cleared)")
    import drawings                           # its two record files were put back above; the PDFs that were sent go here
    sent = drawings.clear_files()
    if sent:
        done.append(f"removed {sent} drawing{'' if sent == 1 else 's'} (sent during a demo)")
    drawings.put_demo_files()
    import portfolio_store                    # here, because portfolio_store needs tools
    import architect_signup
    import conduct
    import report_drafts
    reports = conduct.clear()                   # and every account is open again (architects.csv is put back above)
    if reports:
        done.append(f"removed {reports} reported problem{'' if reports == 1 else 's'} and every block")
    drafts = report_drafts.clear()
    if drafts:
        done.append(f"removed {drafts} draft{'' if drafts == 1 else 's'} of a site visit report")
    signups = architect_signup.clear()          # architects who signed up and wait: they go like the ones the admin added
    if signups:
        done.append(f"took out {signups} architect sign-up{'' if signups == 1 else 's'} with the portfolio PDF")
    uploads = portfolio_store.clear_uploads()   # also those of the architects taken out above, in the same step
    if uploads:
        done.append(f"removed {uploads} uploaded portfolio PDF{'' if uploads == 1 else 's'}; the original portfolios are in use")
    keep = set()
    for name in ("agreements.csv", "site_visit_reports.csv"):
        with open(demo / name, newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                keep.add(row.get("pdf_file") or "")
                keep.update(p.strip() for p in (row.get("photo_files") or "").split(";"))
    made = [("agreements", r"A\d{3}_\w+\.pdf"), ("reports", r"R\d{3}_\w+\.pdf"),
            ("reports/photos", r"R\d{3}_\d+\.(jpg|jpeg|png)")]
    for folder, pattern in made:
        if not (FILES_DIR / folder).is_dir():
            continue
        for path in sorted((FILES_DIR / folder).iterdir()):
            relative = f"{folder}/{path.name}"
            if path.is_file() and re.fullmatch(pattern, path.name, re.IGNORECASE) and relative not in keep:
                path.unlink()
                done.append(f"removed {relative} (made during a demo)")
    # Version 7: the emails of the demo point to requests that are gone now, so the outbox is cleared.
    outbox = outbox_dir()
    if outbox.is_dir():
        mails = [p for p in outbox.iterdir() if p.is_file() and re.fullmatch(r"M\d{3}_V\d{3}\.eml", p.name)]
        for path in mails:
            path.unlink()
        if (outbox / "emails.csv").is_file():
            (outbox / "emails.csv").unlink()
        if mails:
            done.append(f"cleared the outbox ({len(mails)} email{'' if len(mails) == 1 else 's'})")
    if move_to_today:
        shift = (today() - DEMO_DAY).days
        if shift:
            for source in sorted(demo.glob("*.csv")):
                if source.name in accounts.ACCOUNT_FILES:
                    continue
                path = DATA_DIR / source.name
                safe_files.write_text(path, move_dates(path.read_bytes().decode("utf-8"), shift))
            done.append(f"moved every demo date by {shift} days, so the demo starts today")
            done += remake_demo_pdfs()   # the PDFs show dates too: made again from the moved rows
        else:
            done += remake_demo_pdfs(only_missing=True)   # L5: a fresh clone on the story's own day
        done.append(f"made {ensure_slot_calendar()} free consultation slots for the next {SLOT_DAYS_AHEAD} days")
        safe_files.write_text(DATA_DIR / DEMO_MARK, json.dumps({"day": today().isoformat(),
                                                               "fingerprint": demo_fingerprint()}))
    # Phase 4: the old activity log is kept in data/activity_archive, and the new one starts with rows
    # built from the demo records, so the admin panel is never empty. The reset itself comes next.
    done.append(f"started the activity log with {activity.archive_and_restart()} rows from the demo records")
    return done


# Phase 6: the files that describe the architects (reference), not the records the chat and the architect side
# write. Only these may be copied back from demo_data by the admin panel's "Restore missing reference files".
REFERENCE_FILES = ("architects.csv", "working_hours.csv", "portfolios.csv")


def restore_reference_files() -> list[str]:
    """
    Phase 6: copy each reference file that is missing in data/ from demo_data, and only those: a file that exists
    (even 0 bytes or edited by hand) is left for the team. Written safely, under the data lock, and logged once
    (admin, the file names). Returns the names copied, in REFERENCE_FILES order.
    """
    demo = PROJECT_DIR / "demo_data"
    DATA_DIR.mkdir(exist_ok=True)
    with data_lock():
        restored = []
        for name in REFERENCE_FILES:
            if (DATA_DIR / name).exists() or not (demo / name).is_file():
                continue
            safe_files.write_bytes(DATA_DIR / name, (demo / name).read_bytes())
            restored.append(name)
        if restored:
            activity.record("restore_reference_files", kind="admin", role="admin", record_id=", ".join(restored))
    return restored


def outbox_dir() -> Path:
    """Version 7: where the emails to architects are kept. BUILD_SMART_OUTBOX lets tests use a copy."""
    return Path(os.environ.get("BUILD_SMART_OUTBOX") or PROJECT_DIR / "outbox")


def write_rows(file_name: str, rows: list[dict], columns: list[str]) -> None:
    """
    Review fix B1: inside the data lock, and safely (a temporary file, then one replace).
    Phase 5, part 2: every row of the file that could not be read is written back exactly as it was, in its
    place, and a column added by hand is kept.
    """
    with data_lock():
        safe_files.write_text(DATA_DIR / file_name, records.csv_text(DATA_DIR, file_name, rows, columns))
        _saved(file_name)


# Phase 9b (F20): the data files one action of the architect side has saved so far, so a file that cannot be saved
# in the middle of it (open in Excel) is reported with what was already saved. None outside such an action.
files_saved = contextvars.ContextVar("build_smart_files_saved", default=None)


# Phase 9a (P21): the checks of a writing step also run BEFORE its Yes card is shown (check_step), so a request the
# rules would refuse never gets a card. In this mode a step runs every check it has and stops at "all checks passed",
# before it writes anything; the same code runs at the card and at Yes, so the two can never differ.
checking = contextvars.ContextVar("build_smart_checking", default=False)


def checked_ok(arch: dict) -> dict:
    """What a writing step returns in check mode when every check passed (nothing was written)."""
    return {"ok": True, "checked": True, "architect": arch["architect"], "architect_city": arch.get("city", "")}


def _saved(file_name: str) -> None:
    saved = files_saved.get()
    if saved is not None and file_name not in saved:
        saved.append(file_name)


def append_row(file_name: str, row: dict) -> None:
    with data_lock():
        path = DATA_DIR / file_name
        if records.can_append(DATA_DIR, file_name, row):
            safe_files.append_csv(path, row, records.columns_of(DATA_DIR, file_name))
            _saved(file_name)
            return
        # An older data file (new columns), or one edited by hand (BOM, header, empty): the whole file is written
        # again, with every old row; a row that could not be read stays exactly as it was (phase 5, part 2).
        write_rows(file_name, (read_rows(file_name) if path.exists() else []) + [row],
                   records.columns_of(DATA_DIR, file_name))


def same(a: str, b: str) -> bool:
    """Compare names without caring about capital letters or extra spaces."""
    return (a or "").strip().lower() == (b or "").strip().lower()


TITLE_WORDS = records.TITLE_WORDS   # one list, also for reading the files


def name_words(name: str) -> list[str]:
    """'Ar. Fahad' -> ['fahad'], 'Architect Ahmed Mehmood' -> ['ahmed', 'mehmood']."""
    words = re.findall(r"[a-z]+", (name or "").lower())
    return [w for w in words if w not in TITLE_WORDS]


def match_architects(name: str) -> list[dict]:
    """
    Architects that fit a name. An exact name wins. Otherwise every word the person typed
    must be in the architect's name, so 'Fahad' finds 'Ar. Fahad', but 'Ahmed' finds two.
    """
    rows = read_rows("architects.csv")
    wanted = name_words(name)
    if not wanted:
        return []
    exact = [r for r in rows if name_words(r["architect"]) == wanted]
    if exact:
        return exact
    return ([r for r in rows if set(wanted) <= set(name_words(r["architect"]))]
            or [r for r in rows if heard(name_words(r["architect"])) & heard(wanted)])


def heard(words: list[str]) -> set[str]:
    """
    How a name sounds, the same for spellings that differ only in the vowels: Ahmed and Ahmad, Areeba, Ariba and Areebah, Misbahud Din
    and Misbah ud Din. Live run of 29 December 2026: "اریبہ احمد" reached the tool as Areeba Ahmed, and she "was not on Build Smart".
    A group of vowels is one sound and a double letter is one letter, so Suleman is not Salman, and Hamid is not Ahmed.
    """
    texts = "".join(words), "".join(re.sub(r"(?<=[aeiouy])h$", "", word) for word in words)
    return {re.sub(r"(.)\1+", r"\1", re.sub(r"[aeiouy]+", "a", text.replace("w", "v"))) for text in texts} - {""}


def saved_spelling(name: str) -> str:
    """A name that was only heard alike, as the records write it: so the card, the log and the record show one name. Any other text stays."""
    try:
        found = match_architects(name)
    except OSError:   # no records to compare with: the step itself says so
        return name
    alike = len(found) == 1 and not set(name_words(name)) <= set(name_words(found[0]["architect"]))
    return found[0]["architect"] if alike else name


def find_architect_row(name: str) -> dict | None:
    """The one architect with this name, or None (also None if the name fits two people)."""
    found = match_architects(name)
    return found[0] if len(found) == 1 else None


def account_closed(role: str, account_id: str, name: str) -> dict | None:
    """The refusal when the team has closed the account of the other person: they could never answer (28 December 2026)."""
    try:
        if not accounts.blocked(accounts.Identity(role, account_id, name)):
            return None
    except OSError:   # held by another program for a moment: the step goes on as before
        return None
    return error(f"The account of {name} is closed at the moment, so this is not possible. Nothing was saved. The Build Smart team can help.")


def architect_problem(name: str) -> dict:
    """The error to return when find_architect_row gave None."""
    found = match_architects(name)
    if len(found) > 1:
        names = ", ".join(r["architect"] for r in found)
        return error(f"More than one architect fits '{name}': {names}. " + order("Ask which one they mean."))
    first = {sound for sound in heard(name_words(name)[:1]) if len(sound) > 3}   # "Shawwal" alone, or with another family name: asked, never guessed
    alike = [r["architect"] for r in read_rows("architects.csv") if any(first & heard([word]) for word in name_words(r["architect"]))]
    return error(f"There is no architect called {name} on Build Smart." + (
        f" A name that sounds alike: {' or '.join(alike)}. " + order("Ask whether they mean this architect.") if 0 < len(alike) < 4 else ""))


def years_text(row: dict) -> str:
    """Some portfolios do not say the years of experience. Never guess them."""
    value = (row.get("years_experience") or "").strip()
    return value if value else "not stated in portfolio"


def work_types(row: dict) -> list[str]:
    return [t.strip() for t in (row.get("work_types") or row["specialty"]).split(";") if t.strip()]


def is_real_name(name: str) -> bool:
    return (name or "").strip().lower() not in FAKE_NAMES


def next_id(rows: list[dict], key: str, prefix: str) -> str:
    # Phase 5, part 2: the IDs of rows that could not be read count too, so a new ID is never one of theirs.
    ids = [r.get(key, "") for r in rows] + [s.raw().get(key, "").strip() for s in getattr(rows, "skipped", [])]
    numbers = [int(i[1:]) for i in ids if i[1:].isdecimal()]
    return f"{prefix}{(max(numbers) + 1) if numbers else 1:03d}"


def error(message: str) -> dict:
    return {"ok": False, "error": message}


NOT_SIGNED_IN = ("The homeowner is not signed in, so nothing was done. Tell them in one line to sign in first. "
                 "Never ask for a name: the login decides whose records these are.")


def signed_in_homeowner():
    """
    Phase 9b (S1): who the homeowner is comes from the login (accounts.current()), never from an input of Gemini or a name typed
    in the chat. (the identity, None) when a homeowner is signed in, else (None, the refusal). Every tool that reads or writes a
    homeowner's own records starts here and then matches rows by the account id, never by a name.
    """
    who = accounts.current()
    if who is None or who.role != "homeowner":
        return None, error(order(NOT_SIGNED_IN, skip=1))
    return who, None


# ---------- tool 1: find architects (reads) ----------

OTHER_CITIES_SHOWN = 6   # architects of other cities under "nobody is in this city"


@activity.action("find_architects_search", kind="view")   # phase 4: logged as a view
def find_architects_search(city: str = "", specialty: str = "", max_rate: float = 0,
                    plot_size_sqft: float = 0) -> dict:
    """Return architects who are available for projects. All filters are optional."""
    if plot_size_sqft and not (math.isfinite(float(plot_size_sqft)) and float(plot_size_sqft) > 0):
        # Phase 9c (F27): a plot size below 0 gave a negative fee, and one that is not a real number crashed
        return error("The plot size must be a number above 0. " + order("Ask for it again."))
    results = []
    for row in read_rows("architects.csv"):
        if row["available_for_projects"] != "yes":
            continue
        if city and not same(row["city"], city):
            continue
        if specialty and not any(same(t, specialty) for t in work_types(row)):
            continue
        rate = number(row, "rate_pkr_per_sqft", "architects.csv")
        projects_count = number(row, "portfolio_projects", "architects.csv", whole=True)
        if rate is None or projects_count is None:
            continue   # review fix L6: only this architect is left out
        if max_rate and rate > max_rate:
            continue
        item = {
            "architect": row["architect"],
            "title": row["title"],
            "city": row["city"],
            "main_work": row["specialty"],
            "work_types": work_types(row),
            "years_experience": years_text(row),
            "rating": f"{row['rating']} ({row['reviews']} reviews)",
            "rate_pkr_per_sqft": rate,
            "portfolio_projects": projects_count,
        }
        # The fee estimate is plain arithmetic, done here in Python, not by Gemini.
        if plot_size_sqft:
            item["design_fee_estimate_pkr"] = round(rate * float(plot_size_sqft))
        results.append(item)
    if not results:
        nobody = "No available architect matches these filters."
        listed = [r for r in read_rows("architects.csv") if (r.get("city") or "").strip()]
        cities = sorted({r["city"].strip() for r in listed if r["available_for_projects"] == "yes"})
        empty = {}
        if city and cities and not any(same(c, city) for c in cities):   # only cities with somebody are named: Lahore was, and nobody is there
            there_is_one = any(same(r["city"], city) for r in listed)
            nobody += (f" No architect in {city} is taking new projects now" if there_is_one else f" No architect on Build Smart is in {city}") \
                + f": the cities are {', '.join(cities)}. More cities are added step by step. "
            empty = {"cities_with_architects": cities}   # the page and Slack make a small notice of it (one_turn.city_notice)
        if is_other_city(city) and not places.is_city(city):   # "Saddar" is a part of three cities, not a city
            nobody += order(f"If {city} is a part of a city, ask in which city it is and search there; do not guess the city. If it is a town or "
                            "city of its own, say that an architect from another city can take the project too, and offer to show those who are "
                            "taking new projects now (search again without a city).")
        elif city:   # 28 December 2026: nobody there is no dead end. An architect from another city can take the project
            there = find_architects_search("", specialty, max_rate, plot_size_sqft)
            near = places.nearest_first(city, there["architects"])
            if near:
                return {**there, **empty, "architects": [], "message": nobody.strip(), "architects_in_other_cities": near[:OTHER_CITIES_SHOWN],
                        "more_in_other_cities": max(0, len(near) - OTHER_CITIES_SHOWN),
                        "hiring_from_another_city": "An architect from another city can take the project too. Design work can be done remotely; "
                                                    "travel for site visits is agreed with the architect at the consultation.",
                        "next_step": order("Say in one line that nobody on Build Smart is in that city for this work. Then show the architects from "
                                           "the other cities in this same reply, each with the city, and say that they can be hired from there. Do "
                                           "not ask for another city first. Do not list all cities of Build Smart, because a small notice beside "
                                           "the reply does that.")}
        return {"ok": True, "architects": [], "message": nobody.strip(), **empty}
    note = "Rates may vary based on project scope. " + NEGOTIATION_NOTE
    if plot_size_sqft:
        note = "The design fee is an estimate only. " + note
    return {"ok": True, "architects": results, "note": note,
            "who_is_listed": "Only architects who are taking new projects are listed. An architect "
                             "missing from this list may still be on Build Smart: "
                             + order("before saying anything about them, look them up with find_architects, action portfolio."),
            "portfolio_tip": order("Use find_architects with action portfolio to show an architect's past work.")
                             + " Build Smart does not rank architects; the homeowner decides."}


# ---------- version 9: working hours and the slot calendar ----------
# Before version 9 the slots were a fixed list that ran out after a few days, so every later date
# was "not available". Now each architect has working hours (working_hours.csv) and free slots are
# made for the next 30 days from them. A booked slot stays booked; old free slots are removed.

DEFAULT_DAYS = "Mon Tue Wed Thu Fri Sat"
DEFAULT_START, DEFAULT_END, DEFAULT_BREAK = "10:00 AM", "6:00 PM", "1:00 PM"
SLOT_DAYS_AHEAD = 30       # how far ahead a consultation can be booked
MAX_SLOTS_SHOWN = 12       # a long list of slots is cut, so Gemini reads a short answer
MAX_OTHER_SLOTS = 6        # the nearest free times offered when the asked time is not free
SLOT_FIELDS = ["architect", "date", "time", "status"]
DAY_NAMES = {"Mon": "Monday", "Tue": "Tuesday", "Wed": "Wednesday", "Thu": "Thursday",
             "Fri": "Friday", "Sat": "Saturday", "Sun": "Sunday"}


def day_key(day: date) -> str:
    """'Mon' to 'Sun' from the date itself, never from the computer's language setting."""
    return list(DAY_NAMES)[day.weekday()]


def read_rows_if_any(file_name: str) -> list[dict]:
    try:
        return read_rows(file_name)
    except FileNotFoundError:
        return []


def _could_hold(values: dict, key: tuple) -> bool:
    """A consultation row that could not be read might be the one holding this slot: every cell it could read
    fits the slot, and a cell it could not read could be anything (an unclear row never frees a slot)."""
    architect, day, at = key
    return (values.get("architect") in (None, architect) and values.get("date") in (None, day)
            and values.get("time") in (None, at) and values.get("status") in (None,) + records.LIVE)


def unclear_holds() -> list[tuple]:
    """
    Part 2b: the times a row that could not be read may hold, as (architect or None for any, set of dates, time or
    None for the whole day): every consultation row with a live or unreadable status, and every slot row. A date that
    could be read two ways holds both days; a date that cannot be read at all holds no other day (only listed).
    """
    holds = []
    for file_name, live_only in (("consultations.csv", True), ("consultation_slots.csv", False)):
        for s in read_rows(file_name).skipped:
            if live_only and s.values.get("status") not in (None,) + records.LIVE:
                continue
            dates = records.possible_dates(s)
            if dates:
                holds.append((s.values.get("architect"), set(dates), s.values.get("time")))
    return holds


def held_by_unclear(architect: str, day: str, at: str, holds=None) -> bool:
    """Part 2b: True when a row that could not be read may hold this architect's time (never offered or made free)."""
    for who, dates, when in (unclear_holds() if holds is None else holds):
        if (who is None or same(who, architect)) and day in dates and (
                when is None or normalize_time(when) == normalize_time(at)):
            return True
    return False


UNCLEAR_HOLD_TEXT = ("a row in the records for this time could not be read, so the time is kept until the Build Smart "
                     "team fixes it")


def slot_rows(rebuild: bool = True) -> list[dict]:
    """
    Phase 5, part 2: the slot calendar, after it follows consultations.csv, the truth for bookings. A booking
    lives in two files, so a hand edit (the 4 December demo: a consultation line deleted) can make them disagree:
      - a slot marked booked with no live consultation (pending, accepted or held) is free again, unless a
        consultation row that could not be read might hold it, or the file is empty;
      - a live consultation on a slot marked free makes it booked.
    Each repair is made under the data lock, written to the slot file, and recorded in the activity log (role
    system, action repair_slot), so the admin panel lists it. Nothing is written when the files agree.
    Part 2b, rebuild: a slot file that is missing or 0 bytes is made again from the working hours and
    consultations.csv (ensure_slot_calendar), also a repair; never while consultations.csv cannot be read.
    """
    with data_lock():
        slots = read_rows("consultation_slots.csv")
        consultations = read_rows("consultations.csv")
        if rebuild and slots.unclear and not consultations.unreadable:
            made = ensure_slot_calendar()
            if made:
                activity.record("repair_slot", kind="change", role="system", name="every architect",
                                record_id="consultation_slots.csv",
                                reason=f"the slot calendar was {'missing' if slots.missing else 'empty'}: made again "
                                       f"from the working hours, booked where consultations.csv holds a time")
            slots = read_rows("consultation_slots.csv")
        held = {}
        for c in consultations:
            if c["status"] in records.LIVE:
                held.setdefault((c["architect"], c["date"], c["time"]), c["consultation_id"])
        import new_time   # 31 December 2026: a time that a homeowner asked for instead of the old one is kept until the architect answers
        for key, change_id in new_time.held_slots().items():
            held.setdefault(key, f"wish {change_id}")
        unclear, wished = [s.values for s in consultations.skipped], new_time.ever_held()
        repaired = []
        for s in slots:
            key = (s["architect"], s["date"], s["time"])
            if s["status"] == "free" and key in held:
                s["status"] = "booked"
                repaired.append((s, f"consultation {held[key]} holds this time: booked again"))
            elif (s["status"] == "booked" and key not in held and not consultations.unclear
                  and not any(_could_hold(values, key) for values in unclear)):
                s["status"] = "free"
                repaired.append((s, "booked, but no live consultation holds it in consultations.csv: free again"))
        if repaired:
            write_rows("consultation_slots.csv", slots, SLOT_FIELDS)
            for s, why in repaired:
                if (s["architect"], s["date"], s["time"]) in wished:
                    continue   # a wish for another time began or ended: nothing was wrong
                activity.record("repair_slot", kind="change", role="system", name=s["architect"],
                                record_id=f"{s['date']} {s['time']}", reason=why)
        return slots


def working_hours(architect: str) -> dict:
    """The architect's consultation days and times: days, the one-hour slot times, and a sentence."""
    row = next((r for r in read_rows_if_any("working_hours.csv") if same(r["architect"], architect)), None)
    days = (row["days"] if row else DEFAULT_DAYS).split()
    start = datetime.strptime(normalize_time(row["start"] if row else DEFAULT_START), "%I:%M %p")
    end = datetime.strptime(normalize_time(row["end"] if row else DEFAULT_END), "%I:%M %p")
    pause = (row.get("break") if row else DEFAULT_BREAK) or ""
    pause = normalize_time(pause) if pause else ""
    times, moment = [], start
    while moment + timedelta(hours=1) <= end:
        if moment.strftime("%I:%M %p") != pause:
            times.append(moment.strftime("%I:%M %p"))
        moment += timedelta(hours=1)
    week = list(DAY_NAMES)
    in_a_row = (len(days) > 2 and all(d in week for d in days)
                and [week.index(d) for d in days] == list(range(week.index(days[0]), week.index(days[0]) + len(days))))
    day_text = (f"{DAY_NAMES[days[0]]} to {DAY_NAMES[days[-1]]}" if in_a_row
                else " and ".join(", ".join(DAY_NAMES.get(d, d) for d in days).rsplit(", ", 1)))
    shown = [short_time(t) for t in times]
    # Every time a reply may say is in this text (start, end, break), so the truth check allows it.
    text = (f"{day_text}, {short_time(start.strftime('%I:%M %p'))} to {short_time(end.strftime('%I:%M %p'))}"
            + (f" with a break at {short_time(pause)}" if pause else "")
            + ": one-hour slots at " + " and ".join(", ".join(shown).rsplit(", ", 1)))
    return {"days": days, "times": times, "text": text}


def short_time(text: str) -> str:
    """'02:00 PM' -> '2 PM', '11:30 AM' -> '11:30 AM': how a person says it."""
    t = normalize_time(text)
    return t.replace(":00 ", " ").lstrip("0") if t.endswith(("AM", "PM")) else t


@locked   # review fix B1: read, check, new ID and write in one lock
def ensure_slot_calendar(days_ahead: int = SLOT_DAYS_AHEAD) -> int:
    """
    Make the free slots for the next days_ahead days from each architect's working hours
    (only architects taking new projects). A slot that a consultation already holds is written as
    booked. Booked slots are kept; free slots more than 14 days before the program's date (never a
    session's demo date) are removed.
    Returns how many slots were added.
    """
    hours_of = {}
    architects = read_rows("architects.csv")
    if architects.unreadable:   # part 2b: who takes new projects is unknown: the calendar is left as it is
        return 0
    taking = {r["architect"] for r in architects if r["available_for_projects"] == "yes"}
    # Phase 5, part 2: an architect whose working-hours row cannot be read gets no new free slots from guessed
    # hours, and keeps the slots already made (an unclear row never frees a slot). Part 2b: the same for everyone
    # while working_hours.csv is missing or 0 bytes (a header-only file is valid: everyone gets the usual hours).
    hours_file = read_rows("working_hours.csv")
    unclear_hours = {s.values.get("architect") for s in hours_file.skipped}
    if hours_file.unreadable:
        unclear_hours |= taking
    holds = unclear_holds()   # part 2b: times a row that could not be read may hold get no new free slot

    def fits(s):   # a free slot on the architect's working day, at one of their slot times
        if s["architect"] not in taking:
            return False   # never offered: the architect is not taking new projects
        if s["architect"] in unclear_hours:
            return True
        if s["architect"] not in hours_of:
            hours_of[s["architect"]] = working_hours(s["architect"])
        day = date.fromisoformat(s["date"])
        return (day_key(day) in hours_of[s["architect"]]["days"]
                and normalize_time(s["time"]) in hours_of[s["architect"]]["times"])

    # A free slot outside the working hours is removed (an old fixed slot on a Sunday, or a moved
    # demo slot that now falls on a day off). A booked slot always stays: it is someone's request.
    # Phase 5, part 2: slot_rows() makes the calendar follow consultations.csv first.
    slots = [s for s in slot_rows(rebuild=False) if s["status"] == "booked" or fits(s)]
    have = {(s["architect"], s["date"], normalize_time(s["time"])) for s in slots}
    held = {(c["architect"], c["date"], normalize_time(c["time"])) for c in read_rows("consultations.csv")
            if c["status"] in ("pending", "accepted", "held")}
    first, added = today(), 0
    for arch in architects:
        if arch["available_for_projects"] != "yes" or arch["architect"] in unclear_hours:
            continue
        hours = hours_of.setdefault(arch["architect"], working_hours(arch["architect"]))
        for step in range(days_ahead + 1):
            day = first + timedelta(days=step)
            if day_key(day) not in hours["days"]:
                continue
            for t in hours["times"]:
                key = (arch["architect"], day.isoformat(), t)
                if key in have or (key not in held and held_by_unclear(*key, holds=holds)):
                    continue
                slots.append({"architect": arch["architect"], "date": day.isoformat(), "time": t,
                              "status": "booked" if key in held else "free"})
                have.add(key)
                added += 1
    # Old free slots go by the program's date, never by one session's demo date (found in phase 3:
    # a session far ahead removed every free slot of the sessions on today's date).
    oldest = (program_day() - timedelta(days=14)).isoformat()
    slots = [s for s in slots if s["status"] == "booked" or s["date"] >= oldest]
    slots.sort(key=lambda s: (s["date"], slot_moment(s["date"], s["time"]) or datetime.min, s["architect"]))
    write_rows("consultation_slots.csv", slots, SLOT_FIELDS)
    return added


def beyond_window(date_text: str) -> bool:
    """
    Phase 9c (F8): True when the date is past the 30 days from today. The slot file is shared, so a session with a demo
    date far ahead can leave free slots there; they are never offered or booked, whatever the file holds.
    """
    try:
        return date.fromisoformat(date_text) > today() + timedelta(days=SLOT_DAYS_AHEAD)
    except ValueError:
        return False


def unreadable_when(date_text: str, time_text: str) -> str:
    """
    Phase 5, part 3: why a date or time typed in the chat cannot be used ('31 February', '2027-02-31', '25:00'), or ''.
    Before, '31 February' was answered 'That time has already passed'. date_text has been through normalize_date.
    """
    if date_text:
        try:
            date.fromisoformat(date_text)
        except ValueError:
            return (f"The date '{date_text}' could not be read as a real date. "
                    + order("Ask for it again, for example 16 December."))
    if time_text and not re.fullmatch(r"\d\d:\d\d [AP]M", normalize_time(time_text)):
        return f"The time '{time_text}' could not be read as a real time. " + order("Ask for it again, for example 10 AM.")
    return ""


def why_not_free(arch: dict, date_text: str, time_text: str) -> str:
    """In plain words, why the architect has no free slot at that date and time."""
    name, hours = arch["architect"], working_hours(arch["architect"])
    unreadable = unreadable_when(date_text, time_text)   # part 3
    if unreadable:
        return unreadable
    if date_text:
        try:
            day = date.fromisoformat(date_text)
        except ValueError:
            day = None
        if day and day < today():
            return "That date has already passed."
        if day and day_key(day) not in hours["days"]:
            return f"{name} does not take consultations on {DAY_NAMES[day_key(day)]}s ({hours['text']})."
        if day and day > today() + timedelta(days=SLOT_DAYS_AHEAD):
            return f"Consultations can be booked up to {SLOT_DAYS_AHEAD} days ahead."
    if time_text and normalize_time(time_text) not in hours["times"]:
        return f"{name} takes consultations {hours['text']}."
    if date_text and time_text:
        if is_past(date_text, time_text):
            return "That time has already passed."
        begins = slot_moment(date_text, time_text)
        clash = visit_overlap(name, begins, begins + timedelta(hours=1)) if begins else ""
        if clash:
            return f"{name} is busy then: {clash}."
        if held_by_unclear(name, date_text, time_text):   # part 2b
            return f"{name} cannot be offered then: {UNCLEAR_HOLD_TEXT}."
        if any(same(s["architect"], name) and s["date"] == date_text and s["status"] == "booked"
               and normalize_time(s["time"]) == normalize_time(time_text)
               for s in slot_rows()):
            return f"{name} is already booked then."
        return f"{name} has no free slot then."
    return f"{name} has no free slot then ({hours['text']})."


def day_reason(date_text: str) -> str:
    """Why nobody can be booked on that day at all, or '' if the day itself is fine."""
    try:
        day = date.fromisoformat(date_text)
    except ValueError:
        return unreadable_when(date_text, "")   # part 3: names the date that could not be read
    if day < today():
        return "That date has already passed."
    if day > today() + timedelta(days=SLOT_DAYS_AHEAD):
        return f"Consultations can be booked up to {SLOT_DAYS_AHEAD} days ahead."
    working = {d for a in read_rows("architects.csv") if a["available_for_projects"] == "yes"
               for d in working_hours(a["architect"])["days"]}
    if day_key(day) not in working:
        return f"No architect takes consultations on {DAY_NAMES[day_key(day)]}s."
    return ""


def nearest_free(architect: str, date_text: str = "", time_text: str = "") -> list[dict]:
    """
    The architect's free slots closest to the asked date and time (or from now): at most 6, and
    at most 3 on one day, so the homeowner sees more than one day to choose from.
    """
    asked = slot_moment(date_text, time_text or "10:00 AM") if date_text else None
    target = asked or current_moment()
    free = [s for s in find_architects_free_times(architect=architect, limit=0).get("free_slots", [])]

    def distance(s):   # a time after the asked one is a little better than one before it
        seconds = (slot_moment(s["date"], s["time"]) - target).total_seconds()
        return seconds if seconds >= 0 else -1.5 * seconds
    free.sort(key=distance)
    chosen, per_day = [], {}
    for s in free:
        if per_day.get(s["date"], 0) < 3:
            chosen.append(s)
            per_day[s["date"]] = per_day.get(s["date"], 0) + 1
        if len(chosen) == MAX_OTHER_SLOTS:
            break
    return sorted(chosen, key=lambda s: slot_moment(s["date"], s["time"]))


def passed_note(date_text: str) -> dict:
    """Phase 9c (P33): {"passed_date": ...} for a real date before today, so the reply can say it has passed."""
    try:
        return {"passed_date": date_text} if date.fromisoformat(date_text) < today() else {}
    except (TypeError, ValueError):
        return {}


# ---------- tool 2: find free consultation slots (reads) ----------

@activity.action("find_architects_free_times", kind="view")   # phase 4: logged as a view
def find_architects_free_times(architect: str = "", date_text: str = "", time: str = "",
                    limit: int = MAX_SLOTS_SHOWN) -> dict:
    """Return free consultation slots. All inputs are optional. limit=0 gives every slot."""
    date_text = normalize_date(date_text) if date_text else ""
    if architect:
        arch = find_architect_row(architect)
        if not arch:
            return architect_problem(architect)
        architect = arch["architect"]
        if arch["available_for_projects"] != "yes":
            return {"ok": True, "free_slots": [],
                    "message": f"{architect} is not taking new projects right now, so no "
                               f"consultation slots are offered. Suggest another architect."}
    # Architects who are not taking new projects are never shown.
    available = {r["architect"] for r in read_rows("architects.csv")
                 if r["available_for_projects"] == "yes"}
    slots = []
    holds = unclear_holds()   # part 2b
    for row in slot_rows():   # phase 5, part 2: the calendar follows consultations.csv
        if row["status"] != "free" or row["architect"] not in available:
            continue
        if held_by_unclear(row["architect"], row["date"], row["time"], holds):
            continue   # part 2b: a row that could not be read may hold this time
        if is_past(row["date"], row["time"]):  # a slot that has already gone is never offered
            continue
        if beyond_window(row["date"]):   # phase 9c (F8): only inside the 30 days from today
            continue
        if architect and not same(row["architect"], architect):
            continue
        if date_text and row["date"] != date_text:
            continue
        if time and normalize_time(row["time"]) != normalize_time(time):
            continue
        begins = slot_moment(row["date"], row["time"])
        if begins and visit_overlap(row["architect"], begins, begins + timedelta(hours=1)):
            continue  # the architect is on a site visit then (version 2)
        slots.append({"architect": row["architect"], "date": row["date"], "time": row["time"]})
    if not slots and architect and (date_text or time):
        # Rule 3 in code: the architect is busy then, so give the reason and the nearest free times.
        arch = find_architect_row(architect)
        return {"ok": True, "free_slots": [],
                "message": f"{architect} has no free slot on that date or time.",
                "reason": why_not_free(arch, date_text, time),
                "working_hours": working_hours(architect)["text"],
                "other_free_slots_of_this_architect": nearest_free(architect, date_text, time),
                "tip": order("Give the reason in one line and offer these nearest free times."), **passed_note(date_text)}
    if not slots:
        result = {"ok": True, "free_slots": [], "message": "No free slot matches this request.",
                  "tip": "Ask for another date or time, or name an architect to see their free times."}
        unreadable = unreadable_when(date_text, time)   # part 3: '31 February' or '25:00'
        if unreadable:
            result["reason"] = unreadable
        elif date_text:
            # Version 9: say why, and the next day that has free slots (at the same time, if one was asked).
            reason = day_reason(date_text)
            if reason:
                result["reason"] = reason
            later = sorted({s["date"] for s in find_architects_free_times(time=time, limit=0).get("free_slots", [])
                            if s["date"] > date_text})
            if later:
                result["next_day_with_free_slots"] = later[0]
                result["tip"] = order("Give the reason in one line and offer the next day with free slots.")
        return {**result, **passed_note(date_text)}
    if limit and len(slots) > limit:
        result = {"ok": True, "free_slots": slots[:limit], "more_free_slots": len(slots) - limit,
                  "tip": "Only the first slots are shown. " + order("Ask the person for a date, a time or an "
                                                                    "architect to narrow them.")}
        if date_text:
            # Version 9: one day asked ("who is free on 16 December?"): every architect's free times
            # that day, short, so the answer can list who is free and when.
            by_architect = {}
            for s in slots:
                by_architect.setdefault(s["architect"], []).append(short_time(s["time"]))
            result["free_times_by_architect"] = by_architect
            result["tip"] = "Many architects are free that day. " + order(
                "Say who is free and when, from free_times_by_architect, and ask which architect and time the person wants.")
        return result
    return {"ok": True, "free_slots": slots}


# ---------- tool 3: book a consultation (writes) ----------

def open_consultation(homeowner_id: str, architect: str) -> dict | None:
    """The request of this homeowner that is still open with this architect: waiting and not over yet, accepted for today or later, or
    accepted for a day that went by while their wish for another time still waits (31 December 2026, new_time.py)."""
    import new_time
    return next((c for c in read_rows("consultations.csv") if c["homeowner_id"] == homeowner_id and same(c["architect"], architect)
                 and ((c["status"] == "pending" and not time_passed(c["date"], c["time"]))
                      or (c["status"] == "accepted" and (date.fromisoformat(c["date"]) >= today() or new_time.of(new_time.MEETING, c["consultation_id"]))))), None)


@activity.action("consultation_book")   # phase 4: logged; a change runs in the data lock (review fix B1)
def consultation_book(architect: str, date_text: str, time: str, message: str = "") -> dict:
    """Send a consultation request for the signed-in homeowner. The architect must accept it later."""
    date_text = normalize_date(date_text)
    # Check 1 (phase 9b): the homeowner is the one signed in, whatever a name in the inputs says.
    who, refused = signed_in_homeowner()
    if refused:
        return refused
    homeowner_name = who.name
    # Check 2: the architect exists and takes new projects.
    arch = find_architect_row(architect)
    if not arch:
        return architect_problem(architect)
    architect = arch["architect"]
    if arch["available_for_projects"] != "yes":
        return error(f"{arch['architect']} is not taking new projects right now.")
    # Part 2b: check 3 needs consultations.csv; while it cannot be read, a booking could repeat an open request.
    refused = unreadable_records("consultations.csv")
    if refused:
        return refused
    # Check 3: no open request with the same architect already. Phase 9c (F18): an accepted meeting whose day has
    # passed is over (the same rule as the hiring rule), so it no longer blocks a new booking. A pending request whose
    # time has passed had no answer, so it does not block either (the architect can no longer accept it).
    c = open_consultation(who.id, architect)
    if c:
        import new_time
        open_one, wish = {k: c[k] for k in ("consultation_id", "architect", "date", "time", "status")}, new_time.of(new_time.MEETING, c["consultation_id"])
        return dict(error(f"{homeowner_name} already has a {c['status']} consultation "
                          f"with {arch['architect']} on {c['date']} at {c['time']}. "
                          + (f"They asked for {wish['to_date']} at {wish['to_time']} instead, and that waits for the architect's answer. " if wish else "") +
                          f"Next step: consultation with action list shows its status; action another_time asks for another time for it."),
                    existing=open_one)
    refused = unreadable_match("consultations.csv", {"homeowner_id": who.id, "architect": arch["architect"]},
                               ("pending", "accepted"), shown=(homeowner_name, arch["architect"]))   # part 3 (gap 1)
    if refused:
        return refused
    # Check 4: the slot exists, is not in the past, and is still free (phase 5, part 2: after the calendar
    # follows consultations.csv, so a consultation line deleted by hand no longer keeps its time booked).
    slots = slot_rows()
    slot = next((s for s in slots if same(s["architect"], architect) and s["date"] == date_text
                 and normalize_time(s["time"]) == normalize_time(time)), None)
    passed = passed_note(date_text)
    if passed:   # phase 9c (P33): the reply says the date has passed and names the next free times
        passed.update(other_free_slots_of_this_architect=nearest_free(arch["architect"], date_text, time),
                      tip=order("Say that date has passed and offer these nearest free times."))
    if not slot:
        return {"ok": False,
                "error": f"{arch['architect']} has no slot on {date_text} at {time}. "
                         f"{why_not_free(arch, date_text, time)}",
                "other_free_slots_of_this_architect": nearest_free(arch["architect"], date_text, time),
                "tip": order("Offer these nearest free times."), **passed}
    if is_past(slot["date"], slot["time"]):
        return dict(error(f"The slot on {date_text} at {slot['time']} has already passed."), **passed)
    if beyond_window(slot["date"]):   # phase 9c (F8)
        return {"ok": False, "error": f"Consultations can be booked up to {SLOT_DAYS_AHEAD} days ahead. Nothing was saved.",
                "other_free_slots_of_this_architect": nearest_free(arch["architect"], date_text, time),
                "tip": order("Say this in one line and offer these nearest free times.")}
    if slot["status"] != "free":
        return {"ok": False,
                "error": f"{arch['architect']} is already booked on {date_text} at {slot['time']}.",
                "other_free_slots_of_this_architect": nearest_free(arch["architect"], date_text, time),
                "tip": order("Offer these nearest free times.")}
    if held_by_unclear(arch["architect"], slot["date"], slot["time"]):   # part 2b
        return {"ok": False, "error": f"{arch['architect']} cannot be booked on {date_text} at {slot['time']} right "
                                      f"now: {UNCLEAR_HOLD_TEXT}. Nothing was saved.",
                "other_free_slots_of_this_architect": nearest_free(arch["architect"], date_text, time),
                "tip": order("Say this in one line and offer these nearest free times.")}
    begins = slot_moment(slot["date"], slot["time"])
    clash = visit_overlap(arch["architect"], begins, begins + timedelta(hours=1))
    if clash:
        return error(f"{arch['architect']} is busy then: {clash}.")

    if checking.get():   # phase 9a (P21): the Yes card is only shown for a booking that would be accepted now
        return checked_ok(arch)
    # All checks passed: mark the slot booked and write the new request.
    slot["status"] = "booked"
    write_rows("consultation_slots.csv", slots, ["architect", "date", "time", "status"])
    consultations = read_rows("consultations.csv")
    new_id = next_id(consultations, "consultation_id", "C")
    booked = {
        "consultation_id": new_id, "homeowner_name": homeowner_name.strip(), "homeowner_id": who.id,
        "architect": arch["architect"], "architect_id": arch["architect_id"], "date": date_text, "time": slot["time"],
        "status": "pending", "message": message.strip(), "created_at": now_text(),
    }
    append_row("consultations.csv", booked)
    _tell("consultation_book", booked)   # phase 9b-2
    return {"ok": True, "consultation_id": new_id, "status": "pending",
            "message": f"Consultation request sent to {arch['architect']} for {date_text} "
                       f"at {slot['time']}. The architect will accept or reject it.",
            "note": NEGOTIATION_NOTE}


# ---------- tool 4: check my requests (reads) ----------

AGREEMENT_STATUS = {"sent": "waiting for the homeowner to accept or reject",
                    "accepted": "accepted", "rejected": "rejected"}


def confirmation_of(c: dict, confirmations=None) -> dict | None:
    """
    Phase 9a: the architect's confirmation that this consultation's meeting was held (a row of
    meeting_confirmations.csv for the same consultation, homeowner and architect), or None. Only this opens hiring.
    """
    rows = read_rows("meeting_confirmations.csv") if confirmations is None else confirmations
    return next((m for m in rows if m["consultation_id"] == c.get("consultation_id")
                 and m["homeowner_id"] == c.get("homeowner_id") and same(m["architect"], c["architect"])),
                None)


def confirmed_text(m: dict) -> str:
    """'Meeting held, confirmed by Ahmed Mehmood on 2026-11-10, 10:00 AM' (from a confirmation row)."""
    return f"Meeting held, confirmed by {m['confirmed_by']} on {m['confirmed_at'] or m['meeting_date']}"


def consultation_next_step(c: dict, confirmations=None) -> str:
    """Version 9: what comes after this consultation, so the steps connect for the homeowner."""
    if c["status"] == "pending":
        if time_passed(c["date"], c["time"]):   # phase 9c: nobody answered it in time
            return f"the time passed with no answer from {c['architect']}; a new request can be sent"
        return f"waiting for {c['architect']} to accept or reject it"
    if c["status"] == "rejected":
        return f"book another time with {c['architect']} or choose another architect"
    # Phase 9a (P22): only the architect's confirmation opens hiring, never a date.
    if confirmation_of(c, confirmations):   # 29 December 2026: somebody whose project runs was told to send a hire request
        state, a, _ = hire_state(c["homeowner_id"], c["architect"])
        return "the meeting was confirmed as held" + {
            "": f", so a hire request to {c['architect']} can be sent", "pending": f", and the hire request waits for {c['architect']}'s answer",
            "accepted": f", and {c['architect']} accepted the hire request: the agreement comes next",
            "sent": f", and agreement {a.get('agreement_id')} waits for the homeowner's answer",
            "rejected": f", and agreement {a.get('agreement_id')} was rejected: a new one is agreed with {c['architect']} directly",
            "active": f", and the project with {c['architect']} is active"}[state]
    if c["status"] in ("accepted", "held"):
        import new_time
        wish = new_time.of(new_time.MEETING, c.get("consultation_id", ""))   # 31 December 2026
        waits = (f"the homeowner asked for another time, {wish['to_date']} at {wish['to_time']}, and that waits for {c['architect']}'s answer; until then "
                 if wish else "")
        if wish and new_time.late(wish):   # its old time went by before the answer: nobody meets then
            return waits.removesuffix("; until then ") + f"; the old time, {c['date']} at {c['time']}, has passed"
        return (f"{waits}meet {c['architect']} on {c['date']} at {c['time']}; after the meeting, {c['architect']} presses "
                "Meeting held on the architect side, and only then hiring opens")
    return ""


HOMEOWNER_FILES = ("consultations.csv", "hire_requests.csv", "agreements.csv", "projects.csv", "site_visits.csv",
                   "site_visit_reports.csv")   # phase 9c (F21): the reports too


def unreadable_note(who, files=HOMEOWNER_FILES) -> str:
    """
    Phase 5, part 2: a polite line when a row of this homeowner could not be read (it was edited by hand and is
    listed in the admin panel), so the agent never says "nothing found" about a record that is there. '' if none.
    """
    for file_name in files:
        rows = read_rows_if_any(file_name)
        if getattr(rows, "unreadable", False):   # phase 9c (F21): a whole file missing, 0 bytes or without a column
            return ("Some of the Build Smart records cannot be read right now. The Build Smart team was told and will "
                    "fix them. " + order("Say this kindly in one line, never say that nothing was found, and never guess what "
                                         "those records say."))
        for s in getattr(rows, "skipped", []):
            if (s.values.get("homeowner_id") or s.raw().get("homeowner_id", "")) == who.id:   # phase 9b: by account id
                return (f"Some of {who.name.strip()}'s records could not be read right now. The Build Smart "
                        "team was told and will fix them. "
                        + order("Say this kindly in one line, and never guess what those records say."))
    return ""


def nothing_found(homeowner_name: str, where: str, not_read: str) -> dict:
    """A list with no records: never "none found" while a record of theirs cannot be read (part 2, F21)."""
    if not_read:
        return {"ok": True, "records_not_readable": not_read}
    return {"ok": True, "message": f"No requests found for {homeowner_name} in {where}."}


def rows_of(file_name: str, who) -> list[dict]:
    """The signed-in homeowner's own rows of a file: matched by the account id, never by a name (phase 9b, S1)."""
    return [r for r in read_rows(file_name) if r["homeowner_id"] == who.id]


@activity.action("consultation_list", kind="view")   # phase 4: logged as a view
def consultation_list() -> dict:
    """Show the signed-in homeowner's consultations, each with its next step."""
    who, refused = signed_in_homeowner()
    if refused:
        return refused
    homeowner_name = who.name
    not_read = unreadable_note(who, ("consultations.csv",))   # phase 5, part 2
    confirmations = read_rows("meeting_confirmations.csv")
    consultations = []
    for c in rows_of("consultations.csv", who):
        shown = {"architect": c["architect"], "date": c["date"], "time": c["time"], "status": c["status"],
                 "next_step": consultation_next_step(c, confirmations)}
        confirmed = confirmation_of(c, confirmations)
        if confirmed:   # phase 9a: said from the confirmation file, never guessed from the date
            shown["meeting"] = confirmed_text(confirmed)
        consultations.append(shown)
    if not consultations:
        return nothing_found(homeowner_name, "consultations", not_read)
    result = {"ok": True, "consultations": consultations}
    if not_read:
        result["records_not_readable"] = not_read
    return result


def confirmation_asked(consultation_id: str) -> str:
    """When this homeowner asked the architect to confirm the meeting of a consultation, or '' (its update says so)."""
    return next((r["created_at"] for r in read_rows("notifications.csv") if r.get("event") == "meeting_ask"
                 and updates.values_of(r).get("cid") == consultation_id), "")


@activity.action("consultation_ask_confirmation")   # logged, in the data lock: so two at once send one update
def consultation_ask_confirmation(architect: str = "", consultation_id: str = "") -> dict:
    """
    Class of 24 December 2026 (meeting_held.py): the homeowner says that the meeting was held, so its architect is asked to confirm
    it: one update, once for each consultation. No record changes and nothing opens: only Meeting held does that.
    Which meeting: the latest one that has started, with this architect if one is named; at Yes exactly the one on the card
    (consultation_id: never from Gemini). "why" says which refusal it is, for the code's own words.
    """
    who, refused = signed_in_homeowner()
    refused = refused or unreadable_records("meeting_confirmations.csv") or unreadable_records("notifications.csv")
    if refused:
        return refused
    arch = find_architect_row(architect) if _given(architect) else None
    if _given(architect) and not arch:
        return architect_problem(architect)
    mine = [c for c in rows_of("consultations.csv", who) if c["status"] == "accepted"
            and (not arch or same(c["architect"], arch["architect"])) and consultation_id in ("", c["consultation_id"])]
    mine.sort(key=lambda c: slot_moment(c["date"], c["time"]) or datetime.max)
    confirmations = read_rows("meeting_confirmations.csv")
    waiting = [c for c in mine if not confirmation_of(c, confirmations)]
    started = [c for c in waiting if time_passed(c["date"], c["time"])]

    def why(reason: str, text: str, c: dict | None = None, **more) -> dict:
        return dict(error(text), why=reason, **({"meeting": meeting(c)} if c else {}), **more)

    def meeting(c: dict) -> dict:
        return {key: c[key] for key in ("consultation_id", "architect", "date", "time")}

    if not started:
        if waiting and len(waiting) == len(mine):
            c = waiting[0]
            return why("not_started", f"The meeting with {c['architect']} is on {c['date']} at {c['time']}. The architect can be "
                                      "asked to confirm it only after it has started. Nothing was sent.", c)
        if mine:
            c = [c for c in mine if c not in waiting][-1]
            return why("confirmed", f"The meeting with {c['architect']} on {c['date']} is already confirmed by {c['architect']}, "
                                    "so a hire request can be sent. Nothing was sent.", c)
        return why("no_meeting", f"{who.name} has no accepted consultation that waits for a confirmation. Nothing was sent.")
    names = sorted({c["architect"] for c in started})
    if len(names) > 1:
        return why("which", f"Meetings with more than one architect wait for a confirmation: {', '.join(names)}. "
                            + order("Ask which one they mean."), architects=names)
    c = started[-1]
    asked_at = confirmation_asked(c["consultation_id"])
    if asked_at:
        return why("asked", f"{c['architect']} was already asked to confirm the meeting of consultation {c['consultation_id']} "
                            f"(on {asked_at[:10]}). Nothing was sent again.", c, asked_at=asked_at)
    if checking.get():
        return dict(checked_ok(find_architect_row(c["architect"]) or c), meeting=meeting(c))
    _tell("consultation_ask_confirmation", c)
    return {"ok": True, "consultation_id": c["consultation_id"], "meeting": meeting(c),
            "message": f"{c['architect']} was asked to confirm that the meeting on {c['date']} at {c['time']} was held. Hiring "
                       "opens when they confirm it."}


@activity.action("hiring_list", kind="view")
def hiring_list() -> dict:
    """Show the signed-in homeowner's hire requests, agreements and projects."""
    who, refused = signed_in_homeowner()
    if refused:
        return refused
    homeowner_name = who.name
    not_read = unreadable_note(who, ("hire_requests.csv", "agreements.csv", "projects.csv"))
    hires = [dict({"architect": h["architect"], "status": h["status"], "sent_at": h["created_at"]},
                  **({"project_city": h["project_city"]} if h.get("project_city") else {}))
             for h in rows_of("hire_requests.csv", who)]
    theirs = rows_of("agreements.csv", who)
    agreements = [{"architect": a["architect"], "project": a["project_title"],
                   "final_cost_pkr": cost, "status": AGREEMENT_STATUS.get(a["status"], a["status"])}
                  for a in theirs
                  if (cost := number(a, "final_cost_pkr", "agreements.csv", whole=True)) is not None]
    projects = [{"project_id": p["project_id"], "architect": p["architect"], "title": p["title"],
                 "status": p["status"], "started_on": p["started_on"]}
                for p in rows_of("projects.csv", who)]
    if not (hires or agreements or projects):
        return nothing_found(homeowner_name, "hire requests, agreements or projects", not_read)
    result = {"ok": True, "hire_requests": hires}
    if not any(p["status"] == "active" for p in projects):   # phase 9c (P15)
        result["projects_note"] = ("There is no active project yet. A project starts only when the homeowner accepts "
                                   "an agreement.")
    if not_read:
        result["records_not_readable"] = not_read
    if agreements:
        result["agreements"] = agreements
    if projects:
        result["projects"] = projects
    waiting = [a["architect"] for a in theirs if a["status"] == "sent"]
    if waiting:
        result["next_step"] = (f"An agreement from {', '.join(waiting)} is waiting for the homeowner. "
                               + order("Offer to show it with hiring, action show_agreement."))
    return result


@activity.action("hiring_status", kind="view")
def hiring_status(architect: str = "") -> dict:
    """How far everything of this homeowner is: the steps, the project's health and whose turn it is, from all their records."""
    import project_status   # here, because it needs this module
    return project_status.show(architect)


# ---------- tool 5: send a hire request (writes) ----------

PROJECT_DONE = {"complete", "completed"}   # a project the homeowner marked complete


def hire_state(homeowner_id: str, architect: str) -> tuple[str, dict, dict]:
    """
    How far the newest open hire request of this homeowner to this architect is: (state, its agreement or the request, its project).
    "" when there is none: every earlier one was rejected, or its project is complete. Else "pending", "accepted" (no agreement yet),
    "sent" or "rejected" (its agreement), or "active".
    """
    agreements = read_rows("agreements.csv")
    projects = read_rows("projects.csv")
    for h in reversed(read_rows("hire_requests.csv")):
        if not (h["homeowner_id"] == homeowner_id and same(h["architect"], architect)):
            continue
        if h["status"] == "pending":
            return "pending", h, {}
        if h["status"] != "accepted":
            continue   # rejected: it does not stop a new request
        theirs = newest_first([a for a in agreements if a["hire_request_id"] == h["request_id"]])
        if not theirs:
            return "accepted", h, {}
        if theirs[0]["status"] in ("sent", "rejected"):
            return theirs[0]["status"], theirs[0], {}
        project = next((p for p in projects if p["agreement_id"] == theirs[0]["agreement_id"]), None)
        if project and project["status"] in PROJECT_DONE:
            continue   # that project is finished: a new hire request is allowed
        return "active", theirs[0], project or {}
    return "", {}, {}


def earlier_hire_blocks(homeowner_id: str, architect: str) -> str:
    """Review fix B9: why a new hire request to this architect is not possible yet, with the next step, or '' when it is (hire_state)."""
    state, a, project = hire_state(homeowner_id, architect)
    if state == "pending":
        return (f"A hire request to {architect} is already pending (sent on {a['created_at'][:10]}). "
                f"Next step: {architect} reviews it and accepts or rejects it; hiring with action list "
                "shows the answer.")
    if state == "accepted":
        return (f"{architect} already accepted the hire request {a['request_id']}; the agreement comes "
                f"next. Next step: {architect} sends the agreement, and hiring with action show_agreement shows it.")
    if state == "sent":
        return (f"{architect} already accepted the hire request, and agreement {a['agreement_id']} is "
                "waiting for the homeowner's decision. Next step: open it with hiring (action show_agreement), then "
                "accept or reject it.")
    if state == "rejected":
        return (f"{architect} already accepted the hire request, and agreement {a['agreement_id']} was "
                f"rejected. Next step: talk to {architect} directly about a new agreement.")
    if state == "active":
        which = f"project {project['project_id']} ({project['title']})" if project else "the project"
        return (f"{architect} is already the homeowner's architect: {which} is active. A new hire request "
                f"to {architect} is possible after this project is complete. Next step: site visits and "
                "reports for this project.")
    return ""


@activity.action("hiring_send_request")   # phase 4: logged; a change runs in the data lock (review fix B1)
def hiring_send_request(architect: str, project_note: str, project_city: str = "") -> dict:
    """
    Send a hire request. This is the Build Smart hiring rule: the architect must have ACCEPTED a consultation,
    and must have CONFIRMED (Meeting held) that the meeting took place. Phase 9a: nothing else opens it.
    Phase 9b: the homeowner is the one signed in (no name is taken from anywhere else).
    """
    who, refused = signed_in_homeowner()
    if refused:
        return refused
    homeowner_name = who.name
    arch = find_architect_row(architect)
    if not arch:
        return architect_problem(architect)
    closed = account_closed("architect", arch["architect_id"], arch["architect"])
    if closed:
        return closed
    architect = arch["architect"]
    note = (project_note or "").strip()
    if not note:
        return error("The project note is missing. " + order("Ask what the project is about."))
    if len(note) > 200:
        return error("The project note is longer than 200 characters. " + order("Ask for a shorter note."))
    city, problem = clean_project_city(project_city)   # phase 9b-2: where the project is, asked and shown on the card
    if problem:
        return error(problem)

    # The hiring rule: find this homeowner's consultations with this architect.
    mine = [c for c in read_rows("consultations.csv")
            if c["homeowner_id"] == who.id and same(c["architect"], architect)]
    if not mine:
        not_read = unreadable_note(who, ("consultations.csv",))   # phase 5, part 2
        if not_read:
            return error(f"Hiring is locked for now: {not_read}")
        return error(f"Hiring is locked. {homeowner_name} has no consultation with "
                     f"{arch['architect']}. Book a consultation first. Next step: "
                     + order(f"offer to find {arch['architect']}'s free times (find_architects, action free_times) and book one."))
    accepted = [c for c in mine if c["status"] in ("accepted", "held")]
    if not accepted:
        c = mine[-1]
        nxt = (f"{arch['architect']} has to accept it first; consultation with action list shows the answer."
               if c["status"] == "pending" else
               f"book another time with {arch['architect']} or choose another architect.")
        return error(f"Hiring is locked. The consultation with {arch['architect']} on {c['date']} "
                     f"at {c['time']} is {c['status']}, not accepted. Next step: {nxt}")
    # Phase 9a (P22): hiring opens only with the architect's own confirmation that the meeting was held, saved in
    # meeting_confirmations.csv. The homeowner's word never opens it, and neither does a date that has passed.
    refused = unreadable_records("meeting_confirmations.csv")
    if refused:
        return error("Hiring is locked for now: the meeting confirmation records cannot be read right now. Nothing "
                     "was saved. The Build Smart team can see it in the admin panel (Data check).")
    confirmations = read_rows("meeting_confirmations.csv")
    done = [(c, m) for c in accepted if (m := confirmation_of(c, confirmations))]
    if not done:
        started = [c for c in accepted if time_passed(c["date"], c["time"])]
        c = (started or accepted)[-1]   # class of 24 December 2026: the meeting that took place, not a later one
        return error(f"Hiring is locked. The consultation with {arch['architect']} on {c['date']} at {c['time']} is "
                     f"accepted, but {arch['architect']} has not confirmed that the meeting was held. A hire request "
                     f"can be sent only after that confirmation. Next step: after the meeting, {arch['architect']} "
                     "presses Meeting held on the architect side, and hiring opens. Waiting or saying the meeting "
                     "took place does not open it."
                     + (" " + order(f"If the homeowner says the meeting was held, offer to ask {arch['architect']} for the "
                                    "confirmation (consultation, action ask_confirmation).") if started else ""))

    # Part 2b: the B9 check needs hire_requests.csv; while it cannot be read, a request could repeat an open one.
    refused = (unreadable_records("hire_requests.csv")   # part 3 (gap 1): and per row
               or unreadable_match("hire_requests.csv", {"homeowner_id": who.id, "architect": arch["architect"]},
                                   ("pending", "accepted"), shown=(homeowner_name, arch["architect"])))
    if refused:
        return refused
    # Review fix B9: no second hire request while the first one is pending or accepted.
    blocked = earlier_hire_blocks(who.id, arch["architect"])
    if blocked:
        return error(blocked)

    if checking.get():   # phase 9a (P21): no Yes card for a hire request the rules would refuse
        return dict(checked_ok(arch), project_city=city)
    hires = read_rows("hire_requests.csv")
    new_id = next_id(hires, "request_id", "H")
    sent_row = {
        "request_id": new_id, "homeowner_name": homeowner_name.strip(), "homeowner_id": who.id,
        "architect": arch["architect"], "architect_id": arch["architect_id"], "project_note": note,
        "project_city": city, "status": "pending", "created_at": now_text(),
        "meeting_confirmation_id": done[-1][1]["confirmation_id"],   # phase 9a: the confirmation it stands on
    }
    append_row("hire_requests.csv", sent_row)
    _tell("hiring_send_request", sent_row)   # phase 9b-2
    return {"ok": True, "request_id": new_id, "status": "pending",
            "message": f"Hire request sent to {arch['architect']}. "
                       f"The architect will review it and accept or reject it.",
            "note": NEGOTIATION_NOTE + " The final cost is written in the agreement."}


# ---------- tool 6: an architect's portfolio (reads) ----------

NOT_STATED = "not stated"


@activity.action("find_architects_portfolio", kind="view")   # phase 4: logged as a view
def find_architects_portfolio(architect: str, project_type: str = "") -> dict:
    """
    Show an architect's past work from their portfolio, so the homeowner can judge.
    Build Smart never ranks architects. project_type (optional) keeps one kind of project.
    """
    found = portfolio_of(architect, project_type)
    if found.get("projects"):
        _missing_said_once(found)
    return found


def _missing_said_once(found: dict) -> None:
    """For the chat: what a project does not state is left out of its line and said once for the whole list. Each line of a
    reply ended with "year not stated, size not stated" (28 December 2026). The summary PDF keeps it in its table."""
    projects, everywhere, somewhere = found["projects"], [], []
    for key in ("city", "year", "size"):
        without = sum(1 for p in projects if p[key] == NOT_STATED)
        if without == len(projects):
            everywhere.append(key)
        elif without:
            somewhere.append(f"{key} of {without} project{'' if without == 1 else 's'}")
    found["projects"] = [{k: v for k, v in p.items() if v != NOT_STATED} for p in projects]
    parts = ([" and ".join(everywhere) + " of every project"] if everywhere else []) + somewhere
    if parts:
        found["not_stated"] = ("Not stated in the portfolio: " + ", ".join(parts) + ". "
                               + order("Say that once, in one short line after the projects, in the language of your reply, and never in the line of a project."))


def portfolio_of(architect: str, project_type: str = "") -> dict:
    """The same answer without a row in the activity log: the quick summary PDF is made from it (portfolio_store.py)."""
    arch = find_architect_row(architect)
    if not arch:
        return architect_problem(architect)
    rate = number(arch, "rate_pkr_per_sqft", "architects.csv")
    if rate is None:   # review fix L6
        return error(f"{arch['architect']}'s record has a broken number, so the portfolio cannot be shown "
                     "now. The team was told. " + order("Offer the homeowner another architect."))
    projects = [
        {"project": p["project"], "type": p["type"], "city": p["city"] or NOT_STATED,
         "year": p["year"] or NOT_STATED, "size": p["size"] or NOT_STATED,
         "stage": "built or real client work" if p["stage"] == "Professional"
                  else "university or academic project"}
        for p in read_rows("portfolios.csv") if same(p["architect"], arch["architect"])
    ]
    result = {
        "ok": True,
        "architect": arch["architect"],
        "title": arch["title"],
        "city": arch["city"],
        "years_experience": years_text(arch),
        "work_types": work_types(arch),
        "rating": f"{arch['rating']} ({arch['reviews']} reviews)",
        "rate_pkr_per_sqft": rate,
        "taking_new_projects": arch["available_for_projects"] == "yes",
        "professional_projects": sum(1 for p in projects if p["stage"].startswith("built")),
        "academic_projects": sum(1 for p in projects if p["stage"].startswith("university")),
    }
    if project_type:
        wanted = [p for p in projects if same(p["type"], project_type)]
        if not wanted:
            result["message"] = (f"No {project_type} project in {arch['architect']}'s portfolio. "
                                 f"All projects are shown instead.")
        else:
            projects = wanted
    result["projects"] = projects
    # 25 December 2026 (PF1): two files, each with its own name and its own buttons (portfolio_ui.py). Never a path here.
    import portfolio_store   # here, because portfolio_store needs tools
    own = portfolio_store.status(arch.get("architect_id", "")) or {}
    result["has_full_portfolio"] = bool(own.get("full"))
    if own.get("full"):
        pages = f", {own['pages']} page{'' if own['pages'] == 1 else 's'}" if own.get("pages") else ""
        result["portfolio_pdf"] = (f"The full portfolio is {arch['architect']}'s own PDF{pages}. The person opens or downloads "
                                   "it with the buttons under your reply; " + order("never give a file path."))
    else:
        result["portfolio_pdf"] = (f"{arch['architect']} has not uploaded a full portfolio yet. "
                                   + order("Say so plainly, and never offer another file as the full portfolio."))
    if arch["available_for_projects"] != "yes":
        result["availability"] = (f"{arch['architect']} is not taking new projects right now. "
                                  "The portfolio is shown for reference only.")
    result["note"] = ("These projects come from the architect's own portfolio. Build Smart does "
                      "not rank architects; the homeowner compares and decides. " + NEGOTIATION_NOTE)
    if projects:   # phase 7a-4: the one-page summary (portfolio_pdf.py); no projects, no summary
        result["summary_pdf"] = ("The quick summary is another file: one page Build Smart makes from the project list, with its "
                                 "own button under your reply. " + order("Never call it the architect's portfolio."))
    return result


# ---------- version 2: agreement and site visits ----------

VISIT_START, VISIT_END = time(9, 0), time(18, 0)     # site visits run from 9 AM to 6 PM
MIN_HOURS, MAX_HOURS = 1, 4                          # a visit lasts 1 to 4 hours
UNCLEAR_VISIT_HOURS = 3                              # phase 5, part 2: a broken duration counts as 3 hours busy


def pdf_info(relative: str) -> str:
    """The PDF's path if the file is in the project folder, else a plain note (never invented)."""
    if relative and (FILES_DIR / relative).exists():
        return relative
    return "PDF not found on this computer"


PDF_FOLDERS = ("agreements", "reports")


def pdf_file(relative: str):
    """
    The PDF itself, for the screen's download button (the homeowner can
    download the agreement). Only a .pdf inside the agreements or reports folder of this
    project, so a path in the data can never reach any other file. None if it is not there.
    """
    if not relative or not str(relative).lower().endswith(".pdf"):
        return None
    path = (FILES_DIR / relative).resolve()
    for folder in PDF_FOLDERS:
        if (FILES_DIR / folder).resolve() in path.parents and path.is_file():
            return path
    return None


def pdfs_shown(events: list[dict], reply: str = "") -> list[dict]:
    """
    The agreement and visit report PDFs the tools gave in one answer, each once, and one entry for each
    portfolio shown (its card, portfolio_ui.py, opens the two files; so it has no path here). With the answer's text,
    only the ones the answer names: its ID (R003, A002), its PDF file, its date or the portfolio's architect. A
    tool gives all of a homeowner's reports, so "my latest report" got a button for every report, though the
    answer was about one (a real test). If the answer names none, every one stays, except a report: its button
    then stays only when the answer speaks of a report and the turn asked for no new visit (the old report's
    button stood under a new visit request).
    """
    found, seen = [], set()
    for event in events or []:   # 27 December 2026: the drawing an answer is about (its card on the page, picture and PDF in Slack)
        d = (event.get("result") or {}).get("drawing") if event.get("name") in ("site_visit_drawings", *DRAWING_STEPS[1:]) else None
        d = d if d and (event["name"] == "site_visit_drawings" or (event["result"].get("why") in ("not_seen", "changed"))) else None
        if d and d["drawing_id"] not in seen:
            seen.add(d["drawing_id"])
            found.append(({"kind": "drawing", "name": d["drawing_id"], "path": None, "drawing": d}, [d["title"]]))

    def add(kind, name, relative, *marks):
        path = pdf_file(relative)
        if path and path not in seen:
            seen.add(path)
            found.append(({"kind": kind, "name": name, "path": path}, [m for m in marks if m]))

    for event in events or []:
        result = event.get("result") or {}
        if not result.get("ok"):
            continue
        if event.get("name") == "hiring_show_agreement":
            views = [result["agreement"]] if isinstance(result.get("agreement"), dict) else []
            views += [a for a in result.get("agreements") or [] if isinstance(a, dict)]
            for a in views:
                add("agreement", a.get("agreement_id", ""), a.get("contract_pdf", ""), a.get("agreement_id", ""))
        elif event.get("name") == "site_visit_list":
            for visit in result.get("visits") or []:
                report = visit.get("report")
                if isinstance(report, dict):
                    add("report", visit.get("date", ""), report.get("report_pdf", ""),
                        report.get("report_id", ""), visit.get("date", ""))
        elif event.get("name") == "find_architects_portfolio":
            architect = result.get("architect", "")
            if architect and architect not in seen:
                seen.add(architect)
                found.append(({"kind": "portfolio", "name": architect, "path": None, "portfolio": result},
                              [architect]))

    def named(pdf: dict, marks: list[str]) -> bool:
        if pdf["path"] and pdf["path"].name in reply:
            return True
        return any(re.search(rf"(?<![\w-]){re.escape(mark)}(?![\w-])", reply) for mark in marks)

    chosen = [pdf for pdf, marks in found if reply and named(pdf, marks)]
    if chosen or not reply:
        return chosen or [pdf for pdf, _ in found]
    about_report = (bool(re.search(r"\breport|رپورٹ", reply, re.IGNORECASE))
                    and not any(event.get("name") == "site_visit_request" for event in events or []))
    return [pdf for pdf, _ in found if pdf["kind"] != "report" or about_report]


@locked   # review fix B1: read, check, new ID and write in one lock
def notify(to_role: str, to_name: str, message: str, to_id: str = "") -> None:
    """Record a notification, as the app would send it. Phase 9b: with the id of who it is for."""
    if not to_id and to_role == "architect":
        to_id = (find_architect_row(to_name) or {}).get("architect_id", "")
    rows = read_rows("notifications.csv")
    append_row("notifications.csv", {"notification_id": next_id(rows, "notification_id", "N"),
                                     "to_role": to_role, "to_name": to_name, "to_id": to_id,
                                     "message": message, "created_at": now_text()})


# The same words for every name that is no architect's, so the answer never tells whether that person exists.
OWN_RECORDS_ONLY = ("The homeowner can only see their own records here. Say so in one short line and offer to show their own "
                    "agreement, requests, consultations or site visits. If they may have meant an architect, ask for that "
                    "architect's full name. Never say whether the person they named, or a record of that person, exists.")


def resolve_architect(architect: str):
    """(canonical name, None) or ("", error) for an optional architect name, in the steps about the person's own records.
    Live rehearsal of 23 December 2026: another homeowner's name got "There is no architect called ..."."""
    if not architect:
        return "", None
    arch = find_architect_row(architect)
    if arch:
        return arch["architect"], None
    return "", architect_problem(architect) if match_architects(architect) else error(order(OWN_RECORDS_ONLY, skip=1))


def readable_agreements(rows: list[dict]) -> list[dict]:
    """Review fix L6: the agreements whose final cost is a real number (a broken row is skipped)."""
    return [a for a in rows if number(a, "final_cost_pkr", "agreements.csv", whole=True) is not None]


def agreement_view(a: dict) -> dict:
    view = {"agreement_id": a["agreement_id"], "architect": a["architect"],
            "project": a["project_title"], "final_cost_pkr": number(a, "final_cost_pkr", "agreements.csv", whole=True),
            "timeline": a["timeline"], "terms": a["note"],
            "contract_pdf": pdf_info(a["pdf_file"]),
            "status": AGREEMENT_STATUS.get(a["status"], a["status"])}
    if a["status"] == "sent":
        view["note"] = ("The homeowner decides: accept or reject. Until the homeowner accepts, the final cost is "
                        "negotiable: talk to the architect directly. "
                        + order("Record a decision only when the homeowner clearly says accept or reject."))
    elif a["status"] == "accepted":
        view["note"] = f"Accepted on {a['decided_at'][:10]}. This agreement is final; the project has started."
    else:
        view["note"] = f"Rejected on {a['decided_at'][:10]}. No project was created."
    return view


def newest_first(agreements: list[dict]) -> list[dict]:
    """The newest agreement first: by the time it was sent, then by its place in the file."""
    return [a for _, a in sorted(enumerate(agreements), key=lambda p: (p[1].get("sent_at", ""), p[0]),
                                 reverse=True)]


def open_agreement(architect: str) -> dict | None:
    """
    Review fix B2: the newest agreement from this architect that waits for the signed-in homeowner's
    decision (status sent), or None. The decision lock in agent.py uses it. Phase 9b: by the account id.
    """
    who, _ = signed_in_homeowner()
    name, problem = resolve_architect(architect)
    if who is None or problem or not name:
        return None
    return next((a for a in newest_first(read_rows("agreements.csv"))
                 if a["homeowner_id"] == who.id and same(a["architect"], name)
                 and a["status"] == "sent"), None)


def agreement_history(a: dict) -> dict:
    """A short line about an older agreement, only for reference (it gets no decision and no PDF button)."""
    return {"agreement_id": a["agreement_id"], "architect": a["architect"], "project": a["project_title"],
            "final_cost_pkr": number(a, "final_cost_pkr", "agreements.csv", whole=True),
            "status": AGREEMENT_STATUS.get(a["status"], a["status"]), "decided_on": a["decided_at"][:10]}


@activity.action("hiring_show_agreement", kind="view")   # phase 4: logged as a view
@locked   # review fix B1: it writes delivered_at, so read, check and write in one lock
def hiring_show_agreement(architect: str = "") -> dict:
    """
    Deliver the agreement (contract PDF, final cost, timeline, terms) that the architect
    prepared, on the architect's behalf.
    Review fix B2: the open agreement (status sent) comes first, newest first; older ones are
    only history, so a new agreement after a rejection can be shown and decided.
    """
    who, refused = signed_in_homeowner()   # phase 9b: the signed-in homeowner
    if refused:
        return refused
    homeowner_name = who.name
    architect, problem = resolve_architect(architect)
    if problem:
        return problem
    rows = read_rows("agreements.csv")
    mine = newest_first(readable_agreements([a for a in rows if a["homeowner_id"] == who.id
                                             and (not architect or same(a["architect"], architect))]))
    if not mine:
        hires = [h for h in read_rows("hire_requests.csv") if h["homeowner_id"] == who.id
                 and (not architect or same(h["architect"], architect))]
        not_read = unreadable_note(who, ("hire_requests.csv", "agreements.csv"))   # phase 5, part 2
        if not_read:
            return {"ok": True, "agreement": None, "records_not_readable": not_read}
        if not hires:
            return {"ok": True, "agreement": None,
                    "message": f"{homeowner_name} has no hire request{f' to {architect}' if architect else ''}, so there is no "
                               "agreement yet. Next step: they can ask here \"show my hire requests\", or book a consultation."}
        h = hires[-1]
        reason = {"pending": f"The hire request to {h['architect']} is pending. The architect must "
                             "accept it first and then send the agreement.",
                  "accepted": f"{h['architect']} accepted the hire request but has not sent the "
                              "agreement yet.",
                  "rejected": f"{h['architect']} rejected the hire request, so there is no agreement."}
        return {"ok": True, "agreement": None,
                "message": reason.get(h["status"], f"The hire request is {h['status']}.")}
    if len({a["architect"].strip().lower() for a in mine}) > 1:     # agreements from several architects
        return {"ok": True, "agreements": [agreement_view(a) for a in mine],
                "message": "There is more than one agreement. " + order("Ask which architect they mean.")}
    a = next((x for x in mine if x["status"] == "sent"), mine[0])  # the newest open one, else the newest
    if a["status"] == "sent" and not a["delivered_at"]:
        a["delivered_at"] = now_text()        # the agent has now delivered the contract
        write_rows("agreements.csv", rows, list(rows[0].keys()))
        updates.emit("agreement_opened", a, aid=a["agreement_id"])   # phase 9b-2: the first time it is opened
    result = {"ok": True, "agreement": agreement_view(a)}
    history = [agreement_history(old) for old in mine if old is not a]
    if history:
        result["history"] = history
        result["history_note"] = ("Other or older agreements, only for reference. A decision is only "
                                  f"for agreement {a['agreement_id']} above.")
    return result


DECISION_WORDS = {"accept": "accept", "accepted": "accept", "approve": "accept",
                  "reject": "reject", "rejected": "reject", "decline": "reject"}


def decision_word(decision) -> str | None:
    """'accept' or 'reject' as the tool reads the decision ('approve' is accept), or None. Phase 9c (F25): the activity
    log uses it too, so an agreement approved with 'approve' counts as accepted on the Overview."""
    return DECISION_WORDS.get(str(decision or "").strip().lower())


@activity.action("hiring_decide")   # phase 4: logged; a change runs in the data lock (review fix B1)
def hiring_decide(architect: str, decision: str, reason: str = "", via: str = "screen") -> dict:
    """
    Record the homeowner's own decision on the agreement: accept (the project starts) or
    reject. agent.py also checks that the contract was shown before and that the person's
    own words say accept or reject. Phase 9b: only the signed-in homeowner's own agreement.
    reason and via come only from the buttons under the agreement (agent.decide_with_button): one of the four fixed reasons
    of a rejection (updates.REASONS) and "button". Gemini cannot send them: ACTIONS names only architect and decision.
    """
    who, refused = signed_in_homeowner()
    if refused:
        return refused
    homeowner_name = who.name
    choice = decision_word(decision)
    if not choice:
        return error("The decision must be accept or reject. " + order("Ask the homeowner which one."))
    if reason and (choice != "reject" or not updates.reason_words(reason)):
        return error("The reason must be one of the four fixed reasons for a rejection. Nothing was saved.")
    architect, problem = resolve_architect(architect)
    if problem:
        return problem
    if not architect:
        return error("The architect's name is missing. " + order("Ask which agreement they mean."))
    rows = read_rows("agreements.csv")
    theirs = newest_first([r for r in rows if r["homeowner_id"] == who.id and same(r["architect"], architect)])
    if not theirs:
        return error(f"There is no agreement from {architect} for {homeowner_name}.")
    # Review fix B2: decide on the open agreement (status sent), newest first, never on an older one.
    a = next((r for r in theirs if r["status"] == "sent"), theirs[0])
    if sum(1 for r in rows if same(r["agreement_id"], a["agreement_id"])) > 1:   # phase 5, part 2: a duplicate ID
        return error(f"Agreement {a['agreement_id']} appears twice in the records, so it cannot be decided now. "
                     "Nothing was saved. The Build Smart team was told and will fix it.")
    if a["status"] != "sent":
        return error(f"This agreement was already {a['status']} on {a['decided_at'][:10]}. "
                     "It cannot be changed here.")
    if not a["delivered_at"]:
        return error("The agreement has not been shown to the homeowner yet. "
                     + order("Show it with hiring, action show_agreement, first."))
    cost = number(a, "final_cost_pkr", "agreements.csv", whole=True)
    if cost is None:   # review fix L6: checked before anything is written
        return error(f"Agreement {a['agreement_id']} has a broken final cost in the records, so it cannot "
                     "be decided now. Nothing was saved. The team was told.")
    if choice == "accept":   # part 2b: the new project's ID must not repeat one the site visits refer to
        refused = account_closed("architect", a["architect_id"], a["architect"]) or unreadable_records("projects.csv")
        if refused:
            return refused
    a["status"] = "accepted" if choice == "accept" else "rejected"
    a["decided_at"] = now_text()
    write_rows("agreements.csv", rows, list(rows[0].keys()))
    if choice == "reject":
        why = {"why": reason} if reason else {}
        updates.emit("agreement_rejected", a, via=via, aid=a["agreement_id"], **why)   # phase 9b-2
        return {"ok": True, "status": "rejected",
                "message": f"Agreement {a['agreement_id']} with {architect} is rejected. No project "
                           "was created. The homeowner can talk to the architect directly about a "
                           "new agreement."}
    project_id = _start_project(a, architect)
    updates.emit("agreement_accepted", a, via=via, aid=a["agreement_id"], pid=project_id)   # phase 9b-2
    return {"ok": True, "status": "accepted", "project_id": project_id,
            "message": f"Agreement {a['agreement_id']} with {architect} is accepted. Project "
                       f"{project_id} has started. The final cost of "
                       f"{cost:,} PKR is now agreed.",
            "note": "Site visit requests and reports are now open for this project."}


def _start_project(a: dict, architect: str) -> str:
    """The project of an agreement that was just accepted. Returns its ID."""
    project_id = next_id(read_rows("projects.csv"), "project_id", "P")
    append_row("projects.csv", {"project_id": project_id, "agreement_id": a["agreement_id"],
                                "homeowner_name": a["homeowner_name"], "homeowner_id": a["homeowner_id"], "architect": architect,
                                "architect_id": a["architect_id"],
                                "title": a["project_title"], "final_cost_pkr": a["final_cost_pkr"],
                                "status": "active", "started_on": today().isoformat(),
                                # Phase 9a (P24): the project's city is not the architect's city (a homeowner may hire
                                # from another city). Phase 9b-2: it is the city the homeowner gave in the hire request
                                # (a copy of data, not a rule); an older request has none, and then it stays blank.
                                "city": next((h.get("project_city", "") for h in read_rows("hire_requests.csv")
                                              if h["request_id"] == a["hire_request_id"]), "")})
    return project_id


# ---------- the drawings of a project (27 December 2026: every rule is in drawings.py) ----------
@activity.action("site_visit_drawings", kind="view")
def site_visit_drawings(architect: str = "", version=None, stage=None) -> dict:
    """The architect's drawings: the newest one or the asked one, every version, and what is open."""
    import drawings   # here, because drawings needs this module
    return drawings.show(architect, version, stage)


@activity.action("site_visit_ask_drawing")
def site_visit_ask_drawing(architect: str = "", words: str = "", via: str = "") -> dict:
    """Ask the architect for the drawing of the stage that is next. words: the person's own message (the code sends it)."""
    import drawings
    return drawings.ask(architect, words, via)


@activity.action("site_visit_drawing_changes")
def site_visit_drawing_changes(architect: str = "", changes: str = "", via: str = "", seen: str = "") -> dict:
    """What should change in the drawing that waits for this homeowner, one change on each line. seen: the drawing on the card."""
    import drawings
    return drawings.ask_changes(architect, changes, via, seen)


@activity.action("site_visit_approve_drawing")
def site_visit_approve_drawing(architect: str = "", via: str = "", seen: str = "") -> dict:
    """The homeowner approves the drawing that waits for them, and the next stage opens. seen: the drawing on the card."""
    import drawings
    return drawings.approve(architect, via, seen)


DRAWING_STEPS = ("site_visit_ask_drawing", "site_visit_drawing_changes", "site_visit_approve_drawing")   # the three that save


# ---------- another time for a site visit (27 December 2026: every rule is in visit_time.py) ----------
@activity.action("site_visit_accept_time")
def site_visit_accept_time(architect: str = "", via: str = "", seen: str = "") -> dict:
    """The homeowner accepts the time the architect suggested. seen: the visit and the time on the card (visit_time.code_of)."""
    import visit_time
    return visit_time.accept(architect, via, seen)


@activity.action("site_visit_another_time")
def site_visit_another_time(architect: str = "", date_text: str = "", time: str = "", duration_hours=None, via: str = "", seen: str = "") -> dict:
    """The homeowner answers the suggested time with another date, or asks for another time for a visit (visit_time.py, new_time.py)."""
    import visit_time
    return visit_time.another(architect, date_text, time, duration_hours, via, seen)


@activity.action("site_visit_keep_time")
def site_visit_keep_time(architect: str = "", via: str = "", seen: str = "") -> dict:
    """The homeowner takes back their wish for another time of a visit (new_time.py)."""
    import new_time
    return new_time.keep(new_time.VISIT, architect, via, seen)


@activity.action("consultation_another_time")
def consultation_another_time(architect: str = "", date_text: str = "", time: str = "", via: str = "", seen: str = "") -> dict:
    """The homeowner asks for another time for a meeting. The old time stays until the architect agrees (new_time.py)."""
    import new_time
    return new_time.ask(new_time.MEETING, architect, date_text, time, via=via, seen=seen)


@activity.action("consultation_keep_time")
def consultation_keep_time(architect: str = "", via: str = "", seen: str = "") -> dict:
    """The homeowner takes back their wish for another time of a meeting (new_time.py)."""
    import new_time
    return new_time.keep(new_time.MEETING, architect, via, seen)


@activity.action("site_visit_cancel_request")
def site_visit_cancel_request(architect: str = "", via: str = "", seen: str = "") -> dict:
    """The homeowner answers the suggested time by cancelling the request."""
    import visit_time
    return visit_time.cancel(architect, via, seen)


VISIT_TIME_STEPS = ("site_visit_accept_time", "site_visit_another_time", "site_visit_cancel_request")


# ---------- half-saved work (26 December 2026): the program stopped between two writes of one step ----------
def _tell(step: str, row: dict, missing_only: bool = False, via: str = "") -> None:
    """The two update lines of a saving step, made from its record alone, so that a repeat writes the same ones."""
    if step in DRAWING_STEPS:
        import drawings
        drawings.tell(step, row, missing_only, via)
        return
    when = f"{row.get('date')} at {row.get('time')}"
    event, name, values = {
        "consultation_book": lambda: ("consultation_booked", "cid", {"when": when, "cid": row["consultation_id"]}),
        "consultation_ask_confirmation": lambda: ("meeting_ask", "cid", {"when": when, "cid": row["consultation_id"]}),
        "hiring_send_request": lambda: ("hire_sent", "hid", {"hid": row["request_id"], "city": row["project_city"],
                                                             "note": row["project_note"]}),
        "site_visit_request": lambda: ("visit_requested", "vid", {"when": when, "hours": row["duration_hours"],
                                                                  "purpose": row["purpose"], "vid": row["visit_id"]}),
    }[step]()
    updates.emit(event, row, missing_only=name if missing_only else "", **values)


def record_to_be(step: str, args: dict) -> str:
    """The ID of the record this saving step is about to write or change, or '' (once_only.run notes it before the first write;
    the caller holds the data lock)."""
    new = {"consultation_book": ("consultations.csv", "consultation_id", "C"), "hiring_send_request": ("hire_requests.csv", "request_id", "H"),
           "site_visit_request": ("site_visits.csv", "visit_id", "V"),
           "site_visit_ask_drawing": ("drawing_requests.csv", "request_id", "Q")}.get(step)
    if new:
        return next_id(read_rows(new[0]), new[1], new[2])
    if step in DRAWING_STEPS:
        import drawings
        return (drawings.to_decide(args.get("architect") or "", args.get("seen") or "")[0] or {}).get("drawing_id", "")
    import new_time
    if step in new_time.STEPS or (step == new_time.VISIT_ASK and not new_time.answers_suggested(args.get("architect") or "", args.get("seen") or "")):
        return new_time.item_to_be(step, args)
    if step in VISIT_TIME_STEPS:
        import visit_time
        return (visit_time.open_one(args.get("architect") or "", args.get("seen") or "")[0] or {}).get("visit_id", "")
    if step == "hiring_decide":
        return (open_agreement(args.get("architect")) or {}).get("agreement_id", "")
    if step == "consultation_ask_confirmation":
        if args.get("consultation_id"):
            return args["consultation_id"]
        token = activity._inside.set(True)   # only a look: the step itself writes the row of the activity log
        try:
            checked = check_step(step, args)
        finally:
            activity._inside.reset(token)
        return checked["meeting"]["consultation_id"] if checked.get("ok") else ""
    return ""


def _same_changes(row: dict, value) -> bool:
    import drawings
    return drawings.wishes_of(value) == drawings.listed(row, "changes")


def _is_this_call(row: dict, args: dict) -> bool:
    """Is this record the one these inputs ask for? The architect always counts, and of a request its day and time, its note and
    its city, each read the way the step itself reads it before it saves."""
    if args.get("architect"):   # only "ask for the confirmation" may leave it out; its record is named by its own ID
        named = find_architect_row(args["architect"])
        if not named or not same(named["architect"], row["architect"]):
            return False
    checks = {"date_text": lambda value: row["date"] == normalize_date(value),
              "time": lambda value: normalize_time(row["time"]) == normalize_time(value),
              "project_note": lambda value: row["project_note"].split() == str(value or "").split(),
              "project_city": lambda value: row["project_city"] == clean_project_city(value)[0],
              "changes": lambda value: _same_changes(row, value)}
    return all(fits(args[name]) for name, fits in checks.items() if name in args)


def finish_saved(step: str, args: dict, record_id: str) -> bool:
    """
    The program stopped while this very call was saving (once_only.run, in the data lock). True: its record is there, and what
    was missing was added: the project, the update lines, the row of the activity log. False: nothing was saved yet, so
    the step runs as usual, with every rule. A step not named here runs again and meets its own rules.
    """
    who, _ = signed_in_homeowner()
    file_name, column = {"consultation_book": ("consultations.csv", "consultation_id"),
                         "consultation_ask_confirmation": ("consultations.csv", "consultation_id"),
                         "hiring_send_request": ("hire_requests.csv", "request_id"), "hiring_decide": ("agreements.csv", "agreement_id"),
                         "site_visit_request": ("site_visits.csv", "visit_id"),
                         "site_visit_ask_drawing": ("drawing_requests.csv", "request_id"),
                         "site_visit_drawing_changes": ("drawings.csv", "drawing_id"),
                         "site_visit_approve_drawing": ("drawings.csv", "drawing_id"),
                         "consultation_another_time": ("consultations.csv", "consultation_id"),
                         "consultation_keep_time": ("consultations.csv", "consultation_id"),
                         **dict.fromkeys((*VISIT_TIME_STEPS, "site_visit_keep_time"), ("site_visits.csv", "visit_id"))}.get(step, ("", ""))
    if who is None or not file_name or not record_id:
        return False
    row = next((r for r in read_rows(file_name) if r[column] == record_id and r["homeowner_id"] == who.id), None)
    import new_time
    wish = step in new_time.STEPS or (step == new_time.VISIT_ASK and row is not None and row["status"] == "approved")   # the record keeps its old time
    if row is None or not _is_this_call(row, {k: v for k, v in args.items() if not wish or k not in ("date_text", "time")}):
        return False   # the ID went to another request of this person in the meantime
    result = {"ok": True, column: record_id}
    if step == "hiring_decide":
        accepted = decision_word(args.get("decision")) == "accept"
        if row["status"] != ("accepted" if accepted else "rejected"):
            return False
        via, reason = args.get("via") or "screen", args.get("reason")
        if accepted:
            project_id = next((p["project_id"] for p in read_rows("projects.csv") if p["agreement_id"] == record_id), "")
            project_id = project_id or _start_project(row, row["architect"])
            updates.emit("agreement_accepted", row, via=via, missing_only="aid", aid=record_id, pid=project_id)
            result = {"ok": True, "project_id": project_id}
        else:
            updates.emit("agreement_rejected", row, via=via, missing_only="aid", aid=record_id, **({"why": reason} if reason else {}))
            result = {"ok": True, "message": f"Agreement {record_id}"}
    elif step == "consultation_ask_confirmation":
        if not confirmation_asked(record_id):
            return False
        _tell(step, row, missing_only=True)
    elif step in DRAWING_STEPS:
        if row["status"] != {"site_visit_ask_drawing": "open", "site_visit_drawing_changes": "changes"}.get(step, "approved"):
            return False   # nothing was decided yet
        _tell(step, row, missing_only=True, via=args.get("via") or "")
    elif wish:
        if not new_time.finish(step, row, args):
            return False
    elif step in VISIT_TIME_STEPS:
        import visit_time
        if not visit_time.finish(step, row, args.get("via") or ""):
            return False
    else:
        _tell(step, row, missing_only=True)
    logged = result.get("project_id") or record_id
    if not any(r.get("action") == step and r.get("record") == logged and r.get("result") == "done" for r in activity.rows()):
        activity._log_call(step, "homeowner", "change", args, result, None)
    return True


def could_have_visit(architect: str) -> bool:
    """
    Part 2b: while site_visits.csv cannot be read, the architects who could have a visit: the architect of an
    active project. Every architect, when projects.csv cannot be read either, or a project row's architect
    cannot be read.
    """
    projects = read_rows("projects.csv")
    if projects.unreadable:
        return True
    names = {p["architect"] for p in projects if p["status"] == "active"}
    names |= {s.values.get("architect") for s in projects.skipped}
    return None in names or any(same(n, architect) for n in names)


def _skipped_visit_hours(s) -> float:
    try:
        hours = float(str(s.values.get("duration_hours") or "").replace(",", ""))
    except ValueError:
        return UNCLEAR_VISIT_HOURS
    return hours if 0 < hours <= 24 else UNCLEAR_VISIT_HOURS


def visit_times(architect: str, statuses=("pending", "approved", "suggested"), leave_out: str = "", visits=None):
    """
    Every time a site visit of this architect with one of these statuses keeps them busy, as dicts: start, end,
    visit_id, date, time, read (False for a row that could not be read) and whole_day.
    Phase 5, part 2: a broken duration counts as UNCLEAR_VISIT_HOURS busy, never as free time. Part 2b: a visit row
    that could not be read still keeps its architect busy (its status unreadable or one of these): at its time on each
    day it may be on, or the whole day when its time cannot be read; a date or architect that cannot be read is only
    listed. Part 3 (gap 2): the slot calendar, a new visit and approving a visit all use these same holds.
    leave_out: a visit ID that is not counted (the visit being approved).
    """
    visits = read_rows("site_visits.csv") if visits is None else visits
    for v in visits:
        if same(v["architect"], architect) and v["status"] in statuses and not same(v["visit_id"], leave_out):
            v_start = slot_moment(v["date"], v["time"])
            if v_start is None:
                continue
            hours = number(v, "duration_hours", "site_visits.csv")
            yield {"start": v_start, "end": v_start + timedelta(hours=UNCLEAR_VISIT_HOURS if hours is None else hours),
                   "visit_id": v["visit_id"], "date": v["date"], "time": v["time"], "read": True, "whole_day": False}
    if "pending" in statuses:   # 31 December 2026: another time that a homeowner asked for, for a visit that is fixed already (new_time.py)
        import new_time
        yield from (h for h in new_time.held_visits(architect) if not same(h["visit_id"], leave_out))
    for s in visits.skipped:
        who, status, at = s.values.get("architect"), s.values.get("status"), s.values.get("time")
        if not who or not same(who, architect) or status not in (None,) + tuple(statuses):
            continue
        for day in records.possible_dates(s):
            v_start = slot_moment(day, at) if at else datetime.combine(date.fromisoformat(day), time(0, 0))
            yield {"start": v_start,
                   "end": v_start + (timedelta(hours=_skipped_visit_hours(s)) if at else timedelta(days=1)),
                   "visit_id": s.values.get("visit_id") or "", "date": day, "time": at, "read": False,
                   "whole_day": not at}


def unread_visit_text(hold: dict) -> str:
    """Part 2b: the words for a visit row that could not be read but keeps its architect busy."""
    if hold["whole_day"]:
        return (f"a site visit on {hold['date']} whose time could not be read in the records (the whole day is kept "
                "for it until the Build Smart team fixes it)")
    return (f"a site visit that may be on {hold['date']} at {hold['time']} (its row in the records could not be read, "
            "so the time is kept until the Build Smart team fixes it)")


def visit_overlap(architect: str, start: datetime, end: datetime, leave_out: str = "") -> str:
    """A site visit of this architect at that time (asked for, approved, or a time they suggested), or ''. leave_out: a visit that is
    being moved."""
    visits = read_rows("site_visits.csv")
    if visits.unreadable and could_have_visit(architect):   # part 2b: missing, 0 bytes or a needed column missing
        return ("the site visit records cannot be read right now, so this time cannot be confirmed until the Build "
                "Smart team fixes them")
    for hold in visit_times(architect, leave_out=leave_out, visits=visits):
        if hold["start"] < end and start < hold["end"]:
            if not hold["read"]:
                return unread_visit_text(hold)
            return f"another site visit on {hold['date']} from {hold['time']} to {hold['end'].strftime('%I:%M %p')}"
    return ""


def busy_with(architect: str, start: datetime, end: datetime, leave_out: str = "") -> str:
    """What the architect already has at that time (a site visit or a booked consultation), or ''. leave_out: the visit itself."""
    clash = visit_overlap(architect, start, end, leave_out)
    if clash:
        return clash
    for s in slot_rows():   # phase 5, part 2: the calendar follows consultations.csv
        if same(s["architect"], architect) and s["status"] == "booked":
            s_start = slot_moment(s["date"], s["time"])
            if s_start and s_start < end and start < s_start + timedelta(hours=1):
                return f"a booked consultation on {s['date']} at {s['time']}"
    # Part 2b: a consultation or slot row that could not be read may hold a time in this visit.
    for who, dates, when in unclear_holds():
        if (who is None or same(who, architect)) and start.date().isoformat() in dates:
            s_start = slot_moment(start.date().isoformat(), when) if when else None
            if s_start is None or (s_start < end and start < s_start + timedelta(hours=1)):
                return f"a consultation on {start.date().isoformat()}: {UNCLEAR_HOLD_TEXT}"
    return ""


@activity.action("site_visit_request")   # phase 4: logged; a change runs in the data lock (review fix B1)
def site_visit_request(architect: str, date_text: str, time: str,
                       duration_hours: float, purpose: str, notes: str = "") -> dict:
    """
    Ask the homeowner's own project architect for a site visit. Only for an
    active project. The architect approves or rejects it later. Phase 9b: the signed-in homeowner's own project.
    """
    who, refused = signed_in_homeowner()
    if refused:
        return refused
    homeowner_name = who.name
    architect, problem = resolve_architect(architect)
    if problem:
        return problem
    active = [p for p in read_rows("projects.csv") if p["homeowner_id"] == who.id and p["status"] == "active"]
    project = next((p for p in active if not architect or same(p["architect"], architect)), None)
    if not project:
        if active:
            own = ", ".join(p["architect"] for p in active)
            return error(f"Site visits can only be requested from your own project architect: {own}.")
        waiting = [a for a in read_rows("agreements.csv")
                   if a["homeowner_id"] == who.id and a["status"] == "sent"]
        if waiting:
            return error("The agreement is not accepted yet. Site visits start after the "
                         "agreement is accepted and the project begins.")
        return error(f"{homeowner_name} has no active project, so a site visit cannot be requested. "
                     "Site visits come after hiring an architect and accepting the agreement.")
    architect = project["architect"]
    closed = account_closed("architect", project["architect_id"], architect)
    if closed:
        return closed
    purpose = (purpose or "").strip()
    if not purpose:
        return error("The purpose of the visit is missing. " + order("Ask what the architect should check."))
    if len(purpose) > 200:
        return error("The purpose is longer than 200 characters. " + order("Ask for a shorter purpose."))
    date_text = normalize_date(date_text)
    start = slot_moment(date_text, time)
    if not start:
        return error("The date or time is not clear. " + order("Ask for a date and a time like 10:00 AM."))
    if start.date() <= today():
        first = (today() + timedelta(days=1)).isoformat()
        refused = error(f"Site visits must be requested at least one day ahead, so from {first} onwards.")
        passed = passed_note(date_text)   # phase 9c (P33)
        return dict(refused, **passed, first_day=first) if passed else refused
    try:
        hours = float(duration_hours)
    except (TypeError, ValueError):
        return error("The duration is missing. " + order("Ask how many hours the visit should take (1 to 4)."))
    if not MIN_HOURS <= hours <= MAX_HOURS or (hours * 2) % 1:
        return error("A site visit lasts 1 to 4 hours (in half hours). " + order("Ask for a duration in that range."))
    end = start + timedelta(hours=hours)
    if start.time() < VISIT_START or end.time() > VISIT_END or end.date() != start.date():
        return error(f"Site visits run between 09:00 AM and 06:00 PM. This one would run from "
                     f"{start.strftime('%I:%M %p')} to {end.strftime('%I:%M %p')}.")
    refused = unreadable_records("site_visits.csv")   # part 2b: the new visit's ID and clashes need this file
    if refused:
        return refused
    open_one = next((v for v in read_rows("site_visits.csv") if v["homeowner_id"] == who.id and v["status"] == "suggested"
                     and same(v["architect"], architect)), None)
    if open_one:   # 27 December 2026: one thing at a time, and a new date for that visit is the action another_time
        return dict(error(
            f"{architect} suggested {open_one['date']} at {open_one['time']} for site visit {open_one['visit_id']}, and that waits for the "
            "homeowner's answer. " + order("Call site_visit with action another_time when they gave another date for it. Ask for their answer to "
                                           "that time when they did not.")), suggested=open_one["visit_id"])
    clash = busy_with(architect, start, end)
    if clash:   # 27 December 2026: with the nearest free times, so that only a possible time reaches the architect
        import visit_time   # here, because visit_time needs this module
        near = visit_time.nearest_free(architect, start, hours)
        todo = order("Offer the free times in nearest_free.") if near else order("Ask for another time.")
        return dict(error(f"{architect} is busy then: {clash}. " + todo), nearest_free=near)
    if checking.get():   # phase 9a (P21): no card for a visit the rules would refuse
        return checked_ok(find_architect_row(architect) or {"architect": architect})
    visits = read_rows("site_visits.csv")
    visit_id = next_id(visits, "visit_id", "V")
    hours_text = f"{hours:g}"
    visit_row = {"visit_id": visit_id, "project_id": project["project_id"],
                 "homeowner_name": project["homeowner_name"], "homeowner_id": who.id,
                 "architect": architect, "architect_id": project["architect_id"],
                 "date": date_text, "time": start.strftime("%I:%M %p"),
                 "duration_hours": hours_text, "purpose": purpose,
                 "notes": (notes or "").strip(), "status": "pending",
                 "created_at": now_text(), "replied_at": ""}
    append_row("site_visits.csv", visit_row)
    _tell("site_visit_request", visit_row)   # phase 9b-2
    return {"ok": True, "visit_id": visit_id, "status": "pending",
            "message": f"Site visit request sent to {architect} for {date_text} at "
                       f"{start.strftime('%I:%M %p')}, {hours_text} {'hour' if hours == 1 else 'hours'}. The architect will "
                       "approve it, reject it or suggest another time.",
            "note": "Site visits by your own architect are included in the project cost. There is no extra fee."}


def report_view(r: dict, visit: dict, own_architect: str) -> dict:
    """
    One visit report as the homeowner sees it in the app: report type, inspection date, work
    completed, phase, observations and notes, photos and the PDF (the app's Send Report form).
    An older data file with findings, measurements and corrections is shown as notes.
    """
    pct = (r.get("completed_work_pct") or "").strip()
    notes = r.get("observations") or " ".join(
        part for part in [r.get("findings", ""),
                          f"Measurements: {r['measurements']}." if r.get("measurements") else "",
                          f"Correction: {r['corrections']}." if r.get("corrections") else ""] if part)
    return {"report_id": r["report_id"], "report_type": r.get("report_type") or "Site Visit",
            "inspection_date": r.get("inspection_date") or visit["date"],
            "submitted_on": r["submitted_on"],
            "duration_hours": r.get("duration_hours") or visit["duration_hours"],
            "work_completed": f"{pct}% of the work is done" if pct else "not stated in the report",
            "phase": r.get("phase") or "not stated in the report",
            "observations": notes, **({"what_to_do_next": r["next_steps"]} if r.get("next_steps") else {}),
            "photos": number(r, "photos", "site_visit_reports.csv", whole=True) if (r.get("photos") or "").strip() else 0,
            "report_pdf": pdf_info(r["pdf_file"]), "sent_to": report_receivers(visit, r, own_architect)}


@activity.action("site_visit_list", kind="view")   # phase 4: logged as a view
def site_visit_list(architect: str = "") -> dict:
    """Show the signed-in homeowner's site visits and the architect's reports."""
    who, refused = signed_in_homeowner()
    if refused:
        return refused
    import new_time
    import visit_time   # here, because visit_time needs this module
    homeowner_name = who.name
    architect, problem = resolve_architect(architect)
    if problem:
        return problem
    visits = [v for v in read_rows("site_visits.csv") if v["homeowner_id"] == who.id
              and (not architect or same(v["architect"], architect))]
    # phase 5, part 2 and phase 9c (F21): a row or a file that cannot be read is never "none found"
    not_read = unreadable_note(who, ("site_visits.csv", "site_visit_reports.csv"))
    if not visits:
        if not_read:
            return {"ok": True, "visits": [], "records_not_readable": not_read}
        return {"ok": True, "visits": [], "message": f"{homeowner_name} has no site visits yet."}
    report_rows = read_rows("site_visit_reports.csv")
    reports = {r["visit_id"]: r for r in report_rows}
    projects = {p["project_id"]: p for p in read_rows("projects.csv")}
    out = []
    for v in visits:
        item = {"date": v["date"], "time": v["time"], "architect": v["architect"],
                "duration_hours": v["duration_hours"], "purpose": v["purpose"], "status": v["status"]}
        if v["status"] == "pending":   # phase 7a-1: no reply yet means waiting for the architect, nothing else
            sent = datetime.strptime(v["created_at"], "%Y-%m-%d %H:%M")
            item["requested_at"] = sent.strftime("%Y-%m-%d %I:%M %p")
            item["next_step"] = "Waiting for the architect's reply."
        elif v["status"] == "suggested":   # 27 December 2026 (visit_time.py): the date and time above are the architect's
            told = visit_time.view(v)
            item.update(visit_id=v["visit_id"], homeowner_asked_for=f"{told['asked_date']} at {told['asked_time']}", architects_note=told["note"],
                        next_step=f"{v['architect']} suggests this date and time instead. The homeowner can accept it, give another date, or "
                                  "cancel the request.")
        elif v["status"] == "approved" and (wish := new_time.of(new_time.VISIT, v["visit_id"])):   # 31 December 2026
            item["next_step"] = (f"The homeowner asked for another time, {wish['to_date']} at {wish['to_time']}, and that waits for {v['architect']}'s "
                                 "answer. " + ("The date and time above have passed." if new_time.late(wish) else "Until then the visit stays on the date and time above."))
        elif v["status"] == "cancelled":
            item["next_step"] = "The homeowner cancelled this request."
        elif v["status"] == "done":   # the day is the one on which the architect was there; the time was only the plan (30 December 2026)
            item.pop("time")
        own = projects.get(v["project_id"], {}).get("architect", "")
        r = reports.get(v["visit_id"])
        if r and (r.get("photos") or "").strip() and number(r, "photos", "site_visit_reports.csv", whole=True) is None:
            # review fix L6: a report row with a broken photo count is skipped
            item["report"] = "the report could not be read; the team was told"
        elif r:
            item["report"] = report_view(r, v, own)
        else:
            # Phase 9c (F21): a reports file that cannot be read is never "no report yet"
            item["report"] = ("the reports cannot be read right now; the team was told" if report_rows.unreadable
                              else "no report yet")
        out.append(item)
    result = {"ok": True, "visits": out,
              "note": order("Only repeat what the reports say. If something was not checked, say the "
                            "report does not mention it.")}
    if not_read:
        result["records_not_readable"] = not_read
    return result


def report_receivers(visit: dict, report: dict, own_architect: str) -> str:
    """Who got a report: the names saved with it, or the homeowner."""
    names = [n.strip() for n in (report.get("sent_to") or "").split(";") if n.strip()] or [visit["homeowner_name"]]
    roles = {visit["homeowner_name"].lower(): "homeowner", own_architect.lower(): "project architect"}
    return " and ".join(f"{n} ({roles.get(n.lower(), 'architect')})" for n in names)


# ---------- phase 7a-2: the five tools Gemini sees, and the step each action runs ----------
# Each (tool, action) is one step: a Python function above that does the work and its checks. The step's name is
# the tool name, then the action ("hiring_decide"); the activity log, the locks and the screens use it.
STEPS = {
    "find_architects_search": find_architects_search,
    "find_architects_free_times": find_architects_free_times,
    "find_architects_portfolio": find_architects_portfolio,
    "consultation_book": consultation_book,
    "consultation_list": consultation_list,
    "consultation_ask_confirmation": consultation_ask_confirmation,   # class of 24 December 2026
    "consultation_another_time": consultation_another_time,   # 31 December 2026, new_time.py
    "consultation_keep_time": consultation_keep_time,
    "hiring_send_request": hiring_send_request,
    "hiring_show_agreement": hiring_show_agreement,
    "hiring_decide": hiring_decide,
    "hiring_list": hiring_list,
    "hiring_status": hiring_status,   # 30 December 2026
    "site_visit_request": site_visit_request,
    "site_visit_list": site_visit_list,
    "site_visit_drawings": site_visit_drawings,   # 27 December 2026
    "site_visit_ask_drawing": site_visit_ask_drawing,
    "site_visit_drawing_changes": site_visit_drawing_changes,
    "site_visit_approve_drawing": site_visit_approve_drawing,
    "site_visit_accept_time": site_visit_accept_time,
    "site_visit_another_time": site_visit_another_time,
    "site_visit_cancel_request": site_visit_cancel_request,
    "site_visit_keep_time": site_visit_keep_time,
    "rules_and_fees": activity.action("rules_and_fees", kind="view")(rag.rules_and_fees),   # version 8 (rag.py)
}

# Phase 9b (S1): who the homeowner is never comes from Gemini. These inputs are not part of any tool; if a call still sends
# one, it is dropped (agent.py logs it) and the step runs as the signed-in person, never as the name or id in the call.
SESSION_INPUTS = ("homeowner_name", "homeowner_id")

# Each tool's actions: the inputs it needs and the other inputs it takes, named as Gemini sends them.
# rules_and_fees has no action ("").
ACTIONS = tool_specs.actions()   # the actions and their inputs are named in one place, tool_specs.py


def step_name(tool: str, action: str) -> str:
    return f"{tool}_{action}" if action else tool


def call_words(step: str) -> str:
    """The step as Gemini calls it: 'hiring with action decide'."""
    for tool, actions in ACTIONS.items():
        for action in actions:
            if step_name(tool, action) == step:
                return f"{tool} with action {action}" if action else tool
    return step


def _given(value) -> bool:
    return value is not None and not (isinstance(value, str) and not value.strip())


def split_call(tool: str, args: dict) -> tuple[str, str, str, dict]:
    """
    One tool call of Gemini (the tool and its inputs) as (step, action, problem, the step's inputs). problem is ""
    when the call is complete; otherwise it says what is wrong, and nothing may run. find_architects may come
    without an action: a date or a time means free_times, an architect with a kind of project means portfolio,
    nothing else means search.
    """
    args = {k: v for k, v in dict(args or {}).items() if k not in SESSION_INPUTS}   # phase 9b: identity is the login's
    actions = ACTIONS.get(tool)
    if actions is None:
        return tool, "", f"there is no tool named {tool}", args
    action, problem = "", ""
    if list(actions) != [""]:
        action = str(args.pop("action", "") or "").strip().lower()
        if not action and tool == "find_architects":
            if _given(args.get("date")) or _given(args.get("time")):
                action = "free_times"
            elif _given(args.get("architect")) and _given(args.get("project_type")):
                action = "portfolio"   # only the portfolio takes both
            elif not (_given(args.get("architect")) or _given(args.get("project_type"))):
                action = "search"
        if action not in actions:
            names = " or ".join(a for a in actions if not (tool == "find_architects" and a == "search"))
            problem = (f"{tool} has no action '{action}' (use {' or '.join(actions)})" if action
                       else f"{tool} needs the input 'action' ({names})")
            return tool, "", problem, _step_inputs(args)
    required, optional = actions[action]
    step = step_name(tool, action)
    for key in list(args):
        if key in required or key in optional:
            continue
        if not _given(args[key]):
            args.pop(key)   # an empty input of another action is the same as no input
            continue
        problem = f"{call_words(step)} has no input named '{key}'"
    for key in required:
        if not problem and not _given(args.get(key)):
            problem = f"{call_words(step)} needs the input '{key}', and it is missing"
    return step, action, problem, _step_inputs(args)


def _step_inputs(args: dict) -> dict:
    """The step functions call the date date_text ('date' is a Python type)."""
    if "date" in args:
        args["date_text"] = args.pop("date")
    if isinstance(args.get("architect"), str):
        args["architect"] = saved_spelling(args["architect"])
    return args


def find_architects(action: str = "", city: str = None, specialty: str = None, max_rate: float = None,
                    plot_size_sqft: float = None, architect: str = None, date: str = None, time: str = None,
                    project_type: str = None) -> dict:
    """Find architects: search, who is free (free_times), or one architect's portfolio."""
    return run_tool("find_architects", locals())


def consultation(action: str = "", architect: str = None, date: str = None,
                 time: str = None, message: str = None) -> dict:
    """Consultations: book one, list the signed-in homeowner's, or ask the architect to confirm that the meeting was held."""
    return run_tool("consultation", locals())


def hiring(action: str = "", architect: str = None, project_note: str = None,
           decision: str = None, project_city: str = None) -> dict:
    """Hiring: send a hire request, show the agreement, record the decision, or list the hire requests."""
    return run_tool("hiring", locals())


def site_visit(action: str = "", architect: str = None, date: str = None,
               time: str = None, duration_hours: float = None, purpose: str = None, notes: str = None,
               version: float = None, stage: float = None, changes: str = None) -> dict:
    """The running project: request a site visit, list the visits and their reports, and the architect's drawings."""
    return run_tool("site_visit", locals())


def rules_and_fees(question: str = None) -> dict:
    """Answer from the Build Smart rulebook."""
    return run_tool("rules_and_fees", locals())


# Map from the tool name Gemini uses to the Python function that runs it (phase 7a-2: five tools, plain functions
# with simple JSON inputs and results, no screen state, so an MCP server can serve them in phase 7b).
TOOLS = {
    "find_architects": find_architects,
    "consultation": consultation,
    "hiring": hiring,
    "site_visit": site_visit,
    "rules_and_fees": rules_and_fees,
}


# Build Smart saves names, cities and kinds of work in English letters. A name in Urdu
# script would match nothing, and the agent would wrongly say "no records found".
URDU_LETTERS = re.compile(r"[\u0600-\u06FF\u0750-\u077F\uFB50-\uFDFF\uFE70-\uFEFF]")
ENGLISH_ONLY = ("architect", "city", "project_city", "specialty", "project_type",
                "question")


def run_tool(name: str, args: dict) -> dict:
    """Run one of the five tools (Gemini's inputs) safely. A crash becomes an error message, never a stopped chat."""
    if name not in ACTIONS:
        return error(f"Unknown tool: {name}")
    step, _, problem, inputs = split_call(name, {k: v for k, v in (args or {}).items() if v is not None})
    if problem:
        return error(problem)
    return run_step(step, inputs)


def decision_problem(shown: dict) -> tuple[dict | None, str]:
    """
    For the Accept and Reject buttons: (the record, why it cannot be decided now or ""), from the records alone. The person
    comes from the login, the record from agreements.csv, read now. shown is the agreement as the chat showed it: it only
    says which record to read and is compared with it. "none": this person has no such agreement; "accepted" or
    "rejected": decided already; "read_again": changed since then, or a newer one from this architect waits.
    """
    who, refused = signed_in_homeowner()
    record = None if refused else next((r for r in read_rows("agreements.csv") if r["homeowner_id"] == who.id
                                        and r["agreement_id"] == shown.get("agreement_id")), None)
    if record is None:
        return None, "none"
    if record["status"] in ("accepted", "rejected"):
        return record, record["status"]
    waiting = open_agreement(record["architect"])
    same_terms = (shown.get("final_cost_pkr") is not None and record["timeline"] == shown.get("timeline")
                  and number(record, "final_cost_pkr", "agreements.csv", whole=True) == shown["final_cost_pkr"])
    if not same_terms or not waiting or waiting["agreement_id"] != record["agreement_id"]:
        return record, "read_again"
    return record, ""


def check_step(name: str, args: dict) -> dict:
    """
    Phase 9a (P21): run every check of a writing step WITHOUT writing: {"ok": True, "checked": True, ...} when the step
    would be accepted now, or the step's own refusal (the reason and the next step). The Yes card is shown only after
    this passes; at Yes the step runs all its checks again.
    """
    token = checking.set(True)
    try:
        return run_step(name, args)
    finally:
        checking.reset(token)


def run_step(name: str, args: dict) -> dict:
    """Run one step (the inputs as the step function takes them) safely."""
    func = STEPS.get(name)
    if not func:
        return error(f"Unknown tool: {name}")
    for field in ENGLISH_ONLY:
        value = str((args or {}).get(field) or "")
        if URDU_LETTERS.search(value):
            return error(f"Tool inputs must be in English letters, but {field} '{value}' is in Urdu script. "
                         + order("Write it in English letters, the way Build Smart saves it "
                                 f"(for example عمر فاروق is Umar Farooq), and call {call_words(name)} again."))
    try:
        return func(**(args or {}))
    except TypeError as e:
        error_path.record("bad_tool_call", f"{name}: {e}", "The tool did not run; Gemini was told why.",
                          saved=False, details=error_path.details_of(e))
        return error(f"Wrong inputs for {name}: {error_path.short(e)}")
    except Exception as e:  # e.g. a CSV file is open in Excel and locked
        error_path.record("tool_failed", f"{name}: {e}",
                          "The tool gave an error message instead of stopping the chat.",
                          details=error_path.details_of(e))
        return error(f"The tool {name} failed: {error_path.short(e)}")
