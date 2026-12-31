# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Phase 13c: the app's switches, kept in one small file (data/app_switches.json): new sign-ups paused, and since 31 December 2026
the assistant paused. With the second one the AI stops at once, on the page and in Slack, and everything without AI goes on.

The admin turns a switch on the screen; the code that does the work reads it (accounts.signup, agent.run_turn), so a paused sign-up is
refused on the server whatever the screen shows. The file is not a record file: a demo reset never touches it (it only
copies the CSV files of demo_data), and a file that cannot be read counts as "not paused", so a broken file can never lock
anybody out. Every change is a row in the activity log with the admin's account id. No Streamlit and no Gemini here.
"""
import json
from datetime import datetime

import activity
import safe_files

FILE = "app_switches.json"


def _path():
    import tools   # here, not at the top: tools.py imports modules that import this one
    return tools.DATA_DIR / FILE


def read() -> dict:
    """The switches as saved; {} when there is no file or it cannot be read."""
    try:
        with open(_path(), encoding="utf-8-sig") as f:
            saved = json.load(f)
    except (OSError, ValueError):
        return {}
    return saved if isinstance(saved, dict) else {}


def signups_paused() -> bool:
    return read().get("signups_paused") is True


def set_signups_paused(paused: bool, admin_id: str, now: datetime | None = None) -> dict:
    """Turn the sign-up pause on or off. Saved safely in the data lock; one row in the activity log."""
    return _turn("signup_switch", dict(signups_paused=bool(paused), changed_by=admin_id, changed_at=_at(now)), admin_id,
                 "sign-ups paused" if paused else "sign-ups open")


def assistant_paused() -> bool:
    return read().get("assistant_paused") is True


def set_assistant_paused(paused: bool, admin_id: str, now: datetime | None = None) -> dict:
    """Stop the assistant, or let it answer again. The admin needs the own password for it (admin_today.assistant_switch_box)."""
    return _turn("assistant_switch", dict(assistant_paused=bool(paused), assistant_changed_at=_at(now)), admin_id,
                 "the assistant is paused" if paused else "the assistant answers again")


def _at(now: datetime | None) -> str:
    return (now or datetime.now()).strftime("%Y-%m-%d %H:%M:%S")


def _turn(action: str, change: dict, admin_id: str, reason: str) -> dict:
    import tools
    with tools.data_lock():
        state = dict(read(), **change)
        safe_files.write_text(_path(), json.dumps(state, indent=2))
    activity.record(action, kind="change", role="admin", name="Admin", account_id=admin_id, reason=reason)
    return state
