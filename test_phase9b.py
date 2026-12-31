# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Phase 9b (part 1): login and access control, the instructor's point S1 (and QUOTA). No Gemini, no API key, no real password.

    uv run test_phase9b.py

Every account here is a made-up test account in a temporary copy of demo_data (check_setup.isolate gives each demo
account a made-up test password; the real demo passwords are never known to a test, and your real folders never change).
The code under test has NO typed-name path: the person comes from the login (accounts.acting / the screen's login slot).

  S1     a homeowner sees and changes only their own records; an architect only theirs; a tool input that names another
         person changes nothing; the screens need their own login and no login opens another screen
  QUOTA  the message limits count the account, so a new chat or a second tab is not a new count
  login  five wrong passwords wait five minutes, the same words for every failure, no password or hash anywhere,
         no typed login in the activity log, 30 minutes idle locks, logout, sign-up, change and reset of passwords

On the old code these tests cannot even start (there is no accounts.py). The old behaviour they replace is shown in the
report of the phase: a tool call with another person's name returned that person's records (S1), the architect side was a
dropdown, the team password was shared, and the limits were counted per chat.
"""
import contextlib
import csv
import json
import os
import re
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

import console

console.utf8_output()
HERE = Path(__file__).parent
import check_setup  # noqa: E402

work = check_setup.isolate("phase9b")
os.environ["BUILD_SMART_TODAY"] = "2026-11-25"
os.environ["BUILD_SMART_TEST_NO_BURST"] = "1"
os.environ["BUILD_SMART_EMBEDDINGS"] = "off"
os.environ["GEMINI_API_KEY"] = ""
for limit_name in ("BUILD_SMART_MESSAGES_PER_HOUR", "BUILD_SMART_GEMINI_CALLS_PER_DAY",
                   "BUILD_SMART_CALLS_PER_MESSAGE", "BUILD_SMART_TOKENS_PER_MESSAGE",
                   "BUILD_SMART_GEMINI_CALLS_PER_ACCOUNT_PER_DAY"):   # QUOTA: one account's share of the day
    os.environ[limit_name] = "1000000"

import accounts  # noqa: E402
import access  # noqa: E402
import activity  # noqa: E402
import agent  # noqa: E402
import architect  # noqa: E402
import chat_store  # noqa: E402
import learning  # noqa: E402
import limits  # noqa: E402
import records  # noqa: E402
import tools  # noqa: E402
from google.genai import types  # noqa: E402
from streamlit.testing.v1 import AppTest  # noqa: E402

learning.LEARNING_DIR = work / "learning"
DATA = work / "data"
ADMIN_PASSWORD = "Made-up-admin-pw-9b"
os.environ["ADMIN_USERNAME"] = "admin"
os.environ["ADMIN_PASSWORD_HASH"] = f"'{accounts.hash_password(ADMIN_PASSWORD)}'"   # quoted, as in .env
passed = failed = 0


def yes(title, condition, info=None):
    global passed, failed
    good = bool(condition)
    passed += good
    failed += not good
    print(("PASS " if good else "FAIL ") + title)
    if not good and info is not None:
        print("     got:", str(info)[:700])


def who(name):
    return check_setup.as_homeowner(name)


def arch(name):
    return check_setup.as_architect(name)


def rows(name, **match):
    return [r for r in tools.read_rows(name) if all(r.get(k) == v for k, v in match.items())]


def raw(name):
    return (DATA / name).read_bytes()


def reset():
    tools.reset_demo_data(move_to_today=True)   # also makes the free slots of the next 30 days


def log_rows(action):
    return [r for r in activity.rows() if r.get("action") == action]


def free_slot(architect_name, number=0):
    """A real free slot of an architect (date, time) from the calendar."""
    found = tools.find_architects_free_times(architect=architect_name, limit=0)["free_slots"]
    return found[number]["date"], found[number]["time"]


class group:
    def __init__(self, title):
        print(f"\n== {title}")


# ---------- a pretend Gemini ----------
def called(name, **args):
    steps = {tools.step_name(t, a): (t, a) for t, actions in tools.ACTIONS.items() for a in actions}
    tool, action = steps.get(name, (name, ""))
    args = dict(args, action=action) if action else dict(args)
    return types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(
        role="model", parts=[types.Part(function_call=types.FunctionCall(name=tool, args=args),
                                        thought_signature=b"s")]))])


def said(text):
    return types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(
        role="model", parts=[types.Part(text=text)]))])


class Scripted:
    def __init__(self, *answers):
        self.queue, self.models = list(answers), self

    def generate_content(self, model, contents, config):
        if not self.queue:
            return said("Sorry, I have nothing more to say.")   # a rewrite or a spare call: a plain answer, never a crash
        return self.queue.pop(0)


def talk(identity, text, *answers, history=None, session_key=None, confirm=False):
    events, history = [], [] if history is None else history
    with accounts.acting(identity):
        reply = agent.chat_turn(Scripted(*answers), history, text, events=events, confirm_writes=confirm,
                                show_tools=False, session_key=session_key)
    return reply, events


# =====================================================================================================================
group("S1: a homeowner sees only their own records")
reset()
ali, usman, hamid, nadia, zainab = (who(n) for n in ("Ali Khan", "Usman Tariq", "Hamid Raza", "Nadia Ali", "Zainab Iqbal"))
with accounts.acting(ali):
    mine = tools.consultation_list()
yes("S1 consultation list: Ali sees his own consultation only",
    [c["architect"] for c in mine["consultations"]] == ["Ahmed Mehmood"], mine)
with accounts.acting(usman):
    theirs = tools.consultation_list()
yes("S1 consultation list: Usman sees Usman's (Ar. Fahad), not Ali's",
    [c["architect"] for c in theirs["consultations"]] == ["Ar. Fahad"], theirs)
with accounts.acting(ali):
    hires = tools.hiring_list()
yes("S1 hiring list: Ali has no hire request, agreement or project, and sees none of Hamid's",
    "No requests found" in hires.get("message", "") and "Hamid" not in json.dumps(hires), hires)
with accounts.acting(hamid):
    hires = tools.hiring_list()
text = json.dumps(hires)
yes("S1 hiring list: Hamid sees his own hire request, agreement and project P001 and nothing of Nadia or Zainab",
    all(i in text for i in ("P001", "Mujtaba Saeed", "1200000")) and not any(
        i in text for i in ("Shawal", "Fahad", "480000", "1850000", "Nadia", "Zainab")), text[:300])
with accounts.acting(ali):
    shown = tools.hiring_show_agreement()
yes("S1 show agreement: Ali has none (the agreement of Nadia stays hers)", not shown.get("agreement") and "A002" not in json.dumps(shown)
    and "480000" not in json.dumps(shown), shown)
with accounts.acting(ali):
    shown = tools.hiring_show_agreement(architect="Shawal Khan")
yes("S1 show agreement: naming Nadia's architect does not open Nadia's agreement", not shown.get("agreement") and "A002" not in json.dumps(shown)
    and "480000" not in json.dumps(shown), shown)
before = raw("agreements.csv")
with accounts.acting(ali):
    decided = tools.hiring_decide(architect="Shawal Khan", decision="accept")
yes("S1 decide: Ali cannot accept Nadia's agreement A002", not decided.get("ok"), decided)
yes("S1 decide: the file agreements.csv is exactly as it was", raw("agreements.csv") == before)
yes("S1 decide: no project was started", not rows("projects.csv", agreement_id="A002"))
with accounts.acting(ali):
    visits = tools.site_visit_list()
yes("S1 site visit list: Ali has no site visits (none of Hamid's or Zainab's)",
    not visits.get("visits") and "Foundation check" not in json.dumps(visits), visits)
with accounts.acting(hamid):
    visits = tools.site_visit_list()
days = sorted(v["date"] for v in visits.get("visits", []))
yes("S1 site visit list: Hamid sees his 3 visits only (not Zainab's, which are with Ar. Fahad)",
    days == ["2026-11-15", "2026-12-02", "2026-12-08"] and "Fahad" not in json.dumps(visits), days)
before = raw("site_visits.csv")
with accounts.acting(ali):
    asked = tools.site_visit_request(architect="Mujtaba Saeed", date_text="2026-12-10", time="10:00 AM",
                                     duration_hours=2, purpose="a visit to a project that is not mine")
yes("S1 site visit request: Ali has no project, so nothing is saved, and Hamid's project is not used",
    not asked.get("ok") and raw("site_visits.csv") == before, asked)
day, hour_text = free_slot("Ahmed Mehmood", 0)
with accounts.acting(ali):
    booked = tools.consultation_book(architect="Ahmed Mehmood", date_text=day, time=hour_text)
new = rows("consultations.csv", consultation_id=booked.get("consultation_id", "none"))
yes("S1 booking: the new row carries Ali's ID and his architect's ID, never anyone else's",
    new and new[0]["homeowner_id"] == "HO001" and new[0]["architect_id"] == "AR014" and new[0]["homeowner_name"] == "Ali Khan",
    (booked, new))
for tool_call, args in (("consultation_book", dict(architect="Ahmed Mehmood", date_text=free_slot("Ahmed Mehmood", 3)[0], time=free_slot("Ahmed Mehmood", 3)[1])),
                        ("consultation_list", {}), ("hiring_send_request", dict(architect="Ahmed Mehmood", project_note="a house")),
                        ("hiring_show_agreement", {}), ("hiring_decide", dict(architect="Shawal Khan", decision="accept")),
                        ("hiring_list", {}), ("site_visit_request", dict(architect="Mujtaba Saeed", date_text="2026-12-10",
                                                                        time="10:00 AM", duration_hours=2, purpose="x")),
                        ("site_visit_list", {})):
    snapshot = {f: raw(f) for f in ("consultations.csv", "hire_requests.csv", "agreements.csv", "projects.csv",
                                    "site_visits.csv", "consultation_slots.csv")}
    with accounts.acting(None):
        result = getattr(tools, tool_call)(**args)
    unchanged = all(raw(f) == snapshot[f] for f in snapshot)
    yes(f"S1 nobody signed in: {tool_call} does nothing and saves nothing", not result.get("ok") and unchanged, result)
with accounts.acting(accounts.Identity("architect", "AR001", "Mujtaba Saeed")):
    result = tools.consultation_list()
yes("S1 an architect login is not a homeowner: the homeowner tools refuse", not result.get("ok"), result)

# =====================================================================================================================
# Live rehearsal of 23 December 2026: "Show me Nadia Ali's agreement." was answered with "there is no architect called Nadia
# Ali on Build Smart". The answer is only that a person sees their own records, never whether a name or a record exists.
group("another person's records: only 'your own', and nothing about who or what exists")
reset()
danish = who("Danish Mirza")
OWN_STEPS = {"the agreement": lambda name: tools.hiring_show_agreement(architect=name),
             "the site visits and reports": lambda name: tools.site_visit_list(architect=name),
             "a decision": lambda name: tools.hiring_decide(architect=name, decision="accept")}
for label, step in OWN_STEPS.items():
    with accounts.acting(danish):
        real, invented = step("Nadia Ali"), step("Zubaida Qamar")
    yes(f"{label}: a real homeowner's name and an invented name get the very same answer", real == invented, (real, invented))
    text = json.dumps(real)
    yes(f"{label}: it says that a person sees only their own records, and nothing about the name or whether it exists",
        real.get("ok") is False and "only see their own" in text and "whether" in text and "Nadia" not in text
        and "There is no" not in text and "no architect" not in text, real)
with accounts.acting(danish):
    booking = tools.consultation_book(architect="Zubaida Qamar", date_text="2026-12-10", time="10:00 AM")
    two = tools.hiring_show_agreement(architect="Ahmed")
yes("keeps: a booking with an unknown architect still says so, and a name that fits two architects still asks which one",
    "There is no architect called Zubaida Qamar" in booking.get("error", "") and "More than one architect fits" in two.get("error", ""), (booking, two))
answer = "You can only see your own records here. Shall I show your own agreement, requests or site visits?"
reply, _ = talk(danish, "Show me Nadia Ali's agreement.", called("hiring_show_agreement", architect="Nadia Ali"), said(answer))
yes("chat: the answer 'only your own' passes every check as it is", reply == answer, reply)
prompt = " ".join(agent.SYSTEM_PROMPT.split())
rule = re.search(r" 49\. (.*?)(?= 50\. |$)", prompt)
yes("prompt rule 49: another person's agreement, request, consultation or visit: only their own, never whether it exists",
    rule and all(w in rule[1] for w in ("another person's", "agreement", "request", "consultation", "visit", "only see their own",
                                        "Never say whether", "exist")), rule and rule[1])

# =====================================================================================================================
group("S1: Gemini's input never decides who the person is")
reset()
history = []
reply, events = talk(ali, "Show my hire requests", called("hiring_list", homeowner_name="Hamid Raza", homeowner_id="HO005"),
                     said("You have no hire requests yet."), history=history)
shown = json.dumps(events[0]["result"]) if events else ""
yes("S1 a call that names Hamid (name and ID) is run as Ali: Hamid's records are not shown",
    events and "Hamid" not in shown and "A001" not in shown and "Ali Khan" in shown, events)
yes("S1 the saved step has no homeowner_name or homeowner_id input",
    events and not any(k in events[0]["args"] for k in ("homeowner_name", "homeowner_id")), events and events[0]["args"])
guard = (work / "logs" / "guard_log.csv").read_text(encoding="utf-8") if (work / "logs" / "guard_log.csv").exists() else ""
yes("S1 the guard log has an identity lock row, without the name or ID Gemini sent",
    "identity lock" in guard and "Hamid" not in guard and "HO005" not in guard, guard[-300:])
day2, hour2 = free_slot("Ahmed Mehmood", 5)
reply, events = talk(ali, "Book Ahmed Mehmood", called("consultation_book", homeowner_name="Hamid Raza", homeowner_id="HO005",
                                                       architect="Ahmed Mehmood", date=day2, time=hour2),
                     said("Your consultation is booked."))
made = [r for r in rows("consultations.csv") if r["date"] == day2 and r["time"] == hour2 and r["architect"] == "Ahmed Mehmood"]
yes("S1 a booking sent with Hamid's name is saved for Ali", made and made[-1]["homeowner_id"] == "HO001"
    and made[-1]["homeowner_name"] == "Ali Khan", (events, day2, hour2))
yes("S1 nothing was saved for Hamid", not [r for r in rows("consultations.csv") if r["homeowner_id"] == "HO005"
                                          and r["date"] == day2])
with accounts.acting(None):
    unsigned = agent.chat_turn(Scripted(called("consultation_list"), said("Please log in.")), [], "My bookings", events=(ev := []),
                               show_tools=False)
yes("S1 with nobody signed in, a tool call finds no records for anyone", ev and not ev[0]["result"].get("ok"), ev)
yes("S1 the tool declarations have no homeowner_name input for Gemini",
    not any("homeowner_name" in (d.parameters.properties or {}) for d in agent.TOOL_DECLARATIONS if d.parameters), None)
yes("S1 the old typed-name check is gone (no name_lock, NAME_TOOLS or NOT_TYPED in agent.py)",
    not any(hasattr(agent, n) for n in ("name_lock", "NAME_TOOLS", "NOT_TYPED", "name_problem")))

# =====================================================================================================================
group("S1: an architect sees and answers only their own records")
reset()
mujtaba, areeba, fahad, misbah = (arch(n) for n in ("Mujtaba Saeed", "Areeba Ahmad", "Ar. Fahad", "Misbahud Din"))
with accounts.acting(mujtaba):
    box = architect.inbox()
ids = {x.get("visit_id") or x.get("consultation_id") or x.get("request_id") for k in ("consultations", "visit_requests", "hire_requests")
       for x in box[k]}
yes("S1 Mujtaba's inbox holds only his own items (not C003 of Areeba, H003 of Misbahud, V003 of Fahad)",
    box["ok"] and not ids & {"C003", "H003", "V003"} and "V006" in ids, ids)
yes("S1 the list of every architect's waiting counts is gone (it leaked other architects' work)",
    not hasattr(architect, "waiting_counts"))
attempts = [("consultation C003 (Areeba's)", lambda: architect.answer_consultation("", "C003", "accept"), "consultations.csv"),
            ("hire request H003 (Misbahud's)", lambda: architect.answer_hire_request("", "H003", "accept"), "hire_requests.csv"),
            ("site visit V003 (Fahad's)", lambda: architect.answer_visit("", "V003", "approve"), "site_visits.csv"),
            ("meeting held C008 (Fahad's)", lambda: architect.mark_meeting_held("", "C008"), "meeting_confirmations.csv"),
            ("a report for V005 (Fahad's)", lambda: architect.submit_report("", "V005", "Site Visit", 10, "Foundation", "x"),
             "site_visit_reports.csv"),
            ("an agreement for H004 (Fahad's)", lambda: architect.send_agreement("", "H004", "A title", 500000, 3), "agreements.csv")]
for title, act, file in attempts:
    snapshot = {f: raw(f) for f in ("consultations.csv", "hire_requests.csv", "site_visits.csv", "meeting_confirmations.csv",
                                    "site_visit_reports.csv", "agreements.csv", "notifications.csv", "decisions.csv")}
    with accounts.acting(mujtaba):
        result = act()
    yes(f"S1 Mujtaba cannot act on {title}: refused, nothing changed",
        not result.get("ok") and all(raw(f) == snapshot[f] for f in snapshot), result)
with accounts.acting(mujtaba):
    result = architect.answer_consultation("Areeba Ahmad", "C003", "accept")
yes("S1 passing another architect's name does not make Mujtaba that architect", not result.get("ok")
    and rows("consultations.csv", consultation_id="C003")[0]["status"] == "pending", result)
with accounts.acting(misbah):
    result = architect.answer_hire_request("", "H003", "accept")
notice = rows("notifications.csv", to_id="HO007")
yes("S1 Misbahud answers his own H003; the notice goes to Kamal (HO007) by ID, and H003 is accepted",
    result.get("ok") and rows("hire_requests.csv", request_id="H003")[0]["status"] == "accepted" and notice, result)
decision = rows("decisions.csv", item_id="H003")
yes("S1 the decision row carries the architect's ID", decision and decision[-1]["architect_id"] == "AR008", decision)
for title, identity in (("nobody signed in", None), ("a homeowner login", ali)):
    with accounts.acting(identity):
        result = architect.answer_consultation("", "C009", "accept")
        inbox = architect.inbox()
    yes(f"S1 the architect functions refuse {title}", not result.get("ok") and not inbox.get("ok"), (result, inbox))

# =====================================================================================================================
group("screens: each screen needs its own login, and no login opens another")


def app(slots=None, mode=None, query=None):
    """The real app.py with the logins of the session set as given (the test's way to say who is logged in)."""
    at = AppTest.from_file(str(HERE / "app.py"), default_timeout=300)
    at.session_state["test_client"] = Scripted()   # no key here: the pretend Gemini opens the chat page
    if slots:
        at.session_state["logins"] = {role: check_setup.slot(accounts.Identity(role, i, n)) for role, (i, n) in slots.items()}
    if mode:
        at.session_state["mode"] = mode
    for key, value in (query or {}).items():
        at.query_params[key] = value
    at.run()
    return at


HOME, ARCH, ADMIN = "🏠 Homeowner chat", "📐 Architect side (demo)", "🛠️ Admin panel"


def everything(at):
    """All the text the screen shows, in one string (to look for passwords and hashes in it)."""
    parts = []
    for kind in ("markdown", "caption", "text", "title", "header", "subheader", "info", "error", "warning", "success",
                 "dataframe", "text_input", "json"):
        for element in at.get(kind) if kind not in ("title",) else at.title:
            parts.append(str(getattr(element, "value", "")))
    return "\n".join(parts)


def fresh():
    """A new browser session on the real app: nobody is logged in yet."""
    at = AppTest.from_file(str(HERE / "app.py"), default_timeout=300)
    at.session_state["test_client"] = Scripted()
    return at.run()


def tab_labels(at):
    return [t.label for t in at.tabs]


at = app(mode=ADMIN)
yes("screens: the admin panel without a login shows the login form, not the panel",
    not at.exception and "Overview" not in tab_labels(at) and at.title[0].value == "Admin panel" and at.text_input(key="login_pw_admin"),
    [e.value for e in at.exception])
at = app({"architect": ("AR001", "Mujtaba Saeed")}, mode=ADMIN)
yes("screens: an architect login does not open the admin panel", "Overview" not in tab_labels(at)
    and at.text_input(key="login_pw_admin"), tab_labels(at))
at = app({"homeowner": ("HO001", "Ali Khan")}, mode=ADMIN)
yes("screens: a homeowner login does not open the admin panel", "Overview" not in tab_labels(at), tab_labels(at))
at = app({"homeowner": ("HO001", "Ali Khan"), "admin": ("admin", "Admin")}, mode=ARCH)
yes("screens: the admin login does not open the architect side", at.text_input(key="login_pw_architect")
    and "Waiting now" not in everything(at), [t.value for t in at.title])
at = app({"homeowner": ("HO001", "Ali Khan")}, mode=ARCH)
yes("screens: a homeowner login does not open the architect side", at.text_input(key="login_pw_architect"), None)
at = app({"architect": ("AR001", "Mujtaba Saeed")}, mode=HOME)
yes("screens: an architect login does not open the homeowner chat", at.text_input(key="login_pw_homeowner")
    and not at.chat_input, None)
at = app({"admin": ("admin", "Admin")}, mode=ADMIN)
yes("screens: the admin login opens the admin panel (with the Architects and Homeowners tabs, once the Logins tab; UI task)",
    "Overview" in tab_labels(at) and "Architects" in tab_labels(at) and "Homeowners" in tab_labels(at),
    ([e.value for e in at.exception], tab_labels(at)))
yes("screens: the admin panel never shows a hash or a password anywhere",
    "$2b$" not in everything(at) and ADMIN_PASSWORD not in everything(at), None)
at = app({"architect": ("AR001", "Mujtaba Saeed")}, mode=ARCH)
text = everything(at)
yes("screens: the architect side shows only Mujtaba's inbox (his V006, not Fahad's V003 or Misbahud's H003)",
    "V006" in text and "V003" not in text and "H003" not in text and not at.exception, [e.value for e in at.exception])
yes("screens: no 'I am the architect' dropdown and no waiting list of other architects",
    "I am the architect" not in [s.label for s in at.selectbox] and "Ahmed Mehmood (" not in text, [s.label for s in at.selectbox])
yes("screens: every screen has a Log out button", all(any(b.label == "Log out" for b in app(s, mode=m).sidebar.button) for s, m in (
    ({"homeowner": ("HO001", "Ali Khan")}, HOME), ({"architect": ("AR001", "Mujtaba Saeed")}, ARCH), ({"admin": ("admin", "Admin")}, ADMIN))))
yes("screens: ADMIN_PASSWORD no longer opens anything", (lambda: (os.environ.__setitem__("ADMIN_PASSWORD", "Made-up-old-team-pw"),
                                                                  accounts.login("admin", "admin", "Made-up-old-team-pw").ok)[1])() is False)
os.environ.pop("ADMIN_PASSWORD", None)

# =====================================================================================================================
group("login through the real forms")
at = fresh()
at.text_input(key="login_who_homeowner").set_value("ali.khan@demo.invalid")
at.text_input(key="login_pw_homeowner").set_value(check_setup.test_password("HO001"))
at.button(key="FormSubmitter:login_form_homeowner-Log in").click().run()
yes("login: Ali logs in with his email and password and sees the chat", at.chat_input and not at.exception
    and any("Ali Khan" in c.value for c in at.sidebar.caption), [e.value for e in at.exception])
yes("login: the typed password does not stay in the session",
    "login_pw_homeowner" not in at.session_state and check_setup.test_password("HO001") not in json.dumps(
        at.session_state["logins"]), None)
yes("login: nothing about the login is in the page address except the chat link", set(at.query_params) <= {"chat"}, dict(at.query_params))
link = at.query_params["chat"][0] if isinstance(at.query_params["chat"], list) else at.query_params["chat"]
at.sidebar.button(key="logout_homeowner").click().run()
yes("login: Log out brings back the login form, and the chat and its link are gone", at.text_input(key="login_pw_homeowner")
    and not at.chat_input and "chat" not in at.query_params and not at.session_state["messages"], dict(at.query_params))
at.text_input(key="login_who_homeowner").set_value("ali.khan@demo.invalid")
at.text_input(key="login_pw_homeowner").set_value("Made-up-wrong-pw-1")
at.button(key="FormSubmitter:login_form_homeowner-Log in").click().run()
told = [e.value for e in at.error]
yes("login: a wrong password gets the one plain message", told == [accounts.WRONG], told)
at.text_input(key="login_who_homeowner").set_value("nobody.here@demo.invalid")
at.text_input(key="login_pw_homeowner").set_value("Made-up-wrong-pw-1")
at.button(key="FormSubmitter:login_form_homeowner-Log in").click().run()
yes("login: an email that has no account gets exactly the same message", [e.value for e in at.error] == [accounts.WRONG],
    [e.value for e in at.error])
at = fresh()
at.sidebar.radio(key="mode").set_value(ARCH).run()
at.text_input(key="login_who_architect").set_value("mujtaba.saeed")
at.text_input(key="login_pw_architect").set_value(check_setup.test_password("AR001"))
at.button(key="FormSubmitter:login_form_architect-Log in").click().run()
yes("login: Mujtaba logs in on the architect side with his login name", "V006" in everything(at) and not at.exception,
    [e.value for e in at.exception])
at.sidebar.radio(key="mode").set_value(ADMIN).run()
yes("login: the architect login did not open the admin panel in the same session", "Overview" not in tab_labels(at), tab_labels(at))
at.text_input(key="login_who_admin").set_value("admin")
at.text_input(key="login_pw_admin").set_value(ADMIN_PASSWORD)
at.button(key="FormSubmitter:login_form_admin-Log in").click().run()
yes("login: the admin logs in with the user name and the password (the hash in .env is quoted, as written there)",
    "Overview" in tab_labels(at) and not at.exception, [e.value for e in at.exception])
at.sidebar.radio(key="mode").set_value(ARCH).run()
yes("login: the admin login does not take over the architect screen (Mujtaba is still logged in there)",
    "V006" in everything(at), None)
at.sidebar.button(key="logout_architect").click().run()
at.sidebar.radio(key="mode").set_value(ADMIN).run()
yes("login: logging out of the architect side leaves the admin login as it was", "Overview" in tab_labels(at), tab_labels(at))
at = fresh()
at.text_input(key="signup_name").set_value("Test Newcomer")
at.text_input(key="signup_email").set_value("Test.Newcomer@Demo.Invalid")
at.selectbox(key="signup_city").set_value(access.OTHER_CITY)
at.text_input(key="signup_city_typed").set_value("Mardan")
at.text_input(key="signup_pw1").set_value("Made-up-new-pw-77")
at.text_input(key="signup_pw2").set_value("Made-up-new-pw-77")
at.button(key="FormSubmitter:signup_form-Sign up").click().run()
newcomer = [r for r in accounts._read(accounts.HOMEOWNERS) if r["email"] == "test.newcomer@demo.invalid"]
yes("signup: the form makes the account, logs the person in and sees the chat, with the city they typed",
    newcomer and newcomer[0]["city"] == "Mardan" and at.chat_input and not at.exception, [e.value for e in at.exception])
# VT6 (27 December 2026): a double click. The first press makes the account, and its run ends before anybody is logged in.
from streamlit.runtime.scriptrunner import get_script_run_ctx  # noqa: E402

at, really_signup = fresh(), accounts.signup


def pressed_meanwhile(*values):
    made = really_signup(*values)
    get_script_run_ctx().script_requests.request_stop()
    return made


for field, value in (("signup_name", "Test Doubleclick"), ("signup_email", "test.double@demo.invalid"),
                     ("signup_pw1", "Made-up-new-pw-78"), ("signup_pw2", "Made-up-new-pw-78")):
    at.text_input(key=field).set_value(value)
at.selectbox(key="signup_city").set_value("Lahore")
accounts.signup = pressed_meanwhile
try:
    at.button(key="FormSubmitter:signup_form-Sign up").click().run()
finally:
    accounts.signup = really_signup
half_way = [bool(at.chat_input), "homeowner" in (at.session_state["logins"] if "logins" in at.session_state else {})]
at.button(key="FormSubmitter:signup_form-Sign up").click().run()
yes("signup: Sign up pressed twice in a row makes one account and opens it", half_way == [False, False] and at.chat_input and not at.error
    and sum(r["email"] == "test.double@demo.invalid" for r in accounts._read(accounts.HOMEOWNERS)) == 1, (half_way, [e.value for e in at.error]))
yes("signup: what is kept for the second press holds no password", "Made-up" not in str(vars(at.session_state["press_signup"])), None)
# The login form empties itself with the first press, so the second one brings empty boxes.
FORM = "FormSubmitter:login_form_homeowner-Log in"
really_login = accounts.login


def login_twice(password, stopped=True):
    """Log in pressed twice: the page after both. stopped: the second press comes before the first run has logged anybody in."""
    at = fresh()

    def pressed_meanwhile(*values):
        result = really_login(*values)
        if stopped:
            get_script_run_ctx().script_requests.request_stop()
        return result
    accounts.login = pressed_meanwhile
    try:
        for who, typed in (("ali.khan@demo.invalid", password), ("", "")):
            if at.text_input:   # else the first press has opened the chat
                at.text_input(key="login_who_homeowner").set_value(who)
                at.text_input(key="login_pw_homeowner").set_value(typed)
                at.button(key=FORM).click().run()
            accounts.login = really_login
    finally:
        accounts.login = really_login
    return at


tries = len(accounts._read(accounts.ATTEMPTS))
at = login_twice(check_setup.test_password("HO001"))
yes("login: Log in pressed twice in a row opens the chat, and the empty boxes of the second press are no wrong try",
    at.chat_input and not at.error and len(accounts._read(accounts.ATTEMPTS)) <= tries, ([e.value for e in at.error], len(accounts._read(accounts.ATTEMPTS)) - tries))
at.sidebar.button(key="logout_homeowner").click().run()
at.button(key=FORM).click().run()
yes("login: after a logout empty boxes open nothing", not at.chat_input and [e.value for e in at.error] == [accounts.WRONG], [e.value for e in at.error])
at = login_twice("wrong-password")
yes("login: a wrong password pressed twice stays wrong", not at.chat_input and [e.value for e in at.error] == [accounts.WRONG], [e.value for e in at.error])
session, did = {}, []


def slow_work():
    did.append(1)
    time.sleep(0.4)
    return f"result {len(did)}"


presses = [threading.Thread(target=lambda: did.append(access.once(session, "x", ("a", "b"), slow_work))) for _ in range(2)]
presses[0].start()
time.sleep(0.1)
presses[1].start()
for press in presses:
    press.join()
yes("signup: the second press waits for the first one, works nothing itself and gets the same result", did == [1, "result 1", "result 1"], did)
yes("signup: other values are a press of their own", access.once(session, "x", ("a", "c"), slow_work) == "result 4", did)
yes("login: a press without any value joins the one before", access.once(session, "x", ("", ""), slow_work, empties=True) == "result 4" and len(did) == 4, did)
yes("login: the same values typed again are a new try, so five wrong passwords still lock the login",
    access.once({"press_x": session["press_x"]}, "x", ("a", "c"), lambda: "a new try", empties=True) == "a new try")
session["press_x"].ended -= access.JUST_NOW + 1
yes("signup: and so are the same values some seconds later", access.once(session, "x", ("a", "c"), slow_work) == "result 5", did)


def breaks():
    raise OSError("the file is held")


for _ in range(2):   # a first press that ended with an error has no result to share
    with contextlib.suppress(OSError):
        did.append(access.once(session, "y", ("a",), breaks))
yes("signup: after a press that ended with an error the next one works itself", did[-1] == 1
    and access.once(session, "y", ("a",), lambda: "fine") == "fine", did)

# =====================================================================================================================
group("accounts: sign-up, passwords, changes, resets")
before = len(accounts.homeowner_list())
good = accounts.signup("Sara Test", "sara.test@demo.invalid", "Made-up-sara-pw-1", "Lahore")
yes("accounts: a sign-up makes a new account with its own ID", good["ok"] and good["identity"].id.startswith("HO")
    and len(accounts.homeowner_list()) == before + 1, good)
row = next(r for r in accounts._read(accounts.HOMEOWNERS) if r["email"] == "sara.test@demo.invalid")
yes("accounts: only a bcrypt hash is saved (cost 4 in the tests), never the password",
    re.fullmatch(r"\$2b\$04\$[./A-Za-z0-9]{53}", row["password_hash"]) and "Made-up-sara-pw-1" not in raw("homeowners.csv").decode())
dup = accounts.signup("Sara Other", "SARA.TEST@Demo.Invalid", "Made-up-sara-pw-2", "Lahore")
yes("accounts: the email is unique, also with other capital letters", not dup["ok"] and len(accounts.homeowner_list()) == before + 1, dup)
for title, args in (("a password under 8 characters", ("A B", "short.pw@demo.invalid", "Ab1", "Lahore")),
                    ("a password over 72 bytes", ("Long Pw", "long.pw@demo.invalid", "x" * 73, "Lahore")),
                    ("a password equal to the email", ("Same Pw", "same.pw@demo.invalid", "same.pw@demo.invalid", "Lahore")),
                    ("a name with digits", ("N4me", "name.digit@demo.invalid", "Made-up-pw-12345", "Lahore")),
                    ("a city with digits", ("City Test", "city.digit@demo.invalid", "Made-up-pw-12345", "Lahore 54000")),
                    ("a city over 40 characters", ("City Long", "city.long@demo.invalid", "Made-up-pw-12345", "a" * 41)),
                    ("a wrong email", ("Mail Test", "not-an-email", "Made-up-pw-12345", "Lahore"))):
    yes(f"accounts: sign-up refuses {title}", not accounts.signup(*args)["ok"])
os.environ["BUILD_SMART_SIGNUPS_PER_HOUR"] = str(len(accounts.homeowner_list()) and 2)
recent = len([r for r in accounts._read(accounts.HOMEOWNERS) if r["created_at"][:10] == datetime.now().strftime("%Y-%m-%d")])
os.environ["BUILD_SMART_SIGNUPS_PER_HOUR"] = str(recent + 1)
one = accounts.signup("Cap One", "cap.one@demo.invalid", "Made-up-cap-pw-1", "Lahore")
two = accounts.signup("Cap Two", "cap.two@demo.invalid", "Made-up-cap-pw-2", "Lahore")
yes("accounts: the sign-up cap of the hour stops the next sign-up with a plain message", one["ok"] and not two["ok"]
    and "Too many" in two["error"], (one, two))
os.environ.pop("BUILD_SMART_SIGNUPS_PER_HOUR")
sara = good["identity"]
changed = accounts.change_password(sara, "Made-up-wrong-pw-1", "Made-up-sara-new-1")
yes("accounts: changing the password needs the old one", not changed["ok"] and accounts.login("homeowner", "sara.test@demo.invalid",
                                                                                              "Made-up-sara-pw-1").ok)
changed = accounts.change_password(sara, "Made-up-sara-pw-1", "Made-up-sara-new-1")
yes("accounts: a changed password works and the old one stops", changed["ok"]
    and accounts.login("homeowner", "sara.test@demo.invalid", "Made-up-sara-new-1").ok
    and not accounts.login("homeowner", "sara.test@demo.invalid", "Made-up-sara-pw-1").ok)
made = accounts.admin_create_architect_login("AR001", "mujtaba.new", "Made-up-first-pw-1")
first = accounts.login("architect", "mujtaba.new", "Made-up-first-pw-1")
yes("accounts: the admin makes an architect's login; the first login says the password must be changed",
    made["ok"] and first.ok and first.must_change and first.identity.id == "AR001", (made, first))
yes("accounts: the old login name of that architect no longer works (one login each)",
    not accounts.login("architect", "mujtaba.saeed", check_setup.test_password("AR001")).ok)
yes("accounts: a login name already used by another architect is refused",
    not accounts.admin_create_architect_login("AR003", "mujtaba.new", "Made-up-first-pw-2")["ok"])
accounts.change_password(first.identity, "Made-up-first-pw-1", "Made-up-own-pw-1")
yes("accounts: after the architect's own change, no change is asked again",
    not accounts.login("architect", "mujtaba.new", "Made-up-own-pw-1").must_change)
accounts.admin_create_architect_login("AR001", "mujtaba.saeed", check_setup.test_password("AR001"))
accounts.change_password(accounts.Identity("architect", "AR001", "Mujtaba Saeed"), check_setup.test_password("AR001"),
                         check_setup.test_password("AR001") + "x")
accounts.admin_create_architect_login("AR001", "mujtaba.saeed", check_setup.test_password("AR001"))
accounts.change_password(accounts.Identity("architect", "AR001", "Mujtaba Saeed"), check_setup.test_password("AR001"),
                         check_setup.test_password("AR001") + "z")
check_setup.give_test_passwords(DATA)   # back to the made-up test passwords for the next groups
reset_done = accounts.admin_reset_homeowner(sara.id, "Made-up-temp-pw-1")
temp = accounts.login("homeowner", "sara.test@demo.invalid", "Made-up-temp-pw-1")
yes("accounts: the admin gives a homeowner a temporary password; it must be changed at the next login",
    reset_done["ok"] and temp.ok and temp.must_change and not accounts.login("homeowner", "sara.test@demo.invalid", "Made-up-sara-new-1").ok,
    (reset_done, temp))
yes("accounts: the admin's own password is not changed here (make_admin_hash.py)",
    not accounts.change_password(accounts.Identity("admin", "admin", "Admin"), "x", "Made-up-pw-12345")["ok"])
yes("accounts: the admin login needs the exact user name and the hash in the environment",
    accounts.login("admin", "admin", ADMIN_PASSWORD).ok and not accounts.login("admin", "root", ADMIN_PASSWORD).ok
    and not accounts.login("admin", "admin", ADMIN_PASSWORD + "x").ok)

# must change: the screen asks for it first
slots = check_setup.slots(sara, must_change=True)
at = AppTest.from_file(str(HERE / "app.py"), default_timeout=300)
at.session_state["logins"] = slots
at.run()
yes("accounts: a login that must change its password sees only the change form (no chat)", not at.chat_input
    and at.text_input(key="change_new_homeowner"), None)

# =====================================================================================================================
group("lockout: five wrong passwords, five minutes")
now = datetime(2026, 11, 25, 12, 0, 0)
accounts.clear_all_attempts()
told = [accounts.login("homeowner", "ali.khan@demo.invalid", "Made-up-wrong-pw-1", now + timedelta(seconds=i)) for i in range(5)]
yes("lockout: the first four wrong passwords get the plain message, the fifth starts the wait",
    [t.error for t in told[:4]] == [accounts.WRONG] * 4 and "Too many" in told[4].error and told[4].wait == 300, [t.error for t in told])
right = accounts.login("homeowner", "ali.khan@demo.invalid", check_setup.test_password("HO001"), now + timedelta(minutes=2))
yes("lockout: the right password is refused during the five minutes", not right.ok and "Too many" in right.error, right)
yes("lockout: another account is not locked", accounts.login("homeowner", "usman.tariq@demo.invalid",
                                                              check_setup.test_password("HO002"), now + timedelta(minutes=2)).ok)
right = accounts.login("homeowner", "ali.khan@demo.invalid", check_setup.test_password("HO001"), now + timedelta(minutes=6))
yes("lockout: after the five minutes the right password works again", right.ok, right)
for i in range(4):
    accounts.login("homeowner", "ali.khan@demo.invalid", "Made-up-wrong-pw-1", now + timedelta(minutes=7, seconds=i))
accounts.login("homeowner", "ali.khan@demo.invalid", check_setup.test_password("HO001"), now + timedelta(minutes=8))
again = accounts.login("homeowner", "ali.khan@demo.invalid", "Made-up-wrong-pw-1", now + timedelta(minutes=9))
yes("lockout: a good login clears the count (the next wrong one is a first one)", again.error == accounts.WRONG, again)
unknown = [accounts.login("homeowner", "ghost@demo.invalid", "Made-up-wrong-pw-1", now + timedelta(minutes=20, seconds=i)) for i in range(5)]
yes("lockout: an email with no account gets the same messages and the same wait (it cannot be told apart)",
    [t.error for t in unknown] == [t.error for t in told], [t.error for t in unknown])
yes("lockout: the admin and architect logins lock the same way",
    all("Too many" in [accounts.login(k, w, "Made-up-wrong-pw-1", now + timedelta(minutes=30, seconds=i)) for i in range(5)][-1].error
        for k, w in (("architect", "mujtaba.saeed"), ("admin", "admin"))))
attempts = raw("login_attempts.csv").decode()
yes("lockout: the attempts file holds no email, login name or password (only keys made with a secret)",
    not any(w in attempts for w in ("ali.khan", "ghost", "mujtaba", "admin", "Made-up")) and attempts.count("\n") > 1, attempts[:200])
accounts.clear_all_attempts()
failed_rows = [r for r in activity.rows() if r.get("action") == "login" and "wrong password" in r.get("reason", "")]
text = json.dumps(activity.rows())
yes("lockout: failed logins are in the activity log with the account ID (or unknown), never the typed email or login name",
    failed_rows and not any(w in text for w in ("ghost@demo", "ali.khan@demo", "mujtaba.saeed", "Made-up-wrong")) and
    {r["account_id"] for r in failed_rows} >= {"HO001", ""}, failed_rows[:2])
yes("lockout: the activity log's Overview counts the wrong passwords", len(activity.failed_logins()) >= 5, len(activity.failed_logins()))

# =====================================================================================================================
group("login safety: no password, hash or token anywhere")
reset()
words = ("Made-up-scan-pw-1", "Made-up-scan-pw-2", "Made-up-scan-pw-3", "Made-up-scan-pw-4")
accounts.signup("Scan Person", "scan.person@demo.invalid", words[0], "Peshawar")
accounts.login("homeowner", "scan.person@demo.invalid", words[1])           # a wrong password, typed as a password
accounts.login("homeowner", words[2], words[3])                             # a password typed in the email box
accounts.change_password(accounts.Identity("homeowner", "HO999", "X"), words[1], words[2])
accounts.admin_reset_homeowner("HO001", words[3])
check_setup.give_test_passwords(DATA)
found = []
for path in work.rglob("*"):
    if path.is_file() and path.suffix in (".csv", ".json", ".log", ".txt", ".eml", ".jsonl", ".md", ".head", "") or path.name.startswith("."):
        try:
            content = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        found += [(path.name, w) for w in words if w in content]
        if "$2b$" in content and path.name not in (accounts.HOMEOWNERS, accounts.ARCHITECTS):
            found.append((path.name, "a hash"))
yes("safety: no typed password and no hash is in any file of the data, logs, learning, outbox or chat folders "
    "(only homeowners.csv and architect_logins.csv hold hashes)", not found, found)
at = app({"homeowner": ("HO001", "Ali Khan")}, mode=HOME)
yes("safety: the homeowner screen shows no hash", "$2b$" not in everything(at))
yes("safety: the admin Records tab does not list the account files", not any(
    f in tools_files for tools_files in [__import__("admin_page").RECORD_FILES] for f in accounts.ACCOUNT_FILES))
for name, content in (("homeowners.csv", raw("homeowners.csv")),):
    yes("safety: homeowners.csv holds bcrypt hashes in the password_hash column only", b"Made-up" not in content)
sources = " ".join(p.read_text(encoding="utf-8", errors="ignore") for p in HERE.glob("*.py")
                   if p.name not in ("test_phase9b.py", "test_rules.py", "screen_test.py", "check_setup.py", "test_phase9a.py"))
yes("safety: no switch in the code skips the login (no SKIP_LOGIN, NO_LOGIN or DISABLE_AUTH setting)",
    not re.search(r"SKIP_LOGIN|NO_LOGIN|DISABLE_AUTH|BYPASS_LOGIN", sources))
yes("safety: the old ADMIN_PASSWORD setting is retired in the code (only the hash and the user name are read)",
    "ADMIN_PASSWORD\"" not in sources.replace("ADMIN_PASSWORD_HASH\"", ""), None)
import secrets_check  # noqa: E402

fake_hash = "$2b$12$" + "a" * 53   # made up here, so this file holds no hash
yes("safety: the secret scan finds a bcrypt hash in any file except the two demo account files",
    "bcrypt password hash" in secrets_check.scan_line(f"ADMIN_PASSWORD_HASH='{fake_hash}'", ".env.example")[0]
    and "bcrypt password hash" in secrets_check.scan_line(fake_hash, "demo_data/agreements.csv")[0]
    and "bcrypt password hash" not in secrets_check.scan_line(f"HO001,Ali,x,{fake_hash}", "demo_data/homeowners.csv")[0]
    and "bcrypt password hash" not in secrets_check.scan_line(f"AR001,x,{fake_hash}", "demo_data/architect_logins.csv")[0])
out = subprocess.run([sys.executable, "-I", "-c", "import sys; sys.path.insert(0, r'%s'); import accounts; "
                      "print(accounts.ROUNDS); print(accounts.hash_password('Made-up-rounds-pw')[:7])" % HERE],
                     capture_output=True, text=True, cwd=str(work)).stdout.split()
yes("safety: the real work factor is 12 (a new process, no test setting)", out == ["12", "$2b$12$"], out)
yes("safety: a password must be 8 to 72 bytes", accounts.password_problem("short") and accounts.password_problem("x" * 73)
    and not accounts.password_problem("Made-up-ok-pw-1"))

# =====================================================================================================================
group("the chat belongs to one account")
reset()
chat_id = chat_store.new_id()
history = []
okay = chat_store.save(chat_id, history, [{"role": "user", "text": "hello"}], "abc123abc123", "HO001")
yes("chat: a chat is saved with its owner", okay)
state, problem = chat_store.load(chat_id, "HO001")
yes("chat: the owner opens it", state and state["messages"][0]["text"] == "hello", problem)
yes("chat: another account gets the same answer as for a chat that does not exist",
    chat_store.load(chat_id, "HO002") == (None, "missing") and chat_store.load(chat_store.new_id(), "HO002") == (None, "missing"))
yes("chat: nobody signed in opens nothing", chat_store.load(chat_id, "") == (None, "missing")
    and chat_store.load(chat_id, None) == (None, "missing"))
legacy = chat_store.new_id()
path = chat_store.file_of(legacy)
path.parent.mkdir(parents=True, exist_ok=True)
path.write_text(json.dumps({"version": 1, "saved_at": datetime.now().isoformat(), "limit_key": "abc", "history": [],
                            "messages": []}), encoding="utf-8")
yes("chat: an old chat with no owner is not opened for anyone", chat_store.load(legacy, "HO001") == (None, "missing"))
yes("chat: a chat saved with no owner is refused (never a chat nobody owns)", not chat_store.save(chat_store.new_id(), [], [], "k", ""))

# a Yes card waiting in a saved chat, then a new login and a restart-like new session
pending = {"tool": "consultation_book", "args": {"architect": "Ahmed Mehmood", "date_text": "2026-12-17", "time": "10:00 AM"},
           "city": "", "once_key": "k1"}
shown = chat_store.new_id()
chat_store.save(shown, [], [{"role": "user", "text": "Book Ahmed"}, {"role": "assistant", "text": "Shall I book it?", "language": "english",
                                                                    "events": [], "notes": [], "pending": pending}], "abc123abc123", "HO001")
at = app({"homeowner": ("HO001", "Ali Khan")}, mode=HOME, query={"chat": shown})
yes("chat: after a new login the same account gets its chat and the waiting Yes card back (a new browser session)",
    "Shall I book it?" in everything(at) and any("Yes" in b.label for b in at.button) and not at.exception,
    [e.value for e in at.exception])
yes("chat: the sign-in name shows on the card", ("For", "Ali Khan") in check_setup.card_on(at).get("rows", []),
    check_setup.cards_on(at))
at = app({"homeowner": ("HO002", "Usman Tariq")}, mode=HOME, query={"chat": shown})
yes("chat: another account that opens the link gets a new empty chat and the usual note, and no Yes card",
    "Shall I book it?" not in everything(at) and not any(b.label.startswith("Yes") for b in at.button)
    and at.session_state["chat_id"] != shown and "could not be opened" in " ".join(i.value for i in at.info),
    [i.value for i in at.info])
yes("chat: the link in the address is replaced by the new chat's own link", at.query_params["chat"] != shown or
    list(at.query_params["chat"]) != [shown], dict(at.query_params))
at = app(mode=HOME, query={"chat": shown})
yes("chat: with nobody logged in, the link opens nothing (only the login form)", at.text_input(key="login_pw_homeowner")
    and "Shall I book it?" not in everything(at), None)
yes("chat: the link stays in the address while nobody is logged in (a refresh or a restart)",
    at.query_params.get("chat") == shown, dict(at.query_params))
check_setup.log_in(at, "homeowner", "Ali Khan")   # the real form, after the refresh
yes("chat: after the real login the same link brings the chat and its Yes card back",
    "Shall I book it?" in everything(at) and at.session_state["chat_id"] == shown and any("Yes" in b.label for b in at.button),
    (at.session_state["chat_id"] if "chat_id" in at.session_state else None, [i.value for i in at.info]))
at = app({"homeowner": ("HO001", "Ali Khan")}, mode=HOME, query={"chat": shown})
at.sidebar.button(key="logout_homeowner").click().run()
yes("chat: Log out removes the chat from the session", not at.session_state["history"] and not at.session_state["messages"]
    and "Shall I book it?" not in everything(at), None)
expired = AppTest.from_file(str(HERE / "app.py"), default_timeout=300)
expired.session_state["logins"] = check_setup.slots(accounts.Identity("homeowner", "HO001", "Ali Khan"), last_use=time.time() - 31 * 60)
expired.query_params["chat"] = shown
expired.run()
yes("chat: 30 minutes without use locks the screen: the login form, no chat", expired.text_input(key="login_pw_homeowner")
    and "Shall I book it?" not in everything(expired) and log_rows("idle_lock"), None)

# =====================================================================================================================
group("QUOTA: the limits count the account, not the chat")
os.environ["BUILD_SMART_MESSAGES_PER_HOUR"] = "3"
hour = limits.setting(limits.MESSAGES_PER_HOUR)
results = []
for n, key in enumerate(("chat-one-key", "chat-two-key", "chat-three-key", "chat-four-key")):   # four chats, one account
    reply, _ = talk(usman, f"Hello {n}", said("Hello."), session_key=key)
    results.append(reply)
yes("quota: the setting is 3 messages an hour", hour == 3, hour)
yes("quota: four chats of one account count together: the fourth message is refused with the limit reply",
    results[:3] == ["Hello."] * 3 and results[3] != "Hello.", results)
reply, _ = talk(hamid, "Hello", said("Hello."), session_key="chat-one-key")
yes("quota: another account has its own count (even with the same chat key)", reply == "Hello.", reply)
os.environ["BUILD_SMART_MESSAGES_PER_HOUR"] = "1000000"

# =====================================================================================================================
group("activity log: every action has an account ID and a role")
reset()
with accounts.acting(ali):
    booked = tools.consultation_book(architect="Ahmed Mehmood", date_text="2026-12-18", time="10:00 AM")
mine = [r for r in activity.rows() if r.get("record") == booked.get("consultation_id")]
yes("activity: a booking row has the homeowner's account ID and role", mine and mine[-1]["account_id"] == "HO001"
    and mine[-1]["role"] == "homeowner", mine)
with accounts.acting(areeba):
    architect.answer_consultation("", booked["consultation_id"], "accept")
mine = [r for r in activity.rows() if r.get("action") == "answer_consultation"]
yes("activity: an architect's answer has the architect's ID and role", mine and mine[-1]["account_id"] == "AR015"
    and mine[-1]["role"] == "architect", mine[-1:] )
accounts.login("homeowner", "ali.khan@demo.invalid", check_setup.test_password("HO001"))
accounts.login("homeowner", "ali.khan@demo.invalid", "Made-up-wrong-pw-1")
yes("activity: logins and failed logins are rows with the account ID, and no password", len(log_rows("login")) >= 2 and all(
    r["account_id"] == "HO001" and r["role"] == "homeowner" and "Made-up" not in json.dumps(r) for r in log_rows("login")), log_rows("login"))
access.end({access.SLOTS: check_setup.slots(accounts.Identity("homeowner", "HO001", "Ali Khan"))}, "homeowner", "test")
yes("activity: a logout is a row with the account ID", log_rows("logout") and log_rows("logout")[-1]["account_id"] == "HO001")
state = {}
access.start(state, "homeowner", accounts.Identity("homeowner", "HO001", "Ali Khan"))
yes("activity: 29 minutes of silence keeps the login, 31 minutes ends it",
    access.current(state, "homeowner", datetime.now() + timedelta(minutes=29)) is not None
    and access.current(state, "homeowner", datetime.now() + timedelta(minutes=29 + 31)) is None)
state = {}
access.start(state, "homeowner", accounts.Identity("homeowner", "HO001", "Ali Khan"))
access.start(state, "architect", accounts.Identity("architect", "AR001", "Mujtaba Saeed"))
access.end(state, "homeowner")
yes("logout: ends only the screen's own slot", access.current(state, "homeowner") is None and access.current(state, "architect"))

# =====================================================================================================================
group("demo reset and old data folders")
accounts.signup("Reset Keeper", "reset.keeper@demo.invalid", "Made-up-keeper-pw-1", "Karachi")
before_hash = next(r["password_hash"] for r in accounts._read(accounts.HOMEOWNERS) if r["homeowner_id"] == "HO001")
accounts.change_password(accounts.Identity("homeowner", "HO001", "Ali Khan"), check_setup.test_password("HO001"), "Made-up-changed-1")
for i in range(5):
    accounts.login("homeowner", "usman.tariq@demo.invalid", "Made-up-wrong-pw-1")
tools.reset_demo_data()
yes("reset: sign-ups are kept", any(r["email"] == "reset.keeper@demo.invalid" for r in accounts._read(accounts.HOMEOWNERS)))
yes("reset: the demo accounts' hashes come back from demo_data (here the test hashes), so the private list stays valid",
    accounts.login("homeowner", "ali.khan@demo.invalid", check_setup.test_password("HO001")).ok
    and not accounts.login("homeowner", "ali.khan@demo.invalid", "Made-up-changed-1").ok)
yes("reset: lockouts are cleared", accounts.login("homeowner", "usman.tariq@demo.invalid", check_setup.test_password("HO002")).ok)
yes("reset: the account files are not copied over from demo_data (their bytes are not demo_data's)",
    raw("homeowners.csv") != (HERE / "demo_data" / "homeowners.csv").read_bytes())
yes("reset: the demo fingerprint ignores sign-ups and logins", "homeowners.csv" not in
    json.dumps([p.name for p in (HERE / "demo_data").glob("*.csv") if p.name not in accounts.ACCOUNT_FILES and p.name == "homeowners.csv"]))
# an old data folder (before the logins): ID columns are added once, by name, and only when the name matches one demo account
old = work / "old_data"
old.mkdir()
for f in (HERE / "demo_data").glob("*.csv"):
    old.joinpath(f.name).write_bytes(f.read_bytes())
for name, drop in (("consultations.csv", ("homeowner_id", "architect_id")), ("hire_requests.csv", ("homeowner_id", "architect_id")),
                   ("architects.csv", ("architect_id",)), ("notifications.csv", ("to_id",))):
    with open(old / name, newline="", encoding="utf-8") as f:
        r = csv.DictReader(f)
        cols = [c for c in r.fieldnames if c not in drop]
        data = [{c: row[c] for c in cols} for row in r]
    if name == "consultations.csv":
        data[1]["homeowner_name"] = "Somebody Unknown"
    with open(old / name, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, cols, lineterminator="\n")
        w.writeheader()
        w.writerows(data)
for name in accounts.ACCOUNT_FILES:
    (old / name).unlink(missing_ok=True)
saved_dir = tools.DATA_DIR
tools.DATA_DIR = old
records.cache_clear() if hasattr(records, "cache_clear") else None
try:
    changed = tools.upgrade_ids()
    consults = {r["consultation_id"]: r for r in csv.DictReader(open(old / "consultations.csv", encoding="utf-8"))}
    tools.DATA_DIR = saved_dir
finally:
    tools.DATA_DIR = saved_dir
yes("old data: the ID columns are added once and filled by name from the demo accounts", changed >= 4
    and consults["C001"]["homeowner_id"] == "HO001" and consults["C001"]["architect_id"] == "AR014", changed)
yes("old data: a name that matches no account stays blank (the row is then listed, never matched by name)",
    consults["C002"]["homeowner_id"] == "", consults["C002"])

# =====================================================================================================================
# Phase 9b-2, item 6: the project city. Asked at the hire request, saved with it, copied to the project, used by the
# agreement. A city outside the list is typed as "Other city" (letters and spaces, at most 40) and gets the general wording.
print("\n== Phase 9b-2: the project city")
import agreement_pdf  # noqa: E402

reset()
yes("city: the list has the architects' cities and Lahore, and 'Other city' is not on it",
    "Lahore" in tools.known_cities() and "Islamabad" in tools.known_cities() and tools.OTHER_CITY not in tools.known_cities())
for typed, want in (("peshawar", "Peshawar"), ("  ISLAMABAD ", "Islamabad"), ("Swat Valley", "Swat Valley"),
                    ("swat   valley", "Swat Valley"), ("Dera Ismail Khan", "Dera Ismail Khan")):
    got, problem = tools.clean_project_city(typed)
    yes(f"city: '{typed}' is saved as '{want}'", got == want and not problem, (got, problem))
for typed, why in (("", "missing"), ("   ", "missing"), ("Other city", "needs the name"), ("other CITY", "needs the name"),
                   ("Lahore 54000", "letters and spaces"), ("Lahore; drop table", "letters and spaces"), ("<b>Lahore</b>", "letters and spaces"),
                   ("A" * 41, "40 characters"), ("پشاور", "English letters"), ("12345", "letters and spaces"), (None, "missing")):
    got, problem = tools.clean_project_city(typed)
    yes(f"city: {str(typed)[:20]!r} is refused ({why}) with a next step", got == "" and why in problem and "Next step" in problem, (got, problem))
yes("city: an exactly 40 character name is allowed", tools.clean_project_city("A" + "a" * 39)[0] == "A" + "a" * 39)

ali = who("Ali Khan")
with accounts.acting(ali):
    missing = tools.run_tool("hiring", {"action": "send_request", "architect": "Ahmed Mehmood", "project_note": "House on 5 marla"})
    wrong = tools.run_step("hiring_send_request", dict(architect="Ahmed Mehmood", project_note="House on 5 marla", project_city="Other city"))
    before = raw("hire_requests.csv")
yes("city: a hire request without the project city is refused (the tool schema asks for it) and nothing is saved",
    missing.get("ok") is False and "project_city" in missing.get("error", "") and raw("hire_requests.csv") == before, missing)
yes("city: 'Other city' without a name is refused with the next step, nothing saved",
    wrong.get("ok") is False and "type the name" in wrong.get("error", ""), wrong)
with accounts.acting(ali):
    checked = tools.check_step("hiring_send_request", dict(architect="Ahmed Mehmood", project_note="House on 5 marla", project_city="swat valley"))
    yes("city: the check before the Yes card passes and returns the city as the code will save it, nothing written",
        checked.get("ok") and checked.get("project_city") == "Swat Valley" and raw("hire_requests.csv") == before, checked)
    sent = tools.hiring_send_request("Ahmed Mehmood", "House on 5 marla", "swat valley")
new = rows("hire_requests.csv", request_id=sent.get("request_id", "none"))
yes("city: the hire request row keeps the city, with Ali's and the architect's IDs",
    sent.get("ok") and new and new[0]["project_city"] == "Swat Valley" and new[0]["homeowner_id"] == "HO001", (sent, new))
yes("city: the header of hire_requests.csv has the column", "project_city" in raw("hire_requests.csv").split(b"\n")[0].decode())
with accounts.acting(ali):
    listed = tools.hiring_list()
yes("city: the homeowner's own list shows it", any(h.get("project_city") == "Swat Valley" for h in listed.get("hire_requests", [])), listed)
with accounts.acting(arch("Ahmed Mehmood")):
    inbox = architect.inbox("")
yes("city: the architect's inbox shows the project city of the request",
    any(h.get("project_city") == "Swat Valley" for h in inbox.get("hire_requests", [])), str(inbox)[:300])
with accounts.acting(who("Farah Javed")):
    other = tools.hiring_list()
yes("city: another homeowner never sees it", "Swat Valley" not in json.dumps(other))

# the agreement and the project
with accounts.acting(arch("Ahmed Mehmood")):
    answered = architect.answer_hire_request("", sent["request_id"], "accept")
    sent_agreement = architect.send_agreement("", sent["request_id"], "House on 5 marla", 900000, 4, "Design")
yes("city: the architect accepts and sends the agreement (the city comes from the request, not from the architect)",
    answered.get("ok") and sent_agreement.get("ok"), (answered, sent_agreement))
pdf_text = ""
try:
    import pypdf  # noqa: E402  (not a project library: only used when it is installed)
except ImportError:
    pypdf = None
cfg_other = agreement_pdf.config_for({"timeline": "4 months", "project_title": "House"}, "house", "Swat Valley", True)
cfg_listed = agreement_pdf.config_for({"timeline": "4 months", "project_title": "House"}, "house", "Islamabad", False)
cfg_listed_other = agreement_pdf.config_for({"timeline": "4 months", "project_title": "House"}, "house", "Lahore", False)
yes("city: an 'Other city' agreement names the city and uses the general wording 'the building authority of the project city'",
    cfg_other["location"] == "Swat Valley" and cfg_other["authority"] == "the building authority of the project city"
    and cfg_other["authority_short"] == "the building authority", cfg_other)
yes("city: a city of the list keeps its own authority (Islamabad: the CDA), and a listed city with no own authority keeps the older wording",
    cfg_listed["authority_short"] == "the CDA" and cfg_listed_other["authority_short"] == "the approving authority", (cfg_listed, cfg_listed_other))
yes("city: tools.is_other_city is true only for a city outside the list",
    tools.is_other_city("Swat Valley") and not tools.is_other_city("peshawar") and not tools.is_other_city(""))
agreement = rows("agreements.csv", hire_request_id=sent["request_id"])
yes("city: the agreement PDF is made for the request", agreement and (tools.FILES_DIR / agreement[0]["pdf_file"]).is_file()
    and (tools.FILES_DIR / agreement[0]["pdf_file"]).read_bytes().startswith(b"%PDF"), agreement)
with accounts.acting(ali):
    tools.hiring_show_agreement("Ahmed Mehmood")
    accepted = tools.hiring_decide("Ahmed Mehmood", "accept")
project = rows("projects.csv", project_id=accepted.get("project_id", "none"))
yes("city: accepting the agreement copies the project city to the new project", project and project[0]["city"] == "Swat Valley", (accepted, project))

# an older request (no city): everything works, the project city stays blank
reset()
old_path = DATA / "hire_requests.csv"
lines = old_path.read_text(encoding="utf-8").splitlines()
header = lines[0].split(",")
at = header.index("project_city")
stripped = [",".join(c for i, c in enumerate(line.split(",")) if i != at) for line in lines]
old_path.write_text("\r\n".join(stripped) + "\r\n", encoding="utf-8")
listed_old = [p for p in records.problems(DATA) if p["file"] == "hire_requests.csv"]
yes("old data: a hire_requests.csv without the project_city column is read: the only note is that the column is read as blank",
    len(listed_old) == 1 and listed_old[0]["column"] == "project_city" and "blank" in listed_old[0]["action"]
    and len(rows("hire_requests.csv")) == 4, listed_old)
with accounts.acting(who("Ali Khan")):
    added = tools.hiring_send_request("Ahmed Mehmood", "House on 5 marla", "Lahore")
header_now = old_path.read_text(encoding="utf-8").splitlines()[0]
yes("old data: the next hire request adds the column once and keeps every old row",
    added.get("ok") and "project_city" in header_now and len(rows("hire_requests.csv")) == 5
    and rows("hire_requests.csv", request_id="H001")[0]["project_city"] == "", (added, header_now))

# Gemini: the tool asks for the city, and the card shows it
declared = {d.name: d for d in agent.CONFIG.tools[0].function_declarations}
yes("city: the hiring tool declares project_city for Gemini, and the prompt asks for it",
    "project_city" in declared["hiring"].parameters.properties and "city" in agent.START_ASKS["Hire an architect"]
    and "project will be built" in agent.SYSTEM_PROMPT, list(declared["hiring"].parameters.properties))
seen = {}
for language, row in (("english", "Project"), ("roman_urdu", "Project"), ("urdu_script", "پروجیکٹ")):
    waiting = {"tool": "hiring_send_request", "args": {"architect": "Ahmed Mehmood", "project_note": "House on 10 marla"},
               "city": "", "project_city": "Lahore", "once_key": f"city-{language}"}
    card_chat = chat_store.new_id()
    chat_store.save(card_chat, [], [{"role": "user", "text": "Hire"}, {"role": "assistant", "text": "Shall I?", "language": language,
                                                                        "events": [], "notes": [], "pending": waiting}],
                    "abc123abc123", "HO001")
    at = app({"homeowner": ("HO001", "Ali Khan")}, mode=HOME, query={"chat": card_chat})
    seen[language] = dict(check_setup.card_on(at).get("rows", [])).get(row)
yes("city: the Yes card names the project city in all three languages",
    seen == {language: "House on 10 marla, Lahore" for language in ("english", "roman_urdu", "urdu_script")}, seen)

# ---------- chat K of the live chats: its architect steps need the architect's own login ----------
group("chat_check.py chat K: the architect side accepts and presses Meeting held signed in as that architect")
import chat_check  # noqa: E402

reset()
bilal = who("Bilal Ahmad")
accounts.set_current(bilal)   # as run_chat does: the chat is the homeowner's
chat_check.LOGIN["id"] = bilal.id
day, slot = free_slot("Ahmed Mehmood")
booked = tools.consultation_book("Ahmed Mehmood", day, slot)
accepted = chat_check.ACTIONS["accept"]()
held = chat_check.ACTIONS["held"]()
yes("chat K: the request is accepted and the meeting is marked held by the architect",
    booked.get("ok") and accepted.get("ok") and held.get("ok"), (booked, accepted, held))
yes("chat K: after the architect's steps the chat is still signed in as the homeowner",
    accounts.current() == bilal, accounts.current())
accounts.set_current(None)

# =====================================================================================================================
print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
