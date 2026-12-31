# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
The language a homeowner chose with the switch of the page (27 December 2026), kept for the account: a refresh asks for the login
again, and after it the page is in the same language. No Streamlit here; the switch and the words are in page_words.py.

    of(me)             "english", "roman_urdu" or "urdu_script"; None is Auto: the reply follows the language of the message
    keep(me, choice)   the new choice (None: Auto again)
    clear()            a demo reset forgets every choice

The file (data/.languages.json) holds account IDs and one of three words. A file that is missing, broken or held by another
program only means Auto, never an error for the person.
"""
import json
from pathlib import Path

import safe_files
import tools

LANGUAGES = ("english", "roman_urdu", "urdu_script")
FILE = ".languages.json"


def path() -> Path:
    return Path(tools.DATA_DIR) / FILE


def _read() -> dict:
    try:
        data = json.loads(path().read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return {}
    return {who: choice for who, choice in data.items() if choice in LANGUAGES} if isinstance(data, dict) else {}


def of(me) -> str | None:
    try:
        return _read().get(me.id)
    except OSError:
        return None


def keep(me, choice: str | None) -> bool:
    """False when it could not be written: the page goes on in the language, only the next login starts with the old choice."""
    try:
        with tools.data_lock():
            data = _read()   # held by another program: OSError, so nothing is written over what is in it
            if data.get(me.id) == choice:
                return True
            data.pop(me.id, None)
            if choice in LANGUAGES:
                data[me.id] = choice
            safe_files.write_text(path(), json.dumps(data, indent=1, sort_keys=True))
        return True
    except OSError:
        return False


def clear() -> None:
    try:
        path().unlink(missing_ok=True)
    except OSError:
        pass   # held by another program: an old choice stays, nothing else
