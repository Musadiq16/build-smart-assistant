# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
The whole way by clicks (29 December 2026): a list of architects as cards, free days and times as buttons, the card with the green tick
after a yes, the Account menu with Log out on top, and the unread number in the title of the browser's tab. No Gemini, no API key: a
pretend Gemini on a temporary copy of the made-up demo data.

    uv run test_chat_cards.py
"""
import os
import re
import sys
import time
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

import console

console.utf8_output()
HERE = Path(__file__).parent
import check_setup  # noqa: E402

work = check_setup.isolate("chat_cards")
if hasattr(time, "tzset"):   # the clock of the app (app.py). The page sets it only when it starts, and the free times are read before that
    os.environ["TZ"] = "PKT-5"
    time.tzset()
os.environ["BUILD_SMART_TEST_NO_BURST"] = "1"
os.environ["BUILD_SMART_EMBEDDINGS"] = "off"
os.environ["GEMINI_API_KEY"] = ""
import limits  # noqa: E402
for limit_name in limits.SETTING_NAMES:
    os.environ[limit_name] = "1000000"

import access  # noqa: E402
import accounts  # noqa: E402
import agent  # noqa: E402
import agreement_ui  # noqa: E402
import architect  # noqa: E402
import architect_admin  # noqa: E402
import architect_cards  # noqa: E402
import card_look  # noqa: E402
import chat_store  # noqa: E402
import drawing_ui  # noqa: E402
import drawings  # noqa: E402
import learning  # noqa: E402
import one_turn  # noqa: E402
import project_steps  # noqa: E402
import start_cards  # noqa: E402
import time_picker  # noqa: E402
import tools  # noqa: E402
import updates  # noqa: E402
import updates_ui  # noqa: E402
import visit_time  # noqa: E402
from google.genai import types  # noqa: E402
from streamlit.testing.v1 import AppTest  # noqa: E402

learning.LEARNING_DIR = work / "learning"
tools.reset_demo_data(move_to_today=True)
passed = failed = 0
OMAR, KAMAL, NADIA = (check_setup.as_homeowner(name) for name in ("Omar Siddiqui", "Kamal Shah", "Nadia Ali"))
HAMID, ZAINAB, ALI = (check_setup.as_homeowner(name) for name in ("Hamid Raza", "Zainab Iqbal", "Ali Khan"))
STRANGER = accounts.Identity("homeowner", "HO999", "Somebody New")
AREEBA = check_setup.as_architect("Areeba Ahmad")
ADMIN = accounts.Identity("admin", "admin", "Admin")
MODES = {"architect": "📐 Architect side (demo)", "admin": "🛠️ Admin panel", "homeowner": "🏠 Homeowner chat"}
LANGUAGES = ("english", "roman_urdu", "urdu_script")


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


# ---------- a pretend Gemini and a page ----------
def said(text):
    return types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(role="model", parts=[types.Part(text=text)]))])


def called(tool, **args):
    return types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(
        role="model", parts=[types.Part(function_call=types.FunctionCall(name=tool, args=args), thought_signature=b"s")]))])


class Gemini:
    """Its answers in order. With nothing left it fails, so an extra request shows."""
    def __init__(self, *answers):
        self.queue, self.models = list(answers), self

    def generate_content(self, model, contents, config):
        if not self.queue:
            raise RuntimeError("pretend Gemini has no more answers")
        return self.queue.pop(0)


def page(who=None, gemini=None, link="", **state):
    at = AppTest.from_file(str(HERE / "app.py"), default_timeout=300)
    if link:
        at.query_params["chat"] = link
    if who is not None:
        at.session_state["logins"] = check_setup.slots(who)
        at.session_state["mode"] = MODES[who.role]
    at.session_state["test_client"] = gemini or Gemini()
    for key, value in state.items():
        at.session_state[key] = value
    return at.run()


def keys(at, begin: str) -> list:
    return [b.key for b in at.button if str(b.key).startswith(begin)]


def search(**asked) -> list:
    return [{"name": "find_architects_search", "args": asked, "result": tools.find_architects_search(**asked)}]


def names(found) -> list | None:
    return None if found is None else [row["architect"] for row in found[1]]


KARACHI = search(city="Karachi", specialty="Residential", plot_size_sqft=2722.5)
EVERYBODY = search()
LIST = "- Salman Ahmed (Rate: 400 PKR per sqft)\n- Areeba Ahmad (Rate: 400 PKR per sqft)"
URDU_FACTS = """کراچی میں یہ آرکیٹیکٹس نئے پروجیکٹس لے رہے ہیں:

- سلمان احمد (Salman Ahmed)
شہر: کراچی
شعبہ: ہیلتھ کیئر
شرح: 400 روپے فی مربع فٹ (اندازہً ڈیزائن فیس: 1,088,800 روپے)
تجربہ: پورٹ فولیو میں درج نہیں
درجہ بندی: نیو (0 ریویوز)

- اریبا احمد (Areeba Ahmad)
شہر: کراچی
شرح: 400 روپے فی مربع فٹ
تجربہ: 2 سال

نوٹ: یہ فیس کا تخمینہ ہے۔"""


def free_now() -> list:
    return tools.find_architects_free_times.__wrapped__(architect="Areeba Ahmad", limit=0)["free_slots"]


FREE = [slot for slot in free_now() if slot["date"] > tools.today().isoformat()]   # from tomorrow on: an hour of today can pass while this runs

# =====================================================================================================================
with group("1. Which replies become cards"):
    for title, text, events, wanted in (
            ("the list of a search", f"These architects are free:\n\n{LIST}\n\nWhose work would you like to see?", KARACHI, ["Salman Ahmed", "Areeba Ahmad"]),
            ("the reply's own order", "- Areeba Ahmad\n- Salman Ahmed", KARACHI, ["Areeba Ahmad", "Salman Ahmed"]),
            ("numbers, bold names and lines under them", "Two:\n1. **Salman Ahmed**\n   - Rate: 400\n2. **Areeba Ahmad**\n   - Rate: 400\nWhich one?", KARACHI, ["Salman Ahmed", "Areeba Ahmad"]),
            ("names in Urdu letters", "کراچی میں یہ آرکیٹیکٹس ہیں:\n\n- سلمان احمد\n- اریبہ احمد\n\nکس کا کام دیکھنا ہے؟", KARACHI, ["Salman Ahmed", "Areeba Ahmad"]),
            ("one architect in a list of one", "There is one:\n- Areeba Ahmad", KARACHI, ["Areeba Ahmad"]),
            ("each fact on a line of its own under the name (a real reply of 29 December 2026)", URDU_FACTS, KARACHI, ["Salman Ahmed", "Areeba Ahmad"]),
            ("nobody in the city: the ones from other cities", "Nobody is in Bannu.\n\n- Mujtaba Saeed (Peshawar)\n- Ihsan Subhani (Peshawar)", search(city="Bannu"), ["Mujtaba Saeed", "Ihsan Subhani"]),
            ("a list before it that names nobody", "I need:\n- your city\n- your plot size\n\nThese are free:\n- Areeba Ahmad", KARACHI, ["Areeba Ahmad"])):
        found = architect_cards.split(text, events)
        yes(title, names(found) == wanted, found)
    for title, text, events in (
            ("a sentence with names", "Salman Ahmed and Areeba Ahmad are in Karachi.", KARACHI),
            ("somebody who was not in the search", "- Salman Ahmed\n- Somebody Else", KARACHI),
            ("two people in one line", "- Salman Ahmed and Areeba Ahmad", KARACHI),
            ("the same person twice", "- Areeba Ahmad\n- Areeba Ahmad", KARACHI),
            ("a list of free times", "- Salman Ahmed at 11:00 AM\n- Areeba Ahmad at 10:00 AM", KARACHI),
            ("a list of days", "- Salman Ahmed: 2026-12-30\n- Areeba Ahmad: 2026-12-31", KARACHI),
            ("a time in Urdu", "- سلمان احمد، 11 بجے\n- اریبہ احمد، 10 بجے", KARACHI),
            ("two lists of the same people", f"{LIST}\n\nAnd again:\n\n- Areeba Ahmad", KARACHI),
            ("an answer without a search", LIST, []), ("no events at all", LIST, None), ("a long list", "\n".join(f"- {r['architect']}" for r in EVERYBODY[0]["result"]["architects"]), EVERYBODY),
            ("a search that was refused", LIST, [{"name": "find_architects_search", "result": {"ok": False}}]), ("no text", "", KARACHI)):
        yes(f"stays as it is: {title}", architect_cards.split(text, events) is None, architect_cards.split(text, events))
    before, people, after = architect_cards.split(f"Before.\n\n{LIST}\n\nAfter.", KARACHI)
    yes("the words before and after the list stay", (before, after) == ("Before.", "After."), (before, after))
    before, people, after = architect_cards.split(URDU_FACTS, KARACHI)
    yes("facts under a name belong to the list, the note after them does not", before == "کراچی میں یہ آرکیٹیکٹس نئے پروجیکٹس لے رہے ہیں:" and after == "نوٹ: یہ فیس کا تخمینہ ہے۔", (before, after))
    for closing in ("Whose work would you like to see?", "Note: rates are negotiable.", "Which one: Salman or Areeba?", "Tell me the name, and I will show the portfolio."):
        found = architect_cards.split(f"{LIST}\nRate: 400 PKR\n{closing}", KARACHI)
        yes(f"right under the list, without an empty line: '{closing[:30]}' is not lost", found and found[2] == closing, found)

with group("2. What stands on a card"):
    areeba, salman = (next(r for r in KARACHI[0]["result"]["architects"] if r["architect"] == n) for n in ("Areeba Ahmad", "Salman Ahmed"))
    yes("English: title, work and city, experience, projects, rate, the estimate for this plot", architect_cards.facts(areeba, "english") == [
        "Graduate Architect", "Residential · Karachi", "2 years of experience", f"{areeba['portfolio_projects']} projects in the portfolio", "400 PKR per sq ft",
        "about 1,089,000 PKR for your plot"], architect_cards.facts(areeba, "english"))
    yes("what a portfolio does not state is not on the card", len(architect_cards.facts(salman, "english")) == 5 and "not stated" not in str(architect_cards.facts(salman, "english")),
        architect_cards.facts(salman, "english"))
    yes("Urdu: the title, the kind of work and the city in Urdu", architect_cards.facts(areeba, "urdu_script")[:2] == ["گریجویٹ آرکیٹیکٹ", "رہائشی · کراچی"], architect_cards.facts(areeba, "urdu_script"))
    without = dict(areeba, design_fee_estimate_pkr=None, years_experience="1", portfolio_projects=1, rate_pkr_per_sqft="?")
    yes("no plot: no estimate; one year is one year, one project one project; a rate nobody can read is left out", architect_cards.facts(without, "english") == [
        "Graduate Architect", "Residential · Karachi", "1 year of experience", "1 project in the portfolio"], architect_cards.facts(without, "english"))
    yes("a new architect without a list of projects, and one without a title: no empty line and no 0", architect_cards.facts(dict(without, portfolio_projects=0, title="", years_experience=""), "english")
        == ["Residential · Karachi"], architect_cards.facts(dict(without, portfolio_projects=0, title="", years_experience=""), "english"))
    asked = [dict(KARACHI[0], args={"action": "search", "city": "Karachi", "specialty": "residential"})]   # for a house a card said only "Healthcare" (online)
    people = {r["architect"]: r for r in architect_cards.split(LIST, asked)[1]}
    yes("the kind of work that was asked for stands beside the main one", [architect_cards.facts(people[n], "english")[1] for n in ("Salman Ahmed", "Areeba Ahmad")]
        == ["Healthcare, Residential · Karachi", "Residential · Karachi"], [architect_cards.facts(r, "english") for r in people.values()])
    yes("in Urdu too", architect_cards.facts(people["Salman Ahmed"], "urdu_script")[1] == "ہسپتال اور کلینک، رہائشی · کراچی", architect_cards.facts(people["Salman Ahmed"], "urdu_script"))
    plain = {r["architect"]: r for r in architect_cards.split(LIST, [dict(KARACHI[0], args={"action": "search", "city": "Karachi"})])[1]}
    yes("a search without a kind of work: the main one alone", architect_cards.facts(plain["Salman Ahmed"], "english")[1] == "Healthcare · Karachi", plain["Salman Ahmed"])
    yes("every title of the sign-up and of the records has its Urdu word", set(architect_admin.TITLES) | {r["title"] for r in tools.read_rows("architects.csv")} <= set(architect_cards.TITLE_IN_URDU))
    yes("every kind of work in the records has its Urdu word", {r["specialty"] for r in tools.read_rows("architects.csv")} <= set(architect_cards.WORK_IN_URDU))
    # the circle with the first letters of a name is gone (design 2 of 29 December 2026, the project owner's choice): the name itself is the largest text
    yes("no picture and no circle with letters stand for a person", "initials" not in dir(architect_cards) and "<img" not in architect_cards.card_html(areeba, "english"))
    yes("the same words in all three languages", all(set(architect_cards.WORDS[one]) == set(architect_cards.WORDS["english"]) for one in LANGUAGES)
        and all(set(time_picker.WORDS[one]) == set(time_picker.WORDS["english"]) for one in LANGUAGES))
    yes("no word of praise or ranking is on a card", not re.search(r"best|top|recommend|behtareen|بہترین", str(architect_cards.WORDS), re.IGNORECASE))

with group("3. The whole way by clicks, in three languages"):
    ways = {"english": (OMAR, "I need an architect for my 10 marla house in Karachi", "These architects are free:", "Which day and time would you like?", "Shall I send it?", "Your request is sent."),
            "roman_urdu": (KAMAL, "Mujhe Karachi mein 10 marla ghar ke liye architect chahiye", "Yeh architects free hain:", "Kaun sa din aur waqt theek hai?", "Kya main bhej doon?", "Aap ki request bhej di gayi hai."),
            "urdu_script": (NADIA, "مجھے کراچی میں 10 مرلہ گھر کے لیے آرکیٹیکٹ چاہیے", "یہ آرکیٹیکٹس فارغ ہیں:", "کون سا دن اور وقت ٹھیک ہے؟", "کیا میں بھیج دوں؟", "آپ کی درخواست بھیج دی گئی ہے۔")}
    for language, (who, first, listed, when, ask, sent) in ways.items():
        gemini = Gemini(called("find_architects", action="search", city="Karachi", specialty="Residential", plot_size_sqft=2722.5), said(f"{listed}\n\n{LIST}"))
        at = page(who, gemini)
        at.chat_input[0].set_value(first).run()
        yes(f"{language}: two cards, each with Portfolio and Book", len(keys(at, "arch_show_")) == len(keys(at, "arch_ask_")) == 2 and not at.exception, (keys(at, "arch"), at.exception))
        reply = at.session_state["messages"][-1]["text"]
        yes(f"{language}: the saved reply keeps its list", "- Salman Ahmed" in reply and "- Areeba Ahmad" in reply, reply)
        drawn = " ".join(h.value for h in at.html if 'class="archcard"' in h.value)
        yes(f"{language}: the card says what the records say, and Urdu reads from the right", "Areeba Ahmad" in drawn and "1,089,000" in drawn and ('dir="rtl"' in drawn) == (language == "urdu_script"), drawn)
        gemini.queue = [said(when)]
        book = next(k for k in keys(at, "arch_ask_") if k.endswith("_1"))
        at.button(key=book).click().run()
        asked = at.session_state["messages"][-2]["text"]
        yes(f"{language}: Book sends a sentence, as if the person had written it", asked == architect_cards.WORDS[language]["ask"].format(name="Areeba Ahmad"), asked)
        number = len(at.session_state["messages"])
        days = at.pills(key=f"pick_day_{number}")
        yes(f"{language}: the card with free days and times stands under the answer", days.value == free_now()[0]["date"] and len(days.options) == time_picker.DAYS_SHOWN, (days.value, days.options))
        go = at.button(key=f"pick_go_{number}")
        yes(f"{language}: Continue waits for a time", go.disabled)
        day = sorted({slot["date"] for slot in FREE})[1]
        days.set_value(day).run()
        clock = next(s["time"] for s in tools.find_architects_free_times.__wrapped__(architect="Areeba Ahmad", date_text=day, limit=0)["free_slots"])
        at.pills(key=f"pick_time_{number}_{day}").set_value(clock).run()
        gemini.queue = [called("consultation", action="book", architect="Areeba Ahmad", date=day, time=clock), said(ask)]
        at.button(key=f"pick_go_{number}").click().run()
        asked = at.session_state["messages"][-2]["text"]
        yes(f"{language}: Continue sends the name, the day and the time", asked == time_picker.sentence("Areeba Ahmad", day, clock, language) and "Areeba Ahmad" in asked, asked)
        card = at.session_state["messages"][-1].get("pending") or {}
        yes(f"{language}: then the Yes card, as always; nothing is saved yet", card.get("tool") == "consultation_book" and tools.open_consultation(who.id, "Areeba Ahmad") is None and not keys(at, "pick_"), card)
        gemini.queue = [called("consultation", action="book", architect="Areeba Ahmad", date=day, time=clock), said(sent)]
        at.button(key=next(k for k in keys(at, "card_yes"))).click().run()
        saved, done = tools.open_consultation(who.id, "Areeba Ahmad"), at.session_state["messages"][-1].get("done")
        yes(f"{language}: after the yes the request is saved", saved and (saved["date"], saved["status"]) == (day, "pending"), saved)
        title, rows, note = one_turn.done_words(done, language) if done else ("", [], "")
        shown = " ".join(str(m.value) for m in at.markdown)
        yes(f"{language}: and its card says so, with the green tick, the same facts and the number", done and ":green[:material/check_circle:]" in shown
            and saved["consultation_id"] in str(rows) and ("Areeba Ahmad، کراچی" if language == "urdu_script" else "Areeba Ahmad, Karachi") in str(rows) and title in shown.replace("\u2066", "").replace("\u2069", "") and note, (title, rows))
        yes(f"{language}: no card with days any more", not keys(at, "pick_"), keys(at, "pick_"))
        again = page(who, Gemini(), link=at.session_state["chat_id"])
        yes(f"{language}: after a refresh the cards are there again", len(keys(again, "arch_ask_")) == 2 and again.session_state["messages"][-1].get("done"), keys(again, "arch"))

with group("4. When the card with days does not come"):
    tools.reset_demo_data(move_to_today=True)
    yes("free days and times are the ones the assistant would give", time_picker.wanted([{"role": "user", "text": "I want to book a consultation with Areeba Ahmad"},
        {"role": "assistant", "text": "Which day?", "prompt": "x"}], OMAR) == ("Areeba Ahmad", ""))
    ask, reply = "I want to book a consultation with Areeba Ahmad", {"role": "assistant", "text": "Which day?", "prompt": "x"}
    held = {"name": "find_architects_free_times", "args": {"architect": "Areeba Ahmad", "date_text": FREE[0]["date"]}, "result": {"ok": True}}
    refused = {"name": "consultation_book", "args": {"architect": "Areeba Ahmad", "date_text": "2020-01-01"}, "result": {"ok": False, "other_free_slots_of_this_architect": FREE[:3]}}
    for title, talk, wanted in (
            ("after her free times were shown, with the day of the question", [("user", "Is Areeba Ahmad free tomorrow?"), dict(reply, events=[held])], ("Areeba Ahmad", FREE[0]["date"])),
            ("after a time that was not free", [("user", ask), dict(reply, events=[refused])], ("Areeba Ahmad", "2020-01-01")),
            ("the name comes one message later", [("user", "I want to book a consultation."), reply, ("user", "Areeba Ahmad"), reply], ("Areeba Ahmad", "")),
            ("Roman Urdu, a meeting", [("user", "Areeba Ahmad ke saath meeting rakhni hai"), reply], ("Areeba Ahmad", "")),
            ("Urdu letters", [("user", "مجھے اریبہ احمد سے ملنا ہے"), reply], ("Areeba Ahmad", "")),
            ("a day without a time: the times are still open", [("user", ask + " on 2 January"), reply], ("Areeba Ahmad", ""))):
        talk = [{"role": "user", "text": m[1]} if isinstance(m, tuple) else m for m in talk]
        yes(f"it comes: {title}", time_picker.wanted(talk, OMAR) == wanted, time_picker.wanted(talk, OMAR))
    taken = next(r["architect"] for r in tools.read_rows("architects.csv") if r["available_for_projects"] != "yes")
    for title, talk in (
            ("a waiting Yes card", [("user", ask), dict(reply, pending={"tool": "consultation_book"})]),
            ("a request that was just saved", [("user", ask), dict(reply, done={"tool": "consultation_book"})]),
            ("day and time are both named", [("user", ask + " on 2 January at 11:00 AM"), reply]),
            ("a portfolio", [("user", "Show me Areeba Ahmad's portfolio"), dict(reply, events=[{"name": "find_architects_portfolio", "args": {"architect": "Areeba Ahmad"}, "result": {"ok": True}}])]),
            ("a question about the own consultation", [("user", "What is the status of my consultation with Areeba Ahmad?"), dict(reply, events=[{"name": "consultation_list", "args": {}, "result": {"ok": True}}])]),
            ("a site visit", [("user", "I want a site visit and a meeting with Areeba Ahmad"), reply]),
            ("hiring", [("user", "After my consultation I want to hire Areeba Ahmad"), reply]),
            ("a cancellation", [("user", "Cancel my consultation with Areeba Ahmad"), reply]),
            ("two architects", [("user", "A consultation with Areeba Ahmad or Salman Ahmed"), reply]),
            ("nobody is named", [("user", "I want to book a consultation"), reply]),
            ("somebody who takes no new projects", [("user", f"I want to book a consultation with {taken}"), reply]),
            ("an error message", [("user", ask), {"role": "assistant", "text": "Gemini is busy."}]),
            ("the person's own message is the last one", [("user", ask)]), ("an empty chat", [])):
        talk = [{"role": "user", "text": m[1]} if isinstance(m, tuple) else m for m in talk]
        yes(f"it does not come: {title}", time_picker.wanted(talk, OMAR) is None, time_picker.wanted(talk, OMAR))
    with accounts.acting(OMAR):
        booked = tools.consultation_book("Areeba Ahmad", FREE[0]["date"], FREE[0]["time"])
    yes("it does not come: a request with her is open already, for this person only", booked["ok"] and time_picker.wanted([{"role": "user", "text": ask}, reply], OMAR) is None
        and time_picker.wanted([{"role": "user", "text": ask}, reply], KAMAL) == ("Areeba Ahmad", ""), booked)
    with accounts.acting(OMAR):
        second = tools.consultation_book("Areeba Ahmad", FREE[5]["date"], FREE[5]["time"])
    yes("and the booking itself refuses it with the same rule", not second["ok"] and second["existing"]["consultation_id"] == booked["consultation_id"], second)
    before = len(tools.read_rows("activity_log.csv"))
    yes("the look at the free times writes no row in the log", tools.find_architects_free_times.__wrapped__(architect="Areeba Ahmad", limit=0)["free_slots"] and len(tools.read_rows("activity_log.csv")) == before)
    late = (tools.today().replace(month=12, day=30) if tools.today().month < 12 else tools.today()) + timedelta(days=20)
    yes("the year stands in the sentence only when it is another year", str(late.year) in time_picker.sentence("Areeba Ahmad", late.isoformat(), "11:00 AM", "english")
        if late.year != tools.today().year else str(late.year) not in time_picker.sentence("Areeba Ahmad", late.isoformat(), "11:00 AM", "english"))
    for language in LANGUAGES:   # what the button writes is understood by the check that compares a card with the person's words
        import new_request
        text = time_picker.sentence("Areeba Ahmad", FREE[9]["date"], FREE[9]["time"], language)
        yes(f"{language}: the sentence of Continue names one architect, a day and a time", new_request.architects_in(text) == {"areeba ahmad"} and new_request._has_day(text)
            and [{tools.normalize_time(FREE[9]["time"])}] == new_request._clocks(text), text)

with group("5. The card after the yes"):
    card = {"tool": "consultation_book", "args": {"architect": "Areeba Ahmad", "date_text": FREE[0]["date"], "time": FREE[0]["time"], "message": "<b>10 marla</b>"}, "city": "Karachi"}
    good = [{"name": "consultation_book", "args": card["args"], "result": {"ok": True, "consultation_id": "C044"}}]
    done = one_turn.what_was_done(card, good)
    yes("it is the card the person said yes to, with the number of the record", done == dict(card, number="C044"), done)
    with accounts.acting(OMAR):
        title, rows, note = one_turn.done_words(done, "english")
    yes("what the person typed is shown as typed", "<b>" not in str(rows) and "10 marla" in str(rows), rows)
    yes("sent: the architect answers", (title, note) == ("Sent to the architect", "The answer will show at the top of your chat."), (title, note))
    for title, one, events in (("no yes was given", None, good), ("the saving was refused", card, [dict(good[0], result={"ok": False})]), ("only a look", card, [{"name": "consultation_list", "result": {"ok": True}}]),
                               ("another request was saved", card, [dict(good[0], name="hiring_send_request")]), ("Forget me", {"tool": "forget_me"}, [{"name": "forget_me", "result": {"ok": True}}]),
                               ("an agreement has its own card", {"tool": "hiring_decide", "args": {}}, [{"name": "hiring_decide", "result": {"ok": True}}])):
        yes(f"no card: {title}", one_turn.what_was_done(one, events) is None, one_turn.what_was_done(one, events))
    import tool_specs
    asked = tool_specs.asking_steps() - {"hiring_decide"}
    yes("every request that needs a yes says whether somebody has to answer", set(one_turn.DONE_SENT) <= asked, set(one_turn.DONE_SENT) - asked)
    for step in sorted(asked):
        with accounts.acting(OMAR):
            words = [one_turn.done_words({"tool": step, "args": {"architect": "Areeba Ahmad"}, "number": "X001"}, language) for language in LANGUAGES] if step in (
                "consultation_book", "hiring_send_request", "site_visit_request") else [("", [], "")]
        yes(f"{step}: {'sent' if step in one_turn.DONE_SENT else 'saved'}", all(w[0] in (*sum(one_turn.DONE_TITLE.values(), ()), "") for w in words), words)

with group("6. The Account menu and Log out, on top of all three sides"):
    for who, items in ((OMAR, ["Report a problem", "Delete this chat", "Change my password"]), (AREEBA, ["Report a problem", "Change my password"]), (ADMIN, [])):
        at = page(who)
        labels = [str(getattr(e, "label", "") or "") for e in list(at.sidebar.button) + list(at.sidebar.expander)]
        order = [b.label for b in at.sidebar.button if b.label not in (*items, "Change password")]
        yes(f"{who.role}: Log out is the first button, beside the menu", order[0] == "Log out", order)
        yes(f"{who.role}: what belongs in the menu", all(i in labels for i in items) and (who.role != "admin" or "Change my password" not in labels), labels)
        out = page(who)
        out.button(key=f"logout_{who.role}").click().run()
        yes(f"{who.role}: Log out logs out", who.role not in out.session_state["logins"] and not out.exception, out.session_state["logins"])
    state = {}
    access.close_menu(state), access.close_menu(state)
    yes("a menu closes by getting a new number", state[access.MENU] == 2, state)
    at = page(OMAR)
    number = at.session_state["account_menus"] if "account_menus" in at.session_state else 0
    next(b for b in at.button if b.label == "Delete this chat").click().run()
    yes("Forget me: the menu closes and the question stands in the chat", at.session_state["account_menus"] == number + 1 and at.session_state["messages"][-1]["pending"]["tool"] == "forget_me",
        at.session_state["messages"][-1])

with group("7. The number in the title of the browser's tab"):
    tools.reset_demo_data(move_to_today=True)
    with accounts.acting(OMAR):
        booked = tools.consultation_book("Areeba Ahmad", FREE[0]["date"], FREE[0]["time"])
    at = page(OMAR)
    scripts = [h.value for h in at.html if "document.title" in h.value]
    yes("nothing new: no number and no script", not scripts, scripts)
    with accounts.acting(AREEBA):
        architect.answer_consultation("Areeba Ahmad", booked["consultation_id"], "accept")
    at.run()
    scripts = [h.value for h in at.html if "document.title" in h.value]
    yes("one new line: (1), also for the next run", scripts == [updates_ui.TAB_SCRIPT % "(1) Build Smart AI Assistant"] and at.session_state["unread_in_tab"] == 1, scripts)
    at.button(key="mark_read_homeowner").click().run()
    yes("all read: the number goes", at.session_state["unread_in_tab"] == 0 and len(updates.unread(OMAR)) == 0, at.session_state["unread_in_tab"])
    yes("only a number and our own words can get into the script", "<" not in updates_ui.TAB and "'" not in updates_ui.TAB and updates_ui.TAB_SCRIPT.count("%s") == 1)
    yes("the outer page of the online copy hears it too", "SET_PAGE_TITLE" in updates_ui.TAB_SCRIPT and "parent!==window" in updates_ui.TAB_SCRIPT)
    out = page(ADMIN, unread_in_tab=3)
    scripts = [h.value for h in out.html if "document.title" in h.value]
    yes("the admin panel has no number", scripts == [updates_ui.TAB_SCRIPT % "Build Smart AI Assistant"] and out.session_state["unread_in_tab"] == 0, scripts)

    def place_of_box(at):
        """Where the Notifications box stands among the things around it."""
        found = []

        def look(block):
            for number, child in getattr(block, "children", {}).items():
                if getattr(child, "label", "").startswith(":material/notifications: Notifications"):
                    found.append(number)
                look(child)
        look(at.main)
        return found
    tools.reset_demo_data(move_to_today=True)
    with accounts.acting(OMAR):
        tools.consultation_book("Areeba Ahmad", FREE[0]["date"], FREE[0]["time"])
    at = page(AREEBA)
    places = [place_of_box(at)]
    at.button(key="mark_read_architect").click().run()
    places.append(place_of_box(at))
    at.run()
    places.append(place_of_box(at))
    yes("the Notifications box keeps its place when the number goes: it is never on the page twice", len(places[0]) == 1 and places[0] == places[1] == places[2], places)

with group("8. The start page: what comes next in this person's own project"):
    tools.reset_demo_data(move_to_today=True)
    say_next = lambda who, language="english": start_cards.next_step(who, language) or {}   # noqa: E731
    found = say_next(HAMID)
    yes("a drawing that waits for him comes first, in orange", (found["state"], found["kind"], found["title"]) == ("you", "drawing", "Columns and beams")
        and found["of"]["status"] == drawings.WAITING, found)
    found = say_next(NADIA)
    yes("an agreement that the architect sent: who, the cost and the time", (found["state"], found["kind"], found["id"], found["title"], found["new"]) == ("you", "agreement", "A002", "Shawal Khan", False)
        and found["line"].startswith("480,000 PKR, 3\u00a0months."), found)
    found = say_next(ALI)
    yes("nothing waits for him: the open step, in blue, without a button", (found["state"], found["kind"], found["title"]) == ("now", "", "Hire request") and "Open now" in found["line"], found)
    yes("somebody without a project has no such line", start_cards.next_step(STRANGER, "english") is None)
    found = say_next(ZAINAB)   # 30 December 2026
    yes("a report that came and is not read yet comes first, with its day", (found["state"], found["kind"], found["id"], found["new"]) == ("you", "report", "R002", True)
        and found["news"]["event"] == "report_sent" and start_cards.REPORT[0].format(day=found["title"]).startswith("The report of your site visit on **"), found)
    accounts_was = accounts.current()
    accounts.set_current(ZAINAB)
    updates.mark_read(ZAINAB, found["news"]["notification_id"])
    accounts.set_current(accounts_was)
    yes("once she has read it, it is no next step any more", say_next(ZAINAB).get("kind") != "report" or not say_next(ZAINAB)["new"], say_next(ZAINAB))

    def suggested() -> dict:
        with accounts.acting(accounts.Identity("architect", "AR003", "Ar. Fahad")):
            later = next(day for day in (tools.today() + timedelta(days=n) for n in range(6, 20)) if visit_time.free_starts("Ar. Fahad", day, 2.0, "V003"))
            return visit_time.suggest("V003", later, visit_time.free_starts("Ar. Fahad", later, 2.0, "V003")[0], "")
    told = suggested()
    found = say_next(ZAINAB)
    yes("another time for a visit waits for her answer", told["ok"] and (found["state"], found["kind"], found["id"]) == ("you", "visit", "V003") and "Fahad suggests" in found["line"], (told, found))
    tools.reset_demo_data(move_to_today=True)
    with accounts.acting(ZAINAB):
        updates.mark_all_read(ZAINAB)
    steps = project_steps.five_steps
    project_steps.five_steps = lambda records, language="english": {"architect": "Ar. Fahad", "steps": [
        {"state": "now", "title": "Site visits", "line": "The report is ready.", "agreement": "", "report": "V009", "visit": ""}]}
    found = say_next(ZAINAB)
    yes("a report that is ready can be read, in blue: nobody waits for her", (found["state"], found["kind"]) == ("now", "report"), found)
    project_steps.five_steps = lambda records, language="english": {"architect": "Ar. Fahad", "steps": [
        {"state": "done", "title": "Site visits", "line": "The project is complete", "agreement": "", "report": "", "visit": ""}]}
    yes("a finished project has nothing next", start_cards.next_step(ZAINAB, "english") is None)
    project_steps.five_steps = steps
    records_of = project_steps.records_of
    project_steps.records_of = lambda me: None
    yes("records that cannot be read: no line, never a wrong one", start_cards.next_step(ALI, "english") is None)
    project_steps.records_of = records_of

    def broken():
        raise OSError("a file is missing")
    start_cards.drawings = SimpleNamespace(newest_ones=broken, WAITING=drawings.WAITING)
    at = page(HAMID)
    yes("... and the page with its five cards is there", not at.exception and len(keys(at, "example")) == 12 and not keys(at, "next_step"), at.exception)
    start_cards.drawings = drawings

    at = page(HAMID)
    yes("his page says it, with a button", any("Your next step" in m.value and "**Columns and beams**" in m.value for m in at.markdown) and keys(at, "next_step") == ["next_step_go"],
        [m.value for m in at.markdown][:6])
    at.button(key="next_step_go").click().run()
    yes("the button opens this drawing on the Drawings page, without Gemini and without a message", at.session_state[drawing_ui.PAGE] == "drawings"
        and at.session_state[drawing_ui.OPEN] == start_cards.next_step(HAMID, "english")["of"]["drawing_id"] and not at.session_state["messages"] and not at.exception, at.exception)
    for language, begins in (("english", "Your next step"), ("roman_urdu", "Aap ka agla qadam"), ("urdu_script", "آپ کا اگلا قدم")):
        at = page(NADIA, Gemini(called("hiring", action="show_agreement"), said("Here it is.")), page_language=language, page_language_of=NADIA.id)
        line = next((m.value for m in at.markdown if begins in m.value), "")
        plain = re.sub("[\u2066-\u2069]", "", line)
        yes(f"{language}: Shawal Khan sent the agreement", "Shawal Khan" in plain and "480,000" in plain and at.button(key="next_step_go").label == start_cards.BUTTONS["agreement"][LANGUAGES.index(language)], line)
        at.button(key="next_step_go").click().run()
        asked = at.session_state["messages"][0]["text"]
        yes(f"{language}: the button asks for it, as the person would", asked == agent.SEE_AGREEMENT[language] and not at.exception, (asked, at.exception))
        title = next((m.value for m in at.markdown if m.value.startswith("#### ")), "")
        yes(f"{language}: then its card with the facts and both buttons", keys(at, "agreement_accept") and keys(at, "agreement_reject") and start_cards.LANGUAGES
            and re.sub("[\u2066-\u2069]", "", title) == "#### " + agreement_ui.WORDS["title"][language], (title, keys(at, "agreement")))
    at.button(key=keys(at, "agreement_accept")[0]).click().run()
    titles = [m.value for m in at.markdown if m.value.startswith("#### ")]
    yes("while the question is open there is one card, not one inside the other", len(titles) == 1 and keys(at, "agreement_yes") and not keys(at, "agreement_accept"), titles)
    suggested()
    at = page(ZAINAB)
    at.button(key="next_step_go").click().run()
    yes("Answer opens the two answers to the other time, without Gemini", at.session_state["messages"][-1].get("opened") and not at.exception, at.exception or at.session_state["messages"][-1])

with group("8a. News on top of a running chat"):   # 30 December 2026: a report came while the homeowner was in a chat, and only the closed list of updates said so
    tools.reset_demo_data(move_to_today=True)
    strips = lambda at: [c.key for c in at.container if "_next_" in str(c.key or "")]   # noqa: E731
    says = lambda at: " ".join(re.sub("[\u2066-\u2069]", "", str(m.value)) for m in at.markdown).replace("\u00a0", " ")   # noqa: E731
    gemini = Gemini(said("Hello. What would you like to know?"))
    at = page(ZAINAB, gemini)
    yes("on the start page the line is there already", strips(at) == ["start_next_you"] and "The report of your site visit on" in says(at), strips(at))
    at.chat_input[0].set_value("Hello, I have a question about my house").run()
    yes("in the running chat it stands on top, with one button", strips(at) == ["chat_next_you"] and at.button(key="next_step_go").label == "Read the report" and not at.exception, (strips(at), at.exception))
    at.button(key="next_step_go").click().run()
    last = at.session_state["messages"][-1]
    yes("Read the report opens it in this chat with its PDF, without Gemini", last.get("opened") and last["text"].startswith("The report of your site visit with Ar. Fahad on ") and len(at.get("download_button")) == 1
        and not gemini.queue and not at.exception, (last.get("text"), at.exception))
    yes("then the line is gone, and the update is read", strips(at) == [] and not [r for r in updates.unread(ZAINAB) if r["event"] == "report_sent"], strips(at))
    at.chat_input[0].set_value("thank you").run()
    yes("and it does not come again", strips(at) == [], strips(at))
    tools.reset_demo_data(move_to_today=True)
    at = page(ZAINAB, Gemini(called("site_visit", action="list"), said("Here is your report.")))
    at.chat_input[0].set_value("Show me my site visit report").run()
    at.run()
    yes("an answer that shows the report itself counts as reading it: no line above it", strips(at) == [] and len(at.get("download_button")) == 1 and not updates.unread(ZAINAB), (strips(at), updates.unread(ZAINAB)))
    at = page(NADIA, Gemini(said("Hello. What would you like to know?")))
    at.chat_input[0].set_value("Hello, I have a question about my house").run()
    yes("what waits since earlier stays on the start page: a chat is not interrupted by it", strips(at) == [] and not at.exception, strips(at))
    for language, words in (("roman_urdu", "ki site visit ki report aa gayi hai"), ("urdu_script", "کی سائٹ وزٹ کی رپورٹ آ گئی ہے")):
        tools.reset_demo_data(move_to_today=True)
        at = page(ZAINAB, Gemini(said("Ji, poochein." if language == "roman_urdu" else "جی، پوچھیں۔")), page_language=language, page_language_of=ZAINAB.id)
        at.chat_input[0].set_value("Mujhe apne ghar ke baare mein kuch poochna hai").run()
        yes(f"{language}: the same line in that language", strips(at) == ["chat_next_you"] and words in says(at) and not at.exception, (strips(at), says(at)[:300]))

with group("8b. Who has an architect already sees the own project first"):   # the design review of 30 December 2026, point 14
    tools.reset_demo_data(move_to_today=True)
    order = lambda at: [str(c.key).removeprefix("start_card_") for c in at.container if str(c.key or "").startswith("start_card_")]   # noqa: E731
    blue = lambda at: [b.key for b in at.button if str(b.key).startswith("example") and b.proto.type == "primary"]   # noqa: E731
    at = page(HAMID)
    yes("a project runs: site visits and the agreement first, Find an architect last and not blue", order(at) == ["site_visit", "hiring", "consultation", "rules_and_fees", "find_architects"] and blue(at) == [], (order(at), blue(at)))
    yes("each button keeps its number and its words, wherever its card stands", {b.key: b.label for b in at.button if str(b.key).startswith("example")} == {b.key: b.label for b in page(KAMAL).button if str(b.key).startswith("example")})
    yes("an agreement waits: that card is the first", order(page(NADIA))[:2] == ["hiring", "site_visit"], order(page(NADIA)))
    at = page(KAMAL)
    yes("nobody hired yet: Find an architect is the first and the blue one", order(at)[0] == "find_architects" and blue(at) == ["example0"], (order(at), blue(at)))
    read = tools.rows_of
    tools.rows_of = lambda name, *a, **k: (_ for _ in ()).throw(OSError("a file is open in Excel")) if name == "agreements.csv" else read(name, *a, **k)
    try:
        held = start_cards.own_cards(HAMID)
    finally:
        tools.rows_of = read
    yes("a record that cannot be read: the cards as for everybody", held == (), held)

with group("9. The five start cards, the three architects and the look"):
    tools.reset_demo_data(move_to_today=True)
    taking = {r["architect"]: r for r in tools.read_rows("architects.csv") if r["available_for_projects"] == "yes"}
    three = [r["architect"] for r in start_cards.three(HAMID)]
    yes("three architects who take new projects, those of his own city first", len(set(three)) == 3 and set(three) <= set(taking)
        and [taking[n]["city"] for n in three[:2]] == ["Peshawar", "Peshawar"], three)
    today, seen = tools.today, set()
    for day in range(len(taking)):
        tools.today = lambda day=day: today() + timedelta(days=day)
        seen.add(start_cards.three(STRANGER)[0]["architect"])
    tools.today = today
    yes("each day another one begins, so nobody is always on top", seen == set(taking), seen ^ set(taking))
    read = tools.read_rows
    tools.read_rows = lambda name: (_ for _ in ()).throw(OSError("a file is missing"))
    nobody = start_cards.three(HAMID)
    tools.read_rows = read
    yes("a file that cannot be read: no names, and no error", nobody == [], nobody)
    for language, own in (("english", "I want to see my consultations."), ("roman_urdu", "Mujhe meri consultations dikhayein."), ("urdu_script", "مجھے میری مشاورتیں دکھائیں۔")):
        at = page(KAMAL, Gemini(called("find_architects", action="portfolio", architect="Mujtaba Saeed"), said("Here it is.")), page_language=language, page_language_of=KAMAL.id)
        cards = [k for k in keys(at, "example")]
        yes(f"{language}: twelve examples, and one language on a card", len(cards) == 12 and not any("·" in m.value for m in at.main.markdown if m.proto.help), [m.value for m in at.main.markdown if m.proto.help])
        yes(f"{language}: no icon and no picture on a card's name", not any(":material/" in m.value for m in at.main.markdown if m.proto.help))
        yes(f"{language}: My consultations asks for them", at.button(key="example4").help == own, at.button(key="example4").help)
        name = next(k for k in keys(at, "start_arch_"))
        wanted = at.button(key=name).help
        at.button(key=name).click().run()
        yes(f"{language}: a press on a name asks for that portfolio", at.session_state["messages"][0]["text"] == wanted and wanted in [
            architect_cards.WORDS[language]["show"].format(name=n) for n in taking] and not at.exception, (wanted, at.exception))
    row = architect_cards.split("- Areeba Ahmad", KARACHI)[1][0]
    drawn = architect_cards.card_html(row, "english").replace("\u00a0", " ")
    yes("the estimate names the size of the plot it is made for", "Fee for your 10 marla plot (2,722 sq ft), about" in drawn and "<bdi>1,089,000 PKR</bdi>" in drawn, drawn)
    sizes = {2722.5: "Fee for your 10 marla plot (2,722 sq ft), about", 1361.25: "Fee for your 5 marla plot (1,361 sq ft), about", 5445: "Fee for your 1 kanal plot (5,445 sq ft), about",
             10890: "Fee for your 2 kanal plot (10,890 sq ft), about", 2000: "Fee for your 2,000 sq ft plot, about", None: "Fee for your plot, about", "": "Fee for your plot, about"}
    yes("in marla or kanal when it is a whole number of them, else in square feet", {size: architect_cards.fee_words(size, "english").replace("\u00a0", " ") for size in sizes} == sizes, {size: architect_cards.fee_words(size, "english") for size in sizes})
    yes("the rate, the projects and the experience stand on it too", all(text in drawn for text in ("<b>400</b>PKR per sq ft", "4 projects, 2 years of experience", "Graduate Architect, Karachi")), drawn)
    yes("without a plot there is no estimate", "archcard-fee" not in architect_cards.card_html(dict(row, design_fee_estimate_pkr=None), "english"))
    yes("a chat saved before today has the estimate without the size", "Fee for your plot, about" in architect_cards.card_html({k: v for k, v in row.items() if k != "plot"}, "english"))
    odd = architect_cards.card_html(dict(row, architect="<img src=x>", title="<b>", city="<i>", main_work="<u>"), "english")
    yes("nothing from a record becomes HTML", not any(mark in odd for mark in ("<img", "<i>", "<u>")) and "&lt;img" in odd, odd)
    yes("in Urdu it reads from the right", 'dir="rtl"' in architect_cards.card_html(row, "urdu_script") and "10 مرلہ پلاٹ (2,722 مربع فٹ)" in re.sub("[\u2066-\u2069]", "", architect_cards.card_html(row, "urdu_script")))
    yes("a day is a leaf of a calendar, in each language", [time_picker.leaf("2026-12-30", language) for language in LANGUAGES] == ["Wed **30** Dec", "Budh **30** Dec", "بدھ **30** دسمبر"],
        [time_picker.leaf("2026-12-30", language) for language in LANGUAGES])
    own_fonts = re.sub(r'url\("app/static/(noto-naskh-arabic-arabic-(?:400|600)-normal\.woff2)"\)', lambda m: "" if (HERE / "static" / m[1]).is_file() else m[0], card_look.STYLE + card_look.PAGE)
    yes("the look only changes looks: nothing is loaded from elsewhere (only the app's own Urdu letters) and nothing of Streamlit is hidden",
        not re.search(r"url\(|@import|https?:|display:\s*none|visibility:\s*hidden", own_fonts), re.findall(r"url\([^)]*\)", own_fonts))
    yes("every card of the app has it", all(f'"st-key-{name}"' in card_look.STYLE for name in ("start_card_", "archcard", "decision_card", "done_card", "fact_card", "pick_card", "pfcard_", "workcard_")))
    yes("a button on a card is big enough for a thumb", "min-height: 44px" in card_look.STYLE)
    drawn = page(HAMID, **{drawing_ui.PAGE: "drawings"})
    yes("the Drawings page keeps its white sheet", not any(card_look.PAGE in h.value for h in drawn.html) and any(card_look.PAGE in h.value for h in page(HAMID).html))

with group("10. Who is free at one time: one press on a name books this time"):
    tools.reset_demo_data(move_to_today=True)
    day = next(slot["date"] for slot in tools.find_architects_free_times.__wrapped__(time="10:00 AM", limit=0)["free_slots"] if slot["date"] > tools.today().isoformat())
    look = [{"name": "find_architects_free_times", "args": {"date_text": day, "time": "10:00 AM"}, "result": tools.find_architects_free_times.__wrapped__(date_text=day, time="10:00 AM")}]
    free = [slot["architect"] for slot in look[0]["result"]["free_slots"]]
    reply = "These architects are free then:\n\n" + "\n".join(f"- {name}" for name in free) + "\n\nWith whom would you like to meet?"
    found = architect_cards.split_free(reply, look)
    yes("the list becomes buttons, more than eight too, in the order of the reply", len(free) > architect_cards.MOST and found and [r["architect"] for r in found[0][1]] == free
        and (found[0][0], found[0][2], found[1]) == ("These architects are free then:", "With whom would you like to meet?", (day, "10:00 AM")), found and found[1])
    yes("also when the time stands behind each name", (architect_cards.split_free("\n".join(f"- {name}: 10:00 AM" for name in free[:3]), look) or [None, None])[1] == (day, "10:00 AM"))
    yes("it is no list of cards", architect_cards.split(reply, look) is None)
    two_times = [dict(look[0], result=dict(look[0]["result"], free_slots=[*look[0]["result"]["free_slots"], {"architect": free[0], "date": day, "time": "11:00 AM"}]))]
    for title, text, events in (("two different times", reply, two_times), ("a question about one architect", f"- {free[0]}", [dict(look[0], args={"architect": free[0], "date_text": day})]),
                                ("a name that is not free then", reply.replace(f"- {free[1]}\n", "- Somebody Else\n"), look), ("no look at the calendar", reply, []), ("no list", "Eleven architects are free then.", look),
                                ("a time that has passed", reply, [dict(look[0], result={"ok": True, "free_slots": [dict(s, date="2020-01-01") for s in look[0]["result"]["free_slots"]]})])):
        yes(f"stays as it is: {title}", architect_cards.split_free(text, events) is None, architect_cards.split_free(text, events))
    for language, ask, mine, first, last in (("english", "Who is free?", OMAR, "These architects are free then:", "With whom would you like to meet?"),
                                             ("roman_urdu", "Kaun free hai?", KAMAL, "Us waqt yeh architects free hain:", "Aap kis se milna chahte hain?"),
                                             ("urdu_script", "کون فارغ ہے؟", ALI, "اس وقت یہ آرکیٹیکٹس فارغ ہیں:", "آپ کس سے ملنا چاہتے ہیں؟")):
        gemini = Gemini(called("find_architects", action="free_times", date=day, time="10:00 AM"), said("\n\n".join((first, "\n".join(f"- {name}" for name in free), last))))
        at = page(mine, gemini, page_language=language, page_language_of=mine.id)
        next(b for b in at.button if b.label == ask).click().run()
        names_shown = keys(at, "arch_free_")
        title = next((m.value for m in at.markdown if m.value.startswith("##### ")), "")
        yes(f"{language}: a button for each of them, under the day and the time", len(names_shown) == len(free) and "10:00" in title and not at.exception, (names_shown, title, at.exception))
        sent = at.button(key=names_shown[0]).help
        gemini.queue = [called("consultation", action="book", architect=free[0], date=day, time="10:00 AM"),
                        said({"english": "Shall I send it?", "roman_urdu": "Kya main bhej doon?", "urdu_script": "کیا میں بھیج دوں؟"}[language])]
        at.button(key=names_shown[0]).click().run()
        yes(f"{language}: a press says who, which day and which time, and the Yes card comes at once", at.session_state["messages"][-2]["text"] == sent
            and sent == time_picker.sentence(free[0], day, "10:00 AM", language) and (at.session_state["messages"][-1].get("pending") or {}).get("tool") == "consultation_book"
            and not at.exception, (sent, at.session_state["messages"][-1].get("pending"), at.exception))

with group("11. Gemini is busy: Try again"):
    class Busy(Gemini):
        def generate_content(self, model, contents, config):
            if not self.queue:
                raise RuntimeError("503 UNAVAILABLE. The model is overloaded.")
            return self.queue.pop(0)
    gemini = Busy()
    at = page(OMAR, gemini)
    at.chat_input[0].set_value("What is Build Smart?").run()
    yes("the error has the button, and no thumbs", keys(at, "again_") == ["again_1"] and at.button(key="again_1").label == "Try again" and not at.exception, (keys(at, "again_"), at.exception))
    gemini.queue = [said("Build Smart brings homeowners and architects together."), said("Build Smart brings homeowners and architects together.")]
    at.button(key="again_1").click().run()
    texts = [m["text"] for m in at.session_state["messages"]]
    yes("the same question goes out once more, in the place of the failed one", len(texts) == 2 and texts[0] == "What is Build Smart?" and "together" in texts[1] and not keys(at, "again_"), texts)
    broken_one = page(OMAR, Gemini())
    broken_one.chat_input[0].set_value("What is Build Smart?").run()
    yes("a fault of our own has no such button: it would only come again", broken_one.session_state["messages"][-1].get("again") is False and not keys(broken_one, "again_"),
        broken_one.session_state["messages"][-1]["text"])
    import one_turn as words_of
    yes("in three languages", set(words_of.TRY_AGAIN) == set(LANGUAGES) and len(set(words_of.TRY_AGAIN.values())) == 3)

with group("12. My consultations, and the PDFs on their cards"):
    tools.reset_demo_data(move_to_today=True)
    with accounts.acting(HAMID):
        mine = tools.consultation_list.__wrapped__()["consultations"] if hasattr(tools.consultation_list, "__wrapped__") else tools.consultation_list()["consultations"]
    step = next(c["next_step"] for c in mine if c["architect"] == "Mujtaba Saeed")
    yes("whose project runs already is not told to send a hire request", "can be sent" not in step and "is active" in step and step.startswith("the meeting was confirmed as held"), step)
    with accounts.acting(ALI):
        step = next(c["next_step"] for c in tools.consultation_list()["consultations"] if c["architect"] == "Ahmed Mehmood")
    yes("after the meeting, before any hire request: now it can be sent", step == "the meeting was confirmed as held, so a hire request to Ahmed Mehmood can be sent", step)
    for language, ask, title in (("english", "I want to see my site visit report.", "Site visit report"), ("urdu_script", "مجھے میری سائٹ وزٹ رپورٹ دکھائیں۔", "سائٹ وزٹ رپورٹ")):
        at = page(HAMID, Gemini(called("site_visit", action="list"), said("The report is below." if language == "english" else "رپورٹ نیچے ہے۔")), page_language=language, page_language_of=HAMID.id)
        at.chat_input[0].set_value(ask).run()
        plain = [re.sub("[\\u2066-\\u2069]", "", m.value) for m in at.markdown]
        yes(f"{language}: the report is named on its card, with View and Download beside it", any(m.startswith(f"**{title}") for m in plain) and keys(at, "pdf_view") and len(at.get("download_button")) == 1
            and not at.exception, ([m for m in plain if title in m], keys(at, "pdf_view"), at.exception))

with group("13. How far a hire is, the rulebook under an answer, and the next person on the same browser"):
    tools.reset_demo_data(move_to_today=True)
    met = next(c for c in tools.read_rows("consultations.csv") if c["homeowner_id"] == ALI.id and c["architect"] == "Ahmed Mehmood")
    made = {"hire_requests.csv": [], "agreements.csv": [], "projects.csv": []}
    read = tools.read_rows
    tools.read_rows = lambda name, *more, **named: made[name] if name in made else read(name, *more, **named)
    asked = {"request_id": "H1", "homeowner_id": ALI.id, "architect": "Ahmed Mehmood", "created_at": "2026-12-01 10:00 AM"}
    agreed = {"agreement_id": "A9", "hire_request_id": "H1", "architect": "Ahmed Mehmood", "homeowner_id": ALI.id}
    begins = "the meeting was confirmed as held"
    try:
        for state, hires, agreements, projects, ends in (
                ("", [], [], [], ", so a hire request to Ahmed Mehmood can be sent"),
                ("pending", ["pending"], [], [], ", and the hire request waits for Ahmed Mehmood's answer"),
                ("", ["rejected"], [], [], ", so a hire request to Ahmed Mehmood can be sent"),
                ("accepted", ["accepted"], [], [], ", and Ahmed Mehmood accepted the hire request: the agreement comes next"),
                ("sent", ["accepted"], ["sent"], [], ", and agreement A9 waits for the homeowner's answer"),
                ("rejected", ["accepted"], ["rejected"], [], ", and agreement A9 was rejected: a new one is agreed with Ahmed Mehmood directly"),
                ("active", ["accepted"], ["accepted"], ["active"], ", and the project with Ahmed Mehmood is active"),
                ("", ["accepted"], ["accepted"], ["completed"], ", so a hire request to Ahmed Mehmood can be sent")):
            made.update({"hire_requests.csv": [{**asked, "status": s} for s in hires], "agreements.csv": [{**agreed, "status": s, "created_at": "2026-12-02 10:00 AM"} for s in agreements],
                         "projects.csv": [{"project_id": "P9", "agreement_id": "A9", "title": "House", "status": s} for s in projects]})
            got, step = tools.hire_state(ALI.id, "Ahmed Mehmood")[0], tools.consultation_next_step(met)
            yes(f"{'nothing open' if not state else state}{' after ' + (projects or hires)[0] if not state and hires else ''}: one short sentence", got == state and step == begins + ends, (got, step))
            yes("... and a new request is refused exactly when something is open", bool(tools.earlier_hire_blocks(ALI.id, "Ahmed Mehmood")) == bool(state))
    finally:
        tools.read_rows = read
    rules = Gemini(called("rules_and_fees", question="When can I hire an architect?"), said("You can hire an architect after the architect has confirmed your meeting."))
    at = page(HAMID, rules)
    at.chat_input[0].set_value("When can I hire an architect?").run()
    boxes = [e for e in at.expander if ":material/menu_book:" in e.label]
    inside = " ".join(str(x.value) for e in boxes for x in [*e.markdown, *e.caption])
    yes("under an answer from the rulebook stand the rules themselves, without source lines and words for the team", boxes and "When hiring opens" in inside   # 30 December 2026
        and not re.findall(r"Source: |[Aa]ssistant rule|\(app[^)]*\)|\brule \d+", inside) and not at.exception, (re.findall(r".{0,60}(?:Source: |[Aa]ssistant rule|\(app[^)]*\)|\brule \d+).{0,60}", inside), at.exception))
    whole = " ".join(s["source"] for s in at.session_state["messages"][-1]["events"][0]["result"]["sections"])
    yes("... the saved result still has them, for the team", "assistant" in whole, whole[:300])
    at = page(AREEBA, architect_tab="My portfolio", architect_tab_of="AR999")
    yes("another architect logs in on the same browser: the first tab is open", at.session_state["architect_tab"] == "Requests" and not at.exception, at.session_state["architect_tab"])
    at = page(AREEBA, architect_tab="My portfolio", architect_tab_of=AREEBA.id)
    yes("the same architect keeps the open tab", at.session_state["architect_tab"] == "My portfolio" and not at.exception, at.session_state["architect_tab"])
    at = page(None, home_page_shown="drawings", mode=MODES["homeowner"])
    yes("after a log out the next homeowner begins in the chat, not on the Drawings page", "home_page_shown" not in at.session_state and not at.exception, at.exception)
    at = page(accounts.Identity("architect", "AR001", "Mujtaba Saeed"))
    at.button(key="v_ok_V006").click().run()
    said_top, short = [e.value for e in at.success], [t.value for t in at.toast]
    yes("what the architect's button did stands on top, and its first sentence comes as a short message: the button can be far down the page",
        len(said_top) == 1 and len(short) == 1 and said_top[0].startswith(short[0]) and short[0].endswith(".") and len(short[0]) < len(said_top[0]) and not at.exception, (said_top, short, at.exception))
    told = {"ok": bool(said_top)}
    at = page(HAMID)
    order = [m.value for m in at.main.markdown]
    first, second = (next((n for n, line in enumerate(order) if words in line), None) for words in ("Your next step", updates.heading("new_updates", "english")))
    yes("what waits for a person stands above the news", told.get("ok") and first is not None and second is not None and first < second, (told, first, second, order[:6]))

chat_store.purge()
print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
