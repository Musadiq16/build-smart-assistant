# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Another time for a site visit on the page (27 December 2026). This file only draws; every rule is in visit_time.py.

  the homeowner    show(number, messages, language, busy)   under the newest answer that shows a suggested time: both times, the
                                                            architect's words, and Accept this time, Give another date and Cancel the
                                                            request. After that: one line with what became of it, from the records
  the architect    form(visit, tell)                        "Suggest another time" on the card of a request, "Change the date" on that of an
                                                            approved visit: a day, one of its free times and a note
                   told_so_far(visit)                       what was suggested and asked before, in one line each
                   waits(visit)                             the time waits for the homeowner's answer

A press is the person's yes: the card shows everything it saves. Accept is one press, the other two ask once more. The save itself is the
site_visit tool of the assistant (mcp_link), so the page, Slack and every MCP client follow the same rules.
"""
from datetime import timedelta

import streamlit as st

import accounts
import cards
import friendly_time
import markup
import mcp_link
import notices
import once_only
import tools
import visit_time
from markup import screen_text as plain

DECIDING, TOLD = "visit_deciding", "visit_told"
WORDS = {
    "english": {
        "title": "{a} suggests another time", "accept": "Accept this time", "another": "Give another date", "cancel": "Cancel the request",
        "note": "Nothing is saved until you press a button.", "title_another": "Another date for {a}", "day": "Day", "at": "Time", "choose": "Choose a time",
        "free": "You see only times at which {a} is free. The visit takes {hours}.", "full": "{a} is not free on this day. Please choose another day.",
        "send": "Send this date", "back": "Go back", "title_cancel": "Cancel this site visit request?", "yes_cancel": "Yes, cancel it",
        "tomorrow": "A site visit is possible from tomorrow on.", "passed": "This time has passed already. Please give another date.",
        "unclear": "It is not clear whether this was saved. Please open your updates and look, before you press again."},
    "roman_urdu": {
        "title": "{a} ne doosra waqt diya hai", "accept": "Yeh waqt qabool karein", "another": "Koi aur tareekh dein", "cancel": "Request cancel karein",
        "note": "Jab tak aap koi button nahi dabate, kuch save nahi hota.", "title_another": "{a} ke liye nayi tareekh", "day": "Din", "at": "Waqt", "choose": "Waqt chunein",
        "free": "Yahan sirf woh auqaat hain jab {a} free hain. Visit {hours} ka hai.", "full": "{a} is din free nahi hain. Barah-e-karam koi aur din chunein.",
        "send": "Yeh tareekh bhejein", "back": "Wapas jayein", "title_cancel": "Kya yeh site visit request cancel karni hai?", "yes_cancel": "Haan, cancel karein",
        "tomorrow": "Site visit kal se aage mumkin hai.", "passed": "Yeh waqt guzar chuka hai. Barah-e-karam koi aur tareekh dein.",
        "unclear": "Abhi wazeh nahi ke yeh save hua ya nahi. Dobara dabane se pehle apni updates dekh lein."},
    "urdu_script": {
        "title": "{a} نے دوسرا وقت دیا ہے", "accept": "یہ وقت قبول کریں", "another": "کوئی اور تاریخ دیں", "cancel": "درخواست منسوخ کریں",
        "note": "جب تک آپ کوئی بٹن نہیں دباتے، کچھ محفوظ نہیں ہوتا۔", "title_another": "{a} کے لیے نئی تاریخ", "day": "دن", "at": "وقت", "choose": "وقت چنیں",
        "free": "یہاں صرف وہ اوقات ہیں جب {a} فارغ ہیں۔ وزٹ {hours} کا ہے۔", "full": "{a} اس دن فارغ نہیں ہیں۔ براہ کرم کوئی اور دن چنیں۔",
        "send": "یہ تاریخ بھیجیں", "back": "واپس جائیں", "title_cancel": "کیا یہ سائٹ وزٹ کی درخواست منسوخ کرنی ہے؟", "yes_cancel": "جی ہاں، منسوخ کریں",
        "tomorrow": "سائٹ وزٹ کل سے آگے ممکن ہے۔", "passed": "یہ وقت گزر چکا ہے۔ براہ کرم کوئی اور تاریخ دیں۔",
        "unclear": "ابھی واضح نہیں کہ یہ محفوظ ہوا یا نہیں۔ دوبارہ دبانے سے پہلے اپنی اپ ڈیٹس دیکھ لیں۔"},
}


def _say(language: str, key: str, **values) -> str:
    """The words with their values as typed; in Urdu the English parts keep their order."""
    text = WORDS[language][key].format(**{k: plain(v) for k, v in values.items()})
    return markup.isolate_english(text) if language == "urdu_script" else text


def on_screen(visit: dict, key: str) -> str:
    """The visit and the time that stood on the screen when a button in this place was pressed (visit_time.code_of). A press runs the
    page again with the records of now, and they can say another time than the one the person looked at."""
    now, place = visit_time.code_of(visit), f"visit_seen_{key}"
    before = st.session_state.get(place, now)
    st.session_state[place] = now
    return before


# ---------- the homeowner ----------
def shows(message: dict) -> list[str]:
    """The visits whose suggested time this answer shows: in the list of visits, in a refusal that names one, or in an answer that could
    not be saved (the time is taken or has passed)."""
    found = []
    for event in message.get("events") or []:
        result = event.get("result") or {}
        if event.get("name") == "site_visit_list":
            found += [v.get("visit_id") for v in result.get("visits") or [] if v.get("status") == visit_time.SUGGESTED]
        elif result.get("suggested"):   # a new request that this suggestion stopped
            found.append(result["suggested"])
        elif event.get("name") in visit_time.STEPS and not result.get("ok") and not result.get("needs_confirmation"):
            found.append((result.get("visit") or {}).get("visit_id"))
    return [vid for vid in dict.fromkeys(found) if vid]


def _is_about(message: dict) -> set[str]:
    """Every visit an answer is about in this sense: then the buttons under an older answer go."""
    told = {((e.get("result") or {}).get("visit") or (((e.get("result") or {}).get("pending") or {}).get("visit_card")) or {}).get("visit_id")
            for e in message.get("events") or [] if e.get("name") in visit_time.STEPS}
    return {vid for vid in told if vid} | set(shows(message))


def show(number: int, messages: list, language: str, busy: bool = False) -> None:
    """What belongs under the answer `number`. Only the newest answer about a visit has its buttons. busy: an answer is being written in
    this run, and a press now would cut it off, so the buttons are grey."""
    later = set().union(*(_is_about(m) for m in messages[number + 1:]), set())
    ids = [vid for vid in shows(messages[number]) if vid not in later]
    if not ids:
        return
    me = accounts.current()
    rows = {v["visit_id"]: v for v in tools.read_rows("site_visits.csv") if me and v["homeowner_id"] == me.id}
    for vid in ids:
        if vid in rows:
            _one(rows[vid], f"{number}_{vid}", language if language in WORDS else "english", busy)


def _one(visit: dict, key: str, language: str, busy: bool) -> None:
    ss, vid = st.session_state, visit["visit_id"]
    told = ss.pop(f"{TOLD}_{vid}", None)
    if told:
        notices.warning(told)
    if visit["status"] != visit_time.SUGGESTED:
        _outcome(visit, language)
        return
    now, visit = ss.get(DECIDING) or {}, dict(visit, seen=on_screen(visit, key))   # _save sends it along
    choice = now.get("choice") if now.get("id") == vid else ""
    {"another": _another, "cancel": _cancel}.get(choice, _three)(visit, key, language, busy)


def _outcome(visit: dict, language: str) -> None:
    """One line with what became of it, from the records: the person pressed a button here."""
    last = visit_time.last_change(visit)
    step = {"approved": visit_time.ACCEPT, "pending": visit_time.ANOTHER, visit_time.CANCELLED: visit_time.CANCEL}.get(visit["status"])
    if step is None or last.get("by") != "homeowner":
        return
    line = plain(visit_time.line({"name": step, "result": {"ok": True, "visit": visit_time.view(visit)}}, language))
    (notices.success if step == visit_time.ACCEPT else notices.info)(markup.isolate_english(line) if language == "urdu_script" else line)


def _rows(step: str, visit: dict, language: str) -> list:
    import one_turn   # here, because one_turn needs the agent, and the agent needs this module's neighbours
    rows = one_turn.card_rows({"tool": step, "args": {}, "visit_card": visit_time.view(visit)}, language)
    there = {one_turn.CARD_ROWS[key][list(WORDS).index(language)] for key in ("architect", "for", "request")}   # the title and the page say these
    return [row for row in rows if row[0] not in there]


def _save(step: str, visit: dict, language: str, **args) -> None:
    """The person's press: the same tool as in the chat, then the page again. It counts for the visit and the time that stood on the
    screen (seen), and for nothing else. The once-only key is the same for every press of this answer while this suggestion waits, so
    a second click saves nothing twice."""
    ss, vid = st.session_state, visit["visit_id"]
    ss.pop(DECIDING, None)
    key = ss.setdefault(f"visit_key_{step}_{vid}_{len(visit_time.changes(vid))}", once_only.new_key())
    try:
        result = mcp_link.run_step(step, {"architect": visit["architect"], **args, "via": "button", "seen": visit["seen"]}, key=key)
        said = visit_time.line({"name": step, "result": result}, language) or result.get("error", "")
    except mcp_link.ServerDown:
        result, said = {}, WORDS[language]["unclear"]
    if not result.get("ok"):
        ss[f"{TOLD}_{vid}"] = markup.isolate_english(plain(said)) if language == "urdu_script" else plain(said)
    st.rerun()


def _three(visit: dict, key: str, language: str, busy: bool) -> None:
    """The suggested time and the three answers. Accept is one press: everything it saves stands on the card."""
    w, passed = WORDS[language], tools.time_passed(visit["date"], visit["time"])

    def warn():   # inside the card, above its note
        if passed:
            st.markdown(f":orange[:material/warning:] {_say(language, 'passed')}")

    third = []

    def cancel_it():   # under the two answers, in the middle of the card
        third.append(st.button(w["cancel"], key=f"visit_cancel_{key}", icon=":material/close:", width="stretch", type="tertiary", disabled=busy))

    _, left, right = cards.decision_card(f"visit_{key}", _say(language, "title", a=visit["architect"]), _rows(visit_time.ACCEPT, visit, language),
                                         w["note"], rtl=language == "urdu_script", extra=warn, under=cancel_it)
    if left.button(w["accept"], key=f"visit_accept_{key}", type="primary", icon=":material/check:", width="stretch", disabled=busy or passed):
        _save(visit_time.ACCEPT, visit, language)
    another = right.button(w["another"], key=f"visit_another_{key}", icon=":material/event:", width="stretch", disabled=busy)
    if another or third[0]:
        st.session_state[DECIDING] = {"id": visit["visit_id"], "choice": "another" if another else "cancel"}
        st.rerun()


def _go_back(place, key: str, language: str, busy: bool) -> None:
    if place.button(WORDS[language]["back"], key=f"visit_back_{key}", icon=":material/arrow_back:", width="stretch", disabled=busy):
        st.session_state.pop(DECIDING, None)
        st.rerun()


def _pick(visit: dict, place: str, words: dict, language: str = "english") -> tuple:
    """A day from tomorrow on and one of its free times: (the day, '11:00 AM' or None). Shown for both people."""
    tomorrow, hours = tools.today() + timedelta(days=1), tools.number(visit, "duration_hours", "site_visits.csv") or tools.UNCLEAR_VISIT_HOURS
    start = tools.slot_moment(visit["date"], visit["time"])
    first = max(start.date(), tomorrow) if start else tomorrow
    left, right = st.columns(2)
    day = left.date_input(words["day"], value=first, min_value=tomorrow, format="DD/MM/YYYY", key=f"visit_day_{place}")
    free = visit_time.free_starts(visit["architect"], day, hours, visit["visit_id"]) if day else []
    if day and visit["date"] == day.isoformat():   # the time that is talked about now is no other time
        free = [at for at in free if at != tools.normalize_time(visit["time"])]
    at = right.selectbox(words["at"], free, index=None, key=f"visit_at_{place}_{day}", disabled=not free, placeholder=words["choose"],
                         format_func=lambda t: t.lstrip("0"))
    if day:
        st.caption(friendly_time.appointment(day.isoformat(), at or "", language))
    return day, at if free else None, bool(free) or not day


def _another(visit: dict, key: str, language: str, busy: bool) -> None:
    w, a = WORDS[language], visit["architect"]

    def choose():
        day, at, any_free = _pick(visit, f"home_{visit['visit_id']}", w, language)
        if not any_free:
            st.markdown(f":orange[:material/event_busy:] {_say(language, 'full', a=a)}")
        hours = friendly_time.hours(visit["duration_hours"], language)
        st.caption(_say(language, "free", a=a, hours=hours) + " " + _say(language, "tomorrow"))
        return day, at

    (day, at), left, right = cards.decision_card(f"visit_{key}", _say(language, "title_another", a=a), [], w["note"], rtl=language == "urdu_script",
                                                 extra=choose)
    if left.button(w["send"], key=f"visit_send_{key}", type="primary", icon=":material/send:", width="stretch", disabled=busy or not at):
        _save(visit_time.ANOTHER, visit, language, date_text=day.isoformat(), time=at)
    _go_back(right, key, language, busy)


def _cancel(visit: dict, key: str, language: str, busy: bool) -> None:
    w = WORDS[language]
    _, left, right = cards.decision_card(f"visit_{key}", _say(language, "title_cancel"), _rows(visit_time.CANCEL, visit, language), w["note"],
                                         rtl=language == "urdu_script")
    if left.button(w["yes_cancel"], key=f"visit_yes_{key}", type="primary", icon=":material/check:", width="stretch", disabled=busy):
        _save(visit_time.CANCEL, visit, language)
    _go_back(right, key, language, busy)


# ---------- the architect ----------
def told_so_far(visit: dict, architect: str = "") -> None:
    """What was suggested and asked before, the oldest first. architect: the name, for the admin; else it is the reader ("You")."""
    changes, who = visit_time.changes(visit["visit_id"]), visit["homeowner_name"]
    if not changes:
        return
    first = changes[0]
    lines = [f"{who} asked at first for {friendly_time.appointment(first['from_date'], first['from_time'])}."]
    for change in changes:
        if change["to_date"]:
            when = friendly_time.appointment(change["to_date"], change["to_time"])
            lines.append(f"{architect or 'You'} suggested {when}." + (f" {'Their' if architect else 'Your'} note: {change['note']}" if change["note"] else "")
                         if change["by"] == "architect" else f"{who} {'asked' if architect else 'asks'} for {when} instead.")
    st.caption("  \n".join(plain(line) for line in lines))


def is_free(visit: dict) -> None:
    """One line on the card of a request: is the architect free at the time that was asked for?"""
    hours, start = tools.number(visit, "duration_hours", "site_visits.csv"), tools.slot_moment(visit["date"], visit["time"])
    if hours is None or start is None:
        return
    clash = tools.busy_with(visit["architect"], start, start + timedelta(hours=hours), visit["visit_id"])
    st.caption(f":orange[:material/event_busy:] You are busy then: {plain(friendly_time.in_text(clash))}." if clash
               else ":green[:material/event_available:] You are free then.")


def form(visit: dict, tell) -> None:
    """Another time, on the card of a request or of a visit that is approved already. tell(result): what the card says in the next run."""
    ss, vid, who, planned = st.session_state, visit["visit_id"], visit["homeowner_name"], visit["status"] == "approved"
    said, title = visit_time.rounds(vid), "Change the date" if planned else "Suggest another time"
    if said >= visit_time.MOST:
        if not planned:
            st.caption(f"You suggested {visit_time.MOST} times already. Please approve this one or reject it with a reason.")
        return
    if not is_open(vid):
        if st.button(title, key=f"v_other_{vid}", icon=":material/event_repeat:", width="stretch"):
            ss["visit_form"] = vid
            st.rerun()
        return
    st.markdown(f"**{title}**")
    day, at, any_free = _pick(visit, f"arch_{vid}", {"day": "Day", "at": "Time (only when you are free)", "choose": "Choose a time"})
    if not any_free:
        st.markdown(":orange[:material/event_busy:] You are not free on this day. Please choose another day.")
    note = st.text_input(f"A note for {plain(who)} (optional)", max_chars=visit_time.NOTE_MAX, key=f"visit_note_{vid}",
                         placeholder="For example: I am at another site on that morning.")
    left, right = st.columns(2)
    if left.button(f"Send to {plain(who)}", key=f"visit_suggest_{vid}", type="primary", icon=":material/send:", width="stretch", disabled=not at):
        ss.pop("visit_form", None)
        tell(visit_time.suggest(vid, day, at, note))
    if right.button("Go back", key=f"visit_form_back_{vid}", icon=":material/arrow_back:", width="stretch"):
        ss.pop("visit_form", None)
        st.rerun()
    left_over = visit_time.MOST - said - 1
    st.caption(f"{plain(who)} accepts it, gives another date or cancels the visit. A site visit is possible from tomorrow on, between 9 AM and 6 PM. "
               "After this one you can suggest " + ("one more time." if left_over == 1 else f"{left_over} more times." if left_over else "no other time for this visit."))


def is_open(visit_id: str) -> bool:
    """The form for another time stands open on this visit's card. Then its other buttons are away (two blue ones side by side ask for a mistake)."""
    return st.session_state.get("visit_form") == visit_id


def waits(visit: dict) -> None:
    """On the card of a visit whose other time waits for the homeowner."""
    st.markdown(f"Waits for the answer of {plain(visit['homeowner_name'])}. Sent: {plain(friendly_time.moment(visit['replied_at']))}. This time is kept "
                "free for the visit.")
