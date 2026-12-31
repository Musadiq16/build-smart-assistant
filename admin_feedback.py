# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
The admin's Feedback tab (Health): what people said about the answers, how often a rule in code had to correct a reply, and the open
problems, the one that happened to the most different people first. Names, emails and numbers are hidden.

The tab only shows. A person repairs the cause, in the code, the rulebook or the instructions (learning.py says how), and the agent
never changes its own rules.
"""
import functools
import re

import streamlit as st

import access
import admin_dashboard
import admin_today   # its table()
import guard_rails
import guards
import learning
import message_schema

DAYS, SHOWN = 30, 15
FROM = {"homeowner": "👎 by a person", "lock": "Corrected by code", "test": "Test", "chat": "Live chat check"}
SHORT = {"facts": "wrong facts", "asked": "not asked for", "missing": "incomplete", "unclear": "unclear"}   # short enough for a card on a phone
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")


@functools.lru_cache(maxsize=4)
def _people(names: frozenset) -> re.Pattern:
    """One pattern for all these names, the longest first. A name is a whole word: "Ali" leaves "specialist" alone. An Urdu letter
    next to it does not make it another word."""
    words = "|".join(re.escape(name).replace("\\ ", r"\s+") for name in sorted(names, key=len, reverse=True))
    return re.compile(rf"(?<![A-Za-z0-9])(?:{words})(?![A-Za-z0-9])", re.IGNORECASE)


def mask_for_screen(text: str) -> str:
    """A lesson's text for the admin's screen: keys, CNIC, card and phone numbers, emails and homeowners' names hidden (F16: also
    of people who have an account and no record yet)."""
    shown = guard_rails.redact(message_schema.mask(str(text or "")))
    shown = EMAIL.sub("[email]", shown)
    names = frozenset(guards.homeowner_names() | {name.lower() for name in guards.account_names()})
    return _people(names).sub("[person]", shown) if names else shown


def _went_wrong(group: dict) -> str:
    """A 👎 in the person's words; a correction as its kind, with the names and numbers already out (learning.group_key)."""
    if group["source"] == "lock":
        return group["key"].removeprefix("lock: ").capitalize()
    first = group["lessons"][0]
    return first["details"] if group["source"] == "homeowner" else first["problem"]


def cards_html(said: dict, open_problems: int) -> str:
    card, chip = admin_dashboard.card, admin_dashboard.chip
    why = "".join(chip("red", f"{number} {SHORT[reason]}") for reason, number in said["reasons"])
    return '<div class="dash">' + "".join([
        card("Good", said["up"], "thumb_up", "green", f"answers, last {DAYS} days"),
        card("Not good", said["down"], "thumb_down", "red", why or f"answers, last {DAYS} days"),
        card("Corrected", said["fixed"], "rule", "blue", f"by code, in {said['turns']:,} message{'' if said['turns'] == 1 else 's'}"),
        card("Problems", open_problems, "flag", "yellow", "open, for the team to repair"),
    ]) + "</div>"


@guards.names_once()   # the names to hide are read once for all the texts of this screen run
def feedback_tab() -> None:
    if access.admin_here(st.session_state) is None:
        return
    st.caption("What people and the checks found wrong. The assistant never changes its own rules: the team repairs the cause, and the "
               "question becomes a test, so the problem cannot come back unseen.")
    problems = learning.groups()
    st.html(cards_html(learning.summary(DAYS), len(problems)))
    st.markdown("**Open problems**")
    if not problems:
        st.caption("No open problem.")
        return
    st.caption("The problem that happened to the most different people comes first. Names, emails and numbers are hidden here.")
    admin_today.table([{"#": n, "People": g["accounts"], "Times": g["total"], "From": FROM.get(g["source"], g["source"]),
                        "What went wrong": mask_for_screen(_went_wrong(g))[:110], "Message": mask_for_screen(g["lessons"][0]["message"])[:90]}
                       for n, g in enumerate(problems[:SHOWN], 1)], "feedback_problems",
                      {"#": 44, "People": 70, "Times": 60, "From": 150, "What went wrong": 300, "Message": 280})
    if len(problems) > SHOWN:
        st.caption(f"{len(problems) - SHOWN} more: the team sees all of them with improve.py.")
