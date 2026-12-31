# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
The language switch of the homeowner's page (27 December 2026): Auto, English, Roman Urdu, اردو. No Gemini, no API key: a pretend
Gemini, on a temporary copy of the made-up demo data.

    uv run test_language.py

Auto must be the page as it was; the other suites check that. Here: every fixed text has its words, the login page, the chat, the
start buttons, a choice that stays with its account, and the two other screens, which stay in English.
"""
import ast
import json
import os
import re
import sys
import threading
import time
from datetime import date, datetime, timedelta
from pathlib import Path

import console

console.utf8_output()
HERE = Path(__file__).parent
import check_setup  # noqa: E402

work = check_setup.isolate("language")
os.environ["BUILD_SMART_TODAY"] = "2026-11-25"
os.environ["BUILD_SMART_TEST_NO_BURST"] = "1"
os.environ["BUILD_SMART_EMBEDDINGS"] = "off"
os.environ["GEMINI_API_KEY"] = "pretend-key-never-sent"
import limits  # noqa: E402
for limit_name in limits.SETTING_NAMES:
    os.environ[limit_name] = "1000000"

import access  # noqa: E402
import accounts  # noqa: E402
import agent  # noqa: E402
import chat_store  # noqa: E402
import conduct  # noqa: E402
import conduct_ui  # noqa: E402
import demo_door  # noqa: E402
import language  # noqa: E402
import language_choice  # noqa: E402
import learning  # noqa: E402
import message_schema  # noqa: E402
import one_turn  # noqa: E402
import page_words  # noqa: E402
import reply_rules  # noqa: E402
import slack_bot  # noqa: E402
import slack_link  # noqa: E402
import tools  # noqa: E402
from google.genai import types  # noqa: E402
from page_words import WORDS, say  # noqa: E402
from streamlit.testing.v1 import AppTest  # noqa: E402

accounts.ROUNDS = 4
learning.LEARNING_DIR = work / "learning"
tools.reset_demo_data(move_to_today=False)
passed = failed = 0
CHOICES = ("english", "roman_urdu", "urdu_script")
URDU = re.compile("[\u0600-\u06ff]")
ALI, NADIA = check_setup.as_homeowner("Ali Khan"), check_setup.as_homeowner("Nadia Ali")
ADMIN = accounts.Identity("admin", "admin", "Admin")
MODES = {"architect": "📐 Architect side (demo)", "admin": "🛠️ Admin panel", "homeowner": "🏠 Homeowner chat"}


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
        language.chosen.set(None)
        if error is not None and not isinstance(error, (KeyboardInterrupt, SystemExit)):
            yes(f"{self.name}: the group ran to its end (it crashed instead)", False, f"{kind.__name__}: {error}")
            return True


# ---------- a pretend Gemini and a page ----------
def said(text):
    return types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(role="model", parts=[types.Part(text=text)]))])


def called(tool, **args):
    return types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(
        role="model", parts=[types.Part(function_call=types.FunctionCall(name=tool, args=args), thought_signature=b"s")]))])


class Gemini:
    """Its answers in order. heard: the person's words with the app's notes; modes: whether a tool could be called."""
    def __init__(self, *answers):
        self.queue, self.heard, self.modes, self.models = list(answers), [], [], self

    def generate_content(self, model, contents, config):
        self.heard.append(" ".join(p.text for p in contents[-1].parts or [] if p.text))
        chosen = config.tool_config and config.tool_config.function_calling_config
        self.modes.append((str(chosen.mode).rsplit(".", 1)[-1], chosen.allowed_function_names) if chosen else ("", None))
        return self.queue.pop(0)


def page(who=None, gemini=None, **state):
    at = AppTest.from_file(str(HERE / "app.py"), default_timeout=300)
    if who is not None:
        at.session_state["logins"] = check_setup.slots(who)
        at.session_state["mode"] = MODES[who.role]
    at.session_state["test_client"] = gemini or Gemini()
    for key, value in state.items():
        at.session_state[key] = value
    return at.run()


def words(at) -> str:
    """Everything a person can read on the page."""
    kinds = (at.title, at.markdown, at.caption, at.button, at.text_input, at.selectbox, at.expander, at.tabs, at.info, at.warning, at.error, at.success,
             at.chat_input)
    return "\n".join(str(text) for kind in kinds for e in kind for text in (
        getattr(e, "label", ""), getattr(e, "value", "") if not hasattr(e, "options") else "", getattr(e, "placeholder", ""), getattr(e, "help", "")) if text)


def choose(at, choice, place="side"):
    return at.segmented_control(key=f"page_language_{place}").set_value(choice).run()


def picked(at, place="side"):
    found = [s for s in at.segmented_control if s.key == f"page_language_{place}"]
    return found[0].value if found else None


def write(at, text):
    return at.chat_input[0].set_value(text).run()


def replies(at) -> list[str]:
    return [m["text"] for m in at.session_state["messages"] if m["role"] == "assistant"]


def free_slot(name="Areeba Ahmad", number=0) -> dict:
    return [s for s in tools.read_rows("consultation_slots.csv") if s["architect"] == name and s["status"] == "free"
            and s["date"] > "2026-11-26" and date.fromisoformat(s["date"]).weekday() < 5][number]


def bookings() -> list[dict]:
    return [r for r in tools.read_rows("consultations.csv") if r["homeowner_id"] == ALI.id]


# =====================================================================================================================
with group("1. Every fixed text has its words"):
    asked = {}
    for name in ("app.py", "access.py", "slack_ui.py", "conduct_ui.py", "demo_door.py"):
        for node in ast.walk(ast.parse((HERE / name).read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and getattr(node.func, "id", "") in ("say", "words") and node.args:
                try:
                    asked[ast.literal_eval(node.args[0])] = name
                except ValueError:
                    pass   # a variable: the lists below
    tree = ast.parse((HERE / "app.py").read_text(encoding="utf-8"))
    app_value = lambda name: next(ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == name)  # noqa: E731
    asked.update({label: "a start button" for card in app_value("START_CARDS") for label, _ in card["examples"]})
    asked.update({text: "a thank you" for _, text in app_value("FEEDBACK_SAVED").values()})
    asked.update({text: "why a thumb down" for text in learning.REASONS.values()})
    asked.update({text: "Report a problem" for text in (*conduct.KINDS, conduct_ui.APP, f"Please write what happened, in {conduct.TEXT_MIN} to {conduct.TEXT_MAX} characters.",
                                                        f"You can send {conduct.PER_DAY} reports in 24 hours at most. Please try again tomorrow.")})
    asked.update({access.TITLES["homeowner"]: "access.py", access.WHO["homeowner"].capitalize(): "access.py", access.OTHER_CITY: "access.py", access.DEMO_COPY: "access.py",
                  access.DEMO_SIGNUP: "access.py",
                  **dict.fromkeys(filter(None, demo_door.WORDS["homeowner"]), "demo_door.py"), **{what: "demo_door.py" for _, what in demo_door.PEOPLE["homeowner"]}})
    yes("each text the page asks for is in the list", len(asked) > 50 and not set(asked) - set(WORDS), set(asked) - set(WORDS))
    code = "".join((HERE / name).read_text(encoding="utf-8") for name in ("accounts.py", "access.py", "conduct.py"))
    unused = [key for key in WORDS if key not in asked and re.split(r"\{n\}", key)[0].strip() not in code]
    yes("the list holds nothing that no page says", not unused, unused)
    places = lambda text: sorted(re.findall(r"\{\w+\}", text))  # noqa: E731
    yes("both translations have the same places to fill and the same bold marks", all(
        places(key) == places(ro) == places(ur) and key.count("**") == ro.count("**") == ur.count("**") for key, (ro, ur) in WORDS.items()),
        [key for key, (ro, ur) in WORDS.items() if not places(key) == places(ro) == places(ur)])
    yes("Urdu is in Urdu letters, Roman Urdu is not", all(URDU.search(ur) and not URDU.search(ro.replace("اردو", "")) for ro, ur in WORDS.values()))
    yes("no long dash, and no text is left in English by mistake", not any("—" in t or "–" in t for pair in WORDS.values() for t in pair)
        and [key for key, (ro, _) in WORDS.items() if ro == key] == ["Log in", "Password", "Account", "Log out", "Build Smart AI Assistant", "Site visit report"],
        [key for key, (ro, _) in WORDS.items() if ro == key])
    yes("without a choice, and with English, a text is as it is written", all(say(key) == key and say(key, "english") == key for key in WORDS if "{" not in key))
    language.chosen.set("urdu_script")
    yes("a number in a sentence is kept", say("Too many wrong tries. Please wait 4 minutes and try again.") == "کئی بار غلط لکھا گیا۔ 4 منٹ رک کر دوبارہ کوشش کریں۔"
        and say("Too many wrong tries. Please wait 1 minute and try again.").count("1") == 1)
    yes("a text that is not in the list is shown as it is", say("Something new") == "Something new")

with group("1. What an account answers has its words too"):
    before = datetime(2026, 11, 25, 12, 0)
    pw = "Made-up-pass-1"
    told = [accounts.login("homeowner", "nobody@demo.invalid", "wrong-one").error]
    told += [accounts.signup(*data).get("error") for data in (
        ("علی", "a.b@demo.invalid", pw, "Lahore"), ("Sana Malik", "no-address", pw, "Lahore"), ("Sana Malik", "a.b@demo.invalid", "short", "Lahore"),
        ("Sana Malik", "a.b@demo.invalid", "x" * 80, "Lahore"), ("Sana Malik", "a.b@demo.invalid", "sana malik", "Lahore"), ("Sana Malik", "a.b@demo.invalid", pw, "L4hore"),
        ("Sana Malik", accounts.homeowner_by_id(ALI.id)["email"], pw, "Lahore"))]
    told += [accounts.change_password(ALI, "not-my-password", pw)["error"], accounts.locked_text(60), accounts.locked_text(290), accounts.NOT_NOW, accounts.SIGNUP_FULL,
             accounts.SIGNUP_DAY_FULL]
    for choice, letters in (("urdu_script", True), ("roman_urdu", False)):
        shown = [say(text, choice) for text in told]
        yes(f"{choice}: every answer of login, sign-up and change password", all(told) and all(a != b and bool(URDU.search(a)) is letters for a, b in zip(shown, told)),
            [a for a, b in zip(shown, told) if a == b])

with group("1. The start requests are understood in each language"):
    for choice, texts in agent.START_IN.items():
        yes(f"{choice}: the same buttons, each known as its button, in its own language", texts.keys() == agent.START_REQUESTS.keys() and all(
            agent.start_label(text, []) == label and message_schema.check(text).ok and agent.language_of(text) == choice for label, text in texts.items()))
        yes(f"{choice}: the agreement, the report and the drawings are shown at once", [
            reply_rules.read_request(texts[label], agent.STATUS_PHRASE_RE) for label in ("My agreement", "Site visit report", "My drawings")]
            == [("hiring", "show_agreement"), ("site_visit", "list"), ("site_visit", "drawings")])
        mine = app_value("EXAMPLES_IN")[choice]["My consultations"]
        yes(f"{choice}: and so are the own consultations", reply_rules.read_request(mine, agent.STATUS_PHRASE_RE) == ("consultation", "list") and agent.language_of(mine) == choice
            and message_schema.check(mine).ok, mine)
    yes("in English too", reply_rules.read_request(next(t for card in app_value("START_CARDS") for label, t in card["examples"] if label == "My consultations"),
                                                   agent.STATUS_PHRASE_RE) == ("consultation", "list"))

# =====================================================================================================================
with group("2. The login page"):
    at = page()
    yes("it starts with Auto, in English", picked(at, "login") == "auto" and at.title[0].value == "Log in to Build Smart" and not at.exception, at.exception)
    choose(at, "urdu_script", "login")
    text = words(at)
    # 27 December 2026: the online copy says that it is a demo before anybody types a name or an email; a laptop does not
    os.environ["BUILD_SMART_DEPLOYED"] = "yes"
    online, side = page(), page(mode=MODES["architect"])
    told = [e.value for e in choose(online, "urdu_script", "login").info]
    yes("the online copy says that it is a demo, in the chosen language, and in English for an architect", told == [say(access.DEMO_COPY, "urdu_script")] and "ڈیمو" in told[0]
        and [e.value for e in side.info] == [access.DEMO_COPY] and not online.exception and not side.exception, (told, [e.value for e in side.info]))
    yes("... not on the admin's login and not after a login", access.DEMO_COPY not in words(page(mode=MODES["admin"])) and access.DEMO_COPY not in words(page(ALI)))
    os.environ.pop("BUILD_SMART_DEPLOYED")
    yes("on a laptop there is no such line", access.DEMO_COPY not in words(page()) and "ڈیمو" not in text)
    yes("in Urdu: the title, both tabs, every field and button", at.title[0].value == "بلڈ سمارٹ میں لاگ اِن کریں" and all(
        say(key, "urdu_script") in text for key in ("Log in", "Sign up", "Your email", "Password", "Your city", "Password again")) and "Your email" not in text
        and not at.exception, text)
    at.text_input(key="login_who_homeowner").set_value("ali.khan@demo.invalid")
    at.text_input(key="login_pw_homeowner").set_value("not-the-password")
    next(b for b in at.button if b.label == "لاگ اِن").click().run()
    yes("a wrong password is said in Urdu", any("درست نہیں" in e.value for e in at.error), [e.value for e in at.error])
    yes("a city of another name in the list is said in Urdu too", at.selectbox(key="signup_city").options[-1] == "کوئی اور شہر")

    def sign_up(at, name, mail, password, city="Lahore"):
        at.text_input(key="signup_name").set_value(name)
        at.text_input(key="signup_email").set_value(mail)
        at.selectbox(key="signup_city").set_value(city)
        at.text_input(key="signup_pw1").set_value(password)
        at.text_input(key="signup_pw2").set_value(password)
        return [b for b in at.button if b.label in ("نیا اکاؤنٹ بنائیں", "Sign up", "Naya account banayein")][-1].click().run()
    yes("no city is chosen beforehand (29 December 2026: it was the first of the list, Abbottabad)", at.selectbox(key="signup_city").value is None)
    sign_up(at, "Hina Noor", "hina.noor@demo.invalid", "Made-up-pass-1", city=None)
    yes("without a city there is no account, and the page asks for it, in Urdu", any("اپنا شہر چنیں" in e.value for e in at.error)
        and not [r for r in accounts._read(accounts.HOMEOWNERS) if r["email"] == "hina.noor@demo.invalid"], [e.value for e in at.error])
    sign_up(at, "Hina Noor", "hina.noor@demo.invalid", "short")
    yes("a short password too", any("کم از کم 8 حروف" in e.value for e in at.error), [e.value for e in at.error])
    sign_up(at, "Hina Noor", "hina.noor@demo.invalid", "Made-up-pass-1")
    hina = accounts.Identity("homeowner", at.session_state["logins"]["homeowner"]["id"], "Hina Noor")
    yes("after the sign-up the chat is in Urdu, and the account keeps it", at.title[0].value == "بلڈ سمارٹ اے آئی اسسٹنٹ" and picked(at) == "urdu_script"
        and language_choice.of(hina) == "urdu_script" and not at.exception, (at.exception, language_choice.of(hina)))
    again = page(hina)
    yes("a new browser session (a refresh) after the login: Urdu from the account", again.title[0].value == "بلڈ سمارٹ اے آئی اسسٹنٹ" and picked(again) == "urdu_script")
    yes("another account is not touched", picked(page(ALI)) == "auto" and language_choice.of(ALI) is None)
    out = next(b for b in at.button if b.key == "logout_homeowner").click().run()
    yes("after Log out the login page stays in the language", out.title[0].value == "بلڈ سمارٹ میں لاگ اِن کریں" and picked(out, "login") == "urdu_script")
    out.text_input(key="login_who_homeowner").set_value(accounts.homeowner_by_id(ALI.id)["email"])
    out.text_input(key="login_pw_homeowner").set_value(check_setup.test_password(ALI.id))
    next(b for b in out.button if b.label == "لاگ اِن").click().run()
    yes("the next person in the same window gets their own language", picked(out) == "auto" and out.title[0].value == "Build Smart AI Assistant"
        and language_choice.of(ALI) is None and not out.exception, (picked(out), out.exception))
    later = page()
    choose(later, "roman_urdu", "login")
    later.text_input(key="login_who_homeowner").set_value("hina.noor@demo.invalid")
    later.text_input(key="login_pw_homeowner").set_value("Made-up-pass-1")
    next(b for b in later.button if b.label == "Log in").click().run()
    yes("a language picked on the login page counts over the older choice", picked(later) == "roman_urdu" and language_choice.of(hina) == "roman_urdu"
        and "Nayi chat" in words(later), (picked(later), language_choice.of(hina)))
    accounts.admin_reset_homeowner(hina.id, "Temporary-pass-9")
    at = page()
    choose(at, "urdu_script", "login")
    at.text_input(key="login_who_homeowner").set_value("hina.noor@demo.invalid")
    at.text_input(key="login_pw_homeowner").set_value("Temporary-pass-9")
    next(b for b in at.button if b.label == "لاگ اِن").click().run()
    yes("the page for a new password is in the language as well", at.title[0].value == "نیا پاس ورڈ چنیں" and "عارضی" in words(at) and picked(at, "login") == "urdu_script")

# =====================================================================================================================
with group("3. The chat in Auto is as before"):
    gemini = Gemini(said("Aap ka plot kis shehar mein hai?"), said("In which city is your plot?"))
    at = page(ALI, gemini)
    text = words(at)
    # 29 December 2026: a card's name was in English and Urdu at the same time, in Auto only. Now a page is in one language, and the switch changes all of it
    yes("English labels and English cards", "New chat" in text and "**Find an architect**" in [m.value for m in at.markdown] and "Search by city" in text)
    write(at, "Mujhe ghar banwana hai")
    write(at, "I want to build a house")
    yes("each reply in the language of its message", "The person chose" not in " ".join(gemini.heard) and "Roman Urdu" in gemini.heard[0].split("[Reply language:")[1][:40] and "plain English" in gemini.heard[1]
        and replies(at) == ["Aap ka plot kis shehar mein hai?", "In which city is your plot?"], (gemini.heard, replies(at)))
    yes("nothing is saved for the account", language_choice.of(ALI) is None and not language_choice.path().exists() or "HO001" not in language_choice.path().read_text(encoding="utf-8"))

with group("3. The chat in Urdu, for a person who types Roman Urdu"):
    slot, had = free_slot(), len(bookings())
    gemini = Gemini(said("In which city is your plot?"), said("آپ کا پلاٹ کس شہر میں ہے؟"),
                    called("find_architects", action="free_times", architect=slot["architect"], date=slot["date"]),
                    called("consultation", action="book", architect=slot["architect"], date=slot["date"], time=slot["time"]), said("کیا میں یہ درخواست بھیج دوں؟"),
                    called("consultation", action="book", architect=slot["architect"], date=slot["date"], time=slot["time"]),
                    said("آپ کی درخواست بھیج دی گئی ہے، اور اب جواب کا انتظار ہے۔"))
    at = choose(page(ALI, gemini), "urdu_script")
    text = words(at)
    yes("the labels, the start cards, the message box and the steps are in Urdu", not at.exception and all(t in text for t in (
        "نئی چیٹ", "یہ چیٹ حذف کریں", "لاگ آؤٹ", "آرکیٹیکٹ تلاش کریں", "السلام علیکم! آپ کے تعمیراتی", "آپ کا پروجیکٹ", "اپنا پیغام لکھیں", "نومبر"))
        and not any(t in text for t in ("New chat", "Delete this chat", "Find an architect", "Type your message", "Search by city", "Your project")), text)
    write(at, "Mujhe ghar banwana hai")
    yes("Gemini is told to answer in Urdu script, and an English draft is written again", "Urdu written in Urdu script" in gemini.heard[0]
        and "also when they write in another language" in gemini.heard[0] and len(gemini.heard) == 2
        and replies(at) == ["آپ کا پلاٹ کس شہر میں ہے؟"], (gemini.heard, replies(at)))
    write(at, f"{slot['architect']} ke saath {slot['date']} ko {slot['time']} par consultation book kar dein")
    yes("the request waits on an Urdu card", one_turn.CARD_TITLE["urdu_script"] in words(at) and any(b.label == "جی ہاں، کر دیں" for b in at.button)
        and len(bookings()) == had, words(at)[-600:])
    next(b for b in at.button if b.label == "جی ہاں، کر دیں").click().run()
    yes("its Yes saves it once", len(bookings()) == had + 1 and "بھیج دی گئی" in replies(at)[-1] and not at.exception, (len(bookings()), replies(at)[-1:]))
    choose(at, "english")
    yes("back to English in the middle of the chat: the page changes, what was said stays", "New chat" in words(at) and replies(at)[0] == "آپ کا پلاٹ کس شہر میں ہے؟"
        and language_choice.of(ALI) == "english" and not at.exception)
    gemini.queue = [said("You have one request waiting for the answer of Areeba Ahmad.")]
    write(at, "Meri consultations dikhao")
    yes("English is chosen: a message in Roman Urdu is answered in English", "plain English" in gemini.heard[-1], gemini.heard[-1:])
    choose(at, "auto")
    gemini.queue = [said("Aap ki ek request jawab ke intezar mein hai.")]
    write(at, "Meri consultations dikhao")
    yes("Auto again: the language of the message counts, and the account keeps no choice", "Roman Urdu" in gemini.heard[-1].split("[Reply language:")[1][:40]
        and language_choice.of(ALI) is None, gemini.heard[-1:])

with group("3. What the code says itself follows the choice"):
    for choice, secret, bye in (("urdu_script", "گیا۔ چیٹ میں key", "اللہ حافظ! بلڈ سمارٹ"), ("roman_urdu", "nahi bheja gaya", "Allah Hafiz!"), ("english", "not sent to Gemini", "Goodbye!")):
        gemini = Gemini(RuntimeError("503 UNAVAILABLE"))
        at = page(ALI, gemini)
        choose(at, choice)
        write(at, "my api_key = abc123456789")
        write(at, {"urdu_script": "bye", "roman_urdu": "bye", "english": "Allah Hafiz"}[choice])
        yes(f"{choice}: a secret in a message, and the goodbye, whatever language was typed", secret in replies(at)[0].replace("\u2066", "").replace("\u2069", "") and replies(at)[1].startswith(bye)
            and not gemini.heard, replies(at))
        next(b for b in at.button if b.label == say("Delete this chat", choice)).click().run()
        yes(f"{choice}: the question before a chat is deleted", one_turn.FORGET_ASK[choice] in replies(at)[-1], replies(at)[-1:])
        choose(at, "auto")

with group("3. The start buttons ask in the chosen language"):
    for choice in ("roman_urdu", "urdu_script", "english"):
        texts = agent.START_IN.get(choice, agent.START_REQUESTS)
        for label in ("Book a consultation", "My agreement"):
            gemini = Gemini(*([said("کیا آپ نے پہلے کبھی مشاورت بک کی ہے؟" if choice == "urdu_script" else "Kya aap ne pehle consultation book ki hai?" if choice == "roman_urdu"
                                   else "Have you booked a consultation before?")] if label.startswith("Book") else
                              [called("hiring", action="show_agreement"), said("آپ کا کوئی معاہدہ نہیں ہے۔" if choice == "urdu_script" else "Aap ka koi agreement nahi hai."
                                                                               if choice == "roman_urdu" else "You have no agreement yet.")]))
            at = page(ALI, gemini)
            if picked(at) != choice:
                choose(at, choice)
            next(b for b in at.button if b.label == say(label, choice)).click().run()
            sent = at.session_state["messages"][0]["text"]
            right = gemini.modes[0][0] == "NONE" if label.startswith("Book") else gemini.modes[0] == ("ANY", ["hiring"])
            yes(f"{choice}: '{label}' sends its request in that language, and {'only asks' if label.startswith('Book') else 'looks it up at once'}",
                sent == texts[label] and right and not at.exception, (sent, gemini.modes))
        at = page(ALI, Gemini(said("Areeba Ahmad.")))
        text = next(b.help for b in at.button if b.label == say("Who is free?", choice))
        day = "26 نومبر" if choice == "urdu_script" else "26 November"
        yes(f"{choice}: 'Who is free?' names the next working day in that language", day in text and agent.language_of(text) == choice, text)
        yes(f"{choice}: the help of a card is in one language", all(bool(URDU.search(m.help)) is (choice == "urdu_script") for m in at.markdown if m.help and "Build Smart" in m.help))
    choose(page(ALI), "auto")

# =====================================================================================================================
with group("3. Open in the side panel writes in the chosen language too"):   # 27 December 2026: that part refreshes by itself, without begin()
    def press():
        import streamlit as st
        import language
        import page_words
        language.chosen.set(None)   # as at the start of a part that refreshes by itself
        page_words.again()
        st.markdown(str(language.chosen.get()))
    got = {}
    for choice in ("urdu_script", "roman_urdu", "english", "auto", None):
        at = AppTest.from_function(press, default_timeout=300)
        if choice:
            at.session_state["page_language"] = page_words.AUTO if choice == "auto" else choice
        got[choice] = at.run().markdown[0].value
    yes("the language of this browser session, and none in Auto", got == {"urdu_script": "urdu_script", "roman_urdu": "roman_urdu", "english": "english", "auto": "None", None: "None"}, got)
    opened = (HERE / "app.py").read_text(encoding="utf-8").split("def open_from_update(", 1)[1].split("\ndef ", 1)[0]
    yes("Open sets it before it writes into the chat", "page_words.again()" in opened and opened.index("page_words.again()") < opened.index("chat_language()"))

with group("4. The two other screens stay in English"):
    language_choice.keep(ALI, "urdu_script")
    at = page(ALI)
    slots = {**check_setup.slots(ALI), **check_setup.slots(check_setup.as_architect("Areeba Ahmad")), **check_setup.slots(ADMIN)}
    at.session_state["logins"] = slots
    for mode, sign in (("architect", "My portfolio"), ("admin", "Overview")):
        at.radio(key="mode").set_value(MODES[mode]).run()
        text = words(at)
        yes(f"{mode}: no switch, and its labels in English, in the same window", not at.segmented_control and "Log out" in text and sign in text and "لاگ آؤٹ" not in text
            and not at.exception, (at.exception, [s.key for s in at.segmented_control]))
    at.radio(key="mode").set_value(MODES["homeowner"]).run()
    yes("back in the homeowner's chat: Urdu again", picked(at) == "urdu_script" and "نئی چیٹ" in words(at))
    language_choice.keep(ALI, None)

with group("5. The choice is kept, and only for its account"):
    language_choice.clear()
    yes("no file: Auto", language_choice.of(ALI) is None)
    yes("kept for one account", language_choice.keep(ALI, "roman_urdu") and language_choice.of(ALI) == "roman_urdu" and language_choice.of(NADIA) is None
        and json.loads(language_choice.path().read_text(encoding="utf-8")) == {ALI.id: "roman_urdu"})
    language_choice.keep(NADIA, "urdu_script")
    language_choice.keep(ALI, None)
    yes("Auto takes it out, and the other one stays", language_choice.of(ALI) is None and language_choice.of(NADIA) == "urdu_script")
    language_choice.path().write_text('{"HO001": "klingon", "HO006": ["x"]}', encoding="utf-8")
    yes("a word that is no language means Auto", language_choice.of(ALI) is None and picked(page(ALI)) == "auto")
    language_choice.path().write_text("{broken", encoding="utf-8")
    yes("a broken file means Auto, and the next choice works", language_choice.of(ALI) is None and language_choice.keep(ALI, "english") and language_choice.of(ALI) == "english")
    language_choice.keep(NADIA, "urdu_script")
    real, kept = Path.read_text, language_choice.path().read_bytes()

    def held(self, *args, **more):
        if self == language_choice.path():
            raise PermissionError(13, "held by another program")
        return real(self, *args, **more)
    Path.read_text = held
    try:
        result = language_choice.of(ALI), language_choice.keep(ALI, "roman_urdu")
    finally:
        Path.read_text = real
    yes("held by another program: no error, and the other choices are not lost", result == (None, False) and language_choice.path().read_bytes() == kept, result)
    tools.reset_demo_data(move_to_today=False, clear_chats=True)
    yes("a demo reset forgets every choice", not language_choice.path().exists())

with group("6. It stays on its page"):
    language.chosen.set("urdu_script")
    elsewhere = []
    thread = threading.Thread(target=lambda: elsewhere.append((language.chosen.get(), agent.reply_language("Mujhe ghar banwana hai", []))))
    thread.start()
    thread.join()
    yes("another person's page, or Slack, at the same moment is not in this language", elsewhere == [(None, "roman_urdu")], elsewhere)
    language.chosen.set(None)
    real = slack_bot.is_on, slack_bot.start, slack_bot.status
    slack_bot.is_on, slack_bot.start = (lambda: True), (lambda: None)
    slack_bot.status = lambda: {"on": True, "state": "connected", "workspace": "Demo", "name": "x", "since": "", "error": "", "connections": 1}
    try:
        at = choose(page(ALI), "urdu_script")
        next(b for b in at.button if b.key == "slack_new_code").click().run()
        text = words(at)
        yes("Slack in the Account section: its button and its lines in Urdu, the line to copy as it is", "کوڈ لیں" in text and "10 منٹ" in text
            and any(re.fullmatch(r"connect \w{4}-\w{4}", c.value) for c in at.code), text[-500:])
        code = next(c.value for c in at.code).split()[1]
        slack_link.use_code("T1:U1", code, "Demo", "D1")
        at.run()
        yes("connected: said in Urdu, with the day in Urdu", "سے جڑا ہوا ہے" in words(at) and any(b.label == "الگ کریں" for b in at.button), words(at)[-400:])
    finally:
        slack_bot.is_on, slack_bot.start, slack_bot.status = real

print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
