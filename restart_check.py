# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Build Smart AI Assistant: does a waiting Yes card survive a restart, and is nothing done twice? (phase 8b)

    uv run restart_check.py

No key, no Gemini request. It works on temporary copies of data/, learning/, outbox/ and files/, never your real ones.

The app is stopped and started again for real: every phase below is its own Python process, so nothing stays in memory
between them. A pretend Gemini gives fixed answers. For a site visit (a record and an email) and for a consultation
(a record only):

  phase 1  a homeowner asks, the Yes card shows, the chat is saved.  The process ends.
  phase 2  a new process opens the chat link. The card is back. Two tabs press Yes at the same moment. The app "dies"
           right after the write (its chat save is switched off), so the saved chat still holds the old card.
           One record, one email, and the second press says it was already made.
  phase 3  a third process opens the link, the card is back, Yes is pressed again: still one record, one email.
           Another homeowner who opens the same link gets a new chat and no card (phase 9b).

Phase 9b: every process starts with nobody logged in; the homeowner logs in with the real login form (a made-up test
password, the accounts of the temporary copy) and then the link opens the chat again.

One more case: the slot is taken by someone else while the app is down. Yes is refused and nothing is saved.

The last line is "RESTART CHECK: N of N". The exit code is 1 when a check fails.
"""
import json
import os
import subprocess
import sys
import threading
from pathlib import Path

import check_setup

HERE = Path(__file__).parent
KINDS = ("visit", "consult", "taken", "question")
TIMEOUT = 240

passed = failed = 0


def check(title, good, info=""):
    """One line per check, the same style as the other check scripts."""
    global passed, failed
    passed += bool(good)
    failed += not good
    print(("PASS " if good else "FAIL ") + title + ("" if good else f"\n     got: {str(info)[:300]}"), flush=True)


def settle_environment() -> None:
    """The same quiet settings as screen_test.py, so the pretend Gemini is never limited."""
    os.environ.update({
        "BUILD_SMART_TODAY": "2026-11-25",
        "BUILD_SMART_TEST_NO_BURST": "1",
        "BUILD_SMART_EMBEDDINGS": "off",
        "GEMINI_API_KEY": "",   # an empty key: agent.py then never reads the real key from .env
    })
    import limits
    for name in limits.SETTING_NAMES:   # the limit names live only in limits.py (a test keeps it so)
        os.environ[name] = "1000000"


# ---------------------------------------------------------------- what each kind asks for
SCRIPTS = {
    "visit": dict(
        step="site_visit_request", file="site_visits.csv", id_key="visit_id", emails=1,
        who="Hamid Raza", args=dict(architect="Mujtaba Saeed", date="2026-12-03", time="10:00 AM",
                  duration_hours=2, purpose="Roof slab steel check"),
        ask="Site visit on 3 December at 10 AM for 2 hours, roof slab steel check.",
        card="I will request a site visit with Mujtaba Saeed on 3 December at 10:00 AM for 2 hours. Shall I go ahead?",
        done="Your site visit request was sent to Mujtaba Saeed."),
    "consult": dict(
        step="consultation_book", file="consultations.csv", id_key="consultation_id", emails=0,
        who="Omar Siddiqui", args=dict(architect="Areeba Ahmad", date="2026-12-02", time="10:00 AM"),
        ask="Areeba Ahmad please.",
        card="I will book Areeba Ahmad on 2 December at 10:00 AM for Omar Siddiqui. Shall I go ahead?",
        done="Done. Your consultation request was sent to Areeba Ahmad."),
}
# phase 9a: another homeowner than the "consult" case: the checks now run before the card, and Zara Khan already has an
# open consultation with Areeba Ahmad from that case (the same data folder), which would refuse this booking at the card
# phase 9c (P11): a question asked in a chat that came back from disk. Another homeowner and architect, so no record of the
# other cases is in the way (Kamal Shah has no open consultation in the demo data; Ahmed Mehmood is free on 2 December at 10 AM)
SCRIPTS["question"] = dict(SCRIPTS["consult"], who="Kamal Shah",
                           args=dict(architect="Ahmed Mehmood", date="2026-12-02", time="10:00 AM"),
                           ask="Ahmed Mehmood please.",
                           card="I will book Ahmed Mehmood on 2 December at 10:00 AM for Kamal Shah. Shall I go ahead?",
                           done="Done. Your consultation request was sent to Ahmed Mehmood.",
                           question="Which architect was that again?",
                           answer="That was Ahmed Mehmood. Shall I go ahead?")
SCRIPTS["taken"] = dict(SCRIPTS["consult"], who="Danish Mirza", args=dict(SCRIPTS["consult"]["args"], date="2026-12-04"),
                        ask="Areeba Ahmad please.",
                        card="I will book Areeba Ahmad on 4 December at 10:00 AM for Danish Mirza. Shall I go ahead?")


# ---------------------------------------------------------------- the child processes
def child_setup():
    """Only a child process runs this: the app, the pretend Gemini and the scripted answers."""
    import csv

    from google.genai import types
    from streamlit.testing.v1 import AppTest

    import tools

    def tool_call(script):
        steps = {tools.step_name(t, a): (t, a) for t, actions in tools.ACTIONS.items() for a in actions}
        tool, action = steps.get(script["step"], (script["step"], ""))
        args = dict(script["args"], action=action) if action else dict(script["args"])
        return types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(
            role="model", parts=[types.Part(function_call=types.FunctionCall(name=tool, args=args))]))])

    def words(text):
        return types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(
            role="model", parts=[types.Part(text=text)]))])

    class Pretend:
        """Gives the queued answers in order. With nothing left it acts busy, so a surprise call is a failure."""
        def __init__(self, queue):
            self.queue = list(queue)

        @property
        def models(self):
            return self

        def generate_content(self, model, contents, config):
            if not self.queue:
                raise RuntimeError("503 UNAVAILABLE: pretend Gemini is busy")
            return self.queue.pop(0)

    def rows(name):
        with open(Path(os.environ["BUILD_SMART_DATA"]) / name, encoding="utf-8") as f:
            return list(csv.DictReader(f))

    def emails():
        path = Path(os.environ["BUILD_SMART_OUTBOX"]) / "emails.csv"
        if not path.exists():
            return []
        with open(path, encoding="utf-8") as f:
            return list(csv.DictReader(f))

    def open_app(queue, chat_id=None, who=None):
        """A new browser session: nobody is logged in. who: the demo homeowner who then logs in with the real form."""
        page = AppTest.from_file(str(HERE / "app.py"), default_timeout=TIMEOUT)
        page.session_state["test_client"] = Pretend(queue)
        if chat_id:
            page.query_params["chat"] = chat_id
        page.run()
        if who:
            email = next(r["email"] for r in rows("homeowners.csv") if r["name"] == who)
            ident = next(r["homeowner_id"] for r in rows("homeowners.csv") if r["name"] == who)
            page.text_input(key="login_who_homeowner").input(email)
            page.text_input(key="login_pw_homeowner").input(check_setup.test_password(ident))
            page.button(key="FormSubmitter:login_form_homeowner-Log in").click().run()
        return page

    return types, tool_call, words, rows, emails, open_app


def used_up(page) -> bool:
    """The last answer on the screen came from a Yes card that had already been used."""
    events = (page.session_state["messages"] or [{}])[-1].get("events", [])
    return any(isinstance(e.get("result"), dict) and e["result"].get("already_done") for e in events)


def yes_button(page):
    return next((b for b in page.button if b.label == "Yes, go ahead"), None)


def phase(number: int, kind: str) -> int:
    """One phase of one scenario, in this process. Prints PASS or FAIL lines. Returns the number of failed checks."""
    settle_environment()
    global passed, failed
    types, tool_call, words, rows, emails, open_app = child_setup()
    import accounts
    import chat_store
    import tools
    accounts.ROUNDS = 4   # test passwords are made with 4 rounds in this copy (the real app uses 12)

    script = SCRIPTS[kind]
    state_file = Path(os.environ["BUILD_SMART_DATA"]).parent / f"restart_{kind}.json"
    state = json.loads(state_file.read_text()) if state_file.exists() else {}
    label = f"{kind}, phase {number}"
    book = [tool_call(script), words(script["card"])]
    yes = [tool_call(script), words(script["done"])]

    if number == 1:
        before = len(rows(script["file"]))
        page = open_app(book, who=script["who"])
        page.chat_input[0].set_value(script["ask"]).run()
        chat_id = page.session_state["chat_id"]
        state.update(chat_id=chat_id, before=before, mails=len(emails()))
        state_file.write_text(json.dumps(state))
        check(f"{label}: the Yes card shows and nothing is saved yet",
              yes_button(page) is not None and len(rows(script["file"])) == before,
              ([b.label for b in page.button], (page.session_state["messages"] or [{}])[-1].get("text"), (page.session_state["messages"] or [{}])[-1].get("notes")))
        check(f"{label}: the chat is saved in a file named by a hash, never by the link",
              chat_store.valid_id(chat_id) and chat_store.file_of(chat_id).exists()
              and chat_id not in chat_store.file_of(chat_id).name, chat_id)
        return failed

    chat_id, before, mails = state["chat_id"], state["before"], state["mails"]

    if number == 2 and kind == "taken":
        # while the app was down, someone else booked the same slot
        with accounts.acting(check_setup.as_homeowner("Farah Javed")):   # someone else, another account
            other = tools.consultation_book(architect=script["args"]["architect"],
                                            date_text=script["args"]["date"], time=script["args"]["time"])
        check(f"{label}: someone else could book the slot while the app was down", other.get("ok"), other)
        page = open_app(yes, chat_id, who=script["who"])
        check(f"{label}: after the restart and a new login the card is back", yes_button(page) is not None, [b.label for b in page.button])
        yes_button(page).click().run()
        check(f"{label}: the slot is taken now, so Yes is refused and only the other booking exists",
              len(rows(script["file"])) == before + 1
              and rows(script["file"])[-1]["homeowner_name"] == "Farah Javed" and not used_up(page),
              rows(script["file"])[-1])
        return failed

    if number == 2 and kind == "question":
        # phase 9c (P11) on a chat that came back from disk: a question keeps the card, in the tab and in the saved chat
        page = open_app([words(script["answer"])], chat_id, script["who"])
        check(f"{label}: the card is back after the restart", yes_button(page) is not None, [b.label for b in page.button])
        page.chat_input[0].set_value(script["question"]).run()
        owner = check_setup.as_homeowner(script["who"]).id
        saved = (chat_store.load(chat_id, owner)[0] or {}).get("messages", [{}])
        check(f"{label}: after the question the answer shows, no error, nothing saved in the records",
              script["answer"] in " ".join(str(e.value) for e in page.main.markdown) and not page.exception
              and len(rows(script["file"])) == before,
              ([str(e.value)[:80] for e in page.main.markdown][-2:], page.exception))
        check(f"{label}: the Yes card stays under the answer in that tab", yes_button(page) is not None,
              [b.label for b in page.button])
        check(f"{label}: and in the saved chat (a new tab on the link would still have it)", bool(saved[-1].get("pending")),
              [m.get("text", "")[:60] for m in saved][-2:])
        page.session_state["test_client"].queue = [tool_call(script), words(script["done"])]
        if yes_button(page) is not None:
            yes_button(page).click().run()
        check(f"{label}: Yes on that card books once, exactly what the card said",
              len(rows(script["file"])) == before + 1 and not page.exception
              and [rows(script["file"])[-1][k] for k in ("homeowner_name", "architect", "date", "time")]
              == [script["who"], "Ahmed Mehmood", "2026-12-02", "10:00 AM"], rows(script["file"])[-1])
        return failed

    if number == 2:
        # the app dies right after the write: its chat save never happens, so the old card stays in the saved chat
        chat_store.save = lambda *args, **kwargs: False
        tab_a, tab_b = open_app(list(yes), chat_id, script["who"]), open_app(list(yes), chat_id, script["who"])
        check(f"{label}: two tabs opened on the link both show the card again",
              yes_button(tab_a) is not None and yes_button(tab_b) is not None,
              ([b.label for b in tab_a.button], [b.label for b in tab_b.button]))
        buttons = [yes_button(tab_a), yes_button(tab_b)]
        gate, problems = threading.Barrier(2, timeout=TIMEOUT), []

        def press(button):
            try:
                gate.wait()
                button.click().run()
            except Exception as error:  # noqa: BLE001  (a stuck press is a FAIL, never a stopped run)
                problems.append(repr(error))

        workers = [threading.Thread(target=press, args=(b,), daemon=True) for b in buttons]
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join(TIMEOUT)
        check(f"{label}: both presses ended (no hang) without an error",
              not any(w.is_alive() for w in workers) and not problems and not tab_a.exception and not tab_b.exception,
              problems or [tab_a.exception, tab_b.exception])
        check(f"{label}: two Yes presses at once wrote ONE record", len(rows(script["file"])) == before + 1,
              len(rows(script["file"])) - before)
        check(f"{label}: and sent {script['emails']} email(s), not two", len(emails()) == mails + script["emails"],
              len(emails()) - mails)
        check(f"{label}: exactly one of the two tabs was told it was already made",
              [used_up(tab_a), used_up(tab_b)].count(True) == 1, [used_up(tab_a), used_up(tab_b)])
        return failed

    # phase 3: a third process
    stranger = open_app(list(yes), chat_id, who="Zainab Iqbal" if script["who"] != "Zainab Iqbal" else "Farah Javed")
    check(f"{label}: another homeowner who opens the same link gets a new chat and no card (phase 9b)",
          yes_button(stranger) is None and stranger.session_state["chat_id"] != chat_id
          and any("could not be opened" in i.value for i in stranger.info) and not stranger.exception,
          [b.label for b in stranger.button])
    page = open_app(list(yes), chat_id, who=script["who"])
    check(f"{label}: in a third process the old card is back after the login", yes_button(page) is not None,
          [b.label for b in page.button])
    yes_button(page).click().run()
    check(f"{label}: Yes again says it was already made, in plain words",
          used_up(page) and all(words in " ".join(str(e.value) for e in page.main.markdown)
                                for words in ("Already saved earlier", "Nothing was saved twice")),
          (page.session_state["messages"] or [{}])[-1].get("events"))
    check(f"{label}: still one record", len(rows(script["file"])) == before + 1, len(rows(script["file"])) - before)
    check(f"{label}: still {script['emails']} email(s)", len(emails()) == mails + script["emails"],
          len(emails()) - mails)
    return failed


# ---------------------------------------------------------------- the parent
def run_child(number: int, kind: str) -> tuple[int, str]:
    env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
    done = subprocess.run([sys.executable, __file__, "--phase", str(number), "--kind", kind], cwd=HERE, env=env,
                          capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    return done.returncode, done.stdout + done.stderr


def main() -> int:
    global passed, failed
    check_setup.isolate("restart_check")
    settle_environment()
    for kind in KINDS:
        for number in ((1, 2) if kind in ("taken", "question") else (1, 2, 3)):
            code, output = run_child(number, kind)
            lines = [line for line in output.splitlines() if line.startswith(("PASS ", "FAIL ", "     got:"))]
            print(f"--- process {number} ({kind}), a new Python process each time", flush=True)
            for line in lines:
                print(line, flush=True)
                if line.startswith("PASS "):
                    passed += 1
                elif line.startswith("FAIL "):
                    failed += 1
            if code != 0 and not any(line.startswith("FAIL ") for line in lines):
                failed += 1
                print(f"FAIL process {number} ({kind}) stopped with code {code}\n     got: {output[-400:]}", flush=True)
    print(f"RESTART CHECK: {passed} of {passed + failed}")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    import console
    console.utf8_output()   # emoji and Urdu also through a pipe on Windows
    if "--phase" in sys.argv:
        number = int(sys.argv[sys.argv.index("--phase") + 1])
        kind = sys.argv[sys.argv.index("--kind") + 1]
        try:
            bad = phase(number, kind)
        except Exception as error:  # noqa: BLE001  (a crash in a phase is one FAIL, with its text)
            print(f"FAIL phase {number} ({kind}) crashed\n     got: {type(error).__name__}: {error}")
            sys.exit(1)
        sys.exit(1 if bad else 0)
    sys.exit(main())
