# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Another time for a meeting or a site visit, on the homeowner's pages (31 December 2026). This file only draws; every rule is in new_time.py.

  show(number, messages, language, busy)   under the newest answer in the chat: the free days and times as buttons when the assistant asked which
                                           day and time they want; "Change the time" for what the answer lists, or asks about ("which one?");
                                           and "Keep the old time" while a wish waits for the architect
  on_status(me, language)                  the same under the card of the page Status

A press is the person's yes: the card shows everything it saves. The save itself is the tool of the assistant (mcp_link), so the page, Slack and
every MCP client follow the same rules. The architect's side of it is a section of architect_page.py.
"""
import re
import time

import streamlit as st

import accounts
import cards
import friendly_time
import markup
import mcp_link
import new_time
import notices
import once_only
import time_picker
import tools
import visit_time
from markup import screen_text as plain

# The line about a wish that waits, with its button beside it; on a phone the button goes under it.
STYLE = """<style>
[class*="st-key-new_time_row"]:not([class*="_one_"]) > :first-child { flex: 1 1 16rem; min-width: 0; }
[class*="st-key-new_time_row_rtl"], [class*="st-key-new_time_row_rtl"] p { direction: rtl; text-align: right; }
</style>"""
OPEN, TOLD, SAID = "new_time_open", "new_time_told", "new_time_saved"
LISTED, ON_PAGE, KEPT_SECONDS = 3, 6, 60   # at most three buttons under one answer, six on the page Status
ASKED_FOR_IT = ("no_date", "busy", "same", "not_possible", "changed")   # the refusals that end in "which day and time do you want?"
LISTS = {"consultation_list": (new_time.MEETING,), "site_visit_list": (new_time.VISIT,), "hiring_status": (new_time.MEETING, new_time.VISIT)}
WORDS = {
    "english": {
        "title_consultation": "Another time with {a}", "title_site_visit": "Another time for the visit with {a}", "now": "Now: {when}", "choose": "Now choose a time",
        "asks": "Only free times are shown. Until {a} agrees, the old time stays.", "moves": "Only free times are shown. {a} has not answered yet, so your request simply moves.",
        "go_asks": "Ask for this time", "go_moves": "Change to this time", "back": "Go back", "change": "Change the time", "one_of": "{what}: {a}, {when}",
        "waits": "You asked {a} for {new}. Until they answer, {when} stays.", "keep": "Keep the old time",
        "now_late": "It was: {when}", "asks_late": "Only free times are shown. {a} has to agree to it.",   # _late: the old time has gone by
        "waits_late": "You asked {a} for {new}. It waits for their answer.", "keep_late": "Take it back",
        "none": "{a} has no other free time in the next days. You can type a day, or ask again later.",
        "unclear": "It is not clear whether this was saved. Please open your updates and look, before you press again."},
    "roman_urdu": {
        "title_consultation": "{a} ke saath doosra waqt", "title_site_visit": "{a} ke saath visit ka doosra waqt", "now": "Abhi: {when}", "choose": "Ab waqt chunein",
        "asks": "Sirf free auqaat dikhaye gaye hain. Jab tak {a} haan na karein, purana waqt hi rahe ga.",
        "moves": "Sirf free auqaat dikhaye gaye hain. {a} ne abhi jawab nahi diya, is liye aap ki request seedha naye waqt par chali jaye gi.",
        "go_asks": "Yeh waqt maangein", "go_moves": "Yeh waqt rakhein", "back": "Wapas jayein", "change": "Waqt badlein", "one_of": "{what}: {a}, {when}",
        "waits": "Aap ne {a} se {new} maanga hai. Un ke jawab tak {when} hi hai.", "keep": "Purana waqt hi rehne dein",
        "now_late": "Pehle: {when}", "asks_late": "Sirf free auqaat dikhaye gaye hain. {a} ka haan karna zaroori hai.",
        "waits_late": "Aap ne {a} se {new} maanga hai. Un ke jawab ka intezar hai.", "keep_late": "Wapas lein",
        "none": "Aglay dinon mein {a} ka koi aur free waqt nahi. Aap din likh sakte hain, ya baad mein dobara poochein.",
        "unclear": "Abhi wazeh nahi ke yeh save hua ya nahi. Dobara dabane se pehle apni updates dekh lein."},
    "urdu_script": {
        "title_consultation": "{a} کے ساتھ دوسرا وقت", "title_site_visit": "{a} کے ساتھ وزٹ کا دوسرا وقت", "now": "ابھی: {when}", "choose": "اب وقت چنیں",
        "asks": "صرف فارغ اوقات دکھائے گئے ہیں۔ جب تک {a} ہاں نہ کریں، پرانا وقت ہی رہے گا۔",
        "moves": "صرف فارغ اوقات دکھائے گئے ہیں۔ {a} نے ابھی جواب نہیں دیا، اس لیے آپ کی درخواست سیدھا نئے وقت پر چلی جائے گی۔",
        "go_asks": "یہ وقت مانگیں", "go_moves": "یہ وقت رکھیں", "back": "واپس جائیں", "change": "وقت بدلیں", "one_of": "{what}: {a}، {when}",
        "waits": "آپ نے {a} سے {new} مانگا ہے۔ ان کے جواب تک {when} ہی ہے۔", "keep": "پرانا وقت ہی رہنے دیں",
        "now_late": "پہلے: {when}", "asks_late": "صرف فارغ اوقات دکھائے گئے ہیں۔ {a} کا ہاں کرنا ضروری ہے۔",
        "waits_late": "آپ نے {a} سے {new} مانگا ہے۔ ان کے جواب کا انتظار ہے۔", "keep_late": "واپس لیں",
        "none": "اگلے دنوں میں {a} کا کوئی اور فارغ وقت نہیں۔ آپ دن لکھ سکتے ہیں، یا بعد میں دوبارہ پوچھیں۔",
        "unclear": "ابھی واضح نہیں کہ یہ محفوظ ہوا یا نہیں۔ دوبارہ دبانے سے پہلے اپنی اپ ڈیٹس دیکھ لیں۔"},
}


def _say(language: str, key: str, **values) -> str:
    """The words with their values as typed; in Urdu the English parts keep their order."""
    text = WORDS[language][key].format(**{k: plain(v) for k, v in values.items()})
    return markup.isolate_english(text) if language == "urdu_script" else text


def _when(row: dict, language: str, day: str = "date", at: str = "time") -> str:
    return friendly_time.appointment(row[day], row[at], language)


def _movable() -> list[tuple[str, dict]]:
    """(kind, row) of everything the signed-in homeowner can move now, the nearest first."""
    found = [(kind, row) for kind in new_time.KINDS for row in new_time.mine(kind)[0]]
    return sorted(found, key=lambda one: (one[1]["date"], tools.slot_moment(one[1]["date"], one[1]["time"]) or tools.current_moment()))


def _about(message: dict) -> tuple[tuple[str, str], tuple[str, ...], str]:
    """((the kind, the ID) of the meeting or visit whose new time the assistant asked for, the kinds that the answer lists, the architect it lists
    them for)."""
    asked, kinds, name = ("", ""), (), ""
    for event in message.get("events") or []:
        result = event.get("result") or {}
        if event.get("name") in new_time.KIND_OF:
            item = result.get("item") or {}
            asked = (item["kind"], item["id"]) if result.get("why") in ASKED_FOR_IT and item.get("id") else ("", "")
            kinds, name = ((new_time.KIND_OF[event["name"]],), str((event.get("args") or {}).get("architect") or "")) if result.get("why") == "which" else ((), "")   # "which one?": one button for each
        elif event.get("name") in LISTS and result.get("ok"):
            kinds, name = LISTS[event["name"]], str((event.get("args") or {}).get("architect") or "")
    return asked, kinds, name


def show(number: int, messages: list, language: str, busy: bool = False, keep=None) -> None:
    """What belongs under the answer `number`. busy: an answer is being written in this run, and a press now would cut it off. keep: writes the
    chat to its file (app.persist), so that a press is there when the chat is opened again."""
    message, me = messages[number], accounts.current()
    if me is None or me.role != "homeowner" or message.get("role") != "assistant":
        return
    language = language if language in WORDS else "english"
    for event in message.get(SAID) or []:   # what a press here saved
        _line(event, language)
    if number + 1 != len(messages) or message.get("pending"):
        return
    asked, kinds, name = _about(message)
    if not (asked[1] or kinds):
        return
    ones = _movable()
    first = next((one for one in ones if (one[0], _id(one)) == asked), None) if not message.get(SAID) else None
    listed = [one for one in ones if one[0] in kinds and (not name or tools.same(one[1]["architect"], name))]
    done_here = {((event.get("result") or {}).get("time_card") or {}).get("id") for event in message.get(SAID) or []}
    if done_here and any((event.get("result") or {}).get("why") == "which" for event in message.get("events") or []):
        listed = [one for one in listed if _id(one) in done_here]   # "which one?" is answered
    _offer(f"chat{number}", first, listed, language, busy, message, done_here, keep)


def on_status(me, language: str) -> None:
    """Under the card of the page Status."""
    language = language if language in WORDS else "english"
    with accounts.acting(me):
        _offer("status", None, _movable(), language, False, None)


def _id(one: tuple[str, dict]) -> str:
    return one[1][new_time.KINDS[one[0]][1]]


def _line(event: dict, language: str) -> None:
    line = re.sub(r"(\d:\d\d) (?=[AP]M\b)", "\\1\u00a0", plain(new_time.line(event, language)))   # 10:00 AM stays on one line
    notices.success(markup.isolate_english(line) if language == "urdu_script" else line)


def _offer(place: str, first: tuple | None, listed: list, language: str, busy: bool, message: dict | None, done_here=(), keep=None) -> None:
    """done_here: the IDs of what was saved under this very answer. The green line says it, so only the button to take it back follows."""
    ss = st.session_state
    told = ss.pop(f"{TOLD}_{place}", None)
    if told:
        notices.warning(told)
    opened = ss.get(OPEN) or {}
    chosen = next((one for one in listed if opened.get("place") == place and _id(one) == opened.get("id")), None)
    if chosen or first:
        _picker(place, chosen or first, language, busy, message, keep, back=chosen is not None)
        return
    for one in listed[:ON_PAGE if message is None else LISTED]:
        kind, row = one
        wish = new_time.of(kind, _id(one))
        if wish:
            late = "_late" if new_time.late(wish) else ""
            with st.container(horizontal=True, vertical_alignment="center", key=f"new_time_row_{'rtl_' if language == 'urdu_script' else ''}{'one_' if _id(one) in done_here else ''}{place}_{_id(one)}"):
                if _id(one) not in done_here:
                    st.caption(_say(language, f"waits{late}", a=row["architect"], new=_when(wish, language, "to_date", "to_time"), when=_when(row, language)), width="stretch")
                if st.button(WORDS[language][f"keep{late}"], key=f"new_time_keep_{place}_{_id(one)}", icon=":material/undo:", disabled=busy):
                    _save(place, new_time.KEEP_OF[kind], one, language, message, keep, wish["change_id"], once=wish["change_id"])
            continue
        label = WORDS[language]["change"]
        if len(listed) > 1:
            label = _say(language, "one_of", what=label, a=row["architect"], when=_when(row, language))
        with st.container(horizontal=True, key=f"new_time_{'row_rtl_' if language == 'urdu_script' else ''}one_{place}_{_id(one)}"):
            if st.button(label, key=f"new_time_change_{place}_{_id(one)}", icon=":material/event_repeat:", disabled=busy):
                ss[OPEN] = {"place": place, "id": _id(one)}
                st.rerun()


def _free(one: tuple[str, dict]) -> dict:
    """The free days, looked up once a minute and not for every press."""
    kept, asked = st.session_state.get("new_time_free"), new_time.code_of(*one)
    if not kept or kept[0] != asked or time.monotonic() - kept[1] > KEPT_SECONDS:
        kept = st.session_state["new_time_free"] = (asked, time.monotonic(), new_time.free_days(*one))
    return kept[2]


def _picker(place: str, one: tuple[str, dict], language: str, busy: bool, message: dict | None, keep, back: bool) -> None:
    """The next free days as leaves of a calendar, the free times of the chosen day, and one button that saves (the look of time_picker.py)."""
    kind, row = one
    rtl, days, how, key = language == "urdu_script", _free(one), new_time.movable(kind, row) or "asks", f"{place}_{_id(one)}"
    late = "_late" if tools.time_passed(row["date"], row["time"]) else ""
    seen_key = f"new_time_seen_{key}"
    seen = st.session_state.get(seen_key) or new_time.code_of(kind, row)   # what stood here when the button was pressed: the press counts for that one only
    st.session_state[seen_key] = new_time.code_of(kind, row)
    with st.container(border=True, key=f"pick_card_{'rtl_' if rtl else ''}{key}", gap="small"):
        st.markdown(f"##### {_say(language, f'title_{kind}', a=row['architect'])}")
        st.markdown(_say(language, f"now{late}", when=_when(row, language)))
        day = clock = None
        if days:
            words = time_picker.WORDS[language]
            day = st.pills(words["day"], list(days), default=next(iter(days)), required=True, width="stretch", key=f"pick_day_{key}",
                           format_func=lambda d: time_picker.leaf(d, language), disabled=busy)
            clock = st.pills(words["time"], days.get(day) or [], width="stretch", key=f"pick_time_{key}_{day}", format_func=lambda t: cards.in_order(t.lstrip("0")), disabled=busy)
        st.caption(_say(language, "none" if not days else "moves" if how == "moves" else f"asks{late}", a=row["architect"]))
        with st.container(horizontal=True, vertical_alignment="center", key=f"pick_foot_{key}"):   # what is chosen, beside the button that saves it
            chosen = plain(friendly_time.appointment(day, clock, language)) if day and clock else ""
            st.markdown(f"**{cards.in_order(chosen) if rtl else chosen}**" if chosen else f":gray[{WORDS[language]['choose']}]" if days else "\u00a0", width="stretch")
            if back and st.button(WORDS[language]["back"], key=f"new_time_back_{key}", icon=":material/arrow_back:", disabled=busy):
                st.session_state.pop(OPEN, None)
                st.rerun()
            if days and st.button(WORDS[language][f"go_{how}"], type="primary", key=f"pick_go_{key}", disabled=busy or not (day and clock)):
                _save(place, new_time.ASK_OF[kind], one, language, message, keep, seen, once=f"{day} {clock}", date_text=day, time=clock)


def _press(step: str, one: tuple[str, dict], name: str, sent: dict) -> dict | None:
    """The save, once for one press. The key stays until the press is over: a second click, or a page that was cut off right after the save,
    comes with the same key, and then the records say what was saved. None: it is not clear whether it was saved."""
    ss, result = st.session_state, None
    for _ in range(2):
        key = ss.setdefault(name, once_only.new_key())
        try:
            result = mcp_link.run_step(step, sent, key=key)
        except mcp_link.ServerDown:
            return None
        if not result.get("already_done"):
            break
        result = new_time.saved_already(step, _id(one), sent.get("date_text", ""), sent.get("time", ""))
        ss.pop(name, None)
        if result:
            break   # else an older press left the key there, and it was taken back or moved since then: this one is new
    ss.pop(name, None)
    return result


def _save(place: str, step: str, one: tuple[str, dict], language: str, message: dict | None, keep, seen: str, once: str, **args) -> None:
    """The person's press: the same tool as in the chat, then the page again. It counts for what stood on the screen (seen) and for nothing
    else."""
    ss, row = st.session_state, one[1]
    ss.pop(OPEN, None)
    ss.pop("new_time_free", None)
    result = _press(step, one, f"new_time_key_{step}_{_id(one)}_{once}", {"architect": row["architect"], **args, "via": "button", "seen": seen})
    if result is not None and result.get("ok"):
        event = {"name": step, "args": args, "result": result}
        if message is not None:   # it stays under its answer, also when the saved chat is opened again
            message[SAID] = [*(message.get(SAID) or []), event]
            if keep:
                keep()
        else:
            st.toast(plain(new_time.line(event, language)), icon=":material/check_circle:", duration="long")
    else:
        said = WORDS[language]["unclear"] if result is None else plain((visit_time.line if step == new_time.VISIT_ASK else new_time.line)({"name": step, "result": result}, language)
                                                                       or result.get("error", ""))
        ss[f"{TOLD}_{place}"] = markup.isolate_english(said) if language == "urdu_script" else said
    st.rerun()
