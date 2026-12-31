# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
The one place where the tools are named and described (the MCP task, 26 December 2026).

Everything else is built from this file: the MCP server's tool list (mcp_server.py), what Gemini is told (agent.py gets it
from the server), the actions and their inputs (tools.ACTIONS) and the list of steps that save something. A tool or an
action added here, with its Python function in tools.py, appears in the app and in the server with no second change.

This module imports nothing of the app. as_kind() is the one check of an input's kind, for the app and for the server.

A tool: its line in Gemini's instructions ("prompt"; without one, its description), its description, its inputs (in the
order Gemini sees them) and its actions. An action: the inputs it needs, the inputs it may have, and "saves" when it writes
a record (then it runs once per once-only key, and on the screen only after a Yes, unless it says asks=False because a lock
of its own asks). A tool with no choice of action has one action named "". "code" are inputs the app's own code sends (a
button, a card): Gemini never sees them, and they are refused as arguments of a call.
"""
import re

TEXT, NUMBER = "string", "number"


def as_kind(value, kind: str):
    """The value as its input wants it, or None when it is not of that kind. A number sent as text ("200", "1,125") becomes the
    number, and a number sent for a text becomes text."""
    if kind == NUMBER:
        if isinstance(value, str) and re.fullmatch(r"\s*\d+(?:\.\d+)?\s*", value.replace(",", "")):
            value = float(value.replace(",", ""))
            value = int(value) if value.is_integer() else value
        return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        value = str(int(value) if float(value).is_integer() else value)
    return value if isinstance(value, str) else None


def _text(description: str) -> dict:
    return {"type": TEXT, "description": description}


def _number(description: str) -> dict:
    return {"type": NUMBER, "description": description}


def action(needs=(), may=(), saves: bool = False, code=(), asks: bool = True) -> dict:
    return {"needs": tuple(needs), "may": tuple(may), "saves": saves, "code": tuple(code), "asks": saves and asks}


TOOLS = {
    "find_architects": {
        "prompt":
            "find architects (action search: by city, specialty, maximum rate, and a design fee estimate\n"
            "  if the plot size is given), see who is free (action free_times), or show an architect's portfolio (action\n"
            "  portfolio: their past projects, so the homeowner can judge their work)",
        "description":
            "Find architects and their free times. Use action 'search' to list architects who are taking "
            "new projects (filter by city, kind of work or highest rate; with the plot size it also gives "
            "a design fee estimate). Use action 'free_times' to see who is free: free consultation slots "
            "for the next 30 days, made from each architect's working hours, of everyone or one architect, "
            "on a date or at a time; if the asked time is not free it gives the reason and the nearest free "
            "times. Use action 'portfolio' to show one architect's past projects (type, city, year, size, "
            "real client work or academic) with their title, experience and rate, when the person asks why "
            "to choose them or wants to see their work; the buttons for the full portfolio (the architect's own "
            "PDF) and the quick summary come under the reply; call it once per architect to compare two.",
        "inputs": {
            "city": _text("search: city, e.g. Peshawar"),
            "specialty": _text("search: kind of work, e.g. Residential, Commercial or Interior"),
            "max_rate": _number("search: highest rate in PKR per square foot"),
            "plot_size_sqft": _number("search: plot or covered area in square feet, to estimate the design fee"),
            "architect": _text("free_times (optional) and portfolio: the architect's full name"),
            "date": _text("free_times: date as YYYY-MM-DD"),
            "time": _text("free_times: time like 10:00 AM or 04:00 PM"),
            "project_type": _text("portfolio, optional: only this kind of project, e.g. Residential, Commercial, Heritage"),
        },
        "required": (),   # Gemini may leave the action out here: tools.split_call reads it from the inputs
        "actions": {
            "search": action(may=("city", "specialty", "max_rate", "plot_size_sqft")),
            "free_times": action(may=("architect", "date", "time")),
            "portfolio": action(needs=("architect",), may=("project_type",)),
        },
    },
    "consultation": {
        "prompt":
            "book a consultation request (action book), show the homeowner's consultations (action list), or ask for another time for a\n"
            "  meeting they have already (action another_time; action keep_time takes that wish back)",
        "description":
            "The homeowner's consultations. Use action 'book' to book a consultation request in a free "
            "slot (writes a new row with status pending; only when you know the "
            "architect, the date and the time). Use action 'list' to show this homeowner's consultations, "
            "each with its status and next step, for example to see whether a booking went through or was "
            "accepted. Use action 'ask_confirmation' when the homeowner says that the meeting with an architect was "
            "held: after their yes, the architect is asked once to confirm it. Use action 'another_time' when they cannot come to a "
            "meeting they have, or want to move it to another day or time (never book a second one for that): the old time stays until "
            "the architect agrees. Use action 'keep_time' when they take that wish back and the old time should stay.",
        "inputs": {
            "architect": _text("book: the architect's full name; every other action: optional, only when the person named one"),
            "date": _text("book, and the new day for another_time: date as YYYY-MM-DD"),
            "time": _text("book, and the new time for another_time: time like 10:00 AM"),
            "message": _text("book, optional: a note about the project"),
        },
        "required": ("action",),
        "actions": {
            "book": action(needs=("architect", "date", "time"), may=("message",), saves=True),
            "list": action(),
            "ask_confirmation": action(may=("architect",), saves=True, code=("consultation_id",)),
            # 31 December 2026 (new_time.py). seen: the meeting or the wish that stood on the card or the screen that was answered
            "another_time": action(may=("architect", "date", "time"), saves=True, code=("via", "seen")),
            "keep_time": action(may=("architect",), saves=True, code=("via", "seen")),
        },
    },
    "hiring": {
        "prompt":
            "send a hire request (action send_request), show the agreement the architect sent (action\n"
            "  show_agreement: contract PDF, final cost, timeline, terms), record the homeowner's own decision to accept or\n"
            "  reject it (action decide), show their hire requests, agreements and projects (action list), or say how far their\n"
            "  whole project is: every step, its health and whose turn it is (action status)",
        "description":
            "Hiring an architect, the agreement and the project. Use action 'send_request' to send a hire "
            "request (call consultation list first; the code refuses it unless that architect accepted a "
            "consultation and confirmed that the meeting was held). Use action 'show_agreement' to deliver the "
            "agreement the architect prepared: contract PDF, final cost, timeline, terms and status; "
            "if there is none it says why. Use action 'decide' to record the homeowner's own accept or "
            "reject (accept starts the project): only after show_agreement showed it in an earlier "
            "message and the homeowner clearly said accept or reject; if they ask to accept or reject "
            "before they have seen it, call show_agreement instead. Use action 'list' to show their hire "
            "requests, agreements and projects with their status. Use action 'status' when they ask how far "
            "their project is as a whole, what has happened so far, what comes next or whose turn it is: it reads all "
            "their records and gives every step from the consultation to the site visits, the project's health "
            "(on track, running late, stopped, complete), who has to act now and since when.",
        "inputs": {
            "architect": _text("send_request and decide: the architect's full name; show_agreement and status: optional"),
            "project_note": _text("send_request: short project description, up to 200 characters, from what the person said; "
                                  "name a kind of project (house, shop, interior) only when they said it"),
            "project_city": _text("send_request: the city where the project will be built, only when the person said it (it may "
                                  "be a different city from the architect's). Never guess it: leave it out, and the app asks "
                                  "them. A city that is not one of the architects' cities is allowed: send the name the "
                                  "person typed."),
            "decision": _text("decide: accept or reject"),
        },
        "required": ("action",),
        "actions": {
            "send_request": action(needs=("architect", "project_note", "project_city"), saves=True),
            "show_agreement": action(may=("architect",)),
            "decide": action(needs=("architect", "decision"), saves=True, code=("reason", "via"), asks=False),   # the agreement lock asks
            "list": action(),
            "status": action(may=("architect",)),   # 30 December 2026, project_status.py
        },
    },
    "site_visit": {
        "prompt":
            "the running project after the agreement: request a site visit from the homeowner's own project architect\n"
            "  (action request), show their site visits and the architect's site visit reports (action list), move a visit to another\n"
            "  time (action another_time; keep_time takes that wish back), answer the other time the architect suggested for a visit\n"
            "  (actions accept_time, another_time, cancel_request), show the\n"
            "  drawings the architect sent (action drawings), ask the architect for the drawing (action ask_drawing),\n"
            "  send the changes the homeowner wants (action drawing_changes) or approve the drawing (action approve_drawing)",
        "description":
            "The homeowner's active project: site visits and drawings. Use action 'request' to ask the homeowner's own project "
            "architect for a visit (writes a new row with status pending). Use action 'list' to show their "
            "site visits with their status, and the architect's reports: report type, inspection date, "
            "work completed (%), phase, observations and notes, photos and the report PDF. "
            "The architect may suggest another time for a visit (status suggested): then use action 'accept_time' when the homeowner "
            "says that this time is fine, 'another_time' with the date and the time when they give another one for the same visit, or "
            "'cancel_request' when they do not want this visit any more. "
            "When the homeowner cannot come to a visit they have, or wants to move it, use 'another_time' too: a visit that is approved keeps "
            "its old time until the architect agrees. Use 'keep_time' when they take that wish back. "
            "The architect sends drawings (plans, 'naqsha', layout) as PDFs in four stages, and each can have several versions. "
            "Use action 'drawings' when the homeowner asks whether a drawing has come, wants to open one, asks which one is new, "
            "old or final, or whether the architect made the changes. Use action 'ask_drawing' when they want the architect to "
            "send the drawing. Use action 'drawing_changes' when they say what should be different in the drawing they got. Use "
            "action 'approve_drawing' only when they say that they approve that drawing. The app shows its own card and asks "
            "for their yes before anything is sent.",
        "inputs": {
            "architect": _text("request: their project architect; every other action: optional, only when the person named one"),
            "date": _text("request and another_time: date as YYYY-MM-DD"),
            "time": _text("request and another_time: start time like 10:00 AM"),
            "duration_hours": _number("request: length of the visit, 1 to 4 hours; another_time: only when the person changes it"),
            "purpose": _text("request: what the architect should check"),
            "notes": _text("request, optional: notes for the architect"),
            "version": _number("drawings, optional: only when the person names a version, e.g. 1"),
            "stage": _number("drawings, optional: only when the person names a stage, 1 to 4"),
            "changes": _text("drawing_changes: what should change, each change on its own line, in the person's own words"),
        },
        "required": ("action",),
        "actions": {
            "request": action(needs=("architect", "date", "time", "duration_hours", "purpose"), may=("notes",), saves=True),
            "list": action(may=("architect",)),
            # seen: which record stood on the card or the screen that was answered; an answer never lands on another one
            "accept_time": action(may=("architect",), saves=True, code=("via", "seen")),
            "another_time": action(may=("architect", "date", "time", "duration_hours"), saves=True, code=("via", "seen")),
            "cancel_request": action(may=("architect",), saves=True, code=("via", "seen")),
            "keep_time": action(may=("architect",), saves=True, code=("via", "seen")),   # 31 December 2026, new_time.py
            "drawings": action(may=("architect", "version", "stage")),
            "ask_drawing": action(may=("architect",), saves=True, code=("words", "via")),
            "drawing_changes": action(may=("architect", "changes"), saves=True, code=("via", "seen")),
            "approve_drawing": action(may=("architect",), saves=True, code=("via", "seen")),
        },
    },
    "rules_and_fees": {
        "prompt":
            "answer questions about how Build Smart works from the Build Smart rulebook",
        "description":
            "Answer from the Build Smart rulebook (RAG): how Build Smart works, its steps, rules, limits, "
            "fees and privacy, and what the assistant can and cannot do. Use it for every question about "
            "the rules, also one the rulebook may not cover (for example about contractors). Returns up to "
            "3 sections with their source, or found=false. Answer only from the sections. Not for the "
            "homeowner's own records.",
        "inputs": {"question": _text("The person's question, written in English, in one short sentence")},
        "required": ("question",),
        "actions": {"": action(needs=("question",))},
    },
}

# Who may call a tool. Every tool of today works for the signed-in homeowner; a tool for another role names it itself.
DEFAULT_ROLES = ("homeowner",)


def step_name(tool: str, action_name: str) -> str:
    return f"{tool}_{action_name}" if action_name else tool


def steps() -> dict:
    """{step: (tool, action, what the action is)} for every step."""
    return {step_name(tool, name): (tool, name, what)
            for tool, spec in TOOLS.items() for name, what in spec["actions"].items()}


def actions() -> dict:
    """{tool: {action: (needed inputs, optional inputs)}} (tools.ACTIONS)."""
    return {tool: {name: (what["needs"], what["may"]) for name, what in spec["actions"].items()}
            for tool, spec in TOOLS.items()}


def saving_steps() -> set:
    """The steps that write records."""
    return {step for step, (_, _, what) in steps().items() if what["saves"]}


def asking_steps() -> set:
    """The steps that run on the screen only after the person said yes to exactly that action."""
    return {step for step, (_, _, what) in steps().items() if what["asks"]}


def prompt_lines() -> str:
    """The tools in Gemini's instructions, one entry each."""
    return "\n".join(f"- {name}: {spec.get('prompt') or spec['description']}" for name, spec in TOOLS.items())


def number_word(number: int) -> str:
    words = ("no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve")
    return words[number] if number < len(words) else str(number)


def roles(tool: str) -> tuple:
    return TOOLS[tool].get("roles", DEFAULT_ROLES)


def input_schema(tool: str) -> dict:
    """The JSON schema of one tool's inputs, as the server publishes it."""
    spec = TOOLS[tool]
    properties = {}
    names = [name for name in spec["actions"] if name]
    if names:
        properties["action"] = {"type": TEXT, "enum": names, "description": "What to do: " + ", ".join(names)}
    properties.update({name: dict(value) for name, value in spec["inputs"].items()})
    schema = {"type": "object", "properties": properties}
    if spec["required"]:
        schema["required"] = list(spec["required"])
    return schema


# What travels beside a call, in the request's "meta": who is asking and in which circumstances. The app sets these from the
# live login (mcp_link.py); Gemini never sees or sets them.
META_WHO = "buildsmart/who"          # {"role": ..., "id": ..., "mark": the fingerprint of the login, when there is one}
META_DAY = "buildsmart/day"          # the session's demo date, or "real"
META_WHERE = "buildsmart/where"      # where the action comes from, for the activity log
META_CHAT = "buildsmart/chat"        # the chat id of the guard log
META_CHAT_REF = "buildsmart/chatref"   # the label of the saved chat
META_LIMIT = "buildsmart/limit"      # the account key of the rulebook search limit
META_LEFT = "buildsmart/left"        # seconds left of this message, when a message is being answered
META_MODE = "buildsmart/mode"        # "check": run every check of a saving step, write nothing
META_KEY = "buildsmart/key"          # the once-only key of a saving call
META_CODE = "buildsmart/code"        # the inputs only the app's code sends
META_EXACT = "buildsmart/exact"      # the app already chose the step; its own checks of the inputs speak
META_SHOWN = "buildsmart/shown"      # the agreement a decision button was pressed under
META_ORDERS = "buildsmart/orders"    # back: what is said to Gemini only in this result (orders.py)
META_FILES = "buildsmart/files"      # back: our files the server has loaded, with their time and size
META_PID = "buildsmart/pid"          # back: the server's process id
