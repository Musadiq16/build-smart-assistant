# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Random presses on all three sides of the page: no press may end in an error page, or in a page that never comes to rest.

    uv run random_presses.py            two minutes, another way every time
    uv run random_presses.py 14 12      fourteen minutes with seed 12: the same presses in the same order again

A check with a fixed way finds only what somebody thought of. This one takes a person, opens the page, writes or chooses
something now and then, and presses any button. The demo data is a temporary copy, and a pretend model answers.
It is not in check_all.py, because it goes another way every time.
"""
import os
import random
import re
import sys
import time
import traceback
from datetime import timedelta
from pathlib import Path

import console

console.utf8_output()
import check_setup

MINUTES = float(sys.argv[1]) if len(sys.argv) > 1 else 2.0
SEED = int(sys.argv[2]) if len(sys.argv) > 2 else random.SystemRandom().randint(1, 9999)
WORK = check_setup.isolate(f"random_presses_{SEED}")
os.environ.update(BUILD_SMART_TODAY="2026-11-25", BUILD_SMART_TEST_NO_BURST="1", BUILD_SMART_EMBEDDINGS="off", GEMINI_API_KEY="", ADMIN_USERNAME="admin")

from google.genai import types
from streamlit.testing.v1 import AppTest

import accounts
import learning
import tools

learning.LEARNING_DIR = WORK / "learning"
SIDES = {"homeowner": "🏠 Homeowner chat", "architect": "📐 Architect side (demo)", "admin": "🛠️ Admin panel"}
TABS = ["Requests", "Drawings", "Site visit reports", "My portfolio"]
WORDS = ["Please check the steel.", "Column size matches the drawing.", "400000", "", "**bold** <b>x</b> $5", "چھت چیک کریں", "a" * 440, "House on 5 marla"]
SENTENCES = ["What is the status of my project?", "Mere project ka status kya hai?", "I cannot come to my meeting", "Meri meeting kisi aur din rakh dein", "میں سائٹ وزٹ پر نہیں آ سکتا", "I can't make it to the site visit",
             "Keep the old time", "Show my consultations", "Show my site visits", "Has my drawing come?", "Show my agreement", "Yes", "No", "10 AM"]
# What leaves the page, or changes the data or a password of everybody
LEAVE_OUT = re.compile(r"Log out|Reset demo data|Download|reset_|new_password|temporary password|make or reset", re.I)
# Some fields show a long text and keep a short value: these are the values
SHORT_VALUES = {"a_months": lambda: R.randint(1, 36), "a_building": lambda: R.choice(["house", "commercial", "renovation"]), "r_hours": lambda: R.choice(["1", "2", "3.5"])}
R = random.Random(SEED)


class PretendGemini:
    """Says the same harmless sentence to everything."""

    def __init__(self):
        self.models = self

    def generate_content(self, model, contents, config):
        part = types.Part(text="Here it is.")
        return types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(role="model", parts=[part]))])


def fresh_data() -> None:
    tools.reset_demo_data(move_to_today=False)


def open_page(who):
    """The page of this person, sometimes on a later day, and for an architect sometimes on another tab."""
    page = AppTest.from_file(str(Path(__file__).with_name("app.py")), default_timeout=120)
    page.session_state["test_client"] = PretendGemini()
    page.session_state["logins"] = check_setup.slots(who)
    page.session_state["mode"] = SIDES[who.role]
    page.run()
    if R.random() < .4:
        page.session_state["demo_day"] = (tools.today() + timedelta(days=R.randint(0, 16))).isoformat()
        page.run()
    if who.role == "architect" and R.random() < .3:
        page.session_state["architect_tab_next"] = R.choice(TABS)
        page.run()
    return page


def write(page, way: list) -> None:
    """Now and then words, a number or a day stand in the fields before the press."""
    for field in [*page.text_input, *page.text_area]:
        private = "password" in (field.label or "").lower() or "find" in str(field.key)
        if not field.disabled and not private and R.random() < .35:
            field.set_value(R.choice(WORDS))
            way.append(f"write {field.key}")
    for field in page.number_input:
        if not field.disabled and R.random() < .5:
            low, high = field.min if field.min is not None else 0, field.max if field.max is not None else 100
            field.set_value(type(low)(R.choice([low, high, min(high, max(low, 35 if high <= 100 else 480000))])))
            way.append(f"number {field.key} = {field.value}")
    for field in page.date_input:
        if not field.disabled and not isinstance(field.value, (list, tuple)) and R.random() < .3:
            day = tools.today() + timedelta(days=R.randint(-3, 20))
            if (field.min is None or day >= field.min) and (field.max is None or day <= field.max):
                field.set_value(day)
                way.append(f"day {field.key} = {day}")


def choose(page, way: list) -> None:
    """Now and then something is chosen in a list."""
    lists = [field for field in page.selectbox if not field.disabled and field.options and "pick" not in str(field.key)]
    if not lists or R.random() >= .5:
        return
    field = R.choice(lists)
    short = next((name for name in SHORT_VALUES if str(field.key).startswith(name)), "")
    if short:
        value = SHORT_VALUES[short]()
    elif str(field.key).startswith(("r_type", "r_phase", "visit_at")):
        value = R.choice(field.options)
        if str(field.key).startswith("visit_at") and value[1] == ":":
            value = f"0{value}"   # the list shows 9:00 AM and keeps 09:00 AM
    else:
        return
    field.set_value(value)
    way.append(f"choose {field.key} = {value}")
    page.run()


def tap(page, way: list) -> None:
    """Now and then a homeowner goes to another page, or takes a day or a time from the rows of buttons (31 December 2026)."""
    rows = [g for g in page.get("button_group") if not g.disabled and str(g.key).startswith(("home_page", "pick_day_", "pick_time_"))]
    if not rows or R.random() >= .45:
        return
    row = R.choice(rows)
    days = [(tools.today() + timedelta(days=n)).isoformat() for n in range(45)]
    clocks = [f"{hour:02}:00 {half}" for hour, half in [(9, "AM"), (10, "AM"), (11, "AM"), (12, "PM"), (1, "PM"), (2, "PM"), (3, "PM"), (4, "PM"), (5, "PM"), (6, "PM")]]
    known = ["chat", "status", "drawings"] if row.key == "home_page" else days if str(row.key).startswith("pick_day_") else clocks
    named = lambda value: re.sub(r"^:material/\w+: ", "", str(row.format_func(value)))   # noqa: E731  (Streamlit keeps the icon apart from the name)
    there = [value for value in known if named(value) in row.options]
    if there:
        value = R.choice(there)
        way.append(f"tap {row.key} = {value}")
        row.set_value(value)
        page.run()


def say(page, who, way: list) -> None:
    """Now and then a homeowner writes a message. The pretend model has one answer for everything, so what comes is the work of the code."""
    if who.role == "homeowner" and page.chat_input and not page.chat_input[0].disabled and R.random() < .25:
        text = R.choice(SENTENCES)
        way.append(f"say '{text}'")
        page.chat_input[0].set_value(text).run()


def kind(button) -> tuple:
    """The same button on another card is the same kind."""
    return tuple(str(button.key).split("_")[:2])


def visit(who, seen: set, way: list) -> tuple:
    """One person opens the page and presses 4 to 22 buttons: (the page, how often it ran)."""
    page, runs = open_page(who), 1
    for _ in range(R.randint(4, 22)):
        if page.exception:
            break
        choose(page, way)
        tap(page, way)
        say(page, who, way)
        write(page, way)
        if page.exception:
            break
        buttons = [b for b in page.button if not b.disabled and not LEAVE_OUT.search(f"{b.label} {b.key}")]
        if not buttons:
            break
        never_pressed = [b for b in buttons if kind(b) not in seen]
        chosen = [b for b in buttons if str(b.key).startswith("pick_go_")]   # a time is chosen: most people take it then
        button = R.choice(chosen if chosen and R.random() < .6 else never_pressed if never_pressed and R.random() < .5 else buttons)
        seen.add(kind(button))
        way.append(f"press {button.key} '{button.label}'")
        button.click().run()
        runs += 1
    return page, runs


def main() -> int:
    fresh_data()
    architects = [check_setup.as_architect(a["architect"]) for a in accounts.roster()]
    owners = [accounts.Identity("homeowner", h["homeowner_id"], h["name"]) for h in accounts.homeowner_list()]
    busy = [a for a in architects if a.id in ("AR001", "AR003", "AR008", "AR011", "AR014", "AR015")]
    with_work = [o for o in owners if o.id in ("HO001", "HO005", "HO006", "HO008")]
    admin = accounts.Identity("admin", "admin", "admin")
    print(f"Random presses for {MINUTES:g} minutes, seed {SEED} ...")
    end, runs, errors, seen = time.time() + MINUTES * 60, 0, 0, set()
    while time.time() < end:
        if R.random() < .15:
            fresh_data()
        who = R.choice([R.choice(busy), R.choice(busy), R.choice(with_work), R.choice(with_work), R.choice(architects), R.choice(owners), admin])
        way, said = [f"{who.role} {who.name}"], ""
        try:
            page, times = visit(who, seen, way)
            runs += times
            if page.exception:
                first = page.exception[0]
                said = "\n      ".join([str(first.message)[:400], *(str(line)[:260] for line in first.stack_trace[-5:])])
        except Exception:  # noqa: BLE001 (also a page that never comes to rest ends here, after 120 seconds)
            said = traceback.format_exc()[-900:]
        if said:
            errors += 1
            print("ERROR after:\n   " + "\n   ".join(way[-14:]) + f"\n   -> {said}")
            fresh_data()
    print(f"RANDOM PRESSES: {runs} page runs, {len(seen)} kinds of buttons, {errors} errors (seed {SEED})")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
