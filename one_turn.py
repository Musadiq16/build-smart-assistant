# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
One message of a homeowner and its answer, the same for every door: the page (app.py) and Slack (slack_bot.py).

No Streamlit and no Slack here. Until 26 December 2026 all of this stood in app.py; it moved here, unchanged, so that a rule
or a word that is changed once is changed for both doors.

    open_card(chat)                    the Yes card that waits under the last answer
    take(chat, prompt, card)           the person's message goes into the chat, with private numbers hidden
    answer(chat, prompt, taken, ...)   the agent answers; an error becomes a plain sentence; the next Yes card is decided
    forget(chat)                       the yes to Forget me
    card_rows, check_line              the words of a waiting card, and the small line under a reply

chat is anything with .history (what Gemini sees), .messages (what the person sees), .chat_id and .limit_key: the session of
the page, or slack_bot.Chat. The person is the login of this run (accounts.current()).
"""
import time
from dataclasses import dataclass

import accounts
import activity
import agent
import chat_store
import drawing_words   # the drawings on the Yes card
import drawings
import visit_time   # another time for a site visit on the Yes card
import new_time   # 31 December 2026: another time that the homeowner asks for
import error_path
import friendly_time
import guard_rails
import learning
import markup
import message_schema
import once_only
import project_facts   # the names of cities in Urdu letters
import updates

LANGUAGE_INDEX = {"english": 0, "roman_urdu": 1, "urdu_script": 2}   # the three languages, in the order of every tuple of words

# Rule 2, shows it is working: what each step is doing, in plain words. Phase 9c: in the person's language
# (English, Roman Urdu, Urdu script), like the card and "What I did".
TOOL_LABELS = {
    "find_architects_search": ("Looking for architects", "Architects dhoond raha hoon",
                               "آرکیٹیکٹس تلاش کر رہا ہوں"),
    "find_architects_free_times": ("Checking free consultation slots", "Consultation ke free auqaat dekh raha hoon",
                                   "مشاورت کے خالی اوقات دیکھ رہا ہوں"),
    "find_architects_portfolio": ("Opening the portfolio", "Portfolio khol raha hoon", "پورٹ فولیو کھول رہا ہوں"),
    "consultation_book": ("Preparing the booking", "Booking tayyar kar raha hoon", "بکنگ تیار کر رہا ہوں"),
    "consultation_list": ("Checking your consultations", "Aap ki consultations dekh raha hoon",
                          "آپ کی مشاورتیں دیکھ رہا ہوں"),
    "consultation_ask_confirmation": ("Looking for the meeting to confirm", "Tasdeeq wali meeting dekh raha hoon",
                                      "تصدیق والی ملاقات دیکھ رہا ہوں"),
    "hiring_send_request": ("Preparing the hire request", "Hire request tayyar kar raha hoon",
                            "ہائر کی درخواست تیار کر رہا ہوں"),
    "hiring_show_agreement": ("Opening your agreement", "Aap ka agreement khol raha hoon",
                              "آپ کا معاہدہ کھول رہا ہوں"),
    "hiring_decide": ("Recording your decision", "Aap ka faisla save kar raha hoon",
                      "آپ کا فیصلہ محفوظ کر رہا ہوں"),
    "hiring_list": ("Checking your hire requests", "Aap ki hire requests dekh raha hoon",
                    "آپ کی ہائر کی درخواستیں دیکھ رہا ہوں"),
    "hiring_status": ("Going through all your records", "Aap ke saare records dekh raha hoon", "آپ کے تمام ریکارڈ دیکھ رہا ہوں"),
    "site_visit_request": ("Preparing the site visit request", "Site visit ki request tayyar kar raha hoon",
                           "سائٹ وزٹ کی درخواست تیار کر رہا ہوں"),
    "site_visit_list": ("Opening your site visits and reports", "Site visits aur reports khol raha hoon",
                        "سائٹ وزٹ اور رپورٹس کھول رہا ہوں"),
    "site_visit_drawings": ("Opening your drawings", "Aap ki drawings khol raha hoon", "آپ کی ڈرائنگز کھول رہا ہوں"),
    "site_visit_ask_drawing": ("Preparing your message to the architect", "Architect ke liye aap ka paigham tayyar kar raha hoon",
                               "آرکیٹیکٹ کے لیے آپ کا پیغام تیار کر رہا ہوں"),
    "site_visit_drawing_changes": ("Making the list of changes", "Tabdeeliyon ki list bana raha hoon", "تبدیلیوں کی فہرست بنا رہا ہوں"),
    "site_visit_approve_drawing": ("Preparing your approval", "Aap ki manzoori tayyar kar raha hoon", "آپ کی منظوری تیار کر رہا ہوں"),
    "site_visit_accept_time": ("Checking the suggested time", "Diya hua waqt check kar raha hoon", "دیا ہوا وقت چیک کر رہا ہوں"),
    "site_visit_another_time": ("Checking your new date", "Aap ki nayi tareekh check kar raha hoon", "آپ کی نئی تاریخ چیک کر رہا ہوں"),
    "site_visit_cancel_request": ("Finding your site visit request", "Aap ki site visit request dhoond raha hoon", "آپ کی سائٹ وزٹ کی درخواست تلاش کر رہا ہوں"),
    "consultation_another_time": ("Checking the new time", "Naya waqt check kar raha hoon", "نیا وقت چیک کر رہا ہوں"),   # new_time.py
    "consultation_keep_time": ("Looking for your request", "Aap ki darkhwast dekh raha hoon", "آپ کی درخواست دیکھ رہا ہوں"),
    "site_visit_keep_time": ("Looking for your request", "Aap ki darkhwast dekh raha hoon", "آپ کی درخواست دیکھ رہا ہوں"),
    "rules_and_fees": ("Searching the Build Smart rulebook", "Build Smart rulebook mein dhoond raha hoon",
                       "بلڈ سمارٹ کی رول بک میں تلاش کر رہا ہوں"),
}
OTHER_TOOL_LABEL = ("Working on a step", "Ek qadam par kaam kar raha hoon", "ایک مرحلے پر کام کر رہا ہوں")
STATUS = {   # phase 9c: the running words of a turn's model calls, in the person's language (live_steps.py)
    "reading": ("Reading your message...", "Aap ka paigham parh raha hoon...", "آپ کا پیغام پڑھ رہا ہوں..."),
    "calling": ("Calling Gemini...", "Gemini ko call kar raha hoon...", "جیمنائی کو کال کر رہا ہوں..."),   # 31 December 2026
    "writing": ("Writing and checking the reply...", "Jawab likh kar check kar raha hoon...",
                "جواب لکھ کر جانچ رہا ہوں..."),
}
WRITES_TO = {
    "consultation_book": "consultations.csv",
    "consultation_ask_confirmation": "notifications.csv",
    "hiring_send_request": "hire_requests.csv",
    "hiring_decide": "agreements.csv",
    "site_visit_request": "site_visits.csv",
    "site_visit_ask_drawing": "drawing_requests.csv",   # 27 December 2026, drawings.py
    "site_visit_drawing_changes": "drawings.csv",
    "site_visit_approve_drawing": "drawings.csv",
    **dict.fromkeys(visit_time.STEPS, "site_visits.csv"),
    **dict.fromkeys(new_time.STEPS, new_time.FILE),
}

# Rule 4, asks before acting (phase 6, UX1): the card in the person's language, with a friendly date.
CARD_TITLE = {
    "english": "Waiting for your OK",
    "roman_urdu": "Aap ki manzoori ka intezar",
    "urdu_script": "آپ کی منظوری کا انتظار",
}
CARD_END = {
    "english": "Nothing is saved until you say yes.",
    "roman_urdu": "Jab tak aap haan nahi kahenge, kuch save nahi hoga.",
    "urdu_script": "جب تک آپ ہاں نہیں کہیں گے، کچھ محفوظ نہیں ہو گا۔",
}
# 29 December 2026: after the yes the same rows stand in the answer, with a green tick. Sent: the architect answers. The rest is done.
DONE_SENT = ("consultation_book", "consultation_ask_confirmation", "hiring_send_request", "site_visit_request", "site_visit_ask_drawing",
             "site_visit_drawing_changes", visit_time.ANOTHER, new_time.ASK)
DONE_TITLE = {"english": ("Sent to the architect", "Saved"), "roman_urdu": ("Architect ko bhej diya gaya", "Save ho gaya"),
              "urdu_script": ("آرکیٹیکٹ کو بھیج دیا گیا", "محفوظ ہو گیا")}
DONE_NOTE = {"english": "The answer will show at the top of your chat.", "roman_urdu": "Jawab aap ki chat ke upar nazar aaye ga.",
             "urdu_script": "جواب آپ کی چیٹ کے اوپر نظر آئے گا۔"}
# UI part 1: one row per fact on the card; the labels in English, Roman Urdu and Urdu script.
CARD_ROWS = {
    "request": ("Request", "Request", "درخواست"),
    "architect": ("Architect", "Architect", "آرکیٹیکٹ"),
    "consultation": ("Consultation", "Consultation", "مشاورت"),   # the date row also says what kind of request it is
    "visit": ("Site visit", "Site visit", "سائٹ وزٹ"),
    "hours": ("Duration", "Duration", "دورانیہ"),
    "project": ("Project", "Project", "پروجیکٹ"),
    "purpose": ("Purpose", "Maqsad", "مقصد"),
    "message": ("Message", "Paigham", "پیغام"),
    "notes": ("Notes", "Notes", "نوٹس"),
    "asks_for": ("Asks for", "Kya chahiye", "کیا چاہیے"),   # the drawings
    "words": ("Your words", "Aap ke alfaaz", "آپ کے الفاظ"),
    "drawing": ("Drawing", "Drawing", "ڈرائنگ"),
    "changes": ("Changes", "Tabdeeliyan", "تبدیلیاں"),
    "approve": ("Approve", "Approve", "منظوری"),
    "stage": ("Stage", "Stage", "مرحلہ"),
    "starts": ("What starts", "Agla qadam", "اگلا قدم"),
    "good_to_know": ("Good to know", "Yaad rahe", "یاد رہے"),
    "new_date": ("New date", "Nayi tareekh", "نئی تاریخ"),   # another time for a site visit
    "suggested_time": ("Suggested time", "Diya hua waqt", "دیا ہوا وقت"),
    "instead_of": ("Instead of", "Is ke bajaye", "اس کے بجائے"),
    "new_time": ("New time", "Naya waqt", "نیا وقت"),   # another time that the homeowner asks for (new_time.py)
    "stays": ("Until they agree", "Jab tak woh haan na karein", "جب تک وہ ہاں نہ کریں"),
    "old_time": ("Stays on", "Yehi waqt rahe ga", "یہی وقت رہے گا"),
    "not_any_more": ("Not any more", "Ab nahi", "اب نہیں"),
    "their_note": ("Their note", "Un ka note", "ان کا نوٹ"),
    "for": ("For", "Kis ke liye", "کس کے لیے"),
    "number": ("Number", "Number", "نمبر"),   # what was saved, on the card after the yes
}
ASK_CONFIRMATION = ("Ask the architect to confirm that the meeting was held", "Architect se poochna ke meeting ho chuki hai",
                    "آرکیٹیکٹ سے تصدیق مانگنا کہ ملاقات ہو چکی ہے")   # class of 24 December 2026 (meeting_held.py)

CANCEL_VISIT = ("Cancel this site visit request", "Yeh site visit request cancel karna", "یہ سائٹ وزٹ کی درخواست منسوخ کرنا")

DRAWING_CARD = {   # the words on the three cards about a drawing (drawings.py)
    "asks_for": ("The drawing of stage {s}, {stage}", "Stage {s}, {stage}, ki drawing", "مرحلہ {s}، {stage}، کی ڈرائنگ"),
    "stage": ("{s} of 4, {stage}", "4 mein se {s}, {stage}", "4 میں سے {s}، {stage}"),
    "starts": ("{a} can send stage {n}, {next}.", "{a} stage {n}, {next}, bhej sakte hain.", "{a} مرحلہ {n}، {next}، بھیج سکتے ہیں۔"),
    "last": ("All four stages are done. The builder can work with these drawings.",
             "Charon stages mukammal. Builder in drawings se kaam kar sakta hai.", "چاروں مراحل مکمل۔ بلڈر ان ڈرائنگز سے کام کر سکتا ہے۔"),
    "good_to_know": ("If you change this stage later, it can cost extra. Your agreement says so in section 6.",
                     "Baad mein is stage mein tabdeeli ka kharcha alag ho sakta hai. Aap ke agreement ke section 6 mein likha hai.",
                     "بعد میں اس مرحلے میں تبدیلی کا خرچہ الگ ہو سکتا ہے۔ آپ کے معاہدے کے سیکشن 6 میں لکھا ہے۔"),
}

# Phase 8b: Forget me, in the three languages. A card first: nothing is deleted before the yes. No tool and no Gemini.
FORGET_ASK = {
    "english": "Do you want me to forget this chat? Nothing is deleted until you say yes.",
    "roman_urdu": "Kya aap chahte hain ke main yeh chat bhool jaoon? Jab tak aap haan nahi kahenge, kuch delete nahi hoga.",
    "urdu_script": "کیا آپ چاہتے ہیں کہ میں یہ چیٹ بھول جاؤں؟ جب تک آپ ہاں نہیں کہیں گے، کچھ حذف نہیں ہو گا۔",
}
FORGET_DONE = {   # bookings stay, and why; the only way to cancel that exists in this app: ask your architect
    "english": "Done. I forgot this chat, its waiting card and your thumbs up or down, and this is a new chat. Your bookings, "
               "requests, agreements and reports stay, because your architect is part of them. To cancel one, ask your "
               "architect. The team's activity log stays too (it cannot be edited), and so does its error list.",
    "roman_urdu": "Ho gaya. Maine yeh chat, is ka intezar karta card aur aap ki thumbs up ya down bhula di, aur yeh nayi chat hai. "
                  "Aap ki bookings, requests, agreements aur reports rehti hain, kyunke aap ka architect un ka hissa hai. Kisi ko "
                  "cancel karne ke liye apne architect se kahein. Team ka activity log (jo badla nahi ja sakta) aur errors ki "
                  "list bhi rehti hain.",
    "urdu_script": "ہو گیا۔ میں نے یہ چیٹ، اس کا انتظار کرتا کارڈ اور آپ کے تھمز اپ یا ڈاؤن بھلا دیے، اور یہ نئی چیٹ ہے۔ آپ کی بکنگز، "
                   "درخواستیں، معاہدے اور رپورٹیں رہتی ہیں، کیونکہ آپ کا آرکیٹیکٹ ان کا حصہ ہے۔ کسی کو منسوخ کرنے کے لیے اپنے "
                   "آرکیٹیکٹ سے کہیں۔ ٹیم کا ایکٹیویٹی لاگ (جو بدلا نہیں جا سکتا) اور غلطیوں کی فہرست بھی رہتی ہیں۔",
}
FORGET_KEPT = {
    "english": "OK. Nothing was deleted, and your chat is still here.",
    "roman_urdu": "Theek hai. Kuch delete nahi hua, aur aap ki chat yahin hai.",
    "urdu_script": "ٹھیک ہے۔ کچھ حذف نہیں ہوا، اور آپ کی چیٹ یہیں ہے۔",
}

# Rule 5, fails kindly.
BUSY = {
    "english": "I could not answer just now. Please try again in a minute.",
    "roman_urdu": "Main abhi jawab nahi de saka. Ek minute baad dobara koshish karein.",
    "urdu_script": "میں ابھی جواب نہیں دے سکا۔ ایک منٹ بعد دوبارہ کوشش کریں۔",
}
DAILY_LIMIT = {
    "english": "The free limit for today is used up, so I could not answer. Please try again tomorrow.",
    "roman_urdu": "Aaj ki free limit khatam ho gayi hai, is liye main jawab nahi de saka. Kal dobara koshish karein.",
    "urdu_script": "آج کی مفت حد ختم ہو گئی ہے، اس لیے میں جواب نہیں دے سکا۔ کل دوبارہ کوشش کریں۔",
}
NO_NETWORK = {  # phase 5, part 3: no connection to Gemini at all (the server's connection, not the homeowner's)
    "english": "I could not answer because of a connection problem. Please try again in a minute.",
    "roman_urdu": "Connection ki kharabi ki wajah se main jawab nahi de saka. Ek minute baad dobara koshish karein.",
    "urdu_script": "کنکشن کی خرابی کی وجہ سے میں جواب نہیں دے سکا۔ ایک منٹ بعد دوبارہ کوشش کریں۔",
}
NO_CREDIT = {  # phase 9c: HTTP 402, the prepaid credit is used up
    "english": "I cannot answer right now, because the prepaid credit is used up. The Build Smart team needs to add "
               "credit.",
    "roman_urdu": "Main abhi jawab nahi de sakta, kyunke prepaid credit khatam ho gaya hai. Build Smart team "
                  "ko credit add karna hoga.",
    "urdu_script": "میں ابھی جواب نہیں دے سکتا، کیونکہ پیشگی کریڈٹ ختم ہو گیا ہے۔ بلڈ سمارٹ ٹیم کو کریڈٹ "
                   "شامل کرنا ہوگا۔",
}
PROBLEM = {  # version 6: an error that is not Gemini being busy, for example a bug
    "english": "Something went wrong on our side, so I could not finish. The team can see what happened.",
    "roman_urdu": "Hamari taraf kuch ghalat ho gaya, is liye main kaam poora nahi kar saka. Team dekh sakti hai ke kya hua.",
    "urdu_script": "ہماری طرف کچھ غلط ہو گیا، اس لیے میں کام پورا نہیں کر سکا۔ ٹیم دیکھ سکتی ہے کہ کیا ہوا۔",
}
NOTHING_WRITTEN = {
    "english": "Nothing was saved.",
    "roman_urdu": "Kuch bhi save nahi hua.",
    "urdu_script": "کچھ بھی محفوظ نہیں ہوا۔",
}
NOT_CLEAR = {   # the tool server gave no answer to a request that saves, also not when it was asked again
    "english": "It is not clear whether your request was saved. Please look at your requests first, before you send it again.",
    "roman_urdu": "Abhi wazeh nahi ke aap ki request save hui ya nahi. Dobara bhejne se pehle apni requests dekh lein.",
    "urdu_script": "ابھی واضح نہیں کہ آپ کی درخواست محفوظ ہوئی یا نہیں۔ دوبارہ بھیجنے سے پہلے اپنی درخواستیں دیکھ لیں۔",
}
SAVED_ANYWAY = {
    "english": "Your request was saved before the error.",
    "roman_urdu": "Aap ki request error se pehle save ho gayi thi.",
    "urdu_script": "آپ کی درخواست غلطی سے پہلے محفوظ ہو گئی تھی۔",
}
SEE_STEPS = {   # only where the steps stay on the screen (the page)
    "english": " See \"What I did\" below.",
    "roman_urdu": " Neeche \"Maine kya kiya\" dekhein.",
    "urdu_script": " نیچے \"میں نے کیا کیا\" دیکھیں۔",
}
TRY_AGAIN = {"english": "Try again", "roman_urdu": "Dobara koshish karein", "urdu_script": "دوبارہ کوشش کریں"}   # under BUSY and NO_NETWORK
PDF_TITLE = {   # a PDF on its card, and the title of the window in which it opens
    "agreement": {"english": "Agreement {name}", "roman_urdu": "Agreement {name}", "urdu_script": "معاہدہ {name}"},
    "report": {"english": "Site visit report, {name}", "roman_urdu": "Site visit report, {name}", "urdu_script": "سائٹ وزٹ رپورٹ، {name}"},
}
EMPTY = {
    "english": "Sorry, I could not answer that. Please try again in simpler words.",
    "roman_urdu": "Maazrat, main is ka jawab nahi de saka. Aasaan alfaaz mein dobara poochein.",
    "urdu_script": "معذرت، میں اس کا جواب نہیں دے سکا۔ آسان الفاظ میں دوبارہ پوچھیں۔",
}


def card_language(language) -> str:
    """The three languages of the screen; a message with no clear language ("unknown") gets English."""
    return language if language in CARD_TITLE else "english"


def friendly_when(date_text, time_text, language: str, shown=markup.screen_text) -> str:
    """
    Phase 6 (UX1): 'Wed, 2 Dec at 10:00 AM', 'Budh, 2 Dec, 10:00 AM' or 'بدھ، 2 دسمبر، 10:00 AM'. The year only
    when it is not this year. A date or time the code cannot read is shown as typed (escaped).
    """
    return friendly_time.appointment(date_text, time_text, language, unread=shown)


def card_rows(pending: dict, language: str = "english", shown=markup.screen_text) -> list[tuple[str, str]]:
    """
    The waiting action as (label, value) rows, so the person knows exactly what they approve: the values the Yes saves
    (pending["args"] and the city the code will save) and the signed-in name, never Gemini's words. Phase 6 (UX1): in the
    person's language, with a friendly date ("Wed, 2 Dec at 10:00 AM"). Names and free text are shown as typed: shown escapes
    them for the page; Slack has marks of its own (slack_text.py).
    """
    raw, name = pending.get("args") or {}, pending.get("tool")
    language = card_language(language)
    a = {key: shown(value) for key, value in raw.items() if value is not None}   # phase 5: shown as typed
    city = pending.get("city") or ""   # phase 9a: the architect's city, as saved; on an Urdu card in Urdu letters
    city = shown(project_facts.CITY_IN_URDU.get(city, city) if language == "urdu_script" else city)
    me = accounts.current()   # phase 9b: the card names the signed-in person, never a name from Gemini
    architect = a.get("architect") or shown((pending.get("drawing_card") or pending.get("visit_card") or pending.get("time_card") or {}).get("architect") or "")
    if city and name in ("consultation_book", "hiring_send_request"):   # phase 9a (P24): the card names the city
        architect = f"{architect}{'،' if language == 'urdu_script' else ','} {city}"
    rows = [("architect", architect)]
    if name == "consultation_ask_confirmation":
        met = pending.get("meeting") or {}
        rows = [("request", ASK_CONFIRMATION[LANGUAGE_INDEX[language]]), *rows,
                ("consultation", friendly_when(met.get("date"), met.get("time"), language, shown))]
    if name in ("consultation_book", "site_visit_request"):
        kind = "consultation" if name == "consultation_book" else "visit"
        rows.append((kind, friendly_when(raw.get("date_text"), raw.get("time"), language, shown)))
    if name == "consultation_book":
        rows.append(("message", a.get("message", "")))
    if name == "hiring_send_request":
        note, place = a.get("project_note", ""), str(pending.get("project_city") or raw.get("project_city") or "")
        if place and place.casefold() not in str(raw.get("project_note") or "").casefold():   # the city once
            note = f"{note}, {shown(place)}"
        rows.append(("project", note))
    if name == "site_visit_request":
        rows.append(("hours", friendly_time.hours(raw.get("duration_hours"), language, shown)))
        rows.append(("purpose", a.get("purpose", "")))
        rows.append(("notes", a.get("notes", "")))   # a note that only repeats the purpose is gone (new_request.py)
    if pending.get("drawing_card"):
        rows = [*rows, *_drawing_rows(name, pending["drawing_card"], language, shown)]
    if pending.get("visit_card"):
        rows = _visit_rows(name, pending["visit_card"], rows, language, shown)
    if pending.get("time_card"):
        rows = _time_rows(name, pending["time_card"], rows, language, shown)
    if name not in WRITES_TO:   # an action added in tool_specs.py: its own inputs, so the person sees what the Yes saves
        rows += [(key, value) for key, value in a.items() if key != "architect"]
    rows.append(("for", shown(me.name) if me is not None else ""))
    n = LANGUAGE_INDEX[language]
    return [(CARD_ROWS[key][n] if key in CARD_ROWS else key.replace("_", " ").capitalize(), str(value))
            for key, value in rows if str(value).strip()]


def what_was_done(card: dict | None, events: list) -> dict | None:
    """The card whose yes this answer saved, with the number of its record; None for every other answer. The page keeps it with the message."""
    for event in events if card else ():
        result = event.get("result") or {}
        if event.get("name") == card.get("tool") and event["name"] in agent.WRITE_TOOLS and event["name"] != "hiring_decide" and result.get("ok"):
            return dict(card, number=str(result.get(agent.SAVED_WHAT.get(event["name"], ("",))[0]) or ""))
    return None


def done_words(done: dict, language: str) -> tuple[str, list, str]:
    """(title, rows, note) of the card with the tick."""
    language = card_language(language)
    sent, n = done.get("tool") in DONE_SENT, LANGUAGE_INDEX[language]
    skip = CARD_ROWS["good_to_know"][n]
    rows = [row for row in card_rows(done, language) if row[0] != skip]
    if done.get("number"):
        rows.append((CARD_ROWS["number"][n], markup.screen_text(done["number"])))
    return DONE_TITLE[language][0 if sent else 1], rows, DONE_NOTE[language] if sent else ""


def _drawing_rows(name: str, d: dict, language: str, shown) -> list[tuple[str, str]]:
    """What a Yes about a drawing sends or saves, from the record (drawings.py): never Gemini's words. The rows start with the architect."""
    n, stage = LANGUAGE_INDEX[language], int(d["stage"])
    words = {key: text[n] for key, text in DRAWING_CARD.items()}
    if name == "site_visit_ask_drawing":
        return [("asks_for", words["asks_for"].format(s=stage, stage=drawings.stage_name(stage, language))), ("words", shown(d["words"]))]
    named = drawing_words.VERSION[language].format(title=shown(d["title"]), v=d["version"])
    if name == "site_visit_drawing_changes":
        return [("drawing", named), ("changes", "\n".join(f"{k}. {shown(wish)}" for k, wish in enumerate(d["changes"], 1)))]
    following = drawings.stage_name(stage + 1, language)
    return [("approve", named), ("stage", words["stage"].format(s=stage, stage=drawings.stage_name(stage, language))),
            ("starts", words["starts"].format(a=shown(d["architect"]), n=stage + 1, next=following) if following else words["last"]),
            ("good_to_know", words["good_to_know"])]


def _visit_rows(name: str, v: dict, architect: list, language: str, shown) -> list[tuple[str, str]]:
    """What a Yes about a suggested time saves, from the record (visit_time.py): the new time and the one it takes the place of."""
    n = LANGUAGE_INDEX[language]
    suggested, asked = (friendly_when(v.get(f"{at}date"), v.get(f"{at}time"), language, shown) if v.get(f"{at}date") else "" for at in ("", "asked_"))
    hours, purpose = ("hours", friendly_time.hours(v.get("duration_hours"), language, shown)), ("purpose", shown(v.get("purpose", "")))
    if name == visit_time.ANOTHER:
        return [*architect, ("new_date", friendly_when(v["new_date"], v["new_time"], language, shown)), ("instead_of", suggested), hours, purpose]
    if name == visit_time.CANCEL:
        return [("request", CANCEL_VISIT[n]), *architect, ("visit", suggested), purpose]
    return [*architect, ("suggested_time", suggested), ("instead_of", asked), hours, purpose, ("their_note", shown(v.get("note", "")))]


def _time_rows(name: str, v: dict, architect: list, language: str, shown) -> list[tuple[str, str]]:
    """What a Yes about another time saves, from the record (new_time.py): the time they want, and the one that stays until the architect agrees."""
    old, new = (friendly_when(v.get(f"{at}date"), v.get(f"{at}time"), language, shown) for at in ("", "new_"))
    kind = "consultation" if v.get("kind") == new_time.MEETING else "visit"
    if name in (new_time.KEEP, new_time.VISIT_KEEP):
        return [*architect, (kind, old), ("not_any_more", new)]
    length = [("hours", friendly_time.hours(v.get("duration_hours"), language, shown)), ("purpose", shown(v.get("purpose", "")))] if kind == "visit" else []
    return [*architect, ("new_time", new), ("instead_of" if v.get("how") == "moves" else "stays", old), *length]


# Phase 9c (P19 and the visible reply check): the small line under each answer says what the reply check did and where the
# answer came from. It says checked, never that the answer is right. Fixed app messages (goodbye, errors, limits) have none.
CHECKED = {"english": "Checked before showing", "roman_urdu": "Dikhane se pehle check kiya gaya",
           "urdu_script": "دکھانے سے پہلے جانچا گیا"}
CHECK_STATE = {
    "one": {"english": "one sentence was fixed", "roman_urdu": "ek jumla theek kiya gaya",
            "urdu_script": "ایک جملہ درست کیا گیا"},
    "fixed": {"english": "{n} sentences were fixed", "roman_urdu": "{n} jumle theek kiye gaye",
              "urdu_script": "{n} جملے درست کیے گئے"},
    "rewritten": {"english": "the first draft was written again", "roman_urdu": "pehla draft dobara likha gaya",
                  "urdu_script": "پہلا مسودہ دوبارہ لکھا گیا"},
    "safe": {"english": "a draft did not pass, so this safe reply was shown",
             "roman_urdu": "draft pass nahi hua, is liye yeh mehfooz jawab dikhaya gaya",
             "urdu_script": "مسودہ پاس نہیں ہوا، اس لیے یہ محفوظ جواب دکھایا گیا"},
}
CHECK_FROM = {"english": ("From {}", " and "), "roman_urdu": ("{} se", " aur "), "urdu_script": ("{} سے", " اور ")}
CHECK_SOURCE = {
    "rulebook": {"english": ("the Build Smart rulebook ({n} section)", "the Build Smart rulebook ({n} sections)"),
                 "roman_urdu": ("Build Smart rulebook ({n} hissa)", "Build Smart rulebook ({n} hisse)"),
                 "urdu_script": ("بلڈ سمارٹ کی رول بک ({n} حصہ)", "بلڈ سمارٹ کی رول بک ({n} حصے)")},
    "records": {"english": "your records", "roman_urdu": "aap ke records", "urdu_script": "آپ کے ریکارڈ"},
    "architects": {"english": "the architect list", "roman_urdu": "architects ki list",
                   "urdu_script": "آرکیٹیکٹس کی فہرست"},
    "assistant": {"english": "the assistant's rules", "roman_urdu": "assistant ke qawaid",
                  "urdu_script": "اسسٹنٹ کے قواعد"},
}


def check_line(check: dict, language: str, short: bool = False) -> str:
    """'Checked before showing: one sentence was fixed · From the architect list', in the person's language. short: on the page, where the
    fixed sentences stand in What I did: beside an amount such words only make a person wonder (design review, 30 December 2026)."""
    text = CHECKED[language]
    state, fixed = check.get("state"), int(check.get("fixed") or 0)
    key = ("one" if fixed == 1 else "fixed") if state == "fixed" else state
    if key in CHECK_STATE and not (short and state in ("fixed", "rewritten")):
        text += ": " + CHECK_STATE[key][language].format(n=fixed)
    names = []
    for kind, n in check.get("source") or []:
        words = CHECK_SOURCE[kind][language]
        names.append(words if isinstance(words, str) else words[n != 1].format(n=n))
    if names:
        frame, joined = CHECK_FROM[language]
        source = frame.format(joined.join(names))
        text += " · " + source[0].upper() + source[1:]
    return text


def save_safely(action, *args) -> bool:
    """Learning files never break the chat (Rule 5): a file open in Excel only skips the save."""
    try:
        action(*args)
        return True
    except OSError:
        return False


# ---------- one message and its answer ----------
@dataclass
class Taken:
    """What the answer to one message needs (take)."""
    kept: str            # the message as it is shown and kept, with private numbers hidden
    language: str        # agent.reply_language
    card: dict | None    # the Yes card that waited under the last answer
    news: str            # what architects did on this person's records since their last message here
    newest: int          # the number of their newest notice


def open_card(chat) -> dict | None:
    """The Yes card on the screen: it goes with the person's next message (phase 9c, P11)."""
    last = chat.messages[-1] if chat.messages else None
    card = (last or {}).get("pending")
    if card and card.get("tool") == "forget_me":
        last["pending"] = None   # phase 8b: a new message answers the Forget me card with "not now"; nothing was deleted
        card = last.get("card_before")
    return card


def take(chat, prompt: str, card: dict | None) -> Taken:
    """The person's message goes into the chat."""
    language = agent.reply_language(prompt, chat.history)
    # Version 6: a key typed by mistake is not shown again on the screen (screen recordings).
    # Phase 8a (guards): a phone, CNIC or card number is hidden the same way, on the screen and in what is kept
    # for the rating and the lessons (agent.chat_turn hides it before Gemini sees the message).
    kept = guard_rails.redact(message_schema.mask(prompt), language)
    # What architects did on this person's records since their last message here. The number of their newest notice is kept
    # with each answer, so it also works when the saved chat is opened again.
    mark = next((m["notice_mark"] for m in reversed(chat.messages) if isinstance(m.get("notice_mark"), int)), None)
    news, newest = updates.news_since(accounts.current(), mark)
    chat.messages.append({"role": "user", "text": kept})
    return Taken(kept, language, card, news, newest)


# The project owner's idea (28 December 2026): when nobody is in the city the person named, a small notice says where the
# architects are now, and that more cities follow. The page shows it at the top of the screen, Slack as a small line.
CITIES_NOW = {
    "english": "**For now, our architects are in:** {cities}. Step by step, architects from more cities and countries will join.",
    "roman_urdu": "**Filhaal hamare architects in shehron mein hain:** {cities}. Aahista aahista aur shehron aur mulkon ke architects bhi "
                  "shamil honge.",
    "urdu_script": "**فی الحال ہمارے آرکیٹیکٹس ان شہروں میں ہیں:** {cities}۔ آہستہ آہستہ مزید شہروں اور ملکوں کے آرکیٹیکٹس بھی شامل ہوں گے۔",
}
CITY_WORDS = {"english": (", ", " and ", "{n} more"), "roman_urdu": (", ", " aur ", "{n} mazeed"), "urdu_script": ("، ", " اور ", "{n} مزید")}
CITIES_NAMED = 8   # in one small notice


def city_notice(message: dict, shown=markup.screen_text) -> str:
    """The small notice of a reply whose last search found nobody in the city. "" for every other reply."""
    searches = [e.get("result") or {} for e in message.get("events") or [] if e.get("name") == "find_architects_search"]
    cities = (searches[-1].get("cities_with_architects") or []) if searches else []
    if not cities:
        return ""
    language = card_language(message.get("language"))
    comma, last, more = CITY_WORDS[language]
    names = [shown(project_facts.CITY_IN_URDU.get(city, city) if language == "urdu_script" else city) for city in cities]
    if len(names) > CITIES_NAMED + 1:
        names[CITIES_NAMED:] = [more.format(n=len(names) - CITIES_NAMED)]
    return CITIES_NOW[language].format(cities=last.join([comma.join(names[:-1]), names[-1]]) if len(names) > 1 else names[0])


def answer(chat, prompt: str, taken: Taken, client, show_steps, pressed: bool = False, steps_stay: bool = True) -> dict:
    """
    Send one message to the agent and keep the answer, with what it did. client: a function that gives the Gemini client.
    show_steps(events): the live steps of this door, an object with tool, told, tools_done and finish (live_steps.Live); not asked
    for a goodbye. pressed: a button of the Yes card sent the message. steps_stay: the person can read the steps afterwards.
    """
    language, card = taken.language, taken.card
    message = {"role": "assistant", "events": [], "notes": [], "language": language}
    failed = False
    goodbye = agent.goodbye_reply(prompt)
    if goodbye:
        message["text"] = goodbye
    else:
        message["prompt"] = taken.kept  # for 👍 / 👎 (version 4)
        started = time.time()
        # Rule 2, UI part 1: each real step shows while it happens, in the person's language (live_steps.py).
        n = LANGUAGE_INDEX[card_language(language)]
        steps = show_steps(message["events"])
        # Review fix B10: each browser session sets its own places for the agent's notes. A retry shows as a step.
        watched = agent.turn_watch_to.set(steps.told)
        notes_here = agent.notice_to.set(lambda text: None)
        # Phase 9a (P27): once the tools of a round have run, their steps get their ticks
        writing_here = agent.tools_done_to.set(steps.tools_done)
        before = len(chat.history)
        message["schema"] = {}
        try:
            reply = agent.chat_turn(client(), chat.history, prompt, show_tools=False,
                                    events=message["events"], guard_log=message["notes"], confirm_writes=True,
                                    on_tool=lambda name, args: steps.tool(TOOL_LABELS.get(name, OTHER_TOOL_LABEL)[n]),
                                    schema_result=message["schema"], session_key=chat.limit_key,
                                    chat_ref=chat_store.label(chat.chat_id), card=card, pressed=pressed, news=taken.news)
            message["text"] = reply.strip() or EMPTY[language]
            if reply.strip() and agent.last_check.get():   # phase 9c: what the reply check did, under the reply
                message["check"] = agent.last_check.get()
            if message["schema"].get("ok") is False or message["schema"].get("limit"):   # stopped before Gemini
                message.pop("prompt", None)  # nothing to rate: Gemini did not answer
            # Version 4: every lock that had to step in is a lesson for the team.
            save_safely(learning.add_lock_lessons, taken.kept, message["text"], message["notes"],
                        message["events"], "", chat_store.label(chat.chat_id))
            save_safely(learning.count_turn)   # phase 13d: the turns of the day, to work out the rate of problems
        except Exception as error:  # Rule 5: a plain message, and the chat goes on
            failed = True
            del chat.history[before:]
            wrote = agent.wrote_something(message["events"])
            # Version 6, the error path: name the error, record it, say whether anything was saved.
            kind = error_path.classify(error)
            first = {"daily_limit": DAILY_LIMIT, "gemini_busy": BUSY, "no_network": NO_NETWORK,
                     "no_credit": NO_CREDIT}.get(kind, PROBLEM)[language]
            message["text"] = first + " " + (SAVED_ANYWAY[language] + (SEE_STEPS[language] if steps_stay else "") if wrote
                                             else (NOT_CLEAR if getattr(error, "unclear", False) else NOTHING_WRITTEN)[language])
            error_id = error_path.record(kind, str(error), "The homeowner was told: " + message["text"],
                                         saved=wrote, message=taken.kept,
                                         details=error_path.details_of(error))
            # Phase 9b (F13): an error's text can quote a key or password; it is masked first
            message["notes"].append(f"Error for the developer: {error_path.mask(error)}")
            if error_id:
                message["notes"].append(f"Error for the developer: recorded as {error_id} ({kind}) "
                                        "in learning/errors.csv")
            message.pop("prompt", None)  # no 👍 / 👎 on an error message
            message["again"] = kind in ("gemini_busy", "no_network") and not wrote and not getattr(error, "unclear", False)
        except BaseException:   # something ended this run in the middle: no half turn stays in Gemini's memory
            del chat.history[before:]
            raise
        finally:
            agent.tools_done_to.reset(writing_here)
            agent.notice_to.reset(notes_here)
            agent.turn_watch_to.reset(watched)
        message["steps"] = steps.finish(failed, message.get("check"))
        # A call that a lock in the app stopped never reached the server.
        message["server"] = any(not event.get("lock") for event in message["events"])
        if len(chat.history) > before:   # a message that failed or was refused did not bring Gemini the news
            message["notice_mark"] = taken.newest
        message["seconds"] = time.time() - started
    # Phase 9b (F7), 9c (P11): the card under the latest answer is the one the confirm lock will use. A new proposal
    # replaces it, a No closes it, a question keeps it (it shows all its details again).
    late = []   # a card that went, although the server had already saved its Yes before it stopped
    message["pending"] = agent.next_card(card, message["events"], prompt, failed, chat_store.label(chat.chat_id), told=late,
                                         language=card_language(language))
    if late:
        message["text"] = "\n\n".join([message["text"], *late])
    chat.messages.append(message)
    return message


def forget_question(chat, language: str, card: dict | None, prompt: str | None = None) -> dict:
    """The question before a chat is forgotten (phase 8b), after the person's words or the button. No Gemini, nothing deleted yet."""
    if prompt:
        chat.messages.append({"role": "user", "text": guard_rails.redact(message_schema.mask(prompt), language)})
    message = {"role": "assistant", "text": FORGET_ASK[language], "language": language, "events": [], "notes": [],
               "pending": {"tool": "forget_me", "args": {}}, "card_before": card}
    chat.messages.append(message)
    return message


def forget(chat, close_card=lambda message, ref: None) -> str:
    """
    The yes to Forget me: this chat's file, its waiting card and its thumbs and lessons are deleted. Returns the words for the
    person (what stays and why); the caller starts a new chat. close_card: what else is open under a message (the page).
    """
    last = chat.messages[-1] if chat.messages else {}
    language = card_language(last.get("language"))
    card = last.get("card_before")   # phase 9c (P11): a Yes card that waited before the question
    ref, old_id = chat_store.label(chat.chat_id), chat.chat_id
    late = card and once_only.cancel(card.get("once_key"), card.get("tool", ""), ref, card.get("args"))
    for message in chat.messages:
        close_card(message, ref)
    gone = chat_store.delete(old_id)
    removed = learning.forget_chat(ref)
    guard_rails.log_block("forget me", guard_rails.chat_label(chat.limit_key),
                          f"chat file {'removed' if gone else 'not found'}, {removed['feedback']} thumbs, "
                          f"{removed['lessons']} lessons removed, {removed['shared']} shared kept")
    activity.record("forget_me", kind="other", record_id="", label="Forgot a chat (the person asked)")
    return FORGET_DONE[language] + (" " + agent.already_done(late, language)["message"] if late else "")
