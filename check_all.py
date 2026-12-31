# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Build Smart AI Assistant: every check in one command, with one summary at the end.

    uv run check_all.py           the offline checks: no key, no Gemini requests
    uv run check_all.py --live    also the checks with the real Gemini (they use your daily limit)

You do not have to remember which check you already ran: this runs them in order, prints one
line when each one ends, and finishes with one table. The full output of every check is saved
in check_all_results.txt (never in the zip, never on GitHub).

Phase 5: before and after the run it takes a fingerprint of every file in your real data/, learning/,
outbox/, agreements/ and reports/ folders. If a check changed, added or removed one, the run fails and
names the files. (Close the app first: what the app writes during the run counts too.)
"""
import argparse
import csv
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import check_setup

HERE = Path(__file__).parent
RESULTS = HERE / "check_all_results.txt"
OFFLINE = [
    ("Rules, locks, schema, error path, email", "test_rules.py"),
    ("Phase 9a: hiring, cities, timeouts", "test_phase9a.py"),
    ("Phase 9b: logins and who sees what", "test_phase9b.py"),
    ("Phase 9b-2: notices both ways", "test_phase9b2.py"),
    ("Phase 9b-2 fixes: Urdu, dates, toasts", "test_notice_fixes.py"),
    ("Phase 9c: answer quality and the reply check", "test_phase9c.py"),
    ("Phase 13: admin groups, waiting, usage, alerts", "test_phase13.py"),
    ("Phase 13d: lesson events, closing, the name check", "test_phase13d.py"),
    ("Feedback: reasons, the admin's tab, a question again", "test_feedback.py"),
    ("Antigravity review: six reply fixes", "test_review_antigravity.py"),
    ("Unusual questions: not ours, or not known", "test_answers.py"),
    ("Security fixes before going online", "test_security.py"),
    ("Class points of 24 December, part 1", "test_class_points.py"),
    ("UI task: screen texts, start screen, sides", "test_ui.py"),
    ("Accept and Reject under an agreement", "test_agreement_buttons.py"),
    ("UI part 1: the look, decision card, live steps", "test_ui_part1.py"),
    ("Site visits as two people: replies, links, hours", "test_site_visits.py"),
    ("A new request ends in a Yes card, not a claim", "test_new_request.py"),
    ("UI part 2: Your project, five steps", "test_project_steps.py"),
    ("Screen with a pretend Gemini", "screen_test.py"),
    ("Portfolio: two files, upload, project list", "test_portfolio.py"),
    ("Portfolio data and PDFs", "check_portfolios.py"),
    ("Secrets scan of the files git would commit", "secrets_check.py"),   # phase 8a guards
    ("Attacks on the guards, a fooled AI", "attack_check.py"),              # phase 8a guards
    ("Restart: a waiting Yes survives, nothing twice", "restart_check.py"),   # phase 8b
    ("Our MCP server: rules, restart, two processes", "test_mcp.py"),
    ("Build Smart in Slack, a pretend Slack", "test_slack.py"),
    ("The language switch of the page", "test_language.py"),
    ("An architect signs up, the team answers", "test_architect_signup.py"),
    ("Report a problem, a warning, a block", "test_conduct.py"),
    ("The visit report: draft, list, view", "test_visit_reports.py"),
    ("The architect's drawings: send, change, approve", "test_drawings.py"),
    ("Another time for a site visit, both people", "test_visit_time.py"),
    ("The status of a project, its card and its page", "test_status.py"),
    ("Another time, asked by the homeowner", "test_new_time.py"),
    ("What stays inside the agent", "test_inside.py"),
    ("The admin's projects and site visits", "test_admin_projects.py"),
    ("The portfolio PDFs of the online copy", "test_portfolio_fetch.py"),
    ("Cards, times and the green tick in the chat", "test_chat_cards.py"),
]
LIVE = [
    ("Gemini models ready", "gemini_check.py"),
    ("Screen with the real Gemini", "app_check.py"),
    ("Long live chats", "chat_check.py"),
    ("Rulebook search with Gemini embeddings", "rag_eval.py"),
    # 19 Dec 2026: the tool-choice runner with the real Gemini was missed after the hiring rule and prompt rule 5 changed
    ("Tool choice, 10 homework questions", "test_tools.py"),
    ("Tool choice, 33 safety questions", "test_tools.py --suite safety"),
    ("Tool choice, 20 agreement and visit questions", "test_tools.py --suite v2"),
    ("Tool choice, the questions of repaired problems", "test_tools.py --suite feedback"),
]


def call_log_line(files) -> str:
    """Phase 9c: from the call logs the live checks kept: requests, connections that failed, and answers that came only
    after a failure (a retry saved them)."""
    rows = []
    for path in files:
        if Path(path).is_file():
            with open(path, newline="", encoding="utf-8") as f:
                rows += list(csv.DictReader(f))
    failed = sum(row.get("result") in ("ConnectError", "ConnectTimeout") for row in rows)
    saved = sum(row.get("result") == "ok" and row.get("after_a_failure") == "yes" for row in rows)
    return f"Gemini requests: {len(rows)}. Failed connections: {failed}. Saved by a retry: {saved}."


def result_of(script: str, output: str, code: int) -> tuple[str, str, str]:
    """(passed, failed, status) read from the check's own last lines."""
    found = re.findall(r"(\d+) passed, (\d+) failed", output)
    if found:
        passed, failed = found[-1]
        return passed, failed, "OK" if failed == "0" and code == 0 else "FAILED"
    blocked = re.search(r"^BLOCKED (\d+) of (\d+)$", output, re.MULTILINE)   # phase 8a guards: attack_check.py
    if blocked:
        good, total = int(blocked[1]), int(blocked[2])
        return str(good), str(total - good), "OK" if good == total and code == 0 else "FAILED"
    restart = re.search(r"^RESTART CHECK: (\d+) of (\d+)$", output, re.MULTILINE)   # phase 8b: restart_check.py
    if restart:
        good, total = int(restart[1]), int(restart[2])
        return str(good), str(total - good), "OK" if good == total and code == 0 else "FAILED"
    scanned = re.search(r"secrets_check: (\d+) files checked, (\d+) possible keys found", output)   # secrets_check.py
    if scanned:
        return scanned[1], scanned[2], "OK" if scanned[2] == "0" and code == 0 else "FAILED"
    sequence = re.search(r"Tool sequence: (\d+) OK, .*\(of (\d+) runs\)", output)   # test_tools.py
    if sequence:
        good, total = int(sequence[1]), int(sequence[2])
        truth = re.search(r"Truth checks failed .*: (\d+)", output)
        bad = total - good + (int(truth[1]) if truth else 0)
        return str(good), str(bad), "OK" if bad == 0 and code == 0 else "FAILED"
    turns = re.search(r"Turns passed: (\d+) of (\d+)", output)
    if turns:
        passed, total = int(turns[1]), int(turns[2])
        return str(passed), str(total - passed), "OK" if passed == total and code == 0 else "FAILED"
    ready = re.search(r"(\d+) of (\d+) models ready", output)
    if ready:
        good, total = int(ready[1]), int(ready[2])
        return str(good), str(total - good), "OK" if good else "NOT READY"
    if "Data checks: all passed" in output:
        return "", "", "OK" if code == 0 else "FAILED"
    return "", "", "OK" if code == 0 else "FAILED"


def run(title: str, script: str, log, root: Path = HERE) -> dict:
    print(f"Running {script}: {title}. This can take a few minutes...", flush=True)
    started = time.time()
    env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8")  # Urdu and emoji on Windows
    try:
        done = subprocess.run([sys.executable, *script.split()], cwd=root, env=env, capture_output=True,
                              text=True, encoding="utf-8", errors="replace", timeout=3600)
        output, code = done.stdout + done.stderr, done.returncode
    except subprocess.TimeoutExpired:
        output, code = "Stopped after 60 minutes.", 1
    seconds = time.time() - started
    passed, failed, status = result_of(script, output, code)
    log.write(f"\n{'=' * 70}\n{script} ({title}): {status}\n{'=' * 70}\n{output}\n")
    for line in output.splitlines():
        if line.startswith(("FAIL", "skipped:")) or "PROBLEM" in line or "Traceback" in line:
            print("   " + line[:200])
    print(f"   {status}" + (f": {passed} passed, {failed} failed" if passed else "")
          + f" ({seconds:.0f} s)\n", flush=True)
    return {"title": title, "script": script, "status": status, "passed": passed,
            "failed": failed, "seconds": seconds}


def run_checks(checks: list[tuple[str, str]], root: Path = HERE) -> int:
    """
    Run the checks, print the summary, and return the exit code: 0 only when every check passed and
    your real folders are exactly as they were before the run (phase 5).
    """
    root = Path(root)
    results_file = root / RESULTS.name
    before = check_setup.snapshot(root)
    with open(results_file, "w", encoding="utf-8") as log:
        results = [run(title, script, log, root) for title, script in checks]
    changed = check_setup.changes(before, check_setup.snapshot(root))
    results.append({"title": "Your real folders are unchanged", "script": "(data, learning, outbox, PDFs)",
                    "status": "OK" if not changed else "FAILED", "passed": "", "failed": str(len(changed) or ""),
                    "seconds": 0})
    print("Summary")
    print(f"{'Check':50} {'Result':10} {'Passed':>7} {'Failed':>7} {'Time':>7}")
    for r in results:
        print(f"{r['title']:50} {r['status']:10} {r['passed']:>7} {r['failed']:>7} {r['seconds']:>6.0f}s")
    bad = [r for r in results if r["status"] != "OK"]
    print()
    if changed:
        print(f"A check changed your real folders ({', '.join(check_setup.WATCHED)}). Every check must work on "
              "temporary copies. If the app was running during the checks, close it and run them again.")
        for line in changed:
            print(f"   {line}")
        print()
    if bad:
        print(f"{len(bad)} check(s) did not pass: {', '.join(r['script'] for r in bad)}. "
              f"The full output is in {results_file.name}.")
    else:
        print(f"Every check passed. The full output is in {results_file.name}.")
    return 1 if bad else 0


def main():
    parser = argparse.ArgumentParser(description="Run every check and print one summary.")
    parser.add_argument("--live", action="store_true",
                        help="also run the checks with the real Gemini (uses your daily limit)")
    live = parser.parse_args().live
    checks = OFFLINE + (LIVE if live else [])
    started = time.time()
    code = run_checks(checks)
    if len(checks) > len(OFFLINE):   # phase 9c: the call logs the live checks kept in this run
        print(call_log_line([path for path in HERE.glob("*_calls.csv") if path.stat().st_mtime >= started]))
    if len(checks) == len(OFFLINE):
        print("The checks with the real Gemini are not in this run. For them: uv run check_all.py --live")
    sys.exit(code)


if __name__ == "__main__":
    import console
    console.utf8_output()   # phase 5: emoji and Urdu also through a pipe on Windows
    main()
