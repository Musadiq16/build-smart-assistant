# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
The instructions for Gemini inside a tool result (security fixes, 25 December 2026).

A tool result holds facts and instructions side by side: "The homeowner can only see their own records here. Say so in one
short line and offer to ...". Gemini sometimes repeated the second half word for word, and the person read an instruction
that was not for them. So an instruction is marked where it is written:

    error("More than one architect fits ... " + order("Ask which one they mean."))

order() gives the same text back, so no tool result changes. It only remembers the text for THIS turn, in a list that belongs
to the turn (a context variable, like limits.turn): the next turn, and another person's turn at the same moment, know nothing
of it. The reply check takes a copy out of the reply (reply_rules.instruction_repeated).

What to mark: only what Gemini shall do ("Ask what the project is about."). A fact, or a next step for the person ("Ask for
another date or time, or name an architect"), is never marked: it may stand in a reply.

This module imports nothing of the app, so every module can use it.
"""
import contextvars

_turn = contextvars.ContextVar("build_smart_orders", default=None)


def start_turn():
    """From here the instructions are remembered (agent.run_turn). What it returns goes to end_turn."""
    return _turn.set([])


def end_turn(token) -> None:
    _turn.reset(token)


def order(text: str, skip: int = 0) -> str:
    """Marks an instruction for Gemini and returns it unchanged. skip: how many of its first sentences are facts."""
    marked = _turn.get()
    if marked is not None and (text, skip) not in marked:
        marked.append((text, skip))
    return text


def of_this_turn() -> list[tuple[str, int]]:
    """(text, skip) of every instruction marked in this turn; empty outside a turn."""
    return list(_turn.get() or [])
