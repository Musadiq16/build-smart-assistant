# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
The site visit path, walked on 23 December 2026 as two people (homeowner and architect), and what was wrong on it.
No Gemini, no API key.

    uv run test_site_visits.py

1. "Is a site visit free?": the answer says there is no extra fee, even when Gemini leaves it out, in three languages.
2. A link from the email that has ended (48 hours) shows no visit details, decided or not.
3. When a visit was saved but Gemini's words about it did not pass the reply check, the reply says what was saved.
4. One hour is "1 hour", not "1 hours": the Yes card, the notices, the architect's side, the email and the link page.

Everything here is made up and runs in a temporary copy of the demo data.
"""
import os
import re
import shutil
import sys
from pathlib import Path

import console

console.utf8_output()
HERE = Path(__file__).parent
import check_setup  # noqa: E402

work = check_setup.isolate("site_visits")
os.environ["BUILD_SMART_TODAY"] = "2026-11-25"
os.environ["BUILD_SMART_TEST_NO_BURST"] = "1"
os.environ["BUILD_SMART_EMBEDDINGS"] = "off"
os.environ["GEMINI_API_KEY"] = ""
import limits  # noqa: E402  (the limit names live only in limits.py; a test keeps it so)
for limit_name in limits.SETTING_NAMES:
    os.environ[limit_name] = "1000000"

import accounts  # noqa: E402
import agent  # noqa: E402
import architect  # noqa: E402
import email_approval  # noqa: E402
import learning  # noqa: E402
import reply_rules  # noqa: E402
import tools  # noqa: E402
import updates  # noqa: E402
from google.genai import types  # noqa: E402
from streamlit.testing.v1 import AppTest  # noqa: E402

learning.LEARNING_DIR = work / "learning"
passed = failed = 0
LANGUAGES = ("english", "roman_urdu", "urdu_script")
HOME_MODE, ARCH_MODE = "🏠 Homeowner chat", "📐 Architect side (demo)"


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
MUJTABA = check_setup.as_architect("Mujtaba Saeed")


def reset(day="2026-11-25"):
    """The demo records as they are in demo_data, on a pretend day."""
    os.environ["BUILD_SMART_TODAY"] = day
    tools.reset_demo_data(move_to_today=False)
    agent.busy_until.clear()
    agent.used_up_today.clear()


def said(text):
    return types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(
        role="model", parts=[types.Part(text=text)]))])


STEP_CALLS = {tools.step_name(tool, action): (tool, action)
              for tool, actions in tools.ACTIONS.items() for action in actions}


def called(name, **args):
    """A pretend Gemini answer that calls a tool (a step such as site_visit_request: the tool and its action)."""
    tool, action = STEP_CALLS.get(name, (name, ""))
    args = dict(args, action=action) if action else dict(args)
    return types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(
        role="model", parts=[types.Part(function_call=types.FunctionCall(name=tool, args=args),
                                        thought_signature=b"s")]))])


class Scripted:
    """A pretend Gemini: the answers in its queue, in order. With nothing left it fails."""
    def __init__(self, *answers):
        self.queue, self.calls, self.models = list(answers), 0, self

    def generate_content(self, model, contents, config):
        self.calls += 1
        if not self.queue:
            raise RuntimeError("pretend Gemini has no more answers")
        return self.queue.pop(0)


def talk(history, text, *answers, person=HAMID, **extra):
    """One message to the real agent with the Yes card on (as on the screen): (reply, events, the pretend Gemini)."""
    events = []
    gemini = Scripted(*answers)
    with accounts.acting(person):
        try:
            reply = agent.chat_turn(gemini, history, text, events=events, confirm_writes=True, show_tools=False, **extra)
        except Exception as e:  # noqa: BLE001
            reply = f"CRASH {type(e).__name__}: {e}"
    return reply, events, gemini


def plain(text):
    """Without the marks that keep a number in order inside right-to-left text."""
    return re.sub("[⁦-⁩]", "", str(text))


FEE = {"english": "A visit by your own architect is included in the project cost. There is no extra fee.",
       "roman_urdu": "Apne architect ka visit project cost mein shamil hai. Koi extra fee nahi.",
       "urdu_script": "آپ کے اپنے آرکیٹیکٹ کا وزٹ پروجیکٹ کی لاگت میں شامل ہے۔ کوئی اضافی فیس نہیں۔"}
VISIT_ARGS = dict(architect="Mujtaba Saeed", date="2026-12-04", time="10 AM", duration_hours=2,
                  purpose="check the roof slab")

# =====================================================================================================================
# 1. the cost question
ASKED = {"english": "Is a site visit free?", "roman_urdu": "Kya site visit free hai?",
         "urdu_script": "کیا سائٹ وزٹ مفت ہے؟"}
LEAVES_IT_OUT = {"english": "Yes. Visits by your own project architect are part of your project.",
                 "roman_urdu": "Ji haan. Aap ke project architect ki site visit aap ke project ka hissa hai.",
                 "urdu_script": "جی ہاں۔ آپ کے پروجیکٹ آرکیٹیکٹ کا سائٹ وزٹ آپ کے پروجیکٹ کا حصہ ہے۔"}
# the answers of the real Gemini in the class demo runs, word for word
THE_THREE = [
    "Site visits by your own project architect are included in the project cost: there is no extra fee, so you pay "
    "nothing extra.",
    "Yes, site visits by your own project architect are included in the project cost, so there is no extra fee.",
    "Site visits by your own project architect are included in the project cost, so there is no extra fee for them. "
    "Please note that you can only request a site visit once you have an active project, which means you have accepted "
    "the architect's agreement."]
ALSO_SAY_IT = {
    "english": ["Yes, a visit by your own architect is free of charge.",
                "Your own architect's visits do not cost extra.",
                "You pay nothing extra for a visit by your own architect.",
                "Yes, visits by your own architect are free."],
    "roman_urdu": ["Ji haan, apne architect ki visit project cost mein shamil hai.",
                   "Apne architect ke visit ki koi izafi fee nahi.",
                   "Apne architect ka visit muft hai.",
                   "Apne architect ke visit ke liye aap ko kuch extra nahi dena."],
    "urdu_script": ["جی ہاں، آپ کے آرکیٹیکٹ کا وزٹ مفت ہے۔",
                    "اپنے آرکیٹیکٹ کے وزٹ کی کوئی الگ فیس نہیں۔",
                    "اپنے آرکیٹیکٹ کے وزٹ کے کوئی اضافی چارجز نہیں۔",
                    "یہ وزٹ پروجیکٹ کی لاگت میں شامل ہے۔"]}
COST_RESULT = {"ok": True, "found": True, "sections": [
    {"id": "site-visit-cost", "section": "Site visit cost", "source": "Assistant rule 31",
     "text": "Site visits by the homeowner's own project architect are included in the project cost."}]}
SEARCHED = [{"name": "rules_and_fees", "args": {"question": "Is a site visit free?"}, "result": COST_RESULT}]


def checked(text, question, events, language):
    """The code's fixes on a draft: what reply_rules.fix gives back."""
    with accounts.acting(HAMID):
        return reply_rules.fix(text, question, events, language, first_answer=False, card_waiting=False, wanted=None,
                               only_asks=agent.only_asks)[0]


with group("The cost question: an answer that leaves it out gets the line"):
    for language in LANGUAGES:
        reset()
        reply, events, gemini = talk([], ASKED[language], called("rules_and_fees", question="Is a site visit free?"),
                                     said(LEAVES_IT_OUT[language]))
        yes(f"{language}: the answer and the fee line, with no second try by Gemini",
            reply == f"{LEAVES_IT_OUT[language]}\n\n{FEE[language]}" and gemini.calls == 2, (gemini.calls, reply))
    other_ways = [("english", "Do site visits cost extra?"), ("english", "Is there a charge for a site visit?"),
                  ("english", "Do I have to pay for a site visit?"), ("roman_urdu", "Site visit ki fees kitni hai?"),
                  ("roman_urdu", "Site visit ke paise dene hain?"), ("roman_urdu", "Kya site visit muft hoti hai?"),
                  ("urdu_script", "سائٹ وزٹ کی فیس کتنی ہے؟"), ("urdu_script", "کیا سائٹ وزٹ کے پیسے دینے ہوں گے؟")]
    for language, question in other_ways:
        made = checked(LEAVES_IT_OUT[language], question, SEARCHED, language)
        yes(f"also asked as: {question}", made == f"{LEAVES_IT_OUT[language]}\n\n{FEE[language]}", made)

with group("The cost question: an English answer to an Urdu reader is still written again"):
    for language in ("roman_urdu", "urdu_script"):
        reset()
        reply, _, gemini = talk([], ASKED[language], called("rules_and_fees", question="Is a site visit free?"),
                                said("Yes. Visits by your own project architect are part of your project."),
                                said(LEAVES_IT_OUT[language]))
        yes(f"{language}: the fee line does not hide the English draft",
            reply == f"{LEAVES_IT_OUT[language]}\n\n{FEE[language]}" and gemini.calls == 3, (gemini.calls, reply))

with group("The cost question: an answer that already says it stays word for word"):
    for number, answer in enumerate(THE_THREE, start=1):
        reset()
        reply, _, gemini = talk([], ASKED["english"], called("rules_and_fees", question="Is a site visit free?"),
                                said(answer))
        yes(f"class demo answer {number}: nothing is added", reply == answer, reply)
    for language, answers in ALSO_SAY_IT.items():
        for answer in answers:
            made = checked(answer, ASKED[language], SEARCHED, language)
            yes(f"{language}, already said: {answer}", made == answer, made)

with group("The cost question: no line when the question is not about the cost of a visit"):
    reset()
    no_line = "Visits run between 9:00 AM and 6:00 PM and must be asked at least one day ahead."
    for language, question in [("english", "When can I request a site visit?"),
                               ("roman_urdu", "Site visit kab request kar sakta hun?"),
                               ("urdu_script", "سائٹ وزٹ کی درخواست کب کر سکتا ہوں؟"),
                               ("english", "Is the architect free for a site visit on Monday?"),
                               ("english", "Is a consultation free?")]:
        made = checked(no_line, question, SEARCHED, language)
        yes(f"no line, though the cost section was found: {question}", made == no_line, made)
    other = [{"name": "rules_and_fees", "args": {}, "result": {"ok": True, "found": True, "sections": [
        {"id": "consultation-slots", "section": "Consultation", "source": "x", "text": "x"}]}}]
    made = checked(no_line, ASKED["english"], other, "english")
    yes("no line when the rulebook search did not return the cost section", made == no_line, made)
    made = checked(no_line, ASKED["english"], [], "english")
    yes("no line without a rulebook search", made == no_line, made)

with group("After a saved request the line is not said twice"):
    for answer in ["Your request was sent. The visit is free of charge.",
                   "Aap ki request bhej di gayi hai. Is ki koi izafi fee nahi.",
                   "آپ کی درخواست بھیج دی گئی ہے۔ یہ وزٹ مفت ہے۔"]:
        language = agent.reply_language(answer, [])
        event = [{"name": "site_visit_request", "args": {}, "result": {"ok": True, "visit_id": "V099"}}]
        made = checked(answer, "Yes, go ahead", event, language)
        yes(f"{language}: kept as it is", made == answer, made)

# =====================================================================================================================
# 2. an ended link
with group("A link that has ended shows nothing about the visit"):
    reset()
    with accounts.acting(HAMID):
        made = [tools.site_visit_request(architect="Mujtaba Saeed", date_text=day,
                                         time="10:00 AM", duration_hours=2, purpose="PURPOSEWORD check the slab",
                                         notes="NOTEWORD") for day in ("2026-12-03", "2026-12-04", "2026-12-07")]
    ids = [m.get("visit_id") for m in made]
    visits = {v["visit_id"]: v for v in tools.read_rows("site_visits.csv")}
    links = {vid: email_approval.make_token(visits[vid], "approve") for vid in ids}
    with accounts.acting(MUJTABA):
        approved = architect.answer_visit("Mujtaba Saeed", ids[1], "approve")
        rejected = architect.answer_visit("Mujtaba Saeed", ids[2], "reject", "NOTEWORD busy")
    yes("three visits: one waiting, one approved, one rejected", all(ids) and approved["ok"] and rejected["ok"],
        (made, approved, rejected))
    # within 48 hours nothing changes: a used link says so
    again = email_approval.decide(links[ids[1]])
    yes("within 48 hours a used link still says it is already approved",
        email_approval.check_link(links[ids[1]])["ok"] and "already approved" in again.get("error", ""), again)
    changed = email_approval.make_token(dict(visits[ids[0]], purpose="another purpose"), "approve")
    os.environ["BUILD_SMART_TODAY"] = "2026-11-28"   # past the 48 hours
    for vid, what in zip(ids, ("waiting", "approved", "rejected")):
        found = email_approval.check_link(links[vid])
        words = found.get("error", "")
        yes(f"{what}: it has ended, and no visit is handed to the page",
            not found["ok"] and "visit" not in found and "has ended" in words and "architect side" in words, found)
        yes(f"{what}: the words name no request, person or purpose",
            not any(x in words for x in (vid, "Hamid", "PURPOSEWORD", "NOTEWORD")), words)
        page = AppTest.from_file(str(HERE / "app.py"), default_timeout=300)
        page.query_params["approval"] = links[vid]
        page.run()
        shown = " ".join(str(e.value) for kind in (page.markdown, page.caption, page.info, page.error, page.success,
                                                   page.warning, page.title, page.subheader) for e in kind)
        yes(f"{what}: the page shows no name, purpose, note or ID, and no button to decide",
            "has ended" in shown and not any(x in shown for x in (vid, "Hamid Raza", "PURPOSEWORD", "NOTEWORD"))
            and not any(b.label.startswith("Confirm") for b in page.button) and not page.exception, shown[:600])
    found = email_approval.check_link(changed)
    yes("a link to a request that changed also just says it has ended",
        not found["ok"] and "has ended" in found.get("error", "") and ids[0] not in found.get("error", ""), found)
    os.environ["BUILD_SMART_TODAY"] = "2026-11-25"

# =====================================================================================================================
# 3. saved, but the words did not pass
ASK_FOR_VISIT = {
    "english": "Request a site visit on 4 December at 10 AM for 2 hours to check the roof slab",
    "roman_urdu": "Roof slab check ke liye 4 December ko 10 baje 2 ghante ka site visit request karein",
    "urdu_script": "چھت کا سلیب چیک کرنے کے لیے 4 دسمبر کو 10 بجے 2 گھنٹے کا سائٹ وزٹ مانگیں"}
SHALL_I = {"english": "Shall I send it?", "roman_urdu": "Kya main yeh bhej doon?",
           "urdu_script": "کیا میں یہ بھیج دوں؟"}
YES_TEXT = {"english": "Yes, go ahead", "roman_urdu": "Haan, kar dein", "urdu_script": "جی ہاں، کر دیں"}
# a draft that never passes: English for an Urdu reader; a time nothing gave for an English one
NEVER_PASSES = {"english": "Your request was sent for 5:45 PM.", "roman_urdu": "Your request was sent.",
                "urdu_script": "Your request was sent."}
SAVED_ITEM = {"english": "site visit request", "roman_urdu": "site visit request",
              "urdu_script": "سائٹ وزٹ کی درخواست"}

with group("Saved, but Gemini's words did not pass: the reply says what was saved"):
    for language in LANGUAGES:
        reset()
        history = []
        call = called("site_visit_request", **VISIT_ARGS)
        talk(history, ASK_FOR_VISIT[language], call, said(SHALL_I[language]))
        before = len(tools.read_rows("site_visits.csv"))
        reply, events, gemini = talk(history, YES_TEXT[language], call, said(NEVER_PASSES[language]),
                                     said(NEVER_PASSES[language]))
        rows = tools.read_rows("site_visits.csv")
        saved = rows[-1]["visit_id"]
        expected = agent.SAVED_LINE[language].format(items=f"{SAVED_ITEM[language]} {saved}")
        yes(f"{language}: one visit saved, and the reply names it", len(rows) == before + 1 and reply == expected, reply)
        yes(f"{language}: never the 'could not confirm' line after a save", reply not in agent.SAFE_REPLY.values(), reply)

with group("Nothing saved: the safe reply stays as it was"):
    for language, question in [("english", "When is my visit?"), ("urdu_script", "شکریہ")]:
        reset()
        draft = said("You're welcome, see you at 5:45 PM." if language == "urdu_script" else "It is at 5:45 PM.")
        reply, _, _ = talk([], question, draft, draft)
        yes(f"{language}: the safe reply", reply == agent.SAFE_REPLY[language], reply)

# =====================================================================================================================
# 4. one hour
CARD_HOURS = {"english": {1: "1 hour", 2: "2 hours"}, "roman_urdu": {1: "1 ghanta", 2: "2 ghante"},
              "urdu_script": {1: "1 گھنٹہ", 2: "2 گھنٹے"}}
DURATION = {"english": "Duration", "roman_urdu": "Duration", "urdu_script": "دورانیہ"}   # UI part 1: its row on the card


def app(person, mode=None, query=None):
    """The real app.py in a new browser session of this person (query: the address, for the email link page)."""
    at = AppTest.from_file(str(HERE / "app.py"), default_timeout=300)
    at.session_state["test_client"] = Scripted()
    if person is not None:
        at.session_state["logins"] = check_setup.slots(person)
    if mode:
        at.session_state["mode"] = mode
    for key, value in (query or {}).items():
        at.query_params[key] = value
    return at.run()


def screen(at):
    return plain(" ".join(str(e.value) for kind in (at.markdown, at.caption, at.info, at.success, at.warning)
                          for e in kind))


with group("The Yes card: one hour, two hours"):
    for language in LANGUAGES:
        for hours in (1.0, 2.0):   # Gemini sends a number, not always a whole one
            reset()
            at = app(HAMID)
            gemini = at.session_state["test_client"]
            gemini.queue = [called("site_visit_request", **dict(VISIT_ARGS, duration_hours=hours)),
                            said(SHALL_I[language])]
            at.chat_input[0].set_value(ASK_FOR_VISIT[language]).run()
            shown = screen(at)
            wanted = CARD_HOURS[language][int(hours)]
            row = dict(check_setup.card_on(at).get("rows", [])).get(DURATION[language])
            yes(f"{language}, {hours:g}: the card says '{wanted}'", row == wanted and f"{hours}" not in shown
                and not at.exception, (row, re.findall(r".{0,30}(?:hour|ghant|گھنٹ).{0,30}", shown)))

NOTICE = {"english": {1: "for 1 hour", 1.5: "for 1.5 hours", 2: "for 2 hours"},
          "roman_urdu": {1: "1 ghante ke liye", 1.5: "1.5 ghante ke liye", 2: "2 ghante ke liye"},
          "urdu_script": {1: "1 گھنٹے کے لیے", 1.5: "1.5 گھنٹوں کے لیے", 2: "2 گھنٹوں کے لیے"}}

with group("The notices, the tool's words and the email: 1 hour, 1.5 hours, 2 hours"):
    for hours, day in ((1, "2026-12-03"), (1.5, "2026-12-04"), (2, "2026-12-07")):
        if hours == 1:
            reset()
        with accounts.acting(HAMID):
            made = tools.site_visit_request(architect="Mujtaba Saeed", date_text=day,
                                            time="10:00 AM", duration_hours=hours, purpose="check the slab")
        vid = made.get("visit_id")
        word = "hour" if hours == 1 else "hours"
        yes(f"{hours:g}: the tool's words", f"{hours:g} {word}." in made.get("message", ""), made)
        lines = [r for r in tools.read_rows("notifications.csv") if r.get("event") == "visit_requested"
                 and vid in (r.get("params") or "")]
        yes(f"{hours:g}: a line for the architect and one for the homeowner",
            sorted(r.get("direction") for r in lines) == ["done", "new"], lines)
        for language in LANGUAGES:
            texts = [plain(updates.text(r, language)) for r in lines]
            phrase = re.escape(NOTICE[language][hours]) + r"(?!\w)"   # "1 hour" is not "1 hours"
            yes(f"{hours:g}, {language}: '{NOTICE[language][hours]}'",
                texts and all(re.search(phrase, t) for t in texts), texts)
        saved = [plain(r.get("message")) for r in lines]
        yes(f"{hours:g}: the saved English words", all(re.search(rf"for {re.escape(f'{hours:g}')} {word}(?!\w)", m)
                                                       for m in saved), saved)
        visit = next(v for v in tools.read_rows("site_visits.csv") if v["visit_id"] == vid)
        _, text, html = email_approval.compose(visit, {"title": "House"}, email_approval.links(visit, "http://x"))
        yes(f"{hours:g}: the email", all(re.search(rf"\b{hours:g} {word}\b", part) for part in (text, html))
            and not re.search(r"\b1 hours\b", text + html), re.findall(r".{0,40}hour.{0,10}", text))

with group("The architect's side and the link page: one hour"):
    reset()
    with accounts.acting(HAMID):
        made = tools.site_visit_request(architect="Mujtaba Saeed", date_text="2026-12-03",
                                        time="10:00 AM", duration_hours=1, purpose="check the slab")
    vid = made["visit_id"]
    visit = next(v for v in tools.read_rows("site_visits.csv") if v["visit_id"] == vid)
    at = app(MUJTABA, mode=ARCH_MODE)
    shown = screen(at)
    yes("the request's card", "1 hour" in shown and "1 hours" not in shown and not at.exception,
        re.findall(r".{0,50}hour.{0,20}", shown))
    link = email_approval.make_token(visit, "approve")
    at = app(None, query={"approval": link})
    shown = screen(at)
    yes("the link page", "1 hour" in shown and "1 hours" not in shown and not at.exception,
        re.findall(r".{0,50}hour.{0,20}", shown))
    with accounts.acting(MUJTABA):
        architect.answer_visit("Mujtaba Saeed", vid, "approve")
    os.environ["BUILD_SMART_TODAY"] = "2026-12-03"   # the day of the visit: the report can be written
    at = app(MUJTABA, mode=ARCH_MODE)
    shown = screen(at)
    yes("the report to write", "Thu, 3 Dec at 10:00 AM, 1 hour" in shown.replace("\u00a0", " ").replace("\\", "") and "1 hours" not in shown and not at.exception,
        re.findall(r".{0,50}hour.{0,20}", shown))
    os.environ["BUILD_SMART_TODAY"] = "2026-11-25"

# =====================================================================================================================
# 5. a waiting card: nothing is with the architect yet
NOTHING_YET = {"english": "Nothing is saved until you say yes.",
               "roman_urdu": "Jab tak aap haan nahi kahenge, kuch save nahi hoga.",
               "urdu_script": "جب تک آپ ہاں نہیں کہیں گے، کچھ محفوظ نہیں ہو گا۔"}
FEE_SENTENCE = {   # said by Gemini itself: it stays
    "english": "Site visits by your own project architect have no extra fee.",
    "roman_urdu": "Apne architect ke visit ki koi extra fee nahi.",
    "urdu_script": "یاد رہے کہ آپ کے پروجیکٹ آرکیٹیکٹ کے سائٹ وزٹ پروجیکٹ کی لاگت میں شامل ہوتے ہیں، اس کی کوئی اضافی "
                   "فیس نہیں ہے۔"}
# the Urdu one is the live answer of 23 December 2026, word for word, after the code had removed its "was sent" sentence
CLAIMS = {"english": "This request is pending and waiting for the architect's confirmation.",
          "roman_urdu": "Abhi ye request pending hai aur architect ki taraf se confirmation ka intezar hai.",
          "urdu_script": "یہ درخواست ابھی پینڈنگ ہے اور آرکیٹیکٹ کی طرف سے تصدیق کا انتظار ہے۔"}

with group("While a card waits, the request is not called pending or with the architect"):
    for language in LANGUAGES:
        reset()
        before = len(tools.read_rows("site_visits.csv"))
        draft = f"{CLAIMS[language]} {FEE_SENTENCE[language]}"
        reply, events, gemini = talk([], ASK_FOR_VISIT[language], called("site_visit_request", **VISIT_ARGS), said(draft))
        yes(f"{language}: the claim goes and the reply says nothing is saved yet",
            reply == f"{FEE_SENTENCE[language]}\n\n{NOTHING_YET[language]}" and gemini.calls == 2, (gemini.calls, reply))
        yes(f"{language}: nothing was saved", len(tools.read_rows("site_visits.csv")) == before)
    stays = [("english", "This is waiting for your OK."), ("english", "I am waiting for your confirmation."),
             ("english", "Your visit on 2 December is pending."),
             ("english", "You already have a visit pending on 8 December."), ("english", "Visit V006 is still pending."),
             ("english", "After you say yes, it will be pending until the architect answers."),
             ("roman_urdu", "Main aap ki haan ka intezar kar raha hoon."),
             ("roman_urdu", "Aap ke confirm karne ka intezar hai."),
             ("urdu_script", "یہ درخواست آپ کی منظوری کا انتظار کر رہی ہے۔"),
             ("urdu_script", "مجھے آپ کے جواب کا انتظار ہے۔")]
    for language, sentence in stays:
        with accounts.acting(HAMID):
            made = reply_rules.fix(sentence, "x", [], language, first_answer=False, card_waiting=True, wanted=None,
                                   only_asks=agent.only_asks)[0]
        yes(f"stays: {sentence}", made == sentence, made)
    with accounts.acting(HAMID):   # without a card a waiting request is called pending, as before
        made = reply_rules.fix(CLAIMS["english"], "x", [], "english", first_answer=False, card_waiting=False,
                               wanted=None, only_asks=agent.only_asks)[0]
    yes("without a waiting card the sentence stays", made == CLAIMS["english"], made)

# =====================================================================================================================
# 6. a list of visits: each with its own purpose
with group("A list of visits keeps each visit's own purpose"):
    reset()
    with accounts.acting(HAMID):
        made = tools.site_visit_request(architect="Mujtaba Saeed", date_text="2026-12-04", time="11:00 AM",
                                        duration_hours=2, purpose="Check the roof slab shuttering")
    # the live answer of 23 December 2026, with these demo dates: the second sentence has the purpose of the third
    listed = ("The visit on 2026-11-15 (foundation check before concrete) is done.\n"
              "The visit for 2026-12-04 (column and beam steel check) is pending.\n"
              "The visit for 2026-12-02 (column and beam steel check) is approved.\n"
              "The visit for 2026-12-08 (roof slab shuttering check) is pending.")
    wanted = listed.replace("2026-12-04 (column and beam steel check)", "2026-12-04 (Check the roof slab shuttering)")
    reply, events, _ = talk([], "What is the status of my site visit?", called("site_visit_list"), said(listed))
    yes("the request was made and the list was looked up",
        made["ok"] and any(e["name"] == "site_visit_list" for e in events), (made, events))
    yes("the swapped purpose is put right, the other lines stay", reply.startswith(wanted), reply)
    two = "Your visits on 2026-12-04 and 2026-12-02 are both for the column and beam steel check."
    events = [{"name": "site_visit_list", "args": {}, "result": {"ok": True, "visits": [
        {"date": v["date"], "purpose": v["purpose"], "status": v["status"]}
        for v in tools.read_rows("site_visits.csv") if v["homeowner_name"] == "Hamid Raza"]}}]
    made = checked(two, "What is the status of my site visit?", events, "english")
    yes("a sentence with two days is left alone", made == two, made)
    own = "The visit for 2026-12-04 (check the roof slab shuttering) is pending, after the column and beam steel check."
    made = checked(own, "What is the status of my site visit?", events, "english")
    yes("a sentence that has the visit's own purpose is left alone", made == own, made)

print(f"\n{passed} passed, {failed} failed")
shutil.rmtree(work, ignore_errors=True)
sys.exit(1 if failed else 0)
