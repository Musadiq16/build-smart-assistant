# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Phase 13c: parts of the admin's group People: add an architect, look at one (read only), pause new sign-ups (in Homeowners). The
rules are in architect_admin.py and switches.py; this file only draws the forms. A first password is shown ONE time, in the run
that made it, and is kept nowhere: not in the session, not in a file, not in the log.
F1 (25 December 2026): each part first asks for the admin who is logged in (access.admin_here). Without one it draws nothing
and does nothing. F10: a name or another typed text is shown as plain text (markup.screen_text).
"""
import streamlit as st

import access
import accounts
import admin_today   # its table() and its switch()
import architect_admin
import architect_signup
import architect_signup_ui
import friendly_time
import notices
import switches
import waiting
from markup import screen_text as plain

NO_PICK = None


def _times(start: int, stop: int) -> list[str]:
    return [f"{(h - 1) % 12 + 1}:00 {'AM' if h < 12 else 'PM'}" for h in range(start, stop + 1)]


def signup_switch_box() -> None:
    """The pause switch. The code of accounts.signup checks it again on the server."""
    me = access.admin_here(st.session_state)
    if me is None:
        return
    paused = switches.signups_paused()
    st.caption("Pause new sign-ups when the daily Gemini calls run short or something looks wrong. A person who tries to sign up "
               "reads a message in English, Roman Urdu and Urdu. Logging in is not affected. A demo reset does not undo it.")
    admin_today.switch("Pause new sign-ups", paused, "signup_pause_toggle", lambda on: switches.set_signups_paused(on, me.id))
    if paused:
        saved = switches.read()
        st.caption(f"Sign-ups are paused since {friendly_time.moment(saved.get('changed_at')) or 'an unknown time'}.")


def new_architects_box() -> None:
    """The architects who signed up themselves and wait for an answer, and the form to add one without a sign-up."""
    if access.admin_here(st.session_state) is None:
        return
    architect_signup_ui.team()
    st.divider()
    with st.expander("Add an architect yourself", expanded=not architect_signup.waiting()):
        add_architect_box()


def add_architect_box() -> None:
    """The add form. The result, with the one-time password, is shown in the run of the submit and then gone."""
    me = access.admin_here(st.session_state)
    if me is None:
        return
    st.caption("Makes the profile, the working hours, free consultation slots and a login. The first password is made for "
               "you and shown once: copy it to the architect now. They must choose their own at the first login. The "
               "architect has no portfolio PDF yet: they upload it under My portfolio, and until then the agent says so.")
    with st.form("add_architect_form", clear_on_submit=True):
        columns = st.columns(2)
        name = columns[0].text_input("Full name (English letters)", key="add_arch_name", max_chars=60)
        city = columns[1].text_input("City (letters and spaces)", key="add_arch_city", max_chars=40)
        title = columns[0].selectbox("Title", architect_admin.TITLES, key="add_arch_title")
        specialty = columns[1].selectbox("Main specialty", architect_admin.WORK_TYPES, key="add_arch_specialty")
        types = st.multiselect("Work types", architect_admin.WORK_TYPES, key="add_arch_types")
        columns = st.columns(3)
        years = columns[0].number_input("Years of experience", 0, 60, 5, key="add_arch_years")
        rate = columns[1].number_input("Rate (PKR per square foot)", *architect_admin.RATE_RANGE, 600, key="add_arch_rate")
        available = columns[2].selectbox("Takes new projects", ["yes", "no"], key="add_arch_available")
        days = st.multiselect("Working days", architect_admin.DAYS, default=list(architect_admin.DAYS[:5]), key="add_arch_days")
        columns = st.columns(3)
        start = columns[0].selectbox("Day starts", _times(7, 14), index=3, key="add_arch_start")
        end = columns[1].selectbox("Day ends", _times(13, 21), index=5, key="add_arch_end")
        pause = columns[2].selectbox("Break at", ["(no break)"] + _times(11, 15), index=3, key="add_arch_break")
        sent = st.form_submit_button("Add this architect", type="primary")
    if not sent:
        return
    result = architect_admin.add_architect(
        {"name": name, "city": city, "title": title, "specialty": specialty, "work_types": types, "years_experience": years,
         "rate_pkr_per_sqft": rate, "available": available, "days": days, "start": start, "end": end,
         "pause": "" if pause == "(no break)" else pause}, me.id)
    if not result["ok"]:
        notices.error(plain(result["error"]))
        return
    notices.success(f"{plain(name.strip())} is added as {result['architect_id']}. Login name: **{plain(result['login_name'])}**. "
                    f"Free slots made: {result['slots']}. The architect was told on their notices.")
    st.caption("First password, shown only now (copy it; it cannot be shown again):")
    st.code(result["password"], language=None)


def view_architect_box() -> None:
    """Read only: the profile, the hours, the login state, what waits for the architect, their alerts and notices."""
    me = access.admin_here(st.session_state)
    if me is None:
        return
    st.caption("Read only: you see what the architect sees. You cannot answer or change anything here. To remind them about "
               "something late, use the Waiting tab.")
    names = {f"{r['architect']} ({r['architect_id']})": r["architect_id"] for r in accounts.roster()}
    picked = st.selectbox("Architect", list(names), index=NO_PICK, placeholder="Choose an architect", key="view_architect_pick")
    if picked is None:
        return
    first_look = st.session_state.get("viewed_architect") != picked   # one row in the log for each choice, not for each rerun
    st.session_state["viewed_architect"] = picked
    seen = architect_admin.view(names[picked], me.id, log=first_look)
    if not seen:
        notices.error("There is no architect with this ID now.")
        return
    profile = {name: plain(value) for name, value in seen["profile"].items()}
    st.caption(f"{profile['title']}, {profile['city']}. {profile['specialty']}; {profile['work_types']}. "
               f"{profile['years_experience']} years, rate {profile['rate_pkr_per_sqft']} PKR per sqft, "
               f"rating {profile['rating']}. Takes new projects: {profile['available_for_projects']}.")
    st.caption(f"Working hours: {plain(seen['hours'])}")
    login = seen["login"]
    st.caption(f"Login: {plain(login['login_name'] or '(none yet)')}"
               + (", must choose a new password" if login["must_change"] else "") + ("" if login["has_login"] else " (no password yet)"))
    st.markdown(f"Waiting for this architect ({len(seen['waiting'])})")
    if seen["waiting"]:
        admin_today.table([{"What": w["kind"].capitalize(), "ID": w["id"], "Homeowner": w["homeowner"],
                            "Age": (waiting.age_text(w["age_hours"], minutes=w["age_minutes"])
                                    if w["age_hours"] is not None else "unknown"),
                            "Late": "late" if w["late"] else ""} for w in seen["waiting"]], "view_architect_waiting")
    else:
        st.caption("Nothing is waiting for this architect.")
    st.markdown("Needs attention (as the architect sees it)")
    for line in seen["alerts"] or ["Nothing."]:
        st.caption(plain(line))
    st.markdown("Latest notices")
    for line in seen["notices"]:
        st.caption(f"{friendly_time.moment(line['when'])}: {plain(friendly_time.in_text(line['text']))}")
    if not seen["notices"]:
        st.caption("No notices yet.")
