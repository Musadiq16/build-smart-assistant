# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Slack on the page (26 December 2026): the homeowner connects their account in the Account section, and the admin sees the state
of the bot under Health. The bot itself is slack_bot.py; without its two tokens the page says nothing about Slack.
"""
import time

import streamlit as st

import accounts
import friendly_time
import markup
import slack_bot
import slack_link
import updates_ui
from page_words import say

APP_NAME = "Build Smart AI Assistant"   # as in slack_manifest.json
CODE = "slack_code"   # st.session_state: (the code, when it stops working), only for the person who asked for it


def box(me, language: str | None = None) -> None:
    """Account, Slack: Get a code, or the connection with a Disconnect button. language: the chosen language of the page."""
    if slack_bot.is_on():
        with st.expander("Slack"), st.container(key="bidi_slack"):
            _connection(me, language)


@st.fragment(run_every=updates_ui.POLL_SECONDS)
def _connection(me, language: str | None) -> None:
    """It looks by itself whether the code was used in Slack meanwhile. The language comes with it: page_words.begin has not run then."""
    if not updates_ui.live(me):
        return
    found = slack_link.of(me)
    if found:
        st.session_state.pop(CODE, None)
        name, since = markup.screen_text(found["slack_name"]), _since(found["since"], language)
        text = (say("Connected in the workspace **{workspace}** since {since}.", language, workspace=name, since=since) if name
                else say("Connected since {since}.", language, since=since))
        st.markdown(f":green[:material/check_circle:] {_shown(text, language)}")
        st.caption(say("In a direct message the assistant knows you, and tells you there when an architect answers.", language))
        if st.button(say("Disconnect", language), key="slack_cut", icon=":material/link_off:", width="stretch"):
            slack_link.cut_account(me)
            st.rerun()
        return
    st.caption(_shown(say("You can write to the assistant in Slack too, in a direct message. Your password is never needed there.",
                          language), language))
    if st.button(say("Get a code", language), key="slack_new_code", icon=":material/key:", width="stretch"):
        st.session_state[CODE] = (me.id, slack_link.new_code(me), time.time() + slack_link.CODE_MINUTES * 60)
    owner, code, until = st.session_state.get(CODE) or ("", "", 0)
    if owner == me.id and until > time.time():
        if not code:
            st.caption(say("The code could not be made right now. Please try again in a minute.", language))
            return
        st.code(f"connect {code}", language=None)
        st.caption(_shown(say("Send this line to the app **{app}** in Slack within {n} minutes. It works once. Never show it to anybody else.",
                              language, app=APP_NAME, n=slack_link.CODE_MINUTES), language))


def _shown(text: str, language: str | None) -> str:
    return markup.isolate_english(text) if language == "urdu_script" else text


def _since(moment: str, language: str | None = None) -> str:
    """The saved moment (UTC) as the page says a time, inside a sentence: 'today, 10:51 PM'."""
    found = slack_link._moment(moment)
    here = found.astimezone(slack_link.limits.PAKISTAN).strftime("%Y-%m-%d %H:%M:%S") if found else ""
    text = friendly_time.moment(here, language or "english")
    return text[:1].lower() + text[1:]


def admin_tab() -> None:
    """The state of the bot, and who is connected. Only names: what a person writes in Slack is not shown here."""
    now = slack_bot.status()
    st.markdown("**Build Smart in Slack**")
    st.caption("The same assistant in a direct message in Slack. This app starts the bot itself, and it uses the same MCP server.")
    if not now["on"]:
        st.markdown("State: **off**. It needs SLACK_BOT_TOKEN and SLACK_APP_TOKEN in the settings (README, Build Smart in Slack).")
        return
    st.markdown(f"State: **{now['state']}**" + (f", as **{markup.screen_text(now['name'])}** in the workspace "
                                                f"**{markup.screen_text(now['workspace'])}**" if now["workspace"] else ""))
    if now["since"]:
        st.markdown(f"Running since: {friendly_time.moment(now['since'])}")
    if now["connections"] > 1:
        st.markdown(f":orange[:material/warning:] Slack counts **{now['connections']} open lines** with these tokens. When the app runs in two "
                    "places with the same tokens, each message reaches only one of them.")
    when, what = now["error"][:19], now["error"][20:]
    st.markdown(f"Last error: {friendly_time.moment(when)}, {markup.screen_text(what)}" if what else "Last error: none")
    people = []
    try:
        links = slack_link.everybody()
    except OSError:
        st.markdown("Connected homeowners: the list cannot be read right now.")
        return
    for _, link in links:
        row = accounts.homeowner_by_id(link.get("id"))
        if row:
            people.append(f"- {markup.screen_text(row['name'])}, since {_since(link.get('since', ''))}")
    st.markdown("Connected homeowners: " + ("none" if not people else ""))
    if people:
        st.markdown("\n".join(people))
