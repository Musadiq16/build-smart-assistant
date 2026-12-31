# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
The 15 original portfolio PDFs for the online copy (27 December 2026). They belong to the architects, so they are not in git. Online they
come from a private dataset on Hugging Face, with a token that can only read this one dataset.

  on()          both settings are there: PORTFOLIO_DATASET (owner/name) and PORTFOLIO_TOKEN. On your own computer neither is set, the
                files lie in portfolios/, and nothing here runs
  offers(name)  this file is one of the 15 of the manifest and can be brought: a card may already show its button
  bring(name)   True when the file lies in portfolios/ afterwards
  start()       once for the whole app: all of them in the background, the small ones first, so hardly anybody waits
  state()       for the admin: how many are here, and why one is missing

A file is kept only when its size and its sha256 are those in portfolio_manifest.csv, which is in git: whatever lies in the dataset, only
the checked copies are ever shown. The token is never printed, logged or shown, and it goes to huggingface.co only (requests drops it
when the answer sends us on to the storage host). Only missing files are written; an original that is there is never touched.
"""
import hashlib
import os
import re
import threading
import time
from urllib.parse import quote

import requests   # comes with Streamlit and google-genai

import error_path
import tools

HOST = "https://huggingface.co"
DATASET_RE = re.compile(r"[A-Za-z0-9][\w.-]{0,95}/[A-Za-z0-9][\w.-]{0,95}")
PATIENCE = (5, 30)     # seconds: for the connection, and for each part of the answer
AGAIN_AFTER = 60       # seconds: a file that did not come is not asked for again before that
PAUSES = (0, 5, 20)    # seconds before each try of the background
_guard, _locks = threading.Lock(), {}
_failed = {}           # name: (when, why)
_started = False


class NotBrought(Exception):
    """Why a file did not come, in words for the admin. It never holds the token or an address with a signature."""


def _settings() -> tuple[str, str]:
    return tuple(os.environ.get(name, "").strip() for name in ("PORTFOLIO_DATASET", "PORTFOLIO_TOKEN"))


def on() -> bool:
    dataset, token = _settings()
    return bool(token and DATASET_RE.fullmatch(dataset))


def _known(name: str) -> dict:
    import portfolio_store   # here, because portfolio_store needs this file
    known = portfolio_store._manifest().get(name) or {}
    return known if str(known.get("bytes", "")).isdigit() and re.fullmatch(r"[0-9a-f]{64}", known.get("sha256", "")) else {}


def _place(name: str):
    import portfolio_store
    return portfolio_store.originals_dir() / name


def _waits(name: str) -> bool:
    when, _ = _failed.get(name, (None, ""))
    return when is not None and time.monotonic() - when < AGAIN_AFTER


def offers(name: str) -> bool:
    """Our MCP server says what a card holds too. It is given the dataset and never the token: the app brings the file."""
    dataset, _ = _settings()
    return bool(DATASET_RE.fullmatch(dataset)) and not _waits(name) and bool(_known(name))


def _ask(address: str) -> requests.Response:
    try:
        answer = requests.get(address, headers={"Authorization": f"Bearer {_settings()[1]}"}, stream=True, timeout=PATIENCE)
    except requests.RequestException as problem:
        raise NotBrought(f"no answer from the storage ({type(problem).__name__})") from None   # its text can hold the whole address
    if answer.status_code in (401, 403):
        raise NotBrought("the token is not accepted, or it cannot read this dataset")
    if answer.status_code not in (200, 404):
        raise NotBrought(f"the storage answered with {answer.status_code}")
    return answer


def _by_content(known: dict) -> str:
    """The path of the file with this content: it has another name in the dataset, or lies in a folder there. "" when it is not there."""
    answer = _ask(f"{HOST}/api/datasets/{_settings()[0]}/tree/main?recursive=true")
    if answer.status_code == 404:
        raise NotBrought("there is no such dataset for this token")
    try:
        return next((f["path"] for f in answer.json() if (f.get("lfs") or {}).get("oid") == known["sha256"]), "")
    except (ValueError, TypeError, KeyError, AttributeError):
        raise NotBrought("the list of the dataset cannot be read") from None


def _get(name: str, known: dict) -> bytes:
    dataset = _settings()[0]
    answer = _ask(f"{HOST}/datasets/{dataset}/resolve/main/{quote(name)}")
    if answer.status_code == 404:
        path = _by_content(known)
        answer = _ask(f"{HOST}/datasets/{dataset}/resolve/main/{quote(path)}") if path else answer
    if answer.status_code == 404:
        raise NotBrought("it is not in the dataset")
    size, parts = int(known["bytes"]), []
    try:
        for part in answer.iter_content(1 << 20):
            parts.append(part)
            if sum(map(len, parts)) > size:
                break   # never more than the file we know
    except requests.RequestException as problem:
        raise NotBrought(f"the answer broke off ({type(problem).__name__})") from None
    finally:
        answer.close()
    data = b"".join(parts)
    if len(data) != size or hashlib.sha256(data).hexdigest() != known["sha256"]:
        raise NotBrought("the file in the dataset is not the checked copy (portfolio_manifest.csv)")
    return data


def bring(name: str, again: bool = False) -> bool:
    """again: also when it failed a moment ago (the background, after its pause)."""
    if _place(name).is_file():
        return True
    known = _known(name) if on() else {}
    if not known:
        return False
    with _guard:
        lock = _locks.setdefault(name, threading.Lock())
    with lock:   # two people who open the same portfolio at once: one download
        if _place(name).is_file():
            return True
        if _waits(name) and not again:
            return False
        first = name not in _failed
        try:
            tools.safe_files.write_bytes(_place(name), _get(name, known))
        except (NotBrought, OSError) as problem:
            why = str(problem) if isinstance(problem, NotBrought) else f"it cannot be saved here ({type(problem).__name__})"
            _failed[name] = (time.monotonic(), why)
            if first:   # once for each file, not for every try
                error_path.record("portfolio_file", f"{name}: {why}.")
            return False
        _failed.pop(name, None)
        return True


def _names() -> list[str]:
    import portfolio_store
    names = [name for name in portfolio_store._manifest() if _known(name)]
    return sorted(names, key=lambda name: int(_known(name)["bytes"]))


def _bring_all() -> None:
    for name in _names():
        for pause in PAUSES:
            time.sleep(pause)
            if bring(name, again=True):
                break


def start() -> None:
    global _started
    with _guard:
        if _started or not on():
            return
        _started = True
    threading.Thread(target=_bring_all, name="portfolio PDFs", daemon=True).start()


def state() -> dict:
    names = _names() if on() else []
    return {"on": on(), "dataset": _settings()[0] if on() else "", "all": len(names), "here": sum(_place(name).is_file() for name in names),
            "problems": {name: _failed[name][1] for name in names if name in _failed and not _place(name).is_file()}}
