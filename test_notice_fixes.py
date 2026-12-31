# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Phase 9b-2 fixes after the browser check: Urdu notices right to left, dates on one line, a notice read when its item is
answered, toasts that are not lost, and an app reachable only from this laptop. No Gemini, no API key.

    uv run test_notice_fixes.py

Everything runs in a temporary copy of the demo data, with temporary test accounts only. The test runner cannot fire the
5-second timer, so a "poll" here is one more run of the page with the clock moved 5 seconds on.
"""
import json
import os
import re
import subprocess
import sys
import tomllib
from pathlib import Path

import console

console.utf8_output()
HERE = Path(__file__).parent
import check_setup  # noqa: E402

work = check_setup.isolate("notice_fixes")
os.environ["BUILD_SMART_TODAY"] = "2026-11-25"
os.environ["BUILD_SMART_TEST_NO_BURST"] = "1"
os.environ["BUILD_SMART_EMBEDDINGS"] = "off"
os.environ["GEMINI_API_KEY"] = ""

import accounts  # noqa: E402
import architect  # noqa: E402
import friendly_time  # noqa: E402
import learning  # noqa: E402
import markup  # noqa: E402
import tools  # noqa: E402
import updates  # noqa: E402
import updates_ui  # noqa: E402
import streamlit  # noqa: E402
from google.genai import types  # noqa: E402
from streamlit.testing.v1 import AppTest  # noqa: E402

learning.LEARNING_DIR = work / "learning"
CLOCK = [1000.0]
updates_ui.clock = lambda: CLOCK[0]   # the screen's clock, moved by the test
HOME, ARCH = "🏠 Homeowner chat", "📐 Architect side (demo)"
FSI, PDI = "\u2068", "\u2069"
SENT = []   # every st.toast call: the test runner keeps a toast of a cut-short run, a browser never shows that one
_toast = streamlit.toast


def _spy(body, **options):
    SENT.append(str(body))
    return _toast(body, **options)


streamlit.toast = _spy
passed = failed = 0


def yes(title, condition, info=None):
    global passed, failed
    try:
        good = bool(condition() if callable(condition) else condition)
    except Exception as error:   # a check that cannot even run is a failed check, and the others still run
        good, info = False, f"{type(error).__name__}: {error}"
    passed += good
    failed += not good
    print(("PASS " if good else "FAIL ") + title)
    if not good and info is not None:
        print("     got:", str(info)[:900])


def group(title):
    print(f"\n== {title}")


class Scripted:
    def __init__(self):
        self.models = self

    def generate_content(self, model, contents, config):
        return types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(
            role="model", parts=[types.Part(text="Sorry, I have nothing more to say.")]))])


def app(mode=None, person=None):
    """The real app.py. person: an Identity that is already logged in; None: the login form is shown."""
    at = AppTest.from_file(str(HERE / "app.py"), default_timeout=300)
    at.session_state["test_client"] = Scripted()
    if person:
        at.session_state["logins"] = check_setup.slots(person)
    if mode:
        at.session_state["mode"] = mode
    return at.run()


def log_in_homeowner(email, password):
    at = app(HOME)
    at.text_input(key="login_who_homeowner").input(email)
    at.text_input(key="login_pw_homeowner").input(password)
    at.button(key="FormSubmitter:login_form_homeowner-Log in").click().run()
    return at


def log_in_architect(name):
    at = app(ARCH)
    check_setup.log_in(at, "architect", name)
    return at


def poll(at):
    CLOCK[0] += updates_ui.POLL_SECONDS
    return at.run()


def urdu_chat(at):
    """The chat is in Urdu script (what the person typed last), so the fixed texts are too."""
    at.session_state["history"] = [types.Content(role="user", parts=[types.Part(text="مجھے ایک آرکیٹیکٹ چاہیے")])]
    return at.run()


def plain(text):
    """What a reader sees: no Markdown backslashes, no direction marks, ordinary hyphens and spaces."""
    return (re.sub("[\u2066-\u2069]", "", str(text)).replace("\\", "")
            .replace("\u2011", "-").replace("\u00a0", " "))


def toasts(at):
    return [t.value for t in at.toast]


def walk(node):
    yield node
    for child in getattr(node, "children", {}).values():
        yield from walk(child)


def box(at, key):
    """The container with this key on the page, or None."""
    for node in walk(at._tree):
        if str(getattr(getattr(node, "proto", None), "id", "")).endswith("-" + key):
            return node
    return None


def texts(node):
    return [str(n.value) for n in walk(node) if type(n).__name__ in ("Markdown", "Caption")] if node else []


def rows(**match):
    return [r for r in tools.read_rows("notifications.csv") if all(r.get(k) == v for k, v in match.items())]


def line_of(event, person, **values):
    """The newest notice of this event that this person got (a "new" line)."""
    found = [r for r in rows(event=event, to_id=person.id, direction="new")
             if all(updates.values_of(r).get(k) == v for k, v in values.items())]
    return found[-1] if found else {}


def read(event, person, **values):
    return bool(line_of(event, person, **values).get("seen_at"))


def waiting(event, person, **values):
    line = line_of(event, person, **values)
    return bool(line) and not line.get("seen_at")


def free_slot(architect_name, number=0):
    found = tools.find_architects_free_times(architect=architect_name, limit=0)["free_slots"]
    return found[number]["date"], found[number]["time"]


def book(person, architect_name, number):
    slot = free_slot(architect_name, number)
    with accounts.acting(person):
        result = tools.consultation_book(architect=architect_name, date_text=slot[0], time=slot[1])
    assert result.get("ok"), result
    return result["consultation_id"]


def new_homeowner(name, number):
    made = accounts.signup(name, f"notice.test{number}@demo.invalid", f"Test-new-made-up-{number}", "Peshawar")
    assert made["ok"], made
    return made["identity"]


def reset():
    tools.reset_demo_data(move_to_today=True)


ahmed, shawal = check_setup.as_architect("Ahmed Mehmood"), check_setup.as_architect("Shawal Khan")

# =====================================================================================================================
group("the homeowner is logged in and the architect accepts: one toast, in Urdu, and no second one")
reset()
sana = new_homeowner("Sana Tester", 1)
cid = book(sana, "Ahmed Mehmood", 3)
home = urdu_chat(log_in_homeowner("notice.test1@demo.invalid", "Test-new-made-up-1"))
yes("(setup) Sana is logged in through the form, the chat is in Urdu, and nothing is new yet",
    lambda: not toasts(home) and not [t for t in home.text_input if t.key == "login_who_homeowner"], [e.value for e in home.error])
screen = log_in_architect("Ahmed Mehmood")
screen.button(key=f"c_ok_{cid}").click().run()
poll(home)
when = updates.values_of(line_of("consultation_accepted", sana)).get("when", "")
when = plain(friendly_time.in_text(when, "urdu_script"))   # on the screen: the day and the time in the person's words
wanted = f"Ahmed Mehmood نے آپ کی {when} والی مشاورت قبول کر لی۔"
first = list(toasts(home))
yes("the next poll shows exactly one toast with the Urdu text", lambda: len(first) == 1 and plain(first[0]) == wanted,
    (first, wanted))
yes("the toast stays 10 seconds (duration long)", lambda: home.toast[0].proto.duration == 10,
    [t.proto.duration for t in home.toast])
yes("the architect's name in the toast is between U+2068 and U+2069, and no plain hyphen or space splits the date",
    lambda: re.search(f"{FSI}[^{PDI}]*Ahmed Mehmood", first[0].replace("\\", ""))
    and not re.search(r"\d{4}-\d{2}", first[0]) and not re.search(r"\d [\u0600-\u06ff]+،|\d [AP]M", first[0])
    and re.search("\\d\u00a0[\u0600-\u06ff]+،\u00a0\u2066?\\d", first[0]), first)
yes("the line is not saved as toasted yet: the screen has not proved it had the toast",
    lambda: not line_of("consultation_accepted", sana).get("toasted_at"), line_of("consultation_accepted", sana))
poll(home)
yes("the poll after that shows no second toast, and only now is the line saved as toasted",
    lambda: not toasts(home) and line_of("consultation_accepted", sana).get("toasted_at"), toasts(home))
fresh = urdu_chat(log_in_homeowner("notice.test1@demo.invalid", "Test-new-made-up-1"))
poll(fresh)
yes("a fresh login shows the notice in New updates, with no toast",
    lambda: any(wanted in plain(t) for t in texts(fresh.main)) and not toasts(fresh),
    (texts(fresh.main), toasts(fresh)))

group("the other way: the architect is logged in and a new booking arrives")
reset()
omar = new_homeowner("Omar Tester", 2)
screen = log_in_architect("Ahmed Mehmood")
new_cid = book(omar, "Ahmed Mehmood", 4)
poll(screen)
first = list(toasts(screen))
yes("the next poll shows exactly one toast with the booking, 10 seconds",
    lambda: len(first) == 1 and "Omar Tester asked for a consultation with you on" in plain(first[0])
    and screen.toast[0].proto.duration == 10, first)
poll(screen)
yes("the poll after that shows no second toast", lambda: not toasts(screen), toasts(screen))
fresh = log_in_architect("Ahmed Mehmood")
poll(fresh)
yes("a fresh login shows it in the Notifications box, with no toast",
    lambda: any("Omar Tester asked" in plain(t) for t in texts(fresh.main)) and not toasts(fresh),
    (texts(fresh.main), toasts(fresh)))

group("a toast is not lost when the page reruns right after it (a browser never shows that one)")
reset()
omar = new_homeowner("Hina Tester", 3)   # the demo reset keeps sign-ups, so each one has its own email
old_cid = book(omar, "Ahmed Mehmood", 3)
screen = log_in_architect("Ahmed Mehmood")
late_cid = book(check_setup.as_homeowner("Usman Tariq"), "Ahmed Mehmood", 7)
# the booking is noticed in the same run as the press of Accept, which ends in st.rerun()
del SENT[:]
screen.button(key=f"c_ok_{old_cid}").click().run()
yes("the toast of the new booking is sent again in the run that follows the rerun, and shows once",
    # beside it stands what the button did (30 December 2026: a toast too, because the button can be far down the page)
    lambda: len([t for t in SENT if "Usman Tariq asked" in plain(t)]) == 2 and sum("Usman Tariq asked" in plain(t) for t in toasts(screen)) == 1
    and sum(f"Consultation {old_cid} with Hina Tester" in plain(t) for t in toasts(screen)) == 1, (SENT, toasts(screen)))
yes("and it is not saved as toasted by the run that was cut short",
    lambda: not line_of("consultation_booked", ahmed, cid=late_cid).get("toasted_at"),
    line_of("consultation_booked", ahmed, cid=late_cid))
poll(screen)
yes("the next poll saves it as toasted and shows nothing again",
    lambda: not toasts(screen) and line_of("consultation_booked", ahmed, cid=late_cid).get("toasted_at"), toasts(screen))
reset()
screen = app(ARCH, ahmed)
gone_cid = book(check_setup.as_homeowner("Usman Tariq"), "Ahmed Mehmood", 7)
poll(screen)
screen = app(ARCH, ahmed)   # the page is closed before any later run, and the architect logs in again
yes("a toast that was never proved is not lost for good: after a new login the notice is in the box as new",
    lambda: any("Usman Tariq asked" in plain(t) for t in texts(screen.main))
    and waiting("consultation_booked", ahmed, cid=gone_cid), texts(screen.main))

group("Urdu lines right to left: every place uses the chat's own direction rule")
reset()
farah = check_setup.as_homeowner("Farah Javed")
with accounts.acting(farah):
    updates.emit("hire_sent", {"homeowner_name": "Farah Javed", "homeowner_id": farah.id, "architect": "Ahmed Mehmood",
                               "architect_id": ahmed.id}, hid="H901", city="Peshawar", note="Villa")
done = rows(event="hire_sent", to_id=farah.id, direction="done")[-1]
urdu = updates.text(done, "urdu_script")
yes("in an Urdu line the name and the city are between U+2068 and U+2069",
    f"{FSI}Ahmed Mehmood{PDI}" in urdu and f"{FSI}Peshawar{PDI}" in urdu, urdu)
home = urdu_chat(app(HOME, farah))
screen = app(ARCH, ahmed)
for key, at in (("bidi_new_updates_box", home), ("bidi_updates_list", home), ("bidi_architect_box", screen)):
    if key == "bidi_new_updates_box":   # an unread line, so the box is there
        updates.emit("hire_rejected", {"homeowner_name": "Farah Javed", "homeowner_id": farah.id,
                                       "architect": "Ahmed Mehmood", "architect_id": ahmed.id}, hid="H902")
        poll(at)
    yes(f"the notice lines sit in the container {key} (the style rule of the chat)", lambda: texts(box(at, key)), key)
for name, at in (("homeowner chat", home), ("architect side", screen)):
    styles = " ".join(h.proto.body for h in at.get("html"))
    yes(f"{name}: the style gives a bidi container and a toast the direction of their own first letter",
        '[class*="st-key-bidi_"]' in styles and re.search(r'stToast"\] p \{ unicode-bidi: plaintext; text-align: start;', styles),
        styles[:300])

ends = [t for t in texts(box(home, "bidi_new_updates_box")) if "Ahmed" in t]
yes("an Urdu line has its time at the end of the same line, in Urdu, so it reads from the right like the line",
    lambda: ends and all(plain(t).rstrip("]").endswith("· آج") for t in ends), texts(box(home, "bidi_new_updates_box")))

group("a date and its time stay on one line")
yes("keep_whole: no hyphen or space that can break inside a date and its time, in English and in Urdu",
    lambda: markup.keep_whole("on 2026-12-23 at 10:00 AM.") == "on 2026\u201112\u201123\u00a0at\u00a010:00\u00a0AM."
    and markup.keep_whole("Done · 2026-12-20 14:05") == "Done · 2026\u201112\u201120\u00a014:05")
yes("keep_whole: in Urdu each date is also isolated, so its parts are not turned round",
    lambda: markup.keep_whole("مکمل · 2026-12-20 14:05") == "مکمل · \u20662026\u201112\u201120\u00a014:05\u2069")
yes("isolate_english keeps such a date in one piece",
    lambda: markup.isolate_english("مشاورت 2026\u201112\u201123,\u00a010:00\u00a0AM کو").count("\u2066") == 1)
reset()
ali = check_setup.as_homeowner("Ali Khan")
book(ali, "Ahmed Mehmood", 3)
for label, at in (("English", app(HOME, ali)), ("Urdu", urdu_chat(app(HOME, ali)))):
    lines = texts(box(at, "bidi_updates_list"))
    yes(f"sidebar, {label}: the line's date and the date under it have no place to break",
        lambda: any(re.search("\\d\u00a0(Nov|نومبر)", t) for t in lines) and not any(re.search(r"\d{4}\\?-\d", t) for t in lines)
        and not any(re.search(r"\d (Nov|نومبر)|(Nov|،) \u2066?\d|at \d|\d [AP]M", t) for t in lines), lines)

group("a notice is marked read when its person acts on the item it is about")
reset()
ali, usman = check_setup.as_homeowner("Ali Khan"), check_setup.as_homeowner("Usman Tariq")
farah = check_setup.as_homeowner("Farah Javed")
c1, c2 = book(ali, "Ahmed Mehmood", 3), book(usman, "Ahmed Mehmood", 5)
with accounts.acting(ahmed):
    architect.answer_consultation("", c1, "accept")
yes("accept a consultation: the architect's booking notice is read; the other booking stays new",
    read("consultation_booked", ahmed, cid=c1) and waiting("consultation_booked", ahmed, cid=c2))
yes("and the homeowner's new accept notice is unread (nobody has acted on it)", waiting("consultation_accepted", ali))
with accounts.acting(ahmed):
    architect.answer_consultation("", c2, "reject")
yes("reject a consultation: read too", read("consultation_booked", ahmed, cid=c2))
c3 = book(farah, "Shawal Khan", 4)
os.environ["BUILD_SMART_TODAY"] = "2026-12-03"
with accounts.acting(ahmed):
    architect.mark_meeting_held("", "C009")
os.environ["BUILD_SMART_TODAY"] = "2026-11-25"
updates.emit("meeting_held", {"homeowner_name": "Farah Javed", "homeowner_id": farah.id, "architect": "Shawal Khan",
                              "architect_id": shawal.id}, cid="C999")
with accounts.acting(farah):
    hid = tools.hiring_send_request("Ahmed Mehmood", "Villa", "Peshawar").get("request_id")
yes("send a hire request: the homeowner's 'meeting took place' notice of that architect is read, not another architect's",
    any(r.get("seen_at") for r in rows(event="meeting_held", to_id=farah.id, from_id=ahmed.id))
    and not any(r.get("seen_at") for r in rows(event="meeting_held", to_id=farah.id, from_id=shawal.id)),
    (hid, rows(event="meeting_held", to_id=farah.id)))
yes("another architect's booking notice is not touched", waiting("consultation_booked", shawal, cid=c3))
with accounts.acting(ahmed):
    architect.answer_hire_request("", hid, "accept")
yes("accept a hire request: the architect's hire notice is read", read("hire_sent", ahmed, hid=hid))
with accounts.acting(ahmed):
    aid = architect.send_agreement("", hid, "Villa", 900000, 4, "Design").get("agreement_id")
yes("(setup) the agreement notice is new for the homeowner", waiting("agreement_sent", farah, aid=aid))
with accounts.acting(farah):
    tools.hiring_show_agreement("Ahmed Mehmood")
yes("open the agreement: the homeowner's agreement notice is read", read("agreement_sent", farah, aid=aid))
for r in (rows_now := tools.read_rows("notifications.csv")):
    if r.get("event") == "agreement_sent" and r.get("direction") == "new":
        r["seen_at"] = ""
tools.write_rows("notifications.csv", rows_now, tools.records.columns_of(tools.DATA_DIR, "notifications.csv"))
with accounts.acting(farah):
    tools.hiring_decide("Ahmed Mehmood", "accept")
yes("accept the agreement: its notice is read", read("agreement_sent", farah, aid=aid))
hamid, mujtaba = check_setup.as_homeowner("Hamid Raza"), check_setup.as_architect("Mujtaba Saeed")
visits = []
for date in ("2026-12-10", "2026-12-14"):
    with accounts.acting(hamid):
        visits.append(tools.site_visit_request(architect="Mujtaba Saeed", date_text=date, time="10:00 AM",
                                               duration_hours=2, purpose="Roof slab check").get("visit_id"))
with accounts.acting(mujtaba):
    architect.answer_visit("", visits[0], "approve")
yes("approve a site visit: that request's notice is read, the other one stays new",
    read("visit_requested", mujtaba, vid=visits[0]) and waiting("visit_requested", mujtaba, vid=visits[1]))
with accounts.acting(mujtaba):
    architect.answer_visit("", visits[1], "reject", "Away that day", "email")
yes("reject it with the email button: read too", read("visit_requested", mujtaba, vid=visits[1]))
yes("the email approval changes nothing for the homeowner's notices (they are new)", waiting("visit_rejected", hamid))

group("the box on the screen follows: an answered booking is no longer counted")
reset()
c1, c2 = book(ali, "Ahmed Mehmood", 3), book(usman, "Ahmed Mehmood", 5)
screen = app(ARCH, ahmed)
screen.button(key=f"c_ok_{c1}").click().run()
yes("architect: after Accept the box counts one new notice, and Mark all as read is there for it",
    lambda: screen.expander[0].label == ":material/notifications: Notifications (1 new)" and screen.button(key="mark_read_architect"),
    screen.expander[0].label)

group("a box of the page before never draws into the next page (online on 30 December 2026: the whole page went empty)")
# Streamlit forgets the self-refreshing boxes of the page before when a run comes to its end, and most of our pages end earlier (st.stop).
# On a slow line the browser had already asked for such a box: it was drawn into the new page, and the browser showed nothing any more.
# What Streamlit still knows can be drawn, so a page may know only the boxes that it has when it is opened there at once.
reset()
ADMIN, DRAWINGS = "🛠️ Admin panel", {"home_page_shown": "drawings", "home_page_go": True}


def opened(mode, logged_in, **state):
    at = AppTest.from_file(str(HERE / "app.py"), default_timeout=300)
    at.session_state["test_client"] = Scripted()
    at.session_state["logins"], at.session_state["mode"] = check_setup.slots(*logged_in), mode
    for key, value in state.items():
        at.session_state[key] = value
    return at.run()


def boxes(at):
    return set(at._fragment_storage._fragments)


hamid_only, both = [check_setup.as_homeowner("Hamid Raza")], [check_setup.as_homeowner("Hamid Raza"), check_setup.as_architect("Mujtaba Saeed")]
yes("the chat has its boxes: the news, the next step, the list at the side, the line of the server", len(boxes(opened(HOME, hamid_only))) >= 4)
for people, name, mode, state in ((hamid_only, "the admin's login page", ADMIN, {}), (hamid_only, "the architects' login page", ARCH, {}),
                                  (both, "the architect's own page", ARCH, {}), (hamid_only, "the page with the drawings", HOME, DRAWINGS)):
    screen = opened(HOME, people)
    for key, value in state.items():
        screen.session_state[key] = value
    screen.radio(key="mode").set_value(mode).run()
    there, at_once = boxes(screen), boxes(opened(mode, people, **state))
    yes(f"from the chat to {name}: it knows its own boxes and no other", not screen.exception and there == at_once, (len(there), len(at_once)))
    screen.session_state["home_page_shown"], screen.session_state["home_page_go"] = "chat", True
    screen.radio(key="mode").set_value(HOME).run()
    yes("and back in the chat all of its boxes are there", boxes(screen) == boxes(opened(HOME, people)), len(boxes(screen)))

group("local runs are reachable only from this laptop")
config = tomllib.loads((HERE / ".streamlit" / "config.toml").read_text(encoding="utf-8"))
# 26 December 2026: the config names no address, so the online copy can set its own; on a laptop the start command names it
yes("no server.address in the config", "address" not in config["server"], config["server"])
for name in ("README.md", "CLAUDE.md", "docs/HOW_IT_WORKS.md"):
    text = (HERE / name).read_text(encoding="utf-8")
    commands = len(re.findall(r"streamlit run app\.py", text))
    yes(f"every start command in {name} names 127.0.0.1",
        commands and commands == len(re.findall(r"streamlit run app\.py --server\.address 127\.0\.0\.1", text)), commands)
START = HERE / "start_ipv4.py"   # the owner's own file, not in git
if not START.is_file():
    print("skipped: start_ipv4.py is not on this computer (it is not in git), so the address it adds is not checked")
else:
    stub = ("import runpy, sys\nfrom streamlit.web import cli\ncli.main = lambda: print('ARGV ' + '|'.join(sys.argv))\n"
            "sys.argv = sys.argv[1:]\nrunpy.run_path(sys.argv[0], run_name='__main__')")

    def started(*given):
        done = subprocess.run([sys.executable, "-c", stub, str(START), *given], capture_output=True, text=True, timeout=120)
        return done.stdout.strip().rpartition("ARGV ")[2].split("|")
    plain = ["streamlit", "run", "app.py"]
    yes("start_ipv4.py adds --server.address 127.0.0.1", started() == plain + ["--server.address", "127.0.0.1"], started())
    yes("also beside other options", started("--server.port", "8600")
        == plain + ["--server.address", "127.0.0.1", "--server.port", "8600"], started("--server.port", "8600"))
    for given in (("--server.address", "0.0.0.0"), ("--server.address=0.0.0.0",)):
        yes(f"a given address stays the only one: {' '.join(given)}", started(*given) == plain + list(given), started(*given))
yes("the other settings of the file are kept",
    config["server"]["maxUploadSize"] == 30 and config["theme"]["primaryColor"] == "#1A73E8"
    and config["client"]["toolbarMode"] == "minimal" and config["browser"]["gatherUsageStats"] is False, config)

print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
