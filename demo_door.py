# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Build Smart AI Assistant, 29 December 2026: look around without a password, for the people who test the online copy.

The instructor opens the link of every project and wants to use the app at once. Behind the access code (invite.py) the login page of
each screen then has a card with one to four people. One press opens the demo account of that side. The people belong together, so what one
of them does waits for the other: Hamid Raza and his architect AR001 (drawings, site visits), Ali Khan and his architect AR014 (hiring),
Zainab Iqbal and her architect AR003 (the report of a visit whose day has come), and Nadia Ali, whose architect sent the agreement. On the
architect side there are also those architects for whom something waits, so whoever books with somebody can answer it on the other side. On
the third screen a button opens the admin panel.

Off by default. It needs all three settings, DEMO_DOOR=yes, BUILD_SMART_DEPLOYED=yes and ACCESS_CODE, and a visitor who came in with the
code. The login it opens is the same as with the password: the same rights, limits and 30 minutes, it ends when the account changes, and
a blocked account stays closed. A row in the activity log says how it was opened. No password is shown, and changing one still needs the
old one. Only people of the demo data: an account that somebody made with an own password is never opened here.
"""
import csv
import os
from pathlib import Path

import accounts
import invite
import settings
from page_words import say

SETTING = "DEMO_DOOR"
PEOPLE = {   # screen: (account, what the visitor finds there)
    "homeowner": (("HO005", "A project with drawings and site visits"), ("HO006", "An agreement waits for the answer"),
                  ("HO001", "Has met the architect, hiring comes next"), ("HO008", "Waits for the report of a site visit")),
    "architect": (("AR001", "Works with Hamid Raza"), ("AR014", "Has met Ali Khan"), ("AR003", "Writes a site visit report for Zainab Iqbal")),
    "admin": (("admin", "Opens the admin panel"),)}
WORDS = {   # (the line above the names, a smaller one below them)
    "homeowner": ("These people are made up for the demo. Choose one, or log in below.",
                  "What you send waits on the architect side. That side and the admin panel are in the side panel. On a phone, the two arrows at the "
                  "top open it."),
    "architect": ("Choose an architect, or log in below.",
                  "What you do here, the homeowner sees in the chat. An architect to whom you sent a request stands here too."),
    "admin": ("Every request, project and action of the demo is here.", "")}
WAITS, MORE = "Something waits for an answer", 3   # architects besides the two, the newest request first


def on(state) -> bool:
    return (os.environ.get(SETTING, "").strip().lower() == "yes" and settings.deployed() and invite.on()
            and state.get(invite.INSIDE) == invite._mark())


def demo_architects() -> set[str]:
    """The IDs of the 15 in the demo data. One who signed up, or whom the admin added, is not among them."""
    with open(Path(__file__).parent / "demo_data" / "architects.csv", newline="", encoding="utf-8-sig") as f:
        return {row["architect_id"] for row in csv.DictReader(f)}


def people(role: str) -> list[tuple[str, str]]:
    """The buttons of a screen: PEOPLE, and on the architect side the demo architects for whom something waits."""
    found = list(PEOPLE.get(role, ()))
    if role == "architect":
        import waiting
        try:
            waits = sorted((w for w in waiting.items() if w["waiting_for"] == w["architect"]), key=lambda w: w["since"], reverse=True)
        except (OSError, waiting.Unreadable):
            return found
        demo, there = demo_architects(), {one for one, _ in found}
        found += [(one, WAITS) for one in dict.fromkeys(w["architect_id"] for w in waits) if one in demo and one not in there][:MORE]
    return found


def person(role: str, account_id: str) -> accounts.Identity | None:
    """The account behind a button: only one of PEOPLE, or an architect of the demo data."""
    if account_id not in {one for one, _ in PEOPLE.get(role, ())} | (demo_architects() if role == "architect" else set()):
        return None
    if role == "admin":
        return accounts.Identity("admin", "admin", "Admin") if accounts.admin_ready() else None
    if role == "homeowner":
        row = accounts.homeowner_by_id(account_id)
        return accounts.homeowner_identity(row) if row else None
    row = accounts.architect_by_id(account_id)
    return accounts.Identity("architect", row["architect_id"], row["architect"]) if row else None


def go_in(state, role: str, account_id: str) -> bool:
    """Open the login. False: the door is not on, or this account has no login now (blocked, or its file is held at this moment)."""
    import access
    if not on(state):
        return False
    try:
        who = person(role, account_id)
        mark = accounts.mark_now(who) if who else ""
    except OSError:
        mark = ""
    if not mark:
        return False
    accounts.log_open_login(who, "without a password: the button for a look around")
    access.start(state, role, who, mark=mark)
    access.opened_without_password(state, role)
    return True


def box(role: str, state) -> None:
    """On the login page of a screen, above the form."""
    import streamlit as st

    import markup
    import notices
    if not on(state):
        return
    with st.container(border=True, key=f"demo_box_{role}"):
        st.markdown(f"**{say('Look around without a password')}**")
        st.caption(say(WORDS[role][0]))
        told = st.container()
        with st.container(gap=None, key=f"demo_rows_{role}"):
            for account_id, what in people(role):
                try:
                    who = person(role, account_id)
                except OSError:
                    who = None
                if who and st.button(f"**{markup.screen_text(who.name)}** :gray[{say(what)}]", key=f"demo_door_{account_id}", icon=":material/chevron_right:",
                                     icon_position="right", width="stretch"):
                    if go_in(state, role, account_id):
                        st.rerun()
                    with told:
                        notices.error(say("This demo account is closed at the moment. Please choose another one, or log in."))
    if WORDS[role][1]:
        st.caption(say(WORDS[role][1]))
