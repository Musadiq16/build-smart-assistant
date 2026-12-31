# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
The site visit report as in the Build Smart design: draft, submit, list, view (27 December 2026). No Gemini, no API key, a temporary copy
of the made-up demo data.

    uv run test_visit_reports.py

The architect starts a report on the day of the visit, keeps it as a draft that only they can see, and sends it later. The homeowner gets
an update that opens the report, looks at the PDF in a window and downloads it. A visit has one card from the request to the report, and the
architect looks at the PDF before it is sent. And what the architect checks on a visit comes only from the person, never from Gemini
(visit_facts.py).
"""
import io
import json
import os
import re
import sys
from datetime import date, timedelta
from pathlib import Path

import console

console.utf8_output()
HERE = Path(__file__).parent
import check_setup  # noqa: E402

work = check_setup.isolate("visit_reports")
os.environ["BUILD_SMART_TODAY"] = "2026-11-25"
os.environ["BUILD_SMART_TEST_NO_BURST"] = "1"
os.environ["GEMINI_API_KEY"] = "pretend-key-never-sent"
import limits  # noqa: E402
for limit_name in limits.SETTING_NAMES:
    os.environ[limit_name] = "1000000"

from google.genai import types  # noqa: E402
from PIL import Image  # noqa: E402
from streamlit.testing.v1 import AppTest  # noqa: E402

import accounts  # noqa: E402
import agent  # noqa: E402
import architect  # noqa: E402
import learning  # noqa: E402
import open_update  # noqa: E402
import pdf_window  # noqa: E402
import project_steps  # noqa: E402
import report_drafts  # noqa: E402
import safe_files  # noqa: E402
import tools  # noqa: E402
import updates  # noqa: E402
import visit_facts  # noqa: E402
import visit_report_ui  # noqa: E402

accounts.ROUNDS = 4
learning.LEARNING_DIR = work / "learning"
passed = failed = 0
FAHAD, MUJTABA = check_setup.as_architect("Ar. Fahad"), check_setup.as_architect("Mujtaba Saeed")
ZAINAB, HAMID = check_setup.as_homeowner("Zainab Iqbal"), check_setup.as_homeowner("Hamid Raza")
ADMIN = accounts.Identity("admin", "admin", "Admin")
TODAY_VISIT, NEXT_VISIT = "V007", "V002"   # Fahad and Zainab on the story's own day, Mujtaba and Hamid a week later
SIDE = "📐 Architect side (demo)"
NOTES = "Column steel matches the approved drawing. Two stirrups were moved."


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


def photo(colour=(200, 90, 40), kind="JPEG") -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (640, 480), colour).save(out, kind)
    return out.getvalue()


def draft(who=FAHAD, visit=TODAY_VISIT, kind="Progress Inspection", pct=20, phase="Structural Work", notes=NOTES, keep=(), new=()) -> dict:
    return does(who, report_drafts.save, "", visit, kind, pct, phase, notes, keep, new)


def draft_of(who=FAHAD, visit=TODAY_VISIT):
    return does(who, report_drafts.of, visit)


def files() -> list[str]:
    folder = tools.FILES_DIR / report_drafts.FOLDER
    return sorted(p.name for p in folder.iterdir()) if folder.is_dir() else []


with group("1. Who can keep a draft, and when"):
    done = draft()
    yes("the architect of the visit, from its day on", done["ok"] and draft_of()["observations"] == NOTES and draft_of()["completed_work_pct"] == "20", done)
    tries = {"another architect": draft(MUJTABA), "the homeowner": draft(ZAINAB), "the admin": draft(ADMIN), "nobody": draft(None),
             "before the day": draft(MUJTABA, NEXT_VISIT), "a visit that waits for an answer": draft(visit="V003"),
             "a visit with a report": draft(visit="V005"), "an unknown visit": draft(visit="V999")}
    yes("nobody else, not before the day, not for a visit that is not approved or has its report", not any(t["ok"] for t in tries.values()), tries)
    yes("before the day it says when", "The visit is on 2026-12-02" in tries["before the day"]["error"])
    yes("a draft belongs to its architect only", draft_of(MUJTABA) is None and draft_of(ZAINAB) is None and draft_of(ADMIN) is None and draft_of(None) is None)
    seen = json.dumps(does(ZAINAB, tools.site_visit_list), ensure_ascii=False)
    yes("the homeowner and the assistant read nothing of it: the report is not there yet", NOTES not in seen and "no report yet" in seen
        and not [n for n in updates.feed(ZAINAB) if TODAY_VISIT in json.dumps(n)])
    log = (work / "data" / "activity_log.csv").read_text(encoding="utf-8-sig")
    yes("the activity log says that a draft was saved, never its words", "save_report_draft" in log and "stirrups" not in log)

with group("2. What a draft keeps"):
    yes("a draft may be empty, a report may not", draft(notes="")["ok"] and not does(FAHAD, architect.submit_report, "", TODAY_VISIT, "Site Visit", 0, "Foundation", " ")["ok"])
    wrong = [draft(kind="Letter"), draft(pct=101), draft(pct="many"), draft(phase="Roof party"), draft(notes="x" * 451)]
    yes("a wrong field is refused in plain words, and the draft before it stays", not any(w["ok"] for w in wrong) and draft_of()["observations"] == "", wrong)
    again = draft(notes="A second try.", pct=35, phase="Brickwork")
    yes("saving again replaces it: one draft for each visit", again["ok"] and draft_of()["phase"] == "Brickwork"
        and len(accounts._read(report_drafts.FILE)) == 1, accounts._read(report_drafts.FILE))
    first = draft(new=[("site one.jpg", photo()), ("two.PNG", photo((10, 80, 10), "PNG"))])
    names = [p.name for p in report_drafts.photos(draft_of())]
    yes("photos are kept with names of our own", first["ok"] and names == ["V007_1.jpg", "V007_2.png"] == files(), (first, names))
    second = draft(keep=["V007_2.png"], new=[("three.jpeg", photo((1, 1, 90)))])
    yes("a photo that is taken out goes, a new one never takes the name of an old one", second["ok"] and files() == ["V007_2.png", "V007_3.jpeg"], files())
    many = draft(keep=files(), new=[(f"{n}.jpg", photo()) for n in range(5)])
    bad = [draft(keep=files(), new=[("letter.pdf", b"%PDF")]), draft(keep=files(), new=[("broken.jpg", b"no photo")])]
    yes("more than 6 photos, another file or a broken photo: refused, and nothing changes", not many["ok"] and "at most 6" in many["error"]
        and not any(b["ok"] for b in bad) and files() == ["V007_2.png", "V007_3.jpeg"], (many, bad))
    strange = draft(keep=["../../data/homeowners.csv", "V002_1.jpg"])
    yes("a name that is no photo of this draft is never kept or opened", strange["ok"] and files() == [] and report_drafts.photos({"photo_files": "../x.jpg;V007_1.exe"}) == [], strange)

with group("3. A draft that cannot be saved"):
    draft(new=[("one.jpg", photo())])
    before = (accounts._read(report_drafts.FILE), files())
    real = accounts._write, safe_files.write_bytes

    def held(*args, **named):
        raise PermissionError(13, "Permission denied", str(work / "data" / report_drafts.FILE))
    accounts._write = held
    try:
        refused = draft(notes="Changed.", keep=[], new=[("two.jpg", photo())])
    finally:
        accounts._write = real[0]
    yes("the file is open in Excel: a plain sentence, and the draft and its photos are as before", not refused["ok"]
        and "report_drafts.csv is open in another program" in refused["error"] and (accounts._read(report_drafts.FILE), files()) == before, refused)
    safe_files.write_bytes = held
    try:
        refused = draft(notes="Changed.", keep=files(), new=[("two.jpg", photo())])
    finally:
        safe_files.write_bytes = real[1]
    yes("a photo cannot be written: the same", not refused["ok"] and (accounts._read(report_drafts.FILE), files()) == before, refused)

with group("4. The report itself"):
    draft(new=[("one.jpg", photo()), ("two.jpg", photo((0, 90, 160)))])
    kept = [(p.name, p.read_bytes()) for p in report_drafts.photos(draft_of())]
    done = does(FAHAD, architect.submit_report, "", TODAY_VISIT, "Progress Inspection", 20, "Structural Work", NOTES, kept + [("new.png", photo((5, 5, 5), "PNG"))])
    row = tools.read_rows("site_visit_reports.csv")[-1]
    yes("it is sent with the photos of the draft and the new one", done["ok"] and row["photos"] == "3" and all((tools.FILES_DIR / f).is_file() for f in row["photo_files"].split(";"))
        and tools.pdf_file(row["pdf_file"]) is not None, (done, row))
    yes("the draft and its photos are gone", draft_of() is None and files() == [] and accounts._read(report_drafts.FILE) == [])
    line = next(n for n in updates.feed(ZAINAB) if n.get("event") == "report_sent" and n["unread"] and updates.values_of(n)["vid"] == TODAY_VISIT)
    yes("the homeowner gets an update with the architect's name, in three languages", updates.text(line, "english") == "Ar. Fahad sent you the report of your site visit on 2026-11-25."
        and "Ar. Fahad ne aap ko" in updates.text(line, "roman_urdu") and "رپورٹ بھیج دی ہے" in updates.text(line, "urdu_script"), line)
    opened = open_update.for_homeowner(ZAINAB, *open_update.place(line))
    shown = tools.pdfs_shown(opened["events"], opened["text"])
    yes("Open leads to the report: one line with its state, and this PDF only", opened["text"].startswith("The report of your site visit with Ar. Fahad on 2026-11-25 is ready") and [p["path"].name for p in shown] == ["R003_Zainab_Iqbal.pdf"], opened["text"])
    yes("without What to do next nothing speaks of it", "What to do next" not in opened["text"] and "what_to_do_next" not in opened["events"][0]["result"]["visits"][0]["report"])
    second = [does(FAHAD, architect.submit_report, "", TODAY_VISIT, "Site Visit", 5, "Foundation", "Again."), draft()]
    yes("a second report for the same visit is refused, a draft too", not any(s["ok"] for s in second) and all("V007 is done" in s["error"] for s in second), second)
    steps = does(ZAINAB, lambda: project_steps.five_steps(project_steps.records_of(ZAINAB), "english"))["steps"]
    yes("Your project keeps the visit that waits as the next step", steps[4]["report"] == "" and "Waiting for" in steps[4]["line"], steps[4])
    does(FAHAD, architect.answer_visit, "", "V003", "reject", "I am away that day.")

with group("5. The demo"):
    old = next(n for n in updates.feed(ZAINAB) if n.get("event") == "report_sent")
    yes("the report of the demo story has an update that opens it, in the person's language", open_update.place(old) == (open_update.VISIT, "V005")
        and "on 2026-11-08 is ready" in open_update.for_homeowner(ZAINAB, *open_update.place(old))["text"] and "رپورٹ" in updates.text(old, "urdu_script")
        and updates.text(old) == old["message"] == "Ar. Fahad sent you the report of your site visit on 2026-11-08.", old)
    older = {**old, "params": json.dumps({k: v for k, v in updates.values_of(old).items() if k != "day"})}
    yes("an update from before this day has no day in it, and no number either", [updates.text(older, one) for one in updates.LANGUAGES] == ["Ar. Fahad sent you the report of your site visit.",
        "Ar. Fahad ne aap ko site visit ki report bhej di hai.", "\u2068Ar. Fahad\u2069 نے آپ کو سائٹ وزٹ کی رپورٹ بھیج دی ہے۔"], [updates.text(older, one) for one in updates.LANGUAGES])
    mark = tools.demo_fingerprint()
    draft(new=[("one.jpg", photo())])
    yes("a draft is a change of the demo", tools.demo_fingerprint() != mark)
    told = " ".join(tools.reset_demo_data(move_to_today=False))
    yes("a reset takes it out with its photos", "1 draft of a site visit report" in told and files() == [] and draft_of() is None and tools.demo_fingerprint() == mark, told)
    del os.environ["BUILD_SMART_TODAY"]
    tools.reset_demo_data(move_to_today=True)
    day = {v["visit_id"]: v["date"] for v in tools.read_rows("site_visits.csv")}
    yes("after a reset one approved visit is today, so the form can be shown at once", day[TODAY_VISIT] == date.today().isoformat() and day[NEXT_VISIT] == (date.today() + timedelta(days=7)).isoformat(), day)
    os.environ["BUILD_SMART_TODAY"] = "2026-11-25"


# ---------- the pages ----------
def app(logins: dict, screen: str = "", **state) -> AppTest:
    at = AppTest.from_file(str(HERE / "app.py"), default_timeout=300)
    at.session_state["logins"] = logins
    if screen:
        at.session_state["mode"] = screen
    for key, value in state.items():
        at.session_state[key] = value
    return at.run()


def texts(at) -> str:
    found = "\n".join(str(e.value) for kind in ("title", "header", "subheader", "markdown", "caption", "error", "warning", "success", "info") for e in at.get(kind))
    return found.replace("\\", "").replace("\u2060", "").replace("\u00a0", " ")


def has(at, key) -> bool:
    return any(b.key == key for b in at.button)


def way(at) -> list[str]:
    """The steps line of every visit card, as "done done now later"."""
    return [" ".join(re.findall(r'<li class="(\w+)">', h.proto.body)) for h in at.get("html") if '<ol class="bs-way"' in h.proto.body]


def write_report(at, vid: str, then: str = "Check the report", **fields):
    """Create site visit report, the fields, and one of the three buttons of the form."""
    if not any(e.key == f"r_notes_{vid}" for e in at.text_area):
        at.button(key=f"report_create_{vid}").click().run()
    for name, value in fields.items():
        kind = {"type": at.selectbox, "phase": at.selectbox, "hours": at.selectbox, "pct": at.number_input, "notes": at.text_area, "next": at.text_area}[name]
        kind(key=f"r_{name}_{vid}").set_value(value)
    return at.button(key=f"FormSubmitter:report_{vid}-{then}").click().run()


def send_it(at, vid: str, who, looked_at=None):
    """The press on Send in the window. AppTest runs the whole page for a press, and a window belongs only to the run that opened it, so what its
    button does (visit_report_ui.check) is done here: the draft that was looked at is sent in the next run. The browser test presses it."""
    assert has(at, f"report_send_{vid}")
    at.session_state[visit_report_ui.SEND] = looked_at or draft_of(who, vid)
    return at.run()


with group("6. The architect's page: one card from the request to the report"):
    ahead = app(check_setup.slots(MUJTABA), SIDE)
    yes("an approved visit before its day: the plan, the steps, and one clear button", "Site visits (2)" in texts(ahead) and "V002 · Hamid Raza · Wed, 2 Dec at 11:00 AM, 2 hours" in texts(ahead)
        and way(ahead) == ["now later later later", "done done now later"] and ahead.button(key="report_create_V002").label == "Create site visit report"
        and "When you have been at the site, create the report here." in texts(ahead) and not ahead.exception, (way(ahead), texts(ahead)[-600:]))
    at = app(check_setup.slots(FAHAD), SIDE)
    yes("on the day the card says who waits", f"The day of the visit has come. Zainab Iqbal waits for your report." in texts(at) and has(at, f"report_create_{TODAY_VISIT}")
        and not any((t.key or "").startswith("r_") for t in at.text_area), texts(at)[-500:])
    at.button(key=f"report_create_{TODAY_VISIT}").click().run()
    parts = [m.value for m in at.markdown if ":blue-badge[" in m.value]
    yes("the form stands on the same card in three parts, with the three buttons under it", parts == [":blue-badge[1] **The visit**", ":blue-badge[2] **What you found**", ":blue-badge[3] **Photos**"]
        and [b.label for b in at.button if (b.key or "").startswith("FormSubmitter:report_")] == ["Check the report", "Save draft", "Go back"] and not has(at, f"report_create_{TODAY_VISIT}"), parts)
    yes("it begins with the percent and the phase of the last report of this project, and says so", at.number_input(key=f"r_pct_{TODAY_VISIT}").value == 12 and at.selectbox(key=f"r_phase_{TODAY_VISIT}").value == "Plinth"
        and "In your last report, Sun, 8 Nov: 12%, Plinth." in texts(at), at.number_input(key=f"r_pct_{TODAY_VISIT}").value)
    write_report(at, TODAY_VISIT, "Save draft", type="Quality Assessment", pct=25, notes="Half of the columns are checked.")
    yes("a saved draft is said, marked and dated, and its form closes", "The draft of the report for visit V007 is saved. Only you can see it." in texts(at)
        and "Your draft was saved: " in texts(at) and ":orange-badge[Draft]" in texts(at) and at.button(key=f"report_create_{TODAY_VISIT}").label == "Go on with the report" and not at.exception, texts(at)[-500:])
    fresh = app(check_setup.slots(FAHAD), SIDE)
    numbers = {m.label: m.value for m in fresh.metric}
    yes("the list counts the sent reports, the ones to write and the drafts", numbers == {"Reports sent": "1", "To write": "1", "Drafts": "1"}, numbers)
    yes("it shows the sent report with View and Download, and the draft with Go on with the report", has(fresh, "report_view_mine_R002") and fresh.button(key=f"report_go_on_{TODAY_VISIT}").label == "Go on with the report"
        and any(b.key == "report_pdf_mine_R002" for b in fresh.get("download_button")) and "12% of the work is done" in texts(fresh) and "Shop and office plaza in Abbottabad" in texts(fresh), texts(fresh)[-900:])
    fresh.button(key=f"report_go_on_{TODAY_VISIT}").click().run()
    yes("it leads to the open form on the Requests tab, with what was written", fresh.session_state["architect_tab"] == "Requests" and "Opened from Site visit reports" in texts(fresh)
        and fresh.selectbox(key=f"r_type_{TODAY_VISIT}").value == "Quality Assessment" and fresh.number_input(key=f"r_pct_{TODAY_VISIT}").value == 25
        and fresh.text_area(key=f"r_notes_{TODAY_VISIT}").value == "Half of the columns are checked." and not fresh.exception, texts(fresh)[:400])
    write_report(fresh, TODAY_VISIT, notes="")
    yes("a report without its notes is refused on its card, the form stays open, and nothing is sent", "Write the observations and notes" in texts(fresh) and any(t.key == f"r_notes_{TODAY_VISIT}" for t in fresh.text_area)
        and not has(fresh, f"report_send_{TODAY_VISIT}") and len(tools.read_rows("site_visit_reports.csv")) == 2)
    write_report(fresh, TODAY_VISIT, notes=NOTES, next="Keep the columns wet for 7 days.")
    yes("Check the report shows the PDF first: nothing is sent, and what was written is kept as the draft", "This is what Zainab Iqbal gets. Nothing is sent yet." in texts(fresh) and has(fresh, f"report_send_{TODAY_VISIT}")
        and len(tools.read_rows("site_visit_reports.csv")) == 2 and draft_of()["observations"] == NOTES and draft_of()["next_steps"] == "Keep the columns wet for 7 days." and not fresh.exception, texts(fresh)[:300])
    fresh.run()   # the window is closed: Change something, or its cross
    yes("Change something leads back to the filled form", fresh.text_area(key=f"r_notes_{TODAY_VISIT}").value == NOTES and not has(fresh, f"report_send_{TODAY_VISIT}") and not fresh.exception)
    write_report(fresh, TODAY_VISIT)
    before = draft_of()
    does(FAHAD, report_drafts.save, "", TODAY_VISIT, "Site Visit", 30, "Plinth", "Another text.", (), (), "2026-11-25", "2")   # in another tab
    send_it(fresh, TODAY_VISIT, FAHAD, before)
    yes("a draft that changed after the look is not sent", "changed meanwhile. Nothing was sent." in texts(fresh) and len(tools.read_rows("site_visit_reports.csv")) == 2, texts(fresh)[:300])
    write_report(fresh, TODAY_VISIT, pct=10, notes=NOTES, next="Keep the columns wet for 7 days.")
    yes("less work than in the last report: the window says it", "10% is less than in your last report (12%)." in texts(fresh), texts(fresh)[:300])
    fresh.run()
    write_report(fresh, TODAY_VISIT, pct=25)
    send_it(fresh, TODAY_VISIT, FAHAD)
    row = tools.read_rows("site_visit_reports.csv")[-1]
    yes("sent: the card stays in its place, all four steps are green, and the report can be opened there", "is sent to Zainab Iqbal" in texts(fresh) and "done done done done" in way(fresh) and has(fresh, "report_view_card_R003")
        and {m.label: m.value for m in fresh.metric} == {"Reports sent": "2", "To write": "0", "Drafts": "0"} and not fresh.exception, (way(fresh), texts(fresh)[:300]))
    yes("the row has what the architect looked at", (row["completed_work_pct"], row["observations"], row["next_steps"]) == ("25", NOTES, "Keep the columns wet for 7 days."), row)
    fresh.button(key="report_view_card_R003").click().run()
    yes("View report opens the PDF in a window with its Download", any(b.key == "pdf_window_download" for b in fresh.get("download_button")) and "Site visit report R003" in texts(fresh) and not fresh.exception)
    again = app(check_setup.slots(FAHAD), SIDE)
    yes("after a new login the finished visit is only in the list of reports", TODAY_VISIT not in " ".join(m.value for m in again.markdown if m.value.startswith("**V")) and has(again, "report_view_mine_R003"))
    new = app(check_setup.slots(check_setup.as_architect("Areeba Ahmad")), SIDE)
    yes("an architect with no report reads what comes", "No report yet. When you have approved a site visit, you create its report here or under Requests." in texts(new) and not new.exception)
    back = app(check_setup.slots(MUJTABA), SIDE)
    write_report(back, NEXT_VISIT, "Go back")
    yes("Go back without a word keeps nothing", draft_of(MUJTABA, NEXT_VISIT) is None and has(back, "report_create_V002") and not back.exception, texts(back)[-300:])
    write_report(back, NEXT_VISIT, "Go back", notes="The steel is right.")
    yes("Go back with something written keeps it as a draft", (draft_of(MUJTABA, NEXT_VISIT) or {}).get("observations") == "The steel is right." and back.button(key="report_create_V002").label == "Go on with the report")
    does(MUJTABA, report_drafts.drop, NEXT_VISIT)
    does(MUJTABA, architect.answer_visit, "", "V006", "approve")
    two = app(check_setup.slots(MUJTABA), SIDE)
    two.button(key="report_create_V002").click().run()
    two.button(key="report_create_V006").click().run()
    uploads = lambda: {u.key for u in two.file_uploader if u.key.startswith("r_photos_")}   # noqa: E731
    yes("the form of a second visit does not close the first one, whose words are not saved yet", {t.key for t in two.text_area if t.key.startswith("r_notes_")} == {"r_notes_V002", "r_notes_V006"}
        and uploads() == {"r_photos_V002_0", "r_photos_V006_0"} and not two.exception, [t.key for t in two.text_area])
    write_report(two, "V006", "Save draft", notes="The slab is ready.")
    yes("a draft of one closes only its own form, and the photos chosen in the other stay", {t.key for t in two.text_area if t.key.startswith("r_notes_")} == {"r_notes_V002"} and uploads() == {"r_photos_V002_0"}
        and two.button(key="report_create_V006").label == "Go on with the report" and not two.exception, ([t.key for t in two.text_area], uploads()))

with group("7. The homeowner's page"):
    for language, words in (("english", "View report"), ("urdu_script", "رپورٹ دیکھیں")):
        with accounts.acting(ZAINAB):
            args = {"architect": "Ar. Fahad"}
            result = tools.site_visit_list(**args)
            result["visits"] = [v for v in result["visits"] if isinstance(v["report"], dict)]
        message = {"role": "assistant", "text": "Report R002 is ready." if language == "english" else "رپورٹ R002 تیار ہے۔", "language": language,
                   "events": [{"name": "site_visit_list", "args": args, "result": result}], "notes": [], "steps": [], "pending": None}
        at = app(check_setup.slots(ZAINAB), messages=[message], history=[], chat_id="a" * 32, chat_owner=ZAINAB.id, limit_key="b" * 32)
        button = next(b for b in at.button if b.key == "pdf_view0_0")
        yes(f"under an answer with a report ({language}): {words} beside its Download", button.label == words and any(b.key == "pdf0_0" for b in at.get("download_button")) and not at.exception, button.label)
        button.click().run()
        yes(f"it opens the same file in a window ({language})", any(b.key == "pdf_window_download" and b.label == pdf_window.words(language)["download"] for b in at.get("download_button")) and not at.exception)
    source = (HERE / "pdf_window.py").read_text(encoding="utf-8")
    yes("the window looks at the login before it reads a file", source.index("access.still_open(") < source.index("data = load()"))
    does(MUJTABA, architect.answer_visit, "", "V006", "reject")
    os.environ["BUILD_SMART_TODAY"] = "2026-12-02"
    done = does(MUJTABA, architect.submit_report, "", NEXT_VISIT, "Site Visit", 35, "Structural Work", NOTES)
    at = app(check_setup.slots(HAMID))
    button = next((b for b in at.button if (b.key or "").startswith(f"pstep_view_{NEXT_VISIT}")), None)
    yes("the last step of Your project has View report when a report is the newest news", done["ok"] and button is not None and button.label == "View report" and not at.exception, texts(at)[:600])
    os.environ["BUILD_SMART_TODAY"] = "2026-11-25"


# ---------- what the visit is for ----------
def text_of(role, text):
    return types.Content(role=role, parts=[types.Part(text=text)])


def called(name, **args):
    return types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(role="model", parts=[types.Part(
        function_call=types.FunctionCall(name=name, args=args), thought_signature=b"s")]))])


def said(text):
    return types.GenerateContentResponse(candidates=[types.Candidate(content=text_of("model", text))])


class Scripted:
    def __init__(self, *answers):
        self.queue, self.models, self.configs = list(answers), self, []

    def generate_content(self, model, contents, config):
        self.configs.append(config)
        return self.queue.pop(0)


ON_THE_DAY = "Site visit on 2 December at 11 AM for 2 hours, please."
CASES = [   # what the person wrote, Gemini's purpose, the purpose on the card ("" = the code asks)
    (ON_THE_DAY + " Check the foundation.", "Check the foundation", "Check the foundation"),
    (ON_THE_DAY, "General site inspection", ""),
    ("2 December ko 11 baje 2 ghante ke liye site visit chahiye", "Site visit", ""),
    ("2 December ko 11 baje site visit chahiye, wall mein daraar hai", "Check the crack in the wall", "wall mein daraar hai"),
    ("مجھے 2 دسمبر کو 11 بجے سائٹ وزٹ چاہیے، دیوار میں دراڑ ہے", "Check the crack in the wall", "دیوار میں دراڑ ہے"),
    ("naye kamre ki deewar mein seelan hai, 2 December 11 baje bulao", "Inspect dampness in the wall of the new room", "naye kamre ki deewar mein seelan hai"),
    ("Please ask him to visit on 2 December at 11 AM, foundation check karwana hai", "Foundation check before the concrete pour", "foundation check karwana hai"),
    ("I need my architect to come and see the roof slab on 2 December at 10 AM", "Roof slab check", "Roof slab check"),
    ("Visit for a general inspection on 2 December at 11 AM", "General inspection", "General inspection"),
    ("petrol pump ki canopy dekhni hai 2 December 11 AM", "Petrol pump canopy check", "Petrol pump canopy check")]

with group("8. What the architect checks comes only from the person"):
    for wrote, sent, wanted in CASES:
        args, asks = visit_facts.check(visit_facts.STEP, {"architect": "Ar. Fahad", "purpose": sent}, wrote, [])
        yes(f"{sent!r} after {wrote[:60]!r}: {wanted or 'the code asks'}", args.get("purpose", "") == wanted and asks == ([] if wanted else ["purpose"]), (args, asks))
    args, _ = visit_facts.check(visit_facts.STEP, {"purpose": "Plinth check", "notes": "Bring the layout drawings"}, "Check the plinth. Please bring the layout drawings.", [])
    yes("a note the person said stays, another one goes", args["notes"] == "Bring the layout drawings" and "notes" not in visit_facts.check(
        visit_facts.STEP, {"purpose": "Plinth check", "notes": "Column steel must match"}, "Check the plinth.", [])[0], args)
    for language, ask, answer in (("english", ON_THE_DAY, "The foundation and the steel"), ("roman_urdu", "2 December ko 11 baje 2 ghante ke liye site visit chahiye", "bunyad aur sariya"),
                                  ("urdu_script", "مجھے 2 دسمبر کو 11 بجے 2 گھنٹے کے لیے سائٹ وزٹ چاہیے", "بنیاد اور سریا")):
        history, events = [], []
        visit = {"action": "request", "architect": "Ar. Fahad", "date": "2026-12-02", "time": "11:00 AM", "duration_hours": 2}
        with accounts.acting(ZAINAB):
            first = agent.chat_turn(Scripted(called("site_visit", **visit, purpose="General site inspection")), history, ask, events=events, confirm_writes=True, show_tools=False)
            yes(f"{language}: the code asks its one question, and there is no card", first == visit_facts.ASK[language] and not any(e["result"].get("needs_confirmation") for e in events), (first, events))
            events, gemini = [], Scripted(called("site_visit", **visit, purpose="Foundation and steel check"))
            agent.chat_turn(gemini, history, answer, events=events, confirm_writes=True, show_tools=False)
        card = next((e["result"]["pending"] for e in events if e["result"].get("needs_confirmation")), None)
        yes(f"{language}: the answer makes the card, with the person's own words", card and card["args"]["purpose"] in (answer, "Foundation and steel check" if language == "english" else answer)
            and gemini.configs[0].tool_config.function_calling_config.allowed_function_names == ["site_visit"], (card, events))
    busy = []
    with accounts.acting(ZAINAB):
        reply = agent.chat_turn(Scripted(called("site_visit", action="request", architect="Ar. Fahad", date="2026-11-27", time="11:00 AM", duration_hours=2, purpose="Site inspection"),
                                         said("Ar. Fahad is busy then. Which other time would you like?")), [], "Site visit on 27 November at 11 AM for 2 hours", events=busy, confirm_writes=True, show_tools=False)
    yes("a visit that is not possible is refused first, before any question", "busy" in busy[0]["result"]["error"] and reply != visit_facts.ASK["english"], (reply, busy))
    before = [text_of("user", ON_THE_DAY), text_of("model", visit_facts.ASK["english"])]
    yes("what is no answer is left to Gemini: a question, a no, another request", not any(visit_facts.is_answer(before, t) for t in (
        "What do you suggest?", "I don't know", "cancel it", "book a consultation instead")) and visit_facts.is_answer(before, "just a general check"))

with group("9. The architect says on which day they were there, and for how long"):   # 30 December 2026, as in the design's Send Report form
    def send(day="", hours="", visit=NEXT_VISIT, who=MUJTABA) -> dict:
        return does(who, architect.submit_report, "", visit, "Site Visit", 35, "Structural Work", NOTES, (), day, hours)

    def visit_of(vid: str) -> dict:
        return next(v for v in tools.read_rows("site_visits.csv") if v["visit_id"] == vid)
    yes("a visit planned for 2 December, asked for on the 22nd, today is the 25th: the days from the 22nd to today", architect.visit_days(visit_of(NEXT_VISIT)) == (date(2026, 11, 22), date(2026, 11, 25)),
        architect.visit_days(visit_of(NEXT_VISIT)))
    before = visit_of(NEXT_VISIT), len(tools.read_rows("site_visit_reports.csv"))
    tries = {"no day, and the planned one is ahead": send(), "the planned day": send("2026-12-02"), "tomorrow": send("2026-11-26"), "before it was asked for": send("2026-11-21"), "no date": send("soon"),
             "half an hour": send("2026-11-24", "0.5"), "five hours": send("2026-11-24", "5"), "an hour and a quarter": send("2026-11-24", "1.25"), "no number": send("2026-11-24", "two"),
             "endless": send("2026-11-24", "nan"), "a draft for tomorrow": does(MUJTABA, report_drafts.save, "", NEXT_VISIT, "Site Visit", 0, "Foundation", "", (), (), "2026-11-26", "2")}
    yes("a day that is still to come, one before the request, or a duration that is none: refused in plain words, and nothing changed", not any(r["ok"] for r in tries.values())
        and all(len(r["error"]) > 20 for r in tries.values()) and (visit_of(NEXT_VISIT), len(tools.read_rows("site_visit_reports.csv"))) == before, tries)
    yes("nobody else can do it", not any(send("2026-11-24", "2", who=who)["ok"] for who in (FAHAD, HAMID, ADMIN, None)))
    kept = does(MUJTABA, report_drafts.save, "", NEXT_VISIT, "Site Visit", 10, "Foundation", "Half of it.", (), (), "2026-11-24", "3")
    yes("a draft keeps both, and the visit itself is not changed by it", kept["ok"] and (draft_of(MUJTABA, NEXT_VISIT)["inspection_date"], draft_of(MUJTABA, NEXT_VISIT)["duration_hours"]) == ("2026-11-24", "3")
        and visit_of(NEXT_VISIT) == before[0], (kept, draft_of(MUJTABA, NEXT_VISIT)))
    at = app(check_setup.slots(MUJTABA), SIDE, report_open={NEXT_VISIT})
    field, hours = at.date_input(key="r_day_V002_2026-11-25"), at.selectbox(key="r_hours_V002")
    yes("the form of that draft has them again", (field.value, hours.value) == (date(2026, 11, 24), "3") and not at.exception, (field.value, hours.value, at.exception))
    does(MUJTABA, report_drafts.drop, NEXT_VISIT)
    at = app(check_setup.slots(MUJTABA), SIDE, report_open={NEXT_VISIT})
    field, hours = at.date_input(key="r_day_V002_2026-11-25"), at.selectbox(key="r_hours_V002")
    yes("a new form: today, because the plan is still ahead, the planned duration, and no day that is still to come", (field.value, field.min, field.max, hours.value) == (
        date(2026, 11, 25), date(2026, 11, 22), date(2026, 11, 25), "2") and hours.options[0] == "1 hour" and hours.options[-1] == "4 hours", (field.value, field.min, field.max, hours.options))
    field.set_value(date(2026, 11, 24))
    at.selectbox(key="r_hours_V002").set_value("1.5")
    write_report(at, NEXT_VISIT, pct=35, notes=NOTES)
    send_it(at, NEXT_VISIT, MUJTABA)
    row, visit = tools.read_rows("site_visit_reports.csv")[-1], visit_of(NEXT_VISIT)
    yes("sent, without the admin and without waiting: the report has the architect's day and duration", "is sent to Hamid Raza" in texts(at) and (row["visit_id"], row["inspection_date"], row["duration_hours"]) ==
        ("V002", "2026-11-24", "1.5") and not at.exception, (row, at.exception))
    yes("the visit took place on that day, so every list says the same", (visit["status"], visit["date"], visit["time"], visit["duration_hours"]) == ("done", "2026-11-24", "11:00 AM", "1.5"), visit)
    import pypdfium2
    book = pypdfium2.PdfDocument(tools.pdf_file(row["pdf_file"]).read_bytes())
    page_text = " ".join(book[n].get_textpage().get_text_range() for n in range(len(book)))
    yes("the PDF has the day too", "2026-11-24" in page_text and "2026-12-02" not in page_text, page_text[:300])
    mine = does(HAMID, tools.site_visit_list)["visits"]
    seen = next(v for v in mine if v["purpose"] == visit["purpose"])
    yes("the homeowner reads one day, not two, and no time of day: only the plan had one", (seen["date"], seen["status"], seen["report"]["inspection_date"]) == ("2026-11-24", "done", "2026-11-24") and "time" not in seen, seen)
    import reply_rules
    with accounts.acting(HAMID):
        own = {language: next(line for line in reply_rules._list_data("site_visit_list", {}, language)[0].split("\n") if "V002" in line) for language in ("english", "roman_urdu", "urdu_script")}
    yes("the code's own list says it the same way, in three languages", "24 November: done" in own["english"].replace("\u00a0", " ") and not any(re.search(r"\d:\d\d", line) for line in own.values()), own)
    yes("a second report is refused", not send("2026-11-24", "2")["ok"])
    tools.reset_demo_data(move_to_today=False)
    path = tools.DATA_DIR / "site_visit_reports.csv"
    head, _, rest = path.read_text(encoding="utf-8").partition("\n")
    if head.rstrip("\r").endswith(",next_steps"):
        lines = [line[:-1] if line.endswith(",") else line for line in rest.replace("\r", "").split("\n")]
        path.write_text(head.rstrip("\r").removesuffix(",next_steps") + "\n" + "\n".join(lines), encoding="utf-8")
    yes("a file from before this day has no such column, and is read as before", "next_steps" not in path.read_text(encoding="utf-8") and [r["report_id"] for r in tools.read_rows("site_visit_reports.csv")] == ["R001", "R002"])
    looked = does(MUJTABA, architect.preview_report, "", NEXT_VISIT, "Site Visit", 35, "Structural Work", NOTES, (), "2026-11-24", "2", "Add the cover blocks.")
    yes("the look at the PDF saves nothing", looked["ok"] and looked["pdf"].startswith(b"%PDF") and visit_of(NEXT_VISIT)["status"] == "approved" and len(tools.read_rows("site_visit_reports.csv")) == 2, looked.get("error"))
    yes("... and is refused for the same reasons", not any(does(MUJTABA, architect.preview_report, "", NEXT_VISIT, *what)["ok"] for what in (
        ("Site Visit", 35, "Structural Work", ""), ("Site Visit", 135, "Structural Work", NOTES), ("Site Visit", 35, "Structural Work", NOTES, (), "2026-11-26", "2"),
        ("Site Visit", 35, "Structural Work", NOTES, (), "2026-11-24", "2", "x" * 451))) and not does(FAHAD, architect.preview_report, "", NEXT_VISIT, "Site Visit", 35, "Structural Work", NOTES)["ok"])
    done = does(MUJTABA, architect.submit_report, "", NEXT_VISIT, "Site Visit", 35, "Structural Work", NOTES, (), "2026-11-24", "2", "  Add the cover blocks.  Keep the columns wet for 7 days. ")
    row = tools.read_rows("site_visit_reports.csv")[-1]
    yes("What to do next is saved, also into such an older file", done["ok"] and row["next_steps"] == "Add the cover blocks. Keep the columns wet for 7 days." and len(tools.read_rows("site_visit_reports.csv")) == 3, (done, row))
    book = pypdfium2.PdfDocument(tools.pdf_file(row["pdf_file"]).read_bytes())
    page_text = " ".join(book[n].get_textpage().get_text_range() for n in range(len(book)))
    yes("the PDF has it as a part of its own", "WHAT TO DO NEXT" in page_text and "Keep the columns wet for 7 days." in page_text, page_text[-500:])
    line = next(n for n in updates.feed(HAMID) if n.get("event") == "report_sent" and n["unread"])
    said_now = [open_update.for_homeowner(HAMID, *open_update.place(line), language)["text"] for language in updates.LANGUAGES]
    yes("Open says it in the architect's words, in three languages, and gives only the day, because the time of day is not known", all("Add the cover blocks. Keep the columns wet for 7 days" in text for text in said_now)
        and all("2026-11-24" in text and "11:00" not in text for text in said_now) and "in the words of Mujtaba Saeed" in said_now[0], said_now)
    import guard_rails
    given = does(HAMID, tools.site_visit_list)
    fenced, _ = guard_rails.fence_result("site_visit_list", given)
    mine = next(v["report"] for v in fenced["visits"] if isinstance(v["report"], dict) and v["report"]["report_id"] == row["report_id"])
    yes("the assistant gets it as data, like every text an architect typed", "Add the cover blocks." in mine["what_to_do_next"] and mine["what_to_do_next"] != row["next_steps"], mine)
    tools.reset_demo_data(move_to_today=False)
    at = app(check_setup.slots(MUJTABA), SIDE, architect_open=(open_update.VISIT, NEXT_VISIT))
    yes("Open on 'your site visit is approved' leads to this visit, first on the page", "Opened from your update" in texts(at) and texts(at).index("V002 · Hamid Raza") < texts(at).index("V006 · Hamid Raza")
        and "Site visits (2)" in texts(at) and not at.exception, texts(at)[:500])
    does(MUJTABA, report_drafts.save, "", NEXT_VISIT, "Site Visit", 10, "Foundation", "Half of it.", (), (), "2026-11-24", "3")
    at = app(check_setup.slots(MUJTABA), SIDE)
    at.button(key=f"report_go_on_{NEXT_VISIT}").click().run()
    yes("Go on with the report works for it too: the open form is first on the page", any(t.key == "r_notes_V002" for t in at.text_area) and "Opened from Site visit reports" in texts(at)
        and texts(at).index("V002 · Hamid Raza") < texts(at).index("V006 · Hamid Raza") and not at.exception, texts(at)[:400])
    old = [{k: v for k, v in r.items() if k not in ("inspection_date", "duration_hours", "next_steps")} for r in accounts._read(report_drafts.FILE)]
    accounts._write(report_drafts.FILE, old, report_drafts.COLUMNS[:-3])
    at = app(check_setup.slots(MUJTABA), SIDE, report_open={NEXT_VISIT})
    yes("a draft from before this day has no such fields: the plan stands there", at.date_input(key="r_day_V002_2026-11-25").value == date(2026, 11, 25) and at.selectbox(key="r_hours_V002").value == "2" and not at.exception, at.exception)

print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
