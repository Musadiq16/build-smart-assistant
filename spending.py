# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
The tokens Gemini used, and what they would cost on the paid plan (class of 24 December 2026; the prices are in prices.py). No
Streamlit here.

    add(model, tokens_in, tokens_out)   after every Gemini answer (agent.ask_gemini) and every rulebook search (rag.py)
    summary()                           today, the last 7 days, per account, per model, per day and the average of a chat
    times()                             per Gemini request, last 7 days: usual time, slow time, share of failed requests

The counts are in data/.gemini_spend.json (never in git), changed only in the data lock. An account is there as the same hash as
in the limits, and a chat as the hash that names its file: never the link id, because the link opens the chat. A day is Gemini's
day (midnight US Pacific time), as in the limits, and 35 days are kept.

Two numbers are estimates and are marked so: the days before the counting began come from the call log (logs/gemini_calls.csv,
no searches, no accounts and chats; a request logged without its tokens counts with the average of the others), and a rulebook
search, whose answer names no tokens, counts 4 characters as one token.
"""
import csv
import functools
import json
import math
import re
import statistics
from datetime import date, datetime, timedelta
from pathlib import Path

import guard_rails
import limits
import prices
import safe_files
import tools

FILE_NAME = ".gemini_spend.json"
VERSION = 1
KEEP_DAYS, WEEK = 35, 7
CHARACTERS_PER_TOKEN = 4
HASH_RE = re.compile(r"[0-9a-f]{8,16}")


def path() -> Path:
    return Path(tools.DATA_DIR) / FILE_NAME


def _valid(data) -> bool:
    return (isinstance(data, dict) and data.get("version") == VERSION and limits._moment(str(data.get("since"))) is not None
            and isinstance(data.get("days"), dict) and all(
                isinstance(day, dict) and all(key.count("|") == 2 and isinstance(n, list) and len(n) == 3 and all(
                    isinstance(x, int) and x >= 0 for x in n) for key, n in day.items()) for day in data["days"].values()))


def _read() -> dict | None:
    """The counts, or None when there are none, or the file cannot be read (then the counting begins again, from the log)."""
    try:
        data = json.loads(path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if _valid(data) else None


def add(model: str, tokens_in: int, tokens_out: int, now=None) -> None:
    """
    Count one Gemini answer for its model, account and chat. tokens_out includes the thinking tokens. Call it before the answer goes
    to the call log: the log's rows from before the first count are the estimated ones. A count that cannot be written never stops
    a chat.
    """
    if not (tokens_in or tokens_out):
        return
    try:
        now, usage = limits._now(now), limits.turn.get()
        account = usage.account if usage is not None else ""
        chat = guard_rails.current_chat_ref()
        key = "|".join((re.sub(r"[^\w.-]", "", str(model))[:60], *(x if HASH_RE.fullmatch(x or "") else "" for x in (account, chat))))
        with tools.data_lock():
            data = _read() or {"version": VERSION, "since": now.replace(microsecond=0).isoformat(), "days": {}}
            today = limits.gemini_day(now)
            counted = data["days"].setdefault(today.isoformat(), {}).setdefault(key, [0, 0, 0])
            for place, number in enumerate((tokens_in, tokens_out, 1)):
                counted[place] += int(number)
            oldest = (today - timedelta(days=KEEP_DAYS)).isoformat()
            data["days"] = {day: used for day, used in data["days"].items() if day > oldest}
            safe_files.write_text(path(), json.dumps(data, indent=1, sort_keys=True))
    except Exception:   # noqa: BLE001  (the cost is only shown to the admin; it is never a reason to stop a chat)
        pass


def add_answer(model: str, response) -> None:
    tokens_in, tokens_out, _ = limits.usage_of(response)
    add(model, tokens_in, tokens_out)


def add_search(model: str, question: str) -> None:
    """One rulebook search: only the question goes to Gemini, and the answer does not say how many tokens it was."""
    add(model, math.ceil(len(question) / CHARACTERS_PER_TOKEN), 0)


# ---------- the call log ----------
def _log(first: date, last: date) -> tuple[dict, ...]:
    """The requests of these days in the call log: {"day", "at", "model", "ok", "seconds", "tokens": (in, out) or None}."""
    path = guard_rails.logs_dir() / guard_rails.CALL_LOG_NAME
    try:
        now = path.stat()
        return _log_rows(path, now.st_mtime_ns, now.st_size, first, last)
    except (OSError, ValueError, csv.Error):
        return ()


@functools.lru_cache(maxsize=4)   # the same file is read once: the panel asks twice in each refresh, and a month has 9,000 rows
def _log_rows(path: Path, changed: int, size: int, first: date, last: date) -> tuple[dict, ...]:
    found, oldest = [], (first - timedelta(days=1)).isoformat()   # one more day: the computer's date is not Gemini's
    with open(path, encoding="utf-8", newline="") as file:
        rows = [row for row in csv.DictReader(file) if (row.get("time") or "")[:10] >= oldest]
    for row in rows:
        try:
            at = datetime.fromisoformat(row["time"]).astimezone()   # the computer's own time
            seconds, ok = float(row["seconds"]), row["result"] == "ok"
        except (KeyError, TypeError, ValueError):
            continue
        numbers = [row.get(name) for name in ("input_tokens", "output_tokens", "thinking_tokens")]
        tokens = (int(numbers[0]), int(numbers[1]) + int(numbers[2])) if all(str(n or "").isdecimal() for n in numbers) else None
        day = limits.gemini_day(at)
        if first <= day <= last:
            found.append({"day": day, "at": at, "model": row.get("model") or "", "ok": ok, "seconds": seconds, "tokens": tokens})
    return tuple(found)


def _with_tokens(rows: list[dict]) -> list[dict]:
    """The answered requests, each with tokens: one logged without them gets the average of its model, else of all the others."""
    known = [r for r in rows if r["ok"] and r["tokens"]]

    def average(model: str) -> tuple:
        same = [r["tokens"] for r in known if r["model"] == model] or [r["tokens"] for r in known] or [(0, 0)]
        return tuple(round(statistics.fmean(t[i] for t in same)) for i in (0, 1))
    return [r if r["tokens"] else dict(r, tokens=average(r["model"])) for r in rows if r["ok"]]


# ---------- what the admin sees ----------
def _uses(now) -> tuple[list[tuple], date, datetime | None]:
    """((day, model, account, chat, in, out, requests, estimated) of the last 7 days, today, when the counting began)."""
    today = limits.gemini_day(now)
    first = today - timedelta(days=WEEK - 1)
    with tools.data_lock():
        data = _read()
    since = limits._moment(data["since"]) if data else None
    uses = [(date.fromisoformat(day), *key.split("|"), *numbers, False) for day, used in (data or {"days": {}})["days"].items()
            if first.isoformat() <= day <= today.isoformat() for key, numbers in used.items()]
    before = [r for r in _log(first, today) if since is None or r["at"] < since]   # only these, so an old day's estimate stays the same
    uses += [(r["day"], r["model"], "", "", *r["tokens"], 1, True) for r in _with_tokens(before)]
    return uses, today, since


def summary(now=None) -> dict:
    """
    What the last 7 days would cost on the paid plan, in US dollars. Models with no price are in "unknown" and in no sum.
    {"today", "week", "per_chat" (None before a chat was counted), "chats", "unknown": {model: requests}, "since": the first counted
    day, "accounts": {hash: (today, week)}, "models": [...], "days": [...]}
    """
    now = limits._now(now)
    uses, today, since = _uses(now)
    accounts, chats, unknown = {}, {}, {}
    models, days = {}, {today - timedelta(days=n): {"usd": 0.0, "requests": 0, "estimated": False} for n in range(WEEK)}
    for day, model, account, chat, tokens_in, tokens_out, requests, estimated in uses:
        dollars = prices.cost(model, tokens_in, tokens_out)
        line = models.setdefault(model, {"model": model, "requests": 0, "in": 0, "out": 0, "usd": None if dollars is None else 0.0})
        for name, number in (("requests", requests), ("in", tokens_in), ("out", tokens_out)):
            line[name] += number
        days[day]["requests"] += requests
        days[day]["estimated"] |= estimated
        if dollars is None:
            unknown[model] = unknown.get(model, 0) + requests
            continue
        line["usd"] += dollars
        days[day]["usd"] += dollars
        spent = accounts.setdefault(account, [0.0, 0.0])
        spent[0] += dollars if day == today else 0.0
        spent[1] += dollars
        if chat:
            chats[chat] = chats.get(chat, 0.0) + dollars
    return {"today": days[today]["usd"], "week": sum(d["usd"] for d in days.values()), "chats": len(chats),
            "per_chat": statistics.fmean(chats.values()) if chats else None, "unknown": unknown,
            "since": limits.gemini_day(since) if since else None, "accounts": {key: tuple(value) for key, value in accounts.items()},
            "models": sorted(models.values(), key=lambda m: -(m["usd"] or 0)),
            "days": [{"day": day, **numbers} for day, numbers in days.items()]}


def times(now=None) -> dict | None:
    """
    Per Gemini request of the last 7 days, from the call log: the usual time (the median) and the slow time (95 of 100 are faster) of
    the answered ones, in seconds, and how many failed. None when the log has none.
    """
    today = limits.gemini_day(limits._now(now))
    rows = _log(today - timedelta(days=WEEK - 1), today)
    took = sorted(r["seconds"] for r in rows if r["ok"])
    if not rows:
        return None
    return {"requests": len(rows), "failed": len(rows) - len(took), "usual": statistics.median(took) if took else None,
            "slow": took[math.ceil(0.95 * len(took)) - 1] if took else None}
