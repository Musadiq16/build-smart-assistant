# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
The start page of a homeowner: what comes next in the person's own project, then the five cards, one per tool. The words and the examples of
the cards are in app.py (START_CARDS), how everything looks is in card_look.py.

New on 29 December 2026 (the project owner found the cards pale, and the page was the same for everybody):
  next_step(me, language)   the one thing that comes next: what waits for the person, the newest unread first (a report, a drawing, an
                            agreement, another time for a visit), else the open step of "Your project" in the side panel. So a phone, where
                            that panel is closed, shows it too. Orange when it waits for the person
  next_strip(...)           draws it, above everything else on the page. It looks for news by itself. In a running chat it comes only for
                            something new, stays in sight on top, and goes when the person opens it (30 December 2026)
  three(me)                 three architects who take new projects, beside the first card. A press asks for the portfolio
  draw(...)                 the five cards. Who has an architect already sees their project first and Find an architect last

Nothing is saved here but that a report which stands in the chat is read; no Gemini. When a record cannot be read, the cards are there without
the next step.
"""
import streamlit as st

import agent
import architect_cards
import drawing_ui
import drawings
import friendly_time
import markup
import project_steps
import tools
import updates
import updates_ui
import visit_time
import visit_time_ui

LANGUAGES = project_steps.LANGUAGES
NEXT = ("Your next step", "Aap ka agla qadam", "آپ کا اگلا قدم")
DRAWING = ("The drawing **{title}** waits for your answer.", "Drawing **{title}** aap ke jawab ka intezar kar rahi hai.", "ڈرائنگ **{title}** آپ کے جواب کی منتظر ہے۔")
AGREEMENT = ("**{name}** sent you the agreement. {line}", "**{name}** ne aap ko agreement bheja hai. {line}", "**{name}** نے آپ کو معاہدہ بھیجا ہے۔ {line}")
REPORT = ("The report of your site visit on **{day}** has come.", "**{day}** ki site visit ki report aa gayi hai.", "**{day}** کی سائٹ وزٹ کی رپورٹ آ گئی ہے۔")
BUTTONS = {"drawing": ("See the drawing", "Drawing dekhein", "ڈرائنگ دیکھیں"), "agreement": ("Read the agreement", "Agreement parhein", "معاہدہ پڑھیں"),
           "report": ("Read the report", "Report parhein", "رپورٹ پڑھیں"), "visit": ("Answer", "Jawab dein", "جواب دیں")}
PEOPLE = ("Open a portfolio", "Portfolio kholein", "پورٹ فولیو کھولیں")   # above the three names
NEWS = {"report": ("report_sent", "rid"), "drawing": ("drawing_sent", "gid"), "agreement": ("agreement_sent", "aid"), "visit": ("visit_suggested", "vid")}   # the update of each


def _waits(me, language: str) -> list[dict]:
    """Everything that waits for this person, the newest unread first. "id": the record, "line": its update, "new": not opened yet."""
    feed, found, step = updates.feed(me), [], project_steps.TITLES[4][LANGUAGES.index(language)]

    def add(kind: str, record_id: str, of, title: str = "", line: str = "") -> None:
        event, key = NEWS[kind]
        news = next((r for r in feed if r["event"] == event and updates.values_of(r).get(key) == record_id), None)
        if kind != "report" or (news and news["unread"]):   # a report asks for nothing: once it is read it is no next step any more
            found.append({"state": "you", "kind": kind, "of": of, "id": record_id, "title": title, "line": line, "news": news, "new": bool(news and news["unread"])})
    for r in tools.rows_of("site_visit_reports.csv", me):
        add("report", r["report_id"], r, friendly_time.appointment(r.get("inspection_date") or r["submitted_on"], language=language))
    for r in drawings.newest_ones():
        if r["homeowner_id"] == me.id and r["status"] == drawings.WAITING:
            add("drawing", r["drawing_id"], r, r["title"])
    for r in tools.rows_of("agreements.csv", me):
        if r["status"] == "sent":
            add("agreement", r["agreement_id"], r, r["architect"], project_steps.waiting_line("agreement_waits", r, language))
    for r in tools.rows_of("site_visits.csv", me):
        if r["status"] == visit_time.SUGGESTED:
            key = "visit_suggestion_passed" if tools.time_passed(r["date"], r["time"]) else "visit_suggested"
            add("visit", r["visit_id"], r, step, project_steps.waiting_line(key, r, language))
    number = lambda one: updates._number(one["news"]["notification_id"]) if one["news"] else 0   # noqa: E731
    return sorted(found, key=lambda one: (one["new"], number(one)), reverse=True)


def next_step(me, language: str) -> dict | None:
    """{"state", "title", "line", "kind", "of", "id", "news", "new"}. state: you (it waits for the person), stopped (it went back, so the person
    chooses again) or now. kind: what the button opens (a drawing, the agreement, a report, the architect's other time for a visit). None without a
    project, for a finished one, and while a record cannot be read."""
    try:
        records = project_steps.records_of(me)
        waits = _waits(me, language) if records is not None else []
    except (OSError, KeyError, ValueError):
        return None
    if waits:
        return waits[0]
    found = project_steps.five_steps(records, language) if records is not None else {"architect": "", "steps": []}
    step = next((s for s in found["steps"] if s["state"] in ("now", "stopped")), None) if found["architect"] else None
    if step is None:
        return None
    line = next((r for r in updates.feed(me) if step["report"] and r["event"] == "report_sent" and updates.values_of(r).get("vid") == step["report"]), None)
    return {"state": step["state"], "title": step["title"], "line": step["line"], "kind": "report" if step["report"] else "", "of": None, "id": "", "news": line, "new": False}


def three(me) -> list[dict]:
    """Those of the person's own city first, then the others. Each day another one begins, because Build Smart does not rank architects."""
    try:
        taking = [r for r in tools.read_rows("architects.csv") if r["available_for_projects"] == "yes" and architect_cards.number(r["rate_pkr_per_sqft"])]
        home = next((r.get("city") or "" for r in tools.read_rows("homeowners.csv") if r["homeowner_id"] == me.id), "")
    except (OSError, KeyError):
        return []
    day = tools.today().toordinal() % (len(taking) or 1)
    return sorted(taking[day:] + taking[:day], key=lambda r: r["city"].strip().lower() != home.strip().lower())[:3]


def in_answer(messages: list) -> set[str]:
    """The numbers of the reports, agreements and suggested times that the newest answer of the chat shows. The strip does not repeat them."""
    last = next((m for m in reversed(messages) if m["role"] == "assistant"), None)
    if last is None:
        return set()
    files = [pdf["path"].name for pdf in tools.pdfs_shown(last.get("events"), last.get("text", "")) if pdf["kind"] in ("report", "agreement") and pdf["path"]]
    return {name.split("_")[0] for name in files} | set(visit_time_ui.shows(last))


def go(found: dict, me, language: str, send, open_it) -> None:
    """Open what waits for the person (one of _waits). The card under the answer about the status leads here too (status_ui.py)."""
    if found["kind"] == "drawing":
        if found["new"]:
            updates.mark_read(me, found["news"]["notification_id"])
        drawing_ui.go("drawings", found["of"]["project_id"], found["of"]["drawing_id"], me=me)
        st.rerun()
    if found["kind"] != "agreement" and found["news"]:   # as Open on that update: the report with its PDF, or the answer card
        open_it(found["news"]["notification_id"])
    send((agent.SEE_REPORT if found["kind"] == "report" else agent.SEE_AGREEMENT)[language])


@st.fragment(run_every=updates_ui.POLL_SECONDS)
def next_strip(me, language: str, send, open_it, messages: list | None = None) -> None:
    """send(text): the question of the button goes into the chat as the person's own message. open_it(notification_id): what Open on an
    update does (app.open_from_update), without a Gemini call. messages: the running chat; None on the start page."""
    if not updates_ui.live(me):
        return
    found = next_step(me, language)
    if found is None:
        return
    if messages:
        there = in_answer(messages)
        if found["kind"] == "report" and found["new"] and found["id"] in there:   # it stands in the chat: read
            updates.mark_read(me, found["news"]["notification_id"])
            return
        if not found["new"] or found["id"] in there:
            return
    n, urdu = LANGUAGES.index(language), language == "urdu_script"
    shown = (lambda text: markup.isolate_english(markup.screen_text(text))) if urdu else markup.screen_text
    with st.container(border=True, horizontal=True, vertical_alignment="center", key=f"{'chat' if messages else 'start'}_next_{found['state']}"):
        title, line = shown(found["title"]), shown(found["line"])
        text = (DRAWING[n].format(title=title) if found["kind"] == "drawing" else AGREEMENT[n].format(name=title, line=line) if found["kind"] == "agreement"
                else REPORT[n].format(day=title) if found["kind"] == "report" and found["of"] else f"**{title}{'۔' if urdu else '.'}** {line}")
        st.markdown(f":small[{NEXT[n]}]  \n{text}", width="stretch")
        if found["kind"] and st.button(BUTTONS[found["kind"]][n], type="primary", key="next_step_go"):
            go(found, me, language, send, open_it)


def _people(me, language: str, send) -> None:
    with st.container(key="start_people", height="stretch", gap="xsmall", vertical_alignment="center"):
        people = three(me)
        if people:
            st.markdown(f":small[{PEOPLE[LANGUAGES.index(language)]}]")
        for row in people:
            text = architect_cards.WORDS[language]["show"].format(name=row["architect"])
            if st.button(architect_cards.person_label(row, language), key=f"start_arch_{row['architect_id']}", width="stretch", help=text):
                send(text)


def _card(card: dict, number: int, language: str, tooltip, say, send, main: bool = False) -> None:
    """One card: its name, one sentence and its buttons. number: that of its first button. main: that one is blue."""
    n, wide = LANGUAGES.index(language), card["key"] == "find_architects"
    st.markdown(f"**{card['name'][n]}**", help=tooltip(card))
    st.caption(card["line"][n])
    with st.container(horizontal=wide, gap="xsmall" if wide else None, key=f"start_{'buttons' if wide else 'rows'}_{card['key']}"):
        for label, text in card["examples"]:
            look = {} if wide else {"width": "stretch", "icon": ":material/chevron_right:", "icon_position": "right"}
            if st.button(say(label), key=f"example{number}", type="primary" if main and number == 0 else "secondary", help=text, **look):
                send(text)
            number += 1


def own_cards(me) -> tuple[str, ...]:
    """The cards about the person's own project, the more useful one first: the agreement while it waits, the site visits once the project has
    begun. () for somebody who has no architect yet, and while a record cannot be read: then the cards stand as for everybody."""
    try:
        if not any(a["status"] in ("sent", "accepted") for a in tools.rows_of("agreements.csv", me)):
            return ()
        return ("site_visit", "hiring") if tools.rows_of("projects.csv", me) else ("hiring", "site_visit")
    except (OSError, KeyError):
        return ()


def draw(shown: list[dict], me, language: str, tooltip, say, send) -> None:
    """
    Find an architect has the whole width and the blue button. The other four stand in two columns, two in a row of the same height; a phone puts
    all of them under each other, in the same order. Who has an architect already sees site visits and the agreement first, and Find an architect
    last (30 December 2026). send(text): the question of a button goes into the chat as the person's own message.
    """
    own, first = own_cards(me), {}
    for card in shown:   # each button keeps its number, wherever its card stands
        first[card["key"]] = sum(len(before["examples"]) for before in shown[:shown.index(card)])
    others = sorted(shown[1:], key=lambda card: own.index(card["key"]) if card["key"] in own else len(own))

    def lead():
        with st.container(border=True, key=f"start_card_{shown[0]['key']}"):
            words, people = st.columns([2, 1], gap=None)
            with words, st.container(key="start_lead", height="stretch", vertical_alignment="center"):
                _card(shown[0], 0, language, tooltip, say, send, main=not own)
            with people:
                _people(me, language, send)
    if not own:
        lead()
    for start in range(0, len(others), 2):
        for column, card in zip(st.columns(2), others[start:start + 2]):
            with column, st.container(border=True, height="stretch", key=f"start_card_{card['key']}"):
                _card(card, first[card["key"]], language, tooltip, say, send)
    if own:
        lead()
