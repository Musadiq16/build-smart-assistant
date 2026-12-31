# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
UI part 1 (23 December 2026): the Build Smart look, the decision card, the live steps and six small fixes.
No Gemini, no API key.

    uv run test_ui_part1.py

A. The theme and fonts.
B. The decision card.
C. The live steps.
D. Small things seen on the screen.
E. An answer is finished, whatever is pressed while it is made (27 December 2026, VT5).
Everything here is made up and runs in a temporary copy of the demo data.
"""
import contextlib
import json
import os
import re
import shutil
import sys
import tomllib
from datetime import datetime, timedelta
from pathlib import Path

import console

console.utf8_output()
HERE = Path(__file__).parent
import check_setup  # noqa: E402

work = check_setup.isolate("ui_part1")
os.environ["BUILD_SMART_TODAY"] = "2026-11-25"
os.environ["BUILD_SMART_TEST_NO_BURST"] = "1"
os.environ["BUILD_SMART_EMBEDDINGS"] = "off"
os.environ["GEMINI_API_KEY"] = ""
import limits  # noqa: E402  (the limit names live only in limits.py; a test keeps it so)
for limit_name in limits.SETTING_NAMES:
    os.environ[limit_name] = "1000000"

import accounts  # noqa: E402
import agent  # noqa: E402
import alerts  # noqa: E402
import learning  # noqa: E402
import tools  # noqa: E402
import updates  # noqa: E402
import waiting as waiting_list  # noqa: E402
from google.genai import errors, types  # noqa: E402
from streamlit.testing.v1 import AppTest  # noqa: E402

learning.LEARNING_DIR = work / "learning"
DATA = work / "data"
passed = failed = 0
LANGUAGES = ("english", "roman_urdu", "urdu_script")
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
NADIA = check_setup.as_homeowner("Nadia Ali")
DANISH = check_setup.as_homeowner("Danish Mirza")
ZAINAB = check_setup.as_homeowner("Zainab Iqbal")
MUJTABA = check_setup.as_architect("Mujtaba Saeed")


def reset(day="2026-11-25"):
    """The demo records as they are in demo_data, on a pretend day."""
    os.environ["BUILD_SMART_TODAY"] = day
    tools.reset_demo_data(move_to_today=False)
    agent.busy_until.clear()
    agent.used_up_today.clear()


def plain(text) -> str:
    """What a reader sees: no Markdown backslashes, no direction marks, no spaces that do not break."""
    return re.sub("[\u2066-\u2069\u200f]", "", str(text or "")).replace("\\", "").replace("\u00a0", " ")


# ---------- the pretend Gemini ----------
def said(text):
    return types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(
        role="model", parts=[types.Part(text=text)]))])


STEP_CALLS = {tools.step_name(tool, action): (tool, action)
              for tool, actions in tools.ACTIONS.items() for action in actions}


def called(step, **args):
    """A pretend Gemini answer that calls a step such as site_visit_request (the tool and its action)."""
    tool, action = STEP_CALLS.get(step, (step, ""))
    args = dict(args, action=action) if action else dict(args)
    return types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(
        role="model", parts=[types.Part(function_call=types.FunctionCall(name=tool, args=args),
                                        thought_signature=b"s")]))])


class Scripted:
    """A pretend Gemini: the answers in its queue, in order (an exception in the queue is raised). With nothing left it
    says a short line."""
    def __init__(self, *answers):
        self.queue, self.calls, self.models = list(answers), 0, self

    def generate_content(self, model, contents, config):
        self.calls += 1
        answer = self.queue.pop(0) if self.queue else said("Sorry, I have nothing more to say.")
        if isinstance(answer, Exception):
            raise answer
        return answer


# ---------- the screen ----------
def app(person=HAMID, mode=None, query=None):
    """The real app.py in a new browser session of this person."""
    at = AppTest.from_file(str(HERE / "app.py"), default_timeout=300)
    at.session_state["test_client"] = Scripted()
    at.session_state["logins"] = check_setup.slots(person)
    if mode:
        at.session_state["mode"] = mode
    for name, value in (query or {}).items():
        at.query_params[name] = value
    return at.run()


def send(at, text, *answers):
    """One message in the chat, with the pretend Gemini's answers for it."""
    at.session_state["test_client"].queue = list(answers)
    at.chat_input[0].set_value(text).run()
    return at


# =====================================================================================================================
with group("A. Theme and fonts"):
    config = tomllib.loads((HERE / ".streamlit" / "config.toml").read_text(encoding="utf-8"))
    theme, sidebar = config.get("theme", {}), config.get("theme", {}).get("sidebar", {})
    wanted = {"base": "light", "primaryColor": "#1A73E8", "backgroundColor": "#FFFFFF", "secondaryBackgroundColor": "#F5F5F5",
              "textColor": "#242424", "borderColor": "#D5DAE3", "greenColor": "#16A34A",
              "font": "Noto Sans, Noto Naskh Arabic, sans-serif", "headingFont": "Noto Sans, Noto Naskh Arabic, sans-serif",
              "headingFontWeights": 600, "baseFontSize": 16, "baseRadius": "8px", "buttonRadius": "8px",
              "showWidgetBorder": True, "showSidebarBorder": True, "paddingTop": "2.5rem"}
    yes("the theme is the Build Smart one", all(theme.get(k) == v for k, v in wanted.items()),
        {k: theme.get(k) for k, v in wanted.items() if theme.get(k) != v})
    wanted_side = {"backgroundColor": "#F6F7FA", "secondaryBackgroundColor": "#FFFFFF", "borderColor": "#D5DAE3",
                   "paddingTop": "0.5rem"}
    source = (HERE / "app.py").read_text(encoding="utf-8")
    cards_source = (HERE / "cards.py").read_text(encoding="utf-8")
    # design 2 of 29 December 2026, chosen by the project owner, in place of the light blue box with a blue icon of 23 December
    look = (HERE / "card_look.py").read_text(encoding="utf-8")
    yes("the decision card is white like every card, and its title has no icon", '"decision_card"' in look and "EVERY { background: #FFFFFF;" in look
        and 'st.markdown(f"#### {shown(title)}")' in cards_source and "#F5F9FE" not in cards_source + look)
    yes("a start card's help mark stays on the title line",
        '[class*="st-key-start_card_"] .stMarkdown p:has(.stTooltipIcon) { display: flex;' in source)
    yes("the sidebar theme too", all(sidebar.get(k) == v for k, v in wanted_side.items()), sidebar)
    faces = theme.get("fontFaces", [])
    seen = sorted((f.get("family"), f.get("weight"), f.get("url")) for f in faces)
    fonts = sorted([("Noto Sans", w, f"app/static/noto-sans-latin-{w}-normal.woff2") for w in (400, 500, 600, 700)]
                   + [("Noto Naskh Arabic", w, f"app/static/noto-naskh-arabic-arabic-{w}-normal.woff2") for w in (400, 600)])
    yes("six font faces, from the app's own static folder", seen == fonts, seen)
    static = HERE / "static"
    names = sorted(p.name for p in static.iterdir()) if static.is_dir() else []
    yes("static/ holds exactly the six fonts and two licences (everything in it is public)",
        names == sorted([f[2].rsplit("/", 1)[1] for f in fonts] + ["OFL-noto-naskh-arabic.txt", "OFL-noto-sans.txt"]), names)
    yes("static serving is on; the server takes 30 MB (a portfolio PDF); no address is set here; our browser and client "
        "settings are as they were",
        config.get("server") == {"maxUploadSize": 30, "enableStaticServing": True}
        and config.get("client") == {"toolbarMode": "minimal", "showErrorDetails": "none"} and config.get("browser") == {"gatherUsageStats": False},
        (config.get("server"), config.get("client"), config.get("browser")))
    # 25 December 2026: the server allows 30 MB for the portfolio box alone; every other upload box says 10 itself, and Python
    # checks each size again.
    import ast
    import architect
    import portfolio_check
    boxes = {}
    for path in HERE.glob("*.py"):
        if path.name.startswith("test_") or path.name == "screen_test.py":
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for call in ast.walk(tree):
            if isinstance(call, ast.Call) and getattr(call.func, "attr", "") == "file_uploader":
                limit = next((ast.unparse(k.value) for k in call.keywords if k.arg == "max_upload_size"), "none")
                boxes.setdefault(path.name, []).append(limit)
    yes("every upload box has its own limit: 30 MB for a portfolio or a drawing, 10 MB for each other one",
        boxes == {"architect_page.py": ["UPLOAD_MB"], "visit_report_ui.py": ["UPLOAD_MB"], "portfolio_ui.py": ["portfolio_check.MAX_MB"],
                  "drawing_ui.py": ["portfolio_check.MAX_MB"]}
        and __import__("architect_page").UPLOAD_MB == __import__("visit_report_ui").UPLOAD_MB == 10 and portfolio_check.MAX_MB == 30, boxes)
    big = b"%PDF-1.4" + b"0" * (10 * 1024 * 1024)
    yes("Python checks the size of each again: an agreement PDF and a photo over 10 MB, a portfolio over 30 MB",
        architect.MAX_PDF_BYTES == 10 * 1024 * 1024 and "10 MB" in str(architect.check_photos([("a.jpg", big)]))
        and portfolio_check.prepare(big * 3 + big)["why"] == "too_big")
    OUTSIDE = {"agreement_pdf.py", "report_pdf.py", "portfolio_pdf.py", "email_approval.py"}   # PDFs and emails stay
    old = [p.name for p in [*HERE.glob("*.py"), HERE / ".streamlit" / "config.toml"]
           if p.name not in OUTSIDE and not p.name.startswith("test_")
           and re.search("1f5fbf|eef2f6", p.read_text(encoding="utf-8"), re.IGNORECASE)]
    yes("the old colours are in no screen code", not old, old)


# =====================================================================================================================
ALI = check_setup.as_homeowner("Ali Khan")
AREEBA = check_setup.as_architect("Areeba Ahmad")
ARCH_MODE = "📐 Architect side (demo)"


def rows_of(name):
    return tools.read_rows(name)


def city_of(architect):
    return next(r["city"] for r in rows_of("architects.csv") if r["architect"] == architect)


def walk(node):
    yield node
    for child in getattr(node, "children", {}).values():
        yield from walk(child)


def card_nodes(at):
    return [n for n in walk(at._tree) if "decision_card" in str(getattr(n, "key", "") or "")]


the_cards = check_setup.cards_on


NOTE = "Nothing is saved until you say yes."
YES_NO = ["Yes, go ahead", "No, change something"]


def waiting(title_rows):
    return {"title": "Waiting for your OK", "rows": title_rows, "text": "", "note": [NOTE], "buttons": YES_NO}


def press_yes(at, *answers):
    at.session_state["test_client"].queue = list(answers)
    next(b for b in at.button if b.label == "Yes, go ahead").click().run()
    return at


with group("B. The decision card: consultation"):
    reset()
    at = app(ALI)
    booking = dict(architect="Areeba Ahmad", date="2026-12-02", time="10:00 AM", message="First floor plan")
    send(at, "Book Areeba Ahmad on 2 December at 10 AM for the first floor plan.", called("consultation_book", **booking),
         said("I will book Shawal Khan on 5 December. Shall I go ahead?"))   # the card must not use these words
    wanted = waiting([("Architect", f"Areeba Ahmad, {city_of('Areeba Ahmad')}"), ("Consultation", "Wed, 2 Dec at 10:00 AM"),
                      ("Message", "First floor plan"), ("For", "Ali Khan")])
    yes("one card: title, a row per fact from the waiting action (not Gemini's words), the note, both buttons inside",
        the_cards(at) == [wanted] and not at.info, the_cards(at))
    press_yes(at, called("consultation_book", **booking), said("Your request was sent."))
    saved = rows_of("consultations.csv")[-1]
    yes("Yes saves exactly what the card showed, and the card is gone",
        (saved["homeowner_name"], saved["architect"], saved["date"], saved["time"], saved["message"])
        == ("Ali Khan", "Areeba Ahmad", "2026-12-02", "10:00 AM", "First floor plan") and not the_cards(at), saved)

with group("B. The decision card: hire request"):
    for note, project, own in (("Two storey house on 5 marla", "Two storey house on 5 marla, Peshawar", "two storey house on 5 marla"),
                               ("A house in Peshawar", "A house in Peshawar", "house")):
        reset()
        at = app(ALI)
        send(at, f"Hire Ahmed Mehmood for my {own} in Peshawar.", called("hiring_send_request", architect="Ahmed Mehmood", project_note=note,
                                               project_city="Peshawar"), said("Shall I go ahead?"))
        wanted = waiting([("Architect", f"Ahmed Mehmood, {city_of('Ahmed Mehmood')}"), ("Project", project),
                          ("For", "Ali Khan")])
        yes(f"the project with its city, the city once: {project}", the_cards(at) == [wanted], the_cards(at))

with group("B. The decision card: site visit, and notes that only repeat the purpose"):
    visit = dict(architect="Mujtaba Saeed", date="2026-12-04", time="10:00 AM", duration_hours=2,
                 purpose="Check the roof slab shuttering")
    base = [("Architect", "Mujtaba Saeed"), ("Site visit", "Fri, 4 Dec at 10:00 AM"), ("Duration", "2 hours"),
            ("Purpose", "Check the roof slab shuttering")]
    for notes, extra in (("Check roof slab shuttering", []), ("check the ROOF slab shuttering.", []), ("", []),
                         ("Bring the drawings", [("Notes", "Bring the drawings")]),
                         ("Check the roof slab, not the walls", [("Notes", "Check the roof slab, not the walls")])):
        reset()
        at = app(HAMID)
        send(at, f"Ask my architect to visit on 4 December at 10 AM for 2 hours to check the roof slab shuttering. {notes}",   # said by the person
             called("site_visit_request", notes=notes, **visit), said("Shall I go ahead?"))
        yes(f"notes '{notes}': " + ("shown" if extra else "no row"),
            the_cards(at) == [waiting(base + extra + [("For", "Hamid Raza")])], the_cards(at))

with group("B. The decision card in Urdu, and Forget me"):
    reset()
    at = app(ZAINAB)
    send(at, "مجھے 4 دسمبر کو 10 بجے 2 گھنٹے کا سائٹ وزٹ چاہیے، چھت چیک کرنے کے لیے۔",
         called("site_visit_request", architect="Ar. Fahad", date="2026-12-04", time="10:00 AM", duration_hours=2,
                purpose="Check the roof"), said("کیا میں درخواست بھیج دوں؟"))
    nodes, shown = card_nodes(at), the_cards(at)
    style = " ".join(h.value for h in at.html)
    yes("an Urdu card: Urdu title, labels, date and buttons, read right to left",
        len(nodes) == 1 and "rtl" in nodes[0].key and "st-key-decision_card_rtl" in style and "direction: rtl" in style
        and shown[0]["title"] == "آپ کی منظوری کا انتظار" and shown[0]["rows"][1] == ("سائٹ وزٹ", "جمعہ، 4 دسمبر، 10:00 AM")
        and shown[0]["rows"][-1] == ("کس کے لیے", "Zainab Iqbal") and shown[0]["buttons"] == ["جی ہاں، کر دیں", "نہیں، کچھ بدلنا ہے"],
        (shown, [n.key for n in nodes]))
    raw = " ".join(value for _, value in check_setup.card_on(at, raw=True)["rows"])
    yes("an Urdu card: a name or a time alone in a row keeps its own order (direction marks)",
        f"{LRI}Zainab Iqbal{PDI}" in raw and f"{LRI}Ar\\. Fahad{PDI}" in raw and f"{LRI}10:00 AM{PDI}" in raw, raw)
    reset()
    at = app(HAMID)
    send(at, "forget me")
    shown = the_cards(at)
    yes("Forget me: the same card with its sentence and its two answers",
        len(shown) == 1 and shown[0]["rows"] == [] and "Delete this chat" in shown[0]["text"]
        and shown[0]["buttons"] == ["Yes, forget me", "No, keep my chat"], shown)

with group("B. The decision card under an agreement"):
    reset()
    at = app(NADIA)
    send(at, "Show me my agreement.", called("hiring_show_agreement", architect="Shawal Khan"),
         said("Here is your agreement from Shawal Khan. Do you want to accept or reject it?"))
    at.button(key="agreement_accept1").click().run()
    facts = [("Architect", "Shawal Khan"), ("Final cost", "480,000 PKR"), ("Timeline", "3 months")]
    wanted = {"title": "Accept this agreement?", "rows": facts, "text": "", "note": [NOTE],
              "buttons": ["Yes, accept this agreement", "Go back"]}
    yes("accept: the question as the title, Architect, Final cost and Timeline from the record, buttons inside",
        the_cards(at) == [wanted], the_cards(at))
    at.button(key="agreement_back1").click().run()
    at.button(key="agreement_reject1").click().run()
    nodes = card_nodes(at)
    radios = [n for c in nodes for n in walk(c) if type(n).__name__ == "Radio"]
    wanted = {"title": "Why are you rejecting this agreement?", "rows": facts, "text": "", "note": [f"**Choose a reason.** {NOTE}"],
              "buttons": ["Yes, reject this agreement", "Go back"]}
    yes("reject: the same facts, the four reasons inside the card", the_cards(at) == [wanted] and len(radios) == 1
        and len(radios[0].options) == 4, (the_cards(at), len(radios)))

with group("B. The architect's Meeting held question"):
    reset()
    at = app(AREEBA, mode=ARCH_MODE)
    at.button(key="c_held_C011").click().run()
    day = "Mon, 23 Nov"
    wanted = {"title": "Was the meeting held?", "rows": [("Homeowner", "Danish Mirza"), ("Date", day)], "text": "",
              "note": [NOTE], "buttons": ["Yes, it was held", "No, not yet"]}
    yes("the same card: who and when, the note, the two buttons inside, no yellow box",
        the_cards(at) == [wanted] and not at.warning, (the_cards(at), [w.value for w in at.warning]))



# =====================================================================================================================
# C. Live steps (real events only, in the message's language)
import live_steps  # noqa: E402

USMAN = check_setup.as_homeowner("Usman Tariq")
DEVELOPER = re.compile(r"[{}\[\]]|\b[A-Z]{1,2}\d{3}\b|[a-z]+_[a-z]+|\"ok\"")
LINE = re.compile(r"^(?::\w+\[)?:material/(\w+):\]? (.*?)[.۔]?(?: :gray\[(.*)\])?$")
TITLES = ("What I did", "Maine kya kiya", "میں نے کیا کیا")


@contextlib.contextmanager
def recorded_status(seen: list):
    """Every label of a step while the turn runs (the live steps themselves are gone after the app's rerun)."""
    import streamlit
    real = streamlit.status

    def status(label, *args, **kwargs):
        seen.append(plain(label))
        box = real(label, *args, **kwargs)
        update = box.update

        def changed(**changes):
            if "label" in changes:
                seen.append(plain(changes["label"]))
            return update(**changes)
        box.update = changed
        return box
    streamlit.status = status
    try:
        yield seen
    finally:
        streamlit.status = real


def live(at, text, *answers) -> list:
    seen = []
    with recorded_status(seen):
        send(at, text, *answers)
    return seen


def folds(at) -> list:
    """Each "What I did" on the page: (title, [(icon, sentence, detail)])."""
    out = []
    for e in at.expander:
        if not plain(e.label).startswith(TITLES):
            continue
        lines = [LINE.match(plain(m.value)) for m in e.markdown]
        out.append((plain(e.label), [(m[1], m[2], m[3] or "") if m else ("?", "", "") for m in lines]))
    return out


def last_steps(at) -> list:
    found = folds(at)
    return found[-1][1] if found else []


def busy():
    return errors.ServerError(503, {"error": {"code": 503, "message": "high demand", "status": "UNAVAILABLE"}})


HIRE = dict(architect="Areeba Ahmad", project_note="A house", project_city="Islamabad")
REFUSED_REPLY = "Areeba Ahmad has not confirmed yet that the meeting was held, so hiring is still locked."

with group("C. A refused hire request: the steps while it works, then the fold above the reply"):
    reset()
    at = app(DANISH)
    # Without "we had our meeting": since the class of 24 December 2026 that brings the card "shall I ask the architect?".
    seen = live(at, "Please hire Areeba Ahmad for a house in Islamabad.",
                called("hiring_send_request", **HIRE), said(REFUSED_REPLY))
    yes("each real step shows while it runs, in order", seen == ["Reading your message...", "Calling Gemini...", "Preparing the hire request...",
                                                             "Writing and checking the reply..."], seen)
    title, lines = folds(at)[-1]
    yes("one fold: What I did, 4 steps, the seconds", re.fullmatch(r"What I did · 4 steps · \d+\.\d s", title), title)
    yes("read, Gemini called, then the refusal with a lock and its reason (no tick), then the reply",
        lines == [("check_circle", "Read your message", "English"), ("check_circle", "Called Gemini", "Google's AI chose the next step"),
                  ("lock", "Hiring is not open yet", "The architect has not confirmed the meeting"),
                  ("check_circle", "Wrote the reply", "Names, dates and amounts checked against the records")], lines)
    yes("no tool name, input, ID or JSON in any line", not any(DEVELOPER.search(" ".join(line[1:])) for line in lines), lines)
    reply = at.chat_message[-1]
    order = [("fold" if type(n).__name__ == "Expander" and plain(n.label).startswith(TITLES) else
              "reply" if type(n).__name__ == "Markdown" and "has not confirmed" in n.value else None) for n in walk(reply)]
    yes("the fold stands above the reply", [o for o in order if o][:2] == ["fold", "reply"], order)
    again = app(DANISH, query={"chat": at.session_state["chat_id"]})
    yes("the fold is kept with the answer: a reopened chat shows the same lines", folds(again)[-1:] == folds(at)[-1:],
        (folds(again), folds(at)))

with group("C. Result sentences from the tool's result"):
    reset()
    at = app(ALI)
    found = len(tools.find_architects_search(city="Islamabad")["architects"])
    live(at, "Show me architects in Islamabad.", called("find_architects_search", city="Islamabad"),
         said("Here are the architects in Islamabad."))
    yes(f"Found {found} architects in Islamabad",
        ("check_circle", f"Found {found} architects in Islamabad", "") in last_steps(at), last_steps(at))
    live(at, "When does hiring open?", called("rules_and_fees", question="When does hiring open?"),
         said("Hiring opens after the architect confirms the meeting."))
    sections = len(at.session_state["messages"][-1]["events"][0]["result"]["sections"])
    yes(f"Read {sections} rulebook sections", sections > 1 and any(
        text == f"Read {sections} rulebook sections" for _, text, _ in last_steps(at)), last_steps(at))

with group("C. A booking: checked and waiting, then sent"):
    reset()
    at = app(ALI)
    send(at, "Book Areeba Ahmad on 2 December at 10 AM.", called("consultation_book", **booking), said("Shall I go ahead?"))
    yes("before the yes: checked, waiting for your OK, nothing saved yet",
        ("pause_circle", "Checked the booking", "Waiting for your OK, nothing saved yet") in last_steps(at), last_steps(at))
    press_yes(at, called("consultation_book", **booking), said("Your request was sent."))
    yes("after the yes: sent",
        ("check_circle", "Sent your consultation request", "") in last_steps(at), last_steps(at))

with group("C. Google is slow: the backup model, in the message's language"):
    for language, text, waiting, reading, calling in (
            ("english", "Hello, what can you do?", "Google's AI is slow, trying the backup model...", "Reading your message...", "Calling Gemini..."),
            ("urdu_script", "السلام علیکم، آپ کیا کر سکتے ہیں؟", "گوگل کا اے آئی سست ہے، بیک اپ ماڈل آزما رہا ہوں...",
             "آپ کا پیغام پڑھ رہا ہوں...", "جیمنائی کو کال کر رہا ہوں...")):
        reset()
        at = app(ALI)
        reply = "I can help you find architects." if language == "english" else "میں آرکیٹیکٹ ڈھونڈنے میں مدد کر سکتا ہوں۔"
        seen = live(at, text, busy(), said(reply))
        yes(f"{language}: the person sees that the backup model is tried", seen[:3] == [reading, calling, waiting], seen)
        yes(f"{language}: no made-up step: read, Gemini and reply only", len(last_steps(at)) == 3, last_steps(at))
    title, lines = folds(at)[-1]
    yes("Urdu: the fold and its lines are in Urdu",
        title.startswith("میں نے کیا کیا · 3 مراحل") and lines[0] == ("check_circle", "آپ کا پیغام پڑھ لیا", "اردو")
        and lines[1] == ("check_circle", "جیمنائی کو کال کیا", "گوگل کے اے آئی نے اگلا قدم چنا") and lines[2][1] == "جواب لکھ دیا", (title, lines))

with group("C. A message that never reaches Gemini has no steps"):
    reset()
    at = app(ALI)
    seen = live(at, "please help " * 400, said("never used"))
    yes("no step and no fold", not seen and not folds(at) and at.session_state["test_client"].calls == 0, (seen, folds(at)))


def refusal(person, step, **args):
    with accounts.acting(person):
        return tools.run_step(step, args)


with group("C. Every refusal has its own short reason, in three languages"):
    reset()
    unavailable = next(r["architect"] for r in rows_of("architects.csv") if r["available_for_projects"] != "yes")
    day, busy_day = "2026-12-03", "2026-12-04"
    visit = dict(architect="Mujtaba Saeed", date_text=day, time="10:00 AM", duration_hours=2, purpose="check the slab")
    found = []
    found.append(refusal(USMAN, "consultation_book", architect="Ar. Nobody", date_text=day, time="10:00 AM"))
    found.append(refusal(USMAN, "consultation_book", architect=unavailable, date_text=day, time="10:00 AM"))
    found.append(refusal(USMAN, "consultation_book", architect="Areeba Ahmad", date_text=day, time="3:00 AM"))
    found.append(refusal(USMAN, "consultation_book", architect="Areeba Ahmad", date_text="2026-11-20", time="10:00 AM"))
    found.append(refusal(USMAN, "consultation_book", architect="Areeba Ahmad", date_text="2027-03-01", time="10:00 AM"))
    found.append(refusal(USMAN, "hiring_send_request", architect="Areeba Ahmad", project_note="A house", project_city="Lahore"))
    refusal(USMAN, "consultation_book", architect="Ahmed Mehmood", date_text="2026-12-02", time="10:00 AM")
    found.append(refusal(USMAN, "consultation_book", architect="Ahmed Mehmood", date_text="2026-12-02", time="11:00 AM"))
    found.append(refusal(USMAN, "hiring_send_request", architect="Ahmed Mehmood", project_note="A house", project_city="Lahore"))
    found.append(refusal(DANISH, "hiring_send_request", **HIRE))
    found.append(refusal(DANISH, "hiring_send_request", architect="Areeba Ahmad", project_note="", project_city="Lahore"))
    found.append(refusal(DANISH, "hiring_send_request", architect="Areeba Ahmad", project_note="A house", project_city=""))
    found.append(refusal(NADIA, "hiring_send_request", architect="Shawal Khan", project_note="A house", project_city="Lahore"))
    found.append(refusal(HAMID, "hiring_send_request", architect="Mujtaba Saeed", project_note="A house", project_city="Lahore"))
    found.append(refusal(ALI, "hiring_decide", architect="Areeba Ahmad", decision="accept"))
    found.append(refusal(HAMID, "hiring_decide", architect="Mujtaba Saeed", decision="accept"))
    found.append(refusal(HAMID, "hiring_decide", architect="Mujtaba Saeed", decision="maybe"))
    found.append(refusal(ALI, "site_visit_request", **visit))
    found.append(refusal(NADIA, "site_visit_request", **dict(visit, architect="Shawal Khan")))
    found.append(refusal(HAMID, "site_visit_request", **dict(visit, architect="Areeba Ahmad")))
    for change in (dict(date_text="2026-11-25"), dict(duration_hours=9), dict(time="7:00 PM"), dict(purpose=""),
                   dict(time="ten"), dict(duration_hours=None)):
        found.append(refusal(HAMID, "site_visit_request", **dict(visit, **change)))
    found.append(refusal(HAMID, "find_architects_portfolio", architect="Ar. Nobody"))
    found.append(refusal(HAMID, "site_visit_list", architect="Nadia Ali"))
    found.append({"ok": False, "error": "پشاور", **tools.run_step("find_architects_search", {"city": "پشاور"})})
    found.append(agent.agreement_lock({"architect": "Shawal Khan", "decision": "accept"}, "accept", []))
    words = [({"ok": False, "error": "The homeowner has not clearly said accept or reject in their own words."}, "Decision lock"),
             ({"ok": False, "reservation": True, "error": "Nothing was recorded: the homeowner accepted but also raised a concern."},
              "Decision lock"),
             ({"ok": False, "error": "The agreement was found, but the homeowner was not shown it."}, "Decision lock"),
             ({"ok": False, "error": "Agreement A002 is the one waiting for a decision, and it was not shown in this chat yet."},
              "Decision lock"),
             ({"ok": False, "error": "One change per message: a booking was already done in this message."}, "One change"),
             ({"ok": False, "error": "Ask first: this message only starts the task."}, "Ask first"),
             ({"ok": False, "error": "Schema check: action is missing. The tool did not run."}, "Schema check")]
    words += [(r, "") for r in found]
    accepted = [r for r, _ in words if r.get("ok")]
    yes("each of these really is a refusal", not accepted, accepted)
    vague = [r.get("error") for r, lock in words if not r.get("ok") and not live_steps.reason_key(r, lock)]
    yes(f"none of the {len(words)} falls back to a vague reason", not vague, vague)
    keys = {live_steps.reason_key(r, lock) for r, lock in words if not r.get("ok")} - {""}
    texts = [t for key in keys for t in live_steps.REASONS[key]]
    yes("every reason exists in three languages, with no ID, tool name or JSON",
        all(len(live_steps.REASONS[key]) == 3 for key in keys) and not any(DEVELOPER.search(t) for t in texts), texts)

with group("C. The start cards go as soon as the first message is sent"):
    reset()
    at = app(ALI)
    from streamlit.runtime.scriptrunner_utils.script_run_context import ScriptRunContext
    drawn, real_enqueue = [], ScriptRunContext.enqueue

    def enqueue(self, message):
        if message.HasField("delta"):
            drawn.append((tuple(message.metadata.delta_path), message.delta))
        return real_enqueue(self, message)

    ScriptRunContext.enqueue = enqueue
    try:
        at.run()   # the start screen again, recorded
        cards = {path[:2] for path, delta in drawn if delta.WhichOneof("type") == "new_element"
                 and delta.new_element.WhichOneof("type") == "button" and "example" in delta.new_element.button.id}
        first_call = []
        gemini = at.session_state["test_client"]
        real_generate = gemini.generate_content

        def generate(model, contents, config):
            if not first_call:
                first_call.append(len(drawn))
            return real_generate(model, contents, config)

        gemini.generate_content = generate
        drawn.clear()
        send(at, "Hello", said("Assalam o Alaikum."))
    finally:
        ScriptRunContext.enqueue = real_enqueue
    replaced = {path[:2] for path, _ in drawn[:first_call[0]] if len(path) == 2} if first_call else set()
    yes("the place of the start cards is drawn over before the first Gemini call",
        cards and first_call and cards <= replaced, (cards, replaced))

with group("The chat follows the person's own message or click, never a background refresh"):
    def scripts(at, act):
        """What the app sends to the screen while act runs: each script (its place, text and permission) and each Gemini call, in order."""
        seen, gemini = [], at.session_state["test_client"]
        real_enqueue, real_generate = ScriptRunContext.enqueue, gemini.generate_content

        def enqueue(self, message):
            element = message.delta.new_element if message.HasField("delta") and message.delta.WhichOneof("type") == "new_element" else None
            if element is not None and element.WhichOneof("type") == "html" and "<script" in element.html.body:
                seen.append((message.metadata.delta_path[0], element.html.body, element.html.unsafe_allow_javascript))
            return real_enqueue(self, message)

        def generate(model, contents, config):
            seen.append("Gemini")
            return real_generate(model, contents, config)

        ScriptRunContext.enqueue, gemini.generate_content = enqueue, generate
        try:
            act()
        finally:
            ScriptRunContext.enqueue, gemini.generate_content = real_enqueue, real_generate
        return seen

    def one_script(seen):
        """The text of the first script, when there are two in the main area: before the first Gemini call and after the last; else ''."""
        found = [s for s in seen if s != "Gemini"]
        right = len(found) == 2 and "Gemini" in seen and seen[0] == found[0] and seen[-1] == found[1] and all(s[0] == 0 and s[2] for s in found)
        same = right and re.sub(r"/\*.*?\*/", "", found[0][1]) == re.sub(r"/\*.*?\*/", "", found[1][1]) and found[0][1] != found[1][1]
        return found[0][1] if same else ""

    def number_in(text):
        return re.findall(r"/\*(\d+)\*/", text)

    reset()
    at = app(NADIA)
    first = one_script(scripts(at, lambda: send(at, "Hello, my word is Zebra", said("Assalam o Alaikum."))))
    yes("a typed message: the script goes to the main area before Gemini is called, and once more with the answer", number_in(first) == ["1"], first)
    again = one_script(scripts(at, lambda: send(at, "Hello again", said("Assalam o Alaikum."))))
    yes("the next message: the same, with a new number", number_in(again) == ["2"], again)
    yes("it is fixed text: only the number changes, no word of a person",
        first and first.replace("/*1*/", "") == again.replace("/*2*/", "") and "zebra" not in first.lower(), first)
    yes("a run without an own message or click sends none", scripts(at, lambda: at.run()) == [])
    at.session_state["test_client"].queue = [called("hiring_show_agreement"), said("Your agreement A002 with Shawal Khan: 480,000 PKR, 3 months. "
                                                                                 "The contract PDF is below.")]
    view = one_script(scripts(at, lambda: next(b for b in at.button if b.label == "View agreement").click().run()))
    yes("View agreement: the same, with a new number", number_in(view) == ["3"], view)
    reset()
    at = app(ALI)
    send(at, "Book Salman Ahmed on 8 December at 3 PM.", called("consultation_book", architect="Salman Ahmed", date="2026-12-08", time="3:00 PM"),
         said("Shall I send it?"))
    pressed = one_script(scripts(at, lambda: press_yes(at, called("consultation_book", architect="Salman Ahmed", date="2026-12-08", time="3:00 PM"),
                                                       said("Your request is sent."))))
    yes("Yes on a card: the same, with a new number", number_in(pressed) == ["2"], pressed)

# ---------- D. small things seen on the screen ----------

def add_row(name: str, copied_from: str, id_name: str, changes: dict):
    """One more row in a CSV of the test copy: an existing row with a few values changed."""
    import csv
    with open(DATA / name, encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        fields, all_rows = reader.fieldnames, list(reader)
    row = dict(next(r for r in all_rows if r[id_name] == copied_from), **changes)
    with open(DATA / name, "w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(all_rows + [row])


def shown_reply(at) -> str:
    """The words of the last answer on the screen, without its 'What I did' lines and with plain spaces."""
    steps = [id(m) for block in at.chat_message[-1].expander for m in block.markdown]
    return " ".join(m.value for m in at.chat_message[-1].markdown if id(m) not in steps).replace("\u00a0", " ")


def button_labels(at) -> list[str]:
    return [b.proto.label.replace("\u00a0", " ") for b in at.get("download_button")]


with group("D1. A request that has just arrived has not 'waited 0 hours'"):
    reset()
    yes("the age of the first minute is 'just now' and of the first hour its minutes, in three languages",
        [waiting_list.age_text(0, language, 0) for language in LANGUAGES] == ["just now", "abhi abhi", "ابھی ابھی"]
        and [waiting_list.age_text(0, language, 12) for language in LANGUAGES] == ["12 minutes", "12 minute", "12 منٹ"]
        and waiting_list.age_text(0, "english", 1) == "1 minute" and waiting_list.age_text(5, "english", 305) == "5 hours")
    since = datetime(2026, 11, 24, 15, 0)   # V006, Hamid's request to Mujtaba, as the demo saved it

    def about_v006(minutes):
        return next(a["text"] for a in alerts.architect(MUJTABA, since + timedelta(minutes=minutes)) if "V006" in a["text"])

    told = [about_v006(0), about_v006(12), about_v006(300)]
    yes("the architect's line says 'arrived just now', then the minutes, then the hours",
        "arrived just now." in told[0] and "has waited 12 minutes." in told[1] and "has waited 5 hours." in told[2]
        and not any(" 0 hour" in line for line in told), told)
    sent = datetime(2026, 11, 20, 12, 0)   # A002, sent to Nadia

    def about_a002(minutes, language="english"):
        found = next(a for a in alerts.homeowner(NADIA, sent + timedelta(minutes=minutes)) if a["kind"] == "agreement_waiting")
        return alerts.text(found, language)

    now, later = [about_a002(0, language) for language in LANGUAGES], [about_a002(12, language) for language in LANGUAGES]
    yes("the homeowner's agreement notice says it arrived just now, then the minutes",
        "arrived just now." in now[0] and "abhi abhi" in now[1] and "ابھی ابھی" in now[2] and "for 12 minutes." in later[0]
        and "12 minute" in later[1] and "12 منٹ" in later[2] and not any("0 " in line for line in now), (now, later))
    add_row("site_visits.csv", "V006", "visit_id", {"visit_id": "V900", "created_at": tools.now_text()})

    def waiting_script():
        import admin_today
        admin_today.waiting_tab()

    def view_script():
        import accounts
        import admin_people
        with accounts.acting(accounts.Identity("admin", "admin", "Admin")):
            admin_people.view_architect_box()

    listed = AppTest.from_function(waiting_script, default_timeout=300).run().dataframe[0].value
    yes("the admin's Waiting table says 'just now' for it",
        listed[listed["ID"] == "V900"]["Age"].tolist() == ["just now"] and "0 hours" not in listed["Age"].tolist(),
        listed[["ID", "Age"]].to_dict("records"))
    page = AppTest.from_function(view_script, default_timeout=300)
    page.session_state["logins"] = check_setup.slots(accounts.Identity("admin", "admin", "Admin"))   # AG-F1: nothing without a login
    page.run()
    page.selectbox(key="view_architect_pick").select("Mujtaba Saeed (AR001)").run()
    seen = page.dataframe[0].value
    yes("... and so does the admin's look at one architect",
        seen[seen["ID"] == "V900"]["Age"].tolist() == ["just now"], (seen[["ID", "Age"]].to_dict("records"), page.exception))

with group("D2. A report's download button only when the answer is about the report"):
    reset()
    check_setup.copy_pdfs(tools.FILES_DIR)   # the demo report PDFs, as the app has them
    with accounts.acting(HAMID):
        visits = tools.site_visit_list()
    looked = [{"name": "site_visit_list", "result": visits}]
    asked = looked + [{"name": "site_visit_request", "result": {"ok": False, "needs_confirmation": True}}]
    names = lambda events, reply: [p["path"].name for p in tools.pdfs_shown(events, reply)]   # noqa: E731
    yes("Hamid has one report to show", names(looked, "") == ["R001_Hamid_Raza.pdf"], (names(looked, ""), visits))
    yes("under a new visit request an old report has no button, also when the answer speaks of the report to come",
        names(asked, "Your request for 8 December is ready. Please say yes.") == []
        and names(asked, "After the visit your architect writes a report.") == [],
        (names(asked, "Your request is ready."), names(asked, "After the visit your architect writes a report.")))
    yes("an answer that says nothing of a report has no button either",
        names(looked, "Your next visit is waiting for Mujtaba Saeed.") == [], names(looked, "Your next visit is waiting."))
    yes("an answer about the report keeps its button, in three languages",
        all(names(looked, reply) for reply in ("Your report is below.", "Aap ki report neeche hai.", "آپ کی رپورٹ نیچے ہے۔")))
    yes("a report the answer names stays, also under a new request",
        names(asked, "Report R001 is below. Your new request is ready.") == ["R001_Hamid_Raza.pdf"],
        names(asked, "Report R001 is below."))
    at = app(HAMID)
    send(at, "Can I have a site visit on 2026-12-10 at 10:00 AM for 2 hours, to check the roof slab?", called("site_visit_list"),
         called("site_visit_request", architect="Mujtaba Saeed", date="2026-12-10", time="10 AM", duration_hours=2,
                purpose="check the roof slab"),
         said("I have your site visit request ready. Shall I send it?"))
    yes("on the screen: a new request with an old report in the records shows no report button",
        at.session_state["messages"][-1].get("pending") and button_labels(at) == [],
        (at.session_state["messages"][-1].get("pending"), button_labels(at)))

with group("D3. Dates are shown as 'Tue, 8 Dec', after the reply check"):
    reset()
    check_setup.copy_pdfs(tools.FILES_DIR)
    at = app(HAMID)
    send(at, "When is my next visit?", called("site_visit_list"),
         said("Your visit on 2026-12-08 is waiting for Mujtaba Saeed."))
    yes("the reply on the screen says 'Tue, 8 Dec', and the saved reply keeps the date",
        "Tue, 8 Dec" in shown_reply(at) and "2026-12-08" not in shown_reply(at)
        and "2026-12-08" in at.session_state["messages"][-1]["text"],
        (shown_reply(at), at.session_state["messages"][-1]["text"]))
    send(at, "میری اگلی وزٹ کب ہے؟", called("site_visit_list"),
         said("آپ کی 2026-12-08 کی وزٹ Mujtaba Saeed کے جواب کا انتظار کر رہی ہے۔"))
    yes("in Urdu too", "منگل، 8 دسمبر" in shown_reply(at).replace(LRI, "").replace(PDI, "")
        and "2026-12-08" not in shown_reply(at), shown_reply(at))
    at = app(HAMID)
    send(at, "Show me my site visit report", called("site_visit_list"), said("Your report of 2026-11-15 is below."))
    yes("the card of the report says 'Sun, 15 Nov', and the reply too",
        button_labels(at) == ["Download"] and "**Site visit report, Sun, 15 Nov**" in [m.value for m in at.markdown] and "Sun, 15 Nov" in shown_reply(at),
        (button_labels(at), [m.value for m in at.markdown]))

with group("D4. The report PDF keeps SITE PHOTOGRAPHS with the first photo"):
    from unittest import mock
    import report_pdf

    class Watched(report_pdf.Report):
        def __init__(self, photos):
            super().__init__(mock.MagicMock(), {"photos": str(photos)})
            self.seen = []

        def new_page(self, first=False):
            self.seen.append("new page")

        def heading(self, y_top, title):
            self.seen.append(("heading", y_top))

        def text(self, *args, **kwargs):
            pass

    def laid_out(photos, y):
        page = Watched(photos)
        page.photos(y, [])
        return page.seen

    low = report_pdf.PAGE_H - report_pdf.BOTTOM - 100   # room for the heading, not for a photo
    yes("with room for the heading but not for a photo, the heading goes to the new page too",
        laid_out(2, low) == ["new page", ("heading", report_pdf.TOP)], laid_out(2, low))
    yes("with room for both, nothing moves", laid_out(2, report_pdf.TOP) == [("heading", report_pdf.TOP)],
        laid_out(2, report_pdf.TOP))
    yes("a report without photos needs only its one line", laid_out(0, low) == [("heading", low)]
        and laid_out(0, report_pdf.PAGE_H - report_pdf.BOTTOM - 45)[0] == "new page", laid_out(0, low))

with group("D5. 'for a personal reason', not '(reason: a personal reason)'"):
    words = {"english": {"price": " because the price is above their budget", "timeline": " because the timeline is too long",
                         "personal": " for a personal reason", "other": " for another reason"},
             "roman_urdu": {"price": ", kyun ke qeemat un ke budget se zyada hai",
                            "timeline": ", kyun ke muddat bohat lambi hai", "personal": ", zaati wajah se",
                            "other": ", kisi aur wajah se"},
             "urdu_script": {"price": "، کیونکہ قیمت ان کے بجٹ سے زیادہ ہے", "timeline": "، کیونکہ مدت بہت لمبی ہے",
                             "personal": "، ذاتی وجہ سے", "other": "، کسی اور وجہ سے"}}
    for language, expected in words.items():
        told = {why: updates.text({"event": "agreement_rejected", "direction": "new", "params": json.dumps(
            {"h": "Nadia Ali", "aid": "A002", "why": why})}, language) for why in expected}
        yes(f"{language}: each of the four reasons ends the first sentence, with no '(reason:'",
            all(part in told[why] and "(" not in told[why] for why, part in expected.items()), told)

with group("D6. The two thumbs side by side, also on a phone"):
    reset()
    at = app(ALI)
    send(at, "Hello", said("Hello. How can I help?"))

    def holders(node):
        children = getattr(node, "children", None) or {}
        children = list(children.values() if isinstance(children, dict) else children)
        keys = {str(getattr(c, "key", "")) for c in children}
        if any(k.startswith("up") for k in keys) and any(k.startswith("down") for k in keys):
            yield node
        for child in children:
            yield from holders(child)

    found = list(holders(at._tree))
    yes("both thumbs stand in one horizontal row, not in columns (columns stack on a phone)",
        len(found) == 1 and found[0].type == "flex_container"
        and str(found[0].proto.flex_container).find("direction: HORIZONTAL") >= 0,
        [(n.type, str(n.proto)[:200]) for n in found])

# ---------- E. a press or a message while an answer is made (VT5, 27 December 2026) ----------
# Streamlit stops a page at its next drawing when the person presses something. On the online copy the next run begins at once,
# beside the old one (runner.fastReruns): "stop". Without that setting it begins when the old one ends: "rerun".
import threading  # noqa: E402
import time  # noqa: E402

import chat_store  # noqa: E402
from streamlit.runtime.scriptrunner import RerunData, get_script_run_ctx  # noqa: E402


def whole(contents) -> bool:
    """Gemini's own rule: every call has its results in the next turn. It answers anything else with an error (400)."""
    for n, content in enumerate(contents):
        calls = sum(1 for p in content.parts or [] if p.function_call)
        results = sum(1 for p in (contents[n + 1].parts or []) if p.function_response) if n + 1 < len(contents) else 0
        if calls and calls != results:
            return False
    return True


class Strict(Scripted):
    """Refuses a memory that is not whole, as the real Gemini does, and can press something while it answers."""
    press_at = None   # (the number of the call, what to do)

    def generate_content(self, model, contents, config):
        if not whole(contents):
            raise errors.ClientError(400, {"error": {"code": 400, "status": "INVALID_ARGUMENT", "message": "a call without its result"}})
        if self.press_at and self.press_at[0] == self.calls + 1:
            self.press_at[1]()
        return super().generate_content(model, contents, config)


def a_press(kind: str):
    """What Streamlit gets when the person presses something while the page runs."""
    requests = get_script_run_ctx().script_requests
    return requests.request_stop() if kind == "stop" else requests.request_rerun(RerunData())


def kept(at) -> dict:
    last = at.session_state["messages"][-1]
    return {key: last.get(key) for key in ("role", "text", "steps", "pending", "events", "check")}


def kinds(at) -> list:
    return [(c.role, ["call" if p.function_call else "result" if p.function_response else "text" for p in c.parts])
            for c in at.session_state["history"]]


class pressed_at_drawing:
    """Something is pressed right before drawing number n of a turn. count: how many drawings there were."""
    def __init__(self, n: int, kind: str):
        self.n, self.kind, self.count, self.real = n, kind, 0, live_steps.Page.draw

    def __enter__(self):
        def draw(page, what, *args, **kwargs):
            self.count += 1
            if self.count == self.n:
                a_press(self.kind)
            return self.real(page, what, *args, **kwargs)
        live_steps.Page.draw = draw
        return self

    def __exit__(self, *error):
        live_steps.Page.draw = self.real


VISITS = ("Show me my site visits.", lambda: (called("site_visit_list"), said("Here are your site visits.")))

with group("E. An answer is finished, at whichever drawing something is pressed"):
    def a_turn(n: int, kind: str):
        reset()
        at = app(ZAINAB)
        at.session_state["test_client"] = Strict()
        with pressed_at_drawing(n, kind) as press:
            send(at, VISITS[0], *VISITS[1]())
        if n and kind == "stop":
            at.run()   # the run that the press started
        return at, press.count

    at, drawings_of_a_turn = a_turn(0, "stop")
    right, memory = kept(at), kinds(at)
    yes("a turn that nobody disturbs: the reply, its four steps, a whole memory",
        right["text"].startswith("Here are your site visits.") and len(right["steps"]) == 4 and whole(at.session_state["history"]) and drawings_of_a_turn > 8,
        (right, drawings_of_a_turn))
    wrong = []
    for kind, places in (("stop", range(1, drawings_of_a_turn + 1)), ("rerun", (1, drawings_of_a_turn // 2, drawings_of_a_turn))):
        for n in places:
            at, _ = a_turn(n, kind)
            shown = [m.value for m in at.chat_message[-1].markdown] if at.chat_message else []
            saved = chat_store.load(at.session_state["chat_id"], ZAINAB.id)[0] or {}
            if (kept(at), kinds(at)) != (right, memory) or "Here are your site visits." not in " ".join(shown) or len(saved.get("messages", [])) != 2 or at.exception:
                wrong.append((kind, n, kept(at)["text"], kinds(at), shown, [e.value for e in at.exception]))
    yes(f"pressed at each of the {drawings_of_a_turn} drawings, and in both ways Streamlit can restart a page: the same answer, the same steps, "
        "the same memory, on the screen and in the saved chat", not wrong, wrong[:2])
    at.session_state["test_client"].queue = [said("Hello.")]
    at.chat_input[0].set_value("Hello").run()
    yes("and the next message is answered", kept(at)["text"] == "Hello." and whole(at.session_state["history"]), kept(at))

with group("E. Pressed while Gemini thinks, and while a Yes is saved"):
    for number, when in ((1, "the first call"), (2, "the call that writes the reply")):
        reset()
        at = app(ZAINAB)
        gemini = at.session_state["test_client"] = Strict()
        gemini.press_at = (number, lambda: a_press("stop"))
        send(at, VISITS[0], *VISITS[1]())
        at.run()
        yes(f"during {when}: the question has its answer", (kept(at)["text"], kinds(at)) == (right["text"], memory), (kept(at)["text"], kinds(at)))
    reset()
    at = app(ALI)
    gemini = at.session_state["test_client"] = Strict()
    send(at, "Book Areeba Ahmad on 2 December at 10 AM.", called("consultation_book", **booking), said("Shall I go ahead?"))
    had = len(tools.read_rows("consultations.csv"))
    first_key = next(b.key for b in at.button if b.label == "Yes, go ahead")
    gemini.press_at = (gemini.calls + 1, lambda: a_press("stop"))
    press_yes(at, called("consultation_book", **booking), said("Your request was sent."))
    at.run()
    yes("a Yes: saved once, and the person is told", len(tools.read_rows("consultations.csv")) == had + 1 and kept(at)["text"].startswith("Your request was sent.")
        and not kept(at)["pending"], (len(tools.read_rows("consultations.csv")) - had, kept(at)))
    send(at, "Book Salman Ahmed on 8 December at 3 PM.", called("consultation_book", architect="Salman Ahmed", date="2026-12-08", time="3:00 PM"),
         said("Shall I send it?"))
    next_key = next(b.key for b in at.button if b.label == "Yes, go ahead")
    yes("the next card has a Yes button of its own, so a second press on the old one is no Yes to it", first_key and next_key and first_key != next_key,
        (first_key, next_key))

with group("E. The next run of the page waits for an answer that is being made"):
    reset()
    at = app(ALI)
    over = threading.Event()
    at.session_state["turn"] = over

    def finish():
        time.sleep(1.5)
        at.session_state["messages"].append({"role": "assistant", "text": "The answer of the other run.", "events": [], "notes": [], "language": "english"})
        over.set()
    other = threading.Thread(target=finish)
    began = time.monotonic()
    other.start()
    at.run()
    yes("it waits, and then it shows the answer", time.monotonic() - began >= 1.4 and any("The answer of the other run." in m.value for m in at.markdown),
        (time.monotonic() - began, [m.value for m in at.markdown][-3:]))
    other.join()
    began = time.monotonic()
    at.run()
    yes("an answer that is there makes nobody wait", time.monotonic() - began < 1.4, time.monotonic() - began)
    page = (HERE / "app.py").read_text(encoding="utf-8")
    turn = page[page.index("    ss.turn = over\n") + len("    ss.turn = over\n"):page.index("        over.set()\n")]
    loose = [line for line in turn.splitlines() if re.search(r"\bss\b|session_state|persist\(", line) or (re.search(r"\bst\.", line) and "page.draw(" not in line)]
    yes("inside a turn the page looks into no session and draws nothing past live_steps.Page: at both Streamlit could stop it", "one_turn.answer(" in turn and not loose, loose)

with group("E. The message box while an answer is made"):
    reset()
    at = app(ALI)
    boxes, real_enqueue = [], ScriptRunContext.enqueue

    def enqueue(self, message):
        if message.HasField("delta") and message.delta.WhichOneof("type") == "new_element" and message.delta.new_element.WhichOneof("type") == "chat_input":
            box = message.delta.new_element.chat_input
            boxes.append((box.disabled, type(box).SubmitMode.Name(box.submit_mode)))
        return real_enqueue(self, message)
    ScriptRunContext.enqueue = enqueue
    try:
        at.session_state["test_client"].queue = [said("Which city?")]
        next(b for b in at.button if (b.key or "").startswith("example")).click().run()   # a start card: the message comes from a button
        by_button, boxes = boxes, []
        send(at, "Islamabad", said("Here they are."))
    finally:
        ScriptRunContext.enqueue = real_enqueue
    yes("after a button it takes no message until the answer is there", [box[0] for box in by_button] == [False, True, False], by_button)
    yes("after a typed message the browser closes it by itself, and opens it with the answer", boxes and all(box[1].endswith("DISABLE") for box in boxes)
        and not boxes[-1][0], boxes)

with group("E. The message box is one and the same box, so nothing sent or typed is lost (VT9)"):
    reset()
    at = app(ALI)
    boxes, real_enqueue = [], ScriptRunContext.enqueue

    def enqueue(self, message):
        if message.HasField("delta") and message.delta.WhichOneof("type") == "new_element" and message.delta.new_element.WhichOneof("type") == "chat_input":
            box = message.delta.new_element.chat_input
            boxes.append((box.id, box.disabled))
        return real_enqueue(self, message)
    ScriptRunContext.enqueue = enqueue
    try:
        at.run()
        send(at, "Hello, I need an architect", said("Which city?"))   # the first message of a chat moves the box from under the start cards into the chat
        first, boxes = boxes, []
        send(at, "Islamabad", said("Here they are."))
        at.segmented_control(key="page_language_side").set_value("urdu_script").run()
        later = boxes
    finally:
        ScriptRunContext.enqueue = real_enqueue
    yes("the first message: the box is closed until it stands in the chat with the answer", [box[1] for box in first[1:]] == [False, True, False], first)
    yes("it has the same name under the start cards, in the chat and in another language", len({box[0] for box in [*first, *later]}) == 1 and len(later) >= 3,
        {box[0] for box in [*first, *later]})
    yes("both messages are there, each with its answer", [m["text"] for m in at.session_state["messages"]] == ["Hello, I need an architect", "Which city?", "Islamabad",
        "Here they are."], [m["text"] for m in at.session_state["messages"]])

with group("E. Whatever ends a turn in the middle, no half turn stays in Gemini's memory"):
    import one_turn
    from types import SimpleNamespace
    reset()

    class Ends(live_steps.Nowhere):
        """The steps of a door that is closed in the middle of a turn."""
        def tool(self, label):
            raise KeyboardInterrupt
    chat = SimpleNamespace(history=[], messages=[], chat_id="c" * 32, limit_key="d" * 32)
    with accounts.acting(ZAINAB):
        for text, steps in (("Hello", live_steps.Nowhere()), (VISITS[0], Ends())):
            taken = one_turn.take(chat, text, None)
            with contextlib.suppress(KeyboardInterrupt):
                one_turn.answer(chat, text, taken, client=lambda: Strict(*(VISITS[1]() if text == VISITS[0] else (said("Hello."),))),
                                show_steps=lambda events: steps)
    yes("the memory is as it was before the message", [c.role for c in chat.history] == ["user", "model"] and whole(chat.history), chat.history)

print(f"\nRESULT: {passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
