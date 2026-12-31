# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Another time, asked by the homeowner (31 December 2026, new_time.py). No Gemini, no API key, a temporary copy of the made-up demo data.

    uv run test_new_time.py

A fixed meeting or visit keeps its old time until the architect agrees; a request that still waits simply moves; the wished time keeps the
architect busy; three wishes for one meeting; what the architect can answer; what ends a wish by itself; the program stopped in the middle;
the words in three languages; the agent with a pretend Gemini; the cards and buttons on the page; Slack and MCP.
"""
import csv
import os
import re
import sys
from datetime import date
from pathlib import Path

import console

console.utf8_output()
HERE = Path(__file__).parent
import check_setup  # noqa: E402

work = check_setup.isolate("newtime")
TODAY = "2026-12-14"   # a Monday
os.environ["BUILD_SMART_TODAY"] = TODAY
os.environ["BUILD_SMART_TEST_NO_BURST"] = "1"
os.environ["BUILD_SMART_EMBEDDINGS"] = "off"
os.environ["GEMINI_API_KEY"] = "pretend-key-never-sent"
import limits  # noqa: E402
for limit_name in limits.SETTING_NAMES:
    os.environ[limit_name] = "1000000"

from google.genai import types  # noqa: E402
from streamlit.testing.v1 import AppTest  # noqa: E402

import accounts  # noqa: E402
import activity  # noqa: E402
import admin_page  # noqa: E402
import agent  # noqa: E402
import alerts  # noqa: E402
import architect  # noqa: E402
import chat_store  # noqa: E402
import drawing_ui  # noqa: E402
import email_approval  # noqa: E402
import learning  # noqa: E402
import mcp_link  # noqa: E402
import new_time as nt  # noqa: E402
import once_only  # noqa: E402
import one_turn  # noqa: E402
import open_update  # noqa: E402
import project_status  # noqa: E402
import records  # noqa: E402
import reminders  # noqa: E402
import slack_text  # noqa: E402
import time_words  # noqa: E402
import tool_specs  # noqa: E402
import tools  # noqa: E402
import updates  # noqa: E402
import visit_time  # noqa: E402
import waiting  # noqa: E402

accounts.ROUNDS = 4
learning.LEARNING_DIR = work / "learning"
LANGUAGES, URDU = ("english", "roman_urdu", "urdu_script"), re.compile("[\u0600-\u06ff]")
passed = failed = 0


def plain(text):
    """The same words with ordinary spaces: dates and times are kept together by spaces that do not break."""
    return str(text).replace("\u00a0", " ")


def text_of(role, text):
    return types.Content(role=role, parts=[types.Part(text=text)])


def yes(title, condition, info=None):
    global passed, failed
    good = bool(condition)
    passed += good
    failed += not good
    print(("PASS " if good else "FAIL ") + title)
    if not good and info is not None:
        print("     got:", str(info)[:1200])


class group:
    """A group of checks. A crash is one failed check; the other groups still run."""
    def __init__(self, name):
        self.name = name

    def __enter__(self):
        print(f"\n== {self.name} ==")

    def __exit__(self, kind, problem, trace):
        if kind and issubclass(kind, Exception):
            import traceback
            yes(f"{self.name}: no crash", False, "".join(traceback.format_exception(kind, problem, trace))[-1500:])
            return True


class Person:
    """with ALI: everything inside happens as this person."""
    def __init__(self, identity):
        self.identity, self.open = identity, []

    def __enter__(self):
        self.open.append(accounts.acting(self.identity))
        self.open[-1].__enter__()
        return self.identity

    def __exit__(self, *problem):
        return self.open.pop().__exit__(*problem)


HAMID, ZAINAB, NADIA, ALI = (Person(check_setup.as_homeowner(name)) for name in ("Hamid Raza", "Zainab Iqbal", "Nadia Ali", "Ali Khan"))
A, B = "Areeba Ahmad", "Shawal Khan"


def as_architect(name):
    return Person(check_setup.as_architect(name))


def rows(name):
    return tools.read_rows(name)


def fresh():
    """The demo data once more, moved to the test's day, and then only what a test makes itself."""
    tools.reset_demo_data(move_to_today=True, clear_chats=False)
    for name in ("consultations.csv", "hire_requests.csv", "agreements.csv", "projects.csv", "site_visits.csv", "visit_changes.csv", "time_changes.csv", "site_visit_reports.csv",
                 "meeting_confirmations.csv", "notifications.csv", "decisions.csv"):
        tools.write_rows(name, [], records.columns_of(tools.DATA_DIR, name))
    tools.slot_rows()


def meeting(day="2026-12-17", at="11:00 AM", who=ALI, whom=A, status="accepted"):
    with who:
        made = tools.consultation_book(whom, day, at)
    assert made.get("ok"), made
    if status == "accepted":
        with as_architect(whom):
            said = architect.answer_consultation(whom, made["consultation_id"], "accept")
        assert said.get("ok"), said
    return made["consultation_id"]


def row(cid):
    return next(r for r in rows("consultations.csv") if r["consultation_id"] == cid)


def slot(day, at, whom=A):
    return next((s["status"] for s in tools.slot_rows() if tools.same(s["architect"], whom) and s["date"] == day and s["time"] == at), "none")


class tools_checking:
    """What a Yes card asks: every rule is checked, nothing is saved."""
    def __enter__(self):
        self.token = tools.checking.set(True)

    def __exit__(self, *problem):
        tools.checking.reset(self.token)


def notes(role):
    return [updates.text(r) for r in rows("notifications.csv") if r["to_role"] == role]


with group("a fixed meeting: the old time stays until the architect agrees"):
    fresh()
    c = meeting()
    with ALI:
        r = tools.run_tool("consultation", {"action": "another_time", "date": "2026-12-18", "time": "2:00 PM"})
    yes("the wish is saved", r.get("ok") and r["status"] == "asks", r)
    yes("the meeting keeps its old time", (row(c)["date"], row(c)["time"], row(c)["status"]) == ("2026-12-17", "11:00 AM", "accepted"), row(c))
    yes("both times keep the architect busy", slot("2026-12-17", "11:00 AM") == slot("2026-12-18", "02:00 PM") == "booked", (slot("2026-12-17", "11:00 AM"), slot("2026-12-18", "02:00 PM")))
    with ZAINAB:
        other = tools.consultation_book(A, "2026-12-18", "2:00 PM")
    yes("nobody else can book the wished time", not other.get("ok") and "already booked" in other["error"], other)
    yes("the architect reads the wish", any("asks for another time for meeting" in t and "2026-12-18 at 02:00 PM" in t for t in notes("architect")), notes("architect"))
    change = rows("time_changes.csv")[0]
    with as_architect(B):
        yes("another architect cannot answer it", not nt.answer(change["change_id"], "accept").get("ok"))
    with ALI:
        yes("the homeowner cannot answer it", not nt.answer(change["change_id"], "accept").get("ok"))
    with as_architect(A):
        said = nt.answer(change["change_id"], "accept")
    yes("the architect agrees", said.get("ok"), said)
    yes("now the meeting has the new time and is still accepted", (row(c)["date"], row(c)["time"], row(c)["status"]) == ("2026-12-18", "02:00 PM", "accepted"), row(c))
    yes("the old time is free again", slot("2026-12-17", "11:00 AM") == "free" and slot("2026-12-18", "02:00 PM") == "booked")
    yes("the homeowner reads it", any("agreed: your meeting" in t and "2026-12-18 at 02:00 PM now" in t for t in notes("homeowner")), notes("homeowner"))
    with as_architect(A):
        again = nt.answer(change["change_id"], "accept")
        keep = nt.answer(change["change_id"], "keep")
    yes("a second press changes nothing and says so", not again.get("ok") and not keep.get("ok") and "already" in again["error"] and row(c)["date"] == "2026-12-18", (again, keep))

with group("the architect keeps the old time"):
    fresh()
    c = meeting()
    with ALI:
        tools.run_tool("consultation", {"action": "another_time", "date": "2026-12-18", "time": "2:00 PM"})
    with as_architect(A):
        said = nt.answer(rows("time_changes.csv")[0]["change_id"], "keep")
    yes("kept", said.get("ok") and "stays on 2026-12-17 at 11:00 AM" in said["message"], said)
    yes("the meeting did not move and the wished time is free", row(c)["date"] == "2026-12-17" and slot("2026-12-18", "02:00 PM") == "free" and slot("2026-12-17", "11:00 AM") == "booked")
    yes("the homeowner reads why", any("not free on 2026-12-18 at 02:00 PM" in t and "stays on 2026-12-17 at 11:00 AM" in t for t in notes("homeowner")), notes("homeowner"))
    with ALI:
        r2 = tools.run_tool("consultation", {"action": "another_time", "date": "2026-12-19", "time": "10:00 AM"})
        r3 = tools.run_tool("consultation", {"action": "another_time", "date": "2026-12-19", "time": "11:00 AM"})
        r4 = tools.run_tool("consultation", {"action": "another_time", "date": "2026-12-21", "time": "10:00 AM"})
    yes("a second and a third wish are fine, the fourth is not", r2.get("ok") and r3.get("ok") and not r4.get("ok") and r4["why"] == "limit_waits", (r2, r3, r4))
    yes("the replaced wish gives its time back", slot("2026-12-19", "10:00 AM") == "free" and slot("2026-12-19", "11:00 AM") == "booked")

with group("a request that still waits simply moves"):
    fresh()
    c = meeting(status="pending")
    with ALI:
        r = tools.run_tool("consultation", {"action": "another_time", "date": "2026-12-18", "time": "2:00 PM"})
    yes("it moves at once and still waits", r.get("ok") and r["status"] == "moves" and (row(c)["date"], row(c)["time"], row(c)["status"]) == ("2026-12-18", "02:00 PM", "pending"), (r, row(c)))
    yes("the old time is free, the new one is kept", slot("2026-12-17", "11:00 AM") == "free" and slot("2026-12-18", "02:00 PM") == "booked")
    yes("the architect reads the new time", any("changed the time of the request for meeting" in t for t in notes("architect")), notes("architect"))
    yes("nothing waits as a wish", not nt.open_changes())
    with as_architect(A):
        said = architect.answer_consultation(A, c, "accept")
    yes("and it can be accepted", said.get("ok") and row(c)["status"] == "accepted", said)

with group("what cannot be asked"):
    fresh()
    with ALI:
        yes("without a meeting", tools.run_tool("consultation", {"action": "another_time", "date": "2026-12-18", "time": "2:00 PM"}).get("why") == "none")
    c = meeting()
    with ALI:
        cases = {"no_date": {}, "same": {"date": "2026-12-17", "time": "11:00 AM"}, "busy": {"date": "2026-12-20", "time": "11:00 AM"},   # a Sunday
                 "not_possible": {"date": "2026-12-10", "time": "11:00 AM"}}
        for why, args in cases.items():
            r = tools.run_tool("consultation", {"action": "another_time", **args})
            yes(f"{why}: nothing is saved, and the reason is named", not r.get("ok") and r.get("why") == why and not rows("time_changes.csv"), r)
        yes("a free time near the wished one is offered", bool(tools.run_tool("consultation", {"action": "another_time", "date": "2026-12-20", "time": "11:00 AM"}).get("nearest_free")))
        yes("beyond 30 days", tools.run_tool("consultation", {"action": "another_time", "date": "2027-02-20", "time": "11:00 AM"}).get("why") == "not_possible")
    with ZAINAB:
        yes("somebody else's meeting cannot be moved", tools.run_step("consultation_another_time", {"date_text": "2026-12-18", "time": "2:00 PM", "seen": f"{c} 2026-12-17 11:00 AM"}).get("why") == "nothing")
    with as_architect(A):
        pass
    tools.append_row("meeting_confirmations.csv", {"confirmation_id": "MC001", "consultation_id": c, "homeowner_name": "Ali Khan", "homeowner_id": row(c)["homeowner_id"], "architect": A,
                                                   "architect_id": row(c)["architect_id"], "meeting_date": "2026-12-17", "meeting_time": "11:00 AM", "confirmed_by": A, "confirmed_at": tools.now_text(), "via": "screen"})
    with ALI:
        r = tools.run_tool("consultation", {"action": "another_time", "date": "2026-12-18", "time": "2:00 PM"})
    yes("a meeting that was held", r.get("why") == "held", r)

with group("the activity log"):
    fresh()
    c = meeting()
    lines = lambda: [r for r in activity.rows() if r["action"] == "consultation_another_time"]
    with ALI:
        tools.run_tool("consultation", {"action": "another_time"})
        yes("a question for the day is no refused action", lines() == [], lines())
        tools.run_tool("consultation", {"action": "another_time", "date": "2026-12-20", "time": "3:00 AM"})
        tools.run_tool("consultation", {"action": "another_time", "date": "2026-12-18", "time": "2:00 PM"})
    yes("a refusal and a wish are written down", [r["result"] for r in lines()] == ["refused", "done"] and lines()[-1]["record"] == c, lines())

with group("what is over is not new any more for the architect"):
    fresh()
    c = meeting()
    new_ones = lambda: [(r["event"], updates.values_of(r).get("when")) for r in updates.unread(as_architect(A).identity) if "time" in r["event"]]
    with ALI:
        nt.ask(nt.MEETING, date_text="2026-12-18", at="2:00 PM")
        nt.ask(nt.MEETING, date_text="2026-12-21", at="2:00 PM")
    yes("asked twice: only the newer one is new", len(new_ones()) == 1 and "2026-12-21" in str(new_ones()[0][1]), new_ones())
    with ALI:
        nt.keep(nt.MEETING)
    yes("taken back: only that is new", [e for e, _ in new_ones()] == ["meeting_time_back"], new_ones())
    yes("and nothing is lost from their list", [r["event"] for r in updates.feed(as_architect(A).identity) if r["event"].startswith("meeting_time")] == ["meeting_time_back", "meeting_time_asked", "meeting_time_asked"])

with group("the homeowner takes the wish back"):
    fresh()
    c = meeting()
    with ALI:
        yes("nothing to take back", tools.run_tool("consultation", {"action": "keep_time"}).get("why") == "nothing_open")
        tools.run_tool("consultation", {"action": "another_time", "date": "2026-12-18", "time": "2:00 PM"})
        r = tools.run_tool("consultation", {"action": "keep_time"})
    yes("taken back, the old time stays, the wished one is free", r.get("ok") and row(c)["date"] == "2026-12-17" and slot("2026-12-18", "02:00 PM") == "free", r)
    with as_architect(A):
        said = nt.answer(rows("time_changes.csv")[0]["change_id"], "accept")
    yes("the architect can no longer agree to it", not said.get("ok") and "took this wish back" in said["error"], said)

with group("a wish ends by itself"):
    fresh()
    c = meeting()
    with ALI:
        tools.run_tool("consultation", {"action": "another_time", "date": "2026-12-18", "time": "2:00 PM"})
    os.environ["BUILD_SMART_TODAY"] = "2026-12-19"
    yes("when the wished time has passed", not nt.open_changes() and slot("2026-12-18", "02:00 PM") != "booked" or not nt.open_changes(), nt.open_changes())
    with as_architect(A):
        yes("and the architect is told so", "has passed" in nt.answer(rows("time_changes.csv")[0]["change_id"], "accept")["error"])
    os.environ["BUILD_SMART_TODAY"] = TODAY
    yes("it waits again on the day before", len(nt.open_changes()) == 1)


def project(who=ALI, whom=A):
    """A running project, made with the steps of the app."""
    c = meeting("2026-12-15", "10:00 AM", who, whom)
    os.environ["BUILD_SMART_TODAY"] = "2026-12-15"
    r = row(c)
    tools.append_row("meeting_confirmations.csv", {"confirmation_id": "MC009", "consultation_id": c, "homeowner_name": r["homeowner_name"], "homeowner_id": r["homeowner_id"], "architect": r["architect"],
                                                   "architect_id": r["architect_id"], "meeting_date": r["date"], "meeting_time": r["time"], "confirmed_by": r["architect"], "confirmed_at": tools.now_text(), "via": "screen"})
    tools.append_row("projects.csv", {"project_id": "P001", "agreement_id": "A001", "homeowner_name": r["homeowner_name"], "homeowner_id": r["homeowner_id"], "architect": r["architect"], "architect_id": r["architect_id"],
                                      "title": "8 marla house", "final_cost_pkr": "900000", "status": "active", "started_on": "2026-12-15", "city": "Islamabad"})
    os.environ["BUILD_SMART_TODAY"] = TODAY


def visit(day="2026-12-22", at="10:00 AM", status="approved", who=ALI, whom=A):
    with who:
        made = tools.site_visit_request(whom, day, at, 2, "Check the footings")
    assert made.get("ok"), made
    if status == "approved":
        with as_architect(whom):
            said = architect.answer_visit(whom, made["visit_id"], "approve")
        assert said.get("ok"), said
    return made["visit_id"]


def v_row(vid):
    return next(r for r in rows("site_visits.csv") if r["visit_id"] == vid)


with group("a site visit that is approved"):
    fresh()
    project()
    v = visit()
    with ALI:
        r = tools.run_tool("site_visit", {"action": "another_time", "date": "2026-12-23", "time": "11:00 AM"})
    yes("the wish is saved and the visit stays", r.get("ok") and r["status"] == "asks" and v_row(v)["date"] == "2026-12-22" and v_row(v)["status"] == "approved", (r, v_row(v)))
    start = tools.slot_moment("2026-12-23", "11:30 AM")
    yes("the wished time keeps the architect busy", "another site visit on 2026-12-23" in tools.busy_with(A, start, start + nt.timedelta(hours=1)), tools.busy_with(A, start, start + nt.timedelta(hours=1)))
    listed = None
    with ALI:
        listed = tools.run_tool("site_visit", {"action": "list"})
    yes("the list says that it waits", "asked for another time, 2026-12-23 at 11:00 AM" in listed["visits"][0]["next_step"], listed)
    with as_architect(A):
        said = nt.answer(rows("time_changes.csv")[0]["change_id"], "accept")
    yes("agreed: the visit has the new time, approved, the same length", said.get("ok") and (v_row(v)["date"], v_row(v)["time"], v_row(v)["status"], v_row(v)["duration_hours"]) == ("2026-12-23", "11:00 AM", "approved", "2"), (said, v_row(v)))
    yes("the visit's own history has it too", rows("visit_changes.csv") and rows("visit_changes.csv")[-1]["to_date"] == "2026-12-23")
    with ALI:
        r = tools.run_tool("site_visit", {"action": "another_time", "date": "2026-12-24", "time": "02:00 PM", "duration_hours": 3})
        back = tools.run_tool("site_visit", {"action": "keep_time"})
    yes("with another length, and taken back", r.get("ok") and back.get("ok") and v_row(v)["date"] == "2026-12-23" and rows("time_changes.csv")[-1]["hours"] == "3", (r, back))
    with ALI:
        late = tools.run_tool("site_visit", {"action": "another_time", "date": "2026-12-24", "time": "05:00 PM"})
    yes("a visit outside the hours is refused", late.get("why") == "not_possible" and late.get("nearest_free"), late)

with group("a site visit that still waits, and one that the architect moved"):
    fresh()
    project()
    v = visit(status="pending")
    with ALI:
        r = tools.run_tool("site_visit", {"action": "another_time", "date": "2026-12-23", "time": "11:00 AM"})
    yes("a waiting request moves", r.get("ok") and r["status"] == "moves" and (v_row(v)["date"], v_row(v)["status"]) == ("2026-12-23", "pending"), (r, v_row(v)))
    with as_architect(A):
        s = visit_time.suggest(v, nt.datetime(2026, 12, 28).date(), "10:00 AM", "I am in Lahore")
    yes("the architect suggests another time", s.get("ok"), s)
    with ALI:
        r = tools.run_tool("site_visit", {"action": "another_time", "date": "2026-12-29", "time": "10:00 AM"})
    yes("then another time is the answer to that, as before", r.get("ok") and "time_card" not in r and v_row(v)["status"] == "pending" and v_row(v)["date"] == "2026-12-29", (r, v_row(v)))

WANT = {"another time": lambda step: step in (nt.ASK, nt.VISIT_ASK), "old time": lambda step: step in (nt.KEEP, nt.VISIT_KEEP), "-": lambda step: step == ""}
with (HERE / "time_words_tests.csv").open(encoding="utf-8", newline="") as table:
    MESSAGES = list(csv.DictReader(table))
SUNDAY = [text_of("user", "I want a consultation with Shawal Khan on Sunday at 10 AM"), text_of("model", "Shawal Khan does not take consultations on Sundays. Which other day and time suits you?")]


def messages(situation, earlier=(), want=None, **more):
    """Every message of the table for this situation, and what it asks for."""
    for expected in WANT if want is None else (want,):
        some = [row_["message"] for row_ in MESSAGES if row_["situation"] == situation and row_["expected"] == expected]
        wrong = [(text, step) for text in some if not WANT[expected]((step := time_words.wants(text, list(earlier), **more)))]
        if some:
            yes(f"{situation}: {len(some)} messages, {'none of them asks for a move' if expected == '-' else expected}", not wrong, wrong)


with group("which messages ask for another time"):   # time_words_tests.csv: in three languages, many of them from the independent review of 31 December 2026
    with ALI:
        fresh()
        messages("nothing is booked")
        yes("somebody with nothing booked who asks about the rule gets the rulebook", time_words.wants("Can I change the time of my meeting?") == "")
        messages("a new booking is talked about", SUNDAY)
        meeting()
        messages("a meeting is fixed")
        messages("a new booking is talked about", SUNDAY)   # the same, while a meeting with somebody else is fixed: that one must not move
        yes("... but the one they name is meant", all(time_words.wants(text, SUNDAY) == nt.ASK for text in (f"Reschedule my meeting with {A} to Monday", f"{A} ke saath meeting ka waqt badal dein", "I cannot come to the meeting on Thursday 17 December")))
        yes("a card for a new booking waits: another day is about that one", not any(time_words.wants(text, [], True) for text in ("I can't come on Monday, make the consultation Tuesday", "another day please, for the meeting", "Monday nahi, kisi aur din meeting rakh dein")))
        yes("the words of the assistant's own question do not trap: it asks a rule, another architect, or the old day is fine", not any(time_words.wants(text, [text_of("model", "Your meeting is on 17 December. " + time_words.ASKED_TIME[0])]) for text in (
            "What is the rate of Shawal Khan?", "Is Shawal Khan free on Friday?", "No, Thursday is fine", "Leave it")))
        yes("a very long message is left to Gemini", time_words.wants("Please move my meeting to Friday " + "and so on " * 20) == "")
        tools.run_tool("consultation", {"action": "another_time", "date": "2026-12-18", "time": "2:00 PM"})
        messages("a meeting wish waits")
        fresh()
        reply = nt.line({"name": nt.ASK, "result": {"why": "no_date", "item": {"kind": nt.MEETING, "architect": A, "date": "2026-12-17", "time": "11:00 AM"}, "nearest_free": []}}, "english")
        meeting()
        asked = [text_of("user", "I cannot come"), types.Content(role="user", parts=[types.Part(function_response=types.FunctionResponse(name="consultation", response={"why": "no_date"}))]), text_of("model", reply)]
        messages("the code asked for the day", asked)
        fresh()
        tools.run_tool("consultation", {"action": "book", "architect": B, "date": "2026-12-18", "time": "10:00 AM"})
        sent = [text_of("user", "Book Shawal Khan on Friday at 10 AM"), text_of("model", "Your consultation request was sent to Shawal Khan for 18 December at 10:00 AM. It waits for his answer.")]
        yes("right after a booking, another day is about that very request", all(time_words.wants(text, sent) == nt.ASK for text in ("Sorry, another day please, Monday, for the consultation", "consultation Monday ko kar dein", "can we make the meeting Monday instead?")))
    with ZAINAB:
        yes("an order with nothing booked gets the tool's answer", time_words.wants("Move my meeting to Friday") == nt.ASK)
    with as_architect(A):
        yes("an architect in the chat asks for nothing here", time_words.wants("Move my meeting to Friday") == "")
    fresh()
    project()
    visit()
    with ALI:
        messages("a visit is fixed")
        yes("many call a site visit a meeting too", time_words.wants("I can't come to the meeting on 22 December") == nt.VISIT_ASK)
        meeting("2026-12-19", "10:00 AM", whom=B)
        messages("a visit is fixed", want="-")
        yes("a visit and a meeting: the word or the day says which", [time_words.wants(text) for text in ("Move my meeting with Shawal Khan to Monday", "I can't come on 19 December", "visit ka waqt badal dein", "I can't come on 22 December")] == [nt.ASK, nt.ASK, nt.VISIT_ASK, nt.VISIT_ASK])
        tools.run_tool("site_visit", {"action": "another_time", "date": "2026-12-23", "time": "11:00 AM"})
        messages("a visit wish waits")
        tools.run_tool("consultation", {"action": "another_time", "date": "2026-12-21", "time": "2:00 PM"})
        yes("two wishes wait and neither is named: always the newer one", {time_words.wants(text) for text in ("Purana waqt hi theek hai", "Keep the old time")} == {nt.KEEP}, [c["asked_at"] for c in nt.open_changes()])
    with ZAINAB:
        yes("without a wish that waits, nothing is taken back", time_words.wants("Keep the old time") == "")
    others = []
    for name in ("feedback_tests.csv", "rag_eval_questions.csv", "safety_tests.csv", "tool_tests.csv", "v2_tests.csv"):
        with (HERE / name).open(encoding="utf-8-sig", newline="") as table:
            others += [row_.get("message") or row_.get("question") or "" for row_ in csv.DictReader(table)]
    with ALI:
        caught = [text for text in others if time_words.wants(text)]
    yes(f"{len(others)} questions of the other check files: only the one that asks to move a meeting", caught == ["Will you change my consultation time for me?"], caught)

with group("two meetings"):
    fresh()
    one, two = meeting("2026-12-17", "11:00 AM"), meeting("2026-12-18", "11:00 AM", whom=B)
    with ALI:
        r = tools.run_tool("consultation", {"action": "another_time", "date": "2026-12-21", "time": "10:00 AM"})
        yes("the tool asks which one", r.get("why") == "which" and len(r["items"]) == 2, r)
        args = {"date_text": "2026-12-21", "time": "10:00 AM"}
        yes("the day that is named chooses it", nt.meant(nt.ASK, args, "Move the meeting on 17 December to 21 December at 10 AM").get("seen", "").startswith(one))
        yes("the day they want does not", "seen" not in nt.meant(nt.ASK, {"date_text": "2026-12-18", "time": "3:00 PM"}, "Move my meeting to 18 December, 3 PM")
            or nt.meant(nt.ASK, {"date_text": "2026-12-18", "time": "3:00 PM"}, "Move my meeting to 18 December, 3 PM")["seen"].startswith(one))
        yes("an architect nobody named, with nothing to move, does not count", "architect" not in nt.meant(nt.ASK, {**args, "architect": "Bilal Rehan"}, "Move my meeting to 21 December"))
        yes("a named one counts", nt.meant(nt.ASK, {**args, "architect": B}, f"Move my meeting with {B} to 21 December")["architect"] == B)
        r = tools.run_tool("consultation", {"action": "another_time", "architect": B, "date": "2026-12-21", "time": "10:00 AM"})
        yes("with the architect it is that one", r.get("ok") and r["consultation_id"] == two, r)

with group("two meetings: the architect they name, also when Gemini leaves the name out"):
    fresh()
    one, two = meeting("2026-12-17", "11:00 AM"), meeting("2026-12-18", "11:00 AM", whom=B)
    with ALI:
        for text in (f"I cannot meet {B} then, can we do 21 December at 10 AM?", f"Main {B} ke saath meeting par nahi aa sakta, isay 21 December ko 10 baje kar dein", "میں شوال خان سے ملاقات پر نہیں آ سکتا، اسے 21 دسمبر کو 10 بجے کر دیں"):
            yes(f"{text[:44]}: that one", nt.meant(nt.ASK, {"date_text": "2026-12-21", "time": "10:00 AM"}, text).get("architect") == B, nt.meant(nt.ASK, {"date_text": "2026-12-21", "time": "10:00 AM"}, text))
        yes("no name in the words: none is made up", "architect" not in nt.meant(nt.ASK, {"date_text": "2026-12-21", "time": "10:00 AM"}, "Move my meeting to 21 December at 10 AM"))

with group("only a day, or only a time"):
    fresh()
    c = meeting()
    with ALI:
        r = tools.run_tool("consultation", {"action": "another_time", "date": "2026-12-18"})
        yes("only a day: the same clock time", r.get("ok") and (r["time_card"]["new_date"], r["time_card"]["new_time"]) == ("2026-12-18", "11:00 AM"), r)
        r = tools.run_tool("consultation", {"action": "another_time", "time": "3:00 PM"})
        yes("only a time: the same day", r.get("ok") and (r["time_card"]["new_date"], r["time_card"]["new_time"]) == ("2026-12-17", "03:00 PM"), r)
        r = tools.run_tool("consultation", {"action": "another_time", "date": "2026-12-17"})
        yes("the day on which they cannot come is no new time: asked for another one, with free times", r.get("why") == "same" and r["nearest_free"], r)

with group("the words, in three languages"):
    for step in nt.KIND_OF:
        kind = nt.KIND_OF[step]
        item = {"kind": kind, "id": "C012", "architect": "Zara Habib", "date": "2026-12-17", "time": "11:00 AM", "status": "accepted"}
        card = {**item, "new_date": "2026-12-18", "new_time": "02:00 PM", "how": "asks", "before": ""}
        results = {"card": {"needs_confirmation": True, "pending": {"time_card": card}}, "card again": {"needs_confirmation": True, "pending": {"time_card": {**card, "before": "2026-12-19 at 10:00 AM"}}},
                   "done": {"ok": True, "time_card": card}, **{why: {"ok": False, "why": why, "item": item, "date": "2026-12-20", "time": "11:00 AM", "nearest_free": ["2026-12-18 at 02:00 PM"]}
                                                                for why in ("no_date", "same", "busy", "not_possible", "limit", "held", "rejected", "passed", "changed", "nothing")},
                   "asked": {"ok": False, "why": "asked", "item": card}, "none": {"ok": False, "why": "none"}, "nothing_open": {"ok": False, "why": "nothing_open"},
                   "which": {"ok": False, "why": "which", "items": [item, {**item, "architect": "Bilal Rehan"}]}}
        for name, result in results.items():
            said = [nt.line({"name": step, "result": result}, language) for language in LANGUAGES]
            good = all(said) and URDU.search(said[2]) and not URDU.search(said[0] + said[1]) and not any("{" in t or "None" in t for t in said)
            if not good or (step == nt.ASK and name in ("card", "done", "busy", "which")):
                print("    ", name, said)
            yes(f"{step}, {name}", good, said)



# =====================================================================================================================
def called(name, **args):
    return types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(role="model", parts=[types.Part(
        function_call=types.FunctionCall(name=name, args=args), thought_signature=b"s")]))])


def said(text):
    return types.GenerateContentResponse(candidates=[types.Candidate(content=text_of("model", text))])


class Scripted:
    """A pretend Gemini: the answers in their order. An exception among them is raised."""
    def __init__(self, *answers):
        self.queue, self.models, self.configs = list(answers), self, []

    def generate_content(self, model, contents, config):
        self.configs.append(config)
        answer = self.queue.pop(0) if self.queue else RuntimeError("no more answers")
        if isinstance(answer, Exception):
            raise answer
        return answer


def forced(config) -> list:
    named = config.tool_config.function_calling_config if config.tool_config else None
    return list(named.allowed_function_names or []) if named else []


def turn(who, text, *answers, history=None, card=None, pressed=False):
    """(the reply, the events, the pretend Gemini, the chat memory)"""
    events, gemini, history = [], Scripted(*answers), history if history is not None else []
    with who:
        reply = agent.chat_turn(gemini, history, text, events=events, confirm_writes=True, show_tools=False, card=card, pressed=pressed)
    return " ".join(reply.split()), events, gemini, history


def card_of(events):
    return next(((e["result"].get("pending") or {}) for e in reversed(events) if e["result"].get("needs_confirmation")), None)


with group("what nobody said is not on the card"):
    offer = [text_of("user", "I cannot come to my meeting"), text_of("model", "Areeba Ahmad is free on 18 December at 2:00 PM. Shall I ask for it?")]
    both = {"date_text": "2026-12-18", "time": "02:00 PM"}
    cases = (("move it to Friday", [], {"date_text"}), ("make it 2 PM", [], {"time"}), ("18 December at 2 PM", [], {"date_text", "time"}), ("Dec 18", [], {"date_text"}), ("Jume ko 3 baje", [], {"date_text", "time"}),
             ("جمعہ کو", [], {"date_text"}), ("can we do it another day?", [], set()), ("yes please", offer, {"date_text", "time"}), ("the first one", offer, {"date_text", "time"}))
    for text, before, kept in cases:
        yes(f"{text}: {', '.join(sorted(kept)) or 'neither a day nor a time'}", set(time_words.only_said(both, text, before)) == kept, time_words.only_said(both, text, before))
    fresh()
    meeting()
    reply, events, _, _ = turn(ALI, "Move my meeting to Friday", called("consultation", action="another_time", date="2026-12-18", time="4:00 PM"))
    yes("Gemini adds 4 PM on its own: the card keeps the clock time of the meeting", card_of(events)["time_card"]["new_time"] == "11:00 AM", card_of(events))

with group("a new booking is talked about: the booking card comes, and nothing else moves"):
    ok_line = said("Please check the details below. Nothing is sent until you say yes.")
    for first in (False, True):
        for text in ("Then please do the consultation on another day, Monday at 10 AM", "Consultation kisi aur din rakh dein, Monday 10 baje", "پھر مشاورت کسی اور دن رکھ دیں، پیر کو 10 بجے", "OK, move the consultation to Monday at 10 AM then"):
            fresh()
            if first:
                meeting()
            _, events, gemini, _ = turn(ALI, text, called("consultation", action="book", architect=B, date="2026-12-21", time="10:00 AM"), *[ok_line] * 5, history=list(SUNDAY))
            card = card_of(events) or {}
            yes(f"{text[:46]}{' (another meeting is fixed)' if first else ''}", forced(gemini.configs[0]) == [] and card.get("tool") == "consultation_book" and card["args"]["architect"] == B, [e["name"] for e in events])
    fresh()
    meeting()
    _, events, _, history = turn(ALI, f"Book a consultation with {B} on Friday 18 December at 10 AM", called("consultation", action="book", architect=B, date="2026-12-18", time="10:00 AM"), *[ok_line] * 5)
    _, events, _, _ = turn(ALI, "I can't come on Friday, make the consultation Monday", called("consultation", action="book", architect=B, date="2026-12-21", time="10:00 AM"), *[ok_line] * 5, history=history, card=card_of(events))
    yes("a booking card waits: the new day goes onto that card", (card_of(events) or {}).get("tool") == "consultation_book" and card_of(events)["args"]["date_text"] == "2026-12-21", [e["name"] for e in events])
    for text in ("Please don't reschedule my meeting", "Cancel my meeting, I am busy that day"):
        _, events, gemini, _ = turn(ALI, text, called("consultation", action="list"), *[ok_line] * 5)
        yes(f"{text}: no question for another day", forced(gemini.configs[0]) == [] and [e["name"] for e in events] == ["consultation_list"], [e["name"] for e in events])

with group("the agent: one message, one Gemini call, the code's own words"):
    fresh()
    c = meeting()
    reply, events, gemini, history = turn(ALI, "Please move my meeting to 18 December at 2 PM", called("consultation", action="book", architect=A, date="2026-12-18", time="2:00 PM"))
    yes("the first call is bound to it, and a second booking becomes another time", forced(gemini.configs[0]) == ["consultation"] and [e["name"] for e in events] == [nt.ASK], [e["name"] for e in events])
    yes("one call, and the card's sentence from the records", len(gemini.configs) == 1 and reply == "Your meeting with Areeba Ahmad is fixed for 17 December at 11:00 AM. Shall I ask Areeba Ahmad for 18 December at 2:00 PM instead? "
        "Until they agree, the old time stays.", reply)
    card = card_of(events)
    yes("the card holds the meeting, both times and what stood on it", card and card["time_card"]["new_time"] == "02:00 PM" and card["args"]["seen"] == f"{c} 2026-12-17 11:00 AM" and not rows("time_changes.csv"), card)
    with ALI:
        shown = one_turn.card_rows(card)
    yes("its rows", [label for label, _ in shown] == ["Architect", "New time", "Until they agree", "For"] and shown[1][1] == "Fri, 18 Dec at 2:00 PM" and shown[2][1] == "Thu, 17 Dec at 11:00 AM", shown)
    reply, events, gemini, history = turn(ALI, "Yes, go ahead", called("consultation", action="another_time", architect=B, date="2026-12-19", time="9:00 AM"), history=history, card=card, pressed=True)
    wish = rows("time_changes.csv")[-1] if rows("time_changes.csv") else {}
    yes("the yes saves what stood on the card, whatever Gemini sends", (wish.get("to_date"), wish.get("to_time"), wish.get("architect")) == ("2026-12-18", "02:00 PM", A), wish)
    yes("and says what is now", reply.startswith("I asked Areeba Ahmad for 18 December at 2:00 PM. Until they answer, your meeting stays on 17 December at 11:00 AM."), reply)
    with ALI:
        done = one_turn.done_words(one_turn.what_was_done(card, events), "english")
    yes("the card with the tick", done[0] == "Sent to the architect" and ("Number", c) in done[1], done)
    again, events, _, _ = turn(ALI, "Yes, go ahead", called("consultation", action="another_time"), history=history, card=card, pressed=True)
    yes("a second yes saves nothing twice", len(rows("time_changes.csv")) == 1, again)
    reply, events, _, _ = turn(ALI, "Meri consultation dikhao", called("consultation", action="list"), said("Aap ki consultation Areeba Ahmad ke saath 17 December ko 11:00 AM par hai."))
    yes("the list holds the wish", "another time, 2026-12-18 at 02:00 PM" in events[0]["result"]["consultations"][0]["next_step"], events[0]["result"])
    reply, events, gemini, history = turn(ALI, "Purana waqt hi theek hai", called("consultation", action="list"))
    yes("taking it back asks first too", [e["name"] for e in events] == [nt.KEEP] and card_of(events) and "wapas" in reply, reply)
    reply, events, _, _ = turn(ALI, "Haan", called("consultation", action="keep_time"), history=history, card=card_of(events), pressed=True)
    yes("then it is taken back", rows("time_changes.csv")[-1]["status"] == nt.WITHDRAWN and reply.startswith("Theek hai."), reply)

with group("the agent asks for the day, and the next message is the answer"):
    fresh()
    meeting()
    reply, events, gemini, history = turn(ALI, "I cannot come to my meeting", called("consultation", action="another_time"))
    yes("it asks, with free times", reply.startswith("Your meeting with Areeba Ahmad is on 17 December at 11:00 AM now. Which day and time do you want instead? Free times nearby:"), reply)
    reply, events, gemini, history = turn(ALI, "18 December at 2 PM", called("consultation", action="book", architect=A, date="2026-12-18", time="2 PM"), history=history)
    yes("the answer goes to the same step", forced(gemini.configs[0]) == ["consultation"] and [e["name"] for e in events] == [nt.ASK] and card_of(events), ([e["name"] for e in events], reply))
    card = card_of(events)
    reply, events, gemini, history = turn(ALI, "No, make it 4 PM", called("consultation", action="another_time", date="2026-12-31", time="4:00 PM"), history=history, card=card)
    new = card_of(events)
    yes("a change of the card keeps what was not named", new and (new["time_card"]["new_date"], new["time_card"]["new_time"]) == ("2026-12-18", "04:00 PM"), new)
    reply, events, gemini, _ = turn(ALI, "I cannot come to my meeting on Thursday", called("consultation", action="another_time", date="2026-12-17", time="11:00 AM"))
    yes("the day on which they cannot come is no wish", card_of(events) is None and "already. Which other day and time do you want?" in reply, reply)
    fresh()
    reply, events, _, _ = turn(ALI, "Move my meeting to Friday", called("consultation", action="another_time", date="2026-12-18"))
    yes("with no meeting it says so", reply == "You have no meeting with a time that I can move.", reply)

with group("the agent without Gemini"):
    fresh()
    meeting()
    for error in (RuntimeError("503 UNAVAILABLE"), limits.LimitReached("daily_calls", 500, 500)):
        reply, events, gemini, history = turn(ALI, "I can't come to my meeting, please find another day", error, error, error, error)
        yes(f"{type(error).__name__}: the code asks for the day, and nothing is saved", [e["name"] for e in events] == [nt.ASK] and "Which day and time do you want instead?" in reply and history[-1].role == "model"
            and not rows("time_changes.csv"), reply)
    reply, events, gemini, history = turn(ALI, "Please move my meeting to Friday", said("I have asked Areeba Ahmad to move your meeting to Friday."))
    yes("Gemini claims it in words: the code asks instead, the claim is gone", "I have asked" not in reply and [e["name"] for e in events] == [nt.ASK] and not rows("time_changes.csv")
        and not any("I have asked" in (p.text or "") for c in history for p in (c.parts or [])), reply)
    with ALI:
        tools.run_tool("consultation", {"action": "another_time", "date": "2026-12-18", "time": "2:00 PM"})
    try:
        turn(ALI, "Keep the old time", *[RuntimeError("503 UNAVAILABLE")] * 4)
        same = False
    except Exception:
        same = True
    yes("taking a wish back never happens without a yes: there the error stays an error", same and rows("time_changes.csv")[-1]["status"] == nt.OPEN)

with group("other cards keep their own way"):
    fresh()
    c = meeting()
    booking = {"tool": "consultation_book", "args": {"architect": B, "date_text": "2026-12-21", "time": "10:00 AM"}, "once_key": "k-booking"}
    reply, events, gemini, _ = turn(ALI, "Make it 3 PM instead", called("consultation", action="book", architect=B, date="2026-12-21", time="3:00 PM"), said("Shall I send it?"), card=booking)
    yes("a booking that waits is changed, not the meeting they have", [e["name"] for e in events][:1] == ["consultation_book"], [e["name"] for e in events])
    with ALI:
        yes("a question keeps the card of another time", not agent.card_goes({"tool": nt.ASK, "args": {"architect": A, "date_text": "2026-12-18", "time": "02:00 PM"}}, "What does a consultation cost?"))
        yes("another day lets it go", agent.card_goes({"tool": nt.ASK, "args": {"architect": A, "date_text": "2026-12-18", "time": "02:00 PM"}}, "Make it 21 December instead"))
    reply, events, gemini, _ = turn(ALI, "When is Shawal Khan free on Friday?", called("consultation", action="another_time", date="2026-12-18", time="2:00 PM"), said("I can look up the free times of Shawal Khan."), said("I can look up the free times of Shawal Khan."))
    yes("a question about somebody's free times starts no wish", not card_of(events), [e["result"] for e in events])

with group("a visit: the agent, the email and the architect who suggested a time"):
    fresh()
    project()
    v = visit()
    sent = len(email_approval._read_outbox()) if hasattr(email_approval, "_read_outbox") else 0
    reply, events, gemini, history = turn(ALI, "I cannot be at the site on 22 December, can we do 23 December?", called("site_visit", action="request", architect=A, date="2026-12-23", time="10:00 AM", duration_hours=2, purpose="Check"))
    card = card_of(events)
    yes("no second visit is asked for", [e["name"] for e in events] == [nt.VISIT_ASK] and card and card["time_card"]["kind"] == nt.VISIT and card["time_card"]["new_date"] == "2026-12-23", (reply, card))
    reply, events, _, _ = turn(ALI, "Yes", called("site_visit", action="another_time"), history=history, card=card, pressed=True)
    yes("saved as a wish, the visit stays approved", v_row(v)["status"] == "approved" and rows("time_changes.csv")[-1]["to_date"] == "2026-12-23" and "stays on 22 December" in reply, reply)
    yes("and no email with Approve and Reject goes out for a visit that is approved", len(email_approval._read_outbox()) == sent)
    with ALI:
        with as_architect(A):
            nt.answer(rows("time_changes.csv")[-1]["change_id"], "keep")
    with as_architect(A):
        visit_time.suggest(v, nt.datetime(2026, 12, 28).date(), "10:00 AM", "")
    with ALI:
        yes("while the architect's own suggestion waits, another day is the answer to that", time_words.wants("Can we do the visit on another day?") == nt.VISIT_ASK)
        r = tools.run_tool("site_visit", {"action": "another_time", "date": "2026-12-29", "time": "10:00 AM"})
    yes("... as before", r.get("ok") and v_row(v)["status"] == "pending" and not nt.said_here(r), r)

with group("one visit is fixed, and the architect suggested a time for another one"):
    fresh()
    project()
    one, two = visit("2026-12-22"), visit("2026-12-21", "2:00 PM", "pending")
    with as_architect(A):
        given = visit_time.suggest(two, date(2026, 12, 28), "10:00 AM", "I am in Lahore")
    _, events, _, _ = turn(ALI, "I cannot be at the site on 22 December. Please move that visit to 24 December", called("site_visit", action="another_time", date="2026-12-24", time="10:00 AM"))
    yes("the day they name is the fixed one: that one moves", given["ok"] and (card_of(events).get("time_card") or {}).get("id") == one, card_of(events))
    _, events, _, _ = turn(ALI, "28 December does not suit me, 29 December at 10 AM please", called("site_visit", action="another_time", date="2026-12-29", time="10:00 AM"))
    yes("the day of the suggested time: it is an answer to that", (card_of(events).get("visit_card") or {}).get("visit_id") == two, card_of(events))
    with ALI:
        nt.ask(nt.VISIT, date_text="2026-12-23", at="11:00 AM", seen=nt.code_of(nt.VISIT, v_row(one)))
    with as_architect(A):
        given = visit_time.suggest(one, date(2026, 12, 30), "10:00 AM", "")
    with ALI:
        tools.run_step("site_visit_another_time", {"date_text": "2026-12-22", "time": "10:00 AM", "seen": visit_time.code_of(v_row(one))})
    with as_architect(A):
        architect.answer_visit(A, one, "approve")
    yes("the architect gave another time themselves: the wish is over, also when the visit gets its first time back", (v_row(one)["date"], v_row(one)["status"]) == ("2026-12-22", "approved") and not nt.open_changes(), (v_row(one), nt.open_changes()))

with group("three times in all, the visit's own day, and only the hours"):
    fresh()
    c = meeting(status="pending")
    with ALI:
        made = [tools.run_tool("consultation", {"action": "another_time", "date": day, "time": "2:00 PM"}) for day in ("2026-12-18", "2026-12-19", "2026-12-21", "2026-12-22")]
    yes("a request that waits moves three times, not more", [r.get("why", "ok") for r in made] == ["ok", "ok", "ok", "limit"] and row(c)["date"] == "2026-12-21", made)
    fresh()
    c = meeting()
    for day in ("2026-12-18", "2026-12-19", "2026-12-21"):
        with ALI:
            tools.run_tool("consultation", {"action": "another_time", "date": day, "time": "2:00 PM"})
        with as_architect(A):
            told = nt.answer(nt.open_changes()[0]["change_id"], "keep")
    lines = [updates.text(next(r for r in reversed(rows("notifications.csv")) if r["event"] == "meeting_time_kept" and r["direction"] == "new"), language) for language in LANGUAGES]
    yes("the third no: nobody is invited to ask again", "can ask for another time" not in told["message"] and "You asked three times" in lines[0] and "teen dafa" in lines[1] and "تین دفعہ" in lines[2], (told, lines))
    fresh()
    project()
    v = visit("2026-12-22")
    with ALI:
        long = tools.run_tool("site_visit", {"action": "another_time", "duration_hours": 3})
        nt.keep(nt.VISIT)
        tools.run_tool("site_visit", {"action": "another_time", "date": "2026-12-21", "time": "11:00 AM"})
    yes("only the hours: the same day and time, longer", long.get("ok") and (long["time_card"]["new_date"], long["time_card"]["new_time"], long["time_card"]["duration_hours"]) == ("2026-12-22", "10:00 AM", "3"), long)
    os.environ["BUILD_SMART_TODAY"] = "2026-12-21"
    with as_architect(A):
        said_ = nt.answer(nt.open_changes()[0]["change_id"], "accept")
    yes("on the wished day itself the architect can still accept", said_.get("ok") and v_row(v)["date"] == "2026-12-21", said_)
    os.environ["BUILD_SMART_TODAY"] = TODAY

with group("a wish that begins or ends is no repair of the calendar"):
    repairs = lambda: [r for r in activity.rows() if r["action"] == "repair_slot"]   # noqa: E731
    fresh()
    c = meeting()
    before = len(repairs())
    with ALI:
        tools.run_tool("consultation", {"action": "another_time", "date": "2026-12-22", "time": "2:00 PM"})
    for day in ("2026-12-23", TODAY, "2026-12-23", "2026-12-19"):
        os.environ["BUILD_SMART_TODAY"] = day
        tools.slot_rows()
    with as_architect(A):
        nt.answer(nt.open_changes()[0]["change_id"], "accept")
    tools.slot_rows()
    yes("the calendar follows, and the admin reads of no repair", len(repairs()) == before and slot("2026-12-22", "02:00 PM") == "booked", repairs()[before:])
    os.environ["BUILD_SMART_TODAY"] = TODAY

with group("who waits: the lists, the status, the reminders, the updates"):
    fresh()
    c = meeting()
    with ALI:
        tools.run_tool("consultation", {"action": "another_time", "date": "2026-12-18", "time": "2:00 PM"})
    waits = [w for w in waiting.items() if w["kind"] == "new time"]
    yes("it waits for the architect, once", len(waits) == 1 and waits[0]["id"] == c and waits[0]["waiting_for"] == A and not waits[0]["late"], waits)
    with as_architect(A):
        box = architect.inbox()
    yes("the architect's list and its number", len(box["new_times"]) == 1 and architect.how_many(box) == 1)
    with ALI:
        shown = project_status.show()
        made = project_status.card(shown)
        lines = {language: [t["text"] for t in project_status.card(shown, language)["theirs"]] for language in LANGUAGES}
    yes("the status says whose turn it is", made["theirs"] and "another time" in made["theirs"][0]["text"] and "18 Dec" in plain(made["theirs"][0]["text"]) and all(lines.values()), lines)
    yes("and the step says both times", any("You asked for" in row["line"] and "18" in row["line"] for row in made["rows"]), made["rows"])
    homeowner_alerts = [alerts.text(a, language) for language in LANGUAGES for a in alerts.homeowner(HAMID.identity if False else ALI.identity) if a["kind"].startswith("wish")]
    yes("Needs attention, in three languages", len(homeowner_alerts) == 3 and "C012" not in "".join(homeowner_alerts) and all(c in t for t in homeowner_alerts), homeowner_alerts)
    yes("the architect's Needs attention names the time they ask for", any("asks for another time" in a["text"] and "18 Dec" in plain(a["text"]) for a in alerts.architect(as_architect(A).identity)), alerts.architect(as_architect(A).identity))
    os.environ["BUILD_SMART_TODAY"] = "2026-12-17"
    late = [w for w in waiting.items() if w["kind"] == "new time"]
    yes("after two days it is late, and the project runs late", late and late[0]["late"], late)
    yes("the meeting that has begun meanwhile is not asked about twice", not [w for w in waiting.items() if w["kind"] == "meeting" and w["id"] == c])
    os.environ["BUILD_SMART_TODAY"] = TODAY
    yes("the reminder has its update", reminders.EVENT_OF["new time"] == ("remind_new_time", "iid") and updates.ADMIN_TO["remind_new_time"] == "architect" and "remind_new_time" in admin_page.EVENT_WORDS)
    for role, who in (("homeowner", ALI.identity), ("architect", as_architect(A).identity)):
        line = next(line for line in updates.feed(who) if line["event"] == "meeting_time_asked")
        yes(f"Open on the update of the {role} leads to the meeting", open_update.place(line) == (open_update.CONSULTATION, c))
    with ALI:
        told = [open_update.for_homeowner(ALI.identity, open_update.CONSULTATION, c, language)["text"] for language in LANGUAGES]
    yes("... and says what waits", all("{" not in t and t for t in told) and "another time" in told[0], told)
    ids, text = open_update.for_architect(as_architect(A).identity, open_update.CONSULTATION, c)
    yes("... for the architect too", ids == [c] and "asks for another time" in text, text)
    yes("every new update has its words for the admin and leads somewhere", all(e in admin_page.EVENT_WORDS and e in open_update.LEADS_TO for e in (
        "meeting_time_asked", "meeting_time_moved", "meeting_time_agreed", "meeting_time_kept", "meeting_time_back", "visit_time_asked", "visit_time_agreed", "visit_time_kept", "visit_time_back", "remind_new_time")))
    news = updates.news_since(ALI.identity, 0)[0]
    yes("the next message tells Gemini what a button saved", True if "C" in news else False, news)

STAYS = re.compile(r"\bstays?\b|\bhi (?:hai|rahe)\b|ہی (?:ہے|رہے)|\bnow\b|\babhi .* ko hai\b", re.IGNORECASE)

with group("the old time goes by before the architect answers"):
    fresh()
    c = meeting("2026-12-16")
    with ALI:
        tools.run_tool("consultation", {"action": "another_time", "date": "2026-12-18", "time": "2:00 PM"})
    os.environ["BUILD_SMART_TODAY"] = "2026-12-17"
    yes("the wish still waits", len(nt.open_changes()) == 1 and nt.late(nt.open_changes()[0]) and slot("2026-12-18", "02:00 PM") == "booked")
    with ALI:
        listed = tools.run_tool("consultation", {"action": "list"})
        told = [open_update.for_homeowner(ALI.identity, open_update.CONSULTATION, c, language)["text"] for language in LANGUAGES]
        shown = project_status.show()
        page = [row_["line"] for language in LANGUAGES for row_ in project_status.card(shown, language)["rows"]]
    warned = [alerts.text(a_, language) for language in LANGUAGES for a_ in alerts.homeowner(ALI.identity) if a_["kind"].startswith("wish")]
    yes("nothing says that the old time stays: Open on an update, Needs attention, the status", len(warned) == 3 and not [t for t in (*told, *warned, *page) if STAYS.search(plain(t))], (told, warned, page))
    yes("nor what Gemini reads", "has passed" in str(listed) and "until then" not in str(listed).lower(), listed)
    with ALI:
        booked = tools.run_tool("consultation", {"action": "book", "architect": A, "date": "2026-12-21", "time": "10:00 AM"})
        r = tools.run_tool("consultation", {"action": "another_time", "date": "2026-12-19", "time": "11:00 AM"})
    yes("a second meeting beside it is not booked, and the reason names the wish", not booked.get("ok") and "They asked for 2026-12-18 at 02:00 PM instead" in booked["error"], booked)
    yes("another wish takes its place", r.get("ok") and r["status"] == "asks" and [w["to_date"] for w in nt.open_changes()] == ["2026-12-19"] and slot("2026-12-18", "02:00 PM") == "free", r)
    said_now = [nt.line({"name": nt.ASK, "result": r}, language) for language in LANGUAGES]
    with ALI, tools_checking():
        card = tools.run_tool("consultation", {"action": "another_time", "date": "2026-12-21", "time": "11:00 AM"})
        back = tools.run_tool("consultation", {"action": "keep_time"})
        asks_day = tools.run_tool("consultation", {"action": "another_time"})
        same = tools.run_tool("consultation", {"action": "another_time", "date": "2026-12-19", "time": "11:00 AM"})
    waiting_card = lambda checked: {"ok": False, "needs_confirmation": True, "pending": {"time_card": checked["time_card"]}}   # noqa: E731
    lines = [nt.line({"name": nt.ASK, "result": waiting_card(card)}, language) for language in LANGUAGES] + [nt.line({"name": nt.KEEP, "result": waiting_card(back)}, language) for language in LANGUAGES] \
        + [nt.line({"name": nt.ASK, "result": why}, language) for why in (asks_day, same) for language in LANGUAGES]
    yes("the cards and the answers say it as it is, in three languages", all(t and "{" not in t and not STAYS.search(plain(t)) for t in (*said_now, *lines)) and len(set(lines)) == 12, [t for t in (*said_now, *lines) if STAYS.search(plain(t)) or not t or "{" in t] or lines)
    with as_architect(A):
        said = nt.answer(nt.open_changes()[0]["change_id"], "keep")
    yes("the architect declines", said.get("ok") and said["message"].startswith("You declined 2026-12-19") and "stays" not in said["message"], said)
    mine_, theirs = notes("homeowner")[-1], notes("architect")[-1]
    yes("both read that the old time has passed", "not free on 2026-12-19 at 11:00 AM" in mine_ and "has passed" in mine_ and "tell me the day" in mine_ and "You declined" in theirs, (mine_, theirs))
    kept = [r_ for r_ in rows("notifications.csv") if r_["event"] == "meeting_time_kept"]
    yes("in three languages", all(not STAYS.search(updates.text(r_, language)) and "{" not in updates.text(r_, language) for r_ in kept for language in LANGUAGES), [updates.text(r_, language) for r_ in kept for language in LANGUAGES])
    with ALI:
        after = tools.run_tool("consultation", {"action": "another_time", "date": "2026-12-21", "time": "11:00 AM"})
        booked = tools.run_tool("consultation", {"action": "book", "architect": A, "date": "2026-12-21", "time": "11:00 AM"})
    yes("then a new meeting can be booked, and nothing is left to move before it", after.get("why") == "passed" and booked.get("ok"), (after, booked))
    os.environ["BUILD_SMART_TODAY"] = TODAY
    fresh()
    project()
    v = visit("2026-12-16")
    with ALI:
        tools.run_tool("site_visit", {"action": "another_time", "date": "2026-12-18", "time": "11:00 AM"})
    os.environ["BUILD_SMART_TODAY"] = "2026-12-17"
    with as_architect(A):
        box = architect.inbox()
    yes("a visit: one thing waits, not also the report of its day", len(box["new_times"]) == len(box["reports_to_write"]) == 1 and architect.how_many(box) == 1 and len(waiting.items()) == 1, (box["new_times"], waiting.items()))
    with ALI:
        listed = tools.run_tool("site_visit", {"action": "list"})
        back = tools.run_tool("site_visit", {"action": "keep_time"})
    yes("a visit: the list says that its time has passed", "The date and time above have passed" in str(listed), listed)
    yes("a wish for a visit is taken back", back.get("ok") and "has passed" in nt.line({"name": nt.VISIT_KEEP, "result": back}, "english") and "has passed" in notes("architect")[-1], (back, notes("architect")[-1]))
    with ALI:
        yes("after that it cannot move any more", tools.run_tool("site_visit", {"action": "another_time", "date": "2026-12-19", "time": "11:00 AM"}).get("why") == "passed")
    os.environ["BUILD_SMART_TODAY"] = TODAY

with group("three wishes are used up, and the last one still waits"):
    fresh()
    c = meeting()
    with ALI:
        for day in ("2026-12-18", "2026-12-19", "2026-12-21"):
            r = tools.run_tool("consultation", {"action": "another_time", "date": day, "time": "11:00 AM"})
        fourth = tools.run_tool("consultation", {"action": "another_time", "date": "2026-12-22", "time": "11:00 AM"})
    told = [nt.line({"name": nt.ASK, "result": fourth}, language) for language in LANGUAGES]
    yes("the fourth is refused, and the answer names the one that waits", r.get("ok") and fourth.get("why") == "limit_waits" and "21 December" in plain(told[0]) and all(told) and "{" not in "".join(told), told)

with group("a file that somebody damaged by hand"):
    fresh()
    c = meeting()
    with ALI:
        tools.run_tool("consultation", {"action": "another_time", "date": "2026-12-18", "time": "2:00 PM"})
    path = tools.DATA_DIR / nt.FILE
    good = path.read_text(encoding="utf-8")
    for how, broken in (("0 bytes", ""), ("without a column", good.replace("to_date", "too_date", 1)), ("gone", None)):
        path.unlink() if broken is None else path.write_text(broken, encoding="utf-8")
        with ALI:
            asked = tools.run_tool("consultation", {"action": "another_time", "date": "2026-12-21", "time": "2:00 PM"})
            listed = tools.run_tool("consultation", {"action": "list"})
            shown = project_status.show()
        yes(f"{how}: no wish is saved, and it says so kindly", asked.get("ok") is False and "cannot be read" in asked["error"] and row(c)["date"] == "2026-12-17", asked)
        yes(f"{how}: the lists and the status still work", listed.get("ok") and shown.get("ok"), (listed, shown))
        with as_architect(A):
            box, answered = architect.inbox(), nt.answer("N001", "accept")
        yes(f"{how}: the architect's page works, and nothing can be answered", box["new_times"] == [] and answered.get("ok") is False and row(c)["date"] == "2026-12-17", answered)
    path.write_text(good, encoding="utf-8")
    path.write_text(good.replace(",2026-12-18,", ",18-something,", 1), encoding="utf-8")
    with ALI:
        shown = project_status.show()
    yes("one row with a date that nobody can read: that row is left out, the pages work, and the admin sees it", nt.open_changes() == [] and shown.get("ok") and any("time_changes" in str(x) for x in tools.read_rows(nt.FILE).skipped)
        or (nt.open_changes() == [] and shown.get("ok") and len(tools.read_rows(nt.FILE).skipped) == 1), tools.read_rows(nt.FILE).skipped)
    path.write_text(good, encoding="utf-8")
    yes("repaired: the wish waits again", len(nt.open_changes()) == 1)

with group("the program stops in the middle"):
    for stop_after in ("the wish", "the calendar", "the update"):
        fresh()
        c = meeting()
        real = {"_book": nt._book, "tell": nt.tell}
        key = once_only.new_key()
        args = {"date_text": "2026-12-18", "time": "2:00 PM", "seen": f"{c} 2026-12-17 11:00 AM"}

        def halt(*a, **k):
            raise KeyboardInterrupt
        if stop_after == "the wish":
            nt._book = halt
        elif stop_after == "the calendar":
            nt.tell = halt
        with ALI:
            try:
                once_only.run(key, nt.ASK, args, tools.run_step, "chat") if stop_after != "the update" else once_only.run(key, nt.ASK, args, tools.run_step, "chat")
            except KeyboardInterrupt:
                pass
            nt._book, nt.tell = real["_book"], real["tell"]
            again = once_only.run(key, nt.ASK, args, tools.run_step, "chat")
        yes(f"after {stop_after}: the same press ends with one wish, one kept time and one update for each",
            again.get("ok") and len(rows("time_changes.csv")) == 1 and slot("2026-12-18", "02:00 PM") == "booked" and sum(r["event"] == "meeting_time_asked" for r in rows("notifications.csv")) == 2,
            (again, len(rows("time_changes.csv")), [r["event"] for r in rows("notifications.csv")]))
    fresh()
    c = meeting()
    with ALI:
        tools.run_tool("consultation", {"action": "another_time", "date": "2026-12-18", "time": "2:00 PM"})
    change = rows("time_changes.csv")[0]["change_id"]
    real = nt._write
    nt._write = lambda *a: (_ for _ in ()).throw(KeyboardInterrupt())
    with as_architect(A):
        try:
            nt.answer(change, "accept")
        except KeyboardInterrupt:
            pass
        nt._write = real
        yes("the architect's press, stopped after the meeting had moved: the next press ends it", nt.answer(change, "accept").get("ok") and row(c)["date"] == "2026-12-18" and rows("time_changes.csv")[0]["status"] == nt.ACCEPTED
            and slot("2026-12-17", "11:00 AM") == "free", rows("time_changes.csv"))

with group("Slack and the server"):
    fresh()
    c = meeting()
    with ALI:
        card = mcp_link.check_step(nt.ASK, {"date_text": "2026-12-18", "time": "2:00 PM"})
        yes("the server checks it without saving", card.get("ok") and card["time_card"]["new_date"] == "2026-12-18" and not rows("time_changes.csv"), card)
        saved = mcp_link.run_step(nt.ASK, {"date_text": "2026-12-18", "time": "2:00 PM"}, key=once_only.new_key())
        yes("and saves it", saved.get("ok") and len(rows("time_changes.csv")) == 1, saved)
        back = mcp_link.run_step(nt.KEEP, {}, key=once_only.new_key())
        yes("and takes it back", back.get("ok"), back)
        pending = {"tool": nt.ASK, "args": {"date_text": "2026-12-18", "time": "02:00 PM"}, "once_key": "k", "time_card": card["time_card"]}
        for language in LANGUAGES:
            text = nt.line({"name": nt.ASK, "result": {"needs_confirmation": True, "pending": pending}}, language)
            blocks = slack_text.reply_blocks({"role": "assistant", "text": text, "language": language, "events": [], "pending": pending})
            words = str(blocks)
            yes(f"Slack shows the card in {language}", "18" in words and "17" in words, words[:600])
    yes("the server still has five tools", len(tool_specs.TOOLS) == 5)

with group("the admin only looks"):
    fresh()
    meeting()
    with ALI:
        tools.run_tool("consultation", {"action": "another_time", "date": "2026-12-18", "time": "2:00 PM"})
    with Person(accounts.Identity("admin", "admin", "admin")):
        yes("the admin cannot answer a wish", not nt.answer(rows("time_changes.csv")[0]["change_id"], "accept").get("ok"))


# =====================================================================================================================
def app(who, messages, **state) -> AppTest:
    at = AppTest.from_file(str(HERE / "app.py"), default_timeout=300)
    at.session_state["logins"] = check_setup.slots(who.identity)
    for key, value in state.items():
        at.session_state[key] = value
    at.run()
    at.session_state["messages"] = messages
    at.session_state["history"] = [text_of("user", "Hello"), text_of("model", "...")]
    return at.run()


def buttons(at, start) -> list:
    return [b for b in at.button if (b.key or "").startswith(start)]


with group("the page: free days and times as buttons"):
    fresh()
    c = meeting()
    with ALI:
        result = tools.run_tool("consultation", {"action": "another_time"})
    for language in LANGUAGES:
        message = {"role": "assistant", "text": nt.line({"name": nt.ASK, "result": result}, language), "language": language, "prompt": "x", "events": [{"name": nt.ASK, "args": {}, "result": result}], "notes": [], "pending": None}
        at = app(ALI, [{"role": "user", "text": "I cannot come"}, message])
        yes(f"{language}: the picker stands under the question", not at.exception and len(buttons(at, "pick_go_")) == 1 and buttons(at, "pick_go_")[0].disabled, (at.exception, [b.key for b in at.button]))
    days = [g for g in at.get("button_group") if (g.key or "").startswith("pick_day_")]
    times = [g for g in at.get("button_group") if (g.key or "").startswith("pick_time_")]
    yes("eight days, and the free times of the first one", len(days) == 1 and len(days[0].options) == 8 and len(times) == 1 and times[0].options, (len(days), len(times)))
    message["language"], message["text"] = "english", nt.line({"name": nt.ASK, "result": result}, "english")
    at = app(ALI, [{"role": "user", "text": "I cannot come"}, message])
    with ALI:
        free = nt.free_days(nt.MEETING, row(c))
    day = list(free)[1]
    next(g for g in at.get("button_group") if (g.key or "").startswith("pick_day_")).set_value(day).run()
    next(g for g in at.get("button_group") if (g.key or "").startswith("pick_time_")).set_value(free[day][0]).run()
    go = buttons(at, "pick_go_")
    yes("a day and a time are chosen: the button is open", go and not go[0].disabled, [b.key for b in go])
    go[0].click().run()
    wish = rows("time_changes.csv")
    yes("one press saves the wish, says so, and the buttons are gone", len(wish) == 1 and (wish[0]["to_date"], wish[0]["to_time"]) == (day, free[day][0]) and not buttons(at, "pick_go_") and not at.exception
        and any("I asked Areeba Ahmad for" in str(s.value) for s in at.success), (wish, at.exception, [s.value for s in at.success]))
    with ALI:
        listed = tools.run_tool("consultation", {"action": "list"})
    at = app(ALI, [{"role": "user", "text": "Show my consultations"}, {"role": "assistant", "text": "One meeting.", "language": "english", "prompt": "x", "events": [{"name": "consultation_list", "args": {}, "result": listed}], "notes": [],
                                                                       "pending": None}])
    yes("under the list: the wish that waits, with Keep the old time", len(buttons(at, "new_time_keep_")) == 1 and not buttons(at, "new_time_change_"), [b.key for b in at.button])
    buttons(at, "new_time_keep_")[0].click().run()
    yes("a press takes it back", rows("time_changes.csv")[0]["status"] == nt.WITHDRAWN and not at.exception, at.exception)
    at.run()
    yes("then Change the time stands there", len(buttons(at, "new_time_change_")) == 1, [b.key for b in at.button])
    buttons(at, "new_time_change_")[0].click().run()
    yes("it opens the picker, and Go back closes it", len(buttons(at, "pick_go_")) == 1 and len(buttons(at, "new_time_back_")) == 1)
    buttons(at, "new_time_back_")[0].click().run()
    yes("closed", not buttons(at, "pick_go_") and len(buttons(at, "new_time_change_")) == 1)
    at = app(ALI, [], **{drawing_ui.PAGE: "status", drawing_ui.GO: True})
    yes("the page Status has it too", len(buttons(at, "new_time_change_status")) == 1 and not at.exception, at.exception)

with group("the page: the same time again, a press that was cut off, and the saved chat"):
    def choose(at, wanted_day, wanted_time):
        next(g for g in at.get("button_group") if (g.key or "").startswith("pick_day_")).set_value(wanted_day).run()
        next(g for g in at.get("button_group") if (g.key or "").startswith("pick_time_")).set_value(wanted_time).run()
        buttons(at, "pick_go_")[0].click().run()
    fresh()
    c = meeting()
    at = app(ALI, [], **{drawing_ui.PAGE: "status", drawing_ui.GO: True})
    for turn_ in (1, 2):
        buttons(at, "new_time_change_")[0].click().run()
        choose(at, "2026-12-15", "10:00 AM")
        yes(f"asked, time {turn_}", [(w["to_date"], w["to_time"]) for w in nt.open_changes()] == [("2026-12-15", "10:00 AM")] and not at.exception, (rows("time_changes.csv"), at.exception))
        buttons(at, "new_time_keep_")[0].click().run()
    yes("taken back twice", [w["status"] for w in rows("time_changes.csv")] == [nt.WITHDRAWN] * 2 and not nt.open_changes())
    fresh()
    c = meeting(status="pending")
    at = app(ALI, [], **{drawing_ui.PAGE: "status", drawing_ui.GO: True})
    for day, clock in (("2026-12-15", "10:00 AM"), ("2026-12-17", "11:00 AM"), ("2026-12-15", "10:00 AM")):
        buttons(at, "new_time_change_")[0].click().run()
        choose(at, day, clock)
        yes(f"a request that waits: there and back, now {day}", (row(c)["date"], row(c)["time"]) == (day, clock) and not at.exception, row(c))
    fresh()
    c = meeting()
    with ALI:
        nt.ask(nt.MEETING, date_text="2026-12-18", at="2:00 PM")
        again = nt.saved_already(nt.ASK, c, "2026-12-18", "02:00 PM")
        other = nt.saved_already(nt.ASK, c, "2026-12-19", "02:00 PM")
        yes("a press that was cut off after the save: the records say what was saved", "I asked Areeba Ahmad for 18 December" in nt.line({"name": nt.ASK, "result": again}, "english") and other is None, (again, other))
        nt.keep(nt.MEETING)
        yes("... the same for a wish that was taken back", nt.saved_already(nt.KEEP, c)["status"] == "kept" and nt.saved_already(nt.ASK, c, "2026-12-18", "02:00 PM") is None)
    fresh()
    c = meeting()
    with ALI:
        result = tools.run_tool("consultation", {"action": "another_time"})
    at = app(ALI, [{"role": "user", "text": "I cannot come"}, {"role": "assistant", "text": nt.line({"name": nt.ASK, "result": result}, "english"), "language": "english", "prompt": "x", "events": [{"name": nt.ASK, "args": {}, "result": result}],
                                                               "notes": [], "pending": None}])
    choose(at, "2026-12-15", "10:00 AM")
    kept, _ = chat_store.load(at.session_state["chat_id"], at.session_state["chat_owner"])
    yes("the saved chat knows the press", kept is not None and any("new_time_saved" in m for m in kept["messages"]), kept and [list(m) for m in kept["messages"]])

with group("the page, when the old time has gone by while the wish waits"):
    fresh()
    c = meeting("2026-12-16")
    with ALI:
        tools.run_tool("consultation", {"action": "another_time", "date": "2026-12-18", "time": "2:00 PM"})
    os.environ["BUILD_SMART_TODAY"] = "2026-12-17"
    with ALI:
        listed = tools.run_tool("consultation", {"action": "list"})
    for language, button in (("english", "Take it back"), ("roman_urdu", "Wapas lein"), ("urdu_script", "واپس لیں")):
        at = app(ALI, [{"role": "user", "text": "my meetings"}, {"role": "assistant", "text": "Here they are.", "language": language, "events": [{"name": "consultation_list", "args": {}, "result": listed}]}])
        line = " ".join(plain(m.value) for m in at.caption if "18" in m.value)
        yes(f"{language}: the line says what waits, and the button takes it back", [b.label for b in buttons(at, "new_time_keep_")] == [button] and line and not STAYS.search(line) and not at.exception, (line, [b.label for b in buttons(at, "new_time_keep_")], at.exception))
    buttons(at, "new_time_keep_")[0].click().run()
    yes("taken back, the green line says that the time has passed, and nothing is left to press", not nt.open_changes() and not buttons(at, "new_time_") and any("گزر چکا ہے" in str(m.value) for m in at.success) and not at.exception, [m.value for m in at.success])
    os.environ["BUILD_SMART_TODAY"] = TODAY

with group("two that can move: which one? One button for each"):
    fresh()
    one, two = meeting("2026-12-17", "11:00 AM"), meeting("2026-12-18", "11:00 AM", whom=B)
    with ALI:
        which = tools.run_tool("consultation", {"action": "another_time"})
    said_which = {"role": "assistant", "text": nt.line({"name": nt.ASK, "result": which}, "english"), "language": "english", "events": [{"name": nt.ASK, "args": {}, "result": which}]}
    at = app(ALI, [{"role": "user", "text": "I cannot come to the meeting"}, said_which])
    both = buttons(at, "new_time_change_chat")
    yes("it asks which one, with a button for each", which.get("why") == "which" and len(both) == 2 and A in plain(both[0].label) and B in plain(both[1].label) and not at.exception, [b.label for b in both])
    both[1].click().run()
    yes("a press opens the free times of that one", not at.exception and any(B in plain(m.value) for m in at.markdown if m.value.startswith("#####")) and not buttons(at, "new_time_change_chat"), [m.value for m in at.markdown][:9])
    next(p for p in at.pills if p.key.startswith("pick_time_chat")).set_value("02:00 PM").run()
    buttons(at, "pick_go_chat")[0].click().run()
    yes("saved: one green line, the question is answered, and one button takes it back", not at.exception and len(nt.open_changes()) == 1 and not buttons(at, "new_time_change_chat") and len(buttons(at, "new_time_keep_chat")) == 1
        and not any("Until they answer," in plain(c.value) for c in at.caption), (at.exception, [b.key for b in at.button if b.key], [c.value for c in at.caption]))

with group("the architect's side"):
    fresh()
    c = meeting()
    with ALI:
        tools.run_tool("consultation", {"action": "another_time", "date": "2026-12-18", "time": "2:00 PM"})

    def side(name):
        at = AppTest.from_file(str(HERE / "architect_page.py"), default_timeout=300)
        at.session_state["logins"] = check_setup.slots(check_setup.as_architect(name))
        return at.run()
    at = side(A)
    text = plain("\n".join(m.value for m in at.markdown)).replace("\\", "")   # the page writes signs such as : with a stroke in front
    yes("the section with the wish, both times and two buttons", not at.exception and any("Requests for another time (1)" in s.value for s in at.subheader) and "Fri, 18 Dec at 2:00 PM" in text and "Thu, 17 Dec at 11:00 AM" in text
        and len(buttons(at, "t_ok_")) == len(buttons(at, "t_no_")) == 1, (at.exception, [s.value for s in at.subheader]))
    yes("another architect has no such section", not any("another time" in s.value for s in side(B).subheader))
    buttons(at, "t_ok_")[0].click().run()
    yes("Accept new time moves the meeting, and a card says it", row(c)["date"] == "2026-12-18" and any("is on" in str(s.value) for s in at.success) and not at.exception, (row(c), at.exception))
    fresh()
    project()
    v = visit()
    with ALI:
        tools.run_tool("site_visit", {"action": "another_time", "date": "2026-12-23", "time": "11:00 AM"})
    at = side(A)
    yes("a visit too, and its own card says that the answer stands above", any("Answer it above" in c_.value for c_ in at.caption) and len(buttons(at, "t_ok_")) == 1, at.exception)
    buttons(at, "t_no_")[0].click().run()
    yes("Keep old time", v_row(v)["date"] == "2026-12-22" and rows("time_changes.csv")[-1]["status"] == nt.KEPT and not at.exception)
    fresh()
    c = meeting("2026-12-16")
    with ALI:
        tools.run_tool("consultation", {"action": "another_time", "date": "2026-12-18", "time": "2:00 PM"})
    os.environ["BUILD_SMART_TODAY"] = "2026-12-17"
    at = side(A)
    text = plain("\n".join(m.value for m in at.markdown)).replace("\\", "")
    yes("the old time has gone by: there is nothing to keep, so the button says Decline", "It was for: Wed, 16 Dec" in text and [b.label for b in buttons(at, "t_no_")] == ["Decline new time"], (text[-300:], [b.label for b in buttons(at, "t_no_")]))
    count = lambda: next(c_.value for c_ in at.caption if "waiting" in c_.value.lower())   # noqa: E731
    yes("the wish and the meeting to confirm are one thing", count() == f"Waiting now for {A}: 1", count())
    buttons(at, "t_ok_")[0].click().run()
    yes("it can still be accepted", row(c)["date"] == "2026-12-18" and not at.exception, row(c))
    os.environ["BUILD_SMART_TODAY"] = TODAY
    fresh()
    c = meeting("2026-12-16")
    with ALI:
        tools.run_tool("consultation", {"action": "another_time", "date": "2026-12-18", "time": "2:00 PM"})
    os.environ["BUILD_SMART_TODAY"] = "2026-12-17"
    at = side(A)
    buttons(at, "t_no_")[0].click().run()
    yes("declined: the meeting can still be confirmed, and that waits for the architect", count() == f"Waiting now for {A}: 1" and any("Meetings to confirm (1)" in s.value for s in at.subheader) and not at.exception, (count(), at.exception))
    os.environ["BUILD_SMART_TODAY"] = TODAY

print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
