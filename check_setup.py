# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Phase 5: every check works on temporary copies, never your real folders.

    temp_folder()            a temporary folder for a check; it goes away when the program ends, also after a failure
    isolate("chat_check")    a check script calls it first, before tools, learning or agent are imported:
                             data/ (from demo_data), learning/ (a copy),
                             the agreement and report PDFs, an empty outbox, and a test secret, all in one
                             temporary folder that is removed when the script ends
    save_lessons(...)        --save-lessons in chat_check.py and test_tools.py: only the new lessons of the
                             run go to your real learning/lessons.csv, each one printed; never an error
    temp_learning()          improve.py --replay: the errors of a replay stay in a temporary folder
    snapshot(), changes()    check_all.py: your real folders before and after a run
    pretend_writes()         BUILD_SMART_EXIT_TEST=isolation (only test_rules.py sets it): one error, one
                             lesson, one booking, one email and one PDF through the normal code, so a test
                             can see where a script's files really go, without Gemini

Before phase 5, chat_check.py, test_tools.py and rag_eval.py wrote their errors (and the first two their
lessons) into your real learning/ folder.
"""
import atexit
import contextlib
import csv
import hashlib
import os
import re
import secrets
import shutil
import tempfile
from pathlib import Path

HERE = Path(__file__).parent
REAL_LEARNING = HERE / "learning"
# The folders check_all.py watches. A check may never change them.
WATCHED = ("data", "learning", "outbox", "agreements", "reports", "logs", "portfolios")
SKIP_NAMES = (".write.lock",)   # the lock file of a folder comes and goes; it is not a change
COPY_IGNORE = shutil.ignore_patterns(".write.lock", ".*.tmp")


def remove_folder(folder) -> None:
    """The folder with everything in it, also read-only files (on Windows a git repository has them, and rmtree leaves them)."""
    for path in Path(folder).rglob("*"):
        with contextlib.suppress(OSError):
            if path.is_file():
                path.chmod(0o600)
    shutil.rmtree(folder, ignore_errors=True)


def temp_folder(prefix: str = "build_smart_", dir=None) -> Path:
    """
    A temporary folder for a check. It goes away when the program ends, also after an error or an exit (class of 24 December 2026:
    about 2,500 folders had stayed behind). Every check makes its folders here; test_class_points.py checks that.
    """
    folder = Path(tempfile.mkdtemp(prefix=prefix, dir=dir))
    atexit.register(remove_folder, folder)
    return folder


def copy_pdfs(target, ignore=COPY_IGNORE) -> None:
    """
    Review finding L5: the agreements/ and reports/ folders for a check's copy (target/agreements, target/reports).
    The demo PDFs are not in git, so a fresh clone has none: each one that is missing is made from demo_data, with
    the story's own dates. Never writes into the project's own folders.
    """
    import agreement_pdf   # only reportlab and safe_files: safe to load before tools
    import report_pdf
    import safe_files
    target = Path(target)
    for folder in ("agreements", "reports"):
        if (HERE / folder).is_dir():
            shutil.copytree(HERE / folder, target / folder, ignore=ignore, dirs_exist_ok=True)
        (target / folder).mkdir(parents=True, exist_ok=True)

    def demo_rows(name):
        with open(HERE / "demo_data" / name, newline="", encoding="utf-8") as f:
            return list(csv.DictReader(f))
    for row in demo_rows("agreements.csv"):
        if row["agreement_id"] in agreement_pdf.DEMO_PROJECTS and not (target / row["pdf_file"]).is_file():
            safe_files.write_bytes(target / row["pdf_file"], agreement_pdf.make_demo(row))
    for row in demo_rows("site_visit_reports.csv"):
        if row.get("pdf_file") and not (target / row["pdf_file"]).is_file():
            safe_files.write_bytes(target / row["pdf_file"], report_pdf.make(row, []))


# ---------- phase 9b: accounts for the checks ----------
# The demo accounts in demo_data/ hold the hashes of the REAL demo passwords (make_demo_logins.py, private), or none. A
# check never knows them. In its temporary copy every demo account gets a made-up test password instead, and the demo reset
# of the copy puts the same test hashes back. Nothing here touches demo_data/ or your real data/.
_TEST_HASHES = {}


def test_password(account_id: str) -> str:
    """The made-up password of a demo account in a check (for example Test-HO001-made-up-1). Never a real one."""
    return f"Test-{account_id}-made-up-1"


def _test_hash(account_id: str) -> str:
    if account_id not in _TEST_HASHES:
        import bcrypt
        _TEST_HASHES[account_id] = bcrypt.hashpw(test_password(account_id).encode(), bcrypt.gensalt(4)).decode()
    return _TEST_HASHES[account_id]


def give_test_passwords(data_dir) -> None:
    """Every demo account in data_dir gets its test password (hash), and must_change no."""
    for name, key in (("homeowners.csv", "homeowner_id"), ("architect_logins.csv", "architect_id")):
        path = Path(data_dir) / name
        if not path.is_file():
            continue
        with open(path, newline="", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            columns, rows = list(reader.fieldnames or []), list(reader)
        demo_ids = {r[key] for r in csv.DictReader(open(HERE / "demo_data" / name, newline="", encoding="utf-8-sig"))}
        for row in rows:
            if row[key] in demo_ids:
                row["password_hash"], row["must_change"] = _test_hash(row[key]), "no"
        with open(path, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, columns, lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)


def use_test_accounts(data_dir) -> None:
    """A check's accounts: fast bcrypt (4 rounds), test passwords in the copy, and in the copy after every demo reset."""
    import accounts
    accounts.ROUNDS = 4
    give_test_passwords(data_dir)
    if not getattr(accounts.restore_demo_accounts, "tested", False):
        real = accounts.restore_demo_accounts

        def restore(demo_dir):
            count = real(demo_dir)
            give_test_passwords(accounts.data_dir())
            return count
        restore.tested = True
        accounts.restore_demo_accounts = restore


# ---------- phase 9b: the older tests, which still say who a person is with a name ----------
LEGACY_HOMEOWNER_STEPS = ("consultation_book", "consultation_list", "hiring_list", "hiring_send_request",
                          "hiring_show_agreement", "hiring_decide", "site_visit_request", "site_visit_list")
LEGACY_ARCHITECT_FUNCTIONS = ("answer_consultation", "mark_meeting_held", "answer_hire_request", "send_agreement",
                              "check_agreement", "answer_visit", "submit_report", "inbox", "waiting_count")


def demo_csvs():
    """The demo_data tables a test copies into its working folder; the account files stay (they hold the test passwords)."""
    import accounts
    return [p for p in (HERE / "demo_data").glob("*.csv") if p.name not in accounts.ACCOUNT_FILES]


def legacy_identity(name: str):
    """
    TESTS ONLY. Before phase 9b a test said who a homeowner was by passing a name. This turns such a name into a login of that
    person: the demo homeowner with that name, or a new made-up account (with a test password: a login needs one, AG-F2). The
    code under test never reads the name: it only sees the login (accounts.acting). Used by the older test files; the phase
    9b tests (test_phase9b.py) do not use it.
    """
    import accounts
    name = " ".join(str(name or "").split())
    if not name or name.lower() in ("unknown", "user", "customer", "homeowner", "client", "n/a", "none", "test"):
        return None   # a placeholder is nobody: the tool then says nobody is signed in
    rows = accounts._read(accounts.HOMEOWNERS)
    row = next((r for r in rows if r["name"].lower() == name.lower()), None)
    if row is None:
        number = max([int(r["homeowner_id"][2:]) for r in rows if r["homeowner_id"][2:].isdigit()] or [0]) + 1
        row = {"homeowner_id": f"HO{number:03d}", "name": name, "email": f"legacy{number}@demo.invalid", "city": "Peshawar",
               "password_hash": _test_hash(f"HO{number:03d}"), "must_change": "no", "created_at": "2026-11-01 09:00:00"}
        accounts._write(accounts.HOMEOWNERS, rows + [row], accounts.HOMEOWNER_COLUMNS)
    return accounts.homeowner_identity(row)


def legacy_architect(name: str):
    import accounts
    rows = []
    path = Path(accounts.data_dir()) / "architects.csv"
    if path.is_file():
        with open(path, newline="", encoding="utf-8-sig") as f:
            rows = list(csv.DictReader(f))
    needle = " ".join(str(name or "").split()).lower()
    row = next((r for r in rows if r["architect"].lower() == needle), None)
    return accounts.Identity("architect", row["architect_id"] if row else "", row["architect"] if row else name)


LEGACY_CITY = "Peshawar"   # TESTS ONLY (phase 9b-2): the project city an older test gets when it names none
LEGACY = {"who": None, "off": False, "city": False}   # follow=True: the person a pretend Gemini last named; the screen's homeowner login becomes them
GIVEN_CITY = []   # the pretend calls that got LEGACY_CITY here: a test may use the same call again


class real_identity:
    """
    TESTS ONLY: inside this block the legacy shim does nothing, so a pretend Gemini that sends a name really is ignored and
    the call runs as the person who is logged in (accounts.acting). Used where a test checks exactly that.
    """
    def __enter__(self):
        LEGACY["off"] = True

    def __exit__(self, *problem):
        LEGACY["off"] = False


def legacy_names(follow: bool = False) -> None:
    """
    TESTS ONLY, for the files written before the logins: a call that passes a person's name runs as the login of that
    person, and a pretend Gemini that sends homeowner_name signs that person in for the turn. See legacy_identity.
    follow=True (screen_test.py): that person stays signed in on the homeowner screen until another one is named, so a
    Yes pressed on a later run still runs as the person who asked.
    """
    import accounts
    import agent
    import architect
    import tools
    if getattr(tools, "legacy_names_on", False):
        return
    tools.legacy_names_on = True
    if follow:
        real_set = accounts.set_current

        def set_current(identity):
            if identity is not None and identity.role == "homeowner" and LEGACY["who"] is not None:
                identity = LEGACY["who"]
            real_set(identity)
        accounts.set_current = set_current

    def homeowner_step(real):
        def run(*args, **kwargs):
            if real.__name__ == "hiring_send_request" and "project_city" not in kwargs and not LEGACY["off"]:
                kwargs["project_city"] = LEGACY_CITY   # phase 9b-2: an older test names no project city
            if "homeowner_name" in kwargs:
                name = kwargs.pop("homeowner_name")
            elif args:   # the old signatures all started with the homeowner's name
                name, args = args[0], args[1:]
            else:        # no name given: the call runs as whoever is logged in
                return real(*args, **kwargs)
            with accounts.acting(legacy_identity(name)):
                return real(*args, **kwargs)
        run.__name__ = real.__name__
        return run

    for step in LEGACY_HOMEOWNER_STEPS:
        setattr(tools, step, homeowner_step(getattr(tools, step)))
        if tools.STEPS.get(step) is not None:
            tools.STEPS[step] = getattr(tools, step)
    real_run_tool = tools.run_tool

    def with_city(name, args):
        """TESTS ONLY (phase 9b-2): a hire request an older test sends names no project city; it gets one."""
        sends = (name == "hiring_send_request" or (name == "hiring" and (args or {}).get("action") == "send_request"))
        if sends and not LEGACY["off"] and not (args or {}).get("project_city"):
            args = dict(args or {}, project_city=LEGACY_CITY)
        return args

    def run_tool(name, args):
        args = with_city(name, args)
        who = legacy_identity((args or {}).get("homeowner_name"))
        if who is None:
            return real_run_tool(name, args)
        with accounts.acting(who):
            return real_run_tool(name, args)
    tools.run_tool = run_tool
    real_step = tools.run_step

    def run_step(name, args):
        args = with_city(name, dict(args or {}))
        who = legacy_identity(args.pop("homeowner_name", None))
        if who is None:
            return real_step(name, args)
        with accounts.acting(who):
            return real_step(name, args)
    tools.run_step = run_step

    def at_the_door(real):
        """An old test's Gemini names the person in a tool call: they are signed in before the call goes to the server."""
        def run(name, args, *more, **named):
            args = with_city(name, dict(args or {}))
            who = legacy_identity(args.pop("homeowner_name", None))
            if who is None and accounts.current() is None and not LEGACY["off"] and name.startswith(("find_architects", "rules_and_fees")):
                # These need no person in the code, so many old tests signed nobody in. The app always has a login, and the
                # server refuses a call without one. A test about "no login" uses real_identity() or another step.
                who = as_homeowner("Hamid Raza")
            with accounts.acting(who) if who else contextlib.nullcontext():
                return real(name, args, *more, **named)
        return run
    agent.run_step, agent.check_step = at_the_door(agent.run_step), at_the_door(agent.check_step)
    real_lock = agent.agreement_lock

    def agreement_lock(args, user_text, earlier):
        who = legacy_identity((args or {}).get("homeowner_name"))   # an old test names the person in the call's inputs
        if who is None:
            return real_lock(args, user_text, earlier)
        with accounts.acting(who):
            return real_lock(args, user_text, earlier)
    agent.agreement_lock = agreement_lock
    real_open = tools.open_agreement

    def open_agreement(*args):
        if len(args) == 2:
            who = legacy_identity(args[0])
            with accounts.acting(who) if who else accounts.acting(accounts.current()):
                return real_open(args[1])
        return real_open(*args)
    tools.open_agreement = open_agreement

    def architect_function(real):
        def run(*args, **kwargs):
            name = kwargs.get("architect") or (args[0] if args and isinstance(args[0], str) else "")
            if not name:   # no name given: the call runs as whoever is logged in (the real login form)
                return real(*args, **kwargs)
            with accounts.acting(legacy_architect(name)):
                return real(*args, **kwargs)
        run.__name__ = real.__name__
        run.__wrapped__ = real
        return run

    for function in LEGACY_ARCHITECT_FUNCTIONS:
        setattr(architect, function, architect_function(getattr(architect, function)))
    real_ask = agent.ask_gemini

    def ask_gemini(client, history, config=agent.CONFIG):
        response = real_ask(client, history, config)
        for candidate in getattr(response, "candidates", None) or []:
            for part in getattr(getattr(candidate, "content", None), "parts", None) or []:
                call = getattr(part, "function_call", None)
                if call is not None and call.args is not None and not LEGACY["off"]:
                    sent = dict(call.args)
                    if (call.name == "hiring" and sent.get("action") == "send_request" and not sent.get("project_city")) \
                            or (call.name == "hiring_send_request" and not sent.get("project_city")):
                        call.args = dict(sent, project_city=LEGACY_CITY)
                        GIVEN_CITY.append(call)
                    if call.name in ("hiring", "hiring_send_request"):
                        LEGACY["city"] = any(call is given for given in GIVEN_CITY)
                name = (dict(call.args or {}) if call is not None else {}).get("homeowner_name")
                if name and not LEGACY["off"]:
                    who = legacy_identity(name)
                    if follow:
                        LEGACY["who"] = who
                    accounts.set_current(who)
        return response
    agent.ask_gemini = ask_gemini
    real_facts = agent.project_facts.check

    def facts(step, args, user_text, earlier):
        """TESTS ONLY (24 December 2026): the city this shim gave a call counts as said; one the test itself sends does not."""
        args, asks = real_facts(step, args, user_text, earlier)
        given = LEGACY["city"] and not LEGACY["off"] and (args or {}).get("project_city") == LEGACY_CITY
        return args, [a for a in asks if not (given and a == "city")]
    agent.project_facts.check = facts
    real_turn = agent.chat_turn

    def chat_turn(*args, **kwargs):
        if not follow and not LEGACY["off"]:
            accounts.set_current(None)   # a name is given per call, as before the logins
        return real_turn(*args, **kwargs)
    agent.chat_turn = chat_turn


def log_in(session, role: str, name: str = "", admin_password: str = "") -> None:
    """
    A check logs in through the real login form of a screen (an AppTest session). role: homeowner or architect (name: the
    demo person) or admin (admin_password). Test passwords only; see use_test_accounts.
    """
    import accounts
    if role == "admin":
        who, password = "admin", admin_password
    else:
        table = accounts.HOMEOWNERS if role == "homeowner" else accounts.ARCHITECTS
        key = "name" if role == "homeowner" else "architect"
        row = next(r for r in accounts._read(table) if r[key].lower() == name.lower())
        who = row["email"] if role == "homeowner" else row["login_name"]
        password = test_password(row["homeowner_id"] if role == "homeowner" else row["architect_id"])
    session.text_input(key=f"login_who_{role}").input(who)
    session.text_input(key=f"login_pw_{role}").input(password)
    session.button(key=f"FormSubmitter:login_form_{role}-Log in").click().run()


def slot(identity, must_change: bool = False, last_use: float | None = None) -> dict:
    """
    What the browser session keeps of this person's login, made by the app itself (access.start), for a check that opens a
    screen without typing the login form. The account must exist in the check's copy; the admin gets a made-up password hash
    when the check has none. last_use: when the login was last used (an old one is idle).
    """
    import access
    import accounts
    if identity.role == "admin" and not accounts.admin_ready():
        os.environ["ADMIN_PASSWORD_HASH"] = _test_hash("admin")
    state = {}
    access.start(state, identity.role, identity, must_change)
    made = state[access.SLOTS][identity.role]
    return made if last_use is None else dict(made, last_use=last_use)


def slots(*people, **more) -> dict:
    """The logins of a browser session (st.session_state["logins"]) for these people, one for each screen."""
    return {who.role: slot(who, **more) for who in people}


def as_homeowner(name: str):
    """The Identity of a demo homeowner by name (a check's way to say who is logged in)."""
    import accounts
    with open(HERE / "demo_data" / "homeowners.csv", newline="", encoding="utf-8-sig") as f:
        row = next(r for r in csv.DictReader(f) if r["name"].lower() == name.lower())
    return accounts.Identity("homeowner", row["homeowner_id"], row["name"])


def as_architect(name: str):
    """The Identity of an architect by name."""
    import accounts
    with open(HERE / "demo_data" / "architects.csv", newline="", encoding="utf-8-sig") as f:
        row = next(r for r in csv.DictReader(f) if r["architect"].lower() == name.lower())
    return accounts.Identity("architect", row["architect_id"], row["architect"])


def isolate(name: str) -> Path:
    """
    Point this program at temporary copies of every folder it may write, and use a test secret.
    Call it before tools, learning, error_path or agent are imported. Returns the temporary folder.
    """
    work = temp_folder(f"build_smart_{name}_")
    shutil.copytree(HERE / "demo_data", work / "data", ignore=COPY_IGNORE)
    if REAL_LEARNING.is_dir():   # what the run adds stays in the copy
        shutil.copytree(REAL_LEARNING, work / "learning", ignore=COPY_IGNORE)
    else:
        (work / "learning").mkdir()
    copy_pdfs(work / "files")   # L5: the demo PDFs are made in the copy when a fresh clone has none
    (work / "outbox").mkdir()
    (work / "portfolios").mkdir()
    (work / "logs").mkdir()   # phase 8a guards: the guard log of a check is a copy too
    os.environ.update({
        "BUILD_SMART_LOGS": str(work / "logs"),
        "BUILD_SMART_DATA": str(work / "data"),
        "BUILD_SMART_LEARNING": str(work / "learning"),
        "BUILD_SMART_FILES": str(work / "files"),
        "BUILD_SMART_PORTFOLIOS": str(work / "portfolios"),   # empty: a check never depends on the large PDFs of this computer
        "BUILD_SMART_OUTBOX": str(work / "outbox"),
        "BUILD_SMART_EMAIL": "outbox",                   # never a real email from a check
        "APPROVAL_SECRET": secrets.token_hex(16),        # never the app's secret, never .approval_secret
        "BUILD_SMART_ORIGIN": "check",                   # phase 13d: a lesson made by a check says so (origin = check)
    })
    os.environ["SLACK_BOT_TOKEN"] = os.environ["SLACK_APP_TOKEN"] = ""   # empty, not missing: .env never starts the real bot in a check
    os.environ.pop("ADMIN_PASSWORD_HASH", None)
    os.environ.pop("ADMIN_USERNAME", None)
    use_test_accounts(work / "data")   # phase 9b: made-up test passwords for the demo accounts, in the copy only
    server_in_this_process()
    return work


def server_in_this_process() -> None:
    """The MCP server's object instead of a second process (26 December 2026): what a check replaces in memory (the pretend
    Gemini, a broken file) reaches the tools as before. test_mcp.py uses the real process."""
    import mcp_link
    mcp_link.use_server(lambda: __import__("mcp_server").build())


def cards_on(at, raw: bool = False) -> list[dict]:
    """
    UI part 1: every decision card on the screen, as a person reads it: its title, its rows (label, value), any sentence, the
    note and its button words. Markdown backslashes and direction marks are taken out; raw=True keeps the screen's own text.
    """
    def walk(node):
        yield node
        for child in getattr(node, "children", {}).values():
            yield from walk(child)

    def seen(value):
        text = str(value or "")
        if raw:
            return text
        return re.sub("[\u2066-\u2069\u200f]", "", text).replace("\\", "").replace("\u00a0", " ")

    cards = []
    for box in (n for n in walk(at._tree) if "decision_card" in str(getattr(n, "key", "") or "")):
        marks = [seen(n.value) for n in walk(box) if type(n).__name__ == "Markdown"]
        title = re.sub(r"^#### (.*)$", r"\1", marks[0]) if marks else ""
        rows, words = [], []
        for i, mark in enumerate(marks[1:], 1):
            if mark.startswith(":gray["):
                rows.append((mark[6:-1], marks[i + 1][2:-2]))
            elif not mark.startswith("**"):
                words.append(mark)
        cards.append({"title": title, "rows": rows, "text": " ".join(words),
                      "note": [seen(n.value) for n in walk(box) if type(n).__name__ == "Caption"],
                      "buttons": [seen(n.label) for n in walk(box) if type(n).__name__ == "Button"]})
    return cards


def card_on(at, raw: bool = False) -> dict:
    """The one decision card on the screen, or {} when there is none or more than one."""
    cards = cards_on(at, raw)
    return cards[0] if len(cards) == 1 else {}


def keep_call_log(target) -> None:
    """Phase 9c: a copy of this run's own (temporary) call log next to its results, so requests and dropped connections
    can be counted. It never reads or writes the real logs/ folder."""
    import guard_rails
    folder = guard_rails.logs_dir()
    source = folder / guard_rails.CALL_LOG_NAME
    if folder.resolve() != (HERE / "logs").resolve() and source.is_file():
        shutil.copyfile(source, target)


def _lesson_key(row: dict) -> tuple:
    return row.get("source", ""), row.get("message", ""), row.get("problem", "")


def _lessons_in(folder: Path) -> list[dict]:
    path = Path(folder) / "lessons.csv"
    if not path.exists():
        return []
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def save_lessons(from_folder, to_folder=None) -> list[dict]:
    """
    --save-lessons: copy the lessons of a check's temporary learning folder into the real lessons.csv.
    A lesson already there (the same source, message and problem) is skipped; errors are never copied.
    Prints each lesson it adds and returns them.
    """
    import learning
    to_folder = Path(to_folder or REAL_LEARNING)
    kept_folder = learning.LEARNING_DIR
    added = []
    try:
        learning.LEARNING_DIR = to_folder
        known = {_lesson_key(r) for r in learning.read("lessons.csv")}
        for row in _lessons_in(from_folder):
            if _lesson_key(row) in known:
                continue
            kept_origin = os.environ.get("BUILD_SMART_ORIGIN")
            os.environ["BUILD_SMART_ORIGIN"] = "check"   # phase 13d: a lesson from a live check says so
            try:
                learning.add_lesson(row.get("source", ""), row.get("message", ""), row.get("reply", ""),
                                    row.get("problem", ""), row.get("details", ""), row.get("status") or "new")
            finally:
                if kept_origin is None:
                    os.environ.pop("BUILD_SMART_ORIGIN", None)
                else:
                    os.environ["BUILD_SMART_ORIGIN"] = kept_origin
            known.add(_lesson_key(row))
            added.append(row)
            print(f"Lesson saved to learning/lessons.csv: [{row.get('source', '')}] {row.get('problem', '')[:120]}")
    finally:
        learning.LEARNING_DIR = kept_folder
    print(f"{len(added)} new lesson{'' if len(added) == 1 else 's'} saved. See them: uv run improve.py")
    return added


@contextlib.contextmanager
def temp_learning():
    """improve.py --replay: an empty learning folder that is thrown away after."""
    import learning
    real = learning.LEARNING_DIR
    learning.LEARNING_DIR = temp_folder("build_smart_replay_") / "learning"
    try:
        yield learning.LEARNING_DIR
    finally:
        learning.LEARNING_DIR = real


def snapshot(root=HERE) -> dict:
    """Every file in the watched folders: its path (like data/consultations.csv) and a fingerprint."""
    found = {}
    for folder in WATCHED:
        base = Path(root) / folder
        if not base.is_dir():
            continue
        for path in base.rglob("*"):
            if path.is_file() and path.name not in SKIP_NAMES:
                try:
                    found[path.relative_to(root).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
                except OSError as problem:   # a file another program holds: still noticed
                    found[path.relative_to(root).as_posix()] = f"could not be read ({problem.strerror})"
    return found


def changes(before: dict, after: dict) -> list[str]:
    """'data/x.csv (changed)', '(added)' or '(removed)', sorted."""
    lines = []
    for name in sorted(set(before) | set(after)):
        if name not in before:
            lines.append(f"{name} (added)")
        elif name not in after:
            lines.append(f"{name} (removed)")
        elif before[name] != after[name]:
            lines.append(f"{name} (changed)")
    return lines


def pretend_writes() -> None:
    """
    BUILD_SMART_EXIT_TEST=isolation, set only by test_rules.py (no Gemini, no key): one error, one lesson,
    one booking (with its activity row), one site visit email and one agreement PDF, through the normal
    code and wherever this script's folders point. Then the script stops.
    """
    os.environ["BUILD_SMART_TODAY"] = "2026-11-25"   # the demo story's own date
    import architect
    import email_approval
    import error_path
    import learning
    import tools
    error_path.record("crash", "isolation test: a pretend error")
    learning.add_lesson("test", "isolation test", "", "a pretend lesson")
    tools.ensure_slot_calendar()
    slot = tools.find_architects_free_times(architect="Ahmed Mehmood", limit=0)["free_slots"][0]
    import accounts
    new_person = accounts.signup("Isolation Test", "isolation.test@demo.invalid", test_password("signup"), "Peshawar")
    with accounts.acting(new_person["identity"]):
        booked = tools.consultation_book(architect="Ahmed Mehmood", date_text=slot["date"], time=slot["time"])
    with accounts.acting(as_homeowner("Hamid Raza")):
        visit = tools.site_visit_request(architect="Mujtaba Saeed", date_text="2026-12-03", time="10:00 AM",
                                         duration_hours=2, purpose="Isolation test visit")
    email_approval.send_request_email(visit.get("visit_id", ""))
    with accounts.acting(as_architect("Misbahud Din")):
        architect.answer_hire_request("Misbahud Din", "H003", "accept")
        sent = architect.send_agreement("Misbahud Din", "H003", "Isolation test", 650000, 4)
    print(f"isolation: wrote booking {booked.get('consultation_id')}, visit {visit.get('visit_id')}, agreement "
          f"{sent.get('agreement_id')}, an error and a lesson, into {tools.DATA_DIR.parent}")
    raise SystemExit(0 if booked.get("ok") and visit.get("ok") and sent.get("ok") else 1)
