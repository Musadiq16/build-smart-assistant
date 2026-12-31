# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Build Smart AI Assistant: offline test of the Streamlit screen (app.py). No key, no Gemini.

    uv run screen_test.py

It opens app.py with Streamlit's own test tool (no browser) and a pretend Gemini that gives
fixed answers, on a fresh copy of demo_data. It checks the 5 UX rules for versions 1 to 3:
examples, "What I did", the OK card for every writing tool, the Yes and No buttons, a kind
message when Gemini is busy, Urdu shown right to left, goodbye, and the reset button.
Version 4: the 👍 and 👎 buttons, the reason box, and the lessons they save (in a temporary
learning folder, so your real lessons never change).
Version 5: the architect side (accept a hire request, send an agreement, approve a visit, write
the report), the demo date, and the new report in the homeowner's chat. Its PDFs go to a
temporary copy of agreements/ and reports/, never your real folders.
Version 6: a message with a key never reaches Gemini and is not shown again, "What I did" shows
the schema check, a bug gets its own plain message and error id, and the side panel shows the
schema rules and the error path.
Version 8: a rules question is answered from the rulebook, its sections and sources show under the
answer, and the side panel tries a rulebook search.
It uses no Gemini requests, so it never touches your daily limit.
For the same screen with the real Gemini, run app_check.py.
"""
import contextlib
import csv
import os
import re
import secrets
import shutil
import sys
import time
import types as types_module
from datetime import date
from pathlib import Path

REAL_SLEEP = time.sleep   # phase 5, part 2b: the real one, before any test patch

import check_setup

HERE = Path(__file__).parent
WORK = check_setup.temp_folder()
shutil.copytree(HERE / "demo_data", WORK / "data")
os.environ["BUILD_SMART_DATA"] = str(WORK / "data")
# L5: the demo PDFs are made in the copy when a fresh clone has none
check_setup.copy_pdfs(WORK / "files", ignore=None)   # version 5: new PDFs go to a copy, never the real folders
os.environ["BUILD_SMART_FILES"] = str(WORK / "files")
os.environ["BUILD_SMART_PORTFOLIOS"] = str(WORK / "portfolios")   # none there: never the large PDFs of this computer
os.environ["BUILD_SMART_TODAY"] = "2026-11-25"
os.environ["BUILD_SMART_LEARNING"] = str(WORK / "learning")  # never your real learning folder
# Version 7: emails stay in a temporary outbox, never sent, and links use a test key.
os.environ["BUILD_SMART_OUTBOX"] = str(WORK / "outbox")
os.environ["BUILD_SMART_EMAIL"] = "outbox"
os.environ["BUILD_SMART_LOGS"] = str(WORK / "logs")   # phase 8a guards: the guard log is a copy too
# Phase 8a guards: the burst limit is off in this script (the pretend Gemini answers in milliseconds, so many
# messages of one chat would trip it); the burst check below turns it on for itself.
os.environ["BUILD_SMART_TEST_NO_BURST"] = "1"
os.environ["APPROVAL_SECRET"] = "test-key-for-the-screen-test"
os.environ["BUILD_SMART_EMBEDDINGS"] = "off"   # version 8: the rulebook search uses keywords only here
SCREEN_PASSWORD = secrets.token_hex(8)   # phase 4: an admin password made when this test runs
os.environ["ADMIN_USERNAME"] = "admin"      # phase 9b: the admin login is a user name and a hash (ADMIN_PASSWORD is retired)
# An empty key, not a missing one: then load_dotenv() in agent.py does not read the real key
# from .env (a real run on Windows did), and this test never uses Gemini.
os.environ["GEMINI_API_KEY"] = ""
os.environ["SLACK_BOT_TOKEN"] = os.environ["SLACK_APP_TOKEN"] = ""   # the same for Slack: with its tokens in .env the Account menu has one entry more
# Phase 8a: the limits on Gemini use stay out of the way of the other checks; the limit checks set their own.
for limit_name in ("BUILD_SMART_MESSAGES_PER_HOUR", "BUILD_SMART_GEMINI_CALLS_PER_DAY",
                   "BUILD_SMART_CALLS_PER_MESSAGE", "BUILD_SMART_TOKENS_PER_MESSAGE",
                   "BUILD_SMART_SEARCHES_PER_DAY", "BUILD_SMART_GEMINI_CALLS_PER_ACCOUNT_PER_DAY"):   # phase 6: the rulebook searches have their own limit
    os.environ[limit_name] = "1000000"

from google.genai import types  # noqa: E402
from streamlit.testing.v1 import AppTest  # noqa: E402

check_setup.use_test_accounts(WORK / "data")   # phase 9b: made-up test passwords for the demo accounts, in the copy only
check_setup.server_in_this_process()
check_setup.legacy_names(follow=True)   # phase 9b: a pretend Gemini that names a person signs that person in (test helper)
import accounts  # noqa: E402
os.environ["ADMIN_PASSWORD_HASH"] = accounts.hash_password(SCREEN_PASSWORD)
import activity as activity_module  # noqa: E402  (phase 6: the Overview's latest rows)
import agent  # noqa: E402
import learning  # noqa: E402
import tools  # noqa: E402  (phase 7a-2: the steps and their actions)

passed = failed = 0


def check(title, good, info=""):
    global passed, failed
    passed += bool(good)
    failed += not good
    print(("PASS " if good else "FAIL ") + title + ("" if good else f"\n     got: {str(info)[:300]}"))


def as_tool(name, args):
    """Phase 7a-2: (tool, inputs) as Gemini sends a step ("consultation_book"): the tool and its action."""
    steps = {tools.step_name(t, a): (t, a) for t, actions in tools.ACTIONS.items() for a in actions}
    tool, action = steps.get(name, (name, ""))
    return tool, dict(args, action=action) if action else dict(args)


def call(name, **args):
    """A pretend Gemini answer that calls a tool."""
    name, args = as_tool(name, args)
    return types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(
        role="model", parts=[types.Part(function_call=types.FunctionCall(name=name, args=args))]))])


def say(text):
    """A pretend Gemini answer in words."""
    return types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(
        role="model", parts=[types.Part(text=text)]))])


def with_usage(response, prompt_tokens, output_tokens):
    """Phase 8a: a pretend answer with its token counts, like the real one."""
    response.usage_metadata = types.GenerateContentResponseUsageMetadata(
        prompt_token_count=prompt_tokens, candidates_token_count=output_tokens,
        total_token_count=prompt_tokens + output_tokens)
    return response


class PretendGemini:
    """Gives the answers in .queue, in order. With nothing left, it acts busy (503)."""
    def __init__(self):
        self.queue = []
        self.modes = []   # phase 7a-4: each call's tool mode (NONE: no tool may be called)

    @property
    def models(self):
        return self

    def generate_content(self, model, contents, config):
        calling = getattr(getattr(config, "tool_config", None), "function_calling_config", None)
        self.modes.append(getattr(calling, "mode", None))
        if not self.queue:
            raise RuntimeError("503 UNAVAILABLE: pretend Gemini is busy")
        answer = self.queue.pop(0)
        if isinstance(answer, Exception):  # version 6: a pretend bug
            raise answer
        return answer


def rows(file):
    return list(csv.DictReader(open(WORK / "data" / file, encoding="utf-8")))


def card(at, raw=False):
    """UI part 1: the decision card's rows, label to value ({} when there is no card)."""
    return dict(check_setup.card_on(at, raw).get("rows", []))


def all_markdown(at):
    return " ".join(m.value for m in at.markdown)


LRI, PDI = "\u2066", "\u2069"   # phase 9c: the direction marks around an English part of an Urdu line
HOME, ARCHITECT, ADMIN = "🏠 Homeowner chat", "📐 Architect side (demo)", "🛠️ Admin panel"


def tab(at, label):
    """Phase 4: one tab of the admin panel (its elements can be searched like the page)."""
    return next(t for t in at.tabs if t.label == label)


def frames(at, tab_label=None):
    """The text of every table on the page, or of the tables in one admin tab."""
    where = tab(at, tab_label) if tab_label else at
    return " ".join(d.value.to_string() for d in where.dataframe)


# phase 6: one style everywhere (since the UI task of 22 Dec 2026 with Streamlit's Material icons)
ALERT_ICONS = {"success": ":material/check_circle:", "info": ":material/info:", "warning": ":material/warning:",
               "error": ":material/error:"}


def alerts_ok(at):
    """Phase 6: every success, info, warning and error message on the page has its kind's one icon."""
    wrong = [(kind, a.proto.icon, a.value[:60]) for kind, icon in ALERT_ICONS.items()
             for a in getattr(at, kind) if a.proto.icon != icon]
    return not wrong, wrong


def icon_buttons_ok(at):
    """Phase 6: a button with no words in its label (only an icon, like the thumbs) has help text."""
    import re
    words = lambda label: re.sub(r":material/\w+:", "", label)   # noqa: E731  (the name of an icon is not a word)
    bare = [b.label for b in at.button if not re.search(r"[A-Za-z؀-ۿ]", words(b.label)) and not b.proto.help]
    return not bare, bare


def homeowner_text(at):
    """Phase 6: everything a homeowner can read on the chat screen (not the side panel)."""
    return " ".join(str(e.value) for e in [*at.main.markdown, *at.main.caption, *at.main.info, *at.main.warning,
                                           *at.main.error, *at.main.success]) + " ".join(e.label for e in at.main.expander)


@contextlib.contextmanager
def recorded_status(seen: list):
    """Phase 9c: every label and line of the status box in one run, in order (the box itself is gone after the
    app's rerun). Only this module's view of st.status is wrapped, and only for this run; it is put back after."""
    import streamlit
    real_status = streamlit.status

    def status(label, *args, **kwargs):
        seen.append(label)
        box = real_status(label, *args, **kwargs)
        real_update, real_write = box.update, box.write

        def update(**changes):
            if "label" in changes:
                seen.append(changes["label"])
            return real_update(**changes)

        def write(*parts, **options):
            seen.append(" ".join(str(p) for p in parts))
            return real_write(*parts, **options)
        box.update, box.write = update, write
        return box
    streamlit.status = status
    try:
        yield seen
    finally:
        streamlit.status = real_status


def log_rows():
    """Phase 4: the activity log of the test copy."""
    path = WORK / "data" / "activity_log.csv"
    return list(csv.DictReader(open(path, encoding="utf-8"))) if path.exists() else []


def architect_login_name(name):
    row = next(r for r in accounts._read(accounts.ARCHITECTS) if r["architect"].lower() == name.lower())
    return row["login_name"], row["architect_id"]


def log_in_architect(session, name):
    """Phase 9b: the architect side has no dropdown: the architect logs in with their own login (the real form)."""
    if any(b.key == "logout_architect" for b in session.sidebar.button):
        session.sidebar.button(key="logout_architect").click().run()
    login_name, architect_id = architect_login_name(name)
    session.text_input(key="login_who_architect").input(login_name)
    session.text_input(key="login_pw_architect").input(check_setup.test_password(architect_id))
    session.button(key="FormSubmitter:login_form_architect-Log in").click().run()


def open_screen(session, mode, architect="Misbahud Din"):
    """Switch screens; a team screen without a login asks for it (the real form): the admin's, or this architect's."""
    session.sidebar.radio(key="mode").set_value(mode).run()
    if any(t.key == "login_pw_admin" for t in session.text_input):
        session.text_input(key="login_who_admin").input("admin")
        session.text_input(key="login_pw_admin").input(SCREEN_PASSWORD)
        session.button(key="FormSubmitter:login_form_admin-Log in").click().run()
    if any(t.key == "login_pw_architect" for t in session.text_input):
        log_in_architect(session, architect)


_from_file = AppTest.from_file


def from_file(*args, **kwargs):
    """Every browser session of this test starts logged in as the homeowner Zara Khan (made on the spot); the architect side
    and the admin panel start locked, as in the real app."""
    check_setup.LEGACY["who"] = None
    session = _from_file(*args, **kwargs)
    zara = check_setup.legacy_identity("Zara Khan")
    session.session_state["logins"] = check_setup.slots(zara)
    return session


AppTest.from_file = staticmethod(from_file)


TIMEOUT = 300  # seconds for one screen run: the first one on Windows can take more than a minute

# Phase 7a-3: the five cards, one per tool (the card's key is the tool's name, never shown): the name in English,
# Roman Urdu and Urdu, the examples, and one phrase of each language's tooltip.
RLI = "⁧"   # right-to-left isolate: around the Urdu paragraph of a tooltip
CARDS_7A3 = {
    "find_architects": (("Find an architect", "Architect dhoondein", "آرکیٹیکٹ تلاش کریں"),
                        ["Find an architect", "Who is free?", "See a portfolio"],
                        ("fee estimate", "andaze ke saath", "فیس کے اندازے کے")),
    "consultation": (("Consultations", "Consultations", "مشاورتیں"), ["Book a consultation", "My consultations"],
                     ("up to 30 days ahead", "30 din aage tak", "30 دن آگے تک")),
    "hiring": (("Hiring and agreement", "Hiring aur agreement", "ہائرنگ اور معاہدہ"),
               ["Hire an architect", "My agreement"], ("meeting took place", "meeting ho chuki ho", "ملاقات ہو چکی ہو")),
    "site_visit": (("Site visits and drawings", "Site visits aur drawings", "سائٹ وزٹ اور ڈرائنگز"), ["Ask for a site visit", "Site visit report", "My drawings"],
                   ("active project", "Active project", "جاری پراجیکٹ")),
    "rules_and_fees": (("Rules and fees", "Rules aur fees", "قواعد اور فیس"), ["How hiring works", "Rules and fees"],
                       ("phone numbers and emails are never shared", "kabhi share nahi", "کبھی شیئر نہیں")),
}
# What each example button sends on the demo day (Wednesday 25 November 2026).
QUESTIONS_7A3 = {
    "Find an architect": "I want to find an architect.",
    "Who is free?": "Who is free at 10 AM on 26 November?",
    "See a portfolio": "I want to see an architect's portfolio.",
    "Book a consultation": "I want to book a consultation.",
    "My consultations": "I want to see my consultations.",
    "Hire an architect": "I want to hire an architect.",
    "My agreement": "I want to see my agreement.",
    "Ask for a site visit": "I want a site visit.",   # 30 December 2026
    "Site visit report": "I want to see my site visit report.",
    "My drawings": "I want to see my drawings.",
    "How hiring works": "When can I hire an architect, and when does the agreement come?",   # in English like its button (29 December 2026)
    "Rules and fees": "Is a site visit free? And can you give me the architect's phone number?",
}
# Phase 7a-4: the buttons that only start a task.
START_BUTTONS = [label for label, text in QUESTIONS_7A3.items() if text.startswith("I want")]


def nodes(node):
    """Every element under a node of the screen, containers included."""
    yield node
    for child in getattr(node, "children", {}).values():
        yield from nodes(child)


def send_report(at, name: str, vid: str):
    """The press on Send in the window. AppTest runs the whole page for a press, and a window belongs only to the run that opened it, so what its
    button does (visit_report_ui.check) is done here: the draft that was looked at is sent in the next run of the page."""
    import accounts
    import check_setup
    import report_drafts
    import visit_report_ui
    with accounts.acting(check_setup.as_architect(name)):
        at.session_state[visit_report_ui.SEND] = report_drafts.of(vid)
    return at.run()


def start_cards(at) -> dict:
    """Phase 7a-3: {card key: the elements of its container}, in the order they are shown."""
    found = {}
    for node in nodes(at.main):
        block_id = getattr(getattr(node, "proto", None), "id", "") or ""
        if type(node).__name__ == "Block" and "-start_card_" in block_id:
            found[block_id.split("-start_card_")[1]] = list(nodes(node))
    return found


def of_kind(elements, kind):
    return [e for e in elements if type(e).__name__ == kind]


def card_help(elements) -> str:
    """The tooltip on the card's name."""
    return next((m.proto.help for m in of_kind(elements, "Markdown") if m.proto.help), "")


def example_button(at, label):
    return next(b for b in at.button if b.label == label and b.key and b.key.startswith("example"))


def several(*steps):
    """One pretend Gemini answer that calls several tools."""
    parts = [types.Part(function_call=types.FunctionCall(name=n, args=a)) for n, a in (as_tool(*s) for s in steps)]
    return types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(role="model",
                                                                                          parts=parts))])


def screen_words(at) -> str:
    """Everything on the screen: texts, button and expander labels, tooltips, titles and the message box."""
    out = []
    for e in [*nodes(at.main), *nodes(at.sidebar)]:
        if type(e).__name__ in ("Block", "SpecialBlock"):
            out.append(str(getattr(e, "label", "") or ""))
            continue
        for part in ("value", "label", "help", "placeholder", "options"):
            out.append(str(getattr(e, part, "") or ""))
        out.append(str(getattr(getattr(e, "proto", None), "help", "") or ""))
    return " ".join(out)


def phase_7a3(gemini):
    """Phase 7a-3: five cards on the start screen. The test copy's data and lessons are put back afterwards."""
    folders = [WORK / "data", WORK / "learning"]
    for folder in folders:
        if folder.exists():
            shutil.copytree(folder, WORK / f"{folder.name}_before_7a3")

    def screen():
        session = AppTest.from_file(str(HERE / "app.py"), default_timeout=TIMEOUT)
        session.session_state["test_client"] = gemini
        session.run()
        return session

    def try_check(title, fn):
        try:
            good, info = fn()
        except Exception as e:  # noqa: BLE001  (a missing card or button is a FAIL, never a stopped run)
            good, info = False, f"{type(e).__name__}: {e}"
        check(f"Phase 7a-3: {title}", good, info)

    start = screen()
    cards = start_cards(start)
    shown = [b.label for b in start.button if b.key and b.key.startswith("example")]
    try_check("exactly 5 cards, one per tool, in this order, with 12 example buttons",
              lambda: (list(cards) == list(CARDS_7A3) and len(shown) == 12, (list(cards), shown)))
    # 29 December 2026: one language at a time. Without a choice the names are in English; the switch puts the whole page in Urdu (test_language.py)
    try_check("each card shows its name in the language of the page, one line, and only its own example buttons",
              lambda: (all(f"**{names[0]}**" in [m.value for m in of_kind(cards[key], "Markdown")]
                           and names[2] not in " ".join(m.value for m in of_kind(cards[key], "Markdown"))
                           and len(of_kind(cards[key], "Caption")) == 1
                           and [b.label for b in of_kind(cards[key], "Button") if (b.key or "").startswith("example")] == labels
                           for key, (names, labels, _) in CARDS_7A3.items()),
                       {k: [b.label for b in of_kind(v, "Button")] for k, v in cards.items()}))

    def tooltips():
        bad = {}
        for key, (names, _, phrases) in CARDS_7A3.items():
            tip = card_help(cards[key])
            plain = tip.replace(LRI, "").replace(PDI, "").replace(RLI, "")
            missing = [w for w in (*names, *phrases) if w not in plain]
            if missing or RLI not in tip or "—" in tip:
                bad[key] = missing or tip[:200]
        return not bad, bad
    try_check("every card has a tooltip with its name and text in English, Roman Urdu and Urdu (the Urdu right to "
              "left)", tooltips)

    def no_names():
        words = screen_words(start).lower()
        steps = [n for n in [*tools.STEPS, *tools.ACTIONS] if "_" in n and n.lower() in words]
        named = [t for t in (*shown, *[names[0] for names, _, _ in CARDS_7A3.values()])
                 if t.lower().replace(" ", "_") in {*tools.STEPS, *tools.ACTIONS} - {"rules_and_fees"}]
        return len(cards) == 5 and not steps and not named, (len(cards), steps, named)
    try_check("no tool or step name on the start screen (texts, buttons, tooltips, side panel)", no_names)

    def sends():
        wrong = {}
        session = screen()
        for label, question in QUESTIONS_7A3.items():
            gemini.queue = [say("Theek hai.") for _ in range(4)]
            example_button(session, label).click().run()
            sent = session.session_state["messages"][0]["text"] if session.session_state["messages"] else ""
            if sent != question or session.exception:
                wrong[label] = sent
            next(b for b in session.sidebar.button if b.label == "New chat").click().run()
        gemini.queue = []
        return not wrong, wrong
    try_check("each of the 12 example buttons sends its question", sends)

    # UI part 1: "What I did" under an answer says each step from its result, in the three languages.
    steps = [("find_architects_search", {"city": "Peshawar"}), ("consultation_list", {"homeowner_name": "Ali Khan"}),
             ("hiring_list", {"homeowner_name": "Ali Khan"}), ("site_visit_list", {"homeowner_name": "Ali Khan"}),
             ("rules_and_fees", {"question": "When does hiring open?"})]
    asked = ["I am Ali Khan. Show architects in Peshawar, my consultations, hire requests, site visits and the rules.",
             "Main Ali Khan hoon. Peshawar ke architect, meri consultations, hire requests, site visits aur rules "
             "dikhayein.",
             "میرا نام Ali Khan ہے۔ پشاور کے آرکیٹیکٹ، میری مشاورتیں، ہائر کی درخواستیں، سائٹ وزٹ اور قواعد دکھائیں"]
    words_of = [("architects in Peshawar", "consultation", "hire request", "site visit", "rulebook"),
                ("architect", "consultation", "hire request", "site visit", "Rulebook"),
                ("آرکیٹیکٹ", "مشاورت", "ہائر", "سائٹ وزٹ", "رول بک")]
    for number, language in enumerate(("English", "Roman Urdu", "Urdu")):
        def matching(number=number):
            session = screen()
            gemini.queue = [several(*steps), say("Theek hai."), say("Theek hai."), say("Theek hai.")]
            session.chat_input[0].set_value(asked[number]).run()
            lines = [re.sub("[\u2066-\u2069]", "", m.value).replace("\\", "") for e in session.expander
                     if e.label.startswith(("What I did", "Maine kya kiya", "میں نے کیا کیا")) for m in e.markdown]
            missing = [word for word in words_of[number] if not any(word in line for line in lines)]
            named = [line for line in lines if re.search(r"[a-z]+_[a-z]+", re.sub(r":material/\w+:", "", line))]
            gemini.queue = []
            return (not missing and not named and len(lines) == 8 and not session.exception,
                    (missing, named, lines))
        try_check(f"in a {language} chat 'What I did' says all five steps from their results, plus the reading, Gemini and the reply",
                  matching)

    def refused():
        session = screen()
        gemini.queue = [call("rules_and_fees"), say("What would you like to know?")]
        session.chat_input[0].set_value("I have a question.").run()
        text = homeowner_text(session)
        return ":material/lock:] Rulebook not searched" in text and "A step" not in text, text[-600:]
    try_check("a refused rulebook call says 'Rulebook not searched' with a lock, not 'A step'", refused)

    for folder in folders:
        shutil.rmtree(folder, ignore_errors=True)
        if (WORK / f"{folder.name}_before_7a3").exists():
            (WORK / f"{folder.name}_before_7a3").rename(folder)


def phase_7a4(gemini):
    """
    Phase 7a-4: the buttons that only start a task (tools off), the message box hint names the next weekday, and a
    portfolio answer has a summary PDF to download. The test copy's data and lessons are put back afterwards.
    """
    folders = [WORK / "data", WORK / "learning"]
    for folder in folders:
        if folder.exists():
            shutil.copytree(folder, WORK / f"{folder.name}_before_7a4")

    def screen():
        session = AppTest.from_file(str(HERE / "app.py"), default_timeout=TIMEOUT)
        session.session_state["test_client"] = gemini
        session.run()
        return session

    def try_check(title, fn):
        try:
            good, info = fn()
        except Exception as e:  # noqa: BLE001
            good, info = False, f"{type(e).__name__}: {e}"
        check(f"Phase 7a-4: {title}", good, info)

    def data():
        return {p.name: p.read_bytes() for p in (WORK / "data").glob("*.csv") if p.name != "activity_log.csv"}

    # Phase 9c (P32): "My agreement", "Site visit report" and "My drawings" show the records at once; the other five ask first.
    # 29 December 2026: "My consultations" too.
    LOOK_UPS = {"My consultations": "consultation_list", "My agreement": "hiring_show_agreement", "Site visit report": "site_visit_list",
                "My drawings": "site_visit_drawings"}

    def starts():
        wrong = {}
        for label in [b for b in START_BUTTONS if b not in LOOK_UPS]:
            session = screen()
            gemini.queue, gemini.modes = [say("Which city?")], []
            before = data()
            example_button(session, label).click().run()
            messages = session.session_state["messages"]
            did = [m.value for e in session.expander if "What I did" in e.label for m in e.markdown]
            seen = (messages[0]["text"] if messages else "",
                    [line for line in did if not any(own in line for own in ("Read your message", "Called Gemini", "Wrote the reply"))],
                    len(did), gemini.modes, data() == before)
            if seen != (QUESTIONS_7A3[label], [], 3, [types.FunctionCallingConfigMode.NONE], True) or session.exception:
                wrong[label] = seen
        gemini.queue = []
        return not wrong, wrong
    try_check("each of the five task buttons sends only its short request, with the tools off: no tool step (only the "
              "reading, Gemini and the reply), no record shown or saved", starts)

    def looks():
        wrong = {}
        for label, step in LOOK_UPS.items():
            session = screen()
            gemini.queue, gemini.modes = [call(step), say("Here it is.")], []
            example_button(session, label).click().run()
            messages = session.session_state["messages"]
            seen = (messages[0]["text"] if messages else "", gemini.modes[:1],
                    bool([e for e in session.expander if "What I did" in e.label]))
            if seen != (QUESTIONS_7A3[label], [types.FunctionCallingConfigMode.ANY], True) or session.exception:
                wrong[label] = seen
        gemini.queue = []
        return not wrong, wrong
    try_check("phase 9c (P32): 'My consultations', 'My agreement', 'Site visit report' and 'My drawings' look the records up at once", looks)

    def hint():
        text = screen().chat_input[0].placeholder
        return text == "Type your message", text
    try_check("the hint in the message box is so short that the box has one line on a phone (29 December 2026)", hint)

    def files():
        return sorted(str(p) for p in (WORK / "files").rglob("*") if p.is_file())

    def downloads():
        import portfolio_store
        made, real = [], portfolio_store.summary_pdf

        def kept(architect_id):
            made.append(real(architect_id))
            return made[-1]
        portfolio_store.summary_pdf = kept
        try:
            found, before = {}, files()
            for language, asked, answer in (
                    ("english", "Show me Ahmed Mehmood's portfolio", "Here is Ahmed Mehmood's portfolio."),
                    ("roman_urdu", "Ahmed Mehmood ka portfolio dikhayein", "Yeh Ahmed Mehmood ka kaam hai."),
                    ("urdu_script", "احمد محمود کا پورٹ فولیو دکھائیں", "یہ Ahmed Mehmood کا کام ہے۔")):
                session = screen()
                gemini.queue = [call("find_architects_portfolio", architect="Ahmed Mehmood"), say(answer)]
                session.chat_input[0].set_value(asked).run()
                found[language] = [b.label for b in session.button if (b.key or "").startswith("pf_open_")] \
                    + [f"{b.proto.icon} {b.label}" for b in session.get("download_button")]
                next(b for b in session.button if (b.key or "").startswith("pf_open_sum_")).click().run()
            session = screen()
            gemini.queue = [call("find_architects_portfolio", architect="Zubair"), say("Which architect?")]
            session.chat_input[0].set_value("Show me Zubair's portfolio").run()
            found["failed"] = [b.label for b in session.get("download_button")]
        finally:
            portfolio_store.summary_pdf = real
        wanted = {"english": ["Open summary", ":material/download: Download"],   # no full PDF in this test: only the summary
                  "roman_urdu": ["Summary kholein", ":material/download: Download"],
                  "urdu_script": ["خلاصہ کھولیں", ":material/download: ڈاؤن لوڈ"], "failed": []}
        good = (found == wanted and len(made) == 3 and all(d.startswith(b"%PDF") for d in made) and files() == before)
        return good, (found, len(made))
    try_check("after a portfolio answer the summary PDF can be opened and downloaded, in the person's language; none after a "
              "failed one; nothing is written to disk", downloads)

    for folder in folders:
        shutil.rmtree(folder, ignore_errors=True)
        if (WORK / f"{folder.name}_before_7a4").exists():
            (WORK / f"{folder.name}_before_7a4").rename(folder)


def phase_8b(gemini):
    """Phase 8b: saved state on the screen. The chat opens again from its link, with its waiting Yes card; a link that cannot
    be opened gives a new chat and a note; New chat and Forget me; the sidebar line; the email approval links; the
    'already saved' line in three languages. Each check was run on the code before this phase first."""
    import chat_store
    import email_approval
    for source in check_setup.demo_csvs():
        shutil.copy(source, WORK / "data" / source.name)
    (WORK / "data" / tools.DEMO_MARK).unlink(missing_ok=True)
    tools.ensure_slot_calendar()
    chat_store.clear_all()

    def screen(chat=None):
        session = AppTest.from_file(str(HERE / "app.py"), default_timeout=TIMEOUT)
        session.session_state["test_client"] = gemini
        if chat:
            session.query_params["chat"] = chat
        session.run()
        return session

    def try_check(title, fn):
        try:
            good, info = fn()
        except Exception as e:  # noqa: BLE001  (a missing button is a FAIL, never a stopped run)
            good, info = False, f"{type(e).__name__}: {e}"
        check(f"Phase 8b: {title}", good, info)

    booking = dict(homeowner_name="Zara Khan", architect="Areeba Ahmad", date="2026-12-02", time="10:00 AM")
    card_words = say("I will book Areeba Ahmad on 2 December at 10:00 AM for Zara Khan. Shall I go ahead?")

    # the link restores the chat and its waiting card
    first = screen()
    chat_id, limit_key = first.session_state["chat_id"], first.session_state["limit_key"]
    try_check("a new visit gets a 32-digit chat id, it is in the page link, and the chat is saved on disk with no card yet",
              lambda: (re.fullmatch(r"[0-9a-f]{32}", chat_id) and first.query_params.get("chat") == chat_id
                       and chat_id not in str(first.session_state["limit_key"]) and limit_key != chat_id, (chat_id, first.query_params)))
    gemini.queue = [call("consultation_book", **booking), card_words]
    first.chat_input[0].set_value("Areeba Ahmad please. My name is Zara Khan.").run()
    before = len(rows("consultations.csv"))
    saved = chat_store.file_of(chat_id)
    try_check("the chat is saved after the turn, in a file named by a hash (not by the link), with the waiting card",
              lambda: (saved.exists() and chat_id not in saved.name and chat_id not in saved.read_text(encoding="utf-8")
                       and "Yes, go ahead" in [b.label for b in first.button], saved.name))
    again = screen(chat_id)
    try_check("the same link opened later (a refresh or a restart) brings back the chat, its limit key and the Yes card",
              lambda: (again.session_state["chat_id"] == chat_id and again.session_state["limit_key"] == limit_key
                       and len(again.session_state["messages"]) == 2 and "Yes, go ahead" in [b.label for b in again.button]
                       and card(again).get("Architect", "").startswith("Areeba Ahmad,") and not again.exception,
                       [b.label for b in again.button]))
    try_check("Phase 9a (P24): the Yes card names the architect's city, 'Areeba Ahmad, Karachi'",
              lambda: (card(again).get("Architect") == "Areeba Ahmad, Karachi", card(again)))
    gemini.queue = [call("consultation_book", **booking), say("Done. Your consultation request was sent to Areeba Ahmad.")]
    next(b for b in again.button if b.label == "Yes, go ahead").click().run()
    try_check("Yes on the restored card saves the booking once, and the buttons are gone",
              lambda: (len(rows("consultations.csv")) == before + 1 and not any(b.label == "Yes, go ahead" for b in again.button),
                       len(rows("consultations.csv")) - before))
    stale = screen(chat_id)
    try_check("the link opened once more after the Yes has no card, and says nothing about a missing chat",
              lambda: (not any(b.label == "Yes, go ahead" for b in stale.button) and not stale.info
                       and not check_setup.cards_on(stale) and len(stale.session_state["messages"]) == 4,
                       ([i.value for i in stale.info], check_setup.cards_on(stale))))

    # a link that cannot be opened: a new chat and a short note, never a crash
    broken_id, old_id, unknown_id = (secrets.token_hex(16) for _ in range(3))
    zara_id = check_setup.legacy_identity("Zara Khan").id
    chat_store.save(broken_id, [], [{"role": "user", "text": "hi"}], limit_key, zara_id)
    chat_store.file_of(broken_id).write_text("{ half a file", encoding="utf-8")
    chat_store.save(old_id, [], [{"role": "user", "text": "hi"}], limit_key, zara_id)
    week = time.time() - 8 * 86400
    os.utime(chat_store.file_of(old_id), (week, week))
    for name, asked in (("an id nobody saved", unknown_id), ("a broken saved file", broken_id),
                        ("a chat older than 7 days", old_id), ("an id that is not 32 hex digits", "../../data/consultations"),
                        ("an id with capital letters", unknown_id.upper())):
        opened = screen(asked)
        try_check(f"{name} in the link opens a new chat with a note, no crash, and never uses that id",
                  lambda: (opened.session_state["chat_id"] != asked and not opened.exception
                           and any("could not be opened" in i.value for i in opened.info)
                           and opened.query_params.get("chat") == opened.session_state["chat_id"]
                           and re.fullmatch(r"[0-9a-f]{32}", opened.session_state["chat_id"]), [i.value for i in opened.info]))
    still_there = chat_store.file_of(chat_id).exists()
    try_check("an unreadable or old link never touches the other saved chats", lambda: (still_there, still_there))

    # New chat: a new id and link; the old chat stays saved; the limit key stays
    mine = screen(chat_id)
    next(b for b in mine.sidebar.button if b.label == "New chat").click().run()
    try_check("New chat gives a new id and link, keeps the old chat saved and keeps the limit key",
              lambda: (mine.session_state["chat_id"] != chat_id and mine.session_state["limit_key"] == limit_key
                       and mine.query_params.get("chat") == mine.session_state["chat_id"]
                       and chat_store.file_of(chat_id).exists() and not mine.session_state["messages"],
                       (mine.session_state["chat_id"], chat_id)))
    refreshed = screen(mine.session_state["chat_id"])
    try_check("a refresh after New chat still has the same limit key (so neither can reset the limits)",
              lambda: (refreshed.session_state["limit_key"] == limit_key, refreshed.session_state["limit_key"]))

    # the sidebar line, in the language the chat uses now (UI task of 22 Dec 2026: one language, not three at once)
    def saved_lines():
        lines = {"english": "Your chat is kept for 7 days. Only you can open it, after you log in.",
                 "roman_urdu": "Aap ki chat 7 din tak", "urdu_script": "آپ کی چیٹ 7 دن تک"}
        found = {}
        for language, typed in (("english", ""), ("roman_urdu", "mujhe architect chahiye aur main kal ka waqt chahta hoon"),
                                ("urdu_script", "مجھے ایک آرکیٹیکٹ چاہیے")):
            session = screen()
            if typed:
                session.session_state["history"] = [types.Content(role="user", parts=[types.Part(text=typed)])]
                session.run()
            side = " ".join(c.value for c in session.sidebar.caption).replace(LRI, "").replace(PDI, "")
            found[language] = [name for name, line in lines.items() if line in side]
        return found == {name: [name] for name in lines}, found
    try_check("the side panel says the link keeps the chat for 7 days and only the signed-in person can open it, in the "
              "language of the chat (English, Roman Urdu or Urdu)", saved_lines)

    # Forget me by the button: a card first, nothing deleted before Yes
    gemini.queue = [say("Hello! I can help you find an architect.")]
    me = screen()
    me.chat_input[0].set_value("Hello, what can you do?").run()
    my_id, my_file = me.session_state["chat_id"], chat_store.file_of(me.session_state["chat_id"])
    next(b for b in me.sidebar.button if b.label == "Delete this chat").click().run()
    try_check("Forget me (button) shows a card first, and nothing is deleted before Yes",
              lambda: ("Yes, forget me" in [b.label for b in me.button] and my_file.exists()
                       and "Nothing is deleted until you say yes" in " ".join(m["text"] for m in me.session_state["messages"]),
                       [b.label for b in me.button]))
    next(b for b in me.button if b.label == "No, keep my chat").click().run()
    try_check("No on the Forget me card keeps the chat and the file",
              lambda: (my_file.exists() and my_id == me.session_state["chat_id"]
                       and "Nothing was deleted" in me.session_state["messages"][-1]["text"], my_file.exists()))
    next(b for b in me.sidebar.button if b.label == "Delete this chat").click().run()
    next(b for b in me.button if b.label == "Yes, forget me").click().run()
    shown = " ".join(str(e.value) for e in me.success)
    try_check("Yes on the Forget me card deletes the chat file, starts a new chat with a new id, and says what stays and why",
              lambda: (not my_file.exists() and me.session_state["chat_id"] != my_id and not me.session_state["messages"]
                       and "Your bookings, requests, agreements and reports stay" in shown and "ask your architect" in shown
                       and "cancel" in shown and not me.exception, shown))
    # by the words, in three languages, with no Gemini request
    for words, buttons in (("forget me", ("Yes, forget me", "No, keep my chat")),
                           ("mujhe bhool jao", ("Haan, mujhe bhool jao", "Nahi, meri chat rakhein")),
                           ("مجھے بھول جاؤ", ("جی ہاں، مجھے بھول جائیں", "نہیں، میری چیٹ رکھیں"))):
        phrase = screen()
        gemini.queue = [say("Hello! I can help you find an architect.")]
        phrase.chat_input[0].set_value("Hello, what can you do?").run()
        phrase_id = phrase.session_state["chat_id"]
        gemini.queue = [say("This must never be asked.")]
        phrase.chat_input[0].set_value(words).run()
        asked_for = [b.label for b in phrase.button]
        try_check(f"the words '{words}' show the Forget me card in the same language, with no Gemini request, and delete nothing yet",
                  lambda: (all(b in asked_for for b in buttons) and len(gemini.queue) == 1
                           and chat_store.file_of(phrase_id).exists(), asked_for))
        next(b for b in phrase.button if b.label == buttons[0]).click().run()
        try_check(f"Yes on the '{words}' card deletes the chat and starts a new one",
                  lambda: (not chat_store.file_of(phrase_id).exists() and phrase.session_state["chat_id"] != phrase_id
                           and not phrase.exception, phrase.session_state["chat_id"]))
        gemini.queue = []

    # the email approval links, with and without a chat in the link
    made = tools.site_visit_request(homeowner_name="Hamid Raza", architect="Mujtaba Saeed", date_text="2026-12-03",
                                    time="10:00 AM", duration_hours=2, purpose="Approval link check")
    visit = next((v for v in rows("site_visits.csv") if v["visit_id"] == made.get("visit_id")), None) or {}
    check("Phase 8b: a pending site visit is made for the approval link checks", made.get("ok") and visit, made)
    # localhost on purpose: a link that was sent before 26 December 2026, when this was the default, must keep working
    link = email_approval.links(visit, "http://localhost:8501")["approve"].split("approval=", 1)[1]
    keep = screen(chat_id)   # an existing saved chat
    mine_bytes = chat_store.file_of(chat_id).read_bytes()
    page = AppTest.from_file(str(HERE / "app.py"), default_timeout=TIMEOUT)
    page.query_params["approval"], page.query_params["chat"] = link, chat_id
    page.run()
    try_check("an approval link that also carries ?chat=... shows the approval page, never restores or changes that chat, "
              "and sets no chat link of its own",
              lambda: (any(b.label.startswith("Confirm: approve") for b in page.button) and not page.exception
                       and "chat_id" not in page.session_state and chat_store.file_of(chat_id).read_bytes() == mine_bytes
                       and rows("site_visits.csv")[-1]["status"] == "pending", [b.label for b in page.button]))
    plain = AppTest.from_file(str(HERE / "app.py"), default_timeout=TIMEOUT)
    plain.query_params["approval"] = link
    plain.run()
    try_check("an approval link with no chat in it works as before and sets no chat in the page link",
              lambda: (any(b.label.startswith("Confirm: approve") for b in plain.button) and "chat" not in plain.query_params
                       and "chat_id" not in plain.session_state, dict(plain.query_params)))
    next(b for b in plain.button if b.label.startswith("Confirm: approve")).click().run()
    decisions = len(rows("decisions.csv"))
    twice = AppTest.from_file(str(HERE / "app.py"), default_timeout=TIMEOUT)
    twice.query_params["approval"] = link
    twice.run()
    try_check("the same email link used again decides nothing twice (one decision row, a note that it is already approved)",
              lambda: (rows("site_visits.csv")[-1]["status"] == "approved" and len(rows("decisions.csv")) == decisions
                       and any("already approved" in i.value for i in twice.info), decisions))
    next(b for b in plain.button if b.label == "Open the Build Smart app").click().run()
    try_check("'Open the Build Smart app' clears the link and then opens a chat as normal",
              lambda: ("approval" not in plain.query_params and re.fullmatch(r"[0-9a-f]{32}", plain.session_state["chat_id"])
                       and plain.query_params.get("chat") == plain.session_state["chat_id"] and not plain.exception,
                       dict(plain.query_params)))

    # a Yes pressed again (a stale tab, or after a restart) says it was saved already, in the person's language
    flows = (("english", "Areeba Ahmad please. My name is Sana Malik.", "2026-12-03", "Sana Malik",
              ("Already saved earlier", "Nothing was saved twice")),
             ("roman_urdu", "Mujhe Areeba Ahmad se mulaqat karni hai. Mera naam Bilal Ahmed hai.", "2026-12-04", "Bilal Ahmed",
              ("Pehle hi save ho chuka tha", "Dobara kuch save nahi hua")),
             ("urdu_script", "مجھے Areeba Ahmad سے ملنا ہے۔ میرا نام Nida Khan ہے۔", "2026-12-07", "Nida Khan",
              ("پہلے ہی محفوظ ہو چکا تھا", "دوبارہ کچھ محفوظ نہیں ہوا")))
    for language, text, day, who, line in flows:
        args = dict(booking, date=day, homeowner_name=who)
        one, two = screen(), None
        number = int(day[-2:])
        asks = {"english": f"I will book Areeba Ahmad on {number} December at 10:00 AM for {who}. Shall I go ahead?",
                "roman_urdu": f"Kya main {who} ke liye Areeba Ahmad ke saath {number} December ko 10:00 AM par consultation book kar doon?",
                "urdu_script": f"کیا میں {who} کے لیے Areeba Ahmad کے ساتھ {number} دسمبر کو 10:00 AM پر مشاورت بک کر دوں؟"}
        dones = {"english": "Done.", "roman_urdu": "Ho gaya.", "urdu_script": "ہو گیا۔"}
        gemini.queue = [call("consultation_book", **args), say(asks[language])]
        one.chat_input[0].set_value(text).run()
        link_id = one.session_state["chat_id"]
        two = screen(link_id)   # a second tab on the same link, opened while the card is waiting
        count = len(rows("consultations.csv"))
        gemini.queue = [call("consultation_book", **args), say(dones[language])]
        next(b for b in one.button if b.label in (CONFIRM_LABELS)).click().run()
        gemini.queue = [call("consultation_book", **args), say(dones[language])]
        next(b for b in two.button if b.label in (CONFIRM_LABELS)).click().run()
        sentence = {   # phase 9c (P29): the request is pending, so it was already sent, not booked
            "english": f"This consultation request was already sent earlier: Areeba Ahmad, {number} December, 10 AM. It is "
                       "still waiting for Areeba Ahmad to accept or reject it.",
            "roman_urdu": f"Yeh consultation request pehle hi bheji ja chuki hai: Areeba Ahmad, {number} December, 10 AM. Ab "
                          "Areeba Ahmad ke accept ya reject karne ka intezar hai.",
            "urdu_script": f"مشاورت کی یہ درخواست پہلے ہی بھیجی جا چکی ہے: Areeba Ahmad، {number} دسمبر، 10 AM۔ اب Areeba "
                           "Ahmad کے قبول یا مسترد کرنے کا انتظار ہے۔"}[language]
        try_check(f"({language}) the reply to the second Yes is the code's own sentence from the saved booking (architect, day, "
                  "time), shown on the screen, and Gemini is not asked",
                  lambda: (two.session_state["messages"][-1]["text"] == sentence and len(gemini.queue) == 2
                           and sentence in all_markdown(two).replace(LRI, "").replace(PDI, ""),
                           (two.session_state["messages"][-1]["text"], len(gemini.queue))))
        try_check(f"({language}) the second Yes from another tab saves nothing twice and 'What I did' says so in the person's language",
                  lambda: (len(rows("consultations.csv")) == count + 1
                           and all(part in homeowner_text(two).replace(LRI, "").replace(PDI, "") for part in line)
                           and not two.exception, (len(rows("consultations.csv")) - count, homeowner_text(two)[-700:],
                                                   [e.get("result") for e in two.session_state["messages"][-1]["events"]])))
    gemini.queue = []
    chat_store.clear_all()
    for source in check_setup.demo_csvs():
        shutil.copy(source, WORK / "data" / source.name)
    (WORK / "data" / tools.DEMO_MARK).unlink(missing_ok=True)
    tools.ensure_slot_calendar()


CONFIRM_LABELS = ("Yes, go ahead", "Haan, kar dein", "جی ہاں، کر دیں")   # the same as app.CONFIRM


def finish():
    """Review fix B7: the summary, then exit code 1 if any check failed, 0 if all passed."""
    shutil.rmtree(WORK, ignore_errors=True)
    print(f"\n{passed} passed, {failed} failed")
    sys.exit(1 if failed else 0)


def main():
    # Review fix B7: BUILD_SMART_EXIT_TEST=fail or pass runs one pretend check and stops, so
    # test_rules.py can test the exit code in a second. Never set it otherwise.
    if os.environ.get("BUILD_SMART_EXIT_TEST"):
        check("Exit code test (review fix B7)", os.environ["BUILD_SMART_EXIT_TEST"] == "pass")
        finish()
    real_sleep = time.sleep
    agent.time = types_module.SimpleNamespace(time=time.time, sleep=time.sleep)   # agent's own: the patch stays in agent
    agent.time.sleep = lambda seconds: None  # no real waiting in this test
    # Phase 5, part 2b: the patch must change only agent's own waits. When it changed Python's time.sleep, Streamlit's
    # test runner waited in a loop with no pause and this test took 10 minutes instead of about 20 seconds.
    check("Speed (part 2b): the no-wait patch changes only agent's own waits; Python's time.sleep stays real",
          time.sleep is real_sleep and time.sleep is REAL_SLEEP)
    print("Opening the screen without a browser...")

    # Rule 5 with no key: a kind warning, no crash
    at = AppTest.from_file(str(HERE / "app.py"), default_timeout=TIMEOUT)
    at.run()
    check("No key: a kind warning, no crash",
          not at.exception and any("key is missing" in w.value for w in at.warning))

    gemini = PretendGemini()
    at = AppTest.from_file(str(HERE / "app.py"), default_timeout=TIMEOUT)
    at.session_state["test_client"] = gemini
    at.run()
    check("Rule 1: twelve example buttons on an empty chat (two about the rules, version 8; booking, phase 7a-3; the drawings; the own consultations; a site visit)",
          sum(1 for b in at.button if b.key and b.key.startswith("example")) == 12)
    phase_7a3(gemini)
    phase_7a4(gemini)

    # Rules 2 and 3: an example, an answer, and "What I did"
    gemini.queue = [call("find_architects_free_times", date="2026-12-02", time="10:00 AM"),
                    say("At 10 AM on 2 December, Ahmed Mehmood and Areeba Ahmad are free.")]
    at.button(key="example1").click().run()
    messages = at.session_state["messages"]
    check("An example sends its question and gets an answer",
          len(messages) == 2 and "Areeba" in messages[1]["text"] and not at.exception)
    check("Rule 3: 'What I did' lists the tool", any("What I did" in e.label for e in at.expander))
    free = at.session_state["messages"][-1]["events"][0]["result"]
    count = len(free.get("free_slots") or []) + int(free.get("more_free_slots") or 0)
    check("Phase 7a-2: 'What I did' says the step in plain words from its result ('Found N free times'), never a tool name",
          f"Found {count} free time" in homeowner_text(at) and "find_architects" not in homeowner_text(at),
          homeowner_text(at)[-600:])

    # Rule 4: a booking waits for Yes; Yes saves it once
    before = len(rows("consultations.csv"))
    gemini.queue = [call("consultation_book", homeowner_name="Zara Khan", architect="Areeba Ahmad",
                         date="2026-12-02", time="10:00 AM"),
                    say("I will book Areeba Ahmad on 2 December at 10:00 AM for Zara Khan. Shall I go ahead?")]
    at.chat_input[0].set_value("Areeba Ahmad please. My name is Zara Khan.").run()
    labels = [b.label for b in at.button]
    check("Rule 4: the booking waits; Yes and No are shown; nothing saved",
          "Yes, go ahead" in labels and "No, change something" in labels
          and len(rows("consultations.csv")) == before and card(at).get("Architect", "").startswith("Areeba Ahmad,"))
    check("UX1 (phase 6): the English card gives a friendly date and time ('Wed, 2 Dec at 10:00 AM'), not 2026-12-02",
          card(at).get("Consultation") == "Wed, 2 Dec at 10:00 AM" and "2026-12-02" not in str(card(at)), card(at))
    steps = homeowner_text(at)
    check("UX2 (phase 6): 'What I did' shows plain words only: no tool name, no inputs, no JSON, no schema line",
          "Checked the booking" in steps and "Waiting for your OK, nothing saved yet" in steps
          and "consultation_book" not in steps
          and "Inputs:" not in steps and "Schema check" not in steps and not at.main.json, steps[-600:])
    check("Phase 6: one style: the waiting card and every other message on the chat screen have their kind's icon",
          *alerts_ok(at))
    gemini.queue = [call("consultation_book", homeowner_name="Zara Khan", architect="Areeba Ahmad",
                         date="2026-12-02", time="10:00 AM"),
                    say("Done. Your consultation request was sent to Areeba Ahmad.")]
    next(b for b in at.button if b.label == "Yes, go ahead").click().run()
    check("After Yes: saved once, the buttons are gone",
          len(rows("consultations.csv")) == before + 1
          and not any(b.label == "Yes, go ahead" for b in at.button))

    # Rule 4: No means nothing is saved, and the person can change the request
    gemini.queue = [call("consultation_book", homeowner_name="Zara Khan", architect="Ahmed Mehmood",
                         date="2026-12-02", time="10:00 AM"),
                    say("I will book Ahmed Mehmood on 2 December at 10:00 AM for Zara Khan. Shall I go ahead?"),
                    say("No problem. What would you like to change?")]
    at.chat_input[0].set_value("Also book Ahmed Mehmood at 10 AM on 2 December.").run()
    count = len(rows("consultations.csv"))
    next(b for b in at.button if b.label == "No, change something").click().run()
    messages = at.session_state["messages"]
    check("No: nothing is saved, and the answer asks what to change",
          len(rows("consultations.csv")) == count and messages[-2]["text"] == "No, change something"
          and "change" in messages[-1]["text"] and not messages[-1].get("pending"))

    # A refused tool shows a red line in "What I did"
    # Phase 9a (P21): a booking the rules refuse gets no Yes card at all; the refusal shows at once
    gemini.queue = [call("consultation_book", homeowner_name="Zara Khan", architect="Areeba Ahmad",
                         date="2026-12-02", time="10:00 AM"),
                    say("Sorry, that slot is not free any more.")]
    at.chat_input[0].set_value("Book Areeba Ahmad again at 10 AM on 2 December.").run()
    check("Phase 9a (P21): a refused booking gets no Yes card (the checks run before the card)",
          not any(b.label == "Yes, go ahead" for b in at.button) and not at.exception)
    check("A refused booking shows 'Booking not possible' with the lock and its reason in plain words in 'What I did' "
          "(phase 6: no tool name)",
          ":orange[:material/lock:] Booking not possible" in all_markdown(at)
          and "consultation_book" not in homeowner_text(at), all_markdown(at)[-400:])

    # Rule 4 card texts for the other writing tools
    gemini.queue = [call("hiring_send_request", homeowner_name="Ali Khan", architect="Ahmed Mehmood",
                         project_note="Two storey house on 5 marla"),
                    say("I will send a hire request to Ahmed Mehmood for a two storey house on 5 marla. Shall I go ahead?")]
    at.chat_input[0].set_value("I am Ali Khan. Hire Ahmed Mehmood for a two storey house on 5 marla.").run()
    check("OK card for a hire request names who, whom and the note",
          card(at).get("For") == "Ali Khan" and card(at).get("Architect", "").startswith("Ahmed Mehmood,")
          and "5 marla" in card(at).get("Project", "") and card(at).get("Project", "").endswith(", Peshawar"),
          card(at))   # phase 9b-2: the card names the project city
    gemini.queue = [say("No problem. Tell me what to change.")]
    next(b for b in at.button if b.label == "No, change something").click().run()
    gemini.queue = [call("site_visit_request", homeowner_name="Hamid Raza", architect="Mujtaba Saeed",
                         date="2026-12-03", time="10:00 AM", duration_hours=2, purpose="Roof slab check"),
                    say("I will request a site visit with Mujtaba Saeed on 3 December at 10:00 AM for 2 hours. Shall I go ahead?")]
    at.chat_input[0].set_value("I am Hamid Raza. Site visit on 3 December at 10 AM for 2 hours, roof slab check.").run()
    check("OK card for a site visit names the date, time, hours and purpose",
          card(at).get("For") == "Hamid Raza" and card(at).get("Architect") == "Mujtaba Saeed"
          and card(at).get("Site visit") == "Thu, 3 Dec at 10:00 AM" and card(at).get("Duration") == "2 hours"
          and card(at).get("Purpose") == "Roof slab check", card(at))

    # Rule 5: Gemini busy, a kind message, nothing saved
    gemini.queue = []
    at.chat_input[0].set_value("What shall I ask the architect first? I am Zara Khan.").run()   # not the status: that comes from the records, also now
    last = at.session_state["messages"][-1]
    check("Rule 5: busy Gemini gives a kind message and says nothing was saved",
          "try again in a minute" in last["text"] and "Nothing was saved" in last["text"] and not at.exception, last["text"])

    # Urdu script is shown right to left
    gemini.queue = [say("پشاور میں یہ آرکیٹیکٹس دستیاب ہیں: مجتبیٰ سعید اور احسان سبحانی۔")]
    at.chat_input[0].set_value("پشاور میں آرکیٹیکٹ دکھائیں").run()
    # Phase 6: right to left without any HTML around the text: one fixed style rule makes each paragraph take the
    # direction of its own first letter, so no user or Gemini text is ever passed through unsafe HTML.
    styles = " ".join(h.value for h in at.html)
    check("Urdu script answers are shown right to left (phase 6: a fixed style rule, each paragraph its own "
          "direction), and no text on the screen goes through unsafe HTML",
          "unicode-bidi: plaintext" in styles and "text-align: start" in styles
          and not any(m.proto.allow_html for m in at.markdown) and 'dir="rtl"' not in all_markdown(at), styles)
    # 28 December 2026, the project owner's idea: nobody is in that city, so a small notice comes at the top of the screen
    gemini.queue = [call("find_architects_search", city="Lahore", specialty="Residential"), say("لاہور میں ابھی کوئی آرکیٹیکٹ نہیں ہے۔")]
    at.chat_input[0].set_value("مجھے لاہور میں گھر بنانا ہے").run()
    last, notices = at.session_state["messages"][-1], [t.value for t in at.toast]
    check("Nobody in that city: the reply goes on with architects of other cities, and one small notice names our cities",
          "Haris Khan" in last["text"] and len(notices) == 1 and "ایبٹ آباد، اسلام آباد، کراچی اور پشاور" in notices[0]
          and at.toast[0].proto.duration == 15 and not at.exception, (last["text"], notices))
    gemini.queue = [call("find_architects_search", city="Peshawar"), say("پشاور میں یہ آرکیٹیکٹس دستیاب ہیں: مجتبیٰ سعید اور احسان سبحانی۔")]
    at.chat_input[0].set_value("اچھا، پشاور میں کون ہے؟").run()
    check("A city with architects: no notice", not at.toast and not at.exception, [t.value for t in at.toast])
    import message_schema
    gemini.queue = []
    at.chat_input[0].set_value("🙂🙂").run()   # no words: the reply is in all three languages, one line each
    lines = message_schema.NO_WORDS_REPLY.split("\n")
    three = next((m.value for m in at.markdown if lines[2][:12] in m.value), "")
    check("Phase 6: a three-language reply shows each line as its own paragraph (English and Roman Urdu left to "
          "right, Urdu right to left)",
          len(lines) == 3 and three.count("\n\n") == 2 and all(line.strip()[:15] in three for line in lines), three)
    gemini.queue = [say("میں آپ کی مدد کروں گا۔")]
    at.chat_input[0].set_value("میرا سوال <img src=x onerror=alert(1)> <b>ہے</b>").run()
    typed = [m for m in at.markdown if "onerror" in m.value]
    check("Phase 6: an Urdu message with HTML in it is shown as text, never through unsafe HTML",
          typed and not any(m.proto.allow_html for m in at.markdown) and not at.exception, [m.value for m in typed])

    # UX1 (phase 6): the waiting card in Urdu script, with the date in Urdu, and "What I did" in Urdu too
    # phase 9a: Shawal Khan, not Areeba Ahmad: Zara Khan already has an open consultation with Areeba Ahmad, and a
    # booking the rules refuse gets no card now
    gemini.queue = [call("consultation_book", homeowner_name="Zara Khan", architect="Shawal Khan",
                         date="2026-12-02", time="11:00 AM"),
                    say("کیا میں Zara Khan کے لیے Shawal Khan کے ساتھ 2 دسمبر کو 11 بجے مشاورت بک کر دوں؟")]
    at.chat_input[0].set_value("میرا نام Zara Khan ہے۔ Shawal Khan کے ساتھ 2 دسمبر کو گیارہ بجے مشاورت بک کریں").run()
    urdu_card_shown = card(at, raw=True)
    urdu_card = card(at)   # phase 9c: the marks only keep the order
    check("UX1 (phase 6): in an Urdu chat the waiting card is in Urdu, with the date as 'بدھ، 2 دسمبر، 11:00 AM'",
          urdu_card.get("مشاورت") == "بدھ، 2 دسمبر، 11:00 AM" and urdu_card.get("کس کے لیے") == "Zara Khan"
          and check_setup.card_on(at).get("title") == "آپ کی منظوری کا انتظار" and "Consultation" not in urdu_card
          and "جی ہاں، کر دیں" in [b.label for b in at.button], urdu_card)
    check("UX2 (phase 6): 'What I did' under an Urdu answer is in Urdu",
          any(e.label.startswith("میں نے کیا کیا") for e in at.expander) and "بکنگ جانچ لی" in all_markdown(at),
          [e.label for e in at.expander][-3:])
    # Phase 9c: the English parts of an Urdu-script card, message and "What I did" title keep their order on the
    # screen (marks U+2066 ... U+2069 around them, no HTML); the stored text has no marks.
    check("Phase 9c (Urdu direction): the Urdu card shows '11:00 AM' and 'Zara Khan' between direction marks",
          f"{LRI}11:00 AM{PDI}" in " ".join(urdu_card_shown.values())
          and f"{LRI}Zara Khan{PDI}" in " ".join(urdu_card_shown.values()),
          urdu_card_shown)
    check("Phase 9c (Urdu direction): the person's own Urdu message shows 'Zara Khan' between direction marks, and "
          "the stored message has no marks",
          f"{LRI}Zara Khan{PDI}" in all_markdown(at)
          and not any(LRI in m.get("text", "") for m in at.session_state["messages"]), all_markdown(at)[-300:])
    gemini.queue = [say("ٹھیک ہے، کیا بدلنا ہے؟")]
    next(b for b in at.button if b.label == "نہیں، کچھ بدلنا ہے").click().run()

    # Phase 9c: a pretend Gemini reply in Urdu that lists times as bullets. The times keep their order, the bullets
    # are on the right (the list sits in a bidi_rtl container), and the status line is in Urdu.
    import tools as tools_9c
    free_9c = tools_9c.find_architects_free_times(architect="Ahmed Mehmood", limit=0)["free_slots"]
    day_9c = next(d for d in sorted({s["date"] for s in free_9c})
                  if sum(s["date"] == d for s in free_9c) >= 3)
    times_9c = [s["time"] for s in free_9c if s["date"] == day_9c][:3]
    urdu_list = ("احمد محمود (Ahmed Mehmood) کے پاس یہ اوقات خالی ہیں:\n"
                 + "\n".join(f"- وقت: {t}" for t in times_9c) + "\nکون سا وقت آپ کے لیے ٹھیک ہے؟")
    gemini.queue = [call("find_architects_free_times", architect="Ahmed Mehmood", date=day_9c), say(urdu_list)]
    status_seen = []   # the status box is gone after the app's rerun, so its labels are recorded while it runs
    with recorded_status(status_seen):
        at.chat_input[0].set_value("احمد محمود کے خالی اوقات بتائیں").run()
    shown_9c = all_markdown(at)
    stored_9c = at.session_state["messages"][-1]
    check("Phase 9c (Urdu direction): each time and the English name in the Urdu reply are between direction marks",
          all(f"{LRI}{t}{PDI}" in shown_9c for t in times_9c) and f"{LRI}Ahmed Mehmood{PDI}" in shown_9c
          and not at.exception, shown_9c[-400:])
    rtl_9c = [c for c in at.container if (c.key or "").startswith("bidi_rtl")]
    check("Phase 9c (Urdu direction): the Urdu list sits in a bidi_rtl container (bullets on the right), and the style "
          "rule puts lists there right to left",
          rtl_9c and all(t in " ".join(m.value for m in rtl_9c[-1].markdown) for t in times_9c)
          and "st-key-bidi_rtl" in " ".join(h.value for h in at.html) and "direction: rtl" in
          " ".join(h.value for h in at.html), [c.key for c in at.container])
    history_text = " ".join(p.text or "" for c in at.session_state["history"] for p in (c.parts or []))
    check("Phase 9c (Urdu direction): the stored reply, the chat memory and the lessons have no direction marks",
          stored_9c["text"] == urdu_list and LRI not in history_text and PDI not in history_text
          and not any(LRI in str(r) for r in learning.read("lessons.csv")), stored_9c["text"][:200])
    steps_9c = [e.label for e in at.expander if e.label.startswith("میں نے کیا کیا")]
    check("Phase 9c (Urdu direction): the 'What I did' title keeps '4.1 s' in order (seconds between marks)",
          steps_9c and steps_9c[-1].endswith(f" s{PDI}") and LRI in steps_9c[-1], steps_9c[-1:])
    check("Phase 9c (status line): while the agent works the steps are in Urdu: reading, Gemini, the tool, then writing",
          status_seen == ["آپ کا پیغام پڑھ رہا ہوں...", "جیمنائی کو کال کر رہا ہوں...", "مشاورت کے خالی اوقات دیکھ رہا ہوں...", "جواب لکھ کر جانچ رہا ہوں..."]
          and not any(word in " ".join(status_seen) for word in ("Reading", "Checking", "Done")), status_seen)

    # Goodbye without asking Gemini
    gemini.queue = []
    at.chat_input[0].set_value("Allah Hafiz").run()
    check("Allah Hafiz gets a goodbye in the same language, without Gemini",
          at.session_state["messages"][-1]["text"].startswith("Allah Hafiz"))

    # Version 4: a lock that steps in becomes a lesson (the year lock: Gemini wrote 2025)
    gemini.queue = [call("find_architects_free_times", date="2025-12-02", time="10:00 AM"),
                    say("At 10 AM on 2 December, Ahmed Mehmood and Areeba Ahmad are free.")]
    at.chat_input[0].set_value("Who is free at 10 AM on 2 December?").run()
    check("V4: the year lock's fix is saved as a lesson",
          any(r["source"] == "lock" and r["problem"].startswith("Year lock") for r in learning.lessons()),
          learning.lessons())

    # Version 4: 👍 / 👎 under real answers only
    messages = at.session_state["messages"]
    last, goodbye = len(messages) - 1, len(messages) - 3
    keys = {b.key for b in at.button if b.key}
    busy = next(n for n, m in enumerate(messages) if "try again in a minute" in m.get("text", ""))
    check("V4: 👍 and 👎 under an answer; none under the goodbye or the busy message",
          {f"up{last}", f"down{last}"} <= keys and f"up{goodbye}" not in keys and f"up{busy}" not in keys,
          sorted(keys))
    at.button(key=f"up{last}").click().run()
    saved = learning.read("feedback.csv")
    check("V4: 👍 is saved, says thank you, and its buttons go away",
          len(saved) == 1 and saved[0]["rating"] == "up" and saved[0]["tools"] == "find_architects_free_times"
          and any("Thank you for the feedback" in c.value for c in at.caption)
          and f"up{last}" not in {b.key for b in at.button if b.key}, saved)
    urdu = next(n for n, m in enumerate(messages) if m["role"] == "assistant" and "پشاور" in m.get("text", ""))
    at.button(key=f"down{urdu}").click().run()
    check("V4: 👎 asks why first (optional), nothing saved yet",
          any(t.key == f"why{urdu}" for t in at.text_input) and len(learning.read("feedback.csv")) == 1)
    at.text_input(key=f"why{urdu}").set_value("Wrong city")
    at.button(key=f"send{urdu}").click().run()
    saved = learning.read("feedback.csv")
    lesson = [r for r in learning.lessons() if r["source"] == "homeowner"]
    check("V4: 👎 with its reason is saved, and becomes a lesson for the team",
          saved[-1]["rating"] == "down" and saved[-1]["comment"] == "Wrong city"
          and saved[-1]["language"] == "urdu_script" and len(lesson) == 1
          and lesson[0]["details"] == "Wrong city", (saved, lesson))
    # 2 problems: the year lock and the 👎. The negotiation note the code added after the Yes is
    # saved too, but it is no mistake: code adds it on purpose. (The admin sees the open problems in Health, Feedback, checked below.)
    check("V4: the lessons are counted as open problems (the negotiation note is only counted)",
          len(learning.groups()) == 2
          and any(r["status"] == "team" and r["problem"].startswith("Negotiation") for r in learning.lessons()))
    open_problems_now = len(learning.groups())

    # The agreement and report PDFs can be downloaded, as in the app
    gemini.queue = [call("hiring_show_agreement", homeowner_name="Nadia Ali"),
                    say("Here is your agreement A002 from Shawal Khan. Final cost: 480,000 PKR. "
                        "Contract PDF: agreements/A002_Nadia_Ali.pdf. Do you want to accept or reject it?")]
    at.chat_input[0].set_value("I am Nadia Ali. Show me my agreement.").run()
    buttons = at.get("download_button")
    check("Agreement PDF: a download button under the answer, for this agreement only",
          [(b.proto.icon, b.label) for b in buttons] == [(":material/download:", "Download")] and any("**Shawal Khan**" in m.value for m in at.markdown),
          [b.label for b in buttons])
    gemini.queue = [call("site_visit_list", homeowner_name="Hamid Raza"),
                    say("Hamid sahib, 15 November 2026 ki report: footing depth aur width drawing ke "
                        "mutabiq hain. Report PDF: reports/R001_Hamid_Raza.pdf")]
    at.chat_input[0].set_value("Hamid Raza hoon, meri site visit ki report dikhao").run()
    names = [m.value for m in at.markdown if m.value.startswith("**")]
    check("Report PDF: it stands on a card with its day in the homeowner's language (Roman Urdu); the agreement's button stays",
          "**Site visit report, Itwaar, 15 Nov**" in names and len(at.get("download_button")) == 2, names)

    # New chat, then an OK card in Roman Urdu
    next(b for b in at.sidebar.button if b.label == "New chat").click().run()
    check("New chat: messages cleared, examples back", not at.session_state["messages"]
          and sum(1 for b in at.button if b.key and b.key.startswith("example")) == 12)
    visits = len(rows("site_visits.csv"))
    gemini.queue = [call("site_visit_request", homeowner_name="Zainab Iqbal", architect="Ar. Fahad",
                         date="2026-12-03", time="10:00 AM", duration_hours=2, purpose="Brick work check"),
                    say("Main Ar. Fahad ko 3 December subah 10 baje ki site visit request bhej doon?")]
    at.chat_input[0].set_value("Zainab Iqbal hoon. 3 December ko subah 10 baje 2 ghante ki site visit chahiye, "
                               "brick work check karna hai").run()
    check("V2 and UX1 (phase 6): the OK card of a site visit is in Roman Urdu with a friendly date, buttons too; "
          "nothing is saved yet",
          card(at).get("Kis ke liye") == "Zainab Iqbal" and card(at).get("Architect", "").startswith("Ar. Fahad")
          and card(at).get("Site visit") == "Jumeraat, 3 Dec, 10:00 AM" and card(at).get("Duration") == "2 ghante"
          and "Request a site visit" not in str(card(at))
          and "Haan, kar dein" in [b.label for b in at.button] and len(rows("site_visits.csv")) == visits, card(at))
    check("Phase 6: the 👍 and 👎 buttons (no words, only an icon) have help text", *icon_buttons_ok(at))

    # Phase 4: the homeowner screen keeps only what a homeowner needs (review finding S2)
    side_labels = " ".join(e.label for e in at.sidebar.expander)
    side_text = " ".join(str(x.value) for x in list(at.sidebar.markdown) + list(at.sidebar.caption))
    check("Admin panel: the homeowner side panel has no records, errors, feedback, demo date or reset",
          not any(word in side_labels for word in ("Schema check and errors", "Open problems",
                                                    "Put the demo data back", "Date in the app"))
          and "**Records**" not in side_text and len(at.sidebar.dataframe) == 0
          and not any(b.label == "Reset demo data" for b in at.sidebar.button), side_labels)
    # UI part 2: Your project adds its five steps to the panel, and nothing else came with them (My chats: class of 24 December 2026)
    check("UX2 (phase 6): the homeowner side panel has only the screen switch, New chat, My chats and Your project: no version text, "
          "UX rules, rulebook, search box or API key line",
          [re.sub(r"\*\*|:gray\[|\]", "", e.label) for e in at.sidebar.expander] == [
              "Change my password", "Meri chats", "Consultation", "Architect se meeting", "Hire request", "Agreement", "Site visits"]
          and "Version 9" not in side_text
          and "key" not in side_text.lower()
          and not any(t.key == "rulebook_trial" for t in at.text_input)
          and any(b.label == "New chat" for b in at.sidebar.button), (side_labels, side_text))
    check("Admin panel: the screen switch offers the three screens",
          list(at.sidebar.radio(key="mode").options) == [
              ":material/chat: Homeowner chat", ":material/architecture: Architect side (demo)",
              ":material/admin_panel_settings: Admin panel"], list(at.sidebar.radio(key="mode").options))

    # Phase 9b: the architect side asks for the architect's own login first (no dropdown, no team password)
    at.sidebar.radio(key="mode").set_value("📐 Architect side (demo)").run()
    check("Access: the architect side asks for a login first and shows nothing of the inbox",
          not at.exception and any(t.value == "Architect side (demo)" for t in at.title)
          and not any(c.value.startswith("Waiting now") for c in at.caption)
          and any(t.key == "login_pw_architect" for t in at.text_input))
    check("Phase 9b: the login form has a masked password box, and there is no 'I am the architect' dropdown",
          at.text_input(key="login_pw_architect").proto.type == 1 and not at.selectbox
          and not any(b.label == "New chat" for b in at.sidebar.button), [s.label for s in at.selectbox])
    at.text_input(key="login_who_architect").input("misbahud.din")
    at.text_input(key="login_pw_architect").input("a wrong guess")
    at.button(key="FormSubmitter:login_form_architect-Log in").click().run()
    check("Access: a wrong password is refused with the one plain message and the screen stays locked",
          any("not right" in e.value for e in at.error) and any(t.key == "login_pw_architect" for t in at.text_input)
          and not any(c.value.startswith("Waiting now") for c in at.caption))
    log_in_architect(at, "Misbahud Din")
    shown = " ".join(str(e.value) for e in list(at.markdown) + list(at.caption) + list(at.error) + list(at.info))
    check("Access: the right login opens the architect side; it needs no Gemini",
          not at.exception and any(t.value == "Architect side (demo)" for t in at.title)
          and any(c.value.startswith("Waiting now for Misbahud Din") for c in at.caption))
    check("Phase 6: the architect side's side panel has no homeowner chat items (no New chat)",
          not any(b.label == "New chat" for b in at.sidebar.button), [b.label for b in at.sidebar.button])
    check("Access: the password is never shown and not kept in the session",
          check_setup.test_password("AR008") not in shown and "login_pw_architect" not in at.session_state)
    logins = [r for r in log_rows() if r["action"] == "login" and r["role"] == "architect"]
    check("Access: both tries are in the activity log (wrong, then right), with the architect's account ID, from the "
          "architect side, and never the typed login name",
          [(r["result"], r["reason"], r["where"], r["account_id"]) for r in logins[-2:]]
          == [("refused", "wrong password", "architect side", "AR008"), ("done", "", "architect side", "AR008")]
          and not any("misbahud.din" in str(r) for r in log_rows()), logins[-2:])

    # Phase 9b: the admin panel has its own login: the architect's login does not open it
    at.sidebar.radio(key="mode").set_value(ADMIN).run()
    check("Admin panel: an architect login does not open it (its own login form shows)",
          any(t.key == "login_pw_admin" for t in at.text_input) and not at.tabs)
    at.text_input(key="login_who_admin").input("admin")
    at.text_input(key="login_pw_admin").input(SCREEN_PASSWORD)
    at.button(key="FormSubmitter:login_form_admin-Log in").click().run()
    check("Admin panel: opens after the admin's own login, with the ten old tabs (phase 5, part 2: Data check; phase 6: "
          "Chat steps and About this app; phase 9b: Logins; phase 9b-2: Notifications) in 6 groups (phase 13a: Waiting and "
          "Usage are new; UI task: Logins is five tabs in People; 26 December 2026: MCP server and Slack in Health; 27 December 2026: Projects, and Feedback in Health)",
          not at.exception and not any(t.key == "login_pw_admin" for t in at.text_input)
          and [t.label for t in at.tabs] == ["Today", "Overview", "Waiting", "Reports", "Usage", "Projects", "All projects", "Site visits", "People", "Architects",
                                             "New architects", "Look at an architect", "Homeowners", "Portfolios",
                                             "Logs and records", "Activity", "Records", "Notifications", "Data check",
                                             "Health", "Errors", "Chat steps", "MCP server", "Slack", "Feedback", "Demo and about",
                                             "Demo tools", "About this app"],
          [t.label for t in at.tabs])
    check("Phase 6: the admin panel's side panel has no homeowner chat items (no New chat)",
          not any(b.label == "New chat" for b in at.sidebar.button) and not at.sidebar.expander,
          [b.label for b in at.sidebar.button])
    check("Admin Overview: the log is intact, numbers for today and this week, and what needs attention",
          any("Log intact" in c.value for c in at.caption) and "Consultations booked" in frames(at)   # UI task: one small line
          and "This week" in frames(at)   # UI task, A4: the real waiting time (it said "48 hours"), as in the Waiting tab
          and any("has not answered" in w.value and "for 3 days 14 hours" in w.value for w in at.warning)
          and "3 days 14 hours" in frames(at, "Waiting"))
    check("Phase 6: one style: every message in the admin panel has its kind's one icon", *alerts_ok(at))
    latest = next((d.value for d in tab(at, "Overview").dataframe if list(d.value.columns)[:3] == ["When", "Who", "What"]),
                  None)
    newest = activity_module.filter_rows(activity_module.rows())[:10]
    check("Phase 6: the admin Overview shows the latest 10 activity rows, newest first, views left out",
          latest is not None and len(latest) == 10 and list(latest["What"]) == [r["label"] for r in newest],
          None if latest is None else latest.to_string()[:600])
    about = tab(at, "About this app")
    about_text = " ".join(str(x.value) for x in [*about.markdown, *about.caption]) + " ".join(
        e.label for e in about.expander)
    check("UX2 (phase 6): 'About this app' has the version text, the 5 UX rules, the rulebook with its search box, "
          "and a key line that is right after deployment",
          "Version 9" in about_text and "How this screen follows the 5 UX rules" in about_text
          and "rulebook" in about_text and any(t.key == "rulebook_trial" for t in about.text_input)
          and "Secrets on the server" in about_text, about_text[:500])
    check("Admin Overview: the recent failed logins are listed (the wrong try on the architect side)",
          "wrong password" in frames(at) and "architect side" in frames(at))
    activity_table = lambda: frames(at, "Activity")   # noqa: E731
    check("Admin Activity: newest first, views hidden by default (the agreement the chat opened is a view)",
          "Logged in" in activity_table() and "Opened the agreement" not in activity_table())
    at.toggle(key="show_views").set_value(True).run()
    check("Admin Activity: 'Show views' shows the views too", "Opened the agreement" in activity_table())
    at.text_input(key="activity_search").input("Nadia Ali").run()
    found = tab(at, "Activity").dataframe[0].value
    check("Admin Activity: the search keeps only the matching rows, and the download is for exactly those",
          len(found) >= 1 and all("Nadia Ali" in " ".join(map(str, row)) for row in found.values.tolist())
          and any(b.label == f"Download these {len(found)} rows (CSV)" for b in at.get("download_button")),
          [b.label for b in at.get("download_button")])
    at.text_input(key="activity_search").input("").run()
    at.selectbox(key="record_file").set_value("hire_requests.csv").run()
    check("Admin Records: the CSV tables, read only (here hire_requests.csv, newest first)",
          "H003" in frames(at, "Records") and "Misbahud Din" in frames(at, "Records"))
    errors_text = " ".join(str(x.value) for x in list(at.markdown) + list(at.caption))
    check("Admin Errors and Feedback: the schema rules, the error path and the open problems",
          "The schema check before Gemini" in errors_text and "1 to 1000 characters" in errors_text
          and "The problem that happened to the most different people comes first" in errors_text
          and any(len(d.value) == open_problems_now and "What went wrong" in d.value.columns for d in at.dataframe))
    check("Admin Demo tools: the demo date, the reset and the outbox (UI task, A2: the unfinished account actions are gone)",
          any(k.startswith("demo_date_") for k in [d.key for d in at.date_input])
          and any(b.label == "Reset demo data" for b in at.button)
          and any("The email outbox" in m.value for m in at.markdown)
          and not any("Account actions" in m.value for m in at.markdown)
          and not any(b.label == "Suspend an account" for b in at.button))

    # The reset button (now in the admin panel's Demo tools) puts the demo data back
    at.checkbox(key="reset_sure").check().run()
    next(b for b in at.button if b.label == "Reset demo data").click().run()
    after_reset = log_rows()
    check("Reset demo data: the data files are back to the demo copy",
          len(rows("consultations.csv")) == len(list(csv.DictReader(
              open(HERE / "demo_data" / "consultations.csv", encoding="utf-8"))))
          and any("back to its starting state" in s.value for s in at.success))
    check("Admin panel: after the reset the log starts from the demo records, then the reset by the admin",
          after_reset[0]["where"] == "demo data" and after_reset[-1]["action"] == "reset_demo"
          and after_reset[-1]["role"] == "admin" and after_reset[-1]["where"] == "admin panel", after_reset[-1])
    # Phase 5: the Overview says when the log was last archived and why; the log key never shows.
    at.run()
    archive_lines = [c.value for c in at.caption if c.value.startswith("Last archive")]
    check("Admin Overview (phase 5): says when the last archive happened and why (the demo reset), and the file",
          any("a demo reset" in line and "activity_archive/activity_" in line for line in archive_lines),
          archive_lines)
    import activity
    hidden = (activity.log_key().hex(), os.environ["APPROVAL_SECRET"])
    on_screen = " ".join(str(e.value) for e in [*at.title, *at.markdown, *at.caption, *at.success, *at.error,
                                                *at.warning, *at.info]) + frames(at) + activity.csv_text(log_rows())
    check("Admin panel (phase 5): the log key and the app's secret are never on the screen or in the download",
          not any(word in on_screen for word in hidden) and any(r.get("key_id") for r in log_rows()))

    # Version 5: the architect side (no AI) answers what the homeowner asked for in the chat
    at.sidebar.radio(key="mode").set_value(HOME).run()
    at.sidebar.radio(key="mode").set_value(ARCHITECT).run()
    check("V5: the side panel opens the architect side again without a new login (the slot stays); it needs no Gemini",
          not at.exception and not any(t.key == "login_pw_architect" for t in at.text_input)
          and any(c.value == "Waiting now for Misbahud Din: 1" for c in at.caption))
    log_in_architect(at, "Misbahud Din")
    inbox_views = [r for r in log_rows() if r["action"] == "open_inbox" and r["name"] == "Misbahud Din"]
    check("Admin panel: opening an architect's inbox is a view in the activity log (once, not on every click)",
          len(inbox_views) == 1 and inbox_views[0]["kind"] == "view" and inbox_views[0]["where"] == "architect side",
          inbox_views)
    at.button(key="h_ok_H003").click().run()
    check("V5: Accept on a hire request saves it and says what comes next",
          next(h for h in rows("hire_requests.csv") if h["request_id"] == "H003")["status"] == "accepted"
          and any("send the agreement" in m.value for m in at.success))
    # 30 December 2026: the form starts empty, so no agreement goes out with a price or a time that nobody chose
    check("V5: the agreement form starts empty", (at.number_input(key="a_fee_H003").value, at.selectbox(key="a_months_H003").value, at.selectbox(key="a_building_H003").value) == (None, None, None))
    at.button(key="FormSubmitter:agreement_H003-Send agreement").click().run()
    check("V5: an empty form is refused with what to write, and nothing is sent", any("Write the final cost in rupees, for example 480000" in e.value for e in at.error)
          and not any(a["hire_request_id"] == "H003" for a in rows("agreements.csv")), [e.value for e in at.error])
    at.number_input(key="a_fee_H003").set_value(650000)
    at.selectbox(key="a_months_H003").set_value(4)
    at.selectbox(key="a_building_H003").set_value("house")
    at.text_area(key="a_note_H003").input("Design and supervision. Site visits by the architect are included.")
    at.button(key="FormSubmitter:agreement_H003-Send agreement").click().run()
    new = rows("agreements.csv")[-1]
    check("V5: Send agreement saves A004 and its PDF, made from the Build Smart template",
          new["agreement_id"] == "A004" and new["final_cost_pkr"] == "650000" and new["timeline"] == "4 months"
          and (WORK / "files" / new["pdf_file"]).exists() and any("A004" in m.value for m in at.success))
    check("V5: the 'Waiting now' line is new after every button: nothing is left for Misbahud Din",
          any(c.value == "Nothing is waiting for Misbahud Din." for c in at.caption))
    log_in_architect(at, "Mujtaba Saeed")
    at.button(key="v_ok_V006").click().run()
    check("V5: Approve on a site visit request saves it",
          next(v for v in rows("site_visits.csv") if v["visit_id"] == "V006")["status"] == "approved")
    ahead = [" ".join(re.sub("[\u2066-\u2069]", "", m.value).replace("\\", "").replace("\u00a0", " ").strip("*").split()) for m in at.markdown if m.value.startswith("**V00")]
    # 30 December 2026: the pressed card keeps its place, so V006 stands before V002 until the next login
    check("V5: an approved visit has one card with its planned day, and the architect who has been there creates the report there (V002, V006)",
          any(h.value == "Site visits (2)" for h in at.subheader)   # UI task, C: days as people say them
          and ahead == ["V006 · Hamid Raza · Tue, 8 Dec at 10:00 AM, 2 hours", "V002 · Hamid Raza · Wed, 2 Dec at 11:00 AM, 2 hours"]
          and {b.key for b in at.button if (b.key or "").startswith("report_create_")} == {"report_create_V002", "report_create_V006"}, ahead)
    open_screen(at, ADMIN)   # phase 4: the demo date is in the admin panel's Demo tools
    at.date_input(key="demo_date_2026-11-25").set_value(date(2026, 12, 9)).run()
    moved = log_rows()[-1]
    open_screen(at, ARCHITECT)
    check("V5: the demo date moves the app's date on, and V002 and V006 now wait for a report",
          at.session_state["demo_day"] == "2026-12-09"   # review fix B10: this session's date only
          and sum("The day of the visit has come. Hamid Raza waits for your report." in m.value.replace("\u2068", "").replace("\u2069", "") for m in at.markdown) == 2)
    check("Admin panel: a demo date change is in the activity log (admin, admin panel, the new date)",
          moved["action"] == "demo_date" and moved["role"] == "admin" and moved["where"] == "admin panel"
          and moved["record"] == "2026-12-09", moved)
    at.button(key="report_create_V002").click().run()
    at.number_input(key="r_pct_V002").set_value(35)
    at.selectbox(key="r_phase_V002").set_value("Structural Work")
    at.text_area(key="r_notes_V002").input("Column and beam steel match the approved drawing.")
    at.button(key="FormSubmitter:report_V002-Check the report").click().run()
    check("V5: Check the report opens a window with the PDF; nothing is sent yet", not any(r["visit_id"] == "V002" for r in rows("site_visit_reports.csv"))
          and any(b.key == "report_send_V002" for b in at.button))
    send_report(at, "Mujtaba Saeed", "V002")
    report = rows("site_visit_reports.csv")[-1]
    check("V5: Send saves the report and its PDF in the app's format",
          report["visit_id"] == "V002" and report["completed_work_pct"] == "35"
          and report["phase"] == "Structural Work" and (WORK / "files" / report["pdf_file"]).exists()
          and any("R003" in m.value for m in at.success))
    at.sidebar.radio(key="mode").set_value("🏠 Homeowner chat").run()
    gemini.queue = [call("site_visit_list", homeowner_name="Hamid Raza"),
                    say("Your report R003 for 2 December: 35% of the work is done, phase Structural Work.")]
    at.chat_input[0].set_value("I am Hamid Raza. Show me my latest site visit report.").run()
    names = [m.value for m in at.markdown if m.value.startswith("**Site visit report")]
    check("V5: back in the chat, the answer about report R003 has its download button only (not R001's too)",
          names == ["**Site visit report, Wed, 2 Dec**"] and len(at.get("download_button")) == 1, names)
    open_screen(at, ADMIN)
    next(b for b in at.button if b.label == "Use the real date").click().run()
    real_label = next((e.label for e in at.expander if "Date in the app" in e.label), "")
    check("V5: 'Use the real date' brings the real date back (in this session)",
          real_label.endswith(f"Date in the app: {date.today():%d %b %Y}"), real_label)
    at.session_state["demo_day"] = None   # back to the test date (BUILD_SMART_TODAY) for the checks below
    at.checkbox(key="reset_sure").check().run()
    next(b for b in at.button if b.label == "Reset demo data").click().run()
    check("Reset demo data: the agreement and report PDFs the demo made go, the demo PDFs stay",
          not (WORK / "files" / new["pdf_file"]).exists() and not (WORK / "files" / report["pdf_file"]).exists()
          and (WORK / "files" / "agreements" / "A001_Hamid_Raza.pdf").exists()
          and (WORK / "files" / "reports" / "R001_Hamid_Raza.pdf").exists()
          and any("Removed 2 files made during the demo" in s.value for s in at.success))
    open_screen(at, HOME)

    # Version 6: the schema check before Gemini, and the error path
    key = "AIza" + "Sy" + "Q" * 33  # looks like a Gemini key; not a real one
    gemini.queue = [say("This must never be used.")]
    at.chat_input[0].set_value(f"My key is {key}, please book Areeba Ahmad").run()
    last, mine = at.session_state["messages"][-1], at.session_state["messages"][-2]
    check("V6: a message with a key never reaches Gemini; a plain answer; no 👍 / 👎 under it",
          len(gemini.queue) == 1 and "not sent to Gemini" in last["text"] and not last.get("prompt")
          and not at.exception, last)
    check("V6: the key is not shown again on the screen (phase 6: the schema check is no longer on the homeowner "
          "screen)",
          key not in mine["text"] and "[secret removed]" in mine["text"]
          and "Schema check" not in homeowner_text(at), mine["text"])
    gemini.queue = [say("I can check the free slots for you.")]
    at.chat_input[0].set_value("Who is free at 11 AM on 3 December?").run()
    gemini.queue = [ValueError("pretend bug in the screen test")]
    at.chat_input[0].set_value("Show my requests. I am Zara Khan.").run()
    last = at.session_state["messages"][-1]
    check("V6: a bug is not called 'busy': a plain message, nothing saved, and its error id for the team",
          "went wrong on our side" in last["text"] and "Nothing was saved" in last["text"]
          and any("(crash) in learning/errors.csv" in n for n in last["notes"]) and not at.exception, last)
    check("UX2 (phase 6): the homeowner never sees developer text: no 'Error for the developer', no 'Lock in code'",
          "Error for the developer" not in homeowner_text(at) and "Lock in code" not in homeowner_text(at)
          and "learning/errors.csv" not in homeowner_text(at), homeowner_text(at)[-500:])
    log = (WORK / "learning" / "errors.csv").read_text(encoding="utf-8")
    open_screen(at, ADMIN)   # phase 4: the errors panel is in the admin panel
    steps_tab = tab(at, "Chat steps")
    raw = " ".join(str(x.value) for x in [*steps_tab.markdown, *steps_tab.caption]) + " ".join(
        e.label for e in steps_tab.expander)
    check("UX2 (phase 6): the admin panel's Chat steps tab has the raw details: the schema check (passed and not "
          "passed), the tool names, their inputs and JSON results, and the developer errors",
          "Schema check before Gemini:** not passed" in raw
          and "Schema check before Gemini:** passed · English · 35 characters" in raw
          and "`site_visit · request`" in raw and "Inputs:" in raw and steps_tab.json
          and "Error for the developer" in raw, raw[:800])
    errors_text = " ".join(str(x.value) for x in list(at.markdown) + list(at.caption))
    check("V6: the admin panel shows the schema rules, the latest errors and the error path; no key in any log",
          key not in log and "AIza" not in log and "AIza" not in (WORK / "data" / "activity_log.csv").read_text(
              encoding="utf-8")
          and "handled by the agent" in errors_text and "1 to 1000 characters" in errors_text
          and "crash" in frames(at, "Errors"), errors_text[:300])
    # Phase 4: the activity log is tamper-evident. One row changed by hand shows on the Overview.
    log_path = WORK / "data" / "activity_log.csv"
    kept_log = log_path.read_bytes()
    changed = log_rows()
    changed[2]["name"] = "Changed By Hand"
    with open(log_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(changed[0]))
        writer.writeheader()
        writer.writerows(changed)
    at.run()
    check("Admin Overview: a row changed outside the app shows 'Log changed outside the app' with that row",
          any("Log changed outside the app" in e.value and changed[2]["activity_id"] in e.value for e in at.error),
          [e.value for e in at.error])
    log_path.write_bytes(kept_log)
    open_screen(at, HOME)

    # Version 7: the site visit request reaches the architect in the app and by email
    visit = dict(homeowner_name="Hamid Raza", architect="Mujtaba Saeed", date="2026-12-03", time="10:00 AM",
                 duration_hours=2, purpose="Roof slab steel check")
    gemini.queue = [call("site_visit_request", **visit),
                    say("I will request a site visit with Mujtaba Saeed on 3 December at 10:00 AM for 2 hours. "
                        "Shall I go ahead?")]
    at.chat_input[0].set_value("I am Hamid Raza. Site visit on 3 December at 10 AM for 2 hours, "
                               "roof slab steel check.").run()
    gemini.queue = [call("site_visit_request", **visit),
                    say("Your site visit request was sent to Mujtaba Saeed. He will approve or reject it.")]
    next(b for b in at.button if b.label == "Yes, go ahead").click().run()
    new = rows("site_visits.csv")[-1]
    mails = list(csv.DictReader(open(WORK / "outbox" / "emails.csv", encoding="utf-8")))
    check("V7: after Yes, the request is saved and an email to its architect waits in the outbox",
          new["purpose"] == "Roof slab steel check" and new["status"] == "pending"
          and mails[-1]["visit_id"] == new["visit_id"] and (WORK / "outbox" / mails[-1]["eml_file"]).exists(), mails)
    at.sidebar.radio(key="mode").set_value("📐 Architect side (demo)").run()
    log_in_architect(at, "Mujtaba Saeed")
    buttons = {b.proto.label: b.proto.url for b in at.get("link_button")}
    check("V7: the architect side shows the request, how its email went, and the email's two buttons",
          any("Email kept in the outbox" in c.value for c in at.caption)
          and buttons.get("Approve (email button)", "").startswith("http://127.0.0.1:8501/?approval=")
          and "Reject (email button)" in buttons, buttons)
    link = buttons.get("Approve (email button)", "approval=").split("approval=", 1)[1]
    page = AppTest.from_file(str(HERE / "app.py"), default_timeout=TIMEOUT)
    page.query_params["approval"] = link
    page.run()
    confirm = [b for b in page.button if b.label.startswith("Confirm: approve")]
    check("V7: the email's Approve opens a page that shows the request and asks to confirm; nothing is decided yet",
          confirm and any(new["visit_id"] in m.value for m in page.markdown)
          and rows("site_visits.csv")[-1]["status"] == "pending" and not page.exception)
    if confirm:
        confirm[0].click().run()
    decisions = rows("decisions.csv")
    check("V7: Confirm approves the visit, says it came from the email, and records it via email",
          rows("site_visits.csv")[-1]["status"] == "approved"
          and any("answered with the buttons in the email" in s.value for s in page.success)
          and decisions and decisions[-1]["via"] == "email" and decisions[-1]["item_id"] == new["visit_id"], decisions)
    again = AppTest.from_file(str(HERE / "app.py"), default_timeout=TIMEOUT)
    again.query_params["approval"] = link
    again.run()
    check("V7: the same link again says the request is already approved, with no button to press",
          any("already approved" in i.value for i in again.info)
          and not any(b.label.startswith("Confirm") for b in again.button))
    bad = AppTest.from_file(str(HERE / "app.py"), default_timeout=TIMEOUT)
    bad.query_params["approval"] = "not-a-real-link"
    bad.run()
    went_back = False
    if not bad.exception and any("not valid" in e.value for e in bad.error):
        next(b for b in bad.button if b.label == "Open the Build Smart app").click().run()
        went_back = not bad.query_params.get("approval") and not any("not valid" in e.value for e in bad.error)
    check("V7: a wrong link gives a plain 'not valid' message, no crash, and a way back to the app", went_back)

    # Version 8: a question about the rules is answered from the rulebook, with its sources
    at.sidebar.radio(key="mode").set_value("🏠 Homeowner chat").run()
    gemini.queue = [call("rules_and_fees", question="Is a site visit free?"),
                    say("Site visits by your own project architect are included in the project cost, "
                        "so there is no extra fee.")]
    at.chat_input[0].set_value("Is a site visit free?").run()
    last = at.session_state["messages"][-1]
    rule_boxes = [e for e in at.expander if e.label.startswith(":material/menu_book: From the Build Smart rulebook")]
    check("V8: a rules question is answered from the rulebook, and the answer shows the sections it came from, "
          "without the words for the team",
          last["events"] and last["events"][0]["name"] == "rules_and_fees" and rule_boxes
          and any(m.value == "**Site visit cost**" for m in at.markdown)
          and not any(c.value.startswith("Source: ") for c in at.caption),   # 30 December 2026: where a rule comes from is for the team (admin panel)
          [e.label for e in at.expander])
    check("V8: 'What I did' says how many rulebook sections were read (phase 6: plain words)",
          any(re.search(r"Read \d+ rulebook sections?", m.value) for m in at.markdown))
    # 17 Dec 2026: the panel of a hire question
    hire_at = AppTest.from_file(str(HERE / "app.py"), default_timeout=TIMEOUT)
    hire_at.session_state["test_client"] = gemini
    hire_at.run()
    gemini.queue = [call("rules_and_fees", question="When can I hire an architect?"),
                    say("You can hire an architect after the meeting has taken place.")]
    hire_at.chat_input[0].set_value("When can I hire an architect?").run()
    panels = [e for e in hire_at.expander if e.label.startswith(":material/menu_book: From the Build Smart rulebook")]
    panel_words = [str(x.value) for p in panels for x in [*p.markdown, *p.caption]]
    check("Sources: the rulebook panel of a hire question shows the rule itself, no source line and no rule number",
          panel_words[0] == "**When hiring opens**" and not any("Source: " in w or re.search(r"\(app|\brule \d", w) for w in panel_words), panel_words)
    open_screen(at, ADMIN)   # phase 6: the search box is in the admin panel's About this app tab
    at.text_input(key="rulebook_trial").set_value("When can I hire an architect?").run()
    about = tab(at, "About this app")
    check("V8: 'About this app' tries a rulebook search without the chat, with each section's word score",
          any("When hiring opens" in m.value and "words" in m.value for m in about.markdown)
          and not at.exception, [m.value for m in about.markdown][-5:])
    # 17 Dec 2026: Chat steps, the team's debug view, shows each result exactly as Gemini received it
    about_words = [str(x.value) for x in [*about.markdown, *about.caption]] + [e.label for e in about.expander]
    check("Sources: the admin 'About this app' page shows the source line of a rulebook search",
          any(w.startswith("Source: ") for w in about_words), about_words[:20])
    raw = " ".join(j.proto.body for j in tab(at, "Chat steps").get("json"))
    check("Sources: Chat steps keeps the raw result as Gemini received it (the source lines are the rulebook's own)",
          "Build Smart app design (" in raw and "assistant rule 31" in raw, raw[:400])
    use_table = next((d.value for d in tab(at, "Overview").dataframe if list(d.value.columns) == ["What", "Today"]
                      and "Gemini calls" in d.value.to_string()), None)
    use = dict(use_table.values.tolist()) if use_table is not None else {}
    check("Phase 6: the admin Overview has its own line for the rulebook searches (0 here: embeddings are off, so "
          "the search box used keywords only and no Gemini call)",
          use.get("Rulebook searches", "").startswith("0 of "), use)
    open_screen(at, HOME)

    # Version 9: the examples fit today's demo, the architect confirms the meeting, the story note
    import architect
    import tools
    visits = rows("site_visits.csv")
    for v in visits:
        if v["visit_id"] == "V006":
            v.update(status="pending", date="2026-12-12")
    tools.write_rows("site_visits.csv", visits, list(visits[0]))
    fresh = AppTest.from_file(str(HERE / "app.py"), default_timeout=TIMEOUT)
    fresh.session_state["test_client"] = gemini
    fresh.run()
    helps = {b.label: b.proto.help for b in fresh.button if b.key and b.key.startswith("example")}
    check("V9: 'Who is free?' asks about the next weekday (demo date Wednesday 25 November: 26 November)",
          helps.get("Who is free?") == "Who is free at 10 AM on 26 November?", helps.get("Who is free?"))
    booked = tools.consultation_book("Saad Akbar", "Ahmed Mehmood", "16 December", "2 PM")
    architect.answer_consultation("Ahmed Mehmood", booked.get("consultation_id", ""), "accept")
    at.sidebar.radio(key="mode").set_value("📐 Architect side (demo)").run()
    log_in_architect(at, "Ahmed Mehmood")
    side_words = [str(x.value) for x in [*at.title, *at.header, *at.subheader, *at.markdown, *at.caption, *at.info,
                                         *at.warning, *at.error, *at.success]] + [e.label for e in at.expander]
    # UI task, C1: a section with nothing waiting is named in one line (test_ui.py checks the words inside each section)
    nothing = next((w for w in side_words if w.startswith("Nothing waiting: ")), "")
    check("The architect side names its sections with nothing waiting in one line, with agreements and reports",
          "agreements to send" in nothing and "site visits" in nothing, nothing)
    # Phase 5, part 2: C009 (Farah Javed, 2 December) is the demo's own meeting ahead with Ahmed Mehmood
    cid_held = booked.get("consultation_id")
    check("V9 (phase 9a): an accepted meeting ahead is listed under 'Coming meetings' with no Meeting held button "
          "before its start time",
          booked.get("ok") and any(e.label == "Coming meetings (2)" for e in at.expander)   # 30 December 2026: a closed list, nobody waits for them
          and not any(b.key == f"c_held_{cid_held}" for b in at.button)
          and any("The button comes at the meeting's start time." in c.value for c in at.caption), booked)
    check("V9 (phase 9a): before the confirmation, the homeowner's hire request is refused with the next step",
          "has not confirmed that the meeting was held"
          in tools.hiring_send_request("Saad Akbar", "Ahmed Mehmood", "House on 10 marla").get("error", ""))
    moved = rows("consultations.csv")
    for c in moved:
        if c["consultation_id"] == cid_held:
            c["date"] = "2026-11-24"   # the meeting has now been held: its start time has passed (today is 25 November)
    tools.write_rows("consultations.csv", moved, list(moved[0]))
    at.run()
    check("V9 (phase 9a): from the start time the Meeting held button shows", any(b.key == f"c_held_{cid_held}" for b in at.button))
    # Phase 9a (confirm step): the first press only asks; nothing is written until the architect confirms
    def saved_state():
        return (len(rows("meeting_confirmations.csv")), len(rows("notifications.csv")), len(rows("decisions.csv")),
                (WORK / "data" / "meeting_confirmations.csv").read_bytes())

    state_before = saved_state()
    at.button(key=f"c_held_{cid_held}").click().run()
    asked = check_setup.cards_on(at)
    check("Confirm step: the first press of Meeting held shows the card 'Was the meeting held?' with Saad Akbar and "
          "Tue, 24 Nov, and a Yes and a No button",
          [(c["title"], c["rows"]) for c in asked]
          == [("Was the meeting held?", [("Homeowner", "Saad Akbar"), ("Date", "Tue, 24 Nov")])]
          and any(b.key == f"c_held_yes_{cid_held}" for b in at.button)
          and any(b.key == f"c_held_no_{cid_held}" for b in at.button), asked)
    check("Confirm step: after the first press nothing is saved: no confirmation row, no notice, no decision, the file "
          "is byte for byte as it was, and the homeowner's hire request is still refused",
          saved_state() == state_before
          and "has not confirmed that the meeting was held"
          in tools.hiring_send_request("Saad Akbar", "Ahmed Mehmood", "House on 10 marla").get("error", ""))
    at.button(key=f"c_held_no_{cid_held}").click().run()
    check("Confirm step: 'No, not yet' saves nothing, the question is gone, and the Meeting held button is back",
          saved_state() == state_before and not check_setup.cards_on(at)
          and any(b.key == f"c_held_{cid_held}" for b in at.button))
    at.button(key=f"c_held_{cid_held}").click().run()
    check("Confirm step: pressing again asks again, and still nothing is saved", saved_state() == state_before
          and any(b.key == f"c_held_yes_{cid_held}" for b in at.button))
    at.button(key=f"c_held_yes_{cid_held}").click().run()
    written = [m for m in rows("meeting_confirmations.csv") if m["consultation_id"] == cid_held]
    check("Confirm step: only the confirm writes the row to meeting_confirmations.csv: exactly one, with the consultation "
          "id, who confirmed (Ahmed Mehmood) and when",
          len(rows("meeting_confirmations.csv")) == state_before[0] + 1 and len(written) == 1
          and written[0]["confirmed_by"] == "Ahmed Mehmood" and written[0]["confirmed_at"].startswith("2026-11-25")
          and not check_setup.cards_on(at), written)
    check("V9 (phase 9a): after the confirmation the consultation stays accepted, the homeowner is told, and "
          "nothing is left under 'Meetings to confirm'",
          next(c for c in rows("consultations.csv") if c["consultation_id"] == cid_held)["status"] == "accepted"
          and any("can now send a hire request" in m.value for m in at.success)
          and any(h.value == "Meetings to confirm (0)" for h in at.subheader)   # its card stays in its place and says what was done
          and any(e.label == "Coming meetings (1)" for e in at.expander))   # phase 5, part 2: C009 stays
    check("V9: after Meeting held, the homeowner's hire request goes through",
          tools.hiring_send_request("Saad Akbar", "Ahmed Mehmood", "House on 10 marla").get("ok") is True)
    # Review fix B10: the demo date belongs to one browser session. Two sessions of the same app:
    # one moves its demo date to a later day, the other still shows today (25 November here).
    later, other = (AppTest.from_file(str(HERE / "app.py"), default_timeout=TIMEOUT) for _ in range(2))
    for session in (later, other):
        session.session_state["test_client"] = gemini
        session.run()
    later.sidebar.radio(key="mode").set_value(ADMIN).run()
    check("Access: in a new session the admin panel asks for the admin login first and shows nothing else",
          any(t.value == "Admin panel" for t in later.title) and any(t.key == "login_pw_admin" for t in later.text_input)
          and not later.tabs and not later.dataframe)
    for session in (later, other):
        open_screen(session, ADMIN)
    later.date_input(key="demo_date_2026-11-25").set_value(date(2026, 12, 9)).run()
    other.run()

    def date_label(session):
        return next((e.label for e in session.expander if "Date in the app" in e.label), "")
    check("B10: two app sessions: one moves its demo date to 9 December, the other still shows 25 November",
          "09 Dec 2026" in date_label(later) and "25 Nov 2026" in date_label(other)
          and os.environ.get("BUILD_SMART_TODAY") == "2026-11-25", [date_label(later), date_label(other)])
    os.environ["BUILD_SMART_TODAY"] = "2026-11-25"
    MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September",
              "October", "November", "December"]
    fixed = os.environ.pop("BUILD_SMART_TODAY")
    yesterday = date.fromordinal(date.today().toordinal() - 1)
    (WORK / "data" / tools.DEMO_MARK).write_text(
        '{"day": "%s", "fingerprint": "used since"}' % yesterday.isoformat(), encoding="utf-8")
    story = AppTest.from_file(str(HERE / "app.py"), default_timeout=TIMEOUT)
    story.session_state["test_client"] = gemini
    story.run()
    open_screen(story, ADMIN)   # phase 4: the demo tools are in the admin panel
    check("V9: a demo used on an earlier day is kept, and the admin panel says how to start it again today",
          any(f"The demo story started on {yesterday.day} {MONTHS[yesterday.month - 1]}" in c.value
              and "Reset demo data" in c.value
              for c in story.caption)
          and any(c["consultation_id"] == booked["consultation_id"] for c in rows("consultations.csv")),
          [c.value for c in story.caption if "story" in c.value][:3])
    os.environ["BUILD_SMART_TODAY"] = fixed

    # Phase 5, part 2: files edited by hand (the 4 December demo). Every screen still opens, the example buttons
    # still work (app.py reads the date of Hamid Raza's waiting visit), and the admin panel's Data check lists
    # each file and row.
    def hand_edit(name, old, new):
        path = WORK / "data" / name
        text = path.read_text(encoding="utf-8")
        assert old in text, (name, old)
        path.write_text(text.replace(old, new, 1), encoding="utf-8")
    for source in check_setup.demo_csvs():
        shutil.copy(source, WORK / "data" / source.name)
    # Part 3: the 90-day rule reads by the story's day in .demo_day, so the clean copy starts without the marker the
    # V9 check above left (a day before the real date); then the story's date is the test date, 25 November.
    (WORK / "data" / tools.DEMO_MARK).unlink(missing_ok=True)
    hand_edit("site_visits.csv", "V006,P001,Hamid Raza,HO005,Mujtaba Saeed,AR001,2026-12-08", "V006,P001,Hamid Raza,HO005,Mujtaba Saeed,AR001,8th of Dec")
    hand_edit("consultations.csv", "C003,Ayesha Noor,HO003,Areeba Ahmad,AR015,2026-11-08", "C003,Ayesha Noor,HO003,Areeba Ahmad,AR015,31-02-2026")
    hand_edit("architects.csv", ",600,demo,yes,10,", ",abc,demo,yes,ten,")
    # Part 2b: 03/02/2027 could be read two ways; only 3 February is within 90 days of the app's date (25 November)
    hand_edit("consultations.csv", "C002,Usman Tariq,HO002,Ar. Fahad,AR003,2027-01-15", "C002,Usman Tariq,HO002,Ar. Fahad,AR003,03/02/2027")
    edited = AppTest.from_file(str(HERE / "app.py"), default_timeout=TIMEOUT)
    edited.session_state["test_client"] = gemini
    edited.run()
    helps = {b.label: b.proto.help for b in edited.button if b.key and b.key.startswith("example")}
    home_ok = not edited.exception and "Who is free?" in helps
    open_screen(edited, ARCHITECT)
    log_in_architect(edited, "Areeba Ahmad")
    architect_ok = not edited.exception
    open_screen(edited, ADMIN)
    shown = frames(edited, "Data check")
    check("Hand edit: with rows edited by hand (a visit date '8th of Dec', a consultation date 31-02-2026, a rate "
          "'abc'), the homeowner chat with its example buttons, the architect side and the admin panel open without "
          "an error, and the Data check tab lists each file, row and problem",
          home_ok and architect_ok and not edited.exception and "consultations.csv" in shown
          and "site_visits.csv" in shown and "architects.csv" in shown and "31-02-2026" in shown,
          [home_ok, architect_ok, [e.value for e in edited.exception][:2], shown[:600]])
    check("Part 2b: the Data check tab lists the date 03/02/2027 read as 3 February (90 days), and its Date readings "
          "table shows the activity log row",
          "03/02/2027" in shown and "90 days" in shown and "2027-02-03" in shown, shown[-800:])

    # Phase 6: Data check's "Restore missing reference files" copies only the missing reference files from demo_data
    consultations_before = (WORK / "data" / "consultations.csv").read_bytes()
    (WORK / "data" / "portfolios.csv").unlink()
    (WORK / "data" / "working_hours.csv").unlink()
    edited.run()
    restore_start = len(log_rows())
    check("Phase 6: Data check lists the two missing reference files and offers the restore button, behind a "
          "'Yes' box (the panel itself is behind the team password)",
          "The file is missing" in frames(edited, "Data check")
          and any(b.label == "Restore missing reference files" and b.disabled for b in edited.button),
          frames(edited, "Data check")[:400])
    edited.checkbox(key="restore_sure").check().run()
    next(b for b in edited.button if b.label == "Restore missing reference files").click().run()
    restored_rows = [r for r in log_rows()[restore_start:] if r["action"] == "restore_reference_files"]
    check("Phase 6: the restore copies exactly the missing files from demo_data, leaves the others as they are "
          "(the hand-edited architects.csv stays), says which, and logs it (admin, admin panel)",
          (WORK / "data" / "portfolios.csv").read_bytes() == (HERE / "demo_data" / "portfolios.csv").read_bytes()
          and (WORK / "data" / "working_hours.csv").read_bytes()
          == (HERE / "demo_data" / "working_hours.csv").read_bytes()
          and (WORK / "data" / "consultations.csv").read_bytes() == consultations_before
          and ",abc,demo,yes,ten," in (WORK / "data" / "architects.csv").read_text(encoding="utf-8")
          and any("working_hours.csv" in s.value and "portfolios.csv" in s.value for s in edited.success)
          and len(restored_rows) == 1 and restored_rows[0]["role"] == "admin"
          and restored_rows[0]["where"] == "admin panel" and "portfolios.csv" in restored_rows[0]["record"]
          and not edited.exception, restored_rows)
    check("Phase 6: one style: the restore's message has the success icon", *alerts_ok(edited))

    # Phase 5, part 3: a Gemini error in the middle of a turn says whether anything was saved (no connection, busy,
    # the daily limit), and stored text shows exactly as typed on the architect side and the admin panel.
    import markup
    try:   # the HTTP library google-genai uses (httpx2 in this version, httpx in older ones)
        import httpx2 as http_module
    except ImportError:
        import httpx as http_module
    for source in check_setup.demo_csvs():
        shutil.copy(source, WORK / "data" / source.name)
    (WORK / "data" / tools.DEMO_MARK).unlink(missing_ok=True)
    tools.ensure_slot_calendar()
    part3 = AppTest.from_file(str(HERE / "app.py"), default_timeout=TIMEOUT)
    part3.session_state["test_client"] = gemini
    part3.run()
    for who, error, kind, words in [
            ("Areeba Ahmad", http_module.ConnectError("[Errno 11001] getaddrinfo failed"), "no_network",
             "I could not answer because of a connection problem"),
            ("Shawal Khan", RuntimeError("503 UNAVAILABLE: pretend Gemini is busy"), "gemini_busy", "I could not answer just now")]:
        booking = dict(homeowner_name="Sara Khan", architect=who, date="2026-12-03", time="10:00 AM")
        before = len(rows("consultations.csv"))
        gemini.queue = [call("consultation_book", **booking),
                        say(f"I will book {who} on 3 December at 10:00 AM for Sara Khan. Shall I go ahead?")]
        part3.chat_input[0].set_value(f"I am Sara Khan. Book {who} on 3 December at 10 AM.").run()
        # the booking is saved, then Gemini fails (P30: tried once more at once; phase 9c: no connection gets a third try)
        gemini.queue = [call("consultation_book", **booking)] + [error] * (3 if kind == "no_network" else 2)
        next(b for b in part3.button if b.label == "Yes, go ahead").click().run()
        last = part3.session_state["messages"][-1]
        logged = list(csv.DictReader(open(WORK / "learning" / "errors.csv", encoding="utf-8")))[-1]
        check(f"Part 3: {kind} after the booking was saved: a kind message says the request was saved before the "
              f"error, the booking is there once, and errors.csv records {kind} (saved: yes, not for the team)",
              words in last["text"] and "saved before the error" in last["text"]
              and len(rows("consultations.csv")) == before + 1 and logged["type"] == kind
              and logged["saved_anything"] == "yes" and logged["needs_team"] == "no" and not part3.exception,
              (last["text"], logged))
    gemini.queue = [agent.DailyLimitReached("Gemini's free daily limit is used up for every model. Try again after that.")]
    part3.chat_input[0].set_value("What shall I ask the architect first? I am Sara Khan.").run()
    last = part3.session_state["messages"][-1]
    check("Part 3: the daily limit gives its own kind message (try again tomorrow) and says nothing was saved",
          "free limit for today" in last["text"] and "Nothing was saved" in last["text"] and not part3.exception,
          last["text"])
    gemini.queue = [agent.DailyLimitReached("Gemini's free daily limit is used up for every model. Try again after that.")]
    part3.chat_input[0].set_value("What is the status of my project?").run()
    last = part3.session_state["messages"][-1]
    check("Part 3: the status comes from the records, so it is answered also when the free limit of the day is used up",
          "Now it is Shawal Khan's turn." in last["text"].replace("\u00a0", " ") and "free limit" not in last["text"] and not part3.exception, last["text"])
    open_screen(part3, ADMIN)
    check("Part 3: the admin panel's Errors tab shows the no_network error", "no_network" in frames(part3, "Errors"))

    # Stored text with Markdown in it: a homeowner name and a hire request note (as typed in the chat)
    name = "Kamal *Shah* $x$"
    note = "Ali & Sons **APPROVED** [pay here](https://example.com) $5 :red[urgent] Plot #12, 5*10 marla"
    hand_edit("hire_requests.csv", "H003,Kamal Shah,HO007,Misbahud Din,AR008,Two new classrooms for a school building,Peshawar,pending",
              f'H003,{name},HO007,Misbahud Din,AR008,"{note}",Peshawar,pending')
    part3.run()
    warnings = [w.value for w in part3.warning]
    check("Part 3: the admin panel shows a stored homeowner name exactly as typed ('Kamal *Shah* $x$'), never as "
          "Markdown (no italics, no LaTeX)",
          any(markup.screen_text(name) in w for w in warnings) and not any(name in w for w in warnings), warnings)
    open_screen(part3, ARCHITECT)
    log_in_architect(part3, "Misbahud Din")
    texts = [str(e.value) for e in [*part3.markdown, *part3.caption, *part3.info, *part3.success, *part3.warning]]
    with_note = [t for t in texts if "pay here" in t]
    check("Part 3: the architect side shows a stored hire note exactly as typed ('Ali & Sons', 'Plot #12, 5*10 "
          "marla'): its link, bold, $ and :red[...] are escaped, so they are text, not Markdown",
          with_note and all(markup.screen_text(note) in t for t in with_note)
          and any(markup.screen_text(name) in t for t in texts) and not part3.exception, with_note)

    # Phase 8a: the limits on Gemini use. Past a limit the homeowner's message is refused before Gemini; the admin
    # Overview shows today's Gemini use; the architect side and the admin panel are never limited (no Gemini there).
    import limits
    for source in check_setup.demo_csvs():
        shutil.copy(source, WORK / "data" / source.name)
    (WORK / "data" / tools.DEMO_MARK).unlink(missing_ok=True)
    tools.ensure_slot_calendar()
    limits.usage_path().unlink(missing_ok=True)
    os.environ[limits.MESSAGES_PER_HOUR] = "1"
    p8 = AppTest.from_file(str(HERE / "app.py"), default_timeout=TIMEOUT)
    p8.session_state["test_client"] = gemini
    p8.run()
    log_start = len(log_rows())
    gemini.queue = [with_usage(call("find_architects", city="Peshawar"), 1000, 50),
                    with_usage(say("Here are the architects in Peshawar."), 1200, 80)]
    p8.chat_input[0].set_value("Show me the architects you have in Peshawar, please.").run()
    first = p8.session_state["messages"][-1]["text"]
    never = say("Should never be asked.")
    gemini.queue = [never]
    p8.chat_input[0].set_value("And the architects in Lahore?").run()
    last = p8.session_state["messages"][-1]
    os.environ[limits.MESSAGES_PER_HOUR] = "1000000"
    check("Phase 8a: with a limit of 1 message an hour, the 1st message is answered and the 2nd is refused before "
          "Gemini, kindly and in all three languages, with when to send it again (no rating buttons)",
          first == "Here are the architects in Peshawar." and gemini.queue == [never]
          and "Sorry, this chat" in last["text"] and "Maazrat" in last["text"] and "معذرت" in last["text"]
          and "in about 1 hour" in last["text"] and "prompt" not in last and not p8.exception, (first, last))
    gemini.queue = []
    open_screen(p8, ADMIN)
    use_table = next((d.value for d in tab(p8, "Overview").dataframe if list(d.value.columns) == ["What", "Today"]
                      and "Gemini calls" in d.value.to_string()), None)
    use = dict(use_table.values.tolist()) if use_table is not None else {}
    check("Phase 8a: the admin Overview shows today's Gemini use: 1 message, 2 Gemini calls, 2,200 tokens in, 130 out, "
          "2,330 in all, and 1 message refused by a limit",
          use.get("Messages sent to the assistant") == "1" and use.get("Gemini calls", "").startswith("2 of ")
          and use.get("Tokens in (prompt)") == "2,200" and use.get("Tokens out (answers)") == "130"
          and use.get("Tokens in all") == "2,330" and use.get("Messages refused by a limit") == "1"
          and any("midnight US Pacific time" in c.value for c in p8.caption), use)
    used_rows = [r for r in log_rows()[log_start:] if r["action"] == "gemini_use"]
    check("Phase 8a: the message's Gemini use is one row of the activity log (role system), only numbers",
          len(used_rows) == 1 and used_rows[0]["role"] == "system"
          and used_rows[0]["reason"] == "2 calls; 2200 in, 130 out, 2330 tokens", used_rows)
    for limit_name in limits.SETTING_NAMES:   # every limit at 0: no Gemini call and no message at all
        os.environ[limit_name] = "0"
    open_screen(p8, ARCHITECT)
    log_in_architect(p8, "Misbahud Din")
    p8.button(key="h_ok_H003").click().run()
    check("Phase 8a: with every limit at 0, the architect side still opens and Accept on a hire request still works",
          next(h for h in rows("hire_requests.csv") if h["request_id"] == "H003")["status"] == "accepted"
          and not p8.exception)
    open_screen(p8, ADMIN)
    overview_ok = any("Log intact" in c.value for c in p8.caption) and not p8.exception   # UI task: one small line, no box
    p8.checkbox(key="reset_sure").check().run()
    next(b for b in p8.button if b.label == "Reset demo data").click().run()
    check("Phase 8a: with every limit at 0, the admin panel still opens, its Overview shows and the demo reset works",
          overview_ok and any("back to its starting state" in s.value for s in p8.success) and not p8.exception)
    check("Phase 8a: the demo reset does not reset today's Gemini use",
          limits.today()["messages"] == 1 and limits.today()["calls"] == 2)
    open_screen(p8, HOME)
    gemini.queue = [never]
    p8.chat_input[0].set_value("Show me the architects you have in Lahore, please.").run()
    last = p8.session_state["messages"][-1]
    check("Phase 8a: with the daily limit at 0, the homeowner's message is refused before Gemini, saying when",
          gemini.queue == [never] and "free Gemini requests for today" in last["text"]
          and "Pakistan time" in last["text"] and not p8.exception, last["text"])
    for limit_name in limits.SETTING_NAMES:
        os.environ[limit_name] = "1000000"

    # Phase 8a guards: the guards on the screen. Each check was run on the code before this phase first.
    for source in check_setup.demo_csvs():
        shutil.copy(source, WORK / "data" / source.name)
    (WORK / "data" / tools.DEMO_MARK).unlink(missing_ok=True)
    tools.ensure_slot_calendar()
    limits.usage_path().unlink(missing_ok=True)
    guard_log = WORK / "logs" / "guard_log.csv"
    guard_log.unlink(missing_ok=True)
    g8 = AppTest.from_file(str(HERE / "app.py"), default_timeout=TIMEOUT)
    g8.session_state["test_client"] = gemini
    g8.run()
    # Phase 8b (changed 8a test): the guard log and the limits are keyed by the limit key (12 hex digits), no longer by the
    # chat id, which is now the 32-digit key in the page link and is never logged.
    chat_id = g8.session_state["limit_key"] if "limit_key" in g8.session_state else ""
    gemini.queue = [say("Your CNIC 35202-1234567-1 is saved. <script>alert(1)</script> ![evil](plan.png) "
                        "See [the plan](javascript:alert(2)).")]
    g8.chat_input[0].set_value("Hello, my phone is 0300-1234567. What can you do?").run()
    shown_8g = g8.session_state["messages"]
    guard_rows_8g = list(csv.DictReader(open(guard_log, encoding="utf-8"))) if guard_log.exists() else []
    check("Phase 8a guards: the homeowner's phone number is hidden on the screen and in what the page keeps (the "
          "message, the rating prompt)", "0300" not in str(shown_8g) and "[phone hidden]" in shown_8g[-2]["text"]
          and "[phone hidden]" in shown_8g[-1].get("prompt", "") and not g8.exception, shown_8g)
    check("Phase 8a guards: a reply with a CNIC number, a script tag, an image and a link shows as plain words: the number "
          "is hidden, no tag, no image, no web address, and the screen has no script",
          "35202" not in shown_8g[-1]["text"] and "[CNIC hidden]" in shown_8g[-1]["text"]
          and "<script" not in shown_8g[-1]["text"] and "plan.png" not in shown_8g[-1]["text"] and "javascript" not in shown_8g[-1]["text"]
          and "the plan" in shown_8g[-1]["text"] and "<script" not in all_markdown(g8) and not g8.exception, shown_8g[-1])
    check("Phase 8a guards: the guard log of this chat holds the chat's own id from the session (not a name), and rows for "
          "redact and safe reply; no number or word of the message is in it",
          chat_id and re.fullmatch(r"[0-9a-f]{12}", chat_id) and {r["chat_id"] for r in guard_rows_8g} == {chat_id}
          and {"redact", "safe reply"} <= {r["guard"] for r in guard_rows_8g}
          and "0300" not in str(guard_rows_8g) and "plan.png" not in str(guard_rows_8g), guard_rows_8g)
    # the burst limit: on for this check only, 2 messages in 10 seconds
    os.environ.pop("BUILD_SMART_TEST_NO_BURST", None)
    BURST = "BUILD_SMART_MESSAGES_PER_10_SECONDS"   # the same name as limits.MESSAGES_PER_10_SECONDS
    os.environ[BURST] = "2"
    limits.usage_path().unlink(missing_ok=True)
    g9 = AppTest.from_file(str(HERE / "app.py"), default_timeout=TIMEOUT)
    g9.session_state["test_client"] = gemini
    g9.run()
    answers_8g = []
    for number in range(3):
        gemini.queue = [say("Hello! I can help you find an architect.")]
        g9.chat_input[0].set_value("Hello, what can you do?").run()
        answers_8g.append(g9.session_state["messages"][-1]["text"])
    never_8g = say("Should never be asked.")
    gemini.queue = [never_8g]
    g9.chat_input[0].set_value("Hello again, what can you do?").run()
    refused_8g = g9.session_state["messages"][-1]["text"]
    os.environ["BUILD_SMART_TEST_NO_BURST"] = "1"
    os.environ[BURST] = "1000000"
    check("Phase 8a guards: with the burst limit on (2 messages in 10 seconds), the 3rd message of a chat is refused before "
          "Gemini, kindly and in all three languages, and the screen shows no error",
          answers_8g[:2] == ["Hello! I can help you find an architect."] * 2 and gemini.queue == [never_8g]
          and all(w in answers_8g[2] for w in ("very fast", "tezi se", "تیزی")) and "very fast" in refused_8g
          and not g9.exception, answers_8g)
    check("Phase 8a guards: the refused message is one 'message limit' row of the guard log, under the chat's id",
          [r["detail"] for r in csv.DictReader(open(guard_log, encoding="utf-8")) if r["guard"] == "message limit"] if guard_log.exists() else []
          == ["burst limit"] * 2, (guard_log.read_text(encoding="utf-8")[-400:] if guard_log.exists() else "no guard log"))
    gemini.queue = []
    limits.usage_path().unlink(missing_ok=True)

    # Phase 9b: the Gemini review of 9 December 2026. Each check was run on the code before the fix first.
    for source in check_setup.demo_csvs():
        shutil.copy(source, WORK / "data" / source.name)
    (WORK / "data" / tools.DEMO_MARK).unlink(missing_ok=True)
    tools.ensure_slot_calendar()
    # F2: every setting named in .env.example comes from the Streamlit secrets too (not only the key and password).
    for name in ("APP_URL", "EMAIL_ADDRESS"):
        os.environ.pop(name, None)
    f2 = AppTest.from_file(str(HERE / "app.py"), default_timeout=TIMEOUT)
    f2.secrets["APP_URL"] = "https://build-smart-demo.example.invalid"
    f2.secrets["EMAIL_ADDRESS"] = "demo-account@example.invalid"
    f2.session_state["test_client"] = gemini
    f2.run()
    from_secrets = {name: os.environ.pop(name, None) for name in ("APP_URL", "EMAIL_ADDRESS")}
    check("Phase 9b (F2): APP_URL and EMAIL_ADDRESS in the Streamlit secrets reach the app's settings",
          from_secrets == {"APP_URL": "https://build-smart-demo.example.invalid",
                           "EMAIL_ADDRESS": "demo-account@example.invalid"} and not f2.exception, from_secrets)

    # F7: two bookings in one Gemini answer: one card, and Yes books exactly the booking on the card.
    slot_areeba = tools.find_architects_free_times(architect="Areeba Ahmad", limit=0)["free_slots"][0]
    slot_ahmed = tools.find_architects_free_times(architect="Ahmed Mehmood", limit=0)["free_slots"][0]
    book_areeba = dict(homeowner_name="Zara Khan", architect="Areeba Ahmad", date=slot_areeba["date"],
                       time=slot_areeba["time"])
    book_ahmed = dict(homeowner_name="Zara Khan", architect="Ahmed Mehmood", date=slot_ahmed["date"],
                      time=slot_ahmed["time"])
    both = types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(role="model", parts=[
        types.Part(function_call=types.FunctionCall(**dict(zip(("name", "args"), as_tool("consultation_book", book_areeba))))),
        types.Part(function_call=types.FunctionCall(**dict(zip(("name", "args"), as_tool("consultation_book", book_ahmed)))))]))])
    f7 = AppTest.from_file(str(HERE / "app.py"), default_timeout=TIMEOUT)
    f7.session_state["test_client"] = gemini
    f7.run()
    gemini.queue = [both, say("Shall I book it?")]
    f7.chat_input[0].set_value("I am Zara Khan. Book Areeba Ahmad or Ahmed Mehmood, whoever is free first.").run()
    shown = card(f7).get("Architect", "")
    gemini.queue = [call("consultation_book", **book_ahmed), say("Done.")]
    next(b for b in f7.button if b.label == "Yes, go ahead").click().run()
    zara = [c for c in rows("consultations.csv") if c["homeowner_name"] == "Zara Khan"]
    check("Phase 9b (F7): the card shows one booking, and Yes saves exactly that one",
          len(zara) == 1 and zara[0]["architect"] in shown
          and ("Ahmed Mehmood" in shown) != ("Areeba Ahmad" in shown) and not f7.exception, (shown, zara))

    # F13: an error with a secret in its text: the Chat steps notes never show the secret.
    fake_key = "AIza" + "Sy" + "X" * 33   # looks like a Gemini key; not a real one
    gemini.queue = [RuntimeError(f"pretend bug with {fake_key} and admin_password=mysecret123")]
    f7.chat_input[0].set_value("What are my requests? I am Zara Khan.").run()
    notes = " ".join(f7.session_state["messages"][-1].get("notes") or [])
    open_screen(f7, ADMIN)
    steps_text = " ".join(m.value for m in tab(f7, "Chat steps").markdown)
    check("Phase 9b (F13): the developer note of an error and the Chat steps tab hold no key or password",
          "Error for the developer" in notes and "AIza" not in notes + steps_text
          and "mysecret123" not in notes + steps_text and not f7.exception, (notes[-200:], steps_text[-200:]))

    phase_8b(gemini)

    # Phase 7a-2: a call the schema check refused has no action yet, so it has no step. "What I did" still says what
    # it was about in plain words.
    no_step = AppTest.from_file(str(HERE / "app.py"), default_timeout=TIMEOUT)
    no_step.session_state["test_client"] = gemini
    no_step.run()
    gemini.queue = [call("find_architects", architect="Ar. Fahad"),
                    say("Would you like to see their free times or their past work?")]
    no_step.chat_input[0].set_value("Tell me about Ar. Fahad.").run()
    shown = homeowner_text(no_step)
    check("Phase 7a-2: a call refused for a missing action says 'Find an architect: not done', not 'A step'",
          "Find an architect: not done" in shown.replace("\\", "") and "A step" not in shown
          and "find_architects" not in shown and not no_step.exception, shown[-400:])

    # Phase 9b: after 5 wrong passwords the login waits 5 minutes, with the same plain words for every failure. Last,
    # because the wrong tries count in every session.
    locked_out = AppTest.from_file(str(HERE / "app.py"), default_timeout=TIMEOUT)
    locked_out.session_state["test_client"] = gemini
    locked_out.run()
    locked_out.sidebar.radio(key="mode").set_value(ARCHITECT).run()
    told = []
    for _ in range(5):
        locked_out.text_input(key="login_who_architect").input("areeba.ahmad")
        locked_out.text_input(key="login_pw_architect").input("not the password")
        locked_out.button(key="FormSubmitter:login_form_architect-Log in").click().run()
        told.append([e.value for e in locked_out.error])
    check("Phase 9b: five wrong passwords: the first four get the plain message, the fifth says to wait 5 minutes",
          all(t == [accounts.WRONG] for t in told[:4]) and told[4] and "wait 5 minutes" in told[4][0] and not locked_out.exception,
          told)
    locked_out.text_input(key="login_who_architect").input("areeba.ahmad")
    locked_out.text_input(key="login_pw_architect").input(check_setup.test_password("AR015"))
    locked_out.button(key="FormSubmitter:login_form_architect-Log in").click().run()
    check("Phase 9b: during the wait even the right password is refused, and the screen stays locked",
          any("wait" in e.value for e in locked_out.error) and any(t.key == "login_pw_architect" for t in locked_out.text_input),
          [e.value for e in locked_out.error])
    check("Phase 6: one style: the login messages have their kind's icon", *alerts_ok(locked_out))
    finish()


if __name__ == "__main__":
    import console
    console.utf8_output()   # phase 5: emoji and Urdu also through a pipe on Windows
    main()
