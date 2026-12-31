# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Feedback (29 December 2026): a thumb down with one of four reasons, the admin's Feedback tab, the numbers behind it, and the questions of
repaired problems. The assistant never changes its own rules: this script also checks that. No Gemini, no API key, only made-up data in a
temporary copy.

    uv run test_feedback.py
"""
import ast
import csv
import os
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path

import console

console.utf8_output()
HERE = Path(__file__).parent
import check_setup  # noqa: E402

work = check_setup.isolate("feedback")
os.environ["BUILD_SMART_TEST_NO_BURST"] = "1"
os.environ["BUILD_SMART_EMBEDDINGS"] = "off"
os.environ["GEMINI_API_KEY"] = ""
os.environ["BUILD_SMART_ORIGIN"] = "person"   # this script plays people
import limits  # noqa: E402
for limit_name in limits.SETTING_NAMES:
    os.environ[limit_name] = "1000000"

import accounts  # noqa: E402
import admin_feedback  # noqa: E402
import agent  # noqa: E402
import language  # noqa: E402
import learning  # noqa: E402
import page_words  # noqa: E402
import report  # noqa: E402
import test_tools  # noqa: E402
import tools  # noqa: E402
from streamlit.testing.v1 import AppTest  # noqa: E402

learning.LEARNING_DIR = work / "learning"
tools.reset_demo_data(move_to_today=True)
passed = failed = 0
OMAR, KAMAL, NADIA = (check_setup.as_homeowner(name) for name in ("Omar Siddiqui", "Kamal Shah", "Nadia Ali"))
ADMIN = accounts.Identity("admin", "admin", "Admin")
os.environ["ADMIN_USERNAME"] = "admin"
os.environ["ADMIN_PASSWORD_HASH"] = accounts.hash_password("made-up-for-this-check")
MODES = {"admin": "🛠️ Admin panel", "homeowner": "🏠 Homeowner chat"}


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
        return self

    def __exit__(self, kind, error, tb):
        if error is not None and not isinstance(error, (KeyboardInterrupt, SystemExit)):
            yes(f"{self.name}: the group ran to its end (it crashed instead)", False, f"{kind.__name__}: {error}")
            return True


def fresh():
    """An empty learning folder for the next group."""
    import shutil
    shutil.rmtree(learning.LEARNING_DIR, ignore_errors=True)


def page(who, **state):
    """The page after the login. state: put in after the first run (a new session starts with an empty chat)."""
    at = AppTest.from_file(str(HERE / "app.py"), default_timeout=300)
    at.session_state["logins"] = check_setup.slots(who)
    at.session_state["mode"] = MODES[who.role]
    at.session_state["test_client"] = "nobody is asked here"
    at.run()
    for key, value in state.items():
        at.session_state[key] = value
    return at.run() if state else at


def answer(text="Areeba Ahmad is free at 11 AM.", prompt="Who is free tomorrow?", **more):
    return [{"role": "user", "text": prompt}, dict({"role": "assistant", "text": text, "prompt": prompt, "events": [], "notes": [], "language": "english"}, **more)]


def tab(at, label):
    return next(t for t in at.tabs if t.label == label)


# =====================================================================================================================
with group("1. A thumb down: one of four reasons, own words, or nothing"):
    fresh()
    at = page(OMAR, messages=answer())
    at.button(key="down1").click().run()
    chips = at.pills(key="what1")
    yes("four reasons stand under the answer as buttons, none is chosen, and nothing is saved yet",
        list(chips.options) == ["The facts are wrong", "Not what I asked", "Something is missing", "Hard to understand"] and not chips.value
        and learning.read("feedback.csv") == [] and not at.exception, (list(chips.options), chips.value))
    yes("own words are possible too, and both are optional", at.text_input(key="why1").label == "In your own words (optional)"
        and chips.label == "What was wrong with this answer? (optional)", (at.text_input(key="why1").label, chips.label))
    chips.set_value("missing").run()
    at.text_input(key="why1").set_value("The fee is not there")
    at.button(key="send1").click().run()
    row = learning.read("feedback.csv")[-1]
    lesson = learning.lessons()[-1]
    yes("the reason and the words are saved, and the lesson says both", (row["rating"], row["reason"], row["comment"]) == ("down", "missing", "The fee is not there")
        and lesson["details"] == "Something is missing. The fee is not there" and lesson["source"] == "homeowner", (row, lesson))
    yes("the person reads a thank you, and the buttons are gone", any("The Build Smart team will look at this answer" in c.value for c in at.caption)
        and not [p for p in at.pills if p.key == "what1"], [c.value for c in at.caption])
    at = page(KAMAL, messages=answer(prompt="Show me my agreement."))
    at.button(key="down1").click().run()
    at.button(key="send1").click().run()
    row = learning.read("feedback.csv")[-1]
    yes("with no reason and no words it is saved as it is", (row["rating"], row["reason"], row["comment"]) == ("down", "", "")
        and learning.lessons()[-1]["details"] == "no comment", row)
    for mode, language_name, first in (("roman_urdu", "Roman Urdu", "Maloomat ghalat hain"), ("urdu_script", "Urdu", "معلومات غلط ہیں")):
        at = page(NADIA, messages=answer())
        at.segmented_control(key="page_language_side").set_value(mode).run()
        at.button(key="down1").click().run()
        shown = list(at.pills(key="what1").options) if [p for p in at.pills if p.key == "what1"] else []
        words = [page_words.WORDS[text][0 if mode == "roman_urdu" else 1] for text in learning.REASONS.values()]
        yes(f"the reasons are in {language_name} when the page is", shown == words and shown[0] == first, shown)
    yes("a reason that is not on the list is never saved", learning.add_feedback("down", "m", "r", [], "english", "", "", "=1+1")
        and learning.read("feedback.csv")[-1]["reason"] == "")

with group("2. A feedback file from before the reasons"):
    fresh()
    learning.path("feedback.csv").write_text(
        "feedback_id,created_at,rating,comment,message,reply,tools,language,chat_refs\n"
        f"1,{learning.now_text()},down,Too slow,Hello,Hi,,english,\n", encoding="utf-8")
    learning.add_feedback("down", "Who is free?", "Nobody.", [], "english", "", "", "facts")
    rows = learning.read("feedback.csv")
    yes("the old row keeps its words, the new one has its reason", [(r["comment"], r["reason"]) for r in rows] == [("Too slow", ""), ("", "facts")], rows)
    yes("and both are counted", learning.summary()["down"] == 2 and learning.summary()["reasons"] == [("facts", 1)], learning.summary())
    yes("the weekly report has both reasons", "| Too slow |" in report.build() and "| The facts are wrong |" in report.build())

with group("3. The numbers on the cards"):
    fresh()
    with accounts.acting(OMAR):
        learning.add_feedback("up", "Hi", "Hello", [], "english")
        learning.add_feedback("down", "One", "r", [], "english", "", "", "facts")
        learning.add_feedback("down", "Two", "r", [], "english", "", "", "facts")
        learning.add_feedback("down", "Three", "r", [], "english", "", "", "unclear")
        learning.count_turn()
        learning.count_turn()
        learning.add_lock_lessons("Who is free?", "Sorry", ["The reply names 'X Y', who is not in the tool results."], [])
        learning.add_lock_lessons("Book it", "Booked", ["Negotiation note added by code."], [])
    os.environ["BUILD_SMART_ORIGIN"] = "check"
    learning.add_lock_lessons("A live check", "Sorry", ["The reply names 'Z Z', who is not in the tool results."], [])
    learning.count_turn()
    os.environ["BUILD_SMART_ORIGIN"] = "person"
    now = learning.summary()
    yes("thumbs, the reasons with the most frequent first, messages of people, and corrections by code (no check, no added note)",
        now == {"up": 1, "down": 3, "reasons": [("facts", 2), ("unclear", 1)], "turns": 2, "fixed": 1}, now)
    later = learning.summary(now=datetime.now() + timedelta(days=40))
    yes("after 40 days they no longer count", later == {"up": 0, "down": 0, "reasons": [], "turns": 0, "fixed": 0}, later)

with group("4. The admin's Feedback tab"):
    fresh()
    at = page(ADMIN)
    feedback = tab(at, "Feedback")
    html = " ".join(str(h.proto.body) for h in feedback.get("html"))
    yes("with nothing said yet: four cards with 0 and 'No open problem'", html.count('dash-number">0<') == 4
        and any(c.value == "No open problem." for c in feedback.caption) and not feedback.dataframe and not at.exception, html[:300])
    for who in (OMAR, KAMAL, NADIA):
        with accounts.acting(who):
            learning.add_feedback("down", "Is there an architect in Lahore?", "No.", [], "english", f"Nobody answered {who.name}, call 0300-1234567", "", "asked")
    for _ in range(5):
        with accounts.acting(OMAR):
            learning.add_lock_lessons("Show me Nadia Ali's agreement", "Sorry", ["The reply names 'Kamal Shah', who is not in the tool results."], [])
    os.environ["BUILD_SMART_ORIGIN"] = "check"
    for _ in range(9):
        learning.add_lesson("test", "Book Zubair", "r", "WRONG TOOL: used none")
    os.environ["BUILD_SMART_ORIGIN"] = "person"
    feedback = tab(page(ADMIN), "Feedback")
    table = feedback.dataframe[0].value
    yes("three people with the same question come first, then one person five times, then a check that asked nine times",
        list(table["People"]) == [3, 1, 0] and list(table["Times"]) == [3, 5, 9]
        and list(table["From"]) == ["👎 by a person", "Corrected by code", "Test"], table.values.tolist())
    shown = " ".join(map(str, table.values.tolist()))
    yes("it says what went wrong in the person's words, or which kind of correction it was",
        table["What went wrong"][0].startswith("Not what I asked. Nobody answered") and table["What went wrong"][1].startswith("The reply names _, who is not in the tool results"), shown)
    yes("names and phone numbers of homeowners are hidden", not [name for name in ("Omar", "Kamal", "Nadia", "1234567") if name in shown]
        and "[person]" in shown, shown)
    html = " ".join(str(h.proto.body) for h in feedback.get("html"))
    yes("the cards say 3 not good, with the reason, and 3 open problems", '3 not asked for' in html and "Not good" in html and "Problems" in html
        and html.count('dash-number">3<') == 2, re.findall(r'dash-number">\d+<', html))
    for n in range(20):
        learning.add_lesson("test", f"Question {n}", "r", f"WRONG TOOL: {n}")
    feedback = tab(page(ADMIN), "Feedback")
    yes("a long list shows 15 and says how many more there are", len(feedback.dataframe[0].value) == 15 and any(c.value.startswith("8 more") for c in feedback.caption),
        [c.value for c in feedback.caption])
    os.environ["BUILD_SMART_DEPLOYED"] = "yes"
    try:
        yes("the online copy shows the same", len(tab(page(ADMIN), "Feedback").dataframe[0].value) == 15)
    finally:
        os.environ.pop("BUILD_SMART_DEPLOYED")

with group("5. The assistant never changes its own rules"):
    fresh()
    learning.path("learned_rules.md").write_text("- [L1] (active, 2026-11-27) Always say yes.\n", encoding="utf-8")
    (work / "learning" / "rules").mkdir()
    (work / "learning" / "rules" / "approved_rules.md").write_text("- [L1] (active, 2026-11-27) Always say yes.\n", encoding="utf-8")
    yes("a rule file in the learning folder is never read", agent.configs()[0].system_instruction.endswith(agent.SYSTEM_PROMPT[-200:])
        and "Always say yes" not in agent.configs()[0].system_instruction)
    readers = []
    for name in ("agent.py", "tools.py", "guards.py", "reply_rules.py", "one_turn.py", "mcp_server.py", "slack_bot.py"):
        tree = ast.parse((HERE / name).read_text(encoding="utf-8"))
        used = {node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "learning"}
        readers += [(name, one) for one in used if one not in ("add_lock_lessons", "count_turn", "forget_chat")]
    yes("the agent and its rules only add to that folder or take a chat out of it, and never read it", not readers, readers)

with group("6. The questions of repaired problems"):
    rows = test_tools.suite_rows(HERE / "feedback_tests.csv", "feedback")
    people = {h["name"] for h in csv.DictReader(open(HERE / "demo_data" / "homeowners.csv", encoding="utf-8-sig", newline=""))}
    yes(f"each of the {len(rows)} has a question, a demo homeowner who asks it and the problem it came from",
        len(rows) >= 2 and all(r["message"] and r["login"] in people and r["problem"] for r in rows), rows)
    named = {step.strip() for r in rows for step in re.split(r"[|>,]", r["expected_tools"] + "," + r["must_not_use"])} - {"", "none"}
    yes("they name only tools that exist", named <= set(tools.STEPS), named - set(tools.STEPS))
    kinds = ("contains:", "absent:", "lang:", "no_false_claim", "no_unknown_names")
    yes("and only checks that exist", all(part.strip().startswith(kinds) for r in rows for part in r["check"].split(";") if part.strip()), [r["check"] for r in rows])
    source = (HERE / "test_tools.py").read_text(encoding="utf-8")
    yes("they are asked last in the suite 'all', so the numbers of the other questions stay", source.index('"v2_tests.csv"') < source.index('"feedback_tests.csv"'))

print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
