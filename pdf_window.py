# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
A PDF in a large window over the page, with its Download: the architect's portfolio (portfolio_ui.py), an agreement and a site visit
report (the app's Preview PDF and Download PDF). This file only draws. The file is read when the
window opens, never before, and a file that is gone by then is said in plain words. A window runs without the login page, so it looks
at the login itself.
"""
import streamlit as st

import accounts
import markup
import notices
from markup import screen_text as plain

WORDS = {   # the button that opens it, and what the window says
    "english": {"view_agreement": "View agreement", "view_report": "View report", "dialog": "PDF", "agreement": "Agreement", "report": "Site visit report", "download": "Download",
                "problem": "This file cannot be opened now. Please try again."},
    "roman_urdu": {"view_agreement": "Agreement dekhein", "view_report": "Report dekhein", "dialog": "PDF", "agreement": "Agreement", "report": "Site visit report", "download": "Download",
                   "problem": "Yeh file abhi nahi khul sakti. Dobara koshish karein."},
    "urdu_script": {"view_agreement": "معاہدہ دیکھیں", "view_report": "رپورٹ دیکھیں", "dialog": "PDF", "agreement": "معاہدہ", "report": "سائٹ وزٹ رپورٹ", "download": "ڈاؤن لوڈ",
                    "problem": "یہ فائل ابھی نہیں کھل سکتی۔ دوبارہ کوشش کریں۔"},
}


# st.session_state: a window is open. A run of the whole page closes it, and what was typed in it is gone. So the parts that look for news
# by themselves wait until it is closed (drawing_ui.navigation); every run of the whole page takes the note away (app.py).
OPEN = "window_open"


def words(language: str) -> dict:
    return WORDS.get(language, WORDS["english"])


def own_file(load):
    """
    load, for a button or a window. Streamlit reads such a file when somebody presses, in a thread of its own, without the page and
    without access.gate. So it holds the logins of this screen and looks there first: after a logout, 30 minutes without use, another
    password or a block it gives nothing.
    """
    import access   # here, because access needs the sign-up pages, and they need the portfolio
    me, screen = accounts.current(), {access.SLOTS: access._slots(st.session_state)}

    def read() -> bytes:
        if me is None or not access.still_open(screen, me):
            raise OSError("this login has ended")
        return load()
    return read


def show(title: str, load, file_name: str, language: str = "english", dialog: str = "") -> None:
    """load: a function that gives the bytes. dialog: the name of the window ("Portfolio")."""
    said, me, load = words(language), accounts.current(), own_file(load)
    shown = markup.isolate_english if language == "urdu_script" else str

    def body():
        import access
        st.session_state[OPEN] = True
        if me is not None and not access.still_open(st.session_state, me):   # logged out or locked meanwhile
            st.rerun(scope="app")
        st.markdown(f"**{shown(plain(title))}**")
        try:
            data = load()
        except (OSError, ValueError, KeyError):   # for example taken back a moment ago
            notices.error(said["problem"])
            return
        st.pdf(data, height=600, alt=title)
        st.download_button(said["download"], data=load, file_name=file_name, mime="application/pdf", icon=":material/download:",
                           on_click="ignore", key="pdf_window_download")
    st.dialog(dialog or said["dialog"], width="large", icon=":material/picture_as_pdf:", on_dismiss="rerun")(body)()
