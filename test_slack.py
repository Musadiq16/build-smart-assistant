# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Build Smart in Slack (slack_bot.py, slack_link.py, slack_text.py, slack_ui.py). No Slack, no Gemini and no key: a pretend Slack
takes what the bot sends, a pretend Gemini answers, and the tools run in our real MCP server, on a temporary copy of the made-up
demo data.

    uv run test_slack.py                all parts
    uv run test_slack.py --part yes     one part: link, who, yes, talk, news, files, down, bot, line, page, words

The part "line" is the only one with the real Slack library: it talks to a small Slack of its own on this computer.
"""
import base64
import contextlib
import hashlib
import json
import os
import re
import socket
import struct
import sys
import threading
import time
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

import console

console.utf8_output()
HERE = Path(__file__).parent
import check_setup  # noqa: E402

work = check_setup.isolate("slack")
os.environ["BUILD_SMART_TODAY"] = "2026-11-25"
os.environ["BUILD_SMART_TEST_NO_BURST"] = "1"
os.environ["BUILD_SMART_EMBEDDINGS"] = "off"
os.environ["GEMINI_API_KEY"] = ""
import limits  # noqa: E402
for limit_name in limits.SETTING_NAMES:
    os.environ[limit_name] = "1000000"

import accounts  # noqa: E402
import activity  # noqa: E402
import agent  # noqa: E402
import architect  # noqa: E402
import chat_store  # noqa: E402
import error_path  # noqa: E402
import learning  # noqa: E402
import mcp_link  # noqa: E402
import one_turn  # noqa: E402
import slack_bot  # noqa: E402
import slack_link  # noqa: E402
import slack_text  # noqa: E402
import slack_ui  # noqa: E402
import tools  # noqa: E402
import updates  # noqa: E402
from google.genai import types  # noqa: E402
from streamlit.testing.v1 import AppTest  # noqa: E402

learning.LEARNING_DIR = work / "learning"
mcp_link.use_server(None)   # the real server process, as in the app
passed = failed = 0
PARTS = ("link", "who", "yes", "talk", "news", "files", "down", "bot", "line", "page", "words")
chosen = sys.argv[sys.argv.index("--part") + 1].split(",") if "--part" in sys.argv else PARTS
MADE_UP = ("made-up-bot-token", "made-up-app-token")


def yes(title, condition, info=None):
    global passed, failed
    good = bool(condition)
    passed += good
    failed += not good
    print(("PASS " if good else "FAIL ") + title)
    if not good and info is not None:
        print("     got:", str(info)[:900])


class group:
    """A group of checks. A crash is one failed check; the other groups still run."""
    def __init__(self, name):
        self.name = name

    def __enter__(self):
        print(f"\n== {self.name}")
        return self

    def __exit__(self, kind, error, tb):
        if error is not None and not isinstance(error, (KeyboardInterrupt, SystemExit)):
            yes(f"{self.name}: the group ran to its end (it crashed instead)", False, f"{kind.__name__}: {error}")
            return True


# ---------- a pretend Slack ----------
stamp, typed_at, numbers = 0, [], threading.Lock()   # typed_at: the numbers of the person's own messages


def next_ts() -> str:
    """Slack numbers a message by its time, the person's and the bot's alike: the later one has the higher number."""
    global stamp
    with numbers:
        stamp += 1
        return f"{stamp}.000100"


class Refused(Exception):
    """As slack_sdk's SlackApiError: the word of Slack is in its response."""
    def __init__(self, word):
        super().__init__(f"The request to the Slack API failed. The server responded with: {{'ok': False, 'error': '{word}'}}")
        self.response = {"ok": False, "error": word}


class Web:
    """What the bot sends. refuse: {the call: the word of Slack} for calls that fail."""
    def __init__(self):
        self.log, self.refuse, self.count, self.lock, self.withdrawn = [], {}, 0, threading.Lock(), ""
        self.bad_words = ""   # a message with these words is never taken, all others are

    def _add(self, kind, values):
        with self.lock:
            if kind in self.refuse and not is_small(values):
                raise Refused(self.refuse[kind])
            if self.bad_words and self.bad_words in json.dumps(values, default=str):
                raise Refused("invalid_blocks")
            self.count += 1
            sent = {"kind": kind, "ts": next_ts(), **values}
            self.log.append(sent)
            return {"ok": True, "ts": sent["ts"]}

    def chat_postMessage(self, **values):
        return self._add("post", values)

    def chat_update(self, **values):
        return self._add("update", values)

    def chat_delete(self, **values):
        return self._add("delete", values)

    def files_upload_v2(self, **values):
        return self._add("file", values)

    def auth_test(self):
        if self.withdrawn:
            raise Refused(self.withdrawn)
        return {"ok": True}


class PretendLine:
    now, web, problem, opened, waited = None, Web(), None, 0, None   # waited: a message that Slack kept while the app was away

    def __init__(self, bot_token, app_token):
        self.tokens, self.up, self.web = (bot_token, app_token), False, PretendLine.web
        self.files = SimpleNamespace(files_upload_v2=lambda **values: PretendLine.web.files_upload_v2(**values))   # the slower one, for big files

    def who(self):
        PretendLine.opened += 1
        if PretendLine.problem:
            raise PretendLine.problem
        return {"user": "UBOT", "team": "T1", "workspace": "Demo workspace", "name": "build-smart"}

    def open(self, on_message, on_mention, on_raw):
        self.on_message, self.on_mention, self.on_raw, self.up = on_message, on_mention, on_raw, True
        PretendLine.now = self
        on_raw('{"type":"hello","num_connections":1,"connection_info":{"app_id":"A1"}}')
        if PretendLine.waited:   # it comes at once, in a thread of the library
            threading.Thread(target=on_message, args=(PretendLine.waited,), daemon=True).start()
            time.sleep(0.3)

    def is_open(self):
        return self.up

    def why(self):
        self.web.auth_test()

    def close(self):
        self.up = False


def words_of(sent: dict) -> str:
    """Every word of one message as the person reads it."""
    found = []
    for block in sent.get("blocks") or []:
        found += [block["text"]["text"]] if block["type"] == "section" else [e["text"] for e in block.get("elements", [])]
    return "\n".join(found) or sent.get("text", "")


def is_small(sent: dict) -> bool:
    blocks = sent.get("blocks") or []
    return len(blocks) == 1 and blocks[0]["type"] == "context"


def settle(seconds=30):
    """Until the bot has nothing left to do."""
    bot, end = slack_bot._holder().bot, time.monotonic() + seconds
    while (bot.talks or bot.running) and time.monotonic() < end:
        time.sleep(0.01)
    bot.side.submit(lambda: None).result(10)


def send(text, user="U1", channel="", thread="", wait=True, **more) -> list[str]:
    """A person writes; returns what the bot answered (without the small line)."""
    typed_at.append(next_ts())
    before = len(PretendLine.web.log)
    event = {"type": "message", "channel_type": "im", "user": user, "channel": channel or f"D-{user}", "text": text, "team": "T1",
             "ts": typed_at[-1], **more}
    if thread:
        event["thread_ts"] = thread
    PretendLine.now.on_message(event)
    if not wait:
        return []
    settle()
    return [words_of(sent) for sent in PretendLine.web.log[before:] if sent["kind"] == "post" and not is_small(sent)]


def one(text, **more) -> str:
    answers = send(text, **more)
    return "\n----\n".join(answers)


# ---------- a pretend Gemini ----------
def said(text):
    return types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(role="model", parts=[types.Part(text=text)]))])


def called(tool, **args):
    return types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(
        role="model", parts=[types.Part(function_call=types.FunctionCall(name=tool, args=args), thought_signature=b"s")]))])


class Gemini:
    """The answers in its queue, in order. An answer can be a function of the person's words. heard: what it was sent."""
    def __init__(self):
        self.queue, self.heard, self.models = [], [], self

    def generate_content(self, model, contents, config):
        words = " ".join(p.text for p in contents[-1].parts or [] if p.text)
        self.heard.append(words)
        if not self.queue:
            raise RuntimeError("pretend Gemini has no more answers")
        answer = self.queue[0] if callable(self.queue[0]) and getattr(self.queue[0], "stays", False) else self.queue.pop(0)
        answer = answer(contents) if callable(answer) else answer
        if isinstance(answer, BaseException):
            raise answer
        return answer


gemini = Gemini()
agent.make_client = lambda: gemini
ALI, NADIA, AYESHA = (check_setup.as_homeowner(name) for name in ("Ali Khan", "Nadia Ali", "Ayesha Noor"))
clock_now = limits.clock.now


@contextlib.contextmanager
def later(**ahead):
    """The app's clock, so much ahead."""
    limits.clock.now = lambda: clock_now() + timedelta(**ahead)
    try:
        yield
    finally:
        limits.clock.now = clock_now


def fresh(**people):
    """The demo data from the start, a new bot, and these people connected (U1=ALI)."""
    slack_bot.close()
    tools.reset_demo_data(move_to_today=False)
    slack_link.path().unlink(missing_ok=True)
    agent.busy_until.clear()
    agent.used_up_today.clear()
    gemini.queue.clear()
    gemini.heard.clear()
    PretendLine.web, PretendLine.problem, PretendLine.now = Web(), None, None
    os.environ["SLACK_BOT_TOKEN"], os.environ["SLACK_APP_TOKEN"] = MADE_UP
    slack_bot.BURST_SECONDS, slack_bot.NEWS_SECONDS = 0.15, 0.1
    slack_bot.use_line(PretendLine)
    slack_bot.start()
    wait_for(lambda: slack_bot.status()["state"] == "connected")
    for user, who in people.items():
        slack_link.use_code(f"T1:{user}", slack_link.new_code(who), "Demo workspace", f"D-{user}")


def wait_for(condition, seconds=15) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if condition():
            return True
        time.sleep(0.02)
    return bool(condition())


def free_slot(name="Areeba Ahmad", number=0) -> dict:
    return [s for s in tools.read_rows("consultation_slots.csv") if s["architect"] == name and s["status"] == "free"
            and s["date"] > "2026-11-26" and date.fromisoformat(s["date"]).weekday() < 5][number]


def books(slot) -> list:
    """Gemini proposes this booking (nothing is saved yet)."""
    return [called("find_architects", action="free_times", architect=slot["architect"], date=slot["date"]),
            called("consultation", action="book", architect=slot["architect"], date=slot["date"], time=slot["time"]),
            said(f"Shall I send this request to {slot['architect']}?")]


def says_yes(slot) -> list:
    return [called("consultation", action="book", architect=slot["architect"], date=slot["date"], time=slot["time"]),
            said(f"Your request was sent to {slot['architect']} and is waiting for the answer.")]


def bookings(who=ALI) -> list[dict]:
    return [r for r in tools.read_rows("consultations.csv") if r["homeowner_id"] == who.id]


def ask_for(slot, **more) -> str:
    gemini.queue[:] = books(slot)
    return one(f"Please book {slot['architect']} on {slot['date']} at {slot['time']}", **more)


# =====================================================================================================================
if "link" in chosen:
    with group("1. The code: only a person who is logged in on the page gets one, and it works once"):
        fresh()
        code = slack_link.new_code(ALI)
        saved = slack_link.path().read_text(encoding="utf-8")
        yes("a code has 8 letters and digits that do not look alike", re.fullmatch(r"[A-HJ-NP-Z2-9]{4}-[A-HJ-NP-Z2-9]{4}", code), code)
        yes("the file holds no code and no fingerprint of a login, only hashes", code not in saved and slack_link.tidy(code) not in saved
            and accounts.mark_now(ALI) not in saved, saved)
        yes("an architect and the admin get no code", slack_link.new_code(check_setup.as_architect("Areeba Ahmad")) == ""
            and slack_link.new_code(accounts.Identity("admin", "admin", "Admin")) == "")
        yes("nobody is connected before the code is used", slack_link.person("T1:U1") == (None, "none") and slack_link.of(ALI) is None)
        reply = one("connect " + code.lower().replace("-", " "))
        yes("the code in small letters and without its line connects", "You are connected as *Ali Khan*" in reply, reply)
        me, why = slack_link.person("T1:U1")
        yes("this Slack person is Ali now, with the fingerprint of the login", me == ALI and why == "" and accounts.mark_fits(me, me.mark))
        yes("the page shows it", (slack_link.of(ALI) or {}).get("slack_name") == "Demo workspace")
        reply = one(f"connect {code}", user="U2")
        yes("the same code does not work a second time, for anybody", "This code does not work" in reply and slack_link.person("T1:U2")[1] == "none", reply)
        old = slack_link.new_code(NADIA)
        with later(minutes=slack_link.CODE_MINUTES + 1):
            reply = one(old, user="U2")
        yes("a code older than 10 minutes does not work", "This code does not work" in reply, reply)
        first, second = slack_link.new_code(NADIA), slack_link.new_code(NADIA)
        yes("a new code ends the one before", slack_link.use_code("T1:U2", first)[1] == "wrong" and slack_link.use_code("T1:U2", second)[0] == NADIA)
        yes("the activity log has the connection, without the code", [r["action"] for r in activity.rows()].count("slack_connected") == 2
            and code not in json.dumps(activity.rows()))

    with group("1. Five wrong codes, then five minutes"):
        fresh()
        right = slack_link.new_code(ALI)
        tries = [one("connect AAAA-BBBB") for _ in range(5)]
        reply = one(f"connect {right}")
        yes("the sixth try waits, even with the right code", all("does not work" in t for t in tries) and "too many wrong codes" in reply, reply)
        yes("another person is not held up", slack_link.use_code("T1:U9", right)[0] == ALI)
        right = slack_link.new_code(ALI)
        with later(minutes=6):
            reply = one(f"connect {right}")
        yes("after five minutes the right code works", "You are connected" in reply, reply)
        fresh()
        gemini.queue[:] = [said("In which city is your plot?")]
        send("connect " + slack_link.new_code(ALI), wait=False)
        answers = send("I need an architect")
        yes("the code and a question right after it: connected, then the answer, and the code goes nowhere else", len(answers) == 2
            and "You are connected" in answers[0] and "In which city" in answers[1] and "connect" not in gemini.heard[0], (answers, gemini.heard))
        fresh()
        real, letters = slack_link.secrets, iter("KAAMRAHA" * 2)
        slack_link.secrets = SimpleNamespace(choice=lambda _: next(letters))   # a code whose letters are Roman Urdu words
        try:
            first = one("connect " + slack_link.new_code(ALI))
            one("salam, kya haal hai?", user="U2")
            second = one("connect " + slack_link.new_code(NADIA), user="U2")
        finally:
            slack_link.secrets = real
        yes("the letters of a code say nothing about the language; what the person wrote before does", "You are connected as *Ali Khan*" in first
            and "Aap *Nadia Ali* ke naam se jur gaye hain" in second and slack_link.link_of("T1:U2")["language"] == "roman_urdu", (first[:60], second[:60]))

    with group("1. The connection ends with the login"):
        for what, change in (("the person changed the password", lambda: accounts.change_password(ALI, check_setup.test_password("HO001"), "Another-good-pass-7")),
                             ("the admin gave a temporary password", lambda: accounts.admin_reset_homeowner("HO001", "Temporary-pass-9"))):
            fresh(U1=ALI)
            before = slack_link.person("T1:U1")[0]
            result = change()
            gemini.queue[:] = [said("This must not be asked.")]
            reply = one("Show me my consultations")
            yes(f"{what}: the next message is not answered, and the person reads why", before == ALI and result.get("ok") and not gemini.heard
                and "Your connection to Build Smart has ended" in reply and "Get a code" in reply, (result, reply))
            yes(f"{what}: the connection is gone from the file", not slack_link.everybody() and slack_link.of(ALI) is None)
        fresh(U1=ALI)
        code = slack_link.new_code(ALI)
        accounts.change_password(ALI, check_setup.test_password("HO001"), "Another-good-pass-7")
        yes("a code from before the change does not work either", slack_link.use_code("T1:U3", code) == (None, "wrong"))
        fresh(U1=ALI)
        with later(days=slack_link.DAYS_WITHOUT_USE + 1):
            yes("30 days without use end it", slack_link.person("T1:U1") == (None, "ended"))
        fresh(U1=ALI)
        real = accounts._stored_now
        accounts._stored_now = lambda identity: None   # the accounts file is held by another program
        try:
            reply = one("Show me my consultations")
        finally:
            accounts._stored_now = real
        yes("while the accounts cannot be read: 'not at this moment', and the connection stays", "I cannot check your account" in reply
            and slack_link.person("T1:U1")[0] == ALI, reply)
        for what in ("homeowner_by_id", "_stored_now"):   # SL8, 27 December 2026: the same with a code
            code, answer = slack_link.new_code(NADIA), getattr(accounts, what)

            def held_now(_, what=what):
                if what == "homeowner_by_id":
                    raise PermissionError(13, "held by another program")
                return None
            setattr(accounts, what, held_now)
            try:
                reply = one("connect " + code, user="U5")
            finally:
                setattr(accounts, what, answer)
            again = slack_link.use_code("T1:U5", code)
            yes(f"a right code while the accounts cannot be read ({what}): 'not at this moment', no wrong try, and it works a minute later",
                "I cannot check your account" in reply and "does not work" not in reply and again[0] == NADIA, (reply, again))
            slack_link.cut("T1:U5", NADIA)
        kept = slack_link.path().read_bytes()
        real_read, held = Path.read_text, slack_link.path()

        def read_text(self, *args, **more):
            if self == held:
                raise PermissionError(13, "held by another program")
            return real_read(self, *args, **more)
        Path.read_text = read_text   # Windows: a virus scanner or a backup holds the file for a moment
        try:
            answers = [one("Show me my consultations"), one("connect AAAA-BBBB"), slack_link.new_code(NADIA), slack_link.of(ALI), slack_link.cut_account(ALI)]
        finally:
            Path.read_text = real_read
        yes("while the file of the connections is held: 'not at this moment', no code, and nothing is written over it", "I cannot check your account" in answers[0]
            and "I cannot check your account" in answers[1] and answers[2:] == ["", None, False] and slack_link.path().read_bytes() == kept
            and slack_link.person("T1:U1")[0] == ALI, answers)
        slack_link.path().write_text("{broken", encoding="utf-8")
        yes("a broken file means that nobody is connected, never a crash", slack_link.person("T1:U1") == (None, "none")
            and "First please connect" in one("Hello"))

    with group("1. One account, one Slack person"):
        fresh(U1=ALI)
        slack_link.use_code("T1:U2", slack_link.new_code(ALI), "Demo workspace", "D-U2")
        yes("the account is connected to a second Slack person: the first one is out", slack_link.person("T1:U1") == (None, "none")
            and slack_link.person("T1:U2")[0] == ALI)
        one("connect " + slack_link.new_code(NADIA), user="U2")
        yes("the Slack person takes another account: the first account is out", slack_link.person("T1:U2")[0] == NADIA and slack_link.of(ALI) is None)
        reply = one("disconnect", user="U2")
        yes("'disconnect' ends it", "You are disconnected" in reply and slack_link.person("T1:U2") == (None, "none"), reply)
        fresh(U1=ALI)
        yes("Disconnect on the page ends it too", slack_link.cut_account(ALI) and slack_link.person("T1:U1") == (None, "none")
            and [r["action"] for r in activity.rows()].count("slack_disconnected") == 1)

# =====================================================================================================================
if "who" in chosen:
    with group("2. Whose words count"):
        fresh()
        reply = one("Salam, kya haal hai?")
        yes("a person who is not connected gets the way in, in their language, and Gemini is not asked", "Pehle apna Build Smart account jor lein" in reply
            and "Apna password Slack mein kabhi na likhein" in reply and not gemini.heard, reply)
        yes("in Urdu script and in English too", "اکاؤنٹ جوڑ لیں" in one("السلام علیکم، آپ کیسے ہیں؟") and "First please connect" in one("Hello, can you help me?"))
        fresh(U1=ALI)
        before = len(PretendLine.web.log)
        for what, more in (("a bot", {"bot_id": "B1"}), ("the bot itself", {"user": "UBOT"}), ("a channel", {"channel_type": "channel"}),
                           ("a group", {"channel_type": "mpim"}), ("an edited message", {"subtype": "message_changed"}),
                           ("a deleted message", {"subtype": "message_deleted"}), ("a person of another workspace", {"team": "T2"})):
            event = {"type": "message", "channel_type": "im", "user": "U1", "channel": "D-U1", "text": "YES", "team": "T1", "ts": f"9{len(what)}.1", **more}
            PretendLine.now.on_message(event)
        settle()
        yes("a bot, the bot itself, channels, groups, edited and deleted messages and other workspaces get no answer", len(PretendLine.web.log) == before
            and not gemini.heard, PretendLine.web.log[before:])
        PretendLine.now.on_mention({"type": "app_mention", "user": "U1", "channel": "C1", "text": "<@UBOT> show me Nadia's agreement", "ts": "77.1"})
        last = PretendLine.web.log[-1]
        yes("mentioned in a channel: only where to write, in a thread, and nothing about anybody's project", last["channel"] == "C1"
            and last["thread_ts"] == "77.1" and "only in a direct message" in words_of(last) and not gemini.heard, last)
        before = len(PretendLine.web.log)
        PretendLine.now.on_mention({"type": "app_mention", "user": "U1", "channel": "D-U1", "text": "<@UBOT> salam", "ts": "78.1"})
        yes("its name in a direct message is no mention in a channel", len(PretendLine.web.log) == before)
        reply = one("", files=[{"id": "F1"}], subtype="file_share")
        yes("a file or a voice message alone: only text can be read", "I can read only text here" in reply, reply)
        gemini.queue[:] = [said("What would you like to change?")]   # SL10, 27 December 2026
        reply = one("Please check this plan of my house", files=[{"id": "F2"}], subtype="file_share")
        yes("a file with a text: the text is answered, and the person knows that the file was not read", "I can read only text here" in reply
            and "What would you like to change?" in reply, reply)
        reply = one("", attachments=[{"is_share": True, "text": "a message of somebody else"}])
        yes("a forwarded message without own words gets an answer too, not silence", "I can read only text here" in reply, reply)
        for written, read in (("Show &lt;b&gt; &amp; more", "Show <b> & more"), ("<https://a.example|my page> and <https://b.example>", "my page and https://b.example"),
                              ("<@UBOT> salam", "salam"), ("salam :wave: kaise hain :slightly_smiling_face:", "salam kaise hain"),
                              ("at 10:30 or 11:00: which one?", "at 10:30 or 11:00: which one?"), (":house:", "🙂"), ("write to <mailto:a@b.example|a@b.example>", "write to a@b.example"), ("<!here> hi", "hi")):
            yes(f"what was typed is read as it was typed: {written}", slack_bot.plain(written) == read, slack_bot.plain(written))

# =====================================================================================================================
if "yes" in chosen:
    with group("3. Nothing is saved before the YES of the same person in the same place"):
        fresh(U1=ALI, U2=NADIA)
        slot, had = free_slot(), len(bookings())
        hers = len(bookings(NADIA))
        reply = ask_for(slot)
        yes("the proposal shows every detail, says how to say yes, and saves nothing", "*Waiting for your OK*" in reply and "*Architect:* Areeba Ahmad, Karachi" in reply
            and "*For:* Ali Khan" in reply and "write *YES*" in reply and len(bookings()) == had, reply)
        gemini.queue[:] = [said("Yes to what, please?")]
        one("YES", user="U2")
        yes("the YES of another person does nothing", len(bookings()) == had and len(bookings(NADIA)) == hers, (len(bookings()) - had, len(bookings(NADIA)) - hers))
        gemini.queue[:] = [said("Yes to what, please?")]
        one("YES", thread="500.1")
        yes("the same person's YES in another thread does nothing", len(bookings()) == had, bookings())
        gemini.queue[:] = [said("They work from 10 AM to 6 PM. Shall I send the request?")]
        reply = one("Yes, but what are their working hours?")
        yes("a yes with a question sends nothing, and the card is shown again", len(bookings()) == had and "*Waiting for your OK*" in reply, reply)
        gemini.queue[:] = says_yes(slot)
        reply = one("YES")
        new = bookings()[had:]
        yes("the YES sends it: one record, for this account, as pending", len(new) == 1 and (new[0]["architect"], new[0]["date"], new[0]["time"], new[0]["status"])
            == (slot["architect"], slot["date"], slot["time"], "pending") and "was sent" in reply and "Waiting for your OK" not in reply, (new, reply))
        rows = [r for r in activity.rows() if r["action"] == "consultation_book" and r["result"] == "done"]
        yes("the activity log says that it came from Slack", rows and rows[-1]["where"] == "slack" and rows[-1]["account_id"] == ALI.id, rows[-1:])

    with group("3. The same YES twice, and a YES that comes late"):
        fresh(U1=ALI)
        slot, had = free_slot(), len(bookings())
        ask_for(slot)
        gemini.queue[:] = says_yes(slot)
        event = {"type": "message", "channel_type": "im", "user": "U1", "channel": "D-U1", "text": "haan", "team": "T1", "ts": next_ts()}
        for _ in range(3):   # Slack sends an event again when it is not sure that it came
            PretendLine.now.on_message(dict(event))
        settle()
        yes("Slack sends the YES three times: one record, one answer", len(bookings()) == had + 1 and not gemini.queue, (len(bookings()), had))
        fresh(U1=ALI)
        ask_for(slot)
        gemini.queue[:] = says_yes(slot)
        send("yes", wait=False)
        one("yes")
        yes("yes typed twice, quickly: one record", len(bookings()) == had + 1, len(bookings()))
        fresh(U1=ALI)
        ask_for(slot)
        with later(minutes=slack_bot.CARD_MINUTES + 1):
            reply = one("YES")
            yes("after 30 minutes a YES sends nothing: the request is shown again, without Gemini", len(bookings()) == had and "I have not sent it" in reply
                and "*Architect:* Areeba Ahmad, Karachi" in reply and "write *YES*" in reply and len(gemini.heard) == 3, reply)
            gemini.queue[:] = says_yes(slot)
            reply = one("YES")
            yes("the next YES sends it", len(bookings()) == had + 1 and "was sent" in reply, reply)
        fresh(U1=ALI)
        ask_for(slot)
        gemini.queue[:] = [said("OK, I have not sent it. What would you like to change?")]
        reply = one("No")
        gemini.queue[:] = [said("There is nothing waiting for a yes.")]
        one("YES")
        yes("a No closes it: a later YES saves nothing", len(bookings()) == had and "Waiting for your OK" not in reply, (len(bookings()), reply))
        fresh(U1=ALI)
        ask_for(slot)
        send("yes", wait=False)
        gemini.queue[:] = [said("OK, I have not sent it.")]
        one("no wait, please don't")
        yes("'yes' and right after it 'no wait': the two are read together, and nothing is saved", len(bookings()) == had, len(bookings()))

    with group("3. A yes must be clear, because Slack has no button"):
        fresh(U1=ALI)
        slot, had = free_slot(), len(bookings())
        ask_for(slot)
        gemini.queue[:] = [said("Her office is in Clifton. Would you like to see her portfolio?")]
        reply = one("Where is her office?")
        yes("a question keeps the request under the answer", "see her portfolio" in reply and "*Waiting for your OK*" in reply, reply)
        heard = len(gemini.heard)
        reply = one("YES")
        yes("a YES after another question of the assistant sends nothing: the request stands alone, and it asks which one is meant",
            len(bookings()) == had and "do you mean this request" in reply and "portfolio" not in reply and "*Architect:* Areeba Ahmad, Karachi" in reply
            and len(gemini.heard) == heard, reply)
        gemini.queue[:] = says_yes(slot)
        reply = one("YES")
        yes("the next YES sends it, once", len(bookings()) == had + 1 and "was sent" in reply, reply)
        fresh(U1=ALI)
        ask_for(slot)
        gemini.queue[:] = [said("Her office is in Clifton. Would you like to see her portfolio?")]
        one("Where is her office?")
        one("YES")
        gemini.queue[:] = [said("OK, I have not sent it.")]
        one("no")
        gemini.queue[:] = [said("There is nothing waiting for a yes.")]
        one("YES")
        yes("a no to 'do you mean this request' closes it", len(bookings()) == had, len(bookings()))
        fresh(U1=ALI)
        ask_for(slot)
        before = len(PretendLine.web.log)
        updates.emit("agreement_sent", {"homeowner_name": ALI.name, "homeowner_id": ALI.id, "architect": "Areeba Ahmad", "architect_id": "AR015"},
                     aid="A009", fee="500,000", timeline="6 months")
        wait_for(lambda: any("A009" in words_of(s) for s in PretendLine.web.log[before:] if s["kind"] == "post"), 5)
        wait_for(lambda: slack_link.link_of("T1:U1").get("told"), 5)
        reply = one("yes")
        yes("news came after the request, then a yes: it could be about the news, so the request is shown again first", len(bookings()) == had
            and "do you mean this request" in reply and "*Architect:* Areeba Ahmad, Karachi" in reply, reply)
        gemini.queue[:] = says_yes(slot)
        one("yes")
        yes("and the next yes sends it", len(bookings()) == had + 1, len(bookings()))
        fresh(U1=ALI)
        ask_for(slot)
        gemini.queue[:] = says_yes(slot)
        reply = one("YES :+1::skin-tone-3: :slightly_smiling_face:")
        yes("a YES with emojis is a YES, as on the page", len(bookings()) == had + 1 and "was sent" in reply, reply)
        fresh(U1=ALI)
        ask_for(slot)
        heard = len(gemini.heard)
        reply = one(":+1:")
        yes("an emoji alone is no YES, and gets an answer without Gemini", len(bookings()) == had and reply and len(gemini.heard) == heard
            and "*Waiting for your OK*" in reply, reply)

    with group("3. A yes from before the request was shown is no yes to it"):   # SL9, 27 December 2026
        fresh(U1=ALI)
        slot, had = free_slot(), len(bookings())
        first = books(slot)[0]

        def takes_a_moment(contents):
            time.sleep(1.2)
            return first
        gemini.queue[:] = [takes_a_moment, *books(slot)[1:], *says_yes(slot)]
        before = len(PretendLine.web.log)
        send(f"Please book {slot['architect']} on {slot['date']} at {slot['time']}", wait=False)
        time.sleep(0.6)   # the assistant still works on it: there is no card yet
        send("yes please", wait=False)
        settle()
        reply = [words_of(s) for s in PretendLine.web.log[before:] if s["kind"] == "post" and not is_small(s)]
        yes("'yes please' while the assistant still works sends nothing: the person has not seen the details", len(bookings()) == had
            and "*Waiting for your OK*" in reply[0], (len(bookings()) - had, reply))
        yes("the request is shown once more, alone, without Gemini", len(reply) == 2 and "do you mean this request" in reply[1]
            and "*Architect:* Areeba Ahmad, Karachi" in reply[1] and len(gemini.queue) == 2, reply)
        gemini.queue[:] = says_yes(slot)
        reply = one("YES")
        yes("the next YES sends it, once", len(bookings()) == had + 1 and "was sent" in reply, reply)
        fresh(U1=ALI)
        gemini.queue[:] = [said("In which city is your plot?")]
        one("I need an architect")
        older = next_ts()
        one("forget me")
        reply = one("yes", ts=older)
        yes("the same for Forget me: a yes from before the question deletes nothing, and the question comes again", "forgot this chat" not in reply
            and "Do you want me to forget this chat" in reply, reply)
        reply = one("yes")
        yes("and the next yes forgets it", "I forgot this chat" in reply, reply)

    with group("3. A thread under the request goes on from there"):
        fresh(U1=ALI)
        slot, had = free_slot(), len(bookings())
        gemini.queue[:] = books(slot)
        send(f"Please book {slot['architect']} on {slot['date']} at {slot['time']}")
        under = [s for s in PretendLine.web.log if s["kind"] == "post" and not is_small(s)][-1]["ts"]
        gemini.queue[:] = says_yes(slot)
        reply = one("YES", thread=under)
        sent = [s for s in PretendLine.web.log if s["kind"] == "post" and not is_small(s)][-1]
        yes("a YES in a thread under the request sends it, and the answer stands in the thread", len(bookings()) == had + 1 and "was sent" in reply
            and sent["thread_ts"] == under, (len(bookings()), reply, sent.get("thread_ts")))
        heard = len(gemini.heard)
        reply = one("YES")
        yes("the same YES in the conversation itself saves nothing more, and says that it is there already", len(bookings()) == had + 1
            and "already" in reply and len(gemini.heard) == heard, reply)
        fresh(U1=ALI)
        gemini.queue[:] = [said("In which city is your plot?")]
        send("I need an architect")
        older = [s for s in PretendLine.web.log if s["kind"] == "post" and not is_small(s)][-1]["ts"]
        ask_for(slot)
        for what, thread in (("an older answer", older), ("the person's own message", typed_at[-1])):
            gemini.queue[:] = [said("What would you like to do?")]
            reply = one("YES", thread=thread)
            yes(f"a YES in a thread under {what} sends nothing: that thread is a new chat", len(bookings()) == had and "Waiting for your OK" not in reply, reply)
        gemini.queue[:] = says_yes(slot)
        one("YES")
        yes("the request in the conversation still waits, and its YES sends it", len(bookings()) == had + 1, len(bookings()))

    with group("3. The app stops between the YES and the answer"):
        fresh(U1=ALI)
        slot, had = free_slot(), len(bookings())
        ask_for(slot)
        gemini.queue[:] = [says_yes(slot)[0], RuntimeError("503 UNAVAILABLE")]
        reply = one("YES")
        yes("saved, then Gemini fails: the person hears that it was saved, and no card stays", len(bookings()) == had + 1 and "was saved before the error" in reply
            and "What I did" not in reply and "Waiting for your OK" not in reply, reply)
        gemini.queue[:] = [said("There is nothing waiting for a yes.")]
        one("YES")
        yes("another YES saves nothing more", len(bookings()) == had + 1)
        fresh(U1=ALI)
        slot = free_slot("Areeba Ahmad", 1)
        ask_for(slot)
        os.kill(mcp_link.process_id(), 9 if os.name != "nt" else 15)
        time.sleep(0.3)
        gemini.queue[:] = says_yes(slot)
        reply = one("YES")
        yes("our MCP server was killed: it starts again, and the YES is saved once", len(bookings()) == had + 1 and "was sent" in reply, reply)
        fresh(U1=ALI)
        ask_for(slot)
        slack_bot.close()
        slack_bot.start()
        wait_for(lambda: slack_bot.status()["state"] == "connected")
        gemini.queue[:] = says_yes(slot)
        reply = one("YES")
        yes("the app was started again: the card still waits, and the YES is saved", len(bookings()) == had + 1 and "was sent" in reply, reply)

    with group("3. The agreement: read first, then the person's own word"):
        fresh(U1=NADIA)
        gemini.queue[:] = [said("What would you like to do?")]
        one("I accept")
        waiting = lambda: next(a for a in tools.read_rows("agreements.csv") if a["homeowner_id"] == NADIA.id)["status"]  # noqa: E731
        yes("'I accept' before it was shown decides nothing", waiting() == "pending" or waiting() == "sent", waiting())
        before = waiting()
        gemini.queue[:] = [called("hiring", action="show_agreement"), said("Do you want to accept this agreement? Please write accept or reject.")]
        reply = one("Show me my agreement")
        yes("it is shown with its cost and its number", "480,000" in reply and "A002" in reply and waiting() == before, reply)
        gemini.queue[:] = [said("Please write accept or reject.")]
        one("yes")
        yes("a bare yes is no accept", waiting() == before, waiting())
        gemini.queue[:] = [called("hiring", action="decide", architect="Shawal Khan", decision="accept"), said("You accepted the agreement. Your project has started.")]
        reply = one("I accept")
        yes("'I accept' is saved", waiting() == "accepted", (waiting(), reply))
        fresh(U1=NADIA)   # SL9, 27 December 2026

        def opens_it(contents):
            time.sleep(1.2)
            return called("hiring", action="show_agreement")
        accepts = [called("hiring", action="decide", architect="Shawal Khan", decision="accept"), said("You accepted the agreement. Your project has started.")]
        gemini.queue[:] = [opens_it, said("Do you want to accept this agreement? Please write accept or reject."), *accepts]
        send("Show me my agreement", wait=False)
        time.sleep(0.6)   # it is not on the screen yet
        reply = one("I accept")
        yes("'I accept' from before the agreement stood here decides nothing, without Gemini: read it first", waiting() == before
            and "read it first" in reply and len(gemini.queue) == 2, (waiting(), reply))
        reply = one("I accept")
        yes("'I accept' after it was shown is saved", waiting() == "accepted" and "You accepted" in reply, (waiting(), reply))

# =====================================================================================================================
if "talk" in chosen:
    with group("4. Real messaging: a burst, two people at once, threads"):
        fresh(U1=ALI)
        gemini.queue[:] = [said("Aap ka plot kis shehar mein hai?")]
        for words in ("salam", "mujhe architect chahiye", "ghar banana hai"):
            send(words, wait=False)
        settle()
        posts = [words_of(s) for s in PretendLine.web.log if s["kind"] == "post" and not is_small(s)]
        yes("three quick messages are one turn with one answer, and Gemini reads all three", len(posts) == 1 and len(gemini.heard) == 1
            and all(w in gemini.heard[0] for w in ("salam", "mujhe architect chahiye", "ghar banana hai")), (posts, gemini.heard))
        fresh(U1=ALI)
        gemini.queue[:] = [said("Which architect would you like?")]
        first, second = next_ts(), next_ts()
        send("on Monday at 10 AM", ts=second, wait=False)   # the library hands messages over side by side, so the later one can be first
        send("Book a consultation for me", ts=first, wait=False)
        settle()
        yes("two quick messages that arrive in the wrong order are read in the order in which they were written", len(gemini.heard) == 1
            and 0 <= gemini.heard[0].find("Book a consultation for me") < gemini.heard[0].find("on Monday at 10 AM"), gemini.heard)
        fresh(U1=ALI)
        entered, go = threading.Event(), threading.Event()

        def slow(contents):
            entered.set()
            go.wait(10)
            return said("In which city is your plot?")
        gemini.queue[:] = [slow, said("Peshawar, good. House or shop?")]
        send("I need an architect", wait=False)
        entered.wait(10)
        send("It is in Peshawar", wait=False)
        time.sleep(0.4)
        heard = len(gemini.heard)
        go.set()
        settle()
        posts = [words_of(s) for s in PretendLine.web.log if s["kind"] == "post" and not is_small(s)]
        yes("a message during an answer waits its turn, and both are answered in order", heard == 1 and len(posts) == 2 and "In which city" in posts[0]
            and "House or shop" in posts[1], (heard, posts))
        fresh(U1=ALI, U2=NADIA)
        slots = {ALI.id: free_slot("Areeba Ahmad", 0), NADIA.id: free_slot("Mujtaba Saeed")}

        def for_whom(contents):
            slot = slots[accounts.current().id]
            last = contents[-1]
            answered = [p.function_response.response for p in last.parts or [] if p.function_response]
            if answered:
                return said("It is waiting for the answer." if answered[-1].get("ok") and not answered[-1].get("needs_confirmation") else "Shall I send it?")
            return called("consultation", action="book", architect=slot["architect"], date=slot["date"], time=slot["time"])
        for_whom.stays = True
        gemini.queue[:] = [for_whom]
        had = {who.id: len(bookings(who)) for who in (ALI, NADIA)}
        for user, who in (("U1", ALI), ("U2", NADIA)):
            slot = slots[who.id]
            send(f"Book {slot['architect']} on {slot['date']} at {slot['time']}", user=user, wait=False)
        settle()
        for user in ("U1", "U2"):
            send("YES", user=user, wait=False)
        settle()
        new = {who.id: bookings(who)[had[who.id]:] for who in (ALI, NADIA)}
        yes("two people at the same moment: each gets their own record, with their own architect", all(len(rows) == 1 and rows[0]["architect"] == slots[key]["architect"]
                                                                                                  for key, rows in new.items()), new)
        there = {s["channel"]: words_of(s) for s in PretendLine.web.log if s["kind"] == "post" and "Waiting for your OK" in words_of(s)}
        yes("and each reads only their own card", "Ali Khan" in there["D-U1"] and "Nadia" not in there["D-U1"] and "Nadia Ali" in there["D-U2"]
            and "Ali Khan" not in there["D-U2"], there)

    with group("4. A thread is a chat of its own, and Slack chats are not on the page"):
        fresh(U1=ALI)
        gemini.queue[:] = [said("In which city is your plot?")]
        one("I need an architect")
        gemini.queue[:] = [said("Which architect do you mean?")]
        one("I want to see a portfolio", thread="600.1")
        sent = [s for s in PretendLine.web.log if s["kind"] == "post"][-1]
        yes("an answer in a thread stays in the thread", sent["thread_ts"] == "600.1", sent)
        files = list(chat_store.folder().glob("*.json"))
        texts = [json.loads(f.read_text(encoding="utf-8")) for f in files]
        yes("two chats are saved, each with only its own words", len(texts) == 2 and sorted(len(t["messages"]) for t in texts) == [2, 2]
            and all(t["door"] == "slack" and t["owner_id"] == ALI.id for t in texts), [t["messages"] for t in texts])
        yes("the page lists none of them, and opens none", chat_store.mine(ALI.id) == [] and all(chat_store.id_of(f.stem, ALI.id) == "" for f in files))
        bot = slack_bot._holder().bot
        place = slack_bot.Place("T1", "U1", "D-U1", "")
        mine, other = (bot._chat(place, who, slack_link.link_of("T1:U1")).chat_id for who in (ALI, NADIA))
        yes("the id of a chat has the account in it: the next account of this Slack person never opens it", mine != other and chat_store.valid_id(mine)
            and chat_store.load(mine, ALI.id, "slack")[1] == "" and chat_store.load(mine, ALI.id)[1] == "missing"
            and chat_store.load(mine, NADIA.id, "slack")[1] == "missing")
        yes("no file and no log holds an id in clear", mine not in "".join(f.read_text(encoding="utf-8") for f in files) + slack_link.path().read_text(encoding="utf-8"))

    with group("4. New chat, Forget me"):
        gemini.queue[:] = [said("In which city is your plot?")]
        reply = one("new chat")
        one("I need an architect")
        yes("'new chat': Gemini does not read the older messages any more", "This is a new chat" in reply and len(gemini.heard) == 3
            and len(bot._chat(place, ALI, slack_link.link_of("T1:U1")).messages) == 2, reply)
        for words, language in (("nayi chat", "roman_urdu"), ("نئی چیٹ", "urdu_script")):
            yes(f"'{words}' too, in that language", one(words) == slack_text.NEW_CHAT[language])
        gemini.queue[:] = [said("In which city is your plot?")]
        one("I need an architect")
        chat = bot._chat(place, ALI, slack_link.link_of("T1:U1"))
        heard = len(gemini.heard)
        reply = one("forget me")
        yes("'forget me' asks first, and Gemini is not asked", "Nothing is deleted until you say yes" in reply and "write *YES*" in reply
            and chat_store.file_of(chat.chat_id).is_file() and len(gemini.heard) == heard, reply)
        reply = one("no")
        yes("no: the chat stays", "your chat is still here" in reply and chat_store.file_of(chat.chat_id).is_file(), reply)
        one("forget me")
        reply = one("YES")
        yes("YES: the file is gone, and the reply says what stays, also in Slack", "I forgot this chat" in reply and "kept by Slack" in reply
            and not chat_store.file_of(chat.chat_id).exists() and len(gemini.heard) == heard, reply)
        yes("the connection stays", slack_link.person("T1:U1")[0] == ALI)
        gemini.queue[:] = [said("Which kind of building is it?")]
        send("new chat", wait=False)
        answers = send("I need an architect in Lahore")
        yes("'new chat' and right after it the first question: both are answered, in the new chat", len(answers) == 2 and "This is a new chat" in answers[0]
            and "Which kind of building" in answers[1] and "new chat" not in gemini.heard[-1], (answers, gemini.heard[-1:]))
        for words, goes in (("new chat", ("new chat",)), ("forget me", ("forget me", "YES"))):
            fresh(U1=ALI)
            gemini.queue[:] = [said("In which city is your plot?")]
            send("I need an architect for my villa")
            under = [s for s in PretendLine.web.log if s["kind"] == "post" and not is_small(s)][-1]["ts"]
            gemini.queue[:] = [said("Peshawar, good.")]
            one("It is in Peshawar", thread=under)
            chats = lambda: slack_bot._holder().bot._chat(slack_bot.Place("T1", "U1", "D-U1", under), ALI, slack_link.link_of("T1:U1"))  # noqa: E731
            knew = "my villa" in json.dumps([m["text"] for m in chats().messages])
            for word in goes:
                one(word, thread=under)
            yes(f"'{words}' in a thread that went on from an answer: the thread starts again empty", knew and not chats().messages and not chats().history,
                (knew, chats().messages))

    with group("4. The same rules as on the page"):
        fresh(U1=ALI)
        gemini.queue[:] = [said("I noted it.")]
        reply = one("My number is 0300 1234567, please call me")
        kept = chat_store.file_of(slack_bot._holder().bot._chat(slack_bot.Place("T1", "U1", "D-U1", ""), ALI, slack_link.link_of("T1:U1")).chat_id).read_text(encoding="utf-8")
        yes("a phone number is hidden before Gemini reads it, and in what is kept", "1234567" not in gemini.heard[0] and "1234567" not in kept, gemini.heard)
        yes("Gemini is told that there are no buttons in Slack, and the person never sees that note", "this chat is in Slack" in gemini.heard[0] and "in Slack" not in reply)
        os.environ["BUILD_SMART_MESSAGES_PER_HOUR"] = "2"
        try:
            gemini.queue[:] = [said("Hello."), said("Hello.")]
            one("Hello, how are you?")
            heard = len(gemini.heard)
            reply = one("Hello once more, please")
        finally:
            os.environ["BUILD_SMART_MESSAGES_PER_HOUR"] = "1000000"
        yes("the limits of the account hold here too", len(gemini.heard) == heard and "hour" in reply.lower(), reply)
        fresh(U1=ALI)
        reply = one("Khuda hafiz")
        yes("a goodbye is answered without Gemini", not gemini.heard and reply == agent.goodbye_reply("Khuda hafiz"), reply)
        gemini.queue[:] = [said("I can help you with **three** things:\n- find an architect\n- book a consultation\n- ask about the rules")]
        one("What can you do for me?")
        sent = [s for s in PretendLine.web.log if s["kind"] == "post" and not is_small(s)][-1]
        made = words_of(sent)
        yes("bold and lists stay, and Slack makes no link by itself", "*three* things" in made and "• find an architect" in made and "**" not in made
            and sent["unfurl_links"] is False and all(b["text"].get("verbatim") for b in sent["blocks"] if b["type"] == "section"), made)
        made = words_of({"blocks": slack_text.reply_blocks({"text": "Look <!channel> at <https://bad.example|this> & more", "language": "english"})})
        yes("nothing in a reply becomes a mention or a link", made == "Look &lt;!channel&gt; at &lt;https://bad.example|this&gt; &amp; more", made)

    with group("4. The person's language stays"):
        fresh(U1=ALI)
        slot, had = free_slot(), len(bookings())
        gemini.queue[:] = [*books(slot)[:2], said("Kya main yeh request Areeba Ahmad ko bhej doon?")]
        reply = one(f"{slot['architect']} ke saath {slot['date']} ko {slot['time']} par consultation book kar dein")
        yes("Roman Urdu: the request says how to say yes", "*YES* ya *haan* likhein" in reply, reply)
        gemini.queue[:] = [says_yes(slot)[0], said("Aap ki request Areeba Ahmad ko bhej di gayi hai, aur ab jawab ka intezar hai.")]
        reply = one("YES")
        yes("the word YES, which we asked for, does not turn the chat into English", len(bookings()) == had + 1 and "bhej di gayi hai" in reply
            and "Roman Urdu" in gemini.heard[-2] and slack_link.link_of("T1:U1")["language"] == "roman_urdu", (reply, gemini.heard[-2][-200:]))
        yes("our own words 'forget me' and 'disconnect' do not either", "Kya aap chahte hain" in one("forget me") and "Kuch delete nahi hua" in one("no")
            and "Connection khatam ho gaya" in one("disconnect"))
        earlier = [types.Content(role="user", parts=[types.Part(text="Mujhe Peshawar mein ghar banwana hai" + agent.LANGUAGE_TAG.format("x"))])]
        yes("on the page too: a bare yes or no keeps the language of the chat, a sentence changes it", [agent.reply_language(t, earlier) for t in (
            "yes", "No", "YES!", "ok thanks", "Hamza Ali", "Yes, and show me the fees", "ہاں")] == ["roman_urdu"] * 5 + ["english", "urdu_script"]
            and agent.reply_language("yes", []) == "english")

# =====================================================================================================================
if "news" in chosen:
    with group("5. What an architect does comes to Slack by itself, once, and only to its person"):
        fresh(U1=ALI, U2=NADIA)
        time.sleep(0.5)
        yes("the notices from before the connection do not come", not [s for s in PretendLine.web.log if s["kind"] == "post"], PretendLine.web.log)
        slot = free_slot()
        ask_for(slot)
        gemini.queue[:] = says_yes(slot)
        one("YES")
        new = bookings()[-1]
        before = len(PretendLine.web.log)
        architect_is = check_setup.as_architect("Areeba Ahmad")
        with accounts.acting(architect_is):
            done = architect.answer_consultation("Areeba Ahmad", new["consultation_id"], "accept")
        came = lambda: [s for s in PretendLine.web.log[before:] if s["kind"] == "post"]  # noqa: E731
        wait_for(came, 5)
        time.sleep(0.6)
        yes("accepted: one message in Ali's conversation, with a date in words", done["ok"] and [s["channel"] for s in came()] == ["D-U1"]
            and "Areeba Ahmad accepted your consultation on" in words_of(came()[0]).replace("\u00a0", " ") and new["date"] not in words_of(came()[0]), [words_of(s) for s in came()])
        yes("it stays unread on the page: nobody knows whether it was read in Slack", any(r["unread"] for r in updates.feed(ALI)))
        slack_bot.close()
        slack_bot.start()
        wait_for(lambda: slack_bot.status()["state"] == "connected")
        time.sleep(0.5)
        yes("after a restart it does not come again", len(came()) == 1, [words_of(s) for s in came()])
        gemini.queue[:] = [said("Theek hai.")]
        one("Mujhe mazeed maloomat chahiye")
        before = len(PretendLine.web.log)
        with accounts.acting(architect_is):
            architect.mark_meeting_held("Areeba Ahmad", new["consultation_id"])
        updates.emit("meeting_held", {"homeowner_name": ALI.name, "homeowner_id": ALI.id, "architect": "Areeba Ahmad", "architect_id": architect_is.id}, cid=new["consultation_id"])
        wait_for(came, 5)
        yes("in the language of the last message", came() and "Ab aap hire request bhej sakte hain" in words_of(came()[-1]), [words_of(s) for s in came()])
        before = len(PretendLine.web.log)
        PretendLine.web.refuse["post"] = "service_unavailable"
        errors = len(error_path.recent(1000))
        updates.emit("agreement_sent", {"homeowner_name": ALI.name, "homeowner_id": ALI.id, "architect": "Areeba Ahmad", "architect_id": architect_is.id},
                     aid="A009", fee="500,000", timeline="6 months")
        wait_for(lambda: len(error_path.recent(1000)) > errors, 5)
        time.sleep(1.5)
        yes("Slack does not take a notice: the team reads it once, not at every try", len(error_path.recent(1000)) - errors == 1, len(error_path.recent(1000)) - errors)
        PretendLine.web.refuse.clear()
        wait_for(came, 5)
        yes("Slack did not take it: it is sent later, once, with what to write next", len(came()) == 1 and "A009" in words_of(came()[0])
            and "mera agreement dikhao" in words_of(came()[0]), [words_of(s) for s in came()])
        before = len(PretendLine.web.log)
        look, slack_bot.Bot._news = slack_bot.Bot._news, lambda self: None   # all eight are written before the bot looks again (a slow laptop, 29 December 2026)
        time.sleep(0.3)
        for number in range(8):
            updates.emit("report_sent", {"homeowner_name": ALI.name, "homeowner_id": ALI.id, "architect": "Areeba Ahmad", "architect_id": architect_is.id},
                         rid=f"R1{number:02}", vid="V001")
        slack_bot.Bot._news = look
        wait_for(lambda: "R107" in slack_text.escaped(json.dumps(PretendLine.web.log[before:], default=str)) or len(came()) >= 1, 5)
        time.sleep(0.5)
        yes("many at once are at most five lines in one message and a number", came() and all(words_of(s).count("report bhej di hai") <= 5 for s in came())
            and any(words_of(s).count("report bhej di hai") == 5 and "aur updates" in words_of(s) for s in came()), [words_of(s) for s in came()])
        tools.reset_demo_data(move_to_today=False)
        time.sleep(0.5)
        before = len(PretendLine.web.log)
        updates.emit("hire_accepted", {"homeowner_name": ALI.name, "homeowner_id": ALI.id, "architect": "Areeba Ahmad", "architect_id": architect_is.id}, hid="H050")
        wait_for(came, 5)
        yes("after a demo reset the numbers start lower, and new notices still come", len(came()) == 1 and "hire request" in words_of(came()[0]), [words_of(s) for s in came()])

    with group("5. The architect suggests another time for a site visit: the news, the answer in words, a typed YES"):   # 27 December 2026
        from datetime import date
        import visit_time
        zainab, fahad = check_setup.as_homeowner("Zainab Iqbal"), check_setup.as_architect("Ar. Fahad")
        fresh(U1=zainab, U2=NADIA)
        visit = lambda: next(v for v in tools.read_rows("site_visits.csv") if v["visit_id"] == "V003")  # noqa: E731

        def suggests(day, at, note=""):
            """What the architect does on the page, and what came to Slack by itself."""
            before = len(PretendLine.web.log)
            with accounts.acting(fahad):
                done = visit_time.suggest("V003", day, at, note)
            came = lambda: [s for s in PretendLine.web.log[before:] if s["kind"] == "post"]  # noqa: E731
            wait_for(came, 5)
            time.sleep(0.5)
            return done["ok"] and [s["channel"] for s in came()] == ["D-U1"] and words_of(came()[0]).replace("\u00a0", " ")
        news = suggests(date(2026, 11, 28), "02:00 PM", "I am at another site <in the morning>.")
        yes("the suggested time comes by itself, once, only to its person, with what to write", news and "suggests another time for your site visit: Sat, 28 Nov at 2:00 PM" in news
            and "&lt;in the morning&gt;" in news and "*I accept the time*" in news and "*5 December at 11 AM*" in news, news)
        gemini.queue[:] = [called("site_visit", action="another_time", date="2026-12-05", time="11:00 AM")]
        reply = one("5 December at 11 AM please").replace("\u00a0", " ")
        yes("another date in words: the card with both dates, nothing saved", "*New date:* Sat, 5 Dec at 11:00 AM" in reply and "*Instead of:* Sat, 28 Nov at 2:00 PM" in reply and "write *YES*" in reply and visit()["status"] == "suggested", reply)
        gemini.queue[:] = [called("site_visit", action="another_time", date="2026-12-09", time="09:00 AM")]
        reply = one("YES")
        yes("the YES sends exactly that date", (visit()["status"], visit()["date"], visit()["time"]) == ("pending", "2026-12-05", "11:00 AM") and "I sent Ar. Fahad your new date" in reply, (reply, visit()))
        news = suggests(date(2026, 12, 7), "09:00 AM")
        gemini.queue[:] = [called("site_visit", action="accept_time")]
        reply = one("Yeh waqt qabool hai")
        yes("accepting it: first the card, in the person's language", news and "Kya main yeh waqt aap ki taraf se qabool kar loon?" in reply and visit()["status"] == "suggested", (news, reply))
        gemini.queue[:] = [called("site_visit", action="accept_time")]
        reply = one("haan")
        yes("then the visit is fixed", visit()["status"] == "approved" and "site visit tay ho gaya" in reply, reply)
        gemini.queue[:] = [called("site_visit", action="cancel_request")]
        reply = one("visit request cancel kar dein")
        yes("a visit that is fixed is not cancelled here", "apne architect se kahein" in reply and visit()["status"] == "approved", reply)

# =====================================================================================================================
if "files" in chosen:
    with group("6. The PDFs of a reply come as files, only to this conversation"):
        fresh(U1=NADIA)
        gemini.queue[:] = [called("hiring", action="show_agreement"), said("Here is your agreement A002. The contract PDF is below. Do you want to accept or reject it?")]
        one("Show me my agreement")
        files = [s for s in PretendLine.web.log if s["kind"] == "file"]
        path = tools.FILES_DIR / next(r for r in tools.read_rows("agreements.csv") if r["agreement_id"] == "A002")["pdf_file"]
        yes("the agreement: the same bytes as on the page, after the words", len(files) == 1 and files[0]["content"] == path.read_bytes() and files[0]["filename"] == path.name
            and files[0]["channel"] == "D-U1", [(f["filename"], f["channel"]) for f in files])
        before = len(PretendLine.web.log)
        gemini.queue[:] = [called("find_architects", action="portfolio", architect="Areeba Ahmad"), said("Here is the work of Areeba Ahmad.")]
        reply = one("Show me Areeba Ahmad's portfolio")
        files = [s for s in PretendLine.web.log[before:] if s["kind"] == "file"]
        yes("a portfolio: the one-page summary as a file", files and files[0]["content"][:5] == b"%PDF-" and "ummary" in files[0]["filename"], ([f["filename"] for f in files], reply))
        # 28 December 2026, the project owner's first look at a real Slack: both files, as on the page
        import portfolio_check
        store, own_pdf = slack_bot.portfolio_store, (HERE / "demo_drawings" / "ground_floor_v1.pdf").read_bytes()
        with accounts.acting(check_setup.as_architect("Areeba Ahmad")):
            used = store.use_pdf(portfolio_check.prepare(own_pdf), True)
        full, both = store.full_pdf("AR015"), lambda since: [s for s in PretendLine.web.log[since:] if s["kind"] == "file"]
        for language, words, said_there in (("english", "Show me Areeba Ahmad's portfolio again", "The full portfolio of Areeba Ahmad, their own PDF with 1 page:"),
                                            ("roman_urdu", "Areeba Ahmad ka portfolio dikhao", "Areeba Ahmad ka poora portfolio, un ki apni PDF, 1 safha:"),
                                            ("urdu_script", "اریبہ احمد کا پورٹ فولیو دکھائیں", "Areeba Ahmad کا پورا پورٹ فولیو، ان کی اپنی PDF، 1 صفحہ:")):
            before = len(PretendLine.web.log)
            gemini.queue[:] = [called("find_architects", action="portfolio", architect="Areeba Ahmad"),
                               said({"english": "Here is the work of Areeba Ahmad.", "roman_urdu": "Yeh Areeba Ahmad ka kaam hai.", "urdu_script": "یہ اریبہ احمد کا کام ہے۔"}[language])]
            one(words)
            wait_for(lambda: len(both(before)) == 2, 10)   # noqa: B023
            files = both(before)
            shown = [f.get("initial_comment") or "" for f in files]
            yes(f"{language}: then the architect's own PDF, the same bytes as on the page, with words that say what it is", used.get("ok") and len(files) == 2
                and "ummary" in files[0]["filename"] and files[1]["content"] == full != files[0]["content"] and files[1]["filename"] == "Full_portfolio_Areeba_Ahmad.pdf"
                and files[1]["channel"] == "D-U1" and said_there in re.sub("[\u2066-\u2069]", "", shown[1]), ([f["filename"] for f in files], shown, used))
        before, real, gate = len(PretendLine.web.log), PretendLine.web.files_upload_v2, threading.Event()

        def slow(**values):   # a big file on a slow line
            if values["filename"].startswith("Full_"):
                gate.wait(30)
            return real(**values)
        PretendLine.web.files_upload_v2 = slow
        try:
            gemini.queue[:] = [called("find_architects", action="portfolio", architect="Areeba Ahmad"), said("Here is the work of Areeba Ahmad.")]
            one("Show me the portfolio of Areeba Ahmad")
            gemini.queue[:] = [said("I can help you with a consultation too.")]
            reply = one("Thanks, what else can you do?")
            yes("a big file on a slow line: the next message has its answer meanwhile", "consultation" in reply and len(both(before)) == 1, (reply, [f["filename"] for f in both(before)]))
            gate.set()
            yes("and the file still comes", wait_for(lambda: len(both(before)) == 2, 10), [f["filename"] for f in both(before)])
        finally:
            gate.set()
            PretendLine.web.files_upload_v2 = real
        before, real_pdf = len(PretendLine.web.log), store.full_pdf

        def gone(who):
            raise FileNotFoundError("There is no full portfolio for this architect now.")
        store.full_pdf = gone
        try:
            gemini.queue[:] = [called("find_architects", action="portfolio", architect="Areeba Ahmad"), said("Here is the work of Areeba Ahmad.")]
            one("Show me Areeba Ahmad's portfolio please")
            wait_for(lambda: any("The full portfolio of Areeba Ahmad" in str(s.get("text")) for s in PretendLine.web.log[before:]), 10)
        finally:
            store.full_pdf = real_pdf
        told = [str(s.get("text")) for s in PretendLine.web.log[before:] if s["kind"] == "post"]
        yes("the own PDF cannot be sent: the summary is there, and one line says where it opens", len(both(before)) == 1 and any("opens in the" in t and "|Build Smart app>" in t for t in told), told)
        before = len(PretendLine.web.log)
        PretendLine.web.refuse["file"] = "not_allowed"
        gemini.queue[:] = [called("hiring", action="show_agreement"), said("Here is your agreement A002. The contract PDF is below. Do you want to accept or reject it?")]
        reply = one("Show me my agreement once more")
        yes("Slack takes no file: the words are there, and where the PDF opens", "480,000" in reply and "I could not put the PDF here" in reply
            and "|Build Smart app>" in reply, reply)

    with group("6. The architect's drawings: news by itself, the picture and the PDF, a typed YES"):   # 27 December 2026
        import drawings
        import portfolio_check
        zainab, fahad = check_setup.as_homeowner("Zainab Iqbal"), check_setup.as_architect("Ar. Fahad")
        plans = [portfolio_check.prepare((HERE / "demo_drawings" / f"ground_floor_v{n}.pdf").read_bytes()) for n in (1, 2)]
        fresh(U1=zainab)
        came = lambda kind: [s for s in PretendLine.web.log if s["kind"] == kind]  # noqa: E731
        gemini.queue[:] = [called("site_visit", action="ask_drawing")]
        reply = one("When the drawing is ready, please send it to me.")
        yes("asking for it: the card with the person's own words, nothing saved", "Shall I pass your message on?" in reply and "*Your words:* When the drawing is ready, please send it to me." in reply
            and "write *YES*" in reply and not drawings.requests(), reply)
        gemini.queue[:] = [called("site_visit", action="ask_drawing")]
        reply = one("YES")
        yes("a typed YES sends it", "I passed your message on to Ar. Fahad" in reply and len(drawings.requests()) == 1, reply)
        before = len(PretendLine.web.log)
        with accounts.acting(fahad):
            done = drawings.send("P002", plans[0], "Ground floor plan", "First layout.")
        wait_for(lambda: len(PretendLine.web.log) > before, 5)
        time.sleep(0.5)
        news = [words_of(s) for s in PretendLine.web.log[before:] if s["kind"] == "post"]
        yes("the new drawing is told by itself, once, with what to write to see it", done["ok"] and len(news) == 1 and "Ground floor plan, version 1" in news[0] and "*show my drawing*" in news[0], news)
        yes("telling is not looking: the red number stays, and no file came by itself", drawings.unread(zainab) == 1 and not came("file"))
        gemini.queue[:] = [called("site_visit", action="drawings")]
        reply = one("show my drawing")
        files = came("file")
        yes("then the picture of the page and the PDF, only in this conversation", "Here is Ground floor plan from Ar. Fahad" in reply and [f["filename"] for f in files]
            == ["Ground floor plan, version 1.png", "Ground floor plan, version 1.pdf"] and files[0]["content"].startswith(b"\x89PNG") and files[1]["content"] == plans[0]["pdf"]
            and {f["channel"] for f in files} == {"D-U1"}, (reply, [(f["filename"], f["channel"]) for f in files]))
        yes("seen in Slack is seen on the page", drawings.unread(zainab) == 0 and not any(n["event"] == "drawing_sent" and n["unread"] for n in updates.feed(zainab)))
        gemini.queue[:] = [called("site_visit", action="drawing_changes", changes="Bigger kitchen and a pool")]
        reply = one("The kitchen is too small. We have two cars.")
        yes("changes: a list of the person's own sentences", "*Changes:* 1. The kitchen is too small.\n2. We have two cars." in reply and "pool" not in reply and drawings.newest("P002")["status"] == "waiting", reply)
        gemini.queue[:] = [called("site_visit", action="drawing_changes", changes="Bigger kitchen and a pool")]
        reply = one("yes")
        yes("the YES sends exactly that list", drawings.listed(drawings.newest("P002"), "changes") == ["The kitchen is too small.", "We have two cars."] and "your 2 changes" in reply, reply)
        with accounts.acting(fahad):
            drawings.send("P002", plans[1], "Ground floor plan", "", ["It is 12 x 13 feet now.", "Both fit in the porch now."])
        gemini.queue[:] = [called("site_visit", action="approve_drawing")]
        before = len(came("file"))
        reply = one("I approve it")
        yes("a version that was not looked at cannot be approved: it is shown first", "Please look at the drawing first" in reply and len(came("file")) == before + 2 and drawings.newest("P002")["status"] == "waiting", reply)
        gemini.queue[:] = [called("site_visit", action="approve_drawing")]
        reply = one("I approve it")
        yes("then the card says what starts next", "*What starts:* Ar. Fahad can send stage 2, Plans and 3D." in reply and "section 6" in reply and drawings.newest("P002")["status"] == "waiting", reply)
        gemini.queue[:] = [called("site_visit", action="approve_drawing")]
        reply = one("YES")
        yes("and the YES approves it", drawings.newest("P002")["status"] == "approved" and "You approved Ground floor plan, version 2" in reply, reply)
        PretendLine.web.refuse["file"] = "not_allowed"
        gemini.queue[:] = [called("site_visit", action="drawings")]
        reply = one("show my drawing again")
        yes("Slack takes no file: the words are there, and where it opens", "is the final drawing of stage 1" in reply and "I could not put the PDF here" in reply, reply)

# =====================================================================================================================
if "down" in chosen:
    with group("7. Slack does not take the answer"):
        fresh(U1=ALI)
        slot, had = free_slot(), len(bookings())
        ask_for(slot)
        PretendLine.web.refuse["post"] = "service_unavailable"
        gemini.queue[:] = says_yes(slot)
        one("YES")
        yes("the request is saved once, although the answer did not go out", len(bookings()) == had + 1)
        yes("the team sees it", error_path.recent(1)[0]["type"] == "slack", error_path.recent(1))
        PretendLine.web.refuse.clear()
        gemini.queue[:] = [said("You have one request waiting.")]
        answers = send("Did it work?")
        yes("the next message brings the lost answer first, then its own", len(answers) == 2 and "My last answer did not reach you" in answers[0]
            and "was sent" in answers[0] and "one request waiting" in answers[1], answers)
        gemini.queue[:] = [said("Hello.")]
        yes("and only once", len(send("Hello, how are you?")) == 1)
        fresh(U1=ALI)
        PretendLine.web.refuse["post"] = "service_unavailable"
        ask_for(slot)
        one("yes")
        yes("a yes while the request never went out sends nothing", len(bookings()) == had, len(bookings()))
        PretendLine.web.refuse.clear()
        heard = len(gemini.heard)
        reply = one("yes")
        yes("the request comes first, and the yes before it was seen does not count", len(bookings()) == had and "My last answer did not reach you" in reply
            and "*Architect:* Areeba Ahmad, Karachi" in reply and len(gemini.heard) == heard, reply)
        gemini.queue[:] = says_yes(slot)
        one("yes")
        yes("the yes after it was seen sends it", len(bookings()) == had + 1, len(bookings()))

    with group("7. Nobody decides about something that did not reach them"):   # SL12, SL13, SL17: the outside review of 27 December 2026
        state = lambda: next(a for a in tools.read_rows("agreements.csv") if a["homeowner_id"] == NADIA.id)["status"]  # noqa: E731
        shows = lambda: [called("hiring", action="show_agreement"), said("Do you want to accept this agreement? Please write accept or reject.")]  # noqa: E731
        accepts = lambda: [called("hiring", action="decide", architect="Shawal Khan", decision="accept"), said("You accepted the agreement. Your project has started.")]  # noqa: E731
        files = lambda: [s["filename"] for s in PretendLine.web.log if s["kind"] == "file"]  # noqa: E731
        for between in ((), ("Hello?", "Are you there?")):
            fresh(U1=NADIA)
            was = state()
            PretendLine.web.refuse.update(post="service_unavailable", file="service_unavailable")
            gemini.queue[:] = shows()
            one("Show me my agreement")
            for word in between:
                gemini.queue[:] = [said("Hello.")]
                one(word)
            gemini.queue[:] = accepts()
            one("I accept")
            yes(f"an agreement that never arrived cannot be accepted ({len(between)} other messages in between)", state() == was, state())
            PretendLine.web.refuse.clear()
            gemini.queue[:] = accepts()
            reply = one("I accept")
            yes("when Slack is back it comes first, with its PDF, and the word before it was seen does not count", state() == was and "480,000" in reply
                and "read it first" in reply and len(files()) == 1, (state(), reply, files()))
            reply = one("I accept")
            yes("the word after that counts", state() == "accepted" and "You accepted" in reply, (state(), reply))
        fresh(U1=ALI)
        slot, had = free_slot(), len(bookings())
        ask_for(slot)
        with later(minutes=slack_bot.CARD_MINUTES + 5):
            PretendLine.web.refuse["post"] = "service_unavailable"
            gemini.queue[:] = says_yes(slot)
            one("YES")
            one("YES")
            yes("a yes after half an hour, and the card that is shown again does not arrive: the next yes saves nothing", len(bookings()) == had, len(bookings()) - had)
            PretendLine.web.refuse.clear()
            reply = one("YES")
            yes("then the card arrives, still nothing is saved", len(bookings()) == had and "*Architect:* Areeba Ahmad, Karachi" in reply, reply)
            gemini.queue[:] = says_yes(slot)
            one("YES")
            yes("and the yes to it saves once", len(bookings()) == had + 1, len(bookings()) - had)
        fresh(U1=ALI)
        ask_for(slot)
        one("forget me")
        PretendLine.web.refuse["post"] = "service_unavailable"
        one("no")
        gemini.queue[:] = says_yes(slot)
        one("yes")
        yes("the request comes back after 'forget me' and 'no', but does not arrive: a yes saves nothing", len(bookings()) == had, len(bookings()) - had)
        PretendLine.web.refuse.clear()
        reply = one("yes")
        yes("it arrives first", len(bookings()) == had and "your chat is still here" in reply and "*Architect:* Areeba Ahmad, Karachi" in reply, reply)
        gemini.queue[:] = says_yes(slot)
        one("yes")
        yes("then the yes counts", len(bookings()) == had + 1, len(bookings()) - had)

        fresh(U1=ALI)
        PretendLine.web.bad_words = "a strange sign"
        gemini.queue[:] = [said("Here is a strange sign.")]
        one("Hello, how are you?")
        reply = one("Hello?")
        yes("Slack never takes one certain answer: the person reads that, and how to go on", "still does not arrive here" in reply and "*new chat*" in reply, reply)
        gemini.queue[:] = [said("In which city is your plot?")]
        yes("and 'new chat' goes on without it", "This is a new chat" in one("new chat") and "In which city" in one("I need an architect"))

    with group("7. What Slack kept while the app was away, a file without its data, an old chat"):   # SL16, SL18 to SL20
        fresh(U1=ALI)
        slack_bot.close()
        posts = lambda: [words_of(s) for s in PretendLine.web.log if s["kind"] == "post" and not is_small(s)]  # noqa: E731
        gemini.queue[:] = [said("In which city is your plot?")]
        PretendLine.waited = {"type": "message", "channel_type": "im", "user": "U1", "channel": "D-U1", "text": "I need an architect", "team": "T1", "ts": next_ts()}
        slack_bot.start()
        yes("a message that comes before the bot knows who it is gets its answer", wait_for(lambda: any("In which city" in p for p in posts()), 5), posts())
        PretendLine.waited = None
        gemini.queue[:] = [said("In which city is your plot?")]
        yes("a voice clip, and Slack does not tell its data: the person hears that only text is read", "text" in one("", subtype="file_share").lower())
        answers = send("Here is my plan", subtype="file_share")
        yes("the same beside words, which are answered", len(answers) == 2 and "In which city" in answers[1], answers)
        fresh(U1=ALI)
        slot, had = free_slot(), len(bookings())
        ask_for(slot)
        one("new chat")
        one("disconnect")
        slack_link.use_code("T1:U1", slack_link.new_code(ALI), "Demo workspace", "D-U1")
        gemini.queue[:] = says_yes(slot)
        one("yes")
        yes("disconnected and connected again: the chat that was left behind does not come back with its request", len(bookings()) == had
            and "Shall I send this request" not in str(gemini.heard[-1]), (len(bookings()) - had, str(gemini.heard[-1])[:300]))
        real_write = slack_link._write

        def held(data):
            raise PermissionError(13, "held by another program")
        slack_link._write = held
        try:
            reply = one("new chat")
        finally:
            slack_link._write = real_write
        yes("'new chat' that could not be written down is not claimed", "This is a new chat" not in reply and reply, reply)
        updates.emit("hire_accepted", {"homeowner_name": ALI.name, "homeowner_id": ALI.id, "architect": "Areeba Ahmad", "architect_id": "AR015"}, hid="H051")
        wait_for(lambda: any("H051" in p for p in posts()) or len(posts()) > 6, 5)
        time.sleep(0.4)
        mark, before, path = slack_link.link_of("T1:U1")["notice"], len(PretendLine.web.log), tools.DATA_DIR / "notifications.csv"
        data = path.read_bytes()
        path.write_bytes(b"")
        time.sleep(0.6)
        path.write_bytes(data)
        time.sleep(0.8)
        yes("the file of the notices was empty for a moment: no old notice comes again", mark and slack_link.link_of("T1:U1")["notice"] == mark
            and len(PretendLine.web.log) == before, (mark, slack_link.link_of("T1:U1")["notice"], [words_of(s)[:80] for s in PretendLine.web.log[before:]]))
        slack_link._write, link_before = held, slack_link.link_of("T1:U1")
        try:
            updates.emit("hire_accepted", {"homeowner_name": ALI.name, "homeowner_id": ALI.id, "architect": "Areeba Ahmad", "architect_id": "AR015"}, hid="H053")
            time.sleep(1)
            told = len(PretendLine.web.log) - before
        finally:
            slack_link._write = real_write
        written = wait_for(lambda: slack_link.link_of("T1:U1")["notice"] > link_before["notice"], 5)
        updates.emit("hire_accepted", {"homeowner_name": ALI.name, "homeowner_id": ALI.id, "architect": "Areeba Ahmad", "architect_id": "AR015"}, hid="H054")
        wait_for(lambda: len(PretendLine.web.log) - before > 1, 5)
        time.sleep(0.4)
        last = [s for s in PretendLine.web.log[before:] if s["kind"] == "post"]
        yes("a notice that was sent, but could not be written down, is told once; then it is written down, with its time", told == 1 and written and len(last) == 2
            and len(last[1]["blocks"]) == 1 and slack_link.link_of("T1:U1")["told"] > link_before.get("told", ""), (told, written, [len(s["blocks"]) for s in last]))
        before = len(PretendLine.web.log)
        real_text = updates.text
        updates.text = lambda row, language: "A very long note. " * 260
        try:
            updates.emit("hire_accepted", {"homeowner_name": ALI.name, "homeowner_id": ALI.id, "architect": "Areeba Ahmad", "architect_id": "AR015"}, hid="H052")
            wait_for(lambda: len(PretendLine.web.log) > before, 5)
        finally:
            updates.text = real_text
        blocks = [b for s in PretendLine.web.log[before:] for b in s.get("blocks") or []]
        yes("a very long notice goes out in pieces that Slack takes", len(blocks) >= 2 and all(len(b["text"]["text"]) <= 3000 for b in blocks if b["type"] == "section"),
            [len(b["text"]["text"]) for b in blocks if b["type"] == "section"])

    with group("7. A wrong token, no internet"):
        slack_bot.close()
        errors = len(error_path.recent(1000))
        PretendLine.problem, PretendLine.opened = Refused("invalid_auth"), 0
        slack_bot.start()
        wait_for(lambda: slack_bot.status()["state"] == "not connected")
        now = slack_bot.status()
        time.sleep(0.3)
        yes("a wrong token: the admin reads Slack's word, one row for the team, no second try", "invalid_auth" in now["error"] and PretendLine.opened == 1
            and len(error_path.recent(1000)) == errors + 1, (now, PretendLine.opened))
        yes("no token is in an error", not any(token in json.dumps(error_path.recent(1000)) + now["error"] for token in MADE_UP))
        slack_bot.close()
        PretendLine.problem = OSError("getaddrinfo failed")
        real_wait = threading.Event.wait
        slack_bot.start()
        bot = slack_bot._holder().bot
        wait_for(lambda: slack_bot.status()["state"] == "not connected")
        PretendLine.problem = None
        bot.closed.wait = lambda seconds=None, plain=bot.closed.wait: plain(min(seconds or 0, 0.05))   # the five seconds are not waited here
        yes("no internet: the bot tries again by itself", wait_for(lambda: slack_bot.status()["state"] == "connected", 12), slack_bot.status())
        errors = len(error_path.recent(1000))
        PretendLine.now.web.withdrawn, PretendLine.now.up = "token_revoked", False
        yes("a lost line is seen, and the admin reads why, once", wait_for(lambda: slack_bot.status()["state"] == "connecting again" and "token_revoked"
            in slack_bot.status()["error"], 5) and not time.sleep(0.5) and len(error_path.recent(1000)) == errors + 1, slack_bot.status())
        fresh(U1=ALI)
        PretendLine.web.refuse["post"] = "account_inactive"
        gemini.queue[:] = [said("Hello.")]
        one("Hello, how are you?")
        yes("the line is open, but Slack refuses the answers: the admin reads that too", "account_inactive" in slack_bot.status()["error"], slack_bot.status())

# =====================================================================================================================
if "bot" in chosen:
    with group("8. One bot for the whole app"):
        fresh(U1=ALI)
        first = slack_bot._holder().bot
        for _ in range(5):
            slack_bot.start()
        yes("many visits, one bot", slack_bot._holder().bot is first and PretendLine.now.up)
        entered, go = threading.Event(), threading.Event()

        def slow(contents):
            entered.set()
            go.wait(10)
            return said("In which city is your plot?")
        gemini.queue[:] = [slow]
        send("I need an architect", wait=False)
        entered.wait(10)
        older, was_open = PretendLine.now, []
        real, real_open = sys.modules["tools"], PretendLine.open

        def opens(self, *args):
            was_open.append(older.up)
            return real_open(self, *args)
        PretendLine.open = opens
        sys.modules["tools"] = SimpleNamespace(**vars(real))   # Streamlit loaded our code again
        try:
            slack_bot.start()
            yes("our code was changed: a new bot takes over, and its line opens after the older one is closed", wait_for(
                lambda: slack_bot.status()["state"] == "connected", 5) and was_open == [False], (was_open, slack_bot.status()))
        finally:
            sys.modules["tools"], PretendLine.open = real, real_open
        second = slack_bot._holder().bot
        gemini.queue[:] = [said("Peshawar, good.")]
        send("In Peshawar", wait=False)   # to the new bot, while the older one still answers
        time.sleep(0.6)
        waits = len(gemini.heard)
        go.set()
        wait_for(lambda: not first.running and not second.running and not second.talks)
        posts = [words_of(s) for s in PretendLine.web.log if s["kind"] == "post" and not is_small(s)]
        yes("the running answer still comes", second is not first and first.closed.is_set() and any("In which city" in p for p in posts), posts)
        yes("the next message waits for it, so both stand in the chat", waits == 1 and any("Peshawar, good" in p for p in posts)
            and len(second._chat(slack_bot.Place("T1", "U1", "D-U1", ""), ALI, slack_link.link_of("T1:U1")).messages) == 4, (waits, posts))
        older = SimpleNamespace(closed=threading.Event(), running=0, thread=threading.Thread(target=lambda: None), ended=[])   # a bot of the version before this one
        older._shut, older.close, older.is_old = (lambda: older.ended.append("line")), (lambda *a, **k: older.ended.append("closed")), (lambda: True)
        older.thread.start()
        holder, now = slack_bot._holder(), slack_bot._holder().bot
        holder.bot = older
        slack_bot.start()
        yes("a bot that older code made is closed too, and the new one takes over", wait_for(lambda: slack_bot.status()["state"] == "connected", 5)
            and holder.bot is not older and wait_for(lambda: older.ended == ["line", "closed"], 5) and older.closed.is_set(), (slack_bot.status(), older.ended))
        now.close()
        for number, counts in ((2, 1), (3, 2), (2, 2), (1, 1)):   # after the first word: Slack asked for a new line, and our old one still counts
            PretendLine.now.on_raw(f'{{"type":"hello","num_connections":{number}}}')
            yes(f"a new line of this app, and Slack counts {number}: the page says {counts}", slack_bot.status()["connections"] == counts, slack_bot.status()["connections"])
        slack_bot._holder().bot.connections = 0
        PretendLine.now.on_raw('{"type":"hello","num_connections":2}')
        yes("the first line of this app, and Slack counts 2: another copy uses the same tokens", slack_bot.status()["connections"] == 2)
        os.environ["SLACK_BOT_TOKEN"] = ""
        slack_bot.start()
        yes("a token is taken away: the bot goes", slack_bot._holder().bot is None and slack_bot.status()["state"] == "off")
        env = mcp_link.server_env()
        os.environ["SLACK_BOT_TOKEN"], os.environ["SLACK_APP_TOKEN"] = MADE_UP
        env.update(mcp_link.server_env())
        yes("the server process never gets a Slack token", not any(name in env for name in slack_bot.TOKENS) and not any(t in env.values() for t in MADE_UP))
        yes("every module of the bot counts for 'our code was changed'", set(slack_bot._parts()) >= {"slack_bot", "agent", "tools", "one_turn", "slack_link", "slack_text"})
        yes("a check never starts the real bot, whatever is in .env", 'os.environ["SLACK_BOT_TOKEN"] = os.environ["SLACK_APP_TOKEN"] = ""'
            in (HERE / "check_setup.py").read_text(encoding="utf-8"))

# =====================================================================================================================
if "line" in chosen:
    class SmallSlack:
        """A Slack on this computer: the few web calls, and one websocket that hands over events and collects the acknowledgements."""
        def __init__(self):
            self.calls, self.acks, self.sockets, self.refused = [], [], [], ""
            outer = self

            class Handler(BaseHTTPRequestHandler):
                def log_message(self, *args):
                    pass

                def do_POST(self):
                    body = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode("utf-8", "replace")
                    name = self.path.rsplit("/", 1)[-1]
                    outer.calls.append((name, body, self.headers.get("Authorization", "")))
                    answer = {"auth.test": {"ok": True, "user_id": "UBOT", "team_id": "T1", "team": "Small Slack", "user": "build-smart", "bot_id": "B1"},
                              "apps.connections.open": {"ok": True, "url": f"ws://127.0.0.1:{outer.port}/line"}}.get(name, {"ok": True, "ts": f"{len(outer.calls)}.1", "channel": "D-U1"})
                    if name == "apps.connections.open" and outer.refused:
                        answer = {"ok": False, "error": outer.refused}
                    data = json.dumps(answer).encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)

                def do_GET(self):
                    key = self.headers["Sec-WebSocket-Key"]
                    accept = base64.b64encode(hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode()
                    self.wfile.write((f"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: {accept}\r\n\r\n").encode())
                    self.wfile.flush()
                    outer.sockets.append(self.connection)
                    outer.hand_over({"type": "hello", "num_connections": 1, "debug_info": {}, "connection_info": {"app_id": "A1"}})
                    try:
                        while True:
                            head = self.rfile.read(2)
                            if len(head) < 2:
                                break
                            kind, size = head[0] & 15, head[1] & 127
                            size = struct.unpack(">H", self.rfile.read(2))[0] if size == 126 else size
                            mask = self.rfile.read(4)
                            data = bytes(b ^ mask[i % 4] for i, b in enumerate(self.rfile.read(size)))
                            if kind == 1:
                                outer.acks.append(json.loads(data)["envelope_id"])
                            elif kind == 9:   # a ping
                                self.connection.sendall(bytes([0x8A, len(data)]) + data)
                            elif kind == 8:
                                break
                    except (OSError, ValueError):
                        pass
                    self.close_connection = True

            self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
            self.server.daemon_threads = True
            self.port = self.server.server_address[1]
            threading.Thread(target=self.server.serve_forever, daemon=True).start()

        def hand_over(self, message: dict):
            data = json.dumps(message).encode()
            size = bytes([len(data)]) if len(data) < 126 else bytes([126]) + struct.pack(">H", len(data))
            self.sockets[-1].sendall(b"\x81" + size + data)

        def event(self, envelope: str, event: dict, again: int = 0):
            self.hand_over({"envelope_id": envelope, "type": "events_api", "accepts_response_payload": False, "retry_attempt": again, "retry_reason": "timeout" if again else "",
                            "payload": {"type": "event_callback", "team_id": "T1", "api_app_id": "A1", "event_id": "Ev1", "event_time": 1, "authorizations":
                                        [{"team_id": "T1", "user_id": "UBOT", "is_bot": True}], "event": event}})

        def named(self, name):
            return [body for called_name, body, _ in self.calls if called_name == name]

    with group("9. The real Slack library, against a small Slack on this computer"):
        fresh()
        slack_bot.close()
        for name in [n for n in os.environ if n.lower() in ("http_proxy", "https_proxy", "all_proxy")]:   # this computer only: no proxy
            os.environ.pop(name)
        small = SmallSlack()
        slack_bot.API, slack_bot.PING_SECONDS = f"http://127.0.0.1:{small.port}/api/", 1
        slack_bot.use_line(None)
        slack_bot.start()
        yes("the bot opens its line and knows who it is", wait_for(lambda: slack_bot.status()["state"] == "connected")
            and slack_bot.status()["workspace"] == "Small Slack" and wait_for(lambda: slack_bot.status()["connections"] == 1), slack_bot.status())
        yes("each web call has the bot's token, only the line is opened with the app's token",
            {(name, auth) for name, _, auth in small.calls} == {("auth.test", f"Bearer {MADE_UP[0]}"), ("apps.connections.open", f"Bearer {MADE_UP[1]}")}, small.calls)
        event = {"type": "message", "channel_type": "im", "user": "U1", "channel": "D-U1", "text": "Hello there", "team": "T1", "ts": "1.1"}
        asked = time.monotonic()
        small.event("env-1", event)
        acked = wait_for(lambda: "env-1" in small.acks, 5)
        quick = time.monotonic() - asked
        yes("a message is acknowledged at once, before the answer (Slack waits 3 seconds)", acked and quick < 1.5, quick)
        small.event("env-2", event, again=1)
        wait_for(lambda: len(small.named("chat.postMessage")) >= 2, 8)
        settle()
        answers = [b for b in small.named("chat.postMessage") if "connect" in b and "Reading" not in b]
        yes("the person gets the answer, once, although Slack sent the message twice; both are acknowledged", len(answers) == 1 and set(small.acks) >= {"env-1", "env-2"},
            (len(answers), small.acks))
        yes("the small line came and went", len(small.named("chat.delete")) == 1)
        small.event("env-3", {"type": "app_mention", "user": "U1", "channel": "C1", "text": "<@UBOT> hello", "ts": "2.1"})
        yes("a mention in a channel arrives too", wait_for(lambda: any("only in a direct message" in b.replace("+", " ") for b in small.named("chat.postMessage")), 5),
            small.named("chat.postMessage")[-1:])
        small.hand_over({"type": "disconnect", "reason": "refresh_requested", "debug_info": {}})   # Slack does this every few hours
        yes("Slack asks for a new line: it is opened at once", wait_for(lambda: len(small.sockets) == 2, 10), len(small.sockets))
        time.sleep(0.5)
        small.event("env-4", dict(event, ts="3.1"))
        yes("and the next message is answered", wait_for(lambda: "env-4" in small.acks, 10), small.acks)
        with contextlib.suppress(OSError):
            small.sockets[-1].shutdown(socket.SHUT_RDWR)
        again = wait_for(lambda: len(small.sockets) == 3, 40)
        time.sleep(0.5)
        if again:
            small.event("env-5", dict(event, ts="4.1"))
        yes("a line that is lost without a word is opened again too", again and wait_for(lambda: "env-5" in small.acks, 10), len(small.sockets))
        settle()
        slack_bot.ASK_SECONDS, small.refused = 1, "token_revoked"   # the owner made a new app token; the bot's own token still works
        with contextlib.suppress(OSError):
            small.sockets[-1].shutdown(socket.SHUT_RDWR)
        yes("only the app's token is withdrawn: the admin reads why the line stays closed", wait_for(
            lambda: slack_bot.status()["state"] == "connecting again" and "token_revoked" in slack_bot.status()["error"], 40), slack_bot.status())
        slack_bot.ASK_SECONDS = 60
        before = threading.active_count()
        slack_bot.close()
        yes("closing it ends its line", wait_for(lambda: not any(t.name == "slack-bot" and t.is_alive() for t in threading.enumerate()), 10), before)
        small.server.shutdown()
        slack_bot.API, slack_bot.PING_SECONDS = "https://slack.com/api/", 5

# =====================================================================================================================
if "page" in chosen:
    def page(who, role="homeowner"):
        at = AppTest.from_file(str(HERE / "app.py"), default_timeout=300)
        at.session_state["logins"] = check_setup.slots(who)
        if role != "homeowner":
            at.session_state["mode"] = {"admin": "🛠️ Admin panel", "architect": "📐 Architect side (demo)"}[role]
        return at.run()

    def all_words(at) -> str:
        return " ".join(str(m.value) for kind in (at.markdown, at.caption, at.code) for m in kind)

    with group("10. The page: Get a code, Connected, Disconnect"):
        fresh()
        at = page(ALI)
        yes("Account has Slack, with a button for a code", any(e.label == "Slack" for e in at.expander) and any(b.key == "slack_new_code" for b in at.button)
            and not at.exception, at.exception)
        yes("the state is a small line in the sidebar", "Slack: connected" in all_words(at), all_words(at)[-400:])
        at.button(key="slack_new_code").click().run()
        shown = next((c.value for c in at.code if c.value.startswith("connect ")), "")
        yes("the code comes as a line to copy, with where to send it", re.fullmatch(r"connect [A-Z2-9]{4}-[A-Z2-9]{4}", shown)
            and "within 10 minutes" in all_words(at) and "the app **Build Smart AI Assistant**" in all_words(at), shown)
        at.run()
        yes("a refresh of the page keeps showing the same code", next((c.value for c in at.code if c.value.startswith("connect ")), "") == shown)
        reply = one(shown)
        at.run()
        yes("used in Slack: the page says Connected, and the code is gone", "You are connected as *Ali Khan*" in reply and "Connected in the workspace" in all_words(at)
            and not any(c.value.startswith("connect ") for c in at.code), all_words(at)[-600:])
        other = page(NADIA)
        yes("while he is connected, another account does not see it", "Connected in the workspace" not in all_words(other) and "Demo workspace" not in all_words(other)
            and any(b.key == "slack_new_code" for b in other.button), all_words(other)[-400:])
        at.button(key="slack_cut").click().run()
        yes("Disconnect", slack_link.of(ALI) is None and any(b.key == "slack_new_code" for b in at.button) and not at.exception)
        at.button(key="slack_new_code").click().run()
        shown = next((c.value for c in at.code if c.value.startswith("connect ")), "")
        at.session_state["logins"] = check_setup.slots(NADIA)   # the same browser, another account
        at.run()
        yes("another account in the same browser does not see the code of this one", shown and shown not in all_words(at) and not at.exception, all_words(at)[-400:])
        admin = page(accounts.Identity("admin", "admin", "Admin"), "admin")
        yes("the admin sees the state under Health", "Build Smart in Slack" in all_words(admin) and "Demo workspace" in all_words(admin) and not admin.exception,
            admin.exception)
        fresh(U1=ALI)
        slot = free_slot()
        ask_for(slot)
        gemini.queue[:] = says_yes(slot)
        one("YES")
        made = bookings()[-1]["consultation_id"]
        with accounts.acting(check_setup.as_architect("Areeba Ahmad")):
            architect.answer_consultation("Areeba Ahmad", made, "accept")
        at = page(ALI)
        yes("the Slack chat is not under My chats on the page", not chat_store.mine(ALI.id))
        news = next(row for row in updates.feed(ALI) if made in json.dumps(updates.values_of(row)))
        at.button(key=next(b.key for b in at.button if b.key.startswith("open_") and b.key.endswith(news["notification_id"]))).click().run()
        yes("Open on the news about a request that was made in Slack shows its record on the page", not at.exception and at.session_state["messages"]
            and "Areeba Ahmad" in at.session_state["messages"][-1]["text"] and at.session_state["messages"][-1]["opened"][1] == made,
            (at.exception, at.session_state["messages"][-1:]))
        gemini.queue[:] = [said("You have a consultation with Areeba Ahmad.")]
        yes("and the chat in Slack goes on as before", "You have a consultation" in one("What did I book?"))
        os.environ["SLACK_BOT_TOKEN"] = os.environ["SLACK_APP_TOKEN"] = ""
        at = page(ALI)
        yes("without the two tokens the page says nothing about Slack", "Slack" not in all_words(at) and not any(e.label == "Slack" for e in at.expander), all_words(at)[-300:])

# =====================================================================================================================
if "words" in chosen:
    with group("11. The words and the manifest"):
        three = {name: value for name, value in vars(slack_text).items() if isinstance(value, dict) and set(value) == set(one_turn.LANGUAGE_INDEX)}
        holes = {name: [sorted(re.findall(r"{(\w+)}", text)) for text in value.values()] for name, value in three.items()}
        yes("every sentence is there in three languages, with the same places to fill", len(three) >= 20 and all(h[0] == h[1] == h[2] for h in holes.values()), holes)
        yes("Urdu sentences are in Urdu script, and no sentence has a long dash", all(re.search("[ء-ی]", value["urdu_script"]) for value in three.values())
            and not any("—" in text or "–" in text for value in three.values() for text in value.values()))
        long = "\n\n".join(f"Paragraph {n} " + "word " * 120 for n in range(12))
        parts = slack_text.pieces(long)
        yes("a long text is cut between paragraphs, nothing is lost", all(len(p) <= slack_text.LONGEST for p in parts) and all(p.startswith("Paragraph") for p in parts)
            and " ".join(" ".join(parts).split()) == " ".join(long.split()), [len(p) for p in parts])
        yes("a text without a space is cut too", [len(p) for p in slack_text.pieces("x" * 7000)] == [2900, 2900, 1200])
        for asked, wanted in (("YES", True), ("yes please", True), ("haan", True), ("ہاں", True), ("jee haan, kar dein", True), ("yes but later", False),
                              ("yes?", False), ("not yes", False), ("Yes, 11 AM is better", False)):
            yes(f"a lone yes only: '{asked}' is {'one' if wanted else 'none'}", agent.said_yes(asked) is wanted)
        for asked, wanted in (("connect 7K4M-92QX", "7K4M92QX"), ("7k4m-92qx", "7K4M92QX"), ("Connect: 7K4M 92QX", "7K4M92QX"), ("Peshawar", ""), ("connect me with an architect", ""),
                              ("My house is 30-60", "")):
            found = slack_bot.CONNECT_RE.match(asked)
            yes(f"a code is only a code: '{asked}'", slack_link.tidy("".join(p for p in (found.groups() if found else ()) if p)) == wanted)
        manifest = json.loads((HERE / "slack_manifest.json").read_text(encoding="utf-8"))
        shown = manifest["display_information"]
        yes("the manifest: no channel is read, no user list, no buttons, Socket Mode", manifest["oauth_config"]["scopes"] == {
            "bot": ["app_mentions:read", "chat:write", "files:write", "im:history"]} and manifest["settings"]["event_subscriptions"] == {"bot_events": ["app_mention", "message.im"]}
            and manifest["settings"]["socket_mode_enabled"] and not manifest["settings"]["interactivity"]["is_enabled"])
        yes("the manifest keeps Slack's lengths", len(shown["name"]) <= 35 and len(shown["description"]) <= 140 and 175 <= len(shown["long_description"]) <= 4000
            and re.fullmatch("#[0-9a-f]{6}", shown["background_color"]) and shown["name"] == manifest["features"]["bot_user"]["display_name"] == slack_ui.APP_NAME,
            {k: len(v) for k, v in shown.items()})

slack_bot.close()
mcp_link.close()
print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
