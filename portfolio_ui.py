# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
The portfolio card and the screens around it (25 December 2026). The same card for the homeowner (under a portfolio answer), the
architect ("My portfolio") and the admin (People, Portfolios): "Full portfolio" is the architect's own PDF, "Quick summary" is
the one page Build Smart makes. Each has Open and Download, and each its own words and its own file name.

This file only draws. The files and every rule are in portfolio_store.py, the check of an upload in portfolio_check.py. A file is
read or made only when a button is pressed: the buttons get a function, never the bytes.
"""
import functools
import hashlib
from datetime import date

import pandas as pd
import streamlit as st

import cards
import markup
import notices
import pdf_window
import portfolio_check
import portfolio_fetch
import portfolio_pdf
import portfolio_store
from markup import screen_text as plain

# Fixed text of our own. Its colours are those of every card (card_look.py).
STYLE = """<style>
[class*="st-key-pfcard_rtl_"] { direction: rtl; }
[class*="st-key-pfcard_rtl_"] p { direction: rtl; unicode-bidi: isolate; text-align: right; }
</style>"""

TEXT = {
    "english": {"full": "{name}: full portfolio", "full_line": "{n} pages, the architect's own PDF",
                "full_line_1": "1 page, the architect's own PDF", "full_line_0": "The architect's own PDF",
                "open_full": "Open portfolio", "none": "Not uploaded yet",
                "summary": "Quick summary", "summary_of": "{name}: quick summary",
                "summary_line": "1 page, made by Build Smart from the project list",
                "open_summary": "Open summary", "download": "Download", "dialog": "Portfolio"},
    "roman_urdu": {"full": "{name}: poora portfolio", "full_line": "{n} pages, architect ka apna PDF",
                   "full_line_1": "1 page, architect ka apna PDF", "full_line_0": "Architect ka apna PDF",
                   "open_full": "Portfolio kholein", "none": "Abhi tak upload nahi hua",
                   "summary": "Mukhtasar summary", "summary_of": "{name}: mukhtasar summary",
                   "summary_line": "1 page, Build Smart ne projects ki list se banaya",
                   "open_summary": "Summary kholein", "download": "Download", "dialog": "Portfolio"},
    "urdu_script": {"full": "{name}: مکمل پورٹ فولیو", "full_line": "{n} صفحات، آرکیٹیکٹ کی اپنی PDF",
                    "full_line_1": "1 صفحہ، آرکیٹیکٹ کی اپنی PDF", "full_line_0": "آرکیٹیکٹ کی اپنی PDF",
                    "open_full": "پورٹ فولیو کھولیں", "none": "ابھی تک اپ لوڈ نہیں ہوا",
                    "summary": "مختصر خلاصہ", "summary_of": "{name}: مختصر خلاصہ",
                    "summary_line": "1 صفحہ، بلڈ سمارٹ نے پروجیکٹس کی فہرست سے بنایا",
                    "open_summary": "خلاصہ کھولیں", "download": "ڈاؤن لوڈ", "dialog": "پورٹ فولیو"},
}


# ---------- the card ----------
def _file_row(title: str, line: str, load, file_name: str, button: str, key: str, words: dict, shown, language: str, main: bool = False,
              window: str = "") -> None:
    """One file: what it is, Open and Download. window: the title in the large window, when it says more than the row."""
    load = pdf_window.own_file(load)
    with st.container(horizontal=True, vertical_alignment="center", gap="small"):
        st.markdown(f"**{shown(plain(title))}**  \n:small[:gray[{shown(line)}]]", width="stretch")
        pressed = st.button(button, type="primary" if main else "secondary", key=f"pf_open_{key}")
        st.download_button(words["download"], data=load, file_name=file_name, mime="application/pdf", icon=":material/download:",
                           on_click="ignore", key=f"pf_dl_{key}")
    if pressed:
        pdf_window.show(window or title, load, file_name, language, words["dialog"])


def card(own: dict | None, key: str, language: str = "english") -> None:
    """The two files of one architect. own: portfolio_store.status(). No PDF: said in its row. No projects: no summary row."""
    if not own:
        return
    words, rtl = TEXT.get(language, TEXT["english"]), language == "urdu_script"
    shown = markup.isolate_english if rtl else str
    who, name = own["architect_id"], own["architect"]
    with st.container(border=True, key=f"pfcard_{'rtl_' if rtl else ''}{key}", gap="small"):
        if own["full"]:
            line = words[{None: "full_line_0", 1: "full_line_1"}.get(own["pages"], "full_line")].format(n=own["pages"])
            _file_row(words["full"].format(name=name), line, functools.partial(portfolio_store.full_pdf, who),
                      portfolio_pdf.full_file_name(name), words["open_full"], f"full_{key}", words, shown, language, main=True)
        else:
            st.markdown(f"**{shown(plain(words['full'].format(name=name)))}**  \n:small[:gray[{shown(words['none'])}]]")
        if own["projects"]:
            _file_row(words["summary"], words["summary_line"], functools.partial(portfolio_store.summary_pdf, who),
                      portfolio_pdf.file_name(name), words["open_summary"], f"sum_{key}", words, shown, language,
                      window=words["summary_of"].format(name=name))


# ---------- the architect: My portfolio ----------
CHECKED, LIST, ROUND = "portfolio_checked", "portfolio_list", "portfolio_round"
TICK = "This is my own work, and no page shows a phone number, an email or an ID number."


def _tell(result: dict) -> None:
    """The result of a button, shown at the top of the tab in the next run."""
    st.session_state["portfolio_told"] = result
    st.rerun()


def _fresh_box() -> None:
    """Forget the checked copy, and an empty upload box."""
    st.session_state.pop(CHECKED, None)
    st.session_state[ROUND] = st.session_state.get(ROUND, 0) + 1


def _day(saved: str) -> str:
    """'25 Dec 2026' from '2026-12-25 14:05'."""
    day = date.fromisoformat(saved[:10])
    return f"{day.day} {day:%b %Y}"


def _pages(numbers: list) -> str:
    return ("page " if len(numbers) == 1 else "pages ") + ", ".join(map(str, numbers))


def my_portfolio(me) -> None:
    told = st.session_state.pop("portfolio_told", None)
    if told:
        (notices.success if told.get("ok") else notices.error)(plain(told.get("message") or told.get("error")))
    own = portfolio_store.status(me.id)
    if not own:
        notices.error("This login has no architect on Build Smart. Please tell the Build Smart team.")
        return
    since = f" In use since {_day(own['since'])}." if own["full"] else ""
    st.caption(f"Homeowners get these files when they ask for your work.{since}")
    card(own, "mine")
    if own["can_put_back"] and st.button("Put the previous PDF back", key="pf_put_back", icon=":material/undo:"):
        _tell(portfolio_store.put_back())
    st.subheader("Upload a new PDF")
    upload_box(me.id, portfolio_store.use_pdf, _tell)
    st.subheader("My projects")
    _projects(me)


def upload_box(who: str, use_pdf, tell) -> None:
    """Choose a PDF, see its checked copy, tick the box, use it. who: the person it belongs to (AR015, or AS001 for a sign-up).
    use_pdf(checked, ticked) saves it, tell(result) shows what came of it."""
    ss = st.session_state
    new = st.file_uploader(f"Up to {portfolio_check.MAX_PAGES} pages", type=["pdf"],
                           max_upload_size=portfolio_check.MAX_MB, key=f"pf_upload_{ss.get(ROUND, 0)}")
    if new is None:
        ss.pop(CHECKED, None)
        return
    data = new.getvalue()
    sha, held = hashlib.sha256(data).hexdigest(), ss.get(CHECKED)
    if not held or held["sha"] != sha or held["who"] != who:   # one check for each file, kept only in this session
        with st.spinner("Checking the PDF. A long one can take a minute."):
            held = {"sha": sha, "who": who, "found": portfolio_check.prepare(data)}
        ss[CHECKED] = held
    found = held["found"]
    if not found["ok"]:
        notices.error(portfolio_check.WHY[found["why"]])
        return
    with st.container(border=True, key="pfcard_new", gap="small"):
        count = found["pages"]
        st.markdown(f"**New PDF, {count} page{'' if count == 1 else 's'}.** This is what homeowners will see.")
        if found["covered"]:
            notices.info(f"Private details are hidden on {_pages(found['covered'])}. Homeowners reach you through Build Smart.")
        if found["picture_pages"]:
            notices.warning(f"The app cannot read the text on {_pages(found['picture_pages'])}, because it is a picture. Please look "
                            "yourself for phone numbers, emails and ID numbers.")
        st.pdf(found["pdf"], height=420, alt="The new PDF")
        sure = st.checkbox(TICK, key=f"pf_tick_{ss.get(ROUND, 0)}_{sha[:12]}")
        with st.container(horizontal=True):
            use = st.button("Use this PDF", type="primary", disabled=not sure, key="pf_use")
            cancel = st.button("Cancel", key="pf_cancel")
    if use:
        with st.spinner("Saving the PDF…"):   # so nobody presses twice
            result = use_pdf(found, sure)
        if result["ok"]:
            _fresh_box()
        tell(result)
    if cancel:
        _fresh_box()
        st.rerun()


def _projects(me) -> None:
    ss, limits = st.session_state, portfolio_store.LIMITS
    st.caption("The chat and the quick summary use this list. Change it when your new PDF shows other projects. "
               f"At most {portfolio_store.MAX_PROJECTS} projects, in English letters.")
    now = portfolio_store.project_rows(me.id)
    text, choice = st.column_config.TextColumn, st.column_config.SelectboxColumn
    from architect_admin import WORK_TYPES
    edited = st.data_editor(
        pd.DataFrame(now, columns=list(portfolio_store.COLUMNS), dtype="object"), num_rows="dynamic", width="stretch", hide_index=True,
        key=f"pf_projects_{ss.get('portfolio_list_round', 0)}", alt="My projects",
        column_config={"Project": text(max_chars=limits["Project"], width=210), "Type": choice(options=list(WORK_TYPES), width=100),
                       "City": text(max_chars=limits["City"], width=90), "Year": text(max_chars=limits["Year"], width=80),
                       "Size": text(max_chars=limits["Size"], width=90), "Kind": choice(options=list(portfolio_store.KINDS), width=100)})
    rows = edited.to_dict("records") if hasattr(edited, "to_dict") else list(edited)
    if st.button("Save the list", key="pf_save_list", icon=":material/save:"):
        checked = portfolio_store.check_projects(rows)
        if checked["ok"]:
            ss[LIST] = checked["rows"]
        else:
            ss.pop(LIST, None)
            notices.error(plain(checked["error"]))
    if LIST not in ss:
        return
    checked = portfolio_store.check_projects(rows)
    if not checked["ok"] or checked["rows"] != ss[LIST]:   # the table was changed after the press: ask again
        ss.pop(LIST)
        return
    before, after = [r["Project"] for r in now], [r["project"] for r in checked["rows"]]
    facts = [("Projects", f"{len(after)} (now {len(before)})")]
    for label, names in (("New names", [n for n in after if n not in before]), ("Gone", [n for n in before if n not in after])):
        if names:
            facts.append((label, plain(", ".join(names))))
    _, yes, no = cards.decision_card("portfolio_list", "Save this project list?", facts, "Nothing is saved until you say yes.")
    if yes.button("Yes, save", key="pf_list_yes", icon=":material/check:", type="primary", width="stretch"):
        result = portfolio_store.save_projects(rows)
        ss.pop(LIST, None)
        if result["ok"]:
            ss["portfolio_list_round"] = ss.get("portfolio_list_round", 0) + 1   # the table starts again from the saved list
        _tell(result)
    if no.button("No, not now", key="pf_list_no", icon=":material/close:", width="stretch"):
        ss.pop(LIST, None)
        st.rerun()


# ---------- the admin: People, Portfolios ----------
def admin_list() -> None:
    """View only: the same card for every architect. Who has no PDF is named at the top and marked."""
    st.caption("View only. The architect uploads the PDF and keeps the project list.")
    brought = portfolio_fetch.state()   # only the online copy
    if brought["on"]:
        st.caption(plain(f"The original PDFs come from the private dataset {brought['dataset']}: {brought['here']} of {brought['all']} are here."))
        for name, why in brought["problems"].items():
            notices.error(plain(f"{name}: {why}. The app tries again when somebody opens it."))
    found = portfolio_store.statuses()
    missing = [own["architect"] for own in found if not own["full"]]
    if missing:
        notices.warning(f"No PDF yet ({len(missing)}): {plain(', '.join(missing))}.")
    for own in found:
        changed = max(own["pdf_changed"], own["projects_changed"])
        line = f"{own['projects']} project{'' if own['projects'] == 1 else 's'} · Last change: "
        line += _day(changed) if changed else "none since the demo started"
        st.markdown(f"**{plain(own['architect'])}** ({plain(own['architect_id'])}) · {line}"
                    + ("" if own["full"] else " :orange-badge[:material/warning: No PDF yet]"))
        card(own, f"admin_{own['architect_id']}")
