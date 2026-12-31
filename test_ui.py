# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
The UI task of 22 December 2026 (the evening before the class demo): looks and screen texts only. No Gemini, no API key, only
made-up data in temporary copies.

    uv run test_ui.py

Part A: texts that were wrong or confused a visitor. Part B: the homeowner screen and the sidebar, with one icon set and times
as people say them. Part C: the architect side. Part D: the admin panel. The checks were run on the code before each part first.
"""
import os
import re
import sys
import tomllib
from datetime import timedelta
from pathlib import Path

import console

console.utf8_output()
HERE = Path(__file__).parent
import check_setup  # noqa: E402

work = check_setup.isolate("ui")
os.environ["BUILD_SMART_TODAY"] = "2026-11-25"
os.environ["BUILD_SMART_TEST_NO_BURST"] = "1"
os.environ["BUILD_SMART_EMBEDDINGS"] = "off"
os.environ["GEMINI_API_KEY"] = ""

import accounts  # noqa: E402
import activity  # noqa: E402
import alerts  # noqa: E402
import architect  # noqa: E402
import friendly_time  # noqa: E402
import learning  # noqa: E402
import limits  # noqa: E402
import markup  # noqa: E402
import tools  # noqa: E402
import updates  # noqa: E402
import waiting  # noqa: E402
import streamlit  # noqa: E402
from google.genai import types  # noqa: E402
from streamlit.testing.v1 import AppTest  # noqa: E402

learning.LEARNING_DIR = work / "learning"
os.environ["ADMIN_USERNAME"] = "admin"
passed = failed = 0
HOME, ARCH, ADMIN = "🏠 Homeowner chat", "📐 Architect side (demo)", "🛠️ Admin panel"


def yes(title, condition, info=None):
    global passed, failed
    good = bool(condition)
    passed += good
    failed += not good
    print(("PASS " if good else "FAIL ") + title)
    if not good and info is not None:
        print("     got:", str(info)[:900])


def group(title):
    print(f"\n== {title}")


class Quiet:
    """A pretend Gemini that is never asked in these checks."""
    def __init__(self):
        self.models = self

    def generate_content(self, model, contents, config):
        raise RuntimeError("503 UNAVAILABLE: this check never calls Gemini")


def app(slots=None, mode=None, client=True):
    """The real app.py, with the logins of the session set as given ({"admin": ("admin", "admin")})."""
    at = AppTest.from_file(str(HERE / "app.py"), default_timeout=300)
    if client:
        at.session_state["test_client"] = Quiet()
    if slots:
        at.session_state["logins"] = {role: check_setup.slot(accounts.Identity(role, i, n)) for role, (i, n) in slots.items()}
    if mode:
        at.session_state["mode"] = mode
    return at.run()


TEXTS = ("title", "header", "subheader", "markdown", "caption", "info", "error", "warning", "success", "text")
WIDGETS = ("button", "text_input", "text_area", "selectbox", "multiselect", "radio", "checkbox", "toggle", "number_input",
           "slider", "date_input", "download_button", "link_button")


def words(at) -> list[str]:
    """Every text a person can read on the page: the texts, the labels, the tooltips, the options and the hints."""
    found = [str(e.value) for kind in TEXTS for e in at.get(kind)]
    found += [box.label for kind in ("expander", "tab") for box in at.get(kind)]
    for kind in WIDGETS:
        for w in at.get(kind):
            found += [getattr(w, "label", "") or "", str(getattr(w.proto, "help", "") or ""),
                      str(getattr(w.proto, "placeholder", "") or "")]
            found += [str(o) for o in getattr(w, "options", None) or []]
    return [w.replace("\\", "") for w in found if w]


def captions(at) -> str:
    return "\n".join(c.value.replace("\\", "") for c in at.caption)


def seen(text) -> str:
    """What a reader sees: no Markdown backslashes, no direction marks, ordinary spaces."""
    return re.sub("[\u2066-\u2069\u200f]", "", str(text)).replace("\\", "").replace("\u00a0", " ")


def tab(at, label):
    return next(t for t in at.tabs if t.label == label)


OWNER = accounts.homeowner_list()[0]
DRAWER = next(a for a in accounts.roster() if a["architect_id"] == "AR001")
HOME_SLOT = {"homeowner": (OWNER["homeowner_id"], OWNER["name"])}
ARCH_SLOT = {"architect": (DRAWER["architect_id"], DRAWER["architect"])}
ADMIN_SLOT = {"admin": ("admin", "admin")}
activity.ensure_log()

# =====================================================================================================================
group("A1: Activity says what is true since the login")
admin = app(ADMIN_SLOT, ADMIN)
note = captions(tab(admin, "Activity"))
yes("the Activity tab says that names come from the login, and no longer that they are only typed and not checked",
    "comes from the login" in note and "not checked" not in note and "phase" not in note.lower(), note)
with accounts.acting(accounts.Identity("homeowner", OWNER["homeowner_id"], OWNER["name"])):
    tools.consultation_list()
last = activity.rows()[-1]
yes("and it is true: a homeowner's step is logged with the name and the account ID of the login",
    (last["name"], last["account_id"]) == (OWNER["name"], OWNER["homeowner_id"]), last)

group("A2: Demo tools has no box of things that do not work")
demo = tab(admin, "Demo tools")
yes("no 'Account actions' box, no disabled button and no word about the instructor",
    not any("Account actions" in m.value for m in demo.markdown) and not any(b.label == "Suspend an account" for b in admin.button)
    and "instructor" not in " ".join(words(admin)).lower(), [m.value for m in demo.markdown])
yes("the demo date, the reset and the email outbox are still there",
    any((d.key or "").startswith("demo_date_") for d in admin.date_input) and any(b.label == "Reset demo data" for b in admin.button)
    and any("email outbox" in m.value for m in demo.markdown), [m.value for m in demo.markdown])

group("A3: the architect side speaks about itself, not about another app")
side = app(ARCH_SLOT, ARCH)
yes("the page says what it is for, and that no AI works on it",
    "Answer requests, confirm meetings, send agreements and write site visit reports. No AI works on this page: every decision "
    "is yours." in captions(side), captions(side)[:400])


def part(section, *items):
    """One section of the architect side drawn alone, with the items given."""
    def script():
        import streamlit as st
        import architect_page
        getattr(architect_page, st.session_state["section"])("An architect", *st.session_state["items"])
    at = AppTest.from_function(script, default_timeout=300)
    at.session_state["section"], at.session_state["items"] = section, items
    return at.run()


HIRE = {"request_id": "H900", "homeowner_name": "A person", "project_note": "House on 5 marla", "project_city": "Lahore",
        "created_at": "2026-11-20 09:00"}
VISIT = {"visit_id": "V900", "homeowner_name": "A person", "architect": "An architect", "status": "pending", "purpose": "Steel check", "date": "2026-11-20", "time": "10:00 AM",
         "duration_hours": "2", "created_at": "2026-11-18 09:00", "notes": ""}
yes("Agreements to send: 'Send the agreement PDF, the project price and a note. ...'",
    "Send the agreement PDF, the project price and a note. The homeowner reads it in the chat and accepts or rejects it."
    in captions(part("agreements_section", [HIRE])), captions(part("agreements_section", [HIRE])))
approved = part("visits_section", [{**VISIT, "status": "approved", "project_id": "P900", "architect_id": "AR900"}])
yes("an approved visit whose day has come: 'The day of the visit has come. A person waits for your report.'",
    any(seen(m.value) == "The day of the visit has come. A person waits for your report." for m in approved.markdown) and not approved.exception, approved.exception)

group("A4: the Overview and the Waiting tab show the same waiting time")
late = [w for w in waiting.items() if w["kind"] == "site visit" and w["late"]]
lines = activity.needs_attention()
yes("a late site visit request: the Overview's line ends with the age that the Waiting tab shows, not with '48 hours'",
    late and all(any(line.startswith(w["id"] + ":") and line.endswith(f"for {waiting.age_text(w['age_hours'])}.") for line in lines)
                 for w in late) and not any("for 48 hours" in line for line in lines), (late, lines))
real_moment = tools.current_moment
tools.current_moment = lambda: real_moment() + timedelta(days=27)
try:
    much_later, listed = activity.needs_attention(), {w["id"]: waiting.age_text(w["age_hours"]) for w in waiting.items()}
finally:
    tools.current_moment = real_moment
yes("27 days later both have grown to the same number (30 days and some hours)",
    late and all(listed[w["id"]].startswith("30 days") and any(listed[w["id"]] in line for line in much_later) for w in late),
    (listed, much_later))

group("A5: Records says where a held meeting is recorded")
records = tab(admin, "Records")
yes("with consultations.csv open there is the line about meeting_confirmations.csv",
    "Meetings held are recorded in meeting_confirmations.csv." in captions(records), captions(records))
admin.selectbox(key="record_file").set_value("agreements.csv").run()
yes("with another file open the line is not there",
    "Meetings held are recorded" not in captions(tab(admin, "Records")), captions(tab(admin, "Records")))

group("A6: no team words on a screen that a visitor can see")
TEAM = re.compile(r"\bphase \d|instructor|the real app\b|like the app's", re.I)
PATHS = re.compile(r"\.env\b|\.py\b|\.csv\b|\.toml\b|uv run|\b(?:data|demo_data|learning|outbox|logs|rules|reports|agreements)/", re.I)
os.environ["ADMIN_PASSWORD_HASH"] = ""
must_change = AppTest.from_file(str(HERE / "app.py"), default_timeout=300)
must_change.session_state["test_client"] = Quiet()
must_change.session_state["logins"] = check_setup.slots(
    accounts.Identity("homeowner", OWNER["homeowner_id"], OWNER["name"]), must_change=True)
visitor = {"the login and sign-up": app(), "the architect login": app(mode=ARCH), "the admin login (not set up)": app(mode=ADMIN),
           "the new password screen": must_change.run(), "the start screen": app(HOME_SLOT),
           "the start screen without a key": app(HOME_SLOT, client=False), "the architect side": side}
for where, at in visitor.items():
    found = [w[:160] for w in words(at) if TEAM.search(w) or PATHS.search(w)]
    yes(f"{where}: no phase number, 'instructor', other app, file path or command",
        words(at) and not found and not at.exception, found or at.exception)
yes("the missing key and the missing admin login are still warnings that say what is wrong and who can fix it",
    any("Gemini key is missing" in w.value and "README" in w.value for w in visitor["the start screen without a key"].warning)
    and any("admin login is not set up" in w.value and "README" in w.value for w in visitor["the admin login (not set up)"].warning),
    [w.value for at in visitor.values() for w in at.warning])
for name in ("sent", "outbox", "failed"):
    import architect_page
    yes(f"the email line of a site visit request ({name}) names no file", not PATHS.search(architect_page.EMAIL_LINE[name]),
        architect_page.EMAIL_LINE[name])
unsaved = app(HOME_SLOT)
unsaved.session_state["messages"] = [{"role": "user", "text": "Hello"},
                                     {"role": "assistant", "text": "Hello.", "prompt": "Hello", "rating": "up", "saved": False}]
unsaved.run()
yes("a rating that could not be saved is said without a folder name",
    any("could not be saved" in c.value for c in unsaved.caption) and not any(PATHS.search(w) or "folder" in w for w in words(unsaved)),
    captions(unsaved)[:300])
found = [w[:160] for w in words(admin) if TEAM.search(w)]
yes("the admin panel: file names may stay, but no phase number, 'instructor' or other app", not found, found)


# =====================================================================================================================
LANGUAGES = ("english", "roman_urdu", "urdu_script")
TYPED = {"english": "I need an architect", "roman_urdu": "mujhe architect chahiye aur main kal ka waqt chahta hoon",
         "urdu_script": "مجھے ایک آرکیٹیکٹ چاہیے"}
EMOJI = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF\u23E9-\u23FF\u2139\uFE0F]")


def speaks(at, language):
    """The chat is in this language: what the person typed last."""
    at.session_state["history"] = [types.Content(role="user", parts=[types.Part(text=TYPED[language])])]
    return at.run()


def walk(node, around=()):
    """(element, the blocks around it) for every element under a part of the page, in the order it is shown."""
    yield node, around
    for child in getattr(node, "children", {}).values():
        yield from walk(child, (*around, node))


def key_of(node) -> str:
    return str(getattr(getattr(node, "proto", None), "id", "") or "")


def box(at, key):
    return next((node for node, _ in walk(at._tree) if key_of(node).endswith("-" + key)), None)


def lines_of(node) -> list[str]:
    return [seen(e.value) for e, _ in walk(node) if type(e).__name__ in ("Markdown", "Caption")] if node else []


def icons(at) -> list[str]:
    """Every icon on the page that is not part of a text: of messages, buttons, boxes, toasts and chat messages."""
    found = [getattr(e.proto, "icon", "") for kind in ("info", "error", "warning", "success", "button", "download_button", "toast")
             for e in at.get(kind)]
    found += [getattr(e.proto, "icon", "") for e in at.expander] + [m.avatar for m in at.chat_message]
    return [i for i in found if i]


group("B, on all screens: a time is said as people say it, in the person's language; the saved data stays")
try:
    import friendly_time
except ImportError:   # the code before Part B
    friendly_time = None
wanted = {"english": ["Today, 1:03 PM", "Yesterday, 5:00 PM", "9 Nov, 5:00 PM", "9 Nov 2025, 8:05 AM", "Today", "soon"],
          "roman_urdu": ["Aaj, 1:03 PM", "Guzishta kal, 5:00 PM", "9 Nov, 5:00 PM", "9 Nov 2025, 8:05 AM", "Aaj", "soon"],
          "urdu_script": ["آج، 1:03 PM", "گزشتہ کل، 5:00 PM", "9 نومبر، 5:00 PM", "9 نومبر 2025، 8:05 AM", "آج", "soon"]}
saved = ["2026-11-25 13:03", "2026-11-24 17:00", "2026-11-09 17:00", "2025-11-09 08:05:33", "2026-11-25 00:00", "soon"]
for language in LANGUAGES:
    got = [friendly_time.moment(t, language) for t in saved] if friendly_time else None
    yes(f"{language}: today, yesterday, a day this year, a day of another year, a day without its hour, a text that is no time",
        got == wanted[language], got)
appointments = {"english": "Wed, 2 Dec at 10:00 AM", "roman_urdu": "Budh, 2 Dec, 10:00 AM", "urdu_script": "بدھ، 2 دسمبر، 10:00 AM"}
got = {name: friendly_time.appointment("2026-12-02", "10:00 AM", name) for name in LANGUAGES} if friendly_time else None
yes("a meeting's day and time have the form of the Yes card in the three languages", got == appointments, got)
yes("the admin tables' time can be sorted and has no seconds",
    friendly_time and friendly_time.sortable("2026-11-09T17:00:33") == "2026-11-09 17:00")
soon_alert = {"kind": "meeting_soon", "values": {"a": "Ar. Fahad", "day": "2026-12-02", "time": "10:00 AM", "cid": "C900"}}
got = {name: seen(alerts.text(soon_alert, name)) for name in LANGUAGES}
yes("Needs attention says a meeting's day in the person's language too", all(appointments[n] in got[n] for n in LANGUAGES), got)

group("B1: above the chat only the 3 newest unread updates, one line each with the time at the end")
tools.reset_demo_data(move_to_today=True)
me = accounts.Identity("homeowner", OWNER["homeowner_id"], OWNER["name"])
about = {"homeowner_name": OWNER["name"], "homeowner_id": OWNER["homeowner_id"], "architect": DRAWER["architect"],
         "architect_id": DRAWER["architect_id"]}
updates.mark_all_read(me)
for event in ("consultation_rejected", "consultation_accepted", "meeting_held", "hire_accepted", "agreement_sent"):
    updates.emit(event, about, when="2026-12-02 at 10:00 AM", cid="C900", hid="H900", aid="A900", fee="900,000", timeline="4 months")
times = {"consultation_rejected": "2026-11-08 09:00", "consultation_accepted": "2026-11-09 17:00", "meeting_held": "2026-11-09 18:30",
         "hire_accepted": "2026-11-24 17:00", "agreement_sent": "2026-11-25 13:03"}
rows = tools.read_rows("notifications.csv")
for r in rows:
    if r["event"] in times and r["to_id"] == me.id and r["direction"] == "new":
        r["created_at"] = times[r["event"]]
tools.write_rows("notifications.csv", rows, tools.records.columns_of(tools.DATA_DIR, "notifications.csv"))
before = {r["notification_id"]: (r["created_at"], r["message"]) for r in rows}
home = app(HOME_SLOT)
ends = {"english": ["Today, 1:03 PM", "Yesterday, 5:00 PM", "9 Nov, 6:30 PM"],
        "roman_urdu": ["Aaj, 1:03 PM", "Guzishta kal, 5:00 PM", "9 Nov, 6:30 PM"],
        "urdu_script": ["آج، 1:03 PM", "گزشتہ کل، 5:00 PM", "9 نومبر، 6:30 PM"]}
more = {"english": "All updates are in the sidebar.", "roman_urdu": "Tamam updates sidebar mein hain.",
        "urdu_script": "تمام اپ ڈیٹس سائیڈ بار میں ہیں۔"}
for language in LANGUAGES:
    at = speaks(home, language) if language != "english" else home
    shown = lines_of(box(at, "bidi_new_updates_box"))
    yes(f"{language}: the title counts 5, then 3 lines (newest first) with the time at the end, then where the others are",
        len(shown) == 5 and "(5)" in shown[0] and all(line.rstrip("]").endswith(end) for line, end in zip(shown[1:4], ends[language]))
        and shown[4] == more[language], shown)
shown = lines_of(box(speaks(home, "english"), "bidi_new_updates_box"))
side_lines = lines_of(box(home, "bidi_updates_list"))
yes("above the chat a line is the news itself (its first sentence); the sidebar has all 5 with their full words and times",
    any("timeline 4 months. ·" in line.replace(":gray[", "") for line in shown) and not any("Read it, then" in line for line in shown)
    and any("Read it, then accept or reject it." in line for line in side_lines)
    and sum("NEW" in line for line in side_lines) == 5 and "9 Nov, 5:00 PM" in side_lines, (shown, side_lines))
yes("a meeting's day inside a line is in the person's words, not 2026-12-02",
    any("on Wed, 2 Dec at 10:00 AM" in line for line in side_lines) and not any("2026-" in line for line in side_lines), side_lines)
yes("the saved notices did not change: same time and same message, in the form they were saved",
    before == {r["notification_id"]: (r["created_at"], r["message"]) for r in tools.read_rows("notifications.csv")}
    and all(re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}", when) for when, _ in before.values()))
rows = [r for r in tools.read_rows("notifications.csv") if not (r["event"] in ("consultation_rejected", "consultation_accepted")
                                                                and r["to_id"] == me.id and r["direction"] == "new")]
tools.write_rows("notifications.csv", rows, tools.records.columns_of(tools.DATA_DIR, "notifications.csv"))
three = lines_of(box(app(HOME_SLOT), "bidi_new_updates_box"))
yes("with 3 unread ones there is no line about the sidebar", len(three) == 4 and "(3)" in three[0], three)

group("B2: the first start card has the whole width, the other four stand in two columns")
start = app(HOME_SLOT)
found = [(key_of(node).split("-start_card_")[1], [b for b in around if type(b).__name__ == "Column"], around)
         for node, around in walk(start.main) if "-start_card_" in key_of(node)]
names = [name for name, _, _ in found]
yes("the five cards keep their order", names == ["find_architects", "consultation", "hiring", "site_visit", "rules_and_fees"], names)
# 29 December 2026: the first step is the large card (design 2, chosen by the project owner), so no card stands alone in the last row any more
yes("the first card is in no column; the others are two in a row (a phone puts columns under each other, so in the same order)",
    len(found) == 5 and not found[0][1] and all(len(columns) == 1 and abs(columns[0].weight - 0.5) < 0.01 for _, columns, _ in found[1:])
    and [id(around[-2]) for _, _, around in found[1::2]] == [id(around[-2]) for _, _, around in found[2::2]]
    and len({id(around[-2]) for _, _, around in found[1:]}) == 2, [(n, [c.weight for c in cs]) for n, cs, _ in found])
labels = [b.label for b in start.button if (b.key or "").startswith("example")]
yes("the twelve example buttons have their words in this order (Ask for a site visit is new: the card says that it can)",
    labels == ["Find an architect", "Who is free?", "See a portfolio", "Book a consultation", "My consultations", "Hire an architect", "My agreement",
               "Ask for a site visit", "Site visit report", "My drawings", "How hiring works", "Rules and fees"], labels)

talking = app(HOME_SLOT)
talking.session_state["messages"] = [{"role": "user", "text": "Hello"}, {"role": "assistant", "text": "Hello."}]
talking.run()
yes("the start screen opens at its top (the message box is put at the bottom by hand), a chat opens at its last message",
    not start.chat_input[0].proto.is_auto_positioned_at_bottom and talking.chat_input[0].proto.is_auto_positioned_at_bottom,
    (start.chat_input[0].proto, talking.chat_input[0].proto))

group("B3: the order of the sidebar")
NAMED = {"New chat", "My chats", "Change my password", "Delete this chat", "Log out", "Updates", "Needs attention"}


def sidebar_order(at) -> list[str]:
    found = []
    for e, _ in walk(at.sidebar):
        kind, label = type(e).__name__, str(getattr(e, "label", "") or "")
        if kind == "Radio":
            found.append("the switch")
        elif kind == "Caption" and str(e.value).startswith("Logged in as"):
            found.append("who")
        elif re.sub(r" \(\d+\)$", "", label) in NAMED:
            found.append(re.sub(r" \(\d+\)$", "", label))
    return found


# 29 December 2026: the Account menu and Log out moved from the end of the sidebar to its top (nobody found Log out under the updates)
yes("homeowner: the switch, who is logged in, the Account menu (Delete this chat, Change my password) with Log out beside it, then New chat, My chats, "
    "Updates and Needs attention",
    sidebar_order(start) == ["the switch", "who", "Delete this chat", "Change my password", "Log out", "New chat", "My chats", "Updates", "Needs attention"],
    sidebar_order(start))
yes("architect: the same menu; admin: only Log out",
    sidebar_order(app(ARCH_SLOT, ARCH)) == ["the switch", "who", "Change my password", "Log out"]
    and sidebar_order(app(ADMIN_SLOT, ADMIN)) == ["the switch", "who", "Log out"],
    (sidebar_order(app(ARCH_SLOT, ARCH)), sidebar_order(app(ADMIN_SLOT, ADMIN))))

group("B4: the line about how long a chat is kept is in one language, the one the chat uses now")
BEGINS = {"english": "Your chat is kept", "roman_urdu": "Aap ki chat", "urdu_script": "آپ کی چیٹ"}
for language in LANGUAGES:
    side = "\n".join(seen(c.value) for c in speaks(start, language).sidebar.caption)
    yes(f"{language}: one line, and no other language", [n for n in LANGUAGES if BEGINS[n] in side] == [language], side)

group("B5 and the icons: one calm icon for each side of the chat, and no emoji on the homeowner's screens")
talk = app(HOME_SLOT)
talk.session_state["messages"] = [
    {"role": "user", "text": "Show my agreement"},
    {"role": "assistant", "text": "Here it is.", "prompt": "Show my agreement", "language": "english", "notes": [], "seconds": 1.0,
     "check": {"state": "ok", "fixed": 0, "source": [["records", 1]]},
     "events": [{"name": "hiring_list", "args": {}, "result": {"ok": True}},
                {"name": "consultation_book", "args": {}, "result": {"ok": False, "error": "no"}}],
     "pending": {"tool": "consultation_book", "args": {"architect": DRAWER["architect"], "date_text": "2026-12-02", "time": "10:00 AM"}}}]
talk.run()
yes("the person has the same neutral icon on every message of theirs, and the assistant its own one",
    {(m.name, m.avatar) for m in talk.chat_message} == {("user", ":material/person:"), ("assistant", ":material/home:")},
    [(m.name, m.avatar) for m in talk.chat_message])
rated = app(HOME_SLOT)
rated.session_state["messages"] = [{"role": "user", "text": "Hello"},
                                   {"role": "assistant", "text": "Hello.", "prompt": "Hello", "rating": "asking"},
                                   {"role": "user", "text": "Hi"},
                                   {"role": "assistant", "text": "Hi.", "prompt": "Hi", "rating": "up"}]
rated.run()
for where, at in {"the login and sign-up": visitor["the login and sign-up"], "the start screen": start, "the start screen with updates": home,
                  "a chat with its Yes card": talk, "a rated answer": rated}.items():
    found = [w[:120] for w in [*words(at), *icons(at)] if EMOJI.search(w)]
    yes(f"{where}: Material icons, no emoji", words(at) and not found and not at.exception, found or at.exception)
yes("the buttons keep their words and their keys",
    [b.label for b in talk.button if b.label in ("Yes, go ahead", "No, change something")] == ["Yes, go ahead", "No, change something"]
    and "logout_homeowner" in {b.key for b in talk.button} and {"up3", "down3"} & {b.key for b in rated.button} == set()
    and not {"up1", "down1"} & {b.key for b in talk.button}   # nothing stands between the question and its Yes card (30 December 2026)
    and any(b.key == "send1" and b.label == "Send" for b in rated.button),
    [(b.key, b.label) for b in [*talk.button, *rated.button]])
nadia = check_setup.as_homeowner("Nadia Ali")   # an agreement waits for her
needs = lines_of(box(app({"homeowner": (nadia.id, nadia.name)}), "bidi_needs_attention"))
GROUP_LINES = {alerts.heading(k) for k in ("none", "about")} | {f"**{alerts.heading(k)}**" for k in alerts.GROUPS}   # class point 7
yes("a warning is not less visible: its own icon in the box, and an orange one before each Needs attention line",
    all(re.fullmatch(r":material/\w+:", i) for i in __import__("notices").ICONS.values()) and len(set(__import__("notices").ICONS.values())) == 4
    and any(line.startswith(":orange[:material/warning:] ") for line in needs)
    and all(line.startswith(":orange[:material/warning:] ") for line in needs if line not in GROUP_LINES), needs)

group("B: a smaller page title and less empty space at the top, through the theme")
theme = tomllib.loads((HERE / ".streamlit" / "config.toml").read_text(encoding="utf-8"))["theme"]
size = lambda text: float(str(text).removesuffix("rem"))   # noqa: E731
yes("the title is smaller than Streamlit's 2.75rem, the section headings than 1.75rem, and the space at the top than 6rem",
    size(theme.get("headingFontSizes", ["2.75rem"])[0]) <= 2.25 and size(theme.get("headingFontSizes", [0, 0, "1.75rem"])[2]) < 1.75
    and size(theme.get("paddingTop", "6rem")) <= 3, theme)

# =====================================================================================================================
RAW_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
SECTIONS = {"consultations": "Consultation requests", "new_times": "Requests for another time", "due": "Meetings to confirm", "hire_requests": "Hire requests",
            "agreements_to_send": "Agreements to send", "visits": "Site visits"}


def architect_page_of(architect_id):
    """(the page of this architect, what waits for them)"""
    row = next(a for a in accounts.roster() if a["architect_id"] == architect_id)
    with accounts.acting(accounts.Identity("architect", architect_id, row["architect"])):
        inbox = architect.inbox()
    # 30 December 2026: a meeting that is still to come waits for nobody, and every open visit has one card
    inbox["due"] = [c for c in inbox["meetings_to_confirm"] if tools.is_past(c["date"], c["time"])]
    inbox["coming"] = [c for c in inbox["meetings_to_confirm"] if c not in inbox["due"]]
    inbox["visits"] = [*inbox["visit_requests"], *inbox["reports_to_write"], *inbox["upcoming_visits"]]
    return app({"architect": (architect_id, row["architect"])}, ARCH), inbox


def page_order(at) -> list[str]:
    """The section headings, the line about the empty ones and the box of confirmed meetings, from top to bottom."""
    found = []
    for e, _ in walk(tab(at, "Requests")):
        kind, text = type(e).__name__, seen(getattr(e, "value", "") if type(e).__name__ != "Expander" else e.label)
        if kind == "Subheader" or text.startswith(("Nothing waiting: ", "Coming meetings", "Meetings you confirmed")):
            found.append(text)
    return found


group("C1: on the architect side the sections with something waiting come first, the empty ones are one line")
tools.reset_demo_data(move_to_today=True)
sides = {i: architect_page_of(i) for i in ("AR001", "AR002", "AR003", "AR008", "AR015")}
for architect_id, (at, inbox) in sides.items():
    full = [f"{title} ({len(inbox[key])})" for key, title in SECTIONS.items() if inbox[key]]
    empty = ", ".join(title[0].lower() + title[1:] for key, title in SECTIONS.items() if not inbox[key])
    coming = [f"Coming meetings ({len(inbox['coming'])})"] if inbox["coming"] else []
    want = [*full, f"Nothing waiting: {empty}.", *coming, f"Meetings you confirmed ({len(inbox['confirmed_meetings'])})"]
    yes(f"{architect_id}: {len(full)} section(s) in the usual order, one line for the others, then 'Meetings you confirmed'",
        page_order(at) == want and not at.exception, (want, page_order(at), at.exception))
nobody = sides["AR002"][0]
yes("'Meetings you confirmed' also shows when there is none yet, and says so",
    any(e.label == "Meetings you confirmed (0)" and any("None yet" in c.value for c in e.caption) for e in nobody.expander),
    [e.label for e in nobody.expander])
yes("the meetings that are still to come are a closed list: names and times, no button and no word that asks for one",
    any(sides[i][1]["coming"] for i in sides) and all(any(e.label == f"Coming meetings ({len(inbox['coming'])})" and not e.proto.expanded
    and all(c["consultation_id"] in " ".join(seen(m.value) for m in e.markdown) for c in inbox["coming"]) for e in at.expander) for at, inbox in sides.values() if inbox["coming"]),
    {i: len(inbox["coming"]) for i, (_, inbox) in sides.items()})
planned = next(v for v in tools.read_rows("site_visits.csv") if v["visit_id"] == "V002")   # 30 December 2026: no lock any more, the architect gives the day
card = [seen(m.value) for m in sides["AR001"][0].markdown if seen(m.value).startswith("**V002")]
yes("an approved visit whose day is still ahead is listed after what waits, with its plan, and an architect who has been there creates the report there",
    len(card) == 1 and seen(friendly_time.appointment(planned["date"], planned["time"])) in card[0]
    and next(b for b in sides["AR001"][0].button if b.key == "report_create_V002").label == "Create site visit report", card)
yes("the page sends nobody to the admin panel for it", not any("Demo tools" in line or "Admin panel" in line for line in lines_of(sides["AR001"][0].main)))

group("C2: Accept and Reject side by side, Accept is the main button")
consultation = {"consultation_id": "C900", "homeowner_name": "A person", "date": "2026-12-02", "time": "10:00 AM", "message": "Hello",
                "created_at": "2026-11-18 09:00"}
gone = {**consultation, "consultation_id": "C901", "date": "2026-11-20"}   # its time has passed
asks = part("consultations_section", [consultation, gone])


def answers(at, prefix, item) -> dict:
    """{"ok": (the button, its row), "no": ...} of one request."""
    return {key_of(b).rsplit("_", 2)[1]: (b, around[-2]) for b, around in walk(at.main)
            if type(b).__name__ == "Button" and re.search(rf"-{prefix}_(ok|no)_{item}$", key_of(b))}


for prefix, item, word, at in (("c", "C900", "Accept", asks), ("h", "H003", "Accept", sides["AR008"][0]),
                               ("v", "V006", "Approve", sides["AR001"][0])):
    pair = answers(at, prefix, item)
    said = {k: (b.label, b.proto.type) for k, (b, _) in pair.items()}
    yes(f"{item}: {word} (the main button) and Reject in one row, on a phone too",
        said == {"ok": (word, "primary"), "no": ("Reject", "secondary")} and pair["ok"][1] is pair["no"][1]
        and not pair["ok"][1].proto.flex_container.wrap, said)
yes("a request whose time has passed still has only Reject", list(answers(asks, "c", "C901")) == ["no"], list(answers(asks, "c", "C901")))

group("C3: the form of a site visit report opens with its button, on the card of the visit")
report_day = architect_page_of("AR001")[0]
report_day.session_state["demo_day"] = "2026-12-09"
report_day.run()
yes("before the press there is no form, only the button", any(b.key == "report_create_V002" for b in report_day.button) and not any(t.key == "r_notes_V002" for t in report_day.text_area))
report_day.button(key="report_create_V002").click().run()
yes("'Create site visit report' opens it on the same card, and the button is gone", any(t.key == "r_notes_V002" for t in report_day.text_area)
    and not any(b.key == "report_create_V002" for b in report_day.button) and any(seen(m.value).startswith("**V002") for m in report_day.markdown), [b.key for b in report_day.button])
report_day.button(key="FormSubmitter:report_V002-Check the report").click().run()
yes("a report that was refused keeps its form open, and the reason stands on its card",
    any(t.key == "r_notes_V002" for t in report_day.text_area) and any("Write the observations and notes" in e.value for e in report_day.error),
    [e.value for e in report_day.error])

group("C4: a card stays where it is after a press (30 December 2026)")   # before, the next request moved up, and its Accept came under the mouse
tools.reset_demo_data(move_to_today=True)


def cards_of(at) -> list[str]:
    """The first words of every card on the Requests tab, from top to bottom: "C012 · Ali Khan"."""
    found = [seen(e.value) for e, _ in walk(tab(at, "Requests")) if type(e).__name__ == "Markdown"]
    return [" · ".join(text.strip("*").split(" · ")[:2]) for text in found if re.match(r"\*\*[CHV]\d{3} · ", text)]


def acting(role, number, name):
    return accounts.acting(accounts.Identity(role, number, name))


people = [h for h in accounts.homeowner_list() if h["homeowner_id"] in ("HO001", "HO005")]
free = tools.find_architects_free_times(architect="Haris Khan", limit=0)["free_slots"]
haris = next(a["architect_id"] for a in accounts.roster() if a["architect"] == "Haris Khan")
asked_ids = []
for person, slot in zip(people, (free[0], free[1])):
    with acting("homeowner", person["homeowner_id"], person["name"]):
        asked_ids.append(tools.consultation_book(architect="Haris Khan", date_text=slot["date"], time=slot["time"])["consultation_id"])
side = architect_page_of(haris)[0]
before = [one for one in cards_of(side) if one[:4] in asked_ids]
side.button(key=f"c_ok_{asked_ids[0]}").click().run()
after = [one for one in cards_of(side) if one[:4] in asked_ids]
yes("two consultation requests: the accepted one becomes a short card in its old place, above the other one", before == after and len(after) == 2
    and any(f"Consultation {asked_ids[0]} with" in seen(e.value) and "is accepted" in seen(e.value) for e in side.success) and any(b.key == f"c_ok_{asked_ids[1]}" for b in side.button)
    and any(h.value == "Consultation requests (1)" for h in side.subheader) and not side.exception, (before, after, [seen(e.value) for e in side.success]))
yes("what was done is said once as a toast", len([t for t in side.toast if asked_ids[0] in seen(t.value)]) == 1, [t.value for t in side.toast])
side.run()
yes("the card stays through the next runs, the toast does not come again", [one for one in cards_of(side) if one[:4] in asked_ids] == after and not [t for t in side.toast if asked_ids[0] in seen(t.value)])
side.button(key=f"c_no_{asked_ids[1]}").click().run()
yes("Reject asks once more, on the card, and nothing is saved", any(seen(m.value) == "**Reject this request?**" for m in side.markdown)
    and next(c["status"] for c in tools.read_rows("consultations.csv") if c["consultation_id"] == asked_ids[1]) == "pending")
side.button(key=f"c_no_{asked_ids[1]}_back").click().run()
yes("Go back leaves everything as it was", any(b.key == f"c_ok_{asked_ids[1]}" for b in side.button) and not any(b.key == f"c_no_{asked_ids[1]}_yes" for b in side.button))
side.button(key=f"c_no_{asked_ids[1]}").click().run()
side.button(key=f"c_no_{asked_ids[1]}_yes").click().run()
yes("Yes, reject it saves it, and its card stays too", next(c["status"] for c in tools.read_rows("consultations.csv") if c["consultation_id"] == asked_ids[1]) == "rejected"
    and [one for one in cards_of(side) if one[:4] in asked_ids] == after, cards_of(side))
fresh = architect_page_of(haris)[0]
yes("a new login shows only what waits", not [one for one in cards_of(fresh) if one[:4] in asked_ids], cards_of(fresh))

side = architect_page_of("AR001")[0]
before = cards_of(side)
side.button(key="v_ok_V006").click().run()
steps = [" ".join(re.findall(r'<li class="(\w+)">', h.proto.body)) for h in side.get("html") if '<ol class="bs-way"' in h.proto.body]
yes("an approved visit keeps its place and shows its next step at once: Create site visit report", cards_of(side) == before and before[0].startswith("V006") and steps[0] == "done done now later"
    and any(b.key == "report_create_V006" for b in side.button) and not any(b.key.startswith("v_ok_") for b in side.button if b.key), (before, cards_of(side), steps))
yes("the card itself says what was done", any("Visit V006 on" in seen(e.value) and "is approved. Hamid Raza sees it as a new update in the chat." in seen(e.value) for e in side.success), [seen(e.value) for e in side.success])
side.button(key="v_other_V006").click().run()
yes("Change the date: a day, a time and a note, without any other blue button on this card", any(seen(m.value) == "**Change the date**" for m in side.markdown)
    and any(b.key == "visit_suggest_V006" for b in side.button) and not side.exception, [b.key for b in side.button])
side.button(key="visit_form_back_V006").click().run()
tools.reset_demo_data(move_to_today=True)   # one record goes through two sections in one visit of the page: two short cards, no error
side = architect_page_of("AR008")[0]
side.button(key="h_ok_H003").click().run()


def send_agreement(at, cost: int):
    at.number_input(key="a_fee_H003").set_value(cost)
    at.selectbox(key="a_months_H003").set_value(4)
    at.selectbox(key="a_building_H003").set_value("house")
    at.button(key="FormSubmitter:agreement_H003-Send agreement").click().run()


def said_there(at) -> list[str]:
    return [seen(e.value) for e in at.success]


send_agreement(side, 650_000)
yes("a hire request is accepted and its agreement sent on the same page: a card for each", not side.exception and len(said_there(side)) == 2
    and "accepted" in said_there(side)[0] and "Agreement A004" in said_there(side)[1], (side.exception, said_there(side)))
with acting("homeowner", *next((r["homeowner_id"], r["homeowner_name"]) for r in tools.read_rows("hire_requests.csv") if r["request_id"] == "H003")):
    tools.hiring_show_agreement(architect="Misbahud Din")
    no = tools.hiring_decide(architect="Misbahud Din", decision="reject")
side.run()
send_agreement(side, 600_000)
yes("the homeowner rejects it, and a second agreement goes out from the same page: the card says the newest", no["ok"] and not side.exception and "Agreement A005" in said_there(side)[-1]
    and not any("Agreement A004" in text for text in said_there(side)), (no, side.exception, said_there(side)))
tools.reset_demo_data(move_to_today=True)
with acting("homeowner", people[0]["homeowner_id"], people[0]["name"]):
    first = tools.find_architects_free_times(architect="Haris Khan", limit=0)["free_slots"][0]
    asked = tools.consultation_book(architect="Haris Khan", date_text=first["date"], time=first["time"])["consultation_id"]
side = architect_page_of(haris)[0]
side.button(key=f"c_ok_{asked}").click().run()
side.session_state["demo_day"] = (tools.slot_moment(first["date"], first["time"]) + timedelta(days=1)).date().isoformat()   # the day after the meeting
side.run()
side.button(key=f"c_held_{asked}").click().run()
side.button(key=f"c_held_yes_{asked}").click().run()
yes("a consultation is accepted, and after the meeting confirmed on the same page: a card for each", not side.exception and len(said_there(side)) == 2, (side.exception, said_there(side)))
tools.reset_demo_data(move_to_today=True)
side = architect_page_of("AR001")[0]
side.button(key="v_other_V006").click().run()
yes("while another time is chosen for a request, Approve and Reject for the old time are away", not any(b.key in ("v_ok_V006", "v_no_V006") for b in side.button), [b.key for b in side.button])
side.button(key="visit_form_back_V006").click().run()
side.button(key="v_no_V006").click().run()
side.text_input(key="v_why_V006").input("I am away that week.").run()
side.button(key="v_no_V006_yes").click().run()
steps = [" ".join(re.findall(r'<li class="(\w+)">', h.proto.body)) for h in side.get("html") if '<ol class="bs-way"' in h.proto.body]
yes("a rejected visit stays too, says so in its steps, and the reason went along", steps[0] == "done stopped later later" and cards_of(side) == before
    and any("I am away that week." in updates.text(r) for r in updates.feed(accounts.Identity("homeowner", "HO005", "Hamid Raza"))), (steps, cards_of(side)))
tools.reset_demo_data(move_to_today=True)

group("C, icons and times: no emoji and no computer date on the architect side")
ahead = {**VISIT, "visit_id": "V901", "date": "2026-12-02"}
drawn = {"the page of " + i: at for i, (at, _) in sides.items()} | {"a report to write": report_day} | {
    "a consultation request": asks, "a meeting to confirm": part("meetings_section", [consultation, gone]),
    "a hire request": part("hires_section", [HIRE]), "an agreement to send": part("agreements_section", [HIRE]),
    "a site visit request": part("visits_section", [VISIT, ahead])}
for where, at in drawn.items():
    found = [w[:140] for w in [*words(at), *icons(at)] if EMOJI.search(w) or RAW_DATE.search(seen(w)) or TEAM.search(w)]
    yes(f"{where}: Material icons, times as people say them, no team words", words(at) and not found and not at.exception,
        found or at.exception)
yes("a request says when it was sent and when the meeting is, as people say it",
    "Sent: 18 Nov, 9:00 AM" in seen(captions(drawn["a consultation request"]))
    and any("Wed, 2 Dec at 10:00 AM" in seen(m.value) for m in drawn["a consultation request"].markdown),
    captions(drawn["a consultation request"]))
yes("the failed email of a request is not a grey line only: its icon and first words are orange",
    architect_page.EMAIL_LINE["failed"].startswith(":orange[:material/warning:"), architect_page.EMAIL_LINE["failed"])

# =====================================================================================================================
def layout_of(slots=None, mode=None) -> list:
    """The page layouts that one run asks for."""
    said, real = [], streamlit.set_page_config
    streamlit.set_page_config = lambda *_, **config: said.append(config.get("layout"))
    try:
        app(slots, mode)
    finally:
        streamlit.set_page_config = real
    return said


def inner_tabs(at, group_name) -> list[str]:
    return [node.label for node, _ in walk(tab(at, group_name)) if type(node).__name__ == "Tab"][1:]


def attention_lines(at) -> list[str]:
    boxes = tab(at, "Overview").warning
    return [seen(line)[2:] for line in boxes[0].value.splitlines() if line.startswith("- ")] if len(boxes) == 1 else []


group("The demo date goes there and back, once for each choice")   # 30 December 2026: back to an earlier day, and the page never came to rest
tools.reset_demo_data(move_to_today=True)
clock = app({"admin": ("admin", "admin")}, ADMIN)
start, before = tools.today(), len(activity.rows())
for day in (start + timedelta(days=9), start, start + timedelta(days=9), start):
    clock.date_input(key=next(d.key for d in clock.date_input if d.key.startswith("demo_date_"))).set_value(day).run(timeout=60)
    yes(f"{day}: the app has this day, and the field shows it", clock.session_state["demo_day"] == day.isoformat() and not clock.exception
        and next(d.value for d in clock.date_input if d.key.startswith("demo_date_")) == day, (clock.session_state["demo_day"], clock.exception))
rows = [r for r in activity.rows() if r["action"] == "demo_date"]
yes("four choices are four rows in the activity log", [r["record"] for r in rows][-4:] == [(start + timedelta(days=n)).isoformat() for n in (9, 0, 9, 0)] and len(rows) == 4, [r["record"] for r in rows][-9:])
next(b for b in clock.button if b.label == "Use the real date").click().run(timeout=60)
yes("'Use the real date' ends it", clock.session_state["demo_day"] == tools.REAL_DATE and not clock.exception)
tools.reset_demo_data(move_to_today=True)

group("D1: a wide page for the admin only")
asked = {"the admin panel": layout_of(ADMIN_SLOT, ADMIN), "its login form": layout_of(None, ADMIN), "the homeowner chat": layout_of(HOME_SLOT),
         "the architect side": layout_of(ARCH_SLOT, ARCH), "the chat of someone who is also logged in as admin":
             layout_of({**ADMIN_SLOT, **HOME_SLOT}, HOME)}
yes("only the admin panel asks for the wide layout, and once in a run (a second call would make the page jump)",
    asked == {name: ["wide" if name == "the admin panel" else "centered"] for name in asked}, asked)

group("D2: the Overview: four numbers, Needs attention as one list, Latest activity, then the rest")
tools.reset_demo_data(move_to_today=True)
activity.ensure_log()
admin = app(ADMIN_SLOT, ADMIN)
overview = tab(admin, "Overview")
errors_today = next(n["today"] for n in activity.overview()["numbers"] if n["what"] == "Errors recorded")
used = limits.today()
want = [("Waiting", str(len(waiting.items()))), ("Late", str(waiting.late_count())), ("Errors today", str(errors_today)),
        ("Gemini calls today", f"{used['calls']:,} of {used['limits'][limits.GEMINI_CALLS_PER_DAY]:,}")]
got = [(m.label, str(m.value)) for m in overview.get("metric")]
yes("the four numbers are the real ones: waiting, late, errors today, Gemini calls today of the limit", got == want, (want, got))
parts = []
for e, _ in walk(overview):
    name = "the numbers" if type(e).__name__ == "Metric" else (
        e.value.strip("*") if type(e).__name__ == "Markdown" and re.fullmatch(r"\*\*[^*]+\*\*", e.value) else "")
    if name and name not in parts:
        parts.append(name)
yes("the order from top to bottom", parts == ["People on Build Smart", "New requests, week by week", "the numbers", "Needs attention", "Latest activity", "Changes today and this week",
                                             "Gemini use today", "Wrong passwords in the last 24 hours"], parts)
yes("Needs attention is one box with every line of the list",
    len(attention_lines(admin)) == len(alerts.admin()) > 1, (len(overview.warning), alerts.admin()))
yes("'Log intact' is one small line, not a box", any("Log intact" in c.value for c in overview.caption) and not overview.success,
    [s.value for s in overview.success])

# The lines that must never be less visible than before: a data problem and the Gemini limit
visits = tools.read_rows("site_visits.csv")
visit_columns = tools.records.columns_of(tools.DATA_DIR, "site_visits.csv")
tools.write_rows("site_visits.csv", [dict(visits[0], date="next week"), *visits[1:]], visit_columns)
os.environ[limits.GEMINI_CALLS_PER_DAY] = "10"
for _ in range(8):
    limits.before_call()
alarm = app(ADMIN_SLOT, ADMIN)
lines = attention_lines(alarm)
yes("a data problem and the Gemini limit are the first lines of the box, in bold; the others follow",
    len(lines) == len(alerts.admin()) > 2 and all(any(word in line for line in lines[:2]) for word in ("CSV files", "8 of 10"))
    and [line.startswith("**") for line in lines] == [True] * 2 + [False] * (len(lines) - 2), lines)
yes("and Gemini's number is on top too", ("Gemini calls today", "8 of 10") in [(m.label, m.value) for m in tab(alarm, "Overview").get("metric")])
os.environ.pop(limits.GEMINI_CALLS_PER_DAY)
limits.usage_path().unlink(missing_ok=True)
tools.write_rows("site_visits.csv", visits, visit_columns)

log_file = tools.DATA_DIR / "activity_log.csv"
good_log = log_file.read_bytes()
log_file.write_bytes(good_log.replace(OWNER["name"].encode("utf-8"), b"changed by hand", 1))
broken = [e for e, _ in walk(tab(app(ADMIN_SLOT, ADMIN), "Overview")) if hasattr(e, "value")]
log_file.write_bytes(good_log)
yes("a log that is not intact is still a red error, and the very first thing on the Overview",
    good_log.count(OWNER["name"].encode("utf-8")) and type(broken[0]).__name__ == "Error" and "Log changed outside the app" in broken[0].value,
    [(type(e).__name__, str(e.value)[:80]) for e in broken[:3]])
hires = tools.DATA_DIR / "hire_requests.csv"
kept = hires.read_bytes()
hires.unlink()
blind = tab(app(ADMIN_SLOT, ADMIN), "Overview")
hires.write_bytes(kept)
yes("a waiting list that cannot be made is 'unknown' and a red error, never a zero",
    [m.value for m in blind.get("metric")][:2] == ["unknown", "unknown"] and any("hire_requests.csv" in seen(e.value) for e in blind.error),
    ([m.value for m in blind.get("metric")], [e.value for e in blind.error]))

group("D3: People has its own inner tabs, and one inner tab alone shows no row")
admin = app(ADMIN_SLOT, ADMIN)
yes("the five inner tabs of People, in this order",
    inner_tabs(admin, "People") == ["Architects", "New architects", "Look at an architect", "Homeowners", "Portfolios"],
    inner_tabs(admin, "People"))
yes("Projects has two tabs of its own", inner_tabs(admin, "Projects") == ["All projects", "Site visits"], inner_tabs(admin, "Projects"))
yes("Feedback is the fifth tab of Health and shows its page", inner_tabs(admin, "Health") == ["Errors", "Chat steps", "MCP server", "Slack", "Feedback"]
    and any("What people and the checks found wrong" in c.value for c in tab(admin, "Feedback").caption), inner_tabs(admin, "Health"))
homes = {"login_architect_pick": "Architects", "add_arch_title": "New architects", "view_architect_pick": "Look at an architect",
         "reset_homeowner_pick": "Homeowners"}
found = {key: [t.label for t in admin.tabs if t.label in homes.values() and any(s.key == key for s in t.selectbox)] for key in homes}
yes("each form is in its own tab, with the same keys", found == {key: [name] for key, name in homes.items()}
    and any(t.key == "signup_pause_toggle" for n in ["Homeowners"] for t in tab(admin, n).toggle), found)
if "Architects" in inner_tabs(admin, "People"):
    admin.text_input(key="add_arch_name").input("Test Person")
    admin.text_input(key="add_arch_city").input("Lahore")
    admin.multiselect(key="add_arch_types").set_value([admin.multiselect(key="add_arch_types").options[0]])
    admin.button(key="FormSubmitter:add_architect_form-Add this architect").click().run()
    logins = tab(admin, "Architects").dataframe[0].value
    yes("a new architect is in the list of the Architects tab in the same run, and the password is shown in the tab of the form",
        "Test Person" in logins.to_string() and tab(admin, "New architects").get("code") and not tab(admin, "Architects").get("code"),
        logins.to_string()[-300:])
    admin.selectbox(key="login_architect_pick").select_index(0)   # nobody is chosen beforehand (27 December 2026)
    admin.text_input(key="login_architect_pw").input("Quiet-Test-Phrase-7")
    admin.button(key="FormSubmitter:architect_login_form-Make or reset this architect's login").click().run()
    said = {name: [s.value for s in tab(admin, name).success] for name in inner_tabs(admin, "People")}
    admin.selectbox(key="reset_homeowner_pick").select_index(0)
    admin.text_input(key="reset_homeowner_pw").input("Quiet-Test-Phrase-8")
    admin.button(key="FormSubmitter:homeowner_reset_form-Give a temporary password").click().run()
    then = {name: [s.value for s in tab(admin, name).success] for name in inner_tabs(admin, "People")}
    yes("what a form did is said in its own tab", [n for n, s in said.items() if s] == ["Architects"]
        and [n for n, s in then.items() if s] == ["Homeowners"], (said, then))
    order = [type(e).__name__ for e, _ in walk(tab(admin, "Homeowners")) if type(e).__name__ in ("Dataframe", "Button", "Success")]
    yes("and right under the form, so nobody has to scroll back over the table to read it", order == ["Dataframe", "Button", "Success"], order)
else:
    yes("a new architect, a new login and a temporary password in their own tabs, each with its message under the form", False,
        "no inner tabs in People")

group("D4: Notifications in plain words, with the name and the ID under From too")
with accounts.acting(me):
    tools.consultation_list()
updates.emit("visit_requested", about, when="2026-12-02 at 10:00 AM", vid="V900", hours="2", purpose="Steel check")
admin.run()
table = next(d.value for d in tab(admin, "Notifications").dataframe)
newest = table[table["Event"].str.contains("isit") & table["To"].str.contains(DRAWER["architect_id"])].iloc[0] if len(table) else {}
yes("the newest one: 'Site visit requested', from the homeowner with name and ID, to the architect with name and ID",
    (newest.get("Event"), newest.get("From"), newest.get("To")) == (
        "Site visit requested", f"{OWNER['name']} ({OWNER['homeowner_id']})", f"{DRAWER['architect']} ({DRAWER['architect_id']})"),
    dict(newest))
yes("no event is shown by its name in the code", not any("_" in e for e in table["Event"]), sorted(set(table["Event"])))
words_of = getattr(__import__("admin_page"), "EVENT_WORDS", {})
yes("every kind of notice has its words", set(words_of) == set(updates.EVENTS) and not any("_" in w for w in words_of.values()),
    set(updates.EVENTS) ^ set(words_of))

group("D5 and D1: no empty rows at the end of a table, no cut column, and an Urdu message in Chat steps keeps the line in order")
drawn_tables, real_table = {}, streamlit.dataframe


def table_seen(data=None, *rest, **options):
    drawn_tables[options.get("key")] = {"rows": len(data), "height": options.get("height", "auto"), "columns": list(data[0]) if len(data) else [],
                                        "widths": {name: c["width"] for name, c in (options.get("column_config") or {}).items()
                                                   if isinstance(c, dict)}}   # not a column of buttons (Waiting)
    return real_table(data, *rest, **options)


def fits(name) -> bool:
    """Every column of this table has its width, and all of them fit in the 904 pixels of a laptop screen of 1366."""
    t = drawn_tables.get(name) or {"columns": [], "widths": {}}
    return bool(t["columns"]) and set(t["widths"]) == set(t["columns"]) and sum(t["widths"].values()) <= 904


steps = AppTest.from_file(str(HERE / "app.py"), default_timeout=300)
steps.session_state["test_client"], steps.session_state["mode"] = Quiet(), ADMIN
steps.session_state["logins"] = check_setup.slots(accounts.Identity("admin", "admin", "admin"))
steps.session_state["messages"] = [
    {"role": "user", "text": TYPED["urdu_script"]}, {"role": "assistant", "text": "جی", "events": [], "notes": [], "seconds": 0.2},
    {"role": "user", "text": "Book it"},
    {"role": "assistant", "text": "Done.", "seconds": 1.0, "notes": ["A lock", "Error for the developer: x"],
     "schema": {"ok": True, "language": "english", "characters": 7},
     "events": [{"name": "consultation_book", "args": {}, "result": {"ok": True}},
                {"name": "consultation_book", "args": {}, "result": {"needs_confirmation": True}},
                {"name": "rules_and_fees", "args": {}, "result": {"ok": True, "found": False}},
                {"name": "consultation_book", "args": {}, "result": {"ok": False, "error": "no"}}]}]
streamlit.dataframe = table_seen
try:
    steps.run()
    many = dict(drawn_tables)
    with_date = fits("activity_table") and "App date" in drawn_tables["activity_table"]["columns"]
    steps.text_input(key="activity_search").input("V003").run()   # rows of the demo records, from before any demo date
    without_date = fits("activity_table") and "App date" not in drawn_tables["activity_table"]["columns"]
    steps.text_input(key="activity_search").input("").run()
finally:
    streamlit.dataframe = real_table
yes("every table ends with a whole row: a short one shows all its rows, a longer one 15 (562 pixels) and then it scrolls",
    len(many) > 10 and any(t["rows"] > 15 for t in many.values()) and any(10 < t["rows"] <= 15 for t in many.values())
    and all(t["height"] == ("content" if t["rows"] <= 15 else 562) for t in many.values()),
    {name: (t["rows"], t["height"]) for name, t in many.items()})
yes("Notifications and Activity, the widest tables, give every column its place on a laptop screen",
    fits("notices_table") and with_date and without_date, (with_date, without_date, drawn_tables.get("notices_table"), drawn_tables.get("activity_table")))
yes("the table of the error path has whole sentences in lines, not in cut cells",
    len(tab(steps, "Errors").get("table")) == 1 and "crash" in tab(steps, "Errors").get("table")[0].value.to_string())
labels = [e.label for e in tab(steps, "Chat steps").expander]
yes("the message is kept apart from the count and the seconds with direction marks",
    len(labels) == 2 and labels[1] == f"\u2068{TYPED['urdu_script']}\u2069 · 0 tools · 0.2 s", [ascii(x) for x in labels])

group("D, icons and times: no emoji on the admin panel, and times that can be sorted, without seconds")
found = [w[:120] for w in [*words(steps), *icons(steps)] if EMOJI.search(w.replace("\U0001F44D", "").replace("\U0001F44E", ""))]
yes("Material icons, no emoji", len(words(steps)) > 100 and not found and not steps.exception, found or steps.exception)
yes("a refused tool is still red, so it is not less visible than the old red sign",
    any(m.value.startswith(":red[:material/block:]") for m in tab(steps, "Chat steps").markdown),
    [m.value for m in tab(steps, "Chat steps").markdown])
saved_file = [id(d) for d in tab(steps, "Records").dataframe]
tables = [d.value for d in steps.dataframe if id(d) not in saved_file]
seconds = [cell for t in tables for row in t.astype(str).values.tolist() for cell in row
           if re.search(r"\d{1,2}:\d{2}:\d{2}", str(cell))]   # a row with no button has an empty cell
yes("no table shows seconds (Records shows a file as it is saved)", len(tables) > 10 and not seconds, seconds[:5])
whens = [str(w) for t in tables if "When" in t.columns for w in t["When"]]
yes("the time in a table can be sorted: 2026-11-25 13:03", whens and all(re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}", w) for w in whens),
    whens[:5])
plain = [w[:140] for w in words(steps) if RAW_DATE.search(seen(w)) and not re.search(r"\d{4}-\d{2}-\d{2}_|05/12/2026", w)]
yes("the lines of text say times as people say them", not plain, plain)

# =====================================================================================================================
group("Rehearsal of 23 December 2026, part 3: each line of a reply shows on its own line")
# Gemini put the project, the cost, the timeline and the terms on their own lines, and the screen joined them into one
# paragraph: in Markdown a single line break is only a space.
STEPS = ("These are the steps:\n\nFirst: find an architect\nThen: talk to the architect\nLast: read the agreement\n\n"
         "- a house\n- a shop\nWhich one is it?")
STEPS_URDU = "یہ مراحل ہیں:\nپہلا: آرکیٹیکٹ تلاش کریں\nدوسرا: آرکیٹیکٹ سے بات کریں"


class Says(Quiet):
    """A pretend Gemini that always gives this one answer."""
    def __init__(self, text):
        super().__init__()
        self.text = text

    def generate_content(self, model, contents, config):
        return types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(
            role="model", parts=[types.Part(text=self.text)]))])


def answered(message, answer):
    """(the chat after this one message, the reply as the screen gets it). The "What I did" lines above it are not the reply."""
    at = app(HOME_SLOT)
    at.session_state["test_client"] = Says(answer)
    at.chat_input[0].set_value(message).run()
    steps = [id(m) for block in at.chat_message[-1].expander for m in block.markdown]
    return at, "\n\n".join(m.value for m in at.chat_message[-1].markdown if id(m) not in steps)


breaks = lambda text, one, two: bool(re.search(re.escape(one) + r"(?: {2,}|\\)\n" + re.escape(two), text))   # noqa: E731
lined, reply = answered("Hello, what do I do?", STEPS)
yes("a single line break is a real line break on the screen", breaks(reply, "find an architect", "Then: talk") and breaks(
    reply, "talk to the architect", "Last: read") and breaks(reply, "- a shop", "Which one"), reply)
yes("keeps: paragraphs and list lines stay as they are", "steps:\n\nFirst" in reply and "agreement\n\n- a house" in reply
    and re.search(r"^- a house *\n- a shop", reply, re.M), reply)
yes("only the screen changes: the saved message and the chat memory hold Gemini's own text",
    lined.session_state["messages"][-1]["text"] == STEPS and lined.session_state["history"][-1].parts[0].text == STEPS,
    lined.session_state["messages"][-1]["text"])
_, reply = answered("مجھے کیا کرنا ہے؟", STEPS_URDU)
yes("keeps: in an Urdu reply each line is its own paragraph, as before", len(reply.split("\n\n")) == 3 and "  \n" not in reply, reply)

print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
