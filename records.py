# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Phase 5, part 2: reading the CSV files after a person edited them by hand (in Excel or a text editor).

In the 4 December demo the instructor deleted a line in data/consultations.csv. Before this file, every tool
read the raw text: Excel's BOM renamed the first column and every tool stopped, a broken date stopped the
app's start and the architect side, "16/12/2026" or "4:00 PM" never matched a slot, and "Pending" was not
pending. Now every CSV file the agent reads goes through read(), in memory only (reading never writes):

  - Excel's BOM and Windows line endings, extra spaces, other letter case in headers, statuses and names
  - dates (2026-12-16, 16/12/2026, 12/16/2026, 16-Dec-2026, 16 December 2026, with a 00:00 time) become
    2026-12-16; a date whose day and month could be swapped (05/12/2026) is unclear, so it is never guessed
  - times (4:00 PM, 4 PM, 16:00, 16:00:00) become 04:00 PM; date-times become 2026-12-16 16:00
  - an architect's name becomes the name as saved in architects.csv ("ahmed mehmood" is Ahmed Mehmood)

Part 2b: a date that could be read two ways is read one way only when the column's other real dates show the order
(20/10/2026: day first), or else when only one reading is within 90 days of the story's date (tools.reading_day: the
demo story's day in data/.demo_day, or the program's date; part 3: never a session's demo date); each reading
is listed and recorded once in the activity log (tools.read_rows), never guessed silently. Otherwise it stays unclear,
and such a row holds both possible days (tools.unclear_holds, tools.visit_overlap). A missing data file reads like a
0-byte one (unclear: it frees nothing) and is listed; an "only one" check refuses its write while its file cannot
be read (Rows.unreadable, tools.unreadable_records).

A row that cannot be read (a needed cell is blank or broken, the row has more cells than the header, it names an
architect who is not on Build Smart, or a homeowner who is not the one of the record it belongs to) is left out of
the tools' logic, kept in the file exactly as it was (write_text puts it back in its place), and listed in the
admin panel (problems()) with the file, the row number as Excel shows it, the column and what the app does.
Its readable cells are kept too (Skipped.values), so the safe side can use them: an unclear consultation never
frees a slot (tools.slot_rows). A broken number or a broken time stamp keeps the row and is listed: the tools
skip that one value (tools.number, review fix L6). Two rows with the same ID are both read, and listed.
"""
import csv
import hashlib
import io
import os
import re
import time
from datetime import date
from pathlib import Path

import error_path

LIVE = ("pending", "accepted", "held")    # a consultation with one of these holds its slot
MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
          "november", "december"]
DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
TITLE_WORDS = {"ar", "arch", "architect", "dr", "engr", "prof", "mr", "ms", "sir"}   # no part of a name when names are compared
NOT_NAMES = {"", "unknown", "user", "customer", "homeowner", "client", "n/a", "none", "test"}

# What each column holds. Needed kinds (id, name, owner, architect, date, time, stamp, status, days) make the row
# unreadable when the cell is blank or broken; soft kinds (ending in ?, number, whole, choice) keep the row.
#   id        the record's ID (blank: unreadable; the same ID twice: both kept, both listed)
#   name      the architect's own name in architects.csv (the key of that file)
#   owner     a homeowner's name (blank or "unknown": unreadable)
#   architect an architect on Build Smart, written as saved in architects.csv
#   status    one of the listed words; choice: one of the listed words, else the safe value (and listed)
#   number    a number (blank or broken: listed, the tools skip it); number?: blank is fine
#   ref       phase 9b: an account's ID (homeowner_id, architect_id) in a record: blank is unreadable, the same value on many
#             rows is fine. A row is matched to its person by this ID, never by the name (S1).
_OWN = "homeowner_name"
_HID = "homeowner_id"
_AID = "architect_id"
SCHEMAS = {
    "architects.csv": {
        "architect": "name", "title": "", "city": "", "specialty": "", "work_types": "", "years_experience": "",
        "rating": "", "reviews": "", "rate_pkr_per_sqft": "number", "rate_source": "",
        "available_for_projects": ("choice", ("yes", "no"), "no"), "portfolio_projects": "whole", "portfolio_file": "",
        _AID: ""},
    "consultation_slots.csv": {
        "architect": "architect", "date": "date", "time": "time", "status": ("choice", ("free", "booked"), "booked")},
    "consultations.csv": {
        "consultation_id": "id", _OWN: "owner", _HID: "ref", "architect": "architect", _AID: "ref", "date": "date", "time": "time",
        "status": ("status", ("pending", "accepted", "rejected", "held")), "message": "", "created_at": "stamp?"},
    "hire_requests.csv": {
        "request_id": "id", _OWN: "owner", _HID: "ref", "architect": "architect", _AID: "ref", "project_note": "",
        "project_city": "",   # phase 9b-2: the city of the project, asked when the hire request is made
        "status": ("status", ("pending", "accepted", "rejected")), "created_at": "stamp?",
        "meeting_confirmation_id": ""},   # phase 9a: the architect's confirmation the request stands on
    "agreements.csv": {
        "agreement_id": "id", _OWN: "owner", _HID: "ref", "architect": "architect", _AID: "ref", "hire_request_id": "",
        "project_title": "",
        "final_cost_pkr": "whole", "timeline": "", "note": "", "pdf_file": "",
        "status": ("status", ("sent", "accepted", "rejected")), "sent_at": "stamp?", "delivered_at": "stamp?",
        "decided_at": "stamp?"},
    "projects.csv": {
        "project_id": "id", "agreement_id": "", _OWN: "owner", _HID: "ref", "architect": "architect", _AID: "ref", "title": "",
        "final_cost_pkr": "whole", "status": ("status", ("active", "complete", "completed")), "started_on": "date?",
        "city": ""},
    "site_visits.csv": {
        "visit_id": "id", "project_id": "", _OWN: "owner", _HID: "ref", "architect": "architect", _AID: "ref", "date": "date",
        "time": "time",
        "duration_hours": "number", "purpose": "", "notes": "",
        "status": ("status", ("pending", "approved", "rejected", "done", "suggested", "cancelled")), "created_at": "stamp",
        "replied_at": "stamp?"},
    # 27 December 2026 (visit_time.py): every new time of a visit, who gave it, when and with which words
    "visit_changes.csv": {
        "change_id": "id", "visit_id": "", _OWN: "owner", _HID: "ref", "architect": "architect", _AID: "ref",
        "by": ("status", ("architect", "homeowner")), "from_date": "date?", "from_time": "time?", "to_date": "date?", "to_time": "time?",
        "note": "", "at": "stamp"},
    # 31 December 2026 (new_time.py): another time for a meeting or a visit, asked by the homeowner, and what came of it
    "time_changes.csv": {
        "change_id": "id", "kind": ("status", ("consultation", "site_visit")), "item_id": "", _OWN: "owner", _HID: "ref", "architect": "architect",
        _AID: "ref", "from_date": "date", "from_time": "time", "to_date": "date", "to_time": "time", "hours": "number?",
        "status": ("status", ("open", "moved", "accepted", "kept", "replaced", "withdrawn")), "asked_at": "stamp", "answered_at": "stamp?"},
    "site_visit_reports.csv": {
        "report_id": "id", "visit_id": "", "project_id": "", _HID: "ref", "architect": "architect", _AID: "ref",
        "submitted_on": "date?",
        "report_type": "", "inspection_date": "date?", "duration_hours": "number?", "completed_work_pct": "whole?",
        "phase": "", "observations": "", "photos": "whole?", "photo_files": "", "pdf_file": "", "sent_to": "",
        "next_steps": ""},   # 30 December 2026: what to do next, in the architect's words. An older file has none
    # Phase 9a: the architect's confirmation that a consultation meeting was held (the only thing that opens hiring).
    # consultation_id links to consultations.csv, which keeps its own status ("accepted"); the code never writes "held".
    "meeting_confirmations.csv": {
        "confirmation_id": "id", "consultation_id": "", _OWN: "owner", _HID: "ref", "architect": "architect", _AID: "ref",
        "meeting_date": "date", "meeting_time": "time", "confirmed_by": "", "confirmed_at": "stamp?", "via": ""},
    "notifications.csv": {
        "notification_id": "id", "to_role": "", "to_name": "", "to_id": "", "message": "", "created_at": "stamp?",
        # phase 9b-2: what happened (event and its values), "new" or "done", who acted, and when it was read / toasted
        "event": "", "params": "", "direction": "", "from_id": "", "seen_at": "stamp?", "toasted_at": "stamp?"},
    "decisions.csv": {
        "decision_id": "id", "kind": "", "item_id": "", "architect": "", _AID: "", "decision": "", "via": "", "reason": "",
        "decided_at": "stamp?"},
    # 27 December 2026 (drawings.py): the drawings the architect of a project sends, every version, and the requests for one
    "drawings.csv": {
        "drawing_id": "id", "project_id": "", _OWN: "owner", _HID: "ref", "architect": "architect", _AID: "ref",
        "stage": ("status", ("1", "2", "3", "4")), "version": "whole", "title": "", "note": "", "pdf_file": "", "pages": "whole?",
        "status": ("status", ("waiting", "changes", "approved")), "sent_at": "stamp", "opened_at": "stamp?", "decided_at": "stamp?",
        "changes": "", "answers": ""},
    "drawing_requests.csv": {
        "request_id": "id", "project_id": "", _OWN: "owner", _HID: "ref", "architect": "architect", _AID: "ref",
        "stage": ("status", ("1", "2", "3", "4")), "words": "", "status": ("status", ("open", "closed")), "day": "date?",
        "sent_at": "stamp", "answered_at": "stamp?", "closed_at": "stamp?"},
    "portfolios.csv": {
        "architect": "architect", "project": "", "type": "", "city": "", "year": "", "size": "", "stage": ""},
    "working_hours.csv": {
        "architect": "architect", "days": "days", "start": "time", "end": "time", "break": "time?"},
}
# A homeowner who does not exist: the row's homeowner is not the one of the record it belongs to.
LINKS = {"agreements.csv": ("hire_request_id", "hire_requests.csv", "request_id"),
         "meeting_confirmations.csv": ("consultation_id", "consultations.csv", "consultation_id"),
         "projects.csv": ("agreement_id", "agreements.csv", "agreement_id"),
         "site_visits.csv": ("project_id", "projects.csv", "project_id"),
         "visit_changes.csv": ("visit_id", "site_visits.csv", "visit_id"),
         "drawings.csv": ("project_id", "projects.csv", "project_id"),
         "drawing_requests.csv": ("project_id", "projects.csv", "project_id")}
FILES = list(SCHEMAS)   # every file the agent reads, in the order the admin panel lists them
# The safe side, said once per kind of column (the admin panel's "What the app does").
SKIP_ACTION = {
    "consultations.csv": "Left out of the chat and the architect side. It never frees a slot it could hold.",
    "consultation_slots.csv": "This slot is never offered.",
    "site_visits.csv": "Left out of the chat and the architect side.",
    "working_hours.csv": "No new free slots are made for this architect from guessed hours; the old ones stay.",
}
# Part 2b: what the app does while a whole file is missing or 0 bytes (a header-only file is a valid empty file).
FILE_GONE_ACTION = {
    "consultations.csv": "No booked slot is freed, and no booking is taken until it is back (a booking could repeat an "
                         "open request).",
    "consultation_slots.csv": "Made again at the next read, from the working hours and consultations.csv (a slot repair "
                              "in the activity log).",
    "hire_requests.csv": "No new hire request is taken until it is back (one could repeat an open request).",
    "meeting_confirmations.csv": "Hiring stays locked for everyone until it is back: no meeting counts as held without "
                                 "it. The next start makes it again, empty (a meeting must be confirmed again by its architect).",
    "agreements.csv": "No new agreement is sent until it is back (one could be a second agreement for the same hire "
                      "request).",
    "projects.csv": "No agreement can be accepted until it is back. While site_visits.csv cannot be read either, no "
                    "architect is offered a consultation.",
    "site_visits.csv": "The project architects get no consultation and no new site visit until it is back.",
    "site_visit_reports.csv": "No new report is sent until it is back (one could be a second report for the same visit).",
    "visit_changes.csv": "Nobody can suggest another time for a site visit until it is back. The next start makes it again, empty.",
    "time_changes.csv": "Nobody can ask for another time until it is back; every meeting and visit keeps the time it has. The next start makes it again, empty.",
    "drawings.csv": "No drawing is shown, sent or decided until it is back. The next start makes it again, empty.",
    "drawing_requests.csv": "Nobody can ask for a drawing until it is back. The next start makes it again, empty.",
    "working_hours.csv": "No new free slots are made from guessed hours; the slots already made stay.",
    "architects.csv": "No architect is found or booked, and the slot calendar is left as it is, until it is back. Copy it "
                      "from demo_data/ (or use Reset demo data).",
    "portfolios.csv": "Portfolios show no projects until it is back. Copy it from demo_data/.",
    "notifications.csv": "The next notification writes it again.",
    "decisions.csv": "The next decision writes it again.",
}
YOUNGER = {("site_visit_reports.csv", "next_steps")}   # a column that is newer than the files on a computer: blank there, and no problem to list
EITHER_WAY = "the day and the month could be either way round"
NEAR_DAYS = 90   # part 2b: a date that could be read two ways takes the one reading within 90 days of the story's date


def app_day() -> date:
    """The day the 90-day rule reads by. Part 3: tools sets this to tools.reading_day (the demo story's day, or the
    program's date), never a session's demo date, so every session reads a cell the same way."""
    return date.today()


class Row(dict):
    """One readable row. line: its place among the file's rows (0 is the first row under the header)."""
    __slots__ = ("line",)

    def __init__(self, values=(), line=None):
        super().__init__(values)
        self.line = line


class Skipped:
    """A row that could not be read: its raw cells (kept in the file as they are) and the cells it could read."""

    def __init__(self, line, cells, header, values, reasons):
        self.line, self.cells, self.header, self.values, self.reasons = line, cells, header, values, reasons

    def raw(self) -> dict:
        return {name: self.cells[n] if n < len(self.cells) else "" for n, name in enumerate(self.header)}


class Rows(list):
    """
    The readable rows of a file. skipped: the rows that could not be read. unclear: the file itself could not be
    read (0 bytes, or missing: part 2b), so nothing in it may free a slot. unreadable: unclear, or a needed column
    is missing, so an "only one" check cannot be made on it and its write is refused (part 2b). readings: the dates
    that could be read two ways and were read one way, (Excel row, column, cell, value, why).
    """

    def __init__(self, rows=(), skipped=(), columns=(), unclear=False, missing=False, header_broken=False,
                 readings=()):
        super().__init__(rows)
        self.skipped, self.columns, self.unclear = list(skipped), list(columns), unclear
        self.missing, self.unreadable, self.readings = missing, unclear or header_broken, list(readings)


class _Table:
    """One parse of a file, kept while the file (and the files it is checked against) stay the same."""

    def __init__(self):
        self.rows, self.skipped, self.columns, self.header, self.problems = [], [], [], [], []
        self.unclear = False      # an empty file: not even a header
        self.header_broken = False   # a needed column is missing: every row is skipped
        self.plain = True         # the header is exactly the columns, with no BOM: a new row can simply be added
        self.readings = []        # part 2b: (Excel row, column, cell, value, why) of each date read one of two ways


# ---------- cells ----------
def _words(text: str) -> str:
    return " ".join(str(text or "").split())


def _name_words(name: str) -> list[str]:
    return [w for w in re.findall(r"[a-z]+", (name or "").lower()) if w not in TITLE_WORDS]


def _column_name(text: str) -> str:
    return re.sub(r"[\s\-]+", "_", _words(text).lower())


def _month(word: str):
    word = word.lower().rstrip(".")
    for n, full in enumerate(MONTHS, 1):
        if len(word) >= 3 and (full.startswith(word) or (word == "sept" and n == 9)):
            return n
    return None


def _year(text: str) -> int:
    return int(text) + 2000 if len(text) == 2 else int(text)


def parse_date(text: str, order: str = ""):
    """
    (the date as 2026-12-16, '') or (None, why). Day first or month first only when it cannot be the other, or when
    order ('day' or 'month') says which comes first (part 2b: from the column, or the 90-day rule; see _resolve).
    """
    t = _words(text).lower().replace(",", " ")
    t = " ".join(t.split())
    if not t:
        return None, "blank"
    m = re.fullmatch(r"(.+?)[ t](\d{1,2}):(\d{2})(?::(\d{2}))?(?: ?(am|pm))?", t)
    if m:   # Excel can save a date with a time of day: only midnight is still just a date
        hour = int(m[2]) % 12 + (12 if m[5] == "pm" else 0) if m[5] else int(m[2])   # phase 9c (F24): 12 PM is noon
        if hour or int(m[3]) or int(m[4] or 0):
            return None, "a date with a time of day"
        t = m[1]
    try:
        if m := re.fullmatch(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", t):
            return date(int(m[1]), int(m[2]), int(m[3])).isoformat(), ""
        if m := re.fullmatch(r"(\d{1,2})[-/.](\d{1,2})[-/.](\d{4}|\d{2})", t):
            a, b, year = int(m[1]), int(m[2]), _year(m[3])
            if a <= 12 and b <= 12 and a != b and order not in ("day", "month"):
                return None, EITHER_WAY
            if a <= 12 and b <= 12 and a != b:
                day, month = (a, b) if order == "day" else (b, a)
            else:
                day, month = (a, b) if a > 12 or a == b else (b, a)
            return date(year, month, day).isoformat(), ""
        if m := re.fullmatch(r"(\d{1,2})(?:st|nd|rd|th)?[- ]([a-z.]+)[- ](\d{4}|\d{2})", t):
            month = _month(m[2])
            if month:
                return date(_year(m[3]), month, int(m[1])).isoformat(), ""
        if m := re.fullmatch(r"([a-z.]+)[- ](\d{1,2})(?:st|nd|rd|th)?[- ](\d{4}|\d{2})", t):
            month = _month(m[1])
            if month:
                return date(_year(m[3]), month, int(m[2])).isoformat(), ""
    except ValueError:
        return None, "not a real date"
    return None, "not a date"


def parse_time(text: str):
    """(the time as 04:00 PM, '') or (None, why)."""
    t = _words(text).lower().replace(".", "")
    if not t:
        return None, "blank"
    m = re.fullmatch(r"(\d{1,2})(?::(\d{2}))?(?::(\d{2}))? ?(am|pm)?", t)
    if not m or (m[2] is None and m[4] is None) or int(m[3] or 0):
        return None, "not a time"
    hour, minute = int(m[1]), int(m[2] or 0)
    if minute > 59 or (m[4] and not 1 <= hour <= 12) or (not m[4] and hour > 23):
        return None, "not a real time"
    if m[4]:
        hour = hour % 12 + (12 if m[4] == "pm" else 0)
    return f"{hour % 12 or 12:02d}:{minute:02d} {'AM' if hour < 12 else 'PM'}", ""


def parse_stamp(text: str, order: str = ""):
    """(the date and time as 2026-12-16 16:00, '') or (None, why)."""
    t = re.sub(r"(\d)[Tt](\d)", r"\1 \2", _words(text))   # 2026-11-24T15:00, as some programs save it
    m = re.fullmatch(r"(.+?) (\d{1,2}:\d{2}(?::\d{2})?(?: ?[AaPp][Mm])?)", t)
    day, why = parse_date(m[1] if m else t, order)
    if not day:
        return None, why
    if not m:
        return f"{day} 00:00", ""
    at, why = parse_time(m[2])
    if not at:
        return None, why
    hour, minute = int(at[:2]) % 12 + (12 if at.endswith("PM") else 0), at[3:5]
    return f"{day} {hour:02d}:{minute}", ""


_NUMERIC_DATE = re.compile(r"\s*(\d{1,2})[-/.](\d{1,2})[-/.](\d{4}|\d{2})\b")


def _order_clue(cells) -> str:
    """
    Part 2b: 'day' or 'month' when the dates of a column that can only be read one way (20/10/2026: day first;
    10/20/2026: month first) all put the same one first; '' when none can, or when they disagree (no clue).
    Only a real date counts: 31-02-2026 is no clue.
    """
    seen = set()
    for cell in cells:
        m = _NUMERIC_DATE.match(cell or "")
        if not m:
            continue
        a, b, year = int(m[1]), int(m[2]), _year(m[3])
        order = "day" if a > 12 >= b else "month" if b > 12 >= a else ""
        try:
            if order:
                date(year, b, a) if order == "day" else date(year, a, b)
                seen.add(order)
        except ValueError:
            pass
    return seen.pop() if len(seen) == 1 else ""


def _resolve(kind, raw: str, clue: str):
    """
    Part 2b: a date that could be read two ways (05/12/2026). (value, why) with the order the column's other dates
    give, else the only reading within NEAR_DAYS days of the story's date (app_day); (None, '') when it stays unclear.
    """
    parse = parse_stamp if _base(kind) == "stamp" else parse_date
    if clue:
        value, _ = parse(raw, clue)
        if value:
            return value, f"the other dates in this column put the {clue} first"
    readings = [value for value, _ in (parse(raw, order) for order in ("day", "month")) if value]
    day = app_day()
    near = [v for v in readings if abs((date.fromisoformat(v[:10]) - day).days) <= NEAR_DAYS]
    if len(near) == 1:
        return near[0], f"the only reading within {NEAR_DAYS} days of the story's date ({day:%d %b %Y})"
    return None, ""


def possible_dates(skipped, column: str = "date") -> list[str]:
    """
    Part 2b: the dates a row that could not be read may be on: its date, or both readings of a date that could be
    read two ways. [] when the date cannot be read at all (such a row is only listed: it holds no other day).
    """
    value = skipped.values.get(column)
    if value:
        return [value]
    raw = skipped.raw().get(column, "")
    return sorted({d for d in (parse_date(raw, order)[0] for order in ("day", "month")) if d})


def _base(kind) -> str:
    return kind[:-1] if isinstance(kind, str) and kind.endswith("?") else (kind if isinstance(kind, str) else "")


def _number_ok(text: str, whole: bool) -> bool:
    try:
        value = float(text.replace(",", ""))
    except ValueError:
        return False
    return value == value and value not in (float("inf"), float("-inf")) and (not whole or value == int(value))


def _days(text: str):
    found = []
    for word in re.split(r"[\s,;/]+", _words(text)):
        if not word:
            continue
        day = next((d for d in DAYS if word.lower()[:3] == d.lower()), None)
        if not day:
            return None, f"'{word}' is not a day"
        found.append(day)
    return (" ".join(found), "") if found else (None, "blank")


# ---------- reading ----------
_cache = {}   # (folder, file) -> (fingerprint of the file and the files it is checked against, _Table)


def _bytes(folder: Path, name: str):
    try:
        return (Path(folder) / name).read_bytes()
    except FileNotFoundError:
        return None


def _decode(data: bytes):
    """(text, problem): UTF-8 with or without Excel's BOM; an older Excel 'CSV' file is in Windows-1252."""
    try:
        return data.decode("utf-8-sig"), ""
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace"), "saved in another character set (not UTF-8): read anyway"


def _deps(name: str) -> list[str]:
    schema = SCHEMAS.get(name, {})
    deps = []
    if any(kind == "architect" for kind in schema.values()):
        deps.append("architects.csv")
    if name in LINKS:
        deps.append(LINKS[name][1])
    return deps


def _signature(folder: Path, name: str, data: bytes) -> tuple:
    parts = [hashlib.sha1(data, usedforsecurity=False).hexdigest()]   # only: did the file change?
    for dep in _deps(name):
        dep_data = _bytes(folder, dep)
        parts.append(_signature(folder, dep, dep_data) if dep_data is not None else ("missing",))
    return tuple(parts)


SETTLED_SECONDS = 2   # a file changed less than this long ago is always compared byte by byte


def _all_deps(name: str) -> list[str]:
    found = [name]
    for dep in _deps(name):
        found += [d for d in _all_deps(dep) if d not in found]
    return found


def _stats(folder: Path, name: str):
    """(size, file ID, change time) of the file and of every file it is checked against; None if one is missing."""
    try:
        return tuple((s.st_size, s.st_ino, s.st_mtime_ns) for s in (os.stat(folder / n) for n in _all_deps(name)))
    except FileNotFoundError:
        return None


def table(folder, name: str):
    """The parse of folder/name, or None when the file does not exist. Kept while nothing it depends on changes."""
    folder = Path(folder)
    # Part 2b: the story's date (app_day) is part of the key, because a date that could be read two ways is read by it.
    key = (str(folder.resolve()), name, app_day().isoformat())
    kept = _cache.get(key)
    stats = _stats(folder, name)
    # The fast path (like git's): the same size, file ID and change time for every file, and none changed in the
    # last seconds (a clock tick can hide a quick second write), so the bytes need not be read again.
    if kept and stats and kept[2] == stats and all(time.time_ns() - s[2] > SETTLED_SECONDS * 1e9 for s in stats):
        return kept[1]
    data = _bytes(folder, name)
    if data is None:
        return None
    signature = _signature(folder, name, data)
    if kept and kept[0] == signature:
        _cache[key] = (signature, kept[1], stats)
        return kept[1]
    parsed = _parse(folder, name, data)
    _cache[key] = (signature, parsed, stats)
    return parsed


def read(folder, name: str) -> Rows:
    """
    The readable rows of folder/name, each a fresh copy the caller may change. Part 2b: a data file that is missing
    reads like a 0-byte one (unclear: nothing in it frees anything) and is listed; FileNotFoundError only for a file
    the app does not know.
    """
    parsed = table(folder, name)
    if parsed is None:
        if name not in SCHEMAS:
            raise FileNotFoundError(str(Path(folder) / name))
        return Rows([], [], list(SCHEMAS[name]), unclear=True, missing=True)
    return Rows([Row(r, r.line) for r in parsed.rows], parsed.skipped, parsed.columns, parsed.unclear,
                header_broken=parsed.header_broken, readings=parsed.readings)


def _architects(folder: Path):
    """{words of the name: the name as saved} from architects.csv, or None when it cannot be read."""
    parsed = table(folder, "architects.csv")
    if parsed is None or parsed.unclear:
        return None
    found = {}
    for r in parsed.rows:
        found.setdefault(tuple(_name_words(r["architect"])), r["architect"])
    return found


def _problem(t: _Table, row, column, value, problem, action):
    t.problems.append({"row": row, "column": column, "value": str(value)[:60], "problem": problem, "action": action})


def _parse(folder: Path, name: str, data: bytes) -> _Table:
    t = _Table()
    schema = SCHEMAS.get(name, {})
    text, charset = _decode(data)
    if charset:
        _problem(t, None, "", "", charset, "Read as it is. The next save writes the file in UTF-8.")
        t.plain = False
    lines = list(csv.reader(io.StringIO(text, newline="")))
    lines = [cells for cells in lines if cells]              # a fully empty line is no row at all
    if not lines:
        t.unclear, t.plain, t.columns = True, False, list(schema)
        _problem(t, None, "", "", "The file is empty (0 bytes): not even the header row.",
                 FILE_GONE_ACTION.get(name, "Nothing in it frees a slot. The next save writes the header again."))
        return t
    raw_header = lines[0]
    header = [_column_name(h) if _column_name(h) in schema else _words(h) for h in raw_header]
    t.header = header
    # Part 2b: a file in another character set is never "plain" (the next save writes it whole, in UTF-8). This line
    # used to set plain again, so a booking added a UTF-8 row to a cp1252 file and the next read crashed.
    t.plain = (not charset and data[:3] != b"\xef\xbb\xbf" and raw_header == header
               and all(c in header for c in schema))
    for column in schema:
        if column not in header and (name, column) not in YOUNGER:
            needed = _needed(schema[column])
            t.header_broken = t.header_broken or needed
            _problem(t, 1, column, "", f"The column {column} is missing.",
                     "Every row is left out, on the safe side." if needed else "Read as blank in every row.")
    extra = [h for h in header if h and h not in schema]
    if schema and extra:
        _problem(t, 1, ", ".join(extra), "", "A column the app does not use.", "Kept as it is when the file is saved.")
    t.columns = header + [c for c in schema if c not in header]
    architects = _architects(folder) if name != "architects.csv" and "architect" in schema.values() else None
    links = _link_owners(folder, name)
    # Part 2b: the day and month order each date column's own dates give, for a date that could be read two ways.
    clues = {column: _order_clue(cells[n] for cells in lines[1:] if n < len(cells))
             for n, column in enumerate(header) if _base(schema.get(column, "")) in ("date", "stamp")}
    for line, cells in enumerate(lines[1:]):
        _read_row(t, name, schema, header, line, cells, architects, links, clues)
    _flag_duplicates(t, name, schema)
    return t


def _needed(kind) -> bool:
    if isinstance(kind, tuple):
        return kind[0] == "status"
    return kind in ("id", "name", "ref", "owner", "architect", "date", "time", "stamp", "days")


def _link_owners(folder: Path, name: str):
    """{linked ID: its homeowner} from the record this file's rows belong to, or None."""
    if name not in LINKS:
        return None
    _, other, other_key = LINKS[name]
    parsed = table(folder, other)
    if parsed is None:
        return None
    owners = {}
    for r in parsed.rows:
        owners.setdefault(r.get(other_key, ""), set()).add(_words(r.get(_OWN, "")).lower())
    return owners


def _read_row(t: _Table, name, schema, header, line, cells, architects, links, clues):
    excel_row = line + 2
    reasons, values = [], {}
    extra_cells = [c for c in cells[len(header):] if c.strip()]
    if extra_cells:
        reasons.append(("", f"{len(cells) - len(header)} more cells than columns (a comma inside a cell?)"))
    if not any(c.strip() for c in cells):
        reasons.append(("", "an empty row"))
    row = Row({}, line)
    for n, column in enumerate(header):
        raw = cells[n] if n < len(cells) else ""
        kind = schema.get(column, "")
        value, why, soft = _cell(kind, raw, architects)
        if why == EITHER_WAY:   # part 2b: read one way only with a clue or the 90-day rule, never silently
            read_as, how = _resolve(kind, raw.strip(), clues.get(column, ""))
            if read_as:
                value, why, soft = read_as, "", True
                t.readings.append((excel_row, column, _words(raw), read_as, how))
                t.problems.append({"row": excel_row, "column": column, "value": _words(raw)[:60],
                                   "problem": f"'{_words(raw)}' could be read two ways: read as {_pretty(read_as)}, "
                                              f"because {how}.",
                                   "action": "Read this way, and recorded once in the activity log (a system repair). "
                                             f"To be sure, write it as {read_as[:10]}."})
        values[column] = value
        if why and soft:
            t.problems.append({"row": excel_row, "column": column, "value": str(raw)[:60], "problem": why,
                               "action": _soft_action(name, column, kind)})
        elif why:
            reasons.append((column, why if not raw.strip() or why == "blank" else f"'{_words(raw)[:40]}': {why}"))
        row[column] = value if value is not None else _words(raw)
    for column in schema:
        if column not in header:
            row[column] = ""
            values[column] = None
            if _needed(schema[column]):
                reasons.append((column, "the column is missing"))
    if links is not None and not reasons:
        link_column = LINKS[name][0]
        owners = links.get(row.get(link_column, ""))
        if owners and len(owners) == 1 and _words(row.get(_OWN, "")).lower() not in owners:
            reasons.append((_OWN, f"'{row.get(_OWN, '')}' is not the homeowner of {row.get(link_column)}"))
    if reasons:   # the row stays in the file exactly as it is (csv_text puts it back)
        skipped = Skipped(line, cells, header, values, reasons)
        t.skipped.append(skipped)
        action = _skip_action(name, skipped)
        for column, why in reasons:
            t.problems.append({"row": excel_row, "column": column, "value": "", "problem": why, "action": action})
        error_path_once(name, excel_row, "; ".join(f"{c} {w}".strip() for c, w in reasons))
        return
    t.rows.append(row)


def _pretty(value: str) -> str:
    """'2026-12-05' -> '5 December 2026' (a time stays after it)."""
    day = date.fromisoformat(value[:10])
    return f"{day.day} {MONTHS[day.month - 1].capitalize()} {day.year}" + value[10:]


def _skip_action(name: str, s: Skipped) -> str:
    """Part 2b: what the app does with this row that could not be read (the admin panel's "What the app does")."""
    base = SKIP_ACTION.get(name, "Left out of the chat and the architect side. Kept in the file as it is.")
    if name not in ("consultations.csv", "consultation_slots.csv", "site_visits.csv"):
        return base
    dates = " or ".join(possible_dates(s))
    architect, at, status = s.values.get("architect"), s.values.get("time"), s.values.get("status")
    if name == "site_visits.csv":
        if status not in (None, "pending", "approved", "suggested"):
            return f"{base} It blocks no time (its status is {status})."
        if not architect or not dates:
            return f"{base} Its date or architect cannot be read, so it blocks no time: it is only listed here."
        if at:
            return f"{base} It keeps {architect} busy at {at} on {dates} until the row is fixed."
        return f"{base} Its time cannot be read, so it keeps {architect}'s whole day busy on {dates} until the row is fixed."
    if name == "consultations.csv" and status not in (None,) + LIVE:
        return base
    if not dates:
        return f"{base} Its date cannot be read, so it holds no other day: it is only listed here."
    who = architect or "any architect (the name cannot be read)"
    return (f"{base} No free slot is made or offered for {who} at {at or 'any time'} on {dates} until the row "
            "is fixed.")


def _soft_action(name, column, kind) -> str:
    if name == "site_visits.csv" and column == "duration_hours":
        return "Counted as 3 hours busy in the clash check; the visit cannot be approved until it is fixed."
    if isinstance(kind, tuple) and kind[0] == "choice":
        return f"Read as '{kind[2]}', the safe side."
    if kind in ("number", "whole", "number?", "whole?"):
        return "The tools leave out what needs this number (review fix L6)."
    return "The row is read; this value is shown as it is."


def _cell(kind, raw: str, architects):
    """(value, why, soft): the value as the app uses it (None when unclear), why it is unclear, and whether
    the row can still be read."""
    text = raw.strip()
    optional = isinstance(kind, str) and kind.endswith("?")
    base = kind[:-1] if optional else kind
    if isinstance(kind, tuple):
        word = _column_name(text).lower()
        if word in kind[1]:
            return word, "", True
        if kind[0] == "choice":
            return kind[2], f"'{text[:40]}' is not one of: {', '.join(kind[1])}", True
        return None, f"not one of: {', '.join(kind[1])}" if text else "blank", False
    if base in ("", "text"):
        return raw.strip(), "", True
    if optional and not text:
        return "", "", True
    if base in ("number", "whole"):
        if _number_ok(text, base == "whole"):
            return text, "", True
        return text, f"'{text[:40]}' is not a {'whole ' if base == 'whole' else ''}number" if text else "blank", True
    if base == "date":
        value, why = parse_date(text)
        return (value, "", True) if value else (text if optional else None, why, optional)
    if base == "time":
        value, why = parse_time(text)
        return (value, "", True) if value else (text if optional else None, why, optional)
    if base == "stamp":
        value, why = parse_stamp(text)
        return (value, "", True) if value else (text if optional else None, why, optional)
    if base == "days":
        value, why = _days(text)
        return (value, "", True) if value else (None, why, False)
    words = _words(text)
    if base in ("id", "name", "ref"):
        return (words, "", True) if words else (None, "blank", False)
    if base == "owner":
        return (words, "", True) if words.lower() not in NOT_NAMES else (None, "no homeowner name", False)
    if base == "architect":
        if not words:
            return None, "blank", False
        if architects is None:
            return words, "", True
        saved = architects.get(tuple(_name_words(words)))
        return (saved, "", True) if saved else (None, "no architect with this name on Build Smart", False)
    return raw.strip(), "", True


def _flag_duplicates(t: _Table, name, schema):
    key = next((c for c, kind in schema.items() if kind in ("id", "name")), None)
    if not key:
        return
    seen = {}
    for r in t.rows:
        seen.setdefault(r.get(key, "").lower(), []).append(r.line + 2)
    for value, rows_at in seen.items():
        if value and len(rows_at) > 1:
            for at in rows_at:
                others = ", ".join(str(x) for x in rows_at if x != at)
                t.problems.append({"row": at, "column": key, "value": value.upper() if key == "id" else value,
                                   "problem": f"{value.upper() if key != 'name' else value} appears twice "
                                              f"(also row {others})",
                                   "action": "Both rows count (for example as busy time). Nobody can answer or "
                                             "decide this ID until the file is fixed."})


_recorded = set()


def error_path_once(name: str, excel_row: int, why: str) -> None:
    """A row that cannot be read is also in the error path once (the Errors tab), so the team is told."""
    key = (name, excel_row, why)
    if key not in _recorded:
        _recorded.add(key)
        error_path.record("bad_data", f"{name}: row {excel_row} could not be read ({why[:160]}).",
                          "Only this row was left out, on the safe side; it is listed in the admin panel "
                          "(Data check).", saved=False)


# ---------- writing (tools.write_rows and tools.append_row call these inside the data lock) ----------
def csv_text(folder, name: str, rows: list, columns: list[str]) -> str:
    """
    The new file: the given rows, and every row of the file as it is now that could not be read, put back in its
    place (after the readable row it followed), with its cells exactly as they were.
    """
    columns = list(columns)
    for row in rows:
        columns += [k for k in row if k not in columns]
    parsed = table(folder, name)
    skipped = sorted(parsed.skipped, key=lambda s: s.line) if parsed else []
    good_lines = sorted(r.line for r in parsed.rows) if parsed else []
    after = {}
    for s in skipped:
        before = [line for line in good_lines if line < s.line]
        after.setdefault(before[-1] if before else -1, []).append(s)
    shown = {row.line for row in rows if isinstance(row, Row) and row.line is not None}
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\r\n")
    writer.writerow(columns)

    def put_skipped(anchor):
        for s in after.pop(anchor, []):
            raw = s.raw()
            writer.writerow([raw.get(c, "") for c in columns] + s.cells[len(s.header):])

    put_skipped(-1)
    for row in rows:
        writer.writerow(["" if row.get(c) is None else row.get(c) for c in columns])
        if isinstance(row, Row) and row.line is not None:
            put_skipped(row.line)
    for anchor in sorted(a for a in after if a not in shown):   # the row they followed is gone: at the end
        put_skipped(anchor)
    return out.getvalue()


def can_append(folder, name: str, row: dict) -> bool:
    """True when a new row can simply be added at the end (no BOM, the header as the app writes it)."""
    parsed = table(folder, name)
    return bool(parsed and parsed.plain and not parsed.unclear and all(k in parsed.header for k in row))


def columns_of(folder, name: str) -> list[str]:
    parsed = table(folder, name)
    return list(parsed.columns) if parsed else list(SCHEMAS.get(name, {}))


# ---------- the admin panel ----------
def problems(folder=None) -> list[dict]:
    """
    Every problem in the files the agent reads, for the admin panel's Data check: file, row (as Excel numbers
    it: the header is row 1; None for the whole file), column, value, problem and what the app does.
    """
    import tools
    if folder is None:
        folder = tools.DATA_DIR
    found = []
    for name in FILES:
        parsed = table(folder, name)
        if parsed is None:   # part 2b: a missing file is listed, and read like a 0-byte one
            found.append({"file": name, "row": None, "column": "", "value": "", "problem": "The file is missing.",
                          "action": FILE_GONE_ACTION.get(name, "Read as an empty file.")})
            continue
        for p in parsed.problems:
            found.append(dict(p, file=name))
    found += tools.demo_mark_problems(folder)   # part 2b: data/.demo_day
    return sorted(found, key=lambda p: (FILES.index(p["file"]) if p["file"] in FILES else len(FILES), p["row"] or 0))
