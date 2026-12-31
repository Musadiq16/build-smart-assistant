# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Build Smart's own MCP server (the instructor's rule for the final submission, 26 December 2026).

The app starts it itself and talks to it over stdio (mcp_link.py): no address, no port, no second window. It serves the
tools of tool_specs.py with the code the app had before (tools.py, once_only.py): every rule, lock, limit and once-only
key is checked here, in this process, and nothing of it is written a second time.

Who is asking never comes from the inputs of a call. It comes beside the call, in the request's meta, set by the app from
the live login; a call without it is refused, and the account is read from the accounts file here.

stdout belongs to the protocol. Logs go to stderr in one fixed form that holds no names, no messages, no phone numbers
and no keys: the text of a log record or of an error is never written.

    mcp_server.py                      the server, over stdio
    mcp_server.build()                 the same server as an object (a check runs it in its own process)
"""
import contextvars
import io
import json
import logging
import os
import sys
import threading
import time
import traceback
from contextlib import asynccontextmanager, nullcontext
from pathlib import Path

# As in app.py: Pakistan's time, before our own modules are imported. The server does it itself, whatever it was handed.
if hasattr(time, "tzset"):
    os.environ["TZ"] = "PKT-5"
    time.tzset()

import anyio  # noqa: E402
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.tools.base import Tool
from mcp.server.mcpserver.utilities.func_metadata import func_metadata
from mcp_types import CallToolResult, TextContent

import accounts
import activity
import agreement_pdf   # noqa: F401  (loaded now, so a change of it is seen: see loaded_files)
import architect       # noqa: F401
import console
import email_approval
import error_path
import guard_rails
import limits
import once_only
import orders
import drawings        # noqa: F401
import report_pdf      # noqa: F401
import tool_specs
import tools

PROJECT = Path(__file__).resolve().parent
NO_KEY = "This request has no confirmation key, so nothing was saved. Please ask again."
LOG = logging.getLogger("build_smart.server")


# ---------- stderr: a fixed form, nothing a person typed ----------
class Plain(logging.Formatter):
    """Time, level, event, tool, kind of error, file and line. Never the message of a record or the text of an error."""

    def format(self, record):
        kind = getattr(record, "kind", "") or (record.exc_info[0].__name__ if record.exc_info and record.exc_info[0] else "")
        where = getattr(record, "at", "") or f"{record.module}:{record.lineno}"
        return (f"{self.formatTime(record, '%Y-%m-%d %H:%M:%S')} {record.levelname} event={getattr(record, 'event', 'log')} "
                f"tool={getattr(record, 'tool', '-')} error={kind or '-'} at={where} from={record.name}")


def log(event: str, tool: str = "-", problem: BaseException | None = None, level: int = logging.INFO) -> None:
    extra = {"event": event, "tool": tool}
    if problem is not None:
        frames = traceback.extract_tb(problem.__traceback__)
        ours = [f for f in frames if Path(f.filename).parent == PROJECT] or list(frames)
        extra.update(kind=type(problem).__name__, at=f"{Path(ours[-1].filename).stem}:{ours[-1].lineno}" if ours else "-")
    LOG.log(level, event, extra=extra, stacklevel=2)


class Quiet(io.TextIOBase):
    """Where print() goes in the server: nowhere. One line says that something was printed, never what."""

    def writable(self):
        return True

    def write(self, text):
        if text.strip():
            log("something_was_printed", level=logging.WARNING)
        return len(text)


def configure_logs() -> None:
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(Plain())
    logging.basicConfig(level=logging.INFO, handlers=[handler], force=True)
    logging.captureWarnings(True)
    sys.excepthook = lambda kind, problem, trace: log("crash", problem=problem.with_traceback(trace), level=logging.ERROR)
    threading.excepthook = lambda args: log("crash", problem=args.exc_value, level=logging.ERROR)


# ---------- who is asking ----------
def identity_of(who) -> accounts.Identity | None:
    """The account the app named, read from the accounts file. None when there is none: then nothing runs."""
    who = who if isinstance(who, dict) else {}
    role, account_id, found = str(who.get("role") or ""), str(who.get("id") or ""), None
    if role == "homeowner" and account_id:
        row = accounts.homeowner_by_id(account_id)
        found = accounts.homeowner_identity(row) if row else None
    elif role == "architect" and account_id:
        row = accounts.architect_by_id(account_id)
        found = accounts.Identity("architect", account_id, row["architect"]) if row else None
    if found and who.get("mark"):   # the password or the account was changed, or the account was blocked since that login?
        return found if accounts.mark_fits(found, str(who["mark"])) else None
    try:   # a call without the fingerprint of a login: at least never for a blocked account
        return None if found and accounts.blocked(found) else found
    except (OSError, UnicodeError):
        return None


# ---------- one call ----------
def step_of(tool: str, arguments: dict, meta: dict):
    """(step, the step's inputs, the refusal or None) of one call."""
    schema = tool_specs.input_schema(tool)
    unknown = [key for key, value in arguments.items() if key not in schema["properties"] and value is not None]
    if unknown:
        return "", {}, tools.error(f"{tool} has no input named '{str(unknown[0])[:40]}'")
    if any(isinstance(value, (dict, list)) for value in arguments.values()):
        return "", {}, tools.error(f"Every input of {tool} is one text or one number")
    arguments = {key: value for key, value in arguments.items() if value is not None}
    for key, value in arguments.items():   # as the app checks Gemini's calls (agent.tool_call_problem)
        kind = schema["properties"][key]["type"]
        arguments[key] = tool_specs.as_kind(value, kind)
        if arguments[key] is None:
            return "", {}, tools.error(f"The input '{key}' of {tool} must be {'a number' if kind == tool_specs.NUMBER else 'text'}")
    if not meta.get(tool_specs.META_EXACT):
        step, _, problem, inputs = tools.split_call(tool, arguments)
        return step, inputs, tools.error(problem) if problem else None
    name = str(arguments.pop("action", "") or "")
    if name not in tool_specs.TOOLS[tool]["actions"]:
        return "", {}, tools.error(f"{tool} has no action '{name[:40]}'")
    return tool_specs.step_name(tool, name), tools._step_inputs(arguments), None


def save(step: str, inputs: dict, meta: dict) -> dict:
    """A step that writes: once per key, in one data lock. A decision button is compared with the record in that lock too."""
    key = str(meta.get(tool_specs.META_KEY) or "")
    if not key:
        return tools.error(NO_KEY)
    shown = meta.get(tool_specs.META_SHOWN)
    with tools.data_lock() if shown else nullcontext():
        if shown:
            problem = tools.decision_problem(shown)[1]
            if not problem and (once_only.entry(key) or {}).get("cancelled"):
                problem = "closed"
            wanted = {"accept": "accepted", "reject": "rejected"}.get(tools.decision_word(inputs.get("decision")))
            if problem == wanted and once_only.used_for(key, step):
                problem = ""   # this very press, asked again after a stopped server: once_only.run says what is saved
            if problem:
                return dict(tools.error("The agreement is not as it was shown, so nothing was saved."), why=problem)
        result = once_only.run(key, step, inputs, tools.run_step, guard_rails.current_chat_ref())
    if step in email_approval.EMAIL_TOOLS and result.get("ok"):
        visit_id = result.get("visit_id") or result.get("record_id")
        told = once_only.send_email_once(key, visit_id) if visit_id else None
        if told:   # None when this email was already sent (or is being sent right now)
            result = dict(result, architect_told=told["message"])
    return result


def _answer(tool: str, arguments: dict, meta: dict):
    """One call, with the context of the person who is asking and of nobody else. (the result, what goes back beside it)."""
    accounts.set_current(None)
    tools.set_session_day(meta.get(tool_specs.META_DAY))
    tools.checking.set(False)
    tools.files_saved.set(None)
    activity.set_where(meta.get(tool_specs.META_WHERE))
    activity._inside.set(False)
    guard_rails.chat.set(str(meta.get(tool_specs.META_CHAT) or "terminal"))
    guard_rails.chat_ref.set(str(meta.get(tool_specs.META_CHAT_REF) or ""))
    orders.start_turn()
    step = tool
    try:   # from the first look into the accounts file on: another program can hold it
        identity = identity_of(meta.get(tool_specs.META_WHO))
        accounts.set_current(identity)
        left = meta.get(tool_specs.META_LEFT)
        account = str(meta.get(tool_specs.META_LIMIT) or (limits.session_id(accounts.limit_key(identity)) if identity else ""))
        limits.turn.set(None if left is None else limits.TurnUsage(
            started=limits.monotonic() - (limits.GEMINI_TURN_SECONDS - float(left)), account=account))
        if identity is None or identity.role not in tool_specs.roles(tool):
            result = tools.error(orders.order(tools.NOT_SIGNED_IN, skip=1))
        else:
            step, inputs, result = step_of(tool, arguments, meta)
            if result is None:
                code = meta.get(tool_specs.META_CODE) or {}
                allowed = tool_specs.steps().get(step, ("", "", {"code": ()}))[2]["code"]
                inputs.update({key: value for key, value in code.items() if key in allowed})
                if meta.get(tool_specs.META_MODE) == "check":
                    result = tools.check_step(step, inputs)
                elif step in tool_specs.saving_steps():
                    result = save(step, inputs, meta)
                else:
                    result = tools.run_step(step, inputs)
        log("call", step if step in tool_specs.steps() else tool)
    except Exception as problem:   # the accounts file is held by another program, the disk is full, a bug
        log("tool_error", tool, problem, logging.ERROR)
        error_path.record("tool_failed", f"{tool}: {problem}", "The tool gave an error message instead of stopping the chat.",
                          details=error_path.details_of(problem))
        result = tools.error(f"The tool {tool} failed: {error_path.short(problem)}")
    return result, {tool_specs.META_ORDERS: [list(item) for item in orders.of_this_turn()],
                    tool_specs.META_FILES: loaded_files()}


def answer(tool: str, arguments: dict, meta: dict):
    return contextvars.copy_context().run(_answer, tool, arguments, meta)


# ---------- the tools ----------
_stamps: dict = {}


def loaded_files() -> dict:
    """Our files that are loaded, with the time and size each had when it was first seen: mcp_link restarts after a change."""
    for module in list(sys.modules.values()):
        path = getattr(module, "__file__", None)
        if path and path.endswith(".py") and path not in _stamps and Path(path).parent == PROJECT:
            found = os.stat(path)
            _stamps[path] = [found.st_mtime_ns, found.st_size]
    return dict(_stamps)


class OurTool(Tool):
    """
    A tool with the input schema of tool_specs.py. The SDK's own Tool checks the inputs against the Python function, so
    a schema of our own would be refused; this one takes the inputs as they come and checks them itself (step_of).
    """

    async def run(self, arguments, context, convert_result=False):
        meta = dict(context.request_context.meta or {})
        result, extra = await anyio.to_thread.run_sync(answer, self.name, dict(arguments or {}), meta)
        text = json.dumps(result, ensure_ascii=False, default=str)
        return CallToolResult(content=[TextContent(type="text", text=text)], structured_content=json.loads(text), _meta=extra)


def _tool(name: str) -> OurTool:
    def unused():
        """Only to fill the fields the SDK wants of a tool; OurTool.run never calls it."""
    return OurTool(fn=unused, name=name, description=tool_specs.TOOLS[name]["description"],
                   parameters=tool_specs.input_schema(name), fn_metadata=func_metadata(unused), is_async=False,
                   meta={tool_specs.META_FILES: loaded_files(), tool_specs.META_PID: os.getpid()})


def build(lifespan=None) -> MCPServer:
    return MCPServer("build-smart", title="Build Smart tools", log_level=None, lifespan=lifespan,
                     tools=[_tool(name) for name in tool_specs.TOOLS])


# ---------- the process ----------
def use_ipv4_only() -> None:
    """As start_ipv4.py does for the app: every connection of this process asks for IPv4 addresses only."""
    import socket
    find = socket.getaddrinfo

    def ipv4(host, port, family=0, *rest, **more):
        return find(host, port, family or socket.AF_INET, *rest, **more)
    socket.getaddrinfo = ipv4


@asynccontextmanager
async def _quiet_print(server):
    """Runs after the SDK has taken the real stdout for the protocol: from here print() writes nowhere."""
    real = sys.stdout
    sys.stdout = Quiet()
    nowhere = os.open(os.devnull, os.O_WRONLY)
    os.dup2(nowhere, 1)
    os.close(nowhere)
    log("ready")
    try:
        yield {}
    finally:
        sys.stdout = real


def main() -> None:
    console.utf8_output()
    configure_logs()
    if os.environ.get("BUILD_SMART_IPV4") == "1":
        use_ipv4_only()
    log("started")
    build(lifespan=_quiet_print).run("stdio")


if __name__ == "__main__":
    main()
