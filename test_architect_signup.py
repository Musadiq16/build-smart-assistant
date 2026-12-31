# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
An architect signs up (27 December 2026): the steps of the Build Smart design, and the answer of the Build Smart team. No Gemini, no API
key, a temporary copy of the made-up demo data.

    uv run test_architect_signup.py

The main rule: until the team says yes, the person is nobody in the app. Every write that can fail in the middle leaves everything as
it was, and an answer fits only what the team has seen.
"""
import csv
import io
import json
import os
import re
import sys
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

import console

console.utf8_output()
HERE = Path(__file__).parent
import check_setup  # noqa: E402

work = check_setup.isolate("architect_signup")
os.environ["BUILD_SMART_TODAY"] = "2026-11-25"
os.environ["BUILD_SMART_TEST_NO_BURST"] = "1"
os.environ["BUILD_SMART_EMBEDDINGS"] = "off"
os.environ["GEMINI_API_KEY"] = "pretend-key-never-sent"
import limits  # noqa: E402
for limit_name in limits.SETTING_NAMES:
    os.environ[limit_name] = "1000000"

from reportlab.pdfgen import canvas  # noqa: E402
from streamlit.testing.v1 import AppTest  # noqa: E402

import access  # noqa: E402
import accounts  # noqa: E402
import activity  # noqa: E402
import alerts  # noqa: E402
import architect  # noqa: E402
import architect_admin  # noqa: E402
import architect_signup as signup  # noqa: E402
import learning  # noqa: E402
import portfolio_check  # noqa: E402
import portfolio_store  # noqa: E402
import records  # noqa: E402
import safe_files  # noqa: E402
import switches  # noqa: E402
import tools  # noqa: E402
import updates  # noqa: E402

accounts.ROUNDS = 4
learning.LEARNING_DIR = work / "learning"
tools.reset_demo_data(move_to_today=False)
DATA, FILES = work / "data", work / "files"
passed = failed = 0
ADMIN = accounts.Identity("admin", "admin", "Admin")
ALI, AREEBA = check_setup.as_homeowner("Ali Khan"), check_setup.as_architect("Areeba Ahmad")
EMAIL, WORD = "hina.qureshi@demo.invalid", "Made-up-hina-1"
DETAILS = {"name": "Ar. Hina Qureshi", "city": "Lahore", "title": "Architect", "phone": "0300 1234567", "adult": True}
WORK = {"specialty": "Residential", "work_types": ["Residential", "Interior"], "years_experience": 6, "rate_pkr_per_sqft": 650,
        "days": ["Mon", "Tue", "Wed", "Thu", "Fri"], "start": "10:00 AM", "end": "6:00 PM", "pause": "1:00 PM"}
SIDE, PANEL = "📐 Architect side (demo)", "🛠️ Admin panel"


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


def pdf(*pages: str) -> bytes:
    out = io.BytesIO()
    page = canvas.Canvas(out)
    for text in pages or ("Courtyard House", "Corner Shop"):
        page.drawString(72, 700, text)
        page.showPage()
    page.save()
    return out.getvalue()


def checked(*pages: str) -> dict:
    return portfolio_check.prepare(pdf(*pages))


def raw(name: str) -> str:
    path = DATA / name
    return path.read_text(encoding="utf-8-sig") if path.exists() else ""


def rows(name: str) -> list[dict]:
    return list(csv.DictReader(io.StringIO(raw(name))))


def new(email: str = EMAIL, name: str = "", **work_values) -> accounts.Identity:
    """A new account, logged in. name: every step is filled in too."""
    made = signup.begin(email, WORD)
    assert made["ok"], made
    accounts.set_current(made["identity"])
    if name:
        for done in (signup.save_details({**DETAILS, "name": name}), signup.save_work({**WORK, **work_values}), signup.use_pdf(checked(), True)):
            assert done["ok"], done
    return made["identity"]


def sent(email: str = EMAIL, name: str = "Ar. Hina Qureshi", **work_values) -> dict:
    """A sign-up the team has to answer, as the team sees it."""
    who = new(email, name, **work_values)
    done = signup.send()
    assert done["ok"], done
    accounts.set_current(ADMIN)
    return next(r for r in signup.waiting() if r["signup_id"] == who.id)


def everything() -> dict:
    """The bytes of every file an answer may change."""
    return {str(p.relative_to(work)): p.read_bytes() for folder in (DATA, FILES / "portfolios") if folder.is_dir()
            for p in sorted(folder.rglob("*")) if p.is_file() and p.name not in ("activity_log.csv", ".activity_head", ".write.lock")}


with group("1. The account"):
    before = raw("architects.csv")
    bad = {"no email": ("hina", WORD), "a short password": (EMAIL, "short"), "the email as password": (EMAIL, EMAIL)}
    found = {why: signup.begin(*values) for why, values in bad.items()}
    yes("a wrong email, a short password and the email as password are refused, and nothing is saved",
        all(not r["ok"] and r["error"] for r in found.values()) and not signup._rows(), found)
    made = signup.begin("  Hina.Qureshi@DEMO.invalid ", WORD)
    row = signup._rows()[0]
    yes("an account is one row with the email in small letters, a bcrypt hash and nothing else yet",
        made["ok"] and row["email"] == EMAIL and accounts.is_bcrypt_hash(row["password_hash"]) and row["status"] == "open" and not row["name"], row)
    yes("the password stands in no file", not any(WORD.encode() in data for data in everything().values()) and WORD not in raw("activity_log.csv"))
    yes("the same email again is refused, also in capital letters", "already has an architect account" in signup.begin(EMAIL.upper(), WORD)["error"])
    accounts.set_current(ADMIN)
    accounts.admin_create_architect_login("AR001", "mujtaba.saeed", "Made-up-first-1")
    logins = accounts._read(accounts.ARCHITECTS)
    logins[0]["login_name"] = "taken@demo.invalid"
    accounts._write(accounts.ARCHITECTS, logins, accounts.ARCHITECT_COLUMNS)
    yes("and so is the email of an architect who is on Build Smart", not signup.begin("taken@demo.invalid", WORD)["ok"])
    yes("architects.csv is as it was: nobody is an architect yet", raw("architects.csv") == before)
    switches.set_signups_paused(True, "admin")
    paused = signup.begin("other@demo.invalid", WORD)
    switches.set_signups_paused(False, "admin")
    yes("the admin's pause switch stops this sign-up too", not paused["ok"] and paused.get("paused") and "paused" in paused["error"], paused)
    found = everything()
    yes("no row of the activity log holds the typed email", EMAIL not in raw("activity_log.csv") and "AS001" in raw("activity_log.csv"))

with group("2. The limits, together with the homeowners"):
    os.environ[accounts.SIGNUPS_PER_HOUR] = "3"
    now = datetime.now()
    first = [signup.begin("a@demo.invalid", WORD, now)["ok"], accounts.signup("Test Person", "h@demo.invalid", WORD, "Lahore", now)["ok"],
             signup.begin("b@demo.invalid", WORD, now)["ok"]]
    more = signup.begin("c@demo.invalid", WORD, now), accounts.signup("Test Person", "i@demo.invalid", WORD, "Lahore", now)
    yes("three accounts in an hour, homeowners and architects counted together; the fourth is refused on both sides",
        first == [True] * 3 and [m["error"] for m in more] == [accounts.SIGNUP_FULL] * 2, (first, more))
    yes("the admin's numbers count both", accounts.signup_usage(now)["hour"] == 3, accounts.signup_usage(now))
    os.environ[accounts.SIGNUPS_PER_HOUR], os.environ[accounts.SIGNUPS_PER_DAY] = "100", "3"
    yes("the limit of the day counts both too", signup.begin("d@demo.invalid", WORD, now)["error"] == accounts.SIGNUP_DAY_FULL)
    for name in (accounts.SIGNUPS_PER_HOUR, accounts.SIGNUPS_PER_DAY):
        os.environ.pop(name)
    old = datetime.now() - timedelta(days=31)
    accounts.set_current(None)
    signup.clear()
    signup.begin("old@demo.invalid", WORD, old)
    waits = sent("waits@demo.invalid")
    lines = signup._rows()
    next(r for r in lines if r["signup_id"] == waits["signup_id"])["created_at"] = accounts._stamp(old)
    signup._save(lines)
    signup.begin("new@demo.invalid", WORD)
    left = {r["email"] for r in signup._rows()}
    yes("an account that was never sent goes after 30 days; one that waits for the team stays", left == {"waits@demo.invalid", "new@demo.invalid"}, left)

with group("3. Logging in before the team has answered"):
    new()
    accounts.set_current(None)
    result = accounts.login("architect", EMAIL.upper(), WORD)
    yes("the email and the password open a login of their own kind, never an architect's", result.ok and result.identity.role == "applicant"
        and result.identity.id == "AS001", result)
    yes("the same login opens neither the homeowner chat nor the admin panel",
        not accounts.login("homeowner", EMAIL, WORD).ok and not accounts.login("admin", EMAIL, WORD).ok)
    wrong = [accounts.login("architect", EMAIL, "wrong-password") for _ in range(5)]
    yes("five wrong passwords lock it, with the same words as for an unknown name", not any(w.ok for w in wrong) and wrong[0].error == accounts.WRONG
        and "Too many wrong tries" in wrong[4].error and not accounts.login("architect", EMAIL, WORD).ok, [w.error for w in wrong])
    yes("the admin reads the locked login by its name, never by its email", "a new architect (AS001)" in accounts.locked_logins()["names"]
        and EMAIL not in str(accounts.locked_logins()))
    yes("the right password from before is still the login (fingerprint)", accounts.mark_fits(result.identity, result.mark))
    yes("another password is another login", not accounts.mark_fits(result.identity, accounts.mark_of(result.identity, accounts.hash_password("x" * 9))))

with group("4. The steps"):
    who = new()
    yes("at first every step is missing", signup.mine()["missing"] == ["details", "work", "portfolio"])
    wrong = [{"name": "حنا"}, {"name": "H"}, {"name": "Ar."}, {"city": "Lahore 5"}, {"city": ""}, {"title": "King"}, {"phone": ""}, {"phone": "abc"}, {"phone": "12"},
             {"phone": "0300 1234567<script>"}, {"adult": False}, {"adult": "yes"}]
    found = [signup.save_details({**DETAILS, **w}) for w in wrong]
    yes("wrong details are refused with a plain sentence, and nothing is saved", all(not f["ok"] and f["error"] for f in found)
        and signup.mine()["name"] == "", [(w, f) for w, f in zip(wrong, found) if f["ok"]])
    yes("good details are saved", signup.save_details({**DETAILS, "name": "  Ar.  Hina   Qureshi "})["ok"] and signup.mine()["name"] == "Ar. Hina Qureshi"
        and signup.mine()["phone"] == "0300 1234567", signup.mine())
    wrong = [{"specialty": "Magic"}, {"work_types": ["Magic"]}, {"years_experience": 61}, {"years_experience": -1}, {"rate_pkr_per_sqft": 5},
             {"rate_pkr_per_sqft": "abc"}, {"days": []}, {"days": ["Someday"]}, {"start": "6:00 PM", "end": "10:00 AM"}, {"pause": "9:00 PM"}, {"start": ""}]
    found = [signup.save_work({**WORK, **w}) for w in wrong]
    yes("wrong work, rate or hours are refused, and nothing is saved", all(not f["ok"] and f["error"] for f in found) and signup.mine()["specialty"] == "",
        [(w, f) for w, f in zip(wrong, found) if f["ok"]])
    signup.save_work(WORK)
    own = signup.mine()
    yes("good work and rate are saved, with the working hours", (own["years_experience"], own["rate_pkr_per_sqft"], own["work_types"], own["days"], own["break"])
        == ("6", "650", "Residential; Interior", "Mon Tue Wed Thu Fri", "1:00 PM"), own)
    good = checked()
    yes("a PDF that did not go through the check is refused, also one that only says so", not signup.use_pdf({"ok": True, "pdf": pdf(), "pages": 2, "seal": "x"}, True)["ok"]
        and not signup.use_pdf({**good, "pdf": pdf("another")}, True)["ok"] and not signup.mine()["pdf"])
    yes("and so is one without the tick", not signup.use_pdf(good, False)["ok"] and not signup.mine()["pdf"])
    yes("a checked PDF with the tick is kept, only in the folder of this sign-up", signup.use_pdf(good, True)["ok"]
        and [p.parent.name for p in (FILES / "portfolios" / "uploads").rglob("*.pdf")] == ["AS001"]
        and portfolio_store.signup_pdf("AS001", signup.mine()["pdf"]) == good["pdf"], signup.mine())
    before = signup.mine()["pdf"]
    signup.use_pdf(checked("one page only"), True)
    folder = [p.name for p in (FILES / "portfolios" / "uploads" / "AS001").iterdir()]
    yes("another PDF takes its place, and the one before it is gone", signup.mine()["pdf"] != before and folder == [signup.mine()["pdf"]] and signup.mine()["pdf_pages"] == "1", folder)
    yes("the page never gets the password hash", "password_hash" not in signup.mine() and "$2b$" not in json.dumps(signup.mine()))
    yes("now nothing is missing", signup.mine()["missing"] == [])

with group("5. Only one's own sign-up"):
    new("first@demo.invalid", "Ar. First Person")
    second = new("second@demo.invalid")
    before = [r for r in signup._rows() if r["signup_id"] == "AS001"]
    signup.save_details({**DETAILS, "name": "Second Person", "signup_id": "AS001"})
    yes("what a person saves goes only into their own row, whatever ID is sent along", [r for r in signup._rows() if r["signup_id"] == "AS001"] == before
        and signup.mine()["name"] == "Second Person" and signup.mine()["signup_id"] == second.id)
    refused = []
    for someone in (None, ALI, AREEBA, ADMIN, accounts.Identity("applicant", "AS999", "Nobody"), accounts.Identity("applicant", "", "")):
        accounts.set_current(someone)
        refused += [signup.mine() is None, not signup.save_details(DETAILS)["ok"], not signup.save_work(WORK)["ok"], not signup.use_pdf(checked(), True)["ok"],
                    not signup.send()["ok"], not signup.change()["ok"], not signup.delete()["ok"]]
    yes("nobody, a homeowner, an architect, the admin and an unknown sign-up can do nothing here", all(refused) and len(signup._rows()) == 2, refused)
    accounts.set_current(second)
    done = [architect.inbox(), architect.answer_consultation("Areeba Ahmad", "C003", "accept"), portfolio_store.use_pdf(checked(), True), portfolio_store.save_projects([])]
    yes("and somebody who signs up can do nothing an architect does", not any(d.get("ok") for d in done), done)
    yes("a sign-up has no notices and no records of anybody", updates.feed(second) == [] and tools.rows_of("consultations.csv", second) == [])

with group("6. Sending, taking back, deleting"):
    who = new()
    empty = signup.send()
    yes("an empty sign-up cannot be sent", not empty["ok"] and "every step" in empty["error"], empty)
    signup.save_details({**DETAILS, "name": "areeba ahmad"})
    signup.save_work(WORK)
    signup.use_pdf(checked(), True)
    same = signup.send()
    yes("the name of an architect who is on Build Smart is refused, also written another way", not same["ok"] and "already on Build Smart" in same["error"], same)
    signup.save_details(DETAILS)
    yes("a complete one is sent", signup.send()["ok"] and signup.mine()["status"] == "waiting" and signup.mine()["sent_at"])
    frozen = signup._rows()
    tries = [signup.save_details({**DETAILS, "city": "Karachi"}), signup.save_work({**WORK, "rate_pkr_per_sqft": 900}), signup.use_pdf(checked("other"), True), signup.send()]
    yes("while the team looks at it nothing can be changed", all(t["error"] == signup.NOT_NOW for t in tries) and signup._rows() == frozen, tries)
    folder = FILES / "portfolios" / "uploads" / "AS001"
    yes("and no PDF is left over from the refused one", len(list(folder.iterdir())) == 1, list(folder.iterdir()))
    accounts.set_current(ADMIN)
    yes("the team sees it, without the hash", [r["name"] for r in signup.waiting()] == ["Ar. Hina Qureshi"] and "password_hash" not in signup.waiting()[0])
    yes("and the Overview says so", any("1 new architect waits for your answer: Ar. Hina Qureshi" in line for line in alerts.admin()), alerts.admin())
    accounts.set_current(who)
    yes("taken back, the team does not see it any more, and it can be changed", signup.change()["ok"] and signup.waiting() == []
        and signup.save_details({**DETAILS, "city": "Karachi"})["ok"] and signup.mine()["city"] == "Karachi")
    yes("taken back twice is no error for the data", not signup.change()["ok"] and signup.mine()["status"] == "open")
    yes("deleting removes the row and the PDF, and the login is gone", signup.delete()["ok"] and not signup._rows() and not folder.exists()
        and not accounts.login("architect", EMAIL, WORD).ok)
    yes("the log says that it was deleted, without the name", "Deleted their architect sign-up" in raw("activity_log.csv")
        and "Hina" not in [r["name"] for r in rows("activity_log.csv") if r["action"] == "architect_signup_delete"][0])

with group("7. Until the yes nobody can find the architect"):
    before = {name: raw(name) for name in ("architects.csv", "working_hours.csv", "architect_logins.csv", "consultation_slots.csv", "portfolio_files.json", "notifications.csv")}
    sent()
    accounts.set_current(ALI)
    looked = tools.find_architects("search", city="Lahore"), tools.find_architects("portfolio", architect="Hina Qureshi")
    yes("a search and a portfolio question do not know the name", "Hina" not in json.dumps(looked[0], ensure_ascii=False) and not looked[1].get("ok"), looked)
    yes("no file of the app has changed", {name: raw(name) for name in before} == before, [n for n in before if raw(n) != before[n]])
    yes("the roster, the waiting list and the portfolios of the admin do not know the name either", "Hina" not in str(accounts.roster())
        and "Hina" not in str([own["architect"] for own in portfolio_store.statuses()]))

with group("8. The team says yes"):
    seen = sent()
    chosen = portfolio_store.signup_pdf("AS001", seen["pdf"])
    applicant = accounts.login("architect", EMAIL, WORD)
    accounts.set_current(ALI)
    yes("only the admin can answer", not signup.approve("AS001", seen["seen"])["ok"] and not signup.give_back("AS001", seen["seen"], "Please change it")["ok"]
        and "Hina" not in raw("architects.csv"))
    accounts.set_current(ADMIN)
    yes("a wrong code or an unknown ID changes nothing", not signup.approve("AS001", "0" * 16)["ok"] and not signup.approve("AS777", seen["seen"])["ok"]
        and "Hina" not in raw("architects.csv"))
    done = signup.approve("AS001", seen["seen"])
    new_id = done.get("architect_id", "")
    row = next((r for r in rows("architects.csv") if r["architect_id"] == new_id), {})
    yes("the architect is on Build Smart, with what was filled in", done["ok"] and (row["architect"], row["city"], row["specialty"], row["work_types"], row["years_experience"],
        row["rate_pkr_per_sqft"], row["rate_source"], row["available_for_projects"], row["rating"]) == ("Ar. Hina Qureshi", "Lahore", "Residential", "Residential; Interior", "6",
        "650", "architect", "yes", "New"), (done, row))
    hours = tools.working_hours("Ar. Hina Qureshi")["text"]
    slots = [s for s in tools.read_rows("consultation_slots.csv") if s["architect"] == "Ar. Hina Qureshi"]
    yes("the working hours and the free times are there", "10" in hours and "6" in hours and done["slots"] == len(slots) > 50
        and all(s["time"] not in ("1:00 PM", "01:00 PM") for s in slots), (hours, len(slots), done))
    login = accounts.login("architect", EMAIL, WORD)
    yes("the same email and password open the architect's own page now, with no password to change", login.ok and login.identity.role == "architect" and login.identity.id == new_id
        and not login.must_change, login)
    yes("the login from before the yes has ended", not accounts.mark_fits(applicant.identity, applicant.mark))
    closed = signup._rows()[0]
    yes("the sign-up is closed: no hash is left in it", (closed["status"], closed["password_hash"], closed["architect_id"]) == ("approved", "", new_id), closed)
    status = portfolio_store.status(new_id)
    yes("the PDF is the architect's full portfolio now, byte for byte, and the folder of the sign-up is gone", status["full"] and status["pages"] == 2
        and portfolio_store.full_pdf(new_id) == chosen and not (FILES / "portfolios" / "uploads" / "AS001").exists(), status)
    yes("there is no older PDF to put back", not status["can_put_back"])
    again = signup.approve("AS001", seen["seen"])
    yes("a second yes does nothing", not again["ok"] and "answered" in again["error"] and sum(r["architect"] == "Ar. Hina Qureshi" for r in rows("architects.csv")) == 1, again)
    line = updates.feed(login.identity)
    yes("the architect reads the welcome, in three languages", len(line) == 1 and line[0]["event"] == "signup_approved" and line[0]["unread"]
        and "approved your profile" in updates.text(line[0], "english") and "manzoor" in updates.text(line[0], "roman_urdu") and "منظور" in updates.text(line[0], "urdu_script"), line)
    yes("the log has the yes of the admin", any(r["action"] == "admin_approve_signup" and r["record"] == new_id for r in rows("activity_log.csv")))
    yes("the admin's Overview does not wait any more, and tells no new upload", not any("Hina" in line for line in alerts.admin()), alerts.admin())
    accounts.set_current(ALI)
    slot = next(s for s in slots if s["date"] > "2026-11-26" and s["status"] == "free")
    booked = tools.consultation("book", architect="Hina Qureshi", date=slot["date"], time=slot["time"])
    saved = [c for c in rows("consultations.csv") if c["architect"] == "Ar. Hina Qureshi"]
    yes("a homeowner can book a consultation", len(saved) == 1 and saved[0]["homeowner_id"] == ALI.id and saved[0]["architect_id"] == new_id, (booked, saved))
    accounts.set_current(login.identity)
    answered = architect.answer_consultation("Ar. Hina Qureshi", saved[0]["consultation_id"], "accept") if saved else {}
    yes("and the architect accepts it", answered.get("ok") and [c["status"] for c in rows("consultations.csv") if c["architect"] == "Ar. Hina Qureshi"] == ["accepted"], answered)
    yes("the files have no problem for the admin's Data check", not [p for p in records.problems() if "Hina" in str(p)], records.problems())
    accounts.set_current(ADMIN)
    reset = accounts.admin_create_architect_login(new_id, EMAIL, "Made-up-other-2")
    yes("the admin can reset this login like every other one, and it stays the email", reset["ok"] and accounts.login("architect", EMAIL, "Made-up-other-2").must_change, reset)

with group("9. The team says not yet"):
    seen = sent()
    yes("a reason is needed, and it has a limit", not signup.give_back("AS001", seen["seen"], "  ")["ok"] and not signup.give_back("AS001", seen["seen"], "x" * 301)["ok"])
    done = signup.give_back("AS001", seen["seen"], "Please add two finished projects. Call me on 0300 7654321.")
    accounts.set_current(accounts.login("architect", EMAIL, WORD).identity)
    own = signup.mine()
    yes("the person reads the reason at the next login, and a phone number in it is hidden", done["ok"] and own["status"] == "not yet" and "two finished projects" in own["reason"]
        and "7654321" not in own["reason"], own)
    yes("what was filled in is still there and can be changed", own["missing"] == [] and signup.use_pdf(checked("a", "b", "c"), True)["ok"])
    yes("sent again, the team sees it again, without the old reason", signup.send()["ok"] and signup.waiting()[0]["pdf_pages"] == "3" and signup.waiting()[0]["reason"] == "")
    accounts.set_current(ADMIN)
    yes("the old answer does not fit the new one", not signup.approve("AS001", seen["seen"])["ok"] and "Hina" not in raw("architects.csv"))
    yes("the new one does", signup.approve("AS001", signup.waiting()[0]["seen"])["ok"])

with group("10. A yes that cannot be saved leaves everything as it was"):
    seen = sent()
    real = {"rows": tools.write_rows, "accounts": accounts._write, "take": portfolio_store.take_over}
    broken = {}
    before = everything()

    def fails(which: str, number: int):
        """The number-th write of this kind breaks."""
        count = [0]

        def write(*args, **named):
            count[0] += 1
            if count[0] == number:
                raise OSError("made up: the disk is full")
            return real[which](*args, **named)
        return write
    for title, which, number in (("architects.csv", "rows", 1), ("working_hours.csv", "rows", 2), ("the login", "accounts", 1), ("the sign-up", "accounts", 2), ("the PDF", "take", 1)):
        if which == "rows":
            tools.write_rows = fails(which, number)
        elif which == "accounts":
            accounts._write = fails(which, number)
        else:
            portfolio_store.take_over = fails(which, number)
        accounts.set_current(ADMIN)
        try:
            result = signup.approve("AS001", seen["seen"])
        finally:
            tools.write_rows, accounts._write, portfolio_store.take_over = real["rows"], real["accounts"], real["take"]
        after = everything()
        broken[title] = (result, sorted(k for k in set(before) | set(after) if before.get(k) != after.get(k)))
    yes("five places can break: each time a plain sentence, and every file is as before", all(not r["ok"] and r.get("failed") and not changed for r, changed in broken.values()), broken)
    # Windows: one file is held by another program all the time, so it cannot be put back either (28 December 2026, SU4)
    real_replace = safe_files._replace
    for name in ("working_hours.csv", "architect_logins.csv", "architect_signups.csv"):
        def held(temporary, target, name=name):
            if Path(target).name == name:
                Path(temporary).unlink(missing_ok=True)
                raise safe_files.FileInUse(13, "held by another program")
            return real_replace(temporary, target)
        safe_files._replace = held
        accounts.set_current(ADMIN)
        try:
            result = signup.approve("AS001", seen["seen"])
        finally:
            safe_files._replace = real_replace
        after = everything()
        changed = sorted(k for k in set(before) | set(after) if before.get(k) != after.get(k))
        yes(f"{name} is held by another program: a plain sentence that claims nothing, and every file is as before", not result["ok"] and not changed
            and "Nothing was saved." in result["error"], (result, changed))
    accounts.set_current(ADMIN)
    yes("afterwards the same yes works", signup.approve("AS001", seen["seen"])["ok"])

with group("11. A file that another program holds"):
    who = new()
    held = accounts._write

    def in_use(*args, **named):
        raise PermissionError(13, "Permission denied", str(DATA / accounts.SIGNUPS))
    accounts._write = in_use
    try:
        found = [signup.begin("x@demo.invalid", WORD), signup.save_details(DETAILS), signup.save_work(WORK), signup.use_pdf(checked(), True), signup.delete()]
    finally:
        accounts._write = held
    yes("every step says it in plain words, and nothing is lost", all(not f["ok"] and "open in another program" in f["error"] for f in found)
        and signup.mine()["status"] == "open" and signup.mine()["name"] == "", found)
    pdfs = lambda: sorted(p.name for p in (FILES / "portfolios").rglob("*.pdf"))  # noqa: E731
    yes("a PDF that could not be written down is not left on the disk", pdfs() == [], pdfs())
    real_change = signup._change

    def deleted_meanwhile(action, make):
        done = real_change(action, make)
        signup.delete()   # in another tab, at this moment
        return done
    signup._change = deleted_meanwhile
    try:
        done = signup.use_pdf(checked(), True)
    finally:
        signup._change = real_change
    yes("the sign-up is deleted in another tab at the same moment: no error, and its PDF is gone too", done["ok"] and not signup._rows() and pdfs() == [], (done, pdfs()))

with group("12. Two at the same moment"):
    seen = sent()
    results = []

    def press():
        with accounts.acting(ADMIN):
            results.append(signup.approve("AS001", seen["seen"]))
    threads = [threading.Thread(target=press) for _ in range(6)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    yes("six yes at once make one architect", sum(r["ok"] for r in results) == 1 and sum(r["architect"] == "Ar. Hina Qureshi" for r in rows("architects.csv")) == 1
        and sum(r["login_name"] == EMAIL for r in rows("architect_logins.csv")) == 1, results)
    tries = []

    def begin():
        tries.append(signup.begin("same@demo.invalid", WORD)["ok"])
    threads = [threading.Thread(target=begin) for _ in range(6)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    yes("and six accounts with one email are one", sum(tries) == 1 and sum(r["email"] == "same@demo.invalid" for r in signup._rows()) == 1, tries)
    a, b = sent("a@demo.invalid", "Ar. Same Name"), sent("b@demo.invalid", "Ar. Same  name")
    yes("two people with one name: the second is told when the first is on Build Smart", signup.approve(a["signup_id"], a["seen"])["ok"]
        and "already on Build Smart" in signup.approve(b["signup_id"], b["seen"])["error"])

with group("13. Strangers never fill the disk"):
    signup.MOST_PDFS = 2
    for n in range(2):
        new(f"p{n}@demo.invalid", f"Ar. Person {'ab'[n]}")
    new("p3@demo.invalid")
    full = signup.use_pdf(checked(), True)
    signup.MOST_PDFS = 20
    yes("only so many PDFs of people without a yes; the next one is asked to come back", not full["ok"] and full["error"] == signup.FULL
        and len(list((FILES / "portfolios" / "uploads").rglob("*.pdf"))) == 2, full)
    strange = [portfolio_store._signup_file("../data", "x.pdf"), portfolio_store._signup_file("AS001", "../../../data/homeowners.csv"),
               portfolio_store._signup_file("AR001", signup._rows()[0]["pdf"])]
    yes("a name from outside never leads out of the folder", strange == [None] * 3, strange)

with group("14. The demo reset"):
    seen = sent()
    print_before = tools.demo_fingerprint()
    accounts.set_current(ADMIN)
    signup.approve("AS001", seen["seen"])
    sent("two@demo.invalid", "Ar. Second Person")
    yes("a sign-up is a change of the demo, so a new day does not take it away", tools.demo_fingerprint() != print_before)
    done = " ".join(tools.reset_demo_data(move_to_today=False))
    yes("a reset takes out the new architect and every sign-up, with the PDFs", "Hina Qureshi" in done and "1 architect sign-up" in done and not signup._rows()
        and "Hina" not in raw("architects.csv") and not list((FILES / "portfolios").rglob("*.pdf")) and not accounts.login("architect", EMAIL, WORD).ok, done)
    yes("the sign-ups are no records for the Records tab", accounts.SIGNUPS in accounts.ACCOUNT_FILES and accounts.SIGNUPS not in __import__("admin_page").RECORD_FILES)
    yes("and the file is in no copy of the project (data/ is not in git)", "data/" in (HERE / ".gitignore").read_text(encoding="utf-8"))


# ---------- the pages ----------
def app(logins: dict | None = None, screen: str = "") -> AppTest:
    at = AppTest.from_file(str(HERE / "app.py"), default_timeout=300)
    if logins:
        at.session_state["logins"] = logins
    if screen:
        at.session_state["mode"] = screen
    return at.run()


def button(at, label: str):
    return next(b for b in at.button if b.label == label)


def texts(at) -> str:
    """Every text of the page as a person reads it: without the backslashes and the joiner of markup.screen_text."""
    found = "\n".join(str(e.value) for kind in ("title", "markdown", "caption", "error", "warning", "success", "info") for e in at.get(kind))
    return found.replace("\\", "").replace("\u2060", "")


def slot_of(at) -> dict:
    return dict(at.session_state["logins"]) if "logins" in at.session_state else {}


with group("15. The pages of the person"):
    at = app()
    yes("the sign-up asks first who the person is", [o for o in at.segmented_control(key="signup_role").options] and "architect" in " ".join(at.segmented_control(key="signup_role").options))
    at.segmented_control(key="signup_role").set_value(access.ARCHITECT).run()
    yes("an architect goes on on the architect side, at the sign-up", at.session_state["mode"] == SIDE and at.session_state["architect_door"] == "Sign up"
        and any(t.key == "arch_signup_email" for t in at.text_input) and not at.exception, at.session_state["mode"])
    at.text_input(key="arch_signup_email").input(EMAIL)
    at.text_input(key="arch_signup_pw1").input(WORD)
    at.text_input(key="arch_signup_pw2").input(WORD + "x")
    button(at, "Make my account").click().run()
    yes("two different passwords are refused on the page", any("not the same" in e.value for e in at.error) and not signup._rows(), [e.value for e in at.error])
    at.text_input(key="arch_signup_email").input(EMAIL)
    at.text_input(key="arch_signup_pw1").input(WORD)
    at.text_input(key="arch_signup_pw2").input(WORD)
    from streamlit.runtime.scriptrunner import get_script_run_ctx
    really_begin = signup.begin

    def pressed_meanwhile(*values):   # VT6: a double click; the run of the first press ends before anybody is logged in
        made = really_begin(*values)
        get_script_run_ctx().script_requests.request_stop()
        return made
    signup.begin = pressed_meanwhile
    try:
        button(at, "Make my account").click().run()
    finally:
        signup.begin = really_begin
    yes("Make my account, pressed twice in a row: one sign-up, and nobody is told that the email has an account already", slot_of(at) == {} and len(signup._rows()) == 1)
    button(at, "Make my account").click().run()
    yes("then the person is logged in, and the second step is open", set(slot_of(at)) == {"applicant"} and any(t.key == "asg_name" for t in at.text_input) and not at.exception, slot_of(at))
    yes("the password is not kept in the session", WORD not in str({k: at.session_state[k] for k in at.session_state.filtered_state}) if hasattr(at.session_state, "filtered_state") else True)
    button(at, "Save and go on").click().run()
    yes("an empty step says what is missing", any("choose your city" in e.value for e in at.error), [e.value for e in at.error])
    at.text_input(key="asg_name").input(DETAILS["name"])
    at.text_input(key="asg_phone").input(DETAILS["phone"])
    at.selectbox(key="asg_city").set_value("Lahore")
    button(at, "Save and go on").click().run()
    yes("without the tick for 18 years it does not go on, and what was typed is still there", any("at least 18" in e.value for e in at.error)
        and at.text_input(key="asg_name").value == DETAILS["name"] and not signup._rows()[0]["name"], [e.value for e in at.error])
    at.checkbox(key="asg_adult").check()
    button(at, "Save and go on").click().run()
    yes("the third step asks for the work experience and the rate", any(n.key == "asg_years" for n in at.number_input) and any(n.key == "asg_rate" for n in at.number_input) and not at.exception)
    button(at, "Save and go on").click().run()
    yes("and names what is still empty", any("your work experience and your main field and your rate" in e.value for e in at.error), [e.value for e in at.error])
    button(at, "Back").click().run()
    yes("Back leads to the step before, with everything that was saved", at.text_input(key="asg_name").value == DETAILS["name"] and at.selectbox(key="asg_city").value == "Lahore")
    button(at, "Save and go on").click().run()
    at.number_input(key="asg_years").set_value(6)
    at.number_input(key="asg_rate").set_value(650)
    at.selectbox(key="asg_field").set_value("Residential")
    button(at, "Save and go on").click().run()
    yes("the fourth step is the portfolio", "Your own PDF" in texts(at) and not at.exception, texts(at)[-300:])
    accounts.set_current(accounts.Identity("applicant", "AS001", ""))
    signup.use_pdf(checked(), True)
    accounts.set_current(None)
    at.run()
    button(at, "Go on").click().run()
    page = texts(at)
    yes("the last step shows everything on one page", all(word in page for word in ("Ar. Hina Qureshi", "Lahore", "0300 1234567", "6 years", "650 PKR per square foot", "Mon, Tue, Wed, Thu, Fri"))
        and any(b.label == "Send to Build Smart" for b in at.button), page[-900:])
    button(at, "Send to Build Smart").click().run()
    yes("sent: the page says that the team has it, and that nobody can find the person yet", "with the Build Smart team" in texts(at) and "cannot find you yet" in texts(at)
        and not any(b.label == "Change" for b in at.button), texts(at)[:600])
    other = app(check_setup.slots(accounts.Identity("applicant", "AS001", "")), SIDE)
    yes("a new visit opens the same page", "with the Build Smart team" in texts(other) and not other.exception)
    yes("nothing of the architect's page is on it", not any(t.label in ("Requests", "My portfolio") for t in other.tabs))
    chat = app(check_setup.slots(accounts.Identity("applicant", "AS001", "")))
    yes("and the homeowner chat stays closed", not chat.chat_input and any(t.key == "login_pw_homeowner" for t in chat.text_input))

with group("16. The team decides about what stood on its screen"):   # 28 December 2026, SU2
    os.environ["ADMIN_PASSWORD_HASH"] = accounts.hash_password("made-up-admin")

    def changes_it(rate: int) -> None:
        """Meanwhile the person takes the sign-up back, changes it and sends it again."""
        with accounts.acting(accounts.Identity("applicant", "AS001", "")):
            for done in (signup.change(), signup.save_work({**WORK, "rate_pkr_per_sqft": rate}), signup.send()):
                assert done["ok"], done
    sent()
    accounts.set_current(None)
    panel = app(check_setup.slots(ADMIN), PANEL)
    changes_it(9000)
    panel.button(key="signup_ok_AS001").click().run()
    panel.button(key="signup_yes_AS001").click().run()
    yes("changed before Approve: the yes to the older version saves nothing, and the new one stands there", "Hina" not in raw("architects.csv")
        and signup._rows()[0]["status"] == "waiting" and "9,000 PKR" in texts(panel) and panel.error, [e.value for e in panel.error])
    panel.button(key="signup_ok_AS001").click().run()
    changes_it(9500)
    panel.button(key="signup_yes_AS001").click().run()
    yes("changed between Approve and Yes: the same", "Hina" not in raw("architects.csv") and signup._rows()[0]["status"] == "waiting" and "9,500 PKR" in texts(panel) and panel.error)
    panel.button(key="signup_ask_AS001").click().run()
    changes_it(9600)
    panel.text_area(key="signup_reason_AS001").input("The rate is too high, please look at it again.")
    panel.button(key="signup_back_AS001").click().run()
    yes("and Not yet to an older version is not sent either", signup._rows()[0]["status"] == "waiting" and panel.error, signup._rows()[0]["status"])
    panel.button(key="signup_ok_AS001").click().run()
    panel.button(key="signup_yes_AS001").click().run()
    yes("the yes to what stands there counts", "Hina" in raw("architects.csv") and "9600" in raw("architects.csv") and not panel.exception, [e.value for e in panel.error])

with group("16. The pages of the team, and the login after the yes"):
    sent()
    accounts.set_current(None)
    waiting = app(check_setup.slots(accounts.Identity("applicant", "AS001", "")), SIDE)
    os.environ["ADMIN_PASSWORD_HASH"] = accounts.hash_password("made-up-admin")
    panel = app(check_setup.slots(ADMIN), PANEL)
    yes("the admin sees the new architect with everything that was filled in", "New architects who wait for your answer (1)" in texts(panel)
        and all(word in texts(panel) for word in ("Ar. Hina Qureshi", "0300 1234567", EMAIL, "650 PKR per square foot")) and not panel.exception, texts(panel)[-600:])
    panel.button(key="signup_ok_AS001").click().run()
    yes("Approve asks once more, and nothing is saved yet", any(b.key == "signup_yes_AS001" for b in panel.button) and "Hina" not in raw("architects.csv"))
    panel.button(key="signup_no_AS001").click().run()
    panel.button(key="signup_ask_AS001").click().run()
    panel.button(key="signup_back_AS001").click().run()
    yes("Not yet needs a reason", any("Please write what the architect should change" in e.value for e in panel.error) and signup._rows()[0]["status"] == "waiting", [e.value for e in panel.error])
    panel.button(key="signup_ok_AS001").click().run()
    panel.button(key="signup_yes_AS001").click().run()
    yes("after the yes the panel says it, and the lists hold the new architect in the same run", "Ar. Hina Qureshi is on Build Smart now (AR016)" in texts(panel)
        and any("Hina" in d.value.to_string() for d in panel.dataframe) and not panel.exception, [s.value for s in panel.success])
    waiting.run()
    yes("the person's open page ends and asks for the login again, with a friendly word", any("Your sign-up was answered" in s.value for s in waiting.success)
        and any(t.key == "login_pw_architect" for t in waiting.text_input) and not waiting.exception, texts(waiting)[:400])
    waiting.text_input(key="login_who_architect").input(EMAIL)
    waiting.text_input(key="login_pw_architect").input(WORD)
    button(waiting, "Log in").click().run()
    yes("the same email and password open the architect's page", set(slot_of(waiting)) == {"architect"} and [t.label for t in waiting.tabs if t.label in ("Requests", "My portfolio")]
        == ["Requests", "My portfolio"] and "Welcome to Build Smart" in texts(waiting) and not waiting.exception, texts(waiting)[:500])

with group("17. Not yet, on the pages"):
    seen = sent()
    signup.give_back("AS001", seen["seen"], "Please add [photos](http://x.invalid) of **two** projects")
    accounts.set_current(None)
    at = app(check_setup.slots(accounts.Identity("applicant", "AS001", "")), SIDE)
    warning = " ".join(w.value for w in at.warning)
    yes("the reason stands on the page as it was typed, never as a link", "asks you to change something" in warning and "](http" not in warning, warning)
    at.button(key="asg_change_work").click().run()
    yes("Change opens that step with the saved values", at.number_input(key="asg_rate").value == 650 and at.selectbox(key="asg_field").value == "Residential")
    at.number_input(key="asg_rate").set_value(700)
    button(at, "Save and go on").click().run()
    yes("and Save leads back to the last step, because nothing else is missing", any(b.label == "Send to Build Smart" for b in at.button) and "700 PKR" in texts(at))
    at.button(key="asg_delete").click().run()
    yes("Delete my sign-up ends the login and says so", not slot_of(at) and any("are deleted" in s.value for s in at.success) and not signup._rows(), texts(at)[:300])
    who = new()
    accounts.set_current(None)
    in_time, late = (app({"applicant": check_setup.slot(who, last_use=time.time() - minutes * 60)}, SIDE) for minutes in (29, 31))
    yes("30 minutes without use lock this login too, 29 do not", slot_of(in_time) and not slot_of(late) and any(t.key == "login_pw_architect" for t in late.text_input)
        and not any(t.key == "login_pw_architect" for t in in_time.text_input), (slot_of(in_time), slot_of(late)))

print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
