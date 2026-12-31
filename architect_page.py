# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Build Smart: the architect side of the demo screen. No AI on this page.

Here the architect works: accepts or
rejects consultation and hire requests, sends the agreement, approves
or rejects site visit requests and sends visit reports.
The agent is only the homeowner's assistant, so this page plays the architect for the demo.
Every button runs fixed rules in Python (architect.py) and writes the same records the agent
reads, so a request made in the chat can be answered here and the answer shows in the chat.

app.py shows this page when "Architect side (demo)" is chosen in the side panel.
For the offline test it also runs alone: uv run streamlit run architect_page.py --server.address 127.0.0.1

Version 7: a site visit request also reaches the architect by email (email_approval.py). Each
request here shows how its email went, with the email's own buttons for the demo, and
show_approval() is the page those buttons open: it shows the request and asks to confirm.
"""
import functools
import re

import streamlit as st

import access
import accounts
import activity
import architect
import card_look   # 29 December 2026: the gray page behind the cards
import cards   # UI part 1: the decision card
import drawing_ui   # 27 December 2026: the drawings of each project
import email_approval
import friendly_time   # UI task: dates as people say them, only on the screen
import notices   # phase 6: one style for messages
import open_update   # class of 24 December 2026: Open on an update
import portfolio_ui
import report_drafts
import tools
import updates
import updates_ui   # phase 9b-2: the Notifications box at the top
import visit_report_ui   # 27 December 2026: the report with its draft, and the list of reports
import visit_time
import visit_time_ui   # 27 December 2026: another time for a site visit
import new_time   # 31 December 2026: another time that a homeowner asks for
from markup import screen_text as plain   # phase 5, part 3: stored text is shown as typed, never as Markdown

PASSED_VISIT = "The visit date has passed, so it cannot be approved. Suggest another time, or reject it."   # phase 9c, 27 December 2026
PASSED_MEETING = "The meeting time has passed. Reject it, and the homeowner can ask for a new time."   # phase 9c

# The failed one is orange, so it stands out from the grey lines around it.
EMAIL_LINE = {
    "sent": ":material/mark_email_read: Email sent to {to} ({created_at}), with Approve and Reject buttons. The first "
            "answer, here or in the email, counts.",
    "outbox": ":material/outbox: Email kept in the outbox ({created_at}): this demo has no email account yet. Its "
              "buttons are below. The first answer, here or there, counts.",
    "failed": ":orange[:material/warning: The email could not be sent] ({problem}). It is kept in the outbox; answer here.",
}

UPLOAD_MB = architect.MAX_PDF_BYTES // (1024 * 1024)   # the server takes 30 MB for a portfolio; these boxes take 10

BUILDINGS = {"house": "New house", "commercial": "Commercial building (shops, offices)",
             "renovation": "Renovation or interior work"}


TABS = ["Requests", "Drawings", "Site visit reports", "My portfolio"]   # Drawings has a red number behind it (tab_names)
# Open brings the record into view: fixed text, nothing from a person; it runs once for each new number (like app.FOLLOW).
BRING = ("<script>/*%s*/(()=>{const next=requestAnimationFrame;next(()=>next(()=>{const e=document.querySelector('.st-key-opened_record');"
         "if(e){e.style.scrollMarginTop='5rem';e.scrollIntoView({block:'start'})}}))})()</script>")


# 30 December 2026: a card stays where it is after a press. Before, an answered request left its section, the next one moved up, and its own
# Approve button came under the mouse: a second press answered another person.
SAID = "architect_said"           # (the record, what its last button did): said on the card of that record
ANSWERED = "architect_answered"   # {section: the requests that were answered since this tab was opened, as short cards in their old place}
PLACES = "architect_visits"       # {visit: its place}: a visit keeps it from the request to the report
REJECTS = "architect_rejects"     # the request for which Reject was pressed: asked once more, on its card


def flash(result: dict):
    """Keep the result of a button for the next run of the page, then show it at the top."""
    st.session_state.architect_flash = result
    st.rerun()


def tell_on(record: str):
    """tell(result) for the card of this record: the card says it, in the next run."""
    def tell(result: dict):
        st.session_state[SAID] = (record, result)
        st.rerun()
    return tell


def said_on(record: str):
    """What the last button on this card did, or why it did nothing."""
    said = st.session_state.get(SAID)
    if said and said[0] == record:
        st.session_state.pop(SAID)
        show_result(said[1])


def is_opened(record: str) -> bool:
    """Open on an update brought this record to the top of the tab. There it stands with its next step, also after an answer."""
    opened = st.session_state.get("architect_open")
    return bool(opened) and opened[1] == record


def answer(section: str, place: int, record: str, title: str, result: dict):
    """After a button that closes a request. It worked: a short card says so in the same place. It did not: the card says why."""
    if not result.get("ok"):
        tell_on(record)(result)
    if is_opened(record):
        flash(result)
    before = st.session_state.setdefault(ANSWERED, {}).get(section, [])
    st.session_state[ANSWERED][section] = [one for one in before if one["record"] != record] + [   # a second agreement for one request: one card
        {"section": section, "place": place, "record": record, "title": title, "result": result, "new": True}]
    st.rerun()


def in_place(section: str, items: list[dict], key: str) -> list[dict]:
    """The requests of a section and the short cards of the ones that were answered, each where it stood."""
    rows, there = list(items), {item[key] for item in items}
    for one in sorted((one for one in st.session_state.get(ANSWERED, {}).get(section, []) if one["record"] not in there), key=lambda one: one["place"]):
        rows.insert(min(one["place"], len(rows)), one)
    return rows


def answered_card(one: dict):
    # the section in the key: a hire request that was accepted here and the agreement for it are two cards of one record
    with st.container(border=True, key=f"workcard_answered_{one['section']}_{one['record']}"):
        st.markdown(f"**{plain(one['title'])}**")
        show_result(one["result"], toast=one.pop("new", False))


def open_from_update(me, notification_id: str):
    """Open on an update of this architect (updates_ui.py has just checked that the login is still open): the section with that
    record comes first on the Requests tab. The page itself reads the record again and shows only this architect's own."""
    ss = st.session_state
    line = open_update.line_of(me, notification_id)
    if line and open_update.place(line):
        updates.mark_read(me, notification_id)
        of = open_update.drawing_of(me, *open_update.place(line))
        if of is not None:   # a drawing, or the request for one: its project on the Drawings tab
            drawing_ui.open_for_architect(*of)
            ss["architect_tab_next"] = TABS[1]
            st.rerun()
        ss["architect_open"], ss["architect_open_from"] = open_update.place(line), "your update"
        ss["architect_opens"] = ss.get("architect_opens", 0) + 1
        ss["architect_tab_next"] = TABS[0]
    st.rerun()


def show_result(result: dict, toast: bool = True):
    """What a button did, or why it did nothing, with its dates as people say them, and its first sentence as a toast (30 December 2026)."""
    done = result.get("ok")
    words = plain(friendly_time.in_text(result["message"] if done else "Not done: " + result["error"]))
    (notices.success if done else notices.error)(words)
    if toast:
        st.toast(re.split(r"(?<=[^.]{3}\.) ", words, maxsplit=1)[0], icon=":material/check_circle:" if done else ":material/error:", duration="long")


def show_flash():
    result = st.session_state.pop("architect_flash", None)
    if result:
        show_result(result)


def item_box(title: str, lines: list[str], record: str):
    """One request as a card (card_look.py). record: its number, for the key of the card."""
    box = st.container(border=True, key=f"workcard_{record}")
    box.markdown(f"**{plain(title)}**")
    for line in lines:
        if line:
            box.caption(plain(line))
    with box:
        said_on(record)
    return box


def answer_buttons(box, yes: str, yes_key: str, no_key: str, passed: bool = False, why_key: str = "") -> tuple[str, str]:
    """
    Accept (the main button) and Reject side by side, also on a phone. A request whose time has passed has only Reject
    (phase 9c). Reject asks once more, and only there it has the field for a reason (why_key), so nobody takes that field for a part of
    Accept. Returns ("yes" or "no" for what was decided, or "", the reason).
    """
    if st.session_state.get(REJECTS) == no_key:
        box.markdown("**Reject this request?**")
        reason = box.text_input("Reason (optional, the homeowner reads it)", max_chars=200, key=why_key) if why_key else ""
        left, right = box.columns(2, wrap=False)
        if left.button("Yes, reject it", key=f"{no_key}_yes", icon=":material/close:", type="primary", width="stretch"):
            st.session_state.pop(REJECTS, None)
            return "no", reason
        if right.button("Go back", key=f"{no_key}_back", icon=":material/arrow_back:", width="stretch"):
            st.session_state.pop(REJECTS, None)
            st.rerun()
        return "", ""
    left, right = box.columns(2, wrap=False)
    if not passed and left.button(yes, key=yes_key, icon=":material/check:", type="primary", width="stretch"):
        return "yes", ""
    if (left if passed else right).button("Reject", key=no_key, icon=":material/close:", width="stretch"):
        st.session_state[REJECTS] = no_key
        st.rerun()
    return "", ""


def consultations_section(name: str, items: list[dict]):
    st.subheader(f"Consultation requests ({len(items)})")
    for place, c in enumerate(in_place("consultations", items, "consultation_id")):
        if "result" in c:
            answered_card(c)
            continue
        cid = c["consultation_id"]
        box = item_box(f"{cid} · {c['homeowner_name']} · {friendly_time.appointment(c['date'], c['time'])}",
                       [f"Message: {c['message']}" if c["message"] else "", f"Sent: {friendly_time.moment(c['created_at'])}"], cid)
        passed = tools.is_past(c["date"], c["time"])   # phase 9c: answer_consultation refuses to accept it then
        if passed:
            box.caption(PASSED_MEETING)
        pressed, _ = answer_buttons(box, "Accept", f"c_ok_{cid}", f"c_no_{cid}", passed)
        if pressed:
            answer("consultations", place, cid, f"{cid} · {c['homeowner_name']}",
                   architect.answer_consultation(name, cid, "accept" if pressed == "yes" else "reject"))


def meeting_can_be_confirmed(c: dict) -> bool:
    return tools.is_past(c["date"], c["time"])


def meetings_section(name: str, items: list[dict]):
    """
    Phase 9a: accepted consultations with no confirmation yet. Meeting held can be pressed only from the meeting's start
    time (app time). A press first asks once to confirm, so a wrong click on another row cannot open hiring.
    """
    st.subheader(f"Meetings to confirm ({len(items)})")
    st.caption("You have met the homeowner? Then press Meeting held. Only your confirmation opens hiring for them.")
    for place, c in enumerate(in_place("meetings", items, "consultation_id")):
        if "result" in c:
            answered_card(c)
            continue
        cid, when = c["consultation_id"], friendly_time.appointment(c["date"], c["time"])
        box = item_box(f"{cid} · {c['homeowner_name']} · {when}", [f"Message: {c['message']}" if c["message"] else "", new_time_note(new_time.MEETING, cid)], cid)
        if not meeting_can_be_confirmed(c):   # opened from an update before its time
            box.caption(plain(f"Meeting held opens at the meeting's start time ({when})."))
            continue
        if st.session_state.get("confirm_held") == cid:   # asked once, then saved
            with box:   # the same card as a homeowner's yes, with the values of the record
                _, yes, no = cards.decision_card(
                    f"held_{cid}", "Was the meeting held?",
                    [("Homeowner", plain(c["homeowner_name"])), ("Date", plain(friendly_time.appointment(c["date"])))],
                    "Nothing is saved until you say yes.")
            if yes.button("Yes, it was held", key=f"c_held_yes_{cid}", icon=":material/check:", width="stretch", type="primary"):
                st.session_state.pop("confirm_held", None)
                answer("meetings", place, cid, f"{cid} · {c['homeowner_name']}", architect.mark_meeting_held(name, cid))
            if no.button("No, not yet", key=f"c_held_no_{cid}", icon=":material/close:", width="stretch"):
                st.session_state.pop("confirm_held", None)
                st.rerun()
        elif box.button("Meeting held", key=f"c_held_{cid}", icon=":material/handshake:", width="stretch"):
            st.session_state["confirm_held"] = cid
            st.rerun()


def coming_box(items: list[dict]):
    """The accepted meetings that are still to come. Nothing can be done about them now, so they are a closed list below what waits."""
    with st.expander(f"Coming meetings ({len(items)})"):
        st.caption("After a meeting you confirm it here with Meeting held. The button comes at the meeting's start time.")
        for c in sorted(items, key=lambda c: tools.slot_moment(c["date"], c["time"]) or tools.slot_moment("2100-01-01", "09:00 AM")):
            st.markdown(f"{plain(c['consultation_id'])} · {plain(c['homeowner_name'])} · {plain(friendly_time.appointment(c['date'], c['time']))}")
            if c["message"]:
                st.caption(plain(f"Message: {c['message']}"))
            if note := new_time_note(new_time.MEETING, c["consultation_id"]):
                st.caption(plain(note))


def confirmed_box(confirmed: list[dict], unfolded: bool = False):
    """Phase 9a: the meetings this architect already confirmed, from meeting_confirmations.csv. Always on the page (UI task)."""
    with st.expander(f"Meetings you confirmed ({len(confirmed)})", expanded=unfolded):
        if not confirmed:
            st.caption("None yet. After you press Meeting held, the meeting is listed here.")
        for m in confirmed:
            when = friendly_time.appointment(m["meeting_date"], m["meeting_time"])
            st.markdown(f":material/check_circle: {plain(m['consultation_id'])} · {plain(m['homeowner_name'])} · {plain(when)}")
            st.caption(plain(f"Confirmed: {friendly_time.moment(m['confirmed_at'] or m['meeting_date'])}"))


def hires_section(name: str, items: list[dict]):
    st.subheader(f"Hire requests ({len(items)})")
    for place, h in enumerate(in_place("hires", items, "request_id")):
        if "result" in h:
            answered_card(h)
            continue
        rid = h["request_id"]
        box = item_box(f"{rid} · {h['homeowner_name']}",
                       [f"Project: {h['project_note']}"] + ([f"Project city: {h['project_city']}"] if h.get("project_city") else [])
                       + [f"Sent: {friendly_time.moment(h['created_at'])}"], rid)
        pressed, _ = answer_buttons(box, "Accept", f"h_ok_{rid}", f"h_no_{rid}")
        if pressed:
            answer("hires", place, rid, f"{rid} · {h['homeowner_name']}", architect.answer_hire_request(name, rid, "accept" if pressed == "yes" else "reject"))


def agreements_section(name: str, items: list[dict]):
    st.subheader(f"Agreements to send ({len(items)})")
    st.caption("Send the agreement PDF, the project price and a note. The homeowner reads it in the chat and accepts or "
               "rejects it.")
    for place, h in enumerate(in_place("agreements", items, "request_id")):
        if "result" in h:
            answered_card(h)
            continue
        rid = h["request_id"]
        with st.container(border=True, key=f"workcard_agreement_{rid}"), st.form(f"agreement_{rid}", border=False):
            city_text = f" ({plain(h['project_city'])})" if h.get("project_city") else ""
            st.markdown(f"**{plain(rid)} · {plain(h['homeowner_name'])}** · {plain(h['project_note'])}{city_text}")
            said_on(rid)
            title = st.text_input("Project title", value=h["project_note"][:100], max_chars=100,
                                  key=f"a_title_{rid}")
            left, right = st.columns(2)
            fee = left.number_input("Final cost (PKR)", min_value=0, max_value=architect.MAX_FEE, step=10_000,
                                    value=None, placeholder="For example: 480000", key=f"a_fee_{rid}")
            months = right.selectbox("Timeline (months)", list(range(1, architect.MAX_MONTHS + 1)), index=None, placeholder="Please choose",
                                     key=f"a_months_{rid}")
            note = st.text_area("Note on the terms (shown to the homeowner)", max_chars=architect.MAX_NOTE,
                                placeholder="For example: Design and supervision. Site visits by the "
                                            "architect are included.", key=f"a_note_{rid}")
            building = st.selectbox("Kind of building (for the agreement PDF)", list(BUILDINGS), index=None, placeholder="Please choose",
                                    format_func=BUILDINGS.get, key=f"a_building_{rid}")
            upload = st.file_uploader("Your own agreement PDF (optional)", type=["pdf"], key=f"a_pdf_{rid}",
                                      max_upload_size=UPLOAD_MB,
                                      help="Without a file, the PDF is made from the Build Smart template "
                                           "(PCATP agreement format), marked DEMO ONLY.")
            if st.form_submit_button("Send agreement", icon=":material/send:", type="primary"):
                with st.spinner("Sending the agreement and making its PDF…"):  # so nobody presses twice
                    result = architect.send_agreement(name, rid, title, fee, months, note,
                                                      upload.getvalue() if upload else None, building)
                answer("agreements", place, rid, f"{rid} · {h['homeowner_name']}", result)


def new_times_section(name: str, items: list[dict]):
    """31 December 2026: a homeowner cannot come to a meeting or a visit that is fixed, and asks for another time. Only the architect decides."""
    st.subheader(f"Requests for another time ({len(items)})")
    if items:
        st.caption("The homeowner cannot come at the time that is fixed. Until you accept the new time, the old one stays.")
    for place, w in enumerate(in_place("new_times", items, "item_id")):
        if "result" in w:
            answered_card(w)
            continue
        item_id, what = w["item_id"], "meeting" if w["kind"] == new_time.MEETING else "site visit"
        box = item_box(f"{item_id} · {w['homeowner_name']} · {what}", [], f"new_time_{item_id}")
        late = new_time.late(w)   # the old time went by before the answer: there is nothing left to keep
        box.markdown(plain(f"{'It was for' if late else 'Now'}: {friendly_time.appointment(w['from_date'], w['from_time'])}") + "  \n"
                     + f"**{plain('Asks for: ' + friendly_time.appointment(w['to_date'], w['to_time']))}**"
                     + (plain(f", {friendly_time.hours(w['hours'])}") if w.get("hours") else ""))
        busy = new_time.clash(w)
        box.caption((f":orange[:material/event_busy:] {plain(friendly_time.in_text(busy))}" if busy else ":green[:material/event_available:] You are free then.")
                    + plain(f" Sent: {friendly_time.moment(w['asked_at'])}"))
        left, right = box.columns(2)   # one under the other on a phone, so both can be read in full
        yes = left.button("Accept new time", key=f"t_ok_{w['change_id']}", icon=":material/check:", type="primary", width="stretch", disabled=bool(busy))
        no = right.button("Decline new time" if late else "Keep old time", key=f"t_no_{w['change_id']}", icon=":material/close:" if late else ":material/undo:", width="stretch")
        if yes or no:
            answer("new_times", place, item_id, f"{item_id} · {w['homeowner_name']}", new_time.answer(w["change_id"], "accept" if yes else "keep"))


def new_time_note(kind: str, item_id: str) -> str:
    """One line on the card or in the list of a meeting or a visit for which another time waits for this architect, or ''."""
    wish = new_time.of(kind, item_id)
    return f"The homeowner asks for another time: {friendly_time.appointment(wish['to_date'], wish['to_time'])}. Answer it above, under Requests for another time." if wish else ""


def is_open_visit(v: dict) -> bool:
    return v["status"] in ("pending", visit_time.SUGGESTED, "approved")


def visits_here(me, box: dict) -> list[dict]:
    """The open site visits of this architect in one list: first those that wait for an answer or a report, then those ahead and those whose
    other time waits for the homeowner. Each keeps its place while the architect works here, and so does one that was rejected, cancelled
    or done meanwhile."""
    mine = {v["visit_id"]: v for v in tools.read_rows("site_visits.csv") if v.get("architect_id") == me.id}
    places = st.session_state.setdefault(PLACES, {})
    for v in (*box["visit_requests"], *box["reports_to_write"], *box["upcoming_visits"], *(v for v in mine.values() if v["status"] == visit_time.SUGGESTED)):
        places.setdefault(v["visit_id"], len(places))
    return [mine[vid] for vid in sorted(places, key=places.get) if vid in mine]


def visits_section(name: str, items: list[dict]):
    """One card for each visit. It goes with the visit from the request to the report (visit_report_ui.STEPS)."""
    st.subheader(f"Site visits ({sum(is_open_visit(v) for v in items)})")
    for v in items:
        vid, tell = v["visit_id"], tell_on(v["visit_id"])
        draft = " :orange-badge[Draft]" if v["status"] == "approved" and report_drafts.of(vid) else ""
        with st.container(border=True, key=f"workcard_{vid}"):
            when = friendly_time.appointment(v["date"], "" if v["status"] == "done" else v["time"])   # of a visit that took place only the day is known
            st.markdown(f"**{plain(vid)} · {plain(v['homeowner_name'])} · {plain(when)}, {plain(friendly_time.hours(v['duration_hours']))}**{draft}")
            for line in (f"Purpose: {v['purpose']}", f"Notes: {v['notes']}" if v.get("notes") else "", new_time_note(new_time.VISIT, vid) if v["status"] == "approved" else ""):
                if line:
                    st.caption(plain(line))
            visit_report_ui.steps(v)
            said_on(vid)
            if v["status"] == "pending":
                visit_request(name, v, tell)
            elif v["status"] == visit_time.SUGGESTED:
                visit_time_ui.told_so_far(v)
                visit_time_ui.waits(v)
            elif v["status"] == "approved":
                visit_report_ui.card(name, v, tell, functools.partial(visit_time_ui.form, v, tell))
            elif v["status"] == "done":
                visit_report_ui.sent(v)


def visit_request(name: str, v: dict, tell):
    """The part of the card while the request waits: is the architect free then, and the three answers."""
    vid, passed = v["visit_id"], architect.visit_passed(v)   # phase 9c: a passed visit can only be rejected
    st.caption(plain(f"Requested: {friendly_time.moment(v['created_at'])}"))
    sent = email_approval.email_for_visit(vid)  # version 7: the same request by email
    if sent:
        sent_at = friendly_time.moment(sent["created_at"])
        st.caption(EMAIL_LINE.get(sent["status"], EMAIL_LINE["outbox"]).format(
            **{k: plain(value) for k, value in {**sent, "created_at": sent_at}.items()}))
        with st.expander("The email to the architect (demo: its buttons work here too)"):
            st.markdown(f"**{plain(friendly_time.in_text(sent['subject']))}**")
            st.caption(f"To: {plain(sent['to']) or 'no address yet (outbox only)'} · {plain(sent_at)}")
            left, right = st.columns(2)
            if not passed:
                left.link_button("Approve (email button)", sent["approve_url"], icon=":material/check:", width="stretch")
            right.link_button("Reject (email button)", sent["reject_url"], icon=":material/close:", width="stretch")
    visit_time_ui.told_so_far(v)
    if passed:
        st.caption(PASSED_VISIT)
    else:
        visit_time_ui.is_free(v)
    shown = visit_time_ui.on_screen(v, f"arch_{vid}")   # the date that stood here when the button was pressed
    if visit_time_ui.is_open(vid):   # another time is being chosen: Approve would be for the old one
        visit_time_ui.form(v, tell)
        return
    pressed, reason = answer_buttons(st.container(), "Approve", f"v_ok_{vid}", f"v_no_{vid}", passed, why_key=f"v_why_{vid}")
    if pressed:
        tell(architect.answer_visit(name, vid, "approve" if pressed == "yes" else "reject", reason, seen=shown))
    if st.session_state.get(REJECTS) != f"v_no_{vid}":
        visit_time_ui.form(v, tell)


def go_on_writing(vid: str):
    """From the list of reports to the form of that draft, on the Requests tab."""
    ss = st.session_state
    visit_report_ui.open_form(vid)
    ss["architect_open"], ss["architect_open_from"] = (open_update.VISIT, vid), "Site visit reports"
    ss["architect_opens"] = ss.get("architect_opens", 0) + 1
    ss["architect_tab_next"] = TABS[0]
    st.rerun()


def show():
    st.title("Architect side (demo)")
    st.caption("Answer requests, confirm meetings, send agreements and write site visit reports. No AI works on this page: every decision is "
               "yours.")
    show_flash()
    me = accounts.current()   # phase 9b: the architect is the one who logged in (no dropdown: nobody picks another)
    if me is None or me.role != "architect":
        notices.error(architect.NOT_ARCHITECT)
        return
    box = architect.inbox()
    if not box.get("ok"):
        notices.error(box["error"])
        return
    updates_ui.begin(me)
    updates_ui.architect_box(me, functools.partial(open_from_update, me))   # phase 9b-2: the Notifications box at the very top
    if st.session_state.get("architect_tab_of", me.id) != me.id:   # somebody else has logged in here: not the tab the one before had open
        st.session_state["architect_tab"] = TABS[0]
        start_again("architect_open", visit_report_ui.OPEN, visit_report_ui.CHECK, visit_report_ui.SEND)
    st.session_state["architect_tab_of"] = me.id
    if st.session_state.get("architect_tab_next"):   # Open leads to the Requests tab
        st.session_state["architect_tab"] = st.session_state.pop("architect_tab_next")
    requests, drawn, reports, portfolio = st.tabs(tab_names(me), key="architect_tab", on_change="rerun")
    if not str(st.session_state.get("architect_tab") or "").startswith(TABS[1]):   # Drawings keeps its white sheet, as on the homeowner's side
        st.html(card_look.WORK)
    if not str(st.session_state.get("architect_tab") or TABS[0]).startswith(TABS[0]):   # back on Requests everything is in the usual order again
        start_again("architect_open")
    with requests:
        requests_tab(me, box)
    with drawn:
        drawing_ui.architect_tab(me, flash)
    with reports:
        visit_report_ui.tab(me, go_on_writing)
    with portfolio:
        portfolio_ui.my_portfolio(me)


def start_again(*more: str):
    for key in (SAID, ANSWERED, PLACES, REJECTS, "confirm_held", "visit_form", *more):
        st.session_state.pop(key, None)


def tab_names(me) -> list[str]:
    """The four tabs, Drawings with its red number. The name of the open tab is what Streamlit remembers, so when that number changes,
    the open tab gets its new name first and stays open."""
    ss, names = st.session_state, [TABS[0], TABS[1] + drawing_ui.count_line(me), *TABS[2:]]
    if str(ss.get("architect_tab") or "").startswith(TABS[1]):
        ss["architect_tab"] = names[1]
    return names


def _is_one_of(item: dict, ids: list[str]) -> bool:
    return any(item.get(key) in ids for key in ("consultation_id", "request_id", "visit_id") if item.get(key))


def opened_first(me, box: dict, sections: list) -> tuple[list, bool]:
    """
    What Open on an update led to, first on the tab: the section with that record, the record on top, or one line with its state
    when it waits nowhere. Returns (the other sections, whether the confirmed meetings are drawn already).
    """
    opened = st.session_state.get("architect_open")
    ids, line = open_update.for_architect(me, *opened) if opened else ([], "")
    if not ids:   # nothing opened, or a record that is not theirs
        return sections, False
    found = next((s for s in sections if any(_is_one_of(item, ids) for item in s[1])), None)
    held = found is None and any(_is_one_of(m, ids) for m in box["confirmed_meetings"])
    with st.container(key="opened_record"):
        st.markdown(f":blue[:material/open_in_new:] **Opened from {st.session_state.get('architect_open_from', 'your update')}**")
        if found:
            found[2](box["architect"], sorted(found[1], key=lambda item: not _is_one_of(item, ids)))
        else:
            st.markdown(plain(friendly_time.in_text(line)))
            if held:
                confirmed_box(box["confirmed_meetings"], unfolded=True)
        st.html(BRING % st.session_state.get("architect_opens", 0), unsafe_allow_javascript=True)
    st.divider()
    return [s for s in sections if s is not found], held


def requests_tab(me, box: dict):
    """What waits for this architect, and what they confirmed."""
    pick, ss = box["architect"], st.session_state
    asked_ids = {w["item_id"] for w in box["new_times"]}
    waiting = architect.how_many(box) + sum(meeting_can_be_confirmed(c) and c["consultation_id"] not in asked_ids for c in box["meetings_to_confirm"])   # a meeting to confirm waits too
    st.caption(f"Waiting now for {plain(pick)}: {waiting}" if waiting else f"Nothing is waiting for {plain(pick)}.")
    if ss.get("inbox_logged") != me.id:   # phase 4: a view, once per login, not every click
        ss["inbox_logged"] = me.id
        activity.record("open_inbox", kind="view", role="architect", name=pick)
    opened = ss.get("architect_open") or ("", "")
    due = [c for c in box["meetings_to_confirm"] if meeting_can_be_confirmed(c) or c["consultation_id"] == opened[1]]
    coming = [c for c in box["meetings_to_confirm"] if c not in due]
    # UI task: the sections with something waiting, in the usual order; then the empty ones as one line
    asked = [{**w, new_time.KINDS[w["kind"]][1]: w["item_id"]} for w in box["new_times"]]   # with the ID under its own name, for Open on an update
    sections = [("consultation requests", box["consultations"], consultations_section),
                ("requests for another time", asked, new_times_section),
                ("meetings to confirm", due, meetings_section),
                ("hire requests", box["hire_requests"], hires_section),
                ("agreements to send", box["agreements_to_send"], agreements_section),
                ("site visits", visits_here(me, box), visits_section)]
    answered = dict(zip((consultations_section, new_times_section, meetings_section, hires_section, agreements_section),
                        ("consultations", "new_times", "meetings", "hires", "agreements")))
    has = lambda one: bool(one[1] or ss.get(ANSWERED, {}).get(answered.get(one[2])))   # noqa: E731
    empty = [one[0] for one in sections if not has(one)]
    sections, held = opened_first(me, box, sections)
    for one in sections:
        if has(one):
            one[2](pick, one[1])
    if empty:
        st.caption(f"Nothing waiting: {', '.join(empty)}.")
    if coming:
        coming_box(coming)
    if not held:
        confirmed_box(box["confirmed_meetings"])


def show_approval(token: str):
    """
    Version 7: the page the email's Approve and Reject buttons open. It never decides by itself:
    it shows the request and asks the architect to confirm (some email programs open links on
    their own). The same rules as the architect side, and the first answer counts.
    """
    st.title("Site visit request")
    st.caption("Opened from the email to the architect. No AI here: the same rules as the architect "
               "side of the app.")
    # F18 (25 December 2026): a wrong link is written once per browser session (and at most 20 times an hour for everyone,
    # email_approval), in the error path and in the activity log together: anybody can open this page again and again.
    found = email_approval.check_link(token, record=not st.session_state.get("bad_link_noted"))
    seen = st.session_state.setdefault("links_logged", [])
    if found.get("noted"):
        st.session_state["bad_link_noted"] = True
    if found.get("noted") or (found["ok"] and token[-12:] not in seen):   # phase 4: a view, once per link; never the link itself
        seen.append(token[-12:])
        visit = found.get("visit") or {}
        activity.record("open_approval_link", "done" if found["ok"] else "refused", kind="view", role="architect",
                        name=visit.get("architect", ""), record_id=visit.get("visit_id", ""),
                        reason="" if found["ok"] else found["error"])
    if not found["ok"]:
        notices.error(friendly_time.in_text(found["error"]))
    else:
        v, decision = found["visit"], found["decision"]
        st.markdown(f"**{plain(v['visit_id'])} · {plain(v['homeowner_name'])}** asks **{plain(v['architect'])}** for a "
                    "site visit.")
        lines = [f"Date: {friendly_time.appointment(v['date'], v['time'])}, {friendly_time.hours(v['duration_hours'])}",
                 f"Purpose: {v['purpose']}", f"Notes: {v['notes']}" if v.get("notes") else "",
                 f"Requested: {friendly_time.moment(v['created_at'])}"]
        until = friendly_time.moment(found["until"])
        for line in lines:
            if line:
                st.caption(plain(line))
        result = st.session_state.pop("approval_result", None)
        if result:
            show_result(result)
        elif found["decided"]:
            state = v["status"]
            notices.info(f"This request is already {state} ({friendly_time.moment(v.get('replied_at')) or 'earlier'}). "
                         "Nothing more to do here.")
        elif decision == "approve" and architect.visit_passed(v):
            notices.warning("The visit date has passed, so it cannot be approved. Suggest another time or reject it on the architect side of "
                            "the app, or use the Reject button in the email.")
        elif decision == "approve":
            st.caption(f"This button works once, until {until}.")
            if st.button(f"Confirm: approve {v['visit_id']}", type="primary", icon=":material/check:"):
                st.session_state.approval_result = email_approval.decide(token)
                st.rerun()
        else:
            st.caption(f"This button works once, until {until}.")
            reason = st.text_input("Reason (optional, the homeowner sees it)", max_chars=200)
            if st.button(f"Confirm: reject {v['visit_id']}", type="primary", icon=":material/close:"):
                st.session_state.approval_result = email_approval.decide(token, reason)
                st.rerun()
    if st.button("Open the Build Smart app", icon=":material/home:"):
        st.query_params.clear()
        st.rerun()


if __name__ == "__main__":
    # Run alone (for the offline test): the same page without the homeowner chat.
    st.set_page_config(page_title="Build Smart: architect side", page_icon="📐")
    activity.set_where("architect side")
    if access.gate("architect side"):   # phase 9b: the architect's own login, as in the app
        with st.sidebar:
            access.account_box("architect side")
        show()
