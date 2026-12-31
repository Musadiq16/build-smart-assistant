# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Phase 6: one style for messages across the app.

Every success, info, warning and error on the three screens goes through these four functions, so each kind
looks the same everywhere: the same box and the same icon. Before phase 6 the screens mixed icons (🔐, 🔑, 👀, ⏳,
📅, none at all) for the same kind of message.

    notices.success("Saved.")                    in the page
    notices.error("Not done.", where=box)        in a container (a column, a bordered box)
    notices.info(text, title="Waiting for your OK")

The text is Markdown, as in st.success: stored text must go through markup.screen_text first, as before.
"""
import streamlit as st

ICONS = {"success": ":material/check_circle:", "info": ":material/info:", "warning": ":material/warning:",
         "error": ":material/error:"}


def _show(kind: str, text: str, where=None, title: str | None = None):
    place = where if where is not None else st
    return getattr(place, kind)(text, icon=ICONS[kind], title=title)


def success(text: str, where=None, title: str | None = None):
    return _show("success", text, where, title)


def info(text: str, where=None, title: str | None = None):
    return _show("info", text, where, title)


def warning(text: str, where=None, title: str | None = None):
    return _show("warning", text, where, title)


def error(text: str, where=None, title: str | None = None):
    return _show("error", text, where, title)
