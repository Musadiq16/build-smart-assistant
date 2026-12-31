# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Phase 9b-2 (item 5): the screens of the notices (the data is in updates.py). Streamlit only; no Gemini.

  homeowner chat   "New updates" at the top of the chat (the 3 newest unread lines, one "Mark all as read" button) and the
                   sidebar "Updates" list (the latest 10, "Show older" for more; unread ones are marked), under "Your
                   project" with its five steps (UI part 2; what they say is worked out in project_steps.py)
  architect side   a "Notifications" box at the very top with the number of new ones (open while any is new, new ones first)
  both             a box checks the file every few seconds (a fragment): a new line shows ONE toast (10 seconds), and it
                   is saved as shown only when the screen has had it

A line about a record has Open (class of 24 December 2026): open_update.py says where it leads, and the page takes the person
there (app.py, architect_page.py). Accepting and rejecting an agreement happen in the chat (agreement_ui.py), never in a notice.

Opening a list marks nothing as read; the button does, Open does for its line, and so does acting on the item (updates.py). Each person sees only
their own lines. The lists sit in containers keyed bidi_..., so an Urdu line is right to left (app.DIRECTION_STYLE).
"""
import time
from datetime import datetime

import streamlit as st
from streamlit.runtime.scriptrunner import get_script_run_ctx

import access
import alerts   # phase 13b: the Needs attention tab
import friendly_time   # dates and times as people say them
import markup
import mcp_link
import open_update
import project_steps
import slack_bot   # its state, under the line of the MCP server
import updates

POLL_SECONDS = 5
NEWEST = 3         # above the chat: at most this many unread lines (the sidebar has them all)
PAGE = 10          # the homeowner sidebar: lines at first, and each "Show older" adds this many
ARCHITECT_PAGE = 50
MORE = {"homeowner": "updates_more_homeowner", "architect": "updates_more_architect"}
# A toast that is followed at once by st.rerun() never reaches the screen (tried in a browser with Streamlit 1.67). A run
# that starts this many seconds after a toast was sent is proof that the browser had it.
SHOWN_AFTER = 1.0
clock = time.monotonic   # the tests move this clock


def live(me) -> bool:
    """
    True while this login of this screen is still open. A box that only checks does not count as use (the 30 minutes). Every
    box here asks this first, before it shows or changes anything: a box refreshes without the login page (access.gate).
    F2: when the password or the account was changed, the whole page starts again, and the login page says why.
    """
    slot = (st.session_state.get(access.SLOTS) or {}).get(me.role)
    if not slot or slot.get("id") != me.id:
        return False
    if datetime.now().timestamp() - slot["last_use"] > access.IDLE.total_seconds():
        return False
    if not access.still_open(st.session_state, me):
        st.rerun(scope="app")
    return True


def forget_old_boxes() -> None:
    """
    At the start of every run of the page (app.py). Streamlit forgets the boxes of the page before only at the very end of a run, and
    most of our pages end earlier (st.stop: the login pages, the drawings, the architect's page, the admin panel). On a slow line the
    browser had already asked for one of these old boxes: it was drawn once more, into the new page, at a place that was not there,
    and the whole page went empty until it was loaded again (seen online on 30 December 2026). Now such a request finds nothing.
    """
    run = get_script_run_ctx(suppress_warning=True)
    if run is not None:
        run.fragment_storage.clear()


def begin(me) -> None:
    """Once per login: the lines that are waiting are shown in the box, so they get no toast."""
    key = f"updates_silenced_{me.role}"
    if st.session_state.get(key) != me.id:
        updates.silence_waiting(me)
        st.session_state[key] = me.id


def shown(row: dict, language: str, short: bool = False) -> str:
    """One line for the screen: the words (made by the code), escaped, with the English parts of an Urdu line kept in order.
    A date in it is in the person's words (friendly_time); the saved line keeps its own."""
    made = markup.screen_text(friendly_time.in_text(updates.text(row, language, short), language))
    if language != "urdu_script":
        return made
    if not markup.URDU_SCRIPT.search(made):   # an old line has only its English message: one left-to-right piece
        return f"{markup.LRI}{made}{markup.PDI}"
    return markup.isolate_english(made)


def stamp(row: dict, language: str) -> str:
    """When the line was written: 'Today, 1:03 PM' in the person's language, never cut at the end of a line."""
    return markup.isolate_english(markup.screen_text(friendly_time.whole(friendly_time.moment(row.get("created_at"), language))))


def toast_new(me, language: str) -> None:
    """
    One toast for each new line that arrives while the person is logged in. The line is saved as toasted only by a later
    run (SHOWN_AFTER). A run that comes sooner (a button, st.rerun) may have cut the toast off, so it is sent again; the
    browser does not show the same toast twice.
    """
    key = f"updates_sent_{me.role}"
    sent, now = st.session_state.get(key) or {}, clock()
    had = [line_id for line_id, at in sent.items() if now - at >= SHOWN_AFTER]
    if had:
        updates.mark_toasted(me, had)
    waiting = {}
    for row in updates.waiting_toasts(me):
        st.toast(shown(row, language), icon=":material/notifications:", duration="long")
        waiting[row["notification_id"]] = now
    st.session_state[key] = waiting


# The number of unread lines in the title of the browser's tab, as WhatsApp Web does it (20 December 2026: a line that came while the person
# looked at another tab was not seen). app.py gives the same title at the start of each run. Fixed words and a number, nothing of a person.
# On Streamlit Community Cloud the app stands in a frame of an outer page, whose title is the one of the tab: it gets the same message that
# st.set_page_config sends it.
TAB, IN_TAB = "Build Smart AI Assistant", "unread_in_tab"
TAB_SCRIPT = ("<script>(t=>{document.title=t;if(parent!==window)parent.postMessage({stCommVersion:1,type:'SET_PAGE_TITLE',title:t},'*')})"
              "('%s')</script>")


def tab_name() -> str:
    count = int(st.session_state.get(IN_TAB, 0))
    return f"({count}) {TAB}" if count else TAB


def tab_title(count: int) -> None:
    """
    A part that refreshes by itself gives the number it has just counted. 0 after 0 draws nothing. Its place is there all the same (31 December
    2026): what comes after it stays where it is, otherwise the Notifications box stood on the page twice for a second.
    """
    before, st.session_state[IN_TAB] = st.session_state.get(IN_TAB, 0), count
    with st.container(key="tab_title"):   # it takes no room on the page (app.DIRECTION_STYLE)
        if before or count:
            st.html(TAB_SCRIPT % tab_name(), unsafe_allow_javascript=True)


UNREAD, READ, DONE = ":blue[:material/notifications_unread:]", ":material/notifications:", ":material/check:"


def _open_button(row: dict, place: str, language: str, open_it) -> None:
    """Open, on a line that leads to a record. open_it(the line's number) takes the person there; it reads the line again and
    checks whose it is."""
    if open_it is not None and open_update.place(row) and st.button(
            updates.heading("open", language), key=f"open_{place}_{row['notification_id']}", icon=":material/open_in_new:", type="tertiary"):
        open_it(row["notification_id"])


def _line(row: dict, language: str, open_it=None) -> None:
    """One line of a list: a blue bell and NEW for an unread one, a bell for a read one, and a tick with a small Done label
    for the person's own done line. The time is under it, with Open beside it."""
    done = (row.get("direction") or "new") == "done"
    mark = f"**{updates.heading('new_mark', language)}** " if row["unread"] else ""
    with st.container(gap=None):   # the time stays close to its own line
        st.markdown(f"{DONE if done else UNREAD if row['unread'] else READ} {mark}{shown(row, language)}")
        with st.container(horizontal=True, vertical_alignment="center", gap="small"):
            st.caption((f"{updates.heading('done', language)} · " if done else "") + stamp(row, language), width="content")
            _open_button(row, "list" if row["to_role"] == "homeowner" else "box", language, open_it)


# ---------- homeowner chat ----------
def _view_button(kind: str, record_id: str, language: str, view: dict) -> None:
    """View agreement in the Agreement step, View report in the Site visits step: view[kind]() asks for it in the chat. The number
    of messages is part of the key, so a second press of the same button sends nothing more."""
    key = f"pstep_view_{record_id}_{len(st.session_state.get('messages') or [])}"
    if st.button(updates.heading(f"view_{kind}", language), key=key, icon=":material/description:"):
        view[kind]()


STEP_ICON = {"done": ":material/check_circle:", "now": ":material/radio_button_checked:",
             "later": ":material/radio_button_unchecked:", "stopped": ":material/cancel:"}


def _answer_button(me, visit_id: str, language: str, open_it) -> None:
    """Answer in the Site visits step, when the architect suggested another time: like Open on that update, so without a Gemini call."""
    line = next((r for r in updates.feed(me, limit=None) if r["event"] == "visit_suggested" and updates.values_of(r).get("vid") == visit_id), None)
    if line and st.button(updates.heading("answer", language), key=f"pstep_answer_{line['notification_id']}", icon=":material/event:"):
        open_it(line["notification_id"])


def _project_steps(me, language: str, view, open_it=None) -> None:
    """Your project (UI part 2): five steps worked out from the records (project_steps.py), only the open one unfolded. The state is
    part of a step's key: when a step moves on, Streamlit draws it new, so it opens or folds by itself."""
    urdu = language == "urdu_script"
    shown_text = lambda text: markup.isolate_english(markup.screen_text(text)) if urdu else markup.screen_text(text)   # noqa: E731
    number = project_steps.LANGUAGES.index(language) if language in project_steps.LANGUAGES else 0
    records = project_steps.records_of(me)
    with st.container(key="pstep_rtl" if urdu else "pstep_box"):
        title = f"**{project_steps.HEADING[number]}**"
        if records is None:
            st.markdown(title)
            st.caption(shown_text(project_steps.NOT_READ[number]))
            return
        found = project_steps.five_steps(records, language)
        st.markdown(title + (f" · {shown_text(project_steps.whole_name(found['architect']))}" if found["architect"] else ""))
        for place, step in enumerate(found["steps"], 1):
            state, is_open = step["state"], step["state"] in ("now", "stopped")
            label = f"**{step['title']}**" if is_open else f":gray[{step['title']}]" if state == "later" else step["title"]
            with st.expander(label, icon=STEP_ICON[state], type="step", key=f"pstep_{state}_{place}", expanded=is_open):
                st.caption(shown_text(step["line"]))   # a step needs something inside, or the line to the next step stops
                for kind in ("agreement", "report"):
                    if step[kind] and view is not None:
                        _view_button(kind, step[kind], language, view)
                if step["visit"] and open_it is not None:
                    _answer_button(me, step["visit"], language, open_it)


@st.fragment(run_every=POLL_SECONDS)
def homeowner_new_updates(me, language: str, open_it=None) -> None:
    """At the top of the chat: the 3 newest unread lines, one line each (its first sentence, the news) with its time at the end,
    and the one button that marks them all as read. The number is the count of all unread lines; when there are more than 3, a
    line says where they all are. The sidebar list has the full words. open_it: what Open does (app.open_from_update)."""
    if not live(me):
        return
    toast_new(me, language)
    lines = updates.unread(me)
    tab_title(len(lines))
    if not lines:
        return
    # one row for the title and one for each line, each with its button at the end. In Urdu the rows run from the right (card_look.py)
    with st.container(border=True, key="bidi_new_updates_box"), st.container(gap="small", key="news_rtl" if language == "urdu_script" else "news"):
        with st.container(horizontal=True, vertical_alignment="center"):
            st.markdown(f"**{UNREAD} {updates.heading('new_updates', language)} ({len(lines)})**", width="stretch")
            if st.button(updates.heading("mark_read", language), key="mark_read_homeowner", icon=":material/done_all:"):
                updates.mark_all_read(me)
                st.rerun()
        for row in lines[:NEWEST]:
            with st.container(horizontal=True, vertical_alignment="center", key=f"news_line_{row['notification_id']}"):
                st.markdown(f":small[{shown(row, language, short=True)} :gray[·\u00a0{stamp(row, language)}]]", width="stretch")
                _open_button(row, "box", language, open_it)
        if len(lines) > NEWEST:
            st.caption(updates.heading("in_sidebar", language))


@st.fragment(run_every=POLL_SECONDS)
def homeowner_updates_list(me, language: str, view=None, open_it=None) -> None:
    """In the sidebar: Your project with its five steps, then the latest lines (10, then more with Show older), unread ones marked;
    reading them marks nothing. Both look at the records in the same moment. view: what View agreement and View report do
    (app.send_request); open_it: what Open does (app.open_from_update)."""
    if not live(me):
        return
    _project_steps(me, language, view, open_it)
    count = st.session_state.get(MORE["homeowner"], PAGE)
    with st.container(key="bidi_updates_list"):
        needs = alerts.homeowner(me)   # phase 13b: worked out now, from the records, never stored
        label = alerts.heading("title", language) + (f" ({len(needs)})" if needs else "")
        updates_tab, attention_tab = st.tabs([updates.heading("updates", language), label])
        with updates_tab:
            lines = updates.feed(me, limit=count)
            if not lines:
                st.caption(updates.heading("none", language))
            for row in lines:
                _line(row, language, open_it)
            if updates.total(me) > count and st.button(updates.heading("older", language), key="updates_older_homeowner"):
                st.session_state[MORE["homeowner"]] = count + PAGE
                st.rerun()
        with attention_tab, st.container(key="bidi_needs_attention"):
            _attention(needs, language)


def _attention(found: list[dict], language: str) -> None:
    """The lines of a Needs attention tab: one line that says what the list is, then its groups (alerts.GROUPS), only those with
    something in them. Plain words, the English parts of an Urdu line kept in order."""
    st.caption(alerts.heading("about", language))
    if not found:
        st.caption(alerts.heading("none", language))
    for group, lines in alerts.grouped(found):
        st.markdown(f"**{alerts.heading(group, language)}**")
        for alert in lines:
            made = markup.screen_text(markup.keep_whole(alerts.text(alert, language)))
            st.markdown(":orange[:material/warning:] " + (markup.isolate_english(made) if language == "urdu_script" else made))


# ---------- architect side ----------
def _unread_first(lines: list[dict]) -> list[dict]:
    return [r for r in lines if r["unread"]] + [r for r in lines if not r["unread"]]


@st.fragment(run_every=POLL_SECONDS)
def architect_box(me, open_it=None) -> None:
    """The Notifications box at the very top: the count of new lines, open while any is new, new ones first. open_it: what Open
    does (architect_page.open_from_update)."""
    if not live(me):
        return
    toast_new(me, "english")
    count = st.session_state.get(MORE["architect"], ARCHITECT_PAGE)
    lines = _unread_first(updates.feed(me, limit=None))
    new = sum(1 for r in lines if r["unread"])
    tab_title(new)
    label = ":material/notifications: Notifications" + (f" ({new} new)" if new else "")
    needs = alerts.architect(me)   # phase 13b
    with st.expander(label, expanded=new > 0), st.container(key="bidi_architect_box"):
        notices_tab, attention_tab = st.tabs(["Notifications", "Needs attention" + (f" ({len(needs)})" if needs else "")])
        with notices_tab:
            if new and st.button(updates.heading("mark_read"), key="mark_read_architect", icon=":material/done_all:"):
                updates.mark_all_read(me)
                st.rerun()
            if not lines:
                st.caption("No notifications yet.")
            for row in lines[:count]:
                _line(row, "english", open_it)
            if len(lines) > count and st.button(updates.heading("older"), key="updates_older_architect"):
                st.session_state[MORE["architect"]] = count + ARCHITECT_PAGE
                st.rerun()
        with attention_tab:
            _attention(needs, "english")


# ---------- the MCP server (26 December 2026) ----------
def server_words(status: dict) -> str:
    """The state of our MCP server in one line. The number of tools comes from the server's own list."""
    if status["state"] != "running":
        return f"MCP server: {status['state']}"
    return f"MCP server: running, started by this app, {status['tools']} tool{'' if status['tools'] == 1 else 's'}"


@st.fragment(run_every=POLL_SECONDS)
def server_line(me) -> None:
    """
    The last line of the sidebar, on every screen after the login: the server is asked each time, so it says "starting",
    "not answering" or "not running" when that is true. Looking is no use of the login (live, access.still_open).
    """
    if live(me):
        st.caption(server_words(mcp_link.status()))
        if slack_bot.is_on():
            st.caption(f"Slack: {slack_bot.status()['state']}")
