# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
The pages of an architect's sign-up (27 December 2026), with the steps of the Build Smart design: account, details, work and rate,
portfolio, send. And the list in which the Build Smart team answers (admin panel, People, New architects). In English, like the
rest of the architect side. This file only draws: every rule is in architect_signup.py, and it reads who is acting from the login.

  form()    step 1 on the login page of the architect side (access.py)
  show()    the steps after it, the page while the team looks at it, and the reason when something has to change
  team()    the admin's list, with the portfolio PDF, Approve and Not yet
"""
import functools

import streamlit as st

import access
import accounts
import architect_admin
import architect_signup
import cards
import friendly_time
import notices
import portfolio_store
import portfolio_ui
import switches
import tools
from markup import screen_text as plain

STEPS = {"account": "Account", "details": "Your details", "work": "Work and rate", "portfolio": "Portfolio", "send": "Send"}
AT, TOLD = "signup_step", "signup_told_architect"   # st.session_state: the open step, and what the last button did
NO_BREAK = "(no break)"
# A new step begins at the top of the page: fixed text, it runs once for each new number (like app.FOLLOW).
TOP = "<script>/*%s*/requestAnimationFrame(()=>document.getElementById('stMain')?.scrollTo(0,0))</script>"

# Fixed text of our own: the five steps in one line. On a phone only the open one has its name.
STYLE = """<style>
.signup-steps { display: flex; gap: 0.25rem; align-items: center; margin: 0.25rem 0 0.75rem !important; padding: 0 !important; list-style: none; font-size: 0.875rem; }
.signup-steps li { display: flex; align-items: center; gap: 0.4rem; margin: 0; color: #5F6368; white-space: nowrap; }
.signup-steps li + li::before { content: ""; width: 1.25rem; height: 2px; background: #DADCE0; margin-right: 0.25rem; }
.signup-steps b { display: inline-flex; align-items: center; justify-content: center; width: 1.6rem; height: 1.6rem; border-radius: 50%;
  background: #E8EAED; color: #3C4043; font-size: 0.8125rem; font-weight: 600; }
.signup-steps .done b { background: #16A34A; color: #FFFFFF; }
.signup-steps .now { color: #1A73E8; font-weight: 600; }
.signup-steps .now b { background: #1A73E8; color: #FFFFFF; }
@media (max-width: 640px) { .signup-steps li:not(.now) span { display: none; } .signup-steps li + li::before { width: 0.75rem; } }
</style>"""


def _line(now: str, missing: list[str]) -> None:
    """The five steps: a tick for what is filled in, blue for the open one."""
    items = []
    for n, (step, name) in enumerate(STEPS.items(), 1):
        done = step != now and step not in missing and (step != "send" or now == "sent")
        state = "now" if step == now else "done" if done else "later"
        items.append(f'<li class="{state}"{" aria-current=step" if step == now else ""}><b>{"✓" if done else n}</b><span>{name}</span></li>')
    st.html(STYLE + f'<ol class="signup-steps" aria-label="The steps of the sign-up">{"".join(items)}</ol>')


def _tell(result: dict, good: str = "", go: str | None = None) -> None:
    """The result of a button for the next run: an error above the form, or the next step."""
    ss = st.session_state
    if result["ok"]:
        ss[AT] = go
        ss[TOLD] = (True, good) if good else None
    else:
        ss[TOLD] = (False, result["error"])
    ss["signup_turns"] = ss.get("signup_turns", 0) + 1
    st.rerun()


# ---------- step 1: the account ----------
def form() -> None:
    """On the login page: only the email and a password. Everything else is saved step by step after it."""
    ss = st.session_state
    if switches.signups_paused():
        notices.warning(accounts.SIGNUP_PAUSED["english"])
        return
    _line("account", list(architect_signup.STEPS))
    st.caption("Five short steps: your account, your details, your work and your rate, your portfolio PDF, and send. The Build Smart "
               "team looks at every new architect before homeowners can find them.")
    told = ss.pop(TOLD, None)
    if told:
        notices.error(plain(told[1]))
    with st.form("architect_signup_form", clear_on_submit=False):
        email = st.text_input("Your email", key="arch_signup_email", autocomplete="email")
        first = st.text_input("Password (at least 8 characters)", type="password", key="arch_signup_pw1", autocomplete="new-password")
        second = st.text_input("Password again", type="password", key="arch_signup_pw2", autocomplete="new-password")
        sent = st.form_submit_button("Make my account", type="primary", icon=":material/person_add:")
    if not sent:
        return
    result = ({"ok": False, "error": "The two passwords are not the same."} if first != second
              else access.once(ss, "arch_signup", (email, first), lambda: architect_signup.begin(email, first)))
    for key in ("arch_signup_pw1", "arch_signup_pw2"):   # what was typed never stays in the session
        ss.pop(key, None)
    if not result["ok"]:
        ss[TOLD] = (False, result["error"])
        st.rerun()
    ss.pop("arch_signup_email", None)
    access.start(ss, "applicant", result["identity"], mark=result["mark"])
    ss.pop(AT, None)
    st.rerun()


# ---------- the steps after it ----------
def _next(own: dict, step: str) -> str | None:
    """Where Save leads: the next step that is not filled in, else the last one, where everything is on one page."""
    after = [s for s in architect_signup.STEPS if s in own["missing"] and s != step]
    return after[0] if after else "send"


def _buttons(own: dict, step: str, save: str) -> bool:
    """Save, and Back when there is a step before it. True when Save was pressed."""
    with st.container(horizontal=True):
        pressed = st.form_submit_button(save, type="primary", icon=":material/arrow_forward:")
        order = list(architect_signup.STEPS)
        if order.index(step) and st.form_submit_button("Back", icon=":material/arrow_back:"):
            _tell({"ok": True}, go=order[order.index(step) - 1])
    return pressed


def _pick(options, value: str, first: int | None = None) -> int | None:
    """Where the saved value stands; first (None: nothing is chosen, the person must choose) when there is none yet."""
    return list(options).index(value) if value in options else first


def _details(own: dict) -> None:
    cities = tools.known_cities() + [access.OTHER_CITY]
    other = bool(own["city"]) and own["city"] not in cities
    with st.form("arch_signup_details"):
        name = st.text_input("Full name (English letters)", value=own["name"], max_chars=60, key="asg_name", autocomplete="name")
        left, right = st.columns(2)
        title = left.selectbox("Your title", architect_admin.TITLES, index=_pick(architect_admin.TITLES, own["title"], 0), key="asg_title")
        phone = right.text_input("Phone (only the Build Smart team sees it)", value=own["phone"], max_chars=22, key="asg_phone",
                                 autocomplete="tel", placeholder="0300 1234567")
        picked = left.selectbox("Your city", cities, index=len(cities) - 1 if other else _pick(cities, own["city"]), key="asg_city",
                                placeholder="Choose your city")
        typed = right.text_input("If your city is not in the list, write it here", value=own["city"] if other else "", max_chars=40,
                                 key="asg_city_typed")
        adult = st.checkbox("I am at least 18 years old", value=own["adult"] == "yes", key="asg_adult")
        save = _buttons(own, "details", "Save and go on")
    if save:
        city = typed if picked in (None, access.OTHER_CITY) else picked
        result = ({"ok": False, "error": "Please choose your city, or write it if it is not in the list."} if not city.strip()
                  else architect_signup.save_details({"name": name, "city": city, "title": title, "phone": phone, "adult": adult}))
        _tell(result, go=_next(own, "details"))


def _times(start: int, stop: int) -> list[str]:
    return [f"{(h - 1) % 12 + 1}:00 {'AM' if h < 12 else 'PM'}" for h in range(start, stop + 1)]


def _work(own: dict) -> None:
    kinds, days = architect_admin.WORK_TYPES, architect_admin.DAYS
    with st.form("arch_signup_work"):
        left, right = st.columns(2)
        years = left.number_input("Work experience (years)", 0, 60, int(own["years_experience"]) if own["years_experience"] else None,
                                  key="asg_years", placeholder="For example 6")
        field = right.selectbox("Main field", kinds, index=_pick(kinds, own["specialty"]), key="asg_field", placeholder="Choose your main field")
        types = st.multiselect("Other kinds of work you do (optional)", kinds, key="asg_types", placeholder="Choose as many as you like",
                               default=[t for t in own["work_types"].split("; ") if t in kinds and t != own["specialty"]])
        rate = st.number_input("Your rate (PKR per square foot)", *architect_admin.RATE_RANGE,
                               int(own["rate_pkr_per_sqft"]) if own["rate_pkr_per_sqft"] else None, step=50, key="asg_rate", placeholder="For example 600",
                               help="Homeowners see it in the search as an estimate, and they can talk about it with you.")
        st.markdown("**When can homeowners meet you?**")
        st.caption("Homeowners book a consultation only at these times. Each one is an hour.")
        chosen = st.multiselect("Working days", days, default=own["days"].split() or list(days[:5]), key="asg_days")
        starts, ends, breaks = _times(7, 14), _times(13, 21), [NO_BREAK] + _times(11, 15)
        one, two, three = st.columns(3)
        start = one.selectbox("From", starts, index=_pick(starts, own["start"], 3), key="asg_start")
        end = two.selectbox("To", ends, index=_pick(ends, own["end"], 5), key="asg_end")
        pause = three.selectbox("Break at", breaks, index=_pick(breaks, own["break"], 0 if own["start"] else 3), key="asg_break")
        save = _buttons(own, "work", "Save and go on")
    if save:
        empty = [what for what, value in (("your work experience", years), ("your main field", field), ("your rate", rate)) if value is None]
        result = ({"ok": False, "error": f"Please fill in {' and '.join(empty)}."} if empty else architect_signup.save_work(
            {"specialty": field, "work_types": [field, *types], "years_experience": years, "rate_pkr_per_sqft": rate, "days": chosen,
             "start": start, "end": end, "pause": "" if pause == NO_BREAK else pause}))
        _tell(result, go=_next(own, "work"))


def _portfolio(own: dict) -> None:
    st.caption("Your own PDF, with your projects. Homeowners open it before they book you, so show your best work first.")
    if own["pdf"]:
        _portfolio_row(own, "mine")
        st.markdown("**Another PDF instead**")
    portfolio_ui.upload_box(own["signup_id"], architect_signup.use_pdf, lambda done: _tell(done, go=_next(own, "portfolio")))
    with st.container(horizontal=True):
        if own["pdf"] and st.button("Go on", type="primary", icon=":material/arrow_forward:", key="asg_pdf_next"):
            _tell({"ok": True}, go=_next(own, "portfolio"))
        if st.button("Back", icon=":material/arrow_back:", key="asg_pdf_back"):
            _tell({"ok": True}, go="work")


def _portfolio_row(own: dict, key: str) -> None:
    """The PDF of a sign-up with Open and Download, as on every portfolio card."""
    words, pages = portfolio_ui.TEXT["english"], int(own["pdf_pages"] or 0)
    with st.container(border=True, key=f"pfcard_{key}", gap="small"):
        portfolio_ui._file_row(f"{own['name']}: portfolio", f"{pages} page{'' if pages == 1 else 's'}",
                               functools.partial(portfolio_store.signup_pdf, own["signup_id"], own["pdf"]),
                               "portfolio.pdf", words["open_full"], key, words, str, "english")


def _hours(own: dict) -> str:
    return f"{', '.join(own['days'].split())}, {own['start']} to {own['end']}" + (f", break at {own['break']}" if own["break"] else "")


def _facts(own: dict) -> dict:
    """What was filled in, step by step."""
    years = own["years_experience"]
    return {"details": [("Name", own["name"]), ("Title", own["title"]), ("City", own["city"]), ("Phone", own["phone"]), ("Email", own["email"])],
            "work": [("Main field", own["specialty"]), ("Kinds of work", own["work_types"].replace("; ", ", ")),
                     ("Work experience", f"{years} year{'' if years == '1' else 's'}"),
                     ("Rate", f"{int(own['rate_pkr_per_sqft'] or 0):,} PKR per square foot"), ("Working hours", _hours(own))]}


def _rows(rows: list) -> None:
    for label, value in rows:
        left, right = st.columns([1, 3], gap="xxsmall", vertical_alignment="center")
        left.markdown(f":gray[{label}]")
        right.markdown(plain(value))


def _summary(own: dict, change: bool) -> None:
    for step, rows in {**_facts(own), "portfolio": []}.items():
        with st.container(border=True, key=f"signup_facts_{step}", gap="small"):
            head, button = st.columns([4, 1], vertical_alignment="center")
            head.markdown(f"**{STEPS[step]}**")
            if change and button.button("Change", key=f"asg_change_{step}", width="stretch"):
                _tell({"ok": True}, go=step)
            _rows(rows)
            if step == "portfolio":
                _portfolio_row(own, "summary")


def _send(own: dict) -> None:
    st.markdown("Please look at everything once more. The Build Smart team sees exactly this. Homeowners see it after the team said yes, "
                "but never your phone number or your email.")
    _summary(own, change=True)
    if st.button("Send to Build Smart", type="primary", icon=":material/send:", key="asg_send"):
        _tell(architect_signup.send(), go=None)


def _sent(own: dict) -> None:
    """While the team looks at it."""
    notices.success(f"Your sign-up is with the Build Smart team ({friendly_time.moment(own['sent_at'])}). Homeowners cannot find you yet. "
                    "You read the answer here at your next login.")
    _summary(own, change=False)
    if st.button("Take it back and change something", icon=":material/undo:", key="asg_take_back"):
        _tell(architect_signup.change(), go="send")


def _delete_box() -> None:
    with st.expander("Delete my sign-up"):
        st.caption("Your account, your details and your portfolio PDF are removed from Build Smart. This cannot be undone.")
        if st.button("Yes, delete everything", key="asg_delete", icon=":material/delete:"):
            result = architect_signup.delete()
            if result["ok"]:
                access.end(st.session_state, "applicant", "the sign-up was deleted")
                st.session_state["applicant_gone"] = True
            else:
                st.session_state[TOLD] = (False, result["error"])
            st.rerun()


def show() -> None:
    """The page of a person who signed up and is not an architect of Build Smart yet (access.gate has set who it is)."""
    ss = st.session_state
    st.html(cards.STYLE + portfolio_ui.STYLE)
    st.title("Sign up as an architect")
    own = architect_signup.mine()
    if own is None:   # answered or deleted in another window: the login page says it
        access.end(ss, "applicant", "the sign-up is closed")
        st.rerun()
    waiting = own["status"] == architect_signup.WAITING
    step = "sent" if waiting else ss.get(AT) or (own["missing"][0] if own["missing"] else "send")
    if step == "send" and own["missing"]:
        step = own["missing"][0]
    _line(step, own["missing"])
    told = ss.pop(TOLD, None)
    if told:
        (notices.success if told[0] else notices.error)(plain(told[1]))
    if own["status"] == architect_signup.BACK:
        notices.warning(f"**The Build Smart team asks you to change something:** {plain(own['reason'])}\n\nPlease change it and send it again.")
    if waiting:
        _sent(own)
    else:
        {"details": _details, "work": _work, "portfolio": _portfolio, "send": _send}[step](own)
    _delete_box()
    st.html(TOP % ss.get("signup_turns", 0), unsafe_allow_javascript=True)


# ---------- the Build Smart team ----------
def team() -> None:
    """Every architect who waits for an answer. The admin decides on what stands here, with the PDF in one click."""
    ss = st.session_state
    if access.admin_here(ss) is None:
        return
    told = ss.pop("signup_team_told", None)
    if told:
        (notices.success if told[0] else notices.error)(plain(told[1]))
    found = architect_signup.waiting()
    st.markdown(f"**New architects who wait for your answer ({len(found)})**")
    if not found:
        st.caption("Nobody is waiting. Architects sign up themselves on the architect side, and homeowners cannot find them before you "
                   "said yes.")
    for own in found:
        _one(own)


def _answered(result: dict, good: str) -> None:
    st.session_state["signup_team_told"] = (result["ok"], good if result["ok"] else result["error"])
    st.session_state.pop("signup_asking", None)
    st.rerun()


def _one(own: dict) -> None:
    ss, who, name = st.session_state, own["signup_id"], own["name"]
    with st.container(border=True, key=f"signup_{who}", gap="small"):
        st.markdown(f"**{plain(name)}** · {plain(own['title'])}, {plain(own['city'])}  \n:small[:gray[{who} · sent "
                    f"{friendly_time.moment(own['sent_at'])}]]")
        facts = _facts(own)
        _rows(facts["work"] + facts["details"][3:])   # name, title and city stand in the first line
        _portfolio_row(own, f"team_{who}")
        # What the team decides about is what stood here when they pressed: the version of the run before this one. The person can take the
        # sign-up back, change it and send it again at any moment; then approve() and give_back() refuse the older version.
        shown, ss[f"signup_shown_{who}"] = ss.get(f"signup_shown_{who}") or own["seen"], own["seen"]
        asked, about, seen = ss.get("signup_asking") or ("", "", "")
        asking = (asked, about)
        if asking == (who, "yes"):
            _, yes, no = cards.decision_card(f"signup_{who}", f"Approve {plain(name)}?",
                                             [("Then", "Homeowners can find and book this architect"),
                                              ("Login", "The email and password of the sign-up")], "Nothing is saved until you say yes.")
            if yes.button("Yes, approve", key=f"signup_yes_{who}", type="primary", icon=":material/check:", width="stretch"):
                done = architect_signup.approve(who, seen)
                _answered(done, f"{name} is on Build Smart now ({done.get('architect_id')}), with {done.get('slots')} free times. The "
                                "architect reads it on their page.")
            if no.button("No, go back", key=f"signup_no_{who}", icon=":material/close:", width="stretch"):
                ss.pop("signup_asking")
                st.rerun()
        elif asking == (who, "back"):
            reason = st.text_area("What should the architect change?", key=f"signup_reason_{who}", max_chars=architect_signup.REASON_MAX,
                                  placeholder="For example: Please add photos of two finished projects to your portfolio.")
            with st.container(horizontal=True):
                if st.button("Send this answer", key=f"signup_back_{who}", type="primary", icon=":material/send:"):
                    _answered(architect_signup.give_back(who, seen, reason), f"{name} reads your answer at the next login.")
                if st.button("Cancel", key=f"signup_cancel_{who}"):
                    ss.pop("signup_asking")
                    st.rerun()
        else:
            with st.container(horizontal=True):
                if st.button("Approve", key=f"signup_ok_{who}", type="primary", icon=":material/check:"):
                    ss["signup_asking"] = (who, "yes", shown)
                    st.rerun()
                if st.button("Not yet", key=f"signup_ask_{who}", icon=":material/reply:"):
                    ss["signup_asking"] = (who, "back", shown)
                    st.rerun()
