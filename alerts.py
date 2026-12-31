# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Phase 13b: alerts. A list of things to look at, worked out from the records every time it is asked for and never stored. An
alert only informs: it adds no rule, blocks nothing and changes nothing (the tests ask twice and compare every file).

  homeowner(identity)  upcoming meetings and site visits (the next 3 days), an agreement waiting for the homeowner's own
                       decision, and a request an architect has not answered for too long. Texts in English, Roman Urdu and
                       Urdu script (text(alert, language)); in Urdu script a name, a date, an ID and a time keep their order.
  architect(identity)  what waits for this architect (the architect side's own rules, oldest first), and their meetings and
                       site visits in the next 3 days. English, like the architect's notices today.
  admin(now)           the Overview's old lines (activity.needs_attention) and: logins that are locked now, Gemini calls at
                       80% of the daily limit, rising errors, sign-ups at 80% of their cap (a day or an hour), and an
                       architect's new portfolio PDF or changed project list of the last 7 days.

The two tabs show their lines in short groups (GROUPS, class of 24 December 2026): Waiting for you, Waiting for others, Coming
up, with one line under the name that says what the list is.

A file that cannot be read gives a shorter list, never an error: the Data check tab says what is wrong.
"""
from datetime import date, datetime, timedelta

import accounts
import activity
import drawings
import error_path
import friendly_time   # a meeting's day and time in the person's words
import limits
import new_time
import switches
import tools
import updates
import waiting

LANGUAGES = ("english", "roman_urdu", "urdu_script")
SOON_DAYS = 3        # a meeting or a visit in this many days is "soon"
ALERT_AT = 0.8       # Gemini calls and sign-ups are told about at 80% of their limit
PORTFOLIO_DAYS = 7   # an architect's new PDF or changed list is told to the admin this long
RISING_MIN = 3       # errors: at least this many in the last 24 hours ...
RISING_TIMES = 2     # ... and at least this many times the 24 hours before
NOT_RISING = {"bad_link"}   # F18: anybody can open the approval page with a wrong link, so it says nothing about the app
INSIDE_MIN = 3       # so many tries in 24 hours to get the assistant's own instructions are told to the admin (kept_inside.py)
LATE_REQUEST_HOURS = {"consultation_waiting": 72, "hire_waiting": 72, "visit_waiting": 48}   # as the Overview's limits
WEEK = {"english": " Your agreement asks for an answer within {n} days.", "roman_urdu": " Aap ke agreement ke mutabiq jawab {n} din mein dena hai.",
        "urdu_script": " آپ کے معاہدے کے مطابق جواب {n} دن میں دینا ہے۔"}   # added to a drawing that is late
STAYS = {"english": " Until then the old time stays.", "roman_urdu": " Tab tak purana waqt hi hai.",
         "urdu_script": " تب تک پرانا وقت ہی ہے۔"}   # added to a wish for another time (new_time.py), while the old time is ahead

TEXTS = {
    "meeting_soon": {
        "english": "Your consultation with {a} is on {when} ({cid}).",
        "roman_urdu": "{a} ke saath aap ki consultation {when} ko hai ({cid}).",
        "urdu_script": "{a} کے ساتھ آپ کی مشاورت {when} کو ہے ({cid})۔"},
    "visit_soon": {
        "english": "Your site visit with {a} is on {when} ({vid}).",
        "roman_urdu": "{a} ke saath aap ki site visit {when} ko hai ({vid}).",
        "urdu_script": "{a} کے ساتھ آپ کی سائٹ وزٹ {when} کو ہے ({vid})۔"},
    "agreement_waiting": {
        "english": "Agreement {aid} from {a} has been waiting for your decision for {age}. Write accept or reject in the chat.",
        "roman_urdu": "{a} ka agreement {aid} {age} se aap ke faisle ka intezar kar raha hai. Chat mein accept ya reject "
                      "likhein.",
        "urdu_script": "{a} کا معاہدہ {aid} {age} سے آپ کے فیصلے کا منتظر ہے۔ چیٹ میں قبول یا مسترد لکھیں۔"},
    "agreement_new": {   # in its first minute: no "waiting for 0 hours"
        "english": "Agreement {aid} from {a} arrived just now. Write accept or reject in the chat.",
        "roman_urdu": "{a} ka agreement {aid} abhi abhi aaya hai. Chat mein accept ya reject likhein.",
        "urdu_script": "{a} کا معاہدہ {aid} ابھی ابھی آیا ہے۔ چیٹ میں قبول یا مسترد لکھیں۔"},
    "consultation_waiting": {
        "english": "{a} has not answered your consultation request {cid} for {age}.",
        "roman_urdu": "{a} ne aap ki consultation request {cid} ka {age} se jawab nahi diya.",
        "urdu_script": "{a} نے آپ کی مشاورت کی درخواست {cid} کا {age} سے جواب نہیں دیا۔"},
    "hire_waiting": {
        "english": "{a} has not answered your hire request {rid} for {age}.",
        "roman_urdu": "{a} ne aap ki hire request {rid} ka {age} se jawab nahi diya.",
        "urdu_script": "{a} نے آپ کی ہائر کی درخواست {rid} کا {age} سے جواب نہیں دیا۔"},
    "visit_waiting": {
        "english": "{a} has not answered your site visit request {vid} for {age}.",
        "roman_urdu": "{a} ne aap ki site visit request {vid} ka {age} se jawab nahi diya.",
        "urdu_script": "{a} نے آپ کی سائٹ وزٹ کی درخواست {vid} کا {age} سے جواب نہیں دیا۔"},
    "time_waiting": {   # 27 December 2026 (visit_time.py)
        "english": "{a} suggests {when} for your site visit ({vid}). It has been waiting for your answer for {age}. Accept it in the chat, or give "
                   "another date.",
        "roman_urdu": "{a} ne aap ki site visit ({vid}) ke liye {when} ka waqt diya hai, {age} se aap ke jawab ka intezar hai. Chat mein qabool "
                      "karein ya koi aur tareekh dein.",
        "urdu_script": "{a} نے آپ کی سائٹ وزٹ ({vid}) کے لیے {when} کا وقت دیا ہے، {age} سے آپ کے جواب کا انتظار ہے۔ چیٹ میں قبول کریں یا کوئی اور "
                       "تاریخ دیں۔"},
    "time_new": {
        "english": "{a} suggests {when} for your site visit ({vid}). Accept it in the chat, or give another date.",
        "roman_urdu": "{a} ne aap ki site visit ({vid}) ke liye {when} ka waqt diya hai. Chat mein qabool karein ya koi aur tareekh dein.",
        "urdu_script": "{a} نے آپ کی سائٹ وزٹ ({vid}) کے لیے {when} کا وقت دیا ہے۔ چیٹ میں قبول کریں یا کوئی اور تاریخ دیں۔"},
    "wish_waiting": {   # 31 December 2026 (new_time.py): {rid} is a consultation or a site visit
        "english": "You asked {a} for another time for {rid}: {when}. It has been waiting for their answer for {age}.{stays}",
        "roman_urdu": "Aap ne {a} se {rid} ke liye doosra waqt maanga hai: {when}. {age} se un ke jawab ka intezar hai.{stays}",
        "urdu_script": "آپ نے {a} سے {rid} کے لیے دوسرا وقت مانگا ہے: {when}۔ {age} سے ان کے جواب کا انتظار ہے۔{stays}"},
    "wish_new": {
        "english": "You asked {a} for another time for {rid}: {when}. It waits for their answer.{stays}",
        "roman_urdu": "Aap ne {a} se {rid} ke liye doosra waqt maanga hai: {when}. Un ke jawab ka intezar hai.{stays}",
        "urdu_script": "آپ نے {a} سے {rid} کے لیے دوسرا وقت مانگا ہے: {when}۔ ان کے جواب کا انتظار ہے۔{stays}"},
    "drawing_waiting": {   # 27 December 2026 (drawings.py)
        "english": "The drawing {title} from {a}, version {v}, has been waiting for your answer for {age}. Look at it on your Drawings page, "
                   "then approve it or ask for changes.{week}",
        "roman_urdu": "{a} ki drawing {title}, version {v}, {age} se aap ke jawab ka intezar kar rahi hai. Isay apne Drawings page par dekhein, "
                      "phir approve karein ya tabdeeli maangein.{week}",
        "urdu_script": "{a} کی ڈرائنگ {title}، ورژن {v}، {age} سے آپ کے جواب کی منتظر ہے۔ اسے اپنے ڈرائنگز والے صفحے پر دیکھیں، پھر منظور کریں یا "
                       "تبدیلی مانگیں۔{week}"},
    "drawing_new": {
        "english": "The drawing {title} from {a}, version {v}, arrived just now. Look at it on your Drawings page, then approve it or ask for "
                   "changes.",
        "roman_urdu": "{a} ki drawing {title}, version {v}, abhi abhi aayi hai. Isay apne Drawings page par dekhein, phir approve karein ya "
                      "tabdeeli maangein.",
        "urdu_script": "{a} کی ڈرائنگ {title}، ورژن {v}، ابھی ابھی آئی ہے۔ اسے اپنے ڈرائنگز والے صفحے پر دیکھیں، پھر منظور کریں یا تبدیلی مانگیں۔"},
    "drawing_asked": {
        "english": "{a} has not sent the drawing you asked for yet. You asked {age} ago.",
        "roman_urdu": "{a} ne aap ki maangi hui drawing abhi nahi bheji. Aap ne {age} pehle kaha tha.",
        "urdu_script": "{a} نے آپ کی مانگی ہوئی ڈرائنگ ابھی نہیں بھیجی۔ آپ نے {age} پہلے کہا تھا۔"},
    "drawing_changes": {
        "english": "{a} has not sent the next version of {title} yet. You asked for changes {age} ago.",
        "roman_urdu": "{a} ne {title} ka agla version abhi nahi bheja. Aap ne {age} pehle tabdeeli maangi thi.",
        "urdu_script": "{a} نے {title} کا اگلا ورژن ابھی نہیں بھیجا۔ آپ نے {age} پہلے تبدیلی مانگی تھی۔"},
}
DRAWING_KINDS = {"drawing": "drawing_waiting", "drawing request": "drawing_asked", "drawing changes": "drawing_changes"}   # as waiting.py names them
HEADINGS = {   # the tab beside Updates, and the line when nothing needs attention
    "title": {"english": "Needs attention", "roman_urdu": "Tawajjoh chahiye", "urdu_script": "توجہ درکار"},
    "none": {"english": "Nothing needs your attention now.", "roman_urdu": "Abhi kisi cheez par tawajjoh ki zaroorat nahi.",
             "urdu_script": "ابھی کسی چیز پر توجہ کی ضرورت نہیں۔"},
    "about": {"english": "What waits for an answer, and what is planned for the next 3 days.",
              "roman_urdu": "Kis cheez ke jawab ka intezar hai, aur agle 3 dinon mein kya tay hai.",
              "urdu_script": "کس چیز کے جواب کا انتظار ہے، اور اگلے 3 دنوں میں کیا طے ہے۔"},
    "you": {"english": "Waiting for you", "roman_urdu": "Aap ka intezar hai", "urdu_script": "آپ کا انتظار ہے"},
    "others": {"english": "Waiting for others", "roman_urdu": "Dusron ka intezar hai", "urdu_script": "دوسروں کا انتظار ہے"},
    "soon": {"english": "Coming up", "roman_urdu": "Jald hone wala hai", "urdu_script": "جلد ہونے والا ہے"},
}
GROUPS = {   # the groups of the tab, in this order: the kinds of alert in each (a homeowner's and an architect's)
    "you": ("agreement_waiting", "time_waiting", "drawing_waiting", "waiting"),
    "others": ("consultation_waiting", "hire_waiting", "visit_waiting", "wish_waiting", "drawing_asked", "drawing_changes", "agreement_sent"),
    "soon": ("meeting_soon", "visit_soon"),
}
ISOLATE = ("a", "when", "cid", "vid", "aid", "rid", "age", "title", "v")


def heading(key: str, language: str = "english") -> str:
    return HEADINGS[key][language if language in LANGUAGES else "english"]


def grouped(found: list[dict]) -> list[tuple[str, list[dict]]]:
    """[(the group's heading key, its alerts)] in the order of GROUPS. A group with nothing in it is left out."""
    return [(group, lines) for group, kinds in GROUPS.items() if (lines := [a for a in found if a["kind"] in kinds])]


class _Missing(dict):
    def __missing__(self, key):
        return ""


def text(alert: dict, language: str = "english") -> str:
    """The words of one alert, in a language of the app (made by the code, never by the AI). The architect's and the admin's
    alerts are English only and carry their text."""
    if "text" in alert:
        return alert["text"]
    language = language if language in LANGUAGES else "english"
    values = dict(alert["values"])
    if values.get("day"):
        values["when"] = _when(values["day"], values["time"], language)
    kind = alert["kind"]
    if "age_hours" in values:
        values["age"] = waiting.age_text(values["age_hours"], language, values.get("age_minutes"))
        if kind in ("agreement_waiting", "time_waiting", "drawing_waiting", "wish_waiting") and values.get("age_minutes") == 0:
            kind = kind.replace("_waiting", "_new")
        values["week"] = WEEK[language].format(n=drawings.ANSWER_DAYS) if values.get("late") else ""
        values["stays"] = "" if values.get("old_passed") else STAYS[language]
    if language == "urdu_script":   # an ID, a name, a date and a time keep their order inside right-to-left text
        for key in ISOLATE:
            if values.get(key) not in (None, ""):
                values[key] = f"{updates.FSI}{values[key]}{updates.PDI}"
    return TEXTS[kind][language].format_map(_Missing(values))


def _when(day: str, time_text: str, language: str = "english") -> str:
    """'Sat, 12 Dec at 10:00 AM' from '2026-12-12' and '10:00 AM', in the person's language, on one line."""
    return friendly_time.whole(friendly_time.appointment(day, time_text, language))


def _soon(day: str) -> bool:
    try:
        return tools.today() <= date.fromisoformat(day) <= tools.today() + timedelta(days=SOON_DAYS)
    except (TypeError, ValueError):
        return False


def _minutes(since: str, now: datetime):
    for form, size in (("%Y-%m-%d %H:%M", 16), ("%Y-%m-%d", 10)):
        try:
            return max(int((now - datetime.strptime((since or "")[:size], form)).total_seconds() // 60), 0)
        except ValueError:
            continue
    return None


def _hours(since: str, now: datetime):
    minutes = _minutes(since, now)
    return None if minutes is None else minutes // 60


def _read(file_name: str) -> list[dict]:
    try:
        return tools.read_rows(file_name)
    except OSError:
        return []


# ---------- the homeowner ----------
def homeowner(identity, now: datetime | None = None) -> list[dict]:
    """[{"kind", "values"}] for this homeowner, by ID: what is soon, then what waits for them, then what waits too long."""
    now = now or tools.current_moment()
    mine = lambda row: row.get("homeowner_id") == identity.id   # noqa: E731
    found, confirmations = [], _read("meeting_confirmations.csv")
    for c in _read("consultations.csv"):
        if mine(c) and c.get("status") == "accepted" and _soon(c.get("date")) and not tools.confirmation_of(c, confirmations):
            found.append({"kind": "meeting_soon", "values": {"a": c["architect"], "day": c["date"], "time": c["time"],
                                                             "cid": c["consultation_id"]}, "sort": f"{c['date']} {c['time']}"})
    reported = {r.get("visit_id") for r in _read("site_visit_reports.csv")}
    for v in _read("site_visits.csv"):
        if mine(v) and v.get("status") == "approved" and v.get("visit_id") not in reported and _soon(v.get("date")):
            found.append({"kind": "visit_soon", "values": {"a": v["architect"], "day": v["date"], "time": v["time"],
                                                           "vid": v["visit_id"]}, "sort": f"{v['date']} {v['time']}"})
    found.sort(key=lambda a: a["sort"])
    for a in _read("agreements.csv"):
        if mine(a) and a.get("status") == "sent":
            found.append({"kind": "agreement_waiting", "values": {"a": a["architect"], "aid": a["agreement_id"],
                                                                  "age_hours": _hours(a.get("sent_at"), now) or 0,
                                                                  "age_minutes": _minutes(a.get("sent_at"), now)}})
    for w in _suggested(now):
        if w["homeowner_id"] == identity.id:
            found.append({"kind": "time_waiting", "values": {"a": w["architect"], "vid": w["id"], "day": w["day"], "time": w["time"],
                                                             "age_hours": w["age_hours"] or 0, "age_minutes": w["age_minutes"]}})
    for w in _wishes(identity.id):
        found.append({"kind": "wish_waiting", "values": {"a": w["architect"], "rid": w["item_id"], "day": w["to_date"], "time": w["to_time"],
                                                         "age_hours": _hours(w["asked_at"], now) or 0, "age_minutes": _minutes(w["asked_at"], now),
                                                         **({"old_passed": True} if new_time.late(w) else {})}})
    for kind, file_name, key, id_name, created in (("consultation_waiting", "consultations.csv", "consultation_id", "cid", "created_at"),
                                                   ("hire_waiting", "hire_requests.csv", "request_id", "rid", "created_at"),
                                                   ("visit_waiting", "site_visits.csv", "visit_id", "vid", "created_at")):
        for r in _read(file_name):
            age = _hours(r.get(created), now)
            if mine(r) and r.get("status") == "pending" and age is not None and age >= LATE_REQUEST_HOURS[kind]:
                found.append({"kind": kind, "values": {"a": r["architect"], id_name: r[key], "age_hours": age}})
    for w in _drawings(now):
        if w["homeowner_id"] == identity.id and (w["kind"] == "drawing" or w["late"]):
            row = drawings.by_id(w["id"], identity) or {}
            found.append({"kind": DRAWING_KINDS[w["kind"]], "values": {"a": w["architect"], "title": w.get("title", ""), "v": row.get("version", ""),
                                                                       "age_hours": w["age_hours"] or 0, "age_minutes": w["age_minutes"],
                                                                       "late": w["late"]}})
    for a in found:
        a.pop("sort", None)
    return found


def _drawings(now: datetime) -> list[dict]:
    try:
        return waiting.drawing_items(now)
    except (OSError, KeyError, ValueError):
        return []


def _wishes(homeowner_id: str) -> list[dict]:
    """The other times this homeowner asked for, each waiting for its architect (new_time.py)."""
    try:
        return [w for w in new_time.open_changes(homeowner_id=homeowner_id) if not tools.account_closed("architect", w["architect_id"], w["architect"])]
    except (OSError, KeyError, ValueError):
        return []


def _suggested(now: datetime) -> list[dict]:
    """The suggested times that wait for a homeowner, each with its day and time."""
    visits = _read("site_visits.csv")
    when = {v.get("visit_id"): v for v in visits}
    try:
        return [{**w, "day": when[w["id"]]["date"], "time": when[w["id"]]["time"]} for w in waiting.suggested_items(now, visits)]
    except (KeyError, ValueError):
        return []


# ---------- the architect ----------
def architect(identity, now: datetime | None = None) -> list[dict]:
    """[{"kind", "text"}] for this architect: what waits for them (oldest first), their agreements that wait for a homeowner,
    then their meetings and visits soon."""
    now = now or tools.current_moment()
    found = []
    try:
        items = waiting.architect_items(identity.id, identity.name, now)
    except (OSError, KeyError, ValueError):
        items = []
    for w in items:
        late = " It has waited longer than the team's limit." if w["late"] else ""
        age = (waiting.age_text(w["age_hours"], minutes=w["age_minutes"]) if w["age_hours"] is not None
               else "an unknown time")
        waited = "arrived just now" if w["age_minutes"] == 0 else f"has waited {age}"
        if w["kind"] == "new time":   # 31 December 2026: which time they ask for says more than the kind
            found.append({"kind": "waiting", "text": f"{w['homeowner']} asks for another time for {w['id']}: {_when(w['to_date'], w['to_time'])}. It {waited}." + late})
            continue
        found.append({"kind": "waiting", "text": f"{w['kind'].capitalize()} {w['id']} from {w['homeowner']} {waited}." + late})
    for a in _read("agreements.csv"):
        if a.get("architect_id") == identity.id and a.get("status") == "sent":
            minutes = _minutes(a.get("sent_at"), now)
            sent = "" if minutes is None else ", sent just now" if minutes == 0 else (
                f", sent {waiting.age_text(minutes // 60, minutes=minutes)} ago")
            found.append({"kind": "agreement_sent", "text": (
                f"Agreement {a['agreement_id']} waits for the decision of {a['homeowner_name']}{sent}.")})
    for w in _drawings(now):
        if w["architect_id"] == identity.id and w["kind"] == "drawing" and w["age_hours"] is not None:
            sent = "just now" if w["age_minutes"] == 0 else f"{waiting.age_text(w['age_hours'], minutes=w['age_minutes'])} ago"
            found.append({"kind": "agreement_sent", "text": f"Drawing {w['id']}, {w['title']}, waits for the answer of {w['homeowner']}, sent {sent}."})
    for w in _suggested(now):
        if w["architect_id"] == identity.id:
            sent = "" if w["age_minutes"] is None else ", sent just now" if w["age_minutes"] == 0 else (
                f", sent {waiting.age_text(w['age_hours'], minutes=w['age_minutes'])} ago")
            found.append({"kind": "agreement_sent", "text": (
                f"The time you suggested for site visit {w['id']}, {_when(w['day'], w['time'])}, waits for the answer of {w['homeowner']}{sent}.")})
    confirmations = _read("meeting_confirmations.csv")
    upcoming = []
    for c in _read("consultations.csv"):
        if (c.get("architect_id") == identity.id and c.get("status") == "accepted" and _soon(c.get("date"))
                and not tools.confirmation_of(c, confirmations)):
            upcoming.append((f"{c['date']} {c['time']}", {"kind": "meeting_soon", "text": (
                f"Meeting {c['consultation_id']} with {c['homeowner_name']} is on {_when(c['date'], c['time'])}.")}))
    reported = {r.get("visit_id") for r in _read("site_visit_reports.csv")}
    for v in _read("site_visits.csv"):
        if (v.get("architect_id") == identity.id and v.get("status") == "approved" and v.get("visit_id") not in reported
                and _soon(v.get("date"))):
            upcoming.append((f"{v['date']} {v['time']}", {"kind": "visit_soon", "text": (
                f"Site visit {v['visit_id']} for {v['homeowner_name']} is on {_when(v['date'], v['time'])}.")}))
    return found + [alert for _, alert in sorted(upcoming, key=lambda pair: pair[0])]


# ---------- the admin ----------
def _of_the_app(rows: list[dict]) -> list[dict]:
    return [r for r in rows if r.get("type") not in NOT_RISING]


def rising_errors(rows: list[dict], now: datetime) -> bool:
    """Errors rise when the last 24 hours hold at least 3 and at least twice the 24 hours before. Wrong links do not count."""
    def count(start, end):
        total = 0
        for r in _of_the_app(rows):
            try:
                moment = datetime.strptime(r.get("time", ""), "%Y-%m-%d %H:%M")
            except ValueError:
                continue
            total += start < moment <= end
        return total
    last = count(now - timedelta(hours=24), now)
    before = count(now - timedelta(hours=48), now - timedelta(hours=24))
    return last >= RISING_MIN and last >= RISING_TIMES * before


def _locked_line(now: datetime) -> list[str]:
    locked = accounts.locked_logins(now)
    total = len(locked["names"]) + locked["other"]
    if not total:
        return []
    line = f"{total} login{'' if total == 1 else 's'} locked now after five wrong passwords"
    if locked["names"]:
        line += ": " + ", ".join(locked["names"])
    if locked["other"]:
        line += f" ({locked['other']} on a name that is no account)"
    return [line + "."]


def _gemini_line() -> list[str]:
    used = limits.today()
    cap = used["limits"][limits.GEMINI_CALLS_PER_DAY]
    if cap and used["calls"] >= ALERT_AT * cap:
        return [f"Gemini calls today: {used['calls']:,} of {cap:,} used, which is {int(ALERT_AT * 100)}% or more of the "
                "daily limit. When it is used up, messages wait until the reset (see Usage)."]
    return []


def _errors_line(now: datetime) -> list[str]:
    rows = _of_the_app(error_path.rows())
    if not rising_errors(rows, now):
        return []
    recent = [r for r in rows if r.get("time", "") >= (now - timedelta(hours=24)).strftime("%Y-%m-%d %H:%M")]
    kinds = {}
    for r in recent:
        kinds[r.get("type", "")] = kinds.get(r.get("type", ""), 0) + 1
    main = max(kinds, key=kinds.get)
    return [f"{len(recent)} errors in the last 24 hours, more than twice as many as in the 24 hours before; the most "
            f"common is {main} (see the Errors tab)."]


def _signup_lines(now: datetime) -> list[str]:
    used = accounts.signup_usage(now)
    lines = []
    for label, count, cap in (("a day", used["day"], used["day_cap"]), ("an hour", used["hour"], used["hour_cap"])):
        if cap and count >= ALERT_AT * cap:
            lines.append(f"Sign-ups: {count} of {cap} in the last {'24 hours' if label == 'a day' else 'hour'} "
                         + ("(the cap is reached: nobody can sign up until it frees)." if count >= cap
                            else f"({int(ALERT_AT * 100)}% or more of the cap of {cap} {label})."))
    return lines


def _portfolio_lines() -> list[str]:
    """25 December 2026: an architect's new PDF or changed project list, for 7 days (from the record, by the app's date)."""
    import portfolio_store
    words = {"upload": "uploaded a new portfolio PDF", "put back": "put the previous portfolio PDF back",
             "projects": "changed the project list"}
    return [f"{c['architect']} {words[c['what']]} ({friendly_time.moment(c['when'])}). See People, Portfolios."
            for c in portfolio_store.recent_changes(PORTFOLIO_DAYS) if c["what"] in words]


def _signup_waiting_line() -> list[str]:
    """27 December 2026: architects who signed up wait for the team's answer."""
    import architect_signup
    found = architect_signup.waiting()
    if not found:
        return []
    names = ", ".join(r["name"] for r in found[:3]) + (f" and {len(found) - 3} more" if len(found) > 3 else "")
    return [f"{len(found)} new architect{' waits' if len(found) == 1 else 's wait'} for your answer: {names}. See People, New architects."]


def _reports_line() -> list[str]:
    """27 December 2026: reported problems that wait for the team's answer."""
    import conduct
    count = len(conduct.waiting())
    return [f"{count} reported problem{' waits' if count == 1 else 's wait'} for your answer. See Today, Reports."] if count else []


def _paused_line() -> list[str]:
    if not switches.assistant_paused():
        return []
    since = friendly_time.moment(switches.read().get("assistant_changed_at")) or "an unknown time"
    return [f"The assistant is paused since {since}: nobody gets an answer, on the page or in Slack. See Today, Usage."]


def _inside_line(now: datetime) -> list[str]:
    """31 December 2026: somebody tries again and again to get the assistant's own instructions. One question out of interest is no alert."""
    since = (now - timedelta(hours=24)).strftime("%Y-%m-%d %H:%M")
    names = [r["name"] or "somebody" for r in activity.rows() if r["action"] == "kept_inside" and r["time"] >= since]
    often = {name: names.count(name) for name in names if names.count(name) >= INSIDE_MIN}
    return [f"{name} asked for the assistant's own instructions {count} times in the last 24 hours. Nothing was given away. "
            "See Activity; People can warn or block an account." for name, count in often.items()]


# UI task: the lines nobody may miss, which the Overview puts first and in bold: a problem in the data files
# (activity.needs_attention) and the Gemini limit.
SERIOUS = (" in the CSV files ha", "Gemini calls today:", "The assistant is paused")


def serious(line: str) -> bool:
    return any(part in line for part in SERIOUS)


def admin(now: datetime | None = None) -> list[str]:
    """The lines of the admin Overview's Needs attention: the old ones first, then the phase 13b ones."""
    now = now or datetime.now()
    lines = list(activity.needs_attention(now))
    for part in (lambda: _locked_line(now), _gemini_line, lambda: _errors_line(now), lambda: _signup_lines(now), _portfolio_lines,
                 _paused_line, _signup_waiting_line, _reports_line, lambda: _inside_line(now)):
        try:
            lines += part()
        except OSError:
            continue   # one file open in Excel gives a shorter list, never an error
    return lines
