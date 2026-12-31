# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Build Smart AI Assistant, 28 December 2026: an access code for the online copy, so that only invited people see the app.

The online copy is private: Streamlit lets in only the email addresses that the owner has invited. Where an address is not known there is
this second way. The app is opened to everybody in Streamlit, and its first page asks for a code. The link can bring the code along
(?code=...), so whoever got the link has nothing to type, also when something was copied together with it. The code opens only the door:
behind it every screen has its own login as before. The page behind a link in an email to an architect (?approval=...) is not behind this
door: that link carries its own signature.

Without the setting ACCESS_CODE nothing of this is there. A code that is too short closes the door for everybody; it never leaves it open.

    uv run invite.py build-smart.streamlit.app      makes a new code: the lines for the Secrets, and the link
"""
import hashlib
import hmac
import os
import re
import secrets
import sys
import time

import streamlit as st

import notices

SETTING, IN_THE_LINK, INSIDE = "ACCESS_CODE", "code", "invited"
SHORTEST = 10   # letters and digits. A code made here has 12 of 31 kinds: too many possibilities to try them out
LETTERS = "abcdefghjkmnpqrstuvwxyz23456789"   # without i, l, o, 0 and 1, which look alike
WAIT = 1.0   # seconds after a wrong code
LONGEST, PIECES = 300, 12   # so much of what somebody brings is looked at


def _plain(text) -> str:
    """Capital letters, spaces and hyphens do not matter."""
    return re.sub(r"[^a-z0-9]", "", str(text or "").lower())


def on() -> bool:
    return bool(os.environ.get(SETTING, "").strip())


def right(given) -> bool:
    """
    The code itself, or a text that holds it. A link is easily copied with something behind it, a full stop, a bracket or the next word of the
    message (29 December 2026), and somebody may put the whole link into the box. One letter too many in the code itself stays wrong.
    """
    code, text = _plain(os.environ.get(SETTING)), str(given or "")[:LONGEST]
    tries = [text, *re.split(r"[^A-Za-z0-9-]+", text)[:PIECES]]
    return len(code) >= SHORTEST and any(hmac.compare_digest(_plain(one).encode(), code.encode()) for one in tries)


def _mark() -> str:
    """What the session of an invited person keeps. With another code in the Secrets everybody is asked again."""
    return hashlib.sha256(_plain(os.environ.get(SETTING)).encode()).hexdigest()


def gate() -> None:
    """Before anything of the page is drawn. Returns when this visitor may go on; everybody else sees only the question for the code."""
    state = st.session_state
    if not on() or state.get(INSIDE) == _mark():
        return
    given = " ".join(st.query_params.get_all(IN_THE_LINK))   # a link can name it twice
    if given and right(given):   # it stays in the address, so a reload of the page does not ask again
        state[INSIDE] = _mark()
        return
    st.title("Build Smart AI Assistant")
    st.markdown("This demo opens with the complete link you received: the link carries the access code. If you came without it, please enter "
                "the code here.")
    with st.form("access_code", border=False):
        typed = st.text_input("Access code", type="password", key="access_code_typed")
        pressed = st.form_submit_button("Open the app", type="primary")
    if pressed and right(typed):
        state[INSIDE] = _mark()
        st.rerun()
    if pressed or given:
        time.sleep(WAIT)
        notices.error("This code is not right. Please open the complete link you received.")
    st.stop()


def new_code() -> str:
    return "-".join("".join(secrets.choice(LETTERS) for _ in range(4)) for _ in range(3))


if __name__ == "__main__":
    import console
    import limits
    console.utf8_output()
    address, code = (sys.argv[1:] or ["YOUR-APP.streamlit.app"])[0], new_code()
    address = "https://" + re.sub(r"^https?://|/.*$", "", address.strip())
    print(f'The lines for the Secrets of the online copy:\n\n    {SETTING} = "{code}"\n    DEMO_DOOR = "yes"\n'
          f'    {limits.MESSAGES_PER_HOUR} = "90"\n    {limits.ACCOUNT_CALLS_PER_DAY} = "200"\n\n'
          "DEMO_DOOR gives the login pages buttons that open the demo people without a password (demo_door.py). The last two lines belong to it:\n"
          "all testers then share the same few accounts, so one account needs more room. The whole app stays at its 300 calls a day.\n"
          f"Without the buttons, leave all three out.\n\nThe link for the invited people, always the whole line:\n\n    {address}/?{IN_THE_LINK}={code}\n")
