# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
The online copy: its portfolio PDFs (27 December 2026) and its access code (28 December). No Gemini, no Hugging Face, no API key: a pretend storage on this computer.

    uv run test_portfolio_fetch.py

Online the 15 PDFs are not in git. portfolio_fetch.py brings them from a private dataset: only the checked copies, the token to one host only,
one download when two people ask at once, and plain words when something is wrong.
"""
import csv
import hashlib
import json
import os
import re
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote

import console

console.utf8_output()
HERE = Path(__file__).parent
import check_setup  # noqa: E402

work = check_setup.isolate("portfolio_fetch")
os.environ["BUILD_SMART_TODAY"] = "2026-11-25"
os.environ["BUILD_SMART_EMBEDDINGS"] = "off"
from streamlit.testing.v1 import AppTest  # noqa: E402

import access  # noqa: E402
import accounts  # noqa: E402
import activity  # noqa: E402
import error_path  # noqa: E402
import learning  # noqa: E402
import limits  # noqa: E402
import mcp_link  # noqa: E402
import portfolio_fetch  # noqa: E402
import portfolio_store  # noqa: E402
import settings  # noqa: E402
import tools  # noqa: E402

accounts.ROUNDS = 4
learning.LEARNING_DIR = work / "learning"
passed = failed = 0
TOKEN, DATASET = "hf_" + "made" * 6, "somebody/build-smart-portfolios"   # made up
AREEBA, SALMAN = (check_setup.as_architect(name) for name in ("Areeba Ahmad", "Salman Ahmed"))
FOLDER = portfolio_store.originals_dir()


def yes(title, condition, info=None):
    global passed, failed
    good = bool(condition)
    passed += good
    failed += not good
    print(("PASS " if good else "FAIL ") + title)
    if not good and info is not None:
        print("     " + str(info)[:900])


class group:
    """A group of checks. A crash is one failed check; the other groups still run."""
    def __init__(self, name):
        self.name = name

    def __enter__(self):
        print(f"\n== {self.name}")
        fresh()

    def __exit__(self, kind, value, trace):
        global failed
        accounts.set_current(None)
        if kind and issubclass(kind, Exception):
            failed += 1
            print(f"FAIL the group '{self.name}' stopped: {kind.__name__}: {value}")
            import traceback
            traceback.print_tb(trace, limit=-3)
            return True


# ---------- the pretend storage: one server asks for the token, a second one holds the bytes ----------
NAMES = [a["portfolio_file"].split("/")[-1] for a in tools.read_rows("architects.csv")]
FILES = {name: b"%PDF-1.7 made up " + name.encode() + b"\n" + bytes([n]) * (400 + 300 * n) for n, name in enumerate(NAMES)}
hub = {}      # what the first server does now: "at" {path in the dataset: bytes}, "status", "wait", "cut"
asked = []    # (server, path, the token came along)


class Pretend(BaseHTTPRequestHandler):
    def log_message(self, *words):
        pass

    def answer(self, status, body=b"", **heads):
        self.send_response(status)
        for name, value in heads.items():
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path, token = unquote(self.path), self.headers.get("Authorization")
        asked.append((self.server.name, path, token == f"Bearer {TOKEN}"))
        if self.server.name == "store":
            body = hub["at"][path.split("?")[0][1:]]
            time.sleep(hub.get("wait", 0))
            if hub.get("cut"):
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body[:100])
                return
            return self.answer(200, body)
        if hub.get("status"):
            return self.answer(hub["status"], b"{}")
        if token != f"Bearer {TOKEN}":
            return self.answer(401, b"{}")
        if path.startswith(f"/api/datasets/{DATASET}/tree/main"):
            return self.answer(200, hub["list"] if "list" in hub else json.dumps(
                [{"type": "file", "path": p, "size": len(b), "lfs": {"oid": hashlib.sha256(b).hexdigest()}} for p, b in hub["at"].items()]
                + [{"type": "directory", "path": "a"}]).encode())
        start = f"/datasets/{DATASET}/resolve/main/"
        if path.startswith(start) and path[len(start):] in hub["at"]:
            from urllib.parse import quote
            return self.answer(302, Location=f"http://127.0.0.1:{store.server_port}/{quote(path[len(start):])}?signature=secret-part")
        self.answer(404, b"{}")


class Quiet(ThreadingHTTPServer):
    def handle_error(self, request, client_address):
        pass   # the app hangs up on a file that is too large: no trace on the screen


def server(name):
    one = Quiet(("127.0.0.1", 0), Pretend)
    one.name = name
    threading.Thread(target=one.serve_forever, daemon=True).start()
    return one


front, store = server("hub"), server("store")
portfolio_fetch.HOST = f"http://127.0.0.1:{front.server_port}"
portfolio_fetch.PAUSES = (0, 0.05, 0.05)


def fresh(**now) -> None:
    """No PDF here, all of them in the dataset under their names, both settings there."""
    tools.reset_demo_data(move_to_today=False)
    FOLDER.mkdir(parents=True, exist_ok=True)
    for old in FOLDER.glob("*.pdf"):
        old.unlink()
    with open(FOLDER / portfolio_store.MANIFEST, "w", encoding="utf-8", newline="") as f:
        out = csv.writer(f)
        out.writerow(["architect", "file", "pages", "bytes", "sha256"])
        out.writerows([a["architect"], name, 7, len(FILES[name]), hashlib.sha256(FILES[name]).hexdigest()] for a, name in zip(tools.read_rows("architects.csv"), NAMES))
    hub.clear()
    hub.update({"at": dict(FILES), **now})
    asked.clear()
    portfolio_fetch._failed.clear()
    portfolio_fetch._started = False
    portfolio_fetch.PATIENCE = (2, 2)
    os.environ.update(PORTFOLIO_DATASET=DATASET, PORTFOLIO_TOKEN=TOKEN)
    learning.path(error_path.FILE).unlink(missing_ok=True)


def errors() -> str:
    file = learning.path(error_path.FILE)
    return file.read_text(encoding="utf-8") if file.exists() else ""


OF = {a["architect_id"]: name for a, name in zip(tools.read_rows("architects.csv"), NAMES)}
MINE, HIS = OF[AREEBA.id], OF[SALMAN.id]

with group("1. A portfolio comes when somebody opens it"):
    own = portfolio_store.status(AREEBA.id)
    yes("the card shows it before it is here, with its pages", own["full"] and own["pages"] == 7 and not asked, own)
    data = portfolio_store.full_pdf(AREEBA.id)
    yes("the first press brings it, and it is the checked file", data == FILES[MINE] and (FOLDER / MINE).read_bytes() == data)
    yes("the token goes to the first host, and not on to the storage host", [(name, came) for name, _, came in asked] == [("hub", True), ("store", False)], asked)
    portfolio_store.full_pdf(AREEBA.id)
    yes("the second press reads the file that is here", len(asked) == 2, asked)
    yes("no half file is left beside it", [p.name for p in FOLDER.iterdir() if p.suffix != ".csv"] == [MINE], list(FOLDER.iterdir()))
    yes("the state says how many are here", portfolio_fetch.state() == {"on": True, "dataset": DATASET, "all": 15, "here": 1, "problems": {}}, portfolio_fetch.state())

with group("2. All of them in the background, once"):
    portfolio_fetch.start()
    portfolio_fetch.start()
    end = time.time() + 20
    while portfolio_fetch.state()["here"] < 15 and time.time() < end:
        time.sleep(0.05)
    brought = [path for name, path, _ in asked if name == "store"]
    yes("all 15 are here, each brought once", portfolio_fetch.state()["here"] == 15 and len(brought) == 15 == len(set(brought)), (portfolio_fetch.state(), len(brought)))
    sizes = [len(FILES[path.split("?")[0][1:]]) for path in brought]
    yes("the small ones came first", sizes == sorted(sizes), sizes)

with group("3. Another name, or a folder, in the dataset"):
    hub["at"] = {f"my pdfs/{n}.pdf": data for n, data in enumerate(FILES.values())}
    yes("a file is found by what is in it", portfolio_store.full_pdf(SALMAN.id) == FILES[HIS] and (FOLDER / HIS).is_file(), asked)

with group("4. Only the checked copies"):
    for name, wrong in {"another PDF under this name": b"%PDF-1.7 not covered" + b"x" * 500, "a much larger file": FILES[MINE] + b"y" * 5_000_000,
                        "the same length, other bytes": bytes(len(FILES[MINE])), "an empty file": b""}.items():
        fresh()
        hub["at"][MINE] = wrong
        yes(f"{name} is never kept", not portfolio_fetch.bring(MINE) and not (FOLDER / MINE).exists()
            and "not the checked copy" in portfolio_fetch.state()["problems"][MINE], portfolio_fetch.state())
    fresh()
    (FOLDER / MINE).write_bytes(b"%PDF my own file")
    yes("a file that is here is never touched", portfolio_fetch.bring(MINE) and (FOLDER / MINE).read_bytes() == b"%PDF my own file" and not asked)
    yes("a name that is not in the list is never asked for", not any(portfolio_fetch.bring(name) for name in ("other.pdf", "../demo_data/x.pdf", "")) and not asked, asked)

with group("5. What the admin reads when it does not come"):
    cases = {"a wrong token": ({"status": 401}, "the token is not accepted"), "a token without this dataset": ({"status": 403}, "the token is not accepted"),
             "no such dataset": ({"status": 404}, "there is no such dataset"), "a storage that is down": ({"status": 503}, "answered with 503"),
             "a file that is missing there": ({"at": {}}, "it is not in the dataset"), "a list that is no list": ({"at": {}, "list": b"<html>"}, "the list of the dataset cannot be read"),
             "an answer that breaks off": ({"cut": True}, "")}
    for name, (now, why) in cases.items():
        fresh(**now)
        got = portfolio_fetch.bring(MINE)
        said = portfolio_fetch.state()["problems"].get(MINE, "")
        yes(f"{name}: '{said}'", not got and said and why in said and not (FOLDER / MINE).exists(), said)
        yes("   it is one line in the errors, without the token and without an address", errors().count("portfolio_file") == 1 and TOKEN not in errors() and "signature" not in errors(), errors())
    fresh(wait=4)
    portfolio_fetch.PATIENCE = (0.3, 0.3)
    began = time.time()
    yes("a storage that does not answer is given up soon", not portfolio_fetch.bring(MINE) and time.time() - began < 3, time.time() - began)
    fresh()
    portfolio_fetch.HOST, real = "http://127.0.0.1:9", portfolio_fetch.HOST
    yes("no connection at all: plain words, no address", not portfolio_fetch.bring(MINE) and portfolio_fetch.state()["problems"][MINE].startswith("no answer from the storage ("), portfolio_fetch.state())
    portfolio_fetch.HOST = real

with group("6. After a failure"):
    hub["status"] = 503
    portfolio_fetch.bring(MINE)
    before = len(asked)
    yes("the card says that the PDF is not there, and the quick summary still works", not portfolio_store.status(AREEBA.id)["full"] and portfolio_store.summary_pdf(AREEBA.id).startswith(b"%PDF"))
    try:
        portfolio_store.full_pdf(AREEBA.id)
        got = "a PDF"
    except FileNotFoundError:
        got = "plain error"
    yes("within the minute nobody waits for it again", got == "plain error" and len(asked) == before, (got, len(asked) - before))
    hub.pop("status")
    portfolio_fetch.AGAIN_AFTER, real = 0, portfolio_fetch.AGAIN_AFTER
    yes("after it the next press brings it, and the problem is gone", portfolio_store.full_pdf(AREEBA.id) == FILES[MINE] and portfolio_fetch.state()["problems"] == {})
    portfolio_fetch.AGAIN_AFTER = real

with group("7. Many people at once"):
    hub["wait"] = 0.3
    got, start = [], threading.Barrier(8)

    def press():
        start.wait()
        got.append(portfolio_store.full_pdf(AREEBA.id) == FILES[MINE])
    crowd = [threading.Thread(target=press) for _ in range(8)]
    [t.start() for t in crowd]
    [t.join(20) for t in crowd]
    yes("eight presses at the same moment are one download, and all eight get it", got == [True] * 8 and sum(name == "store" for name, _, _ in asked) == 1, (got, asked))

with group("8. Without the settings nothing happens"):
    for name, values in {"both missing": {}, "only the dataset": {"PORTFOLIO_DATASET": DATASET}, "only the token": {"PORTFOLIO_TOKEN": TOKEN},
                         "a dataset that is no name": {"PORTFOLIO_DATASET": "https://example.com/x", "PORTFOLIO_TOKEN": TOKEN}}.items():
        [os.environ.pop(n, None) for n in ("PORTFOLIO_DATASET", "PORTFOLIO_TOKEN")]
        os.environ.update(values)
        portfolio_fetch.start()
        yes(f"{name}: off, and nothing is asked", not portfolio_fetch.on() and not portfolio_fetch.bring(MINE) and not asked and not portfolio_fetch._started)
    [os.environ.pop(n, None) for n in ("PORTFOLIO_DATASET", "PORTFOLIO_TOKEN")]
    yes("on your own computer a missing PDF is said as before", not portfolio_store.status(AREEBA.id)["full"], portfolio_store.status(AREEBA.id))

with group("9. The settings, and what our MCP server gets"):
    yes("both are settings of the online copy", {"PORTFOLIO_DATASET", "PORTFOLIO_TOKEN"} <= set(settings.SETTING_NAMES))
    env = mcp_link.server_env()
    yes("the server is told the dataset and never the token", env.get("PORTFOLIO_DATASET") == DATASET and "PORTFOLIO_TOKEN" not in env and TOKEN not in env.values())
    os.environ.pop("PORTFOLIO_TOKEN")
    yes("without the token the server is told nothing of it", "PORTFOLIO_DATASET" not in mcp_link.server_env())
    os.environ["PORTFOLIO_TOKEN"] = TOKEN
    kept = os.environ.pop("PORTFOLIO_TOKEN")
    yes("a server that knows only the dataset says that the portfolio is there", portfolio_store.status(AREEBA.id)["full"])
    os.environ["PORTFOLIO_TOKEN"] = kept

with group("10. An upload before the original was brought"):
    entry = {"architect": AREEBA.name, "previous": {"original": True}, "current": {"file": "0" * 32 + ".pdf", "pages": 1, "bytes": 5, "since": "2026-11-25 10:00"}}
    portfolio_store._write({AREEBA.id: entry})
    folder = portfolio_store.uploads_dir() / AREEBA.id
    folder.mkdir(parents=True, exist_ok=True)
    (folder / ("0" * 32 + ".pdf")).write_bytes(b"%PDF new")
    yes("the original can still be put back, also when it is not here yet", portfolio_store.status(AREEBA.id)["can_put_back"])
    with accounts.acting(AREEBA):
        done = portfolio_store.put_back()
    yes("and then the next press brings it", done["ok"] and portfolio_store.full_pdf(AREEBA.id) == FILES[MINE], done)

with group("11. The admin's page"):
    def panel() -> str:
        at = AppTest.from_file(str(HERE / "app.py"), default_timeout=300)
        at.session_state["logins"], at.session_state["mode"] = check_setup.slots(accounts.Identity("admin", "admin", "Admin")), "🛠️ Admin panel"
        at.run()
        here = next(t for t in at.tabs if t.label == "Portfolios")
        return ("ERROR " if at.exception else "") + "\n".join(str(e.value).replace("\\", "") for kind in ("caption", "error", "warning") for e in here.get(kind))
    portfolio_fetch._started = True   # the app does not start the background here
    portfolio_store.full_pdf(AREEBA.id)
    words = panel()
    yes("it says where the PDFs come from and how many are here", f"private dataset {DATASET}: 1 of 15 are here." in words and TOKEN not in words, words[:500])
    hub["at"].pop(HIS)
    portfolio_fetch.bring(HIS)
    words = panel()
    yes("and which one is missing, and why", "it is not in the dataset. The app tries again when somebody opens it." in words and "ERROR" not in words, words[:700])
    [os.environ.pop(n, None) for n in ("PORTFOLIO_DATASET", "PORTFOLIO_TOKEN")]
    yes("without the settings there is no such line", "private dataset" not in panel())

with group("12. The access code: only invited people see the online copy"):   # invite.py, 28 December 2026
    import invite
    CODE, invite.WAIT = "k7m4-x2qp-9trw", 0   # made up

    def door(link=None, **state):
        at = AppTest.from_file(str(HERE / "app.py"), default_timeout=300)
        if link is not None:
            at.query_params["code"] = link
        for name, value in state.items():
            at.session_state[name] = value
        return at.run()

    def closed(at) -> bool:
        """Only the question is on the page: no side panel, no login, no chat, no admin tabs."""
        return [t.key for t in at.text_input] == ["access_code_typed"] and len(at.button) == 1 and not at.sidebar.radio and not at.chat_input \
            and not at.tabs and not at.metric and not at.exception
    os.environ.pop("ACCESS_CODE", None)
    yes("without the setting nothing is asked, whatever the link says", all(at.sidebar.radio and not closed(at) for at in (door(), door("anything"))))
    os.environ["ACCESS_CODE"] = CODE
    inside = {"logins": check_setup.slots(accounts.Identity("admin", "admin", "Admin")), "mode": "🛠️ Admin panel"}
    yes("with it a visitor sees only the question, also one whose session is logged in", closed(door()) and closed(door(**inside)) and not door().error)
    wrong = door("k7m4-x2qp-9trx")
    yes("a wrong code in the link opens nothing and says so", closed(wrong) and "not right" in wrong.error[0].value)
    typed = door()
    for text in ("", "k7m4", CODE + "a", CODE[::-1]):
        typed.text_input(key="access_code_typed").input(text)
        typed.button[0].click().run()
        yes(f"“{text}” typed: nothing opens", closed(typed) and typed.error)
    typed.text_input(key="access_code_typed").input("K7M4 X2QP 9TRW")
    typed.button[0].click().run()
    yes("the right one opens the page, with its login; capitals and spaces do not matter", typed.sidebar.radio and not closed(typed) and not typed.exception
        and any("pw" in (t.key or "") for t in typed.text_input), [t.key for t in typed.text_input])
    linked = door(CODE)
    yes("so does the link with the code, and it stays in the address for a reload", linked.sidebar.radio and not closed(linked) and CODE in linked.query_params["code"], linked.query_params)
    # the project owner copied the link together with the next piece of a message, "?code=" (29 December 2026)
    for text in (CODE + "?code=", CODE + ".", f"({CODE}),", CODE + " and", CODE.upper() + "/", f"https://made-up.streamlit.app/?code={CODE}", f"{CODE}\n{CODE}"):
        yes(f"{text!r} holds the code: right", invite.right(text))
    for text in (CODE[:-1] + "?code=", CODE + "x?code=", "x" + CODE + ".", "code", "https://made-up.streamlit.app/?code=", "k7m4 x2qp?9trw 1", ". " * 200 + CODE):
        yes(f"{text[:40]!r} does not: wrong", not invite.right(text))
    behind = door(CODE + "?code=")
    yes("a link with something copied behind it opens the page", behind.sidebar.radio and not closed(behind) and not behind.exception)
    twice = door([CODE, ""])
    yes("so does a link that names the code twice", twice.sidebar.radio and not closed(twice))
    whole = door()
    whole.text_input(key="access_code_typed").input(f"https://made-up.streamlit.app/?code={CODE}")
    whole.button[0].click().run()
    yes("and the whole link in the box", whole.sidebar.radio and not closed(whole) and not whole.exception)
    os.environ["ACCESS_CODE"] = "another-code-23"
    linked.query_params.clear()
    yes("another code in the Secrets asks everybody again", closed(linked.run()))
    for short in ("abc123", "!!! ???", "a-b-c-d-e-f-g"):
        os.environ["ACCESS_CODE"] = short
        yes(f"“{short}” is too short: the door is closed for everybody, not open", closed(door(short)) and not invite.right(short))
    os.environ["ACCESS_CODE"] = CODE
    email = AppTest.from_file(str(HERE / "app.py"), default_timeout=300)
    email.query_params["approval"] = "made-up"
    email.run()
    yes("a link from an email to an architect has its own signature and is not behind this door", not closed(email) and not email.exception
        and not any(t.key == "access_code_typed" for t in email.text_input))
    made = {invite.new_code() for _ in range(200)}
    yes("a made code: 12 letters and digits that do not look alike, never twice", len(made) == 200 and all(len(invite._plain(c)) == 12 and not set("il1o0") & set(c) for c in made))
    yes("our MCP server does not get it", "ACCESS_CODE" in settings.SETTING_NAMES and "ACCESS_CODE" not in mcp_link.server_env())

with group("13. A look around without a password, behind that code"):   # demo_door.py, 29 December 2026
    import demo_door
    os.environ["ADMIN_PASSWORD_HASH"] = accounts.hash_password("x-made-up-admin")
    SCREENS = {"homeowner": "🏠 Homeowner chat", "architect": "📐 Architect side (demo)", "admin": "🛠️ Admin panel"}

    def buttons(at) -> list:
        return [b.key for b in at.button if str(b.key).startswith("demo_door_")]

    def look(role, **more):
        return door(CODE, mode=SCREENS[role], **more)
    for missing, setting in ((("DEMO_DOOR",), {"BUILD_SMART_DEPLOYED": "yes"}), (("BUILD_SMART_DEPLOYED",), {"DEMO_DOOR": "yes"})):
        [os.environ.pop(name, None) for name in missing]
        os.environ.update(setting)
        yes(f"without {missing[0]} no page has such a button", not any(buttons(look(role)) for role in SCREENS))
    os.environ.update(DEMO_DOOR="yes", BUILD_SMART_DEPLOYED="yes")
    outside = door()
    yes("a visitor without the code sees only the question, no button", closed(outside) and not buttons(outside) and not demo_door.on({}))
    os.environ.pop("ACCESS_CODE")
    yes("without an access code there is no such button either", not any(buttons(at) for at in (door(), door("anything"))) and not demo_door.go_in({}, "admin", "admin"))
    os.environ["ACCESS_CODE"] = CODE
    invited = {invite.INSIDE: invite._mark()}
    WAITS = [f"demo_door_{one}" for one, what in demo_door.people("architect") if what == demo_door.WAITS]
    for role, wanted in (("homeowner", ["demo_door_HO005", "demo_door_HO006", "demo_door_HO001", "demo_door_HO008"]), ("architect", ["demo_door_AR001", "demo_door_AR014", "demo_door_AR003", *WAITS]), ("admin", ["demo_door_admin"])):
        at = look(role)
        yes(f"{role}: the buttons stand on the login page, and the login itself is still there", buttons(at) == wanted and any("pw" in (t.key or "") for t in at.text_input) and not at.exception, buttons(at))
        name = demo_door.person(role, wanted[0].rsplit("_", 1)[1]).name
        before = len([r for r in activity.rows() if "look around" in r.get("reason", "")])
        at.button(key=wanted[0]).click().run()
        slot = at.session_state["logins"].get(role) or {}
        rows = [r for r in activity.rows() if "look around" in r.get("reason", "")]
        yes(f"{role}: one press opens {name}, only this screen, with a row in the activity log", slot.get("name") == name and list(at.session_state["logins"]) == [role] and not at.exception
            and not buttons(at) and len(rows) == before + 1 and (rows[-1]["action"], rows[-1]["role"], rows[-1]["name"]) == ("login", role, name), (slot, rows[-1:]))
        yes(f"{role}: it is the login of that account: another password ends it", slot["mark"] == accounts.mark_now(accounts.Identity(role, slot["id"], slot["name"])) and not slot["must_change"])
    yes("the first page says where the other two sides are, also on a phone, where the side panel is closed", any(
        "the admin panel are in the side panel. On a phone" in c.value for c in look("homeowner").caption))
    yes("that it is a demo is said once: on this card, and above the sign-up what happens to an account", [e.value for e in look("homeowner").info] == [access.DEMO_SIGNUP]
        and [e.value for e in look("architect").info] == [access.DEMO_SIGNUP] and not look("admin").info, [e.value for e in look("homeowner").info])
    nadia = look("homeowner").button(key="demo_door_HO006").click().run()
    import start_cards
    who = accounts.homeowner_identity(accounts.homeowner_by_id("HO006"))
    yes("Nadia Ali: an agreement waits for her answer, as her button says", nadia.session_state["logins"]["homeowner"]["name"] == who.name == "Nadia Ali" and not nadia.exception
        and start_cards.next_step(who, "english")["kind"] == "agreement", start_cards.next_step(who, "english"))
    fahad = look("architect").button(key="demo_door_AR003").click().run()   # 30 December 2026: the report of a visit can be tried from both sides, without moving the date
    zainab = look("homeowner").button(key="demo_door_HO008").click().run()
    yes("Ar. Fahad and Zainab Iqbal: the day of her visit has come, so its report can be written at once", any(b.key == "report_create_V007" and b.label == "Create site visit report" for b in fahad.button)
        and zainab.session_state["logins"]["homeowner"]["name"] == "Zainab Iqbal" and not fahad.exception and not zainab.exception, [b.key for b in fahad.button])
    yes("only the people of the list: no other account, and no account of another screen", not any(demo_door.go_in(dict(invited), role, one) for role, one in (
        ("homeowner", "HO002"), ("homeowner", "AR001"), ("architect", "HO005"), ("architect", "AR099"), ("admin", "HO005"), ("applicant", "AS001"), ("homeowner", ""))))
    hamid = accounts.Identity("homeowner", "HO005", "Hamid Raza")
    yes("the architect page also has the demo architects for whom something waits, three at most", 1 <= len(WAITS) <= demo_door.MORE and "demo_door_AR002" not in WAITS, WAITS)
    with accounts.acting(hamid):
        free = tools.nearest_free("Salman Ahmed")[0]
        booked = tools.consultation_book("Salman Ahmed", free["date"], free["time"])
    at = look("architect")
    yes("a request to another architect: that name is there at once, as the first of them", booked["ok"] and buttons(at)[:4] == ["demo_door_AR001", "demo_door_AR014", "demo_door_AR003", "demo_door_AR002"]
        and len(buttons(at)) == 3 + len(WAITS) + 1, (booked, buttons(at)))
    at.button(key="demo_door_AR002").click().run()
    yes("... and one press shows the request, ready to be answered", at.session_state["logins"]["architect"]["name"] == "Salman Ahmed" and not at.exception
        and any(booked["consultation_id"] in str(e.value) for e in (*at.markdown, *at.subheader, *at.caption)), [m.value for m in at.markdown][:12])
    import architect_admin
    import waiting
    made = architect_admin.add_architect({"name": "Sana Testwali", "city": "Peshawar", "title": "Architect", "specialty": "Residential", "work_types": ["Residential"], "years_experience": 5,
                                          "rate_pkr_per_sqft": 600, "available": "yes", "days": ["Mon", "Tue"], "start": "10:00 AM", "end": "6:00 PM", "pause": "1:00 PM"})
    items, waiting.items = waiting.items, lambda: [dict(waiting_for="Sana Testwali", architect="Sana Testwali", architect_id=made["architect_id"], since="2030-01-01 10:00")]
    yes("an account that is not of the demo data is never opened here, also when something waits", made["ok"] and accounts.architect_by_id(made["architect_id"])
        and [one for one, _ in demo_door.people("architect")] == ["AR001", "AR014", "AR003"] and not demo_door.go_in(dict(invited), "architect", made["architect_id"]), made)

    def unreadable():
        raise waiting.Unreadable("made up")
    waiting.items = unreadable
    yes("files that cannot be read: the three buttons are there all the same", [one for one, _ in demo_door.people("architect")] == ["AR001", "AR014", "AR003"])
    waiting.items = items
    with accounts._lock():
        accounts.block(hamid, "Made up for this check.")
    state = dict(invited)
    yes("a blocked account stays closed, and the page says so", not demo_door.go_in(state, "homeowner", "HO005") and not state.get("logins"))
    at = look("homeowner")
    at.button(key="demo_door_HO005").click().run()
    yes("... in words", any("closed at the moment" in e.value for e in at.error) and not (at.session_state["logins"] if "logins" in at.session_state else {}).get("homeowner"), [e.value for e in at.error])
    with accounts._lock():
        accounts.unblock("homeowner", "HO005")
    hashed = os.environ.pop("ADMIN_PASSWORD_HASH")
    yes("no admin login set up: no button to the admin panel", not buttons(look("admin")) and not demo_door.go_in(dict(invited), "admin", "admin"))
    os.environ["ADMIN_PASSWORD_HASH"] = hashed
    for language, words in (("roman_urdu", "Password ke baghair dekhein"), ("urdu_script", "پاس ورڈ کے بغیر دیکھیں")):
        at = look("homeowner").segmented_control(key="page_language_login").set_value(language).run()
        yes(f"{language}: the box is in the language of the page", any(words in m.value for m in at.markdown) and len(buttons(at)) == 4 and not at.exception, [m.value for m in at.markdown][:6])
    printed = subprocess.run([sys.executable, str(HERE / "invite.py"), "https://made-up.streamlit.app/some/page"], capture_output=True, text=True, encoding="utf-8").stdout
    lines = dict(re.findall(r'^    ([A-Z_]+) = "([^"]+)"$', printed, re.MULTILINE))
    yes("invite.py prints the lines for the Secrets, only names the app knows, and the link with the same code", list(lines) == ["ACCESS_CODE", "DEMO_DOOR", limits.MESSAGES_PER_HOUR,
        limits.ACCOUNT_CALLS_PER_DAY] and set(lines) <= set(settings.SETTING_NAMES) and lines["DEMO_DOOR"] == "yes" and f"    https://made-up.streamlit.app/?code={lines['ACCESS_CODE']}\n" in printed
        and limits.DEFAULTS[limits.ACCOUNT_CALLS_PER_DAY] < int(lines[limits.ACCOUNT_CALLS_PER_DAY]) < limits.DEFAULTS[limits.GEMINI_CALLS_PER_DAY], printed)
    yes("our MCP server does not get the setting", "DEMO_DOOR" in settings.SETTING_NAMES and "DEMO_DOOR" not in mcp_link.server_env())
    [os.environ.pop(name, None) for name in ("ACCESS_CODE", "DEMO_DOOR", "BUILD_SMART_DEPLOYED")]

print(f"\n{passed} passed, {failed} failed")
raise SystemExit(1 if failed else 0)
