# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
What the instructor asked for in class on 24 December 2026, part 1. No Gemini, no API key.

    uv run test_class_points.py            every group
    uv run test_class_points.py 6 1        only the groups of points 6 and 1

Point 6: the agent never fills in the project's city or its kind. In class, in a new chat, "i want to hire her for a porject"
became "Residential project, Islamabad" (the city of the person's account); the project was in Clifton, Karachi.
Point 1: the admin reminds the person a late item waits for. Point 7: Needs attention says what it is, in three groups.
Point 3: an update leads to its place. Point 4: My chats. Point 5: "the meeting was held". Point 2: usage in money.
Point 8: what was left over from the security task.

Everything here is made up and runs in a temporary copy of the demo data.
"""
import contextlib
import csv
import json
import os
import re
import shutil
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

import console

console.utf8_output()
HERE = Path(__file__).parent
import check_setup  # noqa: E402

work = check_setup.isolate("class_points")
os.environ["BUILD_SMART_TODAY"] = "2026-12-24"
os.environ["BUILD_SMART_TEST_NO_BURST"] = "1"
os.environ["BUILD_SMART_EMBEDDINGS"] = "off"
os.environ["GEMINI_API_KEY"] = ""
import limits  # noqa: E402
for limit_name in limits.SETTING_NAMES:
    os.environ[limit_name] = "1000000"

import accounts  # noqa: E402
import agent  # noqa: E402
import architect  # noqa: E402
import learning  # noqa: E402
import tools  # noqa: E402
import updates  # noqa: E402
from google.genai import types  # noqa: E402
from streamlit.testing.v1 import AppTest  # noqa: E402

learning.LEARNING_DIR = work / "learning"
DATA = work / "data"
LANGUAGES = ("english", "roman_urdu", "urdu_script")
passed = failed = 0
WANTED = set(sys.argv[1:])   # the points to run; none means all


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


def point(number) -> bool:
    return not WANTED or str(number) in WANTED


ALI, DANISH, HAMID, ZAINAB, NADIA, KAMAL = (check_setup.as_homeowner(name) for name in (
    "Ali Khan", "Danish Mirza", "Hamid Raza", "Zainab Iqbal", "Nadia Ali", "Kamal Shah"))
AREEBA, AHMED, SHAWAL, SALMAN, MISBAH = (check_setup.as_architect(name) for name in (
    "Areeba Ahmad", "Ahmed Mehmood", "Shawal Khan", "Salman Ahmed", "Misbahud Din"))
ADMIN = accounts.Identity("admin", "admin", "Admin")


def reset():
    """The demo story moved to the test's day. After the first time from a copy: a real reset also makes the PDFs again."""
    copy = work / "records_of_today"
    if copy.exists():
        for path in tools.DATA_DIR.iterdir():
            if path.is_file():
                path.unlink()
        shutil.copytree(copy, tools.DATA_DIR, dirs_exist_ok=True)
    else:
        tools.reset_demo_data(move_to_today=True)
        shutil.copytree(tools.DATA_DIR, copy)
    shutil.rmtree(tools.DATA_DIR / "chats", ignore_errors=True)
    agent.busy_until.clear()
    agent.used_up_today.clear()


def does(person, action, *args, **more):
    """One of the app's own functions, as this person."""
    with accounts.acting(person):
        return action(*args, **more)


def rows(name, **match):
    return [r for r in tools.read_rows(name) if all(r.get(k) == v for k, v in match.items())]


def change(name, match: dict, **values):
    """Test setup: change one record in the copy, as an editor would."""
    found = tools.read_rows(name)
    for row in found:
        if all(row.get(k) == v for k, v in match.items()):
            row.update(values)
    tools.write_rows(name, found, tools.records.columns_of(tools.DATA_DIR, name))


def said(text):
    return types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(
        role="model", parts=[types.Part(text=text)]))])


STEP_CALLS = {tools.step_name(tool, action): (tool, action)
              for tool, actions in tools.ACTIONS.items() for action in actions}


def called(name, **args):
    tool, action = STEP_CALLS.get(name, tuple(name.split("_", 1)) if "_" in name else (name, ""))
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


def talk(text, *answers, person=DANISH, history=None, confirm=True, **extra):
    """One message to the real agent: (reply, events, the pretend Gemini, the chat memory)."""
    events, history = [], [] if history is None else history
    gemini = Scripted(*answers)
    with accounts.acting(person):
        try:
            reply = agent.chat_turn(gemini, history, text, events=events, confirm_writes=confirm, show_tools=False, **extra)
        except Exception as e:  # noqa: BLE001
            reply = f"CRASH {type(e).__name__}: {e}"
    return reply, events, gemini, history


def card_of(events):
    return next((e["result"]["pending"] for e in events if e["result"].get("needs_confirmation")), None)


def last_said(history):
    return "".join(p.text or "" for p in (history[-1].parts or [])) if history else ""


def forced_only(config, tool, action):
    """The request made Gemini call exactly this tool, with only this action."""
    calling = config.tool_config.function_calling_config if config.tool_config else None
    declared = [d for t in (config.tools or []) for d in t.function_declarations]
    return bool(calling and calling.mode == "ANY" and list(calling.allowed_function_names or []) == [tool]
                and [d.name for d in declared] == [tool]
                and list(declared[0].parameters.properties["action"].enum) == [action])


LOOK = called("consultation_list")

# =====================================================================================================================
# Point 6: the city and the kind of the project come from the person
# =====================================================================================================================
CLASS_ASK = "meeting was held with areeba, now i want to hire her for a porject"   # word for word, from the class chat
CITY_ASK = {
    "english": "Which city is the project in? Your account says Islamabad.",
    "roman_urdu": "Project kis shehar mein hai? Aap ke account mein Islamabad likha hai.",
    "urdu_script": "پروجیکٹ کس شہر میں ہے؟ آپ کے اکاؤنٹ میں اسلام آباد لکھا ہے۔"}
HIRE_HER = {"english": CLASS_ASK,
            "roman_urdu": "Areeba se meeting ho gayi hai, ab mujhe unhein apne project ke liye hire karna hai.",
            "urdu_script": "عریبہ احمد سے ملاقات ہو گئی ہے، اب مجھے انہیں اپنے پروجیکٹ کے لیے ہائر کرنا ہے۔"}
YES_WORDS = {"english": ("Yes", "yes please", "Yes, it is in the same city.", "Yes, go ahead"),
             "roman_urdu": ("Haan", "ji haan, wahi", "Haan, kar dein"), "urdu_script": ("جی ہاں", "ہاں، وہی", "جی ہاں، کر دیں")}
OTHER_CITY = {"english": ("Karachi", "No, it is in Clifton, Karachi.", "karachee"),
              "roman_urdu": ("Karachi mein hai", "Nahi, Karachi"),
              "urdu_script": ("کراچی میں ہے", "نہیں، کراچی")}


def hire(city="Islamabad", note="Residential project", architect="Areeba Ahmad"):
    more = {key: value for key, value in (("project_city", city), ("project_note", note)) if value is not None}
    return called("hiring_send_request", architect=architect, **more)


def meeting_confirmed():
    """Danish met Areeba, and Areeba confirmed it: hiring is open."""
    reset()
    return does(AREEBA, architect.mark_meeting_held, AREEBA.name, "C011")


if point(6):
    with group("Point 6: the class chat, word for word"):
        for language, ask in HIRE_HER.items():
            done = meeting_confirmed()
            reply, events, gemini, history = talk(ask, LOOK, hire(), said("Shall I send it?"))
            yes(f"{language}: no card with a city the person never named", done.get("ok") and card_of(events) is None, events)
            yes(f"{language}: one short question, with the city of the account only as a suggestion",
                reply == CITY_ASK[language] and last_said(history) == reply and gemini.calls == 2, (gemini.calls, reply))
            for answer in YES_WORDS[language]:
                memory = list(history)
                reply, events, gemini, _ = talk(answer, hire(), said("Shall I send it?"), history=memory)
                card = card_of(events) or {}
                yes(f"{language}: '{answer}' to the question means that city",
                    card.get("project_city") == "Islamabad" and forced_only(gemini.configs[0], "hiring", "send_request"),
                    (reply, events))
            for answer in OTHER_CITY[language]:
                memory = list(history)
                reply, events, gemini, _ = talk(answer, hire("Karachi"), said("Shall I send it?"), history=memory)
                yes(f"{language}: any other city the person writes counts: '{answer}'",
                    (card_of(events) or {}).get("project_city") == "Karachi", (reply, events))
        yes("nothing was saved by any of this", not rows("hire_requests.csv", homeowner_id=DANISH.id))

    with group("Point 6: an area beside the city (live check of 26 December 2026): 'Clifton, Karachi' is Karachi"):
        for language, answer in {"english": "No, it is in Clifton, Karachi.", "roman_urdu": "Nahi, Clifton, Karachi mein hai",
                                 "urdu_script": "نہیں، کلفٹن، کراچی میں ہے"}.items():
            meeting_confirmed()
            _, _, _, history = talk(HIRE_HER[language], LOOK, hire(), said("Shall I send it?"))
            reply, events, gemini, _ = talk(answer, hire("Clifton, Karachi"), said("Please write the city in English letters."),
                                            history=history)
            yes(f"{language}: '{answer}' gives the card with Karachi, and no second question",
                (card_of(events) or {}).get("project_city") == "Karachi" and gemini.calls == 1, (gemini.calls, reply))
        for place, city in {"G-11, Islamabad": "Islamabad", "DHA Phase 6 Karachi": "Karachi", "Karachi (Clifton)": "Karachi",
                            "Clifton, Karachi, Pakistan": "Karachi", "Satellite Town, Khuzdar": "Khuzdar",
                            "Khuzdar, Balochistan": "Khuzdar", "Mirpur Khas, Sindh": "Mirpur Khas", "Mirpur Khas": "Mirpur Khas"}.items():
            meeting_confirmed()
            _, events, _, _ = talk(f"Hire Areeba Ahmad for my villa in {place}.", hire(place, "Villa"), said("ok"))
            yes(f"'{place}' is saved as {city}", (card_of(events) or {}).get("project_city") == city, events)
        meeting_confirmed()
        _, events, _, _ = talk("Hire Areeba Ahmad for my villas in Karachi and Lahore.", hire("Karachi, Lahore", "Villa"), said("Which one?"))
        yes("two cities are never made one", card_of(events) is None, events)

    with group("Point 6: a city in Urdu letters is read by its spelling, not only by its consonants"):
        FOR_HIRE = "مجھے عریبہ احمد کو اپنے پروجیکٹ کے لیے ہائر کرنا ہے۔"   # "for hire" has the consonants of Lahore (26 December 2026)
        heard = {text: agent.project_facts.cities_in(text) for text in (
            FOR_HIRE, "سات مرلہ کا گھر بنوانا ہے", "مجھے اس کے لیے ہائر کرنا ہے", "کیا آپ کر چکے ہیں؟", "اس کے بعد بات کریں")}
        yes("words that are no city are not heard as one", not any(heard.values()), {t: c for t, c in heard.items() if c})
        spelled = {"لاہور میں": "Lahore", "لاھور": "Lahore", "اسلام اباد": "Islamabad", "اسلام آباد میں ہے": "Islamabad", "پیشاور": "Peshawar",
                   "راول پنڈی": "Rawalpindi", "کلفٹن، کراچی": "Karachi", "كراچي": "Karachi", "سوات میں": "Swat", "فیصل اباد": "Faisalabad"}
        yes("a city is heard in each way people write it", all(agent.project_facts.cities_in(t) == {c} for t, c in spelled.items()),
            {t: agent.project_facts.cities_in(t) for t, c in spelled.items() if agent.project_facts.cities_in(t) != {c}})
        yes("a city that is on no list too", agent.project_facts.names_city("Khuzdar", "میرا گھر خضدار میں ہے"))
        meeting_confirmed()
        reply, events, _, _ = talk(FOR_HIRE, LOOK, hire(None), said("Shall I send it?"))
        yes("Gemini leaves the city out: the question, and no card with a city nobody named",
            card_of(events) is None and reply == CITY_ASK["urdu_script"], (card_of(events), reply))

    with group("Point 6: Gemini asks for the city in its own words (live check of 26 December 2026): the code's question stands there"):
        OWN_WORDS = {   # word for word from the live check; the English one is made up in the same way
            "english": "Your consultation with Areeba Ahmad is confirmed. To send the hire request, which city is your project in, and "
                       "what kind of project is it (for example a house, a shop or an office)?",
            "roman_urdu": "Areeba Ahmad ke saath aapki consultation confirm ho chuki hai. Project ke liye hire request bhejne ke liye, kya "
                          "aap mujhe bata sakte hain ke aapka project kis shehar (city) mein hai aur project ki kya noiyat hai (jaise ke "
                          "ghar, shop, ya office)?",
            "urdu_script": "عریبہ احمد کے ساتھ آپ کی مشاورت مکمل اور تصدیق شدہ ہے۔ براہ کرم مجھے بتائیں کہ آپ کا پروجیکٹ کس شہر میں ہے اور یہ "
                           "کس قسم کا پروجیکٹ ہے (مثلاً گھر، دکان یا آفس)، تاکہ میں آپ کی طرف سے ہائر کرنے کی درخواست بھیج سکوں۔"}
        ASKS_HIRE = {"english": "I want to hire Areeba Ahmad for my project.",
                     "roman_urdu": "Mujhe Areeba Ahmad ko apne project ke liye hire karna hai.",
                     "urdu_script": "مجھے عریبہ احمد کو اپنے پروجیکٹ کے لیے ہائر کرنا ہے۔"}
        for language, ask in ASKS_HIRE.items():
            meeting_confirmed()
            reply, events, gemini, history = talk(ask, LOOK, said(OWN_WORDS[language]))
            yes(f"{language}: the one short question, with the city of the account as a suggestion",
                reply == CITY_ASK[language] and last_said(history) == reply and gemini.calls == 2, (gemini.calls, reply))
            reply, events, gemini, _ = talk(YES_WORDS[language][0], hire(), said("Shall I send it?"), history=history)
            yes(f"{language}: a plain yes to it means that city", (card_of(events) or {}).get("project_city") == "Islamabad", reply)
        meeting_confirmed()
        reply = talk("Please find me a good architect.", called("find_architects_search"), said("Which city is your project in?"))[0]
        yes("a question about something else stays Gemini's own", "Your account says" not in reply, reply)
        reply = talk("Hire Areeba Ahmad for my villa in Karachi.", LOOK, said("Which kind of project is it, and in which city?"))[0]
        yes("and so does one about what the person has already said", "Your account says" not in reply, reply)
        own = "Yes, your meeting with Areeba Ahmad is confirmed, so you can hire Areeba Ahmad now. In which city is your project?"
        reply = talk("Can I hire Areeba Ahmad now?", LOOK, said(own))[0]
        yes("the person asked something too: Gemini's answer is not lost", "Yes, your meeting" in reply, reply)
        reply = talk("I want to hire an architect for my new house.", LOOK, said("Which city is your project in?"))[0]
        yes("no architect is named: the question is not about hiring the one they met", "Your account says" not in reply, reply)
        reset()
        reply = talk(ASKS_HIRE["english"], LOOK, said("Which city is your project in?"))[0]
        yes("while hiring is not open, no city is offered", "Your account says" not in reply, reply)

    with group("Point 6: the city of the account is never put on a request without the question"):
        meeting_confirmed()
        with accounts.acting(DANISH):
            line = agent.signed_in_line()
        yes("Gemini is not told the city of the account", "Danish Mirza" in line and "Islamabad" not in line, line)
        hiring = next(d for d in agent.TOOL_DECLARATIONS if d.name == "hiring")
        told = " ".join([agent.SYSTEM_PROMPT, agent.START_ASKS["Hire an architect"],
                         hiring.parameters.properties["project_city"].description])
        yes("no text tells Gemini to suggest it", not re.search(r"suggest the|signed-in\s+person's\s+(?:own )?city|only a suggestion",
                                                                 told), re.findall(r".{40}suggest.{40}", told))
        for text, sent in (("Hire Areeba Ahmad for my villa, please.", "Islamabad"), ("Hire Areeba Ahmad for my villa, please.", None),
                           ("Hire Areeba Ahmad for my villa. Not in Islamabad.", "Islamabad"),
                           ("Areeba Ahmad ko mere ghar ke liye hire karna hai, Islamabad mein nahi.", "Islamabad")):
            reply, events, _, _ = talk(text, hire(sent, "Villa"), said("Shall I send it?"))
            yes(f"asked, not guessed: '{text}' (Gemini sent {sent})", card_of(events) is None and "?" in reply and "CRASH" not in reply,
                (reply, events))
        _, _, _, history = talk("Hire Areeba Ahmad for my villa, please.", hire(note="Villa"))
        for answer in ("No", "What does she charge?", "Karachi", "Multan"):
            reply, events, _, _ = talk(answer, hire(note="Villa"), said("I will not send it."), said("I will not send it."),
                                       history=list(history))
            yes(f"after the question, '{answer}' never puts Islamabad on it",
                (card_of(events) or {}).get("project_city") != "Islamabad" and "CRASH" not in reply, (reply, events))
        reply, events, _, _ = talk("yes", hire(note="Villa"), said("Shall I send it?"), person=DANISH)
        yes("a yes with no question before it is no answer to it", card_of(events) is None, (reply, events))

    with group("Point 6: the person's own words in this chat"):
        # The project stands as the person wrote it, not as Gemini translated it or added to it (26 December 2026).
        named = (("Please hire Areeba Ahmad for my 8 marla house in Karachi.", "Karachi", "8 marla house", "8 marla house"),
                 ("Areeba Ahmad ko Pishawar mein mere ghar ke liye hire karein.", "Peshawar", "House", "ghar"),
                 ("عریبہ احمد کو کراچی میں میرے گھر کے لیے ہائر کریں۔", "Karachi", "House", "گھر"),
                 ("عریبہ احمد کو ایبٹ آباد میں دکان کے لیے ہائر کریں۔", "Abbottabad", "Shop", "دکان"),
                 ("Hire Areeba Ahmad for a school in Swat Valley.", "Swat Valley", "School building", "school"),
                 ("Hire Areeba Ahmad for a shop in pindi.", "Rawalpindi", "Shop", "Shop"))
        for text, city, note, own in named:
            meeting_confirmed()
            reply, events, _, _ = talk(text, hire(city, note), said("Shall I send it?"))
            card = card_of(events) or {}
            yes(f"named in this message: {city}, {own}", card.get("project_city") == city and card["args"]["project_note"] == own,
                (reply, events))
        meeting_confirmed()
        _, _, _, history = talk("I want to build a house of 5 marlas in Clifton Karachi", said("Sure. Which architect?"))
        _, _, _, history = talk("What does Areeba charge?", said("She is in Karachi."), history=history)
        reply, events, _, _ = talk("ok hire her", hire("Karachi", "House of 5 marlas"), said("Shall I send it?"), history=history)
        yes("named earlier in this chat", (card_of(events) or {}).get("project_city") == "Karachi", (reply, events))
        card = card_of(events)
        reply, events, _, _ = talk("Yes, go ahead", hire("Karachi", "House of 5 marlas"), said("Sent."), history=history,
                                   card=card, pressed=True)
        saved = rows("hire_requests.csv", homeowner_id=DANISH.id)
        yes("the Yes saves exactly the card", len(saved) == 1 and (saved[0]["project_city"], saved[0]["project_note"])
            == ("Karachi", "House of 5 marlas"), (reply, saved))

    with group("Point 6: an earlier record with the same architect"):
        def earlier(who, architect_id, name, city="Karachi", status="rejected", note="Villa on 8 marla"):
            tools.append_row("hire_requests.csv", {
                "request_id": "H900", "homeowner_name": who.name, "homeowner_id": who.id, "architect": name,
                "architect_id": architect_id, "project_note": note, "project_city": city, "status": status,
                "created_at": "2026-12-23 10:00", "meeting_confirmation_id": "M900"})
        meeting_confirmed()
        earlier(DANISH, AREEBA.id, AREEBA.name)
        for sent in ("Karachi", None):
            reply, events, _, _ = talk("Please send Areeba Ahmad the hire request again.", hire(sent, "Villa on 8 marla"),
                                       said("Shall I send it?"))
            yes(f"their own earlier request gives the city (Gemini sent {sent})",
                (card_of(events) or {}).get("project_city") == "Karachi", (reply, events))
        reply, events, _, _ = talk("Please send Areeba Ahmad the hire request again.", hire("Islamabad", "Villa on 8 marla"),
                                   said("Shall I send it?"))
        yes("the city of the account is not in that record: asked", card_of(events) is None and reply == CITY_ASK["english"], reply)
        meeting_confirmed()
        earlier(DANISH, SHAWAL.id, SHAWAL.name)
        reply, events, _, _ = talk("Please hire Areeba Ahmad for my villa.", hire("Karachi", "Villa"), said("Shall I send it?"))
        yes("a record with another architect does not count", card_of(events) is None and reply == CITY_ASK["english"], reply)
        meeting_confirmed()
        earlier(ALI, AREEBA.id, AREEBA.name)
        reply, events, _, _ = talk("Please hire Areeba Ahmad for my villa.", hire("Karachi", "Villa"), said("Shall I send it?"))
        yes("a record of another homeowner does not count", card_of(events) is None and reply == CITY_ASK["english"], reply)

    with group("Point 6: the kind of the project"):
        KIND_ASK = {"english": "What kind of project is it? For example a house, a shop, an office or interior work.",
                    "roman_urdu": "Yeh kis qisam ka project hai? Maslan ghar, dukaan, office ya interior ka kaam.",
                    "urdu_script": "یہ کس قسم کا پروجیکٹ ہے؟ مثلاً گھر، دکان، دفتر یا انٹیریئر کا کام۔"}
        asks = {"english": "Please hire Areeba Ahmad for my project in Karachi.",
                "roman_urdu": "Areeba Ahmad ko Karachi mein mere project ke liye hire karein.",
                "urdu_script": "عریبہ احمد کو کراچی میں میرے پروجیکٹ کے لیے ہائر کریں۔"}
        answers = {"english": ("a shop", "Shop", "Shop"), "roman_urdu": ("dukaan hai", "Shop", "dukaan"), "urdu_script": ("دکان", "Shop", "دکان")}

        def no_kind_yet():
            meeting_confirmed()
            change("consultations.csv", {"consultation_id": "C011"}, message="")

        for language, ask in asks.items():
            no_kind_yet()
            reply, events, gemini, history = talk(ask, LOOK, hire("Karachi"), said("Shall I send it?"))
            yes(f"{language}: a kind the person never named is asked", card_of(events) is None and reply == KIND_ASK[language], reply)
            answer, note, own = answers[language]
            reply, events, gemini, _ = talk(answer, hire("Karachi", note), said("Shall I send it?"), history=history)
            card = card_of(events) or {}
            yes(f"{language}: the answer '{answer}' makes the card", card and card["args"]["project_note"] == own
                and card.get("project_city") == "Karachi", (reply, events))
        no_kind_yet()
        reply, events, _, history = talk(CLASS_ASK, LOOK, hire(), said("Shall I send it?"))
        yes("both missing: both in one message", card_of(events) is None and reply.startswith(CITY_ASK["english"])
            and "kind of project" in reply, reply)
        reply, events, _, _ = talk("yes, a house", hire(note="House"), said("Shall I send it?"), history=list(history))
        card = card_of(events) or {}
        yes("and one answer to both", card.get("project_city") == "Islamabad" and card["args"]["project_note"] == "House",
            (reply, events))
        reply, events, _, _ = talk("a petrol pump in Karachi", hire("Karachi", "Petrol pump"), said("Shall I send it?"),
                                   history=list(history))
        yes("a kind that is on no list is taken as the person says it",
            ((card_of(events) or {}).get("args") or {}).get("project_note") == "Petrol pump", (reply, events))
        reply, events, _, _ = talk("a petrol pump in Karachi", hire("Karachi", "Residential project"), said("Shall I send it?"),
                                   history=list(history))
        yes("a kind that Gemini makes up again gives way to the person's own words",
            ((card_of(events) or {}).get("args") or {}).get("project_note") == "a petrol pump in Karachi", (reply, events))
        meeting_confirmed()
        reply, events, _, _ = talk(CLASS_ASK.replace("porject", "project in Karachi"), LOOK, hire("Karachi"), said("Shall I send it?"))
        yes("their consultation with her says villa: the kind is known", card_of(events) is not None, reply)

    with group("Point 6: the project on the card is the person's own words, first of this chat (live check of 26 December 2026)"):
        BOOKED = "Villa design on 8 marla"   # what Danish wrote when he booked Areeba
        CLIFTON = {"english": "No, it is in Clifton, Karachi.", "roman_urdu": "Nahi, Clifton, Karachi mein hai",
                   "urdu_script": "نہیں، کلفٹن، کراچی میں ہے"}

        def project(events):
            return ((card_of(events) or {}).get("args") or {}).get("project_note")

        for language, answer in CLIFTON.items():
            for sent in ("house", "Residential project", "Villa", BOOKED, None):
                meeting_confirmed()
                _, _, _, history = talk(ASKS_HIRE[language], LOOK, hire(note=sent), said("Shall I send it?"))
                _, events, _, _ = talk(answer, hire("Karachi", sent), said("Shall I send it?"), history=history)
                yes(f"{language}: the chat names no project, Gemini sent {sent!r}: the text of the booking", project(events) == BOOKED
                    and card_of(events).get("project_city") == "Karachi", project(events))
        card = card_of(events)
        talk("Yes, go ahead", hire("Karachi", BOOKED), said("Sent."), history=history, card=card, pressed=True)
        saved = rows("hire_requests.csv", homeowner_id=DANISH.id)
        yes("the Yes saves that text", len(saved) == 1 and saved[0]["project_note"] == BOOKED, saved)
        named = {"english": ("Hire Areeba Ahmad for my 5 marla house in Clifton, Karachi.", "5 marla house"),
                 "roman_urdu": ("Areeba Ahmad ko Karachi mein mere 5 marla ghar ke liye hire karein.", "5 marla ghar"),
                 "urdu_script": ("عریبہ احمد کو کراچی میں میرے 5 مرلہ گھر کے لیے ہائر کریں۔", "5 مرلہ گھر")}
        for language, (text, own) in named.items():
            for sent in ("Residential project", "Modern house on 5 marla", BOOKED, own, None):
                meeting_confirmed()
                _, events, _, _ = talk(text, hire("Karachi", sent), said("Shall I send it?"))
                yes(f"{language}: the chat names the project, Gemini sent {sent!r}: the person's words", project(events) == own, project(events))
        meeting_confirmed()
        _, events, _, _ = talk(named["english"][0], hire("Karachi", "House of 5 marla"), said("Shall I send it?"))
        yes("their own words in another order stay as Gemini put them", project(events) == "House of 5 marla", project(events))
        for text, sent, own in (
                ("I met Areeba Ahmad at her office. Please hire her for my project in Karachi.", "Office", BOOKED),
                ("Hire the residential architect Areeba Ahmad for my project in Karachi.", "Residential project", BOOKED),
                ("It is not a house. Hire Areeba Ahmad for my shop in Karachi.", "House", "shop"),
                ("Hire Areeba Ahmad for my petrol pump in Karachi.", "Petrol pump", "Petrol pump"),
                ("Hire Areeba Ahmad for my petrol pump in Karachi.", "Petrol pump building", "petrol pump"),
                ("عریبہ احمد کو کراچی میں میرے پیٹرول پمپ کے لیے ہائر کریں۔", "Petrol pump", "پیٹرول پمپ"),
                ("Hire Areeba Ahmad for my kitchen in Karachi.", "Luxury kitchen", "kitchen"),
                ("Hire Areeba Ahmad for my 1.5 kanal bungalow in Karachi.", "Luxury bungalow", "1.5 kanal bungalow"),
                ("Hire Areeba Ahmad for my 10marla double storey house in Karachi.", "Large house", "10marla double storey house")):
            meeting_confirmed()
            _, events, _, _ = talk(text, hire("Karachi", sent), said("Shall I send it?"))
            yes(f"'{text}' (Gemini sent {sent!r}): {own}", project(events) == own, project(events))
        meeting_confirmed()
        _, _, _, history = talk("Which architects design offices?", called("find_architects_search"), said("Areeba Ahmad does."))
        _, events, _, _ = talk("Hire Areeba Ahmad for my project in Karachi.", hire("Karachi", "Office"), said("ok"), history=history)
        yes("a question about offices is not this person's project: the booking", project(events) == BOOKED, project(events))
        card = card_of(events)
        _, events, _, _ = talk("Change the project to a shop.", hire("Karachi", "Commercial project"), said("ok"), history=history, card=card)
        yes("a waiting card is changed: the new words of the person", project(events) == "shop", (project(events), events))

    with group("Point 6: neither the chat nor the booking names a project: the question, as before"):
        for sent in ("house", "Office design", "Talk about the drawings", None):
            no_kind_yet()
            change("consultations.csv", {"consultation_id": "C011"}, message="Talk about the plan")
            reply, events, _, _ = talk(asks["english"], hire("Karachi", sent), said("Shall I send it?"))
            yes(f"Gemini sent {sent!r}: the code asks for the kind", card_of(events) is None and reply == KIND_ASK["english"], reply)
        no_kind_yet()
        _, _, _, history = talk(ASKS_HIRE["english"], LOOK, hire(), said("Shall I send it?"))
        reply, events, _, _ = talk("Karachi", hire("Karachi"), said("Shall I send it?"), history=history)
        yes("only the city was answered: the city is not taken as the project", card_of(events) is None and reply == KIND_ASK["english"],
            (reply, events))

    with group("Point 6: the hiring rule comes first, and the terminal asks too"):
        reset()
        # Without "the meeting was held": that sentence brings the card of point 5.
        reply, events, _, _ = talk("I want to hire Areeba Ahmad for a project", LOOK, hire(),
                                   said("Hiring is locked until Areeba Ahmad confirms the meeting."))
        yes("hiring is still closed: the reason, not the question about the city",
            card_of(events) is None and "city" not in reply and "confirm" in reply
            and "has not confirmed" in events[-1]["result"].get("error", ""), (reply, events))
        meeting_confirmed()
        reply, events, _, _ = talk(CLASS_ASK, LOOK, hire(), confirm=False)
        yes("without cards (the terminal) the same question, and nothing is saved",
            reply == CITY_ASK["english"] and not rows("hire_requests.csv", homeowner_id=DANISH.id), reply)

    with group("Point 6: the note of a booking names no city or kind of its own"):
        reset()
        for text, note, kept in (("Book Salman Ahmed on 28 December at 3 PM.", "Residential project in Peshawar", ""),
                                 ("Book Salman Ahmed on 28 December at 3 PM.", "Talk about the drawings", ""),
                                 ("Book Salman Ahmed on 28 December at 3 PM to talk about the drawings.", "Talk about the drawings",
                                  "Talk about the drawings"),
                                 ("Book Salman Ahmed on 28 December at 3 PM. Call me on 0300-1234567.", "Call me on 0300-1234567",
                                  "Call me on [phone hidden]"),
                                 ("Book Salman Ahmed on 28 December at 3 PM and call me.", "Call the client tomorrow morning", ""),
                                 ("Book Salman Ahmed on 28 December at 3 PM for my 5 marla house.", "Modern residential project",
                                  "5 marla house"),
                                 ("Salman Ahmed ke saath 28 December 3 PM ki consultation book karein, mere 5 marla ghar ke liye.",
                                  "House on 5 marla", "5 marla ghar"),
                                 ("سلمان احمد کے ساتھ 28 دسمبر کو 3 بجے مشاورت بک کریں، میرے 5 مرلہ گھر کے لیے۔", "House on 5 marla",
                                  "5 مرلہ گھر"),
                                 ("Book Salman Ahmed on 28 December at 3 PM for my house in Karachi.", "House in Karachi",
                                  "House in Karachi")):
            reply, events, _, _ = talk(text, called("consultation_book", architect="Salman Ahmed", date="2026-12-28", time="3:00 PM",
                                                    message=note), said("Shall I book it?"), person=ALI)
            card = card_of(events)
            yes(f"'{note}' " + ("stays" if note == kept else f"gives way to '{kept}'" if kept else "is left out")
                + f": '{text}'", card and str(card["args"].get("message") or "") == kept,
                (reply, events))


# =====================================================================================================================
# Point 1: the admin reminds the person a late item waits for
# =====================================================================================================================
try:
    import reminders
except ImportError:   # before point 1 is built: its groups fail, and say so
    reminders = None

HOME, ARCH, PANEL = "🏠 Homeowner chat", "📐 Architect side (demo)", "🛠️ Admin panel"


class Quiet:
    """The screens of this file never call Gemini, unless a test puts answers in the queue."""
    def __init__(self):
        self.queue, self.calls, self.models = [], 0, self

    def generate_content(self, model, contents, config):
        self.calls += 1
        if not self.queue:
            raise RuntimeError("503 UNAVAILABLE: this check never calls Gemini")
        return self.queue.pop(0)


def screen(person, mode, query=None, state=None):
    """The real app.py with this person logged in."""
    at = AppTest.from_file(str(HERE / "app.py"), default_timeout=300)
    at.session_state["test_client"] = Quiet()
    at.session_state["logins"] = check_setup.slots(person)
    at.session_state["mode"] = mode
    for key, value in (state or {}).items():
        at.session_state[key] = value
    for key, value in (query or {}).items():
        at.query_params[key] = value
    return at.run()


def plain(text) -> str:
    """What a reader sees: no Markdown backslashes, no direction marks, no spaces that do not break."""
    return re.sub("[\u2060\u2066-\u2069\u200f]", "", str(text or "")).replace("\\", "").replace("\u00a0", " ").replace("\u2011", "-")


def seen_on(at) -> str:
    return plain("\n".join(str(getattr(e, "value", "")) for kind in (
        "markdown", "caption", "info", "error", "warning", "success", "text") for e in at.get(kind)))


def session(person=None, **more) -> dict:
    """What a browser session keeps of a login, for a function that checks the live login itself."""
    return {"logins": check_setup.slots(person, **more) if person else {}}


class at_time:
    """The real clock of the app's limits, moved for a test (limits.clock, which reads Pakistan time)."""
    def __init__(self, text):
        self.moment = datetime.strptime(text, "%Y-%m-%d %H:%M").replace(tzinfo=limits.PAKISTAN)

    def __enter__(self):
        self.real, limits.clock.now = limits.clock.now, lambda: self.moment

    def __exit__(self, *problem):
        limits.clock.now = self.real


def everything_late():
    """One late item of every kind the Waiting list knows."""
    reset()
    old = "2026-12-05 09:00"
    change("consultations.csv", {"consultation_id": "C003"}, created_at=old)
    change("consultations.csv", {"consultation_id": "C011"}, date="2026-12-15")
    change("hire_requests.csv", {"request_id": "H003"}, created_at=old)
    change("agreements.csv", {"agreement_id": "A002"}, sent_at=old)
    tools.append_row("hire_requests.csv", {
        "request_id": "H901", "homeowner_name": ALI.name, "homeowner_id": ALI.id, "architect": AHMED.name, "architect_id": AHMED.id,
        "project_note": "House on 5 marla", "project_city": "Peshawar", "status": "accepted", "created_at": old,
        "meeting_confirmation_id": "M001"})
    for visit_id, status in (("V901", "pending"), ("V902", "approved"), ("V903", "suggested")):
        tools.append_row("site_visits.csv", {
            "visit_id": visit_id, "homeowner_name": HAMID.name, "homeowner_id": HAMID.id, "architect": "Mujtaba Saeed",
            "architect_id": "AR001", "project_id": "P001", "date": {"pending": "2026-12-28", "suggested": "2026-12-29"}.get(status, "2026-12-10"),
            "time": "10:00 AM", "duration_hours": "2", "purpose": "Roof", "notes": "", "status": status, "created_at": old,
            "replied_at": "" if status == "pending" else old})
    change("drawings.csv", {"drawing_id": "G005"}, sent_at=old)
    tools.append_row("projects.csv", dict(next(p for p in tools.read_rows("projects.csv") if p["project_id"] == "P002"), project_id="P902", agreement_id="A902", title="A shop"))
    for file_name, of in (("drawings.csv", {"drawing_id": "G901", "version": "1", "title": "Shop plan", "pdf_file": "", "pages": "1", "status": "changes", "decided_at": old,
                                            "changes": '["Wider stairs."]'}),
                          # in her second project: a request is over as soon as a drawing of its stage is there (SU5)
                          ("drawing_requests.csv", {"request_id": "Q901", "words": "Please send it.", "status": "open", "project_id": "P902"})):
        tools.append_row(file_name, {"project_id": "P002", "homeowner_name": "Zainab Iqbal", "homeowner_id": "HO008", "architect": "Ar. Fahad", "architect_id": "AR003",
                                     "stage": "1", "sent_at": old, **of})
    # 31 December 2026: Ali has a meeting with Ahmed Mehmood that is fixed, and asked for another time (new_time.py)
    who = {"homeowner_name": ALI.name, "homeowner_id": ALI.id, "architect": AHMED.name, "architect_id": AHMED.id}
    tools.append_row("consultations.csv", {"consultation_id": "C901", **who, "date": "2026-12-29", "time": "10:00 AM", "status": "accepted", "created_at": old})
    tools.append_row("time_changes.csv", {"change_id": "N901", "kind": "consultation", "item_id": "C901", **who, "from_date": "2026-12-29", "from_time": "10:00 AM",
                                          "to_date": "2026-12-30", "to_time": "11:00 AM", "status": "open", "asked_at": old})


def reminder_lines(to_id=None):
    return [r for r in tools.read_rows("notifications.csv") if str(r.get("event")).startswith("remind_")
            and (to_id is None or r["to_id"] == to_id)]


def log_rows(action):
    return [r for r in tools.activity.rows() if r["action"] == action]


ITEMS = {   # kind: (its ID, the person it waits for, the other name its words must have)
    "consultation": ("C003", AREEBA, "Ayesha Noor"), "meeting": ("C011", AREEBA, "Danish Mirza"),
    "hire request": ("H003", MISBAH, "Kamal Shah"), "agreement to send": ("H901", AHMED, "Ali Khan"),
    "agreement": ("A002", NADIA, "Shawal Khan"), "suggested time": ("V903", HAMID, "Mujtaba Saeed"), "site visit": ("V901", check_setup.as_architect("Mujtaba Saeed"), "Hamid Raza"),
    "report": ("V902", check_setup.as_architect("Mujtaba Saeed"), "Hamid Raza"),
    "drawing": ("G005", HAMID, "Mujtaba Saeed"), "drawing changes": ("G901", check_setup.as_architect("Ar. Fahad"), "Zainab Iqbal"),
    "drawing request": ("Q901", check_setup.as_architect("Ar. Fahad"), "Zainab Iqbal"), "new time": ("C901", AHMED, "Ali Khan")}
NAMED = {"drawing": "Columns and beams", "drawing changes": "Shop plan", "drawing request": "drawing"}   # known by these words, not by an ID

if point(1):
    import waiting

    with group("Point 1: a reminder for every kind of late item"):
        everything_late()
        late = {(w["kind"], w["id"]) for w in waiting.items() if w["late"]}
        yes("the test has a late item of every kind", {(kind, i) for kind, (i, _, _) in ITEMS.items()} <= late
            and set(ITEMS) == set(waiting.LATE_HOURS), late)
        with at_time("2026-12-24 20:05"):
            for kind, (record_id, person, other) in ITEMS.items():
                before = len(tools.read_rows("notifications.csv"))
                result = does(ADMIN, reminders.remind, session(ADMIN), kind, record_id)
                lines = reminder_lines(person.id)
                yes(f"{kind}: one new, unread update for {person.name} and nobody else", result.get("ok")
                    and len(tools.read_rows("notifications.csv")) == before + 1 and lines
                    and updates.is_unread(lines[-1]) and lines[-1]["to_role"] == person.role
                    and lines[-1]["from_id"] == "admin", (result, lines[-1:]))
                words = {language: plain(updates.text(lines[-1], language)) for language in LANGUAGES}
                yes(f"{kind}: what waits, from whom, since when, in three languages", all(
                    (record_id in text or NAMED.get(kind, "?") in text or (kind == "drawing request" and "ڈرائنگ" in text)) and other in text and "2026-12-" in text
                    for text in words.values())
                    and len(set(words.values())) == 3 and "lease" in words["english"] and "{" not in "".join(words.values()), words)
        logged = log_rows("admin_remind")
        yes("the activity log keeps who reminded whom about what", len(logged) == len(ITEMS) and all(
            r["role"] == "admin" and r["account_id"] == "admin" and r["result"] == "done" for r in logged)
            and all(any(r["record"] == i and person.name in r["reason"] and kind in r["reason"] for r in logged)
                    for kind, (i, person, _) in ITEMS.items()), logged)
        yes("the action has its words in the log", "admin_remind" in tools.activity.LABELS)

    with group("Point 1: once in 24 hours, checked in the data lock, by the real clock"):
        everything_late()
        with at_time("2026-12-24 20:05"):
            first = does(ADMIN, reminders.remind, session(ADMIN), "consultation", "C003")
            again = does(ADMIN, reminders.remind, session(ADMIN), "consultation", "C003")
        yes("the second one at once is refused, with when the first was sent", first.get("ok") and again.get("ok") is False
            and "Reminded today, 8:05 PM" in again.get("error", "") and len(reminder_lines()) == 1, (first, again))
        with at_time("2026-12-25 20:04"):
            early = does(ADMIN, reminders.remind, session(ADMIN), "consultation", "C003")
        yes("23 hours 59 minutes later: refused, reminded yesterday", early.get("ok") is False
            and "Reminded yesterday, 8:05 PM" in early.get("error", "") and len(reminder_lines()) == 1, early)
        with at_time("2026-12-25 20:05"):
            later = does(ADMIN, reminders.remind, session(ADMIN), "consultation", "C003")
        yes("24 hours later: allowed", later.get("ok") and len(reminder_lines()) == 2, later)
        everything_late()
        import threading
        results, start = [], threading.Barrier(6)

        def press():
            start.wait()
            results.append(does(ADMIN, reminders.remind, session(ADMIN), "hire request", "H003").get("ok"))
        threads = [threading.Thread(target=press) for _ in range(6)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        yes("six presses at the same moment: one reminder", sorted(results) == [False] * 5 + [True] and len(reminder_lines()) == 1,
            (results, len(reminder_lines())))

    with group("Point 1: only the admin who is logged in, only for what is late"):
        everything_late()
        ended = session(ADMIN)
        ended["logins"]["admin"]["mark"] = "another password"
        for name, who, state in (
                ("nobody is logged in", ADMIN, session()), ("a homeowner", NADIA, session(NADIA)),
                ("an architect", AREEBA, session(AREEBA)), ("an admin login that ended", ADMIN, ended),
                ("an admin login that is idle", ADMIN, session(ADMIN, last_use=1.0)),
                ("a homeowner in a browser with an admin login", NADIA, session(ADMIN))):
            one = does(who, reminders.remind, state, "consultation", "C003")
            many = does(who, reminders.remind_all, state)
            yes(f"{name}: refused by remind() itself", one.get("ok") is False and many.get("ok") is False and not reminder_lines(),
                (one, many))
        change("consultations.csv", {"consultation_id": "C003"}, created_at="2026-12-23 09:00")
        result = does(ADMIN, reminders.remind, session(ADMIN), "consultation", "C003")
        yes("not late yet: refused", result.get("ok") is False and not reminder_lines(), result)
        for kind, record_id in (("consultation", "C999"), ("consultation", "C001"), ("nonsense", "C003")):
            result = does(ADMIN, reminders.remind, session(ADMIN), kind, record_id)
            yes(f"{kind} {record_id} waits for nobody: refused", result.get("ok") is False and not reminder_lines(), result)

    with group("Point 1: an answer reads its reminder"):
        everything_late()
        for kind, (record_id, _, _) in ITEMS.items():
            does(ADMIN, reminders.remind, session(ADMIN), kind, record_id)
        does(AREEBA, architect.answer_consultation, AREEBA.name, "C003", "reject")   # its meeting time has passed
        does(AREEBA, architect.mark_meeting_held, AREEBA.name, "C011")
        does(MISBAH, architect.answer_hire_request, MISBAH.name, "H003", "accept")
        does(AHMED, architect.send_agreement, AHMED.name, "H901", "House on 5 marla", 700000, 6)
        does(check_setup.as_architect("Mujtaba Saeed"), architect.answer_visit, "Mujtaba Saeed", "V901", "approve")
        does(HAMID, tools.site_visit_accept_time)
        does(AHMED, __import__("new_time").answer, "N901", "accept")
        import drawings
        import portfolio_check
        plan = portfolio_check.prepare((HERE / "demo_drawings" / "ground_floor_v2.pdf").read_bytes())
        sent = does(check_setup.as_architect("Ar. Fahad"), drawings.send, "P002", plan, "Shop plan", "", ["They are wider now."])
        first = does(check_setup.as_architect("Ar. Fahad"), drawings.send, "P902", plan, "Shop front")
        does(HAMID, tools.site_visit_drawings)
        yes("two drawings are sent and one is approved", sent["ok"] and first["ok"] and does(HAMID, tools.site_visit_approve_drawing)["ok"], (sent, first))
        yes("the eleven answered ones are read, the other two are still new", sorted(
            r["event"] for r in reminder_lines() if updates.is_unread(r)) == ["remind_agreement", "remind_report"],
            [(r["event"], r["seen_at"]) for r in reminder_lines()])

    with group("Point 1: the admin's Waiting list"):
        everything_late()
        reset_late = [w for w in waiting.items() if w["late"]]

        def table_of(at):
            return next((d.value.to_dict("records") for d in at.dataframe if "Waiting for" in list(d.value.columns)), [])
        with at_time("2026-12-24 20:05"):
            at = screen(ADMIN, PANEL)
            rows_now = table_of(at)
            yes("every late row has Remind, no other row has it", rows_now and all(
                (row["Reminder"] == "Remind") == (row["Late"] == "late") for row in rows_now)
                and sum(row["Late"] == "late" for row in rows_now) == len(reset_late), rows_now[:3])
            words = seen_on(at)
            yes("the Waiting list does not say Read only any more", "the oldest first" in words and not re.search(
                r"the oldest first\. Read only|Waiting list is also\s+read only", words), words[:300])
            admin_today = __import__("admin_today")
            shown = [(w["kind"], w["id"]) for w in waiting.items()]
            number = shown.index(("agreement", "A002"))
            state = dict(session(ADMIN), waiting_shown=shown)
            does(ADMIN, admin_today.remind_row, state, number)
            yes("a press reminds about the row that was pressed", [r["to_id"] for r in reminder_lines()] == [NADIA.id], reminder_lines())
            at = screen(ADMIN, PANEL)
            row = next(r for r in table_of(at) if r["ID"] == "A002")
            frame = next(d for d in at.dataframe if "Waiting for" in list(d.value.columns))
            wide = {name: (settings or {}).get("width") or 0 for name, settings in json.loads(frame.proto.columns).items()}
            yes("the button and the words 'Reminded yesterday, 12:44 AM' have their own width, so neither is cut (browser check)",
                wide.get("Reminder", 0) >= 90 and wide.get("Late", 0) >= 220, wide)
            yes("the row then says when, and has no button", row["Late"] == "Reminded today, 8:05 PM"
                and row["Reminder"] != "Remind" and str(row["Reminder"]) in ("nan", "None"), row)
            left = len(reset_late) - 1
            button = next((b for b in at.button if b.label == f"Remind everyone who is late ({left})"), None)
            yes("Remind everyone counts only those not reminded yet", button is not None, [b.label for b in at.button][:12])
            at = button.click().run()
            yes("it asks once more, and nothing is sent yet", len(reminder_lines()) == 1
                and any(b.label.startswith("Yes, send") for b in at.button), [b.label for b in at.button][:12])
            at = next(b for b in at.button if b.label.startswith("No")).click().run()
            yes("No sends nothing", len(reminder_lines()) == 1 and not any(b.label.startswith("Yes, send") for b in at.button))
            at = next(b for b in at.button if b.label.startswith("Remind everyone")).click().run()
            at = next(b for b in at.button if b.label.startswith("Yes, send")).click().run()
            yes("Yes sends one to everyone who is late", len(reminder_lines()) == len(reset_late)
                and len({(r["event"], r["params"].split('"at"')[0]) for r in reminder_lines()}) == len(reset_late), len(reminder_lines()))
            yes("then nobody is left to remind", not any(b.label.startswith("Remind everyone") for b in at.button))
        at = screen(NADIA, HOME)
        yes("the person sees it in New updates", "A002" in seen_on(at) and "Reminder" in seen_on(at), seen_on(at)[:400])
        yes("no text calls the Waiting list read only", not re.search(r"Waiting list is also", (HERE / "admin_people.py").read_text("utf-8"))
            and "They only\nread; nothing here changes a record" not in (HERE / "admin_today.py").read_text("utf-8"))


# =====================================================================================================================
# Point 7: Needs attention says what it is, in short groups
# =====================================================================================================================
ABOUT = {"english": "What waits for an answer, and what is planned for the next 3 days.",
         "roman_urdu": "Kis cheez ke jawab ka intezar hai, aur agle 3 dinon mein kya tay hai.",
         "urdu_script": "کس چیز کے جواب کا انتظار ہے، اور اگلے 3 دنوں میں کیا طے ہے۔"}
THREE = {"english": ["Waiting for you", "Waiting for others", "Coming up"],
         "roman_urdu": ["Aap ka intezar hai", "Dusron ka intezar hai", "Jald hone wala hai"],
         "urdu_script": ["آپ کا انتظار ہے", "دوسروں کا انتظار ہے", "جلد ہونے والا ہے"]}


def attention_of(person, language) -> list[str]:
    """The lines of the homeowner's Needs attention tab in one language, from top to bottom."""
    def script():
        import streamlit as st
        import updates_ui
        with st.sidebar:
            updates_ui.homeowner_updates_list(st.session_state["me"], st.session_state["language"])
    box = AppTest.from_function(script, default_timeout=300)
    box.session_state["me"], box.session_state["language"] = person, language
    box.session_state["logins"] = check_setup.slots(person)
    box.run()
    tab = next(t for t in box.sidebar.tabs if t.label.startswith(__import__("alerts").heading("title", language)))
    return [plain(e.value) for e in tab.children.values() for e in _texts(e)]


def _texts(node) -> list:
    """Every text under a part of the page, in order."""
    if type(node).__name__ in ("Markdown", "Caption"):
        return [node]
    return [found for child in getattr(node, "children", {}).values() for found in _texts(child)]


if point(7):
    import alerts

    with group("Point 7: the homeowner's Needs attention"):
        everything_late()
        for number, (date, status, created) in enumerate((("2026-12-30", "pending", "2026-12-05 09:00"),
                                                          ("2026-12-26", "accepted", "2026-12-20 09:00")), 950):
            tools.append_row("consultations.csv", {
                "consultation_id": f"C{number}", "homeowner_name": NADIA.name, "homeowner_id": NADIA.id, "architect": AHMED.name,
                "architect_id": AHMED.id, "date": date, "time": "10:00 AM", "status": status, "message": "x", "created_at": created})
        for language in LANGUAGES:
            lines = attention_of(NADIA, language)
            yes(f"{language}: one line says what it is, then the three groups in order, each with its own lines",
                len(lines) == 7 and lines[0] == ABOUT[language] and [x.strip("*") for x in lines[1::2]] == THREE[language]
                and all(i in line for i, line in zip(("A002", "C950", "C951"), lines[2::2])), lines)
        change("hire_requests.csv", {"request_id": "H003"}, status="rejected")
        lines = attention_of(KAMAL, "english")
        yes("nothing to show: the line that says what it is, no empty group", lines[0] == ABOUT["english"] and len(lines) == 2
            and lines[1] == alerts.heading("none"), lines)
        change("agreements.csv", {"agreement_id": "A002"}, status="accepted")
        lines = attention_of(NADIA, "english")
        yes("an empty group is not shown", "Waiting for you" not in str(lines) and "Waiting for others" in str(lines), lines)

    with group("Point 7: the architect's side"):
        everything_late()
        at = screen(SHAWAL, ARCH)
        tab = next(t for t in at.tabs if t.label.startswith("Needs attention"))
        lines = [plain(e.value) for e in _texts(tab)]
        yes("their agreement that waits for the homeowner is under Waiting for others", lines[0] == ABOUT["english"]
            and "**Waiting for others**" in lines and any("A002" in x and "Nadia Ali" in x for x in lines[lines.index("**Waiting for others**"):]),
            lines)
        at = screen(AREEBA, ARCH)
        tab = next(t for t in at.tabs if t.label.startswith("Needs attention"))
        lines = [plain(e.value) for e in _texts(tab)]
        yes("what waits for the architect is under Waiting for you", lines[1:2] == ["**Waiting for you**"]
            and any("C003" in x for x in lines) and "**Waiting for others**" not in lines, lines)
        kinds = {k for group_kinds in alerts.GROUPS.values() for k in group_kinds}
        yes("every kind of alert is in exactly one group", kinds >= set(alerts.TEXTS) - {"agreement_new", "drawing_new", "time_new", "wish_new"}
            and len(kinds) == sum(map(len, alerts.GROUPS.values())), kinds)
        architect_admin = __import__("architect_admin")
        seen_by_admin = architect_admin.view(SHAWAL.id, log=False)["alerts"]
        yes("the admin sees the same groups", any(x.startswith("Waiting for others: ") and "A002" in x for x in seen_by_admin), seen_by_admin)


# =====================================================================================================================
# Point 3: an update leads to its place
# =====================================================================================================================
try:
    import open_update
except ImportError:   # before point 3 is built
    open_update = None
import chat_store  # noqa: E402
import once_only  # noqa: E402

OPEN = {"english": "Open", "roman_urdu": "Kholein", "urdu_script": "کھولیں"}


def client_of(at):
    return at.session_state["test_client"]


def write(at, text, *answers):
    """The person writes in the chat of the real screen; the pretend Gemini gives these answers."""
    client_of(at).queue = list(answers)
    return at.chat_input[0].set_value(text).run()


def press(at, label, *answers, number=0):
    client_of(at).queue = list(answers)
    return [b for b in at.button if b.label == label][number].click().run()


def open_button(at, event, place="box"):
    """The Open button of this person's newest line with this event (in the New updates box or in the list)."""
    slot = next(iter(at.session_state["logins"].items()))
    line = next(r for r in updates.feed(accounts.Identity(slot[0], slot[1]["id"], "")) if r["event"] == event)
    return next((b for b in at.button if (b.key or "") == f"open_{place}_{line['notification_id']}"), None), line


def hire_in_chat():
    """Danish sends Areeba a hire request in his chat with the Yes card. Returns (the screen, the chat's link id)."""
    meeting_confirmed()
    at = screen(DANISH, HOME)
    write(at, "Hire Areeba Ahmad for my villa in Karachi.", hire("Karachi", "Villa"), said("Shall I send it?"))
    press(at, "Yes, go ahead", hire("Karachi", "Villa"), said("Your hire request is sent."))
    return at, at.session_state["chat_id"]


def last_message(at) -> dict:
    return at.session_state["messages"][-1]


if point(3):
    with group("Point 3: one table says where each update leads"):
        reset()
        account_lines = {"admin_architect_added", "signup_approved", "admin_login_set", "admin_homeowner_reset", "warning_homeowner", "warning_architect",
                         "report_answered_homeowner", "report_answered_architect", "unblocked_homeowner", "unblocked_architect", "architect_blocked", "homeowner_blocked"}
        yes("every update between the two sides and every reminder is in the table; an account notice is not",
            set(open_update.LEADS_TO) == set(updates.EVENTS) - account_lines, set(updates.EVENTS) ^ set(open_update.LEADS_TO))
        everything_late()
        for kind, (record_id, _, _) in ITEMS.items():
            does(ADMIN, reminders.remind, session(ADMIN), kind, record_id)
        lines = [r for r in tools.read_rows("notifications.csv") if r.get("event")]
        lost = [(r["event"], r["params"]) for r in lines if r["event"] not in account_lines and not open_update.place(r)]
        yes("every saved update leads to a record", len(lines) >= len(ITEMS) and not lost, (len(lines), lost))
        old = [dict(r, event="", params="") for r in lines[:3]]   # as the lines were before the events of phase 9b-2
        yes("an old line that holds no event has no Open", len(old) == 3 and all(open_update.place(r) is None for r in old), old)
        yes("no text shows a word of the code", not any(re.search(r"[{}]|_", plain(text)) for words in open_update.STATE.values() for text in (
            t.format_map(dict(id="C001", a="Areeba Ahmad", when="2026-12-22", new="2026-12-23", old="2026-12-21", cost="1", timeline="1", day="2026-12-22", todo="")) for t in words.values()))
            and all(set(words) == set(LANGUAGES) and len(set(words.values())) == 3 for words in open_update.STATE.values()))

    with group("Point 3: the homeowner's Open goes back to the chat of the request"):
        at, chat = hire_in_chat()
        made = rows("hire_requests.csv", homeowner_id=DANISH.id)
        before = len(at.session_state["messages"])
        yes("the request was made in this chat", len(made) == 1 and before == 4 and not at.exception, (made, before, at.exception))
        does(AREEBA, architect.answer_hire_request, AREEBA.name, made[0]["request_id"], "accept")
        updates.emit("meeting_held", {"homeowner_name": DANISH.name, "homeowner_id": DANISH.id, "architect": AREEBA.name, "architect_id": AREEBA.id}, cid="C001")
        fresh = screen(DANISH, HOME)
        yes("a new browser starts in another chat", fresh.session_state["chat_id"] != chat and not fresh.session_state["messages"])
        button, line = open_button(fresh, "hire_accepted")
        yes("the update has Open", button is not None and button.label == "Open", [b.label for b in fresh.button][:20])
        fresh = button.click().run()
        shown = last_message(fresh)
        yes("the chat of the request is open again, with the state of the request at its end",
            fresh.session_state["chat_id"] == chat and len(fresh.session_state["messages"]) == before + 1
            and made[0]["request_id"] in shown["text"] and "accepted" in shown["text"] and "Next:" in shown["text"]
            and fresh.query_params["chat"] in (chat, [chat]) and not fresh.exception, (shown, fresh.query_params, fresh.exception))
        yes("no Gemini call", client_of(fresh).calls == 0)
        yes("the update is read, the others are not touched", [r["event"] for r in updates.unread(DANISH)] == ["meeting_held"] and line["event"] == "hire_accepted",
            [r["event"] for r in updates.unread(DANISH)])
        yes("the written line is not in what Gemini remembers", shown["text"] not in json.dumps(
            [c.model_dump(mode="json") for c in fresh.session_state["history"]], ensure_ascii=False))
        button, _ = open_button(fresh, "hire_accepted", "list")
        again = button.click().run()
        yes("a second Open of the same record writes no second line", len(again.session_state["messages"]) == before + 1
            and last_message(again)["text"] == shown["text"], [m["text"][:60] for m in again.session_state["messages"]])
        saved = chat_store.file_of(chat).read_text(encoding="utf-8")
        yes("the saved chat never holds its link id", chat not in saved and chat_store.id_of(chat_store.label(chat), DANISH.id) == chat)
        yes("the link id is given to its owner only", chat_store.id_of(chat_store.label(chat), ALI.id) == ""
            and chat_store.id_of("0" * 12, DANISH.id) == "" and chat_store.id_of("../" + chat_store.label(chat), DANISH.id) == "")
        chat_store.delete(chat)
        fresh = screen(DANISH, HOME)
        fresh = open_button(fresh, "hire_accepted", "list")[0].click().run()
        yes("the chat is gone: it happens in a new chat", fresh.session_state["chat_id"] != chat and len(fresh.session_state["messages"]) == 1
            and made[0]["request_id"] in last_message(fresh)["text"] and not fresh.exception, fresh.session_state["messages"])

    with group("Point 3: an agreement opens with Accept and Reject, a report with its PDF"):
        at, chat = hire_in_chat()
        request = rows("hire_requests.csv", homeowner_id=DANISH.id)[0]["request_id"]
        does(AREEBA, architect.answer_hire_request, AREEBA.name, request, "accept")
        sent = does(AREEBA, architect.send_agreement, AREEBA.name, request, "Villa", 900000, 6)
        fresh = screen(DANISH, HOME)
        fresh = open_button(fresh, "agreement_sent")[0].click().run()
        shown = last_message(fresh)
        yes("the agreement: its cost, its PDF and the two buttons, in the chat of the request", fresh.session_state["chat_id"] == chat
            and sent["agreement_id"] in shown["text"] and "900,000" in shown["text"] and {"Accept", "Reject"} <= {b.label for b in fresh.button}
            and len(fresh.get("download_button")) == 1 and any("The agreement waits for your answer" in m.value for m in fresh.markdown) and not fresh.exception,
            (shown["text"], [b.label for b in fresh.button], fresh.exception))
        fresh = press(fresh, "Accept")
        yes("Accept asks once more", any(b.label == "Yes, accept this agreement" for b in fresh.button)
            and rows("agreements.csv", agreement_id=sent["agreement_id"])[0]["status"] == "sent", [b.label for b in fresh.button])
        fresh = next(b for b in fresh.button if b.label == "Yes, accept this agreement").click().run()
        yes("and its Yes saves the decision, with no Gemini call", rows("agreements.csv", agreement_id=sent["agreement_id"])[0]["status"] == "accepted"
            and client_of(fresh).calls == 0 and rows("projects.csv", homeowner_id=DANISH.id), seen_on(fresh)[-400:])
        fresh = open_button(fresh, "agreement_sent", "list")[0].click().run()
        yes("after the decision: its state, no buttons", "You accepted agreement" in last_message(fresh)["text"]
            and not {"Accept", "Reject"} & {b.label for b in fresh.button}, last_message(fresh)["text"])
        everything_late()
        done = does(check_setup.as_architect("Mujtaba Saeed"), architect.submit_report, "Mujtaba Saeed", "V902", architect.REPORT_TYPES[0],
                    40, architect.PHASES[3], "The roof steel was checked.", [])
        yes("a report was sent", done.get("ok"), done)
        fresh = screen(HAMID, HOME)
        fresh = open_button(fresh, "report_sent", "list")[0].click().run()
        rid = updates.values_of(open_button(fresh, "report_sent", "list")[1])["rid"]
        yes("the report: its line and its own PDF", last_message(fresh)["text"].startswith("The report of your site visit with Mujtaba Saeed on ") and len(fresh.get("download_button")) == 1
            and rid in json.dumps(last_message(fresh)["events"])
            and client_of(fresh).calls == 0 and not fresh.exception, (last_message(fresh)["text"], len(fresh.get("download_button")), fresh.exception))

    with group("Point 3: a waiting Yes card is not lost"):
        BOOK_IT = dict(architect="Salman Ahmed", date="2026-12-28", time="3:00 PM")
        at, chat = hire_in_chat()
        does(AREEBA, architect.answer_hire_request, AREEBA.name, rows("hire_requests.csv", homeowner_id=DANISH.id)[0]["request_id"], "accept")
        write(at, "Book Salman Ahmed on 28 December at 3 PM.", called("consultation_book", **BOOK_IT), said("Shall I book it?"))
        at = open_button(at, "hire_accepted")[0].click().run()
        yes("the card still stands, under the opened record", at.session_state["chat_id"] == chat and last_message(at).get("opened")
            and any(b.label == "Yes, go ahead" for b in at.button) and last_message(at)["pending"]["tool"] == "consultation_book"
            and not at.session_state["messages"][-2].get("pending"), at.session_state["messages"][-2:])
        before = len(rows("consultations.csv", homeowner_id=DANISH.id))
        at = press(at, "Yes, go ahead", called("consultation_book", **BOOK_IT), said("Booked."))
        yes("and its Yes works", len(rows("consultations.csv", homeowner_id=DANISH.id)) == before + 1, last_message(at))
        everything_late()
        does(ADMIN, reminders.remind, session(ADMIN), "agreement", "A002")
        at = screen(NADIA, HOME)
        write(at, "Book Salman Ahmed on 28 December at 3 PM.", called("consultation_book", **BOOK_IT), said("Shall I book it?"))
        first = at.session_state["chat_id"]
        at = open_button(at, "remind_agreement")[0].click().run()
        kept, _ = chat_store.load(first, NADIA.id)
        yes("a record that was made elsewhere opens in a new chat, and the first chat keeps its card", at.session_state["chat_id"] != first
            and len(at.session_state["messages"]) == 1 and kept["messages"][-1]["pending"]["tool"] == "consultation_book",
            (at.session_state["messages"], kept and kept["messages"][-1:]))

    with group("Point 3: Open had to start a new chat: that chat is from then on the chat of the request (26 December 2026)"):
        def kept_lines(person):
            return [c["title"] for c in chat_store.mine(person.id)]

        for event, kind, record_id in (("remind_agreement", "agreement", "A002"), ("remind_consultation", "consultation", "C003")):
            everything_late()
            does(ADMIN, reminders.remind, session(ADMIN), kind, record_id)
            line = next(r for r in tools.read_rows("notifications.csv") if r.get("event") == event)
            who, side = accounts.Identity("homeowner", line["to_id"], ""), HOME
            if line["to_role"] != "homeowner":   # that reminder goes to the architect: the homeowner's own line about the record
                record = rows("consultations.csv", consultation_id=record_id)[0]
                who, event = accounts.Identity("homeowner", record["homeowner_id"], record["homeowner_name"]), "consultation_booked"
                updates.emit(event, record, cid=record_id, date=record["date"], time=record["time"])
            at = screen(who, side)
            seen = []
            for press_number in range(3):
                at = open_button(at, event, "list")[0].click().run()
                seen.append(at.session_state["chat_id"])
            yes(f"{kind}: three presses: one chat, one line in My chats", len(set(seen)) == 1 and len(kept_lines(who)) == 1
                and len(at.session_state["messages"]) == 1 and not at.exception, (seen, kept_lines(who), at.exception))
            at = next(b for b in at.button if b.label == "New chat").click().run()
            other = at.session_state["chat_id"]
            write(at, "What does an architect cost?", said("It depends on the project."))
            at = open_button(at, event, "list")[0].click().run()
            titles = kept_lines(who)
            yes(f"{kind}: after another chat, Open leads back to it, and the other chat keeps its messages", at.session_state["chat_id"] == seen[0]
                and other != seen[0] and len(titles) == 2 and len(at.session_state["messages"]) == 1
                and len(chat_store.load(other, who.id)[0]["messages"]) == 2, (seen, other, titles))
            fresh = screen(who, side)
            yes(f"{kind}: a new login starts in another chat", fresh.session_state["chat_id"] != seen[0])
            fresh = open_button(fresh, event, "list")[0].click().run()
            yes(f"{kind}: after a new login, Open leads back to it", fresh.session_state["chat_id"] == seen[0]
                and len(kept_lines(who)) == 2 and client_of(fresh).calls == 0, (fresh.session_state["chat_id"], seen, kept_lines(who)))
        at, chat = hire_in_chat()
        does(AREEBA, architect.answer_hire_request, AREEBA.name, rows("hire_requests.csv", homeowner_id=DANISH.id)[0]["request_id"], "accept")
        chat_store.delete(chat)
        seen = []
        at = screen(DANISH, HOME)
        for press_number in range(3):
            at = open_button(at, "hire_accepted", "list")[0].click().run()
            seen.append(at.session_state["chat_id"])
        yes("the first chat was deleted: three presses open one new chat", len(set(seen)) == 1 and chat not in seen and len(kept_lines(DANISH)) == 1,
            (seen, kept_lines(DANISH)))
        yes("the request stays saved once only", len(rows("hire_requests.csv", homeowner_id=DANISH.id)) == 1
            and seen[0] not in once_only.path().read_text(encoding="utf-8"))

    with group("Point 3: only the owner, only with an open login"):
        everything_late()
        does(ADMIN, reminders.remind, session(ADMIN), "agreement", "A002")
        theirs = next(r for r in tools.read_rows("notifications.csv") if r["to_id"] == NADIA.id and open_update.place(r))
        yes("a line of another person opens nothing", open_update.line_of(DANISH, theirs["notification_id"]) is None
            and open_update.line_of(NADIA, theirs["notification_id"])["notification_id"] == theirs["notification_id"])
        for kind, (name, key) in open_update.RECORDS.items():
            other = next(r for r in tools.read_rows(name) if r["homeowner_id"] != DANISH.id)
            for language in LANGUAGES:
                made = open_update.for_homeowner(DANISH, kind, other[key], language)
                yes(f"{kind} of another homeowner, {language}: nothing of it is shown", made["text"] == open_update.STATE["gone"][language]
                    and not made["events"] and other[key] not in made["text"], made)
        at = screen(NADIA, HOME)
        at.session_state["logins"]["homeowner"]["mark"] = "the password was changed"
        at = next(b for b in at.button if (b.key or "") == f"open_list_{theirs['notification_id']}").click().run()
        yes("the login ended before the click: nothing opens", not [m for m in at.session_state["messages"] if m.get("opened")]
            and not any(b.label == "Open" for b in at.button), [b.label for b in at.button])

    with group("Point 3: the state of each record, in three languages"):
        everything_late()
        for language in LANGUAGES:
            for kind, record_id, person, part in (
                    (open_update.CONSULTATION, "C011", DANISH, "C011"), (open_update.HIRE, "H003", KAMAL, "H003"),
                    (open_update.AGREEMENT, "A002", NADIA, "A002"), (open_update.VISIT, "V901", HAMID, "V901"),
                    (open_update.VISIT, "V902", HAMID, "V902")):
                made = does(person, open_update.for_homeowner, person, kind, record_id, language)
                yes(f"{language}: {record_id} says its state", part in made["text"] and "{" not in made["text"]
                    and agent.language_of(made["text"]) == ("urdu_script" if language == "urdu_script" else agent.language_of(made["text"]))
                    and made["text"] != open_update.STATE["gone"][language], made["text"])
        change("consultations.csv", {"consultation_id": "C011"}, date="2026-12-28")
        yes("a meeting that is still ahead says so", "Next: the meeting" in open_update.for_homeowner(
            DANISH, open_update.CONSULTATION, "C011", "english")["text"])

    with group("Point 3: the architect's Open leads to the section with that request"):
        everything_late()
        does(ADMIN, reminders.remind, session(ADMIN), "consultation", "C003")
        at = screen(AREEBA, ARCH, state={"architect_tab": "My portfolio"})
        at = open_button(at, "remind_consultation")[0].click().run()
        heads = [plain(e.value) for e in at.subheader]
        yes("the Requests tab is open and that section is the first, marked", at.session_state["architect_tab"] == "Requests"
            and heads and heads[0].startswith("Consultation requests") and "Opened from your update" in seen_on(at) and not at.exception,
            (heads, at.exception))
        yes("the update is read", not any(r["event"] == "remind_consultation" for r in updates.unread(AREEBA)))
        does(ADMIN, reminders.remind, session(ADMIN), "meeting", "C011")
        at = screen(AREEBA, ARCH)
        at = open_button(at, "remind_meeting")[0].click().run()
        heads = [plain(e.value) for e in at.subheader]
        yes("a meeting to confirm: that section is the first", heads[0].startswith("Meetings to confirm"), heads)
        at = next(b for b in at.button if b.key == "c_held_C011").click().run()
        at = next(b for b in at.button if b.key == "c_held_yes_C011").click().run()
        yes("after the answer it stays on top and says its new state, so nothing else comes under the mouse", "Opened from your update" in seen_on(at)   # 30 December 2026
            and "C011" in seen_on(at).split("Opened from your update")[1][:160] and rows("meeting_confirmations.csv", consultation_id="C011"), seen_on(at)[:500])
        at = open_button(at, "remind_meeting")[0].click().run()
        yes("a record that waits nowhere: one line with its state", "Opened from your update" in seen_on(at)
            and "C011" in seen_on(at).split("Opened from your update")[1][:160], seen_on(at)[:500])
        at = screen(SHAWAL, ARCH, state={"architect_open": ("consultation", "C011")})
        yes("a record of another architect shows nothing of it", "Danish Mirza" not in seen_on(at) and not at.exception, at.exception)


# ---------- point 4: My chats ----------
if point(4):
    import chat_store  # noqa: E402

    MINE = {"english": "My chats", "roman_urdu": "Meri chats", "urdu_script": "میری چیٹس"}

    def chats_box(at):
        """The My chats box of the sidebar, in any of the three languages."""
        return next((e for e in at.sidebar.expander if e.label in MINE.values()), None)

    def chat_lines(at) -> list:
        return [b for b in at.sidebar.button if (b.key or "").startswith("my_chat_")]

    def open_box(at):
        """The person unfolds the box."""
        at.session_state["my_chats"] = True
        return at.run()

    def titles(at) -> list[str]:
        return [plain(b.label) for b in chat_lines(at)]

    def saved_chat(person, when, *texts, language="english") -> str:
        """A saved chat of this person, as the app writes it: the person and the assistant in turn. Returns its link id."""
        chat_id = chat_store.new_id()
        messages = [{"role": "assistant" if n % 2 else "user", "text": text, "language": language, "events": [], "notes": []}
                    for n, text in enumerate(texts)]
        with at_time(when):
            assert chat_store.save(chat_id, [], messages, chat_store.new_limit_key(), person.id)
        return chat_id

    with group("Point 4: My chats, closed at first, then the person's own chats, newest first"):
        reset()
        old = saved_chat(DANISH, "2026-12-22 10:15", "Who builds villas in Lahore?", "Three architects do.")
        typed = saved_chat(DANISH, "2026-12-23 18:40", "[Click](https://evil.invalid) *my* plan", "I cannot open links.")
        new = saved_chat(DANISH, "2026-12-24 20:05", "I want a very long and very detailed plan for my new family house near the "
                         "sea with a garden and a garage", "Tell me the city.")
        other = saved_chat(HAMID, "2026-12-24 21:00", "Hamid's own question", "An answer.")
        at = screen(DANISH, HOME)
        box = chats_box(at)
        yes("the box is in the sidebar, closed, and nothing of it is read", box is not None and not box.proto.expanded and not chat_lines(at),
            (box, titles(at)))
        at = open_box(at)
        found, seen = titles(at), plain("\n".join(c.value for c in at.sidebar.caption))
        yes("three chats, newest first, with the first message as the title", len(found) == 3 and found[0].startswith("I want a very long")
            and "Click" in found[1] and found[2] == "Who builds villas in Lahore?", found)
        yes("a long title is cut at a word", found[0].endswith("…") and len(found[0]) <= 62, found[0])
        yes("with its date, in the order of the list", re.search(r"Today, 8:05 PM.*Yesterday, 6:40 PM.*22 Dec, 10:15 AM", seen, re.S), seen)
        yes("typed text stays text in a title", "\\[Click\\]" in chat_lines(at)[1].label and "\\*my\\*" in chat_lines(at)[1].label,
            chat_lines(at)[1].label)
        yes("a chat of another person is not there", not any("Hamid" in t for t in found), found)
        page = repr(at.sidebar)
        yes("no link id is on the page", not any(chat in page for chat in (old, typed, new, other)))

        key, calls = at.session_state["limit_key"], client_of(at).calls
        at = chat_lines(at)[2].click().run()
        yes("a click opens that chat, with its messages and its link", at.session_state["chat_id"] == old
            and [m["text"] for m in at.session_state["messages"]] == ["Who builds villas in Lahore?", "Three architects do."]
            and at.query_params["chat"] == old and not at.exception, (at.session_state["messages"], at.query_params, at.exception))
        yes("with no Gemini call, and the limits stay the same person's", client_of(at).calls == calls
            and at.session_state["limit_key"] == key)
        yes("the open chat is marked, and only the others can be opened", [b.disabled for b in chat_lines(at)] == [False, False, True]
            and "this chat" in plain("\n".join(c.value for c in at.sidebar.caption)), [(b.label, b.disabled) for b in chat_lines(at)])

    with group("Point 4: New chat, Forget me and the link work as before"):
        write(at, "And in Karachi?", said("Two in Karachi."))
        yes("the person goes on in the opened chat, which is now the newest", at.session_state["chat_id"] == old
            and titles(at)[0] == "Who builds villas in Lahore?" and len(titles(at)) == 3, titles(at))
        at = next(b for b in at.button if b.label == "New chat").click().run()
        fresh = at.session_state["chat_id"]
        yes("New chat starts an empty one; it has no line until something is said", fresh not in (old, typed, new)
            and not at.session_state["messages"] and len(titles(at)) == 3 and not any(b.disabled for b in chat_lines(at)), titles(at))
        write(at, "Mujhe Lahore mein architect chahiye", said("Yeh hain Lahore ke architects."))
        yes("the box stays open when the chat's language changes", bool(titles(at)), chats_box(at))
        yes("then it is the first line", titles(at)[0] == "Mujhe Lahore mein architect chahiye" and len(titles(at)) == 4, titles(at))
        yes("the box speaks the chat's language", chats_box(at).label == MINE["roman_urdu"], chats_box(at).label)
        at = next(b for b in at.button if b.label == "Delete this chat").click().run()
        at = next(b for b in at.button if b.label == "Haan, mujhe bhool jao").click().run()
        yes("Forget me removes this chat, and it leaves the list", chat_store.load(fresh, DANISH.id)[0] is None
            and "Mujhe Lahore mein architect chahiye" not in titles(at) and len(titles(at)) == 3, titles(at))
        again = screen(DANISH, HOME, query={"chat": typed})
        yes("the link opens its chat as before", again.session_state["chat_id"] == typed)

    with group("Point 4: what is not in the list, and a chat that is gone"):
        reset()
        kept = saved_chat(DANISH, "2026-12-24 09:00", "The one that stays", "Yes.")
        late = saved_chat(DANISH, "2026-12-10 09:00", "Too old", "Yes.")
        eight_days = limits.clock.now().timestamp() - 8 * 86400
        os.utime(chat_store.file_of(late), (eight_days, eight_days))
        broken = saved_chat(DANISH, "2026-12-24 09:30", "Half written", "Yes.")
        chat_store.file_of(broken).write_text(chat_store.file_of(broken).read_text(encoding="utf-8")[:200], encoding="utf-8")
        before = saved_chat(DANISH, "2026-12-24 09:40", "Saved before today", "Yes.")
        raw = json.loads(chat_store.file_of(before).read_text(encoding="utf-8"))
        raw.pop("link")
        chat_store.file_of(before).write_text(json.dumps(raw), encoding="utf-8")
        saved_chat(DANISH, "2026-12-24 09:50")   # an empty chat
        yes("too old, broken, empty, or saved before this change: no line", [c["title"] for c in chat_store.mine(DANISH.id)]
            == ["The one that stays"], chat_store.mine(DANISH.id))
        yes("nobody signed in, or another person: nothing", chat_store.mine("") == [] and chat_store.mine(HAMID.id) == [])
        at = open_box(screen(DANISH, HOME))
        here = at.session_state["chat_id"]
        chat_store.delete(kept)   # in another tab
        at = chat_lines(at)[0].click().run()
        yes("a chat that is gone leaves the list at the click, and the person stays where they are", at.session_state["chat_id"] == here
            and not chat_lines(at) and not at.exception, (titles(at), at.exception))
        for n in range(12):
            saved_chat(DANISH, f"2026-12-24 10:{n:02}", f"Question {n}", "Yes.")
        at = at.run()
        yes("many chats: ten, then more with Show older", titles(at)[0] == "Question 11" and len(titles(at)) == 10, titles(at))
        at = next(b for b in at.button if b.key == "my_chats_older").click().run()
        yes("all of them", len(titles(at)) == 12, titles(at))
        at.session_state["logins"] = {}
        at.run()
        at.session_state["logins"] = check_setup.slots(HAMID)
        at.run()
        yes("another person who logs in here finds the box closed", chats_box(at) is not None and not chat_lines(at), titles(at))
        yes("an empty list says what will be there", "Your chats of the last 7 days" in plain("\n".join(
            c.value for c in open_box(screen(NADIA, HOME)).sidebar.caption)))
        yes("the architect and the admin have no such box", all(chats_box(screen(who, mode)) is None
                                                               for who, mode in ((AREEBA, ARCH), (ADMIN, PANEL))))


# =====================================================================================================================
# Point 5: "the meeting was held": the agent asks whether it should ask the architect for the confirmation
# =====================================================================================================================
if point(5):
    import threading  # noqa: E402

    import open_update as leads  # noqa: E402

    ASK = "consultation_ask_confirmation"
    CONFIRM_YES = {"english": "Yes, go ahead", "roman_urdu": "Haan, kar dein", "urdu_script": "جی ہاں، کر دیں"}
    HELD = {"english": CLASS_ASK, "roman_urdu": HIRE_HER["roman_urdu"], "urdu_script": HIRE_HER["urdu_script"]}
    SAID = ["meeting was held with areeba, now i want to hire her for a porject", "The meeting was held.", "The meeting with Areeba "
            "Ahmad is done", "we had our meeting yesterday", "I met Areeba yesterday, what is next?", "Our consultation is completed.",
            "The meeting took place on Tuesday", "meeting done", "I have already met her", "the meeting was held can i hire her now?",
            "The meeting was held, but she has not confirmed it.", "Meeting ho gayi hai", "Areeba se meeting ho gai", "meeting hogayi "
            "lekin unhon ne confirm nahi ki", "Hamari mulaqat ho chuki hai", "hum mil chuke hain", "Main un se mil chuka hoon",
            "meeting kar li hai ab hire karna hai", "consultation ho gyi", "ملاقات ہو گئی ہے", "میٹنگ ہوگئی", "ہماری میٹنگ ہو چکی ہے",
            "عریبہ احمد سے ملاقات ہو گئی ہے، اب کیا کروں؟", "میں ان سے مل چکا ہوں", "مشاورت ہو گئی لیکن انہوں نے تصدیق نہیں کی"]
    NOT_SAID = ["Was the meeting held?", "The meeting was not held", "the meeting will be held on Friday", "When was the meeting held?",
                "After the meeting is done, can I hire her?", "If the meeting was held, what happens next?", "I want a meeting with Areeba",
                "Is the meeting done?", "we have not met yet", "The meeting has not happened", "Book a consultation with Areeba",
                "the site visit is done", "I have a question about my consultation", "Did the meeting take place?", "The meeting was held?",
                "Kya meeting ho gayi?", "meeting nahi hui", "meeting abhi tak nahi hui", "jab meeting ho jaye to hire kar lunga",
                "meeting hogi", "agar meeting ho gayi to kya hoga", "mujhe report mil chuki hai", "meeting ho gayi kya",
                "ملاقات نہیں ہوئی", "کیا ملاقات ہو گئی ہے؟", "جب ملاقات ہو جائے تو بتائیں", "ملاقات ہو گی", "اگر ملاقات ہو گئی تو کیا ہوگا"]

    def asked(cid="C011") -> list[dict]:
        """The new lines at the architect that ask for the confirmation of this meeting."""
        return [r for r in rows("notifications.csv", event="meeting_ask", direction="new") if updates.values_of(r).get("cid") == cid]

    def tell(text, person=DANISH, history=None, **args):
        """The person writes this; the pretend Gemini makes the call it is made to make."""
        return talk(text, called(ASK, **args), said("GEMINI WROTE THIS"), person=person, history=history)

    def answer(text, card, history, person=DANISH):
        return talk(text, called(ASK), said("GEMINI WROTE THIS"), person=person, history=history, card=card, pressed=True)

    with group("Point 5: what counts as \"the meeting was held\", in three languages"):
        import meeting_held  # noqa: E402
        wrong = [text for text in SAID if not meeting_held.said_held(text)]
        yes("said: each of these sentences", not wrong, wrong)
        wrong = [text for text in NOT_SAID if meeting_held.said_held(text)]
        yes("not said: a question, a plan, a \"not\", another thing", not wrong, wrong)
        wrong = [text for text in ("Can you ask Areeba to confirm the meeting?", "please ask the architect to confirm", "Areeba se meeting "
                                   "ki tasdeeq karwa dein", "architect se kahein ke meeting confirm karein", "آرکیٹیکٹ سے ملاقات کی تصدیق مانگیں")
                 if not meeting_held.wants_it(text)] + [text for text in (
                     "Did you ask her to confirm?", "Don't ask her to confirm", "ask her to confirm my hire request", "Who can confirm it?",
                     "kya aap ne tasdeeq maangi?", "Yes, I confirm") if meeting_held.wants_it(text)]
        yes("and the person can ask for it in so many words", not wrong, wrong)

    for language in LANGUAGES:
        with group(f"Point 5: the class's message, {language}"):
            reset()
            before = len(rows("notifications.csv"))
            reply, events, gemini, history = tell(HELD[language], architect="Areeba Ahmad")
            card = card_of(events)
            yes("Gemini is made to call this one action of the consultation tool", gemini.calls == 1
                and forced_only(gemini.configs[0], "consultation", "ask_confirmation"), gemini.calls)
            yes("a Yes card for exactly that meeting, and nothing is sent yet", card and card["tool"] == ASK
                and card["args"] == {"architect": "Areeba Ahmad", "consultation_id": "C011"}
                and len(rows("notifications.csv")) == before, card)
            yes("the code's own words above it, in the person's language", reply == meeting_held.line(events[-1], language)
                and "GEMINI" not in reply and "Areeba Ahmad" in reply and agent.reply_language(reply, []) == language, reply)
            again, more, gemini, history = answer(CONFIRM_YES[language], card, history)
            yes("after Yes the architect has one new update for that consultation", len(asked()) == 1
                and asked()[0]["to_id"] == AREEBA.id and updates.is_unread(asked()[0]) and gemini.calls == 1, (asked(), again))
            yes("and the reply says so, in the code's words", "Areeba Ahmad" in again and "GEMINI" not in again
                and agent.reply_language(again, []) == language and more[-1]["result"].get("ok"), again)
            yes("hiring stays closed until the architect confirms", not talk("Hire her", hire("Karachi", "Villa"), said("ok"))[1][-1][
                "result"].get("ok") and not rows("hire_requests.csv", homeowner_id=DANISH.id, status="pending"))

    with group("Point 5: once for each consultation"):
        reset()
        _, events, _, history = tell("The meeting was held.")
        card = card_of(events)
        yes("no architect named: the one meeting that has started", card and card["args"]["consultation_id"] == "C011", card)
        answer("Yes, go ahead", card, history)
        reply, events, _, _ = answer("Yes, go ahead", card, history)
        yes("the same Yes again sends nothing more", len(asked()) == 1 and "already" in reply.lower(), (len(asked()), reply))
        reply, events, gemini, _ = tell("The meeting was held.")
        yes("said again later: no card, and the reply says when it was asked", card_of(events) is None and len(asked()) == 1
            and "already" in reply and "GEMINI" not in reply, reply)
        reset()
        start, results = threading.Barrier(6), []

        def at_once():
            start.wait()
            results.append(does(DANISH, tools.consultation_ask_confirmation, "Areeba Ahmad"))
        crowd = [threading.Thread(target=at_once) for _ in range(6)]
        [t.start() for t in crowd]
        [t.join() for t in crowd]
        yes("six at the same moment: one update", len(asked()) == 1 and sum(bool(r.get("ok")) for r in results) == 1, results)
        log = [r for r in log_rows(ASK) if r["result"] == "done"]
        yes("the activity log has it, once, with the consultation", len(log) == 1 and "C011" in json.dumps(log[0]), log)
        yes("both sides have a line, in three languages", len(rows("notifications.csv", event="meeting_ask")) == 2 and all(
            "C011" in updates.text(r, language) and "{" not in updates.text(r, language) for language in LANGUAGES
            for r in rows("notifications.csv", event="meeting_ask")))

    with group("Point 5: when it is not possible, the code says why"):
        reset()
        change("consultations.csv", {"consultation_id": "C011"}, date="2026-12-26", time="03:00 PM")
        reply, events, _, _ = tell("The meeting was held.")
        yes("the meeting has not started: from when it is possible", card_of(events) is None and "26 December" in reply
            and "3 PM" in reply and not asked(), reply)
        meeting_confirmed()
        reply, events, gemini, _ = talk("The meeting was held, I want to hire her.", LOOK, said("Which kind of project is it?"))
        yes("the architect has confirmed it: the message takes the usual way to the hire request", gemini.calls
            and not forced_only(gemini.configs[0], "consultation", "ask_confirmation"), reply)
        # A live run of 31 December 2026: Gemini called the step for this message, the question lock left the answer to it, and it wrote "I have initiated the
        # confirmation process for you". The code knows the answer itself.
        for language, text in (("english", "I followed your instructions and the meeting is held. What is the next step?"),
                               ("roman_urdu", "Meeting ho gayi hai, ab agla step kya hai?"), ("urdu_script", "ملاقات ہو گئی ہے، اب اگلا قدم کیا ہے؟")):
            reply, events, gemini, _ = talk(text, called(ASK), said("I have initiated the confirmation process for you."))
            yes(f"{language}, said and then asked for the next step: the code says that it is confirmed and hiring is open", events[-1]["result"].get("why") == "confirmed"
                and reply == meeting_held.line(events[-1], language) and "Areeba Ahmad" in reply and gemini.calls == 1 and not asked(), (reply, events))
        change("consultations.csv", {"consultation_id": "C006"}, status="rejected")
        reply, events, gemini, _ = talk("The meeting is held. What is the next step?", called(ASK), said("I have started it for you."), person=NADIA)
        yes("and with no meeting at all it says that one has to be booked first", reply == meeting_held.LINES["no_meeting"]["english"] and gemini.calls == 1, (reply, events))
        reply = does(DANISH, tools.consultation_ask_confirmation, "Areeba Ahmad")
        yes("and the step itself says that it is confirmed", not reply["ok"] and reply["why"] == "confirmed" and not asked(), reply)
        yes("no meeting at all: the message takes the usual way", not forced_only(talk(
            "The meeting was held.", said("You have no consultation yet."), person=NADIA)[2].configs[0], "consultation", "ask_confirmation"))
        yes("another person's consultation is not theirs", not does(
            HAMID, tools.consultation_ask_confirmation, "Areeba Ahmad", "C011").get("ok") and not asked())
        yes("nobody signed in: refused", not tools.consultation_ask_confirmation("Areeba Ahmad").get("ok") and not asked())
        yes("Gemini cannot choose the record", "consultation_id" not in str(agent.DECLARED["consultation"].parameters.properties.keys()))

    with group("Point 5: two architects have not confirmed"):
        reset()
        row = dict(rows("consultations.csv", consultation_id="C011")[0], consultation_id="C020", architect=AHMED.name,
                   architect_id=AHMED.id, date="2026-12-20", time="10:00 AM")
        tools.append_row("consultations.csv", row)
        reply, events, _, history = tell("Meeting ho gayi hai")
        yes("the code asks which one, by name", card_of(events) is None and "Areeba Ahmad" in reply and "Ahmed Mehmood" in reply
            and agent.reply_language(reply, []) == "roman_urdu", reply)
        reply, events, gemini, history = tell("Ahmed Mehmood", history=history)
        yes("the name alone is the answer: the card for that meeting", forced_only(gemini.configs[0], "consultation", "ask_confirmation")
            and (card_of(events) or {}).get("args") == {"architect": "Ahmed Mehmood", "consultation_id": "C020"}, reply)
        _, events, _, _ = tell("The meeting with Areeba was held", architect="Ahmed Mehmood")
        yes("the name in the message counts, not another one from Gemini", (card_of(events) or {}).get("args", {}).get(
            "consultation_id") == "C011", card_of(events))

    with group("Point 5: the other locks stay"):
        reset()
        _, events, _, history = tell("The meeting was held.")
        reply, events, _, _ = talk("No, change something", said("What would you like to change?"), history=history, card=card_of(events))
        yes("a No sends nothing", not asked() and card_of(events) is None)
        _, events, _, _ = talk("Was the meeting held?", called(ASK), said("I do not know."))
        yes("a question starts no request, also when Gemini calls it", card_of(events) is None and not asked(), events)
        _, events, gemini, _ = talk("Can you ask Areeba to confirm the meeting?", called(ASK))
        yes("asked for in so many words: the card", (card_of(events) or {}).get("tool") == ASK and gemini.calls == 1, events)
        _, events, gemini, _ = talk("The meeting was held, can I hire her now?", called(ASK))
        yes("said first and then a question: the card", (card_of(events) or {}).get("tool") == ASK and gemini.calls == 1, events)
        yes("no second tool for it: it is an action of consultation", tools.STEPS and [t for t, spec in tools.tool_specs.TOOLS.items()
                                                                       if "ask_confirmation" in spec["actions"]] == ["consultation"])
        yes("where its update leads is one line of the table", leads.LEADS_TO["meeting_ask"] == ("cid", leads.CONSULTATION))

    with group("Point 5: on the screens: the card, the architect's Open, the confirmation"):
        reset()
        at = screen(DANISH, HOME)
        write(at, CLASS_ASK, called(ASK, architect="Areeba Ahmad"))
        seen = seen_on(at)
        yes("the card says what is asked, whom and about which meeting", all(word in seen for word in (
            "Waiting for your OK", "confirm that the meeting was held", "Areeba Ahmad", "11:00 AM")) and not at.exception, seen[-900:])
        press(at, "Yes, go ahead", called(ASK))
        yes("Yes sends it, with no second Gemini request", len(asked()) == 1 and client_of(at).queue == [] and "I asked Areeba Ahmad"
            in plain(last_message(at)["text"]) and not at.exception, last_message(at))
        desk = screen(AREEBA, ARCH)
        button, line = open_button(desk, "meeting_ask")
        yes("the architect reads who says it and what to press", "Danish Mirza" in line["message"] and "Meeting held" in line["message"],
            line["message"])
        desk = button.click().run()
        heads = [plain(e.value) for e in desk.subheader]
        yes("its Open leads to Meetings to confirm", heads and heads[0].startswith("Meetings to confirm")
            and "Opened from your update" in seen_on(desk), heads)
        does(AREEBA, architect.mark_meeting_held, AREEBA.name, "C011")
        yes("the confirmation answers the update", not any(updates.is_unread(r) for r in asked()))
        yes("and opens hiring", talk("Hire her for my villa in Karachi", hire("Karachi", "Villa"), said("Shall I send it?"))[1][-1][
            "result"].get("needs_confirmation"))


# =====================================================================================================================
# Point 2: usage in money: the tokens of the answers and of the rulebook search, at the prices of the paid plan
# =====================================================================================================================
def counted(text, tokens_in, tokens_out, thinking=0, call=None):
    """An answer of the pretend Gemini that names its tokens, as the real one does."""
    answer = call or said(text)
    answer.usage_metadata = types.GenerateContentResponseUsageMetadata(
        prompt_token_count=tokens_in, candidates_token_count=tokens_out, thoughts_token_count=thinking,
        total_token_count=tokens_in + tokens_out + thinking)
    return answer


class FirstBusy(Scripted):
    """The main model is busy once, so the backup model answers."""
    def generate_content(self, model, contents, config):
        if self.calls == 0:
            self.calls = 1
            raise agent.errors.ServerError(503, {"error": {"code": 503, "message": "busy", "status": "UNAVAILABLE"}})
        return super().generate_content(model, contents, config)


def no_use():
    """No token was counted yet, and the call log is empty."""
    for path in (tools.DATA_DIR / ".gemini_spend.json", agent.guard_rails.logs_dir() / "gemini_calls.csv"):
        path.unlink(missing_ok=True)


def counts() -> dict:
    """What the ledger holds: {(day, model, account, chat): [tokens in, tokens out, requests]}."""
    path = tools.DATA_DIR / ".gemini_spend.json"
    days = json.loads(path.read_text(encoding="utf-8"))["days"] if path.exists() else {}
    return {(day, *key.split("|")): numbers for day, used in days.items() for key, numbers in used.items()}


def by_model() -> dict:
    return {model: numbers for (_, model, _, _), numbers in counts().items()}


def call_log(*requests):
    """The call log with these requests: (time, model, result, seconds, (in, out, thinking) or None)."""
    folder = agent.guard_rails.logs_dir()
    folder.mkdir(parents=True, exist_ok=True)
    with open(folder / "gemini_calls.csv", "w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(agent.guard_rails.CALL_LOG_COLUMNS)
        for at, model, result, seconds, tokens in requests:
            row = {"time": at, "chat_id": "0123456789ab", "model": model, "request": 1, "after_a_failure": "no", "result": result,
                   "seconds": seconds, "message_seconds": seconds}
            row.update(zip(("input_tokens", "output_tokens", "thinking_tokens"), tokens or ("", "", "")))
            writer.writerow([row.get(name, "") for name in agent.guard_rails.CALL_LOG_COLUMNS])


def panel_words(at) -> str:
    """Everything the admin reads: the texts and every cell of every table."""
    return seen_on(at) + "\n" + "\n".join(plain(" | ".join(map(str, row.values()))) for frame in at.dataframe
                                          for row in frame.value.to_dict("records"))


LITE, BACKUP, EMBED = "gemini-3.1-flash-lite", "gemini-3.5-flash-lite", "gemini-embedding-001"

if point(2):
    with group("Point 2: the prices in one place, and rupees as a setting"):
        import prices
        import settings
        yes("the three prices of the paid plan for 1 million tokens (in, out), with the date and the source",
            prices.PER_MILLION == {LITE: (0.25, 1.50), BACKUP: (0.30, 2.50), EMBED: (0.15, 0.0)}
            and prices.READ_ON == "25 December 2026" and prices.SOURCE == "https://aistudio.google.com/docs/pricing")
        yes("no price stands in any other file of the app", not [
            p.name for p in HERE.glob("*.py") if not p.name.startswith("test_") and p.name != "prices.py"
            and re.search(r"PER_MILLION\s*=|\b0\.25, 1\.50?\b|\b276\b", p.read_text(encoding="utf-8"))])
        million = 1_000_000
        yes("the cost of 1 million tokens in and out", [round(prices.cost(m, million, million), 6) for m in (LITE, BACKUP, EMBED)]
            == [1.75, 2.80, 0.15])
        yes("a model without a price has none, never a guess", prices.cost("gemini-3.8-flash", million, million) is None
            and prices.NOT_KNOWN == "price not known")
        yes("0.42 USD reads as in the class: with 116 PKR", prices.money(0.42) == "0.42 USD (116 PKR)", prices.money(0.42))
        yes("nothing, a little and a lot can all be read", [prices.money(x) for x in (0, 0.00001, 0.0042, 0.031, 12.5, 1234.5)] == [
            "0 USD (0 PKR)", "less than 0.0001 USD (less than 0.1 PKR)", "0.0042 USD (1.2 PKR)", "0.031 USD (8.6 PKR)",
            "12.50 USD (3,450 PKR)", "1,234.50 USD (340,722 PKR)"], [prices.money(x) for x in (0, 0.00001, 0.0042, 0.031, 12.5, 1234.5)])
        rates = {}
        for value in (None, "", "300", "281.5", "abc", "0", "-5", "nan", "inf"):
            os.environ.pop("BUILD_SMART_PKR_PER_USD", None)
            if value is not None:
                os.environ["BUILD_SMART_PKR_PER_USD"] = value
            rates[value] = prices.rupees_per_dollar()
        os.environ.pop("BUILD_SMART_PKR_PER_USD", None)
        yes("276 PKR for a dollar, unless the setting names another number above 0", rates == {
            None: 276.0, "": 276.0, "300": 300.0, "281.5": 281.5, "abc": 276.0, "0": 276.0, "-5": 276.0, "nan": 276.0, "inf": 276.0},
            rates)
        yes("the rate says where it comes from", prices.rate_words() == "1 USD = 276 PKR (interbank, 23 December 2026)")
        yes("the setting can also stand in the Streamlit secrets, and .env.example names it",
            "BUILD_SMART_PKR_PER_USD" in settings.SETTING_NAMES
            and "BUILD_SMART_PKR_PER_USD=276" in (HERE / ".env.example").read_text(encoding="utf-8"))

    with group("Point 2: every answer is counted for its model, account and chat"):
        import chat_store
        import spending
        reset()
        no_use()
        link = agent.guard_rails.new_chat_id()
        account, chat = limits.session_id(accounts.limit_key(DANISH)), chat_store.label(link)
        who = dict(session_key=accounts.limit_key(DANISH), chat_ref=chat)
        reply, _, _, _ = talk("Hello", counted("Hello, how can I help?", 1200, 40, thinking=60), **who)
        day = limits.gemini_day().isoformat()
        yes("tokens in, and out with the thinking tokens", counts() == {(day, agent.MODELS[0], account, chat): [1200, 100, 1]},
            (reply, counts()))
        talk("Show my consultations", counted("", 1000, 20, call=called("consultation_list")), counted("Here they are.", 1500, 30), **who)
        yes("every request of a message counts, also the one that chose the tool",
            counts() == {(day, agent.MODELS[0], account, chat): [3700, 150, 3]}, counts())
        no_use()
        agent.busy_until.clear()
        events, gemini = [], FirstBusy(counted("Hello, how can I help?", 500, 50))
        with accounts.acting(DANISH):
            agent.chat_turn(gemini, [], "Hello", events=events, confirm_writes=True, show_tools=False, **who)
        agent.busy_until.clear()
        yes("the backup model is counted under its own name, and the busy request costs nothing",
            by_model() == {agent.MODELS[1]: [500, 50, 1]}, by_model())
        no_use()
        talk("Hello", counted("Hello, how can I help?", 700, 10))
        yes("a chat that is not saved (the terminal) is counted with no chat, for the person who is signed in",
            [key[1:] for key in counts()] == [(agent.MODELS[0], account, "")], counts())
        no_use()
        talk("Hello", said("Hello, how can I help?"), **who)
        yes("an answer that names no tokens adds nothing", counts() == {}, counts())
        before = agent.safe_files.write_text if hasattr(agent, "safe_files") else spending.safe_files.write_text

        def refused(path, text, *rest, **more):
            if Path(path).name == ".gemini_spend.json":
                raise PermissionError("the file is in use")
            return before(path, text, *rest, **more)
        spending.safe_files.write_text = refused
        try:
            reply, _, _, _ = talk("Hello", counted("Hello, how can I help?", 700, 10), **who)
        finally:
            spending.safe_files.write_text = before
        yes("a count that cannot be written never stops the chat", reply == "Hello, how can I help?" and counts() == {}, reply)
        (tools.DATA_DIR / ".gemini_spend.json").write_text('{"days": "broken"', encoding="utf-8")
        reply, _, _, _ = talk("Hello", counted("Hello, how can I help?", 700, 10), **who)
        yes("a broken file is begun again", reply == "Hello, how can I help?" and list(by_model().values()) == [[700, 10, 1]],
            (reply, by_model()))

    with group("Point 2: the rulebook search is counted too, many at once lose nothing, and no link id is written"):
        import math
        import threading

        import rag
        import spending
        reset()
        no_use()

        class Vectors:
            """A pretend embedder: every text gets the same vector."""
            def available(self):
                return True

            def embed(self, texts, kind):
                return [[1.0] + [0.0] * (rag.DIMENSIONS - 1) for _ in texts]
        folder = work / "rules_for_point_2"
        shutil.copytree(rag.KNOWLEDGE_DIR, folder, dirs_exist_ok=True)
        book = rag.Rulebook(folder, Vectors())
        question = "How many days before a consultation can I cancel it?"
        book.search(question)
        yes("a search counts the question, 4 characters as one token", by_model() == {EMBED: [math.ceil(len(question) / 4), 0, 1]},
            by_model())
        book.search(question)
        yes("the same question again is answered from memory and costs nothing", by_model()[EMBED][2] == 1, by_model())
        no_use()

        def many():
            for _ in range(10):
                spending.add(LITE, 3, 2)
        threads = [threading.Thread(target=many) for _ in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        yes("80 answers from 8 chats at the same moment: none is lost", by_model() == {LITE: [240, 160, 80]}, by_model())
        no_use()
        at = screen(DANISH, HOME)
        write(at, "Hello", counted("Hello, how can I help?", 1200, 40))
        link = at.session_state["chat_id"]
        ledger = (tools.DATA_DIR / ".gemini_spend.json").read_text(encoding="utf-8")
        logs = "\n".join(p.read_text(encoding="utf-8", errors="replace") for p in agent.guard_rails.logs_dir().rglob("*") if p.is_file())
        key = next(iter(counts()), ("", "", "", ""))
        yes("a message on the real screen is counted for Danish's account and this chat", key[1:] == (
            agent.MODELS[0], limits.session_id(accounts.limit_key(DANISH)), agent.guard_rails.chat_label(link)), key)
        yes("the link id of the chat is neither there nor in the logs, and nobody's name or login is there",
            len(link) == 32 and link not in ledger and link not in logs and not re.search(r"(?i)danish|mirza|HO011|@", ledger), ledger)
        yes("the file is ignored by git", "data/.gemini_spend.json" in (HERE / ".gitignore").read_text(encoding="utf-8"))

    with group("Point 2: today, the last 7 days, each account and the average chat"):
        import prices
        import spending
        reset()
        no_use()
        danish, areeba = accounts.limit_key(DANISH), accounts.limit_key(ALI)

        def use(at, model, tokens_in, tokens_out, account="", chat=""):
            """One counted answer at this time of the real clock."""
            with at_time(at):
                turn = limits.start_turn(account or None)
                ref = agent.guard_rails.enter_chat_ref(chat)
                try:
                    spending.add(model, tokens_in, tokens_out)
                finally:
                    agent.guard_rails.leave_chat_ref(ref)
                    limits.end_turn(turn)
        million = 1_000_000
        use("2026-12-16 18:00", LITE, million, 0, danish, "a" * 12)        # 8 days ago: not in the last 7 days
        use("2026-12-18 18:00", LITE, million, 0, danish, "b" * 12)        # the first of the 7 days: 0.25
        use("2026-12-24 15:00", LITE, 0, million, danish, "c" * 12)        # today: 1.50
        use("2026-12-24 16:00", BACKUP, million, 0, areeba, "d" * 12)      # today: 0.30
        use("2026-12-24 17:00", EMBED, million, 0, areeba, "d" * 12)       # today: 0.15, the same chat
        use("2026-12-24 18:00", "gemini-3.8-flash", million, million, danish, "c" * 12)   # no price
        with at_time("2026-12-24 20:00"):
            found = spending.summary()
        yes("today and the last 7 days; the day before them is left out", (round(found["today"], 6), round(found["week"], 6)) == (1.95, 2.2),
            found)
        yes("each account", {k: tuple(round(x, 6) for x in v) for k, v in found["accounts"].items()} == {
            limits.session_id(danish): (1.5, 1.75), limits.session_id(areeba): (0.45, 0.45)}, found["accounts"])
        yes("the average of the chats of these 7 days", found["chats"] == 3 and round(found["per_chat"], 6) == round(2.2 / 3, 6), found)
        yes("the model without a price is named, and is in no sum", found["unknown"] == {"gemini-3.8-flash": 1} and [
            m["usd"] for m in found["models"] if m["model"] == "gemini-3.8-flash"] == [None], found)
        yes("nothing of this is an estimate", not any(d["estimated"] for d in found["days"]) and len(found["days"]) == 7
            and found["days"][0]["day"].isoformat() == "2026-12-24", found["days"])
        yes("Gemini's day ends at midnight US Pacific time, as in the limits: 1 PM in Pakistan",
            (use("2026-12-25 12:30", LITE, million, 0), use("2026-12-25 13:30", LITE, million, 0))
            and {k[0] for k in counts() if k[2] == ""} == {"2026-12-24", "2026-12-25"}, list(counts()))

    with group("Point 2: the days before the counting are estimated from the call log, once"):
        import spending
        reset()
        no_use()
        log = [("2026-12-10 18:00:00", LITE, "ok", "1.0", (million, 0, 0)),             # too old
               ("2026-12-22 18:00:00", LITE, "ok", "1.0", (1000, 100, 100)),
               ("2026-12-22 18:01:00", LITE, "ok", "2.0", None),                        # no tokens written: the average
               ("2026-12-22 18:02:00", LITE, "503 UNAVAILABLE", "9.0", None),           # failed: costs nothing
               ("2026-12-22 18:03:00", "gemini-3.8-flash", "ok", "3.0", (1000, 100, 0)),   # no price
               ("2026-12-24 18:00:00", LITE, "ok", "4.0", (1000, 200, 0)),              # today, before the counting
               ("2026-12-24 19:30:00", LITE, "ok", "5.0", (9000, 900, 0))]              # after it: the ledger has it
        zone = datetime.now().astimezone().tzinfo   # the log is in the computer's own time
        log = [(datetime.strptime(at, "%Y-%m-%d %H:%M:%S").replace(tzinfo=limits.PAKISTAN).astimezone(zone).strftime(
            "%Y-%m-%d %H:%M:%S"), *rest) for at, *rest in log]
        call_log(*log)
        with at_time("2026-12-24 20:00"):
            found = spending.summary()
        days = {d["day"].isoformat(): d for d in found["days"]}
        yes("before the first count, every answer of the log is an estimate", days["2026-12-22"]["estimated"]
            and (days["2026-12-24"]["estimated"], days["2026-12-24"]["requests"], found["since"]) == (True, 2, None), found["days"])
        use("2026-12-24 19:00", LITE, 9000, 900, danish, "c" * 12)
        with at_time("2026-12-24 20:00"):
            found = spending.summary()
        days = {d["day"].isoformat(): d for d in found["days"]}
        one, counted_one = (1000 * 0.25 + 200 * 1.5) / million, (9000 * 0.25 + 900 * 1.5) / million
        yes("after it, what is counted is not taken from the log again", round(found["today"], 8) == round(one + counted_one, 8), found)
        yes("no tokens in the log: the average of the others before the counting, not of today's; a failed request and an older one "
            "cost nothing", days["2026-12-22"]["requests"] == 3 and round(days["2026-12-22"]["usd"], 8) == round(2 * one, 8)
            and round(found["week"], 8) == round(3 * one + counted_one, 8), found)
        yes("the estimated days are marked; an estimate belongs to no account and no chat", {
            d["day"].isoformat() for d in found["days"] if d["estimated"]} == {"2026-12-22", "2026-12-24"}
            and found["chats"] == 1 and set(found["accounts"]) == {"", limits.session_id(danish)}, found)
        nobody = [row["Account"] for row in __import__("admin_today").cost_by_account(found) if not row["Role"]]
        yes("the words for no account fit their place in the table (at most 70 letters, browser check)",
            len(nobody) == 1 and len(nobody[0]) <= 70 and "estimated" in nobody[0], nobody)

    with group("Point 2: the usual time, the slow time and the failed requests"):
        import spending
        now = datetime.strptime("2026-12-24 20:00", "%Y-%m-%d %H:%M").replace(tzinfo=limits.PAKISTAN)
        local = (now - timedelta(hours=2)).astimezone().strftime("%Y-%m-%d %H:%M:%S")
        old = (now - timedelta(days=9)).astimezone().strftime("%Y-%m-%d %H:%M:%S")
        call_log(*[(local, LITE, "ok", str(n), (1, 1, 0)) for n in range(1, 101)],
                 *[(local, LITE, "429 RESOURCE_EXHAUSTED", "0.2", None)] * 25, (old, LITE, "ok", "500", (1, 1, 0)))
        found = spending.times(now)
        yes("half of the answers are faster than the usual time, 95 of 100 are not slower than the slow time",
            found and (found["usual"], found["slow"]) == (50.5, 95.0), found)
        yes("the share of the failed requests, of the last 7 days only", found and (found["failed"], found["requests"]) == (25, 125), found)
        call_log(*[(old, LITE, "ok", "1", (1, 1, 0))] * 8000, *[(local, LITE, "ok", "1", (1, 1, 0))] * 2000)
        began = time.perf_counter()
        first = (spending.summary(now), spending.times(now))
        spending.summary(now), spending.times(now)
        took = time.perf_counter() - began
        yes("a log of 10,000 requests keeps the panel fast: two refreshes take less than a second", took < 1 and first[1]["requests"] == 2000,
            f"{took:.2f} s")
        call_log((local, LITE, "ok", "7", (1, 1, 0)))
        yes("and a new request is seen at once", spending.times(now)["usual"] == 7.0, spending.times(now))
        no_use()
        yes("no log: nothing is shown instead of a zero", spending.times(now) is None)

    with group("Point 2: what the admin reads in Usage"):
        import prices
        import spending
        reset()
        no_use()
        with at_time("2026-12-24 20:00"):
            use("2026-12-23 18:00", LITE, 1_200_000, 80_000, danish, "a" * 12)     # 0.30 + 0.12 = 0.42
            use("2026-12-24 18:00", "gemini-3.8-flash", 1000, 10, danish, "a" * 12)
            call_log((local, LITE, "ok", "2.0", (1, 1, 0)), (local, LITE, "ok", "4.0", (1, 1, 0)), (local, LITE, "503 UNAVAILABLE", "9.0", None),
                     (local, LITE, "ok", "3.0", (1, 1, 0)))
            words = panel_words(screen(ADMIN, PANEL))
        yes("the honest sentence", "Paid: 0, we are on the free plan. On the paid plan this would cost about 0.42 USD (116 PKR)." in words,
            words[-3000:])
        yes("today, the last 7 days and the average per chat", all(re.search(pattern, words) for pattern in (
            r"Today \| 0 USD \(0 PKR\)", r"Last 7 days \| 0\.42 USD \(116 PKR\)", r"Average per chat \| 0\.42 USD \(116 PKR\)")), words[-3000:])
        yes("per account, with the person's name", re.search(r"Danish Mirza \| homeowner \| 0 USD \(0 PKR\) \| 0\.42 USD \(116 PKR\)", words),
            words[-3000:])
        yes("the model without a price says so, in the table and in one sentence",
            re.search(r"gemini-3\.8-flash \| 1 \| 1,000 \| 10 \| price not known \| price not known", words)
            and "1 request to gemini-3.8-flash is not in this sum: price not known." in words, words[-3000:])
        yes("per Gemini request: the usual time, the slow time and the failed ones", all(text in words for text in (
            "per Gemini request", "Usual time (median) | 3.0 seconds", "Slow time (95 of 100 are faster) | 4.0 seconds",
            "Failed requests | 1 of 4 (25%)")), words[-3000:])
        yes("the prices with their date and source, and the rate of the rupee", all(text in words for text in (
            "25 December 2026", "aistudio.google.com/docs/pricing", "1 USD = 276 PKR (interbank, 23 December 2026)")), words[-3000:])
        yes("no em dash in it", "\u2014" not in words.split("Cost of the last 7 days")[-1][:3000])
        no_use()
        with at_time("2026-12-24 20:00"):
            call_log((local, LITE, "ok", "2.0", (1000, 200, 0)))
            words = panel_words(screen(ADMIN, PANEL))
        yes("a day from before the counting is marked as estimated, and no average is made up", re.search(
            r"24 December 2026 \| 1 \| 0\.0006 USD \(0\.2 PKR\) \| estimated", words) and "Average per chat | no chat was counted yet" in words,
            words[-3000:])
        no_use()
        with at_time("2026-12-24 20:00"):
            at = screen(ADMIN, PANEL)
            words = panel_words(at)
        yes("nothing used yet: zero, and no times", not at.exception and "this would cost about 0 USD (0 PKR)." in words
            and "Usual time" not in words, words[-3000:])


# =====================================================================================================================
# Point 8: what was left over from the security task
# =====================================================================================================================
if point(8):
    LOGIN_OF = {DANISH.id: next(r["email"] for r in accounts._read(accounts.HOMEOWNERS) if r["homeowner_id"] == DANISH.id),
                AREEBA.id: next(r["login_name"] for r in accounts._read(accounts.ARCHITECTS) if r["architect_id"] == AREEBA.id)}
    NEW_PW = "Made-up-new-pw-88"

    def tries(person, number, **more):
        """So many wrong old passwords in Change my password: what the person reads after each."""
        return [accounts.change_password(person, f"Made-up-wrong-{n}", NEW_PW, **more).get("error", "") for n in range(number)]

    def logs_in(person, password=None, **more):
        return accounts.login(person.role, LOGIN_OF[person.id], password or check_setup.test_password(person.id), **more)

    with group("Point 8: a wrong old password counts towards the limit of the login"):
        for person in (DANISH, AREEBA):
            reset()
            accounts.clear_all_attempts()
            own = check_setup.test_password(person.id)
            said_so = tries(person, 5)
            yes(f"{person.role}: four times \"not right\", the fifth time locked for 5 minutes",
                said_so[:4] == ["The old password is not right."] * 4 and said_so[4].startswith("Too many wrong tries. Please wait 5 minutes"), said_so)
            tried = accounts.change_password(person, own, NEW_PW)
            yes("during the wait the right old password is not tried either, and nothing changes",
                not tried["ok"] and "Too many wrong tries" in tried["error"], tried)
            yes("the login of this account waits too: it is the same limit", logs_in(person).wait > 0 and not logs_in(person).ok)
            yes("the admin's alert names the account", accounts.locked_logins()["names"] == [person.name], accounts.locked_logins())
            later = datetime.now() + accounts.LOCK + timedelta(seconds=2)
            tried = accounts.change_password(person, own, NEW_PW, now=later)
            yes("after the wait it works as before, and the new password opens the login", tried["ok"] and tried.get("mark")
                and logs_in(person, NEW_PW, now=later).ok, tried)
        reset()
        accounts.clear_all_attempts()
        for _ in range(3):
            logs_in(DANISH, "Made-up-not-it-1")
        said_so = tries(DANISH, 2)
        yes("three wrong logins and two wrong old passwords are five", "Too many wrong tries" in said_so[1] and logs_in(DANISH).wait > 0, said_so)
        accounts.clear_all_attempts()
        tries(DANISH, 4)
        short = accounts.change_password(DANISH, check_setup.test_password(DANISH.id), "short")
        said_so = tries(DANISH, 4)
        yes("the right old password clears the count, also when the new one is refused", not short["ok"] and "old password" not in short["error"]
            and said_so == ["The old password is not right."] * 4, (short, said_so))
        accounts.clear_all_attempts()
        from concurrent.futures import ThreadPoolExecutor
        real_match, checked = accounts._matches, []
        accounts._matches = lambda *a: checked.append(1) or real_match(*a)
        try:
            with ThreadPoolExecutor(20) as pool:
                list(pool.map(lambda n: accounts.change_password(DANISH, f"Made-up-guess-{n}", NEW_PW), range(20)))
        finally:
            accounts._matches = real_match
        yes("of 20 guesses at the same moment only 5 are checked", len(checked) == 5, len(checked))
        accounts.clear_all_attempts()
        real_write = accounts._write

        def held(name, *rest):
            if name == accounts.ATTEMPTS:
                raise PermissionError("open in another program")
            return real_write(name, *rest)
        accounts._write, checked = held, []
        accounts._matches = lambda *a: checked.append(1) or real_match(*a)
        try:
            tried = accounts.change_password(DANISH, "Made-up-wrong-1", NEW_PW)
        finally:
            accounts._write, accounts._matches = real_write, real_match
        yes("a try that cannot be counted is not checked", not tried["ok"] and tried["error"] == accounts.NOT_NOW and not checked, tried)
        log = [r for r in log_rows("change_password") if r["result"] == "refused"]
        yes("the activity log has the refused tries with their reason, and nothing that was typed", log and any(
            "locked for 5 minutes" in r["reason"] for r in log) and "Made-up" not in json.dumps(log), log[-3:])
        accounts.clear_all_attempts()
        tries(DANISH, 4)
        at = screen(DANISH, HOME)
        at.text_input(key="change_old_homeowner").input("Made-up-wrong-5")
        at.text_input(key="change_new_homeowner").input(NEW_PW)
        at.text_input(key="change_again_homeowner").input(NEW_PW)
        next(b for b in at.button if b.label == "Change password").click().run()
        yes("the form on the screen says how long to wait, and the person stays logged in", not at.exception
            and "Too many wrong tries. Please wait 5 minutes" in seen_on(at) and at.chat_input, seen_on(at)[:400])
        accounts.clear_all_attempts()

    with group("Point 8: Dr, Engr and Prof are titles, not names"):
        import architect_admin
        reset()
        titled = [f"{title} Areeba Ahmad" for title in ("Dr", "Dr.", "Engr", "Engr.", "Prof", "Prof.", "ENGR.", "Prof. Dr.", "Ar. Dr.")]
        yes("an architect is found with each of them", all((tools.find_architect_row(name) or {}).get("architect") == "Areeba Ahmad"
                                                           for name in titled), [n for n in titled if not tools.find_architect_row(n)])
        yes("a title alone finds nobody", not tools.match_architects("Engr.") and not tools.match_architects("Prof. Dr."))
        change("consultations.csv", {"consultation_id": "C011"}, architect="Engr. Areeba Ahmad")
        yes("a record that was edited by hand with a title is that architect's record",
            [r["architect"] for r in rows("consultations.csv", consultation_id="C011")] == ["Areeba Ahmad"], rows("consultations.csv", consultation_id="C011"))
        yes("there is one list of titles", tools.TITLE_WORDS == tools.records.TITLE_WORDS >= {"dr", "engr", "prof", "ar", "arch", "architect"})
        yes("the login name has no title", [accounts.suggested_login_name(n) for n in ("Prof. Dr. Sana Malik", "Engr Sana Malik", "Ar. Sana Malik")]
            == ["sana.malik"] * 3, accounts.suggested_login_name("Prof. Dr. Sana Malik"))
        profile = {"city": "Peshawar", "title": "Architect", "specialty": "Residential", "work_types": ["Residential"],
                   "years_experience": 5, "rate_pkr_per_sqft": 600, "available": "yes", "days": ["Mon", "Tue"],
                   "start": "10:00 AM", "end": "6:00 PM", "pause": "1:00 PM"}
        again = architect_admin.add_architect(dict(profile, name="Dr. Areeba Ahmad"))
        yes("the same architect cannot be added twice with a title", not again["ok"] and "already on Build Smart" in again["error"], again.get("error"))
        alone = architect_admin.add_architect(dict(profile, name="Prof. Engr."))
        yes("a title alone is no architect", not alone["ok"] and "not only a title" in alone["error"], alone.get("error"))
        made = architect_admin.add_architect(dict(profile, name="Engr. Sana Testwali"))
        import guards
        import reply_rules
        named = [f"{title} Areeba Ahmad is free on Monday." for title in ("Dr", "Dr.", "Engr", "Engr.", "Prof", "Prof.")]
        yes("the reply check knows an architect behind a title", not [t for t in named if guards.unknown_names(t, ["Hi"])], [guards.unknown_names(t, ["Hi"]) for t in named])
        yes("and still finds an invented name behind one", all(guards.unknown_names(t.replace("Areeba Ahmad", "Zubair Ahmed"), ["Hi"]) == ["Zubair Ahmed"]
                                                               for t in named), [guards.unknown_names(t.replace("Areeba Ahmad", "Zubair Ahmed"), ["Hi"]) for t in named])
        yes("an architect saved with a title may be named without it", guards.unknown_names("Sana Testwali is free on Monday.", ["Hi"]) == []
            and guards.unknown_names("Engr. Sana Testwali is free on Monday.", ["Hi"]) == [], guards.architect_names())
        yes("the dot of a title does not end a sentence", reply_rules.sentences_of("Engr. Sana Testwali is free. Prof. Areeba Ahmad is not.")
            == ["Engr. Sana Testwali is free.", "Prof. Areeba Ahmad is not."], reply_rules.sentences_of("Engr. Sana Testwali is free. Prof. Areeba Ahmad is not."))
        yes("an architect saved with a title is found without it, and the other way round", made["ok"] and made["login_name"] == "sana.testwali" and all(
            (tools.find_architect_row(n) or {}).get("architect_id") == made["architect_id"] for n in ("Sana Testwali", "Prof. Sana Testwali", "Engr. Sana Testwali")), made.get("error"))

    with group("Point 8: the names in the records are read once for a screen run and for a reply check"):
        import collections
        import threading

        import guards
        reset()
        read, real_rows = collections.Counter(), tools.read_rows

        def counted_rows(name, *rest, **more):
            read[name] += 1
            return real_rows(name, *rest, **more)
        for word in "kitchen garden roof stairs garage window door bathroom basement balcony fence gate lift tank solar".split():
            learning.add_lesson("lock", f"Nadia Ali and Zubaida Testwali asked about the {word}", "a reply", f"The reply about the {word} says what no record says")
        tools.read_rows = counted_rows
        try:
            import admin_feedback
            names_of = getattr(guards, "names_once", contextlib.nullcontext)
            with names_of():
                for lesson in learning.groups()[:15]:
                    admin_feedback.mask_for_screen(lesson["key"]), admin_feedback.mask_for_screen(lesson["lessons"][0]["message"])
            fifteen = {name: read[name] for name in guards.HOMEOWNER_FILES}
            read.clear()
            panel = screen(ADMIN, PANEL)
            read.clear()
            panel.run()
            refresh = dict(read)
            read.clear()
            history = [types.Content(role="user", parts=[types.Part(text="Which architects can design a villa in Karachi?")])]
            reply = ("These architects have shown villas: Ahmed Mehmood, Salman Ahmed and Shawal Khan. Ahmed Mehmood works in Peshawar. "
                     "Salman Ahmed is from Karachi. You can look at each portfolio and decide. Which one would you like to see?")
            events = [{"name": "find_architects_search", "args": {}, "result": {"ok": True, "architects": real_rows("architects.csv")}}]
            does(DANISH, agent.check_reply, None, history, "Which architects can design a villa in Karachi?", reply, events)
            one_check = dict(read)
        finally:
            tools.read_rows = real_rows
        yes("15 problems: each record file with homeowners' names is read once, not once for every text", set(fifteen.values()) == {1}, fifteen)
        yes("one refresh of the admin panel with 15 problems reads fewer than 60 record files", sum(refresh.values()) < 60, (sum(refresh.values()), refresh))
        yes("one reply check reads the names once: 8 files in all (18 before), of which two for the person's own project",
            one_check.get("architects.csv") == 1 and sum(one_check.values()) <= 8, one_check)
        words = panel_words(panel)
        yes("a name nobody has an account for is still shown, another homeowner's name is hidden", "Zubaida Testwali asked about" in words
            and "Nadia Ali and" not in words, words[-1500:])
        accounts.signup("Zubaida Testwali", "zubaida.testwali@demo.invalid", NEW_PW, "Peshawar")
        words = panel_words(panel.run())
        yes("a person who signs up is hidden from the next refresh on", "Testwali asked about" not in words and "[person]" in words, words[-1500:])
        with guards.names_once():
            before = guards.account_names()
            before.add("Somebody Else")
            seen = []
            other = threading.Thread(target=lambda: (accounts.signup("Hina Testwali", "hina.testwali@demo.invalid", NEW_PW, "Peshawar"),
                                                     seen.append(guards.account_names())))
            other.start()
            other.join()
            same = guards.account_names()
        yes("inside one run the names stay the same, nobody changes them for the others, and another run reads its own",
            "Hina Testwali" not in same and "Somebody Else" not in same and "Hina Testwali" in seen[0], (same, seen))
        yes("nothing is kept after the run, also when it was stopped by an error", "Hina Testwali" in guards.account_names())
        with contextlib.suppress(RuntimeError), guards.names_once():
            guards.account_names()
            raise RuntimeError("stopped")
        accounts.signup("Mina Testwali", "mina.testwali@demo.invalid", NEW_PW, "Peshawar")
        yes("and so the next one reads again", "Mina Testwali" in guards.account_names())

    with group("Point 8: every check removes its temporary folder, also when it fails"):
        import subprocess
        from concurrent.futures import ThreadPoolExecutor

        def leaves(number, *command, **more) -> tuple:
            """Run it with a Temp folder of its own: (exit code, what it left there)."""
            private = work / f"temp_of_child_{number}"
            private.mkdir()
            env = {k: v for k, v in os.environ.items() if not k.startswith("BUILD_SMART_") and k != "APPROVAL_SECRET"}
            env.update(TMP=str(private), TEMP=str(private), TMPDIR=str(private), GEMINI_API_KEY="", BUILD_SMART_EMBEDDINGS="off", **more)
            done = subprocess.run([sys.executable, *command], cwd=HERE, env=env, capture_output=True, text=True, encoding="utf-8", timeout=120)
            return done.returncode, sorted(p.name for p in private.iterdir()), done.stderr[-300:]
        make = ("import check_setup; folder = check_setup.temp_folder(); (folder / 'a').mkdir(); file = folder / 'a' / 'b.txt'; "
                "file.write_text('x'); file.chmod(0o400); ")   # read-only, as the files of a git repository are on Windows
        jobs = [("-c", make + "raise RuntimeError('a check failed')"), ("-c", make + "raise SystemExit(1)"),
                ("-c", "import chat_check, test_tools")]
        failing = ["screen_test.py", "app_check.py"]
        with ThreadPoolExecutor(5) as pool:
            found = list(pool.map(lambda job: leaves(job[0], *job[1]), enumerate(jobs)))
            found += list(pool.map(lambda job: leaves(job[0], job[1], BUILD_SMART_EXIT_TEST="fail"), enumerate(failing, len(jobs))))
        yes("the folder goes away after an error and after an exit", [f[:2] for f in found[:2]] == [(1, []), (1, [])], found[:2])
        yes("only importing the live suites leaves nothing", found[2][:2] == (0, []), found[2])
        yes("a suite that fails leaves nothing", [f[:2] for f in found[3:]] == [(1, []), (1, [])], found[3:])
        others = [f"{p.name}:{n}" for p in sorted(HERE.glob("*.py")) for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1)
                  if "mkdtemp(" in line and p.name != "check_setup.py" and p.name != Path(__file__).name]
        yes("no other file makes a temporary folder by itself: all use check_setup.temp_folder", not others, others)


print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
