# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Build Smart in Slack (26 December 2026): the same assistant, the same rules and the same MCP server, in a direct message.

The app starts the bot itself (start(), at every run of the page), when SLACK_BOT_TOKEN and SLACK_APP_TOKEN are set: no second
window and no address. It lives in threads of the app and calls the tools through the app's one MCP server (mcp_link.py), so a
rule changed in one place is changed on the page and in Slack. Socket Mode: the app opens the line to Slack and keeps it. The bot
works while the app is awake; after a restart it starts with the first visit of the page.

How a message goes:
  1. Slack hands it over; it is acknowledged at once, so Slack does not send it again. One that comes twice counts once.
  2. Three quick messages are one turn: the bot waits until nothing came for BURST_SECONDS.
  3. Who is it? slack_link.py knows the account behind this Slack person, while the login still fits. Nobody types a password here.
  4. one_turn.py answers, as on the page: the same agent, locks, limits, reply checks and once-only keys.
  5. What would be saved is shown with every detail, and only a YES of the same person in the same place sends it, for
     CARD_MINUTES. A yes that was written before the details were shown does not count. The answer of an architect comes here by
     itself.

Only direct messages. The bot is not allowed to read a channel (slack_manifest.json); when somebody mentions it in one, it says
where to write. Tests: test_slack.py, with a pretend Slack.
"""
import atexit
import collections
import hashlib
import hmac
import html
import logging
import os
import re
import sys
import threading
import time
import types
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

import accounts
import activity
import agent
import chat_store
import drawings
import email_approval
import error_path
import friendly_time
import limits
import one_turn
import portfolio_pdf
import portfolio_store
import slack_link
import slack_text
import tools
import updates

TOKENS = ("SLACK_BOT_TOKEN", "SLACK_APP_TOKEN")
BURST_SECONDS = 3.0        # after the last message, before the answer
CARD_MINUTES = 30          # a YES after this long shows the request again instead of sending it
TURNS_AT_ONCE = 4          # the others wait in their own order
NEWS_SECONDS = 3.0         # how often the notices are looked at (one look at a file's time)
NEWS_AT_ONCE = 5
FILE_SECONDS = 300         # a portfolio of 22 MB on a slow line; every other call has 30
BIG_FILES = threading.BoundedSemaphore(2)   # portfolios on their way at the same time, for the memory of a small server
SEEN = 1000                # so many messages are remembered, to know one that comes twice
ASK_SECONDS = 60           # a line that stays closed: so often Slack is asked for the reason, for the admin
LONGEST_WAIT = 300         # between two tries, for the line and for a notice
PING_SECONDS = 5           # a line that is dead without a word (Wi-Fi, power) is noticed after about six of these
GIVE_UP = ("invalid_auth", "not_authed", "account_inactive", "token_revoked", "token_expired", "not_allowed_token_type", "missing_scope")
DOOR = "slack"
API = "https://slack.com/api/"   # the checks have a small Slack of their own on this computer

CODE = r"([A-HJ-NP-Z2-9]{4})[\s-]*([A-HJ-NP-Z2-9]{4})"
CONNECT_RE = re.compile(rf"^\W*(?:connect|code|link|jorein|joro)\b\W*{CODE}\W*$|^\W*([A-HJ-NP-Z2-9]{{4}})-([A-HJ-NP-Z2-9]{{4}})\W*$", re.IGNORECASE)
DISCONNECT_RE = re.compile(r"^\W*(?:disconnect|log\s?out|sign\s?out)(?:\s+(?:me|slack|please))?\W*$", re.IGNORECASE)
NEW_CHAT_RE = re.compile(r"^\W*(?:(?:start\s+(?:a\s+)?)?new\s+chat|nayi\s+chat|naya\s+chat|نئی\s+چیٹ)(?:\s+(?:please|shuru\s+kar\w*|شروع\s+کریں))?\W*$",
                         re.IGNORECASE)
OUR_WORDS_RE = re.compile(r"\W*(?:new\s+chat|forget\s+me|disconnect)\W*", re.IGNORECASE)   # the bot names them in every language
SLACK_MARK_RE = re.compile(r"<([@#!])[^>|]*(?:\|([^>]*))?>|<([^>|]+)(?:\|([^>]*))?>")
EMOJI_RE = re.compile(r"(?<!\w):(?:[a-z][a-z0-9_'+-]*|[+-]1|100)(?:::skin-tone-\d)?:(?!\w)", re.IGNORECASE)


def plain(text) -> str:
    """What the person typed. Slack sends an address as <https://...|words>, a name as <@U1>, & < > as &amp; &lt; &gt;, and an emoji
    as its English name (:slightly_smiling_face:), which is no word of the person: a message of emojis only stays one emoji."""
    def words(found):
        if found[1]:
            return found[2] or ""
        return found[4] or re.sub(r"^(?:mailto|tel):", "", found[3])
    typed = html.unescape(SLACK_MARK_RE.sub(words, str(text or ""))).strip()
    return re.sub(r"[ \t]{2,}", " ", EMOJI_RE.sub("", typed)).strip() or ("🙂" if typed else "")


def number(ts) -> tuple:
    """Slack's number of a message is its time ("1735290000.123456"), given by Slack to the person's and the bot's alike: the later
    one has the higher number. () when there is none."""
    return tuple(int(part) for part in ts.split(".")) if re.fullmatch(r"\d+\.\d+", ts := str(ts or "")) else ()


def language_of(text: str, before=None) -> str:
    """The language of a message, one of the three. Words that say nothing (YES, "disconnect", a name) keep the language before it."""
    found = "unknown" if OUR_WORDS_RE.fullmatch(text) else agent.own_language(text)
    if found not in one_turn.LANGUAGE_INDEX:
        found = "roman_urdu" if re.match(r"\W*nay[ia]\b", text, re.IGNORECASE) else before
    return one_turn.card_language(found)


def tokens() -> tuple[str, str]:
    return tuple(os.environ.get(name, "").strip() for name in TOKENS)


def is_on() -> bool:
    """Both tokens are there. Without them the app is as before, and nothing speaks of Slack."""
    return all(tokens())


# ---------- the line to Slack ----------
class Line:
    """Bolt in Socket Mode. The checks use a pretend one (use_line)."""

    def __init__(self, bot_token: str, app_token: str):
        from slack_bolt import App
        from slack_bolt.adapter.socket_mode import SocketModeHandler
        from slack_sdk import WebClient
        from slack_sdk.http_retry.builtin_handlers import ConnectionErrorRetryHandler, RateLimitErrorRetryHandler
        quiet = logging.getLogger("build_smart.slack")   # Bolt's own lines can hold what a person wrote
        quiet.setLevel(logging.CRITICAL)
        self.web, self.files = (WebClient(token=bot_token, base_url=API, timeout=seconds, logger=quiet, retry_handlers=[
            ConnectionErrorRetryHandler(max_retry_count=2), RateLimitErrorRetryHandler(max_retry_count=2)]) for seconds in (30, FILE_SECONDS))
        self.app = App(client=self.web, logger=quiet, token_verification_enabled=False)
        self.app_token = app_token
        self.handler = SocketModeHandler(self.app, app_token, logger=quiet, web_client=self.web, ping_interval=PING_SECONDS)

    def who(self) -> dict:
        """Who the bot is in this workspace. Raises when Slack refuses the bot token or cannot be reached."""
        found = self.web.auth_test()
        return {"user": found.get("user_id", ""), "team": found.get("team_id", ""), "workspace": found.get("team", ""),
                "name": found.get("user", "")}

    def open(self, on_message, on_mention, on_raw) -> None:
        """From here on messages come, those that Slack kept at once. Raises when Slack refuses the app token or cannot be reached."""
        self.app.event("message")(on_message)
        self.app.event("app_mention")(on_mention)
        self.handler.client.on_message_listeners.append(on_raw)
        self.handler.connect()

    def is_open(self) -> bool:
        return self.handler.client.is_connected()

    def why(self) -> None:
        """The line stays closed. From here a withdrawn token and a lost internet look the same, so both tokens are tried: raises the reason."""
        self.web.auth_test()
        self.web.apps_connections_open(app_token=self.app_token)

    def close(self) -> None:
        self.handler.close()


def problem_words(problem: Exception) -> str:
    """The short reason for the admin: Slack's own word ('invalid_auth'), never a token."""
    said = getattr(problem, "response", None)
    try:
        word = said.get("error") if said is not None else ""
    except Exception:   # noqa: BLE001  (an answer without a body)
        word = ""
    return error_path.mask(f"{type(problem).__name__}: {word or problem}")[:200]


# ---------- one place where a person talks to the bot ----------
Place = collections.namedtuple("Place", "team user channel thread")   # thread: "" for the conversation itself


class Talk:
    """The messages of one place that wait for an answer. One turn at a time, in their order."""

    def __init__(self):
        self.texts, self.last, self.working, self.note = [], 0.0, False, None   # texts: (the words, a file came too, Slack's number)


class Chat:
    """The chat of one place, as one_turn.py needs it."""

    def __init__(self, chat_id: str, limit_key: str, state: dict | None):
        self.chat_id, self.limit_key = chat_id, limit_key
        self.history = state["history"] if state else []
        self.messages = state["messages"] if state else []


class Steps:
    """The steps of a turn while it runs: one small message that changes, and goes when the reply is there."""

    def __init__(self, say, language: str):
        self.say, self.n = say, one_turn.LANGUAGE_INDEX[one_turn.card_language(language)]
        self.called = False

    def tool(self, label: str) -> None:
        self.say(label + "...")

    def told(self, what: str, **_) -> None:
        if what == "check":
            self.say(one_turn.STATUS["writing"][self.n])
        elif what == "try" and not self.called:   # the first call; "Reading your message..." stands there already
            self.called = True
            self.say(one_turn.STATUS["calling"][self.n])

    def tools_done(self) -> None:
        pass

    def finish(self, failed: bool, check) -> list:
        return []


# These two also meet a bot that was made by older code: they use only what every version of it has.
def take_down(bot, wait: float = 60) -> None:
    """No new message, no more news. The line goes first: Slack counts a message as delivered as soon as we have it, so what came
    in until then is still answered. Afterwards Slack gives the messages to the next line."""
    if not bot.closed.is_set():
        bot._shut()
        bot.closed.set()
    bot.thread.join(wait)


def busy(bot) -> bool:
    """A turn runs, in this bot or in the one before it."""
    before = getattr(bot, "before", None)
    return bool(bot.running or (before and busy(before)))


class Bot:
    def __init__(self, line_maker, used_tokens, parts, before=None):
        """before: the bot with the older code or other tokens. Its line goes before ours comes, and its running turns end before ours start."""
        self.make_line, self.tokens, self.parts, self.before = line_maker, used_tokens, parts, before
        self.line, self.me = None, {}
        self.state, self.since, self.error, self.connections = "starting", "", "", 0
        self.closed = threading.Event()
        self.door = threading.Lock()   # talks and seen
        self.talks, self.seen = {}, collections.OrderedDict()
        self.greeted = {}   # the language of people who are not connected yet, until they are
        self.room = threading.BoundedSemaphore(TURNS_AT_ONCE)
        self.running = 0
        self.side = ThreadPoolExecutor(max_workers=1, thread_name_prefix="slack-steps")
        self.client, self.day, self.news_stamp = None, "", None
        self.held, self.asked = {}, 0.0   # whose news did not go out (until when, how long); when Slack was asked what is wrong
        self.told = {}   # what slack_link could not write down: {the person: {"notice": the last one sent, "told": when}}
        self.thread = threading.Thread(target=self._live, daemon=True, name="slack-bot")

    # ---- its life ----
    def _live(self) -> None:
        wait = 5
        if self.before:
            take_down(self.before)   # two lines at once: each message reaches only one of them, and both would tell the news
            threading.Thread(target=self.before.close, daemon=True, name="slack-bot-close").start()
        while not self.closed.is_set():
            try:
                self.line = self.make_line(*self.tokens)
                self.me = self.line.who()   # before the line is open: a message can come at once
                self.line.open(self.on_message, self.on_mention, self.on_raw)
                break
            except Exception as problem:   # noqa: BLE001  (no internet, a wrong token: the page goes on, the admin sees it)
                self._shut()
                self._trouble("not connected", problem)
                if any(word in self.error for word in GIVE_UP):   # only the owner can repair this; the next start tries again
                    return
                self.closed.wait(wait)
                wait = min(wait * 2, LONGEST_WAIT)
        if self.closed.is_set():
            return self._shut()
        self.state, self.since, self.error = "connected", f"{datetime.now():%Y-%m-%d %H:%M:%S}", ""
        while not self.closed.wait(NEWS_SECONDS):
            try:
                self.state = "connected" if self.line.is_open() else "connecting again"   # Bolt opens a lost line by itself
                if self.state != "connected" and time.monotonic() - self.asked > ASK_SECONDS:
                    self.asked = time.monotonic()
                    self.line.why()
                if self.before and not busy(self.before):
                    self.before = None   # with its old code
                self._news()
            except Exception as problem:   # noqa: BLE001  (a notice that cannot be sent now is sent later)
                self._trouble(self.state, problem)

    def _trouble(self, state: str, problem: Exception) -> None:
        words = problem_words(problem)
        if words not in self.error:   # one row in learning/errors.csv for one trouble, not one for each try
            error_path.record("slack", words, "The page works as before. The bot tries again by itself.", needs_team=True)
        self.state, self.error = state, f"{datetime.now():%Y-%m-%d %H:%M:%S} {words}"

    def _shut(self) -> None:
        try:
            if self.line is not None:
                self.line.close()
        except Exception:   # noqa: BLE001  (it is on its way out)
            pass

    def close(self, wait: float = 60, hang_up: bool = True) -> None:
        """No new message; the turns that run end first. hang_up False: the program ends and the line with it (the library
        needs up to five seconds for its goodbye, and nobody waits that long after Ctrl+C)."""
        if hang_up:
            take_down(self, wait)
        self.closed.set()
        until = time.monotonic() + wait
        while self.running and time.monotonic() < until:
            time.sleep(0.05)
        self.side.shutdown(wait=False)

    def is_old(self) -> bool:
        """Other tokens, or Streamlit loaded our code again after a change: a new bot with the new code takes over."""
        return self.tokens != tokens() or any(sys.modules.get(name) is not module for name, module in self.parts.items())

    # ---- what comes from Slack (quick: Slack waits for the acknowledgement) ----
    def on_raw(self, text: str) -> None:
        """Slack's first word on a new line says how many lines this Slack app has. Every few hours Slack asks for a new line, and the
        library opens it before the old one goes: then our own old line is one of them, and no second copy of the app."""
        if isinstance(text, str) and '"hello"' in text and (found := re.search(r'"num_connections"\s*:\s*(\d+)', text)):
            n = int(found[1])
            self.connections = max(min(self.connections, n), n - 1) if self.connections else n

    def on_mention(self, event) -> None:
        if event.get("bot_id") or str(event.get("channel", "")).startswith("D") or not self._first_time(event):
            return   # D: a direct message, which on_message answers
        self._post(Place(self.me.get("team", ""), event.get("user", ""), event.get("channel", ""), event.get("thread_ts") or event.get("ts", "")),
                   slack_text.IN_A_CHANNEL)

    def on_message(self, event) -> None:
        """A direct message of a person of this workspace. Not: a bot, an edited or a deleted message, another workspace.
        thread_broadcast: an answer in a thread with "also send to the conversation" ticked."""
        if (event.get("channel_type") != "im" or event.get("bot_id") or not event.get("user") or event["user"] == self.me.get("user")
                or event.get("subtype") not in (None, "file_share", "thread_broadcast") or event.get("team", self.me.get("team")) != self.me.get("team")
                or self.closed.is_set() or not self._first_time(event)):
            return
        place = Place(self.me.get("team", ""), event["user"], event.get("channel", ""), event.get("thread_ts") or "")
        with self.door:
            talk = self.talks.setdefault(place, Talk())
            # the bot has no right to read files, so Slack can leave "files" out: the kind of the message is enough
            with_file = event.get("subtype") == "file_share" or event.get("files") or event.get("attachments")
            talk.texts.append((plain(event.get("text")), bool(with_file), event.get("ts")))
            talk.last = time.monotonic()
            starts = not talk.working
            talk.working = True
        if starts:
            threading.Thread(target=self._work, args=(place, talk), daemon=True, name="slack-talk").start()

    def _first_time(self, event) -> bool:
        """Slack sends a message again when it is not sure that it came. It counts once."""
        key = (event.get("channel"), event.get("ts"))
        with self.door:
            if key in self.seen:
                return False
            self.seen[key] = True
            while len(self.seen) > SEEN:
                self.seen.popitem(last=False)
        return True

    # ---- one place after the other ----
    def _work(self, place: Place, talk: Talk) -> None:
        with self.door:
            self.running += 1
        try:
            while True:
                self._working_line(place, talk)
                while (left := talk.last + BURST_SECONDS - time.monotonic()) > 0:
                    time.sleep(left)
                before, until = self.before, time.monotonic() + 60
                while before and busy(before) and time.monotonic() < until:   # two turns in one chat at the same time would forget each other
                    time.sleep(0.05)
                with self.door:
                    came, talk.texts = talk.texts, []
                try:
                    with self.room:
                        self._turn(place, talk, came)
                except Exception as problem:   # noqa: BLE001  (a bug: the person hears it, and the next message works)
                    error_path.record("crash", f"Slack: {type(problem).__name__}: {problem}", "The person was told that something went wrong.",
                                      details=error_path.details_of(problem))
                    self._post(place, one_turn.PROBLEM[language_of(came[-1][0])])
                self._line_goes(place, talk)
                with self.door:
                    if not talk.texts:   # what came meanwhile is the next turn
                        talk.working = False
                        self.talks.pop(place, None)
                        return
        finally:
            with self.door:
                self.running -= 1

    # ---- the small line "Reading your message...". It never stops an answer ----
    def _beside(self, job):
        """In the one thread for the small lines, in their order. None when the bot is closing."""
        try:
            return self.side.submit(job)
        except RuntimeError:
            return None

    def _working_line(self, place: Place, talk: Talk) -> None:
        words = slack_text.WORKING[language_of(talk.texts[-1][0], self._language_before(f"{place.team}:{place.user}"))]
        talk.note = self._beside(lambda: self._api("chat_postMessage", channel=place.channel, thread_ts=place.thread or None, text=words,
                                                   blocks=[slack_text.small(words)]))

    def _line_says(self, place: Place, talk: Talk, words: str) -> None:
        def change(note=talk.note):
            found = note and note.result()   # the same single thread did it before
            if found:
                self._api("chat_update", channel=place.channel, ts=found["ts"], text=words, blocks=[slack_text.small(slack_text.marked(words))])
        self._beside(change)

    def _line_goes(self, place: Place, talk: Talk) -> None:
        def remove(note=talk.note):
            found = note and note.result()
            if found:
                self._api("chat_delete", channel=place.channel, ts=found["ts"])
        self._beside(remove)

    def _language_before(self, who: str):
        """The language this person wrote in last, or None."""
        try:
            return self.greeted.get(who) or slack_link.link_of(who).get("language")
        except OSError:
            return None

    def _api(self, name: str, **values):
        """One call whose failure does not matter (the small line). None when it failed."""
        try:
            return getattr(self.line.web, name)(**values)
        except Exception:   # noqa: BLE001
            return None

    def _post(self, place: Place, text: str, blocks: list | None = None, again: bool = False) -> str:
        """A message to this place. Its number in Slack, or "" when Slack did not take it. again: that is known already."""
        try:
            sent = self.line.web.chat_postMessage(channel=place.channel, thread_ts=place.thread or None, text=text[:3000],
                                                  blocks=blocks or [slack_text.section(part) for part in slack_text.pieces(text)],
                                                  unfurl_links=False, unfurl_media=False)
            return str(sent.get("ts") or "sent")
        except Exception as problem:   # noqa: BLE001
            words = problem_words(problem)
            self.error = f"{datetime.now():%Y-%m-%d %H:%M:%S} {words}"   # the line can be open while Slack refuses each answer
            if not again:
                error_path.record("slack", words, "It is kept, and sent later.")
            return ""

    # ---- one turn ----
    def _turn(self, place: Place, talk: Talk, came: list) -> None:
        who = f"{place.team}:{place.user}"
        came = sorted(came, key=lambda one: number(one[2]))   # the library hands them over side by side: the later one can be first
        texts = [words for words, *_ in came if words]
        url = email_approval.settings()["app_url"]
        activity.set_where(DOOR)
        code = next((found for words in texts if (found := CONNECT_RE.match(words))), None)
        if code:   # the code goes nowhere else (its letters can look like words); what came with it is answered when it connected
            texts.remove(code.string)
        language = language_of("\n".join(texts), self._language_before(who))
        if code:
            if not self._connect(place, who, "".join(part for part in code.groups() if part), language, url) or not texts:
                return
        me, why = slack_link.person(who)
        try:
            link = slack_link.link_of(who)
        except OSError:
            me, why = None, "busy"
        if me is None:
            words = {"busy": slack_text.NOT_NOW, "ended": slack_text.ENDED}.get(why, slack_text.HELLO)
            self.greeted[who] = language
            steps = "" if why == "busy" else "\n" + slack_text.say(slack_text.STEPS, language, url)
            self._post(place, slack_text.say(words, language, days=slack_link.DAYS_WITHOUT_USE) + steps)
            return
        with accounts.acting(me):
            self._answer(place, talk, who, me, link, texts, any(files for _, files, _ in came), url, number(came[0][2]))

    def _connect(self, place: Place, who: str, code: str, language: str, url: str) -> bool:
        me, why = slack_link.use_code(who, code, self.me.get("workspace", ""), place.channel, language)
        if me is None:
            words = {"wait": slack_text.TOO_MANY, "busy": slack_text.NOT_NOW}.get(why, slack_text.WRONG_CODE)
            minutes = slack_link.WRONG_MINUTES if why == "wait" else slack_link.CODE_MINUTES
            self._post(place, slack_text.say(words, language, url, minutes=minutes))
            return False
        self.greeted.pop(who, None)
        self._post(place, slack_text.say(slack_text.CONNECTED, language, name=me.name))
        return True

    def _answer(self, place: Place, talk: Talk, who: str, me, link: dict, texts: list[str], files: bool, url: str, written: tuple) -> None:
        """written: when the first of these messages was written (number)."""
        self._new_day()
        chat = self._chat(place, me, link)
        text = "\n".join(texts).strip()
        language = language_of(text, agent.reply_language("", chat.history) if chat.history else link.get("language"))
        slack_link.used_now(who)
        slack_link.note(who, language=language, channel=place.channel)
        last = chat.messages[-1] if chat.messages else {}
        pending = last.get("pending") or {}
        if last.get("unsent"):   # first the answer that did not arrive: nobody decides about something that they did not see
            arrived = self._deliver(place, chat, me, last, language, url, slack_text.say(slack_text.NOT_SENT_BEFORE, language))
            if arrived and pending and agent.said_yes(text):   # nobody says yes to a request that they see only now
                return
            if not arrived and not (DISCONNECT_RE.match(text) or (texts and NEW_CHAT_RE.match(texts[0]))):
                self._post(place, slack_text.say(slack_text.STILL_NOT_SENT, language), again=True)   # if Slack refuses only that answer
                return
        if files:   # also beside a text, which is answered: nobody should think that the file was read
            self._post(place, slack_text.say(slack_text.ONLY_TEXT, language))
        if not text:
            return
        if DISCONNECT_RE.match(text):
            gone = slack_link.cut(who, me)
            self._post(place, slack_text.say(slack_text.DISCONNECTED if gone else slack_text.NOT_NOW, language, url))
            return
        if NEW_CHAT_RE.match(texts[0]):
            new = self._next_chat(place, who, me, link)
            self._post(place, slack_text.say(slack_text.NEW_CHAT if new else slack_text.NOT_NOW, language))
            if new and texts[1:]:   # the first question of the new chat came with it
                self._answer(place, talk, who, me, slack_link.link_of(who), texts[1:], False, url, written)
            return
        early = () < written < number(last.get("ts"))   # written while the assistant still worked: the person had not seen its answer
        if early and any(event.get("name") == "hiring_show_agreement" for event in last.get("events") or []) and any(
                agent.said_decision(text, decision) for decision in ("accept", "reject")):   # a decision has no card in between
            self._post(place, slack_text.say(slack_text.READ_FIRST, language))
            return
        if pending.get("tool") == "forget_me" and early and agent.said_yes(text):
            if sent := self._send(place, last, slack_text.say(slack_text.WHICH_YES, language)):
                last["ts"] = sent
                self._keep(chat, me)
            return
        if pending.get("tool") == "forget_me" and (agent.said_yes(text) or agent.plain_no(text)):
            self._forget(place, who, me, link, chat, agent.said_yes(text), language)
            return
        if pending and agent.said_yes(text):   # on the page the button means the card; here a yes must be clear
            late, shown = self._too_old(last), last.get("at", "")
            clear = not early and (last.get("alone") or agent.waiting_in(last.get("events") or []) or agent.yes_fits(pending, chat.history)
                                   ) and (place.thread or link.get("told", "") < shown)   # no news of an architect came between the two
            if late or not clear:
                words = slack_text.say(slack_text.LATE_YES if late else slack_text.WHICH_YES, language, minutes=CARD_MINUTES)
                sent = self._post(place, words, [slack_text.section(words), *(
                    slack_text.section(part) for part in slack_text.pieces(slack_text.card_text(pending, language)))])
                if sent:   # nothing but the card: the next yes is its. Not sent: it stays as it was, and the next yes is asked the same
                    last["ts"], last["at"], last["alone"] = sent, limits.clock.now().isoformat(), True
                    self._keep(chat, me)
                return
        card = one_turn.open_card(chat)
        if chat_store.forget_phrase(text):   # before Gemini, as on the page: a question first
            message = one_turn.forget_question(chat, language, card, text)
        else:
            taken = one_turn.take(chat, text, card)
            message = one_turn.answer(chat, text, taken, client=self._gemini, steps_stay=False, pressed=bool(last.get("alone")),
                                      show_steps=lambda events: Steps(lambda words: self._line_says(place, talk, words), language))
        self._keep_and_send(place, chat, me, message, language, url)

    def _keep_and_send(self, place: Place, chat: Chat, me, message: dict, language: str, url: str) -> None:
        """It is saved before it is sent, with a mark: what was saved must never be forgotten."""
        message["at"], message["unsent"] = limits.clock.now().isoformat(), True
        self._keep(chat, me)
        self._deliver(place, chat, me, message, language, url)

    def _deliver(self, place: Place, chat: Chat, me, message: dict, language: str, url: str, first: str = "") -> bool:
        """The saved reply with its PDFs. False when Slack did not take it: the mark stays, and the next message brings it first."""
        sent = self._send(place, message, first)
        if not sent:
            return False
        message.pop("unsent", None)
        message["ts"], message["at"] = sent, limits.clock.now().isoformat()
        self._keep(chat, me)
        self._files(place, message, me, language, url)
        return True

    def _send(self, place: Place, message: dict, first: str = "") -> str:
        blocks = slack_text.reply_blocks(message)
        if first:
            blocks = [slack_text.section(first), *blocks][:slack_text.MOST_BLOCKS]
        return self._post(place, slack_text.marked(slack_text.reply_text(message)) or "...", blocks)

    def _files(self, place: Place, message: dict, me, language: str, url: str) -> None:
        """The PDFs of this reply, as on the page: the agreement, the visit report, both files of a portfolio, and a drawing with a
        picture of its first page."""
        for pdf in tools.pdfs_shown(message.get("events"), message.get("text", "")):
            try:
                if pdf["kind"] == "portfolio":
                    row = tools.find_architect_row(pdf["name"])
                    own = portfolio_store.status(row["architect_id"]) if row else None
                    if own and own["projects"]:
                        self._upload(place, portfolio_store.summary_pdf(own["architect_id"]), portfolio_pdf.file_name(own["architect"]))
                    if own and own["full"]:   # 28 December 2026, the project owner: both files, as on the page
                        threading.Thread(target=self._full_portfolio, args=(place, own, language, url), daemon=True, name="slack-portfolio").start()
                    continue
                if pdf["kind"] == "drawing":   # 27 December 2026: seen here is seen everywhere (the red number goes)
                    with accounts.acting(me):
                        row, data = drawings.by_id(pdf["name"], me), drawings.pdf(pdf["name"], me)
                        name = drawings.file_name(row)
                        self._upload(place, drawings.picture(data), name.replace(".pdf", ".png"))
                        self._upload(place, data, name)
                        drawings.mark_opened(pdf["name"])
                    continue
                self._upload(place, pdf["path"].read_bytes(), pdf["path"].name)
            except Exception as problem:   # noqa: BLE001  (the words of the reply are there already)
                error_path.record("slack", f"a PDF was not sent: {problem_words(problem)}", "The person was told to open it in the app.")
                self._post(place, slack_text.say(slack_text.NO_PDF_HERE, language, url))

    def _full_portfolio(self, place: Place, own: dict, language: str, url: str) -> None:
        """The architect's own PDF, beside the conversation: the next message does not wait for 22 MB. It did not work: where it opens."""
        name, words = own["architect"], slack_text.ONE_PAGE if own["pages"] == 1 else slack_text.PAGES
        pages = words.get(language, words["english"]).format(n=own["pages"]) if own["pages"] else ""
        try:
            with BIG_FILES:
                self._upload(place, portfolio_store.full_pdf(own["architect_id"]), portfolio_pdf.full_file_name(name),
                             slack_text.say(slack_text.FULL_PORTFOLIO_HERE, language, url, name=name, pages=pages), self.line.files)
        except Exception as problem:   # noqa: BLE001  (the summary is there already)
            error_path.record("slack", f"a full portfolio was not sent: {problem_words(problem)}", "The person was told where it opens.")
            self._post(place, slack_text.say(slack_text.FULL_PORTFOLIO, language, url, name=name))

    def _upload(self, place: Place, data: bytes, name: str, words: str | None = None, web=None) -> None:
        (web or self.line.web).files_upload_v2(channel=place.channel, thread_ts=place.thread or None, content=data, filename=name, title=name,
                                               initial_comment=words)

    # ---- the chat of a place ----
    def _chat(self, place: Place, me, link: dict) -> Chat:
        """Each thread is a chat of its own; the conversation itself is one chat until "new chat". A thread that was opened under the
        latest answer goes on from there, with its waiting request, whose once-only key still saves once."""
        chat_id = self._chat_id(place, me, link)
        state, _ = chat_store.load(chat_id, me.id, DOOR)
        if state is None and place.thread:
            before, _ = chat_store.load(self._chat_id(place._replace(thread=""), me, link), me.id, DOOR)
            if before and before["messages"] and before["messages"][-1].get("ts") == place.thread:
                state = before
        return Chat(chat_id, accounts.limit_key(me), state)

    @staticmethod
    def _chat_id(place: Place, me, link: dict) -> str:
        """Worked out from the app's secret, so it stands nowhere. The person's account is in it: another account never gets this chat."""
        number = link.get("chat", 1) if not place.thread else 0
        name = f"build smart slack chat {place.team}:{place.channel}:{place.thread}:{me.id}:{number}"
        return hmac.new(email_approval.secret(), name.encode("utf-8"), hashlib.sha256).hexdigest()[:32]

    def _keep(self, chat: Chat, me) -> None:
        chat_store.save(chat.chat_id, chat.history, chat.messages, chat.limit_key, me.id, DOOR)

    def _next_chat(self, place: Place, who: str, me, link: dict) -> bool:
        """False: it could not be written down, so the chat goes on."""
        if not place.thread:
            return slack_link.note(who, chat=int(link.get("chat", 1)) + 1)
        # an empty chat in its place, so the thread does not go on from the conversation above it again
        self._keep(Chat(self._chat_id(place, me, link), accounts.limit_key(me), None), me)
        return True

    def _forget(self, place: Place, who: str, me, link: dict, chat: Chat, yes: bool, language: str) -> None:
        last = chat.messages[-1]
        if not yes:
            last["pending"] = None
            message = {"role": "assistant", "text": one_turn.FORGET_KEPT[language], "language": language, "events": [], "notes": [],
                       "pending": last.get("card_before")}   # the request that waited before the question waits again
            chat.messages.append(message)
            self._keep_and_send(place, chat, me, message, language, "")
            return
        done = one_turn.forget(chat)
        self._next_chat(place, who, me, link)
        self._post(place, slack_text.marked(done + slack_text.SLACK_KEEPS[language]))

    @staticmethod
    def _too_old(message: dict) -> bool:
        try:
            shown = datetime.fromisoformat(message.get("at", ""))
        except ValueError:
            return True
        return limits.clock.now() - shown > timedelta(minutes=CARD_MINUTES)

    def _gemini(self):
        self.client = self.client or agent.make_client()
        return self.client

    def _new_day(self) -> None:
        """What the page does at the first visit of a day: the free times go on, and an unused demo moves to today."""
        if self.day != tools.today().isoformat():
            tools.prepare_demo()
            self.day = tools.today().isoformat()

    # ---- what architects did ----
    def _news(self) -> None:
        """Each new notice of a connected homeowner goes to their direct message, once, in the language of their last message."""
        path = tools.DATA_DIR / "notifications.csv"
        try:
            found = path.stat()
        except OSError:
            return
        stamp = (found.st_mtime_ns, found.st_size)
        if stamp == self.news_stamp:
            return
        try:
            people = slack_link.everybody()
        except OSError:   # held by another program: the next look
            return
        if tools.read_rows("notifications.csv").unreadable:   # empty for a moment: it does not say that there are no notices
            return
        everything_sent = True
        for who, link in people:
            until, wait = self.held.get(who, (0, 0))
            if time.monotonic() < until:   # Slack did not take it a moment ago. The others do not wait for that
                everything_sent = False
                continue
            me, why = slack_link.person(who, only_look=True)
            if me is None:
                everything_sent &= why != "busy"
                continue
            mark = max(int(link.get("notice", 0)), self.told.get(who, {}).get("notice", 0))
            mine = updates.feed(me)
            newest = max((updates._number(row["notification_id"]) for row in mine), default=0)
            if newest < mark:   # after a demo reset the numbers start lower
                self.told.pop(who, None)
                slack_link.note(who, notice=newest)
                continue
            new = [row for row in reversed(mine) if updates._number(row["notification_id"]) > mark and (row.get("direction") or "new") == "new"]
            if new and not self._tell(who, link, new, again=bool(wait)):
                wait = min(wait * 2 or NEWS_SECONDS * 2, LONGEST_WAIT)
                self.held[who] = (time.monotonic() + wait, wait)
                everything_sent = False
                continue
            self.held.pop(who, None)
            if new:
                self.told[who] = {"notice": newest, "told": limits.clock.now().isoformat()}
            if slack_link.note(who, **self.told.get(who, {"notice": newest})):
                self.told.pop(who, None)
            else:   # sent, and not written down: the next look writes it, and nobody hears it twice
                everything_sent = False
        if everything_sent:
            self.news_stamp = stamp

    def _tell(self, who: str, link: dict, rows: list[dict], again: bool) -> str:
        team, user = who.split(":", 1)
        language = one_turn.card_language(link.get("language"))
        parts = []
        for row in rows[:NEWS_AT_ONCE]:
            hint = slack_text.NEXT.get(row.get("event"), {}).get(language, "")
            parts += slack_text.pieces(slack_text.marked(friendly_time.in_text(updates.text(row, language), language)) + (f"\n{hint}" if hint else ""))
        if len(rows) > NEWS_AT_ONCE:
            parts.append(slack_text.say(slack_text.MORE_NEWS, language, email_approval.settings()["app_url"], n=len(rows) - NEWS_AT_ONCE))
        return self._post(Place(team, user, link.get("channel", ""), ""), "\n".join(parts), [slack_text.section(part) for part in parts], again)


# ---------- the one bot of the whole program ----------
def _holder():
    """A module with no file: Streamlit throws our changed modules away, and this one stays (as in mcp_link.py)."""
    name = "_build_smart_slack_holder"
    holder = sys.modules.get(name)
    if holder is None:
        made = types.ModuleType(name)
        made.lock, made.bot, made.line = threading.RLock(), None, None
        holder = sys.modules.setdefault(name, made)
        if holder is made:
            atexit.register(lambda: made.bot and made.bot.close(2, hang_up=False))
    return holder


def _parts() -> dict:
    """The modules of this bot, as they are loaded now."""
    here = sys.modules.get(__name__)
    return {__name__: here, **{module.__name__: module for module in (accounts, activity, agent, chat_store, email_approval, limits, one_turn,
                                                                       slack_link, slack_text, tools, updates)}}


def use_line(maker) -> None:
    """A check: a pretend line to Slack (maker(bot token, app token)). None: the real one again."""
    close()
    _holder().line = maker


def close() -> None:
    holder = _holder()
    with holder.lock:
        bot, holder.bot = holder.bot, None
    if bot:
        bot.close()


def start() -> None:
    """At the start of every run of the page: one bot for the whole app, with the code of now. It never waits for Slack."""
    holder = _holder()
    old = None
    with holder.lock:
        if holder.bot is not None and (holder.bot.is_old() or not is_on()):
            old, holder.bot = holder.bot, None
        if holder.bot is None and is_on():
            holder.bot = Bot(holder.line or Line, tokens(), _parts(), old)
            holder.bot.thread.start()
            old = None   # the new one closes it, before it opens its own line
    if old:   # the tokens are gone. Its running turns end first
        threading.Thread(target=old.close, daemon=True, name="slack-bot-close").start()


def status() -> dict:
    """For the page and the admin: {"on", "state", "workspace", "name", "since", "error", "connections"}."""
    bot = _holder().bot
    empty = {"on": is_on(), "state": "off", "workspace": "", "name": "", "since": "", "error": "", "connections": 0}
    if bot is None:
        return empty
    return {**empty, "state": bot.state, "workspace": bot.me.get("workspace", ""), "name": bot.me.get("name", ""), "since": bot.since,
            "error": bot.error, "connections": bot.connections}
