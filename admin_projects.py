# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Projects in the admin panel (27 December 2026), after the Build Smart design: its projects, one project in full, and its
site visits. View only: nothing here changes a record, and every PDF opens in a window.

  projects_tab   number cards, a search and the status of a project, one card for each project. Open leads to one project in full: the two
                 people, cost and dates, the agreement, the drawings with every version, and every site visit with each changed time and
                 its report
  visits_tab     every site visit of every project in one place, with the same kind of search: who visits whom, how far it is, whether it took
                 place, and its whole report

The admin panel behind it looks at the login (admin_page.show runs only after access.gate); a PDF window looks at it again.
"""
import functools
from datetime import datetime

import streamlit as st

import access
import accounts
import drawings
import friendly_time
import notices
import pdf_window
import tools
import updates
import visit_report_ui
import new_time
import visit_time
import visit_time_ui
from markup import screen_text as plain

OPEN, SHOWN = "admin_project", 30
PROJECT_STATES = {"active": ("Active", "green"), "completed": ("Completed", "blue")}
DUE = "due"   # approved, its day has come, and there is no report yet: worked out from the records, never stored
VISIT_STATES = {   # status: (what the admin reads, the colour of its chip)
    "pending": ("Waits for the architect", "orange"), visit_time.SUGGESTED: ("Waits for the homeowner", "orange"), "approved": ("Visit ahead", "blue"),
    DUE: ("Report not sent yet", "orange"), "done": ("Done, report sent", "green"), "rejected": ("Rejected", "red"), visit_time.CANCELLED: ("Cancelled", "gray")}
DRAWING_STATES = {drawings.WAITING: ("Waits for the homeowner", "orange"), drawings.CHANGES: ("Changes asked", "orange"), drawings.APPROVED: ("Approved", "green")}
TINTS = {"blue": ("#F5F9FE", "#BAD5F8"), "green": ("#F1FAF3", "#B9E1C3"), "orange": ("#FFF8EC", "#F3D7A3"), "gray": ("#F7F8F9", "#DADDE1")}
STYLE = "<style>\n" + "\n".join(f'[class*="st-key-admin_number_{name}"] [data-testid="stMetric"] {{ background: {back}; border-color: {line}; }}'
                                for name, (back, line) in TINTS.items()) + '\n[class*="st-key-admin_number"] [data-testid="stMetricValue"] { font-size: 1.6rem; }\n</style>'


def badge(states: dict, status: str) -> str:
    label, colour = states.get(status, (status or "unknown", "gray"))
    return f":{colour}-badge[{plain(label)}]"


def number_cards(cards: list) -> None:
    """(label, number, colour) as tinted cards beside each other."""
    st.html(STYLE)
    for n, (column, (label, value, colour)) in enumerate(zip(st.columns(len(cards)), cards)):
        with column.container(key=f"admin_number_{colour}_{n}_{'_'.join(label.lower().split())}"):
            st.metric(label, value, border=True)


def _reset(*keys) -> None:
    for key in keys:
        st.session_state.pop(key, None)


def filters(place: str, states: dict) -> tuple[str, str]:
    """Search, status chips and Reset filter: (the words in small letters, the status or "")."""
    find, chips = f"admin_{place}_find", f"admin_{place}_state"
    left, right = st.columns([5, 1], vertical_alignment="bottom")
    words = left.text_input("Search", key=find, placeholder="A name, a city, a project or an ID").strip().casefold()
    names = {label: status for status, (label, _) in states.items()}
    picked = st.pills("Status", list(names), key=chips)
    right.button("Reset filter", key=f"admin_{place}_reset", icon=":material/filter_alt_off:", on_click=_reset, args=(find, chips),
                 disabled=not (words or picked), width="stretch")
    return words, names.get(picked, "")


def fits(words: str, *texts) -> bool:
    """Every word of the search is somewhere in these texts."""
    inside = " ".join(str(t or "") for t in texts).casefold()
    return all(word in inside for word in words.split())


def amount(value) -> str:
    try:
        return f"{int(float(value)):,}"
    except (TypeError, ValueError):
        return "not readable"


def state_of(project: dict) -> str:
    return "completed" if project["status"].startswith("complete") else project["status"]   # records.py knows both words


def read(*names) -> list | None:
    """These files, or None with a red line: an unread file is never shown as an empty one, and a row that cannot be read is told."""
    try:
        found = [tools.read_rows(name) for name in names]
    except OSError as problem:
        notices.error(plain(f"This cannot be shown now, because a file cannot be read ({problem}). See the Data check tab."))
        return None
    broken = [f"{name}: {len(rows.skipped)}" for name, rows in zip(names, found) if rows.skipped]
    if broken:
        notices.warning(plain(f"Rows that cannot be read are not in this list ({', '.join(broken)}). The Data check tab says what is wrong."))
    return found


# ---------- every project ----------
def projects_tab() -> None:
    if access.admin_here(st.session_state) is None:
        return
    found = read("projects.csv", "agreements.csv", "site_visits.csv", "site_visit_reports.csv", "drawings.csv")
    if found is None:
        return
    projects, agreements, visits, reports, _ = found
    chosen = next((p for p in projects if p["project_id"] == st.session_state.get(OPEN)), None)
    if chosen:
        return details(chosen, agreements, [v for v in visits if v["project_id"] == chosen["project_id"]], reports)
    active = [p for p in projects if state_of(p) == "active"]
    number_cards([("Active projects", len(active), "blue"),
                  ("Their cost in all (PKR)", amount(sum(tools.number(p, "final_cost_pkr", "projects.csv") or 0 for p in active)), "green"),
                  ("Visits ahead", sum(1 for v in visits if visit_state(v) == "approved"), "blue"),
                  ("Drawings that wait", sum(1 for r in drawings.newest_ones() if r["status"] != drawings.APPROVED), "orange")])
    words, state = filters("projects", PROJECT_STATES)
    shown = [p for p in projects if (not state or state_of(p) == state)
             and fits(words, *(p[k] for k in ("project_id", "title", "city", "homeowner_name", "architect", "homeowner_id", "architect_id")))]
    st.caption(f"{len(shown)} of {len(projects)} projects, the newest first. View only.")
    if not shown:
        st.caption("No project fits." if projects else "No project yet. One starts when a homeowner accepts an agreement.")
    for p in sorted(shown, key=lambda p: (p["started_on"], p["project_id"]), reverse=True)[:SHOWN]:
        with st.container(border=True, key=f"admin_project_card_{p['project_id']}"):
            left, right = st.columns([5, 1], vertical_alignment="center")
            left.markdown(f"**{plain(p['title'])}** {badge(PROJECT_STATES, state_of(p))}")
            left.caption(plain(f"{p['project_id']} · {p['homeowner_name']} with {p['architect']} · {p['city']} · {amount(p['final_cost_pkr'])} PKR · "
                               f"started {friendly_time.appointment(p['started_on'])}"))
            own = [v for v in visits if v["project_id"] == p["project_id"]]
            left.caption(_in_short(p, own))
            if right.button("Open", key=f"admin_open_{p['project_id']}", icon=":material/arrow_forward:", width="stretch"):
                st.session_state[OPEN] = p["project_id"]
                st.rerun()


def _stages_done(project: dict) -> int:
    return len({drawings.number(r, "stage") for r in drawings.of_project(project["project_id"]) if r["status"] == drawings.APPROVED})


def _in_short(project: dict, visits: list) -> str:
    """'2 of 4 drawing stages approved · next visit Sun, 27 Dec at 10:00 AM · 1 visit request waits'"""
    ahead = sorted((v for v in visits if v["status"] == "approved" and not tools.time_passed(v["date"], v["time"])),
                   key=lambda v: (v["date"], tools.slot_moment(v["date"], v["time"]) or datetime.max, v["visit_id"]))
    waits = sum(1 for v in visits if v["status"] in ("pending", visit_time.SUGGESTED))
    parts = [f"{_stages_done(project)} of {len(drawings.STAGES)} drawing stages approved"]
    parts += [f"next visit {friendly_time.appointment(ahead[0]['date'], ahead[0]['time'])}"] if ahead else []
    parts += [f"{waits} visit request{' waits' if waits == 1 else 's wait'}"] if waits else []
    return plain(" · ".join(parts))


# ---------- one project ----------
def details(p: dict, agreements: list, visits: list, reports: list) -> None:
    if st.button("All projects", key="admin_project_back", icon=":material/arrow_back:"):
        st.session_state.pop(OPEN, None)
        st.rerun()
    st.subheader(plain(p["title"]))
    st.markdown(f"{plain(p['project_id'])} · {plain(p['city'])} · started {plain(friendly_time.appointment(p['started_on']))} {badge(PROJECT_STATES, state_of(p))}")
    agreement = next((a for a in agreements if a["agreement_id"] == p["agreement_id"]), None)
    rows = drawings.of_project(p["project_id"])
    number_cards([("Cost (PKR)", amount(p["final_cost_pkr"]), "green"), ("Stages approved", f"{_stages_done(p)} of {len(drawings.STAGES)}", "blue"),
                  ("Site visits", len(visits), "blue"), ("Reports", sum(1 for r in reports if r["project_id"] == p["project_id"]), "blue")])
    left, right = st.columns(2)
    homes = {h["homeowner_id"]: h for h in accounts.homeowner_list()}
    with left.container(border=True, key="admin_box_people"):
        st.markdown("**The two people**")
        home = homes.get(p["homeowner_id"]) or {}
        st.caption("  \n".join(plain(line) for line in (f"Homeowner: {p['homeowner_name']} ({p['homeowner_id']})", home.get("email", ""), "") if line))
        st.caption(plain(f"Architect: {p['architect']} ({p['architect_id']})"))
    with right.container(border=True, key="admin_box_agreement"):
        st.markdown("**The agreement**")
        _agreement(agreement)
    st.markdown("#### Drawings")
    _drawings(rows, p)
    st.markdown("#### Site visits")
    if not visits:
        st.caption("No site visit yet.")
    opened = when_read()
    for v in newest_first(visits):
        visit_card(v, reports, opened, "project")


def _agreement(a: dict | None) -> None:
    if a is None:
        st.caption("Its record cannot be found. See the Data check tab.")
        return
    story = [f"sent {friendly_time.moment(a['sent_at'])}"] + [f"{word} {friendly_time.moment(a[key])}" for word, key in (
        ("opened", "delivered_at"), ({"accepted": "accepted", "rejected": "rejected"}.get(a["status"], "decided"), "decided_at")) if a.get(key)]
    st.caption(plain(f"{a['agreement_id']}: {', '.join(story)}. Timeline: {a['timeline']}."))
    if a.get("note"):
        st.caption(plain(f"The architect's note: {a['note']}"))
    if tools.pdf_file(a["pdf_file"]) is None:
        st.caption("The PDF is not on this computer.")
    elif st.button("View agreement", key=f"admin_agreement_{a['agreement_id']}", icon=":material/visibility:"):
        pdf_window.show(f"Agreement {a['agreement_id']}: {a['project_title']}", functools.partial(visit_report_ui.pdf_bytes, a["pdf_file"]),
                        a["pdf_file"].rsplit("/", 1)[-1])


def _drawings(rows: list, project: dict) -> None:
    asked = drawings.open_request(project["project_id"], drawings.open_stage(project["project_id"]))
    if asked:
        st.caption(plain(f"Asked for on {friendly_time.moment(asked['sent_at'])}: “{asked['words']}”"
                         + (f" The architect named {friendly_time.appointment(asked['day'])}." if asked["day"] else " No day named yet.")))
    if not rows:
        st.caption("No drawing yet.")
    for row in rows:
        with st.container(border=True, key=f"admin_box_{row['drawing_id']}"):
            left, right = st.columns([5, 1], vertical_alignment="center")
            old = "" if drawings.is_newest(row) else " :gray-badge[Old version]"
            left.markdown(f"**Stage {drawings.number(row, 'stage')}, {plain(drawings.stage_name(row['stage']))}:** {plain(row['title'])}, version "
                          f"{drawings.number(row, 'version')} {badge(DRAWING_STATES, row['status'])}{old}")
            dates = [f"{word} {friendly_time.moment(row[key])}" for word, key in (("sent", "sent_at"), ("opened", "opened_at"), (
                "approved" if row["status"] == drawings.APPROVED else "changes asked", "decided_at")) if row.get(key)]
            left.caption(plain(", ".join(dates) + (f". Note: {row['note']}" if row["note"] else "")))
            wishes = drawings.listed(row, "changes")
            if wishes:
                left.caption("  \n".join(f"{n}. {plain(wish)}" for n, wish in enumerate(wishes, 1)))
            if right.button("View", key=f"admin_drawing_{row['drawing_id']}", icon=":material/visibility:", width="stretch"):
                pdf_window.show(f"{row['title']}, version {row['version']}", functools.partial(drawings.pdf, row["drawing_id"], accounts.current()),
                                drawings.file_name(row))


# ---------- the site visits ----------
def newest_first(visits: list) -> list:
    return sorted(visits, key=lambda v: (tools.slot_moment(v["date"], v["time"]) or tools.slot_moment("2000-01-01", "09:00 AM"), v["visit_id"]), reverse=True)


def visit_state(v: dict) -> str:
    return DUE if v["status"] == "approved" and visit_report_ui.day_has_come(v) else v["status"]


def when_read() -> dict:
    """{report ID: "Read: Sun, 8 Nov, 4:00 PM" or "Not read yet"}, from the update that each sent report brought to its homeowner. A report
    without such an update (the first demo reports) is not in it, and with a held file nothing is said instead of something wrong."""
    try:
        lines = [r for r in tools.read_rows("notifications.csv") if r.get("event") == "report_sent" and r.get("to_role") == "homeowner"]
    except OSError:
        return {}
    return {updates.values_of(r).get("rid", ""): f"Read: {friendly_time.moment(r['seen_at'])}" if (r.get("seen_at") or "").strip() else "Not read yet" for r in lines}


def visit_card(v: dict, reports: list, opened: dict, place: str, title: str = "") -> None:
    """One site visit with its whole story: who with whom, how far it is, what was asked, every other time that was given, and the report.
    opened: when_read()."""
    with st.container(border=True, key=f"admin_visit_{place}_{v['visit_id']}"):
        report = next((r for r in reports if r["visit_id"] == v["visit_id"]), None)
        st.markdown(f"**{plain(v['homeowner_name'])} with {plain(v['architect'])}** {badge(VISIT_STATES, visit_state(v))}")
        st.caption(plain(f"{v['visit_id']}" + (f" · {title}" if title else "") + f" · Purpose: {v['purpose']}" + (f" · Note: {v['notes']}" if v.get("notes") else "")))
        visit_report_ui.steps(v)
        when = friendly_time.appointment(v["date"], v["time"])
        answered = {"rejected": "Rejected", visit_time.CANCELLED: "Cancelled", visit_time.SUGGESTED: "Another time suggested"}.get(v["status"], "Approved")
        story = [f"Requested: {friendly_time.moment(v['created_at'])}"] + ([f"{answered}: {friendly_time.moment(v['replied_at'])}"] if v.get("replied_at") else [])
        if report is None:
            day = {"pending": "Asked for", visit_time.SUGGESTED: "Suggested", "approved": "Planned"}.get(v["status"], "It was for")
            story.append(f"{day}: {when}, {friendly_time.hours(v['duration_hours'])}")
        else:   # the day on which the architect was there, by their own word; the time of day is not known
            story += [f"Visit: {friendly_time.appointment(report['inspection_date'] or v['date'])}", f"Report {report['report_id']} sent: "
                      f"{friendly_time.appointment(report['submitted_on'])}", opened.get(report["report_id"], "")]
        st.markdown(plain(" · ".join(part for part in story if part)))
        visit_time_ui.told_so_far(v, v["architect"])
        wish = new_time.of(new_time.VISIT, v["visit_id"]) if v["status"] == "approved" else None   # 31 December 2026
        if wish:
            when = friendly_time.appointment(wish["to_date"], wish["to_time"])
            st.markdown(f":orange[{plain(v['homeowner_name'])} asks for another time: {plain(when)}. {plain(v['architect'])} answers it{'' if new_time.late(wish) else '; until then the planned time stays'}.]")
        if visit_state(v) == DUE:
            st.markdown(f":orange[The day of the visit has come. {plain(v['architect'])} has not sent the report yet.]")
        if report is not None:
            photos = tools.number(report, "photos", "site_visit_reports.csv", whole=True) or 0
            st.markdown(f"{plain(report['report_type'] or 'Site Visit')} · {visit_report_ui.facts(report, v)} · "
                        f"{photos} photo{'' if photos == 1 else 's'}")
            for label, text in (("What the architect found", report.get("observations")), ("What to do next", report.get("next_steps"))):
                if text:
                    st.caption(f"**{label}:** {plain(text)}")
            visit_report_ui.view_and_download(report, f"admin_{place}")


def visits_tab() -> None:
    if access.admin_here(st.session_state) is None:
        return
    found = read("site_visits.csv", "projects.csv", "site_visit_reports.csv", visit_time.FILE)
    if found is None:
        return
    visits, projects, reports, _ = found
    titles = {p["project_id"]: p["title"] for p in projects}
    many = lambda *states: sum(1 for v in visits if visit_state(v) in states)   # noqa: E731
    number_cards([("Wait for an answer", many("pending", visit_time.SUGGESTED), "orange"), ("Visits ahead", many("approved"), "blue"),
                  ("Report not sent yet", many(DUE), "orange"), ("Done, report sent", many("done"), "green")])
    words, state = filters("visits", VISIT_STATES)
    shown = [v for v in visits if (not state or visit_state(v) == state)
             and fits(words, v["visit_id"], v["homeowner_name"], v["architect"], v["purpose"], v["project_id"], titles.get(v["project_id"]), v["date"])]
    st.caption(f"{len(shown)} of {len(visits)} site visits, the newest day first. View only: the architect and the homeowner settle a visit, its day and "
               "its report themselves. A late one can get a reminder in the Waiting tab.")
    if not shown:
        st.caption("No site visit fits." if visits else "No site visit yet.")
    opened = when_read()
    for v in newest_first(shown)[:SHOWN]:
        visit_card(v, reports, opened, "all", titles.get(v["project_id"], v["project_id"]))
    if len(shown) > SHOWN:
        st.caption(f"The newest {SHOWN} are shown. Use the search for the others.")
