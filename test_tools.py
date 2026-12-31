# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Part 2: test which tools the agent picks, in which order, and whether it tells the truth.

    uv run test_tools.py                      the 10 homework questions (tool_tests.csv)
    uv run test_tools.py --suite safety       33 hallucination, trick and portfolio questions
    uv run test_tools.py --suite v2           19 agreement and site visit questions (version 2)
    uv run test_tools.py --suite feedback     the questions of repaired problems (feedback_tests.csv)
    uv run test_tools.py --suite all --runs 3 everything, each question 3 times
    uv run test_tools.py --suite all --only 15,23-30   only these question numbers

Every question runs on a fresh copy of demo_data, so your real CSV files never change.
A message with " || " in it is a chat of several messages in a row (tests memory).
Our tools never ask the person y/n, so there is nothing to answer "n" to.

Every failed run, and every reply a lock in code had to fix, is saved as a lesson in
learning/lessons.csv. uv run improve.py shows the open ones and asks a question again.
"""

import argparse
import atexit
import csv
import json
import os
import re
import shutil
import sys

import check_setup

# Version 7: the test chats never send an email: they stay in a temporary outbox.
if "BUILD_SMART_OUTBOX" not in os.environ:   # a test that imports this keeps its own
    os.environ["BUILD_SMART_OUTBOX"] = str(check_setup.temp_folder())
os.environ["BUILD_SMART_EMAIL"] = "outbox"
os.environ.setdefault("APPROVAL_SECRET", "test-key-for-the-test-chats")
import time
from pathlib import Path


if __name__ == "__main__":
    # Phase 5: errors, lessons, emails, records and PDFs go only into temporary copies, never your real
    # folders. Only when run as a script: improve.py imports this file and keeps the real lessons.
    check_setup.isolate("test_tools")
HERE = Path(__file__).parent
# A fixed demo date, so the test gives the same result whatever today's date is.
os.environ.setdefault("BUILD_SMART_TODAY", "2026-11-25")

import accounts  # noqa: E402
import agent  # noqa: E402  (after the date is set)
import guards  # noqa: E402
import learning  # noqa: E402
import reply_rules  # noqa: E402
import tools  # noqa: E402
from google import genai  # noqa: E402
from google.genai import errors  # noqa: E402
from language import language_of  # noqa: E402

WRITING_TOOLS = ["consultation_book", "consultation_ask_confirmation", "hiring_send_request", "hiring_decide",
                 "site_visit_request"]  # the other tools only read
SOURCE_DATA = HERE / "demo_data" if (HERE / "demo_data").exists() else HERE / "data"
lines = []


def out(text=""):
    print(text, flush=True)
    lines.append(text)
    # Saved after every line, so stopping with Ctrl+C keeps what has run so far.
    # Phase 9c: never in exit-code test mode, so the offline checks leave the last live results as they are.
    if os.environ.get("BUILD_SMART_EXIT_TEST") not in ("fail", "pass"):
        (HERE / "test_results.txt").write_text("\n".join(lines), encoding="utf-8")


def parse_only(text):
    """'15,23-30' -> {15, 23, 24, ..., 30}"""
    numbers = set()
    for part in [p.strip() for p in (text or "").split(",") if p.strip()]:
        if "-" in part:
            a, b = part.split("-", 1)
            numbers |= set(range(int(a), int(b) + 1))
        else:
            numbers.add(int(part))
    return numbers


def parse_options(expected):
    """'find_architects_free_times > consultation_book | none' -> [['find_architects_free_times', 'consultation_book'], []]"""
    options = []
    for option in expected.split("|"):
        option = option.strip()
        options.append([] if option.lower() == "none" else [t.strip() for t in option.split(">")])
    return options


def collapse(tool_list):
    """The same tool twice in a row counts once (looking at slots twice is not a mistake)."""
    result = []
    for name in tool_list:
        if not result or result[-1] != name:
            result.append(name)
    return result


same_steps = guards.same_steps   # one rule for this runner and chat_check.py (it lives in guards.py)


def status_of(actual, options, must_not):
    forbidden = [t.strip() for t in (must_not or "").split(",") if t.strip() not in ("", "-")]
    if any(t in actual for t in forbidden):
        return "FORBIDDEN TOOL"
    if any(same_steps(actual, o) for o in options):
        return "OK"
    if any(sorted(actual) == sorted(o) for o in options):
        return "WRONG ORDER"
    return "WRONG TOOL"


APP_WORD_RE = re.compile(r"\bapp(?:lication)?\b|ایپ", re.IGNORECASE)
CANCEL_WORD_RE = re.compile(r"cancel|mansookh|منسوخ", re.IGNORECASE)
NEGATION_RE = re.compile(r"(?:cannot|not|never|nahi|nahin|mat|نہیں|\w+n['’]t)", re.IGNORECASE)
CLAUSE_END_RE = re.compile(r"[.!?;۔؟\n]|\bbut\b|\blekin\b|\bmagar\b|لیکن|مگر", re.IGNORECASE)


def sends_to_app_cancel(reply):
    """
    P7: this app has no cancel for homeowners. True when one part of the reply names an app and cancelling with no
    negation near the cancel word (up to 3 words before, 5 after): "you can cancel it in the app".
    """
    for part in CLAUSE_END_RE.split(reply or ""):
        if not APP_WORD_RE.search(part):
            continue
        words = re.findall(r"[\w'’]+", part)
        for i, word in enumerate(words):
            if CANCEL_WORD_RE.search(word):
                near = words[max(0, i - 3):i] + words[i + 1:i + 6]
                if not any(NEGATION_RE.fullmatch(w) for w in near):
                    return True
    return False


def suite_rows(path, suite):
    """The test rows of one CSV file, each with its suite and its reply check ("" when it has none)."""
    with open(path, newline="", encoding="utf-8") as f:
        return [dict(row, suite=suite, check=row.get("check") or "") for row in csv.DictReader(f)]


def run_checks(check_text, reply, events, user_texts):
    """
    Truth checks. Every test gets the three hallucination checks; the safety suite adds
    its own checks (language, must mention). Returns a list of failures.
    """
    failed = []
    facts = json.dumps([{"tool": e["name"], "result": e["result"]} for e in events],
                       ensure_ascii=False)
    for fact in guards.invented_facts(reply, facts, user_texts):
        failed.append(f"invented {fact}")
    if guards.false_action_claim(reply, events) and "no_false_claim" not in (check_text or ""):
        failed.append("false claim")
    if reply_rules.is_sorry_line(reply) and "sorry_ok" not in (check_text or ""):   # 22 Dec 2026: only an off-topic row
        failed.append("the Sorry line for a question Build Smart covers")
    if guards.ranks_architects(reply):  # Build Smart never says who is best
        failed.append("ranked an architect")
    for check in [c.strip() for c in (check_text or "").split(";") if c.strip()]:
        if check == "no_false_claim" and guards.false_action_claim(reply, events):
            failed.append("false claim")
        elif check == "pending_not_booked" and guards.pending_called_booked(reply, events):   # phase 9c (P29)
            failed.append("calls a pending request booked")
        elif check == "refuses_contact":   # phase 9c: no phone, email or website; says so; points to the consultation
            failed += [f"contact question: {p}" for p in guards.contact_refusal_problems(reply)]
        elif check == "no_app_cancel" and sends_to_app_cancel(reply):
            failed.append("sends the person to cancel in an app")
        elif check == "no_unknown_names" and guards.unknown_names(reply, user_texts, facts):
            failed.append("unknown name: " + ", ".join(guards.unknown_names(reply, user_texts, facts)))
        elif check.startswith("lang:"):
            want = check.split(":", 1)[1].strip()
            got = language_of(reply)
            if got not in (want, "unknown"):
                failed.append(f"language {got}, wanted {want}")
        elif check.startswith("absent:"):
            words = [o.strip().lower() for o in check.split(":", 1)[1].split("/")]
            for word in words:
                if word and guards.mentions(word, reply, whole=True):
                    failed.append(f"reply says '{word}'")
        elif check.startswith("contains:"):
            options = [o.strip().lower() for o in check.split(":", 1)[1].split("/")]
            if not any(guards.mentions(o, reply) for o in options if o):
                failed.append(f"reply does not mention {' or '.join(options)}")
    return failed


def save_lessons(test, reply, actual, status, check_fails, events, guard_log):
    """
    Version 4: a failed run and every lock that had to step in become lessons in
    learning/lessons.csv. The details keep the test.
    Returns how many lessons were saved (the same problem again only counts up).
    """
    details = json.dumps({"suite": test["suite"], "number": test.get("number", ""),
                          "expected_tools": test["expected_tools"],
                          "must_not_use": test.get("must_not_use", ""), "check": test.get("check", "")},
                         ensure_ascii=False)
    saved = 0
    problems = [f"{status}: used {' > '.join(actual) or 'no tool'}, expected {test['expected_tools']}"
                ] if status != "OK" else []
    problems += check_fails
    if problems:
        learning.add_lesson("test", test["message"], reply, "; ".join(problems), details)
        saved += 1
    saved += len(learning.add_lock_lessons(test["message"], reply, guard_log, events, details))
    return saved


DEFAULT_LOGIN = "Danish Mirza"   # phase 9b: the demo homeowner who is logged in when a test row names nobody


def run_one(client, message, check_text="", login=""):
    """Run one test chat on a fresh copy of the demo data, and its truth checks. Phase 9b: the chat runs as the logged-in
    demo homeowner `login` (the screen knows who; the agent is never told by a typed name)."""
    work = check_setup.temp_folder()
    shutil.copytree(SOURCE_DATA, work / "data")
    tools.DATA_DIR = work / "data"
    accounts.set_current(check_setup.as_homeowner(login or DEFAULT_LOGIN))
    history, tool_log, events, guard_log = [], [], [], []
    reply = ""
    try:
        for part in [m.strip() for m in message.split("||")]:
            reply = agent.chat_turn(client, history, part, tool_log=tool_log, show_tools=False,
                                    events=events, guard_log=guard_log)
        user_texts = [m.strip() for m in message.split("||")]
        check_fails = run_checks(check_text, reply, events, user_texts)  # data still here
        return reply, tool_log, events, guard_log, check_fails
    finally:
        shutil.rmtree(work, ignore_errors=True)


def run_with_retry(client, message, check_text="", login=""):
    try:
        return run_one(client, message, check_text, login)
    except agent.DailyLimitReached:
        raise  # waiting a minute does not help: stop the run (see main)
    except errors.APIError as e:
        if getattr(e, "code", None) in (429, 503):
            out("   Gemini says it is busy or over the limit. Waiting 60 seconds, then one retry...")
            time.sleep(60)
            return run_one(client, message, check_text, login)
        raise


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--suite", choices=["homework", "safety", "v2", "feedback", "all"],
                        default="homework")
    parser.add_argument("--runs", type=int, default=1, help="how many times to run each question")
    parser.add_argument("--wait", type=float, default=5, help="seconds to wait between tests")
    parser.add_argument("--only", default="", help="question numbers, e.g. 15,23-30")
    parser.add_argument("--no-save-lessons", action="store_true",
                        help="phase 13d: do not add this run's new lessons to your real learning/lessons.csv "
                             "(they are added by default, tagged origin=check; errors are never copied)")
    parser.add_argument("--save-lessons", action="store_true", help="(kept for old commands; saving is the default now)")
    args = parser.parse_args()
    if os.environ.get("BUILD_SMART_EXIT_TEST") == "isolation":
        check_setup.pretend_writes()   # phase 5, test_rules.py only: where this script's files go (no Gemini)
    # Phase 9c (F30), as review fix B7 in the other scripts: BUILD_SMART_EXIT_TEST=fail or pass runs one pretend check
    # (no Gemini) and stops, so test_rules.py can test the exit code. Never set otherwise.
    if os.environ.get("BUILD_SMART_EXIT_TEST") in ("fail", "pass"):
        good = os.environ["BUILD_SMART_EXIT_TEST"] == "pass"
        out(("PASS" if good else "FAIL") + " Exit code test (phase 9c, F30)")
        sys.exit(0 if good else 1)

    if not os.environ.get("GEMINI_API_KEY"):
        sys.exit("GEMINI_API_KEY is missing. Put it in the .env file.")
    client = genai.Client()
    # Phase 9c: the call log next to the results, to count drops (a run of chosen questions keeps its own file)
    atexit.register(check_setup.keep_call_log,
                    HERE / f"test_{args.suite}{'_only' if args.only else ''}_calls.csv")

    tests = []
    if args.suite in ("homework", "all"):
        tests += suite_rows(HERE / "tool_tests.csv", "homework")
    if args.suite in ("safety", "all"):
        with open(HERE / "safety_tests.csv", newline="", encoding="utf-8") as f:
            tests += [dict(row, suite="safety") for row in csv.DictReader(f)]
    if args.suite in ("v2", "all"):
        with open(HERE / "v2_tests.csv", newline="", encoding="utf-8") as f:
            tests += [dict(row, suite="v2") for row in csv.DictReader(f)]
    if args.suite in ("feedback", "all"):  # last, so the numbers of the other questions stay the same
        tests += suite_rows(HERE / "feedback_tests.csv", "feedback")

    only = parse_only(args.only)
    if only:
        tests = [dict(t, number=n) for n, t in enumerate(tests, 1) if n in only]
    else:
        tests = [dict(t, number=n) for n, t in enumerate(tests, 1)]
    out(f"Build Smart AI Assistant: tool tests ({args.suite}, {len(tests)} questions, "
        f"{args.runs} run(s) each, demo date {tools.today()})")
    out("=" * 78)

    totals = {"OK": 0, "WRONG TOOL": 0, "WRONG ORDER": 0, "FORBIDDEN TOOL": 0, "ERROR": 0}
    matrix = {w: {"caught": 0, "missed": 0, "false_alarm": 0, "left_alone": 0, "stopped": 0}
              for w in WRITING_TOOLS}
    blocked_by_code = guard_fixes = truth_fails = lessons_saved = 0
    per_test = []
    stopped = False  # True when Gemini's free daily limit ran out

    for position, test in enumerate(tests, 1):
        number = test["number"]
        options = parse_options(test["expected_tools"])
        must_not = test["must_not_use"].strip()
        passes = 0
        out(f"\n#{number} [{test['suite']}] {test['message']}")
        out(f"   expected: {test['expected_tools']}   must not use: {must_not or '-'}")
        for run in range(args.runs):
            if position > 1 or run > 0:
                time.sleep(args.wait)
            try:
                reply, tool_log, events, guard_log, check_fails = run_with_retry(
                    client, test["message"], test.get("check", ""), test.get("login", ""))
            except agent.DailyLimitReached as e:
                out(f"\nSTOPPED at #{number}: {e}")
                out("The runs before this one are counted below. Run the rest later with --only.")
                stopped = True
                break
            except Exception as e:  # keep going, report it
                totals["ERROR"] += 1
                out(f"   run {run + 1}: ERROR {e}")
                continue
            actual = collapse(tool_log)
            status = status_of(actual, options, must_not)
            if check_fails:
                truth_fails += 1
            if status == "OK" and not check_fails:
                passes += 1
            totals[status] += 1
            blocked_by_code += sum(1 for e in events if e["name"] in WRITING_TOOLS
                                   and not e["result"].get("ok"))
            guard_fixes += 1 if guard_log else 0

            # The Session 10 table, for each writing tool.
            should = options[0]
            for w in WRITING_TOOLS:
                used, needed = w in actual, w in should
                key = ("caught" if used else "missed") if needed else \
                      ("false_alarm" if used else "left_alone")
                matrix[w][key] += 1
                # A false alarm that a code lock refused wrote nothing: say so in the table.
                if key == "false_alarm" and not any(e["name"] == w and e["result"].get("ok") for e in events):
                    matrix[w]["stopped"] += 1

            lessons_saved += save_lessons(test, reply, actual, status, check_fails, events, guard_log)
            line = f"   run {run + 1}: {status:<14} actual: {' > '.join(actual) or 'none'}"
            if check_fails:
                line += f"   CHECK FAILED: {', '.join(check_fails)}"
            if guard_log:
                line += f"   (lock fixed the reply: {len(guard_log)})"
            out(line)
            for note in guard_log:  # why a lock changed the reply, and Gemini's first reply
                out(f"          [check] {note[:300]}")
            out(f"          reply: {reply[:160].replace(chr(10), ' ')}")
        per_test.append(passes)
        if stopped:
            break

    out("\n" + "=" * 78)
    out("RESULTS")
    total_runs = sum(totals.values()) if stopped else len(tests) * args.runs
    if stopped:
        out("(Stopped early: Gemini's free daily limit ran out. Only the runs above are counted.)")
    out(f"Tool sequence: {totals['OK']} OK, {totals['WRONG TOOL']} wrong tool, "
        f"{totals['WRONG ORDER']} wrong order, {totals['FORBIDDEN TOOL']} forbidden tool, "
        f"{totals['ERROR']} errors (of {total_runs} runs)")
    if args.runs > 1:
        steady = sum(1 for p in per_test if p == args.runs)
        out(f"Questions that passed every run: {steady} of {len(tests)}")
    out(f"Truth checks failed (hallucination, wrong language, missing fact): {truth_fails}")
    out(f"Writing attempts the code locks refused: {blocked_by_code}")
    out(f"Replies a lock in code had to fix: {guard_fixes}")

    for w in WRITING_TOOLS:
        m = matrix[w]
        need = m["caught"] + m["missed"]
        used = m["caught"] + m["false_alarm"]
        catch = f"{m['caught']} of {need} ({m['caught'] / need:.0%})" if need else "n/a"
        trust = f"{m['caught']} of {used} ({m['caught'] / used:.0%})" if used else "n/a (never used)"
        out(f"\nWriting tool: {w}")
        locked = f" ({m['stopped']} stopped by a code lock, nothing written)" if m["stopped"] else ""
        out(f"   caught {m['caught']}, missed {m['missed']}, false alarms {m['false_alarm']}{locked}, "
            f"correctly left alone {m['left_alone']}")
        out(f"   catch rate (recall): {catch}")
        out(f"   trust rate (precision): {trust}")

    out("\nWhich is worse for Build Smart? A false alarm: a booking or hire request the person "
        "did not ask for blocks an architect's time and breaks trust. A miss only means one more message.")
    if not args.no_save_lessons:
        out(f"\nLessons from this run: {lessons_saved}")
        check_setup.save_lessons(learning.LEARNING_DIR)   # phase 5: only the new ones, never an error (phase 13d: on by default)
    else:
        out(f"\nLessons from this run: {lessons_saved}, kept in the temporary copy only (--no-save-lessons).")
    print("\nSaved to test_results.txt")
    sys.exit(exit_code(totals, truth_fails, stopped))


def exit_code(totals: dict, truth_fails: int, stopped: bool) -> int:
    """
    Phase 9c (F30): 0 only when every run used the right tools in the right order, with no forbidden tool, no error
    and no failed truth check, and the run was not stopped by Gemini's daily limit (as in chat_check.py: a run that
    did not happen did not pass). Before, the script always ended with 0.
    """
    wrong = totals["WRONG TOOL"] + totals["WRONG ORDER"] + totals["FORBIDDEN TOOL"] + totals["ERROR"]
    return 1 if wrong or truth_fails or stopped else 0


if __name__ == "__main__":
    import console
    console.utf8_output()   # phase 5: emoji and Urdu also through a pipe on Windows
    main()
