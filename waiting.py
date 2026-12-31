# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Phase 13a: everything that is waiting for someone, in one list, with its age. Read only: it works out the list from the
records each time and stores nothing.

What waits, and for whom:
  consultation        a pending consultation request             waits for the architect
  meeting             an accepted meeting that has begun         waits for the architect to confirm it was held
  hire request        a pending hire request                     waits for the architect
  agreement to send   an accepted hire request, no agreement yet waits for the architect
  agreement           an agreement that was sent                 waits for the homeowner
  site visit          a pending site visit request               waits for the architect
  suggested time      a time the architect suggested             waits for the homeowner to accept it or give another date
  new time            another time a homeowner asked for         waits for the architect: the new time or the old one (new_time.py)
  report              an approved visit whose day has come       waits for the architect to send the report
  drawing request     "please send me the drawing", no day named waits for the architect (also when the named day has passed)
  drawing changes     changes asked in the newest version        waits for the architect to send the next one
  drawing             the newest version, sent                   waits for the homeowner: approve it or ask for changes

The architect's items come from architect._inbox_from, the same function the architect side lists, run once for each
architect, so the admin sees exactly what each architect sees (one rule in one place). Nothing here decides anything.
"""
import contextlib
from datetime import date, datetime, timedelta

import accounts
import architect
import drawings
import records
import tools

# The limits the admin Overview already uses (activity.needs_attention): a request is late after these hours.
LATE_HOURS = {"site visit": 48, "consultation": 72, "meeting": 72, "hire request": 72, "report": 72,
              "suggested time": 72, "new time": 48, "agreement to send": 168, "agreement": 168, "drawing request": 72, "drawing changes": 72,
              "drawing": 24 * drawings.ANSWER_DAYS}
FOR_HOMEOWNERS = ("agreement", "drawing", "suggested time")   # these wait for the homeowner, all others for the architect
FILES = ("consultations.csv", "meeting_confirmations.csv", "hire_requests.csv", "agreements.csv", "site_visits.csv",
         "site_visit_reports.csv", "time_changes.csv", drawings.FILE, drawings.REQUESTS)


class Unreadable(Exception):
    """A file the list needs cannot be read as a whole (missing, empty, broken). The list is never shown as empty then."""


AGE_UNITS = {"english": ("day", "days", "hour", "hours"), "roman_urdu": ("din", "din", "ghanta", "ghante"),
             "urdu_script": ("دن", "دن", "گھنٹہ", "گھنٹے")}
MINUTE_UNITS = {"english": ("minute", "minutes"), "roman_urdu": ("minute", "minute"), "urdu_script": ("منٹ", "منٹ")}
JUST_NOW = {"english": "just now", "roman_urdu": "abhi abhi", "urdu_script": "ابھی ابھی"}


def age_text(hours: float, language: str = "english", minutes: int | None = None) -> str:
    """207 -> '8 days 15 hours', 24 -> '1 day', 5 -> '5 hours' (Roman Urdu: '8 din 15 ghante'; Urdu script too).
    With the age in minutes too: in the first hour the minutes ('12 minutes'), in the first minute 'just now'."""
    if minutes is not None and minutes < 60:
        if minutes < 1:
            return JUST_NOW.get(language, JUST_NOW["english"])
        one, many = MINUTE_UNITS.get(language, MINUTE_UNITS["english"])
        return f"{minutes} {one if minutes == 1 else many}"
    day, days_word, hour, hours_word = AGE_UNITS.get(language, AGE_UNITS["english"])
    hours = max(int(hours), 0)
    days, rest = divmod(hours, 24)
    parts = []
    if days:
        parts.append(f"{days} {day if days == 1 else days_word}")
    if rest or not days:
        parts.append(f"{rest} {hour if rest == 1 else hours_word}")
    return " ".join(parts)


def _moment(text: str):
    """A saved time ('2026-12-01 09:00') or a day ('2026-12-08') as a moment, or None when it cannot be read."""
    text = (text or "").strip()
    for form in ("%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(text[:16] if form == "%Y-%m-%d %H:%M" else text[:10], form)
        except ValueError:
            continue
    return None


def _meeting_start(c: dict):
    """The start of a consultation's meeting (its date and time), or None when it cannot be read."""
    try:
        return datetime.strptime(f"{c['date']} {tools.normalize_time(c['time'])}", "%Y-%m-%d %I:%M %p")
    except (KeyError, ValueError):
        return None


def _check_files() -> None:
    whole = [p for p in records.problems() if p["file"] in FILES and p["row"] is None]
    if whole:
        raise Unreadable("; ".join(f"{p['file']}: {p['problem']}" for p in whole))


def _item(kind: str, record_id: str, row: dict, waiting_for: str, since, now: datetime) -> dict:
    hours = int((now - since).total_seconds() // 3600) if since else None
    return {"kind": kind, "id": record_id, "homeowner": row.get("homeowner_name", ""), "homeowner_id": row.get("homeowner_id", ""),
            "architect": row.get("architect", ""), "architect_id": row.get("architect_id", ""), "waiting_for": waiting_for,
            "since": since.strftime("%Y-%m-%d %H:%M") if since else "", "age_hours": hours,
            "age_minutes": int((now - since).total_seconds() // 60) if since else None,
            "late": hours is not None and hours >= LATE_HOURS[kind]}


def drawing_items(now: datetime | None = None) -> list[dict]:
    """What waits about the drawings, for every architect and homeowner (drawings.py)."""
    now, found = now or tools.current_moment(), []
    for q in drawings.requests():
        if drawings.waits_for_architect(q):
            found.append(_item("drawing request", q["request_id"], q, q["architect"], _moment(q["day"] or q["sent_at"]), now))
    for r in drawings.newest_ones():
        if r["status"] == drawings.CHANGES:
            found.append({**_item("drawing changes", r["drawing_id"], r, r["architect"], _moment(r["decided_at"]), now), "title": r["title"]})
        elif r["status"] == drawings.WAITING:
            found.append({**_item("drawing", r["drawing_id"], r, r["homeowner_name"], _moment(r["sent_at"]), now), "title": r["title"]})
    return found


def suggested_items(now: datetime | None = None, visits: list | None = None) -> list[dict]:
    """The times architects suggested for a site visit, each waiting for its homeowner (visit_time.py)."""
    now, visits = now or tools.current_moment(), tools.read_rows("site_visits.csv") if visits is None else visits
    return [_item("suggested time", v["visit_id"], v, v["homeowner_name"], _moment(v.get("replied_at")), now) for v in visits
            if v["status"] == "suggested"]


def architect_items(a_id: str, name: str, now: datetime | None = None, tables: dict | None = None, drawn: list | None = None) -> list[dict]:
    """What waits for one architect, as the architect side lists it (architect._inbox_from, run as that architect). drawn: the answer
    of drawing_items, when it was asked already."""
    now = now or tools.current_moment()
    t = tables if tables is not None else architect._tables()
    with accounts.acting(accounts.Identity("architect", a_id, name)):
        box = architect._inbox_from(name, t)
    found = []
    for c in box["consultations"]:
        found.append(_item("consultation", c["consultation_id"], c, name, _moment(c.get("created_at")), now))
    asked = {w["item_id"] for w in box["new_times"]}   # its homeowner asked for another time: that answer comes first, not the meeting or the report
    for w in box["new_times"]:
        found.append({**_item("new time", w["item_id"], w, name, _moment(w.get("asked_at")), now), "to_date": w["to_date"], "to_time": w["to_time"]})
    for c in box["meetings_to_confirm"]:
        start = _meeting_start(c)
        if start is not None and start <= now and c["consultation_id"] not in asked:   # the confirm button works from the meeting's start time
            found.append(_item("meeting", c["consultation_id"], c, name, start, now))
    for h in box["hire_requests"]:
        found.append(_item("hire request", h["request_id"], h, name, _moment(h.get("created_at")), now))
    for h in box["agreements_to_send"]:
        found.append(_item("agreement to send", h["request_id"], h, name, _moment(h.get("created_at")), now))
    for v in box["visit_requests"]:
        found.append(_item("site visit", v["visit_id"], v, name, _moment(v.get("created_at")), now))
    for v in box["reports_to_write"]:
        if v["visit_id"] in asked:
            continue
        found.append(_item("report", v["visit_id"], v, name, _moment(v.get("date")), now))
    found += [w for w in (drawing_items(now) if drawn is None else drawn) if w["architect_id"] == a_id and w["kind"] != "drawing"]
    return sorted(found, key=lambda w: (w["since"] == "", w["since"], w["id"]))


def items(now: datetime | None = None, architect_id: str = "") -> list[dict]:
    """
    Every waiting item, the oldest first (an item whose time cannot be read goes last). architect_id: only the items that
    wait for, or are about, this architect (the admin's architect view). Raises Unreadable when a needed file cannot be
    read as a whole.
    """
    now = now or tools.current_moment()
    _check_files()
    t, drawn = architect._tables(), drawing_items(now)
    found = [w for w in drawn if w["kind"] == "drawing" and (not architect_id or w["architect_id"] == architect_id)]
    for a in accounts.roster():
        if architect_id and a["architect_id"] != architect_id:
            continue
        found += architect_items(a["architect_id"], a["architect"], now, t, drawn)
    for a in t["agreements"]:
        if a.get("status") == "sent" and (not architect_id or a.get("architect_id") == architect_id):
            found.append(_item("agreement", a["agreement_id"], a, a.get("homeowner_name", ""), _moment(a.get("sent_at")), now))
    found += [w for w in suggested_items(now, t["visits"]) if not architect_id or w["architect_id"] == architect_id]
    with contextlib.suppress(OSError):   # what waits for somebody whose account is closed waits for nobody: no late mark, no reminder
        closed = {(r["role"], r["id"]) for r in accounts.blocked_accounts()}
        found = [w for w in found if (("homeowner", w["homeowner_id"]) if w["kind"] in FOR_HOMEOWNERS else ("architect", w["architect_id"])) not in closed]
    return sorted(found, key=lambda w: (w["since"] == "", w["since"], w["id"]))


def late_count(now: datetime | None = None) -> int:
    return sum(w["late"] for w in items(now))
