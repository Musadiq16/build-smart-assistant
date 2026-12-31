# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Free days and times as buttons (29 December 2026, an idea the project owner liked in the first design talks). When a person wants a
consultation with one architect and has not named the day and the time yet, this card stands under the newest answer: the next days on which
the architect is free, the free times of the chosen day, and Continue.

  wanted(messages, me)   the architect and the day the person already named, or None: then there is no card
  draw(...)              the card. Continue sends a sentence, as if the person had written it

Nothing is saved here and Gemini is not asked: the free times come from the same function as in the chat, and after the sentence the Yes
card comes, as always. Typing a day and a time works as before.
"""
import re
import time
from datetime import date

import streamlit as st

import cards
import friendly_time
import markup
import new_request
import tools

DAYS_SHOWN, KEPT_SECONDS = 8, 60
FREE, BOOK = "find_architects_free_times", "consultation_book"
MEET = re.compile(r"\bconsult\w*|\bappointment\b|\bmeet(?:ing)?\b|\bmulaqat\b|\bmiln[ae]\b|مشاورت|ملاقات|کنسلٹ|ملنا", re.IGNORECASE)
OTHER_WISH = re.compile(r"\bvisit\b|\bhir(?:e|ing|ed)\b|\bcancel\b|وزٹ|ہائر|منسوخ", re.IGNORECASE)
WORDS = {
    "english": {"title": "Pick a time with {name}", "day": "Day", "time": "Time", "go": "Continue", "choose": "Now choose a time",
                "more": "Only free times are shown. For another day, just type it.", "ask": "I want to book a consultation with {name} on {day} at {time}"},
    "roman_urdu": {"title": "{name} ke sath waqt chunein", "day": "Din", "time": "Waqt", "go": "Aage barhein", "choose": "Ab waqt chunein",
                   "more": "Sirf free auqaat dikhaye gaye hain. Kisi aur din ke liye bas likh dein.",
                   "ask": "Mujhe {name} ke sath {day} ko {time} par consultation book karni hai"},
    "urdu_script": {"title": "{name} کے ساتھ وقت چنیں", "day": "دن", "time": "وقت", "go": "آگے بڑھیں", "choose": "اب وقت چنیں",
                    "more": "صرف فارغ اوقات دکھائے گئے ہیں۔ کسی اور دن کے لیے بس لکھ دیں۔",
                    "ask": "مجھے {name} کے ساتھ {day} کو {time} پر مشاورت بک کرنی ہے"},
}
STYLE = """<style>
[class*="st-key-pick_card"] { padding: 1.25rem 1.5rem; }
[class*="st-key-pick_card_rtl"], [class*="st-key-pick_card_rtl"] :is(p, h5) { direction: rtl; text-align: right; }
</style>"""


def _one(names: set) -> str:
    return next(iter(names)) if len(names) == 1 else ""


def _said(messages: list) -> list[str]:
    return [str(m.get("text") or "") for m in messages if m.get("role") == "user"]


def wanted(messages: list, me) -> tuple[str, str] | None:
    """
    (architect, day or "") for the newest answer. Its tools tell it: one architect's free times, or a booking whose time was not free. With
    no tool, the person's own words: a consultation, one architect, and not both a day and a time. A waiting card, a request that was
    saved, or a request with this architect that is open already: no card.
    """
    last = messages[-1] if messages else {}
    if last.get("role") != "assistant" or last.get("pending") or last.get("done") or last.get("opened") or not last.get("prompt"):
        return None
    events, name, day = last.get("events") or [], "", ""
    for event in events:
        args, result = event.get("args") or {}, event.get("result") or {}
        if event.get("name") == FREE:
            name, day = str(args.get("architect") or ""), str(args.get("date_text") or "")
        elif event.get("name") == BOOK and result.get("other_free_slots_of_this_architect"):
            name, day = str(args.get("architect") or ""), str(args.get("date_text") or "")
        elif event.get("name") != "find_architects_search":
            return None   # the answer is about something else, or the booking was refused for another reason
    if not name:
        said = (_said(messages) or [""])[-1]
        wish = " ".join([*_said(messages)[-2:-1], said]) if new_request.architects_in(said) else said
        if not MEET.search(wish) or OTHER_WISH.search(said) or (new_request._has_day(said) and new_request._clocks(said)):
            return None
        name = _one(new_request.architects_in(said))
    row = tools.find_architect_row(name) if name else None
    if not row or row["available_for_projects"] != "yes" or (me is not None and tools.open_consultation(me.id, row["architect"])):
        return None
    return row["architect"], tools.normalize_date(day) if day else ""


def free_days(architect: str, number: int = 0) -> dict:
    """{"2026-12-30": ["10:00 AM", ...]}, the nearest days first. Looked up for each new answer and once a minute, not for every press."""
    kept, asked = st.session_state.get("free_days"), (architect, number)
    if not kept or kept[0] != asked or time.monotonic() - kept[1] > KEPT_SECONDS:
        found = {}
        for slot in tools.find_architects_free_times.__wrapped__(architect=architect, limit=0).get("free_slots") or []:   # a look, no row in the log
            found.setdefault(slot["date"], []).append(slot["time"])
        kept = st.session_state["free_days"] = (asked, time.monotonic(), found)
    return kept[2]


def sentence(architect: str, day: str, clock: str, language: str) -> str:
    """'I want to book a consultation with Areeba Ahmad on 30 December at 11:00 AM': the year only when it is not this year."""
    then = date.fromisoformat(day)
    months = friendly_time.URDU_MONTHS if language == "urdu_script" else ("January", "February", "March", "April", "May", "June", "July", "August",
                                                                          "September", "October", "November", "December")
    said = f"{then.day} {months[then.month - 1]}" + (f" {then.year}" if then.year != tools.today().year else "")
    return WORDS[language]["ask"].format(name=architect, day=said, time=clock.lstrip("0"))


def leaf(day_text: str, language: str) -> str:
    """'Wed **30** Dec': on the card the three stand under each other, like a leaf of a calendar (card_look.py)."""
    day = date.fromisoformat(day_text)
    month = (friendly_time.URDU_MONTHS if language == "urdu_script" else friendly_time.SHORT_MONTHS)[day.month - 1]
    return f"{friendly_time.WEEKDAYS[language][day.weekday()]} **{day.day}** {month}"


def draw(number: int, architect: str, asked: str, language: str, send, busy: bool = False) -> None:
    """send(text): the sentence goes into the chat as the person's own message. asked: the day the person named already."""
    days, words, rtl = free_days(architect, number), WORDS[language], language == "urdu_script"
    if not days:
        return
    shown = list(days)[:DAYS_SHOWN]
    if asked in days and asked not in shown:
        shown.append(asked)
    with st.container(border=True, key=f"pick_card_{'rtl_' if rtl else ''}{number}", gap="small"):
        title = words["title"].format(name=markup.screen_text(architect))
        st.markdown(f"##### {markup.isolate_english(title) if rtl else title}")
        day = st.pills(words["day"], shown, default=asked if asked in shown else shown[0], required=True, width="stretch", key=f"pick_day_{number}",
                       format_func=lambda d: leaf(d, language), disabled=busy)
        clock = st.pills(words["time"], days.get(day) or [], width="stretch", key=f"pick_time_{number}_{day}", format_func=lambda t: cards.in_order(t.lstrip("0")), disabled=busy)
        st.caption(words["more"])
        with st.container(horizontal=True, vertical_alignment="center", key=f"pick_foot_{number}"):   # what is chosen, beside the button that sends it
            chosen = markup.screen_text(friendly_time.appointment(day, clock, language)) if day and clock else ""
            st.markdown(f"**{cards.in_order(chosen) if rtl else chosen}**" if chosen else f":gray[{words['choose']}]", width="stretch")
            if st.button(words["go"], type="primary", key=f"pick_go_{number}", disabled=busy or not (day and clock)):
                send(sentence(architect, day, clock, language))
