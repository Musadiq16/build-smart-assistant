# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
The screens of the drawings (27 December 2026). Streamlit only; the rules are in drawings.py, the assistant's sentences in
drawing_words.py. No Gemini here.

  homeowner   Chat and Drawings on top of the page, with a red number for drawings that were not opened yet (navigation); the Drawings page
              with the four stages, every version and what waits (page); one drawing with Approve and Ask for changes (card), the same under
              an answer in the chat
  architect   the tab Drawings: what the homeowner asked for, every version, and the form for the next one (architect_tab)

A person sees page 1 as a picture, because a large sheet in a PDF viewer shows only a corner of it; Open large has the viewer. Every
decision goes through the same step as a typed one (mcp_link.run_step), with a card that asks once, and with its once-only key.
"""
import functools

import streamlit as st

import accounts
import cards
import drawing_words
import drawings
import friendly_time
import markup
import mcp_link
import notices
import once_only
import pdf_window
import portfolio_check
import tools
import updates_ui
from markup import screen_text as plain

POLL_SECONDS = 5

# Fixed text of our own. The red number is a solid circle, as in a chat app; the same blue as the other cards.
STYLE = """<style>
.st-key-home_page [class*="stMarkdownBadge"], [role="tab"] [class*="stMarkdownBadge"] { background: #D93025 !important;
  color: #fff !important; border-radius: 999px !important; min-width: 1.25rem; height: 1.25rem; padding: 0 .3rem !important;
  display: inline-flex !important; align-items: center; justify-content: center; font-weight: 700; }
[class*="st-key-dwcard_"] { background: #F5F9FE; border-color: #BAD5F8; }
[class*="st-key-dwrow_"] > :first-child { flex: 1 1 15rem !important; min-width: 15rem; }
[class*="st-key-dwrtl_"], [class*="st-key-dwrtl_"] p { direction: rtl; text-align: right; }
</style>"""

TEXT = {
    "english": {
        "chat": "Chat", "status": "Status", "drawings": "Drawings", "title": "Your drawings", "about": "Everything {a} sends you. The newest is always on top.",
        "none": "No drawings yet. When {a} sends the first one, a red number comes here.", "ask": "Ask {a} for the drawing",
        "stage": "Stage {s}: {stage}", "now": "Now", "done": "Approved", "new": "New", "new_version": "New version", "old_version": "Old version",
        "waiting": "Waiting for your answer", "changes": "You asked for {changes}", "approved": "Approved", "sent": "Sent {day}",
        "waiting_h": "Waiting for {h}", "changes_h": "{h} asked for {changes}",   # on the architect's tab
        "open": "Open", "download": "Download", "note": "Note from {a}", "answers": "Your changes and the answers of {a}",
        "approve": "Approve", "ask_changes": "Ask for changes", "large": "Open large", "download_pdf": "Download the PDF",
        "not_checked": "Your architect drew this. I do not check the drawing itself.", "old": "This is an old version. The new one is version {v}.",
        "what": "What should change? One change on each line, in your own words.", "next": "Show me the list", "back": "Go back",
        "yes_approve": "Yes, approve", "yes_changes": "Yes, send the list", "yes_ask": "Yes, send it",
        "title_approve": "Approve this drawing?", "title_changes": "Is this list right?", "title_ask": "Ask {a} for the drawing?",
        "words": "Your message to {a}", "usual_words": "When the drawing is ready, please send it to me.",
        "hint": "You can also ask in the chat, for example: Which drawing is the final one?", "gone": "This drawing cannot be opened now.",
        "project": "Project"},
    "roman_urdu": {
        "chat": "Chat", "status": "Status", "drawings": "Drawings", "title": "Aap ki drawings", "about": "Jo kuch {a} aap ko bhejte hain. Sab se nayi hamesha upar hai.",
        "none": "Abhi koi drawing nahi. Jab {a} pehli drawing bhejein ge, yahan laal number aaye ga.", "ask": "{a} se drawing maangein",
        "stage": "Stage {s}: {stage}", "now": "Abhi", "done": "Approved", "new": "Nayi", "new_version": "Naya version", "old_version": "Purana version",
        "waiting": "Aap ke jawab ka intezar", "changes": "Aap ne {changes} maangi", "approved": "Approved", "sent": "Bheji gayi {day}",
        "open": "Kholein", "download": "Download", "note": "{a} ka note", "answers": "Aap ki tabdeeliyan aur {a} ke jawab",
        "approve": "Approve karein", "ask_changes": "Tabdeeli maangein", "large": "Bari kar ke dekhein", "download_pdf": "PDF download karein",
        "not_checked": "Yeh drawing aap ke architect ne banayi hai. Main drawing ko khud check nahi karta.",
        "old": "Yeh purana version hai. Naya version {v} hai.",
        "what": "Kya badalna chahiye? Har line par aik tabdeeli, apne alfaaz mein.", "next": "List dikhayein", "back": "Wapas jayein",
        "yes_approve": "Haan, approve karein", "yes_changes": "Haan, list bhejein", "yes_ask": "Haan, bhejein",
        "title_approve": "Yeh drawing approve karni hai?", "title_changes": "Kya yeh list theek hai?", "title_ask": "{a} se drawing maangein?",
        "words": "{a} ke liye aap ka paigham", "usual_words": "Jab drawing tayyar ho jaye to barah-e-karam mujhe bhej dein.",
        "hint": "Aap chat mein bhi pooch sakte hain, maslan: Final drawing kaunsi hai?", "gone": "Yeh drawing abhi nahi khul sakti.",
        "project": "Project"},
    "urdu_script": {
        "chat": "چیٹ", "status": "اسٹیٹس", "drawings": "ڈرائنگز", "title": "آپ کی ڈرائنگز", "about": "جو کچھ {a} آپ کو بھیجتے ہیں۔ سب سے نئی ہمیشہ اوپر ہے۔",
        "none": "ابھی کوئی ڈرائنگ نہیں۔ جب {a} پہلی ڈرائنگ بھیجیں گے تو یہاں سرخ نمبر آئے گا۔", "ask": "{a} سے ڈرائنگ مانگیں",
        "stage": "مرحلہ {s}: {stage}", "now": "ابھی", "done": "منظور", "new": "نئی", "new_version": "نیا ورژن", "old_version": "پرانا ورژن",
        "waiting": "آپ کے جواب کا انتظار", "changes": "آپ نے {changes} مانگیں", "approved": "منظور", "sent": "بھیجی گئی {day}",
        "open": "کھولیں", "download": "ڈاؤن لوڈ", "note": "{a} کا نوٹ", "answers": "آپ کی تبدیلیاں اور {a} کے جواب",
        "approve": "منظور کریں", "ask_changes": "تبدیلی مانگیں", "large": "بڑا کر کے دیکھیں", "download_pdf": "PDF ڈاؤن لوڈ کریں",
        "not_checked": "یہ ڈرائنگ آپ کے آرکیٹیکٹ نے بنائی ہے۔ میں ڈرائنگ کو خود چیک نہیں کرتا۔", "old": "یہ پرانا ورژن ہے۔ نیا ورژن {v} ہے۔",
        "what": "کیا بدلنا چاہیے؟ ہر لائن پر ایک تبدیلی، اپنے الفاظ میں۔", "next": "فہرست دکھائیں", "back": "واپس جائیں",
        "yes_approve": "جی ہاں، منظور کریں", "yes_changes": "جی ہاں، فہرست بھیجیں", "yes_ask": "جی ہاں، بھیجیں",
        "title_approve": "یہ ڈرائنگ منظور کرنی ہے؟", "title_changes": "کیا یہ فہرست ٹھیک ہے؟", "title_ask": "{a} سے ڈرائنگ مانگیں؟",
        "words": "{a} کے لیے آپ کا پیغام", "usual_words": "جب ڈرائنگ تیار ہو جائے تو براہ کرم مجھے بھیج دیں۔",
        "hint": "آپ چیٹ میں بھی پوچھ سکتے ہیں، مثلاً: حتمی ڈرائنگ کون سی ہے؟", "gone": "یہ ڈرائنگ ابھی نہیں کھل سکتی۔", "project": "پروجیکٹ"},
}
CARD_END = {   # as on the other Yes cards (one_turn.CARD_END, which cannot be imported here: it needs the agent)
    "english": "Nothing is saved until you say yes.", "roman_urdu": "Jab tak aap haan nahi kahenge, kuch save nahi hoga.",
    "urdu_script": "جب تک آپ ہاں نہیں کہیں گے، کچھ محفوظ نہیں ہو گا۔"}
OPEN, DECIDING, TOLD = "drawing_open", "drawing_deciding", "drawing_told"
PAGE, GO, THERE = "home_page_shown", "home_page_go", "home_drawings"   # the open page, a change that waits, what was there a moment ago
STAGE_COUNT = len(drawings.STAGES)


def words(language: str) -> dict:
    return TEXT.get(language, TEXT["english"])


def _say(language: str, key: str, **values) -> str:
    """One fixed text with its values shown as typed, the English parts of an Urdu line kept in order."""
    made = words(language)[key].format(**{k: plain(v) for k, v in values.items()})
    return markup.isolate_english(made) if language == "urdu_script" else made


def _typed(text: str, language: str) -> str:
    """What one of the two people wrote, as typed. An English sentence on the Urdu page keeps its own order."""
    return cards.in_order(plain(text)) if language == "urdu_script" else plain(text)


def _day(row: dict, key: str, language: str) -> str:
    return friendly_time.appointment(row[key][:10], language=language)


@st.cache_data(max_entries=60, show_spinner=False)
def _picture(file: str, _load) -> bytes:
    """Page 1 as a picture. file: the name the app gave the PDF, new for each one, so a picture never belongs to another drawing."""
    return drawings.picture(_load())


def _pdf_of(row: dict):
    """The PDF for a button or a window: only while this login is open (pdf_window.own_file), and drawings.pdf looks again whose drawing it is."""
    return pdf_window.own_file(functools.partial(drawings.pdf, row["drawing_id"], accounts.current()))


def picture(row: dict) -> bytes | None:
    """Page 1 of a drawing that this person may see, or None when it cannot be drawn."""
    try:
        return _picture(row["pdf_file"], _pdf_of(row))
    except Exception:  # noqa: BLE001  (a file that is gone or broken: the page says so and goes on)
        return None


def seen(row: dict) -> bytes | None:
    """The picture of a drawing that is put in front of its homeowner: from now on it counts as opened, everywhere."""
    image = picture(row)
    if image:
        drawings.mark_opened(row["drawing_id"])
    return image


# ---------- one drawing ----------
def _name(row: dict, language: str) -> str:
    """'Ground floor plan, version 2'"""
    made = drawing_words.VERSION[language].format(title=plain(row["title"]), v=row["version"])
    return markup.isolate_english(made) if language == "urdu_script" else made


def _badge(row: dict, language: str) -> str:
    """'New version' and its status, as coloured labels, in the words of the person who looks."""
    w, last = words(language), drawings.is_newest(row)
    versions = sum(r["project_id"] == row["project_id"] and r["stage"] == row["stage"] for r in drawings.rows())
    label = f":blue-badge[{w['new_version'] if versions > 1 else w['new']}]" if last else f":gray-badge[{w['old_version']}]"
    who = "" if accounts.current().role == "homeowner" else "_h"
    values = {"h": plain(row["homeowner_name"]), "changes": drawing_words._many(drawing_words.CHANGES, len(drawings.listed(row, "changes")), language)}
    status = {drawings.WAITING: f":orange-badge[{w['waiting' + who].format(**values)}]", drawings.APPROVED: f":green-badge[{w['approved']}]",
              drawings.CHANGES: f":gray-badge[{w['changes' + who].format(**values)}]"}
    return f"{label} {status[row['status']]}"


def large(row: dict, language: str = "english") -> None:
    pdf_window.show(drawing_words.VERSION[language].format(title=row["title"], v=row["version"]), _pdf_of(row), drawings.file_name(row),
                    language, words(language)["drawings"])


def _files(row: dict, place: str, language: str) -> None:
    """Open large and Download."""
    w = words(language)
    with st.container(horizontal=True, gap="small"):
        if st.button(w["large"], key=f"dw_large_{place}_{row['drawing_id']}", icon=":material/zoom_in:"):
            large(row, language)
        st.download_button(w["download_pdf"], data=_pdf_of(row), key=f"dw_get_{place}_{row['drawing_id']}", file_name=drawings.file_name(row),
                           mime="application/pdf", icon=":material/download:", on_click="ignore")


def card(drawing_id: str, place: str, language: str = "english") -> None:
    """One drawing as it stands now: its picture, the note or the answers, the two buttons while it waits, Open large and Download."""
    row = drawings.by_id(drawing_id)
    if row is None:
        st.caption(words(language)["gone"])
        return
    w, image = words(language), seen(row)
    with st.container(border=True, key=f"dwcard_{place}_{drawing_id}", gap="small"), st.container(key=f"dw{'rtl' if language == 'urdu_script' else 'ltr'}_{place}_{drawing_id}"):
        st.markdown(f"**{_name(row, language)}** {_badge(row, language)}")
        st.caption(_say(language, "stage", s=row["stage"], stage=drawings.stage_name(row["stage"], language)) + " · "
                   + _say(language, "sent", day=_day(row, "sent_at", language)))
        if not drawings.is_newest(row):
            notices.info(_say(language, "old", v=drawings.newest(row["project_id"], drawings.number(row, "stage"))["version"]))
        if image is None:
            notices.error(w["gone"])
        else:
            st.image(image, width="stretch", alt=f"{row['title']}, version {row['version']}")
        answers = drawings.view(row)["answers"]
        if answers:
            st.markdown(f"**{_say(language, 'answers', a=row['architect'])}**")
            for n, pair in enumerate(answers, 1):
                st.markdown(f"**{n}.** **{_typed(pair['change'], language)}**  \n{_typed(pair['answer'], language)}")
        if row["note"]:
            st.markdown(f":small[:gray[{_say(language, 'note', a=row['architect'])}]]  \n{_typed(row['note'], language)}")
        if image and accounts.current().role == "homeowner" and row["status"] == drawings.WAITING and drawings.is_newest(row):
            _answer(row, place, language)   # never under a drawing that nobody could look at
        _files(row, place, language)
        st.caption(w["not_checked"])


def _answer(row: dict, place: str, language: str) -> None:
    """Approve and Ask for changes, or the open card of one of them. Its Yes is the only place that saves something."""
    ss, w, did = st.session_state, words(language), row["drawing_id"]
    told = ss.pop(TOLD, None)
    if told:
        notices.warning(told)
    now = ss.get(DECIDING) or {}
    if now.get("id") != did or now.get("place") != place:
        left, right = st.columns(2, wrap=False)
        yes = left.button(w["approve"], key=f"dw_yes_{place}_{did}", type="primary", icon=":material/check:", width="stretch")
        no = right.button(w["ask_changes"], key=f"dw_no_{place}_{did}", icon=":material/edit:", width="stretch")
        if yes or no:
            ss[DECIDING] = {"id": did, "place": place, "choice": "approve" if yes else "changes", "once_key": once_only.new_key(), "wishes": None}
            st.rerun()
        return
    if now["choice"] == "changes" and now["wishes"] is None:
        with st.form(f"dw_changes_{place}_{did}", border=False):
            text = st.text_area(w["what"], max_chars=drawings.WISH_MAX * 5, key=f"dw_text_{place}_{did}")
            with st.container(horizontal=True):
                go = st.form_submit_button(w["next"], type="primary", icon=":material/checklist:")
                back = st.form_submit_button(w["back"], icon=":material/arrow_back:")
        if go and drawings.wishes_of(text):
            now["wishes"] = drawings.wishes_of(text)[:drawings.WISHES_MAX]
            st.rerun()
        if back:
            ss.pop(DECIDING)
            st.rerun()
        return
    step = drawing_words.APPROVE if now["choice"] == "approve" else drawing_words.CHANGE
    _yes_card(step, {**drawings.view(row), "changes": now["wishes"] or []}, now, f"{place}_{did}", language,
              {"architect": row["architect"], "seen": did, **({"changes": "\n".join(now["wishes"])} if now["wishes"] else {})})


def _yes_card(step: str, about: dict, now: dict, key: str, language: str, args: dict) -> None:
    import one_turn   # here, because one_turn needs the agent, and the agent needs this module's neighbours
    ss, w = st.session_state, words(language)
    choice = {drawing_words.APPROVE: "approve", drawing_words.CHANGE: "changes"}.get(step, "ask")
    rows = one_turn.card_rows({"tool": step, "args": args, "drawing_card": about}, language)
    _, yes, back = cards.decision_card(f"dw_{key}", _say(language, f"title_{choice}", a=about["architect"]), rows, CARD_END[language], rtl=language == "urdu_script")
    if yes.button(w[f"yes_{choice}"], key=f"dw_go_{key}", type="primary", icon=":material/check:", width="stretch"):
        result = mcp_link.run_step(step, {**args, "via": "button"}, key=now["once_key"])
        ss.pop(DECIDING, None)
        if not result.get("ok"):
            ss[TOLD] = drawing_words.line({"name": step, "result": result}, language) or plain(result.get("error", ""))
        st.rerun()
    if back.button(w["back"], key=f"dw_back_{key}", icon=":material/arrow_back:", width="stretch"):
        ss.pop(DECIDING, None)
        st.rerun()


# ---------- the homeowner's page ----------
@st.fragment(run_every=POLL_SECONDS)
def navigation(me, language: str) -> None:
    """Chat, Status and, with a project, Drawings on top of the page, with the red number. It looks for news by itself: the number comes
    without a click, and an open Drawings page shows what has just come."""
    if not updates_ui.live(me):
        return
    ss, w, new = st.session_state, words(language), drawings.unread(me)
    names = {"chat": f":material/forum: {w['chat']}", "status": f":material/donut_large: {w['status']}"}   # Status: 30 December 2026, status_ui.py
    if drawings.projects_of(me):
        names["drawings"] = f":material/architecture: {w['drawings']}" + (f" :red-badge[{new}]" if new else "")
    before = ss.get(PAGE, "chat") if ss.get(PAGE, "chat") in names else "chat"
    # Set in every run, because the number changes the name of the last button, and Streamlit remembers the names
    ss["home_page"] = before if ss.pop(GO, False) or ss.get("home_page") not in names else ss["home_page"]
    now = st.segmented_control("Page", list(names), format_func=names.get, key="home_page", required=True, label_visibility="collapsed")
    there = [[r["drawing_id"], r["status"]] for r in drawings.rows() if r["homeowner_id"] == me.id] + [
        [q["request_id"], q["status"], q["day"]] for q in drawings.requests() if q["homeowner_id"] == me.id]
    news = _news(ss, there)
    if now != before:
        ss[PAGE] = now
        ss.pop(DECIDING, None)
    if now != before or news:
        st.rerun(scope="app")


def _news(state, there: list) -> bool:
    """Is there something new for the open Drawings page? Not while somebody reads or writes in a window: the new run of the page would
    close it. Then it stays new until the window is closed."""
    new = state.get(THERE) not in (None, there) and state.get(PAGE) == "drawings"
    if new and state.get(pdf_window.OPEN):
        return False
    state[THERE] = there
    return new


def on_page(name: str = "drawings") -> bool:
    return st.session_state.get(PAGE) == name


def go(page: str, project_id: str = "", drawing_id: str = "", me=None) -> None:
    """The other page in the next run, with this drawing open (me: who opened it, from an update). Nothing is drawn here."""
    ss = st.session_state
    if drawing_id and me is not None:
        with accounts.acting(me):
            row = drawings.by_id(drawing_id)
            if row:
                seen(row)
    ss[PAGE], ss[GO] = page, True
    ss.pop(DECIDING, None)
    if page == "drawings":
        ss[OPEN] = drawing_id
        if project_id:
            ss["dw_project"] = project_id


def _stage_line(project_id: str, language: str) -> None:
    now, w = drawings.open_stage(project_id), words(language)
    for column, stage in zip(st.columns(STAGE_COUNT, gap="small", wrap=False), drawings.STAGES):   # side by side, also on a phone
        name, state = drawings.stage_name(stage, language), w["done"] if stage < now else w["now"] if stage == now else ""
        with column:
            st.progress(100 if stage < now else 40 if stage == now else 0)
            st.markdown(f"**{stage}. {name}**  \n:small[:gray[{state}]]" if stage <= now else f":small[{stage}. {name}]")


def _versions(project_id: str, language: str, place: str) -> None:
    """Every version of every stage, the newest on top, for both people. Nothing is ever deleted or written over."""
    everything, w = drawings.of_project(project_id), words(language)
    for stage in sorted({drawings.number(r, "stage") for r in everything}, reverse=True):
        with st.container(border=True):
            st.markdown(f"**{_say(language, 'stage', s=stage, stage=drawings.stage_name(stage, language))}**")
            for row in reversed([r for r in everything if drawings.number(r, "stage") == stage]):
                with st.container(horizontal=True, vertical_alignment="center", gap="small", key=f"dwrow_{place}_{row['drawing_id']}"):
                    st.markdown(f"**{_name(row, language)}** {_badge(row, language)}  \n"
                                f":small[:gray[{_say(language, 'sent', day=_day(row, 'sent_at', language))}]]", width="stretch")
                    first = place == "home" and not row["opened_at"] and drawings.is_newest(row)
                    with st.container(horizontal=True, gap="small", width="content"):   # the two buttons stay together, also on a phone
                        if st.button(w["open"], key=f"dw_open_{place}_{row['drawing_id']}", type="primary" if first else "secondary"):
                            _open(row)
                        st.download_button(w["download"], data=_pdf_of(row), file_name=drawings.file_name(row), mime="application/pdf",
                                           key=f"dw_list_{place}_{row['drawing_id']}", on_click="ignore")


def _choose(found: dict, label: str, key: str) -> dict:
    """The project this page is about: the chosen one, else the first. A box to choose only when there is more than one."""
    ss = st.session_state
    if ss.get(key) not in found:
        ss.pop(key, None)
    if len(found) == 1:
        return next(iter(found.values()))[0]
    ss[key] = ss.get(key) or next(iter(found))   # set in every run: the words of a project change when something waits
    return found[st.selectbox(label, list(found), format_func=lambda pid: found[pid][1], key=key)][0]


def _open(row: dict) -> None:
    seen(row)   # now, so that the red number is gone when the page is drawn again
    st.session_state[OPEN] = row["drawing_id"]
    st.session_state.pop(DECIDING, None)
    st.rerun()


def page(me, language: str) -> None:
    """The Drawings page of a homeowner with a project."""
    ss, mine = st.session_state, drawings.projects_of(me)
    with st.container(key="dwrtl_page" if language == "urdu_script" else "dwltr_page"):
        st.title(words(language)["title"])
        project = _choose({p["project_id"]: (p, f"{p['architect']} · {p['title']}") for p in reversed(mine)}, words(language)["project"], "dw_project")
        st.caption(_say(language, "about", a=project["architect"]))
        with st.container(border=True):
            _stage_line(project["project_id"], language)
        everything = drawings.of_project(project["project_id"])
        if not everything:
            _empty(project, language)
            return
        opened = drawings.by_id(ss.get(OPEN) or "")
        if opened and opened["project_id"] == project["project_id"]:
            card(opened["drawing_id"], "home", language)
        _versions(project["project_id"], language, "home")
        if drawings.open_stage(project["project_id"]) <= STAGE_COUNT and everything[-1]["status"] == drawings.APPROVED:
            _ask(project, language)
        st.caption(f":material/forum: {words(language)['hint']}")


def _empty(project: dict, language: str) -> None:
    with st.container(border=True):
        st.markdown(":material/architecture: " + _say(language, "none", a=project["architect"]))
        _ask(project, language)


def _ask(project: dict, language: str) -> None:
    """The button that asks the architect for the drawing of the next stage, or what became of it."""
    ss, w, stage = st.session_state, words(language), drawings.open_stage(project["project_id"])
    asked = drawings.open_request(project["project_id"], stage)
    if asked:
        st.markdown(":green[:material/check_circle:] " + plain(drawing_words.line({"name": drawing_words.ASK, "result": {
            "ok": False, "why": "asked", "architect": project["architect"], "stage": stage, "asked_on": asked["sent_at"][:10], "promised": asked["day"]}}, language)))
        return
    if project["status"] != "active":
        return
    now = ss.get(DECIDING) or {}
    if now.get("id") != project["project_id"]:
        if st.button(_say(language, "ask", a=project["architect"]), type="primary", icon=":material/send:", key="dw_ask"):
            ss[DECIDING] = {"id": project["project_id"], "choice": "ask", "once_key": once_only.new_key()}
            st.rerun()
        return
    said = st.text_input(_say(language, "words", a=project["architect"]), value=w["usual_words"], max_chars=drawings.WORDS_MAX, key="dw_words")
    told = ss.pop(TOLD, None)
    if told:
        notices.warning(told)
    _yes_card(drawing_words.ASK, {"architect": project["architect"], "stage": stage, "words": said}, now, "ask", language,
              {"architect": project["architect"], "words": said})


# ---------- the architect's tab ----------
CHECKED, ROUND = "drawing_checked", "drawing_round"
WHY = {**portfolio_check.WHY, "pages": f"A drawing file can have 1 to {portfolio_check.MAX_PAGES} pages."}


def architect_tab(me, tell) -> None:
    """The drawings of every project of this architect. tell(result): what the page shows at its top in the next run."""
    projects = drawings.projects_of(me)
    st.caption("Send each stage as one PDF. The homeowner approves it or asks for changes, and the next stage opens after the approval.")
    if not projects:
        st.caption("No project yet. Drawings start when a homeowner has accepted your agreement.")
        return
    waits = {p["project_id"] for p in projects if any(r["project_id"] == p["project_id"] for r in drawings.waiting_requests(me) + drawings.waiting_changes(me))}
    ordered = sorted(reversed(projects), key=lambda p: p["project_id"] not in waits)   # what waits comes first
    project = _choose({p["project_id"]: (p, f"{p['homeowner_name']} · {p['title']}" + (" (waits for you)" if p["project_id"] in waits else ""))
                       for p in ordered}, "Project", "dw_arch_project")
    pid = project["project_id"]
    with st.container(border=True):
        st.markdown(f"**{plain(project['homeowner_name'])} · {plain(project['title'])}** :small[:gray[Project {plain(pid)}, agreement {plain(project['agreement_id'])}]]")
        _stage_line(pid, "english")
    asked = drawings.open_request(pid, drawings.open_stage(pid))
    if asked:
        _request_box(asked, tell)
    opened = drawings.by_id(st.session_state.get(OPEN) or "")
    if project["status"] == "active":
        _send_box(project, tell)
    if opened and opened["project_id"] == pid:
        card(opened["drawing_id"], "arch")
    _versions(pid, "english", "arch")


def _request_box(asked: dict, tell) -> None:
    with st.container(border=True):
        state = f":blue-badge[You named {friendly_time.appointment(asked['day'])}]" if asked["day"] else ":orange-badge[Waiting for you]"
        st.markdown(f"**{plain(asked['homeowner_name'])} asks for the drawing** {state}")
        st.markdown(f"{plain(asked['words'])} :small[:gray[{friendly_time.moment(asked['sent_at'])}]]")
        with st.container(horizontal=True, vertical_alignment="bottom", gap="small"):
            day = st.date_input("Not ready yet? Name a day", value=None, min_value=tools.today(), key=f"dw_day_{asked['request_id']}", width=240)
            if st.button("Send the day", key=f"dw_day_go_{asked['request_id']}", icon=":material/event:"):
                tell(drawings.promise(asked["request_id"], day))


def _send_box(project: dict, tell) -> None:
    """The form for the next PDF, with one answer for each change of the version before."""
    ss, pid = st.session_state, project["project_id"]
    stage = drawings.open_stage(pid)
    if stage > STAGE_COUNT:
        notices.success("All four stages are approved.")
        return
    last = drawings.newest(pid, stage)
    if last and last["status"] == drawings.WAITING:
        notices.info(f"{plain(last['title'])}, version {last['version']}, waits for the answer of {plain(project['homeowner_name'])}.")
        return
    version, wishes, turn = (drawings.number(last, "version") + 1 if last else 1), drawings.listed(last, "changes"), ss.get(ROUND, 0)
    with st.container(border=True, key="dwcard_send"):
        st.markdown(f"**Send version {version}**" if last else f"**Send the drawing of stage {stage}: {drawings.stage_name(stage)}**")
        answers = [st.text_input(f"{n}. {plain(wish)}", key=f"dw_answer_{pid}_{stage}_{version}_{n}", max_chars=drawings.WISH_MAX, placeholder="Your answer")
                   for n, wish in enumerate(wishes, 1)]
        new = st.file_uploader(f"The drawing as a PDF, up to {portfolio_check.MAX_MB} MB", type=["pdf"], max_upload_size=portfolio_check.MAX_MB,
                               key=f"dw_file_{pid}_{turn}")   # one box for each project: a file never goes on to the next homeowner
        found = _checked(new)
        if found and not found["ok"]:
            notices.error(WHY[found["why"]])
        if found and found["ok"]:
            count = found["pages"]
            st.caption(f"{count} page{'' if count == 1 else 's'}. This is what {plain(project['homeowner_name'])} will see.")
            if found["covered"]:
                notices.info("Private details (a phone number, an email or an ID number) are hidden on some pages. The homeowner reaches you through Build Smart.")
            st.image(drawings.picture(found["pdf"]), width="stretch", alt="The first page")
        title = st.text_input("Title", value=last["title"] if last else "", max_chars=drawings.TITLE_MAX, key=f"dw_title_{pid}_{stage}_{version}", placeholder="Ground floor plan")
        note = st.text_area("Note for the homeowner (optional)", max_chars=drawings.NOTE_MAX, key=f"dw_note_{pid}_{stage}_{version}")
        if st.button(f"Send to {plain(project['homeowner_name'])}", type="primary", icon=":material/send:", key=f"dw_send_{pid}", disabled=not (found and found["ok"])):
            with st.spinner("Sending the drawing…"):   # so nobody presses twice
                result = drawings.send(pid, found, title, note, answers)
            if result.get("ok"):
                ss.pop(CHECKED, None)
                ss[ROUND] = turn + 1
                ss[OPEN] = result["drawing_id"]
            tell(result)


def _checked(new) -> dict | None:
    """One check for each file, kept only in this session (portfolio_check.prepare: no scripts, no links, private details covered)."""
    ss = st.session_state
    if new is None:
        ss.pop(CHECKED, None)
        return None
    held = ss.get(CHECKED)
    if not held or held["file"] != new.file_id:
        with st.spinner("Checking the PDF…"):
            held = ss[CHECKED] = {"file": new.file_id, "found": portfolio_check.prepare(new.getvalue())}
    return held["found"]


def count_line(me) -> str:
    """The red number behind the architect's Drawings tab, or ''."""
    new = drawings.unread(me)
    return f" :red-badge[{new}]" if new else ""


def open_for_architect(project_id: str, drawing_id: str) -> None:
    """Open on an update: this project, with this drawing."""
    st.session_state["dw_arch_project"], st.session_state[OPEN] = project_id, drawing_id
