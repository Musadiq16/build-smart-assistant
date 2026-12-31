# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Another time, asked by the homeowner (31 December 2026). No Streamlit here, no Gemini.

A meeting (consultation) or a site visit is fixed, and the homeowner cannot come: they ask for another time. The old time stays valid until
the architect agrees. A request that the architect has not answered yet simply moves to the new time. The admin decides nothing here.

  the homeowner (the tools consultation and site_visit, action another_time: the page, Slack and any MCP client get the same answers)
                  ask(kind, architect, date_text, at, hours)     the wish; for a request that still waits: the move
                  keep(kind, architect)                          they take the wish back, the old time stays
  the architect   answer(change_id, "accept" or "keep")          the new time, or the old one stays
  everybody       open_changes(...)   of(kind, item_id)          the wishes that wait now
                  held_slots(), held_visits(architect)           the wished times keep the architect busy, so nobody books them meanwhile
                  late(change)                                   the old time went by before the architect answered: it stays no longer

data/time_changes.csv has one row for each wish. Whether a wish still waits is worked out from the records each time (is_open): it ends by
itself when the meeting was confirmed as held, the visit has its report, the time of the item changed in another way, or the wished time has
passed. So nothing has to be tidied up after another step.
"""
import re
from contextlib import suppress
from datetime import datetime, timedelta

import accounts
import activity
import architect as architect_side   # plain messages for a file that cannot be saved
import records
import reply_rules
import tools
import updates
import visit_time
from orders import order
from tools import error

FILE = "time_changes.csv"
MEETING, VISIT = "consultation", "site_visit"
KINDS = {MEETING: ("consultations.csv", "consultation_id", "accepted"), VISIT: ("site_visits.csv", "visit_id", "approved")}
OPEN, MOVED, ACCEPTED, KEPT, REPLACED, WITHDRAWN = "open", "moved", "accepted", "kept", "replaced", "withdrawn"
MOST = 3                   # wishes for one meeting or one visit; then the two talk to each other
ASK, KEEP = "consultation_another_time", "consultation_keep_time"
VISIT_ASK, VISIT_KEEP = "site_visit_another_time", "site_visit_keep_time"
STEPS = (ASK, KEEP, VISIT_KEEP)          # VISIT_ASK belongs to visit_time.py, which sends a fixed visit here
KIND_OF = {ASK: MEETING, KEEP: MEETING, VISIT_ASK: VISIT, VISIT_KEEP: VISIT}
CALLS = {ASK: (MEETING, "another_time"), VISIT_ASK: (VISIT, "another_time"), KEEP: (MEETING, "keep_time"), VISIT_KEEP: (VISIT, "keep_time")}
ASK_OF, KEEP_OF = {MEETING: ASK, VISIT: VISIT_ASK}, {MEETING: KEEP, VISIT: VISIT_KEEP}
ONLY_ARCHITECT = "Only the architect of this appointment can do this. Nothing was saved."


# ---------- reading ----------
def rows() -> list[dict]:
    return tools.read_rows(FILE)


def _item(kind: str, item_id: str, all_rows=None) -> dict | None:
    file_name, column, _ = KINDS[kind]
    return next((r for r in (tools.read_rows(file_name) if all_rows is None else all_rows) if r[column] == item_id), None)


def _over(kind: str, item: dict) -> bool:
    """The meeting was confirmed as held, or the visit has its report: there is nothing left to move."""
    if kind == MEETING:
        return tools.confirmation_of(item) is not None
    return any(r["visit_id"] == item["visit_id"] for r in tools.read_rows("site_visit_reports.csv"))


def is_open(change: dict, item: dict | None = None) -> bool:
    """Does this wish wait for the architect now? Worked out from the records, never from the word in its own row alone."""
    if change["status"] != OPEN or change["kind"] not in KINDS or tools.time_passed(change["to_date"], change["to_time"]):
        return False
    item = item or _item(change["kind"], change["item_id"])
    return (item is not None and item["status"] == KINDS[change["kind"]][2] and item["date"] == change["from_date"]
            and tools.normalize_time(item["time"]) == tools.normalize_time(change["from_time"]) and not _over(change["kind"], item))


def open_changes(homeowner_id: str = "", architect_id: str = "", kind: str = "") -> list[dict]:
    """The wishes that wait for an architect now, the oldest first."""
    return [c for c in rows() if (not homeowner_id or c["homeowner_id"] == homeowner_id) and (not architect_id or c["architect_id"] == architect_id)
            and (not kind or c["kind"] == kind) and is_open(c)]


def late(change: dict) -> bool:
    """Has the old time gone by, so that "until then the old time stays" is no true word any more? The wish waits all the same."""
    return tools.time_passed(change["from_date"], change["from_time"])


def of(kind: str, item_id: str) -> dict | None:
    """The wish that waits for this meeting or this visit, or None."""
    return next((c for c in rows() if c["kind"] == kind and c["item_id"] == item_id and is_open(c)), None)


def asked(kind: str, item_id: str) -> int:
    """How many other times the homeowner asked for already, also while the request still waited (a wish they took back does not count)."""
    return sum(c["kind"] == kind and c["item_id"] == item_id and c["status"] != WITHDRAWN for c in rows())


def held_slots() -> dict:
    """{(architect, day, time): the wish} for the slot calendar: a wished meeting time is kept until the architect has answered."""
    return {(c["architect"], c["to_date"], c["to_time"]): c["change_id"] for c in open_changes(kind=MEETING)}


def ever_held() -> set[tuple]:
    """(architect, day, time) of every wished or old time of a meeting. When such a slot is booked or free again, a wish began or ended: no
    repair of the calendar that the admin has to know about (tools.slot_rows)."""
    return {(c["architect"], c[day], c[clock]) for c in rows() if c["kind"] == MEETING for day, clock in (("to_date", "to_time"), ("from_date", "from_time"))}


def close(kind: str, item_id: str) -> None:
    """The architect gave another time themselves, so a wish that waits is over. (Else it would wait again when the visit gets its old time back.)"""
    all_changes = rows()
    ended = [c for c in all_changes if c["kind"] == kind and c["item_id"] == item_id and c["status"] == OPEN]
    for c in ended:
        c.update(status=REPLACED, answered_at=tools.now_text())
        _not_new(c)
    if ended:
        _write(all_changes)


def held_visits(architect: str) -> list[dict]:
    """The wished times of site visits, as tools.visit_times gives its own."""
    found = []
    for c in open_changes(kind=VISIT):
        start = tools.slot_moment(c["to_date"], c["to_time"])
        if start and tools.same(c["architect"], architect):
            hours = tools.number(c, "hours", FILE) or tools.UNCLEAR_VISIT_HOURS
            found.append({"start": start, "end": start + timedelta(hours=hours), "visit_id": c["item_id"], "date": c["to_date"], "time": c["to_time"],
                          "read": True, "whole_day": False})
    return found


def code_of(kind: str, item: dict) -> str:
    """What the person answers: this meeting or visit at this time ("C003 2026-11-28 02:00 PM"). It goes along with every Yes and press."""
    return f"{item[KINDS[kind][1]]} {item['date']} {item['time']}"


def movable(kind: str, item: dict) -> str:
    """'asks' for one that is fixed (the architect has to agree), 'moves' for a request that still waits, '' for one that cannot move. A fixed
    one moves while its time is ahead, a meeting also later on the same day (they missed it), and after that as long as a wish waits."""
    passed = tools.time_passed(item["date"], item["time"])
    if item["status"] == "pending":
        return "" if passed else "moves"
    if item["status"] != KINDS[kind][2]:
        return ""
    ahead = item["date"] >= tools.today().isoformat() if kind == MEETING else not passed
    return "asks" if (ahead or of(kind, item[KINDS[kind][1]])) and not _over(kind, item) else ""


def view(kind: str, item: dict, **more) -> dict:
    """What the card and the sentences need, from the records."""
    return {"kind": kind, "id": item[KINDS[kind][1]], "architect": item["architect"], "date": item["date"], "time": item["time"],
            "status": item["status"], "duration_hours": item.get("duration_hours", ""), "purpose": item.get("purpose", ""),
            **({"late": True} if tools.time_passed(item["date"], item["time"]) else {}), **more}


def _no(why: str, text: str, **more) -> dict:
    """A refusal with the reason the code's own sentence needs (line)."""
    return dict(error(text), why=why, **more)


def mine(kind: str, architect: str = "") -> tuple[list, list, dict | None]:
    """(what the signed-in homeowner can move, all rows of the file, a refusal)."""
    who, refused = tools.signed_in_homeowner()
    file_name = KINDS[kind][0]
    refused = refused or tools.unreadable_records(file_name) or tools.unreadable_records(FILE)
    if refused:
        return [], [], refused
    all_rows = tools.read_rows(file_name)
    own = [r for r in all_rows if r["homeowner_id"] == who.id and movable(kind, r)]
    return [r for r in own if not architect or tools.same(r["architect"], architect)], all_rows, None


def meant(step: str, args: dict, text: str, earlier: list = ()) -> dict:
    """Gemini's inputs, held against the person's own words (earlier: the chat before this message). A day or a clock time that nobody said is
    left out. An architect whom they did not name, and with whom nothing can move, does not count; one whom they named counts, also when
    Gemini left the name out. Two meetings can move and they name the day of one: "move the meeting on 4 December to Friday" means that one."""
    import new_request   # here, because they need the modules that need this one
    import time_words
    kind = KIND_OF[step]
    if step not in (KEEP, VISIT_KEEP):
        args = time_words.only_said(args, text, earlier)
    if step == VISIT_ASK and visit_time.waits():
        return _beside_a_suggested(args, text)
    found, _, refused = mine(kind)
    if refused or step in (KEEP, VISIT_KEEP):
        return args
    name, said = str(args.get("architect") or ""), new_request.architects_in(text)
    if name and not said and not any(tools.same(r["architect"], tools.resolve_architect(name)[0] or name) for r in found):
        args, name = {k: v for k, v in args.items() if k != "architect"}, ""
    with_them = {r["architect"] for r in found if r["architect"].lower() in said}
    if not name and len(with_them) == 1:
        name = next(iter(with_them))
        args = {**args, "architect": name}
    new_day = tools.normalize_date(args.get("date_text") or "")   # the day they want is not the day of the meeting they mean
    named = [r for r in found if r["date"] != new_day and new_request.names_day(text, r["date"])]
    return dict(args, seen=code_of(kind, named[0])) if len(found) > 1 and len(named) == 1 and not name else args


def _beside_a_suggested(args: dict, text: str) -> dict:
    """An architect suggested a time for one visit, and that waits for the person. "I cannot be there on 22 December, move that visit" names the
    day of another visit, so it means that one and is no answer to the suggested time."""
    import new_request
    new_day, me = tools.normalize_date(args.get("date_text") or ""), accounts.current()
    named = [r for r in mine(VISIT)[0] if r["date"] != new_day and new_request.names_day(text, r["date"])]
    suggested = [visit_time.view(v) for v in tools.read_rows("site_visits.csv") if v["homeowner_id"] == me.id and v["status"] == visit_time.SUGGESTED]
    about_it = any(day != new_day and new_request.names_day(text, day) for v in suggested for day in (v["date"], v["asked_date"]) if day)
    return dict(args, seen=code_of(VISIT, named[0])) if len(named) == 1 and not about_it else args


def _which(kind: str, architect: str, seen: str) -> tuple[dict | None, list, dict | None]:
    """(the meeting or visit that is meant, all rows, a refusal)."""
    if architect:
        architect, problem = tools.resolve_architect(architect)
        if problem:
            return None, [], problem
    found, all_rows, refused = mine(kind, architect)
    if refused:
        return None, [], refused
    if seen:
        item = _item(kind, seen.partition(" ")[0], all_rows)
        who, _ = tools.signed_in_homeowner()
        if item is None or item["homeowner_id"] != who.id or not movable(kind, item):
            return None, all_rows, _no("nothing", "This one cannot be moved any more. Nothing was saved.")
        if code_of(kind, item) != seen:
            return None, all_rows, _no("changed", "Its time changed meanwhile. Nothing was saved.", item=view(kind, item))
        return item, all_rows, None
    if not found:
        return None, all_rows, _none(kind, architect, all_rows)
    if len(found) > 1:
        return None, all_rows, _no("which", "More than one can be moved. " + order("Ask which one, with these."), items=[view(kind, r) for r in found])
    return found[0], all_rows, None


def _none(kind: str, architect: str, all_rows: list) -> dict:
    """Nothing can be moved: say why, from the newest one."""
    who, _ = tools.signed_in_homeowner()
    own = [r for r in all_rows if r["homeowner_id"] == who.id and (not architect or tools.same(r["architect"], architect))]
    newest = max(own, key=lambda r: (r["date"], r[KINDS[kind][1]]), default=None)
    if newest is None:
        return _no("none", "The homeowner has nothing with a time that could be moved.")
    if kind == VISIT and newest["status"] == visit_time.SUGGESTED:
        return _no("suggested", "The architect suggested another time for this visit.", item=view(kind, newest))
    why = "held" if _over(kind, newest) else "rejected" if newest["status"] in ("rejected", "cancelled") else "passed"
    return _no(why, "It cannot be moved any more.", item=view(kind, newest))


def answers_suggested(architect: str = "", seen: str = "") -> bool:
    """Is "another time" for a visit the answer to a time that the architect suggested (visit_time.py), and not a wish of their own?"""
    who, refused = tools.signed_in_homeowner()
    if refused:
        return True   # visit_time.py refuses it in its own words
    visits = tools.read_rows("site_visits.csv")
    if seen:
        item = _item(VISIT, seen.partition(" ")[0], visits)
        return item is not None and item["homeowner_id"] == who.id and item["status"] == visit_time.SUGGESTED
    waiting = [v for v in visits if v["homeowner_id"] == who.id and v["status"] == visit_time.SUGGESTED]
    if not waiting or not architect:
        return bool(waiting)
    name, problem = tools.resolve_architect(architect)
    return bool(problem) or any(tools.same(v["architect"], name) for v in waiting) or not mine(VISIT, name)[0]


# ---------- the wish ----------
def _free_near(kind: str, item: dict, start: datetime | None, hours: float) -> list[str]:
    """Free times near the wished one (without a wish: near the old one), as "2026-12-04 at 09:00 AM"."""
    near = start or tools.slot_moment(item["date"], item["time"])
    if kind == VISIT:
        return visit_time.nearest_free(item["architect"], max(near, tools.current_moment() + timedelta(days=1)), hours, item["visit_id"])
    found = tools.nearest_free(item["architect"], f"{near:%Y-%m-%d}", f"{near:%I:%M %p}")
    return [visit_time.text_of(s["date"], s["time"]) for s in found if (s["date"], s["time"]) != (item["date"], item["time"])][:3]


def free_days(kind: str, item: dict, days: int = 8) -> dict:
    """{"2026-12-18": ["10:00 AM", ...]}: the next days on which the architect is free, with the free times, for the buttons on the page. The
    time that the meeting or the visit has now is no other time. A visit begins on the full hour here; any half hour can be typed."""
    now_at, found = (item["date"], tools.normalize_time(item["time"])), {}
    if kind == MEETING:
        for slot in tools.find_architects_free_times.__wrapped__(architect=item["architect"], limit=0).get("free_slots") or []:   # a look, no row in the log
            if (slot["date"], tools.normalize_time(slot["time"])) != now_at:
                found.setdefault(slot["date"], []).append(slot["time"])
        return dict(list(found.items())[:days])
    hours, day = tools.number(item, "duration_hours", "site_visits.csv") or tools.UNCLEAR_VISIT_HOURS, tools.today() + timedelta(days=1)
    while len(found) < days and (day - tools.today()).days <= tools.SLOT_DAYS_AHEAD:
        starts = [at for at in visit_time.free_starts(item["architect"], day, hours, item["visit_id"]) if at[3:5] == "00" and (day.isoformat(), at) != now_at]
        if starts:
            found[day.isoformat()] = starts
        day += timedelta(days=1)
    return found


def _problem(kind: str, item: dict, start: datetime | None, hours: float) -> dict | None:
    """Why the architect cannot be asked for this time, or None. The same rules as for a new booking and a new visit."""
    a, day, at = item["architect"], f"{start:%Y-%m-%d}" if start else "", f"{start:%I:%M %p}" if start else ""
    said = {"item": view(kind, item), "date": day, "time": at}
    if start is None:
        return _no("no_date", "The new day and the new time are needed. " + order("Ask for both and offer these free times."), nearest_free=_free_near(kind, item, None, hours), **said)
    old_hours = float(item.get("duration_hours") or 0) if kind == VISIT else 0
    if (day, at) == (item["date"], tools.normalize_time(item["time"])) and (kind == MEETING or hours == old_hours):
        return _no("same", "It has this time already. Nothing was saved.", nearest_free=_free_near(kind, item, None, hours), **said)
    if kind == VISIT:
        wrong = visit_time.problem_with(start, hours)
        if wrong:
            return _no("not_possible", wrong, nearest_free=_free_near(kind, item, None, hours), **said)
        clash = tools.busy_with(a, start, start + timedelta(hours=hours), item["visit_id"])
        return _no("busy", f"{a} is busy then: {clash}.", nearest_free=_free_near(kind, item, start, hours), **said) if clash else None
    if tools.time_passed(day, at) or tools.beyond_window(day):
        return _no("not_possible", f"A meeting can be from now on, up to {tools.SLOT_DAYS_AHEAD} days ahead.", nearest_free=_free_near(kind, item, None, hours), **said)
    own = of(kind, item["consultation_id"])
    slot = next((s for s in tools.slot_rows() if tools.same(s["architect"], a) and s["date"] == day and tools.normalize_time(s["time"]) == at), None)
    mine_already = own is not None and (own["to_date"], tools.normalize_time(own["to_time"])) == (day, at)
    if slot is None or (slot["status"] != "free" and not mine_already) or tools.held_by_unclear(a, day, at) or tools.visit_overlap(a, start, start + timedelta(hours=1)):
        return _no("busy", f"{a} is not free then.", nearest_free=_free_near(kind, item, start, hours), **said)
    return None


def moment_of(item: dict, date_text: str, at: str) -> datetime | None:
    """The new time. Only a day ("move it to Friday") means the same clock time on that day, only a time ("make it 4 PM") the same day."""
    day, clock = tools.normalize_date(date_text or ""), tools.normalize_time(at or "")
    return tools.slot_moment(day or item["date"], clock or item["time"]) if day or clock else None


def _book(architect: str, free=None, book=None) -> None:
    """The slot calendar after a step: one time is free again (when it is still ahead), another one is kept."""
    slots, changed = tools.read_rows("consultation_slots.csv"), False
    for s in slots:
        if tools.same(s["architect"], architect):
            key, word = (s["date"], tools.normalize_time(s["time"])), s["status"]
            if book and key == (book[0], tools.normalize_time(book[1])):
                s["status"] = "booked"
            elif free and key == (free[0], tools.normalize_time(free[1])) and not tools.is_past(s["date"], s["time"]):
                s["status"] = "free"
            changed = changed or s["status"] != word
    if changed:
        tools.write_rows("consultation_slots.csv", slots, tools.SLOT_FIELDS)


def _write(all_changes: list[dict]) -> None:
    tools.write_rows(FILE, all_changes, records.columns_of(tools.DATA_DIR, FILE))


def tell(event: str, change: dict, via: str = "", missing_only: bool = False) -> None:
    """The two update lines of a step, from the row of the wish alone. event: asked, moved, agreed, kept, back."""
    what, key = ("meeting", "cid") if change["kind"] == MEETING else ("visit", "vid")
    updates.emit(f"{what}_time_{event}", change, via or "screen", "nid" if missing_only else "", nid=change["change_id"], iid=change["item_id"], **{key: change["item_id"]},
                 when=visit_time.text_of(change["to_date"], change["to_time"]), old=visit_time.text_of(change["from_date"], change["from_time"]),
                 **({"late": "yes"} if late(change) else {}), **({"last": "yes"} if event == "kept" and asked(change["kind"], change["item_id"]) >= MOST else {}))


def _not_new(change: dict) -> None:
    """The architect's news about a wish that is over (taken back, or another time asked for since then), and a reminder of it, are not new any
    more: the newer line says how it is now."""
    them, what = accounts.Identity("architect", change["architect_id"], change["architect"]), "meeting" if change["kind"] == MEETING else "visit"
    with suppress(OSError):
        for line in updates.unread(them):
            values = updates.values_of(line)
            if (line.get("event"), values.get("nid")) == (f"{what}_time_asked", change["change_id"]) or (line.get("event"), values.get("iid")) == ("remind_new_time", change["item_id"]):
                updates.mark_read(them, line["notification_id"])


def ask(kind: str, architect: str = "", date_text: str = "", at: str = "", duration_hours=None, via: str = "", seen: str = "") -> dict:
    """The homeowner wants another time for a meeting or a visit. A fixed one keeps its old time until the architect agrees; a request that
    was not answered yet moves at once, and the architect answers the new time."""
    item, all_rows, refused = _which(kind, architect, seen)
    if refused:
        return refused
    refused = tools.account_closed("architect", item["architect_id"], item["architect"])
    if refused:
        return refused
    how, item_id = movable(kind, item), item[KINDS[kind][1]]
    if asked(kind, item_id) >= MOST:
        waits = of(kind, item_id)
        return _no("limit_waits" if waits else "limit", f"The homeowner asked for another time {MOST} times already.",
                   item=view(kind, item, **({"before": visit_time.text_of(waits["to_date"], waits["to_time"])} if waits else {})))
    try:
        hours = float(duration_hours or item.get("duration_hours") or 1)
    except (TypeError, ValueError):
        hours = 0
    start = moment_of(item, date_text, at)
    if start is None and kind == VISIT and duration_hours and hours != float(item["duration_hours"] or 0):
        start = tools.slot_moment(item["date"], item["time"])   # "make the visit 3 hours": the same day and time, longer
    problem = _problem(kind, item, start, hours)
    if problem:
        return problem
    day, clock = f"{start:%Y-%m-%d}", f"{start:%I:%M %p}"
    before = of(kind, item_id)
    card = view(kind, item, new_date=day, new_time=clock, how=how, duration_hours=f"{hours:g}" if kind == VISIT else "",
                before=visit_time.text_of(before["to_date"], before["to_time"]) if before else "")
    if before and (before["to_date"], tools.normalize_time(before["to_time"])) == (day, clock) and (kind == MEETING or float(before["hours"] or 0) == hours):
        return _no("asked", "The architect was asked for this time already. It waits for their answer.", item=card, date=day, time=clock)
    if tools.checking.get():
        return {**tools.checked_ok(tools.find_architect_row(item["architect"]) or {"architect": item["architect"]}), "time_card": card, "seen": code_of(kind, item)}
    now, all_changes = tools.now_text(), rows()
    change = {"change_id": tools.next_id(all_changes, "change_id", "N"), "kind": kind, "item_id": item_id, "homeowner_name": item["homeowner_name"],
              "homeowner_id": item["homeowner_id"], "architect": item["architect"], "architect_id": item["architect_id"], "from_date": item["date"],
              "from_time": item["time"], "to_date": day, "to_time": clock, "hours": f"{hours:g}" if kind == VISIT else "",
              "status": OPEN if how == "asks" else MOVED, "asked_at": now, "answered_at": "" if how == "asks" else now}
    if how == "moves" and kind == VISIT:   # a request that waits: visit_time.py keeps its history, and its email gets new links
        moved = visit_time._move(all_rows, item, "pending", "homeowner", day, clock, f"{hours:g}")
        _write([*all_changes, change])   # it counts as one of the three
        visit_time.tell(visit_time.ANOTHER, item, moved, via=via)
    else:
        for other in all_changes:
            if other["status"] == OPEN and other["kind"] == kind and other["item_id"] == item_id:
                other.update(status=REPLACED, answered_at=now)
        _write([*all_changes, change])
        if how == "moves":
            item.update(date=day, time=clock, created_at=now)
            tools.write_rows("consultations.csv", all_rows, records.columns_of(tools.DATA_DIR, "consultations.csv"))
        if kind == MEETING:
            _book(item["architect"], free=(change["from_date"], change["from_time"]) if how == "moves" else (before["to_date"], before["to_time"]) if before else None,
                  book=(day, clock))
        tell("asked" if how == "asks" else "moved", change, via)
        if before:
            _not_new(before)
    return {"ok": True, KINDS[kind][1]: item_id, "status": how, "time_card": card}


def keep(kind: str, architect: str = "", via: str = "", seen: str = "") -> dict:
    """The homeowner takes the wish back: the old time stays."""
    who, refused = tools.signed_in_homeowner()
    refused = refused or tools.unreadable_records(FILE) or tools.unreadable_records(KINDS[kind][0])
    if refused:
        return refused
    if architect:
        architect, problem = tools.resolve_architect(architect)
        if problem:
            return problem
    waiting = [c for c in open_changes(homeowner_id=who.id, kind=kind) if (not architect or tools.same(c["architect"], architect)) and seen in ("", c["change_id"])]
    if not waiting:
        return _no("nothing_open", "No wish for another time waits for an answer. Nothing was saved.")
    change = waiting[0]
    card = view(kind, _item(kind, change["item_id"]), new_date=change["to_date"], new_time=change["to_time"], change_id=change["change_id"])
    if tools.checking.get():
        return {**tools.checked_ok(tools.find_architect_row(change["architect"]) or {"architect": change["architect"]}), "time_card": card, "seen": change["change_id"]}
    all_changes = rows()
    row = next(c for c in all_changes if c["change_id"] == change["change_id"])
    row.update(status=WITHDRAWN, answered_at=tools.now_text())
    _write(all_changes)
    if kind == MEETING:
        _book(row["architect"], free=(row["to_date"], row["to_time"]))
    tell("back", row, via)
    _not_new(row)
    return {"ok": True, KINDS[kind][1]: row["item_id"], "status": "kept", "time_card": card}


def saved_already(step: str, item_id: str, date_text: str = "", at: str = "") -> dict | None:
    """The result of a press whose page was cut off right after the save, from the records; None when the records do not show it (any more)."""
    kind = KIND_OF[step]
    item, wish = _item(kind, item_id), of(kind, item_id)
    if item is None:
        return None
    same, made = (lambda day, clock: (day, tools.normalize_time(clock)) == (date_text, tools.normalize_time(at))), {"ok": True, KINDS[kind][1]: item_id}
    if step in (KEEP, VISIT_KEEP):
        last = next((c for c in reversed(rows()) if c["kind"] == kind and c["item_id"] == item_id), None)
        back = wish is None and last is not None and last["status"] == WITHDRAWN
        return {**made, "status": "kept", "time_card": view(kind, item, new_date=last["to_date"], new_time=last["to_time"], change_id=last["change_id"])} if back else None
    if wish and same(wish["to_date"], wish["to_time"]):
        return {**made, "status": "asks", "time_card": view(kind, item, new_date=wish["to_date"], new_time=wish["to_time"], how="asks", before="")}
    if item["status"] == "pending" and same(item["date"], item["time"]):
        return {**made, "status": "moves", "time_card": view(kind, item, new_date=item["date"], new_time=item["time"], how="moves", before="")}
    return None


# ---------- the architect ----------
def _answer_checks(change: dict, item: dict | None) -> dict | None:
    """Why this wish cannot be answered now, in plain words for the architect, or None."""
    what = "meeting" if change["kind"] == MEETING else "site visit"
    if change["status"] == ACCEPTED:
        return error(f"You accepted this new time already: {visit_time.text_of(change['to_date'], change['to_time'])}. Nothing was changed.")
    if change["status"] == KEPT:
        return error(f"You kept the old time already: {visit_time.text_of(change['from_date'], change['from_time'])}. Nothing was changed.")
    if change["status"] in (WITHDRAWN, REPLACED):
        return error(f"{change['homeowner_name']} {'took this wish back' if change['status'] == WITHDRAWN else 'asked for another time since then'}. Nothing was changed.")
    if tools.time_passed(change["to_date"], change["to_time"]):
        return error("The new time has passed. Nothing was changed.")
    return None if is_open(change, item) else error(f"This {what} changed meanwhile, so the wish is over. Nothing was changed.")


def clash(change: dict) -> str:
    """Why the architect cannot take the new time: "You are busy then: ...", or '' when they can. The wished time is kept free for them, so
    this happens only when something was changed outside the app."""
    start = tools.slot_moment(change["to_date"], change["to_time"])
    if change["kind"] == VISIT:   # the hours were checked when it was asked for; it can be accepted until the time itself (_answer_checks)
        hours = tools.number(change, "hours", FILE) or tools.UNCLEAR_VISIT_HOURS
        busy = tools.busy_with(change["architect"], start, start + timedelta(hours=hours), change["item_id"])
        return f"You are busy then: {busy.rstrip('.')}." if busy else ""
    other = next((c for c in tools.read_rows("consultations.csv") if c["consultation_id"] != change["item_id"] and tools.same(c["architect"], change["architect"])
                  and c["status"] in records.LIVE and c["date"] == change["to_date"] and tools.normalize_time(c["time"]) == tools.normalize_time(change["to_time"])), None)
    busy = f"a booked consultation on {other['date']} at {other['time']}" if other else tools.visit_overlap(change["architect"], start, start + timedelta(hours=1))
    return f"You are busy then: {busy.rstrip('.')}." if busy else ""


@activity.action("answer_new_time", role="architect")
@architect_side.saves_safely("answer")
def answer(change_id: str, decision: str) -> dict:
    """The architect agrees to the new time ("accept"), or the old one stays ("keep"). Only they decide it."""
    me = accounts.current()
    if me is None or me.role != "architect":
        return error(ONLY_ARCHITECT)
    if decision not in ("accept", "keep"):
        return error("The answer must be accept or keep.")
    all_changes = rows()
    change = next((c for c in all_changes if c["change_id"] == change_id and c.get("architect_id") == me.id), None)
    if change is None:
        return error(ONLY_ARCHITECT)
    kind = change["kind"]
    file_name, column, fixed = KINDS[kind]
    refused = (tools.unreadable_records(FILE) or tools.unreadable_records(file_name)
               or (tools.account_closed("homeowner", change["homeowner_id"], change["homeowner_name"]) if decision == "accept" else None))
    if refused:
        return refused
    item_rows = tools.read_rows(file_name)
    item = _item(kind, change["item_id"], item_rows)
    new, old = visit_time.text_of(change["to_date"], change["to_time"]), visit_time.text_of(change["from_date"], change["from_time"])
    # the program stopped after the item had moved and before the wish was closed: this press finishes it
    moved = (item is not None and decision == "accept" and change["status"] == OPEN and item["status"] == fixed and item["date"] == change["to_date"]
             and tools.normalize_time(item["time"]) == tools.normalize_time(change["to_time"]))
    refused = None if moved else _answer_checks(change, item)
    if refused:
        return refused
    if decision == "accept" and not moved:
        busy = clash(change)
        if busy:
            return error(f"{busy} Nothing was changed. You can keep the old time.")
        if kind == VISIT:
            visit_time._move(item_rows, item, fixed, "homeowner", change["to_date"], change["to_time"], change["hours"])
        else:
            item.update(date=change["to_date"], time=change["to_time"])
            tools.write_rows(file_name, item_rows, records.columns_of(tools.DATA_DIR, file_name))
    change.update(status=ACCEPTED if decision == "accept" else KEPT, answered_at=tools.now_text())
    _write(all_changes)
    if kind == MEETING:
        if decision == "accept":
            _book(change["architect"], free=(change["from_date"], change["from_time"]), book=(change["to_date"], change["to_time"]))
        else:
            _book(change["architect"], free=(change["to_date"], change["to_time"]))
    architect_side.log_decision(kind, change["item_id"], change["architect"], "new time" if decision == "accept" else "old time", "screen", "")
    tell("agreed" if decision == "accept" else "kept", change, "screen", missing_only=moved)
    what, them = "meeting" if kind == MEETING else "site visit", change["homeowner_name"]
    return {"ok": True, column: change["item_id"],
            "message": f"The {what} {change['item_id']} with {them} is on {new} now." if decision == "accept"
                       else f"You declined {new}. The old time of {what} {change['item_id']} with {them}, {old}, has passed. They get an update and can ask for a new {what}."
                       if late(change) else f"The {what} {change['item_id']} with {them} stays on {old}. They get an update" + (". They asked three times, so they cannot ask again here."
                                                                                                                         if asked(kind, change["item_id"]) >= MOST else " and can ask for another time.")}


# ---------- half-saved work: the program stopped between two writes of one step (tools.finish_saved) ----------
def item_to_be(step: str, args: dict) -> str:
    """The ID of the meeting or the visit this step is about to change, or ''."""
    kind, architect, seen = KIND_OF[step], args.get("architect") or "", args.get("seen") or ""
    if step in (KEEP, VISIT_KEEP):
        who, _ = tools.signed_in_homeowner()
        name = (tools.resolve_architect(architect)[0] or "") if architect else ""
        return next((c["item_id"] for c in (open_changes(homeowner_id=who.id, kind=kind) if who else [])
                     if (not name or tools.same(c["architect"], name)) and seen in ("", c["change_id"])), "")
    item = _which(kind, architect, seen)[0]
    return item[KINDS[kind][1]] if item else ""


def finish(step: str, item: dict, args: dict) -> bool:
    """True when the wish of this very call is in the file, after what was missing is added; False when nothing was saved yet."""
    kind, via = KIND_OF[step], args.get("via") or ""
    all_changes = rows()
    own = [c for c in all_changes if c["kind"] == kind and c["item_id"] == item[KINDS[kind][1]]]
    if not own:
        return False
    change = own[-1]
    if step in (KEEP, VISIT_KEEP):
        if change["status"] != WITHDRAWN:
            return False
        if kind == MEETING:
            _book(change["architect"], free=(change["to_date"], change["to_time"]))
        tell("back", change, via, missing_only=True)
        return True
    asked_for = moment_of({"date": change["from_date"], "time": change["from_time"]}, args.get("date_text") or "", args.get("time") or "")
    if tools.slot_moment(change["to_date"], change["to_time"]) != asked_for or change["status"] not in (OPEN, MOVED):
        return False
    if change["status"] == MOVED and item["date"] == change["from_date"] and tools.normalize_time(item["time"]) == tools.normalize_time(change["from_time"]):
        all_items = tools.read_rows(KINDS[kind][0])   # the wish stands there, the request itself has not moved yet
        row = _item(kind, change["item_id"], all_items)
        row.update(date=change["to_date"], time=change["to_time"], created_at=change["asked_at"])
        tools.write_rows(KINDS[kind][0], all_items, records.columns_of(tools.DATA_DIR, KINDS[kind][0]))
    if kind == MEETING:
        _book(change["architect"], free=(change["from_date"], change["from_time"]) if change["status"] == MOVED else None, book=(change["to_date"], change["to_time"]))
    tell("asked" if change["status"] == OPEN else "moved", change, via, missing_only=True)
    return True


def ensure_file() -> None:
    """At every start: a data folder from before this file gets it, empty."""
    source, path = tools.PROJECT_DIR / "demo_data" / FILE, tools.DATA_DIR / FILE
    if not path.exists() and source.is_file():
        import safe_files
        safe_files.write_text(path, source.read_text(encoding="utf-8").splitlines(keepends=True)[0])


# ---------- what the assistant says ----------
WHAT = {MEETING: {"english": "meeting", "roman_urdu": "meeting", "urdu_script": "ملاقات"},
        VISIT: {"english": "site visit", "roman_urdu": "site visit", "urdu_script": "سائٹ وزٹ"}}
SAY = {   # {a} the architect, {what} the meeting or the site visit, {old} the time it has, {when} the time they want, {before} the one asked for earlier
    "card_asks": {"english": "Your {what} with {a} is fixed for {old}. Shall I ask {a} for {when} instead? Until they agree, the old time stays.",
                  "roman_urdu": "{a} ke saath aap ki {what} {old} ko tay hai. Kya main un se {when} ka waqt maangoon? Jab tak woh haan na karein, purana "
                                "waqt hi rahe ga.",
                  "urdu_script": "{a} کے ساتھ آپ کی {what} {old} کو طے ہے۔ کیا میں ان سے {when} کا وقت مانگوں؟ جب تک وہ ہاں نہ کریں، پرانا وقت ہی رہے گا۔"},
    "card_instead": {"english": "You asked {a} for {before}, and that waits for their answer. Shall I ask for {when} instead? Until they agree, your {what} "
                                "stays on {old}.",
                     "roman_urdu": "Aap ne {a} se {before} ka waqt maanga tha, jawab abhi nahi aaya. Kya main us ke bajaye {when} maangoon? Jab tak woh haan "
                                   "na karein, aap ki {what} {old} ko hi hai.",
                     "urdu_script": "آپ نے {a} سے {before} کا وقت مانگا تھا، جواب ابھی نہیں آیا۔ کیا میں اس کے بجائے {when} مانگوں؟ جب تک وہ ہاں نہ کریں، آپ کی "
                                    "{what} {old} کو ہی ہے۔"},
    "done_asks": {"english": "I asked {a} for {when}. Until they answer, your {what} stays on {old}.",
                  "roman_urdu": "Main ne {a} se {when} ka waqt maang liya hai. Un ke jawab tak aap ki {what} {old} ko hi hai.",
                  "urdu_script": "میں نے {a} سے {when} کا وقت مانگ لیا ہے۔ ان کے جواب تک آپ کی {what} {old} کو ہی ہے۔"},
    # _late: the old time went by before the architect answered (or on the day of a missed meeting), so nothing "stays" any more
    "card_asks_late": {"english": "Your {what} with {a} was for {old}. Shall I ask {a} for {when} instead?",
                       "roman_urdu": "{a} ke saath aap ki {what} {old} ko thi. Kya main un se {when} ka waqt maangoon?",
                       "urdu_script": "{a} کے ساتھ آپ کی {what} {old} کو تھی۔ کیا میں ان سے {when} کا وقت مانگوں؟"},
    "card_instead_late": {"english": "You asked {a} for {before}, and that waits for their answer. Shall I ask for {when} instead?",
                          "roman_urdu": "Aap ne {a} se {before} ka waqt maanga tha, jawab abhi nahi aaya. Kya main us ke bajaye {when} maangoon?",
                          "urdu_script": "آپ نے {a} سے {before} کا وقت مانگا تھا، جواب ابھی نہیں آیا۔ کیا میں اس کے بجائے {when} مانگوں؟"},
    "done_asks_late": {"english": "I asked {a} for {when}. You get an update as soon as they answer.",
                       "roman_urdu": "Main ne {a} se {when} ka waqt maang liya hai. Un ka jawab aate hi aap ko update mil jaye gi.",
                       "urdu_script": "میں نے {a} سے {when} کا وقت مانگ لیا ہے۔ ان کا جواب آتے ہی آپ کو اپ ڈیٹ مل جائے گی۔"},
    "card_keep_late": {"english": "Shall I take back your wish for {when}? The old time of your {what} with {a}, {old}, has passed.",
                       "roman_urdu": "Kya main {when} wali darkhwast wapas le loon? {a} ke saath aap ki {what} ka purana waqt, {old}, guzar chuka hai.",
                       "urdu_script": "کیا میں {when} والی درخواست واپس لے لوں؟ {a} کے ساتھ آپ کی {what} کا پرانا وقت، {old}، گزر چکا ہے۔"},
    "done_keep_late": {"english": "Done, I took your wish back. The old time, {old}, has passed. For a new {what} with {a}, tell me the day and the time.",
                       "roman_urdu": "Theek hai, darkhwast wapas le li. Purana waqt, {old}, guzar chuka hai. {a} ke saath nayi {what} ke liye mujhe din aur waqt batayein.",
                       "urdu_script": "ٹھیک ہے، درخواست واپس لے لی۔ پرانا وقت، {old}، گزر چکا ہے۔ {a} کے ساتھ نئی {what} کے لیے مجھے دن اور وقت بتائیں۔"},
    "card_moves": {"english": "{a} has not answered your request for {old} yet. Shall I change it to {when}?",
                   "roman_urdu": "{a} ne aap ki {old} wali request ka jawab abhi nahi diya. Kya main isay {when} kar doon?",
                   "urdu_script": "{a} نے آپ کی {old} والی درخواست کا جواب ابھی نہیں دیا۔ کیا میں اسے {when} کر دوں؟"},
    "done_moves": {"english": "Your {what} request with {a} is now for {when}. It waits for their answer.",
                   "roman_urdu": "{a} ke saath aap ki {what} request ab {when} ke liye hai. Un ke jawab ka intezar hai.",
                   "urdu_script": "{a} کے ساتھ آپ کی {what} کی درخواست اب {when} کے لیے ہے۔ ان کے جواب کا انتظار ہے۔"},
    "card_keep": {"english": "Shall I take back your wish for {when}? Your {what} with {a} then stays on {old}.",
                  "roman_urdu": "Kya main {when} wali darkhwast wapas le loon? Phir {a} ke saath aap ki {what} {old} ko hi rahe gi.",
                  "urdu_script": "کیا میں {when} والی درخواست واپس لے لوں؟ پھر {a} کے ساتھ آپ کی {what} {old} کو ہی رہے گی۔"},
    "done_keep": {"english": "Done. Your {what} with {a} stays on {old}.", "roman_urdu": "Theek hai. {a} ke saath aap ki {what} {old} ko hi hai.",
                  "urdu_script": "ٹھیک ہے۔ {a} کے ساتھ آپ کی {what} {old} کو ہی ہے۔"},
    "no_date": {"english": "Your {what} with {a} is on {old} now. Which day and time do you want instead?{free}",
                "roman_urdu": "{a} ke saath aap ki {what} abhi {old} ko hai. Is ke bajaye kaun sa din aur waqt chahiye?{free}",
                "urdu_script": "{a} کے ساتھ آپ کی {what} ابھی {old} کو ہے۔ اس کے بجائے کون سا دن اور وقت چاہیے؟{free}"},
    "no_date_late": {"english": "Your {what} with {a} was for {old}. Which day and time do you want instead?{free}",
                     "roman_urdu": "{a} ke saath aap ki {what} {old} ko thi. Is ke bajaye kaun sa din aur waqt chahiye?{free}",
                     "urdu_script": "{a} کے ساتھ آپ کی {what} {old} کو تھی۔ اس کے بجائے کون سا دن اور وقت چاہیے؟{free}"},
    "same_late": {"english": "Your {what} with {a} was for {when}. Which other day and time do you want?{free}",
                  "roman_urdu": "{a} ke saath aap ki {what} {when} ko thi. Kaun sa doosra din aur waqt chahiye?{free}",
                  "urdu_script": "{a} کے ساتھ آپ کی {what} {when} کو تھی۔ کون سا دوسرا دن اور وقت چاہیے؟{free}"},
    "same": {"english": "Your {what} with {a} is on {when} already. Which other day and time do you want?{free}",   # also "I cannot come on Thursday"
             "roman_urdu": "{a} ke saath aap ki {what} pehle hi {when} ko hai. Kaun sa doosra din aur waqt chahiye?{free}",
             "urdu_script": "{a} کے ساتھ آپ کی {what} پہلے ہی {when} کو ہے۔ کون سا دوسرا دن اور وقت چاہیے؟{free}"},
    "busy": {"english": "{a} is not free on {when}.{free} Which time shall I ask for?",
             "roman_urdu": "{a} {when} ko free nahi hain.{free} Kaun sa waqt maangoon?",
             "urdu_script": "{when} کو {a} فارغ نہیں ہیں۔{free} کون سا وقت مانگوں؟"},
    "not_possible_consultation": {
        "english": "That time is not possible. A meeting can be from now on, up to 30 days ahead.{free} Which time shall I ask for?",
        "roman_urdu": "Yeh waqt mumkin nahi. Meeting abhi se le kar agle 30 din tak ho sakti hai.{free} Kaun sa waqt maangoon?",
        "urdu_script": "یہ وقت ممکن نہیں۔ ملاقات ابھی سے لے کر اگلے 30 دن تک ہو سکتی ہے۔{free} کون سا وقت مانگوں؟"},
    "not_possible_site_visit": {
        "english": "That time is not possible. A site visit is from tomorrow on, between 9 AM and 6 PM, and lasts 1 to 4 hours.{free} Which time shall I ask for?",
        "roman_urdu": "Yeh waqt mumkin nahi. Site visit kal se aage, 9 AM aur 6 PM ke darmiyan, 1 se 4 ghante ki hoti hai.{free} Kaun sa waqt maangoon?",
        "urdu_script": "یہ وقت ممکن نہیں۔ سائٹ وزٹ کل سے آگے، صبح 9 سے شام 6 بجے کے درمیان، 1 سے 4 گھنٹے کی ہوتی ہے۔{free} کون سا وقت مانگوں؟"},
    "asked": {"english": "I asked {a} for {when} already. It waits for their answer, and until then your {what} stays on {old}.",
              "roman_urdu": "{when} ke liye main {a} se pehle hi pooch chuka hoon. Un ke jawab tak aap ki {what} {old} ko hi hai.",
              "urdu_script": "{when} کے لیے میں {a} سے پہلے ہی پوچھ چکا ہوں۔ ان کے جواب تک آپ کی {what} {old} کو ہی ہے۔"},
    "asked_late": {"english": "I asked {a} for {when} already. It waits for their answer.",
                   "roman_urdu": "{when} ke liye main {a} se pehle hi pooch chuka hoon. Un ke jawab ka intezar hai.",
                   "urdu_script": "{when} کے لیے میں {a} سے پہلے ہی پوچھ چکا ہوں۔ ان کے جواب کا انتظار ہے۔"},
    "limit_waits": {"english": "For one {what} you can ask for another time 3 times, and that is used up. The last one, {before}, still waits for the answer of {a}.",
                    "roman_urdu": "Aik {what} ke liye 3 dafa doosra waqt maanga ja sakta hai, aur woh ho chuka hai. Aakhri, {before}, ko abhi {a} ke jawab ka intezar hai.",
                    "urdu_script": "ایک {what} کے لیے 3 دفعہ دوسرا وقت مانگا جا سکتا ہے، اور وہ ہو چکا ہے۔ آخری، {before}، کو ابھی {a} کے جواب کا انتظار ہے۔"},
    "limit_late": {"english": "For one {what} you can ask for another time 3 times, and that is used up. Its time, {old}, has passed.",
                   "roman_urdu": "Aik {what} ke liye 3 dafa doosra waqt maanga ja sakta hai, aur woh ho chuka hai. Us ka waqt, {old}, guzar chuka hai.",
                   "urdu_script": "ایک {what} کے لیے 3 دفعہ دوسرا وقت مانگا جا سکتا ہے، اور وہ ہو چکا ہے۔ اس کا وقت، {old}، گزر چکا ہے۔"},
    "limit": {"english": "For one {what} you can ask for another time 3 times, and that is used up. It stays on {old}.",
              "roman_urdu": "Aik {what} ke liye 3 dafa doosra waqt maanga ja sakta hai, aur woh ho chuka hai. Aap ki {what} {old} ko hi hai.",
              "urdu_script": "ایک {what} کے لیے 3 دفعہ دوسرا وقت مانگا جا سکتا ہے، اور وہ ہو چکا ہے۔ آپ کی {what} {old} کو ہی ہے۔"},
    "which": {"english": "You have more than one {what} ahead: {list}. Which one shall I move?",
              "roman_urdu": "Aap ki aik se zyada {what} aage hain: {list}. Kaun si badloon?",
              "urdu_script": "آپ کی ایک سے زیادہ {what} آگے ہیں: {list}۔ کون سی بدلوں؟"},
    "none": {"english": "You have no {what} with a time that I can move.", "roman_urdu": "Aap ki koi aisi {what} nahi jis ka waqt main badal sakoon.",
             "urdu_script": "آپ کی کوئی ایسی {what} نہیں جس کا وقت میں بدل سکوں۔"},
    "held_consultation": {"english": "Your meeting with {a} was held already, so its time cannot change.",
                          "roman_urdu": "{a} ke saath aap ki meeting ho chuki hai, is liye us ka waqt nahi badal sakta.",
                          "urdu_script": "{a} کے ساتھ آپ کی ملاقات ہو چکی ہے، اس لیے اس کا وقت نہیں بدل سکتا۔"},
    "held_site_visit": {"english": "That site visit is done and its report is here. For another visit, tell me the day and the time.",
                        "roman_urdu": "Woh site visit ho chuki hai aur us ki report aa chuki hai. Nayi visit ke liye mujhe din aur waqt batayein.",
                        "urdu_script": "وہ سائٹ وزٹ ہو چکی ہے اور اس کی رپورٹ آ چکی ہے۔ نئی وزٹ کے لیے مجھے دن اور وقت بتائیں۔"},
    "rejected": {"english": "Your last {what} request with {a} was not accepted, so there is no time to move. For a new one, tell me the day and the time.",
                 "roman_urdu": "{a} ke saath aap ki pichli {what} request qabool nahi hui, is liye badalne ko koi waqt nahi. Nayi ke liye mujhe din aur waqt "
                               "batayein.",
                 "urdu_script": "{a} کے ساتھ آپ کی پچھلی {what} کی درخواست قبول نہیں ہوئی، اس لیے بدلنے کو کوئی وقت نہیں۔ نئی کے لیے مجھے دن اور وقت بتائیں۔"},
    "passed": {"english": "Your {what} with {a} was for {old}, and that time has passed. For a new one, tell me the day and the time.",
               "roman_urdu": "{a} ke saath aap ki {what} {old} ke liye thi, aur woh waqt guzar chuka hai. Nayi ke liye mujhe din aur waqt batayein.",
               "urdu_script": "{a} کے ساتھ آپ کی {what} {old} کے لیے تھی، اور وہ وقت گزر چکا ہے۔ نئی کے لیے مجھے دن اور وقت بتائیں۔"},
    "suggested": {"english": "{a} suggested another time for your site visit: {old}. You can accept it, or tell me another date.",
                  "roman_urdu": "{a} ne aap ki site visit ke liye doosra waqt diya hai: {old}. Aap isay qabool kar sakte hain, ya koi aur tareekh batayein.",
                  "urdu_script": "{a} نے آپ کی سائٹ وزٹ کے لیے دوسرا وقت دیا ہے: {old}۔ آپ اسے قبول کر سکتے ہیں، یا کوئی اور تاریخ بتائیں۔"},
    "changed": {"english": "The time changed meanwhile, so nothing was saved. Your {what} with {a} is on {old} now. Which time do you want instead?",
                "roman_urdu": "Is dauran waqt badal gaya, is liye kuch save nahi hua. {a} ke saath aap ki {what} ab {old} ko hai. Is ke bajaye kaun sa waqt "
                              "chahiye?",
                "urdu_script": "اس دوران وقت بدل گیا، اس لیے کچھ محفوظ نہیں ہوا۔ {a} کے ساتھ آپ کی {what} اب {old} کو ہے۔ اس کے بجائے کون سا وقت چاہیے؟"},
    "nothing": {"english": "This {what} cannot be moved any more, so nothing was saved.",
                "roman_urdu": "Is {what} ka waqt ab nahi badal sakta, is liye kuch save nahi hua.",
                "urdu_script": "اس {what} کا وقت اب نہیں بدل سکتا، اس لیے کچھ محفوظ نہیں ہوا۔"},
    "nothing_open": {"english": "No wish for another time waits for an answer now, so there is nothing to take back.",
                     "roman_urdu": "Abhi doosre waqt ki koi darkhwast jawab ki muntazir nahi, is liye wapas lene ko kuch nahi.",
                     "urdu_script": "ابھی دوسرے وقت کی کوئی درخواست جواب کی منتظر نہیں، اس لیے واپس لینے کو کچھ نہیں۔"},
}
AND_OR = {"english": " and ", "roman_urdu": " aur ", "urdu_script": " اور "}


def said_here(result: dict) -> bool:
    """Is this the result of a wish for another time (and not of the answer to a time that the architect suggested, visit_time.py)?"""
    return bool(result.get("time_card") or result.get("item") or result.get("items") or (result.get("pending") or {}).get("time_card")
                or result.get("why") in ("none", "nothing", "nothing_open"))


def line(event: dict, language: str) -> str:
    """What the person reads for the result of one of these steps, or '' when another lock stopped it."""
    step, result = event.get("name"), event.get("result") or {}
    language = language if language in AND_OR else "english"
    if step not in KIND_OF or result.get("already_done"):
        return ""
    card = (result.get("pending") or {}).get("time_card") if result.get("needs_confirmation") else None
    v, why = card or result.get("time_card") or result.get("item") or {}, result.get("why", "")
    kind = v.get("kind") or KIND_OF[step]
    keeps = step in (KEEP, VISIT_KEEP)
    if card or result.get("ok"):
        what = "keep" if keeps else v.get("how") or "asks"
        key = f"{'card' if card else 'done'}_{what}"
        key = "card_instead" if key == "card_asks" and v.get("before") else key
    else:
        key = why if why in SAY else f"{why}_{kind}"
    key = f"{key}_late" if v.get("late") and f"{key}_late" in SAY else key
    if key not in SAY:
        return ""
    spoken, times = visit_time.spoken, result.get("nearest_free") or []
    day, at = (v.get("new_date"), v.get("new_time")) if v.get("new_date") else (result.get("date") or v.get("date"), result.get("time") or v.get("time"))
    before = (v.get("before") or "").split(" at ", 1)
    listed = [f"{r['architect']}, {spoken(r['date'], r['time'], language)}" for r in result.get("items") or []]
    return SAY[key][language].format(
        a=v.get("architect", ""), what=WHAT[kind][language], old=spoken(v.get("date"), v.get("time"), language), when=spoken(day, at, language),
        before=spoken(*before, language) if len(before) == 2 else "", list=AND_OR[language].join([("؛ " if language == "urdu_script" else "; ").join(listed[:-1]), listed[-1]])
        if len(listed) > 1 else "".join(listed), free=visit_time.FREE[language].format(times=visit_time.free_words(times, language)) if times else "")
