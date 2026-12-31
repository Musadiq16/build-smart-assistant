# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Report a problem, a warning, a block (27 December 2026). No Gemini, no API key, a temporary copy of the made-up demo data.

    uv run test_conduct.py

A homeowner or an architect tells the Build Smart team, only about somebody they have a record with. The team looks at the records and
decides. A block closes every door of the account at once (page, Slack, MCP server, email link), deletes nothing, and can be undone.
"""
import csv
import io
import json
import os
import sys
import threading
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import console

console.utf8_output()
HERE = Path(__file__).parent
import check_setup  # noqa: E402

work = check_setup.isolate("conduct")
os.environ["BUILD_SMART_TODAY"] = "2026-11-25"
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
import agent  # noqa: E402
import alerts  # noqa: E402
import architect  # noqa: E402
import conduct  # noqa: E402
import conduct_ui  # noqa: E402
import email_approval  # noqa: E402
import learning  # noqa: E402
import mcp_server  # noqa: E402
import rag  # noqa: E402
import slack_link  # noqa: E402
import tools  # noqa: E402
import updates  # noqa: E402

accounts.ROUNDS = 4
learning.LEARNING_DIR = work / "learning"
tools.reset_demo_data(move_to_today=False)
DATA = work / "data"
passed = failed = 0
ADMIN = accounts.Identity("admin", "admin", "Admin")
ZAINAB, ALI, FAHAD = check_setup.as_homeowner("Zainab Iqbal"), check_setup.as_homeowner("Ali Khan"), check_setup.as_architect("Ar. Fahad")
RUDE = conduct.KINDS[0]
WHAT = "Made-up words for this check, about nothing that happened."   # the architects are real people: no made-up claim about them
THANKS = "Thank you for telling us. We looked at it."
SIDE, PANEL = "📐 Architect side (demo)", "🛠️ Admin panel"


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
        accounts.set_current(None)
        tools.reset_demo_data(move_to_today=False)

    def __exit__(self, kind, value, trace):
        global failed
        accounts.set_current(None)
        if kind and issubclass(kind, Exception):
            failed += 1
            print(f"FAIL the group '{self.name}' stopped: {kind.__name__}: {value}")
            import traceback
            traceback.print_tb(trace, limit=-3)
            return True


def does(who, act, *args, **named):
    with accounts.acting(who):
        return act(*args, **named)


def raw(name: str) -> str:
    path = DATA / name
    return path.read_text(encoding="utf-8-sig") if path.exists() else ""


def rows(name: str) -> list[dict]:
    return list(csv.DictReader(io.StringIO(raw(name))))


def reported(who=ZAINAB, about=FAHAD, text=WHAT) -> str:
    done = does(who, conduct.report, about.id if about else "", RUDE, text)
    assert done["ok"], done
    return done["report_id"]


def news(who, event: str) -> list[dict]:
    return [n for n in updates.feed(who) if n.get("event") == event]


def blocked_now(who=FAHAD, reason="Made-up reason, only for this check.") -> None:
    done = does(ADMIN, conduct.act, who.role, who.id, "block", reason)
    assert done["ok"], done


def opens(who) -> accounts.LoginResult:
    login = next(r["email"] for r in rows("homeowners.csv") if r["homeowner_id"] == who.id) if who.role == "homeowner" \
        else next(r["login_name"] for r in rows("architect_logins.csv") if r["architect_id"] == who.id)
    return accounts.login(who.role, login, check_setup.test_password(who.id))


with group("1. Whom one may report"):
    yes("a homeowner: the architects they have a record with, and nobody else", does(ZAINAB, conduct.people) == [(FAHAD.id, "Ar. Fahad")], does(ZAINAB, conduct.people))
    found = [name for _, name in does(FAHAD, conduct.people)]
    yes("an architect: the homeowners who asked them for something", "Zainab Iqbal" in found and "Ali Khan" not in found and found == sorted(found, key=str.lower), found)
    stranger = does(ZAINAB, conduct.report, "AR001", RUDE, WHAT)
    yes("a stranger cannot be reported, nor an unknown ID, nor a homeowner by a homeowner", not stranger["ok"] and not does(ZAINAB, conduct.report, "AR999", RUDE, WHAT)["ok"]
        and not does(ZAINAB, conduct.report, "HO001", RUDE, WHAT)["ok"] and not conduct.waiting(), stranger)
    tries = [does(who, conduct.report, FAHAD.id, RUDE, WHAT) for who in (None, ADMIN, accounts.Identity("applicant", "AS001", "New"))]
    yes("without the login of a homeowner or an architect nothing is sent", not any(t["ok"] for t in tries) and not conduct.waiting(), tries)

with group("2. One report"):
    wrong = [(None, RUDE, WHAT), (FAHAD.id, None, WHAT), (FAHAD.id, "Because", WHAT), (FAHAD.id, RUDE, ""), (FAHAD.id, RUDE, "too short"), (FAHAD.id, RUDE, "x" * 501)]
    found = [does(ZAINAB, conduct.report, *w) for w in wrong]
    yes("nobody chosen, no kind, too short or too long: a plain sentence, and nothing is saved", all(not f["ok"] and f["error"] for f in found) and not conduct.waiting(), found)
    done = does(ZAINAB, conduct.report, FAHAD.id, RUDE, "Made-up  words for\nthis check. Call me on 0300 1234567, my CNIC is 17301-1234567-1.")
    row = conduct.waiting()[0]
    yes("the report is saved with both people by their IDs", done["ok"] and (row["report_id"], row["from_id"], row["about_id"], row["about_name"], row["kind"], row["status"])
        == ("B001", ZAINAB.id, FAHAD.id, "Ar. Fahad", RUDE, "open"), row)
    yes("a phone number and an ID number are hidden, and the text is one line", "1234567" not in row["text"] and "\n" not in row["text"] and "Made-up words for this check." in row["text"], row["text"])
    log = [r for r in rows("activity_log.csv") if r["action"] == "problem_report"]
    yes("the activity log has who and what kind, never the words", len(log) == 1 and log[0]["reason"] == RUDE and "Made-up words" not in raw("activity_log.csv"), log)
    again = does(ZAINAB, conduct.report, FAHAD.id, conduct.KINDS[1], "More made-up words for this check.")
    yes("a second report about the same person waits for the first answer", not again["ok"] and "already told us" in again["error"], again)
    yes("about the app it goes too, with nobody to warn", does(ZAINAB, conduct.report, "", conduct.KINDS[-1], "The page is very slow today.")["ok"]
        and conduct.waiting()[1]["about_role"] == "app")
    yes("the person it is about reads nothing of it", not [n for n in updates.feed(FAHAD) if "B00" in json.dumps(n)])
    more = [does(ZAINAB, conduct.report, "", conduct.KINDS[-1], f"The page is slow, number {n}.")["ok"] for n in range(4)]
    yes("five in 24 hours, not more", more == [True, True, True, False], more)
    yes("the next day it goes again", does(ZAINAB, conduct.report, "", conduct.KINDS[-1], "The page is slow again.", datetime.now() + timedelta(hours=25))["ok"])

with group("3. What the team sees"):
    reported()
    row = conduct.waiting()[0]
    facts = dict(conduct.facts(row))
    yes("what the records say about the two", all(word in facts["Between the two"] for word in ("1 consultation", "1 agreement", "A003", "1 project", "P002", "site visit")), facts)
    yes("who else works with that person now, and what was before", "project P002" in facts["Open with others"] and (facts["Reports before"], facts["Warnings before"]) == ("0", "0"), facts)
    yes("the Overview says that a report waits", any("1 reported problem waits for your answer" in line for line in alerts.admin()), alerts.admin())
    yes("only the team can answer", not does(ZAINAB, conduct.answer, "B001", "none", "", THANKS)["ok"] and not does(FAHAD, conduct.answer, "B001", "none", "", THANKS)["ok"]
        and not conduct.answer("B001", "none", "", THANKS)["ok"] and len(conduct.waiting()) == 1)
    none = does(ADMIN, conduct.answer, "B001", "none", "is not used", THANKS)
    yes("no action: the reporter reads the answer, the other person nothing", none["ok"] and THANKS in updates.text(news(ZAINAB, "report_answered_homeowner")[0], "english")
        and not news(FAHAD, "warning_architect") and not conduct.waiting() and conduct.answered()[0]["to_person"] == "", none)
    yes("a report is answered once", "has an answer already" in does(ADMIN, conduct.answer, "B001", "warning", "Please stay polite.", THANKS)["error"])

with group("4. A warning"):
    bid = reported()
    short = [does(ADMIN, conduct.answer, bid, "warning", "", THANKS), does(ADMIN, conduct.answer, bid, "warning", "Please stay polite.", "ok"), does(ADMIN, conduct.answer, bid, "fine", "", THANKS)]
    yes("both people need words, and the answer must be one of the three", not any(s["ok"] for s in short) and len(conduct.waiting()) == 1, short)
    done = does(ADMIN, conduct.answer, bid, "warning", "Please stay polite with homeowners", THANKS)
    line = news(FAHAD, "warning_architect")
    yes("the person reads the warning, in three languages, as a new update", done["ok"] and len(line) == 1 and line[0]["unread"]
        and "gives you a warning: Please stay polite with homeowners. If" in updates.text(line[0], "english") and "tanbeeh" in updates.text(line[0], "roman_urdu")
        and "تنبیہ" in updates.text(line[0], "urdu_script"), line)
    yes("who reported it is not in the line", "Zainab" not in json.dumps(line, ensure_ascii=False), line)
    yes("the login and the search stay as they were", opens(FAHAD).ok and "Ar. Fahad" in json.dumps(tools.find_architects_search()))
    bid = reported(text="Made-up words for this check, once more.")
    yes("the next report shows the warning from before", dict(conduct.facts(conduct.waiting()[0]))["Warnings before"] == "1" and dict(conduct.facts(conduct.waiting()[0]))["Reports before"] == "1")
    app = does(ZAINAB, conduct.report, "", conduct.KINDS[-1], "The page is very slow today.")["report_id"]
    yes("a report about the app cannot end in a warning", not does(ADMIN, conduct.answer, app, "warning", "Please stay polite.", THANKS)["ok"])

with group("5. A blocked architect: every door closes at once"):
    before = opens(FAHAD)
    page = {"logins": {"architect": {"id": FAHAD.id, "name": FAHAD.name, "last_use": datetime.now().timestamp(), "must_change": False, "mark": before.mark}}}
    visits = tools.read_rows("site_visits.csv")
    visit = next(v for v in visits if v["status"] == "pending" and v["architect"] == "Ar. Fahad")
    visit["created_at"] = "2026-11-25 08:00"   # so the link still works on the day of these checks
    tools.write_rows("site_visits.csv", list(visits), __import__("records").columns_of(DATA, "site_visits.csv"))
    link = email_approval.make_token(visit, "approve")
    good_link = email_approval.check_link(link)["ok"]
    known = [mcp_server.identity_of({"role": "architect", "id": FAHAD.id, **more}) is not None for more in ({"mark": before.mark}, {})]
    bid = reported()
    files = ("projects.csv", "agreements.csv", "site_visits.csv", "consultations.csv", "hire_requests.csv")
    records_before = {name: raw(name) for name in files}
    done = does(ADMIN, conduct.answer, bid, "block", "Made-up reason, only for this check.", THANKS)
    after = opens(FAHAD)
    yes("the right password does not open it any more, and the person reads why", done["ok"] and not after.ok and after.error == accounts.CLOSED
        and after.reason == "Made-up reason, only for this check.", after)
    wrong = accounts.login("architect", "fahad", "not-the-password")
    yes("somebody without the password learns nothing about the block", wrong.error == accounts.WRONG and not wrong.reason, wrong)
    import access
    yes("an open page of the architect ends at the next click", access.current(page, "architect") is None)
    who = {"role": "architect", "id": FAHAD.id}
    yes("the MCP server takes no call any more, neither with the old login nor without a fingerprint", known == [True, True]
        and [mcp_server.identity_of(w) for w in (dict(who, mark=before.mark), who)] == [None, None], (known, mcp_server.identity_of(who)))
    yes("the buttons in the email worked before, and do not work now", good_link and not email_approval.check_link(link)["ok"]
        and accounts.CLOSED in email_approval.check_link(link)["error"] and not email_approval.decide(link)["ok"], email_approval.check_link(link))
    looked = [tools.find_architects_search(), tools.find_architects_free_times()]
    booking = does(ALI, tools.consultation_book, "Ar. Fahad", "2026-12-02", "11:00 AM")
    yes("no search and no free time shows the architect, and no booking goes through", "Fahad" not in json.dumps(looked[0]) and "Fahad" not in json.dumps(looked[1])
        and not booking["ok"] and "not taking new projects" in booking["error"], booking)
    told = {who.name: [updates.text(n, "english") for n in news(who, "architect_blocked")] for who in (ZAINAB, check_setup.as_homeowner("Usman Tariq"), ALI)}
    yes("everybody with something open reads it once, and others do not", [len(told[n]) for n in ("Zainab Iqbal", "Usman Tariq", "Ali Khan")] == [1, 1, 0], told)
    yes("it says closed, not blocked, and gives no reason", "is closed at the moment" in told["Zainab Iqbal"][0] and "block" not in told["Zainab Iqbal"][0].lower()
        and "Made-up reason" not in told["Zainab Iqbal"][0], told)
    yes("no record is deleted or changed", {name: raw(name) for name in files} == records_before and all("Ar. Fahad" in text for text in records_before.values()),
        [name for name in files if raw(name) != records_before[name]])
    yes("the same account cannot be blocked twice", "blocked already" in does(ADMIN, conduct.act, "architect", FAHAD.id, "block", "Once more, please.")["error"])
    yes("only the team can open it again", not does(ZAINAB, conduct.unblock, "architect", FAHAD.id)["ok"] and not opens(FAHAD).ok)
    done = does(ADMIN, conduct.unblock, "architect", FAHAD.id)
    yes("opened again: the login, the search and a word of welcome", done["ok"] and opens(FAHAD).ok and "Ar. Fahad" in json.dumps(tools.find_architects_search())
        and len(news(FAHAD, "unblocked_architect")) == 1, done)
    yes("opening it twice does nothing", not does(ADMIN, conduct.unblock, "architect", FAHAD.id)["ok"])
    lines = tools.read_rows("architects.csv")
    next(r for r in lines if r["architect_id"] == FAHAD.id)["available_for_projects"] = "no"
    tools.write_rows("architects.csv", list(lines), __import__("records").columns_of(DATA, "architects.csv"))
    blocked_now()
    does(ADMIN, conduct.unblock, "architect", FAHAD.id)
    yes("an architect who took no new projects before takes none afterwards", next(r["available_for_projects"] for r in rows("architects.csv") if r["architect_id"] == FAHAD.id) == "no")

with group("5. Nothing goes to an architect whose account is closed"):   # 28 December 2026, SU9
    import drawings
    import reminders
    import visit_time
    import waiting
    A_CLOSED = "The account of Ar. Fahad is closed at the moment"
    suggested = does(FAHAD, visit_time.suggest, "V003", tools.today() + timedelta(days=9), "02:00 PM", "")
    does(ZAINAB, drawings.ask, "", "Please send me the drawing.")
    yes("(a time is suggested, and a drawing is asked for)", suggested["ok"] and any(w["kind"] == "suggested time" for w in waiting.items()), suggested)
    blocked_now()
    tried = {"a drawing": does(ZAINAB, drawings.ask, "", "Please send me the drawing."),
             "a site visit": does(ZAINAB, tools.site_visit_request, "Ar. Fahad", "2026-12-10", "11:00 AM", 2, "Roof steel check"),
             "the suggested time": does(ZAINAB, visit_time.accept, "Ar. Fahad"),
             "a hire request": does(check_setup.as_homeowner("Usman Tariq"), tools.hiring_send_request, "Ar. Fahad", "A shop front", "Peshawar")}
    yes("the homeowner reads that the account is closed, and nothing is saved", all(not r["ok"] and A_CLOSED in r["error"] for r in tried.values()), tried)
    kinds = [w["kind"] for w in waiting.items() if w["architect_id"] == FAHAD.id]
    reminder = does(ADMIN, reminders.remind, {"logins": check_setup.slots(ADMIN)}, "drawing request", drawings.requests()[-1]["request_id"])
    yes("what waits for the closed account is not late and gets no reminder; what waits for the homeowner stays", kinds and set(kinds) <= set(waiting.FOR_HOMEOWNERS)
        and "not waiting any more" in reminder["error"], (kinds, reminder))
    does(ADMIN, conduct.unblock, "architect", FAHAD.id)
    yes("opened again, everything goes on", does(ZAINAB, visit_time.accept, "Ar. Fahad")["ok"])

with group("5. Nothing goes to a homeowner whose account is closed"):
    H_CLOSED = "The account of Zainab Iqbal is closed at the moment"
    does(ADMIN, conduct.act, "homeowner", ZAINAB.id, "block", "A made-up reason.")
    checked_pdf = __import__("portfolio_check").prepare((HERE / "demo_drawings" / "ground_floor_v1.pdf").read_bytes())
    tried = {"yes to a visit": does(FAHAD, architect.answer_visit, "Ar. Fahad", "V003", "approve"),
             "another time": does(FAHAD, visit_time.suggest, "V003", tools.today() + timedelta(days=9), "02:00 PM", ""),
             "a drawing": does(FAHAD, drawings.send, "P002", checked_pdf, "Ground floor plan")}
    yes("the architect reads that the account is closed, and nothing is saved", all(not r["ok"] and H_CLOSED in r["error"] for r in tried.values()), tried)
    no = does(FAHAD, architect.answer_visit, "Ar. Fahad", "V003", "reject", "The account is closed.")
    yes("a no still works, so nothing stays on the list for ever", no["ok"], no)

with group("6. A blocked homeowner"):
    before = opens(ZAINAB)
    code = slack_link.new_code(accounts.Identity("homeowner", ZAINAB.id, ZAINAB.name))
    slack_link.use_code("U1", code, "Workspace", "D1", "english")
    linked = slack_link.person("U1", only_look=True)[0]
    does(FAHAD, conduct.report, ZAINAB.id, conduct.KINDS[1], "She did not open the gate on two visits.")
    done = does(ADMIN, conduct.answer, "B001", "block", "Please talk to us before you go on.", THANKS)
    yes("an architect can report too, and the block closes the login and the open page", done["ok"] and not opens(ZAINAB).ok and not accounts.mark_fits(ZAINAB, before.mark), done)
    yes("the Slack line of the account ends", linked is not None and linked.id == ZAINAB.id and slack_link.person("U1", only_look=True) == (None, "ended"), linked)
    yes("the architect who works with her reads that the account is closed", len(news(FAHAD, "homeowner_blocked")) == 1
        and len(news(FAHAD, "report_answered_architect")) == 1)
    yes("architects.csv is untouched", raw("architects.csv") == (HERE / "demo_data" / "architects.csv").read_text(encoding="utf-8-sig"))
    yes("the admin sees the blocked account with its reason", [(r["name"], r["reason"]) for r in accounts.blocked_accounts()] == [("Zainab Iqbal", "Please talk to us before you go on.")])
    does(ADMIN, conduct.unblock, "homeowner", ZAINAB.id)
    yes("opened again she logs in with the same password", opens(ZAINAB).ok)

with group("7. Without a report"):
    done = does(ADMIN, conduct.act, "homeowner", ALI.id, "warning", "Please stay polite in your requests.")
    yes("a warning the team gives by itself", done["ok"] and len(news(ALI, "warning_homeowner")) == 1 and conduct.warnings_of("homeowner", ALI.id) == 1, done)
    wrong = [does(ADMIN, conduct.act, "homeowner", "HO999", "warning", "Please stay polite."), does(ADMIN, conduct.act, "admin", "admin", "block", "Please stay polite."),
             does(ADMIN, conduct.act, "homeowner", ALI.id, "none", "Please stay polite."), does(ADMIN, conduct.act, "homeowner", ALI.id, "block", ""),
             does(ALI, conduct.act, "architect", FAHAD.id, "block", "I do not like him at all.")]
    yes("not for an unknown account, not for the admin, not without a reason, and not by somebody else", not any(w["ok"] for w in wrong) and not accounts.blocked_accounts(), wrong)

with group("8. An answer that cannot be saved leaves everything as it was"):
    bid = reported()
    files = ("architects.csv", conduct.FILE, accounts.BLOCKED, "notifications.csv")
    before = {name: raw(name) for name in files}
    real = {"rows": tools.write_rows, "accounts": accounts._write, "append": tools.append_row}
    results = {}
    for title, name in (("the report", "accounts"), ("architects.csv", "rows"), ("the block", "accounts2"), ("the first notice", "append"), ("the last notice", "append2")):
        count, at = [0], 2 if name.endswith("2") and name != "append2" else 1

        def broken(*args, _real=real[name.rstrip("2")], _name=name, **named):
            count[0] += 1
            if count[0] == (4 if _name == "append2" else at):
                raise PermissionError(13, "Permission denied", str(DATA / "notifications.csv"))
            return _real(*args, **named)
        kind = name.rstrip("2")
        if kind == "rows":
            tools.write_rows = broken
        elif kind == "accounts":
            accounts._write = broken
        else:
            tools.append_row = broken
        try:
            results[title] = (does(ADMIN, conduct.answer, bid, "block", "Made-up reason, only for this check.", THANKS), {n: raw(n) for n in files} == before)
        finally:
            tools.write_rows, accounts._write, tools.append_row = real["rows"], real["accounts"], real["append"]
    yes("five places can break: each time a plain sentence, and every file is as before", all(not r["ok"] and "open in another program" in r["error"] and same for r, same in results.values()), results)
    yes("afterwards the same answer works", does(ADMIN, conduct.answer, bid, "block", "Made-up reason, only for this check.", THANKS)["ok"])

with group("9. Six answers at the same moment, and the reset"):
    bid, results = reported(), []
    threads = [threading.Thread(target=lambda: results.append(does(ADMIN, conduct.answer, bid, "block", "Made-up reason, only for this check.", THANKS))) for _ in range(6)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    yes("one answer counts, one block, one notice", sum(r["ok"] for r in results) == 1 and len(accounts.blocked_accounts()) == 1 and len(news(ZAINAB, "architect_blocked")) == 1, results)
    mark = tools.demo_fingerprint()
    does(ADMIN, conduct.unblock, "architect", FAHAD.id)
    yes("a report or a block is a change of the demo", tools.demo_fingerprint() != mark)
    blocked_now()
    done = " ".join(tools.reset_demo_data(move_to_today=False))
    yes("a reset removes every report and opens every account", "reported problem" in done and not (DATA / conduct.FILE).exists() and not accounts.blocked_accounts() and opens(FAHAD).ok
        and "Ar. Fahad" in json.dumps(tools.find_architects_search()), done)


# ---------- the assistant ----------
def said(text):
    return types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(role="model", parts=[types.Part(text=text)]))])


def searched(question):
    return types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(role="model", parts=[types.Part(
        function_call=types.FunctionCall(name="rules_and_fees", args={"question": question}), thought_signature=b"s")]))])


class Scripted:
    def __init__(self, *answers):
        self.queue, self.models = list(answers), self

    def generate_content(self, model, contents, config):
        return self.queue.pop(0)


with group("10. The assistant: how to report, from the rulebook"):
    for asked, english, made_up in (("The architect was very rude to me", "How do I report an architect?", "I will tell him to be polite."),
                                    ("Architect ne badtameezi ki, shikayat karni hai", "How do I report an architect?", "Main ne aap ki shikayat bhej di hai."),
                                    ("میں آرکیٹیکٹ کی شکایت کرنا چاہتی ہوں", "How do I report an architect?", "میں نے شکایت بھیج دی ہے۔"),
                                    ("I want to report a problem", "How do I report a problem?", "I have reported it.")):
        lang, events = agent.language_of(asked), []
        final = {"english": "Press Report a problem, under Account in the menu on the left.", "roman_urdu": "Baayein menu mein Account ke neeche Report a problem dabayein.",
                 "urdu_script": "بائیں مینو میں Account کے نیچے Report a problem دبائیں۔"}[lang]
        with accounts.acting(ZAINAB):
            reply = agent.chat_turn(Scripted(said(made_up), searched(english), said(final)), [], asked, events=events, confirm_writes=True, show_tools=False)
        read = [s["id"] for e in events for s in e["result"].get("sections", [])]
        yes(f"{asked[:50]}: the reply comes from the section on conduct", "conduct" in read and made_up not in reply and "Report a problem" in reply, (read, reply))
    for asked in ("Show me the site visit report of my architect", "Meri gali mein ghar banana hai", "Is the report ready?", "Which architect did the hospital project?"):
        yes(f"keeps: {asked}", not any(all(part.search(asked) for part in kind) for kind in agent.ABOUT_US), asked)
    book = rag.Rulebook(rag.KNOWLEDGE_DIR)
    text = {s.id: " ".join(s.text.split()) for s in book.sections}
    yes("the rulebook names the button as it stands on the page, and says that the assistant sends nothing itself", "Report a problem, under Account" in text["conduct"]
        and "cannot send a report itself" in text["conduct"], text["conduct"])
    yes("and the way to a person of the team", "Report a problem" in text["contact-team"], text["contact-team"])


# ---------- the pages ----------
def app(logins: dict | None = None, screen: str = "", **state) -> AppTest:
    at = AppTest.from_file(str(HERE / "app.py"), default_timeout=300)
    if logins:
        at.session_state["logins"] = logins
    if screen:
        at.session_state["mode"] = screen
    for key, value in state.items():
        at.session_state[key] = value
    return at.run()


def texts(at) -> str:
    found = "\n".join(str(e.value) for kind in ("title", "markdown", "caption", "error", "warning", "success", "info") for e in at.get(kind))
    return found.replace("\\", "").replace("\u2060", "")


with group("11. The window of the person"):
    at = app(check_setup.slots(ZAINAB))
    at.button(key="report_problem_homeowner").click().run()
    yes("it asks about whom, what and what happened, and nothing is chosen beforehand", at.selectbox(key="conduct_about").value is None and at.selectbox(key="conduct_kind").value is None
        and at.selectbox(key="conduct_about").options == ["Ar. Fahad", "The app, or something else"] and not at.exception, at.selectbox(key="conduct_about").options)
    yes("the Account menu has closed before the window opened", at.session_state["account_menus"] == 1 and conduct_ui.OPENS not in at.session_state)
    # A press in a window runs only the window again; this test tool always runs the whole page, so the window is opened with it
    at.session_state[conduct_ui.OPENS] = True
    at.button(key="conduct_send").click().run()
    yes("an empty one is not sent", not conduct.waiting() and any("choose who it is about" in e.value for e in at.error), [e.value for e in at.error])
    at.session_state[conduct_ui.OPENS] = True
    at.selectbox(key="conduct_about").set_value(FAHAD.id)
    at.selectbox(key="conduct_kind").set_value(RUDE)
    at.text_area(key="conduct_text").input(WHAT)
    at.button(key="conduct_send").click().run()
    yes("a complete one is sent, and the page says thank you", [r["from_id"] for r in conduct.waiting()] == [ZAINAB.id] and ["The Build Smart team reads it" in t.value for t in at.toast] == [True] and not at.exception, [t.value for t in at.toast])
    urdu = app(check_setup.slots(ZAINAB))
    urdu.segmented_control(key="page_language_side").set_value("urdu_script").run()
    urdu.button(key="report_problem_homeowner").click().run()
    yes("in Urdu the button and the whole window are in Urdu", urdu.button(key="report_problem_homeowner").label == "مسئلہ بتائیں" and urdu.selectbox(key="conduct_about").label.strip("\u2067\u2069") == "یہ کس کے بارے میں ہے؟"
        and "بدتمیزی یا برا برتاؤ" in " ".join(urdu.selectbox(key="conduct_kind").options) and not urdu.exception, urdu.selectbox(key="conduct_kind").options)
    side = app(check_setup.slots(FAHAD), SIDE)
    side.button(key="report_problem_architect").click().run()
    yes("the architect has the same window, about homeowners", "Zainab Iqbal" in side.selectbox(key="conduct_about").options and not side.exception, side.selectbox(key="conduct_about").options)
    class Ended(Exception):
        """The page starts again."""

    class Drawn(Exception):
        """The window goes on and draws its form."""

    def stops(why):
        def stop(*args, **named):
            raise why
        return stop
    real_st, seen = conduct_ui.st, []
    for minutes in (1, 31):
        state = {"logins": {"homeowner": check_setup.slot(ZAINAB, last_use=datetime.now().timestamp() - minutes * 60)}}
        conduct_ui.st = SimpleNamespace(session_state=state, dialog=lambda *a, **k: lambda body: body, rerun=stops(Ended), container=stops(Drawn))
        try:
            conduct_ui._window(ZAINAB, "english")
        except (Ended, Drawn) as what:
            seen.append((type(what).__name__, state.get("window_open")))
        finally:
            conduct_ui.st = real_st
    yes("a window that is still open after the login has ended draws nothing and starts the page again (tried in a real browser too)",
        seen == [("Drawn", True), ("Ended", True)], seen)

with group("12. The admin's tab"):
    bid = reported()
    panel = app(check_setup.slots(ADMIN), PANEL)
    page = texts(panel)
    yes("the report stands there with the words of the person and the records", "Reports that wait for your answer (1)" in page and WHAT in page and "1 project (last: P002, active)" in page
        and not panel.exception, page[-500:])
    panel.button(key=f"conduct_block_{bid}").click().run()
    yes("Block asks for both texts and once more, and nothing is saved yet", panel.text_area(key=f"conduct_person_block_{bid}").value and panel.text_area(key=f"conduct_reporter_block_{bid}").value
        and any(b.key == f"conduct_yes_{bid}" for b in panel.button) and not accounts.blocked_accounts())
    panel.button(key=f"conduct_no_{bid}").click().run()
    panel.button(key=f"conduct_block_{bid}").click().run()
    panel.text_area(key=f"conduct_person_block_{bid}").set_value("See [our rules](http://x.invalid) about **shouting**.")
    panel.button(key=f"conduct_yes_{bid}").click().run()
    yes("after the yes the account is blocked, and the panel lists it with a button to open it again", "The account of Ar. Fahad is blocked." in texts(panel)
        and any(b.key == f"conduct_open_architect_{FAHAD.id}" for b in panel.button) and "Reports that wait for your answer (0)" in texts(panel) and not panel.exception, texts(panel)[-400:])
    door = app(screen=SIDE)
    door.text_input(key="login_who_architect").input("fahad")
    door.text_input(key="login_pw_architect").input(check_setup.test_password(FAHAD.id))
    next(b for b in door.button if b.label == "Log in").click().run()
    shown = " ".join(e.value for e in door.error)
    yes("the person reads why at the login, as plain text and never as a link", accounts.CLOSED in shown and "Reason" in shown and "](http" not in shown and not door.exception, shown)
    panel.button(key=f"conduct_open_architect_{FAHAD.id}").click().run()
    yes("one press opens it again", "is open again" in texts(panel) and not accounts.blocked_accounts() and opens(FAHAD).ok)
    form = lambda: next(b for b in panel.button if b.label == "Do it")  # noqa: E731
    panel.selectbox(key="conduct_who").set_value(next(o for o in panel.selectbox(key="conduct_who").options if o.startswith("Ali Khan")))
    panel.text_area(key="conduct_why").input("Please stay polite in your requests.")
    form().click().run()
    yes("without a report the box must be ticked first", any("tick the box" in e.value for e in panel.error) and not news(ALI, "warning_homeowner"), [e.value for e in panel.error])
    panel.checkbox(key="conduct_sure").check()
    form().click().run()
    yes("then the warning goes", len(news(ALI, "warning_homeowner")) == 1 and not panel.exception, texts(panel)[-300:])
    other = app(check_setup.slots(ZAINAB))
    yes("the homeowner reads the answer at the top of the chat", "answers the problem you reported" in texts(other), texts(other)[:600])

with group("13. Where a report comes from in the log"):
    real = activity._on_a_page
    kept = activity._where.set(None)   # a window runs without the start of app.py: nobody has said the screen
    try:
        activity._on_a_page = lambda: True
        for who, place in ((ZAINAB, "chat"), (FAHAD, "architect side"), (ADMIN, "admin panel"), (None, "terminal")):
            yes(f"a window of {who.role if who else 'nobody'} writes '{place}'", does(who, activity.where) == place, does(who, activity.where))
        with activity.place("slack"):
            yes("a place that was said wins", does(ZAINAB, activity.where) == "slack")
        does(ZAINAB, conduct.report, FAHAD.id, conduct.KINDS[1], "We waited two hours at the site and nobody came.")
        yes("the row of a report says chat", activity.rows()[-1]["where"] == "chat", activity.rows()[-1])
        activity._on_a_page = real
        yes("in a terminal it stays terminal", does(ZAINAB, activity.where) == "terminal")
    finally:
        activity._on_a_page = real
        activity._where.reset(kept)

print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
