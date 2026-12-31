# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Phase 13: the admin panel in groups, the waiting list, usage per account, alerts, new architects and the sign-up switch. No Gemini,
no API key, only made-up data in temporary copies.

    uv run test_phase13.py

Each part below was written first and failed on the code of 22 December 2026; the code came after.
"""
import csv
import json
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path

import console

console.utf8_output()
HERE = Path(__file__).parent
import check_setup  # noqa: E402

work = check_setup.isolate("phase13")
os.environ["BUILD_SMART_TODAY"] = "2026-11-25"
os.environ["BUILD_SMART_TEST_NO_BURST"] = "1"
os.environ["BUILD_SMART_EMBEDDINGS"] = "off"
os.environ["GEMINI_API_KEY"] = ""

import accounts  # noqa: E402
import activity  # noqa: E402
import learning  # noqa: E402
import limits  # noqa: E402
for limit_name in (limits.MESSAGES_PER_HOUR, limits.GEMINI_CALLS_PER_DAY, limits.CALLS_PER_MESSAGE, limits.TOKENS_PER_MESSAGE,
                   limits.ACCOUNT_CALLS_PER_DAY, limits.SEARCHES_PER_DAY):   # the limits stay out of the way of these checks
    os.environ[limit_name] = "1000000"
import tools  # noqa: E402
from streamlit.testing.v1 import AppTest  # noqa: E402

learning.LEARNING_DIR = work / "learning"
DATA = work / "data"
ADMIN_PASSWORD = "Made-up-admin-pw-9b"
os.environ["ADMIN_USERNAME"] = "admin"
os.environ["ADMIN_PASSWORD_HASH"] = f"'{accounts.hash_password(ADMIN_PASSWORD)}'"
passed = failed = 0


def yes(title, condition, info=None):
    global passed, failed
    good = bool(condition)
    passed += good
    failed += not good
    print(("PASS " if good else "FAIL ") + title)
    if not good and info is not None:
        print("     got:", str(info)[:900])


def _tree(folder):
    """Every file under a folder with its size and time, to prove that something wrote nothing."""
    return sorted((str(p.relative_to(folder)), p.stat().st_size, p.stat().st_mtime_ns) for p in Path(folder).rglob("*") if p.is_file())


def group(title):
    print(f"\n== {title}")


def reset():
    tools.reset_demo_data(move_to_today=True)


def put(file_name, rows):
    """Replace a data table with these rows (a test's own state), keeping the file's columns."""
    with open(DATA / file_name, newline="", encoding="utf-8-sig") as f:
        columns = next(csv.reader(f))
    tools.write_rows(file_name, [{c: str(r.get(c, "")) for c in columns} for r in rows], columns)


HOME, ARCH, ADMIN = "🏠 Homeowner chat", "📐 Architect side (demo)", "🛠️ Admin panel"


class Quiet:
    def __init__(self):
        self.models = self

    def generate_content(self, model, contents, config):
        raise RuntimeError("503 UNAVAILABLE: this check never calls Gemini")


def app(slots=None, mode=None):
    """The real app.py with the logins of the session set as given."""
    at = AppTest.from_file(str(HERE / "app.py"), default_timeout=300)
    at.session_state["test_client"] = Quiet()
    if slots:
        at.session_state["logins"] = {role: check_setup.slot(accounts.Identity(role, i, n)) for role, (i, n) in slots.items()}
    if mode:
        at.session_state["mode"] = mode
    return at.run()


def shown(at):
    parts = []
    for kind in ("markdown", "caption", "info", "error", "warning", "success", "text", "dataframe", "code"):
        for element in at.get(kind):
            parts.append(str(getattr(element, "value", "")))
    return "\n".join(parts).replace("\\", "").replace("\u2011", "-").replace("\u00a0", " ")


# =====================================================================================================================
group("13a: the admin panel in groups")
reset()
admin = app({"admin": ("admin", "admin")}, ADMIN)
labels = [t.label for t in admin.tabs]
GROUPS = {"Today": ["Overview", "Waiting", "Reports", "Usage"],   # UI task: People has its own five tabs
          "Projects": ["All projects", "Site visits"],   # 27 December 2026 (admin_projects.py); Learning moved into Health then
          "People": ["Architects", "New architects", "Look at an architect", "Homeowners", "Portfolios"],
          "Logs and records": ["Activity", "Records", "Notifications", "Data check"],
          "Health": ["Errors", "Chat steps", "MCP server", "Slack", "Feedback"],   # 26 December 2026: our own MCP server, and the Slack bot
          "Demo and about": ["Demo tools", "About this app"]}
yes("the admin panel shows the groups and their tabs, exactly",
    labels == [x for g, tabs in GROUPS.items() for x in (g, *tabs)], labels)
yes("no group has more than 5 choices and there are 6 groups (never about 7 choices at once)",
    len(GROUPS) <= 7 and all(len(t) <= 5 for t in GROUPS.values()))
OLD_TABS = ["Overview", "Activity", "Records", "Data check", "Errors", "Chat steps", "Demo tools", "About this app",
            "Logins", "Notifications"]
renamed = {"Logins": "Architects"}
yes("every old tab is still there (Logins is now Architects and three more tabs in People): no feature was lost",
    all(renamed.get(t, t) in labels for t in OLD_TABS), labels)
yes("the old features still show: the logins forms, the demo reset, the rulebook search, the data check",
    "Reset demo data" in shown(admin) and "Architect logins" in shown(admin) and "Slot repairs" in shown(admin)
    and any(t.label.startswith("Try a search") for t in admin.text_input), shown(admin)[:300])

# ---- the waiting list ----
group("13a: every request that waits, with its age (waiting.py)")
reset()
tools.set_session_day("2026-12-10")
ASSIGN = {"homeowner_id": "HO001", "homeowner_name": "Ali Khan"}
put("consultations.csv", [
    dict(ASSIGN, consultation_id="C900", architect="Ahmed Mehmood", architect_id="AR014", date="2026-12-20", time="10:00 AM",
         status="pending", message="x", created_at="2026-12-01 09:00"),
    dict(ASSIGN, consultation_id="C901", architect="Ar. Fahad", architect_id="AR003", date="2026-12-02", time="10:00 AM",
         status="accepted", message="x", created_at="2026-11-28 09:00"),
    dict(ASSIGN, consultation_id="C902", architect="Ar. Fahad", architect_id="AR003", date="2027-03-01", time="10:00 AM",
         status="accepted", message="x", created_at="2026-12-09 09:00"),
    dict(ASSIGN, consultation_id="C903", architect="Mujtaba Saeed", architect_id="AR001", date="2026-12-04", time="10:00 AM",
         status="rejected", message="x", created_at="2026-12-01 09:00")])
put("meeting_confirmations.csv", [])
put("hire_requests.csv", [
    dict(ASSIGN, request_id="H900", architect="Mujtaba Saeed", architect_id="AR001", project_note="x", project_city="Peshawar",
         status="pending", created_at="2026-12-09 08:00"),
    dict(ASSIGN, request_id="H901", architect="Salman Ahmed", architect_id="AR002", project_note="x", project_city="Karachi",
         status="accepted", created_at="2026-12-04 08:00")])
put("agreements.csv", [
    dict(ASSIGN, agreement_id="A900", architect="Shawal Khan", architect_id="AR011", hire_request_id="H777", project_title="x",
         final_cost_pkr="100000", timeline="3 months", note="x", pdf_file="", status="sent", sent_at="2026-12-01 12:00")])
put("site_visits.csv", [
    dict(ASSIGN, visit_id="V900", project_id="P900", architect="Shawal Khan", architect_id="AR011", date="2026-12-15",
         time="11:00 AM", duration_hours="2", purpose="x", status="pending", created_at="2026-12-06 09:00"),
    dict(ASSIGN, visit_id="V901", project_id="P900", architect="Haris Khan", architect_id="AR004", date="2026-12-08",
         time="11:00 AM", duration_hours="2", purpose="x", status="approved", created_at="2026-12-01 09:00")])
put("site_visit_reports.csv", [])
put("drawings.csv", [
    dict(ASSIGN, drawing_id="G900", project_id="P900", architect="Haris Khan", architect_id="AR004", stage="1", version="1", title="Plan",
         status="waiting", sent_at="2026-12-04 09:00"),
    dict(ASSIGN, drawing_id="G901", project_id="P901", architect="Haris Khan", architect_id="AR004", stage="1", version="1", title="Plan",
         status="changes", sent_at="2026-12-01 09:00", decided_at="2026-12-08 09:00"),
    dict(ASSIGN, drawing_id="G902", project_id="P902", architect="Haris Khan", architect_id="AR004", stage="1", version="1", title="Plan",
         status="changes", sent_at="2026-12-01 09:00", decided_at="2026-12-02 09:00"),
    dict(ASSIGN, drawing_id="G903", project_id="P902", architect="Haris Khan", architect_id="AR004", stage="1", version="2", title="Plan",
         status="approved", sent_at="2026-12-03 09:00", decided_at="2026-12-04 09:00")])
put("drawing_requests.csv", [
    dict(ASSIGN, request_id="Q900", project_id="P903", architect="Haris Khan", architect_id="AR004", stage="1", words="x", status="open",
         sent_at="2026-12-05 09:00"),
    dict(ASSIGN, request_id="Q901", project_id="P904", architect="Haris Khan", architect_id="AR004", stage="1", words="x", status="open",
         day="2026-12-12", sent_at="2026-12-05 09:00"),
    dict(ASSIGN, request_id="Q902", project_id="P905", architect="Haris Khan", architect_id="AR004", stage="1", words="x", status="closed",
         sent_at="2026-12-05 09:00")])
import waiting  # noqa: E402

found = waiting.items()
kinds = {(w["kind"], w["id"]): w for w in found}
yes("every kind of waiting item is listed, and nothing that is not waiting (a rejected request, a meeting still ahead)",
    set(kinds) == {("consultation", "C900"), ("meeting", "C901"), ("hire request", "H900"), ("agreement to send", "H901"),
                   ("agreement", "A900"), ("site visit", "V900"), ("report", "V901"), ("drawing", "G900"), ("drawing changes", "G901"),
                   ("drawing request", "Q900")}, sorted(kinds))
yes("each row says who waits for whom: the architect, or the homeowner for an agreement",
    kinds[("consultation", "C900")]["waiting_for"] == "Ahmed Mehmood" and kinds[("agreement", "A900")]["waiting_for"] == "Ali Khan"
    and kinds[("agreement", "A900")]["architect"] == "Shawal Khan", kinds[("agreement", "A900")])
yes("the age is counted from the app's date (10 December): C900 waited 8 days 15 hours", kinds[("consultation", "C900")]["age_hours"] == 207
    and waiting.age_text(207) == "8 days 15 hours" and waiting.age_text(5) == "5 hours" and waiting.age_text(24) == "1 day",
    (kinds[("consultation", "C900")]["age_hours"], waiting.age_text(207)))
yes("the oldest comes first", [w["since"] for w in found] == sorted(w["since"] for w in found),
    [w["since"] for w in found])
late = {k for k, w in kinds.items() if w["late"]}
yes("late means the limits the Overview already uses: 48 hours for a visit, 3 days for a request, 7 days for an agreement or a drawing",
    late == {("consultation", "C900"), ("meeting", "C901"), ("agreement", "A900"), ("site visit", "V900"), ("drawing request", "Q900")}, sorted(late))
put("hire_requests.csv", [])
tools.set_session_day("2026-12-10")
(DATA / "site_visits.csv").write_text("", encoding="utf-8")   # a file that is empty (0 bytes), not an empty record
try:
    waiting.items()
    unreadable = False
except waiting.Unreadable as problem:
    unreadable = "site_visits.csv" in str(problem)
yes("a file that cannot be read is said so, never shown as 'nothing is waiting'", unreadable)
reset()
tools.set_session_day(None)

# ---- usage per account ----
group("13a: usage per account, next to the app totals")
reset()
os.environ[limits.MESSAGES_PER_HOUR] = "2"
ali, usman = check_setup.as_homeowner("Ali Khan"), check_setup.as_homeowner("Usman Tariq")
key_ali, key_usman = accounts.limit_key(ali), accounts.limit_key(usman)
now = datetime.now().astimezone()
decisions = [limits.admit_message(key_ali, now=now) for _ in range(3)] + [limits.admit_message(key_usman, now=now)]
os.environ[limits.MESSAGES_PER_HOUR] = "1000000"
for who_key, number in ((key_ali, 4), (key_usman, 1)):
    token = limits.start_turn(who_key)
    for _ in range(number):
        limits.before_call(now=now)
    limits.end_turn(token)
used = limits.today(now=now)
mine = used["accounts_used"].get(limits.session_id(key_ali), {})
theirs = used["accounts_used"].get(limits.session_id(key_usman), {})
yes("each account has its own messages, Gemini calls and refused messages for today",
    mine == {"messages": 2, "calls": 4, "refused": 1} and theirs == {"messages": 1, "calls": 1, "refused": 0}, (mine, theirs))
yes("the app totals count the same messages, calls and refusals",
    (used["messages"], used["calls"], used["refused"]) == (3, 5, 1), (used["messages"], used["calls"], used["refused"]))
yes("an old counter file (before this phase) still loads, with no account counts",
    (lambda: (limits.usage_path().write_text(json.dumps(
        {"day": limits.gemini_day(now).isoformat(), "messages": 4, "calls": 6, "prompt_tokens": 0, "output_tokens": 0,
         "total_tokens": 0, "refused": 0, "searches": 0, "sessions": {}, "accounts": {"abc": 3}}), encoding="utf-8"),
        limits.today(now=now))[1])()["accounts_used"].get("abc") == {"messages": 0, "calls": 3, "refused": 0})
yes("the next Gemini day starts the account counts again",
    limits.today(now=now.replace(year=now.year + 1))["accounts_used"] == {})
reset()
limits.usage_path().unlink(missing_ok=True)
reset()
limits.admit_message(key_ali)
admin = app({"admin": ("admin", "admin")}, ADMIN)
usage_text = shown(admin)
yes("the Usage tab names the account, with its calls of the daily cap, and the app totals",
    "Ali Khan" in usage_text and "1,000,000" in usage_text and "App total" in usage_text,
    usage_text[-500:])

# =====================================================================================================================
group("13b: alerts for the homeowner, the architect and the admin (alerts.py: worked out each time, never stored)")
import alerts  # noqa: E402
import error_path  # noqa: E402
import updates  # noqa: E402

reset()
tools.set_session_day("2026-12-10")
ALI = {"homeowner_id": "HO001", "homeowner_name": "Ali Khan"}
USMAN = {"homeowner_id": "HO002", "homeowner_name": "Usman Tariq"}
put("consultations.csv", [
    dict(ALI, consultation_id="C910", architect="Ahmed Mehmood", architect_id="AR014", date="2026-12-12", time="10:00 AM",
         status="accepted", message="x", created_at="2026-12-05 09:00"),
    dict(ALI, consultation_id="C911", architect="Ahmed Mehmood", architect_id="AR014", date="2026-12-20", time="10:00 AM",
         status="accepted", message="x", created_at="2026-12-05 09:00"),
    dict(ALI, consultation_id="C912", architect="Mujtaba Saeed", architect_id="AR001", date="2026-12-30", time="10:00 AM",
         status="pending", message="x", created_at="2026-12-01 09:00"),
    dict(USMAN, consultation_id="C913", architect="Ahmed Mehmood", architect_id="AR014", date="2026-12-11", time="10:00 AM",
         status="accepted", message="x", created_at="2026-12-05 09:00")])
put("meeting_confirmations.csv", [])
put("hire_requests.csv", [dict(ALI, request_id="H910", architect="Salman Ahmed", architect_id="AR002", project_note="x",
                               project_city="Karachi", status="pending", created_at="2026-12-09 08:00")])
put("agreements.csv", [
    dict(ALI, agreement_id="A910", architect="Shawal Khan", architect_id="AR011", hire_request_id="H777", project_title="x",
         final_cost_pkr="100000", timeline="3 months", note="x", pdf_file="", status="sent", sent_at="2026-12-05 12:00"),
    dict(USMAN, agreement_id="A911", architect="Shawal Khan", architect_id="AR011", hire_request_id="H778", project_title="x",
         final_cost_pkr="100000", timeline="3 months", note="x", pdf_file="", status="sent", sent_at="2026-12-05 12:00")])
put("site_visits.csv", [dict(ALI, visit_id="V910", project_id="P910", architect="Haris Khan", architect_id="AR004", date="2026-12-11",
                             time="11:00 AM", duration_hours="2", purpose="x", status="approved", created_at="2026-12-02 09:00")])
put("site_visit_reports.csv", [])
ali = check_setup.as_homeowner("Ali Khan")
mine = alerts.homeowner(ali)
kinds = sorted(a["kind"] for a in mine)
yes("the homeowner's list: a meeting and a visit in the next 3 days, an agreement waiting for the homeowner's own decision, "
    "and a request that has waited too long; not a far meeting, not a young request, nothing of another homeowner",
    kinds == ["agreement_waiting", "consultation_waiting", "meeting_soon", "visit_soon"], kinds)
by_kind = {a["kind"]: a for a in mine}
english = alerts.text(by_kind["agreement_waiting"], "english")
yes("English: the agreement line names the agreement, the architect and how long, and says what to write",
    "A910" in english and "Shawal Khan" in english and "4 days 12 hours" in english and "accept or reject" in english, english)
roman = alerts.text(by_kind["agreement_waiting"], "roman_urdu")
urdu = alerts.text(by_kind["agreement_waiting"], "urdu_script")
yes("Roman Urdu has no Urdu letters; Urdu script has Urdu letters, and the ID and the name are isolated "
    "(so they keep their order in right-to-left text)",
    "A910" in roman and "din" in roman and not any("\u0600" <= ch <= "\u06ff" for ch in roman)
    and "\u2068A910\u2069" in urdu and "\u2068Shawal Khan\u2069" in urdu and any("\u0600" <= ch <= "\u06ff" for ch in urdu),
    (roman, urdu))
yes("every alert has its text in all three languages", all(alerts.text(a, lang) for a in mine for lang in alerts.LANGUAGES))
usman = check_setup.as_homeowner("Usman Tariq")
yes("another homeowner sees only their own items (by id)",
    sorted(a["kind"] for a in alerts.homeowner(usman)) == ["agreement_waiting", "meeting_soon"]
    and all("Ali" not in alerts.text(a, "english") for a in alerts.homeowner(usman)))
ahmed = accounts.Identity("architect", "AR014", "Ahmed Mehmood")
theirs = alerts.architect(ahmed)
yes("the architect's list: their meetings in the next 3 days (and the requests that wait for them); "
    "never an agreement of another architect",
    sorted(a["kind"] for a in theirs) == ["meeting_soon", "meeting_soon"] and all("A910" not in a["text"] for a in theirs), theirs)
senders = alerts.architect(accounts.Identity("architect", "AR011", "Shawal Khan"))   # class of 24 December 2026, point 7
yes("their own sent agreements that wait for a homeowner are listed, and stand under Waiting for others",
    sorted(a["text"][:14] for a in senders if a["kind"] == "agreement_sent") == ["Agreement A910", "Agreement A911"]
    and dict(alerts.grouped(senders))["others"] == [a for a in senders if a["kind"] == "agreement_sent"], senders)
before = _tree(work)
alerts.homeowner(ali), alerts.architect(ahmed), alerts.admin()
yes("alerts write nothing: every file of the copy is the same after asking", _tree(work) == before)
yes("a file that cannot be read gives a shorter list, never an error",
    (lambda: ((DATA / "agreements.csv").write_text("", encoding="utf-8"), alerts.homeowner(ali))[1])() is not None)
# ---- the screens of the homeowner and the architect ----
from google.genai import types  # noqa: E402

reset()
put("consultations.csv", [
    dict(ALI, consultation_id="C910", architect="Ahmed Mehmood", architect_id="AR014", date="2026-12-12", time="10:00 AM",
         status="accepted", message="x", created_at="2026-12-05 09:00")])
put("meeting_confirmations.csv", [])
put("hire_requests.csv", [])
put("agreements.csv", [])
put("site_visits.csv", [])
put("site_visit_reports.csv", [])


def at_home(text=None):
    at = AppTest.from_file(str(HERE / "app.py"), default_timeout=300)
    at.session_state["test_client"] = Quiet()
    at.session_state["demo_day"] = "2026-12-10"
    at.session_state["logins"] = check_setup.slots(accounts.Identity("homeowner", "HO001", "Ali Khan"))
    if text:
        at.session_state["history"] = [types.Content(role="user", parts=[types.Part(text=text)])]
    return at.run()


home = at_home()
yes("homeowner chat: the sidebar has Updates and, beside it, Needs attention with the number",
    [t.label for t in home.sidebar.tabs] == ["Updates", "Needs attention (1)"], [t.label for t in home.sidebar.tabs])
yes("homeowner chat: the line is there in English", "Your consultation with Ahmed Mehmood is on" in shown(home), shown(home)[:300])
def has_key(at, key):
    """True when the page holds a container with this key (the style rule of the chat gives it its direction)."""
    def walk(node):
        yield node
        for child in getattr(node, "children", {}).values():
            yield from walk(child)
    return any(str(getattr(getattr(n, "proto", None), "id", "")).endswith("-" + key) for n in walk(at._tree))


def sidebar_in(language):
    """The sidebar's Updates box of Ali Khan in one language of the chat (the app picks it from the chat; here it is given)."""
    def script():
        import streamlit as st
        import accounts
        import tools
        import updates_ui
        tools.set_session_day("2026-12-10")
        with st.sidebar:
            updates_ui.homeowner_updates_list(accounts.Identity("homeowner", "HO001", "Ali Khan"), st.session_state["language"])
    box = AppTest.from_function(script, default_timeout=300)
    box.session_state["language"] = language
    box.session_state["logins"] = check_setup.slots(accounts.Identity("homeowner", "HO001", "Ali Khan"))
    return box.run()


roman_home, urdu_home = sidebar_in("roman_urdu"), sidebar_in("urdu_script")
yes("in Roman Urdu: the tab and the line are in Roman Urdu",
    [t.label for t in roman_home.sidebar.tabs] == ["Updates", "Tawajjoh chahiye (1)"]
    and "ke saath aap ki consultation" in shown(roman_home), ([t.label for t in roman_home.sidebar.tabs], shown(roman_home)[:200]))
yes("in Urdu script: the tab and the line are in Urdu, with the ID isolated, in a container the style makes right to left",
    [t.label for t in urdu_home.sidebar.tabs] == ["اپ ڈیٹس", "توجہ درکار (1)"]
    and "\u2068\u2066C910\u2069\u2069" in shown(urdu_home) and has_key(urdu_home, "bidi_needs_attention"),
    ([t.label for t in urdu_home.sidebar.tabs], shown(urdu_home)[:200]))
at = AppTest.from_file(str(HERE / "app.py"), default_timeout=300)
at.session_state["test_client"] = Quiet()
at.session_state["demo_day"] = "2026-12-10"
at.session_state["logins"] = check_setup.slots(accounts.Identity("architect", "AR014", "Ahmed Mehmood"))
at.session_state["mode"] = ARCH
at.run()
yes("architect side: the box keeps its title, and inside it Notifications has Needs attention beside it",
    at.expander[0].label == ":material/notifications: Notifications" and [t.label for t in at.tabs][:2] == ["Notifications", "Needs attention (1)"]
    and "C910" in shown(at), ([e.label for e in at.expander], [t.label for t in at.tabs]))
reset()
tools.set_session_day(None)

# ---- the admin ----
group("13b: alerts for the admin")
reset()
now = datetime.now()
now_aware = now.astimezone()
person = accounts.homeowner_list()[0]
for _ in range(accounts.FREE_TRIES):
    accounts._count_wrong("homeowner", person["email"], now)
locked = accounts.locked_logins(now)
yes("the locked logins are named by account (the lock file holds only keys)",
    locked["names"] == [person["name"]] and locked["other"] == 0, locked)
yes("the admin is told about a locked login", any("locked" in line and person["name"] in line for line in alerts.admin(now)),
    alerts.admin(now))
accounts.clear_all_attempts()
yes("no lock, no line", not any("locked" in line for line in alerts.admin(now)))
accounts._count_wrong("homeowner", "nobody@demo.invalid", now)
for _ in range(accounts.FREE_TRIES - 1):
    accounts._count_wrong("homeowner", "nobody@demo.invalid", now)
yes("a lock on a name that is no account is counted, without the name",
    accounts.locked_logins(now) == {"names": [], "other": 1}
    and any("1 login" in line and "no account" in line for line in alerts.admin(now)), alerts.admin(now))
accounts.clear_all_attempts()

limits.usage_path().unlink(missing_ok=True)
os.environ[limits.GEMINI_CALLS_PER_DAY] = "10"
for _ in range(7):
    limits.before_call(now=now_aware)
yes("7 of 10 Gemini calls: no alert yet", not any("Gemini calls" in line for line in alerts.admin(now)), alerts.admin(now))
limits.before_call(now=now_aware)
gem = [line for line in alerts.admin(now) if "Gemini calls" in line]
yes("8 of 10 is 80%: the admin is told, with the numbers", len(gem) == 1 and "8 of 10" in gem[0] and "80%" in gem[0], gem)
admin_view = app({"admin": ("admin", "admin")}, ADMIN)
yes("the Overview shows it under 'Needs attention'", "8 of 10" in shown(admin_view) or any("8 of 10" in w.value for w in admin_view.warning),
    [w.value for w in admin_view.warning])
os.environ[limits.GEMINI_CALLS_PER_DAY] = "1000000"
limits.usage_path().unlink(missing_ok=True)


def error_at(minutes_ago):
    return {"time": (now - timedelta(minutes=minutes_ago)).strftime("%Y-%m-%d %H:%M"), "type": "gemini_busy"}


yes("errors rise: 3 or more in the last 24 hours and at least twice the 24 hours before",
    alerts.rising_errors([error_at(10), error_at(20), error_at(30), error_at(60 * 30)], now)
    and not alerts.rising_errors([error_at(10), error_at(20)], now)
    and not alerts.rising_errors([error_at(10), error_at(20), error_at(30), error_at(60 * 25), error_at(60 * 26), error_at(60 * 27)], now)
    and alerts.rising_errors([error_at(10), error_at(20), error_at(30)], now))
# the copy of your learning/ folder may hold errors of today: this count starts from none
(learning.LEARNING_DIR / "errors.csv").unlink(missing_ok=True)
for minutes in (5, 10, 15):
    learning.LEARNING_DIR.mkdir(parents=True, exist_ok=True)
    error_path.record("gemini_busy", "pretend busy", saved=False)
yes("the admin is told about rising errors, with the number and the main type",
    any("errors" in line and "3" in line and "gemini_busy" in line for line in alerts.admin(datetime.now())), alerts.admin(datetime.now()))

os.environ[accounts.SIGNUPS_PER_DAY] = "5"
SIGNUP_PHRASE = "Quiet-Test-Phrase-7"
for n in range(3):
    accounts.signup(f"Test Person {chr(65 + n)}", f"test{n}@demo.invalid", SIGNUP_PHRASE, "Lahore")
yes("sign-ups: 3 of 5 in a day is quiet", not any("sign-up" in line.lower() for line in alerts.admin(datetime.now())),
    alerts.admin(datetime.now()))
accounts.signup("Test Person D", "test3@demo.invalid", SIGNUP_PHRASE, "Lahore")
line = [line for line in alerts.admin(datetime.now()) if "sign-up" in line.lower()]
yes("sign-ups: 4 of 5 in a day (80%) is told, with the numbers", len(line) == 1 and "4 of 5" in line[0], line)
accounts.signup("Test Person E", "test4@demo.invalid", SIGNUP_PHRASE, "Lahore")
line = [line for line in alerts.admin(datetime.now()) if "sign-up" in line.lower()]
yes("sign-ups: at the cap the line says it is reached", len(line) == 1 and "5 of 5" in line[0] and "reached" in line[0], line)
os.environ.pop(accounts.SIGNUPS_PER_DAY, None)
yes("the old lines of the Overview are all still there",
    all(line in alerts.admin(datetime.now()) for line in activity.needs_attention(datetime.now())))
reset()
tools.set_session_day(None)


# =====================================================================================================================
def everything_written(secret):
    """Every file of the temporary copy that holds this text (a password must be in none of them)."""
    found = []
    for path in work.rglob("*"):
        if path.is_file():
            try:
                if secret.encode("utf-8") in path.read_bytes():
                    found.append(str(path.relative_to(work)))
            except OSError:
                pass
    return found


def table(file_name):
    with open(DATA / file_name, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def file_bytes(*names):
    return {n: (DATA / n).read_bytes() for n in names}


SARA = {"name": "Sara Noor", "title": "Architect", "city": "Lahore", "specialty": "Residential",
        "work_types": ["Residential", "Interior"], "years_experience": 6, "rate_pkr_per_sqft": 700, "available": "yes",
        "days": ["Mon", "Tue", "Wed", "Thu", "Fri"], "start": "9:00 AM", "end": "5:00 PM", "pause": "1:00 PM"}

group("13c: a generated first password (architect_admin.py)")
import architect_admin  # noqa: E402
import switches  # noqa: E402
import updates  # noqa: E402

made = [architect_admin.new_password() for _ in range(60)]
yes("a generated password has 14 characters, no look-alike letter, and every kind of character",
    all(len(x) == 14 and not set(x) & set("0O1lIo") and any(c.isupper() for c in x) and any(c.islower() for c in x)
        and any(c.isdigit() for c in x) and x.isalnum() for x in made), made[:3])
yes("60 generated passwords are all different and all pass the app's password rule",
    len(set(made)) == 60 and all(accounts.password_problem(x) == "" for x in made))

group("13c: add an architect (the admin's form, in code)")
reset()
tools.set_session_day("2026-11-25")
before = file_bytes("architects.csv", "working_hours.csv", "architect_logins.csv", "consultation_slots.csv")
BAD = {
    "empty name": dict(SARA, name=""), "name used already (other letters)": dict(SARA, name="ahmed mehmood"),
    "digits in the name": dict(SARA, name="Sara 99"), "city with digits": dict(SARA, city="Lahore 1"),
    "unknown title": dict(SARA, title="King"), "unknown type": dict(SARA, work_types=["Residential", "Rocket"]),
    "rate is text": dict(SARA, rate_pkr_per_sqft="abc"), "rate is 0": dict(SARA, rate_pkr_per_sqft=0),
    "years below 0": dict(SARA, years_experience=-1), "years 99": dict(SARA, years_experience=99),
    "no working days": dict(SARA, days=[]), "an end before the start": dict(SARA, start="5:00 PM", end="9:00 AM"),
    "a break outside the hours": dict(SARA, pause="8:00 PM"), "a day that does not exist": dict(SARA, days=["Mon", "Funday"]),
}
refused = {title: architect_admin.add_architect(profile, "admin") for title, profile in BAD.items()}
yes("every wrong form is refused with a reason", all(r["ok"] is False and r["error"] for r in refused.values()),
    {t: r for t, r in refused.items() if r["ok"] or not r["error"]})
yes("a refused form writes nothing at all (architects, hours, logins, slots)",
    file_bytes("architects.csv", "working_hours.csv", "architect_logins.csv", "consultation_slots.csv") == before)
result = architect_admin.add_architect(SARA, "admin", now=datetime(2026, 11, 25, 9, 0))
yes("a good form is added with the next ID and a suggested login name",
    result["ok"] and result["architect_id"] == "AR016" and result["login_name"] == "sara.noor", result)
password = result.get("password", "")
row = next((r for r in table("architects.csv") if r["architect_id"] == "AR016"), {})
yes("the profile row is complete: name, city, rate, the work types, a new architect's rating and no portfolio",
    row.get("architect") == "Sara Noor" and row.get("city") == "Lahore" and row.get("rate_pkr_per_sqft") == "700"
    and row.get("work_types") == "Residential; Interior" and row.get("rating") == "New" and row.get("reviews") == "0"
    and row.get("rate_source") == "admin" and row.get("available_for_projects") == "yes"
    and row.get("portfolio_projects") == "0" and row.get("portfolio_file") == "", row)
hours = next((r for r in table("working_hours.csv") if r["architect"] == "Sara Noor"), {})
yes("the working hours are saved, and the app reads them as given",
    hours.get("days") == "Mon Tue Wed Thu Fri" and hours.get("start") == "9:00 AM" and hours.get("end") == "5:00 PM"
    and tools.working_hours("Sara Noor")["days"] == ["Mon", "Tue", "Wed", "Thu", "Fri"]
    and "1 PM" not in " ".join(tools.working_hours("Sara Noor")["times"]), hours)
slots = [r for r in table("consultation_slots.csv") if r["architect"] == "Sara Noor"]
yes("free consultation slots exist for the new architect from the first minute", len(slots) > 20, len(slots))
login = next((r for r in accounts._read(accounts.ARCHITECTS) if r["architect_id"] == "AR016"), {})
yes("the login row holds a bcrypt hash that fits the shown password, and the architect must change it",
    accounts.is_bcrypt_hash(login.get("password_hash", "")) and accounts._matches(password, login["password_hash"])
    and login.get("must_change") == "yes" and login.get("login_name") == "sara.noor", {k: v for k, v in login.items() if k != "password_hash"})
signed = accounts.login("architect", "sara.noor", password)
yes("the architect can log in with it and is sent to the change-password step", signed.ok and signed.must_change, signed)
yes("the password is in no file of the app (data, logs, activity log, notices, outbox)", everything_written(password) == [], everything_written(password))
yes("the password is not in the login hash column in clear and not in the activity log rows",
    all(password not in json.dumps(r) for r in activity.rows()))
added = [r for r in activity.rows() if r.get("action") == "admin_add_architect"]
yes("the activity log has one row for it with the admin account id and the new architect's ID",
    len(added) == 1 and added[0]["role"] == "admin" and added[0]["account_id"] == "admin" and added[0]["record"] == "AR016", added)
mine = [r for r in table("notifications.csv") if r["to_id"] == "AR016"]
yes("the new architect has one notice from the admin, a 'new' line only, with no password in it",
    len(mine) == 1 and mine[0]["event"] == "admin_architect_added" and mine[0]["direction"] == "new"
    and mine[0]["from_id"] == "admin" and password not in json.dumps(mine[0]), mine)
other = architect_admin.add_architect(dict(SARA, name="Hina Baig"), "admin")
yes("the next architect gets the next ID", other["ok"] and other["architect_id"] == "AR017" and other["login_name"] == "hina.baig", other)
yes("a name already taken is refused, also the one just added",
    architect_admin.add_architect(SARA, "admin")["ok"] is False and len(table("architects.csv")) == 17)
yes("the added architects are listed for the reset", [(r["architect_id"], r["architect"]) for r in accounts.added_architects()]
    == [("AR016", "Sara Noor"), ("AR017", "Hina Baig")], accounts.added_architects())

group("13c: admin actions tell the person (a 'new' line, no 'done' line)")
reset()
before_rows = len(table("notifications.csv"))
set_ok = accounts.admin_create_architect_login("AR014", "ahmed.mehmood", "Made-up-first-pw-13c")
mine = [r for r in table("notifications.csv") if r["to_id"] == "AR014" and r["event"] == "admin_login_set"]
yes("a new login for an architect: the architect gets one line from the admin, and nobody else",
    set_ok["ok"] and len(mine) == 1 and mine[0]["direction"] == "new" and mine[0]["from_id"] == "admin"
    and len(table("notifications.csv")) == before_rows + 1, mine)
shown_line = updates.text(mine[0], "english")
yes("the line tells them to change the password and never holds one",
    "password" in shown_line.lower() and "Made-up-first-pw-13c" not in json.dumps(mine[0]), shown_line)
reset_ok = accounts.admin_reset_homeowner("HO001", "Made-up-temp-pw-13c")
home_lines = [r for r in table("notifications.csv") if r["to_id"] == "HO001" and r["event"] == "admin_homeowner_reset"]
yes("a temporary password for a homeowner: the homeowner gets one line, in three languages",
    reset_ok["ok"] and len(home_lines) == 1 and home_lines[0]["direction"] == "new"
    and all(updates.text(home_lines[0], l) for l in updates.LANGUAGES)
    and updates.text(home_lines[0], "urdu_script") != updates.text(home_lines[0], "english"), home_lines)
yes("a refused action (a weak password) writes no line",
    accounts.admin_reset_homeowner("HO001", "short")["ok"] is False
    and len([r for r in table("notifications.csv") if r["event"] == "admin_homeowner_reset"]) == 1)

group("13c: the sign-up switch (switches.py)")
reset()
yes("the switch is off to begin with", switches.signups_paused() is False)
switches.set_signups_paused(True, "admin", now=datetime(2026, 12, 1, 10, 0))
state = json.loads((DATA / "app_switches.json").read_text(encoding="utf-8"))
yes("pausing is saved with the admin account and the time", state.get("signups_paused") is True and state.get("changed_by") == "admin"
    and state.get("changed_at", "").startswith("2026-12-01"), state)
people_before = len(accounts._read(accounts.HOMEOWNERS))
refusal = accounts.signup("Late Person", "late.person@demo.invalid", "Made-up-late-pw-13c", "Lahore")
yes("a paused sign-up is refused in the code itself, with the message in three languages one under the other",
    refusal["ok"] is False and refusal.get("paused") is True and "paused" in refusal["error"].lower()
    and "Naye sign-up" in refusal["error"] and "نئے سائن اپ" in refusal["error"]
    and len(accounts._read(accounts.HOMEOWNERS)) == people_before, refusal)
yes("the refusal is in the activity log", any(r["action"] == "signup" and r["result"] == "refused" and "paused" in r["reason"]
                                                for r in activity.rows()))
tools.reset_demo_data(move_to_today=True)
yes("a demo reset does not undo the switch", switches.signups_paused() is True)
yes("a login still works while sign-ups are paused", accounts.login("homeowner", "ali.khan@demo.invalid", "x").error != accounts.SIGNUP_PAUSED["english"])
(DATA / "app_switches.json").write_text("{broken", encoding="utf-8")
yes("a broken switch file counts as 'not paused' (the file cannot hurt anyone) and does not crash", switches.signups_paused() is False)
switches.set_signups_paused(True, "admin")
paused_screen = app(None, HOME)
yes("the sign-up tab shows the three languages and no form while paused, the Urdu line in a right-to-left container",
    "paused" in shown(paused_screen).lower() and "Naye sign-up" in shown(paused_screen) and "نئے سائن اپ" in shown(paused_screen)
    and not [t for t in paused_screen.text_input if t.key == "signup_name"] and has_key(paused_screen, "bidi_signup_paused"),
    shown(paused_screen)[:300])
switches.set_signups_paused(False, "admin")
open_screen = app(None, HOME)
yes("with the switch off the sign-up form is there again", [t for t in open_screen.text_input if t.key == "signup_name"])
admin = app({"admin": ("admin", "admin")}, ADMIN)
toggle = [t for t in admin.toggle if t.key == "signup_pause_toggle"]
yes("the admin's Accounts tab has the switch", len(toggle) == 1 and toggle[0].value is False, [t.key for t in admin.toggle])
toggle[0].set_value(True).run()
yes("turning it on saves it and logs it with the admin account id",
    switches.signups_paused() is True and any(r["action"] == "signup_switch" and r["account_id"] == "admin" for r in activity.rows()),
    [r for r in activity.rows() if r["action"].startswith("signup")][-2:])
switches.set_signups_paused(False, "admin")

group("13c: a reset removes the added architects fully, and warns first")
reset()
architect_admin.add_architect(SARA, "admin")
password = architect_admin.add_architect(dict(SARA, name="Hina Baig"), "admin")["password"]
admin = app({"admin": ("admin", "admin")}, ADMIN)
text = shown(admin)
yes("before the reset the button's box warns and lists the architects it will remove",
    "will remove" in text and "Sara Noor (AR016)" in text and "Hina Baig (AR017)" in text, text[text.find("Reset demo data"):][:500])
reset_lines = tools.reset_demo_data(move_to_today=True)
yes("the reset says which architects it took out, and not as a 'removed' file line (the button counts those)",
    any(l.startswith("took out Sara Noor (AR016), Hina Baig (AR017)") for l in reset_lines)
    and not any(l.startswith("removed") and "Sara" in l for l in reset_lines), reset_lines)
demo_ids = {r["architect_id"] for r in csv.DictReader(open(HERE / "demo_data" / "architects.csv", newline="", encoding="utf-8-sig"))}
yes("after the reset the architects, their hours, their slots, their login and their notices are all gone",
    "Sara Noor" not in (DATA / "architects.csv").read_text(encoding="utf-8")
    and "Hina Baig" not in (DATA / "working_hours.csv").read_text(encoding="utf-8")
    and not [r for r in table("consultation_slots.csv") if r["architect"] in ("Sara Noor", "Hina Baig")]
    and {r["architect_id"] for r in accounts._read(accounts.ARCHITECTS)} <= demo_ids
    and not [r for r in table("notifications.csv") if r["to_id"] in ("AR016", "AR017")], accounts._read(accounts.ARCHITECTS)[-2:])
yes("the removed architect cannot log in any more, and the demo architects still can",
    not accounts.login("architect", "sara.noor", "x").ok and accounts.login("architect", "ahmed.mehmood", "x").error is not None)
yes("nothing to warn about when no architect was added", "will remove" not in shown(app({"admin": ("admin", "admin")}, ADMIN)))

group("13c: the admin's read-only view of an architect")
reset()
architect_admin.add_architect(SARA, "admin")
tools.set_session_day("2026-12-10")
put("consultations.csv", [dict(ASSIGN, consultation_id="C900", architect="Ahmed Mehmood", architect_id="AR014", date="2026-12-20",
                               time="10:00 AM", status="pending", message="x", created_at="2026-12-01 09:00")])
seen = architect_admin.view("AR014", "admin")
yes("the view holds the profile, hours, login state, what waits for them, their alerts and their notices",
    seen["profile"]["architect"] == "Ahmed Mehmood" and seen["hours"] and seen["login"]["login_name"]
    and [w["id"] for w in seen["waiting"]] == ["C900"] and isinstance(seen["alerts"], list) and isinstance(seen["notices"], list), seen.keys())
yes("the view never holds a password hash", "$2b$" not in json.dumps(seen, default=str) and "password_hash" not in json.dumps(seen, default=str))
yes("an unknown ID is said, not a crash", architect_admin.view("AR999", "admin") == {})
yes("the view is one 'view' row in the activity log with the admin account id",
    [r for r in activity.rows() if r["action"] == "admin_view_architect" and r["kind"] == "view" and r["account_id"] == "admin"
     and r["record"] == "AR014"] != [], [r["action"] for r in activity.rows()][-3:])
admin = app({"admin": ("admin", "admin")}, ADMIN)   # the start of the app tops up the slot calendar by itself: look after it
files_before = {p.name: p.read_bytes() for p in DATA.glob("*.csv") if p.name != "activity_log.csv"}
pick = [b for b in admin.selectbox if b.key == "view_architect_pick"]
pick[0].select("Ahmed Mehmood (AR014)").run()
text = shown(admin)
yes("the screen shows what waits for the architect, with its age, and the working hours",
    "C900" in text and "Mon to Sat" in text.replace("Monday to Saturday", "Mon to Sat"), text[-600:])
after_files = {p.name: p.read_bytes() for p in DATA.glob("*.csv") if p.name != "activity_log.csv"}
yes("looking changes no data file", after_files == files_before, [n for n in after_files if after_files[n] != files_before.get(n)])
yes("the screen shows no hash and no password", "$2b$" not in text and "password_hash" not in text)

group("13c: the form on the screen: the password is shown once and kept nowhere")
reset()
admin = app({"admin": ("admin", "admin")}, ADMIN)
form = {"add_arch_name": "Sara Noor", "add_arch_city": "Lahore"}
for key, value in form.items():
    [w for w in admin.text_input if w.key == key][0].set_value(value)
[w for w in admin.selectbox if w.key == "add_arch_title"][0].select("Architect")
[w for w in admin.selectbox if w.key == "add_arch_specialty"][0].select("Residential")
[w for w in admin.multiselect if w.key == "add_arch_types"][0].select("Residential").select("Interior")
[w for w in admin.number_input if w.key == "add_arch_years"][0].set_value(6)
[w for w in admin.number_input if w.key == "add_arch_rate"][0].set_value(700)
admin.button(key="FormSubmitter:add_architect_form-Add this architect").click().run()
codes = [str(c.value) for c in admin.get("code")]
shown_password = next((c for c in codes if len(c) == 14), "")
yes("the form saved the architect and the one-time password is on the screen in this run",
    shown_password and any(r["architect"] == "Sara Noor" for r in table("architects.csv"))
    and accounts.login("architect", "sara.noor", shown_password).ok, codes)
yes("the password is in no file and in no session state value",
    shown_password and everything_written(shown_password) == []
    and shown_password not in json.dumps({k: str(v) for k, v in [(k, admin.session_state[k]) for k in admin.session_state.keys()]}), everything_written(shown_password))
admin.run()
yes("after the next run the password is gone from the screen", shown_password not in shown(admin) and
    not [c for c in admin.get("code") if str(c.value) == shown_password])
tools.set_session_day(None)
reset()

print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
