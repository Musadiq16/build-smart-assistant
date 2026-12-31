# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Our own MCP server, started by the app itself (26 December 2026). No Gemini, no API key.

    uv run test_mcp.py                 all parts
    uv run test_mcp.py --part server   one part: server, link, stop, who, two, agent, late, review, secret, app,
                                       time (Linux only), cloud
    uv run test_mcp.py --crash STEP    a helper of the part "stop": the server dies after every write of one saving step

Everything here is made up and runs in a temporary copy of the demo data. The parts named "link" and after use the real
server: a second process, started by mcp_link over stdio.
"""
import ast
import asyncio
import contextlib
import contextvars
import json
import os
import re
import shutil
import subprocess
import sys
import textwrap
import threading
import time
from pathlib import Path

import console

console.utf8_output()
import check_setup  # noqa: E402

HERE = Path(__file__).parent
work = check_setup.isolate("mcp")
os.environ["BUILD_SMART_TODAY"] = "2026-11-25"
os.environ["BUILD_SMART_TEST_NO_BURST"] = "1"
os.environ["BUILD_SMART_EMBEDDINGS"] = "off"
os.environ["GEMINI_API_KEY"] = ""
import limits  # noqa: E402
for limit_name in limits.SETTING_NAMES:
    os.environ[limit_name] = "1000000"

import accounts  # noqa: E402
import agent  # noqa: E402
import guards  # noqa: E402
import mcp_link  # noqa: E402
import mcp_server  # noqa: E402
import safe_files  # noqa: E402
import settings  # noqa: E402
import tool_specs  # noqa: E402
import tools  # noqa: E402
from mcp import Client  # noqa: E402

mcp_link.use_server(None)   # this check is about the real second process
tools.prepare_demo()
passed = failed = 0
PARTS = ("server", "link", "stop", "who", "two", "agent", "late", "review", "secret", "app", "time", "cloud")
chosen = sys.argv[sys.argv.index("--part") + 1].split(",") if "--part" in sys.argv else PARTS
crash_step = sys.argv[sys.argv.index("--crash") + 1] if "--crash" in sys.argv else ""
if crash_step:
    chosen = ()


def yes(title, condition, info=None):
    global passed, failed
    good = bool(condition)
    passed += good
    failed += not good
    print(("PASS " if good else "FAIL ") + title, flush=True)
    if not good and info is not None:
        print("     got:", str(info)[:1500])


class group:
    """A group of checks. If the code under test crashes, that is one failed check, and the other groups still run."""
    def __init__(self, name):
        self.name = name

    def __enter__(self):
        print(f"\n== {self.name}")
        return self

    def __exit__(self, kind, error, tb):
        if error is not None and not isinstance(error, (KeyboardInterrupt, SystemExit)):
            yes(f"{self.name}: the group ran to its end (it crashed instead)", False, f"{kind.__name__}: {error}")
            return True


HAMID = check_setup.as_homeowner("Hamid Raza")
ZAINAB = check_setup.as_homeowner("Zainab Iqbal")


def who(identity) -> dict:
    return {tool_specs.META_WHO: {"role": identity.role, "id": identity.id}}


def snapshot() -> dict:
    """Every data file, byte for byte (the lock file and the counters aside)."""
    return {p.name: p.read_bytes() for p in sorted(tools.DATA_DIR.iterdir())
            if p.is_file() and not p.name.startswith(".") and p.name != "activity_log.csv" and not p.name.endswith(".head")}


def ask(server, tool, arguments=None, meta=None):
    """One call of a server object, in this process."""
    async def go():
        async with Client(server) as client:
            return await client.call_tool(tool, arguments or {}, meta=meta)
    return asyncio.run(go())


def listed(server):
    async def go():
        async with Client(server) as client:
            return (await client.list_tools()).tools
    return asyncio.run(go())


FRESH = {}   # every file as the demo starts, for a group that needs a record an earlier part has changed


def hang(pid: int) -> None:
    """The process stays alive and does nothing any more (SIGSTOP; on Windows its threads are suspended)."""
    if os.name == "nt":
        import ctypes
        handle = ctypes.windll.kernel32.OpenProcess(0x0800, False, pid)   # PROCESS_SUSPEND_RESUME
        assert handle and ctypes.windll.ntdll.NtSuspendProcess(ctypes.c_void_p(handle)) == 0
        ctypes.windll.kernel32.CloseHandle(handle)
    else:
        import signal as signals
        os.kill(pid, signals.SIGSTOP)


def alive(pid: int) -> bool:
    if os.name == "nt":
        found = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True, errors="replace").stdout
        return str(pid) in found.split()
    try:
        os.kill(pid, 0)
        return Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0] != "Z"
    except OSError:
        return False


def in_time(what, seconds: float):
    """(what() or its error, seconds it took), or (None, seconds) when it is still waiting then."""
    found, began = [], time.monotonic()

    def run():
        try:
            found.append(what())
        except Exception as problem:  # noqa: BLE001
            found.append(problem)
    worker = threading.Thread(target=contextvars.copy_context().run, args=(run,), daemon=True)
    worker.start()
    worker.join(seconds)
    return (found[0] if found else None), time.monotonic() - began


def script(name: str, body: str) -> str:
    """A helper program in the temporary folder, run with the app's own Python."""
    path = work / f"{name}.py"
    path.write_text(f"import sys\nsys.path.insert(0, {str(HERE)!r})\n" + textwrap.dedent(body), encoding="utf-8")
    return str(path)


# =====================================================================================================================
if "server" in chosen:
    with group("1. The server: one place for names, descriptions and inputs"):
        found = listed(mcp_server.build())
        yes("the server publishes exactly the tools of tool_specs.py, with their descriptions and inputs",
            [(t.name, t.description, t.input_schema) for t in found]
            == [(n, s["description"], tool_specs.input_schema(n)) for n, s in tool_specs.TOOLS.items()],
            [t.name for t in found])
        yes("today's tools are all there",
            {"find_architects", "consultation", "hiring", "site_visit", "rules_and_fees"} <= {t.name for t in found})
        yes("the actions of the code are the actions of the one place", tools.ACTIONS == tool_specs.actions())
        yes("the steps that save are named once: the agent and the guards use the same",
            agent.WRITE_TOOLS == guards.WRITING_TOOLS == tool_specs.saving_steps())
        yes("every step of the one place has its function, and every function is named there",
            set(tool_specs.steps()) == set(tools.STEPS), set(tool_specs.steps()) ^ set(tools.STEPS))
        extra = {"description": "A made-up tool of this check.", "inputs": {"word": {"type": "string", "description": "a word"}},
                 "required": ("word",), "actions": {"": tool_specs.action(needs=("word",))}}
        tool_specs.TOOLS["made_up_tool"] = extra
        tools.STEPS["made_up_tool"] = lambda word="": {"ok": True, "said": word}
        try:
            found = listed(mcp_server.build())
            yes("a tool added in the one place is in the server's list", "made_up_tool" in [t.name for t in found])
            answer = ask(mcp_server.build(), "made_up_tool", {"word": "salam"},
                         {**who(HAMID), tool_specs.META_EXACT: True}).structured_content
            yes("and the server runs it", answer == {"ok": True, "said": "salam"}, answer)
        finally:
            del tool_specs.TOOLS["made_up_tool"], tools.STEPS["made_up_tool"]

    with group("1. The server: our rules, and only our inputs"):
        before = snapshot()
        answer = ask(mcp_server.build(), "consultation", {"action": "list", "colour": "red"}, who(HAMID)).structured_content
        yes("an input the schema does not name is refused", answer.get("ok") is False and "colour" in answer.get("error", ""), answer)
        answer = ask(mcp_server.build(), "consultation", {"action": "list", "architect": {"a": 1}}, who(HAMID)).structured_content
        yes("an input that is not one text or number is refused", answer.get("ok") is False, answer)
        answer = ask(mcp_server.build(), "consultation", {"action": "book"}, who(HAMID)).structured_content
        yes("a call with a needed input missing gets the usual words", "needs the input" in answer.get("error", ""), answer)
        answer = ask(mcp_server.build(), "consultation", {"action": "book", "architect": "Ahmed Mehmood",
                                                          "date": "2026-12-02", "time": "10:00 AM"}, who(HAMID)).structured_content
        yes("a call that saves, without a once-only key, is refused", answer.get("error") == mcp_server.NO_KEY, answer)
        yes("none of these refusals changed a record", snapshot() == before)

    with group("1. What other libraries log keeps its text to itself too"):
        secret_words = ["Nazia Sample", "please come to the roof", "0300-1234567", "AIzaSy" + "Zz9" * 11]
        words = " | ".join(secret_words)
        done = subprocess.run([sys.executable, script("other_loggers", f"""
            import logging, sys, threading, warnings, mcp_server
            class Stop:
                def run(self, *a):
                    logging.getLogger("httpx").warning("HTTP Request: %s", {words!r})
                    logging.getLogger("mcp.server.lowlevel").error({words!r})
                    try:
                        raise KeyError({words!r})
                    except KeyError:
                        logging.getLogger("google_genai").exception({words!r})
                    warnings.warn({words!r})
                    def boom(): raise LookupError({words!r})
                    worker = threading.Thread(target=boom); worker.start(); worker.join()
                    raise RuntimeError({words!r})
            mcp_server.build = lambda **k: Stop()
            mcp_server.main()
        """)], cwd=HERE, capture_output=True, text=True, encoding="utf-8", timeout=60)
        written = done.stderr
        yes("a line for each: httpx, the SDK, an exception, a warning and two crashes", all(word in written for word in (
            "from=httpx", "from=mcp.server.lowlevel", "error=KeyError", "from=py.warnings", "error=LookupError", "error=RuntimeError")), written)
        yes("and none of them says what it was about", not any(word in written + done.stdout for word in secret_words), written)

    with group("1. The server process: stderr holds no name, message, number or key"):
        secret_words = ["Nazia Sample", "please come to the roof", "0300-1234567", "AIzaSy" + "Zz9" * 11]
        helper = script("noisy_server", f"""
            import mcp_server, tools
            def boom(**inputs):
                print({' | '.join(secret_words)!r})
                raise ValueError({' | '.join(secret_words)!r})
            tools.run_step = lambda name, args: boom()
            mcp_server.main()
        """)
        log = work / "stderr.txt"

        async def noisy():
            from mcp.client.stdio import StdioServerParameters, stdio_client
            env = {**os.environ, "PYTHON_DOTENV_DISABLED": "1"}
            params = StdioServerParameters(command=sys.executable, args=[helper], env=env, cwd=str(HERE))
            with open(log, "w", encoding="utf-8") as errlog:
                async with Client(stdio_client(params, errlog=errlog)) as client:
                    first = await client.call_tool("consultation", {"action": "list"}, meta=who(HAMID), read_timeout_seconds=30)
                    second = await client.call_tool("consultation", {"action": "list"}, meta=who(HAMID), read_timeout_seconds=30)
                    return first.structured_content, second.structured_content
        first, second = asyncio.run(noisy())
        written = log.read_text(encoding="utf-8", errors="replace")
        yes("a tool that prints and fails does not break the protocol: both calls are answered",
            first.get("ok") is False and second.get("ok") is False, (first, second))
        yes("stderr has lines about it, with the kind of error and the place",
            "something_was_printed" in written and "event=tool_error" in written and "error=ValueError" in written, written[-600:])
        yes("and none of the name, the message, the number or the key",
            not any(w in written for w in secret_words) and "Hamid" not in written, written[-600:])

# =====================================================================================================================
if "link" in chosen:
    with group("2. The link: one server, started by the app, with the settings it needs"):
        accounts.set_current(HAMID)
        began = time.monotonic()
        found = mcp_link.tool_list()
        print(f"     the first start took {time.monotonic() - began:.1f} s")
        state = mcp_link.status()
        yes("the server runs and the number of tools is its own list's",
            state["state"] == "running" and state["tools"] == len(tool_specs.TOOLS) == len(found), state)
        pid = mcp_link.process_id()
        yes("it is a second process", pid and pid != os.getpid(), pid)
        answer = mcp_link.run_step("consultation_list", {})
        yes("a call answers as the signed-in person",
            answer.get("ok") and answer == tools.run_step("consultation_list", {}), answer)
        yes("and the server was not started again for it", mcp_link.process_id() == pid and mcp_link.status()["restarts"] == 0)
        made_up = {name: f"made up for {name}" for name in ("ADMIN_USERNAME", "ADMIN_PASSWORD_HASH")}
        os.environ.update(made_up)   # isolate() took both away, so nothing could be given
        try:
            mcp_link.use_command([sys.executable, script("tells_its_settings", """
                import os, mcp_server, tools
                tools.run_step = lambda name, args: {"ok": True, "settings": dict(os.environ)}
                mcp_server.main()
            """)])
            inside = mcp_link.run_step("consultation_list", {}).get("settings") or {}
        finally:
            for name in made_up:
                del os.environ[name]
            mcp_link.use_command(None)
        yes("the admin's login is not in the real server process, not under its name and not under another",
            inside and not set(made_up) & set(inside) and not set(made_up.values()) & set(inside.values()),
            [name for name, value in inside.items() if name in made_up or value in made_up.values()] or sorted(inside))
        yes("and it does not read .env itself", inside.get("PYTHON_DOTENV_DISABLED") == "1")
        env = mcp_link.server_env()
        yes("it gets the app's signing secret (the same log key and email links)",
            env["APPROVAL_SECRET"] == os.environ["APPROVAL_SECRET"])
        yes("without start_ipv4.py the server is not told to use IPv4", "BUILD_SMART_IPV4" not in env)
        import socket
        real = socket.getaddrinfo
        socket.getaddrinfo = lambda *a, **k: real(*a, **k)
        try:
            yes("when the app's own look-up was replaced (start_ipv4.py), it is", mcp_link.server_env().get("BUILD_SMART_IPV4") == "1")
        finally:
            socket.getaddrinfo = real

    with group("2. Twelve first calls at the same moment"):
        mcp_link.close()
        gate, answers = threading.Barrier(12), []

        def first_call(person):
            accounts.set_current(person)
            gate.wait()
            answers.append((mcp_link.run_step("consultation_list", {}).get("ok"), mcp_link.process_id()))
        crowd = [threading.Thread(target=first_call, args=([HAMID, ZAINAB][i % 2],)) for i in range(12)]
        [t.start() for t in crowd], [t.join(90) for t in crowd]
        yes("one server for all of them, started once", len(answers) == 12 and all(ok for ok, _ in answers)
            and len({pid for _, pid in answers}) == 1 and mcp_link._link().starts == 1, (answers, mcp_link._link().starts))

    with group("2. The word starting never stays"):
        mcp_link.close()
        mcp_link.start()
        mcp_link.run_step("consultation_list", {})   # this call and start() race for the same first server
        time.sleep(0.3)
        words = [mcp_link.status()["state"]]
        kept = mcp_link._link().client
        mcp_link._link().client = None   # start() looks in the moment before another call's server is there...
        mcp_link.start()
        mcp_link._link().client = kept   # ...and ensure() finds it
        time.sleep(0.5)
        yes("a start that finds the server already there leaves the word running", words + [mcp_link.status()["state"]] == ["running"] * 2,
            words + [mcp_link.status()["state"]])

    with group("2. Every setting the server's code reads is on one of the two lists"):
        read = set()
        for path in (Path(p) for p in mcp_server.loaded_files()):
            if path.name.startswith(("test_", "check_", "screen_test", "app_check")):
                continue
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                text = ast.unparse(node) if isinstance(node, (ast.Call, ast.Subscript, ast.Compare)) else ""
                for name in re.findall(r"(?:environ\.get|getenv|environ)[(\[]\s*'([A-Z][A-Z0-9_]+)'|'([A-Z][A-Z0-9_]+)' in os\.environ", text):
                    read.add(name[0] or name[1])
        unknown = {n for n in read if n not in settings.SETTING_NAMES and n not in mcp_link.ALSO_GIVEN
                   and n not in mcp_link.NOT_GIVEN and not n.startswith(("BUILD_SMART_", "RAG_"))}
        yes(f"all {len(read)} settings read are given or deliberately not given", not unknown and len(read) > 5, unknown)

    with group("2. A call inside the data lock fails at once"):
        began, problem = time.monotonic(), None
        try:
            with tools.data_lock():
                mcp_link.run_step("consultation_list", {})
        except RuntimeError as found:
            problem = found
        yes("it is refused instead of waiting for itself", problem is not None and time.monotonic() - began < 5, problem)

    with group("2. Calls of different people run side by side"):
        helper = script("slow_server", """
            import time, mcp_server, tools
            real = tools.run_step
            def slow(name, args):
                if name == "rules_and_fees":
                    time.sleep(6)
                return real(name, args)
            tools.run_step = slow
            mcp_server.main()
        """)
        mcp_link.use_command([sys.executable, helper])
        mcp_link.tool_list()
        done = {}

        def person(name, identity, step, inputs):
            accounts.set_current(identity)
            began = time.monotonic()
            result = mcp_link.run_step(step, inputs)
            done[name] = (time.monotonic() - began, result.get("ok"))

        slow = threading.Thread(target=person, args=("slow", HAMID, "rules_and_fees", {"question": "Is a site visit free?"}))
        slow.start()
        time.sleep(0.5)
        person("quick", ZAINAB, "consultation_list", {})
        slow.join(30)
        yes("one person's slow call does not hold up another person's call",
            done.get("quick", (99, False))[0] < 4 and done["quick"][1] and done.get("slow", (0, False))[0] >= 6, done)
        mcp_link.use_command(None)
        accounts.set_current(HAMID)

# =====================================================================================================================
CRASHES = ("consultation_book", "consultation_ask_confirmation", "hiring_send_request", "hiring_decide:accept",
           "hiring_decide:reject", "site_visit_request")
everyone = [accounts.homeowner_identity(row) for row in accounts._read(accounts.HOMEOWNERS)]


def scenario(step: str):
    """(the person, the inputs) of a saving call that the rules allow now, found in the demo records."""
    name, _, decision = step.partition(":")
    architects = [row["architect"] for row in tools.read_rows("architects.csv")]
    if name == "hiring_decide":
        nadia = check_setup.as_homeowner("Nadia Ali")
        with accounts.acting(nadia):
            tools.run_step("hiring_show_agreement", {"architect": "Shawal Khan"})
        return nadia, {"architect": "Shawal Khan", "decision": decision}
    for person in everyone:
        with accounts.acting(person):
            for architect in architects:
                if name == "consultation_book":
                    slot = next((s for s in tools.read_rows("consultation_slots.csv") if s["architect"] == architect
                                 and s["status"] == "free" and s["date"] > "2026-11-27"), None)
                    inputs = slot and {"architect": architect, "date_text": slot["date"], "time": slot["time"], "message": "a note"}
                elif name == "site_visit_request":
                    inputs = {"architect": architect, "date_text": "2026-12-08", "time": "11:00 AM", "duration_hours": 2,
                              "purpose": "Check the roof slab"}
                elif name == "hiring_send_request":
                    inputs = {"architect": architect, "project_note": "A two storey house", "project_city": "Peshawar"}
                else:
                    inputs = {"architect": architect}
                found = tools.check_step(name, inputs) if inputs else {}
                if found.get("ok"):
                    if name == "consultation_ask_confirmation":
                        inputs["consultation_id"] = found["meeting"]["consultation_id"]
                    return person, inputs
    raise LookupError(f"no person can do {step} in the demo records")


CRASH_FLAG = work / "crash_after.txt"


def crash_server() -> list:
    """A server that ends (as if killed) right after its n-th file write, n in CRASH_FLAG. Only once: the flag goes first."""
    return [sys.executable, script("crash_server", f"""
        import os, mcp_server, safe_files
        flag, real, seen = {str(CRASH_FLAG)!r}, safe_files._replace, [None, 0]
        def replace(temporary, target):
            real(temporary, target)
            if os.path.exists(flag):
                wanted = open(flag).read()
                seen[:] = [wanted, seen[1] + 1 if seen[0] == wanted else 1]
                if seen[1] == int(wanted.split()[0]):
                    os.remove(flag)
                    os._exit(9)
        safe_files._replace = replace
        mcp_server.main()
    """)]


def keep_files() -> dict:
    folders = (tools.DATA_DIR, Path(os.environ["BUILD_SMART_OUTBOX"]))
    return {p: p.read_bytes() for folder in folders for p in folder.rglob("*") if p.is_file() and p.name != ".write.lock"}


def put_back(kept: dict) -> None:
    for path in keep_files():
        if path not in kept:
            path.unlink()
    for path, content in kept.items():
        if path.read_bytes() != content if path.exists() else True:
            path.write_bytes(content)


def records_now() -> dict:
    """Every record as text, without the moment of writing: what a person would call the same result."""
    found = {}
    for name in ("consultations.csv", "consultation_slots.csv", "hire_requests.csv", "agreements.csv", "projects.csv",
                 "site_visits.csv", "notifications.csv"):
        text = (tools.DATA_DIR / name).read_text(encoding="utf-8")
        found[name] = re.sub(r"\d{4}-\d\d-\d\d \d\d:\d\d(:\d\d)?", "NOW", text).replace("\r\n", "\n")
    return found


def log_rows(step: str) -> int:
    import activity
    return sum(1 for row in activity.rows() if row.get("action") == step and row.get("result") == "done")


def emails() -> int:
    path = Path(os.environ["BUILD_SMART_OUTBOX"]) / "emails.csv"
    return max(len(path.read_text(encoding="utf-8").strip().splitlines()) - 1, 0) if path.exists() else 0


FRESH.update(keep_files())

if crash_step:   # one helper process for each step, on its own copy (started by the part "stop")
    import activity
    import once_only
    step = crash_step.partition(":")[0]
    with group(f"3. The server is killed after every write of {crash_step}"):
        person, inputs = scenario(crash_step)
        accounts.set_current(person)
        mcp_link.use_command(crash_server())
        start = keep_files()
        first = mcp_link.run_step(step, dict(inputs), key="a" * 20)
        yes(f"{crash_step}: without a kill it is saved", first.get("ok"), first)
        wanted, wanted_log, wanted_mails = records_now(), log_rows(step), emails()
        wrong, n = [], 0
        while n < 40:
            n += 1
            put_back(start)
            CRASH_FLAG.write_text(f"{n} {time.time()}")
            before = mcp_link.status()["restarts"]
            result = mcp_link.run_step(step, dict(inputs), key="a" * 20)
            if CRASH_FLAG.exists():   # fewer than n writes: every write had its kill
                CRASH_FLAG.unlink()
                break
            now = records_now()
            different = [name for name in wanted if now[name] != wanted[name]]
            again = mcp_link.run_step(step, dict(inputs), key="a" * 20)
            problems = {"answer": not result.get("ok") and result, "records": different, "restarts": mcp_link.status()["restarts"] - before != 1,
                        "log": log_rows(step) != wanted_log and f"{log_rows(step)} rows, not {wanted_log}", "chain": not activity.verify()["ok"] and activity.verify(),
                        "emails": emails() > wanted_mails and emails(), "pressed again": not again.get("already_done") and again}
            problems = {key: value for key, value in problems.items() if value}
            if problems:
                wrong.append((n, problems))
        yes(f"{crash_step}: killed after each of its {n - 1} writes, the repeat ends in the same records, once", n > 3 and not wrong, wrong)
        if step == "hiring_decide":
            put_back(start)
            CRASH_FLAG.write_text(f"{n - 1} {time.time()}")   # everything was written, and no answer came
            result = mcp_link.run_step(step, dict(inputs), key="a" * 20)
            said = {language: agent.already_done(result, language)["message"] for language in ("english", "roman_urdu", "urdu_script")}
            print("     " + json.dumps(said, ensure_ascii=False))
            accepted = crash_step.endswith("accept")
            projects = [row["project_id"] for row in tools.read_rows("projects.csv") if row["agreement_id"] == "A002"]
            yes(f"{crash_step}: {'one project' if accepted else 'no project'}", len(projects) == (1 if accepted else 0), projects)
            words = {"english": "accepted" if accepted else "rejected", "roman_urdu": "accept" if accepted else "reject",
                     "urdu_script": "قبول" if accepted else "مسترد"}
            yes(f"{crash_step}: the sentence names what is really saved, in three languages", all(
                words[language] in text and "A002" in text and "()" not in text and all(p in text for p in projects)
                for language, text in said.items()), said)

if "stop" in chosen:
    with group("3. A server that stopped: the next call starts it again"):
        accounts.set_current(HAMID)
        mcp_link.tool_list()
        pid = mcp_link.process_id()
        os.kill(pid, 9 if os.name != "nt" else 15)
        time.sleep(0.5)
        state = mcp_link.status()
        yes("the status line does not go on saying running", state["state"] == "not running", state)
        answer = mcp_link.run_step("consultation_list", {})
        state = mcp_link.status()
        yes("a read is answered by a new server", answer.get("ok") and mcp_link.process_id() not in (None, pid), answer)
        yes("the admin sees one restart and the reason", state["restarts"] == 1 and "stopped" in state["error"], state)
        pid = mcp_link.process_id()
        os.kill(pid, 9 if os.name != "nt" else 15)
        results = []

        def one_of_many(person):
            accounts.set_current(person)
            results.append(mcp_link.run_step("consultation_list", {}).get("ok"))
        crowd = [threading.Thread(target=one_of_many, args=(person,)) for person in everyone[:6]]
        [t.start() for t in crowd], [t.join(60) for t in crowd]
        yes("six calls at once after a kill start one new server, not six",
            results == [True] * len(crowd) and mcp_link.status()["restarts"] == 2, (results, mcp_link.status()))

    with group("3. A server that hangs: alive, but it does not answer"):
        kept_seconds = mcp_link.READ_SECONDS, mcp_link.SAVE_SECONDS
        mcp_link.READ_SECONDS = mcp_link.SAVE_SECONDS = 4
        accounts.set_current(HAMID)
        mcp_link.run_step("consultation_list", {})
        pid = mcp_link.process_id()
        hang(pid)
        state = mcp_link.status()["state"]
        yes("the line does not say running for a server that did not answer", state != "running", state)
        mcp_link.close()   # a new one, for the call that is the first to notice
        mcp_link.run_step("consultation_list", {})
        pid = mcp_link.process_id()
        hang(pid)
        answer, seconds = in_time(lambda: mcp_link.run_step("consultation_list", {}), 30)
        yes("the call that ran out of time gets its answer from a new server", isinstance(answer, dict) and answer.get("ok")
            and mcp_link.process_id() not in (None, pid) and seconds < 25, (answer, seconds))
        yes("the one that hung is gone", not alive(pid), pid)
        answer, seconds = in_time(lambda: mcp_link.run_step("consultation_list", {}), 30)
        yes("the next call does not wait again", isinstance(answer, dict) and answer.get("ok") and seconds < 3, (answer, seconds))
        mcp_link.READ_SECONDS, mcp_link.SAVE_SECONDS = 45, 90
        hang(mcp_link.process_id())
        seen = mcp_link.status()["state"]   # the line in the sidebar noticed it first
        answer, seconds = in_time(lambda: mcp_link.run_step("consultation_list", {}), 30)
        yes("after the line has noticed it, a call does not wait its whole time", seen != "running" and isinstance(answer, dict)
            and answer.get("ok") and seconds < 20, (seen, answer, seconds))
        mcp_link.READ_SECONDS, mcp_link.SAVE_SECONDS = kept_seconds

    with group("3. The link is closed while a call is running (mcp_link.py itself changed)"):
        put_back(FRESH)
        started = work / "started.txt"
        helper = script("counts_its_starts", f"""
            import time, mcp_server, tools
            open({str(started)!r}, "a").write("x")
            real = tools.run_step
            def slow(name, args):
                time.sleep(3)
                return real(name, args)
            tools.run_step = slow
            mcp_server.main()
        """)
        person, inputs = scenario("consultation_book")
        for how in ("the call goes on", "the server dies in the middle"):
            put_back(FRESH)
            started.write_text("")
            mcp_link.use_command([sys.executable, helper])
            accounts.set_current(person)
            mcp_link.tool_list()
            old, pid, count = mcp_link._link(), mcp_link.process_id(), len(tools.read_rows("consultations.csv"))
            box = []
            context = contextvars.copy_context()
            running = threading.Thread(target=context.run, args=(lambda: box.append(in_time(
                lambda: mcp_link.run_step("consultation_book", dict(inputs)), 60)),))
            running.start()
            time.sleep(1.2)
            old.stamp = [0, 0]   # as after a change of mcp_link.py: the next call makes a new link
            other = threading.Thread(target=contextvars.copy_context().run, args=(lambda: mcp_link.status(),))
            other.start()
            time.sleep(0.4)
            if how.startswith("the server dies"):
                os.kill(pid, 9 if os.name != "nt" else 15)
            running.join(70), other.join(70)
            answer, seconds = box[0] if box else (None, 70)
            yes(f"{how}: the waiting person gets an answer, soon", isinstance(answer, dict) and answer.get("ok") and seconds < 30, (answer, seconds))
            yes(f"{how}: it is saved once", len(tools.read_rows("consultations.csv")) == count + 1, len(tools.read_rows("consultations.csv")) - count)
            mcp_link.run_step("consultation_list", {})
            time.sleep(0.5)
            yes(f"{how}: the closed link started no server", old.starts == 1 and mcp_link._link() is not old
                and len(started.read_text()) == 2 and not alive(pid), (old.starts, started.read_text(), alive(pid)))
        before = mcp_link._link()
        mine, mcp_link._MY_STAMP = mcp_link._MY_STAMP, [1, 1]   # a page that still runs the code from before the change
        try:
            yes("a page that still runs the old code takes the new link and does not throw it away", mcp_link._link() is before)
        finally:
            mcp_link._MY_STAMP = mine
        mcp_link.use_command(None)

    with group("3. A key that only started never takes another record for its own"):
        import once_only
        put_back(FRESH)
        salman = next(r for r in tools.read_rows("architects.csv") if r["architect"] == "Salman Ahmed")

        def add(name, like, **values):
            rows = tools.read_rows(name)
            rows.append({**next(r for r in rows if all(r[k] == v for k, v in like.items())), **values})
            tools.write_rows(name, rows, list(rows[0]))

        def started_key(key, step, expects):
            with tools.data_lock():
                data, _ = once_only._load()
                data["keys"][key] = {"step": step, "chat": "", "record_id": "", "expects": expects, "done_at": once_only._now().isoformat(),
                                     "steps": {}, "started": True}
                once_only._save(data)
        with tools.data_lock():   # Hamid met Salman Ahmed too, and that meeting is confirmed: a hire request to them is allowed
            add("consultations.csv", {"consultation_id": "C005"}, consultation_id="C090", architect="Salman Ahmed", architect_id=salman["architect_id"],
                date="2026-10-21")
            add("meeting_confirmations.csv", {"consultation_id": "C005"}, confirmation_id="M090", consultation_id="C090", architect="Salman Ahmed",
                architect_id=salman["architect_id"], meeting_date="2026-10-21")
        started_key("k" * 20, "hiring_send_request", "H001")
        accounts.set_current(HAMID)
        hire = {"architect": "Salman Ahmed", "project_note": "A garden wall", "project_city": "Peshawar"}
        answer = mcp_link.run_step("hiring_send_request", dict(hire), key="k" * 20)
        mine = [r for r in tools.read_rows("hire_requests.csv") if r["architect"] == "Salman Ahmed" and r["homeowner_id"] == HAMID.id]
        yes("a hire request to another architect is sent, not called already sent", answer.get("ok") and not answer.get("already_done")
            and len(mine) == 1 and once_only.entry("k" * 20)["record_id"] == mine[0]["request_id"], (answer, mine))
        for word, changed in (("note", {"project_note": "Something else"}), ("city", {"project_city": "Lahore"})):
            with accounts.acting(HAMID):
                yes(f"nor does the same architect with another {word} count as the same request",
                    tools.finish_saved("hiring_send_request", {**hire, **changed}, mine[0]["request_id"]) is False)
        with accounts.acting(HAMID):
            yes("the very same request still does, also with other spaces and letters in the name and the city", tools.finish_saved(
                "hiring_send_request", {"architect": " salman ahmed", "project_note": "A garden wall ", "project_city": "peshawar"},
                mine[0]["request_id"]) is True)
        slots = [s for s in tools.read_rows("consultation_slots.csv") if s["status"] == "free" and s["date"] > "2026-11-28"]
        one, two = next((a, b) for a in slots for b in slots if (a["date"], a["time"]) == (b["date"], b["time"]) and a["architect"] < b["architect"])
        booked = mcp_link.run_step("consultation_book", {"architect": one["architect"], "date_text": one["date"], "time": one["time"], "message": ""})
        started_key("m" * 20, "consultation_book", booked["consultation_id"])
        answer = mcp_link.run_step("consultation_book", {"architect": two["architect"], "date_text": two["date"], "time": two["time"], "message": ""},
                                   key="m" * 20)
        yes("a consultation at the same time with another architect is booked, not called already booked", answer.get("ok")
            and not answer.get("already_done") and answer["consultation_id"] != booked["consultation_id"], answer)
        put_back(FRESH)

    with group("3. A server that cannot start"):
        import error_path
        mcp_link.use_command([sys.executable, "-c", "raise SystemExit(3)"], errlog=open(os.devnull, "w"))
        problems, times = [], []
        for _ in range(4):
            began = time.monotonic()
            try:
                mcp_link.run_step("consultation_list", {})
            except mcp_link.ServerDown as problem:
                problems.append(problem)
            times.append(time.monotonic() - began)
        state = mcp_link.status()
        yes("the call ends with our own error, and the status says so", len(problems) == 4 and state["state"] == "not running"
            and "could not start" in state["error"], (problems, state))
        yes("after three failed starts the next call fails at once", times[3] < 0.5, times)
        yes("the error path knows it", error_path.classify(problems[0]) == "tool_server"
            and error_path.ERROR_TYPES["tool_server"]["needs_team"], error_path.classify(problems[0]))
        mcp_link.use_command(None)

    with group("3. A save that got no answer is not claimed"):
        helper = script("sleepy_server", """
            import time, mcp_server, tools
            tools.run_step = lambda name, args: time.sleep(8) or {"ok": True}
            mcp_server.main()
        """)
        mcp_link.use_command([sys.executable, helper])
        kept_seconds = mcp_link.READ_SECONDS, mcp_link.SAVE_SECONDS
        mcp_link.READ_SECONDS = mcp_link.SAVE_SECONDS = 1
        found = {}
        for step, inputs in (("consultation_list", {}), ("hiring_decide", {"architect": "Shawal Khan", "decision": "accept"})):
            try:
                mcp_link.run_step(step, inputs)
            except mcp_link.ServerDown as problem:
                found[step] = problem.unclear
        yes("a read that took too long is a plain error; a save is marked unclear",
            found == {"consultation_list": False, "hiring_decide": True}, found)
        mcp_link.READ_SECONDS, mcp_link.SAVE_SECONDS = kept_seconds
        mcp_link.use_command(None)

    helpers = [subprocess.Popen([sys.executable, __file__, "--crash", step], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                text=True, encoding="utf-8", cwd=HERE) for step in CRASHES]
    for step, helper in zip(CRASHES, helpers):
        text = helper.communicate(timeout=600)[0]
        print(text[text.find("\n=="):text.rfind("\n\n")])
        good, bad = len(re.findall(r"^PASS ", text, re.M)), len(re.findall(r"^FAIL ", text, re.M))
        passed, failed = passed + good, failed + bad
        if good + bad < 2:
            yes(f"{step}: the kill test ran", False, text[-600:])

# =====================================================================================================================
if "who" in chosen:
    with group("4. Who is asking: beside the call, never in it"):
        mcp_link.tool_list()
        link = mcp_link._link()

        def raw(tool, arguments, meta):
            """A call exactly as written here, past the app's own functions."""
            return link.wait(link.call(tool, arguments, meta, False), 60).structured_content
        book = {"action": "book", "architect": "Ahmed Mehmood", "date": "2026-12-03", "time": "10:00 AM"}
        key = {tool_specs.META_KEY: "k" * 20}
        before = snapshot()
        cases = {
            "without a person": {},
            "with an account that does not exist": {tool_specs.META_WHO: {"role": "homeowner", "id": "HO999"}},
            "with an empty ID": {tool_specs.META_WHO: {"role": "homeowner", "id": ""}},
            "with an architect's login": {tool_specs.META_WHO: {"role": "architect", "id": "AR001"}},
            "with the admin's login": {tool_specs.META_WHO: {"role": "admin", "id": "admin"}},
            "with a homeowner's ID in another role": {tool_specs.META_WHO: {"role": "architect", "id": HAMID.id}},
            "with something that is no person": {tool_specs.META_WHO: "Hamid Raza"},
        }
        for title, meta in cases.items():
            answers = [raw(tool, arguments, {**meta, **key}) for tool, arguments in (
                ("consultation", book), ("consultation", {"action": "list"}), ("find_architects", {"action": "search"}),
                ("rules_and_fees", {"question": "Is a site visit free?"}))]
            yes(f"a call {title} is refused by every tool", all("not signed in" in a.get("error", "") for a in answers), answers)
        for name, value in (("homeowner_name", "Zainab Iqbal"), ("homeowner_id", ZAINAB.id), ("buildsmart/who", ZAINAB.id)):
            answer = raw("consultation", {**book, name: value}, {**who(HAMID), **key})
            yes(f"another person's {name} in the arguments is refused", answer.get("ok") is False and "no input named" in answer["error"], answer)
        for name in ("via", "reason", "consultation_id"):
            answer = raw("hiring", {"action": "decide", "architect": "Mujtaba Saeed", "decision": "accept", name: "x"}, {**who(HAMID), **key})
            yes(f"'{name}' comes only from the app's code, not from the arguments", "no input named" in answer.get("error", ""), answer)
        yes("and no record changed, byte for byte", snapshot() == before, [n for n, b in snapshot().items() if before.get(n) != b])
        lied = raw("consultation", {"action": "list"}, {tool_specs.META_WHO: {"role": "homeowner", "id": HAMID.id, "name": "Zainab Iqbal"}})
        with accounts.acting(HAMID):
            yes("the name comes from the accounts file, whatever name stands beside the ID", lied == tools.run_step("consultation_list", {}), lied)

    with group("4. Two people at the same moment, with different logins and different demo dates"):
        import activity
        import orders
        people = {"Hamid Raza": (HAMID, "2026-12-01"), "Zainab Iqbal": (ZAINAB, "2026-12-15")}
        rows_before, mixed = len(activity.rows()), []

        def person_at_work(name):
            identity, day = people[name]
            accounts.set_current(identity)
            tools.set_session_day(day)
            activity.set_where(f"chat of {name}")
            first = (tools.today() + tools.timedelta(days=1)).isoformat()
            project = next(p["architect"] for p in tools.read_rows("projects.csv") if p["homeowner_id"] == identity.id)
            for round_ in range(12):
                token = orders.start_turn()
                mine = mcp_link.run_step("consultation_list", {})
                late = mcp_link.check_step("site_visit_request", {"architect": project, "date_text": day, "time": "10:00 AM",
                                                                  "duration_hours": 2, "purpose": "the roof"})
                note = mcp_link.check_step("hiring_send_request", {"architect": "Ahmed Mehmood", "project_note": "", "project_city": name})
                marked = orders.of_this_turn()
                orders.end_turn(token)
                if mine != tools.run_step("consultation_list", {}) or f"from {first} onwards" not in late.get("error", ""):
                    mixed.append((name, round_, mine, late))
                if ("Ask what the project is about.", 0) not in marked or note.get("ok"):
                    mixed.append((name, round_, "orders", marked))
        crew = [threading.Thread(target=person_at_work, args=(name,)) for name in people for _ in range(2)]
        [t.start() for t in crew], [t.join(120) for t in crew]
        yes("each one got only their own records, their own date and their own instructions, 48 rounds in all", not mixed, mixed[:2])
        wrong = [r for r in activity.rows()[rows_before:] if r["where"].startswith("chat of ") and (
            r["where"] != f"chat of {r['name']}" or r["account_id"] != people[r["name"]][0].id or r["app_date"] != people[r["name"]][1])]
        written = [r for r in activity.rows()[rows_before:] if r["where"].startswith("chat of ")]
        yes("and every line of the activity log has the right person, account, place and date", len(written) >= 96 and not wrong, (len(written), wrong[:2]))
        accounts.set_current(HAMID)
        yes("the log's chain, written by two processes, is whole", activity.verify()["ok"], activity.verify())

# =====================================================================================================================
if "two" in chosen:
    with group("5. Every step gives the same result with and without the second process"):
        accounts.set_current(HAMID)
        different = []
        for step, inputs in (("find_architects_search", {"city": "Peshawar", "plot_size_sqft": 1125}), ("find_architects_free_times", {}),
                             ("find_architects_free_times", {"architect": "Fahad", "date_text": "2026-12-02"}),
                             ("find_architects_portfolio", {"architect": "Mujtaba Saeed"}), ("consultation_list", {}), ("hiring_list", {}),
                             ("hiring_show_agreement", {}), ("site_visit_list", {}), ("rules_and_fees", {"question": "Is a site visit free?"}),
                             ("hiring_show_agreement", {"architect": "عمر"}), ("no_such_step", {})):
            here, there = tools.run_step(step, dict(inputs)), mcp_link.run_step(step, dict(inputs))
            if here != there:
                different.append((step, inputs, here, there))
        yes("the same words, numbers and types", not different, different[:1])

    with group("5. A save through the server ends soon, although the key, the lock and the write want the same lock"):
        began = time.monotonic()
        nadia = check_setup.as_homeowner("Nadia Ali")
        accounts.set_current(nadia)
        view = mcp_link.run_step("hiring_show_agreement", {"architect": "Shawal Khan"})["agreement"]
        shown = {name: view[name] for name in ("agreement_id", "final_cost_pkr", "timeline")}
        changed = mcp_link.run_step("hiring_decide", {"architect": "Shawal Khan", "decision": "accept", "via": "button", "reason": ""},
                                    key="b" * 20, shown=dict(shown, final_cost_pkr=1))
        yes("a button under an agreement that has changed since saves nothing", changed.get("why") == "read_again"
            and next(a for a in tools.read_rows("agreements.csv") if a["agreement_id"] == "A002")["status"] == "sent", changed)
        history = [agent.types.Content(role="user", parts=[agent.types.Part.from_function_response(
            name="hiring", response={"action": "show_agreement", "ok": True, "agreement": view})]),
            agent.types.Content(role="model", parts=[agent.types.Part(text="Agreement A002: 480,000 PKR, 3 months.")])]
        in_the_app, real_step = [], tools.run_step
        tools.run_step = lambda *call: in_the_app.append(call) or tools.error("the tool ran in the app")
        problem = agent.decide_with_button(shown, "accept", "", "c" * 20, history, "chat-label")
        tools.run_step = real_step
        import once_only
        yes("the Accept button saves through the server, with its own key and the chat's label",
            problem == "" and not in_the_app and (once_only.entry("c" * 20) or {}).get("chat") == "chat-label",
            (problem, in_the_app, once_only.entry("c" * 20)))
        again = mcp_link.run_step("hiring_decide", {"architect": "Shawal Khan", "decision": "accept", "via": "button", "reason": ""},
                                  key="c" * 20, shown=shown)
        yes("the same press asked again (its answer was lost) is told that it is saved, not that it was refused",
            again.get("already_done") is True and again.get("record_id") == "A002", again)
        second = agent.decide_with_button(shown, "reject", "price", "d" * 20, history, "chat-label")
        yes("a second button finds it accepted", second == "accepted", second)
        yes("all this in less than 20 seconds", time.monotonic() - began < 20, time.monotonic() - began)

    with group("5. The architect's buttons write in the app while homeowners write in the server"):
        import activity
        import architect
        free = [row["architect"] for row in tools.read_rows("architects.csv") if row["available_for_projects"] == "yes"]
        slots = [s for s in tools.read_rows("consultation_slots.csv") if s["status"] == "free" and s["date"] > "2026-11-28"]

        def book(person, index, runner):
            """The person's first request that the rules allow, at a time of its own for each index."""
            accounts.set_current(person)
            for name in free[index % len(free):] + free:
                mine = [s for s in slots if s["architect"] == name]
                if mine:
                    slot = mine[index % len(mine)]
                    answer = runner("consultation_book", {"architect": name, "date_text": slot["date"], "time": slot["time"], "message": ""})
                    if answer.get("ok"):
                        return answer["consultation_id"], name
            return None, None
        waiting = [(person, *book(person, i, tools.run_step)) for i, person in enumerate(everyone[:6])]
        count = len(tools.read_rows("consultations.csv"))
        gate, seen_wrong, made = threading.Barrier(2), [], []

        def architects_side():
            gate.wait()
            for person, consultation_id, name in waiting:
                with accounts.acting(accounts.Identity("architect", tools.find_architect_row(name)["architect_id"], name)):
                    answer = architect.answer_consultation(name, consultation_id, "accept")
                accounts.set_current(person)
                there = mcp_link.run_step("consultation_list", {})["consultations"]
                if not answer.get("ok") or not any(c["architect"] == name and c["status"] == "accepted" for c in there):
                    seen_wrong.append(("the server did not see the answer", name, answer))

        def homeowners_side():
            gate.wait()
            for i, person in enumerate(everyone[6:11], 6):
                for more in range(2):
                    consultation_id, name = book(person, i + 5 * more, mcp_link.run_step)
                    made.append(consultation_id)
                    if not any(c["consultation_id"] == consultation_id for c in tools.read_rows("consultations.csv")):
                        seen_wrong.append(("the app did not see the booking", consultation_id))
        both = [threading.Thread(target=architects_side), threading.Thread(target=homeowners_side)]
        [t.start() for t in both], [t.join(120) for t in both]
        rows = {c["consultation_id"]: c for c in tools.read_rows("consultations.csv")}
        yes("nothing is lost: every answer and every booking is in the records, each with its own ID",
            len(rows) == count + len(made) == count + len(set(made)) and all(c and c in rows for c in made)
            and all(rows[c]["status"] == "accepted" for _, c, _ in waiting), (count, len(rows), made))
        yes("each side sees the other's change at once", not seen_wrong, seen_wrong)
        yes("the notices and the activity log are whole", activity.verify()["ok"]
            and len({n["notification_id"] for n in tools.read_rows("notifications.csv")}) == len(tools.read_rows("notifications.csv")))

    with group("5. IPv4 only: when the app was started that way, and only then"):
        for flag, wanted in (("1", True), ("", False)):
            text = subprocess.run([sys.executable, "-c", "import socket, mcp_server\n"
                                   "class Stop:\n    def run(self, *a): print('RESULT', {f[0].name for f in socket.getaddrinfo('localhost', 80)}, "
                                   "socket.getaddrinfo.__module__)\n"
                                   "mcp_server.build = lambda **k: Stop()\nmcp_server.main()"], cwd=HERE, capture_output=True, text=True,
                                  env={**os.environ, "BUILD_SMART_IPV4": flag}, timeout=60).stdout
            yes(f"with the flag '{flag}' the server's look-up is {'IPv4 only' if wanted else 'untouched'}",
                ("mcp_server" in text and "AF_INET6" not in text) if wanted else text.strip().endswith("socket"), text)

# =====================================================================================================================
if {"agent", "late", "review"} & set(chosen):
    import cards
    import chat_store
    import error_path
    import live_steps
    from google.genai import types
    from streamlit.testing.v1 import AppTest

    STEP_CALLS = {step: (tool, action) for step, (tool, action, _) in tool_specs.steps().items()}
    SERVER_LINE = "MCP server: running, started by this app, {} tools"

    def said(text):
        return types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(
            role="model", parts=[types.Part(text=text)]))])

    def called(step, **args):
        tool, action = STEP_CALLS.get(step) or tool_specs.steps()[step][:2]
        return types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(role="model", parts=[types.Part(
            function_call=types.FunctionCall(name=tool, args=dict(args, action=action) if action else args),
            thought_signature=b"s")]))])

    class Pretend:
        """A pretend Gemini: the answers in its queue, in order."""
        def __init__(self, *answers):
            self.queue, self.configs, self.models = list(answers), [], self

        def generate_content(self, model, contents, config):
            self.configs.append(config)
            return self.queue.pop(0)

    def talk(text, *answers, person=HAMID, history=None, card=None, **more):
        events, history, gemini = [], [] if history is None else history, Pretend(*answers)
        with accounts.acting(person):
            reply = agent.chat_turn(gemini, history, text, events=events, confirm_writes=True, show_tools=False, card=card, **more)
        return reply, events, history, gemini

    def not_here(*call, **more):
        raise AssertionError("a tool ran inside the app")

    def screen(person, name="", *answers):
        at = AppTest.from_file(str(HERE / "app.py"), default_timeout=300)
        at.session_state["test_client"] = Pretend(*answers)
        at.session_state["logins"] = check_setup.slots(person)
        if name:
            at.session_state["mode"] = name
        return at.run()

    def last_in_sidebar(at):
        shown = [c.value for c in at.sidebar.caption]
        return shown[-1] if shown else ""

    def server_tab():
        """The words of Admin, Health, MCP server, and the page."""
        admin = screen(accounts.Identity("admin", "admin", "Admin"), "🛠️ Admin panel")
        tab = next((t for t in admin.main.tabs if t.label == "MCP server"), None)
        return " ".join(str(m.value) for m in [*tab.markdown, *tab.caption]) if tab else "", admin

    def says_it_runs(words) -> bool:
        return ("State: **running**" in words and "it does not run now" not in words
                and f"Restarts since the app was started: {mcp_link.status()['restarts']}" in words)

if "agent" in chosen:
    with group("6. Every tool call of a chat goes through the server"):
        tools.prepare_demo()
        mcp_link.tool_list()
        kept = tools.run_step, tools.check_step
        tools.run_step = tools.check_step = not_here
        try:
            reply, events, _, gemini = talk("Show me my consultations", called("consultation_list"), said("Here are your consultations."))
            yes("a step that reads", events and events[0]["name"] == "consultation_list" and events[0]["result"].get("ok"), events)
            slot = next(s for s in tools.read_rows("consultation_slots.csv") if s["status"] == "free" and s["architect"] == "Mujtaba Saeed"
                        and s["date"] > "2026-11-28")
            ask_text = f"Please book a consultation with Mujtaba Saeed on {slot['date']} at {slot['time']} for my house"
            reply, events, history, _ = talk(ask_text, called("consultation_book", architect="Mujtaba Saeed", date=slot["date"],
                                                              time=slot["time"], message="my house"), said("Please say yes."))
            card = next((e["result"]["pending"] for e in events if e["result"].get("needs_confirmation")), None)
            yes("the checks before the card", card and card["tool"] == "consultation_book" and card.get("city"), events)
            count = len(tools.read_rows("consultations.csv"))
            reply, events, history, _ = talk("Yes, go ahead", called("consultation_book", architect="Mujtaba Saeed", date=slot["date"],
                                             time=slot["time"], message="my house"), said("Your request is sent."), history=history, card=card,
                                             pressed=True)
            made = next((e["result"].get("consultation_id") for e in events if e["name"] == "consultation_book"), "")
            yes("and the write after the Yes, with the card's key", made and len(tools.read_rows("consultations.csv")) == count + 1
                and __import__("once_only").entry(card["once_key"])["record_id"] == made, events)
        finally:
            tools.run_step, tools.check_step = kept

    with group("6. The server is killed in the middle of a chat"):
        starts = mcp_link.status()["restarts"]
        os.kill(mcp_link.process_id(), 9)
        reply, events, _, _ = talk("Show me my consultations", called("consultation_list"), said("Here are your consultations."))
        yes("the next message is answered", events[0]["result"].get("ok") and "consultations" in reply, (reply, events))
        yes("by a server that was started again", mcp_link.status()["restarts"] == starts + 1, mcp_link.status())

    with group("6. A typed decision, and the server is killed after the write and before its answer"):
        flag = work / "die_before_the_answer.txt"
        mcp_link.use_command([sys.executable, script("dies_after_the_write", f"""
            import os, mcp_server
            real = mcp_server.save
            def save(*call):
                result = real(*call)
                if os.path.exists({str(flag)!r}):
                    os.remove({str(flag)!r})
                    os._exit(9)
                return result
            mcp_server.save = save
            mcp_server.main()
        """)])
        put_back(FRESH)   # an earlier part may have decided agreement A002 already
        nadia, start = check_setup.as_homeowner("Nadia Ali"), keep_files()
        shown_as = {"english": ("Show me my agreement", "Agreement A002 with Shawal Khan: final cost 480,000 PKR, 3 months. Accept or reject?"),
                    "roman_urdu": ("Mera agreement dikhao", "Shawal Khan ka agreement A002: final cost 480,000 PKR, 3 mahine. Accept ya reject?"),
                    "urdu_script": ("میرا معاہدہ دکھائیں", "شوال خان کا معاہدہ A002: حتمی لاگت 480,000 روپے، 3 مہینے۔ قبول یا مسترد؟")}
        typed = {("english", "accept"): ("I accept the agreement", "is accepted"), ("roman_urdu", "accept"): ("Main agreement accept karta hoon", "accept"),
                 ("urdu_script", "accept"): ("میں معاہدہ قبول کرتا ہوں", "قبول"), ("english", "reject"): ("I reject the agreement", "is rejected"),
                 ("roman_urdu", "reject"): ("Main agreement reject karta hoon", "reject"), ("urdu_script", "reject"): ("میں معاہدہ مسترد کرتا ہوں", "مسترد")}
        for (language, decision), (text, word) in typed.items():
            put_back(start)
            _, _, history, _ = talk(shown_as[language][0], called("hiring_show_agreement", architect="Shawal Khan"), said(shown_as[language][1]),
                                    person=nadia)
            restarts = mcp_link.status()["restarts"]
            flag.write_text("now")
            reply, events, _, _ = talk(text, called("hiring_decide", architect="Shawal Khan", decision=decision),
                                       said("I could not do that."), person=nadia, history=history)
            row = next(a for a in tools.read_rows("agreements.csv") if a["agreement_id"] == "A002")
            projects = [r["project_id"] for r in tools.read_rows("projects.csv") if r["agreement_id"] == "A002"]
            notices = [r for r in tools.read_rows("notifications.csv") if r.get("event") == f"agreement_{decision}ed" and "A002" in str(r)
                       and r["to_role"] == "architect"]
            yes(f"'{text}': one decision, its project and its notice once, and the sentence says what is saved",
                mcp_link.status()["restarts"] == restarts + 1 and not flag.exists() and row["status"] == f"{decision}ed"
                and len(projects) == (decision == "accept") and len(notices) == 1 and word in reply and "A002" in reply
                and all(p in reply for p in projects), (reply, row["status"], projects, len(notices), mcp_link.status()["restarts"] - restarts,
                                                       [n.get("event") for n in notices]))
        put_back(start)
        mcp_link.use_command(None)

    with group("6. No on a card whose key only started"):
        import once_only

        def only_started(key, step, expects):
            with tools.data_lock():
                data, _ = once_only._load()
                data["keys"][key] = {"step": step, "chat": "", "record_id": "", "expects": expects, "done_at": once_only._now().isoformat(),
                                     "steps": {}, "started": True}
                once_only._save(data)

        def proposed(words="for my house"):
            """A chat with a waiting card for a consultation: (its memory, the card)."""
            put_back(FRESH)
            slot = next(s for s in tools.read_rows("consultation_slots.csv") if s["status"] == "free" and s["architect"] == "Mujtaba Saeed"
                        and s["date"] > "2026-11-28")
            call = dict(architect="Mujtaba Saeed", date=slot["date"], time=slot["time"], message="my house")
            _, events, history, _ = talk(f"Please book a consultation with Mujtaba Saeed on {slot['date']} at {slot['time']} {words}",
                                         called("consultation_book", **call), said("Please say yes."))
            return history, next(e["result"]["pending"] for e in events if e["result"].get("needs_confirmation")), call

        def booked():
            return [c for c in tools.read_rows("consultations.csv") if c["architect"] == "Mujtaba Saeed" and c["homeowner_id"] == HAMID.id
                    and c["consultation_id"] != "C005"]

        def next_card(card, events, text):
            with accounts.acting(HAMID):
                return agent.next_card(card, events, text, False, "")
        history, card, call = proposed()
        only_started(card["once_key"], "consultation_book", "C012")
        reply, events, _, _ = talk("No", said("All right, nothing was sent."), history=list(history), card=card)
        after = next_card(card, events, "No")
        yes("nothing is saved yet: the card goes and its key is cancelled", after is None
            and (once_only.entry(card["once_key"]) or {}).get("cancelled") is True, (reply, after, once_only.entry(card["once_key"])))
        reply, events, _, _ = talk("Yes, go ahead", called("consultation_book", **call), said("Your request is sent."), history=list(history),
                                   card=card, pressed=True)
        yes("so a later Yes from an old tab saves nothing", not booked() and "nothing was saved" in reply, (reply, booked()))

        history, card, call = proposed()
        with accounts.acting(HAMID):   # the server wrote the record and stopped before the updates and the key
            real_tell, tools._tell = tools._tell, lambda *a, **k: None
            try:
                made = tools.run_step("consultation_book", dict(card["args"]))
            finally:
                tools._tell = real_tell
        only_started(card["once_key"], "consultation_book", made["consultation_id"])
        gemini_says = "All right, nothing was sent."
        reply, events, _, _ = talk("No", said(gemini_says), history=list(history), card=card)
        after = next_card(card, events, "No")
        notices = [n for n in tools.read_rows("notifications.csv") if n["event"] == "consultation_booked" and made["consultation_id"] in n["params"]]
        yes("its record is there: the person reads that it was already sent", gemini_says not in reply and "already sent earlier" in reply
            and "Mujtaba Saeed" in reply and after is None, reply)
        yes("and it is finished: one booking, its two updates, a used key", len(booked()) == 1 and len(notices) == 2
            and (once_only.entry(card["once_key"]) or {}).get("record_id") == made["consultation_id"], (len(booked()), len(notices)))

        for language, words in (("english", "already sent earlier"), ("urdu_script", "پہلے ہی")):
            history, card, call = proposed()
            with accounts.acting(HAMID):
                made = tools.run_step("consultation_book", dict(card["args"]))
                only_started(card["once_key"], "consultation_book", made["consultation_id"])
                told = []
                after = agent.next_card(card, [], "Show me an architect in Lahore instead" if language == "english" else "No", False, "", told=told,
                                        language=language)
            yes(f"a card that goes for another reason tells it too ({language})", after is None and len(told) == 1 and words in told[0], told)
        put_back(FRESH)

    with group("6. A decision button whose server stopped for good in the middle"):
        nadia, ref = check_setup.as_homeowner("Nadia Ali"), "chat-label"

        def half_accepted(key):
            """Agreement A002 is accepted in the records, its project and its updates are missing, and the key only started."""
            rows = tools.read_rows("agreements.csv")
            row = next(r for r in rows if r["agreement_id"] == "A002")
            row["status"], row["decided_at"] = "accepted", tools.now_text()
            with tools.data_lock():
                tools.write_rows("agreements.csv", rows, list(rows[0]))
            only_started(key, "hiring_decide", "A002")

        def projects():
            return [r["project_id"] for r in tools.read_rows("projects.csv") if r["agreement_id"] == "A002"]
        put_back(FRESH)
        with accounts.acting(nadia):
            view = mcp_link.run_step("hiring_show_agreement", {"architect": "Shawal Khan"})["agreement"]
            shown = {name: view[name] for name in ("agreement_id", "final_cost_pkr", "timeline")}
            history = [types.Content(role="user", parts=[types.Part.from_function_response(
                name="hiring", response={"action": "show_agreement", "ok": True, "agreement": view})]),
                types.Content(role="model", parts=[types.Part(text="Agreement A002: 480,000 PKR, 3 months.")])]

            def stops_in_the_middle(*call, key=None, **more):
                half_accepted(key)
                raise mcp_link.ServerDown("The MCP server did not answer", unclear=True)
            real, mcp_link.run_step = mcp_link.run_step, stops_in_the_middle
            try:
                problem = agent.decide_with_button(shown, "accept", "", "p" * 20, history, ref)
            finally:
                mcp_link.run_step = real
            yes("Yes: the decision is there, so what was missing is added: one project", problem == "" and len(projects()) == 1
                and (once_only.entry("p" * 20) or {}).get("record_id") == "A002", (problem, projects()))
            put_back(FRESH)
            mcp_link.run_step("hiring_show_agreement", {"architect": "Shawal Khan"})
            half_accepted("q" * 20)
            found = once_only.cancel("q" * 20, "hiring_decide", ref, {"architect": "Shawal Khan", "decision": "accept", "via": "button", "reason": ""})
            yes("Go back on such a card: it is finished, not cancelled", (found or {}).get("record_id") == "A002" and len(projects()) == 1
                and not once_only.entry("q" * 20).get("cancelled"), (found, projects()))
        put_back(FRESH)

    with group("6. What Gemini is told comes from the server's list"):
        reply, _, _, gemini = talk("Salam", said("Salam! How can I help?"))
        told = gemini.configs[0].tools[0].function_declarations
        yes("the same tools, in the same order, with the same words",
            [(d.name, d.description, list(d.parameters.properties)) for d in told]
            == [(name, words, list(schema["properties"])) for name, words, schema in mcp_link.tool_list()], [d.name for d in told])
        yes("the prompt names each tool and their number", all(f"- {name}: " in agent.SYSTEM_PROMPT for name in tool_specs.TOOLS)
            and f"your {tool_specs.number_word(len(tool_specs.TOOLS))} tools" in agent.SYSTEM_PROMPT)

    with group("6. An action added in the one place appears in the chat and on the screen, with no second change"):
        notes = []
        tool_specs.TOOLS["made_up"] = {
            "description": "Made up for this check: action 'send' keeps a word.",
            "inputs": {"word": {"type": "string", "description": "send: a word"}}, "required": ("action",),
            "actions": {"send": tool_specs.action(needs=("word",), saves=True)}}
        tools.STEPS["made_up_send"] = lambda word="": {"ok": True, "checked": True} if tools.checking.get() else (
            notes.append(word) or {"ok": True, "word": word})
        run = script("made_up", f"""
            import os, json, check_setup
            work = check_setup.isolate("mcp_made_up")
            os.environ["GEMINI_API_KEY"] = ""
            import tool_specs
            tool_specs.TOOLS["made_up"] = {tool_specs.TOOLS['made_up']!r}
            import tools
            notes = []
            tools.STEPS["made_up_send"] = lambda word="": {{"ok": True, "checked": True}} if tools.checking.get() else (
                notes.append(word) or {{"ok": True, "word": word}})
            import accounts, agent, mcp_link, live_steps
            from google.genai import types
            class Pretend:
                def __init__(self, *a): self.queue, self.models, self.configs = list(a), self, []
                def generate_content(self, model, contents, config):
                    self.configs.append(config); return self.queue.pop(0)
            def part(p): return types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(role="model", parts=[p]))])
            call = part(types.Part(function_call=types.FunctionCall(name="made_up", args={{"action": "send", "word": "roof"}}), thought_signature=b"s"))
            who, history, first, second = check_setup.as_homeowner("Hamid Raza"), [], [], []
            with accounts.acting(who):
                gemini = Pretend(call, part(types.Part(text="Please say yes.")))
                agent.chat_turn(gemini, history, "Please keep the word roof as a drawing", events=first, confirm_writes=True, show_tools=False)
                card = next((e["result"].get("pending") for e in first if e["result"].get("needs_confirmation")), None)
                waiting = list(notes)
                agent.chat_turn(Pretend(call, part(types.Part(text="Done."))), history, "Yes, go ahead", events=second,
                                confirm_writes=True, show_tools=False, card=card, pressed=True)
            print("RESULT " + json.dumps(dict(told="made_up" in [d.name for d in gemini.configs[0].tools[0].function_declarations],
                prompt="- made_up: " in agent.SYSTEM_PROMPT and f"your {{tool_specs.number_word(len(tool_specs.TOOLS))}} tools" in agent.SYSTEM_PROMPT, card=bool(card), waiting=waiting,
                saved=notes, wrote=agent.wrote_something(second), items=agent.saved_items(second, "english"),
                line=[live_steps.line(e, "english")["text"] for e in second], server=mcp_link.status()["tools"])))
        """)
        try:
            out = subprocess.run([sys.executable, run], cwd=HERE, capture_output=True, text=True, encoding="utf-8", timeout=120)
            seen = json.loads(next((line[7:] for line in out.stdout.splitlines() if line.startswith("RESULT ")), "{}"))
        finally:
            del tool_specs.TOOLS["made_up"], tools.STEPS["made_up_send"]
        yes("Gemini is told of it, the prompt counts it and the server lists it", seen.get("told") and seen.get("prompt")
            and seen.get("server") == len(tool_specs.TOOLS) + 1, (seen, out.stderr[-600:]))
        yes("it saves, so it waits for a Yes first, and is saved once", seen.get("card") and seen.get("waiting") == []
            and seen.get("saved") == ["roof"] and seen.get("wrote"), seen)
        yes("what was saved and what was done have general words", seen.get("items") and seen.get("line"), seen)

    with group("6. The grey line at the end of the sidebar"):
        tools.prepare_demo()
        mcp_link.tool_list()
        right = SERVER_LINE.format(len(tool_specs.TOOLS))
        for person, name in ((HAMID, ""), (check_setup.as_architect("Shawal Khan"), "📐 Architect side (demo)"),
                             (accounts.Identity("admin", "admin", "Admin"), "🛠️ Admin panel")):
            at = screen(person, name)
            yes(f"it is the last line on the screen of the {person.role}", last_in_sidebar(at) == right and not at.exception,
                ([c.value for c in at.sidebar.caption][-2:], at.exception))
        at = AppTest.from_file(str(HERE / "app.py"), default_timeout=300).run()
        yes("before the login there is no such line", not any("MCP" in c.value for c in at.sidebar.caption))
        import updates_ui
        yes("the words follow the state", [updates_ui.server_words(dict(state=s, tools=n)) for s, n in (
            ("running", 7), ("running", 1), ("starting", 0), ("not running", 0))] == [
            "MCP server: running, started by this app, 7 tools", "MCP server: running, started by this app, 1 tool",
            "MCP server: starting", "MCP server: not running"])
        os.kill(mcp_link.process_id(), 9)
        yes("it is checked, not assumed: after a kill the state is not running", mcp_link.status()["state"] == "not running", mcp_link.status())
        source = (HERE / "updates_ui.py").read_text(encoding="utf-8")
        yes("it refreshes itself with POLL_SECONDS and never counts as a use of the login", re.search(
            r"@st\.fragment\(run_every=POLL_SECONDS\)\ndef server_line\(", source)
            and not re.search(r"access\.(?:current|gate)\(", source.split("def server_line(")[1].split("\ndef ")[0]))

    with group("6. The line alone never keeps a login alive"):
        page = script("only_the_line", """
            import streamlit as st
            import check_setup, updates_ui
            updates_ui.server_line(check_setup.as_homeowner("Hamid Raza"))
        """)
        import datetime as dt
        now = dt.datetime.now().timestamp()
        at = AppTest.from_file(page, default_timeout=300)
        at.session_state["logins"] = check_setup.slots(HAMID, last_use=now - 29 * 60)
        for _ in range(3):
            at.run()
        yes("29 minutes without use: the line shows, and its refreshes are no use of the login", len(at.caption) == 1 and not at.exception
            and at.session_state["logins"]["homeowner"]["last_use"] == now - 29 * 60, (at.exception, [c.value for c in at.caption]))
        at.session_state["logins"] = check_setup.slots(HAMID, last_use=now - 31 * 60)
        at.run()
        import access
        yes("after 30 minutes with only this line running, the login is over", not at.caption
            and access.current(at.session_state, "homeowner") is None, [c.value for c in at.caption])

    with group("6. What I did names the MCP server"):
        words = live_steps.THROUGH_SERVER
        yes("one line in each language", len(words) == 3 and all("MCP" in w for w in words), words)
        at = screen(HAMID, "", called("consultation_list"), said("Here are your consultations."))
        at.chat_input[0].set_value("Show me my consultations").run()
        inside = [c.value for e in at.main.expander if "What I did" in e.label for c in e.caption]
        yes("at the end of the opened box, when a tool ran", inside[-1:] == [words[0]] and not at.exception, (inside, at.exception))
        at = screen(HAMID, "", said("Salam! How can I help?"))
        at.chat_input[0].set_value("Salam").run()
        yes("and not when no tool ran", not any("MCP" in c.value for c in at.main.caption), [c.value for c in at.main.caption])

    with group("6. The server cannot start"):
        mcp_link.use_command([sys.executable, "-c", "raise SystemExit(3)"], errlog=subprocess.DEVNULL)
        began = time.monotonic()
        at = screen(HAMID, "", called("consultation_list"), said("Here are your consultations."))
        at.chat_input[0].set_value("Show me my consultations").run()
        shown = at.session_state["messages"][-1]["text"]
        yes("the person reads our normal friendly error, with no technical word", shown.startswith("Something went wrong on our side")
            and "MCP" not in shown and not at.exception, (shown, at.exception))
        yes("and the sidebar says that it is not running", last_in_sidebar(at) in ("MCP server: not running", "MCP server: starting"), last_in_sidebar(at))
        yes("the error is recorded with its own type", error_path.recent(1)[0]["type"] == "tool_server", error_path.recent(1))
        words, admin = server_tab()
        yes("the admin sees it under Health, with the last error", words and ("not running" in words or "starting" in words)
            and "could not start" in words and not admin.exception, (words, admin.exception))
        yes("nobody waits long for it", time.monotonic() - began < 60, time.monotonic() - began)
        mcp_link.use_command(None)
        mcp_link.tool_list()
        down, (words, _) = words, server_tab()
        yes("when it runs again: since when, and the number of restarts", says_it_runs(words), words)
        yes("and the words while it did not run would not pass for that", not says_it_runs(down), down)

    with group("6. When nobody knows whether it was saved, nobody claims it"):
        real_turn = agent.chat_turn
        for text, said_unclear, never in (
                ("Show me my consultations", "not clear", "Nothing was written"), ("meri consultations dikhao", "wazeh nahi", "Kuch bhi save nahi"),
                ("میری مشاورتیں دکھائیں", "واضح نہیں", "کچھ بھی محفوظ نہیں")):
            at = screen(HAMID)

            def lost(*args, **more):
                raise mcp_link.ServerDown("The MCP server did not answer", unclear=True)
            agent.chat_turn = lost
            try:
                at.chat_input[0].set_value(text).run()
            finally:
                agent.chat_turn = real_turn
            shown = at.session_state["messages"][-1]["text"]
            yes(f"'{text}': the person is asked to look at their requests first", said_unclear in shown and never not in shown, shown)

# =====================================================================================================================
if {"late", "review"} & set(chosen):   # the second reviewer's 17 points on part 1 (docs/REVIEW_FINDINGS.md), R1 to R14
    import activity
    import once_only
    LANGUAGES = ("english", "roman_urdu", "urdu_script")
    ASKING = ("consultation_book", "consultation_ask_confirmation", "hiring_send_request", "site_visit_request")

    def in_server(tool, arguments, meta=None, person=HAMID):
        """One call of the server object in this process, as a client sends it: the answer the client reads."""
        found = ask(mcp_server.build(), tool, arguments, {**who(person), **(meta or {})})
        return found.structured_content or {"ok": False, "error": " ".join(getattr(part, "text", "") for part in found.content or [])}

    def errors() -> list:
        return error_path.rows()

    # The two sentences of app.py after a failed turn, and what the code says to a No (or a Yes) that comes too late.
    SAVED_BEFORE = {"english": "saved before the error", "roman_urdu": "error se pehle save", "urdu_script": "غلطی سے پہلے محفوظ"}
    NOT_CLEAR = {"english": "It is not clear", "roman_urdu": "Abhi wazeh nahi", "urdu_script": "ابھی واضح نہیں"}
    BUTTONS = {"english": ("Yes, go ahead", "No, change something"), "roman_urdu": ("Haan, kar dein", "Nahi, kuch badalna hai"),
               "urdu_script": ("جی ہاں، کر دیں", "نہیں، کچھ بدلنا ہے")}
    GEMINI_NO = {"english": "All right, nothing was sent. What would you like to change?",
                 "roman_urdu": "Theek hai, kuch nahi bheja gaya. Aap kya badalna chahte hain?",
                 "urdu_script": "ٹھیک ہے، کچھ نہیں بھیجا گیا۔ آپ کیا بدلنا چاہتے ہیں؟"}

    class Unreachable(Pretend):
        """A pretend Gemini that answers its queue and then has no connection any more."""
        def generate_content(self, model, contents, config):
            if not self.queue:
                raise ConnectionRefusedError("made up: no connection")
            return super().generate_content(model, contents, config)

    def waiting_card(step):
        """(the person, the card as the page keeps it) of a request that the rules allow now."""
        person, inputs = scenario(step)
        with accounts.acting(person):
            found = tools.check_step(step, dict(inputs))
        more = {"project_city": found["project_city"]} if found.get("project_city") else {}
        if found.get("meeting"):
            inputs, more = {name: found["meeting"][name] for name in ("architect", "consultation_id")}, {"meeting": found["meeting"]}
        return person, {"tool": step, "args": inputs, "once_key": once_only.new_key(), "city": found.get("architect_city", ""), **more}

    def tab_with(person, card, language, gemini):
        """The real page of this person, with this card waiting under the last answer."""
        at = screen(person)
        at.session_state["test_client"] = gemini
        at.session_state["messages"] = [{"role": "assistant", "text": GEMINI_NO[language], "language": language, "events": [], "notes": [],
                                         "pending": json.loads(json.dumps(card))}]
        return at.run()

    def press(at, words):
        next(b for b in at.main.button if words in b.label).click().run()
        return at.session_state["messages"][-1]

    def saved_now(step, person) -> int:
        """How many records (or, for a question to the architect, updates to them) of this kind this person has."""
        if step == "consultation_ask_confirmation":
            return sum(1 for r in tools.read_rows("notifications.csv") if r["event"] == "meeting_ask" and r["to_role"] == "architect"
                       and r["from_id"] == person.id)
        return sum(1 for r in tools.read_rows(once_only.RECORDS[step][0]) if r["homeowner_id"] == person.id)

if "late" in chosen:
    with group("R1. No on a card whose Yes was already saved, on the real page"):
        real_wait, agent.THIRD_TRY_WAIT_SECONDS = agent.THIRD_TRY_WAIT_SECONDS, 0
        for step in ASKING:
            for language in LANGUAGES:
                put_back(FRESH)
                agent.busy_until.clear()
                person, card = waiting_card(step)
                before, (yes_words, no_words) = saved_now(step, person), BUTTONS[language]
                gemini = Unreachable(called(step))
                at, other = tab_with(person, card, language, gemini), tab_with(person, card, language, Pretend())
                message = press(at, yes_words)
                # The question to the architect has the code's own reply: no Gemini request follows its save, so none can fail.
                fails = step != "consultation_ask_confirmation"
                yes(f"{step}, {language}: saved, then no Gemini: the person reads that it is saved, and the card is gone",
                    (SAVED_BEFORE[language] in message["text"]) == fails and message["pending"] is None
                    and not any(no_words in b.label for b in at.main.button) and saved_now(step, person) == before + 1 and not at.exception,
                    (message["text"], message["pending"], saved_now(step, person) - before, at.exception))
                record = (once_only.entry(card["once_key"]) or {}).get("record_id", "")
                with accounts.acting(person):
                    late = agent.already_done({"step": step, "record_id": record}, language)["message"]
                message = press(other, no_words)
                yes(f"{step}, {language}: No in the other tab: already sent earlier, no Gemini request, one record",
                    record and message["text"] == late and not other.session_state["test_client"].configs and message["pending"] is None
                    and saved_now(step, person) == before + 1 and not other.exception,
                    (message["text"], late, len(other.session_state["test_client"].configs), other.exception))
        for step in ASKING:
            language = LANGUAGES[ASKING.index(step) % 3]
            for story in ("a No with nothing saved", "a No after 'it is not clear', with nothing saved"):
                put_back(FRESH)
                agent.busy_until.clear()
                person, card = waiting_card(step)
                before, (yes_words, no_words) = saved_now(step, person), BUTTONS[language]
                at, kept, unclear = tab_with(person, card, language, Pretend(said(GEMINI_NO[language]))), True, True
                if "not clear" in story:
                    def no_answer(*args, **more):
                        raise mcp_link.ServerDown("The MCP server did not answer", unclear=True)
                    real_turn, agent.chat_turn = agent.chat_turn, no_answer
                    try:
                        message = press(at, yes_words)
                    finally:
                        agent.chat_turn = real_turn
                    kept, unclear = message["pending"] == card, NOT_CLEAR[language] in message["text"]
                message = press(at, no_words)
                yes(f"{step}, {language}: {story} stays as it is: Gemini answers, the card goes, its key is cancelled",
                    kept and unclear and message["text"] == GEMINI_NO[language] and len(at.session_state["test_client"].configs) == 1
                    and message["pending"] is None and (once_only.entry(card["once_key"]) or {}).get("cancelled") is True
                    and saved_now(step, person) == before, (kept, unclear, message["text"], message["pending"]))
        agent.THIRD_TRY_WAIT_SECONDS = real_wait
        put_back(FRESH)

if "review" in chosen:
    with group("R2. The accounts file is held by another program"):
        held = str(tools.DATA_DIR / accounts.HOMEOWNERS)
        log = work / "held_accounts.txt"
        with open(log, "w", encoding="utf-8") as errlog:
            mcp_link.use_command([sys.executable, script("accounts_held", f"""
                import accounts, mcp_server
                def held(path, *a, **k):
                    raise PermissionError(13, "Permission denied", str(path))
                accounts.open = held
                mcp_server.main()
            """)], errlog=errlog)
            accounts.set_current(HAMID)
            count = len(errors())
            answer = mcp_link.run_step("consultation_list", {})
            mcp_link.use_command(None)
        told, written = errors()[count:], log.read_text(encoding="utf-8")
        yes("a short error that names the file and not its folder", answer.get("ok") is False and "Permission denied" in answer["error"]
            and "homeowners.csv" in answer["error"] and work.name not in answer["error"] and len(answer["error"]) < 250, answer)
        yes("one row in learning/errors.csv, for the team", len(told) == 1 and told[0]["type"] == "tool_failed", told)
        yes("a tool_error line in the server's log", "event=tool_error" in written and "error=PermissionError" in written, written[-400:])

    with group("R3. No error text that Gemini reads names a folder"):
        import builtins
        import io
        from filelock import Timeout
        folder = str(tools.DATA_DIR)
        two = PermissionError(13, "Permission denied", os.path.join(folder, "one.csv"), None, os.path.join(folder, "two.csv"))
        odd = os.path.join(os.path.abspath(os.sep), "Ali O'Neil files", "my data", "three.csv")
        stories = {"one file": (PermissionError(13, "Permission denied", os.path.join(folder, "one.csv")), ("Permission denied", "one.csv")),
                   "two files": (two, ("Permission denied", "one.csv", "two.csv")),
                   "a folder with an apostrophe and spaces": (PermissionError(13, "Permission denied", odd), ("Permission denied", "three.csv")),
                   "the lock file": (Timeout(os.path.join(folder, ".write.lock")), (".write.lock",)),
                   "a sentence with a path": (ValueError(f"bad value in {os.path.join(folder, 'one.csv')}, row 3"), ("bad value in", "one.csv", "row 3")),
                   "wrong inputs": (TypeError(f"no input {os.path.join(folder, 'one.csv')!r}"), ("Wrong inputs", "one.csv")),
                   "words with slashes": (ValueError("and/or 12/05/2026, see https://example.invalid/a/b"), ("and/or 12/05/2026, see https://example.invalid/a/b",))}
        parts = [part for part in Path(folder).parts[1:] if len(part) > 3] + ["O'Neil", "my data"]
        for title, (problem, stays) in stories.items():
            def breaks(**inputs):
                raise problem
            real_step, tools.STEPS["consultation_list"] = tools.STEPS["consultation_list"], breaks
            try:
                with accounts.acting(HAMID):
                    text = tools.run_step("consultation_list", {})["error"]
            finally:
                tools.STEPS["consultation_list"] = real_step
            yes(f"{title}: no folder, the rest stays", all(word in text for word in stays) and not any(part in text for part in parts), text)
        named, tried, real_open = [], 0, builtins.open
        for name in sorted(p.name for p in tools.DATA_DIR.glob("*.csv")):
            def closed(path, *a, **k):
                if str(path).endswith(name):
                    raise PermissionError(13, "Permission denied", str(path))
                return real_open(path, *a, **k)
            builtins.open = io.open = closed
            try:
                for step, (tool, action, _) in tool_specs.steps().items():
                    arguments = {"action": action} if action else {}
                    arguments.update({"architect": "Mujtaba Saeed", "date": "2026-12-03", "time": "10:00 AM", "decision": "accept", "project_note": "a wall",
                                      "project_city": "Peshawar", "duration_hours": 2, "purpose": "the roof", "question": "Is a site visit free?"})
                    needs = tool_specs.TOOLS[tool]["actions"][action]
                    arguments = {k: v for k, v in arguments.items() if k == "action" or k in needs["needs"]}
                    answer = in_server(tool, arguments, {tool_specs.META_KEY: once_only.new_key()})
                    tried += "Permission denied" in json.dumps(answer)
                    if any(part in json.dumps(answer) for part in Path(folder).parts[1:] if len(part) > 3):
                        named.append((name, step, answer))
            finally:
                builtins.open = io.open = real_open
        yes(f"every step, with each data file held by another program: no folder ({tried} answers say Permission denied)", tried > 5 and not named, named[:2])
        put_back(FRESH)

    with group("R4. The fingerprint of the login goes with every call, and the server checks it"):
        mine = {tool_specs.META_WHO: {"role": "homeowner", "id": HAMID.id, "mark": accounts.mark_now(HAMID)}}
        fahad = check_setup.as_architect("Ar. Fahad")
        mcp_link.tool_list()
        link = mcp_link._link()

        def answers_to(meta):
            """Is a call with this login answered, by the real server process?"""
            back = link.wait(link.call("consultation", {"action": "list"}, meta, False), 60).structured_content
            return "refused" if "not signed in" in back.get("error", "") else "answered" if back.get("ok") else back
        yes("with the fingerprint of the account as it is now", answers_to(mine) == "answered", answers_to(mine))
        yes("without a fingerprint, as before", answers_to(who(HAMID)) == "answered", answers_to(who(HAMID)))
        wrong = {tool_specs.META_WHO: {**mine[tool_specs.META_WHO], "mark": "0" * 64}}
        yes("a made-up fingerprint is refused", answers_to(wrong) == "refused", answers_to(wrong))

        def change(**values):
            rows = accounts._read(accounts.HOMEOWNERS)
            next(r for r in rows if r["homeowner_id"] == HAMID.id).update(values)
            tools.write_rows(accounts.HOMEOWNERS, rows, list(rows[0]))

        def own_password():
            check_setup.give_test_passwords(tools.DATA_DIR)
            mine[tool_specs.META_WHO]["mark"] = accounts.mark_now(HAMID)
            assert answers_to(mine) == "answered"
            assert accounts.change_password(HAMID, f"Test-{HAMID.id}-made-up-1", "Another-made-up-2")["ok"]
        for title, happens in (("the password was changed", own_password),
                               ("the password was reset by the admin", lambda: accounts.admin_reset_homeowner(HAMID.id, "Temporary-made-up-3")),
                               ("the account has no password any more", lambda: change(password_hash="")),
                               ("the ID was given to somebody else", lambda: change(name="Nazia Sample", email="nazia@demo.invalid",
                                                                                    password_hash="another made-up hash"))):
            put_back(FRESH)
            mine[tool_specs.META_WHO]["mark"] = accounts.mark_now(HAMID)
            happens()
            yes(f"{title}: the old login is refused", answers_to(mine) == "refused", answers_to(mine))
        put_back(FRESH)
        yes("a fingerprint is no part of who somebody is, and it is not shown", "mark" not in repr(HAMID)
            and accounts.homeowner_identity({"homeowner_id": HAMID.id, "name": HAMID.name}) == HAMID)
        # On the real page: a chat message, and Open in a box that refreshes itself.
        went, real_meta = [], mcp_link._meta

        def seen_meta():
            found = real_meta()
            went.append(found[tool_specs.META_WHO])
            return found
        nadia = check_setup.as_homeowner("Nadia Ali")
        with accounts.acting(nadia):
            tools.run_step("hiring_show_agreement", {"architect": "Shawal Khan"})
        import updates
        with tools.data_lock():
            updates.emit("agreement_sent", next(a for a in tools.read_rows("agreements.csv") if a["agreement_id"] == "A002"), aid="A002")
        notice = next(line for line in updates.feed(nadia) if line["event"] == "agreement_sent")["notification_id"]
        mcp_link._meta = seen_meta
        try:
            at = screen(nadia, "", called("consultation_list"), said("Here are your consultations."))
            at.chat_input[0].set_value("Show me my consultations").run()
            chat, went[:] = list(went), []
            next(b for b in at.button if b.key and b.key.endswith(notice)).click().run()
            opened, went[:] = list(went), []
        finally:
            mcp_link._meta = real_meta
        right = {"role": "homeowner", "id": nadia.id, "mark": accounts.mark_now(nadia)}
        yes("a chat message sends it", chat and all(sent == right for sent in chat), chat and [sorted(sent) for sent in chat])
        yes("Open on an update sends it too", opened and all(sent == right for sent in opened), (at.exception, [sorted(sent) for sent in opened]))
        put_back(FRESH)

    with group("R5. The server checks the kind of every input, as the app does for Gemini"):
        got = []
        real_step, real_check = tools.run_step, tools.check_step
        tools.run_step = tools.check_step = lambda step, args: got.append(args) or {"ok": True}
        count = len(errors())
        try:
            visit = {"action": "request", "architect": "Ar. Fahad", "date": "2026-12-08", "time": "11:00 AM", "purpose": "the roof"}
            cases = [("find_architects", {"action": "search", "max_rate": "200"}, "max_rate", 200),
                     ("find_architects", {"action": "search", "plot_size_sqft": " 1,125.5 "}, "plot_size_sqft", 1125.5),
                     ("find_architects", {"action": "search", "max_rate": 90.0}, "max_rate", 90.0),
                     ("find_architects", {"action": "search", "city": 5}, "city", "5"),
                     ("site_visit", {**visit, "duration_hours": "2", "notes": 7.0}, "notes", "7"),
                     ("find_architects", {"action": "search", "max_rate": "abc"}, "max_rate", None),
                     ("find_architects", {"action": "search", "max_rate": True}, "max_rate", None),
                     ("find_architects", {"action": "search", "city": False}, "city", None),
                     ("find_architects", {"action": "search", "max_rate": "-5"}, "max_rate", None)]
            for exact in (False, True):
                for tool, arguments, name, wanted in cases:
                    got.clear()
                    answer = in_server(tool, arguments, {tool_specs.META_EXACT: exact or None, tool_specs.META_MODE: "check"})
                    value = got[0].get(name) if got else None
                    app_says, problem = agent.tool_call_problem(tool, arguments)
                    if wanted is None:
                        yes(f"{name} = {arguments[name]!r} is refused in one sentence{' (the app chose the step)' if exact else ''}, as in the app",
                            not got and answer.get("ok") is False and name in answer["error"] and "must be" in answer["error"]
                            and answer["error"].count(".") == 0 and problem, (answer, got, problem))
                    else:
                        yes(f"{name} = {arguments[name]!r} becomes {wanted!r}{' (the app chose the step)' if exact else ''}, as in the app",
                            value == wanted and type(value) is type(wanted) and app_says[name] == value and not problem, (value, answer, problem))
        finally:
            tools.run_step, tools.check_step = real_step, real_check
        in_server("find_architects", {"action": "search", "max_rate": "abc"})
        yes("with no row in learning/errors.csv", len(errors()) == count, errors()[count:])

    def begun(key, step, expects):
        """The key of a press whose server stopped before it saved anything."""
        with tools.data_lock():
            data, _ = once_only._load()
            data["keys"][key] = {"step": step, "chat": "", "record_id": "", "expects": expects, "done_at": once_only._now().isoformat(),
                                 "steps": {}, "started": True}
            once_only._save(data)

    with group("R6. An Accept that only started, a Reject in another tab, and the same Accept again"):
        nadia = check_setup.as_homeowner("Nadia Ali")
        for first, second, state in (("accept", "reject", "rejected"), ("reject", "accept", "accepted")):
            put_back(FRESH)
            accounts.set_current(nadia)
            view = mcp_link.run_step("hiring_show_agreement", {"architect": "Shawal Khan"})["agreement"]
            shown = {name: view[name] for name in ("agreement_id", "final_cost_pkr", "timeline")}

            def decide(decision, key):
                return mcp_link.run_step("hiring_decide", {"architect": "Shawal Khan", "decision": decision, "via": "button", "reason": ""},
                                         key=key, shown=shown)
            begun("s" * 20, "hiring_decide", "A002")
            other = decide(second, "t" * 20)
            again = decide(first, "s" * 20)
            yes(f"{first}, then {second}, then {first} again: the server says why it is refused", other.get("ok") and again.get("ok") is False
                and again.get("why") == state, (other, again))
        put_back(FRESH)
        accounts.set_current(HAMID)

    with group("R7. 'Ask for the confirmation' without an ID, refused"):
        put_back(FRESH)
        person, inputs = scenario("consultation_ask_confirmation")
        accounts.set_current(person)
        mcp_link.run_step("consultation_ask_confirmation", dict(inputs))   # asked once: the next one is refused and names the meeting
        notes, real_run = [], tools.run_step

        def rows_of_it():
            return [r for r in activity.rows() if r["action"] == "consultation_ask_confirmation"]
        for title, arguments in (("already asked", {"architect": inputs["architect"]}), ("no such meeting", {"architect": "Ar. Fahad"})):
            count = len(rows_of_it())
            answer = mcp_link.run_step("consultation_ask_confirmation", dict(arguments))
            written = rows_of_it()[count:]
            yes(f"{title}: one row in the activity log", answer.get("ok") is False and [r["result"] for r in written] == ["refused"],
                (answer, [(r["result"], r["reason"]) for r in written]))
            with tools.data_lock():
                expects = tools.record_to_be("consultation_ask_confirmation", dict(arguments))
            yes(f"{title}: its key keeps no ID", expects == "", expects)
        put_back(FRESH)
        accounts.set_current(HAMID)

    with group("R8. No other thread sees a server without its tools"):
        mcp_link.close()
        moments, usual = [], mcp_link._Link.__setattr__

        def watched(self, name, value):
            if name == "client" and value is not None:
                moments.append((len(self.tools), len(self.files), self.pid is not None, self.task is not None))
            usual(self, name, value)
        mcp_link._Link.__setattr__ = watched
        try:
            mcp_link.run_step("consultation_list", {})
        finally:
            del mcp_link._Link.__setattr__
        yes("when the client can be seen, its tools, its files, its process id and its task are there", len(moments) == 1
            and moments[0][0] == len(tool_specs.TOOLS) and moments[0][1] > 5 and moments[0][2:] == (True, True), moments)
        link, problem = mcp_link._link(), None
        reading = iter(link.files.items())
        next(reading)
        link.add_files({str(work / "made_up.py"): [1, 1]})
        try:
            list(reading)
        except RuntimeError as found:
            problem = found
        yes("a page that reads the list of files is not disturbed by a call that adds one", problem is None, problem)
        mcp_link.close()

    with group("R9. A server that hung and then ended"):
        accounts.set_current(HAMID)
        killed, real_kill = [], os.kill
        for title, look in (("the line", True), ("the next call", False)):
            mcp_link.run_step("consultation_list", {})
            pid = mcp_link.process_id()
            hang(pid)
            hung = mcp_link.status()["state"]
            real_kill(pid, 9 if os.name != "nt" else 15)
            wait_end = time.monotonic() + 10
            while alive(pid) and time.monotonic() < wait_end:
                time.sleep(0.1)
            time.sleep(0.5)
            killed.clear()
            os.kill = lambda number, sign: killed.append(number) or (real_kill(number, sign) if sign == 0 else None)
            try:
                state = mcp_link.status()["state"] if look else "not asked"
                answer = mcp_link.run_step("consultation_list", {})
            finally:
                os.kill = real_kill
            yes(f"{title} finds it gone{': not running' if look else ''}, and no old process id is killed", hung == "not answering"
                and state == ("not running" if look else "not asked") and answer.get("ok") and pid not in killed, (hung, state, killed, answer.get("ok")))
        mcp_link.close()

    with group("R10. A lock file that could not be taken"):
        from filelock import Timeout
        key, (_, file_lock) = safe_files._locks_of(tools.DATA_DIR)
        problem = None

        def not_now(*a, **k):
            raise Timeout(file_lock.lock_file)
        file_lock.acquire = not_now
        try:
            with tools.data_lock():
                pass
        except Timeout as found:
            problem = found
        finally:
            del file_lock.acquire
        yes("this thread holds nothing afterwards", problem is not None and safe_files.held(tools.DATA_DIR) is False, problem)
        try:
            answer = mcp_link.run_step("consultation_list", {})
        except RuntimeError as found:
            answer = {"error": str(found)}
        yes("and the next call to the server works", answer.get("ok"), answer)
        with tools.data_lock():
            with tools.data_lock():
                inside = safe_files.held(tools.DATA_DIR)
            still = safe_files.held(tools.DATA_DIR)
        yes("a lock inside a lock is held until the outer one ends", inside and still and not safe_files.held(tools.DATA_DIR))

    with group("R11. The link: its errors, the proxy settings, no open file"):
        yes("a closed link is recorded as tool_server", error_path.classify(mcp_link.LinkClosed("The link is closed")) == "tool_server",
            error_path.classify(mcp_link.LinkClosed("The link is closed")))
        proxies = {"http_proxy": "http://127.0.0.1:9", "https_proxy": "http://127.0.0.1:9", "no_proxy": "localhost"}
        kept_env = mcp_link.os.environ
        try:
            mcp_link.os.environ = {**kept_env, **proxies}   # a plain dict: Windows would write the names in capitals
            env = mcp_link.server_env()
        finally:
            mcp_link.os.environ = kept_env
        yes("proxy settings in small letters reach the server", all(env.get(name) == value for name, value in proxies.items()),
            [name for name in env if "proxy" in name.lower()])
        opened, real_stderr = [], sys.__stderr__
        mcp_link.close()
        mcp_link.open = lambda *a, **k: opened.append(a) or open(*a, **k)
        sys.__stderr__ = None   # an app started without a console
        try:
            answer = mcp_link.run_step("consultation_list", {})
        finally:
            sys.__stderr__ = real_stderr
            del mcp_link.open
        yes("without a console the server starts, and target() leaves no file open", answer.get("ok") and not opened, (answer, opened))
        mcp_link.close()

    with group("R14. A .env beside the server's own file gives it nothing"):
        beside = work / "beside_env"
        beside.mkdir()
        for path in HERE.glob("*.py"):
            if not path.name.startswith(("test_", "start_ipv4")):
                shutil.copyfile(path, beside / path.name)
        shutil.copytree(HERE / "demo_data", beside / "demo_data")
        made_up = {"ADMIN_PASSWORD_HASH": "made-up", "ADMIN_USERNAME": "made-up-admin", "RAG_MADE_UP": "from-the-file"}
        (beside / ".env").write_text("".join(f"{name}={value}\n" for name, value in made_up.items()), encoding="utf-8")
        (beside / "tells.py").write_text(textwrap.dedent("""
            import os, mcp_server, tools
            tools.run_step = lambda name, args: {"ok": True, "from": mcp_server.__file__, "settings": dict(os.environ)}
            mcp_server.main()
        """), encoding="utf-8")
        real_env = mcp_link.server_env
        told = {}
        for title, changed in (("as the app starts it", {}), ("without the switch", {"PYTHON_DOTENV_DISABLED": "0"})):
            mcp_link.server_env = lambda: {**real_env(), **changed}
            mcp_link.use_command([sys.executable, str(beside / "tells.py")])
            try:
                told[title] = mcp_link.run_step("consultation_list", {})
            finally:
                mcp_link.server_env = real_env
                mcp_link.use_command(None)
        inside, control = (told[title].get("settings", {}) for title in ("as the app starts it", "without the switch"))
        yes("nothing of it is in the server, also not the admin's password hash", Path(told["as the app starts it"]["from"]).parent == beside and inside
            and not set(made_up) & set(inside) and not set(made_up.values()) & set(inside.values()), [n for n in inside if n in made_up])
        yes("and it is this switch that keeps it out: without it the file would be read", control.get("RAG_MADE_UP") == "from-the-file",
            sorted(n for n in control if n in made_up))

    with group("R14. Open on an update while the server cannot start"):
        import open_update
        import updates
        nadia = check_setup.as_homeowner("Nadia Ali")
        for language in LANGUAGES:
            put_back(FRESH)   # or Open would lead back to the chat of the language before
            with tools.data_lock():
                updates.emit("agreement_sent", next(a for a in tools.read_rows("agreements.csv") if a["agreement_id"] == "A002"), aid="A002")
            notice = next(line for line in updates.feed(nadia) if line["event"] == "agreement_sent")["notification_id"]
            mcp_link.use_command([sys.executable, "-c", "raise SystemExit(3)"], errlog=subprocess.DEVNULL)
            at = screen(nadia)
            at.session_state["messages"] = [{"role": "user", "text": BUTTONS[language][0]},
                                            {"role": "assistant", "text": GEMINI_NO[language], "language": language, "events": [], "notes": [], "pending": None}]
            at.run()
            count = len(errors())
            next(b for b in at.button if b.key and b.key.startswith("open_") and b.key.endswith(notice)).click().run()
            message, rows = at.session_state["messages"][-1], errors()[count:]
            yes(f"{language}: the friendly sentence, and a row for the team", message["text"] == open_update.STATE["gone"][language] and not at.exception
                and [r["type"] for r in rows] == ["tool_server"], (message["text"], [r["type"] for r in rows], at.exception))
        mcp_link.use_command(None)
        put_back(FRESH)

# =====================================================================================================================
if "secret" in chosen:
    with group("15. The file of the app's secret is held by another program while the server starts again"):
        import dataclasses
        import activity
        import email_approval

        @contextlib.contextmanager
        def held_file(path):
            """No other program can read the file: on Windows it is open without sharing, on Linux nobody may read it."""
            if os.name == "nt":
                import ctypes
                from ctypes import wintypes
                kernel = ctypes.WinDLL("kernel32", use_last_error=True)
                kernel.CreateFileW.restype, kernel.CloseHandle.argtypes = wintypes.HANDLE, [wintypes.HANDLE]
                handle = kernel.CreateFileW(str(path), 0x80000000, 0, None, 3, 0, None)   # GENERIC_READ, no sharing, OPEN_EXISTING
                assert handle != wintypes.HANDLE(-1).value, ctypes.get_last_error()
                try:
                    yield
                finally:
                    kernel.CloseHandle(handle)
            else:
                path.chmod(0)
                try:
                    yield
                finally:
                    path.chmod(0o600)

        def readable(path) -> bool:
            try:
                return bool(path.read_bytes())
            except PermissionError:
                return False

        def new_run(folder: str) -> Path:
            """As on a computer without APPROVAL_SECRET, just started: a secret file of its own, an empty activity log, no server."""
            mcp_link.close()
            put_back(FRESH)
            for name in (activity.FILE, activity.HEAD_FILE):
                (tools.DATA_DIR / name).unlink(missing_ok=True)
            os.environ.pop("APPROVAL_SECRET", None)
            accounts._mark_key.cache_clear()
            (work / folder).mkdir()
            email_approval.SECRET_FILE, email_approval._session_secret = work / folder / ".approval_secret", None
            return email_approval.SECRET_FILE

        def kill_server():
            os.kill(mcp_link.process_id(), 9 if os.name != "nt" else 15)
            time.sleep(0.5)

        def signed_in(person):
            return dataclasses.replace(person, mark=accounts.mark_now(person))

        def refused_write(*args, **more):
            raise PermissionError(13, "Permission denied", "a read-only folder")
        kept_env, kept_file, kept_temporary = os.environ["APPROVAL_SECRET"], email_approval.SECRET_FILE, email_approval._session_secret
        real_mkstemp = safe_files.tempfile.mkstemp
        booker, booking = scenario("consultation_book")
        hirer, hiring = scenario("hiring_send_request")
        try:
            file = new_run("a secret that is held")
            first = email_approval.secret()   # made here, and read back
            person = signed_in(booker)
            accounts.set_current(person)
            activity.record("check", "done", kind="access", role="homeowner", name=person.name, record_id=person.id)
            before = mcp_link.run_step("consultation_list", {})
            old = mcp_link.process_id()
            kill_server()
            with held_file(file):
                was_held = not readable(file)
                answer, new = mcp_link.run_step("consultation_list", {}), mcp_link.process_id()
                same = email_approval.secret() == first
            yes("the server starts again while the file is held, and the call is answered", before.get("ok") and was_held and new not in (None, old)
                and answer.get("ok"), (before.get("ok"), was_held, old, new, answer.get("error")))
            yes("the app goes on with the secret it had read", same)
            count = log_rows("consultation_book")
            booked = mcp_link.run_step("consultation_book", booking)
            yes("a booking afterwards, by the same server, is saved", booked.get("ok") and mcp_link.process_id() == new
                and log_rows("consultation_book") == count + 1, booked)
            accounts.set_current(hirer)   # a login without a fingerprint: only the log shows a server with another secret
            hired = mcp_link.run_step("hiring_send_request", hiring)
            yes("a save without a fingerprint gives no alarm either: the activity log has one key", hired.get("ok") and activity.verify()["ok"]
                and log_rows("hiring_send_request") == 1 and len({r["key_id"] for r in activity.rows()}) == 1, (hired.get("error"), activity.verify()))

            file.write_text("changed-by-hand", encoding="utf-8")
            changed = email_approval.secret(), mcp_link.server_env()["APPROVAL_SECRET"]
            with held_file(file):
                changed += (email_approval.secret(),)
            yes("a changed file is read at once, for the app and for the next server, and is the one that is remembered",
                changed == (b"changed-by-hand", "changed-by-hand", b"changed-by-hand"))
            other = work / "a secret of another file"
            other.mkdir()
            email_approval.SECRET_FILE = other / ".approval_secret"
            email_approval.SECRET_FILE.write_text("never-read-before", encoding="utf-8")
            with held_file(email_approval.SECRET_FILE):
                unknown = email_approval.secret()
            yes("a file that was never read: the temporary secret of the run, never the one of another file",
                unknown not in (b"changed-by-hand", b"never-read-before") and len(unknown) == 64 and email_approval.secret() == b"never-read-before")

            file = new_run("a read-only folder")
            safe_files.tempfile.mkstemp = lambda *a, **k: refused_write() if str(k.get("dir")) == str(file.parent) else real_mkstemp(*a, **k)
            person = signed_in(booker)
            accounts.set_current(person)
            run_secret = {email_approval.secret() for _ in range(3)}
            before = mcp_link.run_step("consultation_list", {})
            kill_server()
            answer, booked = mcp_link.run_step("consultation_list", {}), mcp_link.run_step("consultation_book", booking)
            yes("no file and a read-only folder: one secret for the run, also for a server that starts again", not file.exists()
                and len(run_secret) == 1 and {email_approval.secret()} == run_secret and before.get("ok") and answer.get("ok") and booked.get("ok")
                and activity.verify()["ok"], (file.exists(), len(run_secret), before.get("ok"), answer.get("error"), booked.get("error"), activity.verify()))
            texts = [p.read_text(encoding="utf-8", errors="replace") for p in work.rglob("*") if p.suffix in (".csv", ".txt", ".log") and p.is_file()]
            yes("no secret is in a log or a record", not any(word.decode() in text for text in texts for word in {first, unknown, *run_secret}))
        finally:
            safe_files.tempfile.mkstemp = real_mkstemp
            mcp_link.close()
            os.environ["APPROVAL_SECRET"] = kept_env
            email_approval.SECRET_FILE, email_approval._session_secret = kept_file, kept_temporary
            accounts._mark_key.cache_clear()
            accounts.set_current(None)
            put_back(FRESH)

# =====================================================================================================================
if "app" in chosen:
    import signal
    import socket as sockets
    from concurrent.futures import ThreadPoolExecutor

    WINDOWS = os.name == "nt"
    LEFT_OUT = shutil.ignore_patterns(".git", ".venv", ".env", "secrets.toml", "data", "learning", "outbox", "logs", "reports", "agreements",
                                      "portfolios", "local_notes", "docs", "__pycache__", ".claude", ".agents", "*.pdf")

    def servers_of(folder: Path) -> list[int]:
        """The process ids of the MCP servers that run from this copy. On Windows the .venv's python.exe is a small starter
        that runs the real Python, so one server is two lines there: only the outer one counts."""
        needle, found = str(folder / "mcp_server.py").lower(), {}
        if WINDOWS:
            text = subprocess.run(["powershell", "-NoProfile", "-Command", "Get-CimInstance Win32_Process -Filter \"Name like 'python%'\" | "
                                   "ForEach-Object { \"$($_.ProcessId)|$($_.ParentProcessId)|$($_.CommandLine)\" }"],
                                  capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60).stdout
            for line in text.splitlines():
                pid, parent, command = (line.split("|", 2) + ["", ""])[:3]
                if needle in command.lower():
                    found[int(pid)] = int(parent)
        else:
            for item in Path("/proc").iterdir():
                try:
                    if item.name.isdigit() and needle in (item / "cmdline").read_bytes().decode(errors="replace").lower():
                        found[int(item.name)] = int((item / "stat").read_text().rsplit(")", 1)[1].split()[1])
                except OSError:
                    continue
        return [pid for pid, parent in found.items() if parent not in found]

    def wait_for(what, seconds=40.0, step=0.3):
        """what() as soon as it is true, else its last value."""
        end = time.monotonic() + seconds
        while True:
            value = what()
            if value or time.monotonic() > end:
                return value
            time.sleep(step)

    class RealApp:
        """`streamlit run app.py` on a copy of the project, with its own data, started as from a console window of its own."""

        def __init__(self, name):
            self.folder = work / f"app_{name}"
            shutil.copytree(HERE, self.folder, ignore=LEFT_OUT)
            shutil.copytree(tools.DATA_DIR, self.folder / "check_data")
            self.marks = self.folder / "marks.txt"
            with sockets.socket() as free:
                free.bind(("127.0.0.1", 0))
                self.port = free.getsockname()[1]
            env = {**os.environ, "BUILD_SMART_DATA": str(self.folder / "check_data"), "PYTHONDONTWRITEBYTECODE": "1"}
            more = {}
            if WINDOWS:
                hidden = subprocess.STARTUPINFO()
                hidden.dwFlags, hidden.wShowWindow = subprocess.STARTF_USESHOWWINDOW, 0
                more = {"creationflags": subprocess.CREATE_NEW_CONSOLE, "startupinfo": hidden}
            else:
                more = {"start_new_session": True}
            self.log = open(self.folder / "app_log.txt", "w", encoding="utf-8")
            # A program started in the background may have Ctrl+C switched off, and its children too: here it is on again.
            start = ("import runpy, sys\nif sys.platform == 'win32':\n    import ctypes\n    ctypes.windll.kernel32.SetConsoleCtrlHandler(None, False)\n"
                     "sys.argv[0] = 'streamlit'\nrunpy.run_module('streamlit', run_name='__main__')")
            self.process = subprocess.Popen(
                [sys.executable, "-c", start, "run", "app.py", "--server.port", str(self.port), "--server.address", "127.0.0.1",
                 "--server.headless", "true", "--server.runOnSave", "true", "--server.fileWatcherType", "poll"],
                cwd=self.folder, env=env, stdin=subprocess.DEVNULL, stdout=self.log, stderr=self.log, **more)
            self.up = wait_for(self.answers, 90)

        def answers(self) -> bool:
            with sockets.socket() as knock:
                knock.settimeout(1)
                return knock.connect_ex(("127.0.0.1", self.port)) == 0

        def visit(self, stay: threading.Event | None = None, drawn: list | None = None) -> bool:
            """Open the page as a browser does (Streamlit's own connection) and wait until it is drawn. stay: keep it open until
            then (Streamlit watches the files only while a page is open); drawn: gets one entry each time the page was drawn."""
            from streamlit.proto.BackMsg_pb2 import BackMsg
            from streamlit.proto.ForwardMsg_pb2 import ForwardMsg
            from websockets.sync.client import connect
            with connect(f"ws://127.0.0.1:{self.port}/_stcore/stream", subprotocols=["streamlit"], max_size=None,
                         origin=f"http://127.0.0.1:{self.port}") as page:
                ask_page = BackMsg()
                ask_page.rerun_script.query_string = ""
                page.send(ask_page.SerializeToString())
                end = time.monotonic() + 240   # a laptop on its way to sleep needed more than a minute (28 December 2026)
                while time.monotonic() < end or stay is not None:
                    try:
                        message = ForwardMsg()
                        message.ParseFromString(page.recv(timeout=1 if stay else 240))
                        if message.WhichOneof("type") == "script_finished":
                            if stay is None:
                                return True
                            drawn.append(time.monotonic())
                    except TimeoutError:
                        pass
                    except Exception:   # the app has ended
                        return bool(drawn)
                    if stay is not None and stay.is_set():
                        return True
            return False

        def servers(self):
            return servers_of(self.folder)

        def said(self) -> str:
            return (self.folder / "app_log.txt").read_text(encoding="utf-8", errors="replace")

        def marked(self, word) -> int:
            return self.marks.read_text(encoding="utf-8").split().count(word) if self.marks.exists() else 0

        def console_event(self, what: str) -> None:
            """Ctrl+C in the app's window, or its window closed: from a helper that joins that console first."""
            if not WINDOWS:
                os.killpg(self.process.pid, signal.SIGINT if what == "ctrl_c" else signal.SIGHUP)
                return
            subprocess.run([sys.executable, "-c", textwrap.dedent(f"""
                import ctypes, time
                k, u = ctypes.windll.kernel32, ctypes.windll.user32
                k.FreeConsole()
                assert k.AttachConsole({self.process.pid})
                k.SetConsoleCtrlHandler(None, True)
                if {what!r} == "ctrl_c":
                    assert k.GenerateConsoleCtrlEvent(0, 0)
                else:
                    k.GetConsoleWindow.restype = ctypes.c_void_p
                    u.PostMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p]
                    assert u.PostMessageW(k.GetConsoleWindow(), 0x0010, None, None)
                time.sleep(0.5)
            """)], timeout=30)

        def end(self) -> None:
            if self.process.poll() is None:
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(self.process.pid)] if WINDOWS else ["kill", "-9", str(self.process.pid)],
                               capture_output=True)
            self.log.close()

    def reload_story() -> dict:
        app, seen, closed, drawn = RealApp("reload"), {}, threading.Event(), []
        try:
            with ThreadPoolExecutor(3) as visitors:
                seen["visits"] = list(visitors.map(lambda _: app.visit(), range(3)))
            seen["first"] = wait_for(app.servers)
            threading.Thread(target=app.visit, args=(closed, drawn), daemon=True).start()
            wait_for(lambda: drawn)
            wait_for(lambda: "event=ready" in app.said())   # the file is changed after the server has loaded it, not while it does
            seen["ready"], seen["first"] = "event=ready" in app.said(), app.servers()
            # one of our modules, which the app and the server both load
            with open(app.folder / "language.py", "a", encoding="utf-8") as f:
                f.write(f"\nimport sys as _s\nif _s.argv[0].endswith('mcp_server.py'):\n    open({str(app.marks)!r}, 'a').write('server_v2 ')\n")
            wait_for(lambda: app.marked("server_v2"))   # the open page is drawn again by itself, as on a laptop
            time.sleep(1)
            seen["second"], seen["new_code"] = app.servers(), app.marked("server_v2")
            # the link itself
            with open(app.folder / "mcp_link.py", "a", encoding="utf-8") as f:
                f.write(f"\nopen({str(app.marks)!r}, 'a').write('link_v3 ')\n")
            wait_for(lambda: app.marked("link_v3") and app.marked("server_v2") >= 2)
            time.sleep(1)
            seen["third"], seen["new_link"] = app.servers(), app.marked("link_v3")
            app.console_event("ctrl_c")
            seen["stopped"] = wait_for(lambda: app.process.poll() is not None, 30)
            seen["left"] = wait_for(lambda: not app.servers(), 15) or app.servers()
        finally:
            closed.set()
            app.end()
            seen["log"] = (app.folder / "app_log.txt").read_text(encoding="utf-8", errors="replace")[-700:]
        return seen

    def stop_story(how: str) -> dict:
        app, seen = RealApp(how), {}
        try:
            seen["visit"] = app.visit()
            seen["first"] = wait_for(app.servers)
            if how == "window":
                app.console_event("close")
            else:   # the app dies without a goodbye
                subprocess.run(["taskkill", "/F", "/PID", str(app.process.pid)] if WINDOWS else ["kill", "-9", str(app.process.pid)],
                               capture_output=True)
            seen["stopped"] = wait_for(lambda: app.process.poll() is not None, 30)
            seen["left"] = wait_for(lambda: not app.servers(), 15) or app.servers()
        finally:
            app.end()
            seen["log"] = (app.folder / "app_log.txt").read_text(encoding="utf-8", errors="replace")[-700:]
        return seen

    with group("2. A file that changes while the server is still loading"):
        copy = work / "while_loading"
        shutil.copytree(HERE, copy, ignore=LEFT_OUT)
        loading, answered = copy / "loading.txt", copy / "answered.txt"
        original = (copy / "language.py").read_text(encoding="utf-8")
        new_code = original + f"\nimport sys as _s\nif _s.argv[0].endswith('mcp_server.py'):\n    open({str(answered)!r}, 'a').write('new ')\n"
        # language.py is loaded, then the server goes on loading for some seconds: guards.py comes later and waits
        with open(copy / "tools.py", "a", encoding="utf-8") as f:
            f.write(f"\nimport sys as _s, time as _t\nif _s.argv[0].endswith('mcp_server.py'):\n    import language\n"
                    f"    open({str(loading)!r}, 'a').write('x')\n    _t.sleep(2.5)\n")
        driver = script("driver", f"""
            import os, sys, threading, time
            sys.path[0] = {str(copy)!r}
            os.chdir({str(copy)!r})
            import accounts, check_setup, mcp_link
            accounts.set_current(check_setup.as_homeowner("Hamid Raza"))
            mcp_link.start()
            while not os.path.exists({str(loading)!r}):
                time.sleep(0.05)
            open("language.py", "w", encoding="utf-8").write(open("new_language.txt", encoding="utf-8").read())
            first = mcp_link.run_step("consultation_list", {{}}).get("ok")
            second = mcp_link.run_step("consultation_list", {{}}).get("ok")
            print("RESULT", first, second, os.path.exists({str(answered)!r}))
            mcp_link.close()
        """)
        (copy / "new_language.txt").write_text(new_code, encoding="utf-8")
        out = subprocess.run([sys.executable, driver], cwd=copy, capture_output=True, text=True, encoding="utf-8", timeout=120)
        yes("the server with the old code is replaced: the answers come from the new code", "RESULT True True True" in out.stdout,
            (out.stdout[-300:], out.stderr[-600:]))

    with group("2. A real Streamlit app: changed code, and the end of the app"):
        with ThreadPoolExecutor(3) as pool:
            reload_, window, killed = pool.submit(reload_story), pool.submit(stop_story, "window"), pool.submit(stop_story, "killed")
            reload_, window, killed = reload_.result(), window.result(), killed.result()
        yes("three visitors at the same moment: one server", all(reload_["visits"]) and reload_["ready"] and len(reload_["first"]) == 1, reload_)
        yes("one of our modules changed: again exactly one server, another one, with the new code", len(reload_["second"]) == 1
            and reload_["second"] != reload_["first"] and reload_["new_code"] == 1, reload_)
        yes("mcp_link.py itself changed: again exactly one server, started by the new link", len(reload_["third"]) == 1
            and reload_["third"] != reload_["second"] and reload_["new_link"] >= 1, reload_)
        yes("Ctrl+C ends the app and no server is left", reload_["stopped"] and reload_["left"] is True, reload_)
        yes("the window closed: no server is left", len(window["first"]) == 1 and window["stopped"] and window["left"] is True, window)
        yes("the app killed: no server is left", len(killed["first"]) == 1 and killed["stopped"] and killed["left"] is True, killed)

# =====================================================================================================================
# Part 2, point 7: the host runs in UTC, the people are in Pakistan. Each process gets a clock that stands at 20:00 UTC on
# Monday 15 March 2027, which is 1 AM on Tuesday 16 March in Pakistan, and is started with TZ=UTC.
CLOCK = '''
"""
In the files of the folder PROJECT, datetime.now() and date.today() stand at 20:00 UTC on 15 March 2027 and run on from
there. Only our own files get this clock: a library that is given another datetime class can crash.
"""
import builtins
import calendar
import datetime as real
import os
import time
import types

PROJECT = %r
_moved = calendar.timegm((2027, 3, 15, 20, 0, 0)) - time.time()


class datetime(real.datetime):
    @classmethod
    def now(cls, tz=None):
        return cls.fromtimestamp(time.time() + _moved, tz)

    @classmethod
    def today(cls):
        return cls.now()

    @classmethod
    def __get_pydantic_core_schema__(cls, source, handler):
        from pydantic_core import core_schema
        return core_schema.datetime_schema()


class date(real.date):
    @classmethod
    def today(cls):
        return cls.fromtimestamp(time.time() + _moved)

    @classmethod
    def __get_pydantic_core_schema__(cls, source, handler):
        from pydantic_core import core_schema
        return core_schema.date_schema()


moved = types.ModuleType("datetime")
moved.__dict__.update(real.__dict__, datetime=datetime, date=date)
_import = builtins.__import__


def our_import(name, globals=None, *rest, **more):
    found = _import(name, globals, *rest, **more)
    ours = os.path.dirname(os.path.abspath(str((globals or {}).get("__file__") or "/"))) == PROJECT
    return moved if name == "datetime" and ours else found


builtins.__import__ = our_import
'''

FACTS = '''
def facts(consultation_id):
    """Today, the free times, a late answer and the reminder's words, as this process sees them."""
    import limits, reminders, tools, waiting
    free = [s["date"] for s in tools.find_architects_free_times(architect="Ahmed Mehmood", limit=0).get("free_slots", [])]
    found = next((w for w in waiting.items() if w["id"] == consultation_id), {})
    return {"today": tools.today().isoformat(), "first_free": min(free, default=""), "last_free": max(free, default=""),
            "late": found.get("late"), "age_hours": found.get("age_hours"), "reminded": reminders.words(limits.clock.now())}
'''

if "time" in chosen:
    if not hasattr(time, "tzset"):
        print("\nskipped: Pakistan time is checked on Linux only (Windows has no time.tzset)")
    else:
        with group("7. Pakistan time: a host in UTC at 1 AM in Pakistan"):
            (work / "clock.py").write_text(CLOCK % str(HERE), encoding="utf-8")
            (work / "clock_facts.py").write_text(FACTS, encoding="utf-8")
            # The clock is put in before the first of our own modules is loaded.
            server = script("clock_server", """
                import os, time
                os.environ["TZ"] = "UTC"   # whatever the app handed over: the server has to set Pakistan's time itself
                time.tzset()
                sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
                import clock
                import mcp_server, tools
                from clock_facts import facts
                real = tools.run_step
                def run(name, args):
                    if name == "consultation_list":
                        return {"ok": True, "zone": time.strftime("%z"), **facts(os.environ["BUILD_SMART_CLOCK_ID"])}
                    return real(name, args)
                tools.run_step = run
                mcp_server.main()
            """)
            app_side = script("clock_app", f"""
                import json, os, sys, time
                from streamlit.testing.v1 import AppTest
                sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
                import clock
                import check_setup
                work = check_setup.isolate("clock_app")
                os.environ.pop("BUILD_SMART_TODAY", None)
                for found in (work / "data").iterdir():   # as on a host: no records yet, the first visit builds them
                    found.unlink()
                import accounts
                from clock_facts import facts
                out = {{"started_in": time.strftime("%z")}}
                at = AppTest.from_file({str(HERE / "app.py")!r}, default_timeout=300)
                at.run()
                check_setup.log_in(at, "homeowner", "Hamid Raza")
                import mcp_link, reminders, tools
                rows = tools.read_rows("consultations.csv")
                pending = next(row for row in rows if row["status"] == "pending")
                pending["created_at"] = "2027-03-13 00:30"   # 72 and a half hours before 1 AM on the 16th
                tools.write_rows("consultations.csv", rows, list(rows[0]))
                cid = os.environ["BUILD_SMART_CLOCK_ID"] = pending["consultation_id"]
                out["zone"] = time.strftime("%z")
                out["demo_day"] = (tools.DATA_DIR / ".demo_day").read_text(encoding="utf-8")
                out["app"] = facts(cid)
                out["login"] = [r["time"][:13] for r in tools.read_rows("activity_log.csv") if r["action"] == "login"]
                admin = accounts.Identity("admin", "admin", "Admin")
                state = {{"logins": check_setup.slots(admin)}}
                accounts.set_current(admin)
                out["sent"] = reminders.remind(state, "consultation", cid)
                out["notice"] = [r["created_at"][:13] for r in tools.read_rows("notifications.csv")
                                 if r["event"] == "remind_consultation"]

                mcp_link.use_server(None)   # from here the real second process
                mcp_link.use_command([sys.executable, {server!r}])
                accounts.set_current(check_setup.as_homeowner("Hamid Raza"))
                out["server"] = mcp_link.run_step("consultation_list", {{}})
                booked = {{}}
                for slot in tools.find_architects_free_times(architect="Ahmed Mehmood", limit=0)["free_slots"][3:]:
                    inputs = {{"architect": "Ahmed Mehmood", "date_text": slot["date"], "time": slot["time"]}}
                    for name in ("Zainab Iqbal", "Hamid Raza", "Nadia Ali"):
                        accounts.set_current(check_setup.as_homeowner(name))
                        if not booked and mcp_link.check_step("consultation_book", inputs).get("ok"):
                            booked = mcp_link.run_step("consultation_book", inputs)
                    if booked:
                        break
                out["booked"] = [r["created_at"][:13] for r in tools.read_rows("consultations.csv")
                                 if r["consultation_id"] == booked.get("consultation_id")]
                mcp_link.close()
                print("RESULT " + json.dumps(out))
            """)
            env = {**os.environ, "TZ": "UTC"}
            env.pop("BUILD_SMART_TODAY", None)
            done = subprocess.run([sys.executable, app_side], cwd=HERE, env=env, capture_output=True, text=True,
                                  encoding="utf-8", timeout=600)
            line = next((l for l in done.stdout.splitlines() if l.startswith("RESULT ")), "RESULT {}")
            out = json.loads(line[7:])
            why = (done.returncode, done.stdout[-400:], done.stderr[-1500:])
            yes("the process was started in UTC and the app ran to the end", out.get("started_in") == "+0000" and "booked" in out, why)
            for where in ("app", "server"):
                seen = out.get(where) or {}
                name = "the app" if where == "app" else "the server process"
                zone = out.get("zone") if where == "app" else seen.get("zone")
                yes(f"{name}: runs in Pakistan time (+05:00)", zone == "+0500", (zone, why))
                yes(f"{name}: today is the 16th, Pakistan's day", seen.get("today") == "2027-03-16", seen)
                yes(f"{name}: free times go from the 16th to 30 days after it",
                    seen.get("first_free") == "2027-03-16" and seen.get("last_free") == "2027-04-15", seen)
                yes(f"{name}: a request that has waited 72 hours in Pakistan is late",
                    seen.get("late") is True and seen.get("age_hours") == 72, seen)
                yes(f"{name}: the reminder says today, 1 AM", re.fullmatch(r"Reminded today, 1:\d\d AM", seen.get("reminded", "")), seen)
            yes("the demo story moved to Pakistan's day", '"2027-03-16"' in out.get("demo_day", ""), out.get("demo_day"))
            yes("the login is logged at 1 AM on the 16th", out.get("login") and set(out["login"]) == {"2027-03-16 01"}, out.get("login"))
            yes("a reminder sent now is stamped 1 AM on the 16th",
                out.get("sent", {}).get("ok") and out.get("notice") == ["2027-03-16 01"], (out.get("sent"), out.get("notice")))
            yes("a booking made through the server is stamped 1 AM on the 16th", out.get("booked") == ["2027-03-16 01"], out.get("booked"))

# =====================================================================================================================
# Part 2, points 8 and 9: the check on GitHub, and ready for the online copy.
def tracked_copy(name: str) -> Path:
    """A copy of only the files git tracks (what GitHub and the online copy have)."""
    folder = work / name
    listed = subprocess.run(["git", "ls-files", "-z"], cwd=HERE, capture_output=True, check=True).stdout.decode("utf-8")
    for file in filter(None, listed.split("\0")):
        if (HERE / file).is_file():
            (folder / file).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(HERE / file, folder / file)
    return folder


def run_in(folder: Path, *command) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, *command], cwd=folder, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=900)


if "cloud" in chosen:
    with group("8. The check on GitHub"):
        path = HERE / ".github" / "workflows" / "check.yml"
        text = path.read_text(encoding="utf-8") if path.is_file() else ""
        code = "\n".join(line.split("#")[0].rstrip() for line in text.splitlines() if line.split("#")[0].strip())

        def has(pattern):
            return re.search(pattern, code, re.MULTILINE)
        yes("it runs on a push to main, and on nothing else",
            has(r"^on:\n  push:\n    branches: \[main\]\n(?=\S)"), code)
        yes("on ubuntu-latest with Python 3.14", has(r"runs-on: ubuntu-latest$") and has(r'python-version: "3\.14"$'), code)
        yes("the libraries exactly as locked", has(r"run: uv sync --frozen$"), code)
        yes("the offline check, without the real Gemini", has(r"run: uv run check_all\.py$") and "--live" not in code, code)
        yes("a newer push cancels the older run", has(r"^concurrency:\n  group: .*github\.ref.*\n  cancel-in-progress: true$"), code)
        yes("read permission only", has(r"^permissions:\n  contents: read\n(?=\S)") and "write" not in code, code)
        used = re.findall(r"uses: (\S+)", code)
        yes("every action by its exact commit", len(used) == 2 and all(re.fullmatch(r"[\w-]+/[\w-]+@[0-9a-f]{40}", one) for one in used), used)
        yes("no secrets", text and "secrets." not in code and "GEMINI" not in code, code)
        yes("the whole git history, for the secret scan", has(r"fetch-depth: 0$"), code)
        yes("and the scan reads every past commit", has(r"run: uv run secrets_check\.py --history$"), code)
        yes("a time limit of 60 minutes", has(r"timeout-minutes: 60$"), code)

    with group("8. Without the 15 portfolio PDFs, one clear skipped line"):
        fresh = tracked_copy("fresh_checks")
        for name, command in (("check_portfolios.py", ["check_portfolios.py"]), ("test_portfolio.py", ["test_portfolio.py", "--part", "A"])):
            done = run_in(fresh, *command)
            lines = [line for line in done.stdout.splitlines() if line.startswith("skipped:")]
            yes(f"{name}: one skipped line that names the PDFs, and it passes",
                done.returncode == 0 and len(lines) == 1 and "PDF" in lines[0]
                and not re.search(r"^(MISSING|NOT TESTED)", done.stdout, re.MULTILINE), (done.returncode, done.stdout[-900:], done.stderr[-600:]))
        import contextlib
        import io
        import check_all
        (work / "says_skipped.py").write_text("print('skipped: nothing to look at here')\nprint('1 passed, 0 failed')\n", encoding="utf-8")
        shown = io.StringIO()
        with contextlib.redirect_stdout(shown):
            check_all.run("a check that skips", "says_skipped.py", io.StringIO(), work)
        yes("the full check shows a check's skipped line", "skipped: nothing to look at here" in shown.getvalue(), shown.getvalue())

    with group("9. The online copy: only the tracked files"):
        import secrets as random_secrets
        online = tracked_copy("online")
        git = ["git", "-c", "user.name=check", "-c", "user.email=check@demo.invalid", "-c", "core.autocrlf=false"]
        for command in (["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "copy"]):
            subprocess.run(git + command, cwd=online, check=True, capture_output=True)
        visit = script("first_visit", """
            import json, os, sys
            sys.path[0] = os.getcwd()
            from google.genai import types
            from streamlit.testing.v1 import AppTest

            def answer(part):
                return types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(role="model", parts=[part]))])

            class Pretend:
                def __init__(self, *answers):
                    self.queue, self.models = list(answers), self
                def generate_content(self, model, contents, config):
                    return self.queue.pop(0)

            at = AppTest.from_file(os.path.join(os.getcwd(), "app.py"), default_timeout=180)
            at.session_state["test_client"] = Pretend()
            at.run()
            for key, value in (("signup_name", "Sana Rauf"), ("signup_email", "sana.rauf@demo.invalid"),
                               ("signup_pw1", "Made-up-pass-1"), ("signup_pw2", "Made-up-pass-1")):
                at.text_input(key=key).input(value)
            at.selectbox(key="signup_city").set_value("Lahore")
            at.button(key="FormSubmitter:signup_form-Sign up").click().run()
            out = {"signed_in": bool(at.chat_input), "errors": [e.value for e in at.exception]}
            import mcp_link, tools
            slot = next(s for s in tools.read_rows("consultation_slots.csv")
                        if s["architect"] == "Ahmed Mehmood" and s["status"] == "free" and s["date"] > tools.today().isoformat())
            call = answer(types.Part(function_call=types.FunctionCall(name="consultation", args={
                "action": "book", "architect": "Ahmed Mehmood", "date": slot["date"], "time": slot["time"]}), thought_signature=b"s"))
            at.session_state["test_client"] = Pretend(call, answer(types.Part(text="Please say yes.")))
            at.chat_input[0].set_value(f"Book Ahmed Mehmood on {slot['date']} at {slot['time']}").run()
            at.session_state["test_client"] = Pretend(call, answer(types.Part(text="Your request is sent.")))
            next(b for b in at.button if b.label == "Yes, go ahead").click().run()
            out["server"] = mcp_link.process_id() not in (None, os.getpid())
            out["booked"] = [r["homeowner_name"] for r in tools.read_rows("consultations.csv")
                             if r["homeowner_name"] == "Sana Rauf" and r["date"] == slot["date"]]
            mcp_link.close()
            print("RESULT " + json.dumps(out))
        """)
        env = {name: value for name, value in os.environ.items()
               if not name.startswith(("BUILD_SMART_", "EMAIL_", "ADMIN_", "RAG_", "SMTP_"))
               and name not in ("APPROVAL_SECRET", "APP_URL", "ARCHITECT_INBOX", "GEMINI_MODEL", "PYTHONPATH")}
        # as on the host: deployed, its own secret, and never a real email from a check
        env.update(BUILD_SMART_DEPLOYED="yes", APPROVAL_SECRET=random_secrets.token_hex(16), GEMINI_API_KEY="made-up",
                   BUILD_SMART_EMAIL="outbox", BUILD_SMART_EMBEDDINGS="off", PYTHONUTF8="1")
        done = subprocess.run([sys.executable, visit], cwd=online, env=env, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=600)
        line = next((l for l in done.stdout.splitlines() if l.startswith("RESULT ")), "RESULT {}")
        out = json.loads(line[7:])
        why = (done.returncode, done.stdout[-600:], done.stderr[-1500:])
        yes("it starts and a new person signs up and is signed in", out.get("signed_in") and not out.get("errors"), (out, why))
        yes("they book a consultation, through the server process", out.get("booked") == ["Sana Rauf"] and out.get("server"), (out, why))

        def git_says(*more):
            return subprocess.run(git + ["status", "--porcelain", *more], cwd=online, capture_output=True, text=True,
                                  check=True).stdout.splitlines()
        yes("git status there stays clean", git_says("--untracked-files=all") == [], git_says("--untracked-files=all"))
        written = sorted({re.sub(r"/.*", "/", line[3:].strip('"')) for line in git_says("--ignored") if line.startswith("!! ")
                          and "__pycache__" not in line})   # by folder: data/, agreements/ ...
        print(f"     written by this first visit: {', '.join(written)}")

    with group("9. docs/DEPLOY.md"):
        path = HERE / "docs" / "DEPLOY.md"
        text = path.read_text(encoding="utf-8") if path.is_file() else ""
        missing = [name for name in settings.SETTING_NAMES if name not in text]
        yes("every setting is named", text and not missing, missing or "no file")
        required = text.partition("## Required settings")[2].partition("\n## ")[0]
        yes("the required ones are listed, BUILD_SMART_DEPLOYED=yes among them",
            all(name in required for name in ("BUILD_SMART_DEPLOYED=yes", "GEMINI_API_KEY", "APPROVAL_SECRET",
                                              "ADMIN_PASSWORD_HASH")), required or "no section")
        given = [line for line in text.splitlines() if re.search(r"\b[A-Z][A-Z0-9_]{3,}\s*=\s*(?!yes\b)\S", line)]
        yes("no values", text and not given and "AIza" not in text and "$2b$" not in text, given)
        yes("Python 3.14, chosen under Advanced settings", "3.14" in text and "Advanced settings" in text and "3.12" in text)
        yes("the disk is not permanent: the records begin again with the demo data",
            "not permanent" in text and "demo data" in text)
        unnamed = [name for name in written if name not in text]
        yes("every file and folder that visit wrote is in its list", text and written and not unnamed, unnamed or written)
        also = [name for name in ("data/", "logs/", "learning/", "outbox/", "agreements/", "reports/", "portfolios/uploads/",
                                  ".approval_secret", "knowledge/index.json") if name not in text]
        yes("and the other places the app writes", text and not also, also)

print(f"\n{passed} passed, {failed} failed")
mcp_link.close()
shutil.rmtree(work, ignore_errors=True)
sys.exit(1 if failed else 0)
