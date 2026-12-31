# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Build Smart AI Assistant: from a problem to a repair, on the terminal. A person repairs; the agent never changes itself.

    uv run improve.py                               the open problems, the most important first (no Gemini)
    uv run improve.py --replay 2                    asks the question of problem 2 again and shows the old and the new answer
    uv run improve.py --replay 2 --as "Nadia Ali"   the same, as this demo homeowner (else Danish Mirza)
    uv run improve.py --close 3,5 --reason "..."    these lessons are repaired, or were no real problem (shows them, then asks)
    uv run improve.py --open 3,5                    they are open problems again

The way: look at the list, replay the problem, repair the code, the rulebook or the instructions, replay it again, close it, and put
its question into feedback_tests.csv, so the live check asks it before every new version (uv run test_tools.py --suite feedback).

A replay is one chat with the real Gemini on a fresh copy of the demo data: about 3 requests of the day. It saves nothing, and its
errors stay in a temporary folder. The list and the lessons are in learning/ (learning.py).
"""
import argparse
import os
import sys

os.environ.setdefault("BUILD_SMART_TODAY", "2026-11-25")   # a replay runs on the demo data

import learning  # noqa: E402

FROM = {"homeowner": "a homeowner's 👎", "lock": "a rule in code corrected the reply", "test": "a test", "chat": "a live chat check"}


def one_line(text: str, most: int) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= most else text[:most - 3] + "..."


def numbers(text: str) -> list[str]:
    return [i.strip() for i in text.split(",") if i.strip()]


def show_list() -> None:
    found = learning.groups()
    print(f"Open problems: {len(found)}. The one that happened to the most different people comes first.")
    for number, g in enumerate(found[:15], 1):
        first = g["lessons"][0]
        others = learning.with_related(g)["lessons"][len(g["lessons"]):]
        together = f"; lessons {', '.join(r['lesson_id'] for r in others)} are about the same message" if others else ""
        print(f"\n{number}. {one_line(first['problem'], 110)}")
        print(f"   {g['accounts']} account(s), {g['total']} time(s), from {FROM.get(g['source'], g['source'])}. "
              f"Lessons {', '.join(r['lesson_id'] for r in g['lessons'])}{together}")
        print(f"   Question: {one_line(first['message'], 110)}")
        if g["source"] == "homeowner":
            print(f"   What the person said: {one_line(first['details'], 110)}")
    if found:
        print("\nAsk one again: uv run improve.py --replay 1")


def replay(number: int, who: str) -> None:
    """The question of one open problem, asked again with the code and the instructions as they are now."""
    found = learning.groups()
    if not 1 <= number <= len(found):
        return print(f"There is no problem {number}. The list has {len(found)}.")
    import agent   # it reads .env
    import check_setup
    import test_tools
    import tools
    if not os.environ.get("GEMINI_API_KEY"):
        sys.exit("GEMINI_API_KEY is missing. Put it in the .env file.")
    group = found[number - 1]
    row = group["lessons"][0]
    who = who or test_tools.DEFAULT_LOGIN
    try:
        check_setup.as_homeowner(who)
    except StopIteration:
        return print(f"There is no demo homeowner {who}.")
    test_tools.out = lambda text="": print(text, flush=True)   # test_results.txt keeps your last test run
    real_data = tools.DATA_DIR
    print(f"Problem {number}: {one_line(row['problem'], 200)}")
    print(f"Question: {row['message']}\n\nThe answer of then:\n{row['reply'] or '(not saved)'}\n")
    try:
        with check_setup.temp_learning():
            reply, tool_log, _, guard_log, problems = test_tools.run_with_retry(agent.make_client(), row["message"], "", who)
    except (agent.DailyLimitReached, agent.limits.LimitReached) as limit:
        return print(f"STOPPED: {limit}")
    finally:
        tools.DATA_DIR = real_data   # the chat ran on a copy
    print(f"The answer of now (as {who}, on the demo data):\n{reply}\n")
    print(f"Tools: {' > '.join(test_tools.collapse(tool_log)) or 'none'}. Corrected by a rule in code: "
          f"{'no' if not guard_log else 'yes, ' + one_line(guard_log[0], 120)}. "
          f"Checks: {'all right' if not problems else '; '.join(problems)}.")
    print(f"\nIs it good now? Then: uv run improve.py --close {','.join(r['lesson_id'] for r in learning.with_related(group)['lessons'])} "
          "--reason \"what you repaired\"\nand put the question into feedback_tests.csv.")


def close(ids: list[str], reason: str, sure: bool) -> None:
    if not reason.strip():
        return print("Give the reason with --reason \"...\": it is written in the changelog.")
    preview = learning.close_lessons(ids, reason)
    if not preview["would"]:
        return print("None of these is an open lesson, so nothing can be closed.")
    for row in preview["would"]:
        print(f"  lesson {row['lesson_id']} ({row['count']}x): {one_line(row['problem'], 100)}")
    if not sure and input("Close these lessons? Type yes: ").strip().lower() != "yes":
        return print("Nothing was changed.")
    learning.close_lessons(ids, reason, confirm=True)
    print(f"{len(preview['would'])} lesson(s) closed. Take it back with: uv run improve.py --open {','.join(ids)}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--list", action="store_true", help="the open problems (this is also what you get with no option)")
    parser.add_argument("--replay", type=int, default=0, help="the number of a problem in the list, e.g. 2")
    parser.add_argument("--as", dest="who", default="", help="the demo homeowner of the replay, e.g. \"Nadia Ali\"")
    parser.add_argument("--close", default="", help="lesson numbers, e.g. 3,5 (needs --reason)")
    parser.add_argument("--reason", default="", help="why the lessons are closed; it is written in the changelog")
    parser.add_argument("--yes", action="store_true", help="answer the question of --close with yes")
    parser.add_argument("--open", default="", help="lesson numbers that are open problems again, e.g. 3,5")
    args = parser.parse_args()
    if args.close:
        return close(numbers(args.close), args.reason, args.yes)
    if args.open:
        return print(f"{learning.open_lessons(numbers(args.open))} lesson(s) are open problems again.")
    if args.replay:
        return replay(args.replay, args.who)
    show_list()


if __name__ == "__main__":
    import console
    console.utf8_output()   # phase 5: emoji and Urdu also through a pipe on Windows
    main()
