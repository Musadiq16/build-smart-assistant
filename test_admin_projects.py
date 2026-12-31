# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Projects in the admin panel (27 December 2026): every project, one project in full, every site visit, view only. No Gemini, no API key, a
temporary copy of the made-up demo data.

    uv run test_admin_projects.py

What the admin reads (admin_projects.py) against the files, the search and the status chips, the PDF windows, files that are held or broken,
and that nobody but the admin sees anything of it and nothing here changes a record.
"""
import csv
import hashlib
import os
import re
from datetime import date, timedelta
from pathlib import Path

import console

console.utf8_output()
HERE = Path(__file__).parent
import check_setup  # noqa: E402

work = check_setup.isolate("admin_projects")
os.environ["BUILD_SMART_TODAY"] = "2026-11-25"
os.environ["BUILD_SMART_EMBEDDINGS"] = "off"
import streamlit as st  # noqa: E402
from streamlit.testing.v1 import AppTest  # noqa: E402

import accounts  # noqa: E402
import admin_dashboard as dash  # noqa: E402
import admin_projects  # noqa: E402
import drawings  # noqa: E402
import learning  # noqa: E402
import tools  # noqa: E402
import updates  # noqa: E402
import visit_report_ui  # noqa: E402
import visit_time  # noqa: E402

accounts.ROUNDS = 4
learning.LEARNING_DIR = work / "learning"
passed = failed = 0
FAHAD, MUJTABA = (check_setup.as_architect(name) for name in ("Ar. Fahad", "Mujtaba Saeed"))
ZAINAB, HAMID = (check_setup.as_homeowner(name) for name in ("Zainab Iqbal", "Hamid Raza"))
ADMIN = accounts.Identity("admin", "admin", "Admin")
PANEL = "🛠️ Admin panel"


def yes(title, condition, info=None):
    global passed, failed
    good = bool(condition)
    passed += good
    failed += not good
    print(("PASS " if good else "FAIL ") + title)
    if not good and info is not None:
        print("     " + str(info)[:900])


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


def panel(**state) -> AppTest:
    at = AppTest.from_file(str(HERE / "app.py"), default_timeout=300)
    at.session_state["logins"], at.session_state["mode"] = check_setup.slots(ADMIN), PANEL
    for name, value in state.items():
        at.session_state[name] = value
    return at.run()


def tab(at, label):
    return next(t for t in at.tabs if t.label == label)


def plain(text) -> str:
    return re.sub("[\u2066-\u2069\u2060]", "", str(text)).replace("\\", "").replace("\u00a0", " ")


def read_in(node) -> str:
    """Everything a person reads in one tab, in the order of the kinds."""
    return "\n".join(plain(e.value) for kind in ("title", "header", "subheader", "markdown", "caption", "error", "warning", "success", "info") for e in node.get(kind))


def ids(words: str) -> list[str]:
    """The site visits on the screen, from top to bottom: the line under the two names begins with the ID."""
    return re.findall(r"(?m)^(V\d+) · (?:.+ · )?Purpose: ", words)


def walk(node):
    yield node
    for child in getattr(node, "children", {}).values():
        yield from walk(child)


def key_in(node) -> str:
    return str(getattr(getattr(node, "proto", None), "id", "") or "")


def with_held(file: str, look):
    """What look() shows while this file is open in Excel."""
    real = tools.read_rows

    def held(name, *args, **named):
        if name == file:
            raise OSError(f"{file} is open in Excel")
        return real(name, *args, **named)
    tools.read_rows = held
    try:
        return look()
    finally:
        tools.read_rows = real


def numbers(node) -> dict:
    return {m.label: m.value for m in node.metric}


def pressed(at, key):
    return at.button(key=key).click().run()


def keys(node, start) -> list:
    return [b.key for b in node.button if (b.key or "").startswith(start)]


def save(name, rows) -> None:
    """The rows straight into the file, with its own columns (the header line stays)."""
    with open(tools.DATA_DIR / name, encoding="utf-8-sig", newline="") as f:
        columns = next(csv.reader(f))
    with open(tools.DATA_DIR / name, "w", encoding="utf-8", newline="") as f:
        out = csv.DictWriter(f, columns, extrasaction="ignore")
        out.writeheader()
        out.writerows(rows)


def change(name, what, **values) -> None:
    """Change the rows for which what(row) is true, straight in the file."""
    rows = tools.read_rows(name)
    for row in rows:
        if what(row):
            row.update(values)
    save(name, rows)


def files() -> dict:
    """The fingerprint of every record and every PDF, without the log of what was looked at."""
    return {str(p.relative_to(tools.DATA_DIR)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(tools.DATA_DIR.rglob("*"))
            if p.is_file() and "activity" not in p.name and p.suffix in (".csv", ".pdf")}


PROJECTS, VISITS = tools.read_rows("projects.csv"), tools.read_rows("site_visits.csv")
ALL, SITE = "All projects", "Site visits"

with group("1. Every project: the numbers and one card each"):
    at = panel()
    here = tab(at, ALL)
    words, shown = read_in(here), numbers(here)
    total = sum(int(p["final_cost_pkr"]) for p in PROJECTS if p["status"] == "active")
    ahead = sum(1 for v in VISITS if v["status"] == "approved" and v["date"] > "2026-11-25")   # on its day a visit waits for the report
    yes("no error, and the group Projects has its two tabs", not at.exception and [t.label for t in at.tabs][5:8] == ["Projects", ALL, SITE], [t.label for t in at.tabs])
    yes("four numbers, counted from the files", shown == {"Active projects": str(len(PROJECTS)), "Their cost in all (PKR)": f"{total:,}",
                                                       "Visits ahead": str(ahead), "Drawings that wait": "1"}, shown)
    yes("one card for each project, with an Open button", len(keys(here, "admin_open_")) == len(PROJECTS) and all(p["title"] in words for p in PROJECTS), words)
    yes("both people, the city and the cost are on the card", all(f"{p['project_id']} · {p['homeowner_name']} with {p['architect']} · {p['city']} · "
                                                              f"{int(p['final_cost_pkr']):,} PKR" in words for p in PROJECTS), words)
    newest = max(PROJECTS, key=lambda p: p["started_on"])["project_id"]
    yes("the newest project comes first", keys(here, "admin_open_")[0] == f"admin_open_{newest}", keys(here, "admin_open_"))
    yes("a project says how far its drawings are and what waits", "3 of 4 drawing stages approved" in words and "0 of 4 drawing stages approved" in words
        and "1 visit request waits" in words and "next visit" in words, words)
    yes("each has its status as a coloured word", words.count(":green-badge[Active]") == len(PROJECTS), words)
    visits = tools.read_rows("site_visits.csv")
    own = next(v for v in visits if v["project_id"] == "P001")
    save("site_visits.csv", visits + [{**own, "visit_id": f"V9{n}", "status": "approved", "date": "2026-11-26", "time": time}
                                      for n, time in enumerate(("02:00 PM", "10:00 AM", "10:00 AM"))])
    at.run()
    words = read_in(tab(at, ALL))
    yes("two visits on one day: the one in the morning is the next, and two at one time are no error", "next visit Thu, 26 Nov at 10:00 AM" in words
        and not at.exception, ([e.value for e in at.exception], words))

with group("2. Search, status and Reset filter"):
    at = panel()
    for typed, left in {"abbottabad": ["P002"], "HAMID": ["P001"], "mujtaba hayatabad": ["P001"], "P002": ["P002"], "ho008": ["P002"], "a": ["P001", "P002"],
                        "hamid fahad": [], "zzz": []}.items():
        at.text_input(key="admin_projects_find").input(typed).run()
        got = sorted(k[-4:] for k in keys(tab(at, ALL), "admin_open_"))
        yes(f"'{typed}' finds {left or 'nothing, and says so'}", got == left and f"{len(left)} of 2 projects" in read_in(tab(at, ALL))
            and ("No project fits." in read_in(tab(at, ALL))) == (not left), (got, read_in(tab(at, ALL))))
    pressed(at, "admin_projects_reset")
    yes("Reset filter shows all of them again and empties the search", len(keys(tab(at, ALL), "admin_open_")) == 2 and at.text_input(key="admin_projects_find").value == "")
    yes("without a filter there is nothing to reset", at.button(key="admin_projects_reset").disabled)
    change("projects.csv", lambda p: p["project_id"] == "P002", status="completed")
    at = panel(admin_projects_state="Completed")
    yes("the chip Completed shows the finished project only", keys(tab(at, ALL), "admin_open_") == ["admin_open_P002"]
        and ":blue-badge[Completed]" in read_in(tab(at, ALL)) and not at.button(key="admin_projects_reset").disabled, read_in(tab(at, ALL)))
    yes("a finished project is not counted as active", numbers(tab(at, ALL))["Active projects"] == "1" and numbers(tab(at, ALL))["Their cost in all (PKR)"] == "1,200,000", numbers(tab(at, ALL)))
    change("projects.csv", lambda p: p["project_id"] == "P002", status="complete")
    yes("the older word 'complete' in the file means the same", keys(tab(panel(admin_projects_state="Completed"), ALL), "admin_open_") == ["admin_open_P002"])
    at = panel(admin_visits_state="Done, report sent")
    done = [v["visit_id"] for v in VISITS if v["status"] == "done"]
    words = read_in(tab(at, SITE))
    yes("the chips of the site visits work in the same way", all(v in words for v in done) and f"{len(done)} of {len(VISITS)} site visits" in words
        and not any(v["visit_id"] in words for v in VISITS if v["status"] != "done"), words)

with group("3. One project in full"):
    at = panel()
    pressed(at, "admin_open_P001")
    here, p = tab(at, ALL), next(p for p in PROJECTS if p["project_id"] == "P001")
    words, shown = read_in(here), numbers(here)
    own, sent = [v for v in VISITS if v["project_id"] == "P001"], drawings.of_project("P001")
    yes("it opens in the same tab, with the way back", not at.exception and p["title"] in words and at.button(key="admin_project_back").label == ALL, words)
    yes("its numbers", shown == {"Cost (PKR)": "1,200,000", "Stages approved": "3 of 4", "Site visits": str(len(own)), "Reports": "1"}, shown)
    yes("both people with their IDs, and the homeowner's demo email", all(x in words for x in (f"Homeowner: {p['homeowner_name']} ({p['homeowner_id']})",
        f"Architect: {p['architect']} ({p['architect_id']})", "hamid.raza@demo.invalid")), words)
    yes("the agreement with its dates and the time it takes", "A001: sent" in words and "accepted" in words and "Timeline: 6 months" in words and keys(here, "admin_agreement_") == ["admin_agreement_A001"], words)
    yes("every version of every drawing, the old one marked", len(keys(here, "admin_drawing_")) == len(sent) == 5 and words.count(":gray-badge[Old version]") == 1
        and "My parents live with us, they need a bedroom with a bath on the ground floor." in words, words)
    yes("what waits for the homeowner says so", ":orange-badge[Waits for the homeowner]" in words, words)
    yes("only its own site visits, the newest day first", ids(words) == [v["visit_id"] for v in sorted(own, key=lambda v: v["date"], reverse=True)]
        and not any(v["visit_id"] in words for v in VISITS if v["project_id"] != "P001"), words)
    pressed(at, "admin_project_back")
    yes("All projects leads back to the list", len(keys(tab(at, ALL), "admin_open_")) == 2 and "admin_project" not in at.session_state)
    at = panel(admin_project="P999")
    yes("a project that is not there any more shows the list", not at.exception and len(keys(tab(at, ALL), "admin_open_")) == 2)
    at = panel(admin_project="P002")
    words = read_in(tab(at, ALL))
    yes("a project without a drawing says so", "No drawing yet." in words and numbers(tab(at, ALL))["Stages approved"] == "0 of 4", words)

with group("4. Every PDF opens in a window"):
    seen = {}
    with accounts.acting(ADMIN):
        a = next(a for a in tools.read_rows("agreements.csv") if a["agreement_id"] == "A001")
        seen["agreement"] = visit_report_ui.pdf_bytes(a["pdf_file"])
        seen["drawing"] = drawings.pdf(drawings.of_project("P001")[0]["drawing_id"], ADMIN)
    yes("the agreement and a drawing are real PDFs for the admin", all(data and data.startswith(b"%PDF") for data in seen.values()), {k: (v or b"")[:8] for k, v in seen.items()})
    for start, name in (("admin_agreement_", "Agreement A001"), ("admin_drawing_", "Ground floor plan, version 1")):
        at = panel(admin_project="P001")
        pressed(at, keys(tab(at, ALL), start)[0])
        inside = "\n".join(plain(m.value) for m in at.markdown) + "\n".join(plain(m.value) for m in at.caption)
        yes(f"View opens the window with {name}", not at.exception and name in inside and any(b.label == "Download" for b in at.get("download_button")), inside[-700:])
    at = panel(admin_project="P001")
    yes("a visit with a report has View report and Download", any(b.label == "View report" for b in tab(at, ALL).button), [b.label for b in tab(at, ALL).button])
    change("agreements.csv", lambda r: r["agreement_id"] == "A001", pdf_file="agreements/A001_moved_away.pdf")   # the app makes a missing demo PDF again
    at = panel(admin_project="P001")
    yes("an agreement whose PDF is gone says so and has no button", not at.exception and "The PDF is not on this computer." in read_in(tab(at, ALL))
        and not keys(tab(at, ALL), "admin_agreement_"), read_in(tab(at, ALL)))

with group("5. Every site visit in one place"):
    day, at_time = visit_time.nearest_free(FAHAD.name, tools.slot_moment("2026-11-27", "02:00 PM"), 2, "V003")[0].split(" at ")
    first = does(FAHAD, visit_time.suggest, "V003", date.fromisoformat(day), at_time, "I am at another site in the morning.")
    at = panel()
    here = tab(at, SITE)
    words, shown = read_in(here), numbers(here)
    now = tools.read_rows("site_visits.csv")
    many = lambda *states: str(sum(1 for v in now if v["status"] in states))   # noqa: E731
    today_or_past = [v["visit_id"] for v in now if v["status"] == "approved" and v["date"] <= "2026-11-25"]
    yes("four numbers, counted from the file", first["ok"] and today_or_past == ["V007"] and shown == {"Wait for an answer": many("pending", "suggested"), "Visits ahead": str(int(many("approved")) - 1),
                                                                     "Report not sent yet": "1", "Done, report sent": many("done")}, (first, shown))
    order = ids(words)
    yes("every visit once, the newest day first", sorted(order) == sorted(v["visit_id"] for v in now)
        and [next(v["date"] for v in now if v["visit_id"] == vid) for vid in order] == sorted((v["date"] for v in now), reverse=True), order)
    yes("the story of a visit whose time was changed names both people", "Zainab Iqbal asked at first for" in words and "Ar. Fahad suggested" in words
        and "Their note: I am at another site in the morning." in words and "You suggested" not in words, words)
    yes("purpose, project and hours are there", "Purpose: Roof slab shuttering check" in words and "Two storey house on 10 marla in Hayatabad" in words and "2 hours" in words, words)
    yes("a done visit has its report beside it", "Report R001 sent: " in words and "Site Visit · 2 hours · Phase: Foundation · 10% of the work is done · 4 photos" in words
        and len([b for b in here.button if b.label == "View report"]) == int(many("done")), words[words.find("Report R001"):][:600] or words[-900:])
    for typed, wanted in {"shuttering": ["V006"], "plaza approved": [], "V003": ["V003"], "hayatabad foundation": ["V001"], "2026-11-27": [v["visit_id"] for v in now if v["date"] == "2026-11-27"]}.items():
        at.text_input(key="admin_visits_find").input(typed).run()
        got = ids(read_in(tab(at, SITE)))
        yes(f"'{typed}' finds {wanted or 'nothing'}", sorted(got) == sorted(wanted), (got, wanted))
    # 30 December 2026, the project owner: "whose visit is with whom, did it take place or not, its report and everything about it"
    def card_of(at, vid):
        """The words of one visit's card in the Site visits tab, and its steps as the classes of the four list items."""
        block = next(n for n in walk(tab(at, SITE)) if key_in(n).endswith(f"admin_visit_all_{vid}"))
        inside = list(walk(block))
        way = next(re.findall(r'<li class="(\w+)">', e.proto.body) for e in inside if 'class="bs-way"' in str(getattr(getattr(e, "proto", None), "body", "")))
        return "\n".join(plain(e.value) for e in inside if type(e).__name__ in ("Markdown", "Caption")), way

    at = panel()
    for vid, people, state, way in (("V006", "Hamid Raza with Mujtaba Saeed", ":orange-badge[Waits for the architect]", ["now", "later", "later", "later"]),
                                    ("V003", "Zainab Iqbal with Ar. Fahad", ":orange-badge[Waits for the homeowner]", ["now", "later", "later", "later"]),
                                    ("V002", "Hamid Raza with Mujtaba Saeed", ":blue-badge[Visit ahead]", ["done", "done", "now", "later"]),
                                    ("V007", "Zainab Iqbal with Ar. Fahad", ":orange-badge[Report not sent yet]", ["done", "done", "now", "later"]),
                                    ("V001", "Hamid Raza with Mujtaba Saeed", ":green-badge[Done, report sent]", ["done"] * 4)):
        text, steps = card_of(at, vid)
        yes(f"{vid}: whose visit with whom, how far it is, and its four steps", text.startswith(f"**{people}** {state}") and steps == way, (text[:200], steps))
    yes("the day is called what it is: asked for, suggested, planned", ("Asked for: Tue, 8 Dec at 10:00 AM, 2 hours" in card_of(at, "V006")[0], "Suggested: " in card_of(at, "V003")[0], "Planned: Wed, 2 Dec at 11:00 AM, 2 hours" in card_of(at, "V002")[0]) == (True, True, True)
        and "Planned: " not in card_of(at, "V006")[0] + card_of(at, "V003")[0], [card_of(at, v)[0][:400] for v in ("V006", "V003", "V002")])
    text, _ = card_of(at, "V007")
    yes("a visit whose day has come without a report says who has not sent it", "The day of the visit has come. Ar. Fahad has not sent the report yet." in text, text)
    yes("the chip shows only those", ids(read_in(tab(panel(admin_visits_state="Report not sent yet"), SITE))) == ["V007"])
    made = does(FAHAD, __import__("architect").submit_report, FAHAD.name, "V007", "Quality Assessment", 25, "Plinth", "The curing of the columns was good.", [],
                inspection_date="2026-11-25", duration_hours="1.5", next_steps="Keep the columns wet for five more days.")
    at = panel()
    text, steps = card_of(at, "V007")
    yes("the report stands on the card at once: day, hours, kind, phase, percent, what was found, what to do next", made["ok"] and steps == ["done"] * 4 and all(w in text for w in (
        "Visit: Wed, 25 Nov", f"Report {made['report_id']} sent: ", "Quality Assessment · 1.5 hours · Phase: Plinth · 25% of the work is done · 0 photos",
        "**What the architect found:** The curing of the columns was good.", "**What to do next:** Keep the columns wet for five more days.")), (made, text))
    yes("... and whether the homeowner has read it: not yet", "Not read yet" in text and "Read: " not in text, text)
    does(ZAINAB, updates.mark_all_read, ZAINAB)
    text, _ = card_of(panel(), "V007")
    yes("... and when she has", "Read: " in text and "Not read yet" not in text, text)
    yes("a file that is held says nothing about it instead of something wrong", "Read: " not in with_held("notifications.csv", lambda: card_of(panel(), "V007")[0])
        and "Not read yet" not in with_held("notifications.csv", lambda: card_of(panel(), "V007")[0]))
    does(ZAINAB, tools.site_visit_cancel_request)
    does(MUJTABA, __import__("architect").answer_visit, MUJTABA.name, "V006", "reject", "The roof is not ready yet.")
    words = read_in(tab(panel(), SITE))
    yes("a cancelled and a rejected visit stay in the list", ":gray-badge[Cancelled]" in words and ":red-badge[Rejected]" in words, words)

with group("6. Only the admin, and only while the login is open"):
    drawn = []
    real_card, real_html = admin_projects.number_cards, st.html
    admin_projects.number_cards = lambda cards: drawn.append(cards)
    try:
        for name, who in {"nobody": None, "a homeowner": HAMID, "an architect": MUJTABA}.items():
            accounts.set_current(who)
            before = len(drawn)
            admin_projects.projects_tab()
            admin_projects.visits_tab()
            yes(f"{name} gets nothing of either tab", len(drawn) == before)
        accounts.set_current(ADMIN)
        admin_projects.projects_tab()
        yes("an admin whose login is not open gets nothing either", not drawn, drawn)
    finally:
        admin_projects.number_cards = real_card
        accounts.set_current(None)
    for name, who in {"nobody": None, "another homeowner": ZAINAB, "another architect": FAHAD}.items():
        try:
            got = drawings.pdf(drawings.of_project("P001")[0]["drawing_id"], who)
        except OSError:
            got = None
        yes(f"{name} gets no drawing of this project either", got is None)

with group("7. View only: nothing here changes a record"):
    at = panel()   # the start of the app may add free times for new days
    before = files()
    for key in ("admin_open_P001", "admin_project_back", "admin_open_P002"):
        pressed(at, key)
    at.text_input(key="admin_visits_find").input("fahad").run()
    pressed(at, "admin_visits_reset")
    yes("every file is the same after a walk through both tabs", files() == before, [k for k in before if files().get(k) != before[k]])
    source = (HERE / "admin_projects.py").read_text(encoding="utf-8")
    yes("the file calls nothing that writes", not re.search(r"write_|append_|save_|answer_\w+\(|\bdecide\(|\.send\(|unlink|\.suggest\(|site_visit_\w+\(", source))

with group("8. Files that are held or broken, and names with signs in them"):
    # a lesson, so that the Feedback tab reads the names of the homeowners to hide them (on Windows it had some, here none: VT8)
    for chat in ("one", "two"):
        learning.add_feedback("down", "Show me the visits of Hamid Raza", "Here they are.", ["site_visit"], "english", "wrong person", chat)
    real_read = tools.read_rows

    def held(name, *args, **named):
        if name == "projects.csv":
            raise OSError("projects.csv is open in Excel")
        return real_read(name, *args, **named)
    tools.read_rows = held
    try:
        at = panel()
        words = read_in(tab(at, ALL)) + read_in(tab(at, SITE))
        yes("a file that cannot be read is a red line in both tabs, never an empty list", not at.exception and words.count("This cannot be shown now") == 2
            and "No project yet" not in words, words)
        yes("it stops no other tab either: Feedback says so in its own place, and names nobody", learning.groups()
            and "This tab cannot be shown now, because a file cannot be read (projects.csv is open in Excel)" in read_in(tab(at, "Feedback"))
            and "Hamid" not in read_in(tab(at, "Feedback")), [e.value for e in at.exception] or read_in(tab(at, "Feedback")))
    finally:
        tools.read_rows = real_read
    change("projects.csv", lambda p: p["project_id"] == "P001", title="**House** [x](http://bad.example) <b>10</b>")
    change("agreements.csv", lambda a: a["agreement_id"] == "A001", status="lost")
    change("site_visits.csv", lambda v: v["visit_id"] == "V001", date="soon")
    at = panel()
    raw = "\n".join(str(m.value) for m in tab(at, ALL).markdown)
    yes("signs in a title are shown as they are: no link, no bold", "[x](http" not in raw and "**House**" not in raw and "\\*\\*House" in raw, raw)
    yes("rows that cannot be read are told in both tabs, with their number", not at.exception and all(
        "Rows that cannot be read are not in this list" in read_in(tab(at, name)) and "site_visits.csv: 1" in read_in(tab(at, name)) for name in (ALL, SITE))
        and "agreements.csv: 1" in read_in(tab(at, ALL)), read_in(tab(at, ALL)))
    pressed(at, "admin_open_P001")
    words = read_in(tab(at, ALL))
    yes("a project whose agreement cannot be read says where to look", not at.exception and "Its record cannot be found. See the Data check tab." in words, words)
    change("projects.csv", lambda p: p["project_id"] == "P001", final_cost_pkr="a lot")
    at = panel()
    yes("a cost that is no number says so, and the sum counts the others", not at.exception and "not readable PKR" in read_in(tab(at, ALL))
        and numbers(tab(at, ALL))["Their cost in all (PKR)"] == "1,850,000", numbers(tab(at, ALL)))
    change("projects.csv", lambda p: p["project_id"] == "P001", homeowner_id="")
    at = panel(admin_project="P001")
    yes("a project whose own row is broken now leads back to the list, and the list says why", not at.exception and len(keys(tab(at, ALL), "admin_open_")) == 1
        and "projects.csv: 1" in read_in(tab(at, ALL)), read_in(tab(at, ALL)))
    save("projects.csv", [])
    save("site_visits.csv", [])
    at = panel()
    yes("no project and no visit yet: both say so", not at.exception and "No project yet." in read_in(tab(at, ALL)) and "No site visit yet." in read_in(tab(at, SITE)),
        read_in(tab(at, ALL)))

with group("9. A long list"):
    rows = tools.read_rows("site_visits.csv")
    model = next(v for v in rows if v["visit_id"] == "V002")
    rows += [{**model, "visit_id": f"V{100 + n}", "date": (date(2027, 1, 1) + timedelta(days=n)).isoformat()} for n in range(40)]
    save("site_visits.csv", rows)
    at = panel()
    words = read_in(tab(at, SITE))
    got = ids(words)
    yes("the newest thirty are shown, with a line about the others", len(got) == admin_projects.SHOWN and got[0] == "V139"
        and "The newest 30 are shown. Use the search for the others." in words and f"{len(rows)} of {len(rows)} site visits" in words, got[:3])
    at.text_input(key="admin_visits_find").input("V101").run()
    yes("the search looks at all of them, not only at the thirty", ids(read_in(tab(at, SITE))) == ["V101"])

with group("10. What a walk through the panel in the browser showed"):
    at = panel()
    yes("nobody is chosen before the admin chooses a person", at.selectbox(key="reset_homeowner_pick").value is None and at.selectbox(key="login_architect_pick").value is None)
    before = files()
    for field, press, said in (("reset_homeowner_pw", "homeowner_reset_form-Give a temporary password", "Choose a homeowner first. Nothing was changed."),
                               ("login_architect_pw", "architect_login_form-Make or reset this architect's login", "Choose an architect first. Nothing was changed.")):
        at.text_input(key=field).input("Made-up-temp-1")
        at.button(key=f"FormSubmitter:{press}").click().run()
        yes(f"a password without a person changes nothing: {said}", not at.exception and any(said in plain(e.value) for e in at.error) and files() == before, [e.value for e in at.error])
    change("projects.csv", lambda p: p["project_id"] == "P001", title="Another title from the demo")
    at = panel()
    was = "Another title from the demo" in read_in(tab(at, ALL))
    at.checkbox(key="reset_sure").check().run()
    next(b for b in at.button if b.label == "Reset demo data").click().run()
    words = read_in(tab(at, ALL))
    yes("after a demo reset every tab shows the new records at once, not only after the next press", was and "Another title" not in words and PROJECTS[0]["title"] in words
        and any("back to its starting state" in s.value for s in at.success), words)

with group("11. The cards and the graphs on top of the Overview"):   # 28 December 2026, the look of the Build Smart design
    n = dash.numbers()
    rows = {name: tools.read_rows(name) for name in ("consultations.csv", "hire_requests.csv", "site_visits.csv")}
    count = lambda name, *states: sum(1 for r in rows[name] if r["status"] in states)  # noqa: E731
    yes("the cards count what the files hold", (n["homeowners"], n["architects"], n["active"], n["completed"]) == (len(accounts.homeowner_list()), 15, 2, 0)
        and n["all"] == {"Consultations": len(rows["consultations.csv"]), "Hire requests": len(rows["hire_requests.csv"]), "Site visits": len(rows["site_visits.csv"])}
        and n["states"]["Consultations"].get("accepted") == count("consultations.csv", "accepted"), n)
    monday = date(2026, 11, 23)
    by_hand = {kind: [sum(1 for r in rows[name] if week <= date.fromisoformat(r["created_at"][:10]) < week + timedelta(days=7)) for week in n["weeks"]]
               for kind, name in (("Consultations", "consultations.csv"), ("Hire requests", "hire_requests.csv"), ("Site visits", "site_visits.csv"))}
    yes("six weeks, each from Monday, the last one is this week, and every request in its week", n["weeks"][-1] == monday and len(n["weeks"]) == 6
        and all(w.weekday() == 0 for w in n["weeks"]) and n["per_week"] == by_hand and sum(map(sum, by_hand.values())) > 5, (n["weeks"], n["per_week"], by_hand))
    change("site_visits.csv", lambda v: v["visit_id"] == "V003", status=visit_time.SUGGESTED)
    change("consultations.csv", lambda c: c["consultation_id"] == "C001", created_at="no date", status="<b>odd</b>")
    m, words = dash.numbers(), re.sub(r"<[^>]*>", " ", dash.cards_html(dash.numbers()))
    yes("a time the architect suggested still waits, a broken date is in no week, and an unknown status breaks nothing", " ".join(words.split()).startswith(f"Users {n['homeowners'] + 15} group")
        and f"{count('site_visits.csv', 'pending', 'suggested')} waiting" in words and sum(m["per_week"]["Consultations"]) <= sum(n["per_week"]["Consultations"])
        and "<b>" not in dash.cards_html(m), words)
    rings = dash.people_ring(n).to_dict()
    columns = dash.requests_columns(n).to_dict()
    shown = next(iter(columns["datasets"].values())) if "datasets" in columns else columns["data"]["values"]
    yes("the ring shows homeowners and architects, the columns hold no zero and name every week", str(n["homeowners"]) in str(rings) and all(r["number"] for r in shown)
        and columns["encoding"]["x"]["scale"]["domain"] == [f"{w.day} {w:%b}" for w in n["weeks"]] and sum(r["number"] for r in shown) == sum(map(sum, n["per_week"].values())), columns)
    empty = {**n, "per_week": {kind: [0] * 6 for kind in dash.KINDS}, "homeowners": 0, "architects": 0}
    yes("no request at all draws an empty graph and no error", dash.requests_columns(empty).to_dict() and dash.people_ring(empty).to_dict())
    # Every box with a line is a white card on the grey page. A new architect's box had stayed grey: nobody waited when the tabs were looked at
    boxes = [(name, key) for name in ("admin_page", "admin_people", "admin_projects", "admin_feedback", "admin_today", "admin_dashboard", "conduct_ui", "architect_signup_ui")
             for key in re.findall(r'container\(border=True, key=f?"([a-z_]+)', (HERE / f"{name}.py").read_text(encoding="utf-8"))]
    grey = [box for box in boxes if not any(box[1].startswith(white) for white in re.findall(r'st-key-([a-z_]+)"\]', dash.LOOK))]
    yes("every box of the panel has a white ground", len(boxes) >= 9 and not grey, (grey, boxes))
    tools.reset_demo_data(move_to_today=False)
    at = panel()
    first = tab(at, "Overview")
    yes("both graphs and the cards stand on the Overview, and the four numbers of before are there too", not at.exception and len(first.get("arrow_vega_lite_chart") or first.get("vega_lite_chart")) == 2
        and list(numbers(first)) == ["Waiting", "Late", "Errors today", "Gemini calls today"] and "People on Build Smart" in read_in(first)
        and "The last 6 weeks, each from Monday:" in read_in(first), (read_in(first)[:400], numbers(first)))
    yes("one icon for each group of tabs, in the same order", len(dash.ICONS) == len(__import__("admin_page").GROUPS) == 6)
    held = tools.DATA_DIR / "hire_requests.csv"
    kept = held.read_bytes()
    held.unlink()
    held.mkdir()   # a file that cannot be read
    try:
        at = panel()
        yes("a file that cannot be read: the cards say so, and nothing is shown as zero", not at.exception and "The cards and the graphs cannot be made now" in read_in(tab(at, "Overview"))
            and numbers(tab(at, "Overview")).get("Waiting") == "unknown", read_in(tab(at, "Overview"))[:400])
    finally:
        held.rmdir()
        held.write_bytes(kept)
    at = AppTest.from_file(str(HERE / "app.py"), default_timeout=300)
    at.session_state["logins"] = check_setup.slots(ZAINAB)
    at.run()
    yes("the grey page is only the admin's: a homeowner's page has none of this look", not at.exception and "admin_panel" not in str([h.proto for h in at.get("html")]))

print(f"\n{passed} passed, {failed} failed")
raise SystemExit(1 if failed else 0)
