# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
The Accept and Reject buttons under an agreement in the homeowner chat.

Under the PDF button of the answer that shows an agreement: Accept and Reject while it waits for the homeowner, then a card
that asks once (for a rejection with one of four fixed reasons), then one line with the result. No Gemini here, and nothing
is saved before the Yes of the card.

This file only draws. In every run agent.button_check reads the record and says whether it can be decided now, and the Yes
goes through agent.decide_with_button: the same lock and the same tool as a typed "I accept". The saved chat never says that
a message has buttons, so an agreement that is decided has none, also in an older message, after a rerun or in a reopened
chat. An open card is kept with its message (message["deciding"]), like the Yes card of a booking.
"""
import streamlit as st

import accounts
import agent
import cards
import chat_store
import markup
import notices
import once_only
import reply_rules
import tools
import updates

CHOICES = ("accept", "reject")
WORDS = {
    "accept": {"english": "Accept", "roman_urdu": "Accept karein", "urdu_script": "قبول کریں"},
    "reject": {"english": "Reject", "roman_urdu": "Reject karein", "urdu_script": "مسترد کریں"},
    "title": {"english": "The agreement waits for your answer", "roman_urdu": "Agreement aap ke jawab ka intezar kar raha hai",
              "urdu_script": "معاہدہ آپ کے جواب کا منتظر ہے"},
    # UI part 1: the card's title and its rows; the architect, the cost and the timeline of the record are the rows.
    "title_accept": {"english": "Accept this agreement?", "roman_urdu": "Kya yeh agreement accept karna hai?",
                     "urdu_script": "کیا یہ معاہدہ قبول کرنا ہے؟"},
    "row_architect": {"english": "Architect", "roman_urdu": "Architect", "urdu_script": "آرکیٹیکٹ"},
    "row_cost": {"english": "Final cost", "roman_urdu": "Final cost", "urdu_script": "حتمی لاگت"},
    "row_timeline": {"english": "Timeline", "roman_urdu": "Muddat", "urdu_script": "مدت"},
    "cost": {"english": "{cost} PKR", "roman_urdu": "{cost} PKR", "urdu_script": "{cost} روپے"},
    "ask_reject": {"english": "Why are you rejecting this agreement?", "roman_urdu": "Aap yeh agreement kyun reject kar rahe hain?",
                   "urdu_script": "آپ یہ معاہدہ کیوں مسترد کر رہے ہیں؟"},
    "choose": {"english": "Choose a reason.", "roman_urdu": "Ek wajah chunein.", "urdu_script": "ایک وجہ چنیں۔"},   # until then the Yes is gray
    "yes_accept": {"english": "Yes, accept this agreement", "roman_urdu": "Haan, yeh agreement accept karein",
                   "urdu_script": "جی ہاں، یہ معاہدہ قبول کریں"},
    "yes_reject": {"english": "Yes, reject this agreement", "roman_urdu": "Haan, yeh agreement reject karein",
                   "urdu_script": "جی ہاں، یہ معاہدہ مسترد کریں"},
    "back": {"english": "Go back", "roman_urdu": "Wapas jayein", "urdu_script": "واپس جائیں"},
}
# The four reasons as the homeowner reads them; updates.REASONS has the words the architect reads. Only the key is saved.
REASONS = {
    "price": {"english": "The price is above my budget", "roman_urdu": "Qeemat mere budget se zyada hai",
              "urdu_script": "قیمت میرے بجٹ سے زیادہ ہے"},
    "timeline": {"english": "The timeline is too long", "roman_urdu": "Muddat bohat lambi hai",
                 "urdu_script": "مدت بہت لمبی ہے"},
    "personal": {"english": "A personal reason", "roman_urdu": "Zaati wajah", "urdu_script": "ذاتی وجہ"},
    "other": {"english": "Another reason", "roman_urdu": "Koi aur wajah", "urdu_script": "کوئی اور وجہ"},
}
# The result, from the records. Each sentence shows only when it is true: the project when it is in projects.csv, the notice
# when it was written.
RESULT = {
    "accepted": {
        "english": ("You accepted agreement {aid}.", "Your project has started.", "{architect} gets an update."),
        "roman_urdu": ("Aap ne agreement {aid} accept kar liya.", "Aap ka project shuru ho gaya hai.",
                       "{architect} ko update mil jayegi."),
        "urdu_script": ("آپ نے معاہدہ {aid} قبول کر لیا۔", "آپ کا پروجیکٹ شروع ہو گیا ہے۔",
                        "{architect} کو اطلاع مل جائے گی۔")},
    "rejected": {
        "english": ("You rejected agreement {aid}.", "No project was started.",
                    "{architect} gets an update and can send you a new agreement."),
        "roman_urdu": ("Aap ne agreement {aid} reject kar diya.", "Koi project shuru nahi hua.",
                       "{architect} ko update mil jayegi. Un ki taraf se naya agreement aa sakta hai."),
        "urdu_script": ("آپ نے معاہدہ {aid} مسترد کر دیا۔", "کوئی پروجیکٹ شروع نہیں ہوا۔",
                        "{architect} کو اطلاع مل جائے گی۔ ان کی طرف سے نیا معاہدہ آ سکتا ہے۔")},
}
# Why a click changed nothing: the words of agent.button_check and agent.decide_with_button.
REFUSED = {
    "accepted": {"english": "This agreement was already accepted. Nothing was changed.",
                 "roman_urdu": "Yeh agreement pehle hi accept ho chuka hai. Kuch nahi badla.",
                 "urdu_script": "یہ معاہدہ پہلے ہی قبول ہو چکا ہے۔ کچھ نہیں بدلا۔"},
    "rejected": {"english": "This agreement was already rejected. Nothing was changed.",
                 "roman_urdu": "Yeh agreement pehle hi reject ho chuka hai. Kuch nahi badla.",
                 "urdu_script": "یہ معاہدہ پہلے ہی مسترد ہو چکا ہے۔ کچھ نہیں بدلا۔"},
    "read_again": {"english": "Please open the agreement again and read it first. Nothing was saved.",
                   "roman_urdu": "Pehle agreement dobara khol kar parhein. Kuch save nahi hua.",
                   "urdu_script": "پہلے معاہدہ دوبارہ کھول کر پڑھیں۔ کچھ محفوظ نہیں ہوا۔"},
    "none": {"english": "This agreement is not in your records. Nothing was saved.",
             "roman_urdu": "Yeh agreement aap ke record mein nahi hai. Kuch save nahi hua.",
             "urdu_script": "یہ معاہدہ آپ کے ریکارڈ میں نہیں ہے۔ کچھ محفوظ نہیں ہوا۔"},
    "closed": {"english": "This question was already closed. Nothing was saved.",
               "roman_urdu": "Yeh sawal pehle hi band ho chuka hai. Kuch save nahi hua.",
               "urdu_script": "یہ سوال پہلے ہی بند ہو چکا ہے۔ کچھ محفوظ نہیں ہوا۔"},
    "failed": {"english": "Your decision could not be saved. Please try again in a moment.",
               "roman_urdu": "Aap ka faisla save nahi ho saka. Thori der baad dobara koshish karein.",
               "urdu_script": "آپ کا فیصلہ محفوظ نہیں ہو سکا۔ تھوڑی دیر بعد دوبارہ کوشش کریں۔"},
    "unclear": {"english": "It is not clear yet whether your decision was saved. Please open this agreement again in a moment.",
                "roman_urdu": "Abhi wazeh nahi ke aap ka faisla save hua ya nahi. Thori der baad yeh agreement dobara kholein.",
                "urdu_script": "ابھی واضح نہیں کہ آپ کا فیصلہ محفوظ ہوا یا نہیں۔ تھوڑی دیر بعد یہ معاہدہ دوبارہ کھولیں۔"},
}


def filled(text: str, **values) -> str:
    """The words with their values shown as typed, and the English parts of an Urdu line kept in order."""
    return markup.isolate_english(text.format(**{key: markup.screen_text(value) for key, value in values.items()}))


def shown_agreement(message: dict) -> dict:
    """The one agreement this answer showed as waiting for a decision, as the tool gave it, or {}. An answer that showed
    several has no buttons: they could belong to either one."""
    views = {}
    for event in message.get("events") or []:
        result = event.get("result") or {}
        view = result.get("agreement") if event.get("name") == "hiring_show_agreement" and result.get("ok") else None
        if isinstance(view, dict) and view.get("status") == tools.AGREEMENT_STATUS["sent"]:
            views[view.get("agreement_id")] = view
    return next(iter(views.values())) if len(views) == 1 else {}


def result_line(record: dict, language: str) -> str:
    """What was decided, from the records: the agreement, its project and the notice to the architect."""
    decided, project, notice = RESULT[record["status"]][language]
    aid = record["agreement_id"]
    pid = next((p["project_id"] for p in tools.read_rows("projects.csv") if p.get("agreement_id") == aid), "")
    told = any(row.get("event") == f"agreement_{record['status']}" and updates.values_of(row).get("aid") == aid
               for row in updates.feed(accounts.current()))
    parts = [decided] + ([project] if pid or record["status"] == "rejected" else []) + ([notice] if told else [])
    return filled(" ".join(parts), aid=aid, pid=pid, architect=record["architect"])


def close_card(message: dict, chat_ref: str) -> None:
    """The open card of this answer goes: its Yes saves nothing any more. A decision that was already saved stays, and the
    result line under the answer says so."""
    card = message.pop("deciding", None) or {}
    if card.get("once_key"):
        once_only.cancel(card["once_key"], "hiring_decide", chat_ref, {
            "architect": shown_agreement(message).get("architect", ""), "decision": card.get("choice"), "via": "button",
            "reason": st.session_state.get(f"agreement_why_{card['once_key']}") or ""})


def _facts(record: dict, language: str) -> list[tuple[str, str]]:
    """The rows of a card: the architect, the cost and the timeline, as they are in the record."""
    timeline = (reply_rules._timeline(record["timeline"], language, dict.fromkeys(updates.LANGUAGES, "{t}"))
                or record["timeline"])
    cost = tools.number(record, "final_cost_pkr", "agreements.csv", whole=True)
    return [(WORDS["row_architect"][language], markup.screen_text(record["architect"])),
            (WORDS["row_cost"][language], filled(WORDS["cost"][language], cost=f"{cost:,}")),
            (WORDS["row_timeline"][language], markup.screen_text(timeline))]


def place(number: int, messages: list):
    """The card on which the PDF of an answer and its two buttons are drawn: with the facts, while the agreement waits and no question is
    open. None: they stand on the page as before (29 December 2026)."""
    message = messages[number]
    shown = shown_agreement(message)
    if not shown or message.get("deciding") or any(shown_agreement(m).get("agreement_id") == shown["agreement_id"] for m in messages[number + 1:]):
        return None
    record, problem = agent.button_check(shown, st.session_state.history + agent.shown_on_screen(message))
    if problem:
        return None
    language = message.get("language") if message.get("language") in updates.LANGUAGES else "english"
    return cards.fact_card(f"agreement{number}", WORDS["title"][language], _facts(record, language), rtl=language == "urdu_script")


def show(number: int, messages: list, card_end: dict, save, busy: bool = False) -> None:
    """
    What belongs under the answer `number`, below its PDF button: the two buttons, the open card, or the result. Only the
    newest answer that shows an agreement has them. card_end: "Nothing is saved until you say yes." in the three languages.
    save: keeps the chat (app.persist). busy: an answer is being written in this run, and a click now would cut it off, so the buttons are grey.
    """
    message, ss = messages[number], st.session_state
    shown = shown_agreement(message)
    if not shown or any(shown_agreement(later).get("agreement_id") == shown["agreement_id"] for later in messages[number + 1:]):
        return
    language = message.get("language") if message.get("language") in updates.LANGUAGES else "english"
    keys = {name: f"agreement_{name}{number}" for name in ("accept", "reject", "yes", "back")}
    record, problem = agent.button_check(shown, ss.history + agent.shown_on_screen(message))
    # Why the last click here changed nothing: a Yes that was refused, or a button of an old screen that is gone now.
    refused = ss.pop(f"agreement_refused{number}", "")
    if problem and any(ss.get(key) for key in keys.values()):
        refused = problem
    if refused:
        notices.warning(REFUSED[refused][language])
    if problem:   # nothing to decide here any more: no buttons and no card
        message.pop("deciding", None)
        if problem in RESULT:
            (notices.success if problem == "accepted" else notices.info)(result_line(record, language))
        return
    card = message.get("deciding") or {}
    if card.get("choice") not in CHOICES or not card.get("once_key"):
        left, right = st.columns(2, wrap=False)   # side by side and the same width, also on a phone
        accept = left.button(WORDS["accept"][language], key=keys["accept"], type="primary", icon=":material/check:",
                             width="stretch", disabled=busy)
        reject = right.button(WORDS["reject"][language], key=keys["reject"], icon=":material/close:", width="stretch",
                              disabled=busy)
        if accept or reject:
            message["deciding"] = {"choice": "accept" if accept else "reject", "once_key": once_only.new_key()}
            save()
            st.rerun()
        return
    _card(number, message, shown, record, language, keys, card_end, save, busy)


def _card(number: int, message: dict, shown: dict, record: dict, language: str, keys: dict, card_end: dict, save,
          busy: bool) -> None:
    """The card of one choice, with the values of the record. Its Yes is the only place that saves a decision."""
    ss, card = st.session_state, message["deciding"]
    choice, once_key, reason, rows = card["choice"], card["once_key"], None, _facts(record, language)

    def reasons():   # inside the card, above its two buttons
        return st.radio(WORDS["ask_reject"][language], list(REASONS), index=None, key=f"agreement_why_{once_key}",
                        format_func=lambda key: REASONS[key][language], label_visibility="collapsed", disabled=busy)

    title = WORDS["title_accept" if choice == "accept" else "ask_reject"][language]
    chosen = ss.get(f"agreement_why_{once_key}") in REASONS
    note = card_end[language] if choice == "accept" or chosen else f"**{WORDS['choose'][language]}** {card_end[language]}"
    reason, left, right = cards.decision_card(f"agreement{number}", title, rows, note,
                                              rtl=language == "urdu_script", extra=reasons if choice == "reject" else None)
    ready = choice == "accept" or reason in REASONS
    yes = left.button(filled(WORDS[f"yes_{choice}"][language], architect=record["architect"]), key=keys["yes"], type="primary",
                      icon=":material/check:", width="stretch", wrap=True, disabled=busy or not ready)
    back = right.button(WORDS["back"][language], key=keys["back"], icon=":material/arrow_back:", width="stretch", disabled=busy)
    if yes and ready:
        me, history, chat_ref = accounts.current(), ss.history + agent.shown_on_screen(message), chat_store.label(ss.chat_id)
        if not any(isinstance(m.get("notice_mark"), int) for m in ss.messages):   # a chat saved before the marks: from here on
            message["notice_mark"] = updates.news_since(me, None)[1]
        problem = agent.decide_with_button(shown, choice, reason or "", once_key, history, chat_ref)
        message.pop("deciding", None)
        if problem:
            ss[f"agreement_refused{number}"] = problem
        save()
        st.rerun()
    if back:
        close_card(message, chat_store.label(ss.chat_id))   # a Yes in another tab saves nothing now
        save()
        st.rerun()
