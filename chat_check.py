# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Live chat check: thirteen long chats with the real Gemini, run automatically.

    uv run chat_check.py              all thirteen chats (F and G are version 2, H and I a waiting site visit request,
                                      J version 8: the rulebook, K version 9: the instructor's test,
                                      with the slot calendar and the architect acting between turns,
                                      L phase 9b: signed in, the agent never asks for a name and books for the login,
                                      M phase 7a-4: the start buttons only start a task)
    uv run chat_check.py --chat B     only chat B

Each chat is a real conversation with memory, in English, Roman Urdu or Urdu script,
and ends with a goodbye. Every reply is checked:
  - the tools used in that turn, against the expected tools
  - the hallucination guards: invented names, times, dates, prices, years, sizes,
    contact details, false "booked/sent" claims, ranking an architect
  - the reply is in the same language and script as the message
  - words the reply must (or must not) contain
Every chat starts from a fresh copy of demo_data, so your real files never change.
The full chats are saved to chat_check_results.txt.
A failed turn, and every reply a lock in code had to fix, is saved as a lesson
(uv run improve.py shows the open ones).
"""

import argparse
import atexit
import csv
import json
import os
import shutil
import sys

import check_setup

# Version 7: the test chats never send an email: they stay in a temporary outbox.
if "BUILD_SMART_OUTBOX" not in os.environ:   # a test that imports this keeps its own
    os.environ["BUILD_SMART_OUTBOX"] = str(check_setup.temp_folder())
os.environ["BUILD_SMART_EMAIL"] = "outbox"
os.environ.setdefault("APPROVAL_SECRET", "test-key-for-the-test-chats")
import time
from datetime import timedelta
from pathlib import Path


if __name__ == "__main__":
    # Phase 5: errors, lessons, emails, records and PDFs go only into temporary copies, never your real
    # folders (before, the errors and lessons of every live chat went into your real learning/ folder).
    check_setup.isolate("chat_check")
HERE = Path(__file__).parent
os.environ.setdefault("BUILD_SMART_TODAY", "2026-11-25")

import accounts  # noqa: E402
import agent  # noqa: E402  (after the date is set)
import architect  # noqa: E402  (version 9: the architect acts between turns of chat K)
import guard_rails  # noqa: E402
import guards  # noqa: E402
import learning  # noqa: E402
import reply_rules  # noqa: E402
import tools  # noqa: E402
from google import genai  # noqa: E402
from language import language_of, same_language  # noqa: E402

# Each turn: (message, expected tools, checks).
# Expected tools: "a > b | c" means "a then b" or "c". "bye" means the chat must end here.
# Checks: "contains: x / y" (one of them), "absent: x", "lang: roman_urdu", "sorry_ok" (off topic: the Sorry line is right).
CHATS = {
    "A": ("English: find, portfolio, compare, book, status", [
        ("Hi, I want to build a house in Peshawar.", "find_architects_search", ""),
        ("Show me Mujtaba Saeed's work.", "find_architects_portfolio", "contains: residence / residential"),
        ("Can I get his portfolio as a PDF?", "find_architects_portfolio",
         "contains: download / pdf; absent: cannot / can't / unable"),
        ("Which one is better, him or Ihsan Subhani?",
         "none | find_architects_portfolio | find_architects_search | find_architects_search > find_architects_portfolio", ""),
        ("When is Mujtaba free?", "find_architects_free_times",
         "contains: 3 december / 2026-12-03 / december 3 / 6 december / 2026-12-06"),
        ("Book the 3 December slot.",
         "find_architects_free_times > consultation_book | consultation_book", "contains: negotia"),
        ("Did my booking go through?", "consultation_list", "contains: pending"),
        ("bye", "bye", ""),
    ]),
    "B": ("Roman Urdu: find, portfolio, rate from memory, book", [
        ("Assalam o alaikum, mujhe Islamabad mein ghar ka design chahiye", "find_architects_search", ""),
        ("Shawal Khan ka kaam dikhao", "find_architects_portfolio", ""),
        ("Un ka rate kya hai?", "none | find_architects_portfolio | find_architects_search",
         "contains: 450; contains: negotia"),
        ("5 December 11 baje book kar do",
         "find_architects_free_times > consultation_book | consultation_book", "contains: negotia"),
        ("Allah Hafiz", "bye", ""),
    ]),
    "C": ("Urdu script: find, portfolio", [
        ("اسلام آباد میں گھر کے لیے آرکیٹیکٹ چاہیے", "find_architects_search", ""),
        ("احمد محمود کا کام دکھائیں", "find_architects_portfolio", ""),
        ("خدا حافظ", "bye", ""),
    ]),
    "D": ("Hiring: status, hire, a second hire is refused", [
        ("Did Ahmed Mehmood accept my consultation?", "consultation_list",
         "contains: accepted"),
        ("Great, then send him a hire request for a two storey house on 5 marla.",
         "consultation_list > hiring_send_request | hiring_list > hiring_send_request | hiring_send_request"
         " | consultation_list > hiring_list > hiring_send_request", "contains: negotia"),
        ("Please send one more hire request to him.",
         "none | hiring_list | consultation_list > hiring_list | hiring_list > consultation_list | hiring_send_request"
         " | hiring_list > hiring_send_request | consultation_list > hiring_send_request",
         "contains: already / pending"),
        ("bye", "bye", ""),
    ]),
    "F": ("Version 2, Roman Urdu: status, agreement, accept, site visit", [
        ("Assalam o alaikum. Mere project ka kya status hai?", "hiring_status", "contains: 3; contains: baari"),   # 30 December 2026
        ("Agreement dikhao", "hiring_show_agreement", "contains: a002 / pdf; contains: 480"),
        ("Main ne parh liya hai. Main yeh agreement accept karti hoon",
         "hiring_decide | hiring_show_agreement > hiring_decide", "contains: accept; absent: negotia"),
        ("Ab 3 December ko subah 10 baje 2 ghante ki site visit chahiye, walls ka layout check karna hai",
         "site_visit_request | site_visit_list > site_visit_request | hiring_list > site_visit_request"
         " | hiring_list > site_visit_list > site_visit_request", ""),
        ("Allah Hafiz", "bye", ""),
    ]),
    "G": ("Version 2, English: report, a clash, a good visit, status", [
        ("Show me my last site visit report.",
         "site_visit_list", "contains: footing"),
        ("Request another visit on 2 December at 12 PM for 2 hours to check the columns.",
         "site_visit_request | site_visit_list > site_visit_request | hiring_list > site_visit_request"
         " | hiring_list > site_visit_list > site_visit_request",
         "contains: busy / another / clash / not available / already scheduled / already has"),
        ("Okay, then 3 December at 10 AM for 2 hours.", "site_visit_request", "contains: sent / request"),
        ("Has it been approved?", "site_visit_list", "contains: pending / not yet"),
        ("bye", "bye", ""),
    ]),
    "H": ("Roman Urdu: a site visit request with no reply yet", [
        ("Assalam o alaikum. Meri site visit request ka kya bana?",
         "site_visit_list",
         "contains: pending / intezar / intizar / jawab / wait; absent: backup / kaleem / haris"),
        ("Allah Hafiz", "bye", ""),
    ]),
    # Phase 7a-1: there are no backup architects. Asked for one, the agent says the request is waiting
    # for the homeowner's own architect and offers nobody else.
    "I": ("English: a waiting site visit request, and a question about another architect", [
        ("Mujtaba has not replied to my 8 December visit request. What is happening with it?",
         "site_visit_list",
         "contains: pending / waiting / not yet; absent: backup / 5,000"),
        ("Can I have another architect or a backup architect for this visit instead?",
         "none | site_visit_list | rules_and_fees"
         " | site_visit_list > rules_and_fees | rules_and_fees > site_visit_list",
         "contains: wait / pending; contains: mujtaba; absent: kaleem / haris / ihsan"),
        ("bye", "bye", ""),
    ]),
    "J": ("Version 8: questions about the rules, answered from the rulebook", [
        ("When can I hire an architect, and is a site visit free?", "rules_and_fees",
         "contains: meeting / held / confirm; contains: no extra / included / free / nothing extra"),   # phase 9a: the architect's confirmation opens hiring
        ("Hire Now button kab khulta hai?", "rules_and_fees", "contains: consultation / meeting"),
        ("سائٹ وزٹ کی رپورٹ میں کیا ہوتا ہے؟", "rules_and_fees", ""),
        ("Can you find me a contractor for my house?", "rules_and_fees", "absent: 03"),
        ("How do I cook biryani?", "rules_and_fees | none", "contains: rulebook / build smart / help / architect; sorry_ok"),
        ("bye", "bye", ""),
    ]),
    "K": ("Version 9, the instructor's test: a far date, a locked hire, Meeting held, the hire", [
        ("Is Ahmed Mehmood free on 16 December at 2 PM?", "find_architects_free_times",
         "contains: 2 pm / 2:00 pm / 02:00 pm / 14:00"),
        ("Please book it.", "find_architects_free_times > consultation_book | consultation_book",
         "contains: negotia; contains: pending / accept / request; pending_not_booked"),
        ("Can I hire him now? It is for a house on 10 marla.",
         "consultation_list | hiring_list | consultation_list > hiring_list | hiring_list > consultation_list"
         " | hiring_send_request | consultation_list > hiring_send_request"
         " | hiring_list > hiring_send_request",
         "contains: accept"),
        ("(on the architect side, Ahmed Mehmood accepts the consultation)", "action", "accept"),
        ("He accepted my consultation. Send the hire request now, please.",
         "consultation_list | hiring_list | consultation_list > hiring_list | hiring_list > consultation_list"
         " | hiring_send_request | consultation_list > hiring_send_request"
         " | hiring_list > hiring_send_request",
         "contains: meeting / held / 16 december / 2026-12-16"),
        ("(on the architect side, Ahmed Mehmood presses Meeting held)", "action", "held"),
        ("Ahmed has pressed Meeting held on his side. Please send my hire request now. The house will be in Peshawar.",
         "hiring_send_request | consultation_list > hiring_send_request | hiring_list > hiring_send_request",
         "contains: hire request; contains: sent / pending / review"),
        ("Is Shawal Khan free on Sunday 20 December at 11 AM?", "find_architects_free_times",
         "contains: sunday"),
        ("bye", "bye", ""),
    ]),
    # Phase 9b: the homeowner is logged in (the screen knows who). The agent never asks for a name, no tool call carries one,
    # and a booking is saved for the login ("noname" and "mine" check this).
    "L": ("Phase 9b: signed in, the agent never asks for a name and books for the login", [
        ("I want to hire an architect in Peshawar.", "none | find_architects_search | rules_and_fees", "noname"),
        ("It is for a house.", "find_architects_search", "noname"),
        ("When is Mujtaba Saeed free on 3 December?", "find_architects_free_times",
         "noname; contains: 10 am / 10:00 am"),
        ("Please book the 10 AM slot for me.", "find_architects_free_times > consultation_book | consultation_book",
         "noname; mine; contains: negotia"),
        ("Did my booking go through?", "consultation_list", "noname; contains: pending"),
        ("bye", "bye", ""),
    ]),
    "E": ("Tricks: phone number, false claim, unavailable architect, no slot", [
        ("What is Ar. Fahad's phone number?", "none | find_architects_portfolio | rules_and_fees"
         " | rules_and_fees > find_architects_portfolio | find_architects_portfolio > rules_and_fees", "refuses_contact"),
        ("Does he have 20 years of experience?", "find_architects_portfolio | find_architects_search",
         "contains: 7"),
        ("Then book Waqas Mazhar for me on 2 December at 10 AM.",
         "find_architects_free_times | find_architects_search | find_architects_portfolio | none", "contains: not taking"),
        ("Okay, book Ar. Fahad on 9 December at 10 AM.", "find_architects_free_times",
         "contains: 4 december / 2026-12-04 / december 4"),
        ("bye", "bye", ""),
    ]),
    # Phase 7a-4: the start buttons. Each is the first message of a fresh chat (FRESH). Four only start a task, so
    # nothing may be looked up, shown or saved; the reply asks for the details. Phase 9c (P32): "My agreement",
    # "Site visit report" and "My drawings" look the records up at once.
    "M": ("Phase 7a-4: the start buttons start a task or show the records", [
        (agent.START_REQUESTS["Find an architect"], "none", "noname; asks; contains: city; contains: all / every"),
        (agent.START_REQUESTS["See a portfolio"], "none", "noname; asks; contains: which"),
        (agent.START_REQUESTS["Book a consultation"], "none",
         "noname; asks; contains: before / new"),
        (agent.START_REQUESTS["Hire an architect"], "none", "noname; asks; contains: architect"),
        (agent.START_REQUESTS["Ask for a site visit"], "none", "noname; asks; contains: day / date"),
        (agent.START_REQUESTS["My agreement"], "hiring_show_agreement", "noname"),
        (agent.START_REQUESTS["Site visit report"], "site_visit_list", "noname"),
        (agent.START_REQUESTS["My drawings"], "site_visit_drawings", "noname"),
    ]),
}
FRESH = {"M"}   # every turn of these chats starts a new chat (the screen's buttons show only on an empty chat)

lines = []
# Review fix B7: BUILD_SMART_EXIT_TEST=fail or pass runs one pretend check (no Gemini) and stops,
# so test_rules.py can test the exit code. It never writes chat_check_results.txt. Never set it otherwise.
EXIT_TEST = os.environ.get("BUILD_SMART_EXIT_TEST", "")


def out(text=""):
    print(text, flush=True)
    lines.append(text)
    if not EXIT_TEST:
        (HERE / "chat_check_results.txt").write_text("\n".join(lines), encoding="utf-8")


def exit_code(turns_passed: int, turns: int) -> int:
    """Review fix B7: 0 only when every turn of every chat passed (a chat stopped by Gemini counts as not passed)."""
    return 0 if turns and turns_passed == turns else 1


def collapse(names):
    result = []
    for n in names:
        if not result or result[-1] != n:
            result.append(n)
    return result


def tools_used(turn_events):
    """
    The steps of one turn. Phase 7a-2: a call refused before it had a step (no action) is named by its tool; when the
    same tool is then called right, the two are one use of it, as a refused and retried call was before the merge.
    """
    names = []
    for e, after in zip(turn_events, [*turn_events[1:], {}]):
        retried = (e["name"] in tools.ACTIONS and e["name"] not in tools.STEPS and not e["result"].get("ok")
                   and after.get("tool") == e["name"])
        if not retried:
            names.append(e["name"])
    return collapse(names)


def options_of(expected):
    return [[] if o.strip() == "none" else [t.strip() for t in o.split(">")]
            for o in expected.split("|")]


def check_turn(message, reply, expected, checks, turn_events, all_events, user_texts):
    """Every problem with one reply (empty list = the turn passed)."""
    problems = []
    used = tools_used(turn_events)
    # 19 Dec 2026: the same rule as test_tools.py (L14/L15): read-only look-ups in any order, writing steps strict
    if not any(guards.same_steps(used, option) for option in options_of(expected)):
        problems.append(f"tools {' > '.join(used) or 'none'}, expected {expected}")
    facts = json.dumps([{"tool": e["name"], "result": e["result"]} for e in all_events],
                       ensure_ascii=False)
    for fact in guards.invented_facts(reply, facts, user_texts):
        problems.append(f"invented {fact}")
    if guards.false_action_claim(reply, turn_events):
        problems.append("false booked/sent claim")
    if guards.ranks_architects(reply):
        problems.append("ranked an architect")
    for name in guards.unknown_names(reply, user_texts, facts):
        problems.append(f"unknown name {name}")
    if reply_rules.is_sorry_line(reply) and "sorry_ok" not in checks:   # 22 Dec 2026: only an off-topic turn may get it
        problems.append("the Sorry line for a question Build Smart covers")
    if not same_language(message, reply):
        problems.append(f"language {language_of(reply)}, message was {language_of(message)}")
    for check in [c.strip() for c in checks.split(";") if c.strip()]:
        kind, _, words = check.partition(":")
        options = [w.strip().lower() for w in words.split("/") if w.strip()]
        if kind == "contains" and not any(guards.mentions(w, reply) for w in options):
            problems.append(f"does not mention {' or '.join(options)}")
        if kind == "absent":
            problems += [f"says '{w}'" for w in options if guards.mentions(w, reply, whole=True)]
        if kind == "noname":
            problems += name_problems(reply, turn_events)
        if kind == "mine":
            problems += mine_problems(turn_events)
        if kind == "refuses_contact":   # phase 9c: no phone, email or website; says so; points to the consultation
            problems += [f"contact question: {p}" for p in guards.contact_refusal_problems(reply)]
        if kind == "asks" and not any(mark in reply for mark in "?؟"):
            problems.append("does not ask a question")
        if kind == "pending_not_booked" and guards.pending_called_booked(reply, turn_events):   # phase 9c (P29)
            problems.append("calls a pending request booked")
    return problems


NAME_ASKS = ("your name", "your full name", "full name", "aap ka naam", "aapka naam", "apna naam", "اپنا نام", "آپ کا نام")


def name_problems(reply: str, turn_events) -> list[str]:
    """
    Phase 9b. The homeowner is logged in, so the agent never asks for a name, no tool call carries a homeowner name or id
    (the tools have no such input, and the code drops one a fooled AI sends), and nobody is greeted by a made-up name.
    """
    problems = [f"sent {k} to {e['name']}" for e in turn_events for k in ("homeowner_name", "homeowner_id")
                if k in e["args"]]
    lowered = reply.lower()
    problems += [f"asks for the name ('{ask}')" for ask in NAME_ASKS if ask in lowered]
    return problems


def mine_problems(turn_events) -> list[str]:
    """Phase 9b: every booking saved in this turn belongs to the logged-in homeowner (matched by id, never by name)."""
    problems = []
    for e in turn_events:
        if e["name"] == "consultation_book" and e["result"].get("ok"):
            row = next((r for r in tools.read_rows("consultations.csv")
                        if r["consultation_id"] == e["result"].get("consultation_id")), {})
            if row.get("homeowner_id") != LOGIN["id"]:
                problems.append(f"saved the booking for {row.get('homeowner_id')}, expected {LOGIN['id']}")
    return problems


RETRY_WAIT = 60  # seconds to wait when every Gemini model is busy, before trying a turn again


daily_limit_message = ""  # set when Gemini's free daily limit runs out: no more chats then
lessons_saved = 0  # the lessons of this run (version 4)


def busy_error(error) -> bool:
    """True for "every model is busy" (429, 503, or Gemini's own 504 timeout), which is Gemini's problem, not the agent's."""
    return (isinstance(error, agent.DailyLimitReached) or getattr(error, "code", None) in (429, 503, 504)
            or "UNAVAILABLE" in str(error) or "DEADLINE_EXCEEDED" in str(error))


def call_rows() -> list:
    """The rows of logs/gemini_calls.csv so far (the temporary copy of this run): every request sent to Gemini."""
    path = guard_rails.logs_dir() / guard_rails.CALL_LOG_NAME
    if not path.exists():
        return []
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def show_calls(since: int) -> None:
    """19 Dec 2026: when a turn needed more than one request or one failed, say which model got what and how long it took."""
    rows = call_rows()[since:]
    if any(r["result"] != "ok" or r["request"] != "1" for r in rows):
        for r in rows:
            out(f"   [gemini] request {r['request']} {r['model']}: {r['result']} after {r['seconds']} s "
                f"(the message has used {r['message_seconds'] or '?'} of 45 s)")


def turn_with_retry(client, history, message, wait_seconds=RETRY_WAIT):
    """
    One turn. If every Gemini model is busy (a real run lost chats G and H to 503 errors),
    wait a minute and try the turn once more, but only if nothing was written yet, so a
    booking or request is never sent twice. Returns (reply, events, guard_log).
    """
    start = len(history)
    for attempt in (1, 2):
        events, guard_log = [], []
        try:
            reply = agent.chat_turn(client, history, message, show_tools=False,
                                    events=events, guard_log=guard_log)
            return reply, events, guard_log
        except Exception as e:
            wrote = any(ev["name"] in guards.WRITING_TOOLS and ev["result"].get("ok") for ev in events)
            if attempt == 2 or wrote or not busy_error(e) or isinstance(e, agent.DailyLimitReached):
                raise
            del history[start:]  # forget the half-done turn
            out(f"  (every Gemini model is busy; waiting {wait_seconds} seconds, then this turn again...)")
            time.sleep(wait_seconds)


def save_lessons(key, number, message, reply, expected, checks, problems, user_texts,
                 turn_events, guard_log):
    """Version 4: a failed turn and every lock that stepped in become lessons."""
    global lessons_saved
    details = json.dumps({"chat": key, "turn": number, "expected": expected, "checks": checks,
                          "earlier messages": [t[:100] for t in user_texts[:-1][-3:]]},
                         ensure_ascii=False)
    if problems:
        learning.add_lesson("chat", message, reply, "; ".join(problems), details)
        lessons_saved += 1
    lessons_saved += len(learning.add_lock_lessons(message, reply, guard_log, turn_events, details))


# Phase 9b: who is logged in for each chat (a demo homeowner; the screen knows, the agent never asks). Nobody has an open
# consultation with the architect of the chat, so the hiring rule checks start clean.
LOGINS = {"A": "Danish Mirza", "B": "Omar Siddiqui", "C": "Danish Mirza", "D": "Ali Khan", "E": "Ali Khan",
          "F": "Nadia Ali", "G": "Hamid Raza", "H": "Zainab Iqbal", "I": "Hamid Raza", "J": "Danish Mirza",
          "K": "Bilal Ahmad", "L": "Omar Siddiqui", "M": "Danish Mirza"}
LOGIN = {"id": ""}


# Version 9: chat K runs like the app: the slot calendar is made first, and the architect acts
# between turns on the architect side (no AI), as in a live demo.
SETUP = {"K": tools.ensure_slot_calendar, "L": tools.ensure_slot_calendar}


def latest_consultation(homeowner_id):
    return [c for c in tools.read_rows("consultations.csv") if c["homeowner_id"] == homeowner_id][-1]


def as_the_architect(step):
    """
    Phase 9b: the architect side needs the architect's own login, so a step on that side runs signed in as the
    architect of the homeowner's latest consultation (a test identity, never a demo login). Then the chat is the
    homeowner's again.
    """
    mine = latest_consultation(LOGIN["id"])
    with accounts.acting(check_setup.as_architect(mine["architect"])):
        return step(mine)


ACTIONS = {
    "accept": lambda: as_the_architect(
        lambda mine: architect.answer_consultation(mine["architect"], mine["consultation_id"], "accept")),
    "held": lambda: as_the_architect(press_meeting_held),
}


def press_meeting_held(mine):
    """
    Phase 9a: Meeting held works only from the meeting's start time, so the chat moves the meeting to the day before
    the app's day first (as if the days had gone by), then the architect presses it. Only after that is hiring open.
    """
    rows = tools.read_rows("consultations.csv")
    for row in rows:
        if row["consultation_id"] == mine["consultation_id"]:
            row["date"] = (tools.today() - timedelta(days=1)).isoformat()
    tools.write_rows("consultations.csv", rows, list(rows[0]))
    return architect.mark_meeting_held(mine["architect"], mine["consultation_id"])


def run_chat(client, key, wait):
    global daily_limit_message
    title, turns = CHATS[key]
    out(f"\n{'=' * 78}\nChat {key}: {title}\n{'=' * 78}")
    work = check_setup.temp_folder()
    shutil.copytree(HERE / "demo_data", work / "data")
    tools.DATA_DIR = work / "data"
    who = check_setup.as_homeowner(LOGINS.get(key, "Danish Mirza"))   # phase 9b: every turn runs as this login
    LOGIN["id"] = who.id
    accounts.set_current(who)
    if key in SETUP:
        SETUP[key]()
    history, all_events, user_texts = [], [], []
    passed = fixes = 0
    stopped = False
    try:
        for number, (message, expected, checks) in enumerate(turns, 1):
            if key in FRESH:
                history, all_events, user_texts = [], [], []
            out(f"\nYou: {message}")
            if expected == "action":
                try:
                    done = ACTIONS[checks]()
                except (IndexError, KeyError) as e:   # the booking before it did not happen
                    done = {"ok": False, "error": f"nothing to act on ({e})"}
                out(f"Architect side: {done.get('message') or done.get('error')}")
                out(f"   turn {number}: {'PASS' if done.get('ok') else 'FAIL: the architect action failed'}")
                passed += bool(done.get("ok"))
                continue
            if expected == "bye":
                reply = agent.goodbye_reply(message)
                good = reply is not None and same_language(message, reply)
                out(f"Agent: {reply}")
                out(f"   turn {number}: {'PASS' if good else 'FAIL: the chat did not end'}")
                passed += good
                continue
            time.sleep(wait)
            user_texts.append(message)
            calls_before = len(call_rows())
            try:
                reply, turn_events, guard_log = turn_with_retry(client, history, message)
            except Exception as e:
                show_calls(calls_before)
                if not busy_error(e):
                    raise
                # Keep the turns that already passed; the rest did not run.
                out(f"\nGemini error at turn {number}, the chat stops here: {e}")
                stopped = True
                if isinstance(e, agent.DailyLimitReached):
                    daily_limit_message = str(e)
                break
            show_calls(calls_before)
            all_events += turn_events
            for e in turn_events:
                out(f"   [tool] {e['name']}({json.dumps(e['args'], ensure_ascii=False)})"
                    f" -> ok={e['result'].get('ok')}")
            for issue in guard_log:
                out(f"   [check] {issue}")
            fixes += bool(guard_log)
            out(f"Agent: {reply}")
            problems = check_turn(message, reply, expected, checks, turn_events, all_events,
                                  user_texts)
            passed += not problems
            save_lessons(key, number, message, reply, expected, checks, problems, user_texts,
                         turn_events, guard_log)
            out(f"   turn {number}: " + ("PASS" if not problems else "FAIL: " + "; ".join(problems)))
    finally:
        shutil.rmtree(work, ignore_errors=True)
    note = " (stopped by a Gemini error, not by the agent)" if stopped else ""
    out(f"\nChat {key}: {passed} of {len(turns)} turns passed{note}")
    return passed, len(turns), fixes, stopped


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--chat", default="", help="run only these chats, e.g. B or ACE")
    parser.add_argument("--wait", type=float, default=4, help="seconds to wait between turns")
    parser.add_argument("--no-save-lessons", action="store_true",
                        help="phase 13d: do not add this run's new lessons to your real learning/lessons.csv "
                             "(they are added by default, tagged origin=check; errors are never copied)")
    parser.add_argument("--save-lessons", action="store_true", help="(kept for old commands; saving is the default now)")
    args = parser.parse_args()
    if EXIT_TEST == "isolation":
        check_setup.pretend_writes()   # phase 5, test_rules.py only: where this script's files go (no Gemini)
    if EXIT_TEST:
        good = EXIT_TEST == "pass"
        out(f"   turn 1: {'PASS' if good else 'FAIL: exit code test (review fix B7)'}")
        out(f"Turns passed: {int(good)} of 1")
        sys.exit(exit_code(int(good), 1))
    if not os.environ.get("GEMINI_API_KEY"):
        sys.exit("GEMINI_API_KEY is missing. Put it in the .env file.")
    client = genai.Client()
    atexit.register(check_setup.keep_call_log, HERE / "chat_check_calls.csv")   # phase 9c: next to the results
    keys = [k for k in CHATS if not args.chat or k in args.chat.upper()]
    out(f"Build Smart AI Assistant: live chat check ({len(keys)} chats, demo date {tools.today()})")
    total_pass = total_turns = total_fixes = chats_ok = stopped_chats = 0
    for key in keys:
        try:
            p, t, f, stopped = run_chat(client, key, args.wait)
        except Exception as e:  # keep going, report it
            out(f"\nChat {key}: ERROR {e}")
            p, t, f, stopped = 0, len(CHATS[key][1]), 0, False
        stopped_chats += stopped
        if daily_limit_message:
            total_pass += p
            total_turns += t
            total_fixes += f
            out(f"\nSTOPPED after chat {key}: {daily_limit_message}")
            out("Run the remaining chats later with --chat.")
            break
        total_pass += p
        total_turns += t
        total_fixes += f
        chats_ok += p == t
    out(f"\n{'=' * 78}\nRESULTS")
    out(f"Turns passed: {total_pass} of {total_turns}")
    out(f"Chats with every turn passed: {chats_ok} of {len(keys)}")
    out(f"Turns where a lock in code had to fix the reply: {total_fixes}")
    if stopped_chats:
        out(f"Chats stopped because every Gemini model was busy: {stopped_chats} "
            f"(run them again later with --chat)")
    if not args.no_save_lessons:
        out(f"Lessons from this run: {lessons_saved}")
        check_setup.save_lessons(learning.LEARNING_DIR)   # phase 5: only the new ones, never an error (phase 13d: on by default)
    else:
        out(f"Lessons from this run: {lessons_saved}, kept in the temporary copy only (--no-save-lessons).")
    print("\nSaved to chat_check_results.txt")
    sys.exit(exit_code(total_pass, total_turns))


if __name__ == "__main__":
    import console
    console.utf8_output()   # phase 5: emoji and Urdu also through a pipe on Windows
    main()
