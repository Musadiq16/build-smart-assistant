# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Which Slack person belongs to which Build Smart account (26 December 2026). No Slack and no Streamlit here: the page makes
the code, the bot (slack_bot.py) uses it.

    new_code(me)               the page: a code for this homeowner, for 10 minutes and one use
    use_code(who, code, ...)   the bot: the person typed it in Slack, so this Slack person is that homeowner from now on
    person(who)                the bot, with every message: the account behind this Slack person, while the login still fits
    of(me)                     the page: the connection of this account, or None
    cut(who), cut_account(me)  the connection ends

A password is never typed in Slack. The proof is the code: only a person who is logged in on the page sees it. The file keeps
only a hash of a code, and only a hash of the login's fingerprint (accounts.mark_of): when the password is changed or reset,
or the ID is in other hands, the fingerprint is another one and the connection is over. The server checks the fingerprint once
more with every call. One account has one Slack person, and the other way round.

who is "TEAM:USER", the two ids Slack itself gives with every message; a person cannot choose them.
"""
import hashlib
import hmac
import json
import secrets
import time
from datetime import datetime, timedelta
from pathlib import Path

import accounts
import activity
import limits
import safe_files
import tools

FILE = ".slack_links.json"
LETTERS = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"   # no I, O, 0 or 1: they look alike
CODE_LENGTH = 8
CODE_MINUTES = 10
WRONG_TRIES, WRONG_MINUTES = 5, 5              # as at the login
DAYS_WITHOUT_USE = 30


def path() -> Path:
    return Path(tools.DATA_DIR) / FILE


def _now() -> datetime:
    return limits.clock.now()


def _moment(text) -> datetime | None:
    try:
        return datetime.fromisoformat(str(text))
    except ValueError:
        return None


def _hash(kind: str, value: str) -> str:
    return hashlib.sha256(f"build smart slack {kind} {value}".encode("utf-8")).hexdigest()


def _empty() -> dict:
    return {"codes": {}, "links": {}, "tries": {}}


def _read() -> dict:
    """The file. Missing or broken: nothing at all, and a person connects once more. Held by another program (Windows): OSError, so
    nobody is told that they are not connected, and nothing is written over what is in it."""
    for last in (False, False, True):
        try:
            data = json.loads(path().read_text(encoding="utf-8"))
            break
        except (FileNotFoundError, ValueError):
            return _empty()
        except OSError:
            if last:
                raise
            time.sleep(0.1)
    if not isinstance(data, dict) or not all(isinstance(data.get(part), dict) for part in _empty()):
        return _empty()
    return data


def _write(data: dict) -> None:
    """Old codes and old wrong tries go with every write."""
    now = _now()
    data["codes"] = {key: code for key, code in data["codes"].items() if (until := _moment(code.get("until"))) and until > now}
    since = now - timedelta(minutes=WRONG_MINUTES)
    data["tries"] = {who: kept for who, times in data["tries"].items() if (kept := [t for t in times if (m := _moment(t)) and m > since])}
    safe_files.write_text(path(), json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True))


def tidy(code) -> str:
    """'7k4m 92qx' and '7K4M-92QX' are the same code."""
    return "".join(c for c in str(code or "").upper() if c.isalnum())


# ---------- the page ----------
def new_code(me) -> str:
    """A new code for this homeowner ('7K4M-92QX'); an older one of the same person stops working. '' when it cannot be saved."""
    if me is None or me.role != "homeowner" or not accounts.mark_now(me):
        return ""
    code = "".join(secrets.choice(LETTERS) for _ in range(CODE_LENGTH))
    try:
        with tools.data_lock():
            data = _read()
            data["codes"] = {key: old for key, old in data["codes"].items() if old.get("id") != me.id}
            data["codes"][_hash("code", code)] = {"id": me.id, "print": _hash("login", accounts.mark_now(me)),
                                                  "until": (_now() + timedelta(minutes=CODE_MINUTES)).isoformat()}
            _write(data)
    except OSError:
        return ""
    return f"{code[:4]}-{code[4:]}"


def of(me) -> dict | None:
    """The connection of this account as the page shows it: {"slack_name", "since"}, or None."""
    try:
        links = _read()["links"].values()
    except OSError:
        return None
    for link in links:
        if me is not None and me.role == "homeowner" and link.get("id") == me.id and _still(link, me)[0]:
            return {"slack_name": link.get("slack_name", ""), "since": link.get("since", "")}
    return None


def cut_account(me) -> bool:
    """The person pressed Disconnect on the page."""
    return _cut(lambda who, link: link.get("id") == me.id, me)


# ---------- the bot ----------
def use_code(who: str, code: str, slack_name: str = "", channel: str = "", language: str = "english"):
    """
    (the homeowner, "") when the code is right: this Slack person is that homeowner from now on. Else (None, why): "wrong" (no
    such code, too old, used, or the password changed since), "wait" (five wrong codes in five minutes) or "busy" (the accounts
    or this file cannot be read or written at this moment).
    """
    code = tidy(code)
    try:
        with tools.data_lock():
            data, now = _read(), _now()
            since = now - timedelta(minutes=WRONG_MINUTES)
            tries = [t for t in data["tries"].get(who, []) if (m := _moment(t)) and m > since]
            if len(tries) >= WRONG_TRIES:
                return None, "wait"
            found = next((key for key in data["codes"] if hmac.compare_digest(key, _hash("code", code))), None)
            entry = data["codes"].get(found) if found else None
            until = _moment((entry or {}).get("until"))
            me, known = _homeowner(entry["id"]) if entry and until and until > now else (None, True)
            mark, sure = accounts.login_now(me) if me else ("", True)
            if not known or not sure:   # nobody can say right now: a right code is not called wrong, and it still works in a minute
                return None, "busy"
            if me is None or _hash("login", mark) != entry["print"]:
                data["tries"][who] = [*tries, now.isoformat()]
                _write(data)
                return None, "wrong"
            data["codes"].pop(found)
            data["tries"].pop(who, None)
            data["links"] = {key: link for key, link in data["links"].items() if key != who and link.get("id") != me.id}
            data["links"][who] = {"id": me.id, "print": entry["print"], "slack_name": str(slack_name)[:80], "channel": str(channel),
                                  "since": now.isoformat(), "used": now.isoformat(), "language": language,
                                  "notice": _newest_notice(me), "chat": int(now.timestamp() * 1000)}   # never the number of an older chat
            _write(data)
    except OSError:
        return None, "busy"
    activity.record("slack_connected", "done", kind="access", role=me.role, name=me.name, record_id=me.id, account_id=me.id)
    return accounts.Identity(me.role, me.id, me.name, mark), ""


def person(who: str, only_look: bool = False):
    """
    (the homeowner with the fingerprint of the login, "") or (None, why): "none" (not connected), "ended" (the password or the
    account changed, or 30 days without use; the connection is removed) or "busy" (the accounts cannot be read right now).
    only_look: nothing is removed, so the person's next message still hears why.
    """
    try:
        link = _read()["links"].get(who)
    except OSError:
        return None, "busy"
    if not link:
        return None, "none"
    me, known = _homeowner(link.get("id"))
    mark = ""
    if known:
        mark, known = _still(link, me)
    if mark:   # the very fingerprint that was compared: the server refuses it when the password changes in this moment
        return accounts.Identity(me.role, me.id, me.name, mark), ""
    if not known:
        return None, "busy"
    if only_look:
        return None, "ended"
    _cut(lambda key, old: key == who, me or accounts.Identity("homeowner", link.get("id", ""), ""), "the login changed, or it was not used")
    return None, "ended"


def link_of(who: str) -> dict:
    """The channel, the language, the last notice sent (its number, and when) and the number of the chat. OSError: not to be read
    right now."""
    return dict(_read()["links"].get(who) or {})


def everybody() -> list[tuple[str, dict]]:
    return [(who, dict(link)) for who, link in _read()["links"].items()]


def note(who: str, **values) -> bool:
    """Remember something about a connection (language, notice, chat, used). Nothing is written when nothing changes. False: it could
    not be written right now (another program holds the file)."""
    try:
        with tools.data_lock():
            data = _read()
            link = data["links"].get(who)
            if link and any(link.get(key) != value for key, value in values.items()):
                link.update(values)
                _write(data)
        return True
    except OSError:
        return False


def used_now(who: str) -> None:
    """The connection was used today (for the 30 days). One write a day."""
    try:
        used = _moment(link_of(who).get("used"))
    except OSError:
        return   # the next message
    if used is None or _now() - used > timedelta(days=1):
        note(who, used=_now().isoformat())


def cut(who: str, me) -> bool:
    """The person wrote "disconnect" in Slack."""
    return _cut(lambda key, link: key == who, me)


# ---------- inside ----------
def _homeowner(homeowner_id):
    """(the homeowner or None, do we know it). Not known: the accounts file cannot be read right now."""
    try:
        row = accounts.homeowner_by_id(homeowner_id) if homeowner_id else None
    except OSError:
        return None, False
    return (accounts.homeowner_identity(row) if row else None), True


def _still(link: dict, me) -> tuple[str, bool]:
    """(the fingerprint of the login while this connection still belongs to it, else ""; do we know it). Not known: the accounts
    cannot be read right now."""
    used = _moment(link.get("used"))
    if me is None or used is None or _now() - used > timedelta(days=DAYS_WITHOUT_USE):
        return "", True
    now, known = accounts.login_now(me)
    return (now if now and hmac.compare_digest(_hash("login", now), str(link.get("print"))) else ""), known


def _newest_notice(me) -> int:
    """The number of the person's newest notice: only what comes after the connection is sent to Slack."""
    import updates
    return updates.news_since(me, None)[1]


def _cut(which, me, reason: str = "") -> bool:
    try:
        with tools.data_lock():
            data = _read()
            kept = {who: link for who, link in data["links"].items() if not which(who, link)}
            if len(kept) == len(data["links"]):
                return False
            data["links"] = kept
            _write(data)
    except OSError:
        return False
    activity.record("slack_disconnected", "done", kind="access", role=me.role, name=me.name, record_id=me.id, account_id=me.id,
                    reason=reason)
    return True
