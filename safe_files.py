# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Review fix B1: the file lock and safe writes for every CSV file.

Two people (or the app and the MCP server, a second program) can write the same files at the same
moment. So:
  1. locked(folder): one lock per folder, across threads AND programs (a lock file in the folder,
     through the filelock library). A tool holds it for its whole read, check and write, so two
     bookings of one slot never both pass the check, and a new ID is made inside the same lock.
     The lock is reentrant: a tool that calls another locked step keeps the one lock.
  2. write_bytes / write_text / write_csv: the new content goes to a temporary file in the same
     folder, which then replaces the old file in one step. A reader never sees half a file, and a
     write that fails halfway leaves the old file whole.
A file open in Excel cannot be replaced; after a few short tries the PermissionError goes up as
before, so the person still gets the same "Permission denied" error and nothing is half saved.
Phase 5: that error is a FileInUse (still a PermissionError), so a caller can tell "the old file is
open in another program" apart from every other failure.
"""
import contextlib
import csv
import io
import os
import tempfile
import threading
import time
from pathlib import Path

from filelock import FileLock

LOCK_NAME = ".write.lock"   # in each locked folder (data/, learning/, outbox/); never committed
WAIT_SECONDS = 60           # a write waits at most this long for another one to finish
REPLACE_TRIES = 10          # a reader in another program can hold the file for a moment (Windows)

_guard = threading.Lock()
_locks = {}                  # folder -> (lock for this program's threads, lock file for other programs)
_held = threading.local()    # per thread: folder -> [depth, holds the lock file]


def _locks_of(folder: Path):
    key = os.path.normcase(os.path.abspath(folder))
    with _guard:
        if key not in _locks:
            _locks[key] = (threading.RLock(),
                           FileLock(os.path.join(key, LOCK_NAME), timeout=WAIT_SECONDS, thread_local=False))
        return key, _locks[key]


@contextlib.contextmanager
def locked(folder):
    """Hold the folder's lock: only one thread of one program at a time is inside."""
    key, (thread_lock, file_lock) = _locks_of(Path(folder))
    if not thread_lock.acquire(timeout=WAIT_SECONDS):
        raise TimeoutError(f"Another write to {Path(folder).name} did not finish in {WAIT_SECONDS} seconds.")
    state = _held.__dict__.setdefault("state", {})
    mine = state.setdefault(key, [0, False])
    try:
        if mine[0] == 0 and os.path.isdir(key):   # a folder not made yet has nothing to protect
            file_lock.acquire()
            mine[1] = True
        mine[0] += 1
        try:
            yield
        finally:
            mine[0] -= 1
            if mine[0] == 0 and mine[1]:
                file_lock.release()
    finally:
        if mine[0] == 0:   # also when the lock file could not be taken: this thread holds nothing
            state.pop(key, None)
        thread_lock.release()


def held(folder) -> bool:
    """Is this thread inside the folder's lock right now? (mcp_link: a call to the server from inside it would hang.)"""
    key, _ = _locks_of(Path(folder))
    return key in _held.__dict__.get("state", {})


class FileInUse(PermissionError):
    """Phase 5: the new file is ready, but the old one cannot be replaced (open in Excel or a PDF viewer)."""


def _replace(temporary: str, target: Path) -> None:
    for attempt in range(REPLACE_TRIES):
        try:
            os.replace(temporary, target)
            return
        except PermissionError as problem:
            if attempt == REPLACE_TRIES - 1:
                # for example the file is open in Excel: the same "Permission denied" as before
                raise FileInUse(problem.errno, problem.strerror, problem.filename) from problem
            time.sleep(0.05)


def write_bytes(path, data: bytes) -> None:
    """Write a whole file safely: a temporary file in the same folder, then one replace."""
    path = Path(path)
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(handle, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        _replace(temporary, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(temporary)
        raise


def put_back(old: dict) -> list[str]:
    """
    The files as they were before a change that could not be finished. old: {path: its bytes, or None when it was not there}. A file that
    did not change is not touched (often it is the one that another program holds), and one that cannot be put back does not stop the
    others. Returns the names of those: they stay as the change left them.
    """
    kept = []
    for path, content in old.items():
        path = Path(path)
        try:
            if content is None:
                path.unlink(missing_ok=True)
            elif not path.exists() or path.read_bytes() != content:
                write_bytes(path, content)
        except OSError:
            kept.append(path.name)
    return kept


def write_text(path, text: str) -> None:
    """The text as it is (no change to its line endings), in UTF-8."""
    write_bytes(path, text.encode("utf-8"))


def csv_text(rows, columns: list[str], header: bool = True, extrasaction: str = "raise") -> str:
    """The CSV text of these rows. Made in memory first: a row that fails changes no file."""
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=columns, extrasaction=extrasaction)
    if header:
        writer.writeheader()
    writer.writerows(rows)
    return buffer.getvalue()


def write_csv(path, rows, columns: list[str], extrasaction: str = "raise") -> None:
    write_text(path, csv_text(rows, columns, extrasaction=extrasaction))


def append_csv(path, row: dict, columns: list[str]) -> None:
    """The file with one more row, written safely (the old rows stay exactly as they were)."""
    path = Path(path)
    old = path.read_bytes().decode("utf-8") if path.exists() else ""
    if not old:
        old = csv_text([], columns)
    elif not old.endswith("\n"):
        old += "\r\n"
    write_text(path, old + csv_text([row], columns, header=False))
