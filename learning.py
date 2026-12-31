# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Build Smart AI Assistant: what went wrong, collected for the team.

The agent never reads this folder and never changes its own rules. A person repairs the cause:

  1. Collect   every problem becomes a lesson in learning/lessons.csv: an answer that a homeowner marked 👎 (with one of four
               reasons and their own words), a reply that a rule in code had to fix, a failed test or a failed turn of a live chat.
  2. Rank      the problem that happened to the most different accounts comes first (groups). The admin sees the list in
               Health, Feedback, with names and numbers hidden; report.py writes it down for a week.
  3. Repair    the team repairs the code, the rulebook or the instructions, and asks the same question again:
               uv run improve.py --replay 2
  4. Keep      the question goes into feedback_tests.csv, so a live check asks it before every new version, and the lesson is
               closed with the reason: uv run improve.py --close 3,5 --reason "..."

Until 28 December 2026 Gemini could also write rules for its own instructions here, with a trial and a yes by the admin. An outside
review showed that both rules it had made were in the code already, and that a trial with five English questions cannot show what a
rule does in three languages. So that part was taken out (docs/HOW_IT_WORKS.md, "Version 4").

The learning/ folder is made on first use and is never in git: it holds what people wrote.
"""
import csv
import functools
import hashlib
import hmac
import os
import re
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

import message_schema  # phase 9b (F13): no key or password in a stored lesson or feedback
import safe_files  # review fix B1: the file lock and safe writes

HERE = Path(__file__).parent
DEFAULT_LEARNING_DIR = HERE / "learning"
LEARNING_DIR = Path(os.environ.get("BUILD_SMART_LEARNING") or DEFAULT_LEARNING_DIR)

ACCOUNT_LABEL = b"Build Smart lesson account label, version 1"   # not the login attempts' label and not the usage key
ORIGINS = ("person", "check")   # who made the turn: a person in the app, or one of the live checks

# Phase 8b: chat_refs is the hash label of the chat(s) a row came from (chat_store.label, never the chat link), so "Forget me"
# can remove them. An older row has none and is never removed by it.
LESSON_FIELDS = ["lesson_id", "first_seen", "last_seen", "count", "source", "message", "reply",
                 "problem", "details", "status", "chat_refs", "origin"]
EVENT_FIELDS = ["time", "lesson_id", "origin", "chat_ref", "account"]   # phase 13d: one row each time a lesson happens
TURN_FIELDS = ["date", "origin", "turns"]
FEEDBACK_FIELDS = ["feedback_id", "created_at", "rating", "comment", "message", "reply", "tools",
                   "language", "chat_refs", "reason"]
SOURCES = ("test", "chat", "lock", "homeowner")
# Why a 👎: the person may choose one of these under the answer (app.show_feedback). The words are kept in English for the team.
REASONS = {"facts": "The facts are wrong", "asked": "Not what I asked", "missing": "Something is missing", "unclear": "Hard to understand"}
OPEN = "new"   # the status of an open lesson. "team": only counted. "closed", and in older files "used", "ignored" and "retired": done


# ---------- small file helpers ----------
def path(name: str) -> Path:
    """A file to write: the folder is made on first use."""
    LEARNING_DIR.mkdir(parents=True, exist_ok=True)
    return LEARNING_DIR / name


def file(name: str) -> Path:
    """A file to read: reading never makes the folder (the screen only reads on start)."""
    return LEARNING_DIR / name


def now_text() -> str:
    """The real clock (lessons happen now, not on the demo date)."""
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def read(name: str) -> list[dict]:
    p = file(name)
    if not p.exists():
        return []
    with open(p, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def locked(func):
    """
    Review fix B1: a step that changes the learning files runs inside the learning folder's lock
    (read, check, new ID and write together), for threads and other programs.
    """
    @functools.wraps(func)
    def run(*args, **kwargs):
        LEARNING_DIR.mkdir(parents=True, exist_ok=True)
        with safe_files.locked(LEARNING_DIR):
            return func(*args, **kwargs)
    return run


def origin() -> str:
    """Where this turn comes from: a person in the app, or a live check (BUILD_SMART_ORIGIN=check, set by the checks)."""
    named = os.environ.get("BUILD_SMART_ORIGIN", "").strip().lower()
    return named if named in ORIGINS else "person"


def account_label() -> str:
    """12 hex characters that name the signed-in account in lesson_events.csv, or '' when there is none. Not reversible."""
    import accounts
    import email_approval
    who = accounts.current()
    if who is None or not who.id:
        return ""
    key = hmac.new(email_approval.secret(), ACCOUNT_LABEL, hashlib.sha256).digest()
    return hmac.new(key, f"{who.role}:{who.id}".encode("utf-8"), hashlib.sha256).hexdigest()[:12]


@locked
def count_turn(day: str = "", turn_origin: str = "") -> None:
    """One more turn for this day and origin (the real day). The rate of problems per turn is worked out from these."""
    day = day or datetime.now().strftime("%Y-%m-%d")
    turn_origin = turn_origin if turn_origin in ORIGINS else origin()
    rows = read("turn_counts.csv")
    row = next((r for r in rows if r["date"] == day and r["origin"] == turn_origin), None)
    if row is None:
        row = {"date": day, "origin": turn_origin, "turns": "0"}
        rows.append(row)
    row["turns"] = str(int(row["turns"] or 0) + 1)
    write("turn_counts.csv", rows, TURN_FIELDS)


def turn_counts() -> dict:
    """{(date, origin): turns}"""
    return {(r["date"], r["origin"]): int(r["turns"] or 0) for r in read("turn_counts.csv")}


@locked
def write(name: str, rows: list[dict], fields: list[str]):
    safe_files.write_csv(path(name), rows, fields, extrasaction="ignore")


@locked
def log(text: str):
    """One line in changelog.md: which lesson was closed or opened again, and why."""
    p = path("changelog.md")
    old = p.read_bytes().decode("utf-8") if p.exists() else "# What the team did with the lessons\n\n"
    safe_files.write_text(p, old + f"- {now_text()} {text}\n")


# ---------- 1. collect ----------
@locked
def add_lesson(source: str, message: str, reply: str, problem: str, details: str = "",
               status: str = "new", chat_ref: str = "") -> str:
    """
    Save one problem to learn from. The same open problem again only counts up, so the file
    stays short and the most frequent problem comes first. Returns the lesson id.
    status "team" is no mistake of the agent (the note about negotiable rates, which code adds on purpose): it is counted in the
    report and is never an open problem.
    """
    rows = read("lessons.csv")
    # Phase 9b (F13): no key or password is ever stored in a lesson
    message, reply, problem, details = (message_schema.mask(str(t or "")) for t in (message, reply, problem, details))
    message, problem = message.strip()[:500], problem.strip()[:300]
    for row in rows:
        if (row["status"] == status and row["source"] == source and row["message"] == message
                and row["problem"] == problem):
            row["count"] = str(int(row["count"] or 1) + 1)
            row["last_seen"] = now_text()
            if chat_ref and chat_ref not in (row.get("chat_refs") or "").split():   # phase 8b: one row, several chats
                row["chat_refs"] = " ".join([*(row.get("chat_refs") or "").split(), chat_ref])
            write("lessons.csv", rows, LESSON_FIELDS)
            _event(row["lesson_id"], chat_ref)
            return row["lesson_id"]
    lesson_id = str(max([int(r["lesson_id"]) for r in rows] or [0]) + 1)
    rows.append({"lesson_id": lesson_id, "first_seen": now_text(), "last_seen": now_text(),
                 "count": "1", "source": source, "message": message,
                 "reply": (reply or "").strip()[:500], "problem": problem,
                 "details": (details or "").strip()[:2000], "status": status,
                 "chat_refs": chat_ref or "", "origin": origin()})
    write("lessons.csv", rows, LESSON_FIELDS)
    _event(lesson_id, chat_ref)
    return lesson_id


def _event(lesson_id: str, chat_ref: str) -> None:
    """Phase 13d: one row each time a lesson happens (a repeat only counts up in lessons.csv). No name, no ID, no text."""
    events = read("lesson_events.csv")
    events.append({"time": now_text(), "lesson_id": lesson_id, "origin": origin(), "chat_ref": chat_ref or "",
                   "account": account_label()})
    write("lesson_events.csv", events, EVENT_FIELDS)


def lessons(status: str = "") -> list[dict]:
    return [r for r in read("lessons.csv") if not status or r["status"] == status]


@locked
def add_feedback(rating: str, message: str, reply: str, tools: list[str], language: str,
                 comment: str = "", chat_ref: str = "", reason: str = "") -> str:
    """A 👍 or 👎 from the screen. A 👎 also becomes a lesson. reason: one of REASONS, or "" when the person chose none."""
    # Phase 9b (F13): the 👎 reason box is free text: a key or password typed there is never stored
    message, reply, comment = (message_schema.mask(str(t or "")) for t in (message, reply, comment))
    rows = read("feedback.csv")
    feedback_id = str(len(rows) + 1)
    rows.append({"feedback_id": feedback_id, "created_at": now_text(), "rating": rating,
                 "comment": (comment or "").strip()[:300], "message": (message or "")[:500],
                 "reply": (reply or "")[:500], "tools": " > ".join(tools), "language": language,
                 "chat_refs": chat_ref or "", "reason": reason if reason in REASONS else ""})
    write("feedback.csv", rows, FEEDBACK_FIELDS)
    if rating == "down":
        said = [REASONS.get(reason, ""), (comment or "").strip()]
        add_lesson("homeowner", message, reply, "A homeowner marked this answer 👎",
                   ". ".join(s for s in said if s) or "no comment", chat_ref=chat_ref)
    return feedback_id


# Lines in a lock's log that are context, not a problem of their own.
FIRST_REPLY = "Gemini's first reply was: "
# F21 (25 December 2026): "I accept, but I am not sure about the cost" is a normal answer. The lock does its work, nobody made a mistake.
NOT_A_PROBLEM = (FIRST_REPLY, "Still unsafe after one fix", "Error for the developer",
                 "Decision lock: an accept with a reservation")
# Code adds this note on purpose. It is counted, but it is no mistake.
TEAM_ONLY = ("Negotiation note added by code.",)


@locked
def add_lock_lessons(message: str, reply: str, guard_log: list[str], events: list[dict],
                     details: str = "", chat_ref: str = "") -> list[str]:
    """
    One turn's lock work becomes lessons: every reply a lock in code had to fix (guard_log),
    and every tool call the decision lock or the choice lock refused (events marked "lock").
    The confirm lock is not a lesson: asking for the OK first is how the screen works.
    The saved reply is Gemini's first reply, before the lock fixed it, when there is one.
    """
    first = next((n[len(FIRST_REPLY):] for n in guard_log if n.startswith(FIRST_REPLY)), "")
    ids = []
    for note in guard_log:
        if not note.startswith(NOT_A_PROBLEM):
            ids.append(add_lesson("lock", message, first or reply, note, details,
                                  "team" if note.startswith(TEAM_ONLY) else "new", chat_ref=chat_ref))
    for event in events:
        if event.get("lock"):
            error = str(event["result"].get("error", ""))
            ids.append(add_lesson("lock", message, reply,
                                  f"{event['lock']} refused {event['name']}: {error}", details, chat_ref=chat_ref))
    return ids


@locked
def forget_chat(chat_ref: str) -> dict:
    """
    Phase 8b, Forget me: take this chat out of the feedback and the lessons. A feedback row belongs to one chat, so it goes. A
    lesson row can be shared by several chats (the same message and problem only counts up): this chat's label is taken off,
    and the row goes only when no chat is left. A row that has no label (older than phase 8b) is never touched. Returns how
    many feedback rows and lessons were removed, and how many lessons only lost this chat.
    """
    done = {"feedback": 0, "lessons": 0, "shared": 0}
    if not re.fullmatch(r"[0-9a-f]{12}", str(chat_ref or "")):
        return done
    feedback = read("feedback.csv")
    kept = [r for r in feedback if chat_ref not in (r.get("chat_refs") or "").split()]
    if len(kept) != len(feedback):
        done["feedback"] = len(feedback) - len(kept)
        write("feedback.csv", kept, FEEDBACK_FIELDS)
    lessons_ = read("lessons.csv")
    kept, changed = [], False
    for row in lessons_:
        refs = (row.get("chat_refs") or "").split()
        if chat_ref not in refs:
            kept.append(row)
            continue
        changed = True
        refs.remove(chat_ref)
        if refs:
            row["chat_refs"] = " ".join(refs)
            kept.append(row)
            done["shared"] += 1
        else:
            done["lessons"] += 1
    if changed:
        write("lessons.csv", kept, LESSON_FIELDS)
    events = read("lesson_events.csv")   # phase 13d: this chat's event rows go with it
    left = [e for e in events if e.get("chat_ref") != chat_ref]
    if len(left) != len(events):
        write("lesson_events.csv", left, EVENT_FIELDS)
    return done


def _picked(rows: list[dict], ids, statuses) -> list[dict]:
    wanted = {str(i).strip() for i in ids}
    return [r for r in rows if r["lesson_id"] in wanted and r["status"] in statuses]


@locked
def close_lessons(ids: list[str], reason: str, confirm: bool = False) -> dict:
    """
    The cause is repaired, or it was no real problem: the lesson leaves the open problems. Without confirm=True nothing changes, the
    lessons that would be closed are returned. The changelog says which and why, and open_lessons brings them back.
    """
    rows = read("lessons.csv")
    picked = _picked(rows, ids, (OPEN,))
    if not confirm or not picked:
        return {"done": False, "would": picked}
    for row in picked:
        row["status"] = "closed"
    write("lessons.csv", rows, LESSON_FIELDS)
    log(f"lessons {', '.join(r['lesson_id'] for r in picked)} closed: {reason}")
    return {"done": True, "would": picked}


@locked
def open_lessons(ids: list[str]) -> int:
    """The problem is not solved after all: closed lessons are open problems again."""
    rows = read("lessons.csv")
    back = _picked(rows, ids, ("closed", "used", "ignored", "retired"))
    for row in back:
        row["status"] = OPEN
    if back:
        write("lessons.csv", rows, LESSON_FIELDS)
        log(f"lessons {', '.join(r['lesson_id'] for r in back)} are open again.")
    return len(back)


# ---------- 2. group the open lessons ----------
def group_key(row: dict) -> str:
    """
    Lessons about the same problem go together. For a lock it is the kind of fix (names and
    numbers taken out: "The reply names 'X'" and "The reply names 'Y'" are one problem).
    For a test, a chat turn or a 👎 it is the message.
    """
    if row["source"] == "lock":
        text = re.sub(r"'[^']*'|\"[^\"]*\"|\d[\d:,.]*", "_", row["problem"]).lower()
        return "lock: " + " ".join(text.split())[:80]
    return f"{row['source']}: " + " ".join(row["message"].lower().split())


def groups() -> list[dict]:
    """
    The open problems. Phase 13d: the problem that happened to the most different accounts comes first (one account that meets
    the same problem again and again is one person, and a check has no account), then the most frequent one.
    """
    found = {}
    who = {}   # lesson id -> the accounts it happened to (lesson_events.csv; an older lesson has none)
    for event in read("lesson_events.csv"):
        if event.get("account") and event.get("origin") == "person":
            who.setdefault(event["lesson_id"], set()).add(event["account"])
    for row in lessons(OPEN):
        g = found.setdefault(group_key(row), {"key": group_key(row), "source": row["source"],
                                              "lessons": [], "total": 0, "accounts": 0, "_who": set()})
        g["lessons"].append(row)
        g["total"] += int(row["count"] or 1)
        g["_who"] |= who.get(row["lesson_id"], set())
    for g in found.values():
        g["accounts"] = len(g.pop("_who"))
    return sorted(found.values(), key=lambda g: (-g["accounts"], -g["total"], g["key"]))


def with_related(group: dict) -> dict:
    """
    The group plus the open lessons of other groups about the same message: one incident can
    make two lessons (a lock refused a tool, and so the test failed), and one repair closes both.
    """
    messages = {row["message"] for row in group["lessons"]}
    ids = {row["lesson_id"] for row in group["lessons"]}
    extra = [row for row in lessons(OPEN) if row["message"] in messages and row["lesson_id"] not in ids]
    return dict(group, lessons=group["lessons"] + extra,
                total=group["total"] + sum(int(row["count"] or 1) for row in extra))


# ---------- 3. the numbers for the admin ----------
def summary(days: int = 30, now: datetime | None = None) -> dict:
    """
    What people said and how often a rule in code had to correct a reply to a person, in the last days: {"up", "down", "reasons"
    (from REASONS, the most frequent first), "turns", "fixed"}. The live checks are not people and are not counted.
    """
    now = now or datetime.now()
    since = (now - timedelta(days=days)).strftime("%Y-%m-%d %H:%M")
    rated = [r for r in read("feedback.csv") if r["created_at"] >= since]
    downs = [r for r in rated if r["rating"] == "down"]
    corrected = {r["lesson_id"] for r in lessons() if r["source"] == "lock" and r["status"] != "team"}
    return {"up": sum(r["rating"] == "up" for r in rated), "down": len(downs),
            "reasons": Counter(r["reason"] for r in downs if r.get("reason") in REASONS).most_common(),
            "turns": sum(n for (day, who), n in turn_counts().items() if who == "person" and day >= since[:10]),
            "fixed": sum(e["lesson_id"] in corrected and e.get("origin") == "person" and e["time"] >= since
                         for e in read("lesson_events.csv"))}
