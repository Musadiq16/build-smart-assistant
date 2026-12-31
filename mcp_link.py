# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
The app's one link to its own MCP server (mcp_server.py): the app starts it, watches it and starts it again.

One background thread with one asyncio loop and one client for the whole app, started at the first visit with the app's own
Python, its settings and its folder. Calls of different people run side by side, each with a time limit.

  - After a code reload (Streamlit throws our modules away) there is still one server: the link is kept in a holder that
    has no file, so it is not thrown away. When one of the server's own files changes, the server is stopped and started
    again with the new code, after the calls that are running have ended.
  - A server that stopped is noticed by the next call, started again, and the call is repeated once: a call that only
    reads as it is, a call that saves only with its once-only key.
  - A server that hangs (alive, but it does not answer) counts as stopped: after a call that ran out of time, and when the
    status question got no answer, it is asked once more for its list of tools, and it is replaced when that is not answered.
  - Who is asking goes beside every call, in its meta, from the live login. Gemini never sets it.

    start()                 start the server in the background (the first visit)
    run_step(step, inputs)  one step as the signed-in person; check_step(...) runs its checks and writes nothing
    call(tool, arguments)   one tool call as a client sends it
    tool_list()             the tools of the server: name, description and input schema
    status()                "running", "starting", "not answering" or "not running", the number of tools, since when, restarts, last error
    use_server(object)      a check runs the server object in its own process, so its pretend parts reach it
"""
import asyncio
import atexit
import os
import signal
import socket
import subprocess
import sys
import threading
import time
import types
from concurrent.futures import CancelledError
from datetime import datetime
from pathlib import Path

import safe_files
import tool_specs

PROJECT = Path(__file__).resolve().parent
SERVER_FILE = PROJECT / "mcp_server.py"
READ_SECONDS = 45      # a call that only reads
SAVE_SECONDS = 90      # a call that saves may wait 60 seconds for another program's write
START_SECONDS = 60
CLOSE_SECONDS = 2 * SAVE_SECONDS   # the most a closed link waits for its running calls
ASK_SECONDS = 3        # a server that works answers the question for its list of tools at once
MAX_FAILED_STARTS = 3  # after this many failed starts in a row the link waits before the next try
WAIT_AFTER_FAILS = 10
# Never given to the server: it has no use for the admin's login.
NOT_GIVEN = ("ADMIN_USERNAME", "ADMIN_PASSWORD_HASH", "SLACK_BOT_TOKEN", "SLACK_APP_TOKEN", "PORTFOLIO_TOKEN", "ACCESS_CODE", "DEMO_DOOR")
# Every setting of the server's code is one of these, or starts with BUILD_SMART_ or RAG_.
ALSO_GIVEN = ("HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY", "SSL_CERT_FILE", "SSL_CERT_DIR", "TZ", "HOME", "USERPROFILE")


class ServerDown(Exception):
    """
    The server did not answer. unclear: the call may have saved something (it saves, and no answer came), so the person
    is told to look at their list; it is never claimed to be saved or not saved.
    """

    def __init__(self, what: str, unclear: bool = False):
        super().__init__(what)
        self.unclear = unclear


class LinkClosed(ServerDown):
    """This link is closed (its file changed, or the app ends). It starts no server any more; the next link may."""


def _stamp(path) -> list | None:
    try:
        found = os.stat(path)
        return [found.st_mtime_ns, found.st_size]
    except OSError:
        return None


_MY_STAMP = _stamp(__file__)


def server_env() -> dict:
    """The settings the server gets: the app's own, without the admin's login, and the app's signing secret."""
    import email_approval
    import settings
    env = {name: value for name, value in os.environ.items()
           if (name in settings.SETTING_NAMES or name.upper() in ALSO_GIVEN or name.startswith(("BUILD_SMART_", "RAG_")))
           and name not in NOT_GIVEN}
    env["APPROVAL_SECRET"] = email_approval.secret().decode()   # the same log key and email links as the app's
    import portfolio_fetch
    if not portfolio_fetch.on():   # the server says that a portfolio can be opened only when the app can bring it
        env.pop("PORTFOLIO_DATASET", None)
    env["PYTHON_DOTENV_DISABLED"] = "1"   # the server must not read .env itself: the admin's hash is in it
    if getattr(socket.getaddrinfo, "__module__", "socket") != "socket":   # the app was started with IPv4 only
        env["BUILD_SMART_IPV4"] = "1"
    return env


def _first_cause(problem: BaseException) -> BaseException:
    """The error inside a group of errors (the SDK's tasks end with one)."""
    while isinstance(problem, BaseExceptionGroup):
        problem = problem.exceptions[0]
    return problem


class _Link:
    """The thread, the loop, the client and what the admin is told. One for the whole app."""

    def __init__(self, stamp):
        self.stamp = stamp
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self.loop.run_forever, daemon=True, name="mcp-link")
        self.thread.start()
        self.guard = None          # asyncio.Lock, made in the loop: one start or stop at a time
        self.client = None
        self.task = None
        self.stop_event = None
        self.generation = 0        # one more for every started server
        self.starts = 0
        self.failed = 0
        self.blocked_until = 0.0
        self.starting = 0          # starts that are asked for or on their way
        self.silent = False        # the server lives, but the last question got no answer
        self.closed = False        # no new calls, and no new server
        self.door = threading.Lock()   # beside "closed": a call is in before the link closes, or it is not in at all
        self.waiting = set()       # the calls and starts that somebody still waits for
        self.since = ""
        self.last_error = ""
        self.files = {}            # the server's own files, as they were before it started
        self.before = {}
        self.pid = None            # the server's process id
        self.tools = []            # [(name, description, input schema)]
        self.running = 0           # calls inside the server right now

    @property
    def state(self) -> str:
        """Worked out from what there is, so no word can stay behind."""
        if self.client is not None:
            return "not answering" if self.silent else "running"
        return "starting" if self.starting else "not running"

    def count_start(self, number: int) -> None:
        with self.door:   # two threads count here
            self.starting += number

    # ---- inside the loop ----
    def note(self, problem: str) -> None:
        self.last_error = f"{datetime.now():%Y-%m-%d %H:%M:%S} {problem}"

    def target(self):
        holder = _holder()
        if holder.server is not None:   # a check: the server object, in this process
            return holder.server() if callable(holder.server) else holder.server
        from mcp.client.stdio import StdioServerParameters, stdio_client
        command = holder.command or [sys.executable, str(SERVER_FILE)]
        params = StdioServerParameters(command=command[0], args=command[1:], env=server_env(), cwd=str(PROJECT))
        errlog = holder.errlog or sys.__stderr__ or subprocess.DEVNULL
        return stdio_client(params, errlog=errlog)

    async def _session(self, target, ready, stop):
        """The client lives in this one task from its start to its stop."""
        from mcp import Client
        try:
            async with Client(target, read_timeout_seconds=START_SECONDS) as client:
                listed = await client.list_tools(cache_mode="bypass")
                if not ready.done():
                    ready.set_result((client, listed.tools))
                await stop.wait()
        except BaseException as problem:   # also a cancel: the next call starts a new server
            if not ready.done():
                cause = _first_cause(problem)
                ready.set_exception(RuntimeError(f"{type(cause).__name__}: {cause}"[:300]))
            elif not stop.is_set():
                self.note(f"the server stopped ({type(_first_cause(problem)).__name__})")
                if isinstance(problem, asyncio.CancelledError):
                    raise

    def add_files(self, loaded: dict) -> None:
        """The files the server has loaded. Each counts with the time it had before the server started: the server itself can
        only look after its imports, and a file that changed in between is old code there."""
        self.files = self.files | {path: self.before.get(os.path.normcase(path), stamp) for path, stamp in loaded.items()}

    def _stale(self) -> bool:
        return not self.closed and _holder().server is None and any(_stamp(path) != stamp for path, stamp in self.files.items())

    async def _start(self) -> None:
        self.count_start(1)
        try:
            await self._start_now()
        finally:
            self.count_start(-1)

    async def _start_now(self) -> None:
        ready, stop = self.loop.create_future(), asyncio.Event()
        task = None
        self.before = {os.path.normcase(str(path)): _stamp(path) for path in PROJECT.glob("*.py")}
        try:
            task = self.loop.create_task(self._session(self.target(), ready, stop))
            client, listed = await asyncio.wait_for(asyncio.shield(ready), START_SECONDS)
        except Exception as problem:
            self.client = None
            self.failed += 1
            if self.failed >= MAX_FAILED_STARTS:
                self.blocked_until = time.monotonic() + WAIT_AFTER_FAILS
            self.note(f"the server could not start ({type(problem).__name__}: {problem})"[:300])
            if task:
                task.cancel()
            raise ServerDown("The MCP server could not start") from problem
        self.generation += 1
        self.starts += 1
        self.failed = 0
        self.since = f"{datetime.now():%Y-%m-%d %H:%M:%S}"
        self.tools = [(tool.name, tool.description or "", tool.input_schema) for tool in listed]
        self.files = {}
        for tool in listed:
            self.add_files((tool.meta or {}).get(tool_specs.META_FILES) or {})
            self.pid = (tool.meta or {}).get(tool_specs.META_PID, self.pid)
        # The client last: a page that sees it takes the tools and the files at once.
        self.task, self.stop_event, self.silent, self.client = task, stop, False, client

    async def _answers(self, client) -> bool:
        """Does the server answer the question for its list of tools? (No answer: it hangs. Any error: it is gone.)"""
        try:
            listed = await asyncio.wait_for(client.list_tools(cache_mode="bypass"), ASK_SECONDS)
        except asyncio.TimeoutError:
            if client is self.client:
                self.silent = True
                self.note(f"the server did not answer in {ASK_SECONDS} seconds")
            return False
        except Exception as problem:
            if client is self.client:
                self.silent = False   # it is not hanging any more, it is gone
            self.note(f"the server stopped ({type(_first_cause(problem)).__name__})")
            return False
        if client is self.client:
            self.silent = False
            self.tools = [(tool.name, tool.description or "", tool.input_schema) for tool in listed.tools]
        return True

    async def _stop(self) -> None:
        task, stop, hangs, pid = self.task, self.stop_event, self.silent, self.pid
        self.client, self.task, self.stop_event, self.silent, self.pid = None, None, None, False, None
        if task is None:
            return
        if hangs and pid and pid != os.getpid() and _holder().server is None:   # it does not hear a goodbye; its locks go with it
            try:
                os.kill(pid, getattr(signal, "SIGKILL", signal.SIGTERM))
            except OSError:
                pass   # it is gone
        stop.set()
        try:
            await asyncio.wait_for(asyncio.shield(task), 10)
        except BaseException:
            task.cancel()

    async def ensure(self):
        """(the client, its generation) of a server with the code of now. Starts one when there is none."""
        if self.guard is None:
            self.guard = asyncio.Lock()
        async with self.guard:
            if self.client is not None and self.silent and not await self._answers(self.client):
                await self._stop()
            if self.client is not None and self._stale():
                while self.running:   # let the calls that are running finish
                    await asyncio.sleep(0.05)
                await self._stop()
            if self.client is None:
                if self.closed:
                    raise LinkClosed("The link to the MCP server is closed")
                if time.monotonic() < self.blocked_until:
                    raise ServerDown("The MCP server could not start")
                await self._start()
            return self.client, self.generation

    async def drop(self, generation: int) -> None:
        """The server of this generation is gone; the next ensure() starts another. Many calls see it, one stops it."""
        async with self.guard:
            if generation == self.generation and self.client is not None:
                await self._stop()

    async def call(self, tool: str, arguments: dict, meta: dict, saves: bool):
        from mcp.shared.exceptions import RequestTimeoutError
        may_repeat = not saves or bool(meta.get(tool_specs.META_KEY))
        for attempt in (1, 2):
            client, generation = await self.ensure()
            self.running += 1
            problem = None
            try:
                return await client.call_tool(tool, arguments, meta=meta,
                                              read_timeout_seconds=SAVE_SECONDS if saves else READ_SECONDS)
            except Exception as found:
                problem = found
            finally:
                self.running -= 1
            self.note(f"a call of {tool} got no answer ({type(problem).__name__})")
            # Out of time: a server that still answers is only slow with this call. One that hangs is stopped, as one that died.
            timed_out = isinstance(problem, RequestTimeoutError) and await self._answers(client)
            if not timed_out:
                await self.drop(generation)
            # A slow read is not asked twice (the person would wait twice as long); a slow save is, with its key.
            if attempt == 2 or not may_repeat or (timed_out and not saves):
                raise ServerDown(f"The MCP server did not answer ({type(problem).__name__})", unclear=saves) from problem

    async def check(self) -> None:
        """The status line asks the server for its tools: a server that is gone is "not running", one that hangs "not answering"."""
        client, generation = self.client, self.generation
        if client is not None and not await self._answers(client) and not self.silent and self.guard is not None:
            await self.drop(generation)

    async def _end(self, seconds: float) -> None:
        """The calls that are running end first; after `seconds` what is left is broken off, so that nobody waits for a dead loop."""
        until = time.monotonic() + seconds
        while self.waiting and time.monotonic() < until:
            await asyncio.sleep(0.05)
        await self._stop()
        left = [task for task in asyncio.all_tasks() if task is not asyncio.current_task()]
        for task in left:
            task.cancel()
        await asyncio.gather(*left, return_exceptions=True)

    # ---- from any thread ----
    def submit(self, coroutine):
        """Into the loop, unless this link is closed."""
        with self.door:
            if self.closed:
                coroutine.close()
                raise LinkClosed("The link to the MCP server is closed")
            future = asyncio.run_coroutine_threadsafe(coroutine, self.loop)
            self.waiting.add(future)
        future.add_done_callback(self.waiting.discard)
        return future

    def wait(self, coroutine, seconds: float):
        future = self.submit(coroutine)
        try:
            return future.result(seconds)
        except TimeoutError:
            future.cancel()
            raise ServerDown("The MCP server took too long", unclear=True) from None
        except CancelledError:
            raise LinkClosed("The link to the MCP server was closed", unclear=True) from None

    def close(self, seconds: float = CLOSE_SECONDS) -> None:
        """No new calls and no new server; the running calls end first, each with an answer."""
        with self.door:
            if self.closed:
                return
            self.closed = True
        try:
            asyncio.run_coroutine_threadsafe(self._end(seconds), self.loop).result(seconds + 20)
        except Exception:
            pass
        self.loop.call_soon_threadsafe(self.loop.stop)


# ---------- the one holder of the whole program ----------
def _holder():
    """A module with no file: Streamlit throws our changed modules away, and this one stays."""
    name = "_build_smart_mcp_holder"
    holder = sys.modules.get(name)
    if holder is None:
        made = types.ModuleType(name)
        made.lock, made.link = threading.RLock(), None
        made.server, made.command, made.errlog = None, None, None
        holder = sys.modules.setdefault(name, made)
        if holder is made:
            atexit.register(lambda: made.link and made.link.close(5))   # the app ends: nobody waits long
    return holder


def _link() -> _Link:
    holder = _holder()
    old = None
    with holder.lock:
        # This file changed: the old link goes. A page that still runs the code from before the change (its stamp is not the
        # file's any more) takes the link that is there, or the two would throw each other's away.
        if holder.link is not None and holder.link.stamp != _MY_STAMP and _stamp(__file__) == _MY_STAMP:
            old, holder.link = holder.link, None
        if holder.link is None:
            holder.link = _Link(_MY_STAMP)
            holder.link.starts = old.starts if old else 0
        link = holder.link
    if old:   # its running calls end first; the new link does not wait for them
        threading.Thread(target=old.close, daemon=True, name="mcp-link-close").start()
    return link


def _through(coroutine_of, seconds: float):
    """coroutine_of(link) in the link of now. When that link is closed meanwhile, the next one answers: a call that only reads
    is asked again as it is, a call that saves has its once-only key."""
    for _ in range(3):
        link = _link()
        try:
            return link, link.wait(coroutine_of(link), seconds)
        except LinkClosed as closed:
            last = closed
    raise last


def use_server(server) -> None:
    """A check: the server object (or a function that makes it) instead of a second process. None: the process again."""
    close()
    _holder().server = server


def use_command(command=None, errlog=None) -> None:
    """A check: another command for the server process (to make it stop in the middle of a write), and where its stderr goes."""
    close()
    _holder().command, _holder().errlog = command, errlog


def close() -> None:
    holder = _holder()
    with holder.lock:
        link, holder.link = holder.link, None
    if link:
        link.close()


def start() -> None:
    """
    At the start of every run of the page: the first visit starts the server in the background (the page does not wait), and
    a server whose code changed is replaced.
    """
    link = _link()
    if (link.client is None and not link.starting) or (link.client is not None and (link.silent or link._stale())):
        async def quietly():
            try:
                await link.ensure()
            except Exception:
                pass   # noted for the admin; the next call tries again and tells the person
            finally:
                link.count_start(-1)
        link.count_start(1)   # "starting" from now on, not only from the moment the loop gets to it
        try:
            link.submit(quietly())
        except LinkClosed:
            link.count_start(-1)


def process_id() -> int | None:
    """The process id of the running server (for the checks)."""
    link = _link()
    return link.pid if link.client is not None else None


def status() -> dict:
    link = _link()
    if link.client is not None:
        try:
            link.wait(link.check(), ASK_SECONDS + 15)
        except ServerDown:
            pass
    return {"state": link.state, "tools": len(link.tools) if link.state == "running" else 0, "since": link.since,
            "restarts": max(link.starts - 1, 0), "error": link.last_error}


def tool_list() -> list:
    """[(name, description, input schema)] as the server publishes them."""
    link = _link()
    if link.client is None or link.silent or link._stale():
        link = _through(lambda now: now.ensure(), START_SECONDS + 20)[0]
    return list(link.tools)


# ---------- the calls ----------
def _meta() -> dict:
    """Who is asking and in which circumstances, from the live login and this run: never from an input."""
    import accounts
    import activity
    import guard_rails
    import limits
    import tools
    who, day, usage = accounts.current(), tools.fixed_day(), limits.turn.get()
    meta = {tool_specs.META_WHO: {"role": who.role, "id": who.id, "mark": who.mark} if who else None,
            tool_specs.META_DAY: day.isoformat() if day else tools.REAL_DATE,
            tool_specs.META_WHERE: activity.where(),
            tool_specs.META_CHAT: guard_rails.current_chat(),
            tool_specs.META_CHAT_REF: guard_rails.current_chat_ref()}
    if usage is not None:
        meta[tool_specs.META_LIMIT] = usage.account
        meta[tool_specs.META_LEFT] = limits.turn_seconds_left()
    return meta


def call(tool: str, arguments: dict, meta: dict | None = None, saves: bool = False) -> dict:
    """One tool call of the signed-in person. meta: extra fields beside the call (the key, the mode, ...)."""
    import orders
    import tools
    if safe_files.held(tools.DATA_DIR):   # the server takes the same lock: the two would wait for each other
        raise RuntimeError(f"A call of {tool} inside the data lock would wait for itself")
    beside = {key: value for key, value in {**_meta(), **(meta or {})}.items() if value is not None}
    link, result = _through(lambda now: now.call(tool, arguments, beside, saves), 2 * (SAVE_SECONDS + START_SECONDS))
    back = result.meta or {}
    for text, skip in back.get(tool_specs.META_ORDERS) or []:
        orders.order(text, skip)   # what was said to Gemini only is remembered here too (the reply check)
    link.add_files(back.get(tool_specs.META_FILES) or {})
    if result.is_error or not isinstance(result.structured_content, dict):
        import error_path
        text = " ".join(getattr(part, "text", "") for part in result.content or [])   # for the team; it can name a folder
        error_path.record("tool_failed", f"{tool}: {text}", "The tool gave an error message instead of stopping the chat.")
        return tools.error(f"The tool {tool} failed")
    return result.structured_content


def _step_call(step: str, inputs: dict, extra: dict, saving: bool) -> dict:
    import tools
    found = tool_specs.steps().get(step)
    if found is None:
        return tools.error(f"Unknown tool: {step}")
    tool, action, what = found
    arguments = dict(inputs or {})
    code = {name: arguments.pop(name) for name in what["code"] if name in arguments}
    if "date_text" in arguments:
        arguments["date"] = arguments.pop("date_text")
    if action:
        arguments = {"action": action, **arguments}
    meta = {tool_specs.META_EXACT: True, tool_specs.META_CODE: code or None, **extra}
    return call(tool, arguments, meta=meta, saves=saving)


def run_step(step: str, inputs: dict, key: str | None = None, shown: dict | None = None, chat_ref: str | None = None) -> dict:
    """
    One step (the inputs as its function takes them). A step that saves runs once per key: the card's, or a new one here,
    so that it can be asked again after a stopped server without saving twice. shown: a decision button's agreement;
    chat_ref: the chat's label, when no turn has set it (a button).
    """
    saving = step in tool_specs.saving_steps()
    if saving and not key:
        import once_only
        key = once_only.new_key()
    return _step_call(step, inputs, {tool_specs.META_KEY: key, tool_specs.META_SHOWN: shown,
                                     **({tool_specs.META_CHAT_REF: chat_ref} if chat_ref is not None else {})}, saving)


def check_step(step: str, inputs: dict) -> dict:
    """Every check of a saving step, without writing (tools.check_step, in the server)."""
    return _step_call(step, inputs, {tool_specs.META_MODE: "check"}, False)
