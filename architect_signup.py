# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
An architect signs up, with the steps of the Build Smart design (27 December 2026). No Streamlit and no Gemini here.

The person, logged in as an "applicant" (accounts.login finds a sign-up by its email):
  begin(email, password)      1. the account: one row of data/architect_signups.csv (kept by accounts.py, with the other accounts)
  save_details(values)        2. name, city, title, phone, and that the person is at least 18 (the Terms, section 1; no date of birth is kept)
  save_work(values)           3. the field, the kinds of work, the years of experience, the rate per square foot, the working hours
  use_pdf(checked, agreed)    4. the portfolio: the copy that portfolio_check.py made
  send()                      5. to the Build Smart team. change() takes it back, delete() removes it with its PDF
  mine()                      what the pages show, never the password hash

The Build Smart team (the admin):
  waiting()                   what was sent and has no answer yet, the oldest first
  approve(signup_id, seen)    the person becomes an architect of Build Smart
  give_back(signup_id, seen, reason)    not yet: the person reads the reason, changes something and sends it again

Until the team says yes the person is nobody in the app: no row in architects.csv, so no search, no booking, no chat and no tool can
see them. approve() uses architect_admin.add_architect, the one place for every new architect, and the same email and password go on.
The answer of the team fits only what the team saw (seen): a sign-up that was changed meanwhile is shown again.
"""
import hashlib
import re
from datetime import datetime, timedelta

import accounts
import activity
import architect as architect_side   # plain messages for a file that cannot be saved
import architect_admin
import guard_rails
import portfolio_check
import portfolio_store
import switches
import tools

OPEN, WAITING, BACK, APPROVED = "open", "waiting", "not yet", "approved"
STEPS = ("details", "work", "portfolio")   # what is filled in after the account; then it is sent
MOST_PDFS = 20      # PDFs of sign-ups that are not approved: strangers never fill the disk
OPEN_DAYS = 30      # a sign-up that was never sent goes after this many days, with its PDF
REASON_MAX = 300
SHOWN = ("name", "city", "title", "phone", "specialty", "work_types", "years_experience", "rate_pkr_per_sqft", "days", "start", "end",
         "break", "pdf")   # what the team decides on
# A good value for every field, so one step can be checked with the rules of the whole form (architect_admin._checked)
GOOD = {"name": "New Architect", "city": "Lahore", "title": "Architect", "specialty": "Residential", "work_types": ["Residential"],
        "years_experience": 1, "rate_pkr_per_sqft": 600, "days": ["Mon"], "start": "10:00 AM", "end": "6:00 PM", "pause": ""}

NOT_HERE = "This sign-up is not open any more. Please log in again."
NOT_NOW = "Your sign-up is with the Build Smart team now. To change something, take it back first."
FULL = "Too many new architects are waiting for an answer right now. Please try again tomorrow."


def _error(text: str) -> dict:
    return {"ok": False, "error": text}


# ---------- the row ----------
def _rows() -> list[dict]:
    return accounts._read(accounts.SIGNUPS)


def _save(rows: list[dict]) -> None:
    accounts._write(accounts.SIGNUPS, rows, accounts.SIGNUP_COLUMNS)


def _row(rows: list[dict], signup_id: str) -> dict | None:
    return next((r for r in rows if signup_id and r["signup_id"] == signup_id and r["status"] != APPROVED), None)


def _me(rows: list[dict]) -> dict | None:
    """The sign-up of the person who is logged in. The login says who, never an argument."""
    who = accounts.current()
    return _row(rows, who.id) if who is not None and who.role == "applicant" else None


def _log(action: str, row: dict, result: str = "done", reason: str = "") -> None:
    activity.record(action, result, role="applicant", name=row["name"] or "New architect", record_id=row["signup_id"],
                    account_id=row["signup_id"], reason=reason)


def version(row: dict) -> str:
    """A short code of everything the team decides on: another PDF or another word gives another code."""
    return hashlib.sha256("\n".join([row["sent_at"], *(row.get(k) or "" for k in SHOWN)]).encode("utf-8")).hexdigest()[:16]


def _public(row: dict) -> dict:
    return {**{k: v for k, v in row.items() if k != "password_hash"}, "missing": missing(row), "seen": version(row)}


def missing(row: dict) -> list[str]:
    """The steps that are not filled in yet."""
    filled = {"details": row["name"], "work": row["specialty"], "portfolio": row["pdf"]}
    return [step for step in STEPS if not filled[step]]


def mine() -> dict | None:
    with accounts._lock():
        row = _me(_rows())
    return _public(row) if row else None


# ---------- the person ----------
@architect_side.saves_safely("new account")
def begin(email: str, password: str, now: datetime | None = None) -> dict:
    """Step 1. {"ok": True, "identity", "mark"} like accounts.signup, with the same limits for the whole app."""
    now = now or datetime.now()
    if switches.signups_paused():
        accounts._log("signup", "refused", "applicant", "", reason="sign-ups are paused by the admin")
        return {"ok": False, "paused": True, "error": accounts.SIGNUP_PAUSED["english"]}
    email = accounts._norm_email(email)
    problem = accounts.email_problem(email) or accounts.password_problem(password, same_as=(email,))
    if problem:
        return _error(problem)
    with accounts._lock():
        closed = accounts.signup_closed("applicant", now)
        if closed:
            return _error(closed)
        rows = _tidy(_rows(), now)
        if accounts._architect_login(email) or accounts._signup_row(email):
            accounts._log("signup", "refused", "applicant", "", reason="the email is already used")
            return _error("This email already has an architect account. Please log in instead.")
        number = max([int(r["signup_id"][2:]) for r in rows if re.fullmatch(r"AS\d+", r["signup_id"])] or [0]) + 1
        row = {**dict.fromkeys(accounts.SIGNUP_COLUMNS, ""), "signup_id": f"AS{number:03d}", "email": email, "status": OPEN,
               "password_hash": accounts.hash_password(password), "created_at": accounts._stamp(now)}
        portfolio_store.drop_signup(row["signup_id"])   # an ID can come back: it starts with no PDF
        _save(rows + [row])
    accounts._log("signup", "done", "applicant", row["signup_id"], "New architect")
    who = accounts.Identity("applicant", row["signup_id"], "New architect")
    return {"ok": True, "identity": who, "mark": accounts.mark_of(who, row["password_hash"])}


def _tidy(rows: list[dict], now: datetime) -> list[dict]:
    """Without the sign-ups that were never sent and are older than OPEN_DAYS, their PDFs too."""
    old = [r for r in rows if r["status"] == OPEN and (accounts._moment(r["created_at"]) or now) < now - timedelta(days=OPEN_DAYS)]
    for r in old:
        portfolio_store.drop_signup(r["signup_id"])
    return [r for r in rows if r not in old]


def _change(action: str, make) -> dict:
    """One change of the own sign-up, in the lock. make(row, rows) changes the row and returns "" or what is wrong."""
    with tools.data_lock():
        rows = _rows()
        row = _me(rows)
        if row is None:
            return _error(NOT_HERE)
        problem = NOT_NOW if row["status"] == WAITING and action != "architect_signup_change" else make(row, rows)
        if problem:
            return _error(problem)
        _save(rows)
        _log(action, row)
    return {"ok": True}


def clean_phone(text: str) -> str | None:
    """'+92 300 1234567' with its digits and spaces only; '' for nothing; None when it is no phone number."""
    text = " ".join(str(text or "").split())
    digits = re.sub(r"\D", "", text)
    if not text:
        return ""
    return text if re.fullmatch(r"\+?[\d ()-]{7,22}", text) and 7 <= len(digits) <= 15 else None


@architect_side.saves_safely("sign-up")
def save_details(values: dict) -> dict:
    """Step 2."""
    checked = architect_admin._checked({**GOOD, **{k: values.get(k) for k in ("name", "city", "title")}})
    if "error" in checked:
        return _error(checked["error"])
    if not tools.name_words(checked["row"]["architect"]):
        return _error("Please write your name, not only a title.")
    phone = clean_phone(values.get("phone"))
    if not phone:
        return _error("Please write your phone number, for example 0300 1234567. Only the Build Smart team sees it.")
    if values.get("adult") is not True:
        return _error("Build Smart is for people who are at least 18 years old. Please tick the box if you are.")

    def make(row, rows):
        row.update(name=checked["row"]["architect"], city=checked["row"]["city"], title=checked["row"]["title"], phone=phone, adult="yes")
        return ""
    return _change("architect_signup_save", make)


@architect_side.saves_safely("sign-up")
def save_work(values: dict) -> dict:
    """Step 3."""
    fields = ("specialty", "work_types", "years_experience", "rate_pkr_per_sqft", "days", "start", "end", "pause")
    checked = architect_admin._checked({**GOOD, **{k: values.get(k) for k in fields}})
    if "error" in checked:
        return _error(checked["error"])

    def make(row, rows):
        row.update({k: checked["row"][k] for k in ("specialty", "work_types", "years_experience", "rate_pkr_per_sqft")},
                   **{k: checked["hours"][k] for k in ("days", "start", "end", "break")})
        return ""
    return _change("architect_signup_save", make)


@architect_side.saves_safely("portfolio PDF")
def use_pdf(checked: dict, agreed: bool) -> dict:
    """Step 4: the checked copy of the portfolio PDF."""
    if not portfolio_check.went_through(checked):
        return _error("This PDF is not checked yet. Please choose the file again.")
    if agreed is not True:
        return _error("Please tick the box first: your own work, and no phone number, email or ID number on a page.")

    def make(row, rows):
        if not row["pdf"] and sum(bool(r["pdf"]) for r in rows if r["status"] != APPROVED) >= MOST_PDFS:
            return FULL
        row["pdf"], row["pdf_pages"] = portfolio_store.keep_for_signup(row["signup_id"], checked), str(checked["pages"])
        return ""
    try:
        return _change("architect_signup_pdf", make)
    finally:   # the PDF before it goes, or the new one when the sign-up could not be saved
        with tools.data_lock():
            own = mine()
            if own:   # it can be deleted or answered meanwhile, in another tab
                portfolio_store.drop_signup(own["signup_id"], keep=own["pdf"])


def _profile(row: dict) -> dict:
    return {"name": row["name"], "city": row["city"], "title": row["title"], "specialty": row["specialty"],
            "work_types": [t for t in row["work_types"].split("; ") if t], "years_experience": row["years_experience"],
            "rate_pkr_per_sqft": row["rate_pkr_per_sqft"], "days": row["days"].split(), "start": row["start"], "end": row["end"],
            "pause": row["break"], "available": "yes"}


def _problem(row: dict, rows: list[dict]) -> str:
    """'' when this sign-up can become an architect now."""
    if missing(row):
        return "Please fill in every step first."
    checked = architect_admin._checked(_profile(row))
    if "error" in checked:
        return checked["error"]
    if architect_admin.name_taken(row["name"], tools.read_rows("architects.csv")):
        return "An architect with this name is already on Build Smart. If it is you, please log in with that account."
    if portfolio_store._signup_file(row["signup_id"], row["pdf"]) is None:
        return "The portfolio PDF is not there any more. Please choose it again."
    return ""


@architect_side.saves_safely("sign-up")
def send(now: datetime | None = None) -> dict:
    """Step 5: the team sees it now."""
    def make(row, rows):
        problem = _problem(row, rows)
        if not problem:
            row.update(status=WAITING, sent_at=accounts._stamp(now or datetime.now()), decided_at="", reason="")
        return problem
    return _change("architect_signup_send", make)


@architect_side.saves_safely("sign-up")
def change() -> dict:
    """Taken back: the person can change it, and the team does not see it until it is sent again."""
    def make(row, rows):
        if row["status"] != WAITING:
            return "Your sign-up is open already."
        row.update(status=OPEN, sent_at="")
        return ""
    return _change("architect_signup_change", make)


@architect_side.saves_safely("change")
def delete() -> dict:
    """The person does not want it any more: the row and the PDF go."""
    with tools.data_lock():
        rows = _rows()
        row = _me(rows)
        if row is None:
            return _error(NOT_HERE)
        _save([r for r in rows if r is not row])
        portfolio_store.drop_signup(row["signup_id"])
        _log("architect_signup_delete", {**row, "name": ""})
    return {"ok": True}


# ---------- the Build Smart team ----------
def _admin():
    who = accounts.current()
    return who if who is not None and who.role == "admin" else None


def waiting() -> list[dict]:
    """For the admin: what was sent and has no answer yet, the oldest first."""
    with accounts._lock():
        rows = _rows()
    return [_public(r) for r in sorted(rows, key=lambda r: (r["sent_at"], r["signup_id"])) if r["status"] == WAITING]


def _answer(signup_id: str, seen: str, make) -> dict:
    """make(row, rows, admin): the answer, in the lock, only to what the team saw."""
    who = _admin()
    if who is None:
        return _error("Only the Build Smart team can answer a sign-up.")
    with tools.data_lock():
        rows = _rows()
        row = _row(rows, signup_id)
        if row is None or row["status"] != WAITING:
            return _error("This sign-up was answered, taken back or deleted meanwhile.")
        if version(row) != seen:
            return _error("This sign-up was changed meanwhile. Please look at it again.")
        return make(row, rows, who)


@architect_side.saves_safely("answer")
def approve(signup_id: str, seen: str, now: datetime | None = None) -> dict:
    """{"ok": True, "architect_id", "architect", "slots"}: homeowners can find the architect from now on."""
    def make(row, rows, who):
        problem = _problem(row, rows)
        if problem:
            return _error(problem)
        made = architect_admin.add_architect(_profile(row), who.id, now, signup=row)
        if made["ok"]:
            portfolio_store.drop_signup(row["signup_id"])   # the PDF is in the architect's own folder now
        return {**made, "architect": row["name"]} if made["ok"] else made
    return _answer(signup_id, seen, make)


@architect_side.saves_safely("answer")
def give_back(signup_id: str, seen: str, reason: str, now: datetime | None = None) -> dict:
    """Not yet, with the reason the person reads at the next login."""
    reason = guard_rails.redact(" ".join(str(reason or "").split()))
    if len(reason) < 5:
        return _error("Please write what the architect should change. They read it at their next login.")
    if len(reason) > REASON_MAX:
        return _error(f"The reason can have {REASON_MAX} characters at most.")

    def make(row, rows, who):
        row.update(status=BACK, decided_at=accounts._stamp(now or datetime.now()), reason=reason)
        _save(rows)
        activity.record("admin_return_signup", role="admin", name="Admin", record_id=row["signup_id"], account_id=who.id)
        return {"ok": True, "name": row["name"]}
    return _answer(signup_id, seen, make)


# ---------- the demo reset ----------
def clear() -> int:
    """Every sign-up goes, with its PDF (tools.reset_demo_data, in the data lock). Returns how many there were."""
    rows = _rows()
    if rows:
        _save([])
    portfolio_store.drop_signup()
    return sum(r["status"] != APPROVED for r in rows)
