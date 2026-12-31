# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
UI part 2: "Your project" in the homeowner's sidebar, five steps worked out from the records. No Gemini, no API key.

    uv run test_project_steps.py

1. The logic (project_steps.five_steps): records in, five steps out, for every status the records can have.
2. Which project is shown: the one that is furthest on, then the one with the newest record.
3. The people of the demo, each one's own records.
4. One person's way through all steps with the app's own functions: the steps move when the other side acts.
5. The screen: the place in the sidebar, View agreement, Urdu from right to left, the escaping, no second timer.

Everything here is made up and runs in a temporary copy of the demo data.
"""
import hashlib
import os
import re
import sys
from pathlib import Path

import console

console.utf8_output()
HERE = Path(__file__).parent
import check_setup  # noqa: E402

work = check_setup.isolate("project_steps")
os.environ["BUILD_SMART_TODAY"] = "2026-12-24"
os.environ["BUILD_SMART_TEST_NO_BURST"] = "1"
os.environ["BUILD_SMART_EMBEDDINGS"] = "off"
os.environ["GEMINI_API_KEY"] = ""
import limits  # noqa: E402
for limit_name in limits.SETTING_NAMES:
    os.environ[limit_name] = "1000000"

import accounts  # noqa: E402
import agent  # noqa: E402
import agreement_ui  # noqa: E402
import architect  # noqa: E402
import learning  # noqa: E402
import tools  # noqa: E402
import updates  # noqa: E402
from google.genai import types  # noqa: E402
from streamlit.testing.v1 import AppTest  # noqa: E402

try:
    import project_steps
except ImportError:   # before the steps exist: every group below fails, and says so
    project_steps = None

learning.LEARNING_DIR = work / "learning"
DATA = work / "data"
LANGUAGES = ("english", "roman_urdu", "urdu_script")
URDU = re.compile("[\u0600-\u06ff]")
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


def plain(text) -> str:
    """What a reader sees: no Markdown backslashes, no direction marks, no mark inside an address, no spaces that do not break."""
    return re.sub("[\u2060\u2066-\u2069\u200f]", "", str(text or "")).replace("\\", "").replace("\u00a0", " ")


# ---------- made-up rows of one person ----------
ME = check_setup.as_homeowner("Danish Mirza")
A, B = "Areeba Ahmad", "Shawal Khan"
FILE_OF = {"consultation_id": "consultations.csv", "confirmation_id": "meeting_confirmations.csv", "request_id": "hire_requests.csv",
           "agreement_id": "agreements.csv", "project_id": "projects.csv", "visit_id": "site_visits.csv",
           "report_id": "site_visit_reports.csv"}


def owned(first, value, who, **more):
    return {first: value, "homeowner_name": ME.name, "homeowner_id": ME.id, "architect": who, **more}


def consultation(status="accepted", day="2026-12-20", n=1, who=A, made="2026-12-18 10:00"):
    return owned("consultation_id", f"C10{n}", who, date=day, time="11:00 AM", status=status, message="", created_at=made)


def meeting(n=1, who=A, made="2026-12-20 12:30"):
    return owned("confirmation_id", f"M10{n}", who, consultation_id=f"C10{n}", meeting_date="2026-12-20", meeting_time="11:00 AM",
                 confirmed_by=who, confirmed_at=made, via="screen")


def hire(status="accepted", n=1, who=A, made="2026-12-21 09:00", meeting_id=None):
    return owned("request_id", f"H10{n}", who, project_note="8 marla house", project_city="Islamabad", status=status,
                 created_at=made, meeting_confirmation_id=meeting_id or f"M10{n}")


def agreement(status="sent", n=1, who=A, hire_id=None, cost="700000", months="6 months", made="2026-12-21 15:00", decided=""):
    return owned("agreement_id", f"A10{n}", who, hire_request_id=hire_id or f"H10{n}", project_title="8 marla house",
                 final_cost_pkr=cost, timeline=months, status=status, sent_at=made, decided_at=decided)


def project(status="active", n=1, who=A, started="2026-12-22"):
    return owned("project_id", f"P10{n}", who, agreement_id=f"A10{n}", title="8 marla house", status=status, started_on=started)


def visit(status="pending", day="2026-12-30", n=1, who=A, project_id="P101", made="2026-12-22 10:00", replied=""):
    return owned("visit_id", f"V10{n}", who, project_id=project_id, date=day, time="10:00 AM", duration_hours="2",
                 purpose="Column steel", notes="", status=status, created_at=made, replied_at=replied)


def report(n=1, who=A, sent="2026-12-23"):
    return {"report_id": f"R10{n}", "visit_id": f"V10{n}", "project_id": "P101", "architect": who, "homeowner_id": ME.id,
            "submitted_on": sent, "completed_work_pct": "10", "phase": "Foundation"}


def records(*rows, why=None):
    """The rows of one person, each one in its file. The first column of a row says which file it belongs to."""
    found = {name: [] for name in FILE_OF.values()}
    for row in rows:
        found[FILE_OF[next(iter(row))]].append(row)
    return dict(found, why=why or {})


HELD = (consultation(), meeting())
HIRED = (*HELD, hire())
RUNNING = (*HIRED, agreement("accepted", decided="2026-12-22 09:00"), project())
LETTER = {"done": "D", "now": "N", "later": "L", "stopped": "S"}


def steps_of(rows, language="english"):
    return project_steps.five_steps(rows, language)


def states(found) -> str:
    """'DDNLL': the five states in one word (D done, N now, L later, S stopped)."""
    return "".join(LETTER[s["state"]] for s in found["steps"])


def open_line(found) -> str:
    """The line of the one step that is open; of the last step when the project is complete."""
    return plain(next((s["line"] for s in found["steps"] if s["state"] in ("now", "stopped")), found["steps"][-1]["line"]))


# =====================================================================================================================
# What is checked for each status: its name, the rows, the five states and the English line of the open step.
CASES = [
    ("no records", records(), "NLLLL", "Choose an architect and a time. Ask me in the chat."),
    ("consultation pending", records(consultation("pending", "2026-12-28")), "NLLLL",
     "Mon, 28 Dec at 11:00 AM. Waiting for Areeba Ahmad to answer."),
    ("consultation expired: nobody answered before its time", records(consultation("pending", "2026-12-22")), "SLLLL",
     "Areeba Ahmad did not answer before Tue, 22 Dec at 11:00 AM. Choose a new time in the chat."),
    ("consultation rejected", records(consultation("rejected", "2026-12-28")), "SLLLL",
     "Areeba Ahmad rejected Mon, 28 Dec at 11:00 AM. Choose another time or architect in the chat."),
    ("consultation accepted, the meeting is ahead", records(consultation("accepted", "2026-12-28")), "DNLLL",
     "Meet on Mon, 28 Dec at 11:00 AM. After it, Areeba Ahmad confirms the meeting."),
    ("consultation accepted, its time is over", records(consultation()), "DNLLL", "Waiting for Areeba Ahmad to confirm it"),
    ("an old consultation with the status held and no confirmation", records(consultation("held")), "DNLLL",
     "Waiting for Areeba Ahmad to confirm it"),
    ("meeting confirmed", records(*HELD), "DDNLL", "Open now. Ask me in the chat to send it."),
    ("hire request pending", records(*HELD, hire("pending")), "DDNLL", "Waiting for Areeba Ahmad to answer"),
    ("hire request rejected", records(*HELD, hire("rejected")), "DDSLL",
     "Areeba Ahmad rejected it. Send a new one or choose another architect."),
    ("hire request accepted, no agreement yet", records(*HIRED), "DDDNL",
     "Areeba Ahmad sends it next. Then you accept or reject it."),
    ("agreement sent", records(*HIRED, agreement()), "DDDNL", "700,000 PKR, 6 months. Accept or reject it."),
    ("agreement with a cost that cannot be read", records(*HIRED, agreement(cost="7 lakh")), "DDDNL", "6 months. Accept or reject it."),
    ("agreement without a cost and a timeline", records(*HIRED, agreement(cost="", months="")), "DDDNL", "Accept or reject it."),
    ("agreement rejected without a reason", records(*HIRED, agreement("rejected")), "DDDSL",
     "You rejected it. Areeba Ahmad can send a new one."),
    ("agreement rejected: price", records(*HIRED, agreement("rejected"), why={"A101": "price"}), "DDDSL",
     "You rejected it: over my budget. Areeba Ahmad can send a new one."),
    ("agreement rejected: timeline", records(*HIRED, agreement("rejected"), why={"A101": "timeline"}), "DDDSL",
     "You rejected it: the timeline is too long. Areeba Ahmad can send a new one."),
    ("agreement rejected: personal", records(*HIRED, agreement("rejected"), why={"A101": "personal"}), "DDDSL",
     "You rejected it: a personal reason. Areeba Ahmad can send a new one."),
    ("agreement rejected: other", records(*HIRED, agreement("rejected"), why={"A101": "other"}), "DDDSL",
     "You rejected it: another reason. Areeba Ahmad can send a new one."),
    ("agreement rejected with a reason the app does not know", records(*HIRED, agreement("rejected"), why={"A101": "**x**"}), "DDDSL",
     "You rejected it. Areeba Ahmad can send a new one."),
    ("a new agreement after a rejected one", records(*HIRED, agreement("rejected"), agreement("sent", 2, hire_id="H101", cost="600000",
     made="2026-12-22 10:00"), why={"A101": "price"}), "DDDNL", "600,000 PKR, 6 months. Accept or reject it."),
    ("agreement accepted, its project is not in the records", records(*HIRED, agreement("accepted")), "DDDDN",
     "Open when the project is active"),
    ("project active, no visit yet", records(*RUNNING), "DDDDN", "Open now. Ask me in the chat for a visit."),
    ("visit pending", records(*RUNNING, visit()), "DDDDN", "Wed, 30 Dec at 10:00 AM. Waiting for Areeba Ahmad to approve it."),
    ("visit approved", records(*RUNNING, visit("approved")), "DDDDN", "Next visit: Wed, 30 Dec at 10:00 AM"),
    ("the next approved visit comes before one that waits, and before a later one",
     records(*RUNNING, visit("pending", "2026-12-26"), visit("approved", "2027-01-06", 2), visit("approved", "2026-12-31", 3)), "DDDDN",
     "Next visit: Thu, 31 Dec at 10:00 AM"),
    ("visit rejected without a reason", records(*RUNNING, visit("rejected")), "DDDDS",
     "Areeba Ahmad rejected Wed, 30 Dec at 10:00 AM. Ask me in the chat for another time."),
    ("visit rejected with a reason", records(*RUNNING, visit("rejected"), why={"V101": "I am in Lahore that day."}), "DDDDS",
     "Areeba Ahmad rejected Wed, 30 Dec at 10:00 AM: I am in Lahore that day. Ask me in the chat for another time."),
    ("visit nobody answered, its day is over", records(*RUNNING, visit("pending", "2026-12-23")), "DDDDS",
     "Areeba Ahmad did not answer before Wed, 23 Dec at 10:00 AM. Ask me in the chat for a new time."),
    ("visit approved and over, no report yet", records(*RUNNING, visit("approved", "2026-12-23")), "DDDDN",
     "Waiting for Areeba Ahmad to send the report of Wed, 23 Dec"),
    ("visit done, with its report", records(*RUNNING, visit("done", "2026-12-23"), report()), "DDDDN",
     "The report of Wed, 23 Dec is ready. Ask me in the chat for a new visit."),
    ("visit done, its report is not in the records", records(*RUNNING, visit("done", "2026-12-23")), "DDDDN",
     "The visit of Wed, 23 Dec is done. Ask me in the chat for a new one."),
    ("a rejected visit after a report: the newest news", records(*RUNNING, visit("done", "2026-12-20"), report(sent="2026-12-21"),
     visit("rejected", "2026-12-31", 2, made="2026-12-22 10:00", replied="2026-12-23 09:00")), "DDDDS",
     "Areeba Ahmad rejected Thu, 31 Dec at 10:00 AM. Ask me in the chat for another time."),
    ("a report after a rejected visit: the newest news", records(*RUNNING, visit("rejected", "2026-12-31", 2, made="2026-12-20 10:00",
     replied="2026-12-20 11:00"), visit("done", "2026-12-22"), report(sent="2026-12-23")), "DDDDN",
     "The report of Tue, 22 Dec is ready. Ask me in the chat for a new visit."),
    ("a new request after a rejected visit", records(*RUNNING, visit("rejected", "2026-12-26"), visit("pending", "2026-12-31", 2)),
     "DDDDN", "Thu, 31 Dec at 10:00 AM. Waiting for Areeba Ahmad to approve it."),
    ("project complete", records(*HIRED, agreement("accepted"), project("complete")), "DDDDD", "The project is complete"),
    ("project completed (the other word for it)", records(*HIRED, agreement("accepted"), project("completed")), "DDDDD",
     "The project is complete"),
]
TITLES = {"english": ["Consultation", "Meeting held", "Hire request", "Agreement", "Site visits"],
          "roman_urdu": ["Consultation", "Architect se meeting", "Hire request", "Agreement", "Site visits"],
          "urdu_script": ["مشاورت", "آرکیٹیکٹ سے میٹنگ", "ہائر کی درخواست", "معاہدہ", "سائٹ وزٹ"]}
ACTS = re.compile(r"Areeba Ahmad|Ask me|Choose|Accept or reject|Next visit: |Open when")   # who has to act, or what comes next

with group("1. records in, five steps out: every status the records can have"):
    for name, rows, wanted, line in CASES:
        found = steps_of(rows)
        yes(f"{name}: {wanted}, {line}", states(found) == wanted and open_line(found) == line, (states(found), open_line(found)))
    english = {name: steps_of(rows) for name, rows, _, _ in CASES}
    yes("always the same five steps, in the same order", all([s["title"] for s in f["steps"]] == TITLES["english"] for f in english.values()))
    yes("exactly one step is open, and none after it is done (a complete project has none open)", all(
        re.fullmatch("D{0,4}[NS]L*|DDDDD", states(f)) for f in english.values()), {n: states(f) for n, f in english.items()})
    yes("every step has a line (a step without one breaks the line to the next step)", all(
        s["line"].strip() for f in english.values() for s in f["steps"]))
    yes("the open line says who has to act", all(ACTS.search(open_line(f)) for n, f in english.items() if "complete" not in n),
        [open_line(f) for f in english.values() if not ACTS.search(open_line(f))])
    yes("the architect of the project is given for the title; without records there is none", all(
        f["architect"] == ("" if n == "no records" else A) for n, f in english.items()), {n: f["architect"] for n, f in english.items()})
    waiting = [n for n, f in english.items() if any(s["agreement"] for s in f["steps"])]
    yes("only an agreement that waits for the person has View agreement, in the Agreement step", waiting == [
        "agreement sent", "agreement with a cost that cannot be read", "agreement without a cost and a timeline", "a new agreement after a rejected one"]
        and all(s["agreement"] == "" for f in english.values() for s in f["steps"] if s["title"] != "Agreement")
        and english["a new agreement after a rejected one"]["steps"][3]["agreement"] == "A102", waiting)
    done = [plain(s["line"]) for s in english["project active, no visit yet"]["steps"][:4]]
    yes("the lines of the steps that are done", done == [
        "Sun, 20 Dec at 11:00 AM, accepted", "Confirmed by Areeba Ahmad (20 Dec, 12:30 PM)", "Accepted by Areeba Ahmad",
        "Accepted by you, the project is active"], done)
    later = [plain(s["line"]) for s in english["no records"]["steps"][1:]]
    yes("the lines of the steps that come later", later == [
        "After the consultation, the architect confirms it", "Opens after the meeting is confirmed",
        "The architect sends it, you accept or reject it", "Open when the project is active"], later)
    complete = [plain(s["line"]) for s in english["project complete"]["steps"]]
    yes("a complete project does not say that it is active", complete[3:] == ["Accepted by you", "The project is complete"], complete)
    today = steps_of(records(consultation(), meeting(made="2026-12-24 19:20")))
    yes("a confirmation of today says Today", plain(today["steps"][1]["line"]) == "Confirmed by Areeba Ahmad (Today, 7:20 PM)",
        today["steps"][1]["line"])
    unknown = steps_of(records(consultation(), meeting(made="")))
    yes("a confirmation without its time has none", plain(unknown["steps"][1]["line"]) == "Confirmed by Areeba Ahmad", unknown["steps"][1])
    long_reason = steps_of(records(*RUNNING, visit("rejected"), why={"V101": "I have another meeting in Lahore on that day " * 4}))
    yes("a long reason is cut at a word: the line stays short (the full reason is in the Updates list)",
        len(open_line(long_reason)) < 190 and "I have another meeting in Lahore" in open_line(long_reason)
        and "... Ask me in the chat for another time." in open_line(long_reason), open_line(long_reason))
    zain = steps_of(records(consultation("pending", "2026-12-28", who="Ar. Fahad")))["steps"][0]["line"]
    long_name = "Muhammad Abdul Rehman Siddiqui Khan"
    yes("a name and a date with its time are never cut at the end of a line; only a very long name may be",
        "Ar.\u00a0Fahad" in zain and "Mon,\u00a028\u00a0Dec\u00a0at\u00a011:00\u00a0AM" in zain
        and long_name in steps_of(records(consultation("pending", "2026-12-28", who=long_name)))["steps"][0]["line"], zain)
    yes("the four reasons are the ones of the card", set(project_steps.WHY) == set(agreement_ui.REASONS) == set(updates.REASONS),
        set(project_steps.WHY))

with group("1. the same in Roman Urdu and Urdu"):
    for language in LANGUAGES[1:]:
        for name, rows, wanted, line in CASES:
            found = steps_of(rows, language)
            texts = [s["line"] for s in found["steps"]]
            good = states(found) == wanted and [s["title"] for s in found["steps"]] == TITLES[language] and open_line(found) != line
            if language == "urdu_script":   # only names, times and nothing else in Latin letters
                left = [re.sub(r"Areeba Ahmad|I am in Lahore that day|\b[AP]M\b", "", plain(t)) for t in texts]
                good = good and all(URDU.search(t) for t in texts) and not any(re.search("[A-Za-z]", t) for t in left)
            else:
                good = good and not any(URDU.search(t) for t in texts) and not re.search(
                    r"\b(the|waiting|you|your|ask|next|with|and|or)\b", " ".join(map(plain, texts)).replace("I am in Lahore that day", ""), re.IGNORECASE)
            yes(f"{language}, {name}: {plain(open_line(found))}", good, (states(found), [plain(t) for t in texts]))
    every = [text for language in LANGUAGES for _, rows, _, _ in CASES for s in steps_of(rows, language)["steps"] for text in (s["title"], s["line"])]
    yes("no text has a long dash, a hole or an ID", not any(re.search("[\u2013\u2014{}]|\\b[CMHAPVR]10\\d", t) for t in every),
        [t for t in every if re.search("[\u2013\u2014{}]|\\b[CMHAPVR]10\\d", t)][:3])
    yes("a language the app does not know is English", steps_of(records(), "unknown") == steps_of(records()))

# =====================================================================================================================
with group("2. one project is shown: the one that is furthest on"):
    def shown(*rows, why=None):
        found = steps_of(records(*rows, why=why))
        return found["architect"], states(found), open_line(found)

    newer = consultation("pending", "2026-12-29", 2, B, made="2026-12-23 18:00")
    yes("an accepted consultation is further on than a newer one that waits", shown(consultation(), newer)[:2] == (A, "DNLLL"),
        shown(consultation(), newer))
    first, second = consultation(n=1, made="2026-12-18 10:00"), consultation(n=2, who=B, made="2026-12-19 10:00")
    yes("two that are equal: the one with the newest record, whatever the order in the file",
        shown(first, second)[0] == shown(second, first)[0] == B, (shown(first, second), shown(second, first)))
    older = consultation(n=2, who=B, day="2026-12-19", made="2026-12-17 10:00")
    yes("the newest record is the latest one of the whole project: here the confirmation", shown(
        consultation(n=1), meeting(1, made="2026-12-20 12:30"), older, meeting(2, B, made="2026-12-23 12:00"))[0] == B)
    yes("a step that went back is less far than the same step that goes on: a waiting one before a newer rejected one", shown(
        consultation("pending", "2026-12-28"), consultation("rejected", "2026-12-29", 2, B, made="2026-12-23 18:00"))[:2] == (A, "NLLLL"))
    yes("a rejected agreement is still further on than a new consultation with someone else",
        shown(*HIRED, agreement("rejected"), newer)[:2] == (A, "DDDSL"), shown(*HIRED, agreement("rejected"), newer))
    yes("an agreement of another architect that waits comes before a newer rejected one", shown(
        *HIRED, agreement("rejected", decided="2026-12-23 20:00"), consultation(n=2, who=B), meeting(2, B), hire(n=2, who=B),
        agreement("sent", 2, B))[:2] == (B, "DDDNL"))
    yes("a hire request that waits is the step, also when another meeting with the same architect was confirmed after it", shown(
        *HELD, hire("pending"), consultation(n=2, day="2026-12-22"), meeting(2, made="2026-12-23 10:00"))[1:] == (
        "DDNLL", "Waiting for Areeba Ahmad to answer"))
    yes("a rejected hire request is said, also when an older meeting with the same architect has no request", shown(
        consultation(n=2, day="2026-12-19"), meeting(2, made="2026-12-19 12:00"), *HELD, hire("rejected"))[1] == "DDSLL")
    yes("a meeting confirmed after the rejection opens the hire request again", shown(
        *HELD, hire("rejected"), consultation(n=2, day="2026-12-22"), meeting(2, made="2026-12-23 10:00"))[1:] == (
        "DDNLL", "Open now. Ask me in the chat to send it."))
    yes("a new hire request after a rejected one", shown(*HELD, hire("rejected"), hire("pending", 2, made="2026-12-22 09:00",
        meeting_id="M101"))[1:] == ("DDNLL", "Waiting for Areeba Ahmad to answer"))
    over = (*HIRED, agreement("accepted"), project("complete"))
    yes("a finished project gives way to something new that is open", shown(*over, newer)[:2] == (B, "NLLLL"), shown(*over, newer))
    yes("but not to an old request that was rejected", shown(consultation("rejected", "2026-12-10", 2, B), *over)[:2] == (A, "DDDDD"),
        shown(consultation("rejected", "2026-12-10", 2, B), *over))
    yes("an active project comes before a finished one", shown(*over, consultation(n=2, who=B), meeting(2, B), hire(n=2, who=B),
        agreement("accepted", 2, B), project(n=2, who=B))[:2] == (B, "DDDDN"))
    yes("the visits of another project are not mixed in", shown(*RUNNING, visit("approved", "2026-12-26", project_id="P900"))[2]
        == "Open now. Ask me in the chat for a visit.")
    for gone in ("consultations.csv", "meeting_confirmations.csv", "hire_requests.csv", "agreements.csv"):
        rows = records(*RUNNING, visit("approved"))
        rows[gone] = []
        found = steps_of(rows)
        yes(f"a row of {gone} was deleted by hand: the project still stands on its last step, nothing is made up",
            (found["architect"], states(found), open_line(found)) == (A, "DDDDN", "Next visit: Wed, 30 Dec at 10:00 AM")
            and all(s["line"].strip() and "None" not in s["line"] for s in found["steps"]), [plain(s["line"]) for s in found["steps"]])


# =====================================================================================================================
def reset(day):
    """The demo records as they are in demo_data, on a pretend day."""
    os.environ["BUILD_SMART_TODAY"] = day
    tools.reset_demo_data(move_to_today=False)
    agent.busy_until.clear()
    agent.used_up_today.clear()


def seen_by(person, language="english"):
    found = steps_of(project_steps.records_of(person), language)
    return found["architect"], states(found), open_line(found)


def fingerprint() -> dict:
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(DATA.glob("*.csv"))}


DEMO = {
    "Danish Mirza": (A, "DNLLL", "Waiting for Areeba Ahmad to confirm it"),
    "Ali Khan": ("Ahmed Mehmood", "DDNLL", "Open now. Ask me in the chat to send it."),
    "Usman Tariq": ("Ar. Fahad", "DNLLL", "Meet on Fri, 15 Jan 2027 at 4:00 PM. After it, Ar. Fahad confirms the meeting."),
    "Ayesha Noor": (A, "SLLLL", "Areeba Ahmad did not answer before Sun, 8 Nov at 10:00 AM. Choose a new time in the chat."),
    "Bilal Ahmad": (B, "SLLLL", "Shawal Khan rejected Mon, 9 Nov at 11:00 AM. Choose another time or architect in the chat."),
    "Hamid Raza": ("Mujtaba Saeed", "DDDDN", "Next visit: Wed, 2 Dec at 11:00 AM"),
    "Nadia Ali": (B, "DDDNL", "480,000 PKR, 3 months. Accept or reject it."),
    "Kamal Shah": ("Misbahud Din", "DDNLL", "Waiting for Misbahud Din to answer"),
    "Zainab Iqbal": ("Ar. Fahad", "DDDDN", "Next visit: Wed, 25 Nov at 10:00 AM"),   # V007, on the story's own day
    "Farah Javed": ("Ahmed Mehmood", "DNLLL", "Meet on Wed, 2 Dec at 11:00 AM. After it, Ahmed Mehmood confirms the meeting."),
    "Omar Siddiqui": ("Ar. Fahad", "DNLLL", "Meet on Wed, 2 Dec at 10:00 AM. After it, Ar. Fahad confirms the meeting."),
}
with group("3. the people of the demo, each one's own records"):
    reset("2026-11-25")
    before = fingerprint()
    for name, wanted in DEMO.items():
        got = seen_by(check_setup.as_homeowner(name))
        yes(f"{name}: {wanted}", got == wanted, got)
    yes("looking at the steps saves nothing", fingerprint() == before)
    nobody = accounts.Identity("homeowner", "HO999", "Danish Mirza")
    yes("a person without records, also one with the same name as another, sees the first step and nobody's data",
        seen_by(nobody) == ("", "NLLLL", "Choose an architect and a time. Ask me in the chat."), seen_by(nobody))

# =====================================================================================================================
DANISH, HAMID, NADIA = (check_setup.as_homeowner(n) for n in ("Danish Mirza", "Hamid Raza", "Nadia Ali"))
ZAINAB, AREEBA = check_setup.as_homeowner("Zainab Iqbal"), check_setup.as_architect(A)


def does(person, action, *args, **more):
    """One action of the app by this person, through its own function."""
    with accounts.acting(person):
        result = action(*args, **more)
    if not result.get("ok"):
        raise RuntimeError(f"{action.__name__}: {result}")
    return result


with group("4. the way through all steps, with the app's own functions: the steps move when the other side acts"):
    reset("2026-11-25")
    others = {name: seen_by(check_setup.as_homeowner(name)) for name in DEMO if name != "Danish Mirza"}
    walk = []

    def step(what, wanted, line):
        walk.append(what)
        got = seen_by(DANISH)
        yes(f"{what}: {wanted}, {line}", got == (A, wanted, line), got)

    step("at the start", "DNLLL", "Waiting for Areeba Ahmad to confirm it")
    does(AREEBA, architect.mark_meeting_held, "", "C011")
    step("the architect presses Meeting held", "DDNLL", "Open now. Ask me in the chat to send it.")
    does(DANISH, tools.hiring_send_request, A, "8 marla house", "Islamabad")
    step("the person sends the hire request", "DDNLL", "Waiting for Areeba Ahmad to answer")
    does(AREEBA, architect.answer_hire_request, "", "H005", "reject")
    step("the architect rejects it", "DDSLL", "Areeba Ahmad rejected it. Send a new one or choose another architect.")
    does(DANISH, tools.hiring_send_request, A, "8 marla house", "Islamabad")
    does(AREEBA, architect.answer_hire_request, "", "H006", "accept")
    step("a new one, and the architect accepts it", "DDDNL", "Areeba Ahmad sends it next. Then you accept or reject it.")
    does(AREEBA, architect.send_agreement, "", "H006", "8 marla house", 700000, 6)
    step("the agreement comes", "DDDNL", "700,000 PKR, 6 months. Accept or reject it.")
    does(DANISH, tools.hiring_show_agreement, A)
    does(DANISH, tools.hiring_decide, A, "reject", reason="price", via="button")
    step("the person rejects it with a reason", "DDDSL", "You rejected it: over my budget. Areeba Ahmad can send a new one.")
    does(AREEBA, architect.send_agreement, "", "H006", "8 marla house", 600000, 6)
    step("the architect sends a new one", "DDDNL", "600,000 PKR, 6 months. Accept or reject it.")
    does(DANISH, tools.hiring_show_agreement, A)
    does(DANISH, tools.hiring_decide, A, "accept")
    step("the person accepts it", "DDDDN", "Open now. Ask me in the chat for a visit.")
    visit_id = does(DANISH, tools.site_visit_request, A, "2026-11-30", "10:00 AM", 2, "Column steel")["visit_id"]
    step("the person asks for a visit", "DDDDN", "Mon, 30 Nov at 10:00 AM. Waiting for Areeba Ahmad to approve it.")
    does(AREEBA, architect.answer_visit, "", visit_id, "reject", "I am in Lahore")
    step("the architect rejects it with a reason", "DDDDS",
         "Areeba Ahmad rejected Mon, 30 Nov at 10:00 AM: I am in Lahore. Ask me in the chat for another time.")
    visit_id = does(DANISH, tools.site_visit_request, A, "2026-12-01", "10:00 AM", 2, "Column steel")["visit_id"]
    does(AREEBA, architect.answer_visit, "", visit_id, "approve")
    step("a new time, and the architect approves it", "DDDDN", "Next visit: Tue, 1 Dec at 10:00 AM")
    os.environ["BUILD_SMART_TODAY"] = "2026-12-02"
    step("the day after", "DDDDN", "Waiting for Areeba Ahmad to send the report of Tue, 1 Dec")
    does(AREEBA, architect.submit_report, "", visit_id, "Site Visit", 10, "Foundation", "Column steel is fine.")
    step("the report is there", "DDDDN", "The report of Tue, 1 Dec is ready. Ask me in the chat for a new visit.")
    os.environ["BUILD_SMART_TODAY"] = "2026-11-25"
    yes("nobody else's steps moved", {name: seen_by(check_setup.as_homeowner(name)) for name in others} == others and len(walk) == 14, len(walk))

with group("4. records that cannot be read are never shown as nothing"):
    reset("2026-11-25")
    for name in FILE_OF.values():
        kept = (DATA / name).read_bytes()
        (DATA / name).unlink()
        yes(f"{name} is missing: no steps, also not the first one", project_steps.records_of(HAMID) is None)
        (DATA / name).write_bytes(kept)
    yes("and with the files back the steps are back", seen_by(HAMID) == DEMO["Hamid Raza"], seen_by(HAMID))
    kept = (DATA / "agreements.csv").read_text(encoding="utf-8")
    (DATA / "agreements.csv").write_text(kept.replace(",sent,", ",maybe,"), encoding="utf-8")
    yes("a row of this person that cannot be read: no steps for this person, the others keep theirs",
        project_steps.records_of(NADIA) is None and seen_by(HAMID) == DEMO["Hamid Raza"])
    (DATA / "agreements.csv").write_text(kept, encoding="utf-8")


# ---------- the screen ----------
def said(text):
    return types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(
        role="model", parts=[types.Part(text=text)]))])


def call(name, **args):
    return types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(
        role="model", parts=[types.Part(function_call=types.FunctionCall(name=name, args=args), thought_signature=b"s")]))])


class Pretend:
    """A pretend Gemini: the answers in its queue, in order. It keeps what each message said."""
    def __init__(self):
        self.queue, self.calls, self.models = [], 0, self

    def generate_content(self, model, contents, config):
        self.calls += 1
        return self.queue.pop(0) if self.queue else said("Sorry, I have nothing more to say.")


def app(person, language="english"):
    """The real app.py in a new browser session of this person, with a chat in this language."""
    at = AppTest.from_file(str(HERE / "app.py"), default_timeout=300)
    at.session_state["test_client"] = Pretend()
    at.session_state["logins"] = check_setup.slots(person)
    at.run()
    if language != "english":
        words = {"roman_urdu": "mujhe architect chahiye aur main kal ka waqt chahta hoon", "urdu_script": "مجھے ایک آرکیٹیکٹ چاہیے"}[language]
        at.session_state["history"] = [types.Content(role="user", parts=[types.Part(text=words)])]
        at.run()
    return at


ICON = {":material/check_circle:": "done", ":material/radio_button_checked:": "now", ":material/radio_button_unchecked:": "later",
        ":material/cancel:": "stopped"}


def on_screen(at):
    """[(state, title, line, open)] of the steps in the sidebar."""
    found = []
    for e in at.sidebar.expander:
        if e.icon in ICON:
            title = re.sub(r"^\*\*(.*)\*\*$|^:gray\[(.*)\]$", lambda m: m[1] or m[2], e.label)
            found.append((ICON[e.icon], title, " ".join(plain(c.value) for c in e.caption), e.proto.expanded))
    return found


def screen_states(at) -> str:
    return "".join(LETTER[s[0]] for s in on_screen(at))


def heading_of(at) -> str:
    """The title above the steps, in any of the three languages."""
    words = ("**Your project**", "**Aap ka project**", "**آپ کا پروجیکٹ**")
    return next((plain(m.value) for m in at.sidebar.markdown if plain(m.value).startswith(words)), "")


def walk_tree(node, inside=()):
    """Every element with the keys of the containers it is in, in the order of the page."""
    for child in node.children.values():
        if hasattr(child, "children"):
            yield child, inside
            yield from walk_tree(child, (*inside, str(getattr(child, "key", "") or "")))
        else:
            yield child, inside


with group("5. the screen: between New chat and the Updates list, and the line about the link at the end"):
    reset("2026-11-25")
    at = app(DANISH)
    order = []
    for e, _ in walk_tree(at.sidebar):
        label, value = str(getattr(e, "label", "") or ""), str(getattr(e, "value", "") or "")
        name = next((n for n in ("New chat", "Consultation", "Site visits", "Updates", "Change my password", "Delete this chat", "Log out")
                     if n in label), "") or ("Your project" if value.startswith("**Your project**") else
                                             "how long" if plain(value).startswith("Your chat is kept for 7 days") else "")
        order += [name] if name and name not in order else []
    yes("the account, Log out, New chat, Your project with its five steps, Updates, then how long the chat is kept", order == [
        "Delete this chat", "Change my password", "Log out", "New chat", "Your project", "Consultation", "Site visits", "Updates", "how long"], order)
    yes("the title names the architect", heading_of(at) == "**Your project** · Areeba Ahmad", heading_of(at))
    yes("the five steps of the records are on the screen", [s[:3] for s in on_screen(at)] == [
        ("done", "Consultation", "Mon, 23 Nov at 11:00 AM, accepted"), ("now", "Meeting held", "Waiting for Areeba Ahmad to confirm it"),
        ("later", "Hire request", "Opens after the meeting is confirmed"),
        ("later", "Agreement", "The architect sends it, you accept or reject it"),
        ("later", "Site visits", "Open when the project is active")], on_screen(at))
    yes("only the open step is unfolded", [s[3] for s in on_screen(at)] == [False, True, False, False, False], on_screen(at))
    yes("they are drawn as steps with a line between them", all(
        e.proto.type == e.proto.STEP for e in at.sidebar.expander if e.icon in ICON) if hasattr(at.sidebar.expander[0].proto, "STEP") else
        "type=\"step\"" in (HERE / "updates_ui.py").read_text(encoding="utf-8"))
    yes("no error on the page", not at.exception, [e.value for e in at.exception])
    does(AREEBA, architect.mark_meeting_held, "", "C011")
    at.run()   # the list and the steps look again every few seconds, together
    yes("the architect pressed Meeting held: the next look shows it, and the news is in the Updates list", screen_states(at) == "DDNLL"
        and on_screen(at)[2][2:] == ("Open now. Ask me in the chat to send it.", True) and on_screen(at)[1][3] is False
        and any("confirmed that your consultation meeting took place" in plain(m.value) for m in at.sidebar.markdown), on_screen(at))
    source = (HERE / "updates_ui.py").read_text(encoding="utf-8")
    timers = {p.name: p.read_text(encoding="utf-8").count("run_every=") for p in HERE.glob("*.py") if not p.name.startswith(("test_", "screen_test"))}
    yes("no timer of their own: the steps are drawn by the part that already refreshes the Updates list (the fourth is the MCP server's line; slack_ui's is the Slack box in Account; drawing_ui's is the red number; start_cards' is Your next step in a running chat; status_ui's is the page Status)",
        {n: k for n, k in timers.items() if k} == {"updates_ui.py": 4, "slack_ui.py": 1, "drawing_ui.py": 1, "start_cards.py": 1, "status_ui.py": 1} and re.search(
            r"@st\.fragment\(run_every=POLL_SECONDS\)\ndef homeowner_updates_list\(.*?\n    _project_steps\(", source, re.DOTALL), {n: k for n, k in timers.items() if k})
    made = accounts.signup("Sana Malik", "sana.malik@demo.invalid", check_setup.test_password("signup"), "Lahore")
    fresh = app(made["identity"])
    yes("a new person without records: the title without a name, and the first step is open", heading_of(fresh) == "**Your project**"
        and screen_states(fresh) == "NLLLL" and on_screen(fresh)[0][2] == "Choose an architect and a time. Ask me in the chat.",
        (heading_of(fresh), on_screen(fresh)))
    out = app(check_setup.as_homeowner("Bilal Ahmad"))
    yes("a rejected consultation has the stopped mark and is unfolded", on_screen(out)[0][0::3] == ("stopped", True)
        and "Shawal Khan rejected Mon, 9 Nov at 11:00 AM" in on_screen(out)[0][2], on_screen(out)[:1])

with group("5. View agreement in the Agreement step does the same as the button in the Updates list"):
    VIEW = {"english": "View agreement", "roman_urdu": "Agreement dekhein", "urdu_script": "معاہدہ دیکھیں"}
    ANSWER = {"english": "Your agreement A002 from Shawal Khan: final cost 480,000 PKR, 3 months. Accept or reject it?",
              "roman_urdu": "Shawal Khan ka agreement A002: final cost 480,000 PKR, 3 mahine. Accept ya reject likhein.",
              "urdu_script": "شوال خان کا معاہدہ A002: حتمی لاگت 480,000 روپے، 3 مہینے۔ قبول یا مسترد لکھیں۔"}

    def view_buttons(at):
        return [b for b in at.sidebar.button if (b.key or "").startswith("pstep_view_")]

    for language in LANGUAGES:
        reset("2026-11-25")
        at = app(NADIA, language)
        buttons = view_buttons(at)
        inside = [keys for e, keys in walk_tree(at.sidebar) if (getattr(e, "key", "") or "").startswith("pstep_view_")]
        yes(f"{language}: one button, inside the open Agreement step", [plain(b.label) for b in buttons] == [VIEW[language]]
            and inside and any(k.startswith("pstep_now_4") for k in inside[0]), ([b.label for b in buttons], inside))
        gemini, old_page = at.session_state["test_client"], at._tree
        gemini.queue = [call("hiring", action="show_agreement", architect="Shawal Khan"), said(ANSWER[language])]
        buttons[0].click().run()
        typed = [m["text"] for m in at.session_state["messages"] if m["role"] == "user"]
        yes(f"{language}: it sends the same sentence as the button in the list, and the agreement opens in the chat",
            typed == [agent.SEE_AGREEMENT[language]] and gemini.calls == 2
            and any((b.key or "").startswith("agreement_accept") or "ccept" in b.label or "قبول" in b.label for b in at.main.button),
            (typed, gemini.calls, [b.label for b in at.main.button]))
        yes(f"{language}: nothing is decided by it, and the step stays", screen_states(at) == "DDDNL" and len(view_buttons(at)) == 1
            and next(a for a in tools.read_rows("agreements.csv") if a["agreement_id"] == "A002")["status"] == "sent", screen_states(at))
        if language == "english":
            at._tree = old_page   # the second press of a double click still comes from the old page
            calls = gemini.calls
            view_buttons(at)[0].click().run()
            yes("a second press of the same button sends nothing more", gemini.calls == calls
                and len([m for m in at.session_state["messages"] if m["role"] == "user"]) == 1, gemini.calls - calls)
    yes("no other step and no other state has the button", not view_buttons(app(HAMID)) and not view_buttons(app(DANISH)))

with group("5. three languages, Urdu from right to left, and the escaping"):
    reset("2026-11-25")
    for language, title in (("roman_urdu", "**Aap ka project** · Ar. Fahad"), ("urdu_script", "**آپ کا پروجیکٹ** · Ar. Fahad")):
        at = app(ZAINAB, language)
        found = on_screen(at)
        keys = {k for e, inside in walk_tree(at.sidebar) if getattr(e, "icon", "") in ICON for k in inside}
        yes(f"{language}: the title and the five steps", heading_of(at) == title and [s[1] for s in found] == TITLES[language]
            and screen_states(at) == "DDDDN", (heading_of(at), found))
        yes(f"{language}: {'from' if language == 'urdu_script' else 'not from'} right to left",
            ("pstep_rtl" in keys) == (language == "urdu_script"), keys)
    raw = " ".join(c.value for e in at.sidebar.expander if e.icon in ICON for c in e.caption)
    yes("in an Urdu line the name and the time keep their own order (direction marks)", "\u2066Ar\\.\u00a0Fahad\u2069" in raw
        and "\u2066" in raw.split("AM")[0], raw[:300])
    style = project_steps.STYLE
    rule = re.search(r"\.st-key-pstep_rtl,([^{]*)\{ direction: rtl; text-align: right; \}", style)
    yes("the style has the right-to-left rules of the design, for the title and for the line of a step (seen on a real screen: the line "
        "stood on the left), and is on the page", rule and "stMarkdownContainer" in rule[1] and "stCaptionContainer" in rule[1]
        and "stExpanderStepConnector" in style and "project_steps.STYLE" in (HERE / "app.py").read_text(encoding="utf-8"), style)
    bad = "**no** [x](http://a.example) $5$ :red[y] <b>"
    with accounts.acting(check_setup.as_architect("Mujtaba Saeed")):
        for one in [v["visit_id"] for v in tools.read_rows("site_visits.csv") if v["homeowner_id"] == HAMID.id and v["status"] == "pending"]:
            architect.answer_visit("", one, "reject", bad)
    rows = tools.read_rows("site_visits.csv")
    for v in rows:   # and the approved one is over and rejected too, so the rejected one with the reason is the news
        if v["homeowner_id"] == HAMID.id and v["status"] == "approved":
            v["status"], v["replied_at"] = "rejected", "2026-11-20 10:00"
    tools.write_rows("site_visits.csv", rows, tools.records.columns_of(tools.DATA_DIR, "site_visits.csv"))
    at = app(HAMID)
    raw = next(c.value for e in at.sidebar.expander if e.icon == ":material/cancel:" for c in e.caption)
    yes("a reason with Markdown in it is shown as typed and does nothing", bad in plain(raw) and "\\*\\*no\\*\\*" in raw and "\\[x\\]\\(http\\:" in raw
        and "\\$5\\$" in raw and "\\:red\\[" in raw and "\\<b\\>" in raw, raw)

with group("5. records that cannot be read: the screen says so, and the Updates list stays"):
    reset("2026-11-25")
    (DATA / "projects.csv").unlink()
    for language, words in (("english", "Some of your records cannot be read right now"), ("roman_urdu", "Aap ke kuch records abhi parhe nahi ja sakte"),
                            ("urdu_script", "آپ کے کچھ ریکارڈ ابھی پڑھے نہیں جا سکتے")):
        at = app(HAMID, language)
        yes(f"{language}: the line, no steps, and the Updates tab is there", not on_screen(at)
            and any(words in plain(c.value) for c in at.sidebar.caption) and len(at.sidebar.tabs) == 2 and not at.exception,
            ([c.value for c in at.sidebar.caption], [e.value for e in at.exception]))

print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
