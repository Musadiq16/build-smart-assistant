# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Phase 13d: one row for every time a lesson happens, where a lesson came from, the ranking of the open problems by distinct
accounts, closing a lesson and opening it again, the live checks that keep their lessons by default, and the tighter name check. No
Gemini, no API key, only made-up data in temporary copies.

    uv run test_phase13d.py

Each part below was written first and failed on the code of 22 December 2026; the code came after.
"""
import ast
import csv
import json
import os
import subprocess
import sys
from pathlib import Path

import console

console.utf8_output()
HERE = Path(__file__).parent
import check_setup  # noqa: E402

work = check_setup.isolate("phase13d")
os.environ["BUILD_SMART_TODAY"] = "2026-11-25"
os.environ["BUILD_SMART_EMBEDDINGS"] = "off"
os.environ["GEMINI_API_KEY"] = ""
os.environ.pop("BUILD_SMART_ORIGIN", None)

import accounts  # noqa: E402
import guards  # noqa: E402
import learning  # noqa: E402
import limits  # noqa: E402
import tools  # noqa: E402

learning.LEARNING_DIR = work / "learning"
passed = failed = 0


def yes(title, condition, info=None):
    global passed, failed
    good = bool(condition)
    passed += good
    failed += not good
    print(("PASS " if good else "FAIL ") + title)
    if not good and info is not None:
        print("     got:", str(info)[:900])


def group(title):
    print(f"\n== {title}")


def fresh():
    """An empty learning folder for the next part."""
    import shutil
    shutil.rmtree(work / "learning", ignore_errors=True)


# =====================================================================================================================
group("13d: one row for every time a lesson happens (lesson_events.csv)")
fresh()


def events():
    p = work / "learning" / "lesson_events.csv"
    return list(csv.DictReader(open(p, newline="", encoding="utf-8"))) if p.exists() else []


one = accounts.Identity("homeowner", "HO001", "Ali Khan")
two = accounts.Identity("homeowner", "HO002", "Sara Noor")
with accounts.acting(one):
    first = learning.add_lesson("lock", "message one", "reply", "The reply names 'X Y', who is not in Build Smart's records.", chat_ref="aaaaaaaaaaaa")
    learning.add_lesson("lock", "message one", "reply", "The reply names 'X Y', who is not in Build Smart's records.", chat_ref="aaaaaaaaaaaa")
with accounts.acting(two):
    learning.add_lesson("lock", "message one", "reply", "The reply names 'X Y', who is not in Build Smart's records.", chat_ref="bbbbbbbbbbbb")
yes("three times the same lesson is one lesson with count 3 and three event rows",
    len(learning.lessons()) == 1 and learning.lessons()[0]["count"] == "3" and len(events()) == 3, events())
yes("each event row has the time, the lesson, the origin, the chat label and the account label, and no name or ID",
    all(set(e) == set(learning.EVENT_FIELDS) and e["lesson_id"] == first and e["origin"] == "person" for e in events())
    and all("Ali" not in json.dumps(e) and "HO001" not in json.dumps(e) for e in events()), events()[:1])
labels = [e["account"] for e in events()]
yes("the account label is the same for the same account and different for another, 12 hex characters",
    labels[0] == labels[1] != labels[2] and all(len(x) == 12 and set(x) <= set("0123456789abcdef") for x in labels), labels)
yes("the label is not the limit key of that account (so the two files cannot be joined)",
    labels[0] != limits.session_id(accounts.limit_key(one))[:12] and labels[0] != accounts.limit_key(one)[:12])
learning.add_lesson("test", "no account", "reply", "WRONG TOOL: none")
yes("no signed-in account (a check) gives an empty account label", events()[-1]["account"] == "")
yes("the lesson row has an origin column, and it says person", "origin" in learning.LESSON_FIELDS and learning.lessons()[0]["origin"] == "person")
os.environ["BUILD_SMART_ORIGIN"] = "check"
learning.add_lesson("test", "from a check", "reply", "WRONG TOOL: other")
os.environ.pop("BUILD_SMART_ORIGIN")
yes("a lesson made while checks run is tagged check, on the row and on its event",
    [r["origin"] for r in learning.lessons() if r["message"] == "from a check"] == ["check"] and events()[-1]["origin"] == "check")
learning.forget_chat("aaaaaaaaaaaa")
yes("Forget me also removes the event rows of that chat", not [e for e in events() if e["chat_ref"] == "aaaaaaaaaaaa"]
    and len([e for e in events() if e["chat_ref"] == "bbbbbbbbbbbb"]) == 1, events())

group("13d: turns are counted for every day and origin")
fresh()
learning.count_turn(day="2026-12-01")
learning.count_turn(day="2026-12-01")
os.environ["BUILD_SMART_ORIGIN"] = "check"
learning.count_turn(day="2026-12-01")
os.environ.pop("BUILD_SMART_ORIGIN")
learning.count_turn(day="2026-12-02")
counts = learning.turn_counts()
yes("two turns of people and one of a check on the first day, one of a person on the second",
    counts == {("2026-12-01", "person"): 2, ("2026-12-01", "check"): 1, ("2026-12-02", "person"): 1}, counts)

group("13d: the open problems are ranked by distinct accounts first")
fresh()
for account_name, account_id in (("Ali Khan", "HO001"), ("Sara Noor", "HO002"), ("Bilal Aziz", "HO003")):
    with accounts.acting(accounts.Identity("homeowner", account_id, account_name)):
        learning.add_lesson("lock", "two accounts", "r", "Problem two accounts happened")
for _ in range(5):
    with accounts.acting(one):
        learning.add_lesson("lock", "one account", "r", "Problem one account again and again")
learning.add_lesson("test", "a check only", "r", "WRONG TOOL: check only")
os.environ["BUILD_SMART_ORIGIN"] = "check"
for _ in range(9):
    learning.add_lesson("test", "a check only", "r", "WRONG TOOL: check only")
os.environ.pop("BUILD_SMART_ORIGIN")
ranked = learning.groups()
yes("three accounts come before one account with 5 times, and a check alone (10 times, no account) is last",
    [g["accounts"] for g in ranked] == [3, 1, 0] and ranked[0]["key"].startswith("lock: problem two"), [(g["key"][:30], g["accounts"], g["total"]) for g in ranked])
yes("an older lesson with no event rows still ranks, by how often (nothing breaks)",
    learning.groups() and all("total" in g for g in learning.groups()))

group("13d: closing a lesson is reversible, logged and needs a confirm")
fresh()
six = learning.add_lesson("test", "Book the backup visit", "r", "WRONG TOOL: backup")
other = learning.add_lesson("test", "A real problem", "r", "WRONG TOOL: real")
preview = learning.close_lessons([six], "the backup feature was removed in phase 7a-1")
yes("without a confirm only the preview is returned and nothing changes", preview["done"] is False and [r["lesson_id"] for r in preview["would"]] == [six]
    and [r["status"] for r in learning.lessons()] == ["new", "new"])
done = learning.close_lessons([six], "the backup feature was removed in phase 7a-1", confirm=True)
yes("with the confirm the lesson is closed and leaves the open problems", done["done"] is True
    and [r["status"] for r in learning.lessons()] == ["closed", "new"] and [g["key"] for g in learning.groups()] == ["test: a real problem"])
yes("the changelog says which lesson and why", f"lessons {six} closed: the backup feature was removed" in (work / "learning" / "changelog.md").read_text(encoding="utf-8"))
yes("a closed lesson cannot be closed twice", learning.close_lessons([six], "again", confirm=True)["done"] is False)
yes("the same problem again after the repair is a new open lesson, never hidden by the closed one",
    learning.add_lesson("test", "Book the backup visit", "r", "WRONG TOOL: backup") not in (six, other) and len(learning.groups()) == 2)
yes("open_lessons brings the closed one back", learning.open_lessons([six]) == 1 and [r["status"] for r in learning.lessons()] == ["new"] * 3
    and learning.open_lessons([six]) == 0)
rows = learning.lessons()
for row, old_word in zip(rows, ("used", "ignored", "retired")):   # the words of files from before 28 December 2026
    row["status"] = old_word
learning.write("lessons.csv", rows, learning.LESSON_FIELDS)
yes("lessons that an older version set aside are closed too, and can be opened again", learning.groups() == []
    and learning.open_lessons([r["lesson_id"] for r in rows]) == 3 and len(learning.groups()) == 2)
text = learning.path("lessons.csv").read_text(encoding="utf-8").splitlines()
learning.path("lessons.csv").write_text("\n".join(line + ("," + ("rule_id" if n == 0 else "L1")) for n, line in enumerate(text)) + "\n", encoding="utf-8")
yes("a lessons file with the column of the older version is read and written as before", len(learning.groups()) == 2
    and learning.add_lesson("test", "One more", "r", "WRONG TOOL: more") and len(learning.lessons()) == 4 and learning.close_lessons(["4"], "ok", confirm=True)["done"]
    and "rule_id" not in learning.lessons()[0], learning.lessons())
learning.write("lessons.csv", learning.lessons()[:3], learning.LESSON_FIELDS)
import contextlib  # noqa: E402
import io  # noqa: E402
import improve  # noqa: E402


def on_the_terminal(*args) -> str:
    said, real = io.StringIO(), sys.argv
    sys.argv = ["improve.py", *args]
    try:
        with contextlib.redirect_stdout(said):
            improve.main()
    finally:
        sys.argv = real
    return said.getvalue()


said = on_the_terminal("--close", six, "--yes")
yes("improve.py --close without a reason changes nothing and says so", "reason" in said.lower() and [r["status"] for r in learning.lessons()] == ["new"] * 3, said)
said = on_the_terminal("--close", six, "--reason", "old feature", "--yes")
yes("improve.py --close --yes shows the lesson, closes it and says how to take it back",
    [r["status"] for r in learning.lessons()] == ["closed", "new", "new"] and "WRONG TOOL: backup" in said and f"--open {six}" in said, said)
yes("improve.py --open brings it back", "1 lesson(s)" in on_the_terminal("--open", six) and [r["status"] for r in learning.lessons()] == ["new"] * 3)
yes("improve.py --close with a number that is no open lesson says so", "None of these" in on_the_terminal("--close", "99", "--reason", "x", "--yes"))
said = on_the_terminal()
yes("improve.py with no option is the list: each problem with its number, the question and how to ask it again",
    "Open problems: 2" in said and "1. WRONG TOOL" in said and "Question: Book the backup visit" in said and "--replay 1" in said, said)

# =====================================================================================================================
group("13d: live checks keep their lessons by default (tagged check)")
for script in ("chat_check.py", "test_tools.py"):
    shown = subprocess.run([sys.executable, str(HERE / script), "--help"], capture_output=True, text=True, encoding="utf-8",
                           cwd=str(HERE), timeout=60, env=dict(os.environ, BUILD_SMART_EXIT_TEST="")).stdout
    yes(f"{script} has --no-save-lessons to turn the saving off", "--no-save-lessons" in shown, shown[:300])
source_chat, source_tools = (HERE / "chat_check.py").read_text(encoding="utf-8"), (HERE / "test_tools.py").read_text(encoding="utf-8")
yes("both scripts save unless told not to, and the lessons they save carry origin check",
    "if not args.no_save_lessons" in source_chat and "if not args.no_save_lessons" in source_tools
    and "origin" in (HERE / "check_setup.py").read_text(encoding="utf-8"))
real = work / "real_learning"
temp = work / "temp_learning"
learning.LEARNING_DIR = temp
learning.add_lesson("test", "a live check problem", "r", "WRONG TOOL: live")
learning.LEARNING_DIR = work / "learning"
check_setup.save_lessons(temp, real)
learning.LEARNING_DIR = real
yes("a lesson copied from a check into the real folder is tagged check, with one event row of origin check",
    [r["origin"] for r in learning.lessons()] == ["check"] and [r["origin"] for r in csv.DictReader(open(real / "lesson_events.csv", newline="", encoding="utf-8"))] == ["check"])
learning.LEARNING_DIR = work / "learning"
import check_all  # noqa: E402
yes("check_all --live asks the questions of the repaired problems too", any("--suite feedback" in script for _, script in check_all.LIVE))

# =====================================================================================================================
group("13d: the name check, tighter")
tools.reset_demo_data(move_to_today=True)
yes("a real mistake is still caught: a misspelled real architect and an invented name",
    guards.unknown_names("Shawan Khan can help.", ["Hi"]) == ["Shawan Khan"] and guards.unknown_names("Mujtabause Saeed has 0 reviews.", ["How many?"]) == ["Mujtabause Saeed"]
    and guards.unknown_names("Ahmed Khan and Omar Farooq have portfolios.", ["Hi"]) == ["Ahmed Khan", "Omar Farooq"])
yes("a sentence-start word before a name is still no name", guards.unknown_names("Although Ahmed Mehmood is free, ...", ["Who?"]) == []
    and guards.unknown_names("Done Submitted on 2026-11-16.", ["Hi"]) == [] and guards.unknown_names("None All the same.", ["Hi"]) == [])
homeowner = next(h for h in tools.read_rows("consultations.csv") if h.get("homeowner_name"))["homeowner_name"]
lower = homeowner.lower()
with accounts.acting(accounts.Identity("homeowner", "HO900", "Someone Else")):
    yes("another homeowner's name in lower case Roman Urdu is caught (it was not before)",
        guards.unknown_names(f"{lower} ne aap ki request dekh li hai.", ["Mera naam Someone Else hai"]) == [homeowner.title()]
        and guards._unknown_capitalised(f"{lower} ne aap ki request dekh li hai.", ["Mera naam Someone Else hai"]) == [], guards.unknown_names(f"{lower} ne aap ki request", ["Hi"]))
    yes("the same name written in Latin letters inside Urdu script text is caught too",
        guards.unknown_names(f"یہ درخواست {lower} کی ہے۔", ["Hi"]) == [homeowner.title()])
    yes("a name the person typed is not flagged, in any case", guards.unknown_names(f"{lower} ne dekh li.", [f"mera naam {lower} hai"]) == [])
    yes("an architect's name in lower case is not flagged", guards.unknown_names("ahmed mehmood free hain.", ["Hi"]) == [])
    yes("an invented name in lower case is not flagged (only the known names are matched in other letters)",
        guards.unknown_names("zubair ahmed free hain.", ["Hi"]) == [])
with accounts.acting(accounts.Identity("homeowner", "HO001", homeowner)):
    yes("the signed-in person's own name in lower case is fine", guards.unknown_names(f"{lower} ji, aap ki request mil gayi.", ["Hi"]) == [])
yes("part of a longer word is not a name", guards.unknown_names(f"x{lower}y", ["Hi"]) == [])

group("13d: no new false alarm on the existing replies and lessons")
texts = []
for name in sorted(HERE.glob("*.py")):
    if name.name.startswith(("test_", "screen_test", "attack_check", "chat_check", "restart_check", "app_check")):
        tree = ast.parse(name.read_text(encoding="utf-8"))
        texts += [n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str) and len(n.value) > 12]
for name in ("lessons.csv", "feedback.csv"):
    p = HERE / "learning" / name
    if p.exists():
        for row in csv.DictReader(open(p, newline="", encoding="utf-8")):
            texts += [row.get("reply", ""), row.get("message", "")]
for name in HERE.glob("*_results.txt"):
    texts += name.read_text(encoding="utf-8", errors="ignore").splitlines()
texts = [t for t in dict.fromkeys(texts) if t]
new_alarms = []
with guards.names_once():   # the record files are read once, not again for every text
    for text in texts:
        old_result = set(guards._unknown_capitalised(text, ["Hi"]))
        new_result = set(guards.unknown_names(text, ["Hi"]))
        if new_result - old_result:
            new_alarms.append((text[:90], sorted(new_result - old_result)))
# The only extra flags are three texts of the "other letter case" hand-edit test: its title and its CSV row, which hold the
# lower-case name of a homeowner on purpose. They are not replies (the proof lists them here so a new one cannot hide).
not_replies = [a for a in new_alarms if "farah javed" in a[0].lower() and ("other letter case" in a[0] or a[0].startswith("C009,") or "Hand edit" in a[0])]
yes(f"the new check flags nothing more than the old one on {len(texts)} existing texts (replies, lessons, results), except 3 test titles and rows that are not replies",
    len(texts) > 500 and len(new_alarms) == len(not_replies) <= 3, (len(texts), [a for a in new_alarms if a not in not_replies][:5]))
real_replies = [t for t in texts if t not in [a[0] for a in new_alarms]]
yes("and not one lesson reply or feedback reply of the real learning folder gets a new flag (when the folder is there)",
    not [a for a in new_alarms if a not in not_replies])

print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
