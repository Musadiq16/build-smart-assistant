# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Phase 9a: regression tests for the fixes from the instructor's demo review. No Gemini, no API key.

    uv run test_phase9a.py

Each check was written first and run on the code before the fix: every one of them failed there (the finding
numbers P21 to P27 are in docs/REVIEW_FINDINGS.md). They run on a temporary copy of demo_data, never the real folders.

  P21  the checks of a writing step also run before its Yes card, so a refused request gets no card
  P22  hiring opens only with the architect's confirmation in meeting_confirmations.csv, never with a date
  P23  Meeting held: only the consultation's own architect, only from the meeting's start time, once
  P24  the project's city and the agreement never copy the architect's city; the card shows the architect's city
  P25  the rulebook answers "can I hire an architect from another city?"
  P26  the architect side says what really happens after an answer
  P27  15 seconds a call (30 until 28 December 2026), one retry at once on the backup model, 45 seconds a message, "Writing the reply..."
"""
import csv
import os
import shutil
import subprocess
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import console

console.utf8_output()
import check_setup  # noqa: E402

work = check_setup.temp_folder()
HERE = Path(__file__).parent
shutil.copytree(HERE / "demo_data", work / "data")
os.environ["BUILD_SMART_DATA"] = str(work / "data")
check_setup.copy_pdfs(work / "files", ignore=None)
os.environ["BUILD_SMART_FILES"] = str(work / "files")
os.environ["BUILD_SMART_TODAY"] = "2026-11-25"
os.environ["BUILD_SMART_LEARNING"] = str(work / "learning")
os.environ["BUILD_SMART_OUTBOX"] = str(work / "outbox")
os.environ["BUILD_SMART_EMAIL"] = "outbox"
os.environ["BUILD_SMART_LOGS"] = str(work / "logs")
os.environ["BUILD_SMART_TEST_NO_BURST"] = "1"
os.environ["APPROVAL_SECRET"] = "test-key-for-the-rule-tests"
os.environ["BUILD_SMART_EMBEDDINGS"] = "off"
os.environ["GEMINI_API_KEY"] = ""   # an empty key, not a missing one: .env is never read for it (see screen_test.py)
for limit_name in ("BUILD_SMART_MESSAGES_PER_HOUR", "BUILD_SMART_GEMINI_CALLS_PER_DAY",
                   "BUILD_SMART_CALLS_PER_MESSAGE", "BUILD_SMART_TOKENS_PER_MESSAGE",
                   "BUILD_SMART_GEMINI_CALLS_PER_ACCOUNT_PER_DAY"):   # QUOTA: one account's share of the day
    os.environ[limit_name] = "1000000"

check_setup.use_test_accounts(work / "data")
check_setup.server_in_this_process()
check_setup.legacy_names()   # phase 9b: a call that passes a name runs as that person's login (test helper)
import agent  # noqa: E402
import architect  # noqa: E402
import agreement_pdf  # noqa: E402
import error_path  # noqa: E402
import guard_rails  # noqa: E402
import learning  # noqa: E402
import limits  # noqa: E402
import rag  # noqa: E402
import rag_eval  # noqa: E402
import records  # noqa: E402
import tools  # noqa: E402
from google.genai import types  # noqa: E402

learning.LEARNING_DIR = work / "learning"
passed = failed = 0


def yes(title, condition, info=None):
    global passed, failed
    good = bool(condition)
    passed += good
    failed += not good
    print(("PASS " if good else "FAIL ") + title)
    if not good and info is not None:
        print("     got:", str(info)[:700])


def safely(func, *args, **kwargs):
    try:
        return func(*args, **kwargs)
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "crash": f"{type(e).__name__}: {e}"}


def said(text):
    return types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(
        role="model", parts=[types.Part(text=text)]))])


STEP_CALLS = {tools.step_name(tool, action): (tool, action)
              for tool, actions in tools.ACTIONS.items() for action in actions}


def called(name, **args):
    tool, action = STEP_CALLS.get(name, (name, ""))
    args = dict(args, action=action) if action else dict(args)
    return types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(
        role="model", parts=[types.Part(function_call=types.FunctionCall(name=tool, args=args),
                                        thought_signature=b"s")]))])


class Scripted:
    """A pretend Gemini: gives the answers in its queue, in order. An exception in the queue is raised."""
    def __init__(self, *answers):
        self.queue, self.calls, self.models, self.asked = list(answers), 0, self, []

    def generate_content(self, model, contents, config):
        self.calls += 1
        self.asked.append((model, config))
        if not self.queue:
            raise RuntimeError("pretend Gemini has no more answers")
        answer = self.queue.pop(0)
        if isinstance(answer, BaseException):
            raise answer
        if callable(answer):
            return answer()
        return answer


def talk(history, text, *answers):
    """One message with the Yes card on (as on the screen) and a pretend Gemini: (reply, events)."""
    events = []
    reply = safely(agent.chat_turn, Scripted(*answers), history, text, events=events, confirm_writes=True)
    return reply, events


def rows(name, **match):
    return [r for r in tools.read_rows(name) if all(r.get(k) == v for k, v in match.items())]


def log_rows(action):
    return [r for r in tools.activity.rows() if r.get("action") == action]

class group:
    """A group of checks. If the code under test crashes (the old code has no such function), that is one failed check,
    and the other groups still run."""
    def __init__(self, name):
        self.name = name

    def __enter__(self):
        return self

    def __exit__(self, kind, error, tb):
        if error is not None:
            yes(f"{self.name}: the group ran to its end (it crashed instead)", False, f"{kind.__name__}: {error}")
            return True
        return False


try:   # the HTTP library google-genai uses (httpx2 in this version, httpx in older ones)
    import httpx2 as httpx  # noqa: E402
except ImportError:
    import httpx  # noqa: E402

DAY = "2026-11-25"   # the demo story's day: C011 (Danish Mirza, Areeba Ahmad, 23 November 11:00 AM) is over, unconfirmed

# ---------- P22: only the architect's confirmation opens hiring ----------
with group("P22: only the architect's confirmation opens hiring"):
    note = "Villa on 8 marla"
    c011 = rows("consultations.csv", consultation_id="C011")[0]
    locked = tools.hiring_send_request("Danish Mirza", "Areeba Ahmad", note)
    yes("P22: an accepted consultation whose day has passed, with no confirmation, does not open hiring",
        c011["status"] == "accepted" and locked["ok"] is False and "not confirmed" in locked["error"]
        and "Meeting held" in locked["error"] and not rows("hire_requests.csv", homeowner_name="Danish Mirza"), locked)
    os.environ["BUILD_SMART_TODAY"] = "2027-03-01"
    later = tools.hiring_send_request("Danish Mirza", "Areeba Ahmad", note)
    yes("P22: months later it is still locked (a date never opens hiring)",
        later["ok"] is False and "not confirmed" in later["error"], later)
    os.environ["BUILD_SMART_TODAY"] = DAY
    yes("P22: Ali Khan's old meeting (C001) has its confirmation in the demo data, so he can still hire",
        rows("meeting_confirmations.csv", consultation_id="C001")
        and tools.hiring_send_request("Ali Khan", "Ahmed Mehmood", "House on 5 marla")["ok"] is True)
    hire = rows("hire_requests.csv", homeowner_name="Ali Khan")[-1]
    yes("P22: the hire request row links to the confirmation it stands on",
        hire["meeting_confirmation_id"] == rows("meeting_confirmations.csv", consultation_id="C001")[0]["confirmation_id"],
        hire)
    yes("P22: the demo's four hire requests are linked to their confirmations",
        all(rows("hire_requests.csv", request_id=h)[0]["meeting_confirmation_id"] for h in ("H001", "H002", "H003", "H004")))
    yes("P22: the next step in the consultation list says Meeting held, and not a date",
        "presses Meeting held" in tools.consultation_list("Danish Mirza")["consultations"][0]["next_step"])

# ---------- P23: Meeting held ----------
with group('P23: Meeting held'):
    os.environ["BUILD_SMART_TODAY"] = "2026-11-22"
    early = architect.mark_meeting_held("Areeba Ahmad", "C011")
    yes("P23: Meeting held before the meeting's day is refused, and nothing is saved",
        early["ok"] is False and "start time" in early["error"]
        and not rows("meeting_confirmations.csv", consultation_id="C011"), early)
    os.environ["BUILD_SMART_TODAY"] = DAY
    real_moment = tools.current_moment
    for hour, minute, expected in ((10, 59, False), (11, 0, True)):   # the start time itself (app time, a pretend clock)
        os.environ.pop("BUILD_SMART_TODAY", None)
        tools.current_moment = lambda h=hour, m=minute: datetime(2026, 11, 23, h, m)
        tools.set_session_day(None)
        outcome = architect.mark_meeting_held("Areeba Ahmad", "C011")
        if expected:
            break
        yes("P23: Meeting held one minute before the start time is refused",
            outcome["ok"] is False and not rows("meeting_confirmations.csv", consultation_id="C011"), outcome)
    tools.current_moment = real_moment
    os.environ["BUILD_SMART_TODAY"] = DAY
    yes("P23: at the start time (11:00) it works", outcome["ok"] is True, outcome)
    confirmation = rows("meeting_confirmations.csv", consultation_id="C011")
    yes("P23: the confirmation row has the consultation id, who confirmed and when, in its own file",
        len(confirmation) == 1 and confirmation[0]["confirmed_by"] == "Areeba Ahmad"
        and confirmation[0]["homeowner_name"] == "Danish Mirza" and confirmation[0]["confirmed_at"]
        and confirmation[0]["meeting_date"] == "2026-11-23", confirmation)
    yes("P23: the consultation keeps its own status 'accepted' (the code never writes 'held')",
        rows("consultations.csv", consultation_id="C011")[0]["status"] == "accepted"
        and not rows("consultations.csv", status="held"))
    yes("P23: pressing it twice is refused and writes one row",
        architect.mark_meeting_held("Areeba Ahmad", "C011")["ok"] is False
        and len(rows("meeting_confirmations.csv", consultation_id="C011")) == 1)
    yes("P23: another architect cannot confirm someone else's meeting",
        architect.mark_meeting_held("Ahmed Mehmood", "C010")["ok"] is False
        and architect.mark_meeting_held("Ar. Fahad", "C011")["ok"] is False)
    yes("P23: a pending consultation cannot be confirmed",
        "Only an accepted" in architect.mark_meeting_held("Areeba Ahmad", "C003").get("error", ""))
    yes("P23: the decision is in decisions.csv",
        any(d["item_id"] == "C011" and d["decision"] == "meeting held" for d in tools.read_rows("decisions.csv")))
    yes("P23: the activity log says who confirmed", any(r["record"] == "C011" and r["result"] == "done"
                                                        for r in log_rows("mark_meeting_held")))
    shown = tools.consultation_list("Danish Mirza")["consultations"][0]
    yes("P23: the consultation list shows 'Meeting held, confirmed by <architect> on <date>' from the new file",
        shown["status"] == "accepted" and shown["meeting"].startswith("Meeting held, confirmed by Areeba Ahmad on 2026-"),
        shown)
    box = architect.inbox("Areeba Ahmad")
    yes("P23: the architect side lists the meeting as confirmed and no longer to confirm",
        not any(c["consultation_id"] == "C011" for c in box["meetings_to_confirm"])
        and any(m["consultation_id"] == "C011" for m in box["confirmed_meetings"]), box["confirmed_meetings"])
    hired = tools.hiring_send_request("Danish Mirza", "Areeba Ahmad", note)
    yes("P23: after the architect's confirmation the hire request goes through, linked to it",
        hired["ok"] is True and rows("hire_requests.csv", homeowner_name="Danish Mirza")[0]["meeting_confirmation_id"]
        == confirmation[0]["confirmation_id"], hired)

# ---------- P23: a data folder from before this phase ----------
with group('P23: a data folder from before this phase'):
    old_data = work / "data"
    (old_data / "meeting_confirmations.csv").unlink()
    consultation_rows = tools.read_rows("consultations.csv")
    text = (old_data / "consultations.csv").read_text(encoding="utf-8")
    (old_data / "consultations.csv").write_text(text.replace("C002,Usman Tariq,HO002,Ar. Fahad,AR003,2027-01-15,04:00 PM,accepted",
                                                             "C002,Usman Tariq,HO002,Ar. Fahad,AR003,2027-01-15,04:00 PM,held"),
                                                encoding="utf-8")
    yes("P23: before the repair a 'held' row is read as it is", rows("consultations.csv", consultation_id="C002")[0]["status"] == "held")
    moved = tools.ensure_confirmations()
    made = rows("meeting_confirmations.csv", consultation_id="C002")
    yes("P23: at start a 'held' consultation gets a confirmation row and goes back to 'accepted'; the file is made again",
        moved == 1 and len(made) == 1 and made[0]["confirmed_by"] == "Ar. Fahad" and made[0]["via"] == "before phase 9a"
        and rows("consultations.csv", consultation_id="C002")[0]["status"] == "accepted"
        and not rows("consultations.csv", status="held"), (moved, made))
    yes("P23: the repair is in the activity log (role system) and runs only once",
        len(log_rows("repair_meeting")) == 1 and tools.ensure_confirmations() == 0)

# ---------- P21: no card for a request the rules would refuse ----------
with group('P21: no card for a request the rules would refuse'):
    fresh_copy = work / "fresh"
    shutil.copytree(HERE / "demo_data", fresh_copy)
    for f in fresh_copy.glob("*.csv"):
        shutil.copy(f, work / "data" / f.name)   # the demo data again (Danish Mirza's meeting is unconfirmed again)
    tools.ensure_slot_calendar()
    tools.prepare_demo()
    before_rows = len(tools.activity.rows())
    memory = []
    reply, events = talk(memory, "I am Danish Mirza. Please send a hire request to Areeba Ahmad for a villa on 8 marla.",
                         called("hiring_send_request", homeowner_name="Danish Mirza", architect="Areeba Ahmad",
                                project_note=note), said("Hiring is locked until Areeba Ahmad confirms the meeting."))
    refusal = events[0]["result"] if events else {}
    yes("P21: a hire request the rule refuses gets no Yes card: the reason and the next step, nothing waiting",
        refusal.get("ok") is False and not refusal.get("needs_confirmation") and agent.waiting_in(events) is None
        and "Next step" in refusal.get("error", "") and "Meeting held" in refusal.get("error", ""), events)
    yes("P21: and nothing was saved", not rows("hire_requests.csv", homeowner_name="Danish Mirza"))
    yes("P21: the refusal is in the activity log once", len([r for r in tools.activity.rows()[before_rows:]
                                                             if r["action"] == "hiring_send_request"
                                                             and r["result"] == "refused"]) == 1)

    memory = []
    reply, events = talk(memory, "I am Zara Khan. Book Ahmed Mehmood on 2 December at 11:00 AM.",
                         called("consultation_book", homeowner_name="Zara Khan", architect="Ahmed Mehmood",
                                date="2026-12-02", time="11:00 AM"), said("That time is already booked."))
    refusal = events[0]["result"] if events else {}
    yes("P21: a booking of a time that is taken gets no card, with the nearest free times",
        refusal.get("ok") is False and not refusal.get("needs_confirmation") and agent.waiting_in(events) is None
        and "already booked" in refusal.get("error", "") and refusal.get("other_free_slots_of_this_architect"), refusal)

    memory = []
    reply, events = talk(memory, "I am Hamid Raza. I need a site visit with Mujtaba Saeed tomorrow at 10 AM for 2 hours.",
                         called("site_visit_request", homeowner_name="Hamid Raza", architect="Mujtaba Saeed",
                                date=DAY, time="10:00 AM", duration_hours=2, purpose="Check the roof slab steel"),
                         said("A visit must be requested at least one day ahead."))
    refusal = events[0]["result"] if events else {}
    yes("P21: a site visit request the rules refuse (not a day ahead) gets no card",
        refusal.get("ok") is False and not refusal.get("needs_confirmation") and agent.waiting_in(events) is None
        and "one day ahead" in refusal.get("error", ""), refusal)

    free = tools.find_architects_free_times(architect="Shawal Khan", limit=0)["free_slots"]
    slot = free[0]
    memory = []
    sam = dict(homeowner_name="Zara Khan", architect="Shawal Khan", date=slot["date"], time=slot["time"])
    audit_before = len(tools.activity.rows())
    reply, events = talk(memory, f"I am Zara Khan. Book Shawal Khan on {slot['date']} at {slot['time']}.",
                         called("consultation_book", **sam), said("Shall I book it?"))
    card = agent.waiting_in(events) or {}
    city = tools.find_architect_row("Shawal Khan")["city"]
    yes("P21: a valid booking still gets its card, and the card carries the architect's city (P24)",
        card.get("tool") == "consultation_book" and card.get("city") == city and city, card)
    yes("P21: a passed check writes nothing and logs nothing",
        not rows("consultations.csv", homeowner_name="Zara Khan")
        and len([r for r in tools.activity.rows()[audit_before:] if r["action"] == "consultation_book"]) == 0)
    # the card was shown; before the Yes someone else takes the slot. The checks run again at Yes.
    tools.consultation_book("Hamza Aziz", "Shawal Khan", slot["date"], slot["time"])
    reply, events = talk(memory, "Yes, go ahead", called("consultation_book", **sam), said("Done."))
    result = events[0]["result"] if events else {}
    yes("P21: at Yes the same checks run again: the slot taken meanwhile is refused and nothing is saved for Zara",
        result.get("ok") is False and "already booked" in result.get("error", "")
        and not rows("consultations.csv", homeowner_name="Zara Khan"), result)

# ---------- P24: the project city and the agreement ----------
with group('P24: the project city and the agreement'):
    tools.hiring_show_agreement("Nadia Ali", "Shawal Khan")
    accepted = tools.hiring_decide("Nadia Ali", "Shawal Khan", "accept")
    project = rows("projects.csv", project_id=accepted.get("project_id", "?"))
    # changed on purpose in phase 9b-2: the project takes the city the homeowner gave in the hire request (H002: Islamabad)
    yes("P24 (9b-2): a new project takes the city of the hire request, never the architect's own city",
        accepted.get("ok") is True and project and project[0]["city"] == rows("hire_requests.csv", request_id="H002")[0]["project_city"] == "Islamabad",
        (accepted, project))
    yes("P24: the demo projects keep their cities", rows("projects.csv", project_id="P001")[0]["city"] == "Peshawar")
    sent_with = {}
    real_make = agreement_pdf.make


    def spy(row, building="house", city="", cfg=None, other=False):
        sent_with["city"] = city
        return real_make(row, building, city=city, cfg=cfg, other=other)


    agreement_pdf.make = spy
    tools.hiring_send_request("Kamal Shah", "Misbahud Din", "x") if False else None
    hire_id = rows("hire_requests.csv", homeowner_name="Danish Mirza")
    agreement_pdf.make = real_make
    cfg = agreement_pdf.config_for({"timeline": "3 months", "project_title": "Villa"}, "house", "")
    yes("P24: an agreement with no project city says 'Project city: to be confirmed' and names no authority",
        cfg["location"] == "Project city: to be confirmed"
        and cfg["authority"] == "the building authority of the project city" and cfg["city"] == "the project city", cfg)
    yes("P24: a known project city still names its authority",
        agreement_pdf.config_for({"timeline": "3 months", "project_title": "Villa"}, "house", "Islamabad")["authority_short"] == "the CDA")
    # the architect's city is never passed on when the architect sends the agreement
    agreement_pdf.make = spy
    tools.append_row("hire_requests.csv", {"request_id": "H099", "homeowner_name": "Ali Khan", "homeowner_id": "HO001", "architect": "Ahmed Mehmood",
                                           "architect_id": "AR014",
                                           "project_note": "House on 5 marla", "project_city": "Abbottabad", "status": "accepted",
                                           "created_at": "2026-11-24 10:00", "meeting_confirmation_id": "M001"})
    sent = architect.send_agreement("Ahmed Mehmood", "H099", "House on 5 marla", 900000, 4, "Design")
    agreement_pdf.make = real_make
    # changed on purpose in phase 9b-2: it passes the hire request's project city, never the architect's own city
    yes("P24 (9b-2): send_agreement passes the project city of the hire request to the agreement PDF, not the architect's city",
        sent.get("ok") is True and sent_with.get("city") == "Abbottabad"
        and tools.find_architect_row("Ahmed Mehmood")["city"] != "Abbottabad", (sent, sent_with))

# ---------- P25: the rulebook ----------
with group('P25: the rulebook'):
    book = rag.Rulebook(rag.KNOWLEDGE_DIR, embedder=rag_eval.KeywordsOnly())
    section = next((s for s in book.sections if s.id == "other-city"), None)
    yes("P25: the rulebook has the section 'Can I hire an architect from another city?'",
        section is not None and section.title == "Can I hire an architect from another city?"
        and all(word in section.text.lower() for word in ("remotely", "site visits need travel", "consultation")), section)
    found = book.search("Can I hire an architect from another city?")
    yes("P25: the search finds it first", found["found"] and found["results"][0][0].id == "other-city", found["results"][:2])

# ---------- local_notes/ is kept out of the submission zip, as outbox/ and learning/ are ----------
with group('local_notes/ is never in the zip'):
    # A zip is made from what git would commit. Try the real .gitignore on a throw-away repository with one file in each
    # private folder: only the ordinary file may be listed. Nothing is written to the real folders.
    probe = work / "zip_probe"
    probe.mkdir()
    shutil.copy(HERE / ".gitignore", probe / ".gitignore")
    for folder in ("local_notes", "outbox", "learning", "portfolios/uploads/AR015"):   # the last one: 25 December 2026
        (probe / folder).mkdir(parents=True)
        (probe / folder / "private.txt").write_text("private", encoding="utf-8")
    (probe / "notes.md").write_text("an ordinary file", encoding="utf-8")
    subprocess.run(["git", "init", "-q"], cwd=probe, check=True)
    listed = subprocess.run(["git", "ls-files", "--cached", "--others", "--exclude-standard"], cwd=probe,
                            capture_output=True, text=True).stdout.split()
    yes("the files a zip is made from leave out local_notes/, outbox/, learning/ and the uploads in portfolios/, and keep an ordinary file",
        ".gitignore" in listed and "notes.md" in listed
        and not [f for f in listed if f.split("/")[0] in ("local_notes", "outbox", "learning", "portfolios")], listed)
    tracked_private = subprocess.run(["git", "ls-files"], cwd=HERE, capture_output=True, text=True).stdout.split()
    yes("none of the three folders has a tracked file in the real repository",
        not [f for f in tracked_private if f.split("/")[0] in ("local_notes", "outbox", "learning")])
    claude_md = (HERE / "CLAUDE.md").read_text(encoding="utf-8")
    notes_md = (HERE / "docs" / "HOW_IT_WORKS.md").read_text(encoding="utf-8")   # moved out of the README on 27 December 2026
    yes("CLAUDE.md lists local_notes/ with the folders never committed, and the notes say it is never in the zip",
        "local_notes/" in claude_md.split("Never commit:")[1].split("\n")[0]
        and any(line.startswith("| `local_notes/`") and "Never in the zip" in line for line in notes_md.splitlines()))

# ---------- P26: what the architect side says ----------
with group('P26: what the architect side says'):
    fresh_copy2 = work / "fresh2"
    shutil.copytree(HERE / "demo_data", fresh_copy2)
    for f in fresh_copy2.glob("*.csv"):
        shutil.copy(f, work / "data" / f.name)
    tools.ensure_slot_calendar()
    messages = [architect.answer_consultation("Areeba Ahmad", "C003", "reject").get("message", ""),
                architect.answer_hire_request("Misbahud Din", "H003", "accept").get("message", "")]
    tools.consultation_book("Zara Khan", "Areeba Ahmad", tools.find_architects_free_times(architect="Areeba Ahmad", limit=0)
                            ["free_slots"][0]["date"], tools.find_architects_free_times(architect="Areeba Ahmad", limit=0)
                            ["free_slots"][0]["time"])
    messages.append(architect.answer_visit("Mujtaba Saeed", "V006", "approve").get("message", ""))
    yes("P26: no answer on the architect side says the homeowner 'has been told'; the ones that saved a notice say so",
        all(m and "has been told" not in m for m in messages)
        and all("sees it as a new update in the chat." in messages[i] for i in (0, 2)), messages)
    yes("P26: the architect source has no 'has been told'", "has been told" not in (HERE / "architect.py").read_text(encoding="utf-8"))

# ---------- P27: 15 seconds a call, one retry at once, 45 seconds a message ----------
# Every check is its own group, so on the old code each one shows its own old behaviour (a wait of 5 and 15 seconds, no
# time limit on the client, no limit for the turn) and none stops the others. The checks name what they find, not only
# what they expect, so a failure says what the code did.
import time as real_time  # noqa: E402

TIMEOUT = httpx.ReadTimeout("the read timed out")
GOOD = said("The answer.")
BUSY_503 = agent.errors.ServerError(503, {"error": {"code": 503, "message": "overloaded"}})
TurnTimedOut = getattr(limits, "TurnTimedOut", None)   # the old code has none


def pretend_waits():
    """Fresh busy state and a clock object of its own (lesson 24) that records every sleep: the list of sleeps."""
    slept = []
    agent.time = SimpleNamespace(time=real_time.time, sleep=lambda seconds: slept.append(seconds))
    agent.busy_until.clear()
    agent.used_up_today.clear()
    return slept


def caught(call, *args):
    try:
        return call(*args), None
    except Exception as e:  # noqa: BLE001
        return None, e


with group("P27: the client's limit"):
    os.environ["GEMINI_API_KEY"] = "pretend-key-never-sent"
    try:
        build_client = getattr(agent, "make_client", None) or agent.genai.Client   # the old code built it with genai.Client()
        client_limit = getattr(build_client()._api_client._http_options, "timeout", None)
    finally:
        os.environ["GEMINI_API_KEY"] = ""
    yes("P27: the Gemini client has a 15 second limit on every request", client_limit == 15_000,
        f"the client's time limit is {client_limit} (milliseconds)")

with group("P27: the limits"):
    found_limits = (getattr(limits, "GEMINI_CALL_SECONDS", None), getattr(limits, "GEMINI_TURN_SECONDS", None))
    yes("P27: the limits are 15 seconds a call and 45 a message", found_limits == (15, 45), f"found {found_limits}")

with group("P27: a timeout"):
    slept = pretend_waits()
    gemini = Scripted(TIMEOUT, GOOD)
    answer, stopped = caught(agent.ask_gemini, gemini, [])
    yes("P27: a timeout is tried once more at once, on the backup model, with no waiting",
        answer is GOOD and [m for m, _ in gemini.asked] == agent.MODELS[:2] and slept == [],
        f"requests {gemini.calls}, waits {slept}, stopped by {stopped!r}")

with group("P27: the limit on each request"):
    slept = pretend_waits()
    gemini = Scripted(GOOD)
    safely(agent.ask_gemini, gemini, [])
    sent_limits = [getattr(getattr(config, "http_options", None), "timeout", None) for _, config in gemini.asked]
    yes("P27: each request carries the 15 second limit", sent_limits == [15_000], f"limits sent with the request: {sent_limits}")

with group("P27: the retry is logged"):
    slept = pretend_waits()
    before_logged = len(error_path.rows())
    safely(agent.ask_gemini, Scripted(TIMEOUT, GOOD), [])
    yes("P27: the retry is logged (kind gemini_busy, not for the team)",
        any(r["type"] == "gemini_busy" and r["needs_team"] == "no" and "answered at once" in r["result"]
            for r in error_path.rows()[before_logged:]), error_path.rows()[before_logged:])

with group("P27: a busy model (503)"):
    slept = pretend_waits()
    gemini = Scripted(BUSY_503, GOOD)
    answer, stopped = caught(agent.ask_gemini, gemini, [])
    yes("P27: a busy model (503) goes to the backup model at once: no wait of 5 seconds",
        answer is GOOD and [m for m, _ in gemini.asked] == agent.MODELS[:2] and slept == [],
        f"requests {[m for m, _ in gemini.asked]}, waits {slept}")

with group("P27: a busy model twice"):
    slept = pretend_waits()
    gemini = Scripted(BUSY_503, BUSY_503, GOOD, GOOD)
    outcome, stopped = caught(agent.ask_gemini, gemini, [])
    yes("P27: two busy answers are the end (one retry only, no waits of 5 and 15 seconds), then the busy reply",
        gemini.calls == 2 and slept == [] and stopped is not None and error_path.classify(stopped) == "gemini_busy",
        f"requests {gemini.calls}, waits {slept}, ended with {stopped!r}")

with group("P28: Gemini's own 504 DEADLINE_EXCEEDED (found in the live run of 19 December 2026)"):
    slept = pretend_waits()
    deadline = agent.errors.ServerError(504, {"error": {"code": 504, "message": "Deadline expired before operation could "
                                                       "complete.", "status": "DEADLINE_EXCEEDED"}})
    gemini = Scripted(deadline, GOOD)
    answer, stopped = caught(agent.ask_gemini, gemini, [])
    yes("P28: a 504 DEADLINE_EXCEEDED is a timeout: tried once more at once on the backup model, no waiting",
        answer is GOOD and [m for m, _ in gemini.asked] == agent.MODELS[:2] and slept == [],
        f"requests {gemini.calls}, waits {slept}, ended with {stopped!r}")
    slept = pretend_waits()
    gemini = Scripted(deadline, deadline, GOOD)
    answer, stopped = caught(agent.ask_gemini, gemini, [])
    yes("P28: two 504s are the end (one retry only), and the person gets the safe busy reply (gemini_busy), not a crash",
        gemini.calls == 2 and stopped is deadline and error_path.classify(deadline) == "gemini_busy",
        f"requests {gemini.calls}, classified as {error_path.classify(deadline)}")

with group("P27: a dropped connection"):
    slept = pretend_waits()
    reset = ConnectionResetError("connection reset")
    gemini = Scripted(reset, reset, GOOD, GOOD)
    outcome, stopped = caught(agent.ask_gemini, gemini, [])
    yes("P27: ConnectionResetError: one retry at once, two failures are the end, then the busy reply",
        gemini.calls == 2 and stopped is reset and error_path.classify(reset) == "gemini_busy",
        f"requests {gemini.calls} (the old code did not retry it), ended with {stopped!r}")

with group("P27: a timeout twice"):
    slept = pretend_waits()
    gemini = Scripted(TIMEOUT, TIMEOUT, GOOD)
    outcome, stopped = caught(agent.ask_gemini, gemini, [])
    yes("P27: a second timeout is raised after exactly two requests (not six), and the error path calls it busy",
        stopped is TIMEOUT and gemini.calls == 2 and error_path.classify(TIMEOUT) == "gemini_busy" and slept == [],
        f"requests {gemini.calls}, waits {slept}")


# ---------- P30: a failure while the connection is being made is tried once more at once (found 19 Dec 2026) ----------
# Live: `ConnectError [SSL: UNEXPECTED_EOF_WHILE_READING]` stopped 4 of 50 test_tools runs on the first request. A
# half-made handshake is like a reset connection, so it gets the same one retry at once, inside the 45 seconds.
SSL_EOF = httpx.ConnectError("[SSL: UNEXPECTED_EOF_WHILE_READING] EOF occurred in violation of protocol (_ssl.c:1016)")

with group("P30: one ConnectError, then an answer"):
    slept = pretend_waits()
    gemini = Scripted(SSL_EOF, GOOD)
    answer, stopped = caught(agent.ask_gemini, gemini, [])
    yes("P30: an SSL EOF ConnectError is tried once more at once (no waiting) and the answer comes",
        answer is GOOD and gemini.calls == 2 and slept == [], f"requests {gemini.calls}, waits {slept}, ended with {stopped!r}")

with group("P30, phase 9c: three ConnectErrors"):
    slept = pretend_waits()
    gemini = Scripted(SSL_EOF, SSL_EOF, SSL_EOF, GOOD)
    answer, stopped = caught(agent.ask_gemini, gemini, [])
    yes("P30, phase 9c: a connection that cannot be made gets one third try after 3 seconds, then the no-network reply",
        gemini.calls == 3 and slept == [3] and stopped is SSL_EOF and error_path.classify(stopped) == "no_network",
        f"requests {gemini.calls}, waits {slept}, ended with {stopped!r}")

with group("P30: both tries are in the call log"):
    slept = pretend_waits()
    log_path = guard_rails.logs_dir() / getattr(guard_rails, "CALL_LOG_NAME", "gemini_calls.csv")
    log_path.unlink(missing_ok=True)
    safely(agent.ask_gemini, Scripted(SSL_EOF, SSL_EOF, SSL_EOF), [])
    logged = list(csv.DictReader(open(log_path, encoding="utf-8"))) if log_path.exists() else []
    yes("P30: three rows in the call log (phase 9c), all ConnectError, the second and third after a failure",
        [r["result"] for r in logged] == ["ConnectError"] * 3
        and [r["after_a_failure"] for r in logged] == ["no", "yes", "yes"], logged)

with group("P30: the retry works and is named no_network in the error path"):
    slept = pretend_waits()
    before_logged = len(error_path.rows())
    safely(agent.ask_gemini, Scripted(SSL_EOF, GOOD), [])
    new_rows = error_path.rows()[before_logged:]
    yes("P30: a retry that worked is recorded as no_network (not gemini_busy), not for the team",
        any(r["type"] == "no_network" and r["needs_team"] == "no" and "answered at once" in r["result"] for r in new_rows)
        and not any(r["type"] == "gemini_busy" for r in new_rows), new_rows)

with group("P30: inside the 45 seconds of a message"):
    slept = pretend_waits()
    clock = {"t": 1000.0}
    limits.monotonic = lambda: clock["t"]
    try:
        gemini = Scripted(SSL_EOF, GOOD)
        started = limits.start_turn()
        clock["t"] += 44   # under 2 seconds left: no retry is started
        refused, stopped = caught(agent.ask_gemini, gemini, [])
        limits.end_turn(started)
    finally:
        limits.monotonic = real_time.monotonic
    yes("P30: with under 2 s left of the 45, the ConnectError retry is not started",
        gemini.calls == 0 and isinstance(stopped, TurnTimedOut), f"{gemini.calls} requests, ended with {stopped!r}")


def run_turn(first_call, second_call, today_seconds=0):
    """A message on a pretend clock: (events, error, requests)."""
    clock = {"t": 1000.0}
    limits.monotonic = lambda: clock["t"]
    agent.busy_until.clear()
    gemini = Scripted(lambda: first_call(clock), second_call, GOOD)
    events = []
    ended = None
    try:
        agent.chat_turn(gemini, [], "I am Hamid Raza. Show my consultations.", events=events)
    except Exception as e:  # noqa: BLE001
        ended = e
    finally:
        limits.monotonic = real_time.monotonic
    return gemini, ended


def slow_call(seconds):
    def call(clock):
        clock["t"] += seconds
        return called("consultation_list", homeowner_name="Hamid Raza")
    return call


with group("P27: the seconds left in a turn"):
    slept = pretend_waits()

    def timeout_using_the_rest():
        raise TIMEOUT
    gemini, ended = run_turn(slow_call(33), timeout_using_the_rest)
    second_limit = getattr(getattr(gemini.asked[1][1], "http_options", None), "timeout", None) if len(gemini.asked) > 1 else None
    yes("P27: 33 s are used by the first call; the next request still gets the seconds that are left (12 s, not 30)",
        second_limit == 12000, f"the second request's limit is {second_limit}")
    # phase 9c (21 Dec 2026): Google refuses a deadline under 10 s, so with less than 10 s left there is no next request
    gemini, ended = run_turn(slow_call(40), timeout_using_the_rest)
    yes("P27 (phase 9c): 40 s are used by the first call; with 5 s left no second request is sent at all",
        len(gemini.asked) == 1, f"requests sent: {len(gemini.asked)}")

with group("P27: the whole turn"):
    slept = pretend_waits()

    def slow_timeout_call():
        raise TIMEOUT
    gemini, ended = run_turn(slow_call(45), slow_timeout_call)
    yes("P27: after 45 s no retry is started; the turn ends as a timeout (gemini_busy)",
        TurnTimedOut is not None and isinstance(ended, TurnTimedOut) and error_path.classify(ended) == "gemini_busy",
        f"the turn ended with {ended!r} after {gemini.calls} requests")

with group("P27: a turn of slow calls that all answer"):
    slept = pretend_waits()
    gemini, ended = run_turn(slow_call(60), lambda: said("You have no consultations."))
    yes("P27: a turn is stopped at 45 s even when every call answered: the second call is never sent",
        gemini.calls == 1 and TurnTimedOut is not None and isinstance(ended, TurnTimedOut),
        f"{gemini.calls} requests, ended with {ended!r} (no limit for the turn: the old code sends them all)")

with group("P27: under two seconds left"):
    slept = pretend_waits()
    clock = {"t": 1000.0}
    limits.monotonic = lambda: clock["t"]
    try:
        gemini = Scripted(GOOD)
        started = limits.start_turn()
        clock["t"] += 44
        refused, stopped = caught(agent.ask_gemini, gemini, [])
        limits.end_turn(started)
    finally:
        limits.monotonic = real_time.monotonic
    yes("P27: with under 2 s left of the 45, no request is sent at all",
        gemini.calls == 0 and TurnTimedOut is not None and isinstance(stopped, TurnTimedOut),
        f"{gemini.calls} requests sent, ended with {stopped!r}")

with group("P27: Writing the reply"):
    order = []
    tools_done_to = getattr(agent, "tools_done_to", None)
    if tools_done_to is not None:
        tools_done_to.set(lambda: order.append("tools done"))

    def reply_call():
        order.append("reply call")
        return said("You have no consultations.")
    slept = pretend_waits()
    safely(agent.chat_turn, Scripted(called("consultation_list", homeowner_name="Hamid Raza"), reply_call), [],
           "I am Hamid Raza. Show my consultations.")
    yes("P27: the screen is told the tools are done before the call that writes the reply",
        order == ["tools done", "reply call"], f"order seen: {order}")

with group("P27: a timeout after a saved booking"):
    slept = pretend_waits()
    os.environ["BUILD_SMART_TODAY"] = DAY
    slot_b = free[1]
    sam = dict(homeowner_name="Zara Khan", architect="Shawal Khan", date=slot_b["date"], time=slot_b["time"])
    memory = []
    talk(memory, f"I am Zara Khan. Book Shawal Khan on {slot_b['date']} at {slot_b['time']}.",
         called("consultation_book", **sam), said("Shall I book it?"))
    events = []
    agent.busy_until.clear()
    try:
        agent.chat_turn(Scripted(called("consultation_book", **sam), TIMEOUT, TIMEOUT), memory, "Yes, go ahead",
                        events=events, confirm_writes=True)
        ended = None
    except Exception as e:  # noqa: BLE001
        ended = e
    yes("P27: a timeout after the Yes saved the booking: the event with the saved booking is there for the busy reply",
        ended is not None and error_path.classify(ended) == "gemini_busy"
        and any(e["name"] == "consultation_book" and e["result"].get("ok") for e in events)
        and rows("consultations.csv", homeowner_name="Zara Khan"), (ended, events))

# ---------- the call log: what the next live run will show about a retry (19 Dec 2026) ----------
with group("call log: every request sent to Gemini, with its model, result and duration, and no message text"):
    from google.genai import types as gtypes   # noqa: E402
    slept = pretend_waits()
    log_path = guard_rails.logs_dir() / getattr(guard_rails, "CALL_LOG_NAME", "gemini_calls.csv")
    log_path.unlink(missing_ok=True)
    clock = {"t": 500.0}
    limits.monotonic = lambda: clock["t"]
    deadline_504 = agent.errors.ServerError(504, {"error": {"code": 504, "message": "Deadline expired before operation "
                                                            "could complete.", "status": "DEADLINE_EXCEEDED"}})

    def took_30_seconds_and_failed():
        clock["t"] += 30.5
        raise deadline_504

    def took_4_seconds():
        clock["t"] += 4.0
        return GOOD

    private = [gtypes.Content(role="user", parts=[gtypes.Part(text="PRIVATEWORD my plot is behind the mosque")])]
    try:
        started = limits.start_turn()
        safely(agent.ask_gemini, Scripted(took_30_seconds_and_failed, took_4_seconds), private)
        limits.end_turn(started)
    finally:
        limits.monotonic = real_time.monotonic
    logged = list(csv.DictReader(open(log_path, encoding="utf-8"))) if log_path.exists() else []
    yes("the first request is logged with its model, the code and status it got, and how long it took",
        len(logged) == 2 and logged[0]["model"] == agent.MODELS[0] and logged[0]["result"] == "504 DEADLINE_EXCEEDED"
        and logged[0]["request"] == "1" and logged[0]["after_a_failure"] == "no" and logged[0]["seconds"] == "30.5",
        logged)
    yes("the retry is logged with the backup model, that it followed a failure, its result and its duration; the message "
        "used 30.5 + 4.0 seconds of the 45",
        len(logged) == 2 and logged[1]["model"] == agent.MODELS[1] and logged[1]["result"] == "ok"
        and logged[1]["request"] == "2" and logged[1]["after_a_failure"] == "yes" and logged[1]["seconds"] == "4.0"
        and logged[1]["message_seconds"] == "34.5", logged)
    yes("the log holds no message text, name or number",
        "PRIVATEWORD" not in log_path.read_text(encoding="utf-8") and "mosque" not in log_path.read_text(encoding="utf-8")
        if log_path.exists() else False)

# ---------- chat F: read-only look-ups in any order in chat_check.py too (19 Dec 2026) ----------
with group("chat_check.py: the same_steps rule"):
    import chat_check   # noqa: E402

    def problems_of(used, expected):
        turn = [{"name": n, "tool": n, "args": {}, "result": {"ok": True}} for n in used]
        return [p for p in chat_check.check_turn("Hi", "Hello.", expected, "", turn, turn, ["Hi"]) if p.startswith("tools")]

    chat_f_turn_1 = ("hiring_list | consultation_list > hiring_list | hiring_list > site_visit_list"
                     " | consultation_list > hiring_list > site_visit_list")
    yes("three read-only look-ups in another order pass (chat F turn 1: hiring, consultations, site visits)",
        problems_of(["hiring_list", "consultation_list", "site_visit_list"], chat_f_turn_1) == [],
        problems_of(["hiring_list", "consultation_list", "site_visit_list"], chat_f_turn_1))
    yes("a missing look-up still fails", problems_of(["consultation_list"], "consultation_list > hiring_list") != [])
    yes("an extra look-up still fails", problems_of(["consultation_list", "hiring_list", "site_visit_list"],
                                                    "consultation_list > hiring_list") != [])
    yes("writing steps stay strict: the order of two writes, and a look-up that jumps over a write, fail",
        problems_of(["hiring_send_request", "consultation_book"], "consultation_book > hiring_send_request") != []
        and problems_of(["consultation_book", "find_architects_free_times"],
                        "find_architects_free_times > consultation_book") != [])
    yes("a write the turn did not expect still fails",
        problems_of(["consultation_list", "consultation_book"], "consultation_list") != [])

# ---------- test_tools.py is in check_all --live (19 Dec 2026) ----------
with group("check_all.py --live runs test_tools.py"):
    import io   # noqa: E402
    import check_all   # noqa: E402
    live_scripts = [script for _, script in check_all.LIVE]
    yes("the live list runs test_tools.py with the homework, safety and v2 suites",
        "test_tools.py" in live_scripts and "test_tools.py --suite safety" in live_scripts
        and "test_tools.py --suite v2" in live_scripts, live_scripts)
    good_text = ("Tool sequence: 10 OK, 0 wrong tool, 0 wrong order, 0 forbidden tool, 0 errors (of 10 runs)\n"
                 "Truth checks failed (hallucination, wrong language, missing fact): 0\n")
    bad_text = good_text.replace("10 OK", "7 OK").replace("0 errors", "3 errors")
    yes("its result is read from the 'Tool sequence' line: all OK passes, an error fails, a failed truth check fails",
        check_all.result_of("test_tools.py", good_text, 0) == ("10", "0", "OK")
        and check_all.result_of("test_tools.py", bad_text, 1) == ("7", "3", "FAILED")
        and check_all.result_of("test_tools.py", good_text.replace("wrong language, missing fact): 0",
                                                                  "wrong language, missing fact): 2"), 1)[2] == "FAILED",
        (check_all.result_of("test_tools.py", good_text, 0), check_all.result_of("test_tools.py", bad_text, 1)))
    root = work / "check_all_root"
    root.mkdir()
    (root / "echo_args.py").write_text("import sys\nprint('1 passed, 0 failed' if sys.argv[1:] == ['--suite', 'safety'] "
                                       "else '0 passed, 1 failed')\n", encoding="utf-8")
    ran = check_all.run("a check with arguments", "echo_args.py --suite safety", io.StringIO(), root)
    yes("a check with arguments in its name runs with them", ran["status"] == "OK" and ran["passed"] == "1", ran)

print(f"\n{passed} passed, {failed} failed")
shutil.rmtree(work, ignore_errors=True)
raise SystemExit(1 if failed else 0)
