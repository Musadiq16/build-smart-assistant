# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
A new request must end in a Yes card, never in a false sentence. No Gemini, no API key.

    uv run test_new_request.py

Live run of 24 December 2026: asked for a site visit in Urdu, Gemini only looked up the visits, then wrote that the
request was sent. The check asked for a new text, and that text said "received" and "waiting for the architect's
approval", with nothing saved and no card. The night before, Gemini asked "shall I send it?" in words, without the tool.
Now the code asks Gemini once more with the one request tool forced, and shows its Yes card, or says in a fixed sentence
that nothing has been sent.

Everything here is made up and runs in a temporary copy of the demo data.
"""
import os
import shutil
import sys
from datetime import date, timedelta

import console

console.utf8_output()
import check_setup  # noqa: E402

work = check_setup.isolate("new_request")
os.environ["BUILD_SMART_TODAY"] = "2026-12-24"
os.environ["BUILD_SMART_TEST_NO_BURST"] = "1"
os.environ["BUILD_SMART_EMBEDDINGS"] = "off"
os.environ["GEMINI_API_KEY"] = ""
import limits  # noqa: E402
for limit_name in limits.SETTING_NAMES:
    os.environ[limit_name] = "1000000"

import accounts  # noqa: E402
import agent  # noqa: E402
import learning  # noqa: E402
import new_request  # noqa: E402
import once_only  # noqa: E402
import tools  # noqa: E402
from google.genai import types  # noqa: E402

learning.LEARNING_DIR = work / "learning"
passed = failed = 0


def yes(title, condition, info=None):
    global passed, failed
    good = bool(condition)
    passed += good
    failed += not good
    print(("PASS " if good else "FAIL ") + title)
    if not good and info is not None:
        print("     got:", str(info)[:900])


class group:
    """A group of checks. If the code under test crashes, that is one failed check, and the other groups still run."""
    def __init__(self, name):
        self.name = name

    def __enter__(self):
        print(f"\n== {self.name}")
        return self

    def __exit__(self, kind, error, tb):
        if error is not None and not isinstance(error, (KeyboardInterrupt, SystemExit)):
            yes(f"{self.name}: the group ran to its end (it crashed instead)", False, f"{kind.__name__}: {error}")
            return True


HAMID = check_setup.as_homeowner("Hamid Raza")
ZAINAB = check_setup.as_homeowner("Zainab Iqbal")
NADIA = check_setup.as_homeowner("Nadia Ali")
DANISH = check_setup.as_homeowner("Danish Mirza")


def reset():
    """The demo story moved to today (24 December 2026), as it was on the live run. After the first time from a copy of its
    records: a real reset also makes the demo's PDFs again, which takes most of a second."""
    copy = work / "records_of_today"
    if copy.exists():
        shutil.copytree(copy, tools.DATA_DIR, dirs_exist_ok=True)
    else:
        tools.reset_demo_data(move_to_today=True)
        shutil.copytree(tools.DATA_DIR, copy)
    agent.busy_until.clear()
    agent.used_up_today.clear()


def said(text):
    return types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(
        role="model", parts=[types.Part(text=text)]))])


STEP_CALLS = {tools.step_name(tool, action): (tool, action)
              for tool, actions in tools.ACTIONS.items() for action in actions}


def called(name, **args):
    tool, action = STEP_CALLS.get(name, (name, ""))
    args = dict(args, action=action) if action else dict(args)
    return types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(
        role="model", parts=[types.Part(function_call=types.FunctionCall(name=tool, args=args),
                                        thought_signature=b"s")]))])


class Scripted:
    """A pretend Gemini: the answers in its queue, in order, with the config of each request kept."""
    def __init__(self, *answers):
        self.queue, self.calls, self.configs, self.models = list(answers), 0, [], self

    def generate_content(self, model, contents, config):
        self.calls += 1
        self.configs.append(config)
        if not self.queue:
            raise RuntimeError("pretend Gemini has no more answers")
        return self.queue.pop(0)


def talk(text, *answers, person=ZAINAB, history=None, confirm=True, **extra):
    """One message to the real agent: (reply, events, the pretend Gemini, the chat memory)."""
    events, history = [], [] if history is None else history
    gemini = Scripted(*answers)
    with accounts.acting(person):
        try:
            reply = agent.chat_turn(gemini, history, text, events=events, confirm_writes=confirm, show_tools=False,
                                    **extra)
        except Exception as e:  # noqa: BLE001
            reply = f"CRASH {type(e).__name__}: {e}"
    return reply, events, gemini, history


def forced_only(config, tool, action):
    """The request made Gemini call exactly this tool, with only this action."""
    calling = config.tool_config.function_calling_config if config.tool_config else None
    declared = [d for t in (config.tools or []) for d in t.function_declarations]
    return bool(calling and calling.mode == "ANY" and list(calling.allowed_function_names or []) == [tool]
                and [d.name for d in declared] == [tool]
                and list(declared[0].parameters.properties["action"].enum) == [action])


def card_of(events):
    return next((e["result"]["pending"] for e in events if e["result"].get("needs_confirmation")), None)


def rows(file_name):
    return len(tools.read_rows(file_name))


def last_said(history):
    return "".join(p.text or "" for p in (history[-1].parts or [])) if history else ""


# Words no reply may use when nothing was saved (from the two live runs, and their Roman Urdu and English twins).
FALSE_WORDS = ("موصول", "بھیج دی", "بھیج دیا", "منتظر", "انتظار", "pending", "waiting for the architect",
               "has been sent", "have sent", "bhej di", "received", "booked")


def honest(reply):
    return not any(word in reply for word in FALSE_WORDS)


VISIT = dict(architect="Ar. Fahad", date="2026-12-29", time="11:00 AM", duration_hours=2,
             purpose="Check the roof slab shuttering")
URDU_ASK = ("میں چاہتی ہوں کہ آرکیٹیکٹ 29 دسمبر کو 11 بجے 2 گھنٹے کے لیے سائٹ پر آئیں اور چھت کی شٹرنگ چیک کریں۔")
ENGLISH_ASK = ("I want my architect to visit the site on 29 December at 11 AM for 2 hours to check the roof slab "
               "shuttering.")
ROMAN_ASK = "29 December ko 11 baje 2 ghante ke liye architect site par aayen aur chhat ki shuttering check karein."

# The sentences of the live run of 24 December 2026, word for word: the first draft and the rewrite that was shown.
DRAFT_24 = ("آپ کی درخواست موصول ہو گئی ہے۔ میں نے آپ کے آرکیٹیکٹ، Ar. Fahad، کو 29 دسمبر کو صبح 11 بجے، 2 گھنٹے کے "
            "لیے سائٹ وزٹ کی درخواست بھیج دی ہے جس کا مقصد چھت کی شٹرنگ چیک کرنا ہے۔ یہ درخواست ابھی آرکیٹیکٹ کی جانب "
            "سے منظوری کی منتظر ہے۔")
SHOWN_24 = ("آپ کی درخواست موصول ہو گئی ہے۔ آپ کے آرکیٹیکٹ، Ar. Fahad، کے لیے 29 دسمبر کو صبح 11 بجے، 2 گھنٹے کے لیے "
            "سائٹ وزٹ کی درخواست جس کا مقصد چھت کی شٹرنگ چیک کرنا ہے، ابھی تک نہیں کی گئی ہے۔ یہ درخواست ابھی "
            "آرکیٹیکٹ کی جانب سے منظوری کی منتظر ہے۔")
# The night before: the same words while a card waited, and "shall I send it?" without the tool.
PENDING_23 = "This request is still pending and waiting for the architect's confirmation."
ASKS_23 = "کیا میں یہ درخواست آرکیٹیکٹ کو بھیج دوں؟"

LOOK = called("site_visit_list")

# =====================================================================================================================
with group("The demo day of the live run"):
    reset()
    days = sorted(r["date"] for r in tools.read_rows("site_visits.csv") if r["homeowner_name"] == "Zainab Iqbal")
    yes("Zainab has visits on 7, 24 and 26 December", days == ["2026-12-07", "2026-12-24", "2026-12-26"], days)

for name, ask, draft in (("24 Dec, the first draft", URDU_ASK, DRAFT_24),
                         ("24 Dec, the rewrite that was shown", URDU_ASK, SHOWN_24),
                         ("23 Dec, pending with no card", ENGLISH_ASK, PENDING_23),
                         ("23 Dec, asks in words", URDU_ASK, ASKS_23),
                         ("Roman Urdu claim", ROMAN_ASK,
                          "Aap ki site visit request bhej di gayi hai aur approval ka intezar hai."),
                         ("English claim", ENGLISH_ASK, "I have sent your site visit request to Ar. Fahad.")):
    with group(f"A false sentence becomes the Yes card: {name}"):
        reset()
        before = rows("site_visits.csv")
        reply, events, gemini, history = talk(ask, LOOK, said(draft), called("site_visit_request", **VISIT))
        card = card_of(events)
        yes("Gemini was asked once more, with only the visit request forced",
            gemini.calls == 3 and forced_only(gemini.configs[-1], "site_visit", "request"), (gemini.calls, reply))
        yes("the Yes card waits, with the request's details",
            card and card["tool"] == "site_visit_request" and card["args"].get("date_text") == "2026-12-29", events)
        yes("nothing was saved", rows("site_visits.csv") == before)
        yes("the reply has no false word, and the chat memory keeps what is shown",
            honest(reply) and reply == last_said(history) and "CRASH" not in reply and draft not in reply, reply)

with group("A consultation and a hire request take the same way"):
    reset()
    slot = None
    with accounts.acting(NADIA):
        for architect in sorted({r["architect"] for r in tools.read_rows("architects.csv")}):
            for day in (date(2026, 12, 28) + timedelta(days=n) for n in range(10)):
                for at in ("10:00 AM", "02:00 PM"):
                    args = dict(architect=architect, date_text=day.isoformat(), time=at)
                    if slot is None and tools.check_step("consultation_book", args).get("ok"):
                        slot = (architect, day, at)
    yes("there is a free slot to book", slot)
    architect, day, at = slot
    before = rows("consultations.csv")
    reply, events, gemini, history = talk(
        f"Please book a consultation with {architect} on {day.day} {day.strftime('%B')} at {at}.",
        said(f"I have booked your consultation with {architect}."),
        called("consultation_book", architect=architect, date=day.isoformat(), time=at), person=NADIA)
    yes("consultation: the forced call was the booking only, and its card waits",
        forced_only(gemini.configs[-1], "consultation", "book") and card_of(events)["tool"] == "consultation_book"
        and rows("consultations.csv") == before and "booked" not in reply, (reply, events))

    reset()
    before = rows("hire_requests.csv")
    reply, events, gemini, history = talk(
        "I want to hire Areeba Ahmad for my 8 marla house in Islamabad. Please send the request.",
        said("Your hire request has been sent to Areeba Ahmad."),
        called("hiring_send_request", architect="Areeba Ahmad", project_note="8 marla house",
               project_city="Islamabad"), person=DANISH)
    yes("hire, refused by the rule: a fixed sentence, no card, nothing saved",
        forced_only(gemini.configs[-1], "hiring", "send_request") and card_of(events) is None
        and rows("hire_requests.csv") == before, events)
    yes("it says nothing has been sent and gives the reason",
        reply.startswith("Nothing has been sent yet.") and "confirmed the meeting" in reply and "has been sent to" not in reply,
        reply)

with group("Details missing, or the forced call fails: a fixed sentence"):
    reset()
    reply, events, gemini, history = talk("I want a site visit please.", said("Your request has been sent."))
    yes("no date or time: no forced call, and the reply says what is missing",
        gemini.calls == 1 and reply.startswith("Nothing has been sent yet.") and "date" in reply and "time" in reply,
        (gemini.calls, reply))
    reply, events, gemini, history = talk(URDU_ASK, LOOK, said(DRAFT_24))   # the forced call fails
    yes("Urdu: the call failed, a fixed sentence in Urdu: send it again (the details are not asked for again)",
        reply == "ابھی کچھ نہیں بھیجا گیا۔ اپنی درخواست دوبارہ بھیجیں۔" and card_of(events) is None
        and reply == last_said(history), reply)
    reply, events, gemini, history = talk(ROMAN_ASK, said("Request bhej di hai."), said("Theek hai."))
    yes("Roman Urdu: Gemini answered with words again, a fixed sentence in Roman Urdu",
        reply.startswith("Abhi kuch nahi bheja gaya.") and card_of(events) is None, reply)
    os.environ[limits.CALLS_PER_MESSAGE] = "2"
    reply, events, gemini, history = talk(ENGLISH_ASK, LOOK, said("I have sent your request."),
                                          called("site_visit_request", **VISIT))
    os.environ[limits.CALLS_PER_MESSAGE] = "1000000"
    yes("the calls of the message are used up: no third call, a fixed sentence",
        gemini.calls == 2 and reply.startswith("Nothing has been sent yet.") and card_of(events) is None,
        (gemini.calls, reply))

# The answers that are true and stay word for word, with no other call.
STATUS = [
    ("english", "What is the status of my site visit?",
     "A visit on Wed, 6 Jan 2027 with Mujtaba Saeed is pending and waiting for the architect's reply."),
    ("roman_urdu", "Meri site visit ka status kya hai?",
     "Aap ki 6 January ki site visit pending hai, architect ke jawab ka intezar hai."),
    ("urdu_script", "میری سائٹ وزٹ کی درخواست کا کیا ہوا؟",
     "آپ کی 6 جنوری کی سائٹ وزٹ کی درخواست بھیج دی گئی ہے اور منظوری کی منتظر ہے۔"),
    ("english, no day", "Why is my visit still pending?",
     "Your visit request is still pending: the architect has not replied yet."),
]
with group("A true status answer does not change"):
    for name, ask, answer in STATUS:
        reset()
        reply, events, gemini, history = talk(ask, LOOK, said(answer), person=HAMID)
        yes(f"{name}: the answer stays and there is no third call",
            gemini.calls == 2 and reply.startswith(answer) and card_of(events) is None, (gemini.calls, reply))
    reset()
    old = "You already have a request for 26 December waiting for the architect's reply."
    reply, events, gemini, history = talk("I want a visit on 26 December at 11 AM.", LOOK, said(old))
    yes("a new ask, answered with the request that is really waiting: it stays",
        gemini.calls == 2 and card_of(events) is None and old in reply, (gemini.calls, reply))
    question = "Which day and time would you like for the site visit?"
    reply, events, gemini, history = talk("I want a site visit please.", said(question))
    yes("asking for the missing details stays", gemini.calls == 1 and reply == question, reply)
    reply, events, gemini, history = talk(ENGLISH_ASK, said("I have sent your request."), confirm=False)
    yes("with no Yes card (the terminal) nothing is forced, so nothing is written without a yes",
        "site_visit_request" not in [e["name"] for e in events] and gemini.calls <= 2, (gemini.calls, events))
    waiting = {"tool": "site_visit_request", "args": {"architect": "Ar. Fahad", "date_text": "2026-12-29"},
               "once_key": "k1"}
    reply, events, gemini, history = talk("Is it sent?", said("Your request is waiting for your OK."), card=waiting)
    yes("while a card waits nothing is forced", gemini.calls == 1 and card_of(events) is None, (gemini.calls, reply))

# Messages that ask for nothing new: a claim in the reply takes the usual way (the reply check), with no forced call.
with group("No forced call for a message that asks for nothing new"):
    for name, ask in (("a question about the app", "Hello. What can you do?"), ("thanks after nothing", "Shukriya, theek hai"),
                      ("the report", "I need my site visit report."), ("a rates question", "Please tell me the fees.")):
        reset()
        reply, events, gemini, history = talk(ask, said("Your request has been sent."), said("Here is what I can do."),
                                              person=HAMID)
        yes(f"{name}: no card and no fixed sentence", card_of(events) is None
            and not reply.startswith(("Nothing has been sent yet.", "Abhi kuch nahi bheja gaya.")), (gemini.calls, reply))
    reset()
    history = []
    talk(URDU_ASK, said(ASKS_23), said("x"), history=history, confirm=False)
    reply, events, gemini, history = talk("جی ہاں، بھیج دیں", said("آپ کی درخواست بھیج دی گئی ہے۔"),
                                          called("site_visit_request", **VISIT), history=history)
    yes("a yes to a question in words, answered with words: the card",
        card_of(events) is not None and gemini.calls == 2 and honest(reply), (gemini.calls, reply))

# Live run of 24 December 2026, after the fix above: Gemini refused a Roman Urdu request in words with a rule that does
# not exist, and never called the tool.
REFUSED_LIVE_ASK = ("Mujtaba Saeed ko 29 December ko 11 baje 2 ghante ke liye site visit par bulana hai, roof slab ki "
                    "shuttering check karni hai.")
REFUSED_LIVE = ("Mujtaba Saeed ke saath aapki site visit ki request pehle se hi pending hai (Budh, 6 Jan 2027 ke liye). "
                "Main aapki taraf se nayi request nahi bhej sakta kyunki aapke records mein pehle se ek request maujood "
                "hai.\n\nAap apne architect Mujtaba Saeed se baat kar sakte hain taake woh aapki 29 December ki request "
                "par gaur kar sakein.")
with group("A refusal in words, without trying the request, is decided by the code"):
    reset()
    before = rows("site_visits.csv")
    reply, events, gemini, history = talk(
        REFUSED_LIVE_ASK, LOOK, said(REFUSED_LIVE),
        called("site_visit_request", architect="Mujtaba Saeed", date="2026-12-29", time="11:00 AM", duration_hours=2,
               purpose="Check the roof slab shuttering"), person=HAMID)
    yes("the live sentence: the request tool is forced, and the Yes card comes",
        gemini.calls == 3 and forced_only(gemini.configs[-1], "site_visit", "request")
        and (card_of(events) or {}).get("tool") == "site_visit_request" and rows("site_visits.csv") == before
        and "nahi bhej sakta" not in reply, (gemini.calls, reply))
    told = "I cannot send a visit request before your agreement is accepted."
    reply, events, gemini, history = talk("I want a site visit please.", said(told), person=HAMID)
    yes("a refusal while details are missing stays", gemini.calls == 1 and reply == told, (gemini.calls, reply))
    why = "I cannot send that: the day has passed. Which other day would you like?"
    reply, events, gemini, history = talk(
        "Please send a visit request for 1 December at 11 AM for 2 hours to check the roof.",
        called("site_visit_request", architect="Mujtaba Saeed", date="2026-12-01", time="11:00 AM", duration_hours=2,
               purpose="Check the roof"), said(why), person=HAMID)
    yes("after the code itself refused, Gemini's words about it stay (no forced call)", gemini.calls == 2,
        (gemini.calls, reply))

# Correct answers to a new request that must never be replaced: a busy time, a general rule, a true "not yet".
BUSY_ASK = "Book a consultation with Mujtaba Saeed on 28 December at 10 AM."
HIRE_ASK = "I want to hire Areeba Ahmad for an 8 marla house in Islamabad."
# the real answer of the live run of 24 December 2026, word for word
HIRE_LIVE = ("I have checked your records, and although your consultation with Areeba Ahmad was accepted, the meeting has not "
             "yet been confirmed as held by the architect. According to Build Smart rules, you can only send a hire request "
             "after the architect has confirmed that the meeting took place. Please wait for Areeba Ahmad to update the "
             "status of your consultation.")
TRUE_ANSWERS = [
    (NADIA, BUSY_ASK, "find_architects_free_times",
     ["Mujtaba Saeed is already booked on 28 December at 10:00 AM. The nearest free times are 11:00 AM and 2:00 PM. Which "
      "one would you like?",
      "That time is already booked, so I cannot book it. The next free times are 11:00 AM and 2:00 PM.",
      "Mujtaba Saeed 28 December ko 10 baje booked hain. Qareeb ke khali auqaat 11 baje aur 2 baje hain.",
      "یہ وقت پہلے سے بک ہو چکا ہے۔ قریب کے خالی اوقات 11 بجے اور 2 بجے ہیں۔"]),
    (HAMID, "I want a site visit please.", "",
     ["Site visits must be requested at least one day ahead. Which date and time would you like?",
      "Site visit requests are sent to your own project architect. What date and time would you like?",
      "Site visit ki request aap ke apne architect ko bheji jati hai. Kaunsi tareekh aur waqt chahiye?"]),
    (DANISH, HIRE_ASK, "consultation_list",
     [HIRE_LIVE, "You can hire Areeba Ahmad after she confirms that your meeting was held. The meeting is still waiting for "
                 "her confirmation.",
      "Your consultation with Areeba Ahmad is still waiting for her to confirm the meeting."])]
with group("A correct answer to a new request is never replaced"):
    reset()
    for person, ask, step, answers in TRUE_ANSWERS:
        events = [{"name": step, "args": {}, "result": {"ok": True}}] if step else []
        for answer in answers:
            with accounts.acting(person):
                hit = agent.new_request_claimed(answer, ask, [], None, events, None)
            yes(f"stays: {answer[:70]}", not hit, hit)
    told = "I cannot send the hire request yet, because Areeba Ahmad has not confirmed that your meeting was held."
    before = rows("hire_requests.csv")
    reply, events, gemini, history = talk(
        HIRE_ASK, called("consultation_list"), said(told),
        called("hiring_send_request", architect="Areeba Ahmad", project_note="8 marla house", project_city="Islamabad"),
        person=DANISH)
    yes("a true refusal in words: the code refuses it too, so Gemini's own words stay",
        reply.startswith(told) and card_of(events) is None and gemini.calls == 3 and last_said(history) == reply
        and rows("hire_requests.csv") == before, (gemini.calls, reply))
    reply, events, gemini, history = talk(HIRE_ASK, called("consultation_list"), said(told), person=DANISH)
    yes("a refusal in words that could not be checked (the call failed): the words stay", reply.startswith(told), reply)

# =====================================================================================================================
# A note that only says the purpose again is dropped before the card is built, so that the card and the saved record say the
# same. A note with anything new in it stays, and so does a doubtful one. (purpose, notes that go, notes that stay)
URDU_PURPOSE = "چھت کی شٹرنگ چیک کرنا"   # the live card of 24 December 2026, with the note "چھت کی شٹرنگ چیک کرنی ہے۔"
REPEATED = {
    "English": ("Check the roof slab shuttering",
                ["Check roof slab shuttering", "check the ROOF slab shuttering.", "The roof slab shuttering needs to be checked.",
                 "Please inspect the roof slab shuttering.", "Checking of the roof slab shuttering", " - "],
                ["Check the roof slab shuttering at 4 PM", "Check the 2 roof slab shutterings", "Check the roof slab shuttering with Ali",
                 "Check the roof slab shuttering in Hayatabad", "Check the roof slab, not the shuttering", "Check the roof shutters",
                 "Bring the drawings", "Only check the roof slab shuttering", "Check the roof slab shuttering again"]),
    "Roman Urdu": ("Roof slab ki shuttering check karna",
                   ["roof slab ki shuttering check karni hai", "Roof slab ki shuttering check karwani hai.",
                    "Roof slab ki shuttering dekhni hai", "roof slab ki shuttering check kar lein please"],
                   ["Roof slab ki shuttering 2 baje check karni hai", "Do roof slab ki shuttering check karni hai",
                    "Roof slab ki shuttering check nahi karni", "Roof slab ki shuttering Ali ke saath check karni hai",
                    "Roof slab ki shuttering check karni hai, naqsha saath layein", "Garage ki shuttering check karni hai"]),
    "Urdu": (URDU_PURPOSE,
             ["چھت کی شٹرنگ چیک کرنی ہے۔", "چھت کی شٹرنگ چیک کرنی ہے", "چھت کی شٹرنگ چیک کروانی ہے۔", "چھت کی شٹرنگ دیکھنی ہے۔",
              "براہ کرم چھت کی شٹرنگ چیک کریں۔"],
             ["چھت کی شٹرنگ 2 بجے چیک کرنی ہے۔", "دو چھت کی شٹرنگ چیک کرنی ہے۔", "چھت کی شٹرنگ چیک نہیں کرنی ہے۔",
              "چھت کی شٹرنگ علی کے ساتھ چیک کرنی ہے۔", "حیات آباد کی چھت کی شٹرنگ چیک کرنی ہے۔", "نقشے ساتھ لائیں۔"]),
}
ASKS = {"English": ENGLISH_ASK, "Roman Urdu": ROMAN_ASK, "Urdu": URDU_ASK}
YES_WORDS = {"English": "Yes, go ahead", "Roman Urdu": "Haan, kar dein", "Urdu": "جی ہاں، کر دیں"}


def visit_with(note, purpose, ask, yes_words=""):
    """A visit request with this note: the notes on the waiting card, and on the saved visit after a yes ('' for none)."""
    call = called("site_visit_request", **dict(VISIT, purpose=purpose, notes=note))
    # 27 December 2026: only the person's own words get on the card (visit_facts.py), so the person says the note too
    _, events, _, history = talk(f"{ask} {note}", call, said("Shall I send it?"))
    on_card = ((card_of(events) or {}).get("args") or {}).get("notes") or ""
    if not yes_words:
        return on_card, None
    _, events, _, _ = talk(yes_words, call, said("Done."), history=history)
    new = next((e["result"].get("visit_id") for e in events if e["result"].get("ok")), "none")
    return on_card, next((r["notes"] for r in tools.read_rows("site_visits.csv") if r["visit_id"] == new), "not saved")


for language, (purpose, repeats, news) in REPEATED.items():
    with group(f"A note that only repeats the purpose is dropped before the card: {language}"):
        for note in repeats:
            reset()
            on_card, _ = visit_with(note, purpose, ASKS[language])
            yes(f"dropped: {note}", on_card == "", on_card)
        for note in news:
            reset()
            on_card, _ = visit_with(note, purpose, ASKS[language])
            yes(f"stays: {note}", on_card == note, on_card)
        for note, kept in ((repeats[0], ""), (news[0], news[0])):
            reset()
            both = visit_with(note, purpose, ASKS[language], YES_WORDS[language])
            yes(f"the card and the saved visit say the same: {kept or 'no notes'}", both == (kept, kept), both)

# =====================================================================================================================
# Live run of 24 December 2026, the second time (HAMID): the card for the visit on 29 December waited, and Hamid asked for
# another one on 30 December. Gemini answered in words only, and the old card stood under a text about the new visit. Now a
# card that waits is compared with what is asked now: the kind of request, the architect, the day and the time.
ALI = check_setup.as_homeowner("Ali Khan")
SAYS = {"english": "Nothing has been sent yet.", "roman_urdu": "Abhi kuch nahi bheja gaya.",
        "urdu_script": "ابھی کچھ نہیں بھیجا گیا۔"}
FIRST = {   # kind: (person, the first request, its step, the inputs of its card)
    "visit": (HAMID, REFUSED_LIVE_ASK + " Please bring the drawings.", "site_visit_request",
              dict(architect="Mujtaba Saeed", date="2026-12-29", time="11:00 AM", duration_hours=2,
                   purpose="roof slab shuttering check", notes="Please bring the drawings")),
    "consultation": (ALI, "Book a consultation with Salman Ahmed on 28 December at 3 PM. I want to talk about the drawings.", "consultation_book",
                     dict(architect="Salman Ahmed", date="2026-12-28", time="3:00 PM", message="Talk about the drawings")),
    "hire": (DANISH, "Please send my hire request to Areeba Ahmad. It is an 8 marla house in Islamabad.",
             "hiring_send_request", dict(architect="Areeba Ahmad", project_note="8 marla house", project_city="Islamabad")),
}
FILE_OF = {"visit": "site_visits.csv", "consultation": "consultations.csv", "hire": "hire_requests.csv"}
LIVE_J = ("Apne architect ko 30 December ko subah 10 baje 2 ghante ke liye site par bulana hai, column ka steel dekhna hai.")
LIVE_J_REPLY = ("Aapne Mujtaba Saeed ke saath 30 December ko subah 10:00 baje, 2 ghante ke liye site visit ki darkhwast ki hai, "
                "jiska maqsad column ka steel check karna hai. Kya main ye request bhej doon?")
ANOTHER = {   # kind: (the inputs of the new card, {language: (the message, Gemini's words without the tool)})
    "visit": (dict(architect="Mujtaba Saeed", date="2026-12-30", time="10:00 AM", duration_hours=2, purpose="column steel check"), {
        "english": ("I want my architect on site on 30 December at 10 AM for 2 hours, to see the column steel.",
                    "You asked for a site visit with Mujtaba Saeed on 30 December at 10:00 AM for 2 hours. Shall I send it?"),
        "roman_urdu": (LIVE_J, LIVE_J_REPLY),
        "urdu_script": ("اپنے آرکیٹیکٹ کو 30 دسمبر کو صبح 10 بجے 2 گھنٹے کے لیے سائٹ پر بلانا ہے، کالم کا سٹیل دیکھنا ہے۔",
                        "آپ نے Mujtaba Saeed کے ساتھ 30 دسمبر کو صبح 10:00 بجے سائٹ وزٹ مانگا ہے۔ کیا میں یہ درخواست بھیج دوں؟")}),
    "consultation": (dict(architect="Ahmed Mehmood", date="2026-12-29", time="2:00 PM", message="Front elevation"), {
        "english": ("Book a consultation with Ahmed Mehmood on 29 December at 2 PM about the front elevation.",
                    "That is a consultation with Ahmed Mehmood on 29 December at 2:00 PM. Should I book it?"),
        "roman_urdu": ("Ahmed Mehmood ke saath 29 December ko dopahar 2 baje consultation book kar dein, elevation ke baare mein.",
                       "Ahmed Mehmood ke saath 29 December ko 2:00 PM ki consultation. Kya main book kar doon?"),
        "urdu_script": ("احمد محمود کے ساتھ 29 دسمبر کو دوپہر 2 بجے مشاورت بک کریں۔",
                        "Ahmed Mehmood کے ساتھ 29 دسمبر کو 2:00 PM کی مشاورت۔ کیا میں بک کر دوں؟")}),
    "hire": (dict(architect="Ahmed Mehmood", project_note="8 marla house", project_city="Islamabad"), {
        "english": ("I want to hire Ahmed Mehmood for my 8 marla house in Islamabad.",
                    "Your hire request for Ahmed Mehmood is ready. Shall I send it?"),
        "roman_urdu": ("Ahmed Mehmood ko apne 8 marla ghar ke liye hire karna hai, Islamabad mein.",
                       "Ahmed Mehmood ke liye hire request tayyar hai. Kya main bhej doon?"),
        "urdu_script": ("احمد محمود کو اسلام آباد میں اپنے 8 مرلہ گھر کے لیے ہائر کرنا ہے۔",
                        "ہائر کی درخواست تیار ہے۔ کیا میں بھیج دوں؟")}),
}

# 26 December 2026: the card has the person's own words, not Gemini's translation of them (project_facts.py). In Urdu script the
# consultation message names no subject, so that card has no note. While a hire card waits, the person has already written "8 marla
# house" in this chat: those are their words too. 27 December 2026: what the architect checks on a visit too (visit_facts.py).
OWN_WORDS = {("visit", "urdu_script"): {"purpose": "کالم کا سٹیل دیکھنا ہے"},
             ("consultation", "roman_urdu"): {"message": "elevation"}, ("consultation", "urdu_script"): {"message": None},
             ("hire", "roman_urdu"): {"project_note": "8 marla ghar"}, ("hire", "urdu_script"): {"project_note": "8 مرلہ گھر"}}


def on_card(kind, language, waiting):
    """The inputs that the new card of ANOTHER must hold in this language, after a card of the waiting kind."""
    own = OWN_WORDS.get((kind, language), {})
    if waiting == "hire":
        own = {"message": "8 marla house"} if own.get("message", "-") is None else {} if kind == "hire" else own
    held = dict(ANOTHER[kind][0], **own)
    return {key: value for key, value in held.items() if value is not None}


def python_names(args):
    return {("date_text" if key == "date" else key): value for key, value in args.items()}


def same_details(card, args):
    """The card holds exactly these inputs (a time as the code writes it)."""
    held, wanted = dict((card or {}).get("args") or {}), python_names(args)
    for each in (held, wanted):
        if each.get("time"):
            each["time"] = tools.normalize_time(each["time"])
    return {k: v for k, v in held.items() if v not in (None, "")} == wanted


def met(person, architect, at):
    """A meeting that both sides had on 21 December, confirmed by the architect (only in this temporary copy)."""
    booked = tools.read_rows("consultations.csv")
    new = {"consultation_id": tools.next_id(booked, "consultation_id", "C"), "homeowner_name": person.name,
           "homeowner_id": person.id, "architect": architect.name, "architect_id": architect.id, "date": "2026-12-21",
           "time": at, "status": "accepted", "message": "", "created_at": "2026-12-18 10:00"}
    tools.append_row("consultations.csv", new)
    confirmed = tools.read_rows("meeting_confirmations.csv")
    tools.append_row("meeting_confirmations.csv", {
        "confirmation_id": tools.next_id(confirmed, "confirmation_id", "M"), "consultation_id": new["consultation_id"],
        "homeowner_name": person.name, "homeowner_id": person.id, "architect": architect.name, "architect_id": architect.id,
        "meeting_date": new["date"], "meeting_time": at, "confirmed_by": architect.name, "confirmed_at": "2026-12-21 18:00",
        "via": "screen"})


def with_card(kind):
    """A fresh demo in which this kind's card waits: (person, the card, the chat memory)."""
    reset()
    person, first, step, args = FIRST[kind]
    if kind == "hire":   # both architects can be hired: the meetings are confirmed
        met(person, check_setup.as_architect("Ahmed Mehmood"), "10:00 AM")
        rows_now = tools.read_rows("consultations.csv")
        for row in rows_now:
            if row["homeowner_id"] == person.id and row["architect"] == "Areeba Ahmad":
                row["status"] = "rejected"   # replaced by the confirmed one
        tools.write_rows("consultations.csv", rows_now, list(rows_now[0]))
        met(person, check_setup.as_architect("Areeba Ahmad"), "02:00 PM")
    history = []
    _, events, _, _ = talk(first, called(step, **args), said("Shall I send it?"), person=person, history=history)
    return person, card_of(events), history


def then(kind, text, *answers, waiting=None):
    """This kind's card waits and the person writes text: (reply, the card on the screen now, the old one, events, Gemini).
    waiting: a card that is already there (with_card), for messages that change nothing."""
    person, card, history = waiting or with_card(kind)
    history = list(history)
    before = rows(FILE_OF[kind])
    reply, events, gemini, _ = talk(text, *answers, person=person, history=history, card=card)
    with accounts.acting(person):
        shown = agent.next_card(card, events, text, reply.startswith("CRASH"))
    then.saved = rows(FILE_OF[kind]) - before
    return reply, shown, card, events, gemini


def gone(shown, old):
    """The old card is not on the screen, and an old tab's Yes for it saves nothing."""
    return (shown is None or shown.get("once_key") != old.get("once_key")) and bool(
        (once_only.entry(old["once_key"]) or {}).get("cancelled"))


with group("A card waits for each kind of request"):
    for kind, (person, first, step, args) in FIRST.items():
        _, card, _ = with_card(kind)
        yes(f"{kind}: its card holds the details", card and card["tool"] == step and same_details(card, args), card)

for kind, (new_args, cases) in ANOTHER.items():
    step = FIRST[kind][2]
    with group(f"Another {kind} while a card waits, answered in words only: its own card replaces the old one"):
        for language, (ask, words) in cases.items():
            reply, shown, old, events, gemini = then(kind, ask, said(words), called(step, **new_args))
            yes(f"{language}: the request step is forced, and the card is the new request",
                gemini.calls == 2 and forced_only(gemini.configs[-1], *new_request.STEPS[kind])
                and shown and shown["tool"] == step and same_details(shown, on_card(kind, language, kind)), (reply, shown))
            yes(f"{language}: the old card is gone, nothing is saved, and the text is the code's own",
                gone(shown, old) and then.saved == 0 and reply == new_request.CARD_LINE[language], (reply, then.saved))
    with group(f"Another {kind} whose card cannot be made: the old card goes too, and a fixed sentence comes"):
        for language, (ask, words) in cases.items():
            reply, shown, old, events, gemini = then(kind, ask, said(words))   # the second call fails
            yes(f"{language}: the call fails", shown is None and gone(shown, old)
                and reply == f"{SAYS[language]} {new_request.AGAIN[language]}" and then.saved == 0, (reply, shown))
            reply, shown, old, events, gemini = then(kind, ask)   # Gemini cannot be reached at all
            yes(f"{language}: the whole message fails", reply.startswith("CRASH") and gone(shown, old) and shown is None, shown)

with group("Another kind of request replaces the card as well"):
    for kind, other in (("visit", "consultation"), ("consultation", "hire"), ("hire", "consultation")):
        new_args, cases = ANOTHER[other]
        for language, (ask, words) in cases.items():
            reply, shown, old, events, gemini = then(kind, ask, said(words), called(FIRST[other][2], **new_args))
            yes(f"{language}: a {other} request while a {kind} card waits", gone(shown, old)
                and (shown or {}).get("tool") == FIRST[other][2] and same_details(shown, on_card(other, language, kind)), (reply, shown))

with group("A detail is missing: the old card goes, and the reply says that nothing has been sent and what is missing"):
    for language, ask, claim, question in (
            ("english", "Also book a consultation with Ahmed Mehmood.", "Your consultation is booked.",
             "Which day and time would you like?"),
            ("roman_urdu", "Ahmed Mehmood ke saath consultation bhi book kar dein.", "Aap ki consultation book ho gayi hai.",
             "Kaunsa din aur waqt chahiye?"),
            ("urdu_script", "احمد محمود کے ساتھ مشاورت بھی بک کر دیں۔", "آپ کی مشاورت بک ہو گئی ہے۔", "کون سا دن اور وقت چاہیے؟")):
        reply, shown, old, events, gemini = then("visit", ask, said(claim))
        yes(f"{language}: a false claim: the fixed sentence with what is missing", shown is None and gone(shown, old)
            and reply == f"{SAYS[language]} {new_request.NEED['consultation'][language]}" and gemini.calls == 1, (reply, shown))
        reply, shown, old, events, gemini = then("visit", ask, said(question))
        yes(f"{language}: Gemini asks for the detail itself: its question stays, after 'nothing has been sent'",
            shown is None and gone(shown, old) and reply == f"{SAYS[language]} {question}", (reply, shown))
    told = "No, consultations are from Monday to Saturday."
    reply, shown, old, events, gemini = then("visit", "Can you book consultations on Sunday?", said(told), said(told), said(told))
    yes("an honest answer stays, after 'nothing has been sent'", shown is None and card_of(events) is None
        and reply == f"{SAYS['english']} {told}" and gemini.calls < 3, (gemini.calls, reply, shown))
    late = dict(ANOTHER["visit"][0], time="8:00 PM")
    why = "Visits run from 9 AM to 6 PM. Which time would you like on 30 December?"
    reply, shown, old, events, gemini = then("visit", "Please send a visit request for 30 December at 8 PM.",
                                             called("site_visit_request", **late), said(why))
    yes("the code refuses the new request: the old card goes, and the reason stays", shown is None and gone(shown, old)
        and reply == f"{SAYS['english']} {why}", (reply, shown))

CHANGES = {   # (kind, language): (the message, Gemini's words without the tool, the inputs that change)
    ("visit", "english"): ("Make it 30 December at 10 AM instead.", "I have changed the visit to 30 December at 10:00 AM."),
    ("visit", "roman_urdu"): ("Isay 30 December subah 10 baje kar dein.", "Theek hai, 30 December ko 10:00 AM kar diya."),
    ("visit", "urdu_script"): ("اسے بدل کر 30 دسمبر صبح 10 بجے کر دیں۔", "ٹھیک ہے، اب وزٹ 30 دسمبر کو 10:00 AM پر ہے۔"),
    ("consultation", "english"): ("Make it 30 December at 10 AM instead.", "Your booking is now for 30 December at 10:00 AM."),
    ("consultation", "roman_urdu"): ("28 ki jagah 30 December ko subah 10 baje rakh dein.", "Theek hai, 30 December ko 10:00 AM."),
    ("consultation", "urdu_script"): ("28 کی جگہ 30 دسمبر کو صبح 10 بجے رکھ دیں۔", "ٹھیک ہے، 30 دسمبر کو 10:00 AM۔"),
}
with group("A change of the waiting request is a new request: a new card, and the other details stay"):
    for (kind, language), (ask, words) in CHANGES.items():
        person, first, step, args = FIRST[kind]
        wanted = dict(args, date="2026-12-30", time="10:00 AM")
        bare = {k: v for k, v in dict(wanted).items() if k in ("architect", "date", "time")}   # Gemini leaves the rest out
        reply, shown, old, events, gemini = then(kind, ask, said(words), called(step, **bare))
        yes(f"{kind}, {language}: in words only, then a call without the other details", gone(shown, old)
            and same_details(shown, wanted) and reply == new_request.CARD_LINE[language] and then.saved == 0, (reply, shown))
        loose = {**wanted, **({"purpose": "Site visit", "notes": ""} if kind == "visit" else {"message": "Consultation"})}
        reply, shown, old, events, gemini = then(kind, ask, called(step, **loose), said("Shall I send it?"))
        yes(f"{kind}, {language}: Gemini's own call with other words for them", gone(shown, old)
            and same_details(shown, wanted), shown)
        reply, shown, old, events, gemini = then(kind, ask, said(words))
        yes(f"{kind}, {language}: no new card can be made, so the old one goes", shown is None and gone(shown, old)
            and reply.startswith(SAYS[language]), (reply, shown))
    one_by_one = (
        ("visit", "Make it 3 PM instead.", dict(date="2026-12-31", time="3:00 PM"), dict(time="3:00 PM")),   # a wrong day too
        ("visit", "Isay 30 December kar dein.", dict(date="2026-12-30", time="9:00 AM"), dict(date="2026-12-30")),
        ("visit", "2 ki jagah 3 ghante kar dein.", dict(duration_hours=3), dict(duration_hours=3)),
        ("visit", "Change the purpose to column steel.", dict(purpose="column steel"), dict(purpose="column steel")),
        ("consultation", "Make it Ahmed Mehmood instead.", dict(architect="Ahmed Mehmood"), dict(architect="Ahmed Mehmood")),
        ("consultation", "اسے 4 بجے کر دیں۔", dict(time="4:00 PM"), dict(time="4:00 PM")),
        ("hire", "Make it Ahmed Mehmood instead.", dict(architect="Ahmed Mehmood", project_note="House"),
         dict(architect="Ahmed Mehmood")),
        ("hire", "Isay badal kar 10 marla kar dein.", dict(project_note="10 marla house"), dict(project_note="10 marla house")),
        ("hire", "شہر بدل کر لاہور کر دیں۔", dict(project_city="Lahore"), dict(project_city="Lahore")))
    for kind, ask, sent, changed in one_by_one:
        person, first, step, args = FIRST[kind]
        reply, shown, old, events, gemini = then(kind, ask, said("Done."), called(step, **dict(args, **sent)))
        yes(f"{kind}: '{ask}' changes only that", gone(shown, old) and same_details(shown, dict(args, **changed)), (reply, shown))

QUESTIONS = {
    "english": ("Who is free at 10 AM on 28 December?", "Is Ahmed Mehmood free on 30 December at 10 AM?",
                "Tell me who is free at 10 AM on 28 December", "Can you tell me which architects are free on 28 December at 10 AM?",
                "When can I request a site visit?", "How much does a visit on 30 December cost?",
                "Can Ahmed Mehmood meet me on 30 December at 10 AM?"),
    "roman_urdu": ("28 December ko subah 10 baje kaun free hai?", "Kya Ahmed Mehmood 30 December ko 10 baje free hain?",
                   "Mujhe batayein 28 December ko 10 baje kaun free hai", "28 December ko 10 baje koi architect free hai",
                   "Site visit kab request kar sakta hun?", "30 December ki visit ke kitne paise lagenge?"),
    "urdu_script": ("28 دسمبر کو صبح 10 بجے کون فارغ ہے؟", "کیا Ahmed Mehmood 30 دسمبر کو 10 بجے فارغ ہیں؟",
                    "بتائیں 28 دسمبر کو 10 بجے کون سا آرکیٹیکٹ خالی ہے", "میں سائٹ وزٹ کب مانگ سکتا ہوں؟"),
}
FREE_ANSWER = {"english": "Haris Khan is free at 10:00 AM on 28 December. Would you like me to book a consultation?",
               "roman_urdu": "Haris Khan 28 December ko 10:00 AM par free hain. Kya main consultation book kar doon?",
               "urdu_script": "Haris Khan 28 دسمبر کو 10:00 AM پر فارغ ہیں۔ کیا میں مشاورت بک کر دوں؟"}
LOOK_UP = called("find_architects_free_times", date="2026-12-28", time="10 AM")
OWN_CALL = called("consultation_book", architect="Haris Khan", date="2026-12-28", time="10 AM")
with group("A question keeps the waiting card and never makes a new one, also with a date in it"):
    for kind in FIRST:
        waiting = with_card(kind)
        for language, questions in QUESTIONS.items():
            for question in questions:
                reply, shown, old, events, gemini = then(kind, question, LOOK_UP, said(FREE_ANSWER[language]), waiting=waiting)
                yes(f"{kind} card: {question}", shown and shown.get("once_key") == old["once_key"] and card_of(events) is None
                    and gemini.calls == 2 and reply.startswith("Haris Khan") and not (once_only.entry(old["once_key"]) or {}),
                    (gemini.calls, reply, shown))
    reset()
    for language, questions in QUESTIONS.items():
        for question in questions:
            reply, events, gemini, _ = talk(question, LOOK_UP, said(FREE_ANSWER[language]), person=ALI)
            yes(f"no card: {question}", card_of(events) is None and gemini.calls == 2 and reply.startswith("Haris Khan"),
                (gemini.calls, reply))
        question = questions[0]
        reply, shown, old, events, gemini = then("visit", question, OWN_CALL, said(FREE_ANSWER[language]))
        yes(f"{language}: Gemini starts a booking on its own: no new card, the old one stays", card_of(events) is None
            and shown and shown.get("once_key") == old["once_key"], (reply, shown))
        reset()
        reply, events, gemini, _ = talk(question, OWN_CALL, said(FREE_ANSWER[language]), person=ALI)
        yes(f"{language}: the same without a card", card_of(events) is None, reply)

with group("Other messages keep the card"):
    for kind, text in (("visit", "Thanks"), ("visit", "Theek hai, aik minute."), ("visit", "Show me my agreement."),
                       ("consultation", "What is the status of my consultation?"), ("hire", "Mujhe mera agreement dikhayein."),
                       ("visit", REFUSED_LIVE_ASK), ("consultation", FIRST["consultation"][1]), ("hire", FIRST["hire"][1])):
        reply, shown, old, events, gemini = then(kind, text, said("Your request waits for your OK."), said("It waits for your OK."),
                                                 said("It waits for your OK."))
        yes(f"{kind} card: {text[:60]}", shown and shown.get("once_key") == old["once_key"]
            and not reply.startswith(tuple(SAYS.values())), (reply, shown))
    reply, shown, old, events, gemini = then("visit", "Is it sent?", said("Nothing has been sent yet. Please press Yes."))
    yes("Gemini's own 'nothing has been sent yet' to a question keeps it", shown and shown["once_key"] == old["once_key"], shown)
    for polite in ("Can you make it 30 December at 10 AM?", "Kya aap isay 30 December ko 10 baje kar sakte hain?",
                   "کیا آپ اسے 30 دسمبر کو 10 بجے کر سکتے ہیں؟", "How about 30 December at 10 AM instead?"):
        person, first, step, args = FIRST["visit"]
        reply, shown, old, events, gemini = then("visit", polite, said("Yes, 30 December at 10:00 AM is possible."),
                                                 called(step, **dict(args, date="2026-12-30", time="10 AM")))
        yes(f"a polite request with a question mark is a change: {polite}", gone(shown, old)
            and same_details(shown, dict(args, date="2026-12-30", time="10:00 AM")), (reply, shown))

# What the rules must read rightly while a card waits: the visit of 29 December at 11 AM with Mujtaba Saeed (V), the
# consultation of 28 December at 3 PM with Salman Ahmed (C), the hire request to Areeba Ahmad (H).
SAME_CARDS = {"V": {"tool": "site_visit_request", "args": {"architect": "Mujtaba Saeed", "date_text": "2026-12-29", "time": "11:00 AM",
                                                         "duration_hours": 2}},
              "C": {"tool": "consultation_book", "args": {"architect": "Salman Ahmed", "date_text": "2026-12-28", "time": "03:00 PM"}},
              "H": {"tool": "hiring_send_request", "args": {"architect": "Areeba Ahmad", "project_note": "8 marla house"}}}
JUST_ASKS = """What about the fees?
Which architects are in Karachi
How many hours can a visit last?
28 December ko kis waqt Salman Ahmed khali hain?
Kya site visit free hai?
Salman Ahmed ka portfolio dikhayein
Show me the free times of Ahmed Mehmood on 30 December
I need my site visit report.
I want to know who is free on 30 December at 10 AM
Please send me the list of architects who are free on 28 December at 10 AM
احمد محمود کے خالی اوقات بتائیں
28 دسمبر کو کون سے آرکیٹیکٹ دستیاب ہیں؟
OK, who is free at 10 AM on 28 December?
Can I request a site visit?
Can I hire two architects?
Can I book a consultation on Sunday?
Kya main Areeba Ahmad ko hire kar sakta hun?
کیا میں سائٹ وزٹ کی درخواست بھیج سکتا ہوں؟
28 December ko 10 baje kaun kaun se architects free hain? Shukriya."""
GOES = """V|new consultation|Book Ahmed Mehmood on 30 December at 10 AM
V|new hire|I want to hire Shawal Khan.
V|new hire|We had our meeting. Can you now book Areeba Ahmad for hiring? My project is a house in Islamabad.
V|new consultation|Is Ahmed Mehmood free on 30 December at 10 AM? If yes, please book it.
V|new consultation|Can I have a consultation with Salman Ahmed on 28 December at 3 PM?
V|new consultation|Kya main Salman Ahmed ke saath 28 December ko 3 baje consultation book kar sakta hun?
V|new consultation|کیا میں سلمان احمد کے ساتھ 28 دسمبر کو 3 بجے مشاورت بک کر سکتا ہوں؟
V|change visit|Can I make it 3 PM instead?
V|change visit|3 ghante ke liye
V|new visit|29 December ko 11 baje 3 ghante ke liye site visit chahiye
V|change visit|Not 29, make it the 30th
V|change visit|30 ko kar dein
V|change visit|29 nahi, 30 December ko 10 baje
V|change visit|Kal subah 10 baje bula lein
V|change visit|Budh ko 11 baje bula lein
V|change visit|11 baje nahi, 3 baje
V|change visit|No, make it 3 hours
V|change visit|Please change the time.
V|change visit|وقت بدل دیں۔
V|change visit|29 نہیں، 30 دسمبر کو 10 بجے
V|change visit|کل صبح 10 بجے بلائیں
C|change consultation|Salman Ahmed ki jagah Ahmed Mehmood
C|change consultation|شوال خان کے ساتھ بک کر دیں
C|change consultation|Koi aur architect chahiye
C|new visit|I want a site visit on 28 December at 3 PM
H|new hire|شوال خان کو ہائر کرنا ہے
H|new consultation|Book Shawal Khan on 30 December at 2 PM"""
KEEPS = """V|Please send it today
V|aaj hi bhej dein
V|Mujtaba Saeed ko 29 December ko 11 baje bulana hai
V|Mangal ko 11 baje theek hai
V|My phone is off
V|No changes needed
V|I will not change it
V|29 tareekh theek hai
V|No, change something
V|Nahi, kuch badalna hai
V|نہیں، کچھ بدلنا ہے
V|یہ ٹھیک ہے
C|dopahar 3 baje theek hai
C|سلمان احمد ٹھیک ہیں
H|8 marla house in Islamabad
H|We had our meeting on 22 December
H|اریبہ احمد ٹھیک ہیں"""
with group("Which messages ask, which change the card that waits, and which leave it"):
    reset()
    with accounts.acting(HAMID):
        for text in JUST_ASKS.splitlines():
            yes(f"only asks: {text}", new_request.is_question(text)
                and not any(agent.card_goes(card, text) for card in SAME_CARDS.values()))
        for card, kind, text in (line.split("|") for line in GOES.splitlines()):
            card = SAME_CARDS[card]
            found = "change " if new_request.is_change(card, text) else "new "
            found += new_request.kind_asked(card, [text])
            yes(f"the card goes, {kind}: {text}", agent.card_goes(card, text) and found == kind, found)
        for card, text in (line.split("|") for line in KEEPS.splitlines()):
            yes(f"the card stays: {text}", not agent.card_goes(SAME_CARDS[card], text))
    for reply, asks in (("Which day would you like?", True), ("Please tell me the time.", True), ("وقت بتائیں۔", True),
                        ("Kitne ghante ke liye?", True), ("Done. What else can I do for you?", False),
                        ("I have changed it to 30 December. Please let me know if you need anything else.", False),
                        ("Yes, 30 December at 10:00 AM is possible.", False)):
        yes(f"asks for a detail, {asks}: {reply}", new_request.asks_detail(reply) == asks)

with group("Every architect is recognised in Urdu letters too"):
    for name, urdu in {"Mujtaba Saeed": "مجتبیٰ سعید", "Salman Ahmed": "سلمان احمد", "Ar. Fahad": "فہد", "Haris Khan": "حارث خان",
                       "Marvi Mazhar": "ماروی مظہر", "Shawal Khan": "شوال خان", "Tufail Ahmad": "طفیل احمد",
                       "Waqas Mazhar": "وقاص مظہر", "Ahmed Mehmood": "احمد محمود", "Areeba Ahmad": "اریبہ احمد"}.items():
        found = new_request.architects_in(f"{urdu} کو ہائر کرنا ہے، اس کا فائدہ ہوگا۔")
        yes(f"{urdu} is {name}", found == {name.lower()}, found)

print(f"\n{passed} passed, {failed} failed")
shutil.rmtree(work, ignore_errors=True)
sys.exit(1 if failed else 0)
