# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Phase 8a: the limits on Gemini use, in one place (review findings QUOTA and E1, Release 2's cost limit).

Four limits, so a public link cannot use up the Gemini quota:
  1. Per message (the cost limit): at most BUILD_SMART_CALLS_PER_MESSAGE Gemini answers and
     BUILD_SMART_TOKENS_PER_MESSAGE tokens in one turn. MAX_TOOL_TURNS in agent.py stays as well.
  2. Per chat session: at most BUILD_SMART_MESSAGES_PER_HOUR messages in any 60 minutes.
  3. For the whole app: at most BUILD_SMART_GEMINI_CALLS_PER_DAY requests to Gemini a day. The day starts
     at midnight US Pacific time, when Gemini's free daily quota resets (1 PM in Pakistan, 12 PM in summer).
  4. For one account: at most BUILD_SMART_GEMINI_CALLS_PER_ACCOUNT_PER_DAY requests a day (22 December 2026, QUOTA),
     with the same day and the same reset as the app's, so one account cannot use up the app's calls alone.
The rulebook searches that ask Gemini are counted apart from these calls: BUILD_SMART_SEARCHES_PER_DAY for the whole app and
BUILD_SMART_SEARCHES_PER_ACCOUNT_PER_DAY for one account (F12, 25 December 2026). After either one a search uses keywords only.

Every limit has a safe default below and can be changed in .env or in the Streamlit secrets; no secret
value is kept here. Every limit uses the real clock (clock.now), never the demo story's day, a session's
demo date or the program's fixed test date, so changing the demo date or resetting the demo moves no limit.

The app-wide count is kept in data/.gemini_usage.json and changed only inside the data lock
(tools.data_lock), so two sessions or two programs never lose a count. A demo reset does not touch it.
A session key is stored only as a short hash, never as it is (a Slack user ID, for example).

No Streamlit code here: the Slack bot of phase 7 uses the same functions with a Slack user ID as the
session key. The architect side and the admin panel never call Gemini, so they are never limited.
"""
import contextvars
import hashlib
import json
import math
import os
import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import safe_files
import tools

# ---------- the settings: a safe default each, changed in .env or the Streamlit secrets ----------
MESSAGES_PER_HOUR = "BUILD_SMART_MESSAGES_PER_HOUR"
GEMINI_CALLS_PER_DAY = "BUILD_SMART_GEMINI_CALLS_PER_DAY"
CALLS_PER_MESSAGE = "BUILD_SMART_CALLS_PER_MESSAGE"
TOKENS_PER_MESSAGE = "BUILD_SMART_TOKENS_PER_MESSAGE"
ACCOUNT_CALLS_PER_DAY = "BUILD_SMART_GEMINI_CALLS_PER_ACCOUNT_PER_DAY"   # QUOTA: one account's share of the app's day
SEARCHES_PER_DAY = "BUILD_SMART_SEARCHES_PER_DAY"   # phase 6: rulebook searches, apart from the chat's Gemini calls
ACCOUNT_SEARCHES_PER_DAY = "BUILD_SMART_SEARCHES_PER_ACCOUNT_PER_DAY"   # F12: one account's share of the app's searches
MESSAGES_PER_10_SECONDS = "BUILD_SMART_MESSAGES_PER_10_SECONDS"   # phase 8a (guards): the burst limit of one chat
DEFAULTS = {
    MESSAGES_PER_HOUR: 30,
    MESSAGES_PER_10_SECONDS: 5,
    GEMINI_CALLS_PER_DAY: 300,
    ACCOUNT_CALLS_PER_DAY: 100,
    CALLS_PER_MESSAGE: 8,
    # The chat history is not trimmed yet (E1, phase 9), so late in a long chat one call can send
    # 30,000 to 45,000 tokens; a lower limit would stop normal messages.
    TOKENS_PER_MESSAGE: 100_000,
    # Phase 6: each rulebook search that asks Gemini for its question's embedding (the chat's rules_and_fees and
    # the admin panel's search box) has its own daily count, so searches never use up the chat's 300 calls.
    SEARCHES_PER_DAY: 300,
    ACCOUNT_SEARCHES_PER_DAY: 60,
}
SETTING_NAMES = tuple(DEFAULTS)


def setting(name: str) -> int:
    """The limit from the environment (.env or the Streamlit secrets), or its default. Read each time it is
    used. A value that is not a whole number of 0 or more is ignored; 0 means none allowed."""
    raw = str(os.environ.get(name, "")).strip().replace("_", "").replace(",", "")
    if raw.isascii() and raw.isdecimal():
        return int(raw)
    return DEFAULTS[name]


# ---------- the real clock ----------
clock = SimpleNamespace(now=lambda: datetime.now(timezone.utc))   # tests replace limits.clock, never datetime
GEMINI_ZONE = ZoneInfo("America/Los_Angeles")   # Gemini's free daily quota resets at midnight here
PAKISTAN = timezone(timedelta(hours=5), "PKT")  # Pakistan has no summer time
HOUR = timedelta(hours=1)
BURST_WINDOW = timedelta(seconds=10)
# Only the check scripts set this (test_rules.py and screen_test.py: a pretend Gemini answers in milliseconds, and
# many messages of one chat would trip the burst limit). It turns off the burst limit alone. It is not in
# .env.example or the Streamlit secrets, so a deployment never has it. The burst checks, attack_check.py,
# app_check.py, chat_check.py, test_tools.py and the real app keep the burst limit on.
TEST_NO_BURST = "BUILD_SMART_TEST_NO_BURST"


def burst_limit_on() -> bool:
    return os.environ.get(TEST_NO_BURST, "") != "1"


def _now(now=None) -> datetime:
    now = now or clock.now()
    return now if now.tzinfo else now.replace(tzinfo=timezone.utc)


def gemini_day(now=None) -> date:
    """The day of Gemini's quota: the date in US Pacific time."""
    return _now(now).astimezone(GEMINI_ZONE).date()


def next_reset(now=None) -> datetime:
    """The next midnight in US Pacific time, in UTC."""
    pacific = _now(now).astimezone(GEMINI_ZONE)
    midnight = datetime.combine(pacific.date() + timedelta(days=1), datetime.min.time(), GEMINI_ZONE)
    return midnight.astimezone(timezone.utc)


# ---------- the counter file (app-wide, under the data lock) ----------
FILE_NAME = ".gemini_usage.json"
COUNTS = ("messages", "calls", "prompt_tokens", "output_tokens", "total_tokens", "refused", "searches")


def usage_path() -> Path:
    return Path(tools.DATA_DIR) / FILE_NAME


# Phase 13a: each account's messages and refused messages for today, next to its Gemini calls ("accounts"), all by the
# same hashed key. The app totals above stay the truth for the whole app; these only say who. F12: and its rulebook searches.
ACCOUNT_COUNTS = ("account_messages", "account_refused", "account_searches")


def _empty(day: str) -> dict:
    return {"day": day, **{name: 0 for name in COUNTS}, "sessions": {}, "accounts": {},
            **{name: {} for name in ACCOUNT_COUNTS}}


def _upgrade(data):
    """Phase 6: a counter file from before "searches" existed reads as 0 searches, never as a broken file."""
    if isinstance(data, dict) and "searches" not in data:
        data["searches"] = 0
    if isinstance(data, dict) and "accounts" not in data:   # QUOTA: a file from before the per-account count
        data["accounts"] = {}
    for name in ACCOUNT_COUNTS:   # phase 13a: a file from before the per-account messages (or searches, F12)
        if isinstance(data, dict) and name not in data:
            data[name] = {}
    return data


def _valid(data) -> bool:
    return (isinstance(data, dict) and isinstance(data.get("day"), str)
            and all(isinstance(data.get(n), int) and data[n] >= 0 for n in COUNTS)
            and isinstance(data.get("sessions"), dict)
            and isinstance(data.get("accounts"), dict)
            and all(isinstance(v, int) and v >= 0 for v in data["accounts"].values())
            and all(isinstance(data.get(n), dict) and all(isinstance(v, int) and v >= 0 for v in data[n].values())
                    for n in ACCOUNT_COUNTS)
            and all(isinstance(v, list) and all(isinstance(t, str) for t in v) for v in data["sessions"].values()))


def _put_aside(path: Path, now: datetime) -> None:
    """A counter file that cannot be read is kept as it is, next to the new one, and the team is told once."""
    aside = path.with_name(f".gemini_usage.broken-{now.strftime('%Y%m%d-%H%M%S')}.json")
    try:
        os.replace(path, aside)
    except OSError:
        aside = None
    import error_path   # here, so error_path (and learning) is never needed just to read a setting
    error_path.record("bad_data", f"The Gemini use counter ({FILE_NAME}) could not be read.",
                      f"Kept as {aside.name} and a new count started for today." if aside else
                      "A new count started for today; the old file could not be moved.", saved=False)


def _load(now: datetime) -> dict:
    """The counter for today's Gemini day. Call only inside tools.data_lock()."""
    day = gemini_day(now).isoformat()
    path = usage_path()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return _empty(day)
    except (OSError, ValueError):
        data = None
    data = _upgrade(data)
    if not _valid(data):
        _put_aside(path, now)
        return _empty(day)
    if data["day"] != day:   # a new Gemini day: the day's totals start again; the last hour of each session stays
        data = dict(_empty(day), sessions=data["sessions"])
    return data


def _save(data: dict, now: datetime) -> None:
    since = now - HOUR
    data["sessions"] = {key: kept for key, times in data["sessions"].items()
                        if (kept := [t for t in times if _moment(t) and _moment(t) > since])}
    safe_files.write_text(usage_path(), json.dumps(data, indent=1, sort_keys=True))


def _moment(text: str):
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def session_id(session_key) -> str:
    """A short hash of the session key: the key itself (a Slack user ID, for example) is never stored."""
    return hashlib.sha256(f"build smart session {session_key}".encode("utf-8")).hexdigest()[:16]


# ---------- one message: let it in, or refuse it before Gemini ----------
@dataclass
class Decision:
    ok: bool
    reason: str = ""            # "hourly limit", "burst limit", "daily limit" or "account daily limit"
    retry_at: datetime | None = None
    now: datetime | None = None


def admit_message(session_key=None, now=None) -> Decision:
    """
    Before Gemini: may this message go on? It is refused when the app's Gemini calls for today are used up,
    or when this session (session_key) sent its messages for the last 60 minutes. A message that goes on is
    counted. session_key None (the terminal, the checks) has no hourly limit; the daily limit still holds.
    """
    now = _now(now)
    key = session_id(session_key) if session_key is not None else ""
    with tools.data_lock():
        data = _load(now)

        def refuse(reason: str, retry_at) -> Decision:
            data["refused"] += 1
            if key:   # phase 13a: the refusal is the account's too
                data["account_refused"][key] = data["account_refused"].get(key, 0) + 1
            _save(data, now)
            return Decision(False, reason, retry_at, now)

        if data["calls"] >= setting(GEMINI_CALLS_PER_DAY):
            return refuse("daily limit", next_reset(now))
        if session_key is not None:
            # QUOTA: this account's own Gemini calls for today (same day and reset as the app's)
            if data["accounts"].get(key, 0) >= setting(ACCOUNT_CALLS_PER_DAY):
                return refuse("account daily limit", next_reset(now))
            # Phase 9c (F28): a time that cannot be read is dropped (as _save does), never a crash below
            times = [t for t in data["sessions"].get(key, []) if _moment(t) and _moment(t) > now - HOUR]
            if len(times) >= setting(MESSAGES_PER_HOUR):
                first = min((_moment(t) for t in times), default=now)
                return refuse("hourly limit", first + HOUR)
            # Phase 8a (guards): at most N messages in any 10 seconds from one chat. A refused message is not
            # counted, so a flood does not keep the chat shut after it stops.
            recent = [_moment(t) for t in times if _moment(t) > now - BURST_WINDOW]
            if burst_limit_on() and len(recent) >= setting(MESSAGES_PER_10_SECONDS):
                return refuse("burst limit", min(recent, default=now) + BURST_WINDOW)
            data["sessions"][key] = times + [now.isoformat(timespec="milliseconds")]
            data["account_messages"][key] = data["account_messages"].get(key, 0) + 1   # phase 13a
        data["messages"] += 1
        _save(data, now)
    return Decision(True, now=now)


# ---------- one Gemini call: the cost limit of the turn and the app's daily limit ----------
class LimitReached(Exception):
    """A Gemini call that would go over a limit. kind: turn_calls, turn_tokens, daily_calls, account_calls, daily_searches or
    account_searches."""

    def __init__(self, kind: str, used: int, limit: int):
        self.kind, self.used, self.limit = kind, used, limit
        super().__init__(f"{kind}: {used} used, the limit is {limit}")


# Phase 9a (P27): one Gemini call has a time limit, and one whole message 45 seconds. A live turn once waited 296 s,
# about 291 s of it for one reply call (18 December 2026), and nothing stopped it. A call that times out is tried
# once more, at once, on the backup model; when the 45 seconds are used up the person gets the safe busy reply.
# 28 December 2026: 15 seconds (30 before). In 114 live replies no answer needed more than 12 seconds in all, except when the
# model was busy; then the person only waited longer for the backup model (36.8 s on the first evening online).
GEMINI_CALL_SECONDS = 15
GEMINI_TURN_SECONDS = 45
# Phase 9c: Google refuses a request with a deadline under 10 s (400 INVALID_ARGUMENT, live run of 21 December 2026), so
# with less than 10 of the 45 seconds left no new call is started and the person gets the busy reply.
MIN_CALL_SECONDS = 10    # less than this left in the turn: no new call is started
monotonic = time.monotonic   # tests replace limits.monotonic with a pretend clock


class TurnTimedOut(TimeoutError):
    """The 45 seconds of one message are used up. A TimeoutError, so the error path names it gemini_busy."""


@dataclass
class TurnUsage:
    started: float = 0.0   # limits.monotonic() when the turn began (phase 9a)
    account: str = ""  # QUOTA: the hashed key of the account (or chat) whose message this is; "" for a script or a test
    calls: int = 0     # Gemini answers in this turn
    requests: int = 0  # phase 9c (F16): every request sent in this turn, also a busy retry that failed
    prompt: int = 0
    output: int = 0
    total: int = 0

    def line(self) -> str:
        """Only numbers, for the activity log (never the message)."""
        return f"{self.calls} call{'' if self.calls == 1 else 's'}; {self.prompt} in, {self.output} out, {self.total} tokens"


turn = contextvars.ContextVar("build_smart_turn_usage", default=None)   # set by agent.chat_turn


def start_turn(session_key=None):
    """session_key: the same key admit_message got, so the account's calls for today are counted."""
    return turn.set(TurnUsage(started=monotonic(), account=session_id(session_key) if session_key is not None else ""))


def turn_seconds_left():
    """Seconds left of this message's 45 (phase 9a), or None when no message is being answered (a script, a test)."""
    usage = turn.get()
    return None if usage is None else GEMINI_TURN_SECONDS - (monotonic() - usage.started)


def end_turn(token) -> TurnUsage:
    usage = turn.get() or TurnUsage()
    turn.reset(token)
    return usage


def before_call(now=None) -> None:
    """
    Before every request to Gemini (agent.ask_gemini): stop when this turn is at its cost limit, or when the
    app's requests for today are used up. A request that goes on is counted at once (inside the lock), so
    two sessions can never both take the last one. A busy retry is a request too.
    """
    usage = turn.get()
    if usage is not None:
        # Phase 9c (F16): the limit counts requests, not answers, so busy retries (429, 503, 504) cannot go past it.
        if max(usage.calls, usage.requests) >= setting(CALLS_PER_MESSAGE):
            raise LimitReached("turn_calls", max(usage.calls, usage.requests), setting(CALLS_PER_MESSAGE))
        if usage.total >= setting(TOKENS_PER_MESSAGE):
            raise LimitReached("turn_tokens", usage.total, setting(TOKENS_PER_MESSAGE))
    now = _now(now)
    with tools.data_lock():
        data = _load(now)
        if data["calls"] >= setting(GEMINI_CALLS_PER_DAY):
            raise LimitReached("daily_calls", data["calls"], setting(GEMINI_CALLS_PER_DAY))
        if usage is not None and usage.account and data["accounts"].get(usage.account, 0) >= setting(ACCOUNT_CALLS_PER_DAY):
            raise LimitReached("account_calls", data["accounts"].get(usage.account, 0), setting(ACCOUNT_CALLS_PER_DAY))
        data["calls"] += 1
        if usage is not None and usage.account:
            data["accounts"][usage.account] = data["accounts"].get(usage.account, 0) + 1
        _save(data, now)
    if usage is not None:
        usage.requests += 1


def before_search(now=None) -> None:
    """
    Phase 6: before a rulebook search asks Gemini for its question's embedding. Stops when today's searches are
    used up (BUILD_SMART_SEARCHES_PER_DAY), otherwise counts one at once, inside the data lock. The chat's own
    Gemini calls (before_call) are a separate count.
    F12: in a chat turn the account has its own share too (BUILD_SMART_SEARCHES_PER_ACCOUNT_PER_DAY), so one account cannot use
    up the app's searches alone. The admin's search box has no turn, so it only counts for the app.
    """
    now, usage = _now(now), turn.get()
    account = usage.account if usage is not None else ""
    with tools.data_lock():
        data = _load(now)
        if data["searches"] >= setting(SEARCHES_PER_DAY):
            raise LimitReached("daily_searches", data["searches"], setting(SEARCHES_PER_DAY))
        mine = data["account_searches"].get(account, 0)
        if account and mine >= setting(ACCOUNT_SEARCHES_PER_DAY):
            raise LimitReached("account_searches", mine, setting(ACCOUNT_SEARCHES_PER_DAY))
        data["searches"] += 1
        if account:
            data["account_searches"][account] = mine + 1
        _save(data, now)


def usage_of(response) -> tuple[int, int, int]:
    """(prompt, output, total) tokens of one Gemini answer. Output includes the thinking tokens.
    A missing number counts as 0."""
    meta = getattr(response, "usage_metadata", None)

    def number(field):
        value = getattr(meta, field, None)
        return value if isinstance(value, int) and value > 0 else 0
    prompt = number("prompt_token_count") + number("tool_use_prompt_token_count")
    output = number("candidates_token_count") + number("thoughts_token_count")
    return prompt, output, number("total_token_count") or prompt + output


def token_counts(response) -> tuple[int, int, int]:
    """Phase 9c: (input, output, thinking) tokens of one answer, for the call log. Input is counted as in usage_of;
    output is the answer without the thinking tokens. A missing number counts as 0."""
    thinking = getattr(getattr(response, "usage_metadata", None), "thoughts_token_count", None)
    thinking = thinking if isinstance(thinking, int) and thinking > 0 else 0
    prompt, output, _ = usage_of(response)
    return prompt, output - thinking, thinking


def count_call(response, now=None) -> None:
    """After a Gemini answer: add its tokens to this turn and to today's totals."""
    prompt, output, total = usage_of(response)
    usage = turn.get()
    if usage is not None:
        usage.calls += 1
        usage.prompt += prompt
        usage.output += output
        usage.total += total
    if not total:
        return
    now = _now(now)
    with tools.data_lock():
        data = _load(now)
        data["prompt_tokens"] += prompt
        data["output_tokens"] += output
        data["total_tokens"] += total
        _save(data, now)


# ---------- what the person hears, and what the admin panel shows ----------
NOTHING_SAVED = {
    "english": "Nothing was saved.",
    "roman_urdu": "Kuch save nahi hua.",
    "urdu_script": "کچھ محفوظ نہیں ہوا۔",
}
HOURLY_REPLY = {
    "english": "Sorry, this chat has sent many messages in the last hour. So that the free service stays open "
               "for everyone, please send your message again in about {wait}. Nothing was saved.",
    "roman_urdu": "Maazrat, is chat se pichle ghante mein bohat se messages aaye hain. Free service sab ke liye "
                  "chalti rahe, is liye taqreeban {wait} baad dobara bhejein. Kuch save nahi hua.",
    "urdu_script": "معذرت، اس چیٹ سے پچھلے ایک گھنٹے میں بہت سے پیغامات آئے ہیں۔ مفت سروس سب کے لیے جاری رہے، "
                   "اس لیے تقریباً {wait} بعد دوبارہ بھیجیں۔ کچھ محفوظ نہیں ہوا۔",
}
# Phase 8a (guards): the burst limit's reply, in all three languages, with the seconds to wait.
BURST_REPLY = {
    "english": "You are sending messages very fast. Please wait about {wait} and send your message again. "
               "Nothing was saved.",
    "roman_urdu": "Aap bohat tezi se messages bhej rahe hain. Taqreeban {wait} intezar karein aur message dobara "
                  "bhejein. Kuch save nahi hua.",
    "urdu_script": "آپ بہت تیزی سے پیغامات بھیج رہے ہیں۔ تقریباً {wait} انتظار کریں اور پیغام دوبارہ بھیجیں۔ "
                   "کچھ محفوظ نہیں ہوا۔",
}
SECOND_UNITS = {"english": ("second", "seconds"), "roman_urdu": ("second", "second"),
                "urdu_script": ("سیکنڈ", "سیکنڈ")}
DAILY_LINE = {
    "english": "Sorry, the assistant has used all of its free Gemini requests for today. Please try again in "
               "about {wait} (at {time} Pakistan time).",
    "roman_urdu": "Maazrat, assistant ne aaj ki saari free Gemini requests istemal kar li hain. Taqreeban {wait} "
                  "baad dobara koshish karein (Pakistan waqt {time}).",
    "urdu_script": "معذرت، اسسٹنٹ نے آج کی ساری مفت جیمنائی درخواستیں استعمال کر لی ہیں۔ تقریباً {wait} بعد "
                   "دوبارہ کوشش کریں (پاکستانی وقت {time})۔",
}
ACCOUNT_DAILY_LINE = {
    "english": "Sorry, this account has used its Gemini requests for today. So that the free service stays open for "
               "everyone, please try again in about {wait} (at {time} Pakistan time).",
    "roman_urdu": "Maazrat, is account ne aaj ki apni Gemini requests istemal kar li hain. Free service sab ke liye "
                  "chalti rahe, is liye taqreeban {wait} baad dobara koshish karein (Pakistan waqt {time}).",
    "urdu_script": "معذرت، اس اکاؤنٹ نے آج کی اپنی جیمنائی درخواستیں استعمال کر لی ہیں۔ مفت سروس سب کے لیے جاری رہے، "
                   "اس لیے تقریباً {wait} بعد دوبارہ کوشش کریں (پاکستانی وقت {time})۔",
}
UNITS = {"english": ("minute", "minutes", "hour", "hours"),
         "roman_urdu": ("minute", "minute", "ghanta", "ghante"),
         "urdu_script": ("منٹ", "منٹ", "گھنٹہ", "گھنٹے")}
LANGUAGES = ("english", "roman_urdu", "urdu_script")


def wait_text(seconds: float, language: str) -> str:
    """'12 minutes' or '5 hours', rounded up, in the language."""
    one_minute, minutes, one_hour, hours = UNITS[language]
    count = max(1, math.ceil(seconds / 60))
    if count < 60:
        return f"{count} {one_minute if count == 1 else minutes}"
    count = math.ceil(count / 60)
    return f"{count} {one_hour if count == 1 else hours}"


def burst_wait_text(seconds: float, language: str) -> str:
    """'4 seconds', rounded up (at least 1), in the language."""
    count = max(1, math.ceil(seconds))
    one, many = SECOND_UNITS[language]
    return f"{count} {one if count == 1 else many}"


def pakistan_time(moment: datetime) -> str:
    local = moment.astimezone(PAKISTAN)
    hour = local.hour % 12 or 12
    return f"{hour}:{local.minute:02d} {'AM' if local.hour < 12 else 'PM'}".replace(":00 ", " ")


def daily_line(language: str, now=None) -> str:
    now = _now(now)
    reset = next_reset(now)
    return DAILY_LINE[language].format(wait=wait_text((reset - now).total_seconds(), language),
                                       time=pakistan_time(reset))


def account_daily_line(language: str, now=None) -> str:
    now = _now(now)
    reset = next_reset(now)
    return ACCOUNT_DAILY_LINE[language].format(wait=wait_text((reset - now).total_seconds(), language),
                                               time=pakistan_time(reset))


def refusal_reply(decision: Decision) -> str:
    """The kind reply to a refused message, in all three languages, with when it can be sent again."""
    now = decision.now or _now()
    if decision.reason == "daily limit":
        lines = [f"{daily_line(language, now)} {NOTHING_SAVED[language]}" for language in LANGUAGES]
    elif decision.reason == "account daily limit":
        lines = [f"{account_daily_line(language, now)} {NOTHING_SAVED[language]}" for language in LANGUAGES]
    elif decision.reason == "burst limit":
        seconds = ((decision.retry_at or now + BURST_WINDOW) - now).total_seconds()
        lines = [BURST_REPLY[language].format(wait=burst_wait_text(seconds, language)) for language in LANGUAGES]
    else:
        seconds = ((decision.retry_at or now + HOUR) - now).total_seconds()
        lines = [HOURLY_REPLY[language].format(wait=wait_text(seconds, language)) for language in LANGUAGES]
    return "\n".join(lines)


def today(now=None) -> dict:
    """Today's Gemini use and the limits, for the admin Overview. Reads only; never calls Gemini."""
    now = _now(now)
    with tools.data_lock():
        path = usage_path()
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = None
    data = _upgrade(data)
    day = gemini_day(now).isoformat()
    if not _valid(data) or data["day"] != day:
        data = _empty(day)
    keys = set(data["accounts"]) | set(data["account_messages"]) | set(data["account_refused"])
    used = {key: {"messages": data["account_messages"].get(key, 0), "calls": data["accounts"].get(key, 0),
                  "refused": data["account_refused"].get(key, 0)} for key in sorted(keys)}   # phase 13a: key = session_id
    return {**{name: data[name] for name in COUNTS}, "day": day, "resets": next_reset(now), "accounts_used": used,
            "limits": {name: setting(name) for name in SETTING_NAMES}}
