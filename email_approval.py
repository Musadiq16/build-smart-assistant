# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Build Smart AI Assistant, version 7: a site visit request reaches the architect in two places.

When a homeowner's site visit request is saved, the architect sees it
on the architect side of the app, as before, and also gets an email with the details and two
buttons: Approve and Reject. Whichever the architect uses first decides, and the other place then
says it is already decided. Both run the same rules (architect.answer_visit), and every decision
is written to data/decisions.csv with where it was made (screen or email).

The two buttons are links to the app's approval page. They are:
  - signed with a secret key (HMAC-SHA256), so nobody can make or change a link by hand;
  - for one request and one architect, and for that request as it was sent (a request that
    changed, or a reset demo, makes the link stop working);
  - good for one decision: a decided request cannot be decided again;
  - ended after 48 hours;
  - never deciding by themselves: the page shows the request and asks the architect to confirm,
    because some email programs open links on their own to check them.

Without email settings in .env nothing is sent: each email is kept in the outbox folder and shown
on the architect side with the same buttons, so the demo works without an email account. If
sending fails, the error path records it (notify_failed), the request stays saved, and the
architect can still answer on the screen.

Settings in .env (all optional):
  EMAIL_ADDRESS        the account that sends the emails (for example a demo Gmail account)
  EMAIL_APP_PASSWORD   its app password (never the normal password, never in code)
  ARCHITECT_INBOX      where the architects' demo emails go; by default EMAIL_ADDRESS itself.
                       Each architect gets their own address in it: name+mujtaba-saeed@gmail.com
  APP_URL              the app's address for the buttons; by default http://127.0.0.1:8501
  APPROVAL_SECRET      the signing key; if it is missing, one is made once in .approval_secret
"""
import base64
import csv
import hashlib
import hmac
import html
import json
import os
import re
import secrets as random_secrets
import smtplib
import ssl
from datetime import datetime, timedelta
from email.message import EmailMessage
from email.utils import formatdate
from pathlib import Path

import accounts
import activity
import architect
import error_path
import friendly_time
import learning
import safe_files
import tools
import visit_time

REPLY_HOURS = 48     # how long the email links work
EMAIL_TOOLS = {"site_visit_request", "site_visit_another_time"}   # a new date is a new email: the links of the old one end
EMAIL_FIELDS = ["email_id", "created_at", "visit_id", "architect", "to", "subject", "status",
                "approve_url", "reject_url", "eml_file", "problem"]
SECRET_FILE = tools.PROJECT_DIR / ".approval_secret"
_session_secret = None   # used only if the secret file cannot be written (a read-only server)
_last_read = {}          # the secret last read from each secret file, for a moment when it cannot be read

# What the agent may tell the homeowner, by how the email went.
TOLD = {
    "sent": "The architect sees the request in the app and also got an email with Approve and "
            "Reject buttons.",
    "outbox": "The architect sees the request in the app. The email to the architect is kept in the "
              "app's outbox, because no email account is set up yet.",
    "failed": "The architect sees the request in the app. The email to the architect could not be "
              "sent, and the team has been told.",
}


# ---------- settings ----------
def settings() -> dict:
    """The email settings, read again every time (so a test or a new .env line counts at once)."""
    address = os.environ.get("EMAIL_ADDRESS", "").strip()
    password = os.environ.get("EMAIL_APP_PASSWORD", "").strip()
    try:
        port = int(os.environ.get("SMTP_PORT") or 587)
    except ValueError:
        port = 587
    forced_outbox = os.environ.get("BUILD_SMART_EMAIL", "").strip().lower() == "outbox"
    return {"address": address, "password": password,
            "inbox": os.environ.get("ARCHITECT_INBOX", "").strip() or address,
            "host": os.environ.get("SMTP_HOST", "").strip() or "smtp.gmail.com", "port": port,
            "app_url": (os.environ.get("APP_URL", "").strip() or "http://127.0.0.1:8501").rstrip("/"),
            "mode": "send" if address and password and not forced_outbox else "outbox"}


def architect_address(name: str, inbox: str) -> str:
    """The architect's demo address inside one inbox: you+mujtaba-saeed@gmail.com. No real addresses."""
    if "@" not in (inbox or ""):
        return ""
    local, domain = inbox.split("@", 1)
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "architect"
    return f"{local.split('+')[0]}+{slug}@{domain}"


def _saved_secret() -> bytes:
    """The secret in .approval_secret, or b'' when there is none yet."""
    if not SECRET_FILE.exists():
        return b""
    return SECRET_FILE.read_text(encoding="utf-8").strip().encode()


def secret() -> bytes:
    """
    The signing key: APPROVAL_SECRET, else the one in .approval_secret (made once). Phase 5: the
    activity log's key is made from it too, so it is made only once, inside the project folder's lock
    (two first starts at the same moment get the same secret), written safely (a temporary file, then
    one replace), and always read back from disk, so a changed file counts at once. What was read last is
    remembered only for a moment when the file cannot be read (another program holds it): another secret then would
    reach a server that starts just now, and it keeps it for its whole life. The secret is never logged.
    """
    global _session_secret
    value = os.environ.get("APPROVAL_SECRET", "").strip()
    if value:
        return value.encode()
    try:
        saved = _saved_secret()
        if not saved:
            with safe_files.locked(SECRET_FILE.parent):
                if not _saved_secret():   # another thread or program may have made it while this one waited
                    safe_files.write_text(SECRET_FILE, random_secrets.token_hex(32))
                saved = _saved_secret()   # always the value on disk
        if saved:
            _last_read[SECRET_FILE] = saved
            return saved
    except OSError:
        if SECRET_FILE in _last_read:
            return _last_read[SECRET_FILE]
    # A read-only folder (some servers): one secret for this run only. Put APPROVAL_SECRET in the secrets.
    _session_secret = _session_secret or random_secrets.token_hex(32)
    return _session_secret.encode()


# ---------- the signed links ----------
def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def deadline(visit: dict) -> datetime:
    """48 hours after the request was made."""
    try:
        made = datetime.strptime(visit["created_at"][:16], "%Y-%m-%d %H:%M")
    except (KeyError, ValueError):
        made = tools.current_moment()
    return made + timedelta(hours=REPLY_HOURS)


def fingerprint(visit: dict) -> str:
    """The request as it was sent: if any of this changes, its old links stop working."""
    raw = "|".join(visit.get(k, "") for k in ("visit_id", "architect", "created_at", "date", "time",
                                              "duration_hours", "purpose"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:20]


def make_token(visit: dict, decision: str) -> str:
    payload = json.dumps({"v": visit["visit_id"], "a": visit["architect"], "d": decision,
                          "until": deadline(visit).strftime("%Y-%m-%d %H:%M"), "f": fingerprint(visit)},
                         separators=(",", ":"), ensure_ascii=False)
    body = _b64(payload.encode("utf-8"))
    signature = _b64(hmac.new(secret(), body.encode(), hashlib.sha256).digest())
    return f"{body}.{signature}"


def read_token(token: str):
    """(the link's content, "") or (None, why it is not valid). Checks only the signature."""
    try:
        body, signature = (token or "").strip().split(".")
        expected = _b64(hmac.new(secret(), body.encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(signature, expected):
            return None, "its signature does not match"
        data = json.loads(_unb64(body).decode("utf-8"))
        if data.get("d") not in ("approve", "reject") or not data.get("v"):
            return None, "it does not say which request or which decision"
        return data, ""
    except (ValueError, UnicodeDecodeError, json.JSONDecodeError):
        return None, "it is not a Build Smart approval link"


def links(visit: dict, app_url: str) -> dict:
    return {d: f"{app_url}/?approval={make_token(visit, d)}" for d in ("approve", "reject")}


# ---------- what a link opens ----------
NOT_VALID = ("This link is not valid ({why}). Use the buttons in the email, or answer on the "
             "architect side of the app.")


BAD_LINKS_PER_HOUR = 20


@learning.locked
def _note_bad_link(what: str) -> bool:
    """
    A refused link in the error path; True when it was written. F18 (25 December 2026): anybody can open this page with any link,
    so at most 20 of them are written in an hour, for everyone together, and none of them is an alert (alerts.rising_errors).
    """
    since = (datetime.now() - timedelta(hours=1)).strftime("%Y-%m-%d %H:%M")
    recent = sum(r.get("type") == "bad_link" and r.get("time", "") > since for r in error_path.rows())
    return recent < BAD_LINKS_PER_HOUR and bool(
        error_path.record("bad_link", what, "Nothing was changed; the page said why.", saved=False))


def check_link(token: str, record: bool = True) -> dict:
    """
    What the approval page shows for a link: the request and the decision, or why not.
    {"ok": True, "visit", "decision", "until", "decided"} or {"ok": False, "error", "noted"}.
    record: False when this browser session already has its one row (F18). noted: this call wrote a row in the error path.
    """
    def refused(what: str, text: str) -> dict:
        return dict(tools.error(text), noted=record and _note_bad_link(what))

    data, why = read_token(token)
    if not data:
        return refused(f"An approval link was refused: {why}.", NOT_VALID.format(why=why))
    # AG-F9: a link that has ended shows nothing about the visit, decided or not, so the 48 hours come first.
    if tools.current_moment() > datetime.strptime(data["until"], "%Y-%m-%d %H:%M"):
        return refused(f"The link for {data['v']} had ended ({data['until']}).",
                       f"This link has ended: it worked for {REPLY_HOURS} hours, until {data['until']}. "
                       "If the request is still open, you can answer it on the architect side of the app.")
    visit = next((v for v in tools.read_rows("site_visits.csv") if v["visit_id"] == data["v"]), None)
    if visit and fingerprint(visit) != data.get("f") and visit_time.changes(visit["visit_id"]):   # 27 December 2026: nothing is wrong here
        return dict(tools.error(f"The time of request {data['v']} was changed after this email, so its buttons do not work any more. The newest "
                                "email has the new time, and the architect side of the app always shows it."), noted=False)
    if not visit or fingerprint(visit) != data.get("f") or not tools.same(visit["architect"], data.get("a", "")):
        return refused(f"The link for {data['v']} points to a request that is no longer in the records as it was sent.",
                       f"Request {data['v']} is no longer in the records as it was sent (the demo data may "
                       "have been reset). Answer on the architect side of the app.")
    if accounts.blocked(accounts.Identity("architect", visit.get("architect_id", ""), visit["architect"])):
        return refused(f"The link for {data['v']} is of a blocked account.", accounts.CLOSED + " This link cannot be used now.")
    decided = visit["status"] != "pending"
    return {"ok": True, "visit": visit, "decision": data["d"], "until": data["until"], "decided": decided}


def decide(token: str, reason: str = "") -> dict:
    """The architect confirmed on the approval page: the same rules as the screen, marked as email."""
    # Review fix B1: the link check and the answer in one lock. Phase 4: recorded as "email link".
    with tools.data_lock(), activity.place("email link"):
        found = check_link(token)
        if not found["ok"]:
            data, _ = read_token(token)
            activity.record("answer_visit", "refused", role="architect", name=(data or {}).get("a", ""),
                            record_id=(data or {}).get("v", ""), reason=found["error"])
            return found
        visit = found["visit"]
        if found["decided"]:
            state = visit["status"]
            refused = tools.error(f"Visit request {visit['visit_id']} is already {state}. Nothing was changed.")
            activity.record("answer_visit", "refused", role="architect", name=visit["architect"],
                            record_id=visit["visit_id"], reason=refused["error"])
            return refused
        # Phase 9b: the signed link is the proof for this one visit (no login, as before). The answer runs as the
        # visit's own architect, by ID, so the same ownership rule as the screen applies.
        who = accounts.Identity("architect", visit.get("architect_id", ""), visit["architect"])
        with accounts.acting(who):
            return architect.answer_visit(visit["architect"], visit["visit_id"], found["decision"],
                                          reason if found["decision"] == "reject" else "", via="email")


# ---------- the email ----------
def compose(visit: dict, project: dict, urls: dict) -> tuple[str, str, str]:
    """(subject, plain text, HTML) of the email to the architect."""
    until = deadline(visit).strftime("%Y-%m-%d %H:%M")
    title = project.get("title") or "the project"
    subject = (f"[Build Smart demo] Site visit request {visit['visit_id']} from {visit['homeowner_name']}: "
               "please approve or reject")
    app, change = urls["approve"].split("/?")[0], visit_time.last_change(visit)   # 27 December 2026: a new date for the same visit
    asks = (f"asks for another date for this site visit, instead of {change['from_date']} at {change['from_time']}." if change.get("to_date")
            else "has asked for a site visit.")
    rows = [("Request", visit["visit_id"]), ("Project", f"{visit['project_id']}, {title}"),
            ("Date", f"{visit['date']} at {visit['time']}"), ("Duration", friendly_time.hours(visit["duration_hours"])),
            ("Purpose", visit["purpose"]), ("Notes", visit.get("notes") or "none")]
    text = "\n".join([
        "DEMO ONLY: a Build Smart capstone demo with made-up data.", "",
        f"Dear {visit['architect']},", "",
        f"{visit['homeowner_name']} {asks}", "",
        *[f"  {label + ':':10} {value}" for label, value in rows],
        "",
        f"Approve: {urls['approve']}",
        f"Reject:  {urls['reject']}", "",
        "Each button opens the Build Smart app and asks you to confirm. The buttons work once, and "
        f"they work for {REPLY_HOURS} hours: they end on {until}.",
        f"You can also answer on the architect side of the app ({app}), and suggest another time there. The first answer",
        "counts.", "",
        "Build Smart"])
    cells = "".join(f'<tr><td style="padding:4px 12px 4px 0;color:#555">{html.escape(label)}</td>'
                    f'<td style="padding:4px 0">{html.escape(value)}</td></tr>' for label, value in rows)
    button = ('<a href="{url}" style="display:inline-block;padding:10px 18px;margin-right:8px;border-radius:6px;'
              'background:{bg};color:#fff;text-decoration:none;font-weight:bold">{label}</a>')
    body = (
        '<div style="font-family:Arial,sans-serif;font-size:15px;line-height:1.5;color:#222">'
        '<p style="color:#a33;font-size:12px">DEMO ONLY: a Build Smart capstone demo with made-up data.</p>'
        f"<p>Dear {html.escape(visit['architect'])},</p>"
        f"<p>{html.escape(visit['homeowner_name'])} {html.escape(asks)}</p>"
        f'<table style="border-collapse:collapse">{cells}</table>'
        + "<p>" + button.format(url=html.escape(urls["approve"]), bg="#2e7d32", label="Approve")
        + button.format(url=html.escape(urls["reject"]), bg="#b23b3b", label="Reject") + "</p>"
        f'<p style="font-size:13px;color:#555">Each button opens the Build Smart app and asks you to confirm. '
        f"The buttons work once, for {REPLY_HOURS} hours: they end on {until}. You can also answer on the architect side "
        f'of the <a href="{html.escape(app)}">app</a>, and suggest another time there. The first answer counts.</p><p>Build Smart</p></div>')
    return subject, text, body


def _read_outbox() -> list[dict]:
    path = tools.outbox_dir() / "emails.csv"
    try:
        with open(path, newline="", encoding="utf-8") as f:
            return list(csv.DictReader(f))
    except (OSError, csv.Error):  # no outbox yet, or a file open in another program
        return []


def _keep(row: dict, message: EmailMessage) -> None:
    """Keep every email in the outbox: the .eml file (opens in any email program) and one row."""
    folder = tools.outbox_dir()
    safe_files.write_bytes(folder / row["eml_file"], bytes(message))
    safe_files.append_csv(folder / "emails.csv", row, EMAIL_FIELDS)


def asks_the_architect(visit_id: str) -> bool:
    """The email's two buttons answer a request that waits. A visit that is approved, or was answered meanwhile, needs none."""
    return any(v["visit_id"] == visit_id and v["status"] == "pending" for v in tools.read_rows("site_visits.csv"))


def send_request_email(visit_id: str) -> dict:
    """
    Email the architect about a new site visit request, with Approve and Reject buttons.
    Sends it if an email account is set up, and keeps a copy in the outbox either way.
    Never stops the chat: a problem goes to the error path and the request stays saved.
    """
    visit = next((v for v in tools.read_rows("site_visits.csv") if v["visit_id"] == visit_id), None)
    if not visit:
        return {"ok": False, "status": "failed", "message": TOLD["failed"]}
    project = next((p for p in tools.read_rows("projects.csv") if p["project_id"] == visit["project_id"]), {})
    s = settings()
    to = architect_address(visit["architect"], s["inbox"])
    urls = links(visit, s["app_url"])
    subject, text, body = compose(visit, project, urls)
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = f"Build Smart demo <{s['address']}>" if s["address"] else "Build Smart demo <no-reply@buildsmart-demo.invalid>"
    message["To"] = to or "architect@buildsmart-demo.invalid"
    message["Date"] = formatdate(localtime=True)
    message.set_content(text)
    message.add_alternative(body, subtype="html")
    status, problem = "outbox", ""
    if s["mode"] == "send" and to:
        try:
            with smtplib.SMTP(s["host"], s["port"], timeout=20) as smtp:
                smtp.starttls(context=ssl.create_default_context())
                smtp.login(s["address"], s["password"])
                smtp.send_message(message)
            status = "sent"
        except (smtplib.SMTPException, OSError) as e:
            status, problem = "failed", str(e)[:200]
            error_path.record("notify_failed", f"Email about {visit_id} to {visit['architect']}: {e}",
                              "The request stays saved and the email is kept in the outbox; the architect "
                              "can answer on the screen.", saved=True, details=error_path.details_of(e))
    try:
        tools.outbox_dir().mkdir(parents=True, exist_ok=True)
        with safe_files.locked(tools.outbox_dir()):   # review fix B1: the new email ID inside the lock
            rows = _read_outbox()
            email_id = tools.next_id(rows, "email_id", "M")
            _keep({"email_id": email_id, "created_at": tools.now_text(), "visit_id": visit_id,
                   "architect": visit["architect"], "to": to, "subject": subject, "status": status,
                   "approve_url": urls["approve"], "reject_url": urls["reject"],
                   "eml_file": f"{email_id}_{visit_id}.eml", "problem": problem}, message)
    except (OSError, csv.Error) as e:
        email_id = ""
        error_path.record("notify_failed", f"The email about {visit_id} could not be kept in the outbox: {e}",
                          "The request stays saved; the architect can answer on the screen.", saved=True)
    return {"ok": status != "failed", "status": status, "email_id": email_id, "to": to,
            "message": TOLD[status]}


def emails_for(architect_name: str) -> list[dict]:
    """The emails to one architect, newest first."""
    return [r for r in reversed(_read_outbox()) if tools.same(r["architect"], architect_name)]


def email_for_visit(visit_id: str) -> dict | None:
    """The newest email about one request."""
    return next((r for r in reversed(_read_outbox()) if r["visit_id"] == visit_id), None)
