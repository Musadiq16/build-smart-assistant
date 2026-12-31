# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Build Smart AI Assistant, version 6, part 2: the error path. Where every error goes, and how it
is fixed.

The instructor asked for a clear pattern for where errors go and how they are resolved. The
pattern here has four parts, the same for every error:

  1. Catch     each step of a turn catches its own errors, so the chat never stops.
  2. Name      each error gets one type from ERROR_TYPES below (the step it happened in).
  3. Record    every error goes to one place: learning/errors.csv. No API key and no secret
               is ever written there, and a message that held a secret is not written at all.
  4. Resolve   the table says what the agent does at once (the automatic fix), what the
               homeowner is told (always whether anything was saved), and what the team does.

The screen's side panel shows the last errors and this table, and report.py counts them in
the weekly report. learning/ is never in the zip or on GitHub.
"""
import csv
import errno
import re
import socket
import traceback

import learning
import message_schema
import safe_files

FILE = "errors.csv"
FIELDS = ["error_id", "time", "type", "step", "what_happened", "result", "saved_anything",
          "needs_team", "message", "details"]

# Every kind of error: the step it happens in, the automatic fix, what the homeowner is told,
# and what the team does. The steps follow one turn: the message, Gemini, the tool call, the
# tool, the reply, and the turn as a whole. Version 7 adds step 7: the email to the architect.
# Version 8 adds search_fallback to step 4: the rulebook search without Gemini embeddings.
ERROR_TYPES = {
    "bad_input": {
        "step": "1. Schema check, before Gemini",
        "fix": "Gemini is not called and nothing is saved.",
        "homeowner": "Asked to send the message again: in words, shorter, or in English, Urdu "
                     "or Roman Urdu.",
        "team": "Nothing to do. Many of the same kind can show a new need.",
        "needs_team": False,
    },
    "unsafe_input": {
        "step": "1. Schema check, before Gemini",
        "fix": "Gemini is not called, and the message is saved nowhere, not even in this log.",
        "homeowner": "Told never to share keys or passwords in the chat.",
        "team": "If a real key was shared, make a new key and delete the old one.",
        "needs_team": False,
    },
    "gemini_busy": {
        "step": "2. Gemini, the intent step",
        "fix": "Wait 5 and 15 seconds and try again, then move to the backup models.",
        "homeowner": "Only if every model stays busy: try again in a minute, and whether "
                     "anything was saved.",
        "team": "If it happens often, run gemini_check.py and change the models.",
        "needs_team": False,
    },
    "daily_limit": {
        "step": "2. Gemini, the intent step",
        "fix": "Skip the used-up model at once and try the next one.",
        "homeowner": "Only if every model is used up: try again after the reset, and whether "
                     "anything was saved.",
        "team": "Wait for the daily reset, or use a paid key.",
        "needs_team": False,
    },
    "no_credit": {   # phase 9c: HTTP 402
        "step": "2. Gemini, the intent step",
        "fix": "The turn stops at once: no retry and no backup model, they use the same credit.",
        "homeowner": "Told the prepaid credit is used up and the Build Smart team must add it, and whether anything "
                     "was saved.",
        "team": "Add prepaid credit to the Gemini project, then try again.",
        "needs_team": True,
    },
    "no_network": {   # phase 5, part 3
        "step": "2. Gemini, the intent step",
        "fix": "The app could not connect to Gemini at all (no route, a name lookup failure, a refused connection). "
               "The turn stops and is forgotten; what was saved before stays saved.",
        "homeowner": "Told Gemini could not be reached because of a connection problem: try again in a minute, and "
                     "whether anything was saved.",
        "team": "If it happens often, check the internet connection of the computer or server the app runs on.",
        "needs_team": False,
    },
    "gemini_error": {
        "step": "2. Gemini, the intent step",
        "fix": "The turn stops and is forgotten, so the chat can go on.",
        "homeowner": "Told it could not answer, and whether anything was saved.",
        "team": "Run gemini_check.py: a wrong or old key shows as KEY PROBLEM.",
        "needs_team": True,
    },
    "empty_answer": {
        "step": "2. Gemini, the intent step",
        "fix": "Nothing empty is kept in the chat memory, so the next message works normally "
               "(review fix B3).",
        "homeowner": "Told in their language that it could not answer, and what was saved, if anything.",
        "team": "If it happens often, read the message: Gemini may have blocked it for safety.",
        "needs_team": False,
    },
    "bad_tool_call": {
        "step": "3. Tool call schema, after Gemini picks a tool",
        "fix": "The tool does not run. Gemini is told what is wrong and tries again (at most "
               "5 tool rounds), or asks the homeowner for the missing detail.",
        "homeowner": "Usually sees nothing: Gemini fixes its call.",
        "team": "Nothing now: it is also a lesson, and the admin sees it in Health, Feedback.",
        "needs_team": False,
    },
    "tool_failed": {
        "step": "4. Tool, when Python runs it",
        "fix": "The tool gives an error message instead of stopping the chat.",
        "homeowner": "Told it could not be done.",
        "team": "Close a data file that is open in Excel, or fix the bug in the details.",
        "needs_team": True,
    },
    "portfolio_file": {   # 27 December 2026: the online copy brings the portfolio PDFs (portfolio_fetch.py)
        "step": "4. Tool, when Python runs it",
        "fix": "The app tries again after a minute, and when somebody opens this portfolio. Until then its card says that the PDF "
               "is not there; the quick summary still works.",
        "homeowner": "Told that the full portfolio cannot be opened now. Nothing else changes.",
        "team": "Look at People, Portfolios: it says what is wrong (the token, the dataset, or another file than the checked copy).",
        "needs_team": True,
    },
    "tool_server": {   # 26 December 2026: our own MCP server (mcp_link.py)
        "step": "4. Tool, when Python runs it",
        "fix": "The app starts its MCP server again and repeats the call once; a call that saves only with its once-only key. "
               "This error is recorded when that did not help.",
        "homeowner": "Told something went wrong on our side. When it is not known whether their request was saved, they are "
                     "asked to look at their requests first.",
        "team": "Look at Admin, Health, MCP server (the last error), and start the app again.",
        "needs_team": True,
    },
    "slack": {   # 26 December 2026: our Slack bot (slack_bot.py)
        "step": "10. Slack: the answer on its way",
        "fix": "The bot tries again by itself. An answer that did not go out is kept in the chat and sent with the next message.",
        "homeowner": "On the page nothing changes. In Slack the answer comes later, or a PDF is opened in the app instead.",
        "team": "Look at Admin, Health, Slack (the last error). invalid_auth means that a Slack token is wrong or old.",
        "needs_team": True,
    },
    "search_fallback": {
        "step": "4. Tool, when Python runs it",
        "fix": "The rulebook search (version 8) could not use Gemini embeddings, so the keyword "
               "search answered alone, and embeddings are skipped for 10 minutes.",
        "homeowner": "Sees nothing: the answer still comes from the rulebook.",
        "team": "If it happens often, run rag.py --build and rag_eval.py to check the key and "
                "the embedding model.",
        "needs_team": False,
    },
    "bad_data": {
        "step": "4. Tool, when Python runs it",
        "fix": "A CSV row with a broken number (a blank or 'abc' rate, for example) is skipped; the "
               "tool answers with the other rows (review fix L6). Each broken cell is recorded once.",
        "homeowner": "Sees the other results; only the broken row is left out.",
        "team": "Fix the number in that row of the data file (and in demo_data if it is there too).",
        "needs_team": True,
    },
    "unsafe_reply": {
        "step": "5. Reply check, before the homeowner sees the reply",
        "fix": "Gemini rewrites the reply once with only the real facts. If it is still "
               "unsafe, a safe reply is sent instead.",
        "homeowner": "Sees only the fixed reply or the safe reply.",
        "team": "Nothing now: it is also a lesson, and the admin sees it in Health, Feedback.",
        "needs_team": False,
    },
    "too_many_steps": {
        "step": "6. The whole turn",
        "fix": "Stop after 5 tool rounds.",
        "homeowner": "Told in their language what was saved, if anything (review fix B6); otherwise "
                     "asked to try again in simpler words.",
        "team": "Look at which tool Gemini kept calling.",
        "needs_team": False,
    },
    "cost_limit": {   # phase 8a: limits.py
        "step": "6. The whole turn",
        "fix": "Stop before the next Gemini call when the message reached its limit of Gemini calls or tokens, "
               "or the app reached its daily limit of Gemini calls.",
        "homeowner": "Told kindly in their language what was saved, if anything; otherwise asked to try again "
                     "(after the daily limit: when it can be used again).",
        "team": "Nothing, unless it happens often: then look at the tokens per message on the admin Overview.",
        "needs_team": False,
    },
    "crash": {
        "step": "6. The whole turn",
        "fix": "The broken turn is forgotten, so the chat can go on.",
        "homeowner": "Told something went wrong on our side, and whether anything was saved.",
        "team": "Read the details (the error and where it happened) and fix the code.",
        "needs_team": True,
    },
    "notify_failed": {
        "step": "7. Email to the architect (version 7)",
        "fix": "The request stays saved and the email is kept in the outbox; the architect can still "
               "answer on the architect side of the app.",
        "homeowner": "Nothing changes for them: the request is saved and the architect sees it in the app.",
        "team": "Check the email settings in .env (the address and the app password).",
        "needs_team": True,
    },
    "activity_not_logged": {
        "step": "8. Activity log",
        "fix": "The change itself is kept; only its row in the activity log is missing.",
        "homeowner": "Nothing changes for them: the change is saved.",
        "team": "Close data/activity_log.csv if it is open in Excel. The missing action is named here.",
        "needs_team": True,
    },
    "file_in_use": {
        "step": "9. Saving a file",
        "fix": "The new file was written to a temporary file, but the old one is open in another program, so "
               "it was not replaced. The old file is kept, the temporary file is removed, nothing is sent.",
        "homeowner": "Nothing changes for them: nothing was sent yet.",
        "team": "Close the file named here (a PDF viewer or Excel), then press the button again.",
        "needs_team": True,
    },
    "file_not_saved": {
        "step": "9. Saving a file",
        "fix": "A PDF or photo could not be made or written. The old file is kept, no half-written file is "
               "left, and nothing is sent.",
        "homeowner": "Nothing changes for them: nothing was sent yet.",
        "team": "Read the details (the file and the error), for example a full disk or a bug in the PDF.",
        "needs_team": True,
    },
    "bad_link": {
        "step": "7. Email to the architect (version 7)",
        "fix": "Nothing is changed. The page says why: the link is not valid, it has ended after 48 "
               "hours, or the request is no longer in the records.",
        "homeowner": "Nothing: the request is unchanged.",
        "team": "Nothing, unless it happens often.",
        "needs_team": False,
    },
}

def mask(text) -> str:
    """Keys and secrets never reach the log (the same patterns as the schema check)."""
    return message_schema.mask(str(text or ""))


# The folders of a whole path (C:\... or /..., also as repr writes them), up to the file's name. Not "and/or", a date or a web address.
FOLDERS = re.compile(r"""(?<![\w:/\\])(?:[A-Za-z]:)?[\\/]+(?:(?:[^\\/'"\n]|(?<=\w)'(?=\w))+[\\/]+)+""")


def short(problem: BaseException) -> str:
    """An error as Gemini may read it (it stays in the chat's memory): keys hidden, a file by its name without its folders."""
    return mask(FOLDERS.sub("", str(problem)))[:200]


def yes_no(value) -> str:
    return "" if value is None else ("yes" if value else "no")


def record(kind: str, what: str, result: str = "", saved=None, message: str = "",
           details: str = "", needs_team=None) -> str:
    """
    Write one error to learning/errors.csv and return its id (E1, E2, ...).
    saved: True, False, or None when it is not known. Writing the log never stops the chat:
    if the file cannot be written (open in Excel), the error is only not recorded.
    """
    info = ERROR_TYPES.get(kind, ERROR_TYPES["crash"])
    try:
        return _record(kind, what, result, saved, message, details, needs_team, info)
    except (OSError, csv.Error):
        return ""


@learning.locked   # review fix B1: the new error id and the new row in one lock
def _record(kind, what, result, saved, message, details, needs_team, info) -> str:
    rows = learning.read(FILE)
    error_id = f"E{len(rows) + 1}"
    safe_files.append_csv(learning.path(FILE), {
        "error_id": error_id, "time": learning.now_text(),
        "type": kind if kind in ERROR_TYPES else "crash", "step": info["step"],
        "what_happened": mask(what)[:300], "result": mask(result or info["fix"])[:300],
        "saved_anything": yes_no(saved),
        "needs_team": yes_no(info["needs_team"] if needs_team is None else needs_team),
        "message": "" if kind == "unsafe_input" else mask(" ".join((message or "").split()))[:80],
        "details": mask(details)[:1500],
    }, FIELDS)
    return error_id


# Phase 5, part 3: a failure to connect at all. httpx (google-genai's HTTP library), requests and urllib3 name their
# errors like this; the error numbers are no route to the network or host, a refused connection, and a failed
# name lookup (Windows: 11001 to 11004).
CONNECT_ERRORS = {"ConnectError", "ConnectTimeout", "NewConnectionError", "NameResolutionError"}
TIMEOUT_ERRORS = {"ReadTimeout", "WriteTimeout", "PoolTimeout", "Timeout", "TimeoutException"}
NO_ROUTE = {errno.ENETUNREACH, errno.EHOSTUNREACH, errno.ECONNREFUSED, errno.ENETDOWN,
            10051, 10061, 10065, 11001, 11002, 11003, 11004}


def connection_kind(error: Exception) -> str:
    """
    Phase 5, part 3: 'no_network' when the app could not connect to Gemini at all, 'gemini_busy' when it was
    connected but the answer timed out or the connection broke, '' for any other error. The errors an error came
    from count too (a library may wrap a connection error in its own).
    """
    for _ in range(6):
        if error is None:
            return ""
        names = {c.__name__ for c in type(error).__mro__}
        if isinstance(error, (ConnectionResetError, ConnectionAbortedError, BrokenPipeError)):
            return "gemini_busy"
        no_route = isinstance(error, OSError) and (error.errno in NO_ROUTE
                                                   or getattr(error, "winerror", None) in NO_ROUTE)
        if (names & CONNECT_ERRORS or isinstance(error, (ConnectionRefusedError, socket.gaierror)) or no_route
                or type(error).__name__ == "ConnectionError"):   # Python's own, or requests' (not a subclass of it)
            return "no_network"
        if names & TIMEOUT_ERRORS or isinstance(error, TimeoutError):
            return "gemini_busy"
        error = error.__cause__ or error.__context__
    return ""


def classify(error: Exception) -> str:
    """The error type of an exception that reached the screen or the terminal."""
    if type(error).__name__ == "DailyLimitReached":
        return "daily_limit"
    if "ServerDown" in {c.__name__ for c in type(error).__mro__}:   # mcp_link.py, a closed link too
        return "tool_server"
    connection = connection_kind(error)   # phase 5, part 3
    if connection:
        return connection
    code, text = getattr(error, "code", None), str(error)
    if code == 402:   # phase 9c: the prepaid credit is used up; only the team can fix it
        return "no_credit"
    if code in (429, 503, 504) or re.search(r"\b(?:429|503|504)\b|UNAVAILABLE|RESOURCE_EXHAUSTED|DEADLINE_EXCEEDED|overloaded",
                                       text, re.IGNORECASE):
        return "gemini_busy"
    try:
        from google.genai import errors as genai_errors
        if isinstance(error, genai_errors.APIError):
            return "gemini_error"
    except ImportError:
        pass
    return "crash"


DETAILS_LIMIT = 1500


def details_of(error: Exception) -> str:
    """
    The error and the last lines of where it happened, for the team, in at most 1500 characters. Phase 9c: a long
    traceback keeps its first line ("Traceback (most recent call last):"), a mark where frames were left out, and then
    the last whole frames. Before, the text was cut anywhere, so the first line was lost as soon as the code grew (the
    terminal check of the rule tests failed that way).
    """
    pieces = traceback.format_exception(type(error), error, error.__traceback__)
    if len("".join(pieces)) <= DETAILS_LIMIT:
        return "".join(pieces)
    head = pieces[0] if pieces[0].startswith("Traceback") else ""
    mark = "  ...\n" if head else ""
    kept, used = [], len(head) + len(mark)
    for piece in reversed(pieces[1:] if head else pieces):
        if kept and used + len(piece) > DETAILS_LIMIT:
            break
        kept.append(piece)
        used += len(piece)
    return (head + mark + "".join(reversed(kept)))[:DETAILS_LIMIT]


def rows() -> list[dict]:
    try:
        return learning.read(FILE)
    except (OSError, csv.Error):
        return []


def recent(count: int = 8) -> list[dict]:
    """The newest errors first."""
    return list(reversed(rows()))[:count]


def summary_line() -> str:
    found = rows()
    if not found:
        return "No errors recorded yet."
    team = sum(r.get("needs_team") == "yes" for r in found)
    return (f"{len(found)} error{'' if len(found) == 1 else 's'} recorded: "
            f"{len(found) - team} handled by the agent, {team} for the team.")


def table() -> list[dict]:
    """The error path as a table: the screen, the README and the guide show it."""
    return [{"step": info["step"], "type": kind, "automatic fix": info["fix"],
             "homeowner is told": info["homeowner"], "team does": info["team"]}
            for kind, info in ERROR_TYPES.items()]
