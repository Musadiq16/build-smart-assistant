# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
The card that asks for a decision (UI part 1): a title, one row per fact, "Nothing is saved until you say yes." and its two
buttons, inside one tinted box. It is the Yes card of a booking, a hire or visit request and Forget me (app.py), the card of
Accept and Reject under an agreement (agreement_ui.py) and the architect's Meeting held question (architect_page.py).

This file only draws. The rows come from the waiting action or the saved record, never from Gemini's words. The caller makes
the two buttons, so their words, keys and actions stay where they were.
"""
import re

import streamlit as st

import markup
from language import URDU_SCRIPT

# Fixed text of our own, never a user's. The containers are found by their keys (st-key-decision_card...).
STYLE = """<style>
[class*="st-key-decision_card"] { padding: 1.25rem 1.5rem 1.375rem; }
[class*="st-key-decision_card"] h4 { font-size: 1.5rem; }
[class*="st-key-decision_card_rtl"] { direction: rtl; }
[class*="st-key-decision_card_rtl"] :is(p, h4) { direction: rtl; unicode-bidi: isolate; text-align: right; }
[class*="st-key-fact_card"] { padding: 1.125rem 1.25rem 1.25rem; }
[class*="st-key-fact_card"] h4 { font-size: 1.1875rem; }
[class*="st-key-fact_card_rtl"] { direction: rtl; }
[class*="st-key-fact_card_rtl"] :is(p, h4) { direction: rtl; unicode-bidi: isolate; text-align: right; }
[class*="st-key-filecard_rtl"], [class*="st-key-filecard_rtl"] p { direction: rtl; text-align: right; }
[class*="st-key-done_card"] { padding: 1rem 1.25rem; }
ol.bs-way.bs-way { display: grid; grid-auto-flow: column; grid-auto-columns: 1fr; gap: 0.375rem; list-style: none; margin: 0.125rem 0 0; padding: 0; font-size: 0.875rem; line-height: 1.35; color: #5B6679; }
ol.bs-way > li { margin: 0; padding: 0; min-width: 0; }
.bs-way li::before { content: ""; display: block; height: 5px; border-radius: 3px; background: #D9E0EB; margin-bottom: 0.375rem; }
.bs-way .done { color: #1B2333; } .bs-way .done::before { background: #1E9E4A; }
.bs-way .now { color: #1459B8; font-weight: 600; } .bs-way .now::before { background: #1A73E8; }
.bs-way .stopped { color: #8C1D18; font-weight: 600; } .bs-way .stopped::before { background: #B3261E; }
[class*="st-key-done_card_rtl"] { direction: rtl; }
[class*="st-key-done_card_rtl"] :is(p, h5) { direction: rtl; unicode-bidi: isolate; text-align: right; }
</style>"""


def in_order(value: str) -> str:
    """A value on an Urdu card in its own order: a name, a time or a sentence with no Urdu letter is isolated as a whole."""
    if URDU_SCRIPT.search(value) or not re.search("[A-Za-z]", value):
        return markup.isolate_english(value)
    return f"{markup.LRI}{value}{markup.PDI}"


def _rows(rows: list, shown, rtl: bool) -> None:
    for label, value in rows:
        left, right = st.columns([1, 3], gap="xxsmall", vertical_alignment="center")   # on a phone: the label over its value
        left.markdown(f":gray[{shown(label)}]")
        lines = [" ".join(part.split()) for part in value.split("\n") if part.strip()]   # each on its own, so the bold holds
        right.markdown("  \n".join(f"**{in_order(line) if rtl else line}**" for line in lines))


def way(names: tuple, done: int, stopped: str = "") -> None:
    """The steps of something as one line: done ones green, the open one blue and bold, later ones gray (30 December 2026). done: how many are
    done. stopped: it ended after the first step, and this word says how ("Rejected"). Fixed words of ours only."""
    steps = [(name, "done" if n < done else "now" if n == done else "later") for n, name in enumerate(names)]
    if stopped:
        steps = [(names[0], "done"), (stopped, "stopped"), *((name, "later") for name in names[2:])]
    now = next((name for name, state in steps if state in ("now", "stopped")), names[-1])
    st.html(f'<ol class="bs-way" aria-label="Steps, now: {now}">' + "".join(f'<li class="{state}">{name}</li>' for name, state in steps) + "</ol>")


def fact_card(key: str, title: str, rows: list, rtl: bool = False):
    """A card with a title and its facts. The caller goes on inside it: the PDF of an agreement and its two buttons (agreement_ui.py)."""
    shown = markup.isolate_english if rtl else str
    box = st.container(border=True, key=f"fact_card_{'rtl_' if rtl else ''}{key}", gap="small")
    with box:
        st.markdown(f"#### {shown(title)}")
        _rows(rows, shown, rtl)
    return box


def file_row(key: str, title: str, rtl: bool = False):
    """What a PDF is, on a card of its own, and the place for its buttons beside it. No title: only the place, on a card that is open."""
    if not title:
        return st.container(horizontal=True, gap="small", key=f"pdf_row{'_rtl' if rtl else ''}{key}")
    with st.container(border=True, key=f"filecard_{'rtl_' if rtl else ''}{key}"):
        row = st.container(horizontal=True, vertical_alignment="center", gap="small", key=f"pdf_row{'_rtl' if rtl else ''}{key}")
        row.markdown(f"**{markup.isolate_english(title) if rtl else title}**", width="stretch")
    return row


def done_card(key: str, title: str, rows: list, note: str = "", rtl: bool = False) -> None:
    """What a Yes saved (29 December 2026): the same rows as on the card that asked, with a green tick and without buttons."""
    shown = markup.isolate_english if rtl else str
    with st.container(border=True, key=f"done_card_{'rtl_' if rtl else ''}{key}", gap="small"):
        st.markdown(f"##### :green[:material/check_circle:] {shown(title)}")
        _rows(rows, shown, rtl)
        if note:
            st.caption(shown(note))


def decision_card(key: str, title: str, rows: list, note: str, rtl: bool = False, text: str = "", extra=None, under=None):
    """
    Draw the card. rows: (label, value) pairs, the values already escaped (markup.screen_text); a value of several lines (the changes
    to a drawing) keeps them. text: a sentence instead of rows (Forget me). extra(): drawn above the note, inside the card (the reasons of a rejection). rtl: an Urdu card reads
    right to left, its English parts in order. under(): drawn below the two answers (a third one). Returns (what extra() gave, the place of Yes, the place of the other answer).
    """
    shown = markup.isolate_english if rtl else str
    with st.container(border=True, key=f"decision_card_{'rtl_' if rtl else ''}{key}", gap="small"):
        st.markdown(f"#### {shown(title)}")
        if text:
            st.markdown(shown(text))
        _rows(rows, shown, rtl)
        chosen = extra() if extra else None
        st.caption(shown(note))
        yes, no = st.columns(2)
        if under:
            under()
    return chosen, yes, no
