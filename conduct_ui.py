# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
"Report a problem" for a homeowner and an architect, and the admin's Reports tab (27 December 2026). This file only draws: every rule is
in conduct.py, and it reads who is acting from the login.

  button(me)     in the Account menu of the sidebar, on both sides. The window asks: about whom, what, and what happened
  tab()          admin panel, Today, Reports: each report with what the records say, and the three answers. Below: a warning or a block
                 without a report, the blocked accounts, and the reports that have an answer
"""
import streamlit as st

import access
import accounts
import admin_today
import cards
import conduct
import friendly_time
import language as languages
import markup
import notices
import pdf_window
from markup import screen_text as plain
from page_words import say

TOLD, ASKING = "conduct_told", "conduct_asking"   # st.session_state: what the last button did; (report ID, action) that is being written
OPENS = "conduct_opens"   # the window opens in this run: the menu with its button has closed first, or it would lie over the window on a phone
APP = "The app, or something else"
# What the admin finds in the boxes, to change or to send as it is
TO_PERSON = {"warning": "Please stay polite and reliable with the people you work with on Build Smart.",
             "block": "You broke the rules of Build Smart."}
TO_REPORTER = {"none": "Thank you for telling us. We looked at it and found no rule that was broken. If it happens again, please tell us.",
               "warning": "Thank you for telling us. We looked at it and gave a warning.",
               "block": "Thank you for telling us. We looked at it and closed the account of this person."}


# ---------- the person ----------
def button(me) -> None:
    ss = st.session_state
    if st.button(say("Report a problem"), icon=":material/flag:", width="stretch", key=f"report_problem_{me.role}"):
        access.close_menu(ss)
        ss[OPENS] = True
        st.rerun()
    if ss.pop(OPENS, None):
        _window(me, languages.chosen.get())
    if ss.pop("conduct_sent", None):   # a small notice: the menu is closed, so a line in it would not be seen
        st.toast(say("Thank you. The Build Smart team reads it and answers you in the app."), icon=":material/check_circle:", duration="long")


def _window(me, language: str | None) -> None:
    """The language comes with it: the window runs again by itself, without the start of the page."""
    def words(text: str, **values) -> str:
        shown = say(text, language, **values) if me.role == "homeowner" else text.format(**values) if values else text
        return markup.isolate_english(shown) if language == "urdu_script" else shown

    def body():
        st.session_state[pdf_window.OPEN] = True
        if not access.still_open(st.session_state, me):   # logged out or locked meanwhile, for example in another window
            st.rerun(scope="app")
        with st.container(key="bidi_report"), accounts.acting(me):   # access.gate does not run before a window
            st.caption(words("Only the Build Smart team reads this. The other person is not told who wrote it."))
            who = dict(conduct.people(me))
            about = st.selectbox(words("Who is it about?"), [*who, ""], index=None, placeholder=words("Please choose"),
                                 format_func=lambda i: who.get(i) or words(APP), key="conduct_about")
            kind = st.selectbox(words("What is the problem?"), conduct.KINDS, index=None, placeholder=words("Please choose"), format_func=words, key="conduct_kind")
            text = st.text_area(words("What happened, and when?"), max_chars=conduct.TEXT_MAX, key="conduct_text")
            if st.button(words("Send"), type="primary", icon=":material/send:", key="conduct_send"):
                done = conduct.report(about, kind, text)
                if done["ok"]:
                    for key in ("conduct_about", "conduct_kind", "conduct_text"):
                        st.session_state.pop(key, None)
                    st.session_state["conduct_sent"] = True
                    st.rerun()
                notices.error(plain(words(done["error"])))
    st.dialog(words("Report a problem"), icon=":material/flag:", on_dismiss="rerun")(body)()


# ---------- the Build Smart team ----------
def _tell(result: dict) -> None:
    ss = st.session_state
    ss[TOLD] = (bool(result.get("ok")), result.get("message") or result.get("error", ""))
    if result.get("ok"):
        ss.pop(ASKING, None)
    st.rerun()


def tab() -> None:
    ss = st.session_state
    if access.admin_here(ss) is None:
        return
    st.caption("Homeowners and architects tell you here when somebody breaks the rules. Look at what the records say, then decide. A warning is "
               "an update the person reads. A block closes the account until you open it again: no login, and an architect is not in the search "
               "meanwhile. Nothing is deleted.")
    told = ss.pop(TOLD, None)
    if told:
        (notices.success if told[0] else notices.error)(plain(told[1]))
    found = conduct.waiting()
    st.markdown(f"**Reports that wait for your answer ({len(found)})**")
    if not found:
        st.caption("Nothing is waiting.")
    for row in found:
        _report(row)
    _without_report()
    _blocked()
    old = conduct.answered()
    with st.expander(f"Answered ({len(old)})"):
        if old:
            admin_today.table([{"ID": r["report_id"], "When": friendly_time.sortable(r["decided_at"]), "From": r["from_name"], "About": r["about_name"] or "the app",
                                "What": r["kind"], "Answer": conduct.ACTIONS.get(r["action"], ""), "To the person": r["to_person"], "To the reporter": r["to_reporter"]}
                               for r in old], "conduct_answered")
        else:
            st.caption("None yet.")


def _rows(rows: list) -> None:
    for label, value in rows:
        left, right = st.columns([1, 3], gap="xxsmall", vertical_alignment="center")
        left.markdown(f":gray[{label}]")
        right.markdown(plain(value))


def _report(row: dict) -> None:
    ss, bid = st.session_state, row["report_id"]
    about = f"{plain(row['about_name'])} ({row['about_role']})" if row["about_id"] else "the app"
    with st.container(border=True, key=f"conduct_{bid}", gap="small"):
        st.markdown(f"**{plain(row['from_name'])}** ({row['from_role']}) about **{about}**  \n:small[:gray[{bid} · {friendly_time.moment(row['created_at'])}]]")
        _rows([("Problem", row["kind"]), ("In their words", row["text"]), *conduct.facts(row)])
        asking = ss.get(ASKING)
        if asking and asking[0] == bid:
            _write(row, asking[1])
            return
        with st.container(horizontal=True):
            for action, label, icon in (("warning", "Send a warning", ":material/campaign:"), ("block", "Block the account", ":material/block:"), ("none", "No action", ":material/check:")):
                if (row["about_id"] or action == "none") and st.button(label if row["about_id"] else "Answer", key=f"conduct_{action}_{bid}", icon=icon):
                    ss[ASKING] = (bid, action)
                    st.rerun()


def _write(row: dict, action: str) -> None:
    """The two texts, then one more question for a block."""
    ss, bid = st.session_state, row["report_id"]
    person = st.text_area(f"To {row['about_name']}", TO_PERSON[action], max_chars=conduct.ANSWER_MAX, key=f"conduct_person_{action}_{bid}") if action != "none" else ""
    reporter = st.text_area(f"To {row['from_name']}, who told you", TO_REPORTER[action], max_chars=conduct.ANSWER_MAX, key=f"conduct_reporter_{action}_{bid}")
    if action == "block":
        _, yes, no = cards.decision_card(f"conduct_{bid}", f"Block {plain(row['about_name'])}?", _means(row["about_role"]), "Nothing is saved until you say yes.")
        go = yes.button("Yes, block this account", key=f"conduct_yes_{bid}", type="primary", icon=":material/block:", width="stretch")
        back = no.button("No, go back", key=f"conduct_no_{bid}", icon=":material/close:", width="stretch")
    else:
        with st.container(horizontal=True):
            go = st.button("Send", key=f"conduct_yes_{bid}", type="primary", icon=":material/send:")
            back = st.button("Go back", key=f"conduct_no_{bid}", icon=":material/close:")
    if go:
        _tell(conduct.answer(bid, action, person, reporter))
    if back:
        ss.pop(ASKING, None)
        st.rerun()


def _means(role: str) -> list:
    return [("Login", "Closed. The person reads why"), ("Everybody waiting", "Gets an update"),
            *([("Search and booking", "The architect is left out")] if role == "architect" else []), ("Records", "Stay as they are")]


def _without_report() -> None:
    with st.expander("Warn or block somebody without a report"):
        people = {f"{r['architect']} (architect, {r['architect_id']})": ("architect", r["architect_id"]) for r in accounts.roster()}
        people |= {f"{h['name']} (homeowner, {h['homeowner_id']})": ("homeowner", h["homeowner_id"]) for h in accounts.homeowner_list()}
        with st.form("conduct_form", border=False):
            who = st.selectbox("Who", list(people), index=None, placeholder="Choose a person", key="conduct_who")
            action = st.radio("What", ["warning", "block"], format_func={"warning": "A warning", "block": "Block the account"}.get, horizontal=True, key="conduct_what")
            text = st.text_area("Why (the person reads it)", max_chars=conduct.ANSWER_MAX, key="conduct_why")
            sure = st.checkbox("I have looked at the records, and I am sure.", key="conduct_sure")
            sent = st.form_submit_button("Do it", icon=":material/gavel:")
        if sent:
            if who is None or not sure:
                _tell({"ok": False, "error": "Please choose the person." if who is None else "Please tick the box first."})
            result = conduct.act(*people[who], action, text)
            if result["ok"]:
                for key in ("conduct_who", "conduct_what", "conduct_why", "conduct_sure"):
                    st.session_state.pop(key, None)
            _tell(result)


def _blocked() -> None:
    found = accounts.blocked_accounts()
    with st.expander(f"Blocked accounts ({len(found)})", expanded=bool(found)):
        if not found:
            st.caption("Every account is open.")
        for r in found:
            with st.container(horizontal=True, vertical_alignment="center"):
                st.markdown(f"**{plain(r['name'])}** ({r['role']}, {r['id']})  \n:small[:gray[since {friendly_time.moment(r['since'])}: {plain(r['reason'])}]]", width="stretch")
                if st.button("Open the account again", key=f"conduct_open_{r['role']}_{r['id']}", icon=":material/lock_open:"):
                    _tell(conduct.unblock(r["role"], r["id"]))
