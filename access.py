# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Phase 9b (the instructor's point S1): the login gate of the three screens.

Before this phase the homeowner was a typed name, the architect side was a dropdown, and the architect side and the admin
panel shared one team password (ADMIN_PASSWORD). Now every person has their own login (accounts.py keeps the accounts):

  - Homeowner chat      a homeowner logs in with the email, or signs up (name, email, password, city).
  - Architect side      an architect logs in with the login name the admin made, or with the email of their own sign-up (and
                        sees only their own records). Who signed up and has no yes of the team yet is an "applicant": the pages
                        of the sign-up (architect_signup_ui.py) and nothing else.
  - Admin panel         one admin account: ADMIN_USERNAME and the bcrypt hash ADMIN_PASSWORD_HASH in .env.

Each screen has its own login slot in the browser session. Being logged in on one screen never opens another: an architect
login does not open the admin panel, and a homeowner login does not open the architect side. Switching screens keeps each
slot as it is; "Log out" ends only the slot of the screen you are on. A slot locks after 30 minutes without use, and a
homeowner's slot (and chat) is cleared at that moment. The session holds only the account's ID, name, the time of last use
and a fingerprint of the account (accounts.mark_of). Never a password, a hash or a token, and nothing about the login is ever
put in the page address.

F2 (25 December 2026): a login ends at its next click or refresh when the password was changed (by the person in another
window, by the admin, with a one-time password or in .env), when the account is gone, or when its ID belongs to someone else
now. The person reads one line about it on the login page. gate() checks this on every full run. A part of a page that runs
without gate() (it refreshes by itself, or a button in it was pressed) must ask still_open() first.

A refresh opens a new browser session, so it asks for the login again. After a restart of the app the same happens.

once() (27 December 2026, VT6): "Log in" and "Sign up" pressed twice in a row open the account, like one press.
"""
import hashlib
import threading
import time
from datetime import datetime, timedelta

import accounts
import activity
from page_words import say

IDLE = timedelta(minutes=30)
SLOTS = "logins"                       # st.session_state[SLOTS] = {role: {"id", "name", "last_use", "must_change", "mark"}}
ROLES = {"homeowner chat": "homeowner", "architect side": "architect", "admin panel": "admin"}
TITLES = {"homeowner": "Log in to Build Smart", "architect": "Architect side (demo)", "admin": "Admin panel"}
WHO = {"homeowner": "your email", "architect": "your login name or email", "admin": "the admin user name"}
OTHER_CITY = "Other city"


# ---------- the slots (plain functions: the tests use them with an ordinary dict) ----------
def _slots(state) -> dict:
    if SLOTS not in state:
        state[SLOTS] = {}
    return state[SLOTS]


def _idle(slot: dict, now: datetime) -> bool:
    return now.timestamp() - slot["last_use"] > IDLE.total_seconds()


def current(state, role: str, now: datetime | None = None):
    """The Identity logged in on this screen, or None. Each use counts; 30 minutes without use ends it (logged), and so does an
    account that is not the one of the login any more (F2)."""
    now = now or datetime.now()
    slot = _slots(state).get(role)
    if not slot:
        return None
    identity = accounts.Identity(role, slot["id"], slot["name"], slot.get("mark") or "")
    if _idle(slot, now):
        _slots(state).pop(role, None)
        activity.record("idle_lock", "done", kind="access", role=role, name=identity.name, record_id=identity.id,
                        reason="30 minutes without use: the login is asked again", at=now, account_id=identity.id)
        return None
    if not accounts.mark_fits(identity, slot.get("mark")):
        end(state, role, accounts.ACCOUNT_CHANGED)
        state[f"login_ended_{role}"] = True   # the login page says why, once
        return None
    slot["last_use"] = now.timestamp()
    return identity


def still_open(state, me, now: datetime | None = None) -> bool:
    """
    Is this person's login still open? For the parts of a page that run without gate(): the self-refreshing boxes and the
    buttons in them. It only looks: it is no use of the login (the 30 minutes go on) and it ends nothing. A part that gets
    False starts the whole page again (st.rerun(scope="app")), and gate() does the rest.
    """
    slot = (state.get(SLOTS) or {}).get(me.role)
    return (bool(slot) and slot["id"] == me.id and not _idle(slot, now or datetime.now())
            and accounts.mark_fits(me, slot.get("mark")))


def admin_here(state):
    """
    F1 (25 December 2026): the admin of this run, or None. Only the identity that gate() set, and only while that login is
    open: an admin is never made up. A part of the admin panel that gets None shows nothing and does nothing.
    """
    me = accounts.current()
    return me if me is not None and me.role == "admin" and still_open(state, me) else None


def must_change(state, role: str) -> bool:
    return bool((_slots(state).get(role) or {}).get("must_change"))


def start(state, role: str, identity, must_change_now: bool = False, now: datetime | None = None, mark: str = "") -> None:
    """Open the login of this screen. mark: the fingerprint of the password that was just checked (else the account's own now)."""
    now = now or datetime.now()
    state.pop(f"login_ended_{role}", None)
    if role == "architect":
        state.pop("inbox_logged", None)   # every login is one "inbox opened" view in the activity log
    if role == "homeowner":
        state.pop("page_language_of", None)   # page_words.for_account: the language this account chose
    state.pop(f"updates_silenced_{role}", None)   # phase 9b-2: the notices waiting at this login get no toast
    state.pop(f"updates_sent_{role}", None)
    state.pop(f"updates_more_{role}", None)       # and the notice lists start short again
    _slots(state)[role] = {"id": identity.id, "name": identity.name, "last_use": now.timestamp(),
                           "must_change": bool(must_change_now), "mark": mark or accounts.mark_now(identity)}


def opened_without_password(state, role: str) -> None:
    """demo_door.py: this login was opened with a button. It can do everything but stop the assistant for everybody."""
    _slots(state)[role]["no_password"] = True


def with_password(state, role: str) -> bool:
    slot = _slots(state).get(role)
    return bool(slot) and not slot.get("no_password")


JUST_NOW = 5   # seconds after the end of the work in which the same press is still the same press


class _Press:
    def __init__(self, what: str):
        self.what, self.over, self.done, self.result, self.ended = what, threading.Event(), False, None, 0.0


def once(state, name: str, values: tuple, work, empties: bool = False):
    """
    What work() gives. A double click is two presses, and Streamlit starts the page again with each. The first run then ends at its next
    look into the session: the password was right, or the account was made, but nobody was logged in, and the second press was told that
    the password is wrong (the form had emptied itself) or that the email already has an account. So the same press again waits for the
    first one and gets its result: the one with the same values, or in a form that empties itself the one without any (there the
    same values were typed again, so a wrong password counts again). end() forgets it.
    """
    what = hashlib.sha256(repr(values).encode("utf-8")).hexdigest()   # a password is among the values
    first = state.get(f"press_{name}")
    again = first and (not any(values) if empties else first.what == what)
    if again and (not first.over.is_set() or time.monotonic() - first.ended < JUST_NOW):
        first.over.wait(60)
        if first.done:
            return first.result
    press = state[f"press_{name}"] = _Press(what)   # from here to its end nothing looks into the session
    try:
        press.result = work()
        press.done = True
    finally:
        press.ended = time.monotonic()
        press.over.set()
    return press.result


def end(state, role: str, reason: str = "") -> None:
    """Log out of this screen only (the other slots stay). The logout is a row in the activity log."""
    slot = _slots(state).pop(role, None)
    state.pop(f"updates_silenced_{role}", None)
    state.pop(f"updates_sent_{role}", None)
    state.pop(f"updates_more_{role}", None)
    for name in ("signup", "arch_signup", "login_homeowner", "login_architect", "login_admin"):   # once(): no press opens it again
        state.pop(f"press_{name}", None)
    if role in ("architect", "applicant"):   # a checked PDF that waits for "Use this PDF" goes with the login (portfolio_ui.py)
        state.pop("portfolio_checked", None)
        state.pop("portfolio_list", None)
    if slot:
        accounts.log_logout(accounts.Identity(role, slot["id"], slot["name"]), reason)


def done_changing(state, role: str, mark: str) -> None:
    """The person chose a new password here: this login goes on with the new fingerprint, the others of the account end."""
    if _slots(state).get(role):
        _slots(state)[role].update(must_change=False, mark=mark)


# ---------- the forms ----------
def _login_form(role: str, state) -> bool:
    """The login form of one screen. True when the login worked on this run."""
    import streamlit as st

    import notices
    told, reason = state.pop("login_told", None), state.pop("login_reason", "")
    if told:
        import markup
        notices.error(say(told) + (f"\n\n{say('Reason')}: {markup.screen_text(reason)}" if reason else ""))
    with st.form(f"login_form_{role}", clear_on_submit=True):
        who = st.text_input(say(WHO[role].capitalize()), key=f"login_who_{role}", autocomplete="username")
        password = st.text_input(say("Password"), type="password", key=f"login_pw_{role}", autocomplete="current-password")
        sent = st.form_submit_button(say("Log in"), type="primary", icon=":material/login:")
    if not sent:
        return False
    result = once(state, f"login_{role}", (who, password), lambda: accounts.login(role, who, password), empties=True)
    for key in (f"login_who_{role}", f"login_pw_{role}"):   # what was typed never stays in the session
        state.pop(key, None)
    if not result.ok:
        state["login_told"], state["login_reason"] = result.error, result.reason
        st.rerun()
    start(state, result.identity.role, result.identity, result.must_change, mark=result.mark)   # an architect who signed up: "applicant"
    st.rerun()
    return True


# The login screen is drawn before the app's own direction style, so these boxes bring the one rule they need: a paragraph takes
# the direction of its own first letter, so the Urdu line is right to left and the English and Roman Urdu lines are not.
def _three_lines(name: str, texts: dict) -> None:
    """A message in the three languages of the app, one under the other, or in the chosen one: a paused sign-up, or a login that
    has ended."""
    import streamlit as st

    import notices
    import page_words
    st.html(f'<style>[class*="st-key-bidi_{name}"] :is(p, li) {{ unicode-bidi: plaintext; text-align: start; }}</style>')
    with st.container(key=f"bidi_{name}"):
        notices.warning(page_words.one_of(texts))


def _ended_line(role: str, state) -> None:
    """F2: on the login page, once: why the open login of this screen ended. A homeowner reads it in the three languages."""
    if not state.pop(f"login_ended_{role}", None):
        return
    texts = accounts.LOGIN_ENDED
    _three_lines("login_ended", texts if role == "homeowner" else {"english": texts["english"]})


ARCHITECT_TABS = ["Log in", "Sign up"]


def _architect_door(state) -> None:
    """The login page of the architects, with their own sign-up beside it."""
    import streamlit as st

    import architect_signup_ui
    import notices
    if state.pop("login_ended_applicant", None):   # the password of a sign-up goes when the team says yes
        notices.success("Your sign-up was answered. Please log in with your email and your password.")
    if state.pop("applicant_gone", None):
        notices.success("Your sign-up and your portfolio PDF are deleted.")
    st.caption("This screen is for the architects of Build Smart. Log in with your email, or with the login name the Build Smart team "
               "gave you. New here? Sign up, and the team looks at your profile and your portfolio.")
    if state.pop("architect_signup_open", None):
        state["architect_door"] = ARCHITECT_TABS[1]
    log_in, sign_up = st.tabs(ARCHITECT_TABS, key="architect_door", on_change="rerun")
    with log_in:
        _login_form("architect", state)
    with sign_up:
        _demo_copy_line(state, signing_up=True)
        architect_signup_ui.form()


HOMEOWNER, ARCHITECT = "I want to build", "I am an architect"
DEMO_COPY = ("This is a demo copy: the homeowners, bookings and projects in it are made up. Log in with the demo login you received, or "
             "sign up with made-up details. What you save here goes away when the app starts again.")
DEMO_SIGNUP = "This is a demo, so please use made-up details. What you save here goes away when the app starts again."


def _demo_copy_line(state, signing_up: bool = False, own_words=str) -> None:
    """The online copy only, before anybody types a name or an email: it is a demo, and the host keeps no files after a restart. Where people
    can look around without a password (demo_door.py) that card says the first half, and the second half stands above the sign-up."""
    import demo_door
    import notices
    import settings
    if settings.deployed() and demo_door.on(state) == signing_up:
        notices.info(own_words(DEMO_SIGNUP if signing_up else DEMO_COPY))


def _signup_form(state) -> None:
    import streamlit as st

    import notices
    import switches
    import tools
    # The first question of the sign-up in the Build Smart app: who are you? An architect goes on on the architect side.
    icons = {HOMEOWNER: ":material/home:", ARCHITECT: ":material/architecture:"}
    if st.segmented_control(say("Who are you?"), list(icons), default=HOMEOWNER, required=True, key="signup_role",
                            format_func=lambda who: f"{icons[who]} {say(who)}") == ARCHITECT:
        state.update({"open_screen": "architect side", "architect_signup_open": True})
        state.pop("signup_role")
        st.rerun()
    told = state.pop("signup_told", None)
    if switches.signups_paused():   # phase 13c: no form while the admin has paused sign-ups (accounts.signup refuses too)
        _three_lines("signup_paused", accounts.SIGNUP_PAUSED)
        return
    _demo_copy_line(state, signing_up=True, own_words=say)
    if told:
        notices.error(say(told))
    cities = tools.known_cities() + [OTHER_CITY]
    with st.form("signup_form", clear_on_submit=False):
        name = st.text_input(say("Your name (English letters)"), key="signup_name", autocomplete="name")
        email = st.text_input(say("Your email"), key="signup_email", autocomplete="email")
        picked = st.selectbox(say("Your city"), cities, index=None, placeholder=say("Please choose"), key="signup_city",
                              format_func=lambda city: say(city) if city == OTHER_CITY else city)
        typed_city = st.text_input(say("If your city is not in the list, write it here (letters and spaces only)"),
                                   key="signup_city_typed", max_chars=40)
        first = st.text_input(say("Password (at least 8 characters)"), type="password", key="signup_pw1",
                              autocomplete="new-password")
        second = st.text_input(say("Password again"), type="password", key="signup_pw2", autocomplete="new-password")
        sent = st.form_submit_button(say("Sign up"), type="primary", icon=":material/person_add:")
    if not sent:
        return
    city = typed_city if picked in (None, OTHER_CITY) else picked
    problem = ""
    if not city.strip():
        problem = "Please choose your city, or write it if it is not in the list."
    elif first != second:
        problem = "The two passwords are not the same."
    result = {"ok": False, "error": problem} if problem else once(state, "signup", (name, email, first, city),
                                                                  lambda: accounts.signup(name, email, first, city))
    for key in ("signup_pw1", "signup_pw2"):
        state.pop(key, None)
    if not result["ok"]:
        state["signup_told"] = result["error"]
        st.rerun()
    start(state, "homeowner", result["identity"], mark=result["mark"])
    st.rerun()


def _change_form(role: str, identity, state, forced: bool) -> None:
    """Change my own password (needs the old one). When forced, nothing else on the screen opens before it is done."""
    import streamlit as st

    import notices
    told = state.pop(f"change_told_{role}", None)
    if told:
        notices.error(say(told))
    with st.form(f"change_form_{role}", clear_on_submit=True):
        old = st.text_input(say("Your current (temporary) password") if forced else say("Old password"), type="password",
                            key=f"change_old_{role}", autocomplete="current-password")
        new = st.text_input(say("New password (at least 8 characters)"), type="password", key=f"change_new_{role}",
                            autocomplete="new-password")
        again = st.text_input(say("New password again"), type="password", key=f"change_again_{role}",
                              autocomplete="new-password")
        sent = st.form_submit_button(say("Change password"), type="primary")
    if not sent:
        return
    if new != again:
        result = {"ok": False, "error": "The two new passwords are not the same."}
    else:
        result = accounts.change_password(identity, old, new)
    for key in (f"change_old_{role}", f"change_new_{role}", f"change_again_{role}"):
        state.pop(key, None)
    if not result["ok"]:
        state[f"change_told_{role}"] = result["error"]
    else:
        done_changing(state, role, result["mark"])
        state[f"change_done_{role}"] = True
        close_menu(state)
    st.rerun()


def gate(screen: str):
    """
    The login of a screen ("homeowner chat", "architect side" or "admin panel"). Returns the Identity when this session is
    logged in on that screen (and has no password change left to do); otherwise shows the form and returns None, and the
    caller stops. Sets the run's identity for the tools (accounts.set_current).
    """
    import streamlit as st

    import card_look
    import demo_door
    import notices
    import page_words
    role = ROLES[screen]
    state = st.session_state
    accounts.set_current(None)
    identity = current(state, role)
    if role == "homeowner" and (identity is None or must_change(state, role)):
        page_words.switch("login")   # after the login it stands in the sidebar (app.py)
    if role == "architect" and identity is None and (applicant := current(state, "applicant")):
        import architect_signup_ui
        accounts.set_current(applicant)
        architect_signup_ui.show()   # signed up, and not on Build Smart yet
        return None
    if identity is None or must_change(state, role):
        st.html(card_look.STYLE + card_look.LOGIN)   # this page is drawn before app.py brings its styles
    if identity is None:
        st.title(say(TITLES[role]))
        _ended_line(role, state)
        if role == "admin" and not accounts.admin_ready():
            notices.warning("The admin login is not set up yet. The Build Smart team can set it up: the steps are in the "
                            "README, under How to run it.")
            return None
        if role != "admin":
            _demo_copy_line(state, own_words=say if role == "homeowner" else str)
        demo_door.box(role, state)   # nothing, unless the online copy has it switched on
        if role == "architect":
            _architect_door(state)
        elif role == "homeowner":
            st.caption(say("Log in to chat with the Build Smart AI Assistant. Your chats and requests are only yours."))
            log_in, sign_up = st.tabs([say("Log in"), say("Sign up")])
            with log_in:
                _login_form(role, state)
            with sign_up:
                _signup_form(state)
        else:
            st.caption("This screen is for the Build Smart team.")
            _login_form(role, state)
        return None
    if must_change(state, role):
        st.title(say("Choose a new password"))
        notices.info(say("Your password was set for you. Please choose your own password now. The screen opens after that."))
        _change_form(role, identity, state, forced=True)
        return None
    accounts.set_current(identity)
    return identity


MENU = "account_menus"   # a new number is a new menu, and a new menu is closed


def close_menu(state) -> None:
    """The Account menu closes in the next run: what the person pressed in it goes on somewhere else on the page."""
    state[MENU] = state.get(MENU, 0) + 1


def account_box(screen: str):
    """
    In the sidebar of every screen: who is logged in, and under it, in one row, the Account menu and Log out (this screen only; 29 December
    2026: they stood at the end of the sidebar, under all updates, where nobody looked). Then a place for the screen's own items. The menu
    has a place for the screen's account items (Slack, Report a problem, Forget me) and Change my password; the admin has no menu. Returns
    the two places.
    """
    import streamlit as st

    import markup
    import notices
    role = ROLES[screen]
    state = st.session_state
    identity = current(state, role)
    if identity is None and role == "architect" and current(state, "applicant"):
        st.caption("You are signing up as an architect.")
        if st.button("Log out", icon=":material/logout:", width="stretch", key="logout_applicant",
                     help="What you filled in is saved. Log in with your email to go on."):
            end(state, "applicant", "logged out by the person")
            st.rerun()
    if identity is None:
        return st.container(), st.container()
    st.caption(say("Logged in as **{name}** (homeowner)", name=markup.screen_text(identity.name)) if role == "homeowner"   # F10: typed text
               else f"Logged in as **{markup.screen_text(identity.name)}** ({role})")
    if state.pop(f"change_done_{role}", None):
        notices.success(say("Your password was changed."))
    menu = None
    with st.container(horizontal=True, gap="small", key="account_row"):
        if role != "admin" and not must_change(state, role):
            menu = st.popover(say("Account"), icon=":material/account_circle:", key=f"account_menu_{role}_{state.get(MENU, 0)}")
        if st.button(say("Log out"), icon=":material/logout:", key=f"logout_{role}"):
            end(state, role, "logged out by the person")
            st.session_state["just_logged_out"] = role
            st.rerun()
    own_items = st.container()
    account_items = menu.container() if menu else st.container()
    if menu:
        with menu, st.expander(say("Change my password")):
            _change_form(role, identity, state, forced=False)
    return own_items, account_items
