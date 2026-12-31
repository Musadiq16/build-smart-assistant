# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Phase 8b: saved state. The chat survives a page refresh and a restart (the class's save_state, S27).

No Streamlit here, so the Slack bot and the MCP server can use the same module.

    save(chat_id, history, messages, limit_key, owner)   one file per chat in data/chats/, written to a temporary file and
                                                  then replaced in one step, so a crash never leaves half a file
    load(chat_id, owner)                          (state, problem): the chat, or why it cannot be opened ("missing",
                                                  "old", "broken"); never a crash
    door="slack" (save, load)                     a chat in Slack: the page never lists or opens it, so the two never write
                                                  into one file (the page keeps its chat in memory). The records are shared.
    id_of(label, owner)                           the link id of a saved chat, for its owner only (Open on an update, My chats)
    mine(owner)                                   My chats: this account's saved chats, newest first, with a date and a title
    delete(chat_id), purge()                      Forget me; and every saved chat older than 7 days (with its once-only keys)
    forget_phrase(text)                           "forget me" in English, Roman Urdu or Urdu script (a short message only)

Phase 9b (S1): a chat belongs to the account that made it (owner_id, the homeowner's ID, saved inside the file). load()
opens it only for that account: another account, nobody signed in, or an old chat with no owner gets the same answer as
a chat that does not exist ("missing"), so a link opened by someone else tells them nothing.

The chat id is the key to the chat: 32 random hex digits (128 bits) in the page link (?chat=...). The link alone no longer
opens it (the owner must be signed in), and the id is never written in clear anywhere: the file is named by a hash of it
(guard_rails.chat_label), the logs and the limit counter see only a hash, and an id that is not exactly 32 lowercase hex digits
is ignored, so no path trick can reach another file. An id with no saved file is never adopted either (nobody can choose an id).
Class of 24 December 2026: the file keeps the id sealed ("link"), so that the app can bring its owner back to the chat. It is
sealed with a key made from the server's secret and the chat's label, so the file alone does not give it away.

What is saved: the history Gemini sees, the messages the screen shows (with the waiting Yes card), the chat's limit key.
Redact and the key patterns run only on human text, field by field, before the objects are written: message text, tool
inputs and tool results. A thought signature or any other opaque field is never touched, and never the finished JSON.

Locks: this module takes only the chats folder's lock (never the data lock while holding it). purge() finishes the chat
files, lets the lock go, and only then drops the once-only keys (data lock). No code holds two folder locks.
"""
import hashlib
import hmac
import json
import os
import re
import secrets
from datetime import datetime
from pathlib import Path

from google.genai import types

import guard_rails
import limits
import safe_files
import secrets_check
import tools

DIR_NAME = "chats"
VERSION = 1
DEFAULT_DAYS = 7
MAX_BYTES = 20 * 1024 * 1024   # a saved chat bigger than this is not read (broken)
HEAD_BYTES = 400               # the start of a file, with its owner (save() writes the owner before the chat)
TITLE_LENGTH = 60
ID_RE = re.compile(r"[0-9a-f]{32}")
LABEL_RE = re.compile(r"[0-9a-f]{12}")
SEAL_LABEL = b"Build Smart chat link key, version 1"   # its own key, made from the app's secret (like the log's key)


def valid_id(text) -> bool:
    """Exactly 32 lowercase hex digits, nothing else (no path, no dots, no spaces, no end-of-line)."""
    return isinstance(text, str) and len(text) == 32 and ID_RE.fullmatch(text) is not None


def new_id() -> str:
    return guard_rails.new_chat_id()


def new_limit_key() -> str:
    """The key of this person's limits (hourly, 10 seconds): 12 hex digits, so the guard log shows it as it is. It lives in
    the saved chat, so a refresh and New chat keep it. It is not the chat link and opens nothing."""
    return secrets.token_hex(6)


def folder() -> Path:
    return Path(tools.DATA_DIR) / DIR_NAME


def label(chat_id) -> str:
    """What names the chat everywhere except the link: 12 hex digits of a hash. Never leads back to the id."""
    return guard_rails.chat_label(chat_id)


def file_of(chat_id) -> Path:
    return folder() / f"{label(chat_id)}.json"


def _sealed(chat_id: str, name: str) -> str:
    """The id with the key of this chat's label over it; done twice, it is the id again."""
    import email_approval   # here, not at the top: it imports the data modules
    secret = hmac.new(email_approval.secret(), SEAL_LABEL, hashlib.sha256).digest()
    key = hmac.new(secret, name.encode("utf-8"), hashlib.sha256).digest()
    return bytes(a ^ b for a, b in zip(bytes.fromhex(chat_id), key)).hex()


def _sealed_or_nothing(chat_id: str) -> str:
    try:
        return _sealed(chat_id, label(chat_id))
    except Exception:   # noqa: BLE001  (no secret now: the chat is saved all the same, only not found from an update)
        return ""


def id_of(name, owner) -> str:
    """The link id of the saved chat with this label, for the account that owns it, or ''. A chat saved before the sealed id
    has none until it is saved again."""
    if not isinstance(name, str) or not LABEL_RE.fullmatch(name) or not owner:
        return ""
    try:
        raw = json.loads((folder() / f"{name}.json").read_text(encoding="utf-8"))
        mine_here = raw.get("owner_id") == owner and not raw.get("door")
        chat_id = _sealed(raw["link"], name) if mine_here and valid_id(raw.get("link")) else ""
    except Exception:   # noqa: BLE001  (gone, half-written or edited: there is no such chat)
        return ""
    return chat_id if valid_id(chat_id) and label(chat_id) == name else ""


def _title(messages: list) -> str:
    """What a chat is called: the first message of the person; in a chat where only an update was opened, that line. Cut at a word."""
    said = [m for m in messages if str(m.get("text") or "").strip()]
    first = next((m for m in said if m.get("role") == "user"), said[0] if said else {})
    words = " ".join(str(first.get("text") or "").split())
    return words if len(words) <= TITLE_LENGTH else (words[:TITLE_LENGTH].rsplit(" ", 1)[0] + "…")


def mine(owner) -> list[dict]:
    """
    My chats: the saved chats of this account that can still be opened, newest first: {"label", "saved_at" (local time, as the
    records write it), "title"}. The link id is not in it. A chat with nothing in it has no line, and one from before the sealed id
    joins when it is saved again. The start of a file says whose chat it is, so nobody else's chat is read further than that.
    """
    if not owner or not folder().is_dir():
        return []
    found, now, mark = [], _now().timestamp(), f'"owner_id": {json.dumps(str(owner))}'.encode("utf-8")
    for path in folder().glob("*.json"):
        try:
            stat = path.stat()
            if not LABEL_RE.fullmatch(path.stem) or stat.st_size > MAX_BYTES or now - stat.st_mtime > days() * 86400:
                continue
            with path.open("rb") as file:
                if mark not in file.read(HEAD_BYTES):
                    continue
            raw = json.loads(path.read_text(encoding="utf-8"))
            title = _title(raw["messages"])
            if title and id_of(path.stem, owner):
                found.append((datetime.fromisoformat(raw["saved_at"]), path.stem, title))
        except Exception:   # noqa: BLE001  (gone, half-written or edited: the other chats are still shown)
            continue
    return [{"label": name, "saved_at": saved.astimezone(limits.PAKISTAN).strftime("%Y-%m-%d %H:%M"), "title": title}
            for saved, name, title in sorted(found, reverse=True)]


def days() -> int:
    """How long a saved chat is kept (BUILD_SMART_CHAT_DAYS, default 7). A value that is not a whole number above 0 is ignored."""
    raw = str(os.environ.get("BUILD_SMART_CHAT_DAYS", "")).strip()
    return int(raw) if raw.isascii() and raw.isdecimal() and int(raw) > 0 else DEFAULT_DAYS


# ---------- what is written: human text cleaned, nothing else touched ----------
def _text(value: str) -> str:
    hidden, _ = guard_rails.redacted(value)
    return secrets_check.hide_keys(hidden, guard_rails.LABELS["key"]["english"])


def _clean(value):
    """Every string inside a plain structure cleaned; keys, numbers and other values as they are."""
    if isinstance(value, str):
        return _text(value)
    if isinstance(value, dict):
        return {key: _clean(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_clean(item) for item in value]
    return value


def _clean_content(content: types.Content) -> types.Content:
    """A copy of one chat memory entry with its message text, tool inputs and tool results cleaned. Thought parts,
    thought signatures and every other field stay exactly as they are."""
    copy = content.model_copy(deep=True)
    for part in copy.parts or []:
        if part.text and not part.thought:
            part.text = _text(part.text)
        if part.function_call is not None and part.function_call.args:
            part.function_call.args = _clean(dict(part.function_call.args))
        if part.function_response is not None and part.function_response.response:
            part.function_response.response = _clean(dict(part.function_response.response))
    return copy


def _now():
    return limits.clock.now()


def save(chat_id, history, messages, limit_key, owner, door: str = "") -> bool:
    """Write the chat. True when saved. A problem (a file open in another program, a full disk) never stops the chat."""
    if not valid_id(chat_id) or not owner:
        return False
    try:
        state = {"version": VERSION, "saved_at": _now().isoformat(), "owner_id": str(owner), **({"door": door} if door else {}),
                 "limit_key": str(limit_key or ""), "link": _sealed_or_nothing(chat_id),
                 "history": [_clean_content(c).model_dump(mode="json", exclude_none=True) for c in history],
                 "messages": json.loads(json.dumps(_clean(list(messages)), default=str))}
        data = json.dumps(state, ensure_ascii=False).encode("utf-8")
        target = file_of(chat_id)
        target.parent.mkdir(parents=True, exist_ok=True)
        with safe_files.locked(target.parent):
            safe_files.write_bytes(target, data)
        return True
    except Exception:   # noqa: BLE001  (the saved chat is never a reason to stop a chat)
        return False


def load(chat_id, owner, door: str = ""):
    """(state, problem). state = {"history": [Content], "messages": [dict], "limit_key": str} or None; problem is
    "" when it opened, "missing" (no such chat), "old" (kept longer than the limit) or "broken" (cannot be read)."""
    if not valid_id(chat_id) or not owner:
        return None, "missing"
    target = file_of(chat_id)
    try:
        stat = target.stat()
    except OSError:
        return None, "missing"
    if _now().timestamp() - stat.st_mtime > days() * 86400:
        return None, "old"
    try:
        if stat.st_size > MAX_BYTES:
            return None, "broken"
        raw = json.loads(target.read_text(encoding="utf-8"))
        if (not isinstance(raw, dict) or raw.get("version") != VERSION or not isinstance(raw.get("history"), list)
                or not isinstance(raw.get("messages"), list) or not all(isinstance(m, dict) for m in raw["messages"])
                or not isinstance(raw.get("limit_key"), str)):
            return None, "broken"
        if raw.get("owner_id") != owner or raw.get("door", "") != door:
            return None, "missing"   # phase 9b: someone else's chat, an old one with no owner, one of the other door: as if not there
        history = [types.Content.model_validate_json(json.dumps(item)) for item in raw["history"]]
        return {"history": history, "messages": raw["messages"], "limit_key": raw["limit_key"]}, ""
    except Exception:   # noqa: BLE001  (a half-written or edited file: a new chat, never a crash)
        return None, "broken"


def delete(chat_id) -> bool:
    """Forget me: remove this chat's saved file. True when a file was removed."""
    if not valid_id(chat_id) or not folder().is_dir():
        return False
    try:
        with safe_files.locked(folder()):
            file_of(chat_id).unlink()
        return True
    except OSError:
        return False


def clear_all() -> int:
    """The demo reset: every saved chat goes. Returns how many files were removed."""
    count = 0
    base = folder()
    if not base.is_dir():
        return 0
    with safe_files.locked(base):
        for path in base.iterdir():
            if path.is_file() and (re.fullmatch(r"[0-9a-f]{12}\.json", path.name) or path.suffix == ".tmp"):
                try:
                    path.unlink()
                    count += 1
                except OSError:
                    pass
    return count


def purge() -> dict:
    """
    Saved chats not used for more than the limit (7 days) are removed. Then, with the chats' lock let go, the
    once-only keys that are old enough and whose chat is gone (once_only.purge_keys), never a key before its chat.
    """
    removed, live = 0, set()
    base = folder()
    if base.is_dir():
        now = _now().timestamp()
        with safe_files.locked(base):
            for path in base.iterdir():
                if not path.is_file():
                    continue
                try:
                    age = now - path.stat().st_mtime
                    if path.suffix == ".tmp":   # a write that was cut off long ago
                        if age > 3600:
                            path.unlink()
                    elif age > days() * 86400:
                        path.unlink()
                        removed += 1
                    elif re.fullmatch(r"[0-9a-f]{12}\.json", path.name):
                        live.add(path.stem)
                except OSError:
                    pass
    import once_only   # here: once_only needs tools' data lock, and this module must not hold two locks
    return {"chats_removed": removed, "keys_removed": once_only.purge_keys(live, days() * 86400)}


# ---------- "forget me" ----------
_NEGATIONS = {"not", "no", "never", "dont", "don't", "don’t", "nahi", "nahin", "mat", "نہ", "نہیں", "مت"}
_FORGET = [
    re.compile(r"\bforget\s+(?:about\s+)?me\b", re.IGNORECASE),
    re.compile(r"\bmujhe\s+(?:bhool|bhul|bhula)\s+(?:jao|jaao|jaiye|jaiyeh|jayen|jaen|do|dein|den|dijiye)\b",
               re.IGNORECASE),
    re.compile(r"مجھے\s+(?:بھول\s+(?:جاؤ|جاو|جائیں|جائیے)|بھلا\s+(?:دو|دیں|دیجیے))"),
]


def forget_phrase(text) -> bool:
    """
    True when the message is a request to forget the person: "forget me" (English), "mujhe bhool jao" (Roman Urdu) or
    "مجھے بھول جاؤ" (Urdu script). Only a short message (6 words or fewer) with no question and no "not": "I forgot my
    booking date", "don't forget me" and "forget me not" are ordinary messages.
    """
    text = str(text or "").strip()
    words = re.findall(r"[\w'’]+", text.lower())
    if not text or len(words) > 6 or "?" in text or "؟" in text or any(w in _NEGATIONS for w in words):
        return False
    return any(pattern.search(text) for pattern in _FORGET)
