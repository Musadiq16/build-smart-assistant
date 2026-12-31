# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Phase 5: output that never crashes when it goes through a pipe on Windows.

A script's output that goes to a pipe or a file (check_all.py, an IDE, `| tail`) is written with the
Windows code page (cp1252), which has no emoji and no Urdu letters, so print("👍") stopped the script
with UnicodeEncodeError. utf8_output() switches stdout and stderr to UTF-8. Every script that prints
calls it first (test_rules.py checks the list below).
"""
import sys

# Every script that is run with `uv run` and prints. architect_page.py is left out: it is a Streamlit
# page, and Streamlit shows its output in the browser.
RUNNABLE = ("agent.py", "app_check.py", "attack_check.py", "chat_check.py", "check_all.py", "check_portfolios.py",
            "gemini_check.py", "improve.py", "invite.py", "live_restart_check.py", "make_admin_hash.py", "make_demo_logins.py", "mcp_server.py", "rag.py", "rag_eval.py", "random_presses.py", "report.py", "report_pdf.py", "reset_demo.py",
            "restart_check.py", "screen_test.py", "secrets_check.py", "test_rules.py", "test_tools.py")


def utf8_output() -> None:
    """stdout and stderr in UTF-8, so emoji and Urdu print through a pipe too."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):   # not a normal text stream (a test captures it): leave it
            pass
