# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Phase 8b: nothing done twice (the class's once_only and checkpoint, S27).

Every Yes card has a once-only key (agent.confirm_lock puts it in the card). The write that follows the Yes runs through
run(): the key is checked before the write and recorded after it, all inside ONE data lock, so a Yes pressed twice (two
tabs, a double click, a restored card after a restart) writes one record. The second press gets the record that was made.

    new_key()                         a random key for one card
    run(key, step, args, runner)      the write once per key: runner(step, args) runs only when the key is not recorded
    cancel(key, step, chat, args)     phase 9c: a card that was replaced or closed; a Yes for it saves nothing. When its
                                      record is there already (the server stopped in the middle), it is finished instead
    finish_started(key, step, args)   the same, without the cancelling: what a stopped server left half saved
    claim_step / finish_step          a step after the write (the site visit email) done once: claimed inside the lock
                                      before it is sent, marked done after. A fresh claim (under 2 minutes) blocks a second
                                      send; an old claim of a step that never finished (the app died while sending) may be
                                      taken again
    chat_of / set_chat                the chat of a record: where its Yes was, or the one that Open had to start for it
    purge_keys(live, age)             dropped together with the saved chats, never before the chat they belong to
    clear()                           the demo reset

The file data/.once_only.json holds only: the step, the chat's hash label, the record's id, times and what was done. No
name, no message text, nothing the person typed: the "already made" sentence is built from the record at reply time.
It is changed only inside tools.data_lock(), like data/.gemini_usage.json, and it is never in git (data/ is ignored).

Locks: this module takes only the data lock. safe_files.locked is reentrant for one thread, so run() holding it while
the tool (@tools.locked) takes it again cannot wait for itself. It never takes another folder's lock.
"""
import json
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path

import email_approval
import error_path
import limits
import safe_files
import tools

FILE_NAME = ".once_only.json"
VERSION = 1
CLAIM_SECONDS = 120   # a claim of a step older than this, still not done, may be taken again
KEY_LETTERS = "abcdefghjkmnpqrstuvwxyz"   # letters only: redact can never read a key as a number
# step -> (the file the record is in, the id column and the key of the id in the result)
RECORDS = {
    "consultation_book": ("consultations.csv", "consultation_id"),   # first: chat_of finds the chat of the booking
    "consultation_ask_confirmation": ("consultations.csv", "consultation_id"),
    "hiring_send_request": ("hire_requests.csv", "request_id"),
    "site_visit_request": ("site_visits.csv", "visit_id"),
    "hiring_decide": ("agreements.csv", "agreement_id"),
    "site_visit_ask_drawing": ("drawing_requests.csv", "request_id"),   # 27 December 2026, drawings.py
    "site_visit_drawing_changes": ("drawings.csv", "drawing_id"),
    "site_visit_approve_drawing": ("drawings.csv", "drawing_id"),
    "site_visit_accept_time": ("site_visits.csv", "visit_id"),   # 27 December 2026, visit_time.py
    "site_visit_another_time": ("site_visits.csv", "visit_id"),
    "site_visit_cancel_request": ("site_visits.csv", "visit_id"),
    "consultation_another_time": ("consultations.csv", "consultation_id"),   # 31 December 2026, new_time.py
    "consultation_keep_time": ("consultations.csv", "consultation_id"),
    "site_visit_keep_time": ("site_visits.csv", "visit_id"),
}
UNREADABLE = ("The record of what was already done cannot be read right now, so nothing was saved. The Build Smart "
              "team was told. Please try again later.")


def new_key() -> str:
    return "".join(secrets.choice(KEY_LETTERS) for _ in range(20))


def path() -> Path:
    return Path(tools.DATA_DIR) / FILE_NAME


def _now() -> datetime:
    return limits.clock.now()


def _moment(text):
    try:
        moment = datetime.fromisoformat(str(text))
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def _valid(data) -> bool:
    return (isinstance(data, dict) and data.get("version") == VERSION and isinstance(data.get("keys"), dict)
            and all(isinstance(k, str) and isinstance(v, dict) and isinstance(v.get("step"), str)
                    for k, v in data["keys"].items()))


def _load():
    """(data, problem). Call only inside tools.data_lock(). A missing file is an empty record; a file that cannot be
    read is a problem (lesson 23: never guess that nothing was done)."""
    try:
        data = json.loads(path().read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"version": VERSION, "keys": {}}, ""
    except (OSError, ValueError):
        return None, "unreadable"
    return (data, "") if _valid(data) else (None, "unreadable")


def _save(data: dict) -> None:
    safe_files.write_text(path(), json.dumps(data, indent=1, sort_keys=True))


def _unreadable() -> dict:
    error_path.record("bad_data", f"The once-only record ({FILE_NAME}) could not be read.",
                      "The write was refused, nothing was saved; the team can reset the demo data.", saved=False)
    return tools.error(UNREADABLE)


def run(key: str, step: str, args: dict, runner, chat_ref: str = "") -> dict:
    """
    The write once per key. Inside one data lock: a key already recorded gives {"ok": True, "already_done": True, "step",
    "record_id"} and runs nothing; otherwise runner(step, args) runs, and when it is ok the key is recorded. A refused
    write records nothing, so the person can try again.
    The key is noted as "started" before the first write (26 December 2026): when the program stopped in the middle, the
    same key finds its record and adds only what is missing (tools.finish_saved), and nothing is saved twice.
    """
    with tools.data_lock():
        data, problem = _load()
        if problem:
            return _unreadable()
        finished = _finish(data, key, step, args, chat_ref)
        if finished:
            return finished
        entry = data["keys"].get(key)
        if entry is not None and entry.get("started") and entry.get("step") == step:
            entry = None   # nothing was saved yet: the step runs as usual
        if entry is not None:
            if entry.get("cancelled"):   # phase 9c: replaced or closed on the screen
                return tools.error("That request was changed or closed, so nothing was saved. Ask for it again.")
            if entry.get("step") != step:
                return tools.error("This confirmation was already used for another action, so nothing was saved. "
                                   "Ask for it again.")
            return {"ok": True, "already_done": True, "step": step, "record_id": str(entry.get("record_id") or "")}
        expects = tools.record_to_be(step, args) if step in RECORDS else ""
        data["keys"][key] = {"step": step, "chat": str(chat_ref or ""), "record_id": "", "expects": expects,
                             "done_at": _now().isoformat(), "steps": {}, "started": True}
        try:
            _save(data)
        except OSError:
            pass   # as before: the write goes on, and the tool's own rule meets a second press
        result = runner(step, args)
        if result.get("ok"):
            _done(data, key, step, str(result.get(RECORDS.get(step, ("", ""))[1]) or expects), chat_ref)
        else:
            del data["keys"][key]
            try:
                _save(data)
            except OSError:
                pass   # still "started": the next press finds no record and runs the step again
        return result


def _finish(data: dict, key: str, step: str, args: dict, chat_ref: str) -> dict | None:
    """A key that only started and whose record is there: what is missing is added, and the key counts as used. Else None. The
    caller holds the data lock."""
    entry = data["keys"].get(key) or {}
    if not (entry.get("started") and entry.get("step") == step and tools.finish_saved(step, args, str(entry.get("expects") or ""))):
        return None
    return _done(data, key, step, str(entry["expects"]), chat_ref) | {"already_done": True, "step": step}


def _done(data: dict, key: str, step: str, record_id: str, chat_ref: str) -> dict:
    """Record the key as used. The caller holds the data lock."""
    data["keys"][key] = {"step": step, "chat": str(chat_ref or ""), "record_id": record_id, "done_at": _now().isoformat(), "steps": {}}
    try:
        _save(data)
    except OSError as problem:   # the record exists but its key could not be kept: the tool's own rule holds
        error_path.record("file_not_saved", f"The once-only record could not be saved: {problem}",
                          "The request was saved; pressing Yes again meets the tool's own duplicate rule.",
                          saved=True)
    return {"ok": True, "record_id": record_id}


def finish_started(key: str, step: str, args: dict, chat_ref: str = "") -> dict | None:
    """What a stopped server left half saved under this key is finished: the same answer as a second press of its Yes. None when
    nothing of it is saved (the key stays as it is), or the key was never started."""
    return _settle(key, step, chat_ref, args, close=False)


def cancel(key: str, step: str, chat_ref: str, args: dict) -> dict | None:
    """
    Phase 9c (P11): a card that was replaced or closed with a No. Its key is recorded as cancelled, so a Yes from an old
    tab or a restored card saves nothing. A key already used stays as it is.
    A key that only started (the server stopped in the middle): when its record is there, it is finished and the answer says
    that it was already saved, for the person; when nothing is there, the key is cancelled like any other.
    """
    return _settle(key, step, chat_ref, args, close=True)


def _settle(key: str, step: str, chat_ref: str, args: dict, close: bool) -> dict | None:
    if not key:
        return None
    with tools.data_lock():   # one lock for the look and the change: the server cannot save in between
        data, problem = _load()
        if problem:
            return None
        finished = _finish(data, key, step, args or {}, chat_ref)
        entry = data["keys"].get(key)
        if close and not finished and (entry is None or entry.get("started")):
            data["keys"][key] = {"step": step, "chat": str(chat_ref or ""), "record_id": "", "done_at": _now().isoformat(),
                                 "steps": {}, "cancelled": True}
            try:
                _save(data)
            except OSError:
                pass   # the card is gone from this screen anyway
    if finished and step in email_approval.EMAIL_TOOLS:
        told = send_email_once(key, finished["record_id"])
        if told:
            finished["architect_told"] = told["message"]
    return finished


def claim_step(key: str, name: str) -> bool:
    """True when this press must do the step (send the email): nobody did it, or an earlier claim is older than
    CLAIM_SECONDS and never finished. False when it is done or someone is doing it right now."""
    with tools.data_lock():
        data, problem = _load()
        entry = (data or {}).get("keys", {}).get(key)
        if problem or entry is None:
            return False   # no key, nothing to claim: the caller has no once-only record (old card)
        state = entry.setdefault("steps", {}).get(name)
        if state:
            if state.get("state") == "done":
                return False
            taken = _moment(state.get("at"))
            if taken is not None and _now() - taken < timedelta(seconds=CLAIM_SECONDS):
                return False
        entry["steps"][name] = {"state": "sending", "at": _now().isoformat()}
        try:
            _save(data)
        except OSError:
            return False   # cannot record the claim: better no email than two
        return True


def finish_step(key: str, name: str, status: str = "") -> None:
    """Mark a claimed step done (with how it ended: sent, outbox or failed), so it is never done again."""
    with tools.data_lock():
        data, problem = _load()
        entry = (data or {}).get("keys", {}).get(key)
        if problem or entry is None:
            return
        entry.setdefault("steps", {})[name] = {"state": "done", "at": _now().isoformat(), "status": str(status)[:20]}
        try:
            _save(data)
        except OSError:
            pass


def entry(key: str) -> dict | None:
    """What is recorded for a key, or None. A key that only started is not done: the next press goes on with it."""
    with tools.data_lock():
        data, problem = _load()
        found = None if problem else data["keys"].get(key)
        return None if (found or {}).get("started") else found


def used_for(key: str, step: str) -> bool:
    """This key has already saved this step, or was in the middle of it when the program stopped."""
    with tools.data_lock():
        data, problem = _load()
    found = {} if problem else data["keys"].get(key) or {}
    return found.get("step") == step and not found.get("cancelled")


def send_email_once(key: str, visit_id: str):
    """
    The email to the architect of a site visit, once per key: claimed inside the data lock before it is sent and marked
    done after, so two presses at the same moment send one email, and a press after a restart sends it only if it never
    went out. None when someone else has it. Without a key: it is sent as before.
    """
    if not email_approval.asks_the_architect(visit_id):
        return None   # another time for a visit that is approved: it stays approved, and that wish is answered on the architect side (new_time.py)
    if not key:
        return email_approval.send_request_email(visit_id)
    if not claim_step(key, "email"):
        return None
    told = {"status": "failed", "message": email_approval.TOLD["failed"]}
    try:
        told = email_approval.send_request_email(visit_id)
    finally:
        finish_step(key, "email", told.get("status", "failed"))
    return told


def chat_of(step: str, record_id: str) -> str:
    """The label of the chat in which this record was made with a Yes, or '' (made elsewhere, or not known any more)."""
    with tools.data_lock():
        data, problem = _load()
    return next((str(item.get("chat") or "") for item in ({} if problem else data["keys"]).values()
                 if record_id and item["step"] == step and item.get("record_id") == record_id), "")


def set_chat(step: str, record_id: str, chat_ref: str) -> bool:
    """From now on this is the chat of the record: Open had to start a new one, because the first is gone or never was (26 December
    2026). A record made without a Yes card gets an entry of its own. Nothing is written when the file cannot be read."""
    if not (step in RECORDS and record_id and chat_ref):
        return False
    with tools.data_lock():
        data, problem = _load()
        if problem:
            return False
        mine = [item for item in data["keys"].values() if item["step"] == step and item.get("record_id") == record_id]
        for item in mine:
            item["chat"] = str(chat_ref)
        if not mine:
            data["keys"][new_key()] = {"step": step, "chat": str(chat_ref), "record_id": record_id, "done_at": _now().isoformat(),
                                       "steps": {}}
        try:
            _save(data)
        except OSError:
            return False   # the record is still shown; the next Open starts a new chat again
        return True


def purge_keys(live_chats, min_age_seconds: float) -> int:
    """Drop a key only when it is at least min_age_seconds old AND its chat is gone (not in live_chats). A key with no
    chat (a terminal run) follows the age alone. Returns how many were dropped."""
    with tools.data_lock():
        data, problem = _load()
        if problem or not data["keys"]:
            return 0
        now, dropped = _now(), []
        for key, item in data["keys"].items():
            made = _moment(item.get("done_at"))
            old = made is None or (now - made).total_seconds() >= min_age_seconds
            if old and (not item.get("chat") or item["chat"] not in live_chats):
                dropped.append(key)
        for key in dropped:
            del data["keys"][key]
        if dropped:
            try:
                _save(data)
            except OSError:
                return 0
        return len(dropped)


def clear() -> None:
    """The demo reset: every key goes (the records they point to are gone too)."""
    with tools.data_lock():
        try:
            path().unlink()
        except FileNotFoundError:
            pass
        except OSError:
            pass
