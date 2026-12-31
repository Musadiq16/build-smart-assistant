# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
A site visit on the architect's page after its approval, and its report (27 December 2026, made anew on 30 December 2026).

  card(...)      an approved visit on its card: when it is planned, and one clear button, Create site visit report. The form opens on the same
                 card in three parts: the visit, what you found, photos
  check(...)     before anything is sent, the architect looks at the PDF exactly as the homeowner gets it, and then sends it or changes something
  sent(...)      the same card when the report is out
  tab(...)       the Site visit reports tab, as in the design's Report Management: the visits that wait for a report with Create site visit
                 report, the drafts, and the reports that were sent
  steps(...)     the four steps of a visit in one line, the same for the architect and the admin

Writing a report belongs to the architect of that visit, who also says on which day they were there. The homeowner reads the sent PDF, and the
admin can only look. This file only draws. The rules are in architect.py (submit_report) and report_drafts.py.
"""
import functools
from datetime import date

import streamlit as st

import access
import accounts
import architect
import cards
import friendly_time
import notices
import pdf_window
import report_drafts
import tools
import visit_time
import visit_time_ui
from markup import screen_text as plain

UPLOAD_MB = architect.MAX_PDF_BYTES // (1024 * 1024)
OPEN = "report_open"      # the visits whose form stands open: a second one does not close the first, whose words are not saved yet
ROUND = "report_round"    # {visit: number}: after a saved draft its upload box starts empty, because the photos stand above it
CHECK = "report_check"    # {"visit", "pdf", "draft"}: the report whose PDF the architect looks at before it is sent
SEND = "report_send"      # the draft that was looked at and is sent in the next run of the page: a window runs without the login and the date of the page
STEPS = ("Request", "Approved", "Visit and report", "Report sent")


def steps(v: dict) -> None:
    """Where a visit stands."""
    cards.way(STEPS, {"pending": 0, visit_time.SUGGESTED: 0, "approved": 2, "done": 4}.get(v["status"], 0),
              {"rejected": "Rejected", visit_time.CANCELLED: "Cancelled"}.get(v["status"], ""))


def day_has_come(v: dict) -> bool:
    start = tools.slot_moment(v["date"], v["time"])   # None for a date that cannot be read: the Data check names it, the page goes on
    return bool(start and start.date() <= tools.today())


def open_form(vid: str, there: bool = True) -> None:
    """The form of this visit stands open, or it does not. The forms of other visits stay as they are."""
    now = set(st.session_state.get(OPEN) or ())
    st.session_state[OPEN] = now | {vid} if there else now - {vid}


# ---------- an approved visit ----------
def card(name: str, v: dict, tell, change_date) -> None:
    """The part of the card that begins with the approval. tell(result): what the card says in the next run. change_date(): the button and
    the form for another date (visit_time_ui.form)."""
    ss, vid, draft = st.session_state, v["visit_id"], report_drafts.of(v["visit_id"])
    if vid in (ss.get(OPEN) or ()):
        if (ss.get(SEND) or {}).get("visit_id") == vid:
            with st.spinner("Sending the report…"):   # so nobody presses twice
                result = _send(name, vid, ss.pop(SEND))
            if result.get("ok"):
                open_form(vid, False)
            tell(result)
        _form(name, v, draft, tell)
        if (ss.get(CHECK) or {}).get("visit") == vid:
            check(v, ss.pop(CHECK))
        return
    if visit_time_ui.is_open(vid):   # a new date is being chosen: no words about the report, and one blue button on a card, not two
        change_date()
        return
    who = plain(v["homeowner_name"])
    if draft:
        st.markdown(f"Your draft was saved: {friendly_time.moment(draft['saved_at'])}. Only you can see it.")
    elif day_has_come(v):
        st.markdown(f"The day of the visit has come. {who} waits for your report.")
    else:
        st.markdown("When you have been at the site, create the report here.")
    left, right = st.columns(2)
    if left.button("Go on with the report" if draft else "Create site visit report", key=f"report_create_{vid}", type="primary", icon=":material/edit_note:",
                   width="stretch"):
        open_form(vid)
        st.rerun()
    with right:
        change_date()


@st.cache_data(max_entries=24, show_spinner=False)
def _small(path: str, changed: float) -> bytes:
    """A photo as the PDF shows it. changed: another photo in the same place is drawn again."""
    import report_pdf   # only here, so the page itself never loads the PDF library
    from pathlib import Path
    return report_pdf.cover(Path(path)).getvalue()


def _photos_of(draft: dict | None) -> list:
    """The photos of the draft, each with a tick. Returns the ones that stay."""
    files, kept = report_drafts.photos(draft), []
    for column, path in zip([*st.columns(3), *st.columns(3)] if len(files) > 3 else st.columns(3) if files else [], files):
        try:
            column.image(_small(str(path), path.stat().st_mtime), width="stretch", alt=f"Photo {path.name}")
        except Exception:  # noqa: BLE001  (a photo that cannot be drawn: its name stands there, and it can still be taken out)
            column.caption(path.name)
        if column.checkbox("Use this photo", value=True, key=f"r_keep_{path.name}"):
            kept.append(path)
    return kept


def _place(options: list, value, usual: int) -> int:
    return options.index(value) if value in options else usual


HOURS = [f"{half / 2:g}" for half in range(tools.MIN_HOURS * 2, tools.MAX_HOURS * 2 + 1)]   # "1", "1.5" ... "4"


def _when(v: dict, was: dict) -> tuple[str, str]:
    """The two fields for the day and the duration. The architect decides both: the plan, or today when the plan is still ahead, only
    stands there first. A day that is still to come cannot be chosen."""
    first, last = architect.visit_days(v)
    try:
        usual = date.fromisoformat(was.get("inspection_date") or v["date"])
    except ValueError:
        usual = last
    left, right = st.columns(2)
    # today in the key: after midnight, or when the demo date moves, the field starts again inside its new limits
    day = left.date_input("Day on which you were there", value=usual if first <= usual <= last else last, min_value=first, max_value=last,
                          format="DD/MM/YYYY", key=f"r_day_{v['visit_id']}_{last.isoformat()}")
    hours = right.selectbox("Duration", HOURS, index=_place(HOURS, was.get("duration_hours") or v["duration_hours"], HOURS.index("2")),
                            format_func=friendly_time.hours, key=f"r_hours_{v['visit_id']}")
    st.caption(f"Planned: {friendly_time.appointment(v['date'], v['time'])}, {friendly_time.hours(v['duration_hours'], unread=plain)}. It can be another day.")
    return day.isoformat() if day else "", hours


def _part(number: int, title: str, vid: str):
    """One part of the form, with its number (card_look.py draws the number in a circle and a line above the part)."""
    box = st.container(key=f"report_part{number}_{vid}")
    box.markdown(f":blue-badge[{number}] **{title}**")
    return box


def _form(name: str, v: dict, draft: dict | None, tell) -> None:
    """The report in the order of the visit: when you were there, what you found and what comes next, your photos."""
    ss, vid, was, before = st.session_state, v["visit_id"], draft or {}, architect.last_report(v) or {}
    with st.form(f"report_{vid}", border=False):
        with _part(1, "The visit", vid):
            day, hours = _when(v, was)
        with _part(2, "What you found", vid):
            left, right = st.columns(2)
            kind = left.selectbox("Report type", architect.REPORT_TYPES, index=_place(architect.REPORT_TYPES, was.get("report_type"), 0),
                                  key=f"r_type_{vid}")
            phase = right.selectbox("Phase", architect.PHASES, index=_place(architect.PHASES, was.get("phase") or before.get("phase"), 3), key=f"r_phase_{vid}")
            done = was.get("completed_work_pct") or before.get("completed_work_pct") or "0"
            left, right = st.columns(2, vertical_alignment="bottom")
            pct = left.number_input("Completed work (%)", 0, 100, min(int(done), 100) if done.isdecimal() else 0, step=5, key=f"r_pct_{vid}")
            if before.get("completed_work_pct"):
                right.caption(f"In your last report, {friendly_time.appointment(before['inspection_date'] or before['submitted_on'])}: "
                              f"{plain(before['completed_work_pct'])}%, {plain(before['phase'])}.")
            notes = st.text_area("Observation and notes", value=was.get("observations", ""), max_chars=architect.MAX_NOTE,
                                 key=f"r_notes_{vid}", placeholder="What you checked, measured and corrected on site.")
            after = st.text_area("What to do next (optional)", value=was.get("next_steps", ""), max_chars=architect.MAX_NOTE, key=f"r_next_{vid}", height=68,
                                 placeholder=f"What {v['homeowner_name']} or the builder has to do now, for example: keep the columns wet for 7 days.")
        with _part(3, "Photos", vid):
            kept = _photos_of(draft)
            new = st.file_uploader(f"Site photos (up to {architect.MAX_PHOTOS})", type=["jpg", "jpeg", "png"], accept_multiple_files=True,
                                   key=f"r_photos_{vid}_{(ss.get(ROUND) or {}).get(vid, 0)}", max_upload_size=UPLOAD_MB)
        with st.container(horizontal=True):
            look = st.form_submit_button("Check the report", icon=":material/visibility:", type="primary")
            keep = st.form_submit_button("Save draft", icon=":material/save:")
            back = st.form_submit_button("Go back", icon=":material/arrow_back:")
        st.caption(f"Nothing is sent yet. Next you see the PDF as {plain(v['homeowner_name'])} gets it.")
    if not (look or keep or back):
        return
    added = [(f.name, f.getvalue()) for f in new or []]
    written = bool(architect.one_line(notes) or architect.one_line(after) or added)
    pdf = b""
    if look:
        with st.spinner("Making the PDF…"):   # so nobody presses twice
            made = architect.preview_report(name, vid, kind, pct, phase, notes, [(p.name, p.read_bytes()) for p in kept] + added, day, hours, after)
        if not made.get("ok"):
            tell(made)
        pdf = made["pdf"]
    result = {"ok": True}
    if look or keep or written or draft:   # Go back keeps what was written, too
        with st.spinner("Saving the draft…"):
            result = report_drafts.save(name, vid, kind, pct, phase, notes, [p.name for p in kept], added, day, hours, after)
        if not result.get("ok"):
            tell(result)
        ss[ROUND] = {**(ss.get(ROUND) or {}), vid: (ss.get(ROUND) or {}).get(vid, 0) + 1}
    if look:
        ss[CHECK] = {"visit": vid, "pdf": pdf, "draft": report_drafts.of(vid)}
        st.rerun()
    open_form(vid, False)
    if keep:
        tell(result)
    st.rerun()


# ---------- before it is sent ----------
def check(v: dict, looked_at: dict) -> None:
    """The PDF in a window, with Send and Change something. What is sent is the draft that was looked at, and nothing else."""
    me, vid, who, saved, before = accounts.current(), v["visit_id"], plain(v["homeowner_name"]), looked_at["draft"] or {}, architect.last_report(v) or {}

    def body():
        ss = st.session_state
        ss[pdf_window.OPEN] = True
        if me is None or not access.still_open(ss, me):   # logged out or locked meanwhile
            st.rerun(scope="app")
        st.markdown(f"This is what {who} gets. Nothing is sent yet.")
        if _number(saved.get("completed_work_pct")) < _number(before.get("completed_work_pct")):
            notices.warning(f"{saved['completed_work_pct']}% is less than in your last report ({before['completed_work_pct']}%).")
        st.pdf(looked_at["pdf"], height=400, alt=f"Site visit report for {v['homeowner_name']}")
        left, right = st.columns(2)
        if left.button(f"Send to {who}", key=f"report_send_{vid}", type="primary", icon=":material/send:", width="stretch"):
            ss[SEND] = saved
            st.rerun()
        if right.button("Change something", key=f"report_change_{vid}", icon=":material/edit:", width="stretch"):
            st.rerun()
    st.dialog("Check the report", width="large", icon=":material/visibility:", on_dismiss="rerun")(body)()


def _number(text) -> int:
    return int(text) if str(text or "").isdecimal() else 0


def _send(name: str, vid: str, looked_at: dict) -> dict:
    draft = report_drafts.of(vid)
    if not looked_at or draft != looked_at:   # changed or sent in another tab meanwhile
        return tools.error("The draft of this report changed meanwhile. Nothing was sent. Please check it again.")
    try:
        photos = [(p.name, p.read_bytes()) for p in report_drafts.photos(draft)]
    except OSError:
        return tools.error("A photo of this report cannot be read now. Nothing was sent. Please try again in a moment.")
    return architect.submit_report(name, vid, draft["report_type"], draft["completed_work_pct"], draft["phase"], draft["observations"], photos,
                                   draft["inspection_date"], draft["duration_hours"], draft["next_steps"])


# ---------- a sent report ----------
def pdf_bytes(relative: str) -> bytes:
    path = tools.pdf_file(relative)
    if path is None:
        raise OSError(f"{relative} is not there")
    return path.read_bytes()


def view_and_download(r: dict, place: str) -> None:
    """The two buttons of a sent report, for its architect and for the admin."""
    if tools.pdf_file(r["pdf_file"]) is None:
        st.caption("The PDF is not on this computer.")
        return
    load, name = pdf_window.own_file(functools.partial(pdf_bytes, r["pdf_file"])), r["pdf_file"].rsplit("/", 1)[-1]
    with st.container(horizontal=True, gap="small"):
        if st.button("View report", key=f"report_view_{place}_{r['report_id']}", icon=":material/visibility:"):
            pdf_window.show(f"Site visit report {r['report_id']}, {friendly_time.appointment(r['inspection_date'])}", load, name, dialog="Site visit report")
        st.download_button("Download", data=load, file_name=name, mime="application/pdf", icon=":material/download:",
                           on_click="ignore", key=f"report_pdf_{place}_{r['report_id']}")


def facts(r: dict, v: dict, day: str = "") -> str:
    """'Sun, 8 Nov · 2 hours · Phase: Plinth · 12% of the work is done'. Without a day where the day stands on the card already."""
    parts = [friendly_time.appointment(day) if day else "", friendly_time.hours(r.get("duration_hours") or v.get("duration_hours"), unread=plain)]
    parts += [f"Phase: {plain(r['phase'])}"] if r.get("phase") else []
    parts += [f"{plain(r['completed_work_pct'])}% of the work is done"] if r.get("completed_work_pct") else []
    return " · ".join(p for p in parts if p)


def report_of(vid: str) -> dict | None:
    return next((r for r in tools.read_rows("site_visit_reports.csv") if r["visit_id"] == vid), None)


def sent(v: dict) -> None:
    """The card of a visit whose report went out a moment ago. After that it stands on the Site visit reports tab."""
    r = report_of(v["visit_id"])
    if r is not None:
        view_and_download(r, "card")


# ---------- the list ----------
def tab(me, go_on) -> None:
    """Site visit reports of this architect. go_on(visit): leads to the form of that visit on the Requests tab."""
    visits = {v["visit_id"]: v for v in tools.read_rows("site_visits.csv") if v.get("architect_id") == me.id}
    titles = {p["project_id"]: p["title"] for p in tools.read_rows("projects.csv") if p.get("architect_id") == me.id}
    written = [r for r in tools.read_rows("site_visit_reports.csv") if r.get("architect_id") == me.id]
    drafts, done = report_drafts.mine(), {r["visit_id"] for r in written}
    open_ones = sorted((v for v in visits.values() if v["status"] == "approved" and v["visit_id"] not in done), key=lambda v: (v["date"], v["visit_id"]))
    for column, (label, number) in zip(st.columns(3), (("Reports sent", len(written)), ("To write", len(open_ones)),
                                                       ("Drafts", sum(1 for v in open_ones if v["visit_id"] in drafts)))):
        column.metric(label, number, border=True)
    if not written and not open_ones:
        st.caption("No report yet. When you have approved a site visit, you create its report here or under Requests.")
    for v in open_ones:
        vid, draft = v["visit_id"], drafts.get(v["visit_id"])
        with st.container(border=True, key=f"workcard_{'draft' if draft else 'to_write'}_{vid}"):
            st.markdown(f"**{plain(v['homeowner_name'])} · {plain(v['purpose'])}**" + (" :orange-badge[Draft]" if draft else ""))
            st.caption(f"Visit {plain(vid)} · Planned: {friendly_time.appointment(v['date'], v['time'])}, {friendly_time.hours(v['duration_hours'], unread=plain)}"
                       + (f" · Draft saved: {friendly_time.moment(draft['saved_at'])}" if draft else ""))
            if st.button("Go on with the report" if draft else "Create site visit report", key=f"report_go_on_{vid}", icon=":material/edit_note:",
                         type="primary" if draft or day_has_come(v) else "secondary"):
                go_on(vid)
    for r in sorted(written, key=lambda r: (r["submitted_on"], r["report_id"]), reverse=True):
        v = visits.get(r["visit_id"]) or {}
        with st.container(border=True, key=f"workcard_sent_{r['report_id']}"):
            st.markdown(f"**{plain(r['report_type'] or 'Site Visit')}** :green-badge[Sent]")
            st.caption(facts(r, v, r["inspection_date"] or v.get("date", "")))
            project = titles.get(r["project_id"], "")
            st.caption(f"{plain(v.get('homeowner_name', ''))}" + (f" · {plain(project)}" if project else "")
                       + f" · Report {plain(r['report_id'])}, sent {friendly_time.appointment(r['submitted_on'])}")
            view_and_download(r, "mine")
