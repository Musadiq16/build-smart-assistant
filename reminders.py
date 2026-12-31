# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
The admin reminds the person a late item waits for (class of 24 December 2026). No Streamlit here, no Gemini.

Every late item of the admin's Waiting list (waiting.py) can get one reminder in 24 hours. The person it waits for, architect
or homeowner, gets a new update: what waits, from whom, since when, please answer. That update is also the app's memory of the
reminder (its item and the time it was sent), so nothing else is stored.

Every rule is checked here, inside the data lock, and not only by the button: the admin's login is open, the item still waits
and is late, and its last reminder is 24 hours old. Those 24 hours use the real clock (limits.clock), not the demo date.
"""
from datetime import datetime, timedelta, timezone

import access
import activity
import limits
import tools
import updates
import waiting

# kind of waiting item: (its update, the name of the record's ID in it). updates.ADMIN_TO says who gets it.
EVENT_OF = {
    "consultation": ("remind_consultation", "cid"),
    "meeting": ("remind_meeting", "cid"),
    "hire request": ("remind_hire", "hid"),
    "agreement to send": ("remind_agreement_to_send", "hid"),
    "agreement": ("remind_agreement", "aid"),
    "site visit": ("remind_visit", "vid"),
    "suggested time": ("remind_visit_time", "vid"),   # 27 December 2026
    "new time": ("remind_new_time", "iid"),   # 31 December 2026
    "report": ("remind_report", "vid"),
    "drawing request": ("remind_drawing_request", "qid"),
    "drawing changes": ("remind_drawing_changes", "gid"),
    "drawing": ("remind_drawing", "gid"),
}
KIND_OF = {event: (kind, key) for kind, (event, key) in EVENT_OF.items()}
AGAIN_AFTER = timedelta(hours=24)
NOT_ADMIN = "Please log in as the admin first. Nothing was sent."


def last_sent() -> dict:
    """{(kind, record ID): when its last reminder was sent}, from the saved updates."""
    found = {}
    for row in tools.read_rows("notifications.csv"):
        if row.get("event") in KIND_OF:
            kind, key = KIND_OF[row["event"]]
            values = updates.values_of(row)
            try:
                at = datetime.fromisoformat(str(values.get("at")))
            except ValueError:
                continue
            item = (kind, str(values.get(key) or ""))
            found[item] = max(at, found.get(item, at))
    return found


def just_reminded(item: dict, sent: dict):
    """The time of a reminder of the last 24 hours for this item, or None."""
    at = sent.get((item["kind"], item["id"]))
    return at if at and limits.clock.now() - at < AGAIN_AFTER else None


def _person(item: dict) -> tuple[str, str, str]:
    """(role, name, account ID) of the person this item waits for."""
    role = updates.ADMIN_TO[EVENT_OF[item["kind"]][0]]
    return (role, item["architect"], item["architect_id"]) if role == "architect" else (role, item["homeowner"], item["homeowner_id"])


def may_remind(item: dict, sent: dict) -> bool:
    return bool(item["late"] and _person(item)[2]) and just_reminded(item, sent) is None


def words(at: datetime) -> str:
    """'Reminded today, 8:05 PM', in Pakistan time."""
    local, today = at.astimezone(limits.PAKISTAN), limits.clock.now().astimezone(limits.PAKISTAN).date()
    day = {0: "today", 1: "yesterday"}.get((today - local.date()).days, f"{local.day} {local:%b}")
    return f"Reminded {day}, {local.hour % 12 or 12}:{local.minute:02d} {'AM' if local.hour < 12 else 'PM'}"


def _send(me, item: dict) -> str:
    """Write the update and the activity row; returns the person's name."""
    event, key = EVENT_OF[item["kind"]]
    role, name, account = _person(item)
    since = item["since"][:10]
    updates.emit(event, {"homeowner_name": item["homeowner"], "homeowner_id": item["homeowner_id"],
                         "architect": item["architect"], "architect_id": item["architect_id"]},
                 since=since, at=limits.clock.now().astimezone(timezone.utc).isoformat(timespec="seconds"), **{key: item["id"]},
                 **({"title": item["title"]} if item.get("title") else {}))   # a drawing is known by its title
    activity.record("admin_remind", kind="change", role="admin", name="Admin", account_id=me.id, record_id=item["id"],
                    reason=f"reminded the {role} {name} ({account}): {item['kind']} {item['id']} waits since {since}")
    return name


def _file_problem(problem, sent: int = 0) -> dict:
    before = f"{sent} {'reminder was' if sent == 1 else 'reminders were'} sent before that." if sent else "Nothing was sent."
    return tools.error(f"A file cannot be read or saved now ({problem}). {before} If it is open in Excel, close it and try again.")


def remind(state, kind: str, record_id: str) -> dict:
    """One reminder about one late item. state: the session, for the admin's live login."""
    with tools.data_lock():
        me = access.admin_here(state)
        if me is None:
            return tools.error(NOT_ADMIN)
        try:
            item = next((w for w in waiting.items() if (w["kind"], w["id"]) == (kind, record_id)), None)
            if item is None:
                return tools.error("This is not waiting any more. Nothing was sent.")
            if not item["late"]:
                return tools.error(f"The {kind} {record_id} is not late yet. Nothing was sent.")
            at = just_reminded(item, last_sent())
            if at:
                return tools.error(f"{words(at)}. An item gets one reminder in 24 hours. Nothing was sent.")
            if not _person(item)[2]:
                return tools.error(f"The {kind} {record_id} has no account to send it to. Nothing was sent.")
            name = _send(me, item)
        except (waiting.Unreadable, OSError) as problem:
            return _file_problem(problem)
    return {"ok": True, "sent": 1, "message": f"{name} got a reminder about the {kind} {record_id}."}


def remind_all(state) -> dict:
    """One reminder for every late item that may get one now."""
    done = 0
    with tools.data_lock():
        me = access.admin_here(state)
        if me is None:
            return tools.error(NOT_ADMIN)
        try:
            sent = last_sent()
            for item in [w for w in waiting.items() if may_remind(w, sent)]:
                _send(me, item)
                done += 1
        except (waiting.Unreadable, OSError) as problem:
            return _file_problem(problem, done)
    if not done:
        return tools.error("Nobody is left to remind now. Nothing was sent.")
    return {"ok": True, "sent": done, "message": f"{done} {'reminder was' if done == 1 else 'reminders were'} sent."}
