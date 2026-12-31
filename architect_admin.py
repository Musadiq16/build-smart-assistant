# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Phase 13c: the admin adds an architect and looks at one (read only). No Streamlit and no Gemini here.

add_architect(profile, admin_id)   one profile row, the working hours, a login with a generated first password; for an architect who
                                   signed up (architect_signup.approve): with the email, the password and the PDF of the sign-up
new_password()                     14 characters from `secrets`, no look-alike letters or digits
view(architect_id, admin_id)       what the admin may see of an architect: no decision, no hash, one 'view' row in the log

The first password is made here, hashed at once (bcrypt), and returned ONE time to the caller so the screen can show it. It is
never written in clear: not in a file, the activity log, a notice, an error report or the session. The architect must change it
at the first login (must_change = yes). The three files (architects, working hours, logins) are written in one data lock, and
the first two are put back as they were if the last write fails, so nothing is left half added. A demo reset removes an added
architect fully (tools.reset_demo_data, accounts.restore_demo_accounts).
"""
import contextlib
import re
import secrets
from datetime import datetime

import accounts
import activity
import alerts
import portfolio_store
import safe_files
import tools
import updates
import waiting

TITLES = ("Architect", "Junior Architect", "Graduate Architect", "Senior Architect", "Lead Architect", "Principal Architect")
WORK_TYPES = ("Residential", "Commercial", "Healthcare", "Education", "Hospitality", "Religious", "Cultural", "Civic",
              "Urban planning", "Interior", "Landscape", "Heritage", "Research")
DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
CLEAR_LETTERS = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnpqrstuvwxyz"   # no I, O, l, o
CLEAR_DIGITS = "23456789"                                             # no 0, 1
PASSWORD_LENGTH = 14
RATE_RANGE = (100, 100000)


def new_password() -> str:
    """A first password: 14 characters, at least one capital, one small letter and one digit, no look-alikes."""
    alphabet = CLEAR_LETTERS + CLEAR_DIGITS
    while True:
        made = "".join(secrets.choice(alphabet) for _ in range(PASSWORD_LENGTH))
        if any(c.isupper() for c in made) and any(c.islower() for c in made) and any(c.isdigit() for c in made):
            return made


def _whole(value, low: int, high: int):
    """The whole number in the range, or None. Text like '700' is fine; 7.5, True and 'abc' are not."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        number = value
    elif isinstance(value, float) and value == int(value):
        number = int(value)
    elif isinstance(value, str) and value.strip().isascii() and value.strip().isdecimal():
        number = int(value.strip())
    else:
        return None
    return number if low <= number <= high else None


def _time(text) -> str:
    """'9:00 AM' for '09:00 AM', '9 am' and so on; '' when it is not a time of the day."""
    made = tools.normalize_time(str(text or ""))
    try:
        return datetime.strptime(made, "%I:%M %p").strftime("%I:%M %p").lstrip("0")
    except ValueError:
        return ""


def _checked(profile: dict) -> dict:
    """{"error": reason} or {"row": ..., "hours": ...} from the form's values."""
    name = " ".join(str(profile.get("name") or "").split())
    city = " ".join(str(profile.get("city") or "").split())
    problem = accounts.name_problem(name) or accounts.city_problem(city)
    if problem:
        return {"error": problem}
    title = profile.get("title")
    types = list(profile.get("work_types") or [])
    specialty = profile.get("specialty")
    if title not in TITLES:
        return {"error": "Please choose the title from the list."}
    if specialty not in WORK_TYPES or not types or any(t not in WORK_TYPES for t in types):
        return {"error": "Please choose the specialty and the work types from the lists."}
    types = [specialty] + [t for t in dict.fromkeys(types) if t != specialty]
    years = _whole(profile.get("years_experience"), 0, 60)
    rate = _whole(profile.get("rate_pkr_per_sqft"), *RATE_RANGE)
    if years is None:
        return {"error": "The years of experience must be a whole number from 0 to 60."}
    if rate is None:
        return {"error": f"The rate must be a whole number of rupees per square foot, from {RATE_RANGE[0]} to {RATE_RANGE[1]}."}
    days = list(profile.get("days") or [])
    if not days or any(d not in DAYS for d in days) or len(set(days)) != len(days):
        return {"error": "Please choose the working days (Mon to Sun), each one once."}
    days.sort(key=DAYS.index)
    start, end, pause = _time(profile.get("start")), _time(profile.get("end")), _time(profile.get("pause")) if profile.get("pause") else ""
    if not start or not end:
        return {"error": "Please choose the start and the end time of the working day."}
    first, last = (datetime.strptime(t, "%I:%M %p") for t in (start, end))
    if (last - first).total_seconds() < 3600:
        return {"error": "The working day must be at least one hour, and the end must be after the start."}
    if pause and not first <= datetime.strptime(pause, "%I:%M %p") < last:
        return {"error": "The break must be at a time inside the working day."}
    return {"row": {"architect": name, "title": title, "city": city, "specialty": specialty, "work_types": "; ".join(types),
                    "years_experience": str(years), "rating": "New", "reviews": "0", "rate_pkr_per_sqft": str(rate),
                    "rate_source": "admin", "available_for_projects": "yes" if profile.get("available", "yes") == "yes" else "no",
                    "portfolio_projects": "0", "portfolio_file": ""},
            "hours": {"architect": name, "days": " ".join(days), "start": start, "end": end, "break": pause}}


def _next_id(*tables) -> str:
    numbers = [int(r["architect_id"][2:]) for t in tables for r in t if re.fullmatch(r"AR\d+", r.get("architect_id", ""))]
    return f"AR{max(numbers or [0]) + 1:03d}"


def _columns(file_name: str) -> list[str]:
    import csv
    with open(tools.DATA_DIR / file_name, newline="", encoding="utf-8-sig") as f:
        return [c for c in next(csv.reader(f)) if c]


NAME_TAKEN = "An architect with this name is already on Build Smart."


def name_taken(name: str, architects) -> bool:
    """F8 (25 December 2026): names are compared by their words without titles, as the chat finds an architect by name."""
    return any(tools.name_words(r["architect"]) == tools.name_words(name) for r in architects)


def add_architect(profile: dict, admin_id: str = "admin", now: datetime | None = None, signup: dict | None = None) -> dict:
    """
    The form of the admin's Accounts tab. {"ok": True, "architect_id", "login_name", "password"} (the password is shown once by
    the caller and never kept) or {"ok": False, "error": ...} with nothing written.
    signup: the row of an architect who signed up. Then the login is the email with the password they chose ("password" is ""), the
    PDF comes with them, and the sign-up is closed in the same step.
    """
    now = now or datetime.now()
    made = _checked(profile)
    if "error" in made:
        return {"ok": False, "error": made["error"]}
    row, hours = made["row"], made["hours"]
    if signup:
        row["rate_source"] = "architect"
    if not tools.name_words(row["architect"]):
        return {"ok": False, "error": "Please write the architect's name, not only a title."}
    base = signup["email"] if signup else accounts.suggested_login_name(row["architect"])
    if not signup and not re.fullmatch(r"[a-z][a-z0-9._-]{2,39}", base):
        return {"ok": False, "error": "The name is too short to make a login name from. Please write the full name."}
    with tools.data_lock():
        architects, hours_rows = tools.read_rows("architects.csv"), tools.read_rows("working_hours.csv")
        if architects.unreadable or hours_rows.unreadable:
            return {"ok": False, "error": "architects.csv or working_hours.csv cannot be read now. See the Data check tab."}
        if name_taken(row["architect"], architects):
            return {"ok": False, "error": NAME_TAKEN}
        logins = accounts._read(accounts.ARCHITECTS)
        taken = {r["login_name"].lower() for r in logins}
        if signup and base in taken:
            return {"ok": False, "error": "Another architect already logs in with this email."}
        login_name, n = base, 1
        while login_name in taken:
            n += 1
            login_name = accounts.suggested_login_name(row["architect"], str(n))
        row["architect_id"] = _next_id(architects, logins, accounts.roster())
        password = "" if signup else new_password()
        login = {"architect_id": row["architect_id"], "architect": row["architect"], "login_name": login_name,
                 "password_hash": signup["password_hash"] if signup else accounts.hash_password(password),
                 "must_change": "no" if signup else "yes", "updated_at": accounts._stamp(now)}
        paths = [tools.DATA_DIR / name for name in ("architects.csv", "working_hours.csv", *((accounts.ARCHITECTS,) if signup else ()))]
        old = {path: path.read_bytes() if path.exists() else None for path in paths}
        try:
            portfolio_store.clear_uploads(row["architect_id"])   # an ID can come back after a reset: it starts with no upload
            if signup:
                portfolio_store.take_over(signup["signup_id"], signup["pdf"], row, int(signup["pdf_pages"]))
            tools.write_rows("architects.csv", list(architects) + [row], _columns("architects.csv"))
            tools.write_rows("working_hours.csv", list(hours_rows) + [hours], _columns("working_hours.csv"))
            accounts._write(accounts.ARCHITECTS, logins + [login], accounts.ARCHITECT_COLUMNS)
            if signup:   # closed in the same step: its password is only in the architect's login from now on
                closed = {**signup, "status": "approved", "password_hash": "", "architect_id": row["architect_id"],
                          "decided_at": accounts._stamp(now), "reason": ""}
                accounts._write(accounts.SIGNUPS, [closed if r["signup_id"] == signup["signup_id"] else r
                                                   for r in accounts._read(accounts.SIGNUPS)], accounts.SIGNUP_COLUMNS)
        except Exception:
            kept = safe_files.put_back(old)   # nothing is left half added
            if signup:
                with contextlib.suppress(OSError):
                    portfolio_store.clear_uploads(row["architect_id"])
            tools.files_saved.set(kept)   # so the message does not say that something was saved
            raise
        tools.ensure_slot_calendar()
        slots = sum(s["architect"] == row["architect"] for s in tools.read_rows("consultation_slots.csv"))
    activity.record("admin_approve_signup" if signup else "admin_add_architect", kind="change", role="admin", name="Admin",
                    record_id=row["architect_id"], account_id=admin_id, reason=f"architect {row['architect']}")
    updates.emit("signup_approved" if signup else "admin_architect_added",
                 {"architect": row["architect"], "architect_id": row["architect_id"]})
    return {"ok": True, "architect_id": row["architect_id"], "login_name": login_name, "password": password, "slots": slots}


def view(architect_id: str, admin_id: str = "admin", now: datetime | None = None, log: bool = True) -> dict:
    """What the admin may look at for one architect, read only: {} when there is no such architect."""
    profile = next((dict(r) for r in tools.read_rows("architects.csv") if r.get("architect_id") == architect_id), None)
    if profile is None:
        return {}
    name = profile["architect"]
    who = accounts.Identity("architect", architect_id, name)
    login = accounts.architect_by_id(architect_id) or {}
    if log:
        activity.record("admin_view_architect", kind="view", role="admin", name="Admin", record_id=architect_id,
                        account_id=admin_id)
    return {"profile": profile, "hours": tools.working_hours(name)["text"],
            "login": {"login_name": login.get("login_name", ""), "has_login": bool(login.get("password_hash")),
                      "must_change": login.get("must_change") == "yes"},
            "waiting": waiting.architect_items(architect_id, name, now),
            "alerts": [f"{alerts.heading(group)}: {a['text']}" for group, lines in alerts.grouped(alerts.architect(who, now))
                       for a in lines],
            "notices": [{"when": n.get("created_at", ""), "text": updates.text(n, "english")}
                        for n in updates.feed(who, limit=10)]}
