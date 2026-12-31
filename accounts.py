# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Phase 9b: accounts and identity (review finding S1). Every homeowner, every architect and the admin has their own login.

This is the ONE module that keeps accounts. Nothing else reads or writes the account files, so the move to Postgres
(after the deployment class) changes only the small storage layer at the top of this file (_read, _write, the file names).

    Identity(role, id, name)      who is acting: "homeowner" (HO001), "architect" (AR001) or "admin"
    current() / set_current()     the identity of this run (a context variable, set by the screen at the start of each run
                                  like tools.set_session_day). The tools take the homeowner from here, never from Gemini
    signup(...)                   a homeowner makes their own account (email unique, bcrypt)
                                  an architect's own sign-up is in architect_signup.py; its login ("applicant") is found here
    login(kind, who, password)    homeowner (email), architect (login name or email) or admin (user name): the same message for a wrong
                                  password, an unknown account and a locked one; 5 wrong tries = 5 minutes. A try is counted
                                  before the slow password check, so many tries at the same moment do not get past the 5
    change_password(...), admin_create_architect_login(...), admin_reset_password(...)
    block(...), unblock(...)      the Build Smart team closes an account for a time (conduct.py); blocked(identity) says so
    mark_fits(identity, mark)     is this still the login of this account? The fingerprint kept at login changes with the password

Passwords: bcrypt hashes only (8 to 72 bytes: bcrypt's own limit). A password, a hash or a typed email never goes to a log,
a reply or a screen. A missing account still runs one bcrypt check against a dummy hash, so time and message never say
whether an email exists. The lockout counts per typed name (an HMAC of it, made from the app's secret with its own label, so
the file holds no typed text and the key is never in the code).

Files in the data folder: homeowners.csv, architect_logins.csv, architect_signups.csv, login_attempts.csv. The admin has no file: the hash of the
one admin password is in .env (ADMIN_PASSWORD_HASH, made by make_admin_hash.py) with the user name ADMIN_USERNAME.
"""
import contextlib
import contextvars
import csv
import functools
import hashlib
import hmac
import os
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

import bcrypt

import safe_files

ROUNDS = 12   # bcrypt's work factor; a test lowers it (accounts.ROUNDS = 4) to stay fast, and one test proves the default
MIN_BYTES, MAX_BYTES = 8, 72
LOGIN_NAME_MAX = 40   # the most characters of an architect's login name (admin_create_architect_login checks it)
FREE_TRIES = 5
LOCK = timedelta(minutes=5)
SIGNUPS_PER_HOUR = "BUILD_SMART_SIGNUPS_PER_HOUR"
DEFAULT_SIGNUPS_PER_HOUR = 20
SIGNUPS_PER_DAY = "BUILD_SMART_SIGNUPS_PER_DAY"   # QUOTA (22 December 2026): on top of the hour's limit, for the whole app
DEFAULT_SIGNUPS_PER_DAY = 30
ADMIN_USER = "ADMIN_USERNAME"
ADMIN_HASH = "ADMIN_PASSWORD_HASH"

HOMEOWNERS = "homeowners.csv"
ARCHITECTS = "architect_logins.csv"
ATTEMPTS = "login_attempts.csv"
SIGNUPS = "architect_signups.csv"   # architects who signed up themselves, until the Build Smart team says yes (architect_signup.py)
BLOCKED = "blocked_accounts.csv"   # the accounts the Build Smart team has closed (conduct.py)
ACCOUNT_FILES = (HOMEOWNERS, ARCHITECTS, ATTEMPTS, SIGNUPS, BLOCKED)   # never copied over by a demo reset, never listed as records
HOMEOWNER_COLUMNS = ["homeowner_id", "name", "email", "city", "password_hash", "must_change", "created_at"]
ARCHITECT_COLUMNS = ["architect_id", "architect", "login_name", "password_hash", "must_change", "updated_at"]
ATTEMPT_COLUMNS = ["key", "count", "locked_until", "updated_at"]
SIGNUP_COLUMNS = ["signup_id", "email", "password_hash", "status", "name", "city", "title", "phone", "adult", "specialty", "work_types",
                  "years_experience", "rate_pkr_per_sqft", "days", "start", "end", "break", "pdf", "pdf_pages", "created_at", "sent_at",
                  "decided_at", "reason", "architect_id"]
BLOCKED_COLUMNS = ["role", "id", "name", "reason", "since", "taking_before"]
KEY_LABEL = b"Build Smart login attempts key, version 1"   # not the activity log's label, and never an approval link's
MARK_LABEL = b"Build Smart login fingerprint key, version 1"   # F2: the key of the fingerprints, a label of its own

WRONG = "The login or password is not right."
NOT_NOW = "The login cannot be checked at this moment. Please try again in a minute."
CLOSED = "Your account is blocked by the Build Smart team."
SIGNUP_FULL = "Too many new accounts were made in the last hour. Please try again later."
SIGNUP_DAY_FULL = "Too many new accounts were made in the last 24 hours. Please try again tomorrow."
# Phase 13c: the admin paused new sign-ups (switches.py). The person may not read English, so the message is in the three
# languages of the app, one under the other.
SIGNUP_PAUSED = {
    "english": "New sign-ups are paused for now. Please try again later. If you already have an account, please log in.",
    "roman_urdu": "Naye sign-up abhi rok diye gaye hain. Barah-e-karam baad mein koshish karein. Agar aap ka account pehle "
                  "se hai to log in karein.",
    "urdu_script": "نئے سائن اپ فی الحال روک دیے گئے ہیں۔ براہ کرم بعد میں کوشش کریں۔ اگر آپ کا اکاؤنٹ پہلے سے ہے تو لاگ ان کریں۔"}

# F2 (25 December 2026): an open login ended, because its password or its account changed (in the activity log, and to the person).
ACCOUNT_CHANGED = "the password or the account was changed"
LOGIN_ENDED = {
    "english": "You are logged out, because the password or the account was changed. Please log in again.",
    "roman_urdu": "Aap log out ho gaye hain, kyun ke password ya account badal gaya hai. Barah-e-karam dobara log in karein.",
    "urdu_script": "آپ لاگ آؤٹ ہو گئے ہیں، کیونکہ پاس ورڈ یا اکاؤنٹ بدل گیا ہے۔ براہ کرم دوبارہ لاگ ان کریں۔"}


# ---------- who is acting ----------
@dataclass(frozen=True)
class Identity:
    role: str    # "homeowner", "architect", "admin" or "applicant" (an architect who signed up and waits: nobody in the app yet)
    id: str      # HO001, AR001, AS001 or "admin"
    name: str    # the display name (never a key: matching is by id)
    # The fingerprint of the open login (access.current), "" without one: it goes with every call to our MCP server.
    mark: str = field(default="", compare=False, repr=False)


_current = contextvars.ContextVar("build_smart_identity", default=None)


def set_current(identity) -> None:
    """The identity of this run. The screen sets it at the start of every run (each run has its own thread)."""
    _current.set(identity)


def current():
    return _current.get()


@contextlib.contextmanager
def acting(identity):
    """Run a block as this identity (the signed email link acts as its visit's architect), then put the old one back."""
    token = _current.set(identity)
    try:
        yield
    finally:
        _current.reset(token)


def limit_key(identity) -> str:
    """The key of this account's message limits: stable, the same in every chat and tab (closes QUOTA), 12 hex digits."""
    return hashlib.sha256(f"build smart account {identity.role} {identity.id}".encode("utf-8")).hexdigest()[:12]


# ---------- the storage layer (the only part the Postgres move changes) ----------
def data_dir() -> Path:
    import tools   # here, not at the top: tools.py imports this module
    return tools.DATA_DIR


def _lock():
    return safe_files.locked(data_dir())


def _read(name: str) -> list[dict]:
    path = data_dir() / name
    if not path.exists():
        return []
    with open(path, newline="", encoding="utf-8-sig") as f:
        return [{k: (v or "") for k, v in row.items() if k} for row in csv.DictReader(f)]


def _write(name: str, rows: list[dict], columns: list[str]) -> None:
    safe_files.write_csv(data_dir() / name, rows, columns, extrasaction="ignore")


# ---------- passwords ----------
def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(ROUNDS)).decode("ascii")


_dummy = {}


def _dummy_hash() -> str:
    """A hash nobody has the password of, made at the same cost, for the check of an account that does not exist."""
    if _dummy.get("rounds") != ROUNDS:
        _dummy.update(rounds=ROUNDS, hash=hash_password(os.urandom(16).hex()))
    return _dummy["hash"]


def _matches(password: str, stored: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), stored.encode("ascii"))
    except (ValueError, UnicodeError):
        return False


def password_problem(password: str, *, same_as=()) -> str:
    """'' when the password may be used, else why not (shown to the person; never the password)."""
    raw = (password or "").encode("utf-8")
    if len(raw) < MIN_BYTES:
        return f"The password must have at least {MIN_BYTES} characters."
    if len(raw) > MAX_BYTES:
        return f"The password is too long (at most {MAX_BYTES} bytes)."
    if any(password.strip().lower() == str(other).strip().lower() for other in same_as if other):
        return "The password must not be the same as your name, email or login name."
    if too_common(password):
        return "This password is one of the first that people try. Please choose another one, for example three words that only you put together."
    return ""


# Passwords of 8 characters and more from the top of the public lists of leaked ones, and the ones that this app invites to. NIST asks for such a
# list instead of rules about capital letters and signs (SP 800-63B-4). The first part of a word with numbers or signs behind it counts too.
COMMON = set("""password passw0rd p@ssword p@ssw0rd password1 qwerty qwertyuiop qwerty123 1q2w3e4r 1qaz2wsx q1w2e3r4 asdfghjkl zxcvbnm zaq12wsx iloveyou sunshine princess
football baseball basketball superman batman monkey dragon master welcome letmein trustno1 whatever computer internet starwars michael jennifer jordan
samsung google facebook instagram whatsapp administrator admin administrator changeme secret default testtest test user guest login access hello freedom
pakistan zindabad pakistanzindabad islamabad peshawar karachi lahore bismillah allah muhammad mashallah assalam cricket babarazam shahidafridi buildsmart
architect homeowner build smart house abcd abc abcdef abcdefg""".split())


def too_common(password: str) -> bool:
    word = re.sub(r"\s+", "", password.lower())
    stem = re.sub(r"[\d\W_]+$", "", word)
    steps = {ord(b) - ord(a) for a, b in zip(word, word[1:])}
    return word in COMMON or (stem in COMMON and len(word) - len(stem) <= 5) or steps in ({0}, {1}, {-1}) or bool(re.fullmatch(r"(.{1,4}?)\1+", word))


def is_bcrypt_hash(text: str) -> bool:
    return bool(re.fullmatch(r"\$2[aby]\$\d\d\$[./A-Za-z0-9]{53}", text or ""))


# ---------- the fingerprint of a login (F2, 25 December 2026): an old login ends when its account changes ----------
@functools.lru_cache(maxsize=1)
def _mark_key() -> bytes:
    """
    The key of the fingerprints, made once for each start of the app: the open logins live only in its memory too. So no login ends
    when another program holds the file of the app's secret for a moment (email_approval.secret gives another key then, if it never read it).
    """
    import email_approval   # here, not at the top: it imports the data modules
    return hmac.new(email_approval.secret(), MARK_LABEL, hashlib.sha256).digest()


def mark_of(identity, stored: str) -> str:
    """
    The fingerprint of a login: an HMAC over the account ID and its password hash. Another password, or the same ID in other
    hands, gives another fingerprint. The browser session keeps it; it is never shown, logged or saved. '' without a hash.
    """
    if not stored:
        return ""
    who = admin_user() if identity.role == "admin" else identity.id
    return hmac.new(_mark_key(), f"{identity.role}:{who}:{stored}".encode("utf-8"), hashlib.sha256).hexdigest()


def _stored_now(identity):
    """
    The password hash this account has now. '' when a readable file has no such account (or no admin login is set up). None
    when nobody can say: the file is missing, empty, broken or held by another program at this moment. It runs on every
    refresh of every screen, so it reads only as far as the account and takes no lock (a write replaces the file in one step).
    A blocked account has no login: '' too, so its open pages, its Slack line and its calls to the MCP server end.
    """
    if identity.role == "admin":
        return _admin_hash()
    try:
        if blocked(identity):
            return ""
    except (OSError, UnicodeError, csv.Error):
        return None
    name, key = {"homeowner": (HOMEOWNERS, "homeowner_id"), "applicant": (SIGNUPS, "signup_id")}.get(identity.role,
                                                                                                     (ARCHITECTS, "architect_id"))
    try:
        with open(data_dir() / name, newline="", encoding="utf-8-sig") as f:
            rows = csv.reader(f)
            columns = next(rows, [])
            if key not in columns or "password_hash" not in columns:
                return None
            at, hash_at = columns.index(key), columns.index("password_hash")
            for row in rows:
                if len(row) > max(at, hash_at) and row[at] == identity.id:
                    return row[hash_at]
    except (OSError, UnicodeError, csv.Error):
        return None
    return ""


def mark_now(identity) -> str:
    """The fingerprint of this account as it is now, '' when there is none."""
    return mark_of(identity, _stored_now(identity) or "")


def login_now(identity) -> tuple[str, bool]:
    """(the fingerprint of this account as it is now, do we know it). Not known: its file is missing or held by another program."""
    stored = _stored_now(identity)
    return (mark_of(identity, stored) if stored else ""), stored is not None


def mark_fits(identity, mark) -> bool:
    """
    Is a login with this fingerprint still the login of this account? Only a readable file can end it: while the file is
    missing or held by another program, a login that has a fingerprint goes on.
    """
    stored = _stored_now(identity)
    if stored is None:
        return bool(mark)
    now = mark_of(identity, stored)
    return bool(mark and now) and hmac.compare_digest(mark, now)


# ---------- a blocked account (27 December 2026, conduct.py) ----------
def blocked(identity) -> dict | None:
    """The row of a homeowner or an architect whose account is blocked, else None. OSError when the file is held at this moment."""
    return next((r for r in _read(BLOCKED) if (r["role"], r["id"]) == (identity.role, identity.id)), None)


def blocked_accounts() -> list[dict]:
    with _lock():
        return _read(BLOCKED)


def block(identity, reason: str, taking_before: str = "", now: datetime | None = None) -> None:
    """The caller (conduct.py) has checked who may do this, and holds the data lock."""
    rows = [r for r in _read(BLOCKED) if (r["role"], r["id"]) != (identity.role, identity.id)]
    _write(BLOCKED, rows + [{"role": identity.role, "id": identity.id, "name": identity.name, "reason": reason,
                             "since": _stamp(now or datetime.now()), "taking_before": taking_before}], BLOCKED_COLUMNS)


def unblock(role: str, account_id: str) -> dict | None:
    """The row that was taken out, or None when this account is not blocked."""
    rows = _read(BLOCKED)
    row = next((r for r in rows if (r["role"], r["id"]) == (role, account_id)), None)
    if row:
        _write(BLOCKED, [r for r in rows if r is not row], BLOCKED_COLUMNS)
    return row


# ---------- the lockout: 5 wrong tries = 5 minutes, the same for a name that does not exist ----------
def _key_of(kind: str, who: str) -> str:
    import email_approval   # here, not at the top: it imports the data modules
    secret = hmac.new(email_approval.secret(), KEY_LABEL, hashlib.sha256).digest()
    return hmac.new(secret, f"{kind}:{(who or '').strip().lower()}".encode("utf-8"), hashlib.sha256).hexdigest()[:24]


def _stamp(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%d %H:%M:%S")


def _moment(text: str):
    try:
        return datetime.strptime(text, "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None


def wait_seconds(kind: str, who: str, now: datetime | None = None) -> int:
    """How long this login must wait (0: it may try now)."""
    now = now or datetime.now()
    key = _key_of(kind, who)
    with _lock():
        row = next((r for r in _read(ATTEMPTS) if r["key"] == key), None)
    until = _moment(row["locked_until"]) if row else None
    return max(0, int((until - now).total_seconds()) + 1) if until and until > now else 0


def _count_wrong(kind: str, who: str, now: datetime) -> bool:
    """Count one try as wrong (the right password clears the count); True when it started the 5 minutes."""
    key = _key_of(kind, who)
    with _lock():
        rows = _read(ATTEMPTS)
        # a row that is quiet for a day goes away, so the file never grows without end
        rows = [r for r in rows if (_moment(r["updated_at"]) or now) > now - timedelta(days=1)]
        row = next((r for r in rows if r["key"] == key), None)
        if row is None:
            row = {"key": key, "count": "0", "locked_until": "", "updated_at": ""}
            rows.append(row)
        count = int(row["count"] or 0) + 1
        locked = count >= FREE_TRIES
        row.update(count="0" if locked else str(count), updated_at=_stamp(now),
                   locked_until=_stamp(now + LOCK) if locked else row["locked_until"])
        _write(ATTEMPTS, rows, ATTEMPT_COLUMNS)
    return locked


def _clear_attempts(kind: str, who: str) -> None:
    key = _key_of(kind, who)
    with _lock():
        rows = _read(ATTEMPTS)
        kept = [r for r in rows if r["key"] != key]
        if len(kept) != len(rows):
            _write(ATTEMPTS, kept, ATTEMPT_COLUMNS)


def clear_all_attempts() -> None:
    """The demo reset: nobody stays locked out."""
    with _lock():
        if _read(ATTEMPTS):
            _write(ATTEMPTS, [], ATTEMPT_COLUMNS)


def locked_logins(now: datetime | None = None) -> dict:
    """
    Phase 13b, for the admin's alerts: the logins that are locked now. {"names": [the account names], "other": how many
    locks are on a name that is no account}. The lock file holds only keys (an HMAC of the typed name), so each account is
    found by making its key again; a key that fits no account counts as "other". Never a typed name, never a password.
    """
    now = now or datetime.now()
    with _lock():
        locked = {r["key"] for r in _read(ATTEMPTS) if (_moment(r["locked_until"]) or datetime.min) > now}
        homeowners = _read(HOMEOWNERS)
        logins, signups = _read(ARCHITECTS), _read(SIGNUPS)
    names = []
    for kind, who, name in ([("homeowner", r["email"], r["name"]) for r in homeowners]
                            + [("architect", r["login_name"], r["architect"]) for r in logins if r.get("login_name")]
                            + [("architect", r["email"], f"{r['name'] or 'a new architect'} ({r['signup_id']})") for r in signups
                               if r.get("password_hash")]
                            + [("admin", admin_user(), "the admin")]):
        key = _key_of(kind, who)
        if key in locked:
            locked.discard(key)
            names.append(name)
    return {"names": names, "other": len(locked)}


def locked_text(seconds: int) -> str:
    minutes = max(1, -(-seconds // 60))
    return f"Too many wrong tries. Please wait {minutes} minute{'' if minutes == 1 else 's'} and try again."


# ---------- the activity log (rows never hold a password, a hash or a typed login) ----------
def _log(action: str, result: str, role: str, account_id: str, name: str = "", reason: str = "") -> None:
    import activity   # here, not at the top: activity.py imports this module
    activity.record(action, result, kind="access", role=role, name=name, record_id=account_id or "unknown",
                    reason=reason, account_id=account_id)


# ---------- homeowners ----------
def _norm_email(email: str) -> str:
    return " ".join((email or "").split()).lower()


def _find_homeowner(email: str):
    email = _norm_email(email)
    return next((r for r in _read(HOMEOWNERS) if r["email"].lower() == email), None)


def homeowner_by_id(homeowner_id: str):
    return next((r for r in _read(HOMEOWNERS) if r["homeowner_id"] == homeowner_id), None)


def homeowner_identity(row) -> Identity:
    return Identity("homeowner", row["homeowner_id"], row["name"])


def name_problem(name: str) -> str:
    name = " ".join((name or "").split())
    if not 2 <= len(name) <= 60 or not re.fullmatch(r"[A-Za-z][A-Za-z .'\-]*", name):
        return "Please write your name in English letters (2 to 60 characters)."
    return ""


def city_problem(city: str) -> str:
    city = " ".join((city or "").split())
    if not 2 <= len(city) <= 40 or not re.fullmatch(r"[A-Za-z ]+", city):
        return "Please write the city with letters and spaces only (at most 40 characters)."
    return ""


def email_problem(email: str) -> str:
    email = _norm_email(email)
    if len(email) > 120 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        return "Please write a real email address."
    return ""


def _signups_allowed(now: datetime) -> int:
    raw = str(os.environ.get(SIGNUPS_PER_HOUR, "")).strip()
    return int(raw) if raw.isascii() and raw.isdecimal() else DEFAULT_SIGNUPS_PER_HOUR


def _signups_allowed_per_day() -> int:
    raw = str(os.environ.get(SIGNUPS_PER_DAY, "")).strip()
    return int(raw) if raw.isascii() and raw.isdecimal() else DEFAULT_SIGNUPS_PER_DAY


def signup_usage(now: datetime | None = None) -> dict:
    """Phase 13b, for the admin's alerts: sign-ups in the last hour and in the last 24 hours, and the two caps. Homeowners and
    architects count together."""
    now = now or datetime.now()
    with _lock():
        rows = _read(HOMEOWNERS) + _read(SIGNUPS)
    made = [_moment(r["created_at"]) or datetime.min for r in rows]
    return {"hour": sum(m > now - timedelta(hours=1) for m in made), "hour_cap": _signups_allowed(now),
            "day": sum(m > now - timedelta(hours=24) for m in made), "day_cap": _signups_allowed_per_day()}


def signup_closed(role: str, now: datetime) -> str:
    """'' when one more account may be made now, else why not (and one row in the activity log). The caller holds the lock."""
    used = signup_usage(now)
    if used["hour"] >= used["hour_cap"]:
        _log("signup", "refused", role, "", reason="the sign-up limit of the hour")
        return SIGNUP_FULL
    if used["day"] >= used["day_cap"]:
        _log("signup", "refused", role, "", reason="the sign-up limit of the day")
        return SIGNUP_DAY_FULL
    return ""


def signup(name: str, email: str, password: str, city: str, now: datetime | None = None) -> dict:
    """
    A homeowner makes their own account. {"ok": True, "identity": Identity, "mark": the login's fingerprint} or {"ok": False,
    "error": ...}.
    The email must be new (ignoring capital letters); at most 20 sign-ups an hour and 30 in any 24 hours for the whole app. An email that is
    already used is said at sign-up: it cannot be hidden there.
    """
    now = now or datetime.now()
    import switches   # here, not at the top: switches.py uses the activity log
    if switches.signups_paused():   # phase 13c: checked here, so no screen can sign anybody up while it is on
        _log("signup", "refused", "homeowner", "", reason="sign-ups are paused by the admin")
        return {"ok": False, "paused": True, "error": "\n\n".join(SIGNUP_PAUSED.values())}
    name, city, email = " ".join((name or "").split()), " ".join((city or "").split()), _norm_email(email)
    problem = (name_problem(name) or email_problem(email) or password_problem(password, same_as=(name, email))
               or city_problem(city))
    if problem:
        return {"ok": False, "error": problem}
    with _lock():
        rows = _read(HOMEOWNERS)
        closed = signup_closed("homeowner", now)
        if closed:
            return {"ok": False, "error": closed}
        if any(r["email"].lower() == email for r in rows):
            _log("signup", "refused", "homeowner", "", reason="the email is already used")
            return {"ok": False, "error": "This email already has an account. Please log in instead."}
        number = max([int(r["homeowner_id"][2:]) for r in rows if re.fullmatch(r"HO\d+", r["homeowner_id"])] or [0]) + 1
        row = {"homeowner_id": f"HO{number:03d}", "name": name, "email": email, "city": city,
               "password_hash": hash_password(password), "must_change": "no", "created_at": _stamp(now)}
        _write(HOMEOWNERS, rows + [row], HOMEOWNER_COLUMNS)
    _log("signup", "done", "homeowner", row["homeowner_id"], row["name"])
    made = homeowner_identity(row)
    return {"ok": True, "identity": made, "mark": mark_of(made, row["password_hash"])}


# ---------- architects and the admin ----------
def _architect_login(login_name: str):
    login_name = (login_name or "").strip().lower()
    return next((r for r in _read(ARCHITECTS) if r["login_name"].lower() == login_name), None)


def _signup_row(email: str):
    """The sign-up with this email that still has its own login (after the team's yes the login is an architect's)."""
    email = _norm_email(email)
    return next((r for r in _read(SIGNUPS) if email and r["email"].lower() == email and r.get("password_hash")), None)


def architect_by_id(architect_id: str):
    return next((r for r in _read(ARCHITECTS) if r["architect_id"] == architect_id), None)


def roster() -> list[dict]:
    """Every architect of Build Smart (architects.csv) with their login, for the admin's Logins tab. Never a hash."""
    path = data_dir() / "architects.csv"
    if not path.exists():
        return []
    with open(path, newline="", encoding="utf-8-sig") as f:
        architects = [r for r in csv.DictReader(f) if r.get("architect_id")]
    logins = {r["architect_id"]: r for r in _read(ARCHITECTS)}
    return [{"architect_id": a["architect_id"], "architect": a["architect"],
             "login_name": logins.get(a["architect_id"], {}).get("login_name", ""),
             "has_login": a["architect_id"] in logins and bool(logins[a["architect_id"]].get("password_hash")),
             "must_change": logins.get(a["architect_id"], {}).get("must_change") == "yes"} for a in architects]


def added_architects() -> list[dict]:
    """
    Phase 13c: the architects the admin added (not in the clean copy demo_data/architects.csv), with their login name. A
    demo reset removes them, so the admin's reset button lists them first.
    """
    demo = Path(__file__).parent / "demo_data" / "architects.csv"
    if not demo.exists():
        return []
    with open(demo, newline="", encoding="utf-8-sig") as f:
        known = {r["architect_id"] for r in csv.DictReader(f) if r.get("architect_id")}
    return [r for r in roster() if r["architect_id"] not in known]


def suggested_login_name(architect: str, number: str = "") -> str:
    """'ahmed.mehmood' for 'Ar. Ahmed Mehmood'. number: put at the end when that name is taken. F8 (25 December 2026): with the
    number it still has at most 40 characters, the most a login name may have."""
    import records   # here, not at the top: its imports lead back to this module
    words = [w for w in re.findall(r"[a-z]+", architect.lower()) if w not in records.TITLE_WORDS]
    return ".".join(words)[:LOGIN_NAME_MAX - len(number)].rstrip(".") + number


def _admin_hash() -> str:
    """The admin's hash from .env (it may stand in quotes), '' when there is none or when it is no bcrypt hash."""
    value = os.environ.get(ADMIN_HASH, "").strip().strip("'\"")
    return value if is_bcrypt_hash(value) else ""


def _admin_configured() -> bool:
    return bool(_admin_hash())


def admin_ready() -> bool:
    """True when ADMIN_PASSWORD_HASH holds a real bcrypt hash (the admin login can work)."""
    return _admin_configured()


def admin_user() -> str:
    return (os.environ.get(ADMIN_USER, "") or "admin").strip().lower()


# ---------- logging in ----------
@dataclass
class LoginResult:
    ok: bool
    identity: Identity | None = None
    error: str = ""
    wait: int = 0
    must_change: bool = False
    reason: str = ""   # a blocked account: why, in the words of the Build Smart team
    mark: str = field(default="", repr=False)   # F2: the fingerprint of this login, never printed


def _lookup(kind: str, who: str):
    """(account row or None, its stored hash, the identity). The admin comes from .env."""
    if kind == "homeowner":
        row = _find_homeowner(who)
        return row, (row or {}).get("password_hash", ""), (homeowner_identity(row) if row else None)
    if kind == "architect":
        row = _architect_login(who)
        if row is None and (row := _signup_row(who)):   # an architect who signed up: the pages of the sign-up, nothing else
            return row, row["password_hash"], Identity("applicant", row["signup_id"], row["name"] or "New architect")
        return row, (row or {}).get("password_hash", ""), (Identity("architect", row["architect_id"], row["architect"])
                                                           if row else None)
    if kind == "admin":
        if (who or "").strip().lower() == admin_user() and _admin_configured():
            return {"must_change": "no"}, _admin_hash(), Identity("admin", "admin", "Admin")
        return None, "", None
    raise ValueError(f"unknown kind {kind}")


def login(kind: str, who: str, password: str, now: datetime | None = None) -> LoginResult:
    """
    Check a login. kind: "homeowner" (who = the email), "architect" (the login name) or "admin" (the user name). The same
    answer for a wrong password, an unknown account and a locked one, and one bcrypt check every time. Every try is in the
    activity log with the account id, or "unknown", never what was typed.
    F7 (25 December 2026): the wait is read and the try is counted in one step under the lock, before the slow password check:
    of 20 tries at the same moment only 5 get a check. The right password takes the count away again.
    """
    now = now or datetime.now()
    role = kind
    started = False
    try:
        with _lock():
            account, stored, identity = _lookup(kind, who)
            wait = wait_seconds(kind, who, now)
            if not wait:
                started = _count_wrong(kind, who, now)
    except PermissionError:   # the file of the counts is open in another program: a try that cannot be counted is not checked
        _log("login", "refused", role, "", reason="the try could not be counted")
        return LoginResult(False, error=NOT_NOW)
    if wait:
        _log("login", "refused", role, identity.id if identity else "", reason="tried during the wait")
        return LoginResult(False, error=locked_text(wait), wait=wait)
    good = _matches(password or "", stored or _dummy_hash())   # always one check, so the time says nothing
    if good and account is not None and stored:
        with contextlib.suppress(PermissionError):   # the file is held right now: the count stays, the right password gets in
            _clear_attempts(kind, who)
        try:
            closed = blocked(identity)
        except OSError:   # nobody can say right now whether the account is blocked
            return LoginResult(False, error=NOT_NOW)
        if closed:   # said only to the person with the right password
            _log("login", "refused", identity.role, identity.id, identity.name, reason="the account is blocked")
            return LoginResult(False, error=CLOSED, reason=closed["reason"])
        _log("login", "done", identity.role, identity.id, identity.name)
        return LoginResult(True, identity, must_change=account.get("must_change") == "yes", mark=mark_of(identity, stored))
    _log("login", "refused", role, identity.id if identity else "", reason="wrong password" if not started
         else "wrong password: locked for 5 minutes")
    if started:
        return LoginResult(False, error=locked_text(int(LOCK.total_seconds())), wait=int(LOCK.total_seconds()))
    return LoginResult(False, error=WRONG)


def log_open_login(identity, how: str) -> None:
    """A login that was opened without a password (demo_door.py). The row says how."""
    _log("login", "done", identity.role, identity.id, identity.name, how)


def log_logout(identity, reason: str = "") -> None:
    _log("logout", "done", identity.role, identity.id, identity.name, reason)


# ---------- changing passwords ----------
def change_password(identity, old: str, new: str, now: datetime | None = None) -> dict:
    """A person changes their own password (the old one is needed). The admin's is changed with make_admin_hash.py. The answer
    has the new fingerprint ("mark"), so the login that changed it goes on; every other open login of the account ends.
    A wrong old password counts towards the same 5 tries as the login (24 December 2026), so an open screen is no place to guess it.
    As in login(): the wait is read and the try is counted before the slow check, and the right password clears the count."""
    now = now or datetime.now()
    if identity.role not in ("homeowner", "architect"):
        return {"ok": False, "error": "This password is changed with make_admin_hash.py and the .env file."}
    kind = identity.role
    with _lock():
        if kind == "homeowner":
            rows, columns, key = _read(HOMEOWNERS), HOMEOWNER_COLUMNS, "homeowner_id"
            file_name = HOMEOWNERS
        else:
            rows, columns, key = _read(ARCHITECTS), ARCHITECT_COLUMNS, "architect_id"
            file_name = ARCHITECTS
        row = next((r for r in rows if r[key] == identity.id), None)
        who, started = (row or {}).get("email" if kind == "homeowner" else "login_name", ""), False   # as it is typed at the login
        if row is not None:
            wait = wait_seconds(kind, who, now)
            if wait:
                _log("change_password", "refused", kind, identity.id, reason="tried during the wait")
                return {"ok": False, "error": locked_text(wait)}
            try:
                started = _count_wrong(kind, who, now)
            except PermissionError:   # the file of the counts is held by another program: a try that cannot be counted is not checked
                _log("change_password", "refused", kind, identity.id, reason="the try could not be counted")
                return {"ok": False, "error": NOT_NOW}
        if row is None or not _matches(old or "", row["password_hash"] or _dummy_hash()):
            _log("change_password", "refused", kind, identity.id, reason="the old password is not right"
                 + (": locked for 5 minutes" if started else ""))
            return {"ok": False, "error": locked_text(int(LOCK.total_seconds())) if started else "The old password is not right."}
        with contextlib.suppress(PermissionError):   # the count stays, the right password goes on
            _clear_attempts(kind, who)
        problem = password_problem(new, same_as=(identity.name, row.get("email"), row.get("login_name"), old))
        if problem:
            return {"ok": False, "error": problem}
        row["password_hash"], row["must_change"] = hash_password(new), "no"
        if kind == "architect":
            row["updated_at"] = _stamp(now)
        _write(file_name, rows, columns)
    _log("change_password", "done", kind, identity.id, identity.name)
    return {"ok": True, "mark": mark_of(identity, row["password_hash"])}


def admin_create_architect_login(architect_id: str, login_name: str, first_password: str,
                                 now: datetime | None = None) -> dict:
    """
    The admin makes (or resets) the login of an existing architect. The first password is typed by the admin in a masked
    field and never shown again; the architect must change it at the first login. A new architect profile is Phase 13.
    """
    now = now or datetime.now()
    login_name = (login_name or "").strip().lower()
    kept = login_name == (architect_by_id(architect_id) or {}).get("login_name", "").lower()   # an architect who signed up has an email here
    if not (kept and login_name) and not re.fullmatch(r"[a-z][a-z0-9._-]{2,39}", login_name):
        return {"ok": False, "error": "The login name must be 3 to 40 letters, digits, dots, dashes or underscores."}
    problem = password_problem(first_password, same_as=(login_name,))
    if problem:
        return {"ok": False, "error": problem}
    known = {r["architect_id"]: r["architect"] for r in roster()}
    if architect_id not in known:
        return {"ok": False, "error": "There is no architect with this ID on Build Smart."}
    with _lock():
        rows = _read(ARCHITECTS)
        if any(r["login_name"].lower() == login_name and r["architect_id"] != architect_id for r in rows):
            return {"ok": False, "error": "This login name is already used."}
        row = next((r for r in rows if r["architect_id"] == architect_id), None)
        if row is None:
            row = {"architect_id": architect_id, "architect": known[architect_id]}
            rows.append(row)
        row.update(login_name=login_name, password_hash=hash_password(first_password), must_change="yes",
                   updated_at=_stamp(now))
        _write(ARCHITECTS, rows, ARCHITECT_COLUMNS)
    _clear_attempts("architect", login_name)
    _log("admin_set_login", "done", "admin", "admin", "Admin", reason=f"architect {architect_id}")
    import updates   # phase 13c: the architect is told (no password in the line)
    updates.emit("admin_login_set", {"architect": known[architect_id], "architect_id": architect_id})
    return {"ok": True}


def admin_reset_homeowner(homeowner_id: str, temporary_password: str) -> dict:
    """The admin gives a homeowner a temporary password (typed in a masked field); the homeowner must change it."""
    problem = password_problem(temporary_password)
    if problem:
        return {"ok": False, "error": problem}
    with _lock():
        rows = _read(HOMEOWNERS)
        row = next((r for r in rows if r["homeowner_id"] == homeowner_id), None)
        if row is None:
            return {"ok": False, "error": "There is no homeowner with this ID."}
        row["password_hash"], row["must_change"] = hash_password(temporary_password), "yes"
        _write(HOMEOWNERS, rows, HOMEOWNER_COLUMNS)
        email, name = row["email"], row["name"]
    _clear_attempts("homeowner", email)
    _log("admin_reset_password", "done", "admin", "admin", "Admin", reason=f"homeowner {homeowner_id}")
    import updates   # phase 13c: the homeowner is told (no password in the line)
    updates.emit("admin_homeowner_reset", {"homeowner_name": name, "homeowner_id": homeowner_id})
    return {"ok": True}


def homeowner_list() -> list[dict]:
    """For the admin: id, name, email, city, created (no hash)."""
    return [{k: r[k] for k in ("homeowner_id", "name", "email", "city", "must_change", "created_at")}
            for r in _read(HOMEOWNERS)]


# ---------- the demo accounts ----------
def restore_demo_accounts(demo_dir) -> int:
    """
    First start and demo reset: the demo accounts (and their hashes, made by make_demo_logins.py) are put back from
    demo_data/, so the private demo list stays valid after every reset. Accounts people made themselves stay. The
    lockout counters are cleared. Returns how many demo accounts were written.
    """
    demo_dir = Path(demo_dir)
    count = 0
    demo_architects = set()
    if (demo_dir / "architects.csv").exists():
        with open(demo_dir / "architects.csv", newline="", encoding="utf-8-sig") as f:
            demo_architects = {r["architect_id"] for r in csv.DictReader(f) if r.get("architect_id")}
    with _lock():
        for name, columns, key in ((HOMEOWNERS, HOMEOWNER_COLUMNS, "homeowner_id"),
                                   (ARCHITECTS, ARCHITECT_COLUMNS, "architect_id")):
            source = demo_dir / name
            if not source.exists():
                continue
            with open(source, newline="", encoding="utf-8-sig") as f:
                demo = [{k: (v or "") for k, v in r.items() if k} for r in csv.DictReader(f)]
            mine = {r[key]: r for r in _read(name)}
            if name == ARCHITECTS and demo_architects:   # phase 13c: the login of an architect the admin added goes with the architect
                mine = {i: r for i, r in mine.items() if i in demo_architects}
            for row in demo:
                mine[row[key]] = row
                count += 1
            _write(name, list(mine.values()), columns)
        clear_all_attempts()
    return count
