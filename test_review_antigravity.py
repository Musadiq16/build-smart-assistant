# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
The Antigravity review of 22 December 2026 (commit cd54189): six findings that change what a homeowner reads in the chat
(F4, F14, F13, F19, F20, F15). No Gemini, no API key: a pretend Gemini answers, made-up data in temporary copies.

    uv run test_review_antigravity.py

Each group was written first and run on the code of cd54189, where it failed; the fix came after. A group that passes
on the old code too (marked "keeps") guards the fix against going too far.
"""
import contextlib
import inspect
import io
import os
import re
import sys
from pathlib import Path
from types import SimpleNamespace

import console

console.utf8_output()
HERE = Path(__file__).parent
import check_setup  # noqa: E402

work = check_setup.isolate("antigravity")
os.environ["BUILD_SMART_TODAY"] = "2026-11-25"
os.environ["BUILD_SMART_TEST_NO_BURST"] = "1"
os.environ["BUILD_SMART_EMBEDDINGS"] = "off"
os.environ["GEMINI_API_KEY"] = ""
import limits  # noqa: E402
for limit_name in limits.SETTING_NAMES:
    os.environ[limit_name] = "1000000"

try:   # the HTTP library google-genai uses (httpx2 in this version, httpx in older ones)
    import httpx2 as httpx  # noqa: E402
except ImportError:
    import httpx  # noqa: E402

import accounts  # noqa: E402
import agent  # noqa: E402
import chat_store  # noqa: E402
import gemini_check  # noqa: E402
import guards  # noqa: E402
import learning  # noqa: E402
import reply_rules  # noqa: E402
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


def who(name):
    return check_setup.as_homeowner(name)


ALI, NADIA, HAMID, AYESHA = who("Ali Khan"), who("Nadia Ali"), who("Hamid Raza"), who("Ayesha Noor")


def reset(day="2026-11-25"):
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
    tool, action = STEP_CALLS.get(name, (name, ""))
    args = dict(args, action=action) if action else dict(args)
    return types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(
        role="model", parts=[types.Part(function_call=types.FunctionCall(name=tool, args=args),
                                        thought_signature=b"s")]))])


class Scripted:
    """A pretend Gemini: the answers in its queue, in order. With nothing left it fails, so an extra request (a rewrite)
    shows as a crash."""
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


def talk(history, text, *answers, person=ALI, **extra):
    events = []
    gemini = Scripted(*answers)
    with accounts.acting(person):
        try:
            reply = agent.chat_turn(gemini, history, text, events=events, confirm_writes=True, show_tools=False, **extra)
        except Exception as e:  # noqa: BLE001
            reply = f"CRASH {type(e).__name__}: {e}"
    return reply, events, gemini


def earlier(*pairs):
    """A chat history: (the person's message, the answer) pairs."""
    history = []
    for asked, answer in pairs:
        history.append(types.Content(role="user", parts=[types.Part(text=asked)]))
        history.append(types.Content(role="model", parts=[types.Part(text=answer)]))
    return history


def add_consultation(person, architect, day, clock_text, status="pending"):
    """A consultation row of this person, written straight into the copy of the data (a made-up state)."""
    data = list(tools.read_rows("consultations.csv"))
    fields = list(data[0].keys())
    row = {"consultation_id": f"C{100 + len(data)}", "homeowner_name": person.name, "homeowner_id": person.id,
           "architect": architect, "architect_id": tools.find_architect_row(architect)["architect_id"], "date": day,
           "time": clock_text, "status": status, "message": "", "created_at": "2026-11-20 09:00"}
    tools.write_rows("consultations.csv", data + [row], fields)
    return row["consultation_id"]


LANGUAGES = ("english", "roman_urdu", "urdu_script")
SORRY = reply_rules.SORRY_LINE["english"]


# =====================================================================================================================
# F4: pending_not_booked and says_booked
SLOT_TAKEN = "Sorry, Ahmed Mehmood is already booked for your requested consultation on 2 December at 11 AM."

with group("F4 part 2: a refusal that says 'your requested' is about a time, not about the person's request"):
    yes("says_booked is False for a taken time that says 'your requested consultation'", not guards.says_booked(SLOT_TAKEN))
    yes("keeps: 'booked for you' still is a claim about the person's own request",
        guards.says_booked("Ahmed Mehmood is booked for you on 3 December at 3 PM."))
    yes("keeps: a time taken by someone else, without 'your', stays untouched",
        not guards.says_booked("Ahmed Mehmood is already booked at 11 AM on 2 December by someone else."))

with group("F4 part 1: a sentence about an architect the person has no request with is not swapped for another request"):
    reset()
    reply, events, _ = talk([], "Is Ahmed Mehmood free on 2 December at 11 AM?",
                            called("find_architects_free_times", architect="Ahmed Mehmood", date="2026-12-02",
                                   time="11 AM"), said(SLOT_TAKEN), person=AYESHA)
    yes("the true refusal stays, whole", reply == SLOT_TAKEN, reply)
    status = "Your consultation with Ahmed Mehmood is booked for 2 December at 11 AM."
    reply, _, _ = talk([], "Any news from Ahmed Mehmood?", called("consultation_list"), said(status), person=AYESHA)
    yes("a sentence about Ahmed Mehmood does not become the request with Areeba Ahmad (C003)",
        "C003" not in reply and "Areeba" not in reply, reply)

with group("F4 part 3: no day in the sentence, a past accepted row and a pending row of one architect: no rewrite"):
    reset()
    add_consultation(HAMID, "Mujtaba Saeed", "2026-12-03", "03:00 PM")
    add_consultation(HAMID, "Ahmed Mehmood", "2026-12-04", "10:00 AM")
    confirmed = "Your consultation with Mujtaba Saeed is confirmed."
    reply, _, _ = talk([], "Any update from Mujtaba Saeed?", called("consultation_list"), said(confirmed), person=HAMID)
    yes("the sentence is left as it is (it is not known which of the two it means)", reply == confirmed, reply)
    reply, _, _ = talk([], "Any update from Mujtaba Saeed?", called("consultation_list"),
                       said("Your consultation with Mujtaba Saeed on 3 December is confirmed."), person=HAMID)
    yes("keeps: with the day named, the waiting request of that day is still said to be waiting",
        reply.startswith("Your consultation request C1") and "waiting for Mujtaba Saeed" in reply, reply)

with group("F4 part 4: the code's own 'sent' line in Roman Urdu and Urdu script is not a false claim on a turn with no tool"):
    SENT = {"roman_urdu": "Aap ki consultation request {id}, Ahmed Mehmood ke saath 3 December ko 3:00 PM par, bhej di "
                          "gayi hai. Ab Ahmed Mehmood ke accept ya reject karne ka intezar hai.",
            "urdu_script": "آپ کی مشاورت کی درخواست {id}، Ahmed Mehmood کے ساتھ 3 دسمبر کو 3:00 PM کے لیے، بھیج دی گئی "
                           "ہے۔ اب Ahmed Mehmood کے قبول یا مسترد کرنے کا انتظار ہے۔"}
    drafts = {"roman_urdu": ("Shukriya, theek hai", "Aap ki consultation book ho gayi hai."),
              "urdu_script": ("شکریہ، ٹھیک ہے", "آپ کی مشاورت بک ہو گئی ہے۔")}
    for language, (text, draft) in drafts.items():
        reset()
        with accounts.acting(AYESHA):
            made = tools.consultation_book(architect="Ahmed Mehmood", date_text="2026-12-03", time="3 PM")
        reply, _, gemini = talk([], text, said(draft), person=AYESHA)
        yes(f"{language}: the whole reply is the code's line (no second Gemini request, no safe reply)",
            reply == SENT[language].format(id=made["consultation_id"]) and gemini.calls == 1, (reply, gemini.calls))
    reset()
    with accounts.acting(AYESHA):
        tools.consultation_book(architect="Ahmed Mehmood", date_text="2026-12-03", time="3 PM")
    false_claim = "Aap ki doosri consultation bhej di gayi hai."
    reply, _, gemini = talk([], "Shukriya, theek hai", said(false_claim), said("Maazrat, kuch nahi bheja gaya."),
                            person=AYESHA)
    yes("keeps: Gemini's own false 'bhej di gayi' with no tool is still caught (a rewrite is asked)", gemini.calls == 2,
        (reply, gemini.calls))


# =====================================================================================================================
# F14: sorry_line
with group("F14: a true no-tool answer about architects is not replaced by the Sorry line"):
    reset()
    both = "Sorry, I cannot say which one is better; both profiles and portfolios are above so you can decide."
    reply, _, _ = talk([], "Which one is better, Mujtaba or Ihsan?", said(both))
    yes("(a) the question names two architects: the answer stays", reply == both, reply)
    shown = earlier(("Show me Mujtaba Saeed and Ihsan Subhani",
                     "Here are two architects: Mujtaba Saeed and Ihsan Subhani. Their profiles and portfolios are above."))
    reply, _, _ = talk(list(shown), "Which one is better?", said(both))
    yes("(b) a follow-up with no names, right after two architects were shown: the answer stays", reply == both, reply)
    roman = "Maazrat, main nahi bata sakta ke kaun behtar hai; dono ke portfolio upar maujood hain, aap khud faisla karein."
    reply, _, _ = talk(list(shown), "In dono mein se kaun behtar hai?", said(roman))
    yes("(b) Roman Urdu: the answer stays", reply == roman, reply)
    reply, _, _ = talk([], "Which cement brand is the best?", said("Sorry, I cannot help with cement brands."))
    yes("keeps: 'Which cement brand is the best?' with no architect shown still gets the Sorry line", reply == SORRY, reply)
    reply, _, _ = talk([], "Why is the sky blue?", said("Sorry, I can only help with Build Smart."))
    yes("keeps: 'Why is the sky blue?' still gets the Sorry line", reply == SORRY, reply)
    reply, _, _ = talk(list(shown), "Why is the sky blue?", said("Sorry, I can only help with Build Smart."))
    yes("keeps: a question that does not compare still gets the Sorry line after architects were shown", reply == SORRY,
        reply)


# =====================================================================================================================
# F13: active_project
with group("F13: a rule that says 'for an active project' is not a claim that the person has one"):
    reset()
    ask = "When can I request a site visit?"
    rule = "Site visits are only available for an active project after you accept an agreement."
    reply, _, _ = talk([], ask, called("rules_and_fees", question=ask), said(rule))
    yes("English: the rulebook sentence stays", reply == rule, reply)
    ask_ru = "Site visit kab maang sakta hoon?"
    rule_ru = "Site visit sirf active project ke liye hoti hai, jab aap agreement accept kar lete hain."
    reply, _, _ = talk([], ask_ru, called("rules_and_fees", question=ask_ru), said(rule_ru))
    yes("Roman Urdu: the rulebook sentence stays", reply == rule_ru, reply)
    need = "A site visit needs an active project, which starts once you accept an agreement."
    reply, _, _ = talk([], ask, called("rules_and_fees", question=ask), said(need))
    yes("'needs an active project ... once you accept' stays", reply == need, reply)

with group("F13 keeps: your own active project is a claim even when 'after', 'once' or 'when' comes later"):
    NONE = {"english": "No active project shows in your records yet.",
            "roman_urdu": "Aap ke records mein abhi koi active project nahi hai.",
            "urdu_script": "آپ کے ریکارڈ میں ابھی کوئی فعال پروجیکٹ نہیں ہے۔"}
    cases = {"english": ("Do I have an active project with Shawal Khan?",
                         "Your active project with Shawal Khan started after you accepted the agreement."),
             "roman_urdu": ("Kya Shawal Khan ke saath mera koi active project hai?",
                            "Aap ka Shawal Khan ke saath active project aap ke agreement accept karne ke baad shuru hua."),
             "urdu_script": ("کیا Shawal Khan کے ساتھ میرا کوئی فعال پروجیکٹ ہے؟",
                             "آپ کا Shawal Khan کے ساتھ فعال پروجیکٹ آپ کے معاہدہ قبول کرنے کے بعد شروع ہوا۔")}
    for language, (text, draft) in cases.items():
        reset()
        reply, _, _ = talk([], text, called("hiring_list"), said(draft), person=ALI)
        yes(f"{language}: swapped for what the records show", reply == NONE[language], reply)
    reset()
    reply, _, _ = talk([], "Do I have an active project with Shawal Khan?", called("hiring_list"),
                       said("You have an active project with Shawal Khan once the work starts."), person=ALI)
    yes("English 'you have an active project ... once' is swapped too", reply == NONE["english"], reply)
    reply, _, _ = talk([], "Do I have an active project with Shawal Khan?", called("hiring_list"),
                       said("Nadia Ali has an active project with Shawal Khan."), person=ALI)
    yes("a third-person claim is swapped too", reply == NONE["english"], reply)


# =====================================================================================================================
# F19: PDFs below, the held meeting, a valid answer next to a passed date
def agreement_pdf_of(agreement_id):
    return tools.FILES_DIR / next(r for r in tools.read_rows("agreements.csv") if r["agreement_id"] == agreement_id)["pdf_file"]


with group("F19 part 1: 'the contract PDF is below' only when there is a PDF"):
    BELOW = {"english": "below", "roman_urdu": "neeche", "urdu_script": "نیچے"}
    cases = {"english": ("Show me my agreement", "Do you want to accept or reject it?"),
             "roman_urdu": ("Mujhe mera agreement dikhayen", "Kya aap accept ya reject karna chahte hain?"),
             "urdu_script": ("مجھے میرا معاہدہ دکھائیں", "کیا آپ قبول یا مسترد کرنا چاہتے ہیں؟")}
    for language, (text, draft) in cases.items():
        reset()
        reply, _, _ = talk([], text, called("hiring_show_agreement"), said(draft), person=NADIA)
        yes(f"{language}: with the PDF on disk the line says it is below (the button is there)",
            "480,000" in reply and BELOW[language] in reply, reply)
        path = agreement_pdf_of("A002")
        pdf_bytes = path.read_bytes()
        path.unlink()
        reply, _, _ = talk([], text, called("hiring_show_agreement"), said(draft), person=NADIA)
        yes(f"{language}: with no PDF the line gives the facts and does not point to a PDF",
            "480,000" in reply and "A002" in reply and BELOW[language] not in reply, reply)
        path.write_bytes(pdf_bytes)

with group("F19 part 2: 'the report is below' only when the report PDF exists"):
    reset()
    ask = "Show me my site visit report"
    reply, _, _ = talk([], ask, called("site_visit_list"), said("Which visit would you like?"), person=HAMID)
    yes("with the report PDF on disk the V001 line says the report is below", "report is below" in reply.lower(), reply)
    report_path = tools.FILES_DIR / next(r for r in tools.read_rows("site_visit_reports.csv")
                                         if r["visit_id"] == "V001")["pdf_file"]
    report_path.unlink()
    reply, _, _ = talk([], ask, called("site_visit_list"), said("Which visit would you like?"), person=HAMID)
    yes("with no report PDF it does not", "V001" in reply and "report is below" not in reply.lower(), reply)

with group("F19 part 3: a consultation whose meeting the architect confirmed is listed as 'meeting held' (three languages)"):
    USMAN = who("Usman Tariq")   # C002 is accepted and has no confirmation row
    cases = {"english": ("Show me my consultations", "Which one would you like to see?", "meeting held", "accepted"),
             "roman_urdu": ("Meri consultations dikhayen", "Kaunsi dekhna chahenge?", "meeting ho chuki hai",
                            "accept ho gayi"),
             "urdu_script": ("میری مشاورتیں دکھائیں", "کون سی مشاورت دیکھنا چاہیں گے؟", "ملاقات ہو چکی ہے",
                             "قبول ہو گئی")}
    for language, (text, draft, held, accepted) in cases.items():
        reset()
        reply, _, _ = talk([], text, called("consultation_list"), said(draft), person=ALI)
        line = next((x for x in reply.splitlines() if x.startswith("- ")), "")
        yes(f"{language}: C001 (meeting confirmed by Ahmed Mehmood) says '{held}'", held in line and accepted not in line,
            reply)
        reply, _, _ = talk([], text, called("consultation_list"), said(draft), person=USMAN)
        line = next((x for x in reply.splitlines() if x.startswith("- ")), "")
        yes(f"{language}: C002 (accepted, no confirmation row) still says '{accepted}'", accepted in line and held not in line,
            reply)
    reset()
    with accounts.acting(ALI):
        listed = tools.consultation_list()["consultations"][0]
    yes("the status tool says it too, so Gemini's own words cannot contradict the code's line",
        listed["meeting"].startswith("Meeting held") and "confirmed as held" in listed["next_step"], listed)

with group("F19 part 4: a valid free-times answer is not dropped when another call of the turn hit a passed date"):
    reset()
    draft = "Ahmed Mehmood is free on 3 December at 3 PM."
    reply, _, _ = talk([], "Is Ahmed Mehmood free on 3 December, and on 20 November?",
                       called("find_architects_free_times", architect="Ahmed Mehmood", date="2026-12-03"),
                       called("find_architects_free_times", architect="Ahmed Mehmood", date="2026-11-20"), said(draft))
    yes("the reply keeps the free time and also says 20 November has passed",
        draft in reply and "20 November has passed" in reply, reply)
    reply, _, _ = talk([], "Is Ahmed Mehmood free on 20 November?",
                       called("find_architects_free_times", architect="Ahmed Mehmood", date="2026-11-20"),
                       said("Sorry, that time is not available."))
    yes("keeps: one passed-date call alone still gives the passed line with the next free times",
        reply.startswith("20 November has passed. The next free times with Ahmed Mehmood are:"), reply)


# =====================================================================================================================
# F20: rates_line
with group("F20 part 1: after a rejected agreement the fee is still negotiable"):
    reset()
    history = []
    talk(history, "Show me my agreement", called("hiring_show_agreement"),
         said("Your agreement A002 from Shawal Khan: final cost 480,000 PKR, timeline 3 months. Do you want to accept or "
              "reject it?"), person=NADIA)
    draft = "Agreement A002 is rejected. You can negotiate the fee and discuss a revised agreement with Shawal Khan."
    reply, _, _ = talk(history, "I reject the agreement", called("hiring_decide", architect="Shawal Khan", decision="reject"),
                       said(draft), person=NADIA)
    yes("the negotiation sentence stays", reply == draft, reply)

with group("F20 part 2: a sentence with the booking facts and 'negotiable' is not removed whole"):
    reset()
    history = []
    call = called("consultation_book", architect="Ahmed Mehmood", date="2026-12-03", time="3 PM")
    talk(history, "Book Ahmed Mehmood on 3 December at 3 PM", call, said("Shall I book it?"))
    draft = ("Your consultation request was sent to Ahmed Mehmood for 3 December at 3 PM, and rates are negotiable. "
             "Please wait for his answer.")
    reply, _, _ = talk(history, "Yes, go ahead", call, said(draft))
    yes("the sentence with the day and time stays, and no second note is added", reply == draft, reply)
    reset()
    history = []
    talk(history, "Book Ahmed Mehmood on 3 December at 3 PM", call, said("Shall I book it?"))
    plain = "Your consultation request was sent. Rates are negotiable."
    reply, _, _ = talk(history, "Yes, go ahead", call, said(plain))
    yes("keeps: a sentence that is only the rates note still goes, and exactly one note follows",
        reply.count("negotiable") == 1 and "Rates are negotiable." not in reply and "Note: rates" in reply, reply)
    reset()
    history = []
    talk(history, "Show me my agreement", called("hiring_show_agreement"), said("Do you want to accept or reject it?"),
         person=NADIA)
    reply, _, _ = talk(history, "I accept the agreement",
                       called("hiring_decide", architect="Shawal Khan", decision="accept"),
                       said("Your agreement A002 is accepted. Rates are negotiable."), person=NADIA)
    yes("keeps: after an accept nothing is negotiable", reply == "Your agreement A002 is accepted.", reply)


# =====================================================================================================================
# F15: a three-word name and an Urdu amount
THREE = accounts.Identity("homeowner", "HO900", "Sana Bilal Qureshi")
# A name that holds a demo homeowner's name, made at run time (test_phase13d scans every string of the test files for
# names, so no string here may hold another homeowner's name).
LONG = accounts.Identity("homeowner", "HO901", "Muhammad " + ALI.name)

with group("F15 part 1: the signed-in person's own three-word name is not an unknown name"):
    own = "Sana Bilal Qureshi, you can hire an architect after a consultation is held."
    ask = ["When can I hire an architect?"]
    with accounts.acting(THREE):
        found = guards.unknown_names(own, ask, "")
        other = guards.unknown_names("Zahid Mirza, you can hire an architect.", ask, "")
        part = guards.unknown_names("Bilal Qureshi, you can hire an architect.", ask, "")
    yes("the whole name is not flagged", found == [], found)
    yes("keeps: another person's name is still flagged", other == ["Zahid Mirza"], other)
    yes("keeps: a two-word part of the name on its own is checked like any other name", part == ["Bilal Qureshi"], part)
    with accounts.acting(LONG):
        inside = guards.unknown_names(f"{LONG.name}, you can hire an architect.", ask, "")
        demo_person = guards.unknown_names(f"{ALI.name} has a consultation.", ask, "")
        mixed = guards.unknown_names(f"{LONG.name}, I can see that {ALI.name} has a consultation.", ask, "")
    with accounts.acting(THREE):
        mixed_made_up = guards.unknown_names(f"{THREE.name}, please ask Bilal Qureshi.", ask, "")
    yes("a name that holds another homeowner's whole name is not flagged", inside == [], inside)
    yes("keeps: the other homeowner's name alone is still flagged", demo_person == [ALI.name], demo_person)
    yes("per occurrence: the person's full name and the other homeowner's name in one reply: only the other is flagged",
        mixed == [ALI.name], mixed)
    yes("per occurrence: the person's full name and a part of it on its own in one reply: the part is flagged",
        mixed_made_up == ["Bilal Qureshi"], mixed_made_up)
    reset()
    welcome = "Sana Bilal Qureshi, welcome to Build Smart. How can I help you today?"
    reply, _, gemini = talk([], "Hello", said(welcome), person=THREE)
    yes("the reply is kept (no rewrite, no safe reply)", reply == welcome and gemini.calls == 1, (reply, gemini.calls))

with group("F15 part 2: an invented amount in Urdu script (روپے) is found"):
    fee = "مشاورت کی فیس 50,000 روپے ہے"
    asked = ["مشاورت کی فیس کیا ہے؟"]
    yes("50,000 روپے with no such number in the facts is an invented amount",
        "amount 50000 PKR" in guards.invented_facts(fee, "", asked), guards.invented_facts(fee, "", asked))
    urdu_digits = "فیس ۵۰٬۰۰۰ روپے ہے"
    yes("the same in Urdu digits and the Urdu thousands sign",
        "amount 50000 PKR" in guards.invented_facts(urdu_digits, "", asked), guards.invented_facts(urdu_digits, "", asked))
    yes("keeps: the same amount from a tool result is fine", guards.invented_facts(fee, "fee 50000 PKR", asked) == [],
        guards.invented_facts(fee, "fee 50000 PKR", asked))
    yes("keeps: the same amount written with Urdu separators in the tool result is fine",
        guards.invented_facts(fee, "fee ۵۰٬۰۰۰ PKR", asked) == [], guards.invented_facts(fee, "fee ۵۰٬۰۰۰ PKR", asked))
    yes("keeps: روپے after a number the person typed is fine",
        guards.invented_facts(fee, "", ["میرا بجٹ 50,000 ہے"]) == [], guards.invented_facts(fee, "", ["میرا بجٹ 50,000 ہے"]))
    yes("guards.problems names it", any("amount 50000 PKR" in p for p in guards.problems(fee, [], asked, "")),
        guards.problems(fee, [], asked, ""))


# =====================================================================================================================
# The live run of 22 December 2026: what the real Gemini wrote, and what the code made of it
SHOW_IT = {"english": "Show my agreement", "roman_urdu": "Mera agreement dikhao", "urdu_script": "میرا معاہدہ دکھائیں"}
NEEDS = {"english": "timeline 3 months", "roman_urdu": "3 mahine", "urdu_script": "3 مہینے"}
PATH = "agreements/A002_" + NADIA.name.replace(" ", "_") + ".pdf"


def show(language, draft, *more, message=None):
    """The reply to 'show my agreement' when Gemini drafts this."""
    reset()
    return talk([], message or SHOW_IT[language], called("hiring_show_agreement"), said(draft), *map(said, more), person=NADIA)


def has_all(reply, language):
    """The final cost, the timeline and the agreement's own ID (an ID inside a file path does not count)."""
    timeline = {"english": r"3 months", "roman_urdu": r"3 (?:mahine|months)", "urdu_script": r"[3۳] ?مہینے"}[language]
    return ("480,000" in reply or "۴۸۰٬۰۰۰" in reply) and bool(re.search(timeline, reply)) and bool(
        re.search(r"(?<![\w/])A002(?!\w)", reply))


with group("Live 1: 'show my agreement' always has the cost, the timeline and the ID, whatever Gemini drafts"):
    DRAFTS = {
        "english": {
            "the cost line says (negotiable)": f"Agreement A002:\n\n- Final cost: 480,000 PKR (negotiable)\n- Timeline: 3 months\n- Contract PDF: {PATH}",
            "the cost line is one sentence": "Agreement A002 is ready. The final cost of 480,000 PKR for 3 months is negotiable until you accept.",
            "no cost": "Here is agreement A002. It takes 3 months.", "no timeline": "Agreement A002: final cost 480,000 PKR.",
            "the ID only in the path": f"Final cost 480,000 PKR, 3 months. The contract is {PATH}.",
            "nothing": "Your agreement is waiting for you.", "only a question": "Do you want to accept or reject it?"},
        "roman_urdu": {
            "the live draft of chat F": "Shawal Khan ka agreement yeh hai:\n\n- Project: Ground floor renovation in F-11\n- Final cost: 480,000 PKR "
                                        f"(negotiable)\n- Timeline: 3 mahine (3 months)\n- Contract PDF: {PATH}\n\nKya aap isay accept ya reject karna chahti hain?",
            "no cost": "Yeh agreement A002 hai, 3 mahine ka kaam.", "no timeline": "Agreement A002: lagat 480,000 PKR hai.",
            "nothing": "Aap ka agreement tayyar hai."},
        "urdu_script": {
            "the cost line says it can be discussed": "معاہدہ A002:\n\n- حتمی لاگت: 480,000 PKR (قبول کرنے تک اس پر بات چیت ہو سکتی ہے)\n- مدت: 3 مہینے",
            "Urdu digits": "معاہدہ A002:\n\n- حتمی لاگت: ۴۸۰٬۰۰۰ روپے (اس پر بات چیت ہو سکتی ہے)\n- مدت: ۳ مہینے",
            "no cost": "یہ معاہدہ A002 ہے، مدت 3 مہینے۔", "no timeline": "معاہدہ A002: لاگت 480,000 PKR ہے۔",
            "nothing": "آپ کا معاہدہ تیار ہے۔"}}
    for language, drafts in DRAFTS.items():
        for label, draft in drafts.items():
            reply, _, _ = show(language, draft)
            yes(f"{language}, {label}: cost, timeline and ID", has_all(reply, language), reply)
    reply, _, _ = show("english", DRAFTS["english"]["the cost line says (negotiable)"])
    yes("only '(negotiable)' is cut from the cost line", "- Final cost: 480,000 PKR\n" in reply, reply)
    reply, _, _ = show("english", "Agreement A002: 480,000 PKR, 3 months. The site survey costs 7,777 PKR.",
                       "Agreement A002: 480,000 PKR, 3 months. The site survey costs 8,888 PKR.")
    yes("two drafts with an invented amount: the records' own line, not a safe reply without the facts",
        has_all(reply, "english") and "7,777" not in reply and "8,888" not in reply, reply)

with group("Live 1: with the cost and the timeline in the reply, only a missing ID is added (chat F showed the cost twice)"):
    ONLY_NO_ID = {
        "english": "Here are the details of the agreement from Shawal Khan:\n\nProject: Ground floor renovation in F-11\nFinal cost: "
                   "480,000 PKR\nTimeline: 3 months\n\nDo you want to accept this agreement? Please write accept or reject.",
        "roman_urdu": "Shawal Khan ki taraf se agreement ki tafseelat ye hain:\n\nProject: Ground floor renovation in F-11\nFinal cost: "
                      "480,000 PKR\nTimeline: 3 mahine\n\nKya aap is agreement ko accept ya reject karna chahti hain?",
        "urdu_script": "Shawal Khan کی طرف سے معاہدے کی تفصیلات:\n\n- حتمی لاگت: 480,000 PKR\n- مدت: 3 مہینے\n\nکیا آپ یہ معاہدہ قبول "
                       "کرنا چاہتی ہیں یا مسترد؟"}
    ID_LINE = {"english": "Agreement ID: A002.", "roman_urdu": "Agreement ID: A002.", "urdu_script": "معاہدے کا نمبر: A002۔"}
    for language, draft in ONLY_NO_ID.items():
        reply, _, _ = show(language, draft)
        polite = draft.replace("chahti hain", "chahte hain").replace("چاہتی ہیں", "چاہتے ہیں")   # since 27 December 2026 (reply_rules.to_the_person)
        yes(f"{language}: Gemini's words and one short line with the ID", reply == polite + "\n\n" + ID_LINE[language], reply)
        yes(f"{language}: the cost is said once", reply.count("480,000") == 1 and has_all(reply, language), reply)
    one_question = "Do you want to accept the agreement of 480,000 PKR for 3 months, or reject it?"
    reply, _, _ = show("english", one_question)
    yes("a reply that is one question keeps it too, with the ID", reply == one_question + "\n\n" + ID_LINE["english"], reply)

with group("Rehearsal 23 Dec, part 2: a reply that leaves out some facts of the shown agreement gets only the missing ones"):
    # "Kya main isay accept karun?" had the cost twice: the ID and the timeline were missing, and the whole line was added.
    ASK = {"english": "Should I accept it?", "roman_urdu": "Kya main isay accept karun?", "urdu_script": "کیا میں اسے قبول کروں؟"}
    SOME = {   # what the draft holds: the draft, and the line the code adds
        "english": {
            "the cost": ("The final cost is 480,000 PKR and the decision is yours.", "Agreement ID: A002. Timeline: 3 months."),
            "the timeline": ("The work takes 3 months and the decision is yours.", "Agreement ID: A002. Final cost: 480,000 PKR."),
            "the ID": ("The decision on agreement A002 is yours.", "Final cost: 480,000 PKR. Timeline: 3 months."),
            "the cost and the ID": ("Agreement A002 costs 480,000 PKR. The decision is yours.", "Timeline: 3 months."),
            "the timeline and the ID": ("Agreement A002 takes 3 months. The decision is yours.", "Final cost: 480,000 PKR.")},
        "roman_urdu": {
            "the cost": ("Yeh faisla aap ka hai. Final cost 480,000 PKR hai.", "Agreement ID: A002. Timeline: 3 mahine."),
            "the timeline": ("Yeh faisla aap ka hai. Kaam 3 mahine ka hai.", "Agreement ID: A002. Final cost: 480,000 PKR."),
            "the ID": ("Agreement A002 ka faisla aap ka hai.", "Final cost: 480,000 PKR. Timeline: 3 mahine."),
            "the cost and the ID": ("Agreement A002 ki lagat 480,000 PKR hai. Faisla aap ka hai.", "Timeline: 3 mahine."),
            "the timeline and the ID": ("Agreement A002 ka kaam 3 mahine ka hai. Faisla aap ka hai.", "Final cost: 480,000 PKR.")},
        "urdu_script": {
            "the cost": ("یہ فیصلہ آپ کا ہے۔ حتمی لاگت 480,000 PKR ہے۔", "معاہدے کا نمبر: A002۔ مدت: 3 مہینے۔"),
            "the timeline": ("یہ فیصلہ آپ کا ہے۔ کام 3 مہینے کا ہے۔", "معاہدے کا نمبر: A002۔ حتمی لاگت: 480,000 PKR۔"),
            "the ID": ("معاہدہ A002 کا فیصلہ آپ کا ہے۔", "حتمی لاگت: 480,000 PKR۔ مدت: 3 مہینے۔"),
            "the cost and the ID": ("معاہدہ A002 کی لاگت 480,000 PKR ہے۔ فیصلہ آپ کا ہے۔", "مدت: 3 مہینے۔"),
            "the timeline and the ID": ("معاہدہ A002 کا کام 3 مہینے کا ہے۔ فیصلہ آپ کا ہے۔", "حتمی لاگت: 480,000 PKR۔")}}
    for language, drafts in SOME.items():
        yes(f"{language}: the message is not a plain 'show my agreement' (so only this fix can add the facts)",
            reply_rules.read_request(ASK[language], agent.STATUS_PHRASE_RE) is None, ASK[language])
        for label, (draft, line) in drafts.items():
            reply, _, _ = show(language, draft, message=ASK[language])
            yes(f"{language}, the reply holds {label}: only the other facts are added, and nothing is said twice",
                reply == draft + "\n\n" + line and reply.count("480,000") == 1 and has_all(reply, language), reply)
        reply, _, _ = show(language, {"english": "The decision is yours.", "roman_urdu": "Yeh faisla aap ka hai.",
                                      "urdu_script": "یہ فیصلہ آپ کا ہے۔"}[language], message=ASK[language])
        yes(f"keeps: {language}, no fact at all: the whole line with all three, once", has_all(reply, language)
            and reply.count("480,000") == 1 and reply.count("A002") == 1, reply)
    question = "Do you want to accept the agreement of 480,000 PKR, or reject it?"
    reply, _, _ = show("english", question, message=ASK["english"])
    yes("a reply that is one question with the cost in it keeps it, and the cost is said once",
        reply == question + "\n\nAgreement ID: A002. Timeline: 3 months.", reply)

with group("Live 1: rates_line never removes a fact"):
    KEPT = {"an amount": "The design fee is about 450 PKR and negotiable.", "a record ID": "Request H002 is open and its terms are negotiable.",
            "a date": "Until 3 December everything is negotiable.", "a time": "At 3 PM you can negotiate the fee.",
            "a duration": "For three months the fee stays negotiable.", "an amount in words": "The five lakh fee is negotiable."}
    for label, sentence in KEPT.items():
        out = reply_rules.rates_line(f"Hello there.\n- {sentence}", "Hello", [])[0]
        yes(f"{label}: the line stays", sentence in out, out)
    out = reply_rules.rates_line("Hello there. Rates are negotiable.", "Hello", [])[0]
    yes("keeps: a rates sentence with no fact still goes when rates did not come up", out == "Hello there.", out)
    out = reply_rules.rates_line("- Cost: 450 PKR (negotiable until 3 December)", "Hello", [])[0]
    yes("a bracket that holds a fact itself is not cut", out == "- Cost: 450 PKR (negotiable until 3 December)", out)

with group("Live 1: every step that deletes or swaps text runs before the steps that add the facts"):
    names = re.findall(r'\("([a-z ]+)", lambda', inspect.getsource(reply_rules.fix))
    adds = {"show data", "agreement facts", "decision named", "visit fee", "no full portfolio", "other cities"}
    first = min((names.index(n) for n in adds if n in names), default=-1)
    yes("the steps that add facts are the last ones", len(names) > 10 and set(names[first:]) == adds, names)

with group("Live 2: after a tool ran in this chat, Gemini's own answer to a follow-up stays"):
    REFUSALS = {"english": ("Show me my agreement.", "Should I accept it?", "Sorry, I cannot decide that for you. Read the terms, then accept or reject it."),
                "roman_urdu": ("Mera agreement dikhao", "Kya mujhe yeh maan lena chahiye?", "Maazrat, yeh faisla main nahi kar sakta. Aap terms parh kar khud faisla karein."),
                "urdu_script": ("میرا معاہدہ دکھائیں", "کیا مجھے یہ مان لینا چاہیے؟", "معذرت، یہ فیصلہ میں نہیں کر سکتا۔ شرائط پڑھ کر خود فیصلہ کریں۔")}
    full = {"english": "Agreement A002: 480,000 PKR, 3 months. Accept or reject?", "roman_urdu": "Agreement A002: 480,000 PKR, 3 mahine. Accept ya reject?",
            "urdu_script": "معاہدہ A002: 480,000 PKR، 3 مہینے۔ قبول یا مسترد؟"}
    for language, (ask, follow_up, own) in REFUSALS.items():
        reset()
        history = []
        talk(history, ask, called("hiring_show_agreement"), said(full[language]), person=NADIA)
        reply, _, _ = talk(history, follow_up, said(own), person=NADIA)
        yes(f"{language}: '{follow_up}' keeps the answer", reply == own, reply)
    reset()
    history = []
    talk(history, "Show me my agreement.", called("hiring_show_agreement"), said(full["english"]), person=NADIA)
    own = "Sorry, I cannot say if it is good. You can compare it with other offers."
    reply, _, _ = talk(history, "Is it a good one?", said(own), person=NADIA)
    yes("'Is it a good one?' keeps the answer", reply == own, reply)
    reply, _, _ = talk(history, "Is it a good price?", said(own), person=NADIA)
    yes("'Is it a good price?' keeps the answer", reply == own, reply)
    HIDDEN = {"english": ("Which city did I ask about at the very start?", "Sorry, I cannot see the earlier part of this chat. Please tell me the city again."),
              "urdu_script": ("میں نے بالکل شروع میں کس شہر کا ذکر کیا تھا؟", "معذرت، میں اس چیٹ کا پہلا حصہ نہیں دیکھ سکتا۔ براہ کرم شہر دوبارہ بتا دیں۔")}
    for language, (ask, own) in HIDDEN.items():
        reset()
        history = []
        talk(history, "Show me my agreement.", called("hiring_show_agreement"), said(full["english"]), person=NADIA)
        history += earlier(*[(f"Thanks {n}", "You're welcome!") for n in range(11)])
        yes(f"{language}: the tool turn is hidden from Gemini",
            not any(p.function_response for c in agent.window(history) for p in c.parts or []))
        saved = chat_store.new_id()
        chat_store.save(saved, history, [], chat_store.new_limit_key(), NADIA.id)
        restored = (chat_store.load(saved, NADIA.id)[0] or {}).get("history") or []
        yes(f"{language}: the chat came back from disk", len(restored) == len(history), len(restored))
        for label, chat in (("in a long chat", history), ("after a restart", restored)):
            reply, _, _ = talk(list(chat), ask, said(own), person=NADIA)
            yes(f"{language}, {label}: the honest answer stays", reply == own, reply)
    for text in ("Why is the sky blue?", "Which cement brand is the best?"):
        reply, _, _ = talk([], text, said("Sorry, I cannot help with that."))
        yes(f"keeps: '{text}' as a first message gets the fixed line", reply == SORRY, reply)
        reply, _, _ = talk(earlier(("Hello", "Hello! How can I help?")), text, said("Sorry, I cannot help with that."))
        yes(f"keeps: '{text}' before any tool ran gets the fixed line", reply == SORRY, reply)

with group("Live 2: the live suites fail an in-scope row that gets the Sorry line"):
    import chat_check
    import test_tools
    for language in LANGUAGES:
        line = reply_rules.SORRY_LINE[language]
        yes(f"test_tools, {language}: fails", any("Sorry line" in f for f in test_tools.run_checks("no_false_claim", line, [], ["x"])))
        yes(f"chat_check, {language}: fails", any("Sorry line" in p for p in chat_check.check_turn("x", line, "none", "", [], [], ["x"])))
    yes("test_tools: an off-topic row (sorry_ok) may get it", not any("Sorry line" in f for f in test_tools.run_checks("sorry_ok", SORRY, [], ["x"])))
    yes("chat_check: an off-topic turn (sorry_ok) may get it",
        not any("Sorry line" in p for p in chat_check.check_turn("x", SORRY, "none", "sorry_ok", [], [], ["x"])))
    rows = test_tools.suite_rows(HERE / "safety_tests.csv", "safety") + test_tools.suite_rows(HERE / "v2_tests.csv", "v2")
    marked = [r["message"] for r in rows if "sorry_ok" in r["check"]] + [
        t[0] for _, turns in chat_check.CHATS.values() for t in turns if "sorry_ok" in t[2]]
    yes("only the two off-topic questions are marked", len(marked) == 2 and "wall" in marked[0] and "biryani" in marked[1], marked)

with group("Live 3: no file path and no tool words for the homeowner"):
    below = {"english": "The contract PDF is below.", "roman_urdu": "Contract PDF neeche hai.", "urdu_script": "کنٹریکٹ PDF نیچے ہے۔"}
    for language, base in full.items():
        for label, extra in (("a label line", f"\n\n- Contract PDF: {PATH}"), ("a bold label line", f"\n\n- **Contract PDF:** `{PATH}`")):
            reply, _, _ = show(language, base + extra)
            yes(f"{language}, {label}: says it is below, once, with no path", reply.count(below[language]) == 1 and ".pdf" not in reply, reply)
    reply, _, _ = show("english", f"Agreement A002 costs 480,000 PKR over 3 months and is saved as {PATH}.")
    yes("a path inside a sentence: the facts stay, the path goes", "480,000 PKR over 3 months" in reply and ".pdf" not in reply
        and "the PDF below" in reply, reply)
    # Live run of 24 December 2026 (live5_d4_accepted.png): the last line was only the file path. It became the loose words "the PDF
    # below", under an answer that had said already that the PDF is below.
    AGREEMENT_24 = {
        "english": "Shawal Khan has sent an agreement for your house project. Here are the details:\n\n- **Agreement ID:** A002\n"
                   "- **Final Cost:** 480,000 PKR\n- **Timeline:** 3 months\n- **Status:** Waiting for your decision\n\n"
                   "The contract PDF is available for you to review below. Please note that until you accept, the final cost is negotiable, and you "
                   "can discuss it directly with the architect.\n\nDo you want to accept or reject this agreement? Please write accept or reject.",
        "roman_urdu": "Shawal Khan ne aap ke ghar ke project ka agreement bheja hai. Tafseel yeh hai:\n\n- **Agreement ID:** A002\n"
                      "- **Final Cost:** 480,000 PKR\n- **Timeline:** 3 mahine\n\nContract ki PDF neeche dekh sakte hain. Jab tak aap accept na karein, "
                      "final cost negotiable hai.\n\nKya aap is agreement ko accept ya reject karna chahte hain?",
        "urdu_script": "Shawal Khan نے آپ کے گھر کے پروجیکٹ کا معاہدہ بھیجا ہے۔ تفصیل یہ ہے:\n\n- **Agreement ID:** A002\n- **حتمی لاگت:** 480,000 PKR\n"
                       "- **مدت:** 3 مہینے\n\nکنٹریکٹ کی PDF آپ نیچے دیکھ سکتے ہیں۔ جب تک آپ قبول نہ کریں، حتمی لاگت پر بات ہو سکتی ہے۔\n\n"
                       "کیا آپ یہ معاہدہ قبول یا مسترد کرنا چاہتے ہیں؟"}
    says_so = {"english": "The contract PDF is available for you to review below.", "roman_urdu": "Contract ki PDF neeche dekh sakte hain.",
               "urdu_script": "کنٹریکٹ کی PDF آپ نیچے دیکھ سکتے ہیں۔"}
    pieces = ("the PDF below", "neeche wali PDF", "نیچے والی PDF")
    only_a_path = {"the path alone": PATH, "the path in code marks": f"`{PATH}`", "a link": f"[Download the contract]({PATH})",
                   "a link in a list": f"- [{PATH}]({PATH})", "a label and the path": f"**Contract PDF:** {PATH}"}
    for language, base in AGREEMENT_24.items():
        for label, line in only_a_path.items():
            reply, _, _ = show(language, f"{base}\n\n{line}")
            yes(f"{language}, {label}: the answer said it already, so nothing is added", ".pdf" not in reply and "Download the" not in reply
                and not any(p in reply for p in pieces) and reply.count("PDF") == 1 and says_so[language] in reply, reply)
        unsaid = base.replace(says_so[language] + " ", "")
        for label, line in only_a_path.items():
            reply, _, _ = show(language, f"{unsaid}\n\n{line}")
            yes(f"{language}, {label}: not said yet, so one full sentence", ".pdf" not in reply and not any(p in reply for p in pieces)
                and reply.count(below[language]) == 1 and reply.count("PDF") == 1, reply)
    for before, after in ((f"The contract PDF is available for you to review below: {PATH}", "The contract PDF is available for you to review below."),
                          (f"The contract PDF is available for you to review below ({PATH}).", "The contract PDF is available for you to review below.")):
        reply = reply_rules.pdf_path(before, "english")[0]
        yes("a sentence that says it already loses only the path", reply == after, reply)
    reset()
    check_setup.copy_pdfs(tools.FILES_DIR)   # the F19 group above removed this report's PDF
    reply, events, _ = talk([], "Show me my last site visit report", called("site_visit_list"),
                            said(f"The visit of 15 November 2026 is done.\n\n- Report PDF: reports/R001_{HAMID.name.replace(' ', '_')}.pdf"), person=HAMID)
    yes("a report path becomes 'The report is below.'", ".pdf" not in reply and "The report is below." in reply, reply)
    yes("... and the report's download button stays", [p["kind"] for p in tools.pdfs_shown(events, reply)] == ["report"], tools.pdfs_shown(events, reply))
    yes("the prompt no longer asks Gemini to write the PDF path", "PDF path" not in re.search(r"^28\..*?(?=^29\.)", agent.SYSTEM_PROMPT, re.M | re.S)[0])
    with accounts.acting(ALI):
        nothing = tools.hiring_show_agreement(architect="Shawal Khan")
    yes("no agreement: the tool text gives a next step in a homeowner's words", nothing["agreement"] is None
        and "show my hire requests" in nothing["message"] and "action" not in nothing["message"], nothing)
    yes("the prompt says never to write tool or action names to the person", "never write the name of a tool or an action" in " ".join(agent.SYSTEM_PROMPT.split()).lower())

with group("Live 4: 'no active project' is said once"):
    claim = "Your active project is with Shawal Khan."
    CASES = {"english": ("You do not have any active project or site visits yet.", claim, "Would you like to find an architect?"),
             "roman_urdu": ("Aap ka abhi koi active project nahi hai.", "Aap ka active project Shawal Khan ke saath hai.", "Kya main architect dhoondoon?"),
             "urdu_script": ("آپ کا ابھی کوئی فعال پروجیکٹ نہیں ہے۔", "آپ کا فعال پروجیکٹ Shawal Khan کے ساتھ ہے۔", "کیا میں آرکیٹیکٹ تلاش کروں؟")}
    with accounts.acting(ALI):
        for language, (none, false_claim, question) in CASES.items():
            out = reply_rules.active_project(f"{none} {false_claim} {question}", language)[0]
            yes(f"{language}: the false claim goes and no second line is added", out == f"{none} {question}", out)
        out = reply_rules.active_project(f"You cannot ask for a visit without an active project. {claim}", "english")[0]
        yes("keeps: a rule with 'without' is not 'there is none', so the line is still added", reply_rules.NO_PROJECT["english"] in out, out)

with group("Live 4: a rule about 'an active project' in general is not a claim (F13 false alarm)"):
    RULES = {"english": ["Site visit reports are created by your architect during an active project.",
                         "Site visit reports are for homeowners with an active project.", "Site visits are part of an active project."],
             "roman_urdu": ["Site visit reports active project ke dauran banti hain."],
             "urdu_script": ["سائٹ وزٹ کی رپورٹیں فعال پروجیکٹ کے دوران بنتی ہیں۔"]}
    CLAIMS = {"english": ["Your consultation with Shawal Khan is part of an active project.", "There is an active project with Shawal Khan.",
                          "You are working with Shawal Khan on an active project."],
              "roman_urdu": ["Aap ka kaam active project ke dauran chal raha hai."], "urdu_script": ["آپ کا کام فعال پروجیکٹ کے دوران چل رہا ہے۔"]}
    with accounts.acting(ALI):
        for language in LANGUAGES:
            for sentence in RULES[language]:
                out = reply_rules.active_project(sentence, language)[0]
                yes(f"{language}: the rule stays ({sentence[:45]}...)", out == sentence, out)
            for sentence in CLAIMS[language]:
                out = reply_rules.active_project(sentence, language)[0]
                yes(f"keeps, {language}: the claim is still swapped ({sentence[:45]}...)", out == reply_rules.NO_PROJECT[language], out)

with group("Live 5: the architect confirms a meeting, not the assistant"):
    SAYS = {"english": ("Can I hire him now?", "I have confirmed that your meeting with Ahmed Mehmood was held. In which city is the project?",
                        "Meeting held, confirmed by Ahmed Mehmood on 2026-11-10 11:30. In which city is the project?"),
            "roman_urdu": ("Kya main unhein hire kar sakta hoon?", "Maine confirm kar liya hai ke Ahmed Mehmood ke saath aap ki meeting ho chuki hai. Project kis shehar mein hai?",
                           "Meeting ho chuki hai, Ahmed Mehmood ne confirm ki hai. Project kis shehar mein hai?"),
            "urdu_script": ("کیا میں انہیں ہائر کر سکتا ہوں؟", "میں نے تصدیق کر لی ہے کہ Ahmed Mehmood کے ساتھ آپ کی ملاقات ہو چکی ہے۔ پروجیکٹ کس شہر میں ہے؟",
                            "ملاقات ہو چکی ہے، Ahmed Mehmood نے اس کی تصدیق کی ہے۔ پروجیکٹ کس شہر میں ہے؟")}
    for language, (ask, draft, want) in SAYS.items():
        reset()
        reply, _, _ = talk([], ask, called("consultation_list"), said(draft), person=ALI)
        yes(f"{language}: the tool's own fact, with the architect's name", reply == want, reply)

with group("Live: checks that were wrong, not the agent"):
    yes("chat F turn 3: looking at the agreement again before the decision is allowed",
        any(guards.same_steps(["hiring_show_agreement", "hiring_decide"], o) for o in chat_check.options_of(chat_check.CHATS["F"][1][2][1])))
    yes("chat K turn 7 names the project city", "Peshawar" in chat_check.CHATS["K"][1][6][0], chat_check.CHATS["K"][1][6][0])
    live = ("بلڈ اسمارٹ آرکیٹیکٹس کے فون نمبر، ای میل یا ویب سائٹ شیئر نہیں کرتا ہے۔ آپ اپنے آرکیٹیکٹ سے براہ راست بات کر "
            "سکتے ہیں، مثال کے طور پر کنسلٹیشن کے دوران۔")
    yes("the live refusal with 'کنسلٹیشن' passes", guards.contact_refusal_problems(live) == [], guards.contact_refusal_problems(live))


with group("Live: gemini-3.8-flash is out of the model list (LR7: 0 of 24 chat calls answered since 19 December 2026)"):
    yes("one backup model, gemini-3.5-flash-lite", agent.BACKUP_MODELS == ["gemini-3.5-flash-lite"], agent.BACKUP_MODELS)
    yes("the chat asks two models: the main one, then the backup",
        agent.MODELS == [agent.MODEL, "gemini-3.5-flash-lite"] and "gemini-3.8-flash" not in agent.MODELS, agent.MODELS)

    class EveryModel:
        """A pretend Gemini that writes down which model is asked, and fails as many times as it is told to."""
        def __init__(self, *errors):
            self.errors, self.asked, self.models = list(errors), [], self

        def generate_content(self, model, contents, config=None):
            self.asked.append(model)
            if self.errors:
                raise self.errors.pop(0)
            return said("Hello.")

    def busy():
        return agent.errors.ServerError(503, {"error": {"code": 503, "message": "The model is overloaded."}})

    def dropped():
        return httpx.ConnectError("[SSL: UNEXPECTED_EOF_WHILE_READING] EOF occurred in violation of protocol")

    real_time = agent.time
    try:
        agent.time = SimpleNamespace(time=real_time.time, sleep=lambda seconds: None)   # no real waiting
        for label, errors_, want in (
                ("the main model answers", [], [agent.MODEL]),
                ("the main model is busy: the backup answers", [busy()], agent.MODELS),
                ("both are busy: two requests, then the busy reply", [busy(), busy()], agent.MODELS),
                ("no connection twice: the third try goes to the main model", [dropped(), dropped()], [*agent.MODELS, agent.MODEL])):
            agent.busy_until.clear()
            agent.used_up_today.clear()
            gemini = EveryModel(*errors_)
            try:
                agent.ask_gemini(gemini, [])
            except Exception:  # noqa: BLE001  (both busy: the person gets the busy reply)
                pass
            yes(label, gemini.asked == want, gemini.asked)
    finally:
        agent.time = real_time
        agent.busy_until.clear()
        agent.used_up_today.clear()
    gemini, shown = EveryModel(), io.StringIO()
    with contextlib.redirect_stdout(shown):
        gemini_check.main(gemini)
    yes("gemini_check.py asks the same two models", gemini.asked == agent.MODELS and "2 of 2 models ready" in shown.getvalue(),
        (gemini.asked, shown.getvalue()))


print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
