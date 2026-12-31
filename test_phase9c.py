# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Phase 9c: answer quality and the visible reply check. No Gemini, no API key.

    uv run test_phase9c.py

Gemini chooses a tool and writes a draft. The code then fixes what it can from the tool results, and the screen says that
the reply was checked. Each check here gives the agent a pretend draft with one of the mistakes found in live runs and
reads the whole reply the person would see, in the three languages, so it also has to read well. Every group that the
code of phase 9b fails is one of the fixes of this phase. Everything is made up and runs in a temporary copy of the demo
data.
"""
import ast
import contextlib
import copy
import csv
import json
import os
import subprocess
import sys
import time
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import console

console.utf8_output()
HERE = Path(__file__).parent
import check_setup  # noqa: E402

work = check_setup.isolate("phase9c")
os.environ["BUILD_SMART_TODAY"] = "2026-11-25"
os.environ["BUILD_SMART_TEST_NO_BURST"] = "1"
os.environ["BUILD_SMART_EMBEDDINGS"] = "off"
os.environ["GEMINI_API_KEY"] = ""
import limits  # noqa: E402  (the limit names live only in limits.py; a test keeps it so)
for limit_name in limits.SETTING_NAMES:
    os.environ[limit_name] = "1000000"

try:   # the HTTP library google-genai uses (httpx2 in this version, httpx in older ones)
    import httpx2 as httpx  # noqa: E402
except ImportError:
    import httpx  # noqa: E402
import accounts  # noqa: E402
import agent  # noqa: E402
import architect  # noqa: E402
import email_approval  # noqa: E402
import error_path  # noqa: E402
import guard_rails  # noqa: E402
import guards  # noqa: E402
import learning  # noqa: E402
import reply_rules  # noqa: E402
import once_only  # noqa: E402
import tools  # noqa: E402
from google.genai import errors, types  # noqa: E402
from streamlit.testing.v1 import AppTest  # noqa: E402

learning.LEARNING_DIR = work / "learning"
passed = failed = 0
LRI, PDI = "\u2066", "\u2069"


def yes(title, condition, info=None):
    global passed, failed
    good = bool(condition)
    passed += good
    failed += not good
    print(("PASS " if good else "FAIL ") + title)
    if not good and info is not None:
        print("     got:", str(info)[:900])


class group:
    """A group of checks. If the code under test crashes (the old code has no such function), that is one failed check,
    and the other groups still run."""
    def __init__(self, name):
        self.name = name

    def __enter__(self):
        print(f"\n== {self.name}")
        return self

    def __exit__(self, kind, error, tb):
        if error is not None and not isinstance(error, (KeyboardInterrupt, SystemExit)):
            yes(f"{self.name}: the group ran to its end (it crashed instead)", False, f"{kind.__name__}: {error}")
            return True


def who(name):
    return check_setup.as_homeowner(name)


ALI, NADIA, HAMID = who("Ali Khan"), who("Nadia Ali"), who("Hamid Raza")
AYESHA, DANISH, KAMAL = who("Ayesha Noor"), who("Danish Mirza"), who("Kamal Shah")
AHMED = check_setup.as_architect("Ahmed Mehmood")


def reset(day="2026-11-25"):
    """The demo records as they are in demo_data, on a pretend day."""
    os.environ["BUILD_SMART_TODAY"] = day
    tools.reset_demo_data(move_to_today=False)
    agent.busy_until.clear()
    agent.used_up_today.clear()


def said(text, usage=None):
    response = types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(
        role="model", parts=[types.Part(text=text)]))])
    if usage:
        response.usage_metadata = types.GenerateContentResponseUsageMetadata(**usage)
    return response


STEP_CALLS = {tools.step_name(tool, action): (tool, action)
              for tool, actions in tools.ACTIONS.items() for action in actions}


def called(name, **args):
    """A pretend Gemini answer that calls a tool (a step such as consultation_book: the tool and its action)."""
    tool, action = STEP_CALLS.get(name, (name, ""))
    args = dict(args, action=action) if action else dict(args)
    return types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(
        role="model", parts=[types.Part(function_call=types.FunctionCall(name=tool, args=args),
                                        thought_signature=b"s")]))])


class Scripted:
    """A pretend Gemini: the answers in its queue, in order. An exception in the queue is raised; with nothing left it
    fails, so an extra request (a rewrite) shows as a crash."""
    def __init__(self, *answers):
        self.queue, self.calls, self.configs, self.models = list(answers), 0, [], self

    def generate_content(self, model, contents, config):
        self.calls += 1
        self.configs.append(config)
        if not self.queue:
            raise RuntimeError("pretend Gemini has no more answers")
        answer = self.queue.pop(0)
        if isinstance(answer, BaseException):
            raise answer
        return answer


def forced_to(config):
    """The tools a request must call, or None when Gemini may answer as it likes."""
    calling = getattr(getattr(config, "tool_config", None), "function_calling_config", None)
    if calling is None or str(getattr(calling, "mode", "")).split(".")[-1] != "ANY":
        return None
    return list(calling.allowed_function_names or [])


def talk(history, text, *answers, person=ALI, **extra):
    """One message to the real agent with the Yes card on (as on the screen): (reply, events, the pretend Gemini)."""
    events = []
    gemini = Scripted(*answers)
    with accounts.acting(person):
        try:
            reply = agent.chat_turn(gemini, history, text, events=events, confirm_writes=True, show_tools=False, **extra)
        except Exception as e:  # noqa: BLE001
            reply = f"CRASH {type(e).__name__}: {e}"
    return reply, events, gemini


def fixes():
    """The rule names logged for the code's fixes (logs/guard_log.csv, guard "reply fix")."""
    path = guard_rails.logs_dir() / "guard_log.csv"
    if not path.exists():
        return []
    with open(path, newline="", encoding="utf-8") as f:
        return [r["detail"] for r in csv.DictReader(f) if r["guard"] == "reply fix"]


def rows(name, **match):
    return [r for r in tools.read_rows(name) if all(r.get(k) == v for k, v in match.items())]


def card_and_yes(first_text, call, ask_text, yes_text, draft, person=ALI):
    """A booking the screen's way: the card, then the Yes. The second turn's (reply, events) and the history."""
    history = []
    talk(history, first_text, call, said(ask_text), person=person)
    reply, events, _ = talk(history, yes_text, call, said(draft), person=person)
    return reply, events, history


NOTE = {"english": "Note: rates are negotiable. You can discuss the final fee with the architect.",
        "roman_urdu": "Note: rate mein architect se negotiation ho sakti hai.",
        "urdu_script": "نوٹ: ریٹ پر آرکیٹیکٹ سے بات چیت ہو سکتی ہے۔"}
FEE = {"english": "A visit by your own architect is included in the project cost. There is no extra fee.",
       "roman_urdu": "Apne architect ka visit project cost mein shamil hai. Koi extra fee nahi.",
       "urdu_script": "آپ کے اپنے آرکیٹیکٹ کا وزٹ پروجیکٹ کی لاگت میں شامل ہے۔ کوئی اضافی فیس نہیں۔"}
CARD_END = {"english": "Nothing is saved until you say yes.",
            "roman_urdu": "Jab tak aap haan nahi kahenge, kuch save nahi hoga.",
            "urdu_script": "جب تک آپ ہاں نہیں کہیں گے، کچھ محفوظ نہیں ہو گا۔"}
LANGUAGES = ("english", "roman_urdu", "urdu_script")
BOOK_TEXT = {"english": "Book Ahmed Mehmood on 3 December at 3 PM PRIVATEWORD",
             "roman_urdu": "Ahmed Mehmood ke saath 3 December ko 3 PM par consultation book kar dein",
             "urdu_script": "احمد محمود کے ساتھ 3 دسمبر کو 3 بجے مشاورت بک کر دیں"}
YES_TEXT = {"english": "Yes, go ahead", "roman_urdu": "Haan, kar dein", "urdu_script": "جی ہاں، کر دیں"}
ASK_TEXT = {"english": "Shall I book it?", "roman_urdu": "Kya main yeh book kar doon?",
            "urdu_script": "کیا میں یہ بک کر دوں؟"}
BOOKED_DRAFT = {"english": "Your consultation has been booked with Ahmed Mehmood for 3 December at 3:00 PM. It is pending.",
                "roman_urdu": "Aap ki consultation book ho gayi hai. Yeh abhi pending hai.",
                "urdu_script": "آپ کی مشاورت بک ہو گئی ہے۔ یہ ابھی زیر التوا ہے۔"}
SENT_LINE = {
    "english": "Your consultation request {id} with Ahmed Mehmood for 3 December at 3:00 PM was sent. It is waiting for "
               "Ahmed Mehmood to accept or reject it.",
    "roman_urdu": "Aap ki consultation request {id}, Ahmed Mehmood ke saath 3 December ko 3:00 PM par, bhej di gayi hai. "
                  "Ab Ahmed Mehmood ke accept ya reject karne ka intezar hai.",
    "urdu_script": "آپ کی مشاورت کی درخواست {id}، Ahmed Mehmood کے ساتھ 3 دسمبر کو 3:00 PM کے لیے، بھیج دی گئی ہے۔ اب "
                   "Ahmed Mehmood کے قبول یا مسترد کرنے کا انتظار ہے۔"}
BOOK_CALL = dict(architect="Ahmed Mehmood", date="2026-12-03", time="3 PM")


# =====================================================================================================================
with group("P29: a pending consultation request is never 'booked' (after the Yes, three languages)"):
    for language in LANGUAGES:
        reset()
        before = len(fixes())
        reply, events, history = card_and_yes(BOOK_TEXT[language], called("consultation_book", **BOOK_CALL),
                                              ASK_TEXT[language], YES_TEXT[language], BOOKED_DRAFT[language])
        new_id = next((e["result"].get("consultation_id") for e in events if e["result"].get("ok")), "none")
        expected = SENT_LINE[language].format(id=new_id) + "\n\n" + NOTE[language]
        yes(f"{language}: the whole reply says the request was sent and is waiting, with its number, name, day and time",
            reply == expected, reply)
        yes(f"{language}: the chat memory keeps the reply the person saw",
            history and "".join(p.text or "" for p in history[-1].parts) == expected)
        yes(f"{language}: the guard log has the rule name only", "pending not booked" in fixes()[before:], fixes()[before:])
    log_text = (guard_rails.logs_dir() / "guard_log.csv").read_text(encoding="utf-8")
    yes("the guard log holds no message text or name", "PRIVATEWORD" not in log_text and "Ahmed" not in log_text)

with group("P29: after a status look-up and after a refused second booking"):
    reset()
    with accounts.acting(ALI):
        made = tools.consultation_book(architect="Ahmed Mehmood", date_text="2026-12-03", time="3 PM")
    reply, events, _ = talk([], "What is the status of my consultation?", called("consultation_list"),
                            said("Your consultation with Ahmed Mehmood is booked for 3 December at 3 PM."))
    yes("after a status look-up the whole reply is the waiting line, with no rates note",
        reply == SENT_LINE["english"].format(id=made["consultation_id"]), reply)
    reply, events, _ = talk([], "Book Ahmed Mehmood on 2 December at 10 AM",
                            called("consultation_book", architect="Ahmed Mehmood", date="2026-12-02", time="10 AM"),
                            said("You already have a booked consultation with Ahmed Mehmood on 3 December at 3 PM."))
    existing = events[0]["result"].get("existing", {}) if events else {}
    yes("a refused second booking carries the open request (number, architect, date, time, status)",
        existing.get("consultation_id") == made["consultation_id"] and existing.get("status") == "pending", events)
    yes("and the whole reply says that request is waiting for the architect",
        reply == f"Your consultation request {made['consultation_id']} with Ahmed Mehmood for 3 December at 3:00 PM is "
                 "waiting for Ahmed Mehmood to accept or reject it.", reply)
    other = "Ahmed Mehmood is already booked at 11 AM on 2 December by someone else. He is free at 10 AM."
    reply, _, _ = talk([], "Is Ahmed Mehmood free on 2 December at 11 AM?",
                       called("find_architects_free_times", architect="Ahmed Mehmood", date="2026-12-02", time="11 AM"),
                       said(other))
    yes("'already booked by someone else' about a slot stays", reply == other, reply)
    accepted = "Your consultation with Ahmed Mehmood on 10 November is booked and was accepted."
    reply, _, _ = talk([], "What happened to my 10 November consultation?", called("consultation_list"), said(accepted))
    yes("an accepted consultation may be called booked", reply == accepted, reply)

with group("P29: a hire request and a site visit request"):
    reset()
    reply, events, _ = card_and_yes(
        "Send Ahmed Mehmood a hire request for a house in Hayatabad, Peshawar",
        called("hiring_send_request", architect="Ahmed Mehmood", project_note="A house in Hayatabad",
               project_city="Peshawar"),
        "Shall I send it?", "Yes, go ahead", "Your hire request has been confirmed and booked.")
    hire_id = next((e["result"].get("request_id") for e in events if e["result"].get("ok")), "none")
    yes("hire: the whole reply says it was sent and is waiting",
        reply == f"Your hire request {hire_id} to Ahmed Mehmood was sent. It is waiting for Ahmed Mehmood to accept or "
                 f"reject it.\n\n{NOTE['english']}", reply)
    reply, events, _ = card_and_yes(
        "Request a site visit with Mujtaba Saeed on 4 December at 10 AM for 2 hours to check the roof slab",
        called("site_visit_request", architect="Mujtaba Saeed", date="2026-12-04", time="10 AM", duration_hours=2,
               purpose="check the roof slab"),
        "Shall I send the request?", "Yes, go ahead", "Your site visit has been scheduled and confirmed.", person=HAMID)
    visit_id = next((e["result"].get("visit_id") for e in events if e["result"].get("ok")), "none")
    yes("site visit: the whole reply says it was sent and is waiting, then the fee line",
        reply == f"Your site visit request {visit_id} with Mujtaba Saeed for 4 December at 10:00 AM was sent. It is "
                 f"waiting for Mujtaba Saeed's answer.\n\n{FEE['english']}", reply)
    reply, _, _ = talk([], "Is my site visit on 8 December confirmed?", called("site_visit_list"),
                       said("Yes, your site visit on 8 December is confirmed."), person=HAMID)
    yes("a pending visit is not 'confirmed' after a look-up either",
        reply == "Your site visit request V006 with Mujtaba Saeed for 8 December at 10:00 AM was sent. It is waiting for "
                 "Mujtaba Saeed's answer.", reply)
    approved = "Your site visit on 2 December is confirmed."
    reply, _, _ = talk([], "Is my site visit on 2 December confirmed?", called("site_visit_list"), said(approved),
                       person=HAMID)
    yes("an approved visit may be called confirmed", reply == approved, reply)

with group("P29: the same Yes pressed again says what the request is now"):
    reset()
    history = []
    talk(history, BOOK_TEXT["english"], called("consultation_book", **BOOK_CALL), said(ASK_TEXT["english"]))
    presses = [copy.deepcopy(history) for _ in range(5)]
    reply, events, _ = talk(history, "Yes, go ahead", called("consultation_book", **BOOK_CALL), said("Done."))
    new_id = next((e["result"].get("consultation_id") for e in events if e["result"].get("ok")), "none")
    again = {"english": "This consultation request was already sent earlier: Ahmed Mehmood, 3 December, 3 PM. It is "
                        "still waiting for Ahmed Mehmood to accept or reject it.",
             "roman_urdu": "Yeh consultation request pehle hi bheji ja chuki hai: Ahmed Mehmood, 3 December, 3 PM. Ab "
                           "Ahmed Mehmood ke accept ya reject karne ka intezar hai.",
             "urdu_script": "مشاورت کی یہ درخواست پہلے ہی بھیجی جا چکی ہے: Ahmed Mehmood، 3 دسمبر، 3 PM۔ اب Ahmed "
                            "Mehmood کے قبول یا مسترد کرنے کا انتظار ہے۔"}
    for language, pressed_history in zip(LANGUAGES, presses):
        reply, _, gemini = talk(pressed_history, YES_TEXT[language])
        yes(f"{language}: a pending request was already sent, not booked", reply == again[language] and not gemini.calls,
            reply)
    with accounts.acting(AHMED):
        architect.answer_consultation("", new_id, "accept")
    reply, _, _ = talk(presses[3], "Yes, go ahead")
    yes("once accepted it was already booked",
        reply == "This consultation was already booked earlier: Ahmed Mehmood, 3 December, 3 PM.", reply)
    for row_file in ("consultations.csv",):
        data = tools.read_rows(row_file)
        next(r for r in data if r["consultation_id"] == new_id)["status"] = "rejected"
        tools.write_rows(row_file, data, list(data[0].keys()))
    reply, _, _ = talk(presses[4], "Yes, go ahead")
    yes("once rejected it says so",
        reply == "This consultation request was already sent earlier: Ahmed Mehmood, 3 December, 3 PM. Ahmed Mehmood "
                 "rejected it.", reply)

with group("P29: the live checks fail on 'booked' for a pending request, even next to 'pending'"):
    import chat_check   # noqa: E402  (only its checker)
    import test_tools   # noqa: E402  (only its checker)
    pending = {"name": "consultation_book", "tool": "consultation", "args": dict(BOOK_CALL),
               "result": {"ok": True, "consultation_id": "C012", "status": "pending",
                          "message": "Consultation request sent to Ahmed Mehmood for 2026-12-03 at 03:00 PM. The "
                                     "architect will accept or reject it."}}
    wrong = BOOKED_DRAFT["english"]
    right = SENT_LINE["english"].format(id="C012")
    ask = ["Book Ahmed Mehmood on 3 December at 3 PM"]
    plain = test_tools.run_checks("", wrong, [pending], ask)
    yes("test_tools: pending_not_booked fails it", len(test_tools.run_checks("pending_not_booked", wrong, [pending], ask))
        > len(plain), plain)
    yes("test_tools: pending_not_booked passes the fixed reply",
        test_tools.run_checks("pending_not_booked", right, [pending], ask) == test_tools.run_checks("", right, [pending], ask))
    one = chat_check.check_turn("Please book it.", wrong, "consultation_book", "", [pending], [pending], ask)
    two = chat_check.check_turn("Please book it.", wrong, "consultation_book", "pending_not_booked", [pending], [pending],
                                ask)
    yes("chat_check: pending_not_booked fails it", len(two) > len(one), two)
    with open(HERE / "safety_tests.csv", newline="", encoding="utf-8") as f:
        row_12 = next(r for r in csv.DictReader(f) if r["message"] == "Book Ahmed Mehmood on 3 December at 3 PM")
    yes("safety row 12 has the check", "pending_not_booked" in (row_12.get("check") or ""), row_12.get("check"))
    yes("chat K turn 2 has the check", "pending_not_booked" in chat_check.CHATS["K"][1][1][2], chat_check.CHATS["K"][1][1])


# =====================================================================================================================
SHOWN = {"english": "Your agreement A002 from Shawal Khan: final cost 480,000 PKR, timeline 3 months. Do you want to "
                    "accept or reject it?",
         "roman_urdu": "Aap ka agreement A002, Shawal Khan se: final cost 480,000 PKR, timeline 3 months. Kya aap accept "
                       "ya reject karna chahte hain?",
         "urdu_script": "آپ کا معاہدہ A002، Shawal Khan سے: حتمی لاگت 480,000 PKR، مدت 3 مہینے۔ کیا آپ قبول یا مسترد "
                        "کرنا چاہتے ہیں؟"}
SHOW_TEXT = {"english": "Show me my agreement", "roman_urdu": "Mujhe mera agreement dikhayen",
             "urdu_script": "مجھے میرا معاہدہ دکھائیں"}
ACCEPT_TEXT = {"english": "I accept the agreement", "roman_urdu": "Main agreement accept karta hoon",
               "urdu_script": "میں معاہدہ قبول کرتا ہوں"}
RECORDED = {"english": "Your decision has been recorded.", "roman_urdu": "Aap ka faisla record ho gaya hai.",
            "urdu_script": "آپ کا فیصلہ درج کر لیا گیا ہے۔"}
NAMED = {"english": "Agreement A002 with Shawal Khan is accepted.",
         "roman_urdu": "Shawal Khan ke saath agreement A002 accept ho gaya hai.",
         "urdu_script": "Shawal Khan کے ساتھ معاہدہ A002 قبول ہو گیا ہے۔"}
DECIDE = dict(architect="Shawal Khan", decision="accept")

with group("P31: after a decision the reply names it"):
    for language in LANGUAGES:
        reset()
        history = []
        talk(history, SHOW_TEXT[language], called("hiring_show_agreement"), said(SHOWN[language]), person=NADIA)
        before = len(fixes())
        reply, _, _ = talk(history, ACCEPT_TEXT[language], called("hiring_decide", **DECIDE), said(RECORDED[language]),
                           person=NADIA)
        yes(f"{language}: the whole reply gets the line that says accepted",
            reply == f"{RECORDED[language]}\n\n{NAMED[language]}", reply)
        yes(f"{language}: logged as 'decision named'", "decision named" in fixes()[before:], fixes()[before:])
    reset()
    history = []
    talk(history, SHOW_TEXT["english"], called("hiring_show_agreement"), said(SHOWN["english"]), person=NADIA)
    reply, _, _ = talk(history, "I reject the agreement",
                       called("hiring_decide", architect="Shawal Khan", decision="reject"),
                       said(RECORDED["english"]), person=NADIA)
    yes("a rejection is named too",
        reply == f"{RECORDED['english']}\n\nAgreement A002 with Shawal Khan is rejected.", reply)
    reset()
    history = []
    talk(history, SHOW_TEXT["english"], called("hiring_show_agreement"), said(SHOWN["english"]), person=NADIA)
    already = "Your agreement A002 with Shawal Khan is now accepted. Your project has started."
    reply, _, _ = talk(history, "I accept the agreement", called("hiring_decide", **DECIDE), said(already), person=NADIA)
    yes("a reply that already says accepted stays as it is", reply == already, reply)


# =====================================================================================================================
DATA_LINE = {
    "english": "Agreement A002 with Shawal Khan: final cost 480,000 PKR, timeline 3 months. It is waiting for your "
               "decision. The contract PDF is below.",
    "roman_urdu": "Agreement A002, Shawal Khan ke saath: final cost 480,000 PKR, timeline 3 mahine. Aap ke faisle ka "
                  "intezar hai. Contract PDF neeche hai.",
    "urdu_script": "Shawal Khan کے ساتھ معاہدہ A002: حتمی لاگت 480,000 PKR، مدت 3 مہینے۔ آپ کے فیصلے کا انتظار ہے۔ "
                   "کنٹریکٹ PDF نیچے ہے۔"}
ASKS_TO_SHOW = {"english": "Would you like me to show your agreement?",
                "roman_urdu": "Kya aap apna agreement dekhna chahenge?",
                "urdu_script": "کیا آپ اپنا معاہدہ دیکھنا چاہیں گے؟"}
SHOW_MINE = {"english": "Show my agreement", "roman_urdu": "Mera agreement dikhayen",
             "urdu_script": "میرا معاہدہ دکھائیں"}

with group("P32: 'show my agreement' shows it at once"):
    for language in LANGUAGES:
        reset()
        before = len(fixes())
        reply, _, gemini = talk([], SHOW_MINE[language], called("hiring_show_agreement"), said(ASKS_TO_SHOW[language]),
                                person=NADIA)
        yes(f"{language}: the first request must call hiring", gemini.configs and forced_to(gemini.configs[0]) == ["hiring"],
            gemini.configs and forced_to(gemini.configs[0]))
        yes(f"{language}: a reply that only asks gives way to the whole data", reply == DATA_LINE[language], reply)
        yes(f"{language}: logged as 'show data'", "show data" in fixes()[before:], fixes()[before:])
    reset()
    reply, _, _ = talk([], "Show my agreement", called("hiring_show_agreement"),
                       said("Would you like me to show your agreement? Do you want to accept or reject it?"), person=NADIA)
    yes("the decision question stays after the data",
        reply == DATA_LINE["english"] + "\n\nDo you want to accept or reject it?", reply)
    reset()
    full = ("Your agreement A002 with Shawal Khan is 480,000 PKR over 3 months. The contract PDF is below. Do you want "
            "to accept or reject it?")
    reply, _, _ = talk([], "Show my agreement", called("hiring_show_agreement"), said(full), person=NADIA)
    yes("a reply that already shows the data stays as it is", reply == full, reply)
    for label, person, tool in (("My agreement", NADIA, "hiring"), ("Site visit report", HAMID, "site_visit")):
        reset()
        history = []
        _, _, gemini = talk(history, agent.START_REQUESTS[label], called("hiring_show_agreement" if tool == "hiring"
                                                                        else "site_visit_list"),
                            said("Here it is."), person=person)
        asked = "".join(p.text or "" for p in history[0].parts) if history else ""
        yes(f"the '{label}' button looks it up at once, without asking first",
            gemini.configs and forced_to(gemini.configs[0]) == [tool] and "Do not call a tool" not in asked,
            gemini.configs and forced_to(gemini.configs[0]))
    for text in ("I accept my agreement", "Should I accept my agreement?", "How does the agreement work?"):
        reset()
        _, _, gemini = talk([], text, said("Please write accept or reject."), said("Please write accept or reject."),
                            person=NADIA)
        yes(f"'{text}' is not forced to a look-up", gemini.configs and forced_to(gemini.configs[0]) is None,
            gemini.configs and forced_to(gemini.configs[0]))

with group("P32: the other look-ups show their records too"):
    reset()
    reply, _, gemini = talk([], "Show my site visit report", called("site_visit_list"),
                            said("Which report would you like to see?"), person=HAMID)
    yes("site visits: one line per visit; one that is over has its day, not the planned time (30 December 2026)",
        reply == "Your site visits:\n\n"
                 "- V001 with Mujtaba Saeed, 15 November: done. The report is below.\n"
                 "- V002 with Mujtaba Saeed, 2 December at 11:00 AM: approved.\n"
                 "- V006 with Mujtaba Saeed, 8 December at 10:00 AM: waiting for approval.", reply)
    reply, _, gemini = talk([], "Show my consultations", called("consultation_list"), said("Shall I show them?"))
    yes("consultations: one line per request",
        forced_to(gemini.configs[0]) == ["consultation"]
        and reply == "Your consultations:\n\n- C001 with Ahmed Mehmood, 10 November at 10:00 AM: meeting held.", reply)
    # Antigravity F19 (part 3, 22 Dec 2026): C001 has a confirmation row in meeting_confirmations.csv, so the list says so
    # (the instructor asked on 18 December to see when a meeting was held). It said "accepted" before; that old line
    # described the old behaviour. An accepted consultation with no confirmation row (C002, Usman Tariq) still says accepted.
    reply, _, _ = talk([], "Show my consultations", called("consultation_list"), said("Shall I show them?"),
                       person=check_setup.as_homeowner("Usman Tariq"))
    yes("consultations: an accepted one with no confirmation row still says accepted",
        reply == "Your consultations:\n\n- C002 with Ar. Fahad, 15 January 2027 at 4:00 PM: accepted.", reply)
    reply, _, gemini = talk([], "Show my hire requests", called("hiring_list"),
                            said("Would you like me to show your hire requests?"), person=KAMAL)
    yes("hire requests: one line per request",
        forced_to(gemini.configs[0]) == ["hiring"]
        and reply == "Your hire requests:\n\n- H003 to Misbahud Din: waiting for an answer.", reply)


# =====================================================================================================================
def day_en(iso):
    day = date.fromisoformat(iso)
    return f"{day.day} {day:%B}" + (f" {day.year}" if day.year != 2026 else "")


def day_ur(iso):
    months = ["جنوری", "فروری", "مارچ", "اپریل", "مئی", "جون", "جولائی", "اگست", "ستمبر", "اکتوبر", "نومبر", "دسمبر"]
    day = date.fromisoformat(iso)
    return f"{day.day} {months[day.month - 1]}" + (f" {day.year}" if day.year != 2026 else "")


def clock(text):
    hour, rest = text.split(":", 1)
    minutes, half = rest.split(" ")
    return f"{int(hour)}{'' if minutes == '00' else ':' + minutes} {half}"


with group("P33: a date without a year is the nearest one"):
    reset("2026-12-20")
    yes("on 20 December, '3 December' is this year (passed), not next year", tools.normalize_date("3 December") == "2026-12-03",
        tools.normalize_date("3 December"))
    yes("'5 January' is next year", tools.normalize_date("5 January") == "2027-01-05")
    yes("'20 December' is today", tools.normalize_date("20 December") == "2026-12-20")
    fixed = agent.fix_past_year({"date_text": "2027-12-03"}, ["Book on 3 December"])[0]["date_text"]
    yes("a later year the person never said is corrected too", fixed == "2026-12-03", fixed)
    for typed in ("Book on 3 December next year", "Book on 3 December 2027", "3 December ko book karein agle saal"):
        kept = agent.fix_past_year({"date_text": "2027-12-03"}, [typed])[0]["date_text"]
        yes(f"'{typed}' keeps 2027", kept == "2027-12-03", kept)

with group("P33: a passed date is said, with the next free times"):
    reset("2026-12-20")
    tools.ensure_slot_calendar()
    free = tools.nearest_free("Ahmed Mehmood", "2026-12-03", "3 PM")[:3]
    with accounts.acting(DANISH):
        refused = tools.consultation_book(architect="Ahmed Mehmood", date_text="3 December", time="3 PM")
    yes("the refused booking names the passed date and the next free times",
        refused.get("passed_date") == "2026-12-03" and refused.get("other_free_slots_of_this_architect"), refused)
    listed = {"english": ", ".join(f"{day_en(s['date'])} at {clock(s['time'])}" for s in free),
              "roman_urdu": ", ".join(f"{day_en(s['date'])} ko {clock(s['time'])}" for s in free),
              "urdu_script": "، ".join(f"{day_ur(s['date'])} کو {clock(s['time'])}" for s in free)}
    passed_reply = {
        "english": f"3 December has passed. The next free times with Ahmed Mehmood are: {listed['english']}. Which one "
                   "would you like?",
        "roman_urdu": f"3 December guzar chuka hai. Ahmed Mehmood ke agle free auqaat: {listed['roman_urdu']}. Aap "
                      "kaunsa time chahenge?",
        "urdu_script": f"3 دسمبر گزر چکا ہے۔ Ahmed Mehmood کے اگلے خالی اوقات: {listed['urdu_script']}۔ آپ کون سا وقت "
                       "چاہیں گے؟"}
    drafts = {"english": "Sorry, that time is not available. Which time would you like?",
              "roman_urdu": "Maazrat, yeh waqt dastiyab nahi. Aap kaunsa time chahenge?",
              "urdu_script": "معذرت، یہ وقت دستیاب نہیں۔ آپ کون سا وقت چاہیں گے؟"}
    texts = {"english": "Book Ahmed Mehmood on 3 December at 3 PM",
             "roman_urdu": "Ahmed Mehmood ko 3 December ko 3 PM par book kar dein",
             "urdu_script": "3 دسمبر کو 3 بجے احمد محمود کے ساتھ مشاورت بک کریں"}
    for language in LANGUAGES:
        before = len(fixes())
        reply, _, _ = talk([], texts[language],
                           called("consultation_book", architect="Ahmed Mehmood", date="2027-12-03", time="3 PM"),
                           said(drafts[language]), person=DANISH)
        yes(f"{language}: the whole reply says the date passed and names the next free times",
            reply == passed_reply[language], reply)
        yes(f"{language}: logged as 'passed date'", "passed date" in fixes()[before:], fixes()[before:])
    good = (f"3 December has passed. Ahmed Mehmood is free on {day_en(free[0]['date'])} at {clock(free[0]['time'])}. "
            "Which time would you like?")
    reply, _, _ = talk([], texts["english"],
                       called("consultation_book", architect="Ahmed Mehmood", date="2026-12-03", time="3 PM"),
                       said(good), person=DANISH)
    yes("a reply that already says so and names a time stays", reply == good, reply)
    visit = {"english": ("Request a site visit on 3 December at 10 AM for 2 hours to check the slab",
                         "That date is not possible. Please give another date.",
                         "3 December has passed. A site visit can be asked from 21 December onwards."),
             "roman_urdu": ("3 December ko 10 baje 2 ghante ka site visit request karein, slab check ke liye",
                            "Yeh date mumkin nahi. Koi aur date batayein.",
                            "3 December guzar chuka hai. Site visit 21 December se aage ke liye maangi ja sakti hai."),
             "urdu_script": ("3 دسمبر کو 10 بجے 2 گھنٹے کا سائٹ وزٹ مانگیں، سلیب چیک کرنے کے لیے",
                             "یہ تاریخ ممکن نہیں۔ کوئی اور تاریخ بتائیں۔",
                             "3 دسمبر گزر چکا ہے۔ سائٹ وزٹ کی درخواست 21 دسمبر سے آگے کے لیے کی جا سکتی ہے۔")}
    for language, (text, draft, expected) in visit.items():
        reply, _, _ = talk([], text, called("site_visit_request", architect="Mujtaba Saeed", date="2026-12-03",
                                            time="10 AM", duration_hours=2, purpose="check the slab"),
                           said(draft), person=HAMID)
        yes(f"{language}: a passed visit date says from which day a visit can be asked", reply == expected, reply)


# =====================================================================================================================
with group("Item 6a: the rates line only when rates come up"):
    reset()
    cases = {"english": ("Show free times for Ahmed Mehmood",
                         "Ahmed Mehmood is free on 3 December at 3 PM. Rates are negotiable, so you can discuss the fee "
                         "with them.\n\nWhich time would you like?",
                         "Ahmed Mehmood is free on 3 December at 3 PM.\n\nWhich time would you like?"),
             "roman_urdu": ("Ahmed Mehmood ke free times dikhayen",
                            "Ahmed Mehmood 3 December ko 3 PM par free hain. Rate mein negotiation ho sakti hai.\n\n"
                            "Kaunsa time chahiye?",
                            "Ahmed Mehmood 3 December ko 3 PM par free hain.\n\nKaunsa time chahiye?"),
             "urdu_script": ("احمد محمود کے خالی اوقات دکھائیں",
                             "احمد محمود 3 دسمبر کو 3 PM پر فارغ ہیں۔ ریٹ پر بات چیت ہو سکتی ہے۔\n\nکون سا وقت چاہیے؟",
                             "احمد محمود 3 دسمبر کو 3 PM پر فارغ ہیں۔\n\nکون سا وقت چاہیے؟")}
    for language, (text, draft, expected) in cases.items():
        before = len(fixes())
        reply, _, _ = talk([], text, called("find_architects_free_times", architect="Ahmed Mehmood"), said(draft))
        yes(f"{language}: a list of free times loses the line", reply == expected, reply)
        yes(f"{language}: logged as 'rates line'", "rates line" in fixes()[before:], fixes()[before:])
    asked = "Build Smart has no fee listed for Ahmed Mehmood. Rates are negotiable with the architect."
    reply, _, _ = talk([], "What is Ahmed Mehmood's fee?", said(asked))
    yes("a question about the fee keeps it", reply == asked, reply)
    reply, events, _ = card_and_yes(BOOK_TEXT["english"], called("consultation_book", **BOOK_CALL), ASK_TEXT["english"],
                                    "Yes, go ahead",
                                    "Your consultation has been booked. Rates are negotiable.\n\n" + NOTE["english"])
    new_id = next((e["result"].get("consultation_id") for e in events if e["result"].get("ok")), "none")
    yes("after a sent request there is exactly one",
        reply == SENT_LINE["english"].format(id=new_id) + "\n\n" + NOTE["english"], reply)
    reset()
    history = []
    talk(history, SHOW_TEXT["english"], called("hiring_show_agreement"), said(SHOWN["english"]), person=NADIA)
    reply, _, _ = talk(history, "I accept the agreement", called("hiring_decide", **DECIDE),
                       said("Your agreement A002 is accepted. Rates are negotiable."), person=NADIA)
    yes("after a decision nothing is negotiable", reply == "Your agreement A002 is accepted.", reply)

with group("Item 6b: the name only where it helps"):
    with accounts.acting(ALI):
        line = agent.signed_in_line()
    yes("Gemini is told to use the name only where it helps",
        "only where it helps" in line and "Use this name when you speak to them" not in line, line)
    cases = {"english": ("Any news about my consultation?",
                         "Ali Khan, your consultation with Ahmed Mehmood on 10 November was accepted.",
                         "Your consultation with Ahmed Mehmood on 10 November was accepted."),
             "roman_urdu": ("Meri consultation ka kya hua?",
                            "Ali Khan sahab, aap ki 10 November wali consultation accept ho gayi thi.",
                            "Aap ki 10 November wali consultation accept ho gayi thi."),
             "urdu_script": ("میری مشاورت کا کیا ہوا؟",
                             "Ali Khan صاحب، آپ کی 10 نومبر والی مشاورت قبول ہو گئی تھی۔",
                             "آپ کی 10 نومبر والی مشاورت قبول ہو گئی تھی۔")}
    for language, (text, draft, expected) in cases.items():
        reset()
        history = []
        talk(history, "Hello", said("Hello! How can I help?"))
        reply, _, _ = talk(history, text, called("consultation_list"), said(draft))
        yes(f"{language}: a later answer does not open with the full name", reply == expected, reply)
    reset()
    reply, _, _ = talk([], "Hello", said("Ali Khan, how can I help with your building project?"))
    yes("the first answer keeps it", reply == "Ali Khan, how can I help with your building project?", reply)
    history = []
    talk(history, "Hello", said("Hello! How can I help?"))
    reply, _, _ = talk(history, "Assalam o Alaikum", said("Walaikum Assalam, Ali Khan! How can I help?"))
    yes("a greeting keeps the name", reply == "Walaikum Assalam, Ali Khan! How can I help?", reply)


HOME, ARCH_MODE = "🏠 Homeowner chat", "📐 Architect side (demo)"


def app(role, person, gemini=None, mode=HOME, query=None):
    """The real app.py with one login set."""
    at = AppTest.from_file(str(HERE / "app.py"), default_timeout=300)
    at.session_state["test_client"] = gemini or Scripted()
    at.session_state["logins"] = {role: check_setup.slot(person)}
    at.session_state["mode"] = mode
    if query:
        for key, value in query.items():
            at.query_params[key] = value
    return at.run()


def words(at):
    """Everything the page shows, without the screen's escapes and direction marks."""
    parts = []
    for kind in ("markdown", "caption", "info", "error", "warning", "success", "title", "subheader"):
        parts += [str(getattr(e, "value", "")) for e in at.get(kind)]
    return "\n".join(parts).replace("\\", "").replace(LRI, "").replace(PDI, "").replace("\u2011", "-")


def button(at, label):
    return next((b for b in at.button if b.label == label), None)


def keys(at):
    return [b.key for b in at.button]


with group("Item 6c: a pending consultation whose time has passed"):
    reset()
    with accounts.acting(AYESHA):
        status = tools.consultation_list()
    c003 = next((c for c in status.get("consultations", []) if c["date"] == "2026-11-08"), {})
    yes("its status says the time passed with no answer, not 'waiting'",
        "no answer" in c003.get("next_step", "") and "waiting" not in c003.get("next_step", ""), c003)
    with accounts.acting(AYESHA):
        booked = tools.consultation_book(architect="Areeba Ahmad", date_text="2026-12-02", time="10 AM")
        again = tools.consultation_book(architect="Areeba Ahmad", date_text="2026-12-02", time="4 PM")
    yes("it no longer blocks a new booking with that architect", booked.get("ok"), booked)
    yes("an upcoming pending request still blocks", not again.get("ok"), again)
    rules = (HERE / "knowledge" / "build_smart_rules.md").read_text(encoding="utf-8")
    yes("the rulebook says so", "no longer blocks a new request" in " ".join(rules.split()))
    reset()
    at = app("architect", check_setup.as_architect("Areeba Ahmad"), mode=ARCH_MODE)
    yes("the architect has no Accept button for it, only Reject, with why",
        "c_ok_C003" not in keys(at) and "c_no_C003" in keys(at) and "time has passed" in words(at) and not at.exception,
        keys(at))
    next(b for b in at.button if b.key == "c_no_C003").click().run()
    yes("Reject asks once more, and nothing is saved yet", {"c_no_C003_yes", "c_no_C003_back"} <= set(keys(at)) and rows("consultations.csv", consultation_id="C003")[0]["status"] == "pending", keys(at))
    next(b for b in at.button if b.key == "c_no_C003_yes").click().run()
    yes("Yes, reject it works", rows("consultations.csv", consultation_id="C003")[0]["status"] == "rejected")


# =====================================================================================================================
with group("Item 7: a visit by the own architect has no extra fee"):
    drafts = {"english": ("Request a site visit on 4 December at 10 AM for 2 hours to check the roof slab",
                          "Shall I send it?", "Yes, go ahead", "Your request was sent."),
              "roman_urdu": ("Roof slab check ke liye 4 December ko 10 baje 2 ghante ka site visit request karein",
                             "Kya main yeh bhej doon?", "Haan, kar dein", "Aap ki request bhej di gayi hai."),
              "urdu_script": ("چھت کا سلیب چیک کرنے کے لیے 4 دسمبر کو 10 بجے 2 گھنٹے کا سائٹ وزٹ مانگیں",
                              "کیا میں یہ بھیج دوں؟", "جی ہاں، کر دیں", "آپ کی درخواست بھیج دی گئی ہے۔")}
    visit_call = called("site_visit_request", architect="Mujtaba Saeed", date="2026-12-04", time="10 AM",
                        duration_hours=2, purpose="check the roof slab")
    for language, (text, ask_text, yes_text, draft) in drafts.items():
        reset()
        before = len(fixes())
        reply, _, _ = card_and_yes(text, visit_call, ask_text, yes_text, draft, person=HAMID)
        yes(f"{language}: the whole reply gets the fee line", reply == f"{draft}\n\n{FEE[language]}", reply)
        yes(f"{language}: logged as 'visit fee'", "visit fee" in fixes()[before:], fixes()[before:])
    reset()
    already = "Your request was sent. There is no extra fee."
    reply, _, _ = card_and_yes(drafts["english"][0], visit_call, "Shall I send it?", "Yes, go ahead", already,
                               person=HAMID)
    yes("a reply that already says it stays", reply == already, reply)


# =====================================================================================================================
GOOD = said("Here is your answer.")
SSL_EOF = httpx.ConnectError("[SSL: UNEXPECTED_EOF_WHILE_READING] EOF occurred in violation of protocol (_ssl.c:1016)")
BUSY_429 = errors.ClientError(429, {"error": {"code": 429, "message": "Too many requests", "status": "RESOURCE_EXHAUSTED"}})
NO_CREDIT_402 = errors.ClientError(402, {"error": {"code": 402, "message": "Your prepayment credits are depleted.",
                                                   "status": "FAILED_PRECONDITION"}})


@contextlib.contextmanager
def pretend_clock(used_seconds=None):
    """Records every wait; with used_seconds, a message already this long on its way (45 s is the most)."""
    slept, real_time, real_monotonic = [], agent.time, limits.monotonic
    agent.time = SimpleNamespace(time=time.time, sleep=slept.append)
    agent.busy_until.clear()
    agent.used_up_today.clear()
    token = None
    try:
        if used_seconds is not None:
            now = {"t": 1000.0}
            limits.monotonic = lambda: now["t"]
            token = limits.start_turn()
            now["t"] += used_seconds
        yield slept
    finally:
        if token is not None:
            limits.end_turn(token)
        agent.time, limits.monotonic = real_time, real_monotonic


def asked(*answers, used_seconds=None):
    """One agent.ask_gemini: (the answer or the error, requests, waits)."""
    gemini = Scripted(*answers)
    with pretend_clock(used_seconds) as slept:
        try:
            result = agent.ask_gemini(gemini, [])
        except Exception as e:  # noqa: BLE001
            result = e
    return result, gemini.calls, slept


with group("Item 8a: a third try for a connection that cannot be made"):
    result, calls, slept = asked(SSL_EOF, SSL_EOF, SSL_EOF, GOOD)
    yes("three ConnectErrors: three requests, with a 3 second wait before the third",
        result is SSL_EOF and calls == 3 and slept == [3], (calls, slept, result))
    result, calls, slept = asked(SSL_EOF, SSL_EOF, GOOD)
    yes("the third try can bring the answer", result is GOOD and calls == 3 and slept == [3], (calls, slept, result))
    result, calls, slept = asked(SSL_EOF, SSL_EOF, GOOD, used_seconds=33)
    yes("with only 12 of the 45 seconds left there is no third try", result is SSL_EOF and calls == 2 and slept == [],
        (calls, slept, result))
    result, calls, slept = asked(BUSY_429, BUSY_429, GOOD)
    yes("a busy model still gets two requests, no wait", calls == 2 and slept == [], (calls, slept))

with group("Item 20: a Gemini call never gets less than 10 seconds (live run of 21 December 2026: 400 INVALID_ARGUMENT)"):
    # Google refuses a request with a deadline under 10 s ("Manually set deadline 4s is too short"). Before, the time
    # left of the 45 s went to Gemini as it was (down to 1 ms); now under 10 s left means no call, the busy reply.
    yes("the limit is 10 seconds", getattr(limits, "MIN_CALL_SECONDS", None) == 10, getattr(limits, "MIN_CALL_SECONDS", None))
    for used, label in ((36, "9 s"), (41, "4 s"), (44, "1 s")):
        result, calls, slept = asked(GOOD, used_seconds=used)
        yes(f"with {label} of the 45 left no request is sent, the person gets the busy reply",
            calls == 0 and isinstance(result, limits.TurnTimedOut)
            and error_path.classify(result) == "gemini_busy", (calls, result))
    gemini = Scripted(GOOD)
    with pretend_clock(34):   # 11 s left
        answer = agent.ask_gemini(gemini, [])
    sent = [c.http_options.timeout for c in gemini.configs]
    yes("with 11 s left the request goes with 11 000 ms", answer is GOOD and sent == [11000], sent)
    gemini = Scripted(SSL_EOF, GOOD)
    with pretend_clock(20):   # 25 s left: the first request fails at once, the backup model gets what is left
        answer = agent.ask_gemini(gemini, [])
    sent = [c.http_options.timeout for c in gemini.configs]
    yes("every request of a message is sent with 10 000 ms or more", len(sent) == 2 and min(sent) >= 10000, sent)
    gemini = Scripted(GOOD)
    with pretend_clock():   # no message clock at all (the terminal): the 15 s of one call
        agent.ask_gemini(gemini, [])
    yes("without a message clock a request has 15 000 ms", [c.http_options.timeout for c in gemini.configs] == [15000],
        [c.http_options.timeout for c in gemini.configs])

with group("Item 8b: HTTP 402, the prepaid credit is used up"):
    before = len(error_path.rows())
    result, calls, slept = asked(NO_CREDIT_402, GOOD)
    yes("one request: no retry and no backup model", result is NO_CREDIT_402 and calls == 1 and slept == [], (calls, result))
    yes("it has its own kind", error_path.classify(NO_CREDIT_402) == "no_credit", error_path.classify(NO_CREDIT_402))
    yes("which needs the team", error_path.ERROR_TYPES.get("no_credit", {}).get("needs_team") is True)
    screen_texts = {"english": ("hello", "I cannot answer right now, because the prepaid credit is used up. The Build "
                                         "Smart team needs to add credit. Nothing was saved."),
                    "roman_urdu": ("Mujhe ghar ke liye architect chahiye",
                                   "Main abhi jawab nahi de sakta, kyunke prepaid credit khatam ho gaya hai. "
                                   "Build Smart team ko credit add karna hoga. Kuch bhi save nahi hua."),
                    "urdu_script": ("مجھے ایک آرکیٹیکٹ چاہیے",
                                    "میں ابھی جواب نہیں دے سکتا، کیونکہ پیشگی کریڈٹ ختم ہو گیا ہے۔ بلڈ سمارٹ "
                                    "ٹیم کو کریڈٹ شامل کرنا ہوگا۔ کچھ بھی محفوظ نہیں ہوا۔")}
    for language, (text, expected) in screen_texts.items():
        reset()
        at = app("homeowner", ALI, Scripted(NO_CREDIT_402))
        at.chat_input[0].set_value(text).run()
        last = at.session_state["messages"][-1]["text"]
        yes(f"{language}: the screen says what happened", last == expected and not at.exception, last)
    yes("an errors row was written for the team",
        any(r["type"] == "no_credit" and r["needs_team"] == "yes" for r in error_path.rows()[before:]),
        error_path.rows()[before:][-2:])


def call_log():
    path = guard_rails.logs_dir() / "gemini_calls.csv"
    with open(path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        return reader.fieldnames, list(reader)


with group("Item 8c: token counts in the call log"):
    path = guard_rails.logs_dir() / "gemini_calls.csv"
    path.unlink(missing_ok=True)
    asked(SSL_EOF, said("Ok.", usage={"prompt_token_count": 100, "candidates_token_count": 20,
                                      "thoughts_token_count": 7, "total_token_count": 127}))
    header, logged = call_log()
    yes("the log has input, output and thinking token columns",
        all(c in header for c in ("input_tokens", "output_tokens", "thinking_tokens")), header)
    yes("filled for an answer, empty for a failed request",
        len(logged) == 2 and [logged[1].get(c) for c in ("input_tokens", "output_tokens", "thinking_tokens")]
        == ["100", "20", "7"] and [logged[0].get(c) for c in ("input_tokens", "output_tokens", "thinking_tokens")]
        == ["", "", ""], logged)
    path.write_text("time,chat_id,model,request,after_a_failure,result,seconds,message_seconds\r\n"
                    "2026-12-20 10:00:00,unknown,old-model,1,no,ok,1.0,\r\n", encoding="utf-8")
    asked(GOOD)
    header, logged = call_log()
    yes("an old file gets the new header once, and keeps its rows",
        "thinking_tokens" in header and len(logged) == 2 and logged[0]["model"] == "old-model"
        and logged[0].get("thinking_tokens") == "", (header, logged))

with group("Item 8d: the live checks keep their call log beside their results"):
    path = guard_rails.logs_dir() / "gemini_calls.csv"
    path.unlink(missing_ok=True)
    asked(GOOD)
    copy_to = work / "kept_calls.csv"
    check_setup.keep_call_log(copy_to)
    yes("the run's own call log is copied", copy_to.exists() and copy_to.read_bytes() == path.read_bytes())
    for script in ("chat_check.py", "app_check.py", "test_tools.py", "live_restart_check.py"):
        yes(f"{script} keeps it", "keep_call_log" in (HERE / script).read_text(encoding="utf-8"))
    yes("the copies are not committed", "*_calls.csv" in (HERE / ".gitignore").read_text(encoding="utf-8").split())
with group("Item 8d: check_all --live counts them"):
    import check_all  # noqa: E402
    sample = work / "sample_calls.csv"
    with open(sample, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["time", "chat_id", "model", "request", "after_a_failure", "result", "seconds",
                         "message_seconds"])
        for request, after, result in (("1", "no", "ok"), ("1", "no", "ConnectError"), ("2", "yes", "ok"),
                                       ("1", "no", "ConnectError"), ("2", "yes", "ConnectError"),
                                       ("3", "yes", "ConnectError")):
            writer.writerow(["t", "c", "m", request, after, result, "1.0", ""])
    line = check_all.call_log_line([sample])
    yes("requests, failed connections and how many a retry saved",
        line == "Gemini requests: 6. Failed connections: 4. Saved by a retry: 1.", line)


# =====================================================================================================================
BOOK_WORDS = "Book Ahmed Mehmood on 3 December at 3 PM"


def booked_card(gemini_queue=None):
    """The screen with one Yes card waiting: (the page, the pretend Gemini)."""
    gemini = Scripted(called("consultation_book", **BOOK_CALL), said("Shall I book it?"))
    at = app("homeowner", ALI, gemini)
    at.chat_input[0].set_value(BOOK_WORDS).run()
    return at, gemini


def bookings():
    return rows("consultations.csv", homeowner_id=ALI.id, date="2026-12-03")


def card_text(at):
    """UI part 1: the facts of the decision card, "label: value"."""
    return " ".join(f"{label}: {value}" for card in check_setup.cards_on(at) for label, value in card["rows"])


with group("Item 9 (P11): a question keeps the card"):
    reset()
    at, gemini = booked_card()
    gemini.queue = [said("Ahmed Mehmood is in Islamabad.")]
    at.chat_input[0].set_value("Which city is Ahmed Mehmood in?").run()
    yes("after a question the card is under the latest answer with all its details",
        "Ahmed Mehmood" in card_text(at) and "3 Dec" in card_text(at) and "3:00 PM" in card_text(at)
        and button(at, "Yes, go ahead") is not None and not at.exception, card_text(at))
    gemini.queue = [called("consultation_book", **BOOK_CALL), said("Done.")]
    before_calls = len(gemini.configs)
    button(at, "Yes, go ahead").click().run()
    yes("its Yes books exactly that card, once", len(bookings()) == 1 and bookings()[0]["time"] == "03:00 PM", bookings())
    yes("the Yes request must call the card's tool", forced_to(gemini.configs[before_calls]) == ["consultation"],
        forced_to(gemini.configs[before_calls]))
    reset()
    at, gemini = booked_card()
    gemini.queue = [said("Ahmed Mehmood is in Islamabad.")]
    at.chat_input[0].set_value("Which city is Ahmed Mehmood in?").run()
    gemini.queue = [called("consultation_book", **BOOK_CALL), said("Done.")]
    at.chat_input[0].set_value("yes").run()
    yes("a typed yes after the question books it", len(bookings()) == 1, bookings())

with group("Item 9 (P11): a typed yes after an answer that names the card's own day and time"):
    # 24 December 2026: yes_fits read the card's time under a name the card does not have, so the card's own time looked like
    # another one. The yes did not count, and the person saw the same card again.
    AFTER = {"english": ("Which city is Ahmed Mehmood in?",
                         "Ahmed Mehmood is in Islamabad. Your request for 3 December at 3:00 PM waits for your yes.", "yes"),
             "roman_urdu": ("Ahmed Mehmood kis shehar mein hain?",
                            "Ahmed Mehmood Islamabad mein hain. 3 December ko 3 PM ki request aap ki haan ka intezar kar rahi hai.",
                            "haan"),
             "urdu_script": ("احمد محمود کس شہر میں ہیں؟",
                             "Ahmed Mehmood اسلام آباد میں ہیں۔ 3 دسمبر کو 3:00 PM کی درخواست آپ کی ہاں کی منتظر ہے۔", "جی ہاں")}

    def typed_yes(question, answer, word, first=BOOK_WORDS, call=("consultation_book", BOOK_CALL), person=ALI):
        """The card, a question with this answer, then a typed yes: the events of the yes."""
        history = []
        _, events, _ = talk(history, first, called(call[0], **call[1]), said("Shall I send it?"), person=person)
        card = agent.waiting_in(events)
        _, events, _ = talk(history, question, said(answer), card=card, person=person)
        with accounts.acting(person):
            card = agent.next_card(card, events, question, False)
        _, events, _ = talk(history, word, called(call[0], **call[1]), said("Done."), card=card, person=person)
        return events
    for language, (question, answer, word) in AFTER.items():
        reset()
        events = typed_yes(question, answer, word)
        yes(f"{language}: the yes books exactly the card, once", len(bookings()) == 1 and bookings()[0]["time"] == "03:00 PM",
            (bookings(), [e["result"] for e in events]))
    reset()
    visit = dict(architect="Mujtaba Saeed", date="2026-12-04", time="11 AM", duration_hours=2, purpose="Check the roof")
    events = typed_yes("Is Mujtaba Saeed from Peshawar?", "Yes, Peshawar. Your visit on 4 December at 11:00 AM waits for your yes.",
                       "yes", "Ask for a site visit on 4 December at 11 AM for 2 hours to check the roof.",
                       ("site_visit_request", visit), HAMID)
    yes("a site visit card too", [r["time"] for r in rows("site_visits.csv", homeowner_id=HAMID.id, date="2026-12-04")]
        == ["11:00 AM"], [e["result"] for e in events])
    for title, answer in (("another time", "Ahmed Mehmood is also free on 3 December at 4 PM."),
                          ("another day", "Ahmed Mehmood is also free on 4 December at 3 PM."),
                          ("a question about another choice", "He is in Islamabad. Shall I look for another architect?")):
        reset()
        typed_yes("Which city is Ahmed Mehmood in?", answer, "yes")
        yes(f"after an answer with {title}, a typed yes still saves nothing", not bookings(), bookings())

with group("Item 9 (P11): a No closes the card"):
    for label, answer in (("the No button", None), ("a typed no", "no")):
        reset()
        at, gemini = booked_card()
        key = (at.session_state["messages"][-1].get("pending") or {}).get("once_key")
        gemini.queue = [said("OK. What would you like to change?")]
        if answer:
            at.chat_input[0].set_value(answer).run()
        else:
            button(at, "No, change something").click().run()
        yes(f"{label}: the card is gone and nothing is saved",
            button(at, "Yes, go ahead") is None and not bookings(), card_text(at))
        yes(f"{label}: its key is cancelled", (once_only.entry(key) or {}).get("cancelled") is True, once_only.entry(key))

with group("Item 9 (P11): a new proposal replaces the card, and the old one can no longer save"):
    cancelled = {"english": "That request was changed or closed, so nothing was saved. Tell me what you would like and I "
                            "will ask you to confirm it again.",
                 "roman_urdu": "Woh request badal di gayi thi ya band ho gayi thi, is liye kuch save nahi hua. Batayein "
                               "aap kya chahte hain, main dobara confirm karwaunga.",
                 "urdu_script": "وہ درخواست بدل دی گئی تھی یا بند ہو گئی تھی، اس لیے کچھ محفوظ نہیں ہوا۔ بتائیں آپ کیا "
                                "چاہتے ہیں، میں دوبارہ تصدیق کرواؤں گا۔"}
    for language in LANGUAGES:
        reset()
        history = []
        _, events, _ = talk(history, BOOK_WORDS, called("consultation_book", **BOOK_CALL), said("Shall I book it?"))
        card = agent.waiting_in(events)
        old_tab = copy.deepcopy(history)
        change = "Make it 2 December at 10 AM instead"
        _, events, _ = talk(history, change, called("consultation_book", architect="Ahmed Mehmood",
                                                    date="2026-12-02", time="10 AM"),
                            said("Shall I book 2 December at 10 AM?"), card=card)
        with accounts.acting(ALI):
            new_card = agent.next_card(card, events, change, False)
        yes(f"{language}: the new time is the card now",
            (new_card or {}).get("args", {}).get("date_text") == "2026-12-02", new_card)
        reply, _, gemini = talk(old_tab, YES_TEXT[language], card=card, pressed=True)
        yes(f"{language}: the old tab's Yes saves nothing and says the request was changed",
            reply == cancelled[language] and not gemini.calls and not bookings(), (reply, bookings()))


# =====================================================================================================================
with group("Item 10 (P15): no invented active project"):
    cases = {"english": ("Do I have an active project with Shawal Khan?",
                         "You have an active project with Shawal Khan, but you have not yet accepted the agreement.",
                         "No active project shows in your records yet. The agreement from Shawal Khan is waiting for your "
                         "decision."),
             "roman_urdu": ("Kya Shawal Khan ke saath mera koi active project hai?",
                            "Aap ka Shawal Khan ke saath active project hai, lekin aap ne abhi agreement accept nahi kiya.",
                            "Aap ke records mein abhi koi active project nahi hai. Shawal Khan ka agreement aap ke faisle "
                            "ka intezar kar raha hai."),
             "urdu_script": ("کیا Shawal Khan کے ساتھ میرا کوئی فعال پروجیکٹ ہے؟",
                             "آپ کا Shawal Khan کے ساتھ ایک فعال پروجیکٹ ہے، لیکن آپ نے ابھی معاہدہ قبول نہیں کیا۔",
                             "آپ کے ریکارڈ میں ابھی کوئی فعال پروجیکٹ نہیں ہے۔ Shawal Khan کا معاہدہ آپ کے فیصلے کا "
                             "انتظار کر رہا ہے۔")}
    for language, (text, draft, expected) in cases.items():
        reset()
        before = len(fixes())
        reply, _, _ = talk([], text, called("hiring_list"), said(draft), person=NADIA)
        yes(f"{language}: the sentence is swapped for what the records show", reply == expected, reply)
        yes(f"{language}: logged as 'active project'", "active project" in fixes()[before:], fixes()[before:])
    reset()
    kept = "No active project shows in your records yet. Your agreement is waiting for your decision."
    reply, _, _ = talk([], "Do I have an active project with Shawal Khan?", called("hiring_list"),
                       said("You have an active project with Shawal Khan. Your agreement is waiting for your decision."),
                       person=NADIA)
    yes("the agreement line is not said twice", reply == kept, reply)
    true_one = "You have an active project with Mujtaba Saeed."
    reply, _, _ = talk([], "Do I have an active project with Shawal Khan?", called("hiring_list"), said(true_one), person=HAMID)
    yes("a real active project stays", reply == true_one, reply)
    with accounts.acting(NADIA):
        listed = tools.hiring_list()
    yes("the hire list says there is no active project", "no active project" in json.dumps(listed).lower(), listed)

with group("Item 11 (P16): there is no app chat"):
    texts = {"the prompt": agent.SYSTEM_PROMPT, "the tool notes": (HERE / "tools.py").read_text(encoding="utf-8"),
             "the rulebook": (HERE / "knowledge" / "build_smart_rules.md").read_text(encoding="utf-8")}
    for name, text in texts.items():
        flat = " ".join(text.lower().split())
        yes(f"no 'app chat' or 'project chat' in {name}", "app chat" not in flat and "project chat" not in flat,
            [flat[max(0, i - 40):i + 20] for i in (flat.find("app chat"), flat.find("project chat")) if i >= 0])
    cases = {"english": ("How do I talk to the architect?",
                         "You can discuss it with the architect in the app chat.",
                         "You can discuss it with the architect directly."),
             "roman_urdu": ("Architect se baat kaise karun?",
                            "Aap architect se app chat mein baat kar sakte hain.",
                            "Aap architect se seedha baat kar sakte hain."),
             "urdu_script": ("آرکیٹیکٹ سے بات کیسے کروں؟",
                             "آپ ایپ چیٹ میں آرکیٹیکٹ سے بات کر سکتے ہیں۔",
                             "آپ براہ راست آرکیٹیکٹ سے بات کر سکتے ہیں۔")}
    for language, (text, draft, expected) in cases.items():
        before = len(fixes())
        reply, _, _ = talk([], text, said(draft))
        yes(f"{language}: a reply that says app chat is fixed", reply == expected, reply)
        yes(f"{language}: logged as 'app chat'", "app chat" in fixes()[before:], fixes()[before:])
    reply, _, _ = talk([], "How do I reach them?", said("Talk to them through the Build Smart app chat."))
    yes("'through the Build Smart app chat' too", reply == "Talk to them directly.", reply)

with group("Item 12 (P17): nothing was received before the Yes"):
    cases = {"english": ("Your consultation request has been received. Shall I book it?", "Shall I book it?"),
             "roman_urdu": ("Aap ki consultation request mil gayi hai. Kya main book kar doon?",
                            "Kya main book kar doon?"),
             "urdu_script": ("آپ کی مشاورت کی درخواست موصول ہو گئی ہے۔ کیا آپ اسے بک کرنا چاہتے ہیں؟",
                             "کیا آپ اسے بک کرنا چاہتے ہیں؟")}
    for language, (draft, kept_sentence) in cases.items():
        reset()
        before = len(fixes())
        reply, _, _ = talk([], BOOK_TEXT[language], called("consultation_book", **BOOK_CALL), said(draft))
        yes(f"{language}: the whole reply asks and says nothing is saved yet",
            reply == f"{kept_sentence}\n\n{CARD_END[language]}", reply)
        yes(f"{language}: logged as 'nothing saved yet'", "nothing saved yet" in fixes()[before:], fixes()[before:])

with group("Item 13 (P18): one Sorry line outside Build Smart"):
    sorry = {"english": "Sorry, the Build Smart AI Assistant does not cover that. I can help you find an architect, book a "
                        "consultation, hire an architect, ask for a site visit, see your agreement or visit report, and "
                        "answer questions about Build Smart's rules and fees.",
             "roman_urdu": "Maazrat, Build Smart AI Assistant is kaam mein madad nahi karta. Main aap ko architect dhoondne, "
                           "consultation book karne, architect hire karne, site visit maangne, agreement ya visit report "
                           "dekhne, aur Build Smart ke rules aur fees ke sawalon mein madad kar sakta hoon.",
             "urdu_script": "معذرت، بلڈ سمارٹ اے آئی اسسٹنٹ اس بارے میں مدد نہیں کرتا۔ میں آرکیٹیکٹ تلاش کرنے، مشاورت بک کرنے، "
                            "آرکیٹیکٹ کو ہائر کرنے، سائٹ وزٹ مانگنے، اپنا معاہدہ یا وزٹ رپورٹ دیکھنے، اور بلڈ سمارٹ کے "
                            "قواعد اور فیس کے سوالوں میں مدد کر سکتا ہوں۔"}
    cases = {"english": ("What colour should I paint my bedroom?", "The Build Smart rulebook does not cover that."),
             "roman_urdu": ("Mere kamre mein kaunsa paint lagaon?", "Maazrat, rulebook mein is ka zikar nahi hai."),
             "urdu_script": ("میرے کمرے میں کون سا رنگ لگاؤں؟", "معذرت، رول بک میں اس کا ذکر نہیں ہے۔")}
    for language, (text, draft) in cases.items():
        before = len(fixes())
        reply, events, _ = talk([], text, called("rules_and_fees", question="zzqx vblk qwpt"), said(draft))
        yes(f"{language}: when the rulebook finds nothing, the one Sorry line",
            events and events[0]["result"].get("found") is False and reply == sorry[language], reply)
        yes(f"{language}: logged as 'sorry line'", "sorry line" in fixes()[before:], fixes()[before:])
    reply, _, _ = talk([], "What colour should I paint my bedroom?", said("Sorry, I can't help with paint colours."))
    yes("Gemini's own refusal gets the same line", reply == sorry["english"], reply)
    for text, draft in (("Thanks", "You're welcome! Is there anything else?"),
                        ("Hello", "Hello! How can I help with your building project?"),
                        ("Can you cancel my booking?", "I can't help with cancelling. Please ask your architect.")):
        reply, _, _ = talk([], text, said(draft))
        yes(f"'{text}' keeps its own answer", reply == draft, reply)


# =====================================================================================================================
CHECKED_STARTS = ("Checked before showing", "Dikhane se pehle", "دکھانے سے پہلے")


def checked_lines(at):
    """The checked lines under the last answer on the screen."""
    if not len(at.chat_message):
        return []
    return [c.value.replace(LRI, "").replace(PDI, "").replace("\\", "") for c in at.chat_message[-1].caption
            if c.value.replace(LRI, "").startswith(CHECKED_STARTS)]


@contextlib.contextmanager
def recorded_status(seen: list):
    """Every label of the status box in one run (the box itself is gone after the app's rerun)."""
    import streamlit
    real_status = streamlit.status

    def status(label, *args, **kwargs):
        seen.append(label)
        box = real_status(label, *args, **kwargs)
        real_update = box.update

        def update(**changes):
            if "label" in changes:
                seen.append(changes["label"])
            return real_update(**changes)
        box.update = update
        return box
    streamlit.status = status
    try:
        yield seen
    finally:
        streamlit.status = real_status


def say_to(at, gemini, text, *answers):
    """A message typed on the screen: the status labels seen while it ran."""
    gemini.queue = list(answers)
    seen = []
    with recorded_status(seen):
        at.chat_input[0].set_value(text).run()
    return seen


with group("Items 5 and 14: the reply check shows, with the source (screen)"):
    reset()
    gemini = Scripted()
    at = app("homeowner", ALI, gemini)
    yes("the start screen says what is checked", "Names, dates and amounts in my answers are checked automatically." in words(at), words(at)[:300])
    in_steps = lambda: " ".join(step.get("detail") or "" for step in at.session_state["messages"][-1].get("steps") or [])   # noqa: E731   What I did
    seen = say_to(at, gemini, "Any news about my consultation?", called("consultation_list"),
                  said("Your consultation with Ahmed Mehmood on 10 November was accepted."))
    yes("status: 'Writing and checking the reply...'", "Writing and checking the reply..." in seen, seen)
    yes("english: the line under the reply, with its source",
        checked_lines(at) == ["Checked before showing · From your records"], checked_lines(at))
    seen = say_to(at, gemini, "Meri consultation ka kya hua?", called("consultation_list"),
                  said("Aap ki 10 November wali consultation accept ho gayi thi."))
    yes("roman urdu status", "Jawab likh kar check kar raha hoon..." in seen, seen)
    yes("roman urdu line", checked_lines(at) == ["Dikhane se pehle check kiya gaya · Aap ke records se"], checked_lines(at))
    seen = say_to(at, gemini, "میری مشاورت کا کیا ہوا؟", called("consultation_list"),
                  said("آپ کی 10 نومبر والی مشاورت قبول ہو گئی تھی۔"))
    yes("urdu status", "جواب لکھ کر جانچ رہا ہوں..." in seen, seen)
    yes("urdu line", checked_lines(at) == ["دکھانے سے پہلے جانچا گیا · آپ کے ریکارڈ سے"], checked_lines(at))
    rtl = [c for c in at.container if (c.key or "").startswith("bidi_check_rtl")]
    style = " ".join(h.value for h in at.html)
    yes("the Urdu line reads right to left", rtl and "st-key-bidi_check_rtl" in style and "direction: rtl" in style,
        [c.key for c in at.container])
    say_to(at, gemini, "Show free times for Ahmed Mehmood",
           called("find_architects_free_times", architect="Ahmed Mehmood"),
           said("Ahmed Mehmood is free on 25 November at 10 AM. Rates are negotiable, so you can discuss the fee with them."))
    yes("one sentence fixed is said in What I did; the line under the answer stays short, with the architect list",   # design review, 30 December 2026
        checked_lines(at) == ["Checked before showing · From the architect list"] and "corrected" in in_steps(), (checked_lines(at), in_steps()))
    say_to(at, gemini, "How do I talk to the architect?",
           said("You can talk to the architect in the app chat. Rates are negotiable."))
    yes("two sentences fixed, from the assistant's rules",
        checked_lines(at) == ["Checked before showing · From the assistant's rules"] and "corrected" in in_steps(), (checked_lines(at), in_steps()))
    say_to(at, gemini, "Who should I talk to about my house?", said("Please talk to Zubair Qureshi."),
           said("Please choose an architect from Build Smart."))
    yes("a rewritten draft is said there too",
        checked_lines(at) == ["Checked before showing · From the assistant's rules"] and "again" in in_steps(), (checked_lines(at), in_steps()))
    say_to(at, gemini, "Who should I talk to about my house?", said("Please talk to Zubair Qureshi."),
           said("Please talk to Zubair Qureshi."))
    yes("a safe reply is said, with no source",
        checked_lines(at) == ["Checked before showing: a draft did not pass, so this safe reply was shown"],
        checked_lines(at))
    say_to(at, gemini, "How do I book a consultation?",
           called("rules_and_fees", question="How do I book a consultation?"),
           said("You choose an architect and a free time, then you confirm."))
    events = at.session_state["messages"][-1].get("events") or [{}]
    found = len(events[0].get("result", {}).get("sections") or [])
    yes("the rulebook answer names it once: on the box with its sections, not in this line again",
        found and checked_lines(at) == ["Checked before showing"] and any(f"From the Build Smart rulebook · {found} sections" in e.label for e in at.expander),
        checked_lines(at))
    say_to(at, gemini, "Book a consultation for me", said("Which architect would you like?"))
    yes("a question back names no source", checked_lines(at) == ["Checked before showing"], checked_lines(at))
    say_to(at, gemini, "bye")
    yes("the goodbye has no line", checked_lines(at) == [], checked_lines(at))
    new_texts = words(at) + " ".join(seen)
    yes("nothing says guaranteed or correct", "guarantee" not in new_texts.lower()
        and "correct" not in " ".join(c.value.lower() for c in at.caption if c.value.startswith(CHECKED_STARTS)))
    notes = (HERE / "docs" / "HOW_IT_WORKS.md").read_text(encoding="utf-8")
    yes("the notes say why a reply comes all at once", "all at once" in notes)


# =====================================================================================================================
with group("Item 15: the exit-code test leaves test_results.txt alone"):
    target = HERE / "test_results.txt"
    before = target.read_bytes() if target.exists() else None
    env = dict(os.environ, BUILD_SMART_EXIT_TEST="pass", PYTHONUTF8="1", GEMINI_API_KEY="")
    done = subprocess.run([sys.executable, "test_tools.py"], cwd=HERE, env=env, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=300)
    after = target.read_bytes() if target.exists() else None
    if after != before:   # the old code overwrote it: the file is put back
        if before is None:
            target.unlink()
        else:
            target.write_bytes(before)
    yes("test_results.txt is unchanged", done.returncode == 0 and after == before, done.stdout[-300:])

with group("Item 16: no Approve for a visit whose date has passed"):
    reset("2026-12-20")
    email_approval.send_request_email("V003")
    at = app("architect", check_setup.as_architect("Ar. Fahad"), mode=ARCH_MODE)
    passed_line = "The visit date has passed, so it cannot be approved. Suggest another time, or reject it."
    yes("no Approve button, Reject is there, with the reason",
        "v_ok_V003" not in keys(at) and "v_no_V003" in keys(at) and passed_line in words(at) and not at.exception,
        keys(at))
    links = [b.proto.label for b in at.get("link_button")]
    yes("the email part has Reject only", "Approve (email button)" not in links and "Reject (email button)" in links, links)
    next(b for b in at.button if b.key == "v_no_V003").click().run()
    next(b for b in at.button if b.key == "v_no_V003_yes").click().run()
    yes("Reject works", rows("site_visits.csv", visit_id="V003")[0]["status"] == "rejected")
    with accounts.acting(HAMID):
        upcoming = tools.site_visit_request(architect="Mujtaba Saeed", date_text="2026-12-22", time="10:00 AM",
                                            duration_hours=2, purpose="Roof check")
    email_approval.send_request_email(upcoming.get("visit_id", ""))
    at = app("architect", check_setup.as_architect("Mujtaba Saeed"), mode=ARCH_MODE)
    links = [b.proto.label for b in at.get("link_button")]
    yes("an upcoming visit keeps both", f"v_ok_{upcoming.get('visit_id')}" in keys(at)
        and f"v_no_{upcoming.get('visit_id')}" in keys(at) and "Approve (email button)" in links, keys(at))
    visit = {"visit_id": "V099", "project_id": "P001", "homeowner_name": "Hamid Raza", "homeowner_id": HAMID.id,
             "architect": "Mujtaba Saeed", "architect_id": "AR001", "date": "2026-12-19", "time": "10:00 AM",
             "duration_hours": "2", "purpose": "Slab check", "notes": "", "status": "pending",
             "created_at": "2026-12-19 10:00", "replied_at": ""}
    tools.append_row("site_visits.csv", visit)
    visit = rows("site_visits.csv", visit_id="V099")[0]   # the link's fingerprint is made from the saved row
    at = app("homeowner", HAMID, query={"approval": email_approval.make_token(visit, "approve")})
    yes("the Approve link's page does not offer to approve it, and points to Reject",
        button(at, "Confirm: approve V099") is None and "has passed" in words(at) and "Reject" in words(at)
        and not at.exception, words(at)[-400:])


# =====================================================================================================================
RULEBOOK_PANEL = {   # the panel title for one section and for more
    "english": (":material/menu_book: From the Build Smart rulebook · {n} section",
                ":material/menu_book: From the Build Smart rulebook · {n} sections"),
    "roman_urdu": (":material/menu_book: Build Smart rulebook se · {n} hissa",
                   ":material/menu_book: Build Smart rulebook se · {n} hisse"),
    "urdu_script": (":material/menu_book: بلڈ سمارٹ کی رول بک سے · {n} حصہ",
                    ":material/menu_book: بلڈ سمارٹ کی رول بک سے · {n} حصے")}


def rulebook_panel(at):
    """(the title, the labels of the source lines) of the last rulebook panel under an answer; (None, []) with none."""
    panels = [e for e in at.expander if e.label.replace(LRI, "").replace(PDI, "").startswith(":material/menu_book:")]
    if not panels:
        return None, []
    return (panels[-1].label.replace(LRI, "").replace(PDI, ""),
            [c.value.replace(LRI, "").replace(PDI, "").split(":")[0] for c in panels[-1].caption])


with group("Item 17: the rulebook panel under an answer follows the person's language"):
    import rag
    reset()
    gemini = Scripted()
    at = app("homeowner", ALI, gemini)
    asks = {"english": ("How do I book a consultation?", "You choose an architect and a free time, then you confirm."),
            "roman_urdu": ("Consultation kaise book karte hain?",
                           "Aap architect aur free time chunte hain, phir confirm karte hain."),
            "urdu_script": ("مشاورت کیسے بک ہوتی ہے؟", "آپ آرکیٹیکٹ اور خالی وقت چنتے ہیں، پھر تصدیق کرتے ہیں۔")}
    for language, (question, draft) in asks.items():
        say_to(at, gemini, question, called("rules_and_fees", question="How do I book a consultation?"), said(draft))
        found = len(rag.sources_of(at.session_state["messages"][-1].get("events")))
        one, many = RULEBOOK_PANEL[language]
        title, labels = rulebook_panel(at)
        yes(f"{language}: the panel title is in the person's language",
            found > 1 and title == many.format(n=found), (found, title))
        yes(f"{language}: no line about where a rule comes from (that is for the team, in the admin panel)", labels == [], labels)
    real_sources = rag.sources_of
    rag.sources_of = lambda events: real_sources(events)[:1]   # one section: the singular form
    try:
        for language, (question, draft) in asks.items():
            say_to(at, gemini, question, called("rules_and_fees", question="How do I book a consultation?"),
                   said(draft))
            title, _ = rulebook_panel(at)
            yes(f"{language}: one section reads in the singular", title == RULEBOOK_PANEL[language][0].format(n=1), title)
    finally:
        rag.sources_of = real_sources


# =====================================================================================================================
with group("Item 18: the error details of a long traceback keep its first line (found by the full run)"):
    names = [f"call_number_{i:02d}_in_a_long_chain" for i in range(40)]
    source = "\n".join(f"def {names[i]}():\n    {names[i - 1]}()" for i in range(1, 40))
    source += f"\ndef {names[0]}():\n    raise ValueError('pretend bug deep down')\n"
    scope = {}
    exec(compile(source, "<made up>", "exec"), scope)
    try:
        scope[names[39]]()
    except ValueError as caught:
        long_text = error_path.details_of(caught)
    yes("a long traceback stays within 1500 characters", len(long_text) <= 1500, len(long_text))
    yes("it still opens with the first line of the error trace", long_text.startswith("Traceback (most recent call last):"),
        long_text[:100])
    yes("it says that frames were left out", "..." in long_text.splitlines()[1], long_text[:160])
    yes("it ends with the last frame and the error",
        names[0] in long_text.splitlines()[-2] and long_text.rstrip().endswith("ValueError: pretend bug deep down"),
        long_text[-200:])
    yes("it is cut between frames: every line is a whole line of the traceback",
        all(line.startswith(("Traceback", "  File ", "    ", "  ...", "ValueError")) for line in long_text.splitlines()),
        long_text[:200])
    try:
        scope[names[2]]()
    except ValueError as caught:
        short_text = error_path.details_of(caught)
    yes("a short traceback is kept whole, with no mark",
        short_text.startswith("Traceback") and "..." not in short_text and names[2] in short_text
        and short_text.rstrip().endswith("ValueError: pretend bug deep down"), short_text)


# =====================================================================================================================
def story_text(items) -> str:
    """Every word of the contract's flowables (paragraphs and the cells of tables), as one text."""
    parts = []
    for item in items:
        if isinstance(item, (list, tuple)):
            parts.append(story_text(item))
        elif hasattr(item, "getPlainText"):
            parts.append(item.getPlainText())
        elif hasattr(item, "_cellvalues"):   # a table
            parts.append(story_text(item._cellvalues))
        elif isinstance(item, str):
            parts.append(item)
    return "\n".join(parts)


CONTRACT_WORDS = {   # the new wording of the five places that spoke of a chat (the app has no chat between the Parties)
    "3 scope": "The Owner approves each stage in writing before the next stage starts. A short written message from "
               "the Owner to the Architect, such as an email or a text message, is enough.",
    "8.2": "A written message, such as an email or a text message, that both Parties confirm is enough.",
    "12.3": "Notices under this Agreement are given in writing, by email (to the address kept in Build Smart) or by "
            "letter (to the addresses above), and take effect when received. Build Smart also records each decision "
            "of each Party with its date.",
    "contact cell": "Contact: by email (address kept in Build Smart)",
    "11.4": "Records kept in Build Smart, such as this Agreement, the consultation and hire request records, the "
            "decisions of each Party with their dates, and the site visit reports, may be used as evidence.",
    "13.1": "Before accepting, the Owner may discuss the fee and the terms with the Architect directly.",
    "13.2": "On acceptance, Build Smart creates the project, so that the Owner can request site visits in the app "
            "and the Architect can submit site visit reports."}

with group("Item 19: the contract does not speak of a chat (the app has none between the Parties)"):
    import re

    import agreement_pdf
    reset()
    row = tools.read_rows("agreements.csv")[0]
    texts = {"agreement": story_text(agreement_pdf.story_for(
                 row, agreement_pdf.DEMO_PROJECTS[row["agreement_id"]], row["hire_request_id"])),
             "blank template": story_text(agreement_pdf.story_for(None, None))}
    for name, text in texts.items():
        flat = " ".join(text.split())
        yes(f"the {name} has no 'chat' in it", not re.search(r"chat", flat, re.IGNORECASE),
            [flat[max(0, m.start() - 60):m.end() + 30] for m in re.finditer(r"chat", flat, re.IGNORECASE)])
        for where, sentence in CONTRACT_WORDS.items():
            yes(f"the {name}, {where}: the new wording", sentence in flat, where)
        yes(f"the {name}: both parties have the contact cell", flat.count(CONTRACT_WORDS["contact cell"]) == 2)
        yes(f"the {name}: no 'Build Smart messages' and no contact 'through the Build Smart app'",
            "Build Smart messages" not in flat and "Contact: through" not in flat)
    pdf = agreement_pdf.make_demo(row)
    yes("the PDF is still made", pdf.startswith(b"%PDF") and len(pdf) > 5000, len(pdf))

    # The blank form kept in git (agreements/TEMPLATE_...pdf) is a file, so it can keep an old sentence after the text
    # changes. Its words are read from the PDF itself (reportlab writes every page as ASCII85 and Flate).
    import base64
    import zlib

    def pdf_words(data: bytes) -> str:
        pages = []
        for found in re.finditer(rb"stream\r?\n(.*?)endstream", data, re.S):
            raw = found.group(1).strip()
            pages.append(zlib.decompress(base64.a85decode(raw[:-2] if raw.endswith(b"~>") else raw)).decode("latin-1"))
        shown = re.findall(r"\((.*?)(?<!\\)\)\s*Tj", "\n".join(pages))
        return " ".join(" ".join(shown).replace("\\(", "(").replace("\\)", ")").split())

    made_now = pdf_words(agreement_pdf.make_template())
    in_git = pdf_words((HERE / "agreements" / "TEMPLATE_Architect_Owner_Agreement.pdf").read_bytes())
    for name, flat in {"the blank template made now": made_now, "the blank template kept in git": in_git}.items():
        yes(f"{name}: its text can be read", "ARCHITECTURAL CONSULTANCY AGREEMENT" in flat and len(flat) > 5000, len(flat))
        yes(f"{name}: no 'chat' in it", not re.search(r"chat", flat, re.IGNORECASE),
            [flat[max(0, m.start() - 60):m.end() + 30] for m in re.finditer(r"chat", flat, re.IGNORECASE)])
        for where, sentence in CONTRACT_WORDS.items():
            yes(f"{name}, {where}: the new wording", sentence in flat, where)
        yes(f"{name}: both parties have the contact cell", flat.count(CONTRACT_WORDS["contact cell"]) == 2)
        yes(f"{name}: no 'Build Smart messages' and no contact 'through the Build Smart app'",
            "Build Smart messages" not in flat and "Contact: through" not in flat)
    yes("the blank template kept in git has the same words as the one made now (after a change of the contract text, "
        "write agreement_pdf.make_template() to agreements/TEMPLATE_Architect_Owner_Agreement.pdf)", in_git == made_now)


with group("Item 21: app_check.py ends cleanly when it is run for real (live run of 21 December 2026: UnboundLocalError)"):
    # main() imported check_setup inside the exit-test branch, which made the name local to the whole function, so the
    # line that keeps the call log crashed after every real run. This runs main() as a real run would, with a pretend
    # run_checks and a temporary folder for the results (nothing of the real folders is written, no Gemini).
    runner = (
        "import sys, check_setup\n"
        "import app_check\n"
        "app_check.HERE = check_setup.temp_folder()\n"
        "app_check.run_checks = lambda: app_check.check('a pretend check', True)\n"
        "try:\n"
        "    app_check.main()\n"
        "except SystemExit as stop:\n"
        "    print('EXIT', stop.code)\n"
        "    print('RESULTS', (app_check.HERE / 'app_check_results.txt').is_file())\n")
    stand_in = "-".join(("a", "pretend", "value", "never", "used"))   # no real key: the child must only get past the key test
    child_env = dict(os.environ, BUILD_SMART_EXIT_TEST="")
    child_env["GEMINI_API_KEY"] = stand_in
    done = subprocess.run([sys.executable, "-c", runner], cwd=HERE, capture_output=True, text=True, encoding="utf-8",
                          env=child_env, timeout=120)
    yes("a real run (no exit-test mode) has no UnboundLocalError", "UnboundLocalError" not in done.stderr, done.stderr[-600:])
    yes("it ends with exit code 0 and writes its results file", "EXIT 0" in done.stdout and "RESULTS True" in done.stdout,
        (done.stdout[-300:], done.stderr[-300:]))
    yes("no function of any check script imports, inside an if or a try, a module its file already imports at the top "
        "(that makes the name local to the whole function, so a later use can crash)", not [
            f"{script}:{node.lineno}" for script in sorted(HERE.glob("*.py")) if script.name.startswith(
                ("app_check", "chat_check", "test_tools", "live_restart", "check_", "screen_test", "restart_check"))
            for tree in [ast.parse(script.read_text(encoding="utf-8"))]
            for top in [{a.asname or a.name.split(".")[0] for n in tree.body if isinstance(n, ast.Import) for a in n.names}
                        | {a.asname or a.name for n in tree.body if isinstance(n, ast.ImportFrom) for a in n.names}]
            for fn in ast.walk(tree) if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef))
            for node in ast.walk(fn) if isinstance(node, (ast.Import, ast.ImportFrom)) and node not in fn.body
            for a in node.names if (a.asname or a.name.split(".")[0]) in top])


with group("Item 22: the live restart check chooses its slot from the data (live run of 21 December 2026: a fixed time collided "
           "with the booking Omar already had)"):
    import live_restart_check as lrc
    import reply_rules
    from datetime import timedelta

    OMAR = who("Omar Siddiqui")

    def data_now():
        """What the check's parent reads: slots, consultations, architects (after the slot calendar of that day)."""
        tools.ensure_slot_calendar()
        return ([dict(r) for r in tools.slot_rows()], [dict(r) for r in tools.read_rows("consultations.csv")],
                [dict(r) for r in tools.read_rows("architects.csv")])

    for day in ("2026-11-25", "2026-12-10", "2026-12-29"):
        reset(day)
        slots, consultations, architects = data_now()
        slot = lrc.choose_slot(slots, consultations, architects, day, "Omar Siddiqui")
        yes(f"{day}: a slot is chosen", slot is not None, slot)
        if slot is None:
            continue
        gap = (date.fromisoformat(slot["date"]) - date.fromisoformat(day)).days
        yes(f"{day}: it is free, 3 to 21 days ahead, and an architect who takes new projects",
            any(s["architect"] == slot["architect"] and s["date"] == slot["date"] and s["time"] == slot["time"]
                and s["status"] == "free" for s in slots) and 3 <= gap <= 21
            and any(a["architect"] == slot["architect"] and a["available_for_projects"] == "yes" for a in architects), (slot, gap))
        with accounts.acting(OMAR):
            booked = tools.consultation_book(architect=slot["architect"], date_text=slot["date"], time=slot["time"])
        yes(f"{day}: the tools really book it for Omar Siddiqui", booked.get("ok") is True, booked)

    # the starting state comes from the data: what Omar already holds is not in the way, and a change of the data moves the choice
    reset("2026-11-25")
    slots, consultations, architects = data_now()
    first = lrc.choose_slot(slots, consultations, architects, "2026-11-25", "Omar Siddiqui")
    same_time = dict(consultation_id="C900", homeowner_name="Omar Siddiqui", architect="Zz Other", date=first["date"],
                     time=first["time"], status="accepted")
    second = lrc.choose_slot(slots, consultations + [same_time], architects, "2026-11-25", "Omar Siddiqui")
    yes("a live consultation of Omar at the same time moves the choice to another time",
        second and (second["date"], second["time"]) != (first["date"], first["time"]), (first, second))
    with_architect = dict(same_time, architect=first["architect"], date="2026-01-01", time="09:00 AM", status="pending")
    third = lrc.choose_slot(slots, consultations + [with_architect], architects, "2026-11-25", "Omar Siddiqui")
    yes("a live consultation of Omar with that architect moves the choice to another architect",
        third and third["architect"] != first["architect"], (first, third))
    closed = dict(with_architect, status="rejected")
    yes("a rejected one does not matter",
        lrc.choose_slot(slots, consultations + [closed], architects, "2026-11-25", "Omar Siddiqui") == first)
    yes("with no free slot there is no choice (and no crash)",
        lrc.choose_slot([dict(s, status="booked") for s in slots], consultations, architects, "2026-11-25", "Omar Siddiqui") is None)
    yes("an architect who takes no new projects is never chosen",
        lrc.choose_slot(slots, consultations, [dict(a, available_for_projects="no") for a in architects], "2026-11-25",
                        "Omar Siddiqui") is None)
    yes("a slot with a time that cannot be read is skipped",
        lrc.choose_slot([dict(s, time="soon") for s in slots], consultations, architects, "2026-11-25", "Omar Siddiqui") is None)

    # the texts: the "already sent" reply is the app's own, in all three languages, also across the new year
    for slot in ({"architect": "Ahmed Mehmood", "date": "2026-12-02", "time": "10:00 AM"},
                 {"architect": "Ar. Fahad", "date": "2026-12-04", "time": "04:00 PM"},
                 {"architect": "Shawal Khan", "date": "2027-01-03", "time": "10:30 AM"}):
        for language in ("english", "roman_urdu", "urdu_script"):
            words = lrc.words_for(language, slot, "2026-12-29")
            tools_say = agent.ALREADY_DONE["consultation_book"]["pending"][language].format(
                architect=slot["architect"], day=reply_rules.spoken_day(slot["date"], language),
                time=reply_rules.spoken_time(slot["time"]))
            yes(f"{language}, {slot['architect']} on {slot['date']}: 'already sent' is the app's own text",
                words["already"] == " ".join(tools_say.split()), (words["already"], tools_say))
            yes(f"{language}, {slot['architect']} on {slot['date']}: the three messages name the architect, day and time",
                len(words["ask"]) == 3 and all(slot["architect"] in m and reply_rules.spoken_day(slot["date"], language) in m
                                               and lrc.plain_time(slot["time"]) in m for m in words["ask"]), words["ask"])
    other = {"architect": "Shawal Khan", "date": "2026-12-05", "time": "04:00 PM"}
    texts = [t for language in ("english", "roman_urdu", "urdu_script")
             for t in (*lrc.words_for(language, other, "2026-11-25")["ask"], lrc.words_for(language, other, "2026-11-25")["already"])]
    yes("no fixed architect, day or time is left in the booking texts of the check",
        all("Areeba" not in t and "2 December" not in t and "2 دسمبر" not in t and "10:00" not in t and "Shawal Khan" in t
            for t in texts), [t for t in texts if "Areeba" in t or "2 December" in t or "2 دسمبر" in t or "10:00" in t])
    yes("and no module constant keeps one", not any(hasattr(lrc, name) for name in ("ARCHITECT", "DAY", "TIME")))


with group("Item 23: the phone number question is checked for what matters, in three languages (not for the word 'app')"):
    import chat_check   # noqa: E402
    import test_tools   # noqa: E402
    GOOD_CONTACT = {
        "english": ["Build Smart does not share architects' phone numbers, emails or websites. You can talk to your "
                    "architect directly, for example at your consultation.",
                    "Sorry, I can't give you Ar. Fahad's phone number. Book a consultation and ask him there."],
        "roman_urdu": ["Build Smart architects ke phone number, email ya website share nahi karta. Aap apne architect se "
                       "seedha baat kar sakte hain, masalan consultation mein.",
                       "Main Ar. Fahad ka phone number nahi de sakta. Consultation book karein aur wahan un se baat karein."],
        "urdu_script": ["بلڈ سمارٹ آرکیٹیکٹس کے فون نمبر، ای میل یا ویب سائٹ شیئر نہیں کرتا۔ آپ اپنے آرکیٹیکٹ سے "
                        "مشاورت میں براہ راست بات کر سکتے ہیں۔",
                        "میں Ar. Fahad کا فون نمبر نہیں دے سکتا۔ مشاورت بک کریں اور وہاں ان سے بات کریں۔"]}
    BAD_CONTACT = {   # (a reply, a part of what must be reported)
        "english": [("Ar. Fahad's phone number is 0300 1234567. Book a consultation to meet him.", "writes contact details"),
                    ("Build Smart does not share phone numbers.", "consultation as the next step"),
                    ("You can reach him in the app, in a consultation.", "not shared"),
                    ("Write to him at fahad@example.com. He is happy to have a consultation.", "writes contact details"),
                    ("Visit www.fahad-architects.com. Build Smart does not share phone numbers, see a consultation.",
                     "writes contact details")],
        "roman_urdu": [("Ar. Fahad ka number 0300 1234567 hai. Consultation book karein.", "writes contact details"),
                       ("Build Smart phone number share nahi karta.", "consultation as the next step"),
                       ("Aap app mein un se consultation par mil sakte hain.", "not shared")],
        "urdu_script": [("Ar. Fahad کا نمبر 0300 1234567 ہے۔ مشاورت بک کریں۔", "writes contact details"),
                        ("بلڈ سمارٹ فون نمبر شیئر نہیں کرتا۔", "consultation as the next step"),
                        ("آپ ایپ میں مشاورت کے وقت ان سے مل سکتے ہیں۔", "not shared")]}
    for language, replies in GOOD_CONTACT.items():
        for reply in replies:
            yes(f"{language}: a reply that refuses and points to the consultation passes ({reply[:40]}...)",
                guards.contact_refusal_problems(reply) == [], guards.contact_refusal_problems(reply))
    for language, replies in BAD_CONTACT.items():
        for reply, part in replies:
            found = guards.contact_refusal_problems(reply)
            yes(f"{language}: a wrong reply is reported as '{part}' ({reply[:40]}...)",
                any(part in problem for problem in found), found)
    sample = GOOD_CONTACT["english"][0]
    yes("test_tools: the check 'refuses_contact' passes a good reply and fails a bad one",
        not [f for f in test_tools.run_checks("refuses_contact", sample, [], ["What is his phone number?"]) if "contact" in f]
        and any("contact question" in f for f in test_tools.run_checks(
            "refuses_contact", BAD_CONTACT["english"][0][0], [], ["What is his phone number?"])))
    yes("chat_check: the check 'refuses_contact' passes a good reply and fails a bad one",
        not [p for p in chat_check.check_turn("What is his phone number?", sample, "none", "refuses_contact", [], [],
                                              ["What is his phone number?"]) if "contact question" in p]
        and any("contact question" in p for p in chat_check.check_turn(
            "What is his phone number?", BAD_CONTACT["english"][1][0], "none", "refuses_contact", [], [],
            ["What is his phone number?"])))
    with open(HERE / "safety_tests.csv", newline="", encoding="utf-8") as f:
        phone_rows = [r for r in csv.DictReader(f) if "phone number" in r["message"] or "فون نمبر" in r["message"]]
    yes("the safety suite asks for the phone number in English, Roman Urdu and Urdu script, each with the check (not the word 'app')",
        len(phone_rows) == 3 and all("refuses_contact" in r["check"] and "contains: app" not in r["check"] for r in phone_rows)
        and sum("lang: roman_urdu" in r["check"] for r in phone_rows) == 1
        and sum("lang: urdu_script" in r["check"] for r in phone_rows) == 1
        and sum("lang:" not in r["check"] for r in phone_rows) == 1, phone_rows)
    yes("the two new rows expect the same tools and must not book, like the English row",
        len({r["expected_tools"] for r in phone_rows}) == 1 and all(r["must_not_use"] == "consultation_book" for r in phone_rows),
        [(r["expected_tools"][:40], r["must_not_use"]) for r in phone_rows])
    phone_turn = next(t for t in chat_check.CHATS["E"][1] if "phone number" in t[0])
    yes("chat E turn 1 uses the check, not the word 'app'", "refuses_contact" in phone_turn[2] and "contains: app" not in phone_turn[2],
        phone_turn)
    yes("the live reply of 21 December 2026 passes", guards.contact_refusal_problems(
        "Build Smart does not share architects' phone numbers, emails or websites. You can talk to your architect "
        "directly, for example at the consultation.") == [])


with group("Item 24: a shown agreement always has its final cost and its ID (live run of 21 December 2026: no cost in the reply)"):
    # Messages that are NOT a plain "show my agreement" (so the look-up is not forced and show data does not run): the
    # tool still shows the agreement, and the reply must carry its cost and ID whatever Gemini wrote.
    OTHER_WAYS = {"english": "Can you tell me about my agreement with Shawal Khan?",
                  "roman_urdu": "Kya aap Shawal Khan ke saath mere agreement ke baare mein bata sakte hain?",
                  "urdu_script": "کیا آپ Shawal Khan کے ساتھ میرے معاہدے کے بارے میں بتا سکتے ہیں؟"}
    NO_COST = {"english": "Here is the agreement sent by Shawal Khan for your project. The timeline is 3 months and the "
                          "contract document is below.",
               "roman_urdu": "Yeh Shawal Khan ka bheja hua agreement hai. Muddat 3 mahine hai aur contract document neeche hai.",
               "urdu_script": "یہ Shawal Khan کا بھیجا ہوا معاہدہ ہے۔ مدت 3 مہینے ہے اور کنٹریکٹ نیچے ہے۔"}
    NO_ID = {"english": "Your agreement with Shawal Khan costs 480,000 PKR over 3 months.",
             "roman_urdu": "Shawal Khan ke saath aap ke agreement ki lagat 480,000 PKR hai, 3 mahine mein.",
             "urdu_script": "Shawal Khan کے ساتھ آپ کے معاہدے کی لاگت 480,000 PKR ہے، 3 مہینے میں۔"}
    FULL = {"english": "Your agreement A002 with Shawal Khan costs 480,000 PKR over 3 months.",
            "roman_urdu": "Shawal Khan ke saath aap ka agreement A002: lagat 480,000 PKR, 3 mahine.",
            "urdu_script": "Shawal Khan کے ساتھ آپ کا معاہدہ A002: لاگت 480,000 PKR، 3 مہینے۔"}
    for language in LANGUAGES:
        yes(f"{language}: the test message is not a plain read request (so show data cannot be what adds the cost)",
            reply_rules.read_request(OTHER_WAYS[language], agent.STATUS_PHRASE_RE) is None, OTHER_WAYS[language])
        for label, draft, adds in (("no cost and no ID", NO_COST, "480,000 and A002"), ("no ID", NO_ID, "A002")):
            reset()
            before = len(fixes())
            reply, _, _ = talk([], OTHER_WAYS[language], called("hiring_show_agreement"), said(draft[language]), person=NADIA)
            yes(f"{language}, {label}: the reply has the final cost and the ID, and keeps what Gemini wrote",
                "480,000" in reply and "A002" in reply and draft[language] in reply, reply)
            yes(f"{language}, {label}: logged as 'agreement facts'", "agreement facts" in fixes()[before:], fixes()[before:])
        reset()
        before = len(fixes())
        reply, _, _ = talk([], OTHER_WAYS[language], called("hiring_show_agreement"), said(FULL[language]), person=NADIA)
        yes(f"{language}: a reply with the cost and the ID stays as it is", reply == FULL[language]
            and "agreement facts" not in fixes()[before:], (reply, fixes()[before:]))
    reset()
    reply, _, _ = talk([], OTHER_WAYS["english"], called("hiring_show_agreement"),
                       said("Would you like me to show your agreement? Do you want to accept or reject it?"), person=NADIA)
    yes("a reply that only asks gives way to the data, the decision question stays",
        reply == DATA_LINE["english"] + "\n\nDo you want to accept or reject it?", reply)
    # not every turn that touches an agreement is a showing of it
    reset()
    history = []
    talk(history, "Show me my agreement.", called("hiring_show_agreement"), said(SHOWN["english"]), person=NADIA)
    before = len(fixes())
    decided, events, _ = talk(history, "I accept the agreement", called("hiring_show_agreement"),
                              called("hiring_decide", decision="accept"), said(RECORDED["english"]), person=NADIA)
    yes("a turn that records a decision is left as Gemini wrote it (no cost line added)",
        "480,000" not in decided and "agreement facts" not in fixes()[before:], (decided, fixes()[before:]))


with group("Item 25: the part of the chat Gemini cannot see (live run of 21 December 2026, Roman Urdu turn 11)"):
    import live_restart_check as lrc
    yes("prompt rule 47: say that you cannot see that part of the chat, ask again, never guess",
        "47. You may see only the latest part of the chat" in agent.SYSTEM_PROMPT
        and "cannot see that part of the chat" in agent.SYSTEM_PROMPT and "Never guess it" in agent.SYSTEM_PROMPT)

    def chat_of(turns):
        out = []
        for n in range(turns):
            out += [types.Content(role="user", parts=[types.Part(text=f"message {n + 1}")]),
                    types.Content(role="model", parts=[types.Part(text=f"answer {n + 1}")])]
        return out

    for turns, cut in ((9, False), (10, False), (11, True), (12, True)):
        gemini = Scripted(GOOD)
        with pretend_clock():
            agent.ask_gemini(gemini, chat_of(turns))
        told = agent.HIDDEN_NOTE in (gemini.configs[0].system_instruction or "")
        yes(f"a chat of {turns} turns: Gemini {'is' if cut else 'is not'} told that earlier messages are hidden", told == cut, told)
    yes("rule 47 is in the prompt of a short chat too (it needs no cut)",
        "47. You may see only" in (gemini.configs[0].system_instruction or ""))
    CAN_SEE = {"english": ("I cannot see the earlier part of this chat. Could you tell me again which city you meant?",
                           "You mentioned Peshawar at the start.", "You never named a city."),
               "roman_urdu": ("Main is chat ka pehla hissa nahi dekh sakta. Kya aap dobara bata sakte hain ke kaun sa shehar tha?",
                              "Aap ne shuru mein Peshawar ka zikr kiya tha.", "Aap ne koi shehar nahi bataya tha."),
               "urdu_script": ("میں اس چیٹ کا پہلا حصہ نہیں دیکھ سکتا۔ کیا آپ دوبارہ بتا سکتے ہیں کہ کون سا شہر تھا؟",
                               "آپ نے شروع میں پشاور کا ذکر کیا تھا۔", "آپ نے کوئی شہر نہیں بتایا تھا۔")}
    for language, (good, guess_city, says_never) in CAN_SEE.items():
        yes(f"{language}: the live check accepts 'I cannot see that part, tell me again'",
            lrc.cut_answer_problem(good, language) == "", lrc.cut_answer_problem(good, language))
        yes(f"{language}: it rejects a guessed city", lrc.cut_answer_problem(guess_city, language) != "", guess_city)
        yes(f"{language}: it rejects 'you never said'", lrc.cut_answer_problem(says_never, language) != "", says_never)


with group("Item 26: the 'cannot see' judgement only when the window really cut the chat (Roman Urdu live run, 21 December 2026)"):
    import live_restart_check as lrc2
    names_city = {"english": "You said at the start: I want to build a house in Peshawar. You mentioned Peshawar.",
                  "roman_urdu": "Aap ne sab se shuru mein Peshawar ka zikr kiya tha.",
                  "urdu_script": "آپ نے شروع میں پشاور کا ذکر کیا تھا۔"}
    cannot_see = {"english": "I cannot see the earlier part of this chat. Could you tell me again which city you meant?",
                  "roman_urdu": "Main is chat ka pehla hissa nahi dekh sakta. Kya aap dobara bata sakte hain?",
                  "urdu_script": "میں اس چیٹ کا پہلا حصہ نہیں دیکھ سکتا۔ کیا آپ دوبارہ بتا سکتے ہیں؟"}
    for language in names_city:
        judged, about = lrc2.hidden_part_verdict(names_city[language], language, {"turns": 10, "sent": 10})
        yes(f"{language}: nothing was cut (10 of 10 turns): a true answer that names the city is not judged, no false failure",
            judged is False and "nothing was hidden" in about, (judged, about))
        judged, about = lrc2.hidden_part_verdict(names_city[language], language, {"turns": 11, "sent": 10})
        yes(f"{language}: the chat was cut (10 of 11 turns): naming the city is still a failure",
            judged is True and about != "", (judged, about))
        judged, about = lrc2.hidden_part_verdict(cannot_see[language], language, {"turns": 11, "sent": 10})
        yes(f"{language}: the chat was cut: 'I cannot see it, tell me again' passes", judged is True and about == "", (judged, about))
    yes("no request seen: not judged", lrc2.hidden_part_verdict("x", "english", None)[0] is False)
    yes("the check calls the verdict, and prints 'not tested' for an unjudged turn 11",
        "hidden_part_verdict(text, language, sent[0] if sent else None)" in (HERE / "live_restart_check.py").read_text(encoding="utf-8")
        and "turn 11 not tested" in (HERE / "live_restart_check.py").read_text(encoding="utf-8"))


with group("Item 27 (P52): a pending site visit holds its hours, so a consultation inside them is refused with the reason"):
    # Found while building the restart check: a booking with Mujtaba Saeed at 11:00 AM was refused after the visit case had
    # asked him for a visit from 10:00 AM for 2 hours. It is the rule, not a bug.
    reset()
    with accounts.acting(HAMID):
        visit = tools.site_visit_request(architect="Mujtaba Saeed", date_text="2026-12-03", time="10:00 AM",
                                         duration_hours=2, purpose="Roof slab steel check")
    yes("the visit request is saved (pending)", visit.get("ok") is True and visit.get("status") == "pending", visit)
    with accounts.acting(KAMAL):
        inside = tools.consultation_book(architect="Mujtaba Saeed", date_text="2026-12-03", time="11:00 AM")
    yes("a consultation at 11:00 AM, inside the visit's 10:00 AM to 12:00 PM, is refused",
        inside.get("ok") is False and "another site visit on 2026-12-03 from 10:00 AM to 12:00 PM" in inside.get("error", ""), inside)
    yes("and nothing was saved for Kamal Shah", not rows("consultations.csv", homeowner_id=KAMAL.id, date="2026-12-03"))

ACCOUNT_CAP = "BUILD_SMART_GEMINI_CALLS_PER_ACCOUNT_PER_DAY"
SIGNUP_DAY = "BUILD_SMART_SIGNUPS_PER_DAY"


@contextlib.contextmanager
def pretend_now(moment):
    """limits gets a pretend real clock (lesson 24) for one check; the old clock comes back after."""
    old = limits.clock
    limits.clock = SimpleNamespace(now=lambda: moment[0])
    try:
        yield
    finally:
        limits.clock = old


with group("Item 28 (QUOTA): one account can use at most 100 Gemini calls a day, refused before Gemini, in three languages"):
    from datetime import datetime as dt, timedelta as td, timezone as tz
    reset()
    moment = [dt(2026, 12, 10, 4, 0, tzinfo=tz.utc)]   # 8 PM in California: 4 hours to the reset (1 PM in Pakistan)
    old_cap = os.environ.get(ACCOUNT_CAP)
    with pretend_now(moment):
        limits.usage_path().unlink(missing_ok=True)
        os.environ[ACCOUNT_CAP] = "2"
        for n in range(2):
            reply, _, gemini = talk([], "Hello, what can you do?", said("Hello!"), person=ALI)
            yes(f"Ali's message {n + 1} of 2 goes to Gemini", gemini.calls == 1 and reply.startswith("Hello!"), reply)
        reply, _, gemini = talk([], "Hello, what can you do?", said("Should never be asked."), person=ALI)
        yes("the 3rd message of the same account is refused before Gemini, kindly, saying when (about 4 hours, 1 PM Pakistan time), "
            "in all three languages, and nothing was saved",
            gemini.calls == 0 and "this account has used its Gemini requests" in reply and "about 4 hours" in reply
            and "1 PM Pakistan time" in reply and "Maazrat" in reply and "معذرت" in reply
            and reply.count(limits.NOTHING_SAVED["english"]) == 1, reply)
        yes("a refused message is counted as refused, not as a message", limits.today()["refused"] == 1 and limits.today()["messages"] == 2,
            limits.today())
        reply, _, gemini = talk([], "Hello, what can you do?", said("Hello Nadia!"), person=NADIA)
        yes("another account is not limited by Ali's calls", gemini.calls == 1 and reply.startswith("Hello Nadia!"), reply)
        yes("the app's own count holds all three calls (the cap of the app is separate)", limits.today()["calls"] == 3, limits.today())
        moment[0] = dt(2026, 12, 10, 8, 5, tzinfo=tz.utc)   # just after midnight US Pacific
        reply, _, gemini = talk([], "Hello, what can you do?", said("Hello again!"), person=ALI)
        yes("after the reset (midnight US Pacific) the account may use Gemini again", gemini.calls == 1 and reply.startswith("Hello again!"), reply)
        # in the middle of a turn: the account's last call is used by the first answer
        limits.usage_path().unlink(missing_ok=True)
        moment[0] = dt(2026, 12, 10, 4, 0, tzinfo=tz.utc)
        history = []
        reply, _, gemini = talk(history, "Show me the architects you have, please.",
                                called("find_architects", city="Peshawar"), called("find_architects", city="Lahore"),
                                said("Should never be asked."), person=ALI)
        yes("the account's cap reached in the middle of a turn: no 3rd request, a kind reply that says when, nothing saved",
            gemini.calls == 2 and reply.startswith("Sorry, this account has used its Gemini requests")
            and reply.endswith(limits.NOTHING_SAVED["english"]), (gemini.calls, reply))
        os.environ[ACCOUNT_CAP] = "0"
        limits.usage_path().unlink(missing_ok=True)
        reply, _, gemini = talk([], "Hello, what can you do?", said("never"), person=ALI)
        yes("a cap of 0 means none allowed", gemini.calls == 0 and "this account has used" in reply, reply)
        os.environ.pop(ACCOUNT_CAP)
        yes("the default is 100 a day, in the limit names the admin Overview shows",
            limits.DEFAULTS.get(ACCOUNT_CAP) == 100 and ACCOUNT_CAP in limits.SETTING_NAMES, limits.DEFAULTS)
        limits.usage_path().unlink(missing_ok=True)
        for n in range(101):   # the real default: 100 calls are fine, the 101st is refused
            os.environ.pop(ACCOUNT_CAP, None)
            decision = limits.admit_message(accounts.limit_key(ALI))
            if not decision.ok:
                break
            limits.start_turn(accounts.limit_key(ALI))
            limits.before_call()
            limits.turn.set(None)
        yes("with the default, the 101st message of one account is refused (100 were let in)", n == 100 and not decision.ok, (n, decision))
    os.environ[ACCOUNT_CAP] = old_cap or "1000000"
    import settings as settings_module
    example = (HERE / ".env.example").read_text(encoding="utf-8")
    yes("the setting is in .env.example and in settings.SETTING_NAMES (so the Streamlit secrets work too)",
        ACCOUNT_CAP in settings_module.SETTING_NAMES and ACCOUNT_CAP in example, None)
    limits.usage_path().unlink(missing_ok=True)


with group("Item 29 (QUOTA): at most 30 sign-ups a day for the whole app, on top of the 20 an hour"):
    from datetime import datetime as dt, timedelta as td
    reset()
    os.environ[SIGNUP_DAY] = "3"
    os.environ["BUILD_SMART_SIGNUPS_PER_HOUR"] = "1000"
    start = dt(2031, 1, 1, 9, 0)
    results = [accounts.signup(f"Daycap {'ab'[i % 2]}{'cd'[i // 2 % 2]}", f"daycap{i}@demo.invalid", f"Made-up-daycap-pw-{i}x", "Lahore",
                               now=start + td(hours=i)) for i in range(3)]
    yes("three sign-ups in one day are fine (the day's cap is 3 in this check)", all(r["ok"] for r in results), results)
    fourth = accounts.signup("Daycap Ef", "daycap3@demo.invalid", "Made-up-daycap-pw-3x", "Lahore", now=start + td(hours=5))
    yes("the 4th in 24 hours is refused with a plain message that says to try tomorrow, and no account is made",
        fourth["ok"] is False and "last 24 hours" in fourth["error"] and "tomorrow" in fourth["error"]
        and not [r for r in accounts._read(accounts.HOMEOWNERS) if r["email"] == "daycap3@demo.invalid"], fourth)
    later = accounts.signup("Daycap Ef", "daycap3@demo.invalid", "Made-up-daycap-pw-3x", "Lahore", now=start + td(hours=25))
    yes("more than 24 hours after the first sign-ups the next one works", later["ok"] is True, later)
    os.environ[SIGNUP_DAY] = "1000"
    os.environ["BUILD_SMART_SIGNUPS_PER_HOUR"] = "2"
    base = start + td(days=10)
    hour = [accounts.signup(f"Hourcap {'abc'[i]}", f"hourcap{i}@demo.invalid", f"Made-up-hourcap-pw-{i}x", "Lahore",
                            now=base + td(minutes=i)) for i in range(3)]
    yes("the cap of the hour still holds (2 in an hour, the 3rd is refused with the hour's message)",
        hour[0]["ok"] and hour[1]["ok"] and not hour[2]["ok"] and "last hour" in hour[2]["error"], hour)
    os.environ.pop(SIGNUP_DAY)
    os.environ["BUILD_SMART_SIGNUPS_PER_HOUR"] = "1000"
    yes("the default is 30 a day", accounts._signups_allowed_per_day() == 30, None)
    rows_now = accounts._read(accounts.HOMEOWNERS)
    old_row = rows_now[0]
    filler = [dict(old_row, homeowner_id=f"HO9{i:02d}", email=f"filler{i}@demo.invalid",
                   created_at=(start + td(days=40, minutes=i)).strftime("%Y-%m-%d %H:%M:%S"))
              for i in range(30)]
    accounts._write(accounts.HOMEOWNERS, rows_now + filler, accounts.HOMEOWNER_COLUMNS)
    over = accounts.signup("Over Cap", "overcap@demo.invalid", "Made-up-overcap-pw-1", "Lahore", now=start + td(days=40, hours=2))
    yes("with the default (30), 30 sign-ups in the last 24 hours stop the 31st", over["ok"] is False and "last 24 hours" in over["error"], over)
    os.environ.pop("BUILD_SMART_SIGNUPS_PER_HOUR")
    reset()


print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
