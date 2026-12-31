# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Phase 4: the admin panel, the third screen next to the homeowner chat and the architect side.

Only for the Build Smart team, after the admin login (access.py, phase 9b: ADMIN_USERNAME and ADMIN_PASSWORD_HASH in .env;
the team password of phase 4 is gone). The page is wide (app.py). Phase 13a: the tabs are in groups (a group is a tab with its
own tabs inside; a group of one tab has no inner row):
  Today            Overview (four numbers, what needs attention, the latest activity, changes today and this week, Gemini use
                   today (phase 8a), the wrong passwords of the last 24 hours, the log check "Log intact"; a log that is not
                   intact is a red error above everything), Waiting (everything that waits, with its age, waiting.py; the
                   admin reminds the person a late item waits for, reminders.py) and
                   Usage (each account's messages, Gemini calls and refused messages, admin_today.py)
  Projects         All projects (search, status, one project in full: both people, cost, agreement, drawings, every visit) and Site
                   visits (all of them, each with its changed times and its report), view only (admin_projects.py)
  People           Architects (make or reset an architect's login), New architects (answer who signed up, or add
                   one), Look at an architect, Homeowners (give a
                   temporary password; the sign-up pause) and Portfolios. No password or hash is ever shown, except a new architect's first one
  Logs and records Activity (every row of the activity log, with search, filters and a CSV download), Records (the CSV files,
                   read only), Notifications (every notice, read only) and Data check (rows the app could not read, slot
                   repairs, restore missing reference files)
  Health           Errors (the schema check, the error path), Chat steps (what each answer of
                   this browser tab's chat did: tools, inputs, locks, developer errors), MCP server, Slack and Feedback
  Demo and about   Demo tools (the demo date, the demo reset, the email outbox) and About this app (the version text, the
                   5 UX rules, the rulebook and its search box)
Nothing here changes a homeowner's records except the reset. Every admin action is in the log.
F10 (25 December 2026): everything a person or Gemini wrote goes through safe(), so it is never a link or a picture here.
"""
import re
from datetime import date

import streamlit as st

import accounts
import activity
import admin_dashboard   # 28 December 2026: the cards and graphs on top of the Overview, and the look of the panel
import admin_feedback   # the Feedback tab
import admin_people   # phase 13c: add an architect, look at one, the sign-up switch
import admin_projects   # 27 December 2026: every project and every site visit, view only
import admin_today   # phase 13a: the Waiting and Usage tabs; its table() draws every table here
import alerts   # phase 13b: the Overview's Needs attention
import conduct_ui   # 27 December 2026: the Reports tab
import email_approval
import error_path
import friendly_time   # UI task: times as people say them in the text lines, sortable ones in the tables
import limits   # phase 8a: Gemini use today
import markup   # phase 5, part 3: stored text is shown as plain text
import mcp_link   # 26 December 2026: the MCP server tab
import message_schema
import notices   # phase 6: one style for messages
import portfolio_ui   # 25 December 2026: the Portfolios tab
import rag       # phase 6: the rulebook and its search box moved here (About this app)
import records   # phase 5, part 2: the Data check tab
import slack_ui   # 26 December 2026: the state of the Slack bot
import tools
import updates   # phase 9b-2: the notices (the Notifications tab)

RECORD_FILES = ["consultations.csv", "meeting_confirmations.csv", "hire_requests.csv", "agreements.csv", "projects.csv",
                "site_visits.csv", "visit_changes.csv", "time_changes.csv", "site_visit_reports.csv", "drawings.csv", "drawing_requests.csv",
                "consultation_slots.csv", "architects.csv", "notifications.csv", "decisions.csv"]
MONTH_NAMES = ["January", "February", "March", "April", "May", "June", "July", "August",
               "September", "October", "November", "December"]
TABLE_LIMIT = 500   # the newest rows on the screen; the download always has every filtered row


def safe(text) -> str:
    """Phase 5, part 3: stored text (names, notes) shows exactly as typed, never as Markdown."""
    return markup.screen_text(text)


# ---------- Overview ----------
def gemini_use():
    """Phase 8a: today's messages, Gemini calls and tokens, and the limits (limits.py). Never calls Gemini."""
    used = limits.today()
    limit = used["limits"]
    st.markdown("**Gemini use today**")
    st.caption(f"Since midnight US Pacific time, when Gemini's free daily quota resets (next reset: "
               f"{limits.pakistan_time(used['resets'])} Pakistan time). The limits are set in .env or the "
               f"Streamlit secrets: {limit[limits.MESSAGES_PER_HOUR]} messages an hour per account, "
               f"{limit[limits.ACCOUNT_CALLS_PER_DAY]} Gemini calls and "
               f"{limit[limits.ACCOUNT_SEARCHES_PER_DAY]} rulebook searches a day per account, "
               f"{limit[limits.CALLS_PER_MESSAGE]} Gemini calls and {limit[limits.TOKENS_PER_MESSAGE]:,} tokens "
               "per message. The tokens of each message are in the Activity tab (role system).")
    admin_today.table([
        {"What": "Messages sent to the assistant", "Today": f"{used['messages']:,}"},
        {"What": "Gemini calls", "Today": f"{used['calls']:,} of {limit[limits.GEMINI_CALLS_PER_DAY]:,}"},
        {"What": "Tokens in (prompt)", "Today": f"{used['prompt_tokens']:,}"},
        {"What": "Tokens out (answers)", "Today": f"{used['output_tokens']:,}"},
        {"What": "Tokens in all", "Today": f"{used['total_tokens']:,}"},
        {"What": "Messages refused by a limit", "Today": f"{used['refused']:,}"},
        # Phase 6: the rulebook searches that asked Gemini for an embedding, with their own daily limit
        {"What": "Rulebook searches", "Today": f"{used['searches']:,} of {limit[limits.SEARCHES_PER_DAY]:,}"},
    ], "gemini_use")


LATEST_ROWS = 10   # phase 6: the newest rows of the log on the Overview


def latest_activity():
    """Phase 6: the latest 10 rows of the activity log, newest first, without views (as the Activity tab shows)."""
    st.markdown("**Latest activity**")
    newest = activity.filter_rows(activity.rows())[:LATEST_ROWS]
    if not newest:
        st.caption("Nothing in the activity log yet.")
        return
    st.caption(f"The newest {LATEST_ROWS} rows, views left out. The Activity tab has every row, with search and "
               "filters.")
    admin_today.table([{"When": friendly_time.sortable(r["time"]), "Who": " ".join(part for part in (r["role"], r["name"]) if part),
                        "What": r["label"], "Record": r["record"], "Where": r["where"], "Result": r["result"]}
                       for r in newest], "latest_activity")


def four_numbers(data: dict):
    """What the admin looks at first. A waiting list that cannot be made is "unknown" with a red error, never a zero."""
    found, problem = admin_today.waiting_now()
    used = limits.today()
    waits, late = ("unknown", "unknown") if found is None else (len(found), sum(w["late"] for w in found))
    errors = next(n["today"] for n in data["numbers"] if n["what"] == "Errors recorded")
    boxes = st.columns(4)
    boxes[0].metric("Waiting", waits, border=True, help="Everything that waits for an answer. The Waiting tab has the list.")
    boxes[1].metric("Late", late, border=True, help="Waiting for longer than 48 hours (a site visit), 3 days (a request) or "
                                                    "7 days (an agreement).")
    boxes[2].metric("Errors today", errors, border=True, help="The Errors tab, in the group Health, has the latest ones.")
    boxes[3].metric("Gemini calls today", f"{used['calls']:,} of {used['limits'][limits.GEMINI_CALLS_PER_DAY]:,}", border=True,
                    help="Since midnight US Pacific time, when Gemini's free daily quota resets.")
    if found is None:
        notices.error(problem)


def attention_box():
    """One compact list. A data problem and the Gemini limit come first, in bold (alerts.serious)."""
    st.markdown("**Needs attention**")
    lines = alerts.admin()   # phase 13b: the old lines, then locked logins, Gemini use, errors and sign-ups
    if not lines:
        st.caption("Nothing needs attention now.")
        return
    shown = {line: safe(friendly_time.in_text(line)) for line in lines}
    notices.warning("\n".join([f"- **{shown[line]}**" for line in lines if alerts.serious(line)]
                              + [f"- {shown[line]}" for line in lines if not alerts.serious(line)]))


def overview_tab():
    data = activity.overview()
    log = data["log"]
    if not log["ok"] and log["why"] == activity.WHY_NO_KEY:
        # Phase 5: not an edit. The next action keeps this log in data/activity_archive and starts a new one.
        # Phase 9b (F3): only a log in which no row has a key; another key or a removed key is the red alarm below.
        notices.warning(f"The activity log from row {log['first_changed']} on cannot be checked: {log['why']}. "
                        "The next action keeps it in data/activity_archive and starts a new log.")
    elif not log["ok"]:   # the very first thing on the page
        notices.error(f"Log changed outside the app: the first changed row is {log['first_changed']} ({log['why']}). "
                      "Rows from there on cannot be trusted. A copy is kept after every demo reset in "
                      "data/activity_archive.")
    admin_dashboard.show()
    four_numbers(data)
    if log["ok"]:
        st.caption(":material/verified_user: Log intact: no row of the activity log was changed or removed outside the app.")
    attention_box()
    latest_activity()
    left, right = st.columns(2)
    with left:
        st.markdown("**Changes today and this week**")
        st.caption("Counted from the activity log by the real clock; the week starts on Monday. Views (searches, "
                   "portfolios, status checks) are not counted here; the Activity tab shows them.")
        admin_today.table([{"What": n["what"], "Today": n["today"], "This week": n["week"]} for n in data["numbers"]],
                          "overview_numbers")
    with right:
        gemini_use()
    st.markdown("**Wrong passwords in the last 24 hours**")
    if not data["failed_logins"]:
        st.caption("No wrong password in the last 24 hours.")
    else:
        admin_today.table([{"When": friendly_time.sortable(r["time"]), "Screen": r["where"], "Result": r["reason"]}
                           for r in data["failed_logins"]], "failed_logins")
    archived = data.get("last_archive")
    st.caption(f"Last archive: {friendly_time.moment(archived['time'])}, because {archived['why']}. The old log is "
               f"data/activity_archive/{archived['file']}." if archived else
               "Last archive: none yet. A demo reset, or an old log without a key, keeps the old log in "
               "data/activity_archive.")


# ---------- Activity ----------
def activity_tab():
    found = activity.rows()
    text = st.text_input("Search", key="activity_search",
                         placeholder="A name, a record (C009, V004), an action or a reason")
    left, right = st.columns(2)
    start = left.date_input("From", value=None, key="activity_from")
    end = right.date_input("To", value=None, key="activity_to")
    roles_box, actions_box, results_box = st.columns(3)
    roles = roles_box.multiselect("Role", sorted({r["role"] for r in found}), key="activity_roles")
    actions = actions_box.multiselect("Action", sorted({r["action"] for r in found}), key="activity_actions",
                                      format_func=lambda a: activity.LABELS.get(a, a))
    results = results_box.multiselect("Result", ["done", "refused", "failed"], key="activity_results")
    views = st.toggle("Show views (searches, portfolios, status checks)", key="show_views")
    shown = activity.filter_rows(found, text, start, end, roles, actions, results, views)
    st.caption(f"{len(shown)} of {len(found)} rows, newest first. The time is the real clock; the app date is "
               "the demo date, when one was set. Every name and account ID comes from the login of the person who did it, "
               "never from a name typed in the chat. The rows marked \"demo data\" come from the demo records.")
    rows = [{"When": friendly_time.sortable(r["time"]), "App date": r["app_date"], "Role": r["role"], "Name": r["name"],
             "What": r["label"], "Record": r["record"], "Where": r["where"], "Result": r["result"],
             "Reason": r["reason"], "ID": r["activity_id"]} for r in shown[:TABLE_LIMIT]]
    widths = {"When": 116, "Role": 87, "Name": 120, "Record": 68, "Where": 95, "Result": 60, "ID": 68}
    if any(row["App date"] for row in rows):
        widths |= {"App date": 82, "What": 130, "Reason": 78}
    else:   # no demo date was set: the column would be empty, and its place is for the words
        rows = [{name: value for name, value in row.items() if name != "App date"} for row in rows]
        widths |= {"What": 180, "Reason": 110}
    admin_today.table(rows, "activity_table", widths)
    if len(shown) > TABLE_LIMIT:
        st.caption(f"Showing the newest {TABLE_LIMIT}. The download has all {len(shown)}.")
    if st.download_button(f"Download these {len(shown)} rows (CSV)", activity.csv_text(shown),
                          file_name=f"activity_{date.today().isoformat()}.csv", mime="text/csv", icon=":material/download:",
                          key="activity_download"):
        activity.record("download_activity", kind="admin", role="admin", record_id=f"{len(shown)} rows")


# ---------- Notifications (phase 9b-2) ----------
# UI task: what happened in plain words, for each kind of notice (updates.EVENTS).
EVENT_WORDS = {
    "consultation_booked": "Consultation requested", "consultation_accepted": "Consultation accepted",
    "consultation_rejected": "Consultation rejected", "meeting_ask": "Meeting confirmation asked", "meeting_held": "Meeting held",
    "hire_sent": "Hire request sent",
    "hire_accepted": "Hire request accepted", "hire_rejected": "Hire request rejected", "agreement_sent": "Agreement sent",
    "agreement_opened": "Agreement opened", "agreement_accepted": "Agreement accepted", "agreement_rejected": "Agreement rejected",
    "visit_requested": "Site visit requested", "visit_approved": "Site visit approved", "visit_rejected": "Site visit rejected",
    "visit_suggested": "Another time suggested for a visit", "visit_time_accepted": "Suggested time accepted",
    "visit_new_date": "New date asked for a visit", "visit_cancelled": "Site visit request cancelled",
    # 31 December 2026: the homeowner asks for another time (new_time.py)
    "meeting_time_asked": "Another time asked for a meeting", "meeting_time_moved": "Consultation request moved to another time",
    "meeting_time_agreed": "New time of a meeting accepted", "meeting_time_kept": "Old time of a meeting kept", "meeting_time_back": "Wish for another meeting time taken back",
    "visit_time_asked": "Another time asked for a visit", "visit_time_agreed": "New time of a visit accepted",
    "visit_time_kept": "Old time of a visit kept", "visit_time_back": "Wish for another visit time taken back", "remind_new_time": "Reminder: another time asked",
    "report_sent": "Visit report sent", "admin_architect_added": "Architect added by the admin",
    "signup_approved": "Architect approved after the sign-up",
    "warning_homeowner": "Warning by the admin", "warning_architect": "Warning by the admin",
    "report_answered_homeowner": "Reported problem answered", "report_answered_architect": "Reported problem answered",
    "unblocked_homeowner": "Account opened again", "unblocked_architect": "Account opened again",
    "architect_blocked": "Account closed: told to a homeowner", "homeowner_blocked": "Account closed: told to an architect",
    "admin_login_set": "Login set by the admin", "admin_homeowner_reset": "Password reset by the admin",
    "remind_consultation": "Reminder: consultation request", "remind_meeting": "Reminder: confirm the meeting",
    "remind_hire": "Reminder: hire request", "remind_agreement_to_send": "Reminder: send the agreement",
    "remind_agreement": "Reminder: agreement", "remind_visit": "Reminder: site visit request",
    "remind_visit_time": "Reminder: suggested time", "remind_report": "Reminder: visit report",
    "drawing_asked": "Drawing requested", "drawing_day": "Day of the drawing named", "drawing_sent": "Drawing sent",
    "drawing_changes": "Changes to a drawing asked", "drawing_approved": "Drawing approved",
    "remind_drawing": "Reminder: answer the drawing", "remind_drawing_request": "Reminder: send the drawing",
    "remind_drawing_changes": "Reminder: next version of the drawing",
}


def notifications_tab():
    """Read only: every notice (who it came from, who it is for, when, read or not), with a filter by person."""
    st.caption("Every notice between homeowners and architects. A \"new\" line is for the other person; a \"done\" line is the "
               "same action in the list of the person who did it (it starts as read). Read only: nothing here changes a "
               "notice. Each person sees only their own lines in the app.")
    people, who = {"Everyone": ""}, {"admin": "admin"}   # who: an ID as it is read under From
    for h in accounts.homeowner_list():
        people[f"Homeowner: {h['name']} ({h['homeowner_id']})"] = h["homeowner_id"]
        who[h["homeowner_id"]] = f"{h['name']} ({h['homeowner_id']})"
    for a in accounts.roster():
        people[f"Architect: {a['architect']} ({a['architect_id']})"] = a["architect_id"]
        who[a["architect_id"]] = f"{a['architect']} ({a['architect_id']})"
    pick = st.selectbox("Show the notices of", list(people), key="notices_person")
    try:
        found = updates.admin_rows(people[pick])
    except OSError as problem:   # a file open in Excel: the panel still works
        notices.error(f"notifications.csv could not be read: {problem}")
        return
    unread_total = sum(1 for r in found if updates.is_unread(r))
    st.caption(f"{len(found)} notices, {unread_total} unread. A double click on a text shows all of it.")
    admin_today.table([{"When": friendly_time.sortable(r["created_at"]), "Kind": r.get("direction") or "new",
                        "Event": EVENT_WORDS.get(r.get("event"), r.get("event")) or "(older notice)",
                        "From": who.get(r.get("from_id"), r.get("from_id") or ""),
                        "To": f"{r['to_name']} ({r['to_id']})" if r.get("to_id") else r["to_name"] or r["to_role"],
                        "Read": ("yes, " + friendly_time.sortable(r["seen_at"])) if r.get("seen_at") else (
                            "no" if updates.is_unread(r) else "-"),
                        "Text": updates.text(r, "english")} for r in found], "notices_table",
                      {"When": 116, "Kind": 47, "Event": 154, "From": 168, "To": 168, "Read": 142, "Text": 109})


# ---------- Records ----------
def records_tab():
    st.caption("The records the agent reads and writes, newest first. Read only: only the homeowner chat, the "
               "architect side and the email buttons change them, each with its rules in code. A wide file scrolls sideways.")
    file_name = st.selectbox("Open a file", RECORD_FILES, key="record_file")
    if file_name == "consultations.csv":   # the status stays "accepted" after the meeting: people looked for "held" here
        st.caption("Meetings held are recorded in meeting_confirmations.csv.")
    try:
        rows = tools.read_rows(file_name)
        if file_name == "consultations.csv":   # phase 9a: "Meeting held" comes from the confirmation file, never the date
            confirmations = tools.read_rows("meeting_confirmations.csv")
            rows = [dict(r, meeting=tools.confirmed_text(m) if (m := tools.confirmation_of(r, confirmations)) else "")
                    for r in rows]
        admin_today.table(list(reversed(rows)), "record_table")
    except OSError as problem:   # for example a file open in Excel: the panel still works
        notices.error(f"{file_name} could not be read: {problem}")


# ---------- Data check (phase 5, part 2) ----------
def data_check_tab():
    st.caption("Rows in the CSV files the app could not read, for example after an edit in Excel or a text editor. "
               "A row that cannot be read is left out on the safe side (it never frees a slot) and kept in the file "
               "exactly as it is. Fix the cell in data/, and the app reads the row again at once. The row number is "
               "the one Excel shows: the header is row 1. A whole file that is missing or empty is listed too.")
    try:
        found = records.problems()
    except OSError as problem:   # for example a file open in Excel: the panel still works
        notices.error(f"The files could not be checked: {problem}")
        found = []
    if not found:
        notices.success("Every row of every file can be read.")
    else:
        st.caption("A double click on a cell shows its whole text.")
        admin_today.table([{"File": p["file"], "Row": str(p["row"] or "whole file"), "Column": p["column"], "Value": p["value"],
                            "Problem": p["problem"], "What the app does": p["action"]} for p in found], "data_check_table",
                          {"File": 176, "Row": 76, "Column": 112, "Value": 100, "Problem": 220, "What the app does": 220})
    restore_box()
    st.markdown("**Slot repairs**")
    st.caption("consultations.csv is the truth for bookings. A slot marked booked with no live consultation (pending, "
               "accepted or held) is made free again, and a live consultation on a free slot makes it booked. Each "
               "repair is in the activity log.")
    fixed = [r for r in activity.rows() if r.get("action") == "repair_slot"]
    if not fixed:
        st.caption("No slot was repaired yet.")
    else:
        admin_today.table([{"When": friendly_time.sortable(r["time"]), "Architect": r["name"], "Slot": r["record"],
                            "Repair": r["reason"]} for r in reversed(fixed[-TABLE_LIMIT:])], "slot_repairs")
    # Part 2b: a date like 05/12/2026 read one way is a repair, not an error: it stays listed here after the next
    # save writes it as 2026-12-05.
    st.markdown("**Date readings**")
    st.caption("A date like 05/12/2026 can be 5 December or 12 May. It is read one way only when the other dates in "
               "its column show the order, or when only one reading is within 90 days of the day the demo story "
               "started (or of today, when that day is not known), the same for every session; otherwise the row is "
               "left out. Each reading is in the activity log.")
    readings = [r for r in activity.rows() if r.get("action") == "read_date"]
    if not readings:
        st.caption("No date was read this way yet.")
    else:
        admin_today.table([{"When": friendly_time.sortable(r["time"]), "File": r["name"], "Row": r["record"],
                            "Reading": r["reason"]} for r in reversed(readings[-TABLE_LIMIT:])], "date_readings")


def restore_box():
    """
    Phase 6: copy the reference files that are missing (the architects, their working hours
    and the portfolios) from demo_data. Only a missing file is copied; the records are never touched. The panel is
    behind the team password, and the button asks for a Yes first, like Reset demo data.
    """
    st.markdown("**Restore missing reference files**")
    missing = [name for name in tools.REFERENCE_FILES if not (tools.DATA_DIR / name).exists()]
    st.caption("Copies only the reference files that are missing in data/ (" + ", ".join(tools.REFERENCE_FILES)
               + ") from the clean copy in demo_data/. A file that is there, even empty or edited, is left as it is, "
               "and no record (bookings, requests, agreements, visits) is touched. The action is in the activity log. "
               + (f"Missing now: {', '.join(missing)}." if missing else "None is missing now."))
    sure = st.checkbox("Yes, restore the missing reference files", key="restore_sure")
    if st.button("Restore missing reference files", disabled=not sure, key="restore_reference"):
        restored = tools.restore_reference_files()
        if restored:
            notices.success(f"Restored from demo_data: {', '.join(restored)}.")
        else:
            notices.info("Nothing was missing, so nothing was copied.")


# ---------- Errors ----------
def errors_tab():
    st.markdown("**The schema check before Gemini**")
    st.caption("Every message is put into one fixed shape (text, language, source, time) and checked in code "
               "before Gemini sees it. A message that does not fit never reaches Gemini. Gemini's tool calls are "
               "checked against each tool's own inputs too.")
    for rule in message_schema.RULES:
        st.caption("• " + rule)
    st.markdown("**The error path**")
    st.caption("Every error is named, recorded in learning/errors.csv (never a key or a secret) and handled. "
               + error_path.summary_line())
    latest = error_path.recent(8)
    if latest:
        admin_today.table([{"id": r["error_id"], "time": friendly_time.sortable(r["time"]), "type": r["type"],
                            "result": r["result"]} for r in latest], "error_table")
    st.caption("Where each kind of error goes, and how it is fixed:")
    # whole sentences: st.table breaks them into lines, so every column fits and can be read
    st.table([{name: safe(text) for name, text in row.items()} for row in error_path.table()], hide_index=True, hide_header=False)


# ---------- the MCP server (26 December 2026) ----------
def server_tab():
    """The state of our own MCP server, asked now (mcp_link.py)."""
    now = mcp_link.status()
    st.markdown("**Our MCP server**")
    st.caption("The tools of the chat run in a second process that this app starts itself, over stdio. When it stops, the next "
               "call starts it again.")
    st.markdown(f"State: **{now['state']}**" + (f", {now['tools']} tools" if now["state"] == "running" else ""))
    st.markdown(f"Running since: {friendly_time.moment(now['since']) if now['state'] == 'running' else 'it does not run now'}")
    st.markdown(f"Restarts since the app was started: {now['restarts']}")
    when, what = now["error"][:19], now["error"][20:]   # mcp_link notes the time first
    st.markdown(f"Last error: {friendly_time.moment(when)}, {safe(what)}" if what else "Last error: none")


# ---------- Chat steps (phase 6, UX2) ----------
LANGUAGE_LABELS = {"english": "English", "roman_urdu": "Roman Urdu", "urdu_script": "Urdu script",
                   "unknown": "language not clear yet (only a name, a date or a number)"}
CHAT_STEPS_LIMIT = 30   # the newest answers of this browser session


def schema_line(schema: dict) -> str:
    """Version 6: the schema check of this message, in one line."""
    if schema.get("ok"):
        cleaned = f" · {', '.join(schema['notes'])}" if schema.get("notes") else ""
        return (f":material/fact_check: **Schema check before Gemini:** passed · "
                f"{LANGUAGE_LABELS.get(schema.get('language'), schema.get('language'))} · "
                f"{schema.get('characters')} characters{cleaned}")
    return (f":orange[:material/fact_check:] **Schema check before Gemini:** not passed ({schema.get('reason')}). "
            "Gemini was not called and nothing was saved.")


def raw_step(event: dict) -> None:
    """One tool step as the developer sees it: the tool, what happened, its inputs and its JSON result."""
    result, name = event["result"], event["name"]
    if event.get("action"):   # phase 7a-2: the tool and its action, as Gemini called it
        name = f"{event['tool']} · {event['action']}"
    # F10: Gemini can call a name that is no tool. Only the signs of a name are kept, so nothing in it ends the backticks.
    name = markup.no_address(re.sub(r"[^\w .·-]", "", str(name)))
    if result.get("needs_confirmation"):
        line = f":orange[:material/pause_circle:] `{name}` · waiting for the homeowner's OK, nothing written yet"
    elif result.get("ok") and name == "rules_and_fees":   # version 8
        line = (f":material/menu_book: `{name}` · searched the rulebook ({result.get('search', 'keywords')}): "
                + (f"{len(result['sections'])} section{'' if len(result['sections']) == 1 else 's'} found"
                   if result.get("found") else "nothing close enough, so no rule was given"))
    elif result.get("ok"):
        line = f":green[:material/check_circle:] `{name}` · done"
    else:
        # Phase 5, part 3: an error can quote stored text, so it is shown as typed, never as Markdown.
        line = f":red[:material/block:] `{name}` · refused: {safe(result.get('error', ''))}"
    st.markdown(line)
    inputs = ", ".join(f"{safe(key)} = {safe(value)}" for key, value in (event.get("args") or {}).items())
    st.caption(f"Inputs: {inputs or 'none'}")
    st.json(result, expanded=False)


def chat_steps_tab():
    """
    Phase 6 (UX2): what each answer of this browser session's homeowner chat did, as the developer sees it: the
    schema check, every tool with its inputs and JSON result, every lock in code and the developer errors. Before
    phase 6 the homeowner saw all of this under each answer. Read from this session only; nothing is saved here
    (the activity log and learning/errors.csv keep the lasting record).
    """
    st.caption("The homeowner chat of this browser tab, newest first: the schema check, each tool with its inputs "
               "and result, the locks in code and the errors for the developer. The homeowner sees only plain words "
               "under each answer. Nothing here is saved: the lasting record is the Activity tab and "
               "learning/errors.csv.")
    messages = st.session_state.get("messages") or []
    answers = [(n, m) for n, m in enumerate(messages) if m.get("role") == "assistant"]
    if not answers:
        st.caption("No answer in this browser tab's chat yet.")
        return
    for n, message in list(reversed(answers))[:CHAT_STEPS_LIMIT]:
        asked = messages[n - 1].get("text", "") if n and messages[n - 1].get("role") == "user" else ""
        events, notes = message.get("events") or [], message.get("notes") or []
        seconds = f" · {message['seconds']:.1f} s" if message.get("seconds") else ""
        said = safe(asked[:80]) or "An answer"
        if markup.URDU_SCRIPT.search(said):   # the message on its own between direction marks, so "0 tools · 0.2 s" keeps its order
            said = f"\u2068{said}\u2069"
        label = f"{said} · {len(events)} tool{'' if len(events) == 1 else 's'}{seconds}"
        with st.expander(label):
            if message.get("schema"):
                st.markdown(schema_line(message["schema"]).replace("$", "\\$"))
            for event in events:
                raw_step(event)
            for note in notes:
                note = error_path.mask(note)   # phase 9b (F13): a key or password in a note is never shown
                st.markdown(f":material/lock: **Lock in code:** {safe(note)}" if not note.startswith("Error for the developer")
                            else f":red[:material/bug_report:] {safe(note)}")


# ---------- About this app (phase 6, UX2) ----------
def about_tab():
    """The version text, the 5 UX rules and the rulebook with its search box, moved off the homeowner screen."""
    st.markdown("**Build Smart AI Assistant**")
    st.caption("Version 9. Every message is checked against a fixed schema before Gemini sees it. Gemini chooses a tool, Python "
               "runs it and checks every rule, CSV files hold the records, every error follows one path, the agent "
               "learns from mistakes with the team's OK, the architect answers requests without AI (on the architect "
               "side or with the buttons in an email), questions about the rules are answered from the Build Smart "
               "rulebook (RAG), and free slots come from each architect's working hours for the next 30 days.")
    st.caption("The Gemini key is kept in the .env file on this computer, or in the Secrets on the server. No screen "
               "shows it.")
    with st.expander("How this screen follows the 5 UX rules"):
        st.markdown(
            "1. **Examples to start:** eleven example questions on an empty chat, and the next step of the person's own project.\n"
            "2. **Shows it is working:** a status line names each step while it runs.\n"
            "3. **Shows what it did:** *What I did* under each answer lists each step in plain words, in the "
            "person's language. The tools, inputs, results and locks in code are in the Chat steps tab.\n"
            "4. **Asks before acting:** a booking, hire request or site visit waits for the person's "
            "*Yes*, on a card in their language. After the yes, exactly what they saw is saved.\n"
            "5. **Fails kindly:** if Gemini is busy or the key is missing, the person gets a plain message and is "
            "told whether anything was saved. Every error is recorded with how it was handled (version 6).")
    with st.expander("The Build Smart rulebook (version 8, RAG)", expanded=True):
        try:
            book = rag.rulebook()
            st.caption(f"{len(book.sections)} sections in knowledge/build_smart_rules.md, written from the Build Smart "
                       f"rules and the assistant's rules. {len(book.vectors)} have Gemini embeddings ({rag.EMBED_MODEL}). A "
                       "search uses keywords (BM25) and meaning (embeddings) together, keeps the 3 closest sections, "
                       "and finds nothing when none is close. Each search that asks Gemini counts in Rulebook "
                       "searches on the Overview, with its own daily limit.")
            trial = st.text_input("Try a search (no chat, no records)", key="rulebook_trial",
                                  placeholder="When can I hire an architect?")
            if trial.strip():
                found = book.search(trial.strip())
                if not found["found"]:
                    st.caption("Nothing close enough: the assistant would say the rulebook does not cover it.")
                for section, words, meaning in found["results"]:
                    score = f"words {words}" + (f" · meaning {meaning}" if meaning is not None else "")
                    st.markdown(f"**{section.title}** · {score}".replace("$", "\\$"))
                    st.caption(f"Source: {section.source}")
                st.caption(f"Search used: {'keywords and meaning' if found['mode'] == 'hybrid' else 'keywords only'}.")
        except (OSError, ValueError) as problem:   # a broken rulebook never stops the panel
            st.caption(f"The rulebook could not be read: {problem}")


# ---------- Demo tools ----------
def day_text(d) -> str:
    return f"{d.day} {MONTH_NAMES[d.month - 1]}"


def demo_date_panel():
    """The demo date of this browser tab (review fix B10), so time rules can be shown live."""
    ss = st.session_state
    fixed = tools.fixed_day() is not None
    current = tools.today()
    with st.expander(f":material/event: Date in the app: {current:%d %b %Y}" + (" (demo)" if fixed else ""), expanded=True):
        st.caption("Move the date on to show time rules live: a meeting that is over, 48 hours without a reply, "
                   "or the day of a site visit. Only this browser tab uses it, on all three screens.")
        # A new field after every change. Streamlit can still hold what was chosen in an older one: back to a day that was used before
        # brought that old choice back, and the page then went to and fro between the two days without an end (30 December 2026).
        changes = ss.get("demo_date_changes", 0)
        picked = st.date_input("Demo date", value=current, key=f"demo_date_{current.isoformat()}" + (f"_{changes}" if changes else ""))
        if picked and picked != current:
            ss["demo_day"], ss["demo_date_changes"] = picked.isoformat(), changes + 1
            activity.record("demo_date", kind="admin", role="admin", record_id=picked.isoformat())
            st.rerun()
        if fixed and st.button("Use the real date", icon=":material/undo:"):
            ss["demo_day"], ss["demo_date_changes"] = tools.REAL_DATE, changes + 1
            activity.record("demo_date", kind="admin", role="admin", record_id="the real date")
            st.rerun()
        if fixed:
            st.caption(f"The real date is {date.today():%d %b %Y}.")
    story_day = tools.demo_story_day()
    if not fixed and story_day and story_day != current:
        # Version 9: the demo was used on an earlier day, so it was not moved by itself.
        st.caption(f"The demo story started on {day_text(story_day)}. The requests since then are kept. "
                   "To start the story again today, use **Reset demo data** below.")


def reset_box():
    st.markdown("**Reset demo data**")
    st.caption("Replaces the files in data/ with the clean copy in demo_data/, and removes the agreement and report "
               "PDFs and photos made during a demo, the portfolio PDFs architects uploaded (their first ones are "
               "in use again), and the emails in the outbox. The demo story then starts today. "
               "The activity log so far is kept in data/activity_archive, and the new log starts with the "
               "demo records.")
    added = accounts.added_architects()   # phase 13c: they go too, with their working hours, slots, login and notices
    if added:
        notices.warning("The reset will remove these architects you added, with their working hours, slots, login and "
                        "notices: " + ", ".join(f"{safe(a['architect'])} ({a['architect_id']})" for a in added) + ".")
    sure = st.checkbox("Yes, reset the demo data", key="reset_sure")
    if st.button("Reset demo data", disabled=not sure):
        done = tools.reset_demo_data(move_to_today=True)
        removed = [line for line in done if line.startswith("removed")]
        cleared = [line for line in done if line.startswith("cleared")]
        st.session_state["reset_told"] = (True, "The demo data is back to its starting state."
                                          + (f" Removed {len(removed)} file{'' if len(removed) == 1 else 's'} made during the demo." if removed else "")
                                          + (f" {cleared[0][0].upper()}{cleared[0][1:]}." if cleared else ""))
        st.rerun()   # every tab again: the ones before this one were drawn with the old records (seen in the browser on 27 December 2026)
    show_told("reset_told")


def outbox_box():
    st.markdown("**The email outbox**")
    mails = list(reversed(email_approval._read_outbox()))
    if not mails:
        st.caption("No email yet. Each site visit request sends one to the architect, with Approve and Reject "
                   "buttons; without email settings in .env it is kept here.")
        return
    st.caption("Every email to an architect, newest first, also kept in the outbox folder as an .eml file. "
               "The buttons in each email are shown on the architect side.")
    admin_today.table([{"id": m["email_id"], "when": friendly_time.sortable(m["created_at"]), "visit": m["visit_id"],
                        "architect": m["architect"], "status": m["status"], "to": m["to"] or "(outbox only)",
                        "problem": m.get("problem", "")} for m in mails], "outbox_table")


# ---------- People (phase 9b, phase 13c) ----------
def show_told(key: str):
    """What the last click on this form did, right under the form (it is kept for one rerun)."""
    told = st.session_state.pop(key, None)
    if told:
        (notices.success if told[0] else notices.error)(safe(told[1]))   # it can hold a name


def architects_tab():
    """Phase 9b: the admin makes and resets logins. Passwords are typed in masked fields and never shown or logged."""
    st.markdown("**Architect logins**")
    st.caption("Give an architect a login name and a first password that you type here. They must change it at their first "
               "login. No password or hash is ever shown.")
    roster = accounts.roster()
    admin_today.table([{"ID": r["architect_id"], "Architect": r["architect"], "Login name": r["login_name"] or "(none yet)",
                        "Has a password": "yes" if r["has_login"] else "no",
                        "Must change it": "yes" if r["must_change"] else "no"} for r in roster], "architect_logins_table")
    with st.form("architect_login_form", clear_on_submit=True):
        names = {f"{r['architect']} ({r['architect_id']})": r for r in roster}
        # nobody is chosen before the admin chooses: with the first name already there, one press reset the wrong person (27 December 2026)
        picked = st.selectbox("Architect", list(names), index=None, placeholder="Choose an architect", key="login_architect_pick")
        login_name = st.text_input("Login name (for example ahmed.mehmood; leave empty for the suggested one)",
                                   key="login_architect_name")
        first = st.text_input("First password (typed here, never shown again)", type="password",
                              key="login_architect_pw", autocomplete="new-password")
        sent = st.form_submit_button("Make or reset this architect's login", type="primary")
    show_told("logins_told")
    if sent and picked is None:
        st.session_state.pop("login_architect_pw", None)
        st.session_state["logins_told"] = (False, "Choose an architect first. Nothing was changed.")
        st.rerun()
    if sent:
        row = names[picked]
        result = accounts.admin_create_architect_login(
            row["architect_id"], login_name.strip() or row["login_name"] or accounts.suggested_login_name(row["architect"]),
            first)
        st.session_state.pop("login_architect_pw", None)
        st.session_state["logins_told"] = (result["ok"], f"The login of {row['architect']} is saved. They must change "
                                           "the password at the first login." if result["ok"] else result["error"])
        st.rerun()


def homeowners_tab():
    """Phase 9b: every homeowner account (read only), and a temporary password for a person who forgot theirs."""
    st.caption("Homeowners sign up themselves. If one forgets the password, give a temporary one here: they must change it at "
               "their next login. No password or hash is ever shown.")
    homeowners = accounts.homeowner_list()
    admin_today.table([{"ID": h["homeowner_id"], "Name": h["name"], "Email": h["email"], "City": h["city"],
                        "Must change the password": h["must_change"], "Signed up": friendly_time.sortable(h["created_at"])}
                       for h in homeowners], "homeowner_table")
    if homeowners:
        with st.form("homeowner_reset_form", clear_on_submit=True):
            people = {f"{h['name']} ({h['homeowner_id']})": h for h in homeowners}
            who = st.selectbox("Homeowner", list(people), index=None, placeholder="Choose a homeowner", key="reset_homeowner_pick")
            temp = st.text_input("Temporary password (typed here, never shown again)", type="password",
                                 key="reset_homeowner_pw", autocomplete="new-password")
            reset = st.form_submit_button("Give a temporary password", type="primary")
        show_told("homeowners_told")
        if reset and who is None:
            st.session_state.pop("reset_homeowner_pw", None)
            st.session_state["homeowners_told"] = (False, "Choose a homeowner first. Nothing was changed.")
            st.rerun()
        if reset:
            result = accounts.admin_reset_homeowner(people[who]["homeowner_id"], temp)
            st.session_state.pop("reset_homeowner_pw", None)
            st.session_state["homeowners_told"] = (result["ok"], f"{people[who]['name']} must change the temporary password "
                                               "at the next login." if result["ok"] else result["error"])
            st.rerun()
    st.divider()   # 25 December 2026: the switch moved here, so People keeps five tabs
    st.markdown("**New sign-ups**")
    admin_people.signup_switch_box()


def demo_tab():
    demo_date_panel()
    st.divider()
    reset_box()
    st.divider()
    outbox_box()


# Phase 13a: the tabs in groups, so nobody faces more than 5 choices (and 6 groups) at once. Each group is a tab; its
# tabs sit inside. A group with one tab has no inner row (UI task). "Accounts" is now five tabs in People (UI task). 27 December 2026:
# Projects is a group of its own, and Feedback is the fifth tab of Health.
GROUPS = {
    "Today": ("Overview", "Waiting", "Reports", "Usage"),
    "Projects": ("All projects", "Site visits"),
    "People": ("Architects", "New architects", "Look at an architect", "Homeowners", "Portfolios"),
    "Logs and records": ("Activity", "Records", "Notifications", "Data check"),
    "Health": ("Errors", "Chat steps", "MCP server", "Slack", "Feedback"),
    "Demo and about": ("Demo tools", "About this app"),
}


def show():
    admin_dashboard.look()
    with st.container(key="admin_panel"):
        _panel()


def _panel():
    st.title("Admin panel")
    st.caption("For the Build Smart team: everything that happened in the app, the records, the errors and the "
               "demo tools. Homeowners never see this screen.")
    bodies = {"Overview": overview_tab, "Waiting": admin_today.waiting_tab, "Usage": admin_today.usage_tab,
              "Reports": conduct_ui.tab,   # 27 December 2026: Report a problem, a warning, a block
              "All projects": admin_projects.projects_tab, "Site visits": admin_projects.visits_tab,
              "Architects": architects_tab, "Homeowners": homeowners_tab,   # phase 9b: logins and temporary passwords
              "New architects": admin_people.new_architects_box,   # who signed up and waits, and the add form of phase 13c
              "Look at an architect": admin_people.view_architect_box, "Portfolios": portfolio_ui.admin_list,   # 25 December 2026: view only
              "Activity": activity_tab, "Records": records_tab,
              "Notifications": notifications_tab,   # phase 9b-2: every notice, read only
              "Data check": data_check_tab, "Errors": errors_tab,
              "Chat steps": chat_steps_tab,   # phase 6 (UX2): the raw details of the homeowner chat
              "MCP server": server_tab,   # 26 December 2026
              "Slack": slack_ui.admin_tab,
              "Feedback": admin_feedback.feedback_tab,   # 👍 and 👎, corrections by code, the open problems
              "Demo tools": demo_tab,
              "About this app": about_tab}   # phase 6 (UX2): moved off the homeowner screen
    for group_tab, (group, names) in zip(st.tabs(list(GROUPS)), GROUPS.items()):
        with group_tab:
            places = dict(zip(names, st.tabs(list(names)) if len(names) > 1 else [st.container()]))
            # New architects runs first, so the lists in the other tabs already hold the new one in the same run
            for name in sorted(names, key=lambda n: n != "New architects"):
                with places[name]:
                    try:
                        bodies[name]()
                    except OSError as problem:   # one file that cannot be read stops its own tab, never the whole panel (VT8, 27 December 2026)
                        notices.error(f"This tab cannot be shown now, because a file cannot be read ({safe(str(problem))}). See the Data check tab.")
