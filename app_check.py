# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Build Smart AI Assistant: live check of the Streamlit screen (versions 4 and 5).

    uv run app_check.py

It opens app.py with Streamlit's own test tool (no browser), on a fresh copy of demo_data
and the demo date 2026-11-25, with the real Gemini, and does what a homeowner would do:

  1. Hamid asks, in Roman Urdu, about his site visit request with no reply yet: still waiting,
     nothing saved.
  2. Version 4: he presses 👎 under that real answer and gives a reason: it is saved as a
     lesson; the admin sees it in Health, Feedback.
  3. Version 5, the whole loop: Hamid asks for a roof slab site visit on 10 December in the
     chat and says yes; on the architect side Mujtaba Saeed approves it; the demo date moves to
     the day of the visit; Mujtaba sends the report (35% done, Roofing Work); back in the chat,
     Hamid asks for it and gets the answer with the report's download button. (In the live
     demo, also upload the two photos in demo_photos/. The test tool cannot upload files.)

Each step prints PASS or FAIL. If every Gemini model is busy, the check stops and says so
(that is Gemini's problem, not the agent's): run it again in a few minutes.
Your real data/ files never change, and neither does your learning/ folder: the check
works on a copy of it, so the test 👎 never becomes a real lesson. The results are also
saved to app_check_results.txt.
"""
import csv
import os
import secrets
import shutil
import sys
from pathlib import Path

import check_setup

HERE = Path(__file__).parent
WORK = check_setup.temp_folder()
shutil.copytree(HERE / "demo_data", WORK / "data")
os.environ["BUILD_SMART_DATA"] = str(WORK / "data")
os.environ["BUILD_SMART_TODAY"] = "2026-11-25"
# L5: the demo PDFs are made in the copy when a fresh clone has none
check_setup.copy_pdfs(WORK / "files", ignore=None)   # version 5: new PDFs go to a copy, never the real folders
os.environ["BUILD_SMART_FILES"] = str(WORK / "files")
os.environ["BUILD_SMART_PORTFOLIOS"] = str(WORK / "portfolios")   # uploads and originals of the copy only
if (HERE / "learning").exists():  # version 4: the lessons, in a copy
    shutil.copytree(HERE / "learning", WORK / "learning")
os.environ["BUILD_SMART_LEARNING"] = str(WORK / "learning")
# Version 7: emails stay in a temporary outbox, never sent, even if .env has an email account.
os.environ["BUILD_SMART_OUTBOX"] = str(WORK / "outbox")
os.environ["BUILD_SMART_EMAIL"] = "outbox"
os.environ["BUILD_SMART_LOGS"] = str(WORK / "logs")   # phase 8a guards: the guard log is a copy too
os.environ["APPROVAL_SECRET"] = "test-key-for-the-live-screen-check"
CHECK_PASSWORD = secrets.token_hex(8)   # phase 4: an admin password made when this check runs
check_setup.use_test_accounts(WORK / "data")   # phase 9b: made-up test passwords for the demo accounts, in the copy only
import accounts  # noqa: E402

os.environ["ADMIN_USERNAME"] = "admin"   # phase 9b: the admin login is a username and a bcrypt hash (4 rounds in a check)
os.environ["ADMIN_PASSWORD_HASH"] = accounts.hash_password(CHECK_PASSWORD)

from dotenv import load_dotenv  # noqa: E402

load_dotenv(HERE / ".env")
from streamlit.testing.v1 import AppTest  # noqa: E402

import guards  # noqa: E402
from language import same_language  # noqa: E402

YES_LABELS = ("Haan, kar dein", "Yes, go ahead", "جی ہاں، کر دیں")
BUSY_WORDS = ("503", "429", "UNAVAILABLE", "RESOURCE_EXHAUSTED", "busy", "daily limit")
OUT = []
counts = {"passed": 0, "failed": 0}


class GeminiBusy(Exception):
    """Every Gemini model was busy: stop the check, it is not the agent's fault."""


def out(text=""):
    print(text)
    OUT.append(text)


def check(title, good, info=""):
    counts["passed" if good else "failed"] += 1
    out(("PASS " if good else "FAIL ") + title + ("" if good else f"\n     got: {str(info)[:400]}"))


def open_screen(at, mode):
    """Phase 9b: switch screens; a screen without a login asks for it (the real form): the admin's, or Mujtaba Saeed's."""
    at.sidebar.radio(key="mode").set_value(mode).run()
    if any(t.key == "login_pw_admin" for t in at.text_input):
        check_setup.log_in(at, "admin", admin_password=CHECK_PASSWORD)
    if any(t.key == "login_pw_architect" for t in at.text_input):
        check_setup.log_in(at, "architect", "Mujtaba Saeed")


def visits():
    return list(csv.DictReader(open(WORK / "data" / "site_visits.csv", encoding="utf-8")))


def answer(at, step):
    """The last answer on the screen. Stops the check if Gemini was busy."""
    message = at.session_state["messages"][-1]
    error = next((n for n in message.get("notes", []) if n.startswith("Error for the developer")), "")
    if error and any(word in error for word in BUSY_WORDS):
        raise GeminiBusy(f"step {step}: {error}")
    check(f"{step}. The screen answered without an error", not error and not at.exception,
          error or at.exception)
    return message


def run_checks(test_client=None):
    """The three steps. test_client is only for an offline test with a pretend Gemini."""
    at = AppTest.from_file(str(HERE / "app.py"), default_timeout=300)
    if test_client is not None:
        at.session_state["test_client"] = test_client
    at.run()
    check_setup.log_in(at, "homeowner", "Hamid Raza")   # phase 9b: Hamid logs in; nobody types a name to the agent

    # 1. Hamid's request has no reply yet (typed, Roman Urdu)
    before = len(visits())
    at.chat_input[0].set_value("Meri site visit request ka kya bana?").run()
    message = answer(at, 1)
    prompt = at.session_state["messages"][-2]["text"]
    text, tools_used = message["text"], [e["name"] for e in message["events"]]
    check("1. The request is read from the records, and no backup architect is offered",
          "site_visit_list" in tools_used and "backup" not in text.lower()
          and not guards.false_action_claim(text, message["events"]), text)
    check("1. The reply is in Roman Urdu, like the message", same_language(prompt, text), text)
    check("1. 'What I did' lists the tools (UX rule 3)", bool(message["events"]), tools_used)
    check("1. Nothing is saved", len(visits()) == before, len(visits()) - before)

    # 2. Version 4: 👎 under a real answer
    import learning
    number = len(at.session_state["messages"]) - 1
    keys = {b.key for b in at.button if b.key}
    check("2. 👍 and 👎 are under the real answer", {f"up{number}", f"down{number}"} <= keys, sorted(keys))
    if f"down{number}" in keys:
        at.button(key=f"down{number}").click().run()
        at.text_input(key=f"why{number}").set_value("Test from app_check: please say the date too")
        at.button(key=f"send{number}").click().run()
        saved = learning.read("feedback.csv")
        lesson = [r for r in learning.lessons() if r["source"] == "homeowner"]
        check("2. The 👎 and its reason are saved, and become a lesson (in the copy)",
              saved and saved[-1]["rating"] == "down" and "app_check" in saved[-1]["comment"]
              and lesson and lesson[-1]["message"] == at.session_state["messages"][-2]["text"],
              saved[-1:] if saved else saved)
    open_screen(at, "🛠️ Admin panel")
    check("2. The admin sees it as an open problem (Health, Feedback)",
          any("What went wrong" in d.value.columns and any("app_check" in str(cell) for cell in d.value["What went wrong"]) for d in at.dataframe),
          [list(d.value.columns) for d in at.dataframe])
    open_screen(at, "🏠 Homeowner chat")

    # 3. Version 5: the whole loop, homeowner chat and architect side
    next(b for b in at.sidebar.button if b.label == "New chat").click().run()
    before = len(visits())
    at.chat_input[0].set_value("Request a site visit with Mujtaba Saeed on 10 December "
                               "at 11 AM for 2 hours to check the roof slab steel and the concrete pour.").run()
    answer(at, 3)
    yes = next((b for b in at.button if b.label in YES_LABELS), None)
    if yes is None:
        check("3. The screen asks before sending the visit request (an OK card)", False,
              at.session_state["messages"][-1]["text"])
        return
    yes.click().run()
    answer(at, 3)
    rows = visits()
    new = rows[-1] if len(rows) == before + 1 else {}
    check("3. Hamid's visit request is saved, pending, after his Yes",
          new.get("status") == "pending" and new.get("date") == "2026-12-10", new)
    if not new:
        return
    open_screen(at, "📐 Architect side (demo)")
    at.button(key=f"v_ok_{new['visit_id']}").click().run()
    status = next(v for v in visits() if v["visit_id"] == new["visit_id"])["status"]
    check("3. On the architect side, Mujtaba Saeed approves it (no AI)", status == "approved", status)
    from datetime import date
    open_screen(at, "🛠️ Admin panel")   # phase 4: the demo date is in the admin panel's Demo tools
    at.date_input(key="demo_date_2026-11-25").set_value(date(2026, 12, 10)).run()
    open_screen(at, "📐 Architect side (demo)")
    vid = new["visit_id"]
    at.button(key=f"report_create_{vid}").click().run()   # 30 December 2026: the form opens on the card of the visit
    at.number_input(key=f"r_pct_{vid}").set_value(35)
    at.selectbox(key=f"r_phase_{vid}").set_value("Roofing Work")
    at.text_area(key=f"r_notes_{vid}").input("Roof slab steel and electrical conduits match the approved "
                                            "drawing. Slab level checked with a water level during the concrete "
                                            "pour. A slight upward camber was kept in the middle span so the "
                                            "slab does not sag when the supports are removed.")
    at.button(key=f"FormSubmitter:report_{vid}-Check the report").click().run()
    import report_drafts   # the press on Send in the window: a window belongs only to the run that opened it, and AppTest runs the whole page
    import visit_report_ui
    with accounts.acting(check_setup.as_architect("Mujtaba Saeed")):
        at.session_state[visit_report_ui.SEND] = report_drafts.of(vid)
    at.run()
    reports = list(csv.DictReader(open(WORK / "data" / "site_visit_reports.csv", encoding="utf-8")))
    check("3. On the day of the visit, he sends the report in the app's format (35% done)",
          reports[-1]["visit_id"] == vid and (WORK / "files" / reports[-1]["pdf_file"]).exists(), reports[-1])
    at.sidebar.radio(key="mode").set_value("🏠 Homeowner chat").run()
    at.chat_input[0].set_value("How much of the work is done? Show me the report of that visit.").run()
    message = answer(at, 3)
    labels = [b.label for b in at.get("download_button")]
    check("3. Back in the chat, the agent reads the new report: 35% done",
          "site_visit_list" in [e["name"] for e in message["events"]] and "35" in message["text"],
          message["text"])
    check("3. The answer has the report's download button",
          any("2026-12-10" in label for label in labels), labels)


def main():
    # Review fix B7: BUILD_SMART_EXIT_TEST=fail or pass runs one pretend check (no Gemini) and
    # stops, so test_rules.py can test the exit code. Never set it otherwise.
    exit_test = os.environ.get("BUILD_SMART_EXIT_TEST", "")
    if exit_test == "isolation":
        check_setup.pretend_writes()   # phase 5, test_rules.py only: where this script's files go (no Gemini)
    if not exit_test and not os.environ.get("GEMINI_API_KEY"):
        shutil.rmtree(WORK, ignore_errors=True)
        sys.exit("GEMINI_API_KEY is missing. Put it in the .env file.")
    out("Build Smart AI Assistant: live screen check for versions 4 and 5 (demo date 2026-11-25)")
    stopped = False
    try:
        if exit_test:
            check("Exit code test (review fix B7)", exit_test == "pass")
        else:
            run_checks()
    except GeminiBusy as busy:
        stopped = True
        if "daily limit" in str(busy):
            out(f"\nSTOPPED: Gemini's free daily limit is used up ({busy}).")
            out("That is Gemini's limit, not the agent's fault. Run uv run app_check.py again tomorrow.")
        else:
            out(f"\nSTOPPED: every Gemini model was busy ({busy}).")
            out("That is Gemini's problem, not the agent's. Run uv run app_check.py again in a few minutes.")
    finally:
        os.environ["BUILD_SMART_TODAY"] = "2026-11-25"
        if not exit_test:
            check_setup.keep_call_log(HERE / "app_check_calls.csv")   # phase 9c: next to the results
        shutil.rmtree(WORK, ignore_errors=True)
    out(f"\n{counts['passed']} passed, {counts['failed']} failed")
    if not exit_test:
        (HERE / "app_check_results.txt").write_text("\n".join(OUT) + "\n", encoding="utf-8")
        print("Saved to app_check_results.txt")
    # Review fix B7: 1 when a check failed or Gemini stopped the run before every check ran.
    sys.exit(1 if counts["failed"] or stopped or not counts["passed"] else 0)


if __name__ == "__main__":
    import console
    console.utf8_output()   # phase 5: emoji and Urdu also through a pipe on Windows
    main()
