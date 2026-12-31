# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Build Smart AI Assistant: the Streamlit screen.

    uv run streamlit run app.py --server.address 127.0.0.1

The same agent as agent.py (same tools, same locks), as a chat page in the browser.
It follows the five UX rules from class:
  1. Examples to start     five cards when the chat is empty, one per tool, with example questions to click
  2. Shows it is working   a status line while Gemini thinks and each tool runs
  3. Shows what it did     under every answer: each step in plain words (phase 6: the tools, inputs and
                           results are in the admin panel's Chat steps tab)
  4. Asks before acting    a booking, hire request or site visit request waits for your OK, on a card in
                           your language (phase 6)
  5. Fails kindly          a busy Gemini or a missing key gets a plain message; nothing breaks

Version 4: under every answer the homeowner can press 👍 or 👎 (with one of four reasons and their own words, both optional).
A 👎, and every reply a lock in code had to fix, is saved as a lesson in learning/. The admin sees the open problems in Health,
Feedback, and the team repairs the cause (improve.py asks a question again); the assistant never changes its own rules.

Version 5: the side panel switches to the architect side (architect_page.py, no AI), where a
person plays the architect: accepts or rejects requests, sends the agreement and writes the
site visit report. The demo date moves the app's date on, to show time rules live (the
meeting is over, 48 hours without a reply, the day of the visit).

Version 6: every message is checked against a fixed schema before Gemini sees it
(message_schema.py), and every error follows one path (error_path.py): it is named, recorded
in learning/errors.csv and handled, and the homeowner always hears whether anything was saved.
"What I did" shows the schema check, and the side panel shows the errors and the error path.

Version 7: a site visit request reaches the architect in two places, the architect side of the app
and an email with Approve and Reject buttons (email_approval.py). The buttons open this same app
with ?approval=... in the address, and the page asks the architect to confirm.

Version 8: questions about Build Smart's rules are answered from the rulebook (rag.py, RAG).
Under such an answer, "From the Build Smart rulebook" shows the sections it was written from and
where each rule comes from, and the side panel can try a rulebook search without the chat.

Version 9: free slots are made from each architect's working hours for the next 30 days, a
time that is not free gets its reason and the nearest free times, the architect presses
"Meeting held" after the meeting so hiring opens, and the demo story moves to today on the
first start (tools.prepare_demo). The example buttons take their dates from the data.

Phase 7a-3: the start screen shows five cards, one per tool: its name, one line, its example buttons and a
tooltip in three languages. "What I did" uses the same group names.

Phase 7a-4: six of the example buttons only start a task (agent.START_REQUESTS), so the agent asks before it acts.
A portfolio answer has a card with two files, the full portfolio and the quick summary (portfolio_ui.py).

Phase 6 (review findings UX1 and UX2): the waiting card is in the person's language with a friendly date,
"What I did" is plain words in that language, each line of a reply has its own direction (a fixed style rule, no
HTML around any text), and the developer parts (tool JSON, schema check, version text, rulebook search) moved to
the admin panel. Every success, info, warning and error goes through notices.py, one icon per kind.

Phase 8b: the chat survives a refresh and a restart. The page link holds the chat's random id (?chat=...); after every
turn the chat is saved in data/chats/ (chat_store.py) with its waiting Yes card, and opened again from the link. A Yes
card can be used once (once_only.py). "Delete this chat" (a button in the Account menu; the words "forget me" in the chat do the same) deletes this chat.
"""
import functools
import os
import re
import threading
import time
from types import SimpleNamespace

# A host runs in UTC and the people are in Pakistan (UTC+5, no summer time): from here on "now" and "today" are Pakistan's.
# Before our own modules are imported. A fixed rule, not "Asia/Karachi": where the time zone files are missing that name
# stays UTC without a word. Windows has no tzset; the laptop keeps its own clock.
if hasattr(time, "tzset"):
    os.environ["TZ"] = "PKT-5"
    time.tzset()

import streamlit as st  # noqa: E402

import settings  # noqa: E402

# On Streamlit Cloud the key comes from the app's Secrets box, not from .env.
# Phase 9b (F2): every setting named in .env.example (settings.SETTING_NAMES: the key, the admin password, the
# approval secret, the app address, the email settings, the limits and the rest), in one place. A value already in
# the environment wins; the .env file is read later (agent.py), so a name in both the secrets and .env takes the
# secret. Before the other modules are imported, because some read their setting when they load (GEMINI_MODEL).
try:
    settings.copy_from_streamlit(st.secrets)
except Exception:  # no secrets file on this computer: the settings come from .env
    pass


import access  # noqa: E402
import activity  # noqa: E402
import admin_page  # noqa: E402
import agent  # noqa: E402
import agreement_ui  # noqa: E402  (Accept and Reject under an agreement)
import visit_time_ui  # noqa: E402  (27 December 2026: the answer to a time the architect suggested)
import new_time_ui  # noqa: E402  (31 December 2026: another time that the homeowner asks for)
import architect_cards  # noqa: E402  (29 December 2026: a list of architects as cards)
import architect_page  # noqa: E402
import card_look  # noqa: E402  (29 December 2026: the look of all cards)
import cards  # noqa: E402  (UI part 1: the decision card)
import chat_store  # noqa: E402  (phase 8b: the saved chat, Forget me)
import conduct_ui  # noqa: E402  (27 December 2026: Report a problem)
import drawing_ui  # noqa: E402  (27 December 2026: the architect's drawings)
import drawings  # noqa: E402
import friendly_time  # noqa: E402  (dates and times as people say them, on the screen only)
import invite  # noqa: E402  (28 December 2026: the access code of the online copy)
import language as languages  # noqa: E402
import learning  # noqa: E402
import limits  # noqa: E402
import live_steps  # noqa: E402  (UI part 1: the live steps and "What I did")
import markup   # noqa: E402  (phase 5, part 3: stored text is shown as typed, never as Markdown)
import mcp_link  # noqa: E402  (26 December 2026: our own MCP server, started by this app)
import notices   # noqa: E402  (phase 6: one style for messages)
import one_turn  # noqa: E402  (one message and its answer, shared with Slack)
import open_update   # class of 24 December 2026: Open on an update
import page_words  # noqa: E402  (27 December 2026: the language switch of the homeowner's page)
import pdf_window  # noqa: E402  (a PDF in a large window)
import portfolio_fetch   # noqa: E402  (27 December 2026: the online copy brings the 15 portfolio PDFs)
import portfolio_store   # noqa: E402  (the architects' portfolio files)
import portfolio_ui   # noqa: E402  (the portfolio card: full portfolio and quick summary)
import start_cards  # noqa: E402  (29 December 2026: the start cards know the person's own project)
import status_ui  # noqa: E402  (30 December 2026: the card under the answer about the status)
import project_steps  # noqa: E402  (UI part 2: Your project, its style)
import rag  # noqa: E402
import slack_bot  # noqa: E402  (26 December 2026: the same assistant in Slack, started by this app)
import slack_ui  # noqa: E402
import time_picker  # noqa: E402  (29 December 2026: free days and times as buttons)
import tools  # noqa: E402
import updates  # noqa: E402
import updates_ui  # noqa: E402  (phase 9b-2: the notices: New updates, the sidebar Updates list, toasts)

from one_turn import CARD_END, LANGUAGE_INDEX, card_language  # noqa: E402  (used all over this file)
from page_words import say  # noqa: E402  (27 December 2026: the page in the language the person chose)

MODES = ["🏠 Homeowner chat", "📐 Architect side (demo)", "🛠️ Admin panel"]   # the values of the screen switch in the side panel
# UI task: the admin's tables need a wide page; the other screens and the admin's login form keep the narrow one. It is decided
# here, once and before anything is drawn: a second call further down would make the page jump on every click.
admin_is_in = st.session_state.get("mode") == MODES[2] and "admin" in st.session_state.get(access.SLOTS, {})
st.set_page_config(page_title=updates_ui.tab_name(), page_icon="🏠", layout="wide" if admin_is_in else "centered")
updates_ui.forget_old_boxes()   # the self-refreshing boxes of the page before may not draw into this one

# Review fix B10: the demo date belongs to this browser session only. It is set again at the start of
# every run, because each run has its own thread. Other sessions keep their own date.
tools.set_session_day(st.session_state.get("demo_day"))
activity.set_where("chat")   # phase 4: where this session's actions come from (changed below per screen)

# Version 9: on the first start the demo moves to today (and on a new day, if nobody used it since),
# and the architects' free slots are made for the next 30 days from their working hours.
if st.session_state.get("demo_ready") != tools.today().isoformat():
    tools.prepare_demo()
    st.session_state["demo_ready"] = tools.today().isoformat()

# Version 7: a button in the email to the architect opens the app with ?approval=... in the
# address. That page needs no Gemini and no side panel: it shows the request and asks to confirm.
if st.query_params.get("approval"):
    activity.set_where("email link")
    architect_page.show_approval(st.query_params.get("approval"))
    st.stop()

# Rule 1, examples to start (phase 7a-3): one card per tool, in three languages (English, Roman Urdu, Urdu script).
# The key is the tool's name and is never shown. {accept} and {reject} are filled in from DECISION_WORDS_SHOWN.
# An example with no question here takes it from card_examples: the date from the data, or the short start request.
START_CARDS = [
    {"key": "find_architects", "name": ("Find an architect", "Architect dhoondein", "آرکیٹیکٹ تلاش کریں"),
     "line": ("Search by city, budget or plot size, see who is free, and look at past work.",
              "Shehar, budget ya plot ke hisaab se dhoondein, dekhein kaun free hai, aur pichhla kaam dekhein.",
              "شہر، بجٹ یا پلاٹ کے حساب سے تلاش کریں، دیکھیں کون فارغ ہے، اور پچھلا کام دیکھیں۔"),
     "tip": ("Search the Build Smart architects by city, specialty, rate per sq ft or plot size, with a fee "
             "estimate. See who is free for a consultation in the next 30 days. Open an architect's portfolio, "
             "also for one kind of project, like a house or a shop.",
             "Build Smart ke architects ko shehar, specialty, fee per sq ft ya plot size se dhoondein, fee ke "
             "andaze ke saath. Dekhein agle 30 din mein consultation ke liye kaun free hai. Kisi architect ka "
             "portfolio kholein, kisi ek qism ke kaam ke liye bhi, jaise ghar ya dukaan.",
             "بلڈ سمارٹ کے آرکیٹیکٹس کو شہر، مہارت، فی مربع فٹ فیس یا پلاٹ کے سائز سے تلاش کریں، فیس کے اندازے کے "
             "ساتھ۔ دیکھیں اگلے 30 دن میں مشاورت کے لیے کون فارغ ہے۔ کسی آرکیٹیکٹ کا پورٹ فولیو کھولیں، کسی ایک "
             "قسم کے کام کے لیے بھی، جیسے گھر یا دکان۔"),
     "examples": [("Find an architect", ""), ("Who is free?", ""), ("See a portfolio", "")]},
    {"key": "consultation", "name": ("Consultations", "Consultations", "مشاورتیں"),
     "line": ("Book a meeting with an architect and see your bookings.",
              "Architect ke saath meeting book karein aur apni bookings dekhein.",
              "آرکیٹیکٹ کے ساتھ ملاقات بک کریں اور اپنی بکنگز دیکھیں۔"),
     "tip": ("Book a one-hour consultation with an architect, up to 30 days ahead, in their working hours (no "
             "Sunday). If a time is not free, I say why and offer the nearest free times. I save the booking only "
             "after your yes, then the architect accepts or rejects it. Ask any time for your consultations and "
             "the next step.",
             "Architect ke saath ek ghante ki consultation book karein, 30 din aage tak, un ke kaam ke auqaat mein "
             "(Itwaar nahi). Agar waqt free na ho to main wajah bataunga aur qareeb tareen free auqaat dunga. "
             "Booking sirf aap ki haan ke baad save hoti hai, phir architect use accept ya reject karta hai. Kabhi "
             "bhi apni consultations aur agla qadam poochein.",
             "آرکیٹیکٹ کے ساتھ ایک گھنٹے کی مشاورت بک کریں، 30 دن آگے تک، ان کے کام کے اوقات میں (اتوار نہیں)۔ اگر "
             "وقت فارغ نہ ہو تو میں وجہ بتاؤں گا اور قریب ترین فارغ اوقات دوں گا۔ بکنگ صرف آپ کی ہاں کے بعد محفوظ "
             "ہوتی ہے، پھر آرکیٹیکٹ اسے قبول یا مسترد کرتا ہے۔ کبھی بھی اپنی مشاورتیں اور اگلا قدم پوچھیں۔"),
     "examples": [("Book a consultation", ""), ("My consultations", "I want to see my consultations.")]},
    {"key": "hiring", "name": ("Hiring and agreement", "Hiring aur agreement", "ہائرنگ اور معاہدہ"),
     "line": ("After your meeting, hire the architect, then accept or reject the agreement.",
              "Meeting ke baad architect ko hire karein, phir agreement accept ya reject karein.",
              "ملاقات کے بعد آرکیٹیکٹ کو ہائر کریں، پھر معاہدہ قبول یا مسترد کریں۔"),
     "tip": ("Hiring opens after the architect accepted your consultation and the meeting took place. Send a hire "
             "request (saved only after your yes) and see your hire requests. When the architect sends the "
             "agreement, read it here or as a PDF and answer with the word {accept} or {reject}.",
             "Hiring tab khulti hai jab architect ne aap ki consultation accept ki ho aur meeting ho chuki ho. "
             "Hire request bhejein (sirf aap ki haan ke baad save hoti hai) aur apni hire requests dekhein. Jab "
             "architect agreement bheje, use yahan ya PDF mein parhein aur {accept} ya {reject} likh kar jawab dein.",
             "ہائرنگ تب کھلتی ہے جب آرکیٹیکٹ نے آپ کی مشاورت قبول کی ہو اور ملاقات ہو چکی ہو۔ ہائر کی درخواست "
             "بھیجیں (صرف آپ کی ہاں کے بعد محفوظ ہوتی ہے) اور اپنی ہائر کی درخواستیں دیکھیں۔ جب آرکیٹیکٹ معاہدہ "
             "بھیجے تو اسے یہاں یا PDF میں پڑھیں اور {accept} یا {reject} لکھ کر جواب دیں۔"),
     "examples": [("Hire an architect", ""), ("My agreement", "")]},
    {"key": "site_visit", "name": ("Site visits and drawings", "Site visits aur drawings", "سائٹ وزٹ اور ڈرائنگز"),
     "line": ("Ask your architect to visit your site, read the visit reports, and see the drawings.",
              "Apne architect se site visit ki request karein, visit reports parhein, aur drawings dekhein.",
              "اپنے آرکیٹیکٹ سے سائٹ وزٹ کی درخواست کریں، وزٹ کی رپورٹیں پڑھیں، اور ڈرائنگز دیکھیں۔"),
     "tip": ("For an active project: request a visit from your own architect (date, time, hours and purpose), saved "
             "only after your yes. Your architect approves or rejects it. See your visits and download the site "
             "visit reports (PDF). See the drawings your architect sends, stage by stage, then approve them or say what should "
             "change.",
             "Active project ke liye: apne architect se visit ki request karein (tareekh, waqt, ghante aur maqsad), "
             "sirf aap ki haan ke baad save hoti hai. Aap ka architect use approve ya reject karta hai. Apne visits "
             "dekhein aur site visit reports (PDF) download karein. Architect ki bheji hui drawings dekhein, phir approve "
             "karein ya batayein ke kya badalna hai.",
             "جاری پراجیکٹ کے لیے: اپنے آرکیٹیکٹ سے وزٹ کی درخواست کریں (تاریخ، وقت، گھنٹے اور مقصد)، صرف آپ کی ہاں "
             "کے بعد محفوظ ہوتی ہے۔ آپ کا آرکیٹیکٹ اسے منظور یا مسترد کرتا ہے۔ اپنے وزٹ دیکھیں اور سائٹ وزٹ کی "
             "رپورٹیں (PDF) ڈاؤن لوڈ کریں۔ آرکیٹیکٹ کی بھیجی ہوئی ڈرائنگز دیکھیں، پھر منظور کریں یا بتائیں کہ کیا بدلنا ہے۔"),
     "examples": [("Ask for a site visit", ""), ("Site visit report", ""), ("My drawings", "")]},
    {"key": "rules_and_fees", "name": ("Rules and fees", "Rules aur fees", "قواعد اور فیس"),
     "line": ("Ask how Build Smart works: hiring, agreements, site visits and fees.",
              "Poochein Build Smart kaise kaam karta hai: hiring, agreements, site visits aur fees.",
              "پوچھیں بلڈ سمارٹ کیسے کام کرتا ہے: ہائرنگ، معاہدے، سائٹ وزٹ اور فیس۔"),
     "tip": ("Answers come from the Build Smart rulebook, and the sections used are shown under the answer. Rates "
             "are per sq ft and can be negotiated with the architect. Architects' phone numbers and emails are never "
             "shared.",
             "Jawab Build Smart rulebook se aate hain, aur jo hisse istemaal hue woh jawab ke neeche dikhte hain. "
             "Fees per sq ft hai aur architect se tay ki ja sakti hai. Architects ke phone number aur email kabhi "
             "share nahi kiye jate.",
             "جواب بلڈ سمارٹ کی رول بک سے آتے ہیں، اور جو حصے استعمال ہوئے وہ جواب کے نیچے دکھائے جاتے ہیں۔ فیس فی "
             "مربع فٹ ہے اور آرکیٹیکٹ سے طے کی جا سکتی ہے۔ آرکیٹیکٹس کے فون نمبر اور ای میل کبھی شیئر نہیں کیے جاتے۔"),
     # Version 8: questions about the rules, answered from the Build Smart rulebook (RAG)
     "examples": [("How hiring works", "When can I hire an architect, and when does the agreement come?"),
                  ("Rules and fees", "Is a site visit free? And can you give me the architect's phone number?")]},
]
# The words the Hiring tooltip tells the person to write. The decision lock must accept each one (test_rules.py).
DECISION_WORDS_SHOWN = {
    "english": ("accept", "reject"),
    "roman_urdu": ("accept", "reject"),
    "urdu_script": ("قبول", "مسترد"),
}
RLI, PDI = "\u2067", "\u2069"   # right-to-left isolate: a tooltip has no key, so the style rule cannot reach it


MONTH_NAMES = ["January", "February", "March", "April", "May", "June", "July", "August",
               "September", "October", "November", "December"]


def day_text(d) -> str:
    """'16 December' or '16 دسمبر': from the date itself, never from the computer's language setting."""
    names = friendly_time.URDU_MONTHS if page_language() == "urdu_script" else MONTH_NAMES
    return f"{d.day} {names[d.month - 1]}"


def next_weekday():
    """The day after the app's today; Saturday and Sunday move to the next Monday."""
    nxt = tools.today() + tools.timedelta(days=1)
    while nxt.weekday() >= 5:
        nxt += tools.timedelta(days=1)
    return nxt


def card_examples() -> list[dict]:
    """
    Version 9, phase 7a-3: the cards with their example questions fitting today's demo: "Who is free?" asks about the
    next weekday. Phase 7a-4: the other buttons without a question here only start a task (agent.START_REQUESTS).
    """
    chosen, day = languages.chosen.get(), day_text(next_weekday())
    from_data = {"Who is free?": f"Who is free at 10 AM on {day}?", **agent.START_REQUESTS}
    if chosen:   # the language switch: the button sends its question in that language
        from_data.update({label: text.format(day=day) for label, text in EXAMPLES_IN.get(chosen, {}).items()}, **agent.START_IN.get(chosen, {}))
    return [{**card, "examples": [(label, from_data.get(label, text)) for label, text in card["examples"]]}
            for card in START_CARDS]


def card_tooltip(card: dict) -> str:
    """
    Everything the card covers, one paragraph per language: English, Roman Urdu, Urdu script. The English line is
    already on the card; the other two languages start with theirs. The Urdu paragraph is marked right to left.
    With a chosen language only that one, without the line, which is on the card.
    """
    parts, chosen = [], languages.chosen.get()
    if chosen:
        accept, reject = DECISION_WORDS_SHOWN[chosen]
        tip = card["tip"][LANGUAGE_INDEX[chosen]].format(accept=accept, reject=reject)
        return RLI + markup.isolate_english(tip) + PDI if chosen == "urdu_script" else tip
    for n, language in enumerate(("english", "roman_urdu", "urdu_script")):
        accept, reject = DECISION_WORDS_SHOWN[language]
        line = f"{card['line'][n]} " if n else ""
        parts.append(f"**{card['name'][n]}**: {line}{card['tip'][n].format(accept=accept, reject=reject)}")
    parts[2] = RLI + markup.isolate_english(parts[2]) + PDI
    return "\n\n".join(parts)


# The examples that no start request holds (agent.START_IN), for a chosen language. In Auto a button sends what it says, in English.
EXAMPLES_IN = {
    "roman_urdu": {"Who is free?": "{day} ko subah 10 baje kaun free hai?", "My consultations": "Mujhe meri consultations dikhayein.",
                   "How hiring works": "Architect ko kab hire kar sakte hain? Agreement kab aata hai?",
                   "Rules and fees": "Kya site visit free hai? Aur kya aap mujhe architect ka phone number de sakte hain?"},
    "urdu_script": {"Who is free?": "{day} کو صبح 10 بجے کون فارغ ہے؟", "My consultations": "مجھے میری مشاورتیں دکھائیں۔",
                    "How hiring works": "آرکیٹیکٹ کو کب ہائر کر سکتے ہیں؟ معاہدہ کب آتا ہے؟",
                    "Rules and fees": "کیا سائٹ وزٹ مفت ہے؟ اور کیا آپ مجھے آرکیٹیکٹ کا فون نمبر دے سکتے ہیں؟"},
}


def page_language() -> str:
    """The language of the page's own labels: the chosen one, else English, as before the switch."""
    return languages.chosen.get() or "english"


# Rule 4, asks before acting: the two answers, in the person's language.
CONFIRM = {
    "english": ("Yes, go ahead", "No, change something"),
    "roman_urdu": ("Haan, kar dein", "Nahi, kuch badalna hai"),
    "urdu_script": ("جی ہاں، کر دیں", "نہیں، کچھ بدلنا ہے"),
}
# Phase 8b: Forget me. A card first (nothing is deleted before the yes), in the three languages. No tool and no Gemini.
FORGET_CARD = {
    "english": "Delete this chat, its waiting card, and the thumbs up or down you gave in it, and start a new chat.",
    "roman_urdu": "Is chat ko, is ke intezar karte card ko, aur is mein di gayi thumbs up ya down ko delete karein, aur nayi chat shuru karein.",
    "urdu_script": "اس چیٹ کو، اس کے انتظار کرتے کارڈ کو، اور اس میں دیے گئے تھمز اپ یا ڈاؤن کو حذف کریں، اور نئی چیٹ شروع کریں۔",
}
FORGET_BUTTONS = {
    "english": ("Yes, forget me", "No, keep my chat"),
    "roman_urdu": ("Haan, mujhe bhool jao", "Nahi, meri chat rakhein"),
    "urdu_script": ("جی ہاں، مجھے بھول جائیں", "نہیں، میری چیٹ رکھیں"),
}
SAVED_LINE = (   # the side panel line, in the chat's language: how long a chat is kept (the days come from the setting)
    "Your chat is kept for {days} days. Only you can open it, after you log in.",
    "Aap ki chat {days} din tak mehfooz rehti hai. Sirf aap ise khol sakte hain, login ke baad.",
    "آپ کی چیٹ {days} دن تک محفوظ رہتی ہے۔ صرف آپ اسے لاگ اِن کے بعد کھول سکتے ہیں۔",
)
NOT_FOUND = (   # a link whose saved chat is missing, broken or older than the limit: a new chat, with this note
    "Your saved chat could not be opened (it may be older than {days} days), so this is a new chat.",
    "Aap ki save ki hui chat khul nahi saki (shayad {days} din se purani hai), is liye yeh nayi chat hai.",
    "آپ کی محفوظ کی ہوئی چیٹ نہیں کھل سکی (شاید {days} دن سے پرانی ہے)، اس لیے یہ نئی چیٹ ہے۔",
)


MY_CHATS = ("My chats", "Meri chats", "میری چیٹس")
MY_CHATS_PAGE = 10   # the chats at first, and each "Show older" adds this many
THIS_CHAT = ("this chat", "yeh chat", "یہ چیٹ")
NO_CHATS = ("Your chats of the last {days} days will be here.", "Aap ki pichle {days} din ki chats yahan hongi.",
            "آپ کی پچھلے {days} دن کی چیٹس یہاں ہوں گی۔")


FEEDBACK_SAVED = {
    "up": (":material/thumb_up:", "Thank you for the feedback."),
    "down": (":material/thumb_down:", "Thank you. The Build Smart team will look at this answer."),
}

CITY_NOTICE_SECONDS = 15   # the small notice on our cities stays this long, or until its cross is pressed
ANSWER_PATIENCE = 2 * limits.GEMINI_TURN_SECONDS   # how long a new run of the page waits for an answer that is being made

# One calm icon for each side of the chat. (Without one, Streamlit gives the user a red icon.)
AVATARS = {"user": ":material/person:", "assistant": ":material/home:"}

@st.cache_resource(show_spinner=False)   # it is made in the middle of a turn, and nothing may draw there by itself (ask)
def gemini_client():
    return agent.make_client()  # reads GEMINI_API_KEY; phase 9a (P27): with a time limit for each call


# Phase 6: right to left without HTML around any text. One fixed style rule (our own text, never a user's) makes every
# paragraph in a chat message and in the waiting card take the direction of its own first letter: an Urdu line reads
# right to left, an English or Roman Urdu line left to right, even in the same message. The containers are found by
# their keys (st-key-bidi_...), as Streamlit recommends for styling.
# Phase 9c: a list whose lines are Urdu script sits in a container keyed bidi_rtl_..., and its bullets go on the right.
# Phase 9b-2: the notice lists are bidi containers too. A toast has no key, so its paragraph is found by Streamlit's own
# test id (the one place): an Urdu toast is right to left, an English one stays left to right.
DIRECTION_STYLE = """<style>
/* UI part 1: the help "?" of a start card stays on the title line, also beside a long two-language title */
[class*="st-key-start_card_"] .stMarkdown p:has(.stTooltipIcon) { display: flex; align-items: center; gap: 0.25rem; font-size: 0.9rem; }
[class*="st-key-bidi_"] :is(p, li, h1, h2, h3, h4, h5, h6) { unicode-bidi: plaintext; text-align: start; }
[class*="st-key-bidi_rtl"] :is(ul, ol) { direction: rtl; }
[class*="st-key-bidi_rtl"] :is(ul, ol) > li { margin: 0.2em 1.2em 0.2em 0; padding: 0 0.3em 0 0; }
[class*="st-key-bidi_check_rtl"] p { direction: rtl; }
[data-testid="stToast"] p { unicode-bidi: plaintext; text-align: start; }
.st-key-tab_title { display: none; }
/* The Account menu keeps its width when something in it is opened (a long Urdu line made it as wide as the page) */
[data-testid="stPopoverBody"] { width: 21rem; max-width: calc(100vw - 1.5rem); }
/* The chosen day, time or language: Streamlit's blue on light blue is too pale to read well (3.5 to 1, now 6 to 1) */
button[data-variant][aria-checked="true"] p { color: #174EA6; }
[data-testid="stToastDynamicIcon"] { color: #1A73E8; }
/* a notice shows all its words: Streamlit cuts it after three lines, with an English "view more" */
[data-testid="stToastText"] { -webkit-line-clamp: unset !important; }
[data-testid="stToastViewButton"] { display: none !important; }
</style>"""


def urdu_list_line(line: str) -> bool:
    return bool(markup.LIST_MARK.match(line)) and bool(markup.URDU_SCRIPT.search(line))


def show_text(text: str, key: str = "text"):
    """
    Phase 6: shown as Markdown, never through unsafe HTML. A text with Urdu script puts each line in its own
    paragraph, so the style rule gives each line its own direction (three-language replies, mixed messages).
    Phase 9c: in Urdu-script lines the English parts (times, IDs, names) keep their order (markup.isolate_english),
    and a run of Urdu-script list lines is shown in its own bidi_rtl container, so its bullets are on the right. Only
    what is shown changes; the stored text stays as it is.
    F10 (25 December 2026): bold and lists are drawn, but no link, no picture and no HTML (markup.reply_text): an architect's
    text can reach a reply.
    """
    if agent.language_of(text) != "urdu_script":
        st.markdown(markup.reply_text(markup.line_breaks(text)))   # each line of a reply on its own line
        return
    lines = [line for line in text.splitlines() if line.strip()]
    groups = []   # (is an Urdu list, its lines), consecutive lines of the same kind together
    for line in lines:
        kind = urdu_list_line(line)
        if groups and groups[-1][0] == kind:
            groups[-1][1].append(line)
        else:
            groups.append((kind, [line]))
    for number, (is_list, group) in enumerate(groups):
        shown = markup.reply_text(markup.isolate_english("\n".join(group) if is_list else "\n\n".join(group)))
        if is_list:
            with st.container(key=f"bidi_rtl_{key}_{number}"):
                st.markdown(shown)
        else:
            st.markdown(shown)


# Rule 3, shows what it did: the live steps and the "What I did" line above each reply are in live_steps.py.
SECTION_WORDS = (("section", "sections"), ("hissa", "hisse"), ("حصہ", "حصے"))


RULEBOOK_FROM = ("From the Build Smart rulebook", "Build Smart rulebook se", "بلڈ سمارٹ کی رول بک سے")


def show_sources(number: int, message: dict):
    """
    Version 8: the rulebook sections this answer was written from. The person can open and read them. Phase 9c: the title follows the
    person's language, like the checked line under the answer (an Urdu title reads right to left); the rulebook's own text stays as it is
    written. Where each rule comes from stands in the admin panel.
    """
    sources = rag.sources_of(message.get("events"))
    if not sources:
        return
    n = LANGUAGE_INDEX[card_language(message.get("language"))]
    count = len(sources)
    title = f"{RULEBOOK_FROM[n]} · {count} {SECTION_WORDS[n][count != 1]}"
    with st.container(key=f"sources_{number}"), st.expander(":material/menu_book: " + markup.isolate_english(title)):
        for s in sources:   # where a rule comes from, and the names of our own rules in brackets, are for the team (admin panel)
            st.markdown(f"**{re.sub(r' [(][^()]*[)]$', '', s['section'])}**".replace("$", "\\$"))
            st.markdown(s["text"].replace("$", "\\$"))


def show_check(number: int, message: dict):
    """The checked line under an answer. An Urdu line sits in a container that reads right to left, with its English
    parts kept in order, like the notices."""
    check = message.get("check")
    if not check:
        return
    language = card_language(message.get("language"))
    urdu = language == "urdu_script"
    with st.container(key=f"bidi_check_rtl{number}" if urdu else f"bidi_check{number}"):
        if rag.sources_of(message.get("events")):   # its box right above says "From the Build Smart rulebook" already
            check = {**check, "source": [one for one in check.get("source") or [] if one[0] != "rulebook"]}
        line = one_turn.check_line(check, language, short=True)
        st.caption(markup.isolate_english(line) if urdu else line)


def show_downloads(number: int, message: dict, on_card: bool = False):
    """
    The agreement and report PDFs a tool gave in this answer, to look at in a window and to download, as in the
    Build Smart app. Only files in the agreements or reports folder, and only
    the ones the answer talks about, when it names them. A portfolio answer gets one card for each
    architect: their own PDF and the one-page summary, as they are now (portfolio_ui.py).
    on_card: they already stand on the card of the agreement that waits, so they get none of their own.
    """
    language = message.get("language") if message.get("language") in ("english", "roman_urdu", "urdu_script") else "english"
    for n, pdf in enumerate(tools.pdfs_shown(message.get("events"), message.get("text", ""))):
        if pdf["kind"] == "drawing":   # as it stands now, with Approve and Ask for changes while it waits
            drawing_ui.card(pdf["name"], f"chat{number}_{n}", language)
            continue
        if pdf["kind"] == "portfolio":
            row = tools.find_architect_row(pdf["name"])   # none: taken out by a demo reset since this answer
            portfolio_ui.card(portfolio_store.status(row["architect_id"]) if row else None, f"{number}_{n}", language)
            continue
        try:
            data, name = pdf["path"].read_bytes(), pdf["path"].name
        except OSError:
            continue  # Rule 5: a file that cannot be read only skips its button
        shown_name = friendly_time.appointment(pdf["name"], language=language) if pdf["kind"] == "report" else pdf["name"]
        title, words = one_turn.PDF_TITLE[pdf["kind"]][language].format(name=shown_name), pdf_window.words(language)
        with cards.file_row(f"{number}_{n}", "" if on_card else title, rtl=language == "urdu_script"):
            look = st.button(words[f"view_{pdf['kind']}"], key=f"pdf_view{number}_{n}", type="secondary" if on_card else "primary")
            st.download_button(words["download"], data=data, icon=":material/download:", file_name=name, mime="application/pdf", key=f"pdf{number}_{n}")
        if look:
            pdf_window.show(title, pdf["path"].read_bytes, name, language, dialog=words[pdf["kind"]])


def persist() -> bool:
    """Phase 8b (save_state): the chat is saved after every turn, so a refresh or a restart opens it again. A save that
    cannot be written never stops the chat (chat_store.save says False)."""
    return chat_store.save(ss.chat_id, ss.history, ss.messages, ss.limit_key, ss.get("chat_owner", ""))


def new_chat(save_first: bool = True):
    """A new chat: a new id (and link). The limit key stays, so New chat cannot reset the limits. The old chat stays saved
    until its days are up (only Forget me removes it). The empty chat is saved at once, so a refresh keeps the limit key."""
    drawing_ui.go("chat")
    ss.history, ss.messages = [], []
    ss.chat_id = chat_store.new_id()
    ss.pop("chat_note", None)
    st.query_params["chat"] = ss.chat_id
    if save_first:
        persist()


def chat_language() -> str:
    """The language of this chat: the chosen one; else of what was said in it; while nothing was said, of the update that was opened
    in it."""
    if languages.chosen.get():
        return languages.chosen.get()
    ss = st.session_state
    said = ss.history or not ss.messages
    return card_language(agent.reply_language("", ss.history) if said else ss.messages[-1].get("language"))


def go_to_chat(chat_id: str) -> bool:
    """Another saved chat of this account, in this browser tab. The key of the person's limits stays, as with New chat, so going
    from chat to chat gives nobody more messages."""
    ss = st.session_state
    drawing_ui.go("chat")
    if chat_id == ss.chat_id:
        return True
    state, _ = chat_store.load(chat_id, ss.chat_owner)
    if not state:
        return False
    for key in ("chat_note", "forgot", "queued", "card_pressed"):
        ss.pop(key, None)
    ss.chat_id, ss.history, ss.messages = chat_id, state["history"], state["messages"]
    return True


def my_chats(language: str):
    """
    My chats (class of 24 December 2026): the saved chats of this account, newest first, each with its date and the first message
    of the person. Closed at first, and the files are read only while it is open. A click opens the chat at its end; the login was
    checked at the top of this run, and chat_store gives a chat to its owner only.
    """
    n = LANGUAGE_INDEX[language]
    was = ss.get("my_chats_was") or {}
    if was.get("language") != language:   # Streamlit takes a box with another label for a new one: it starts as the old one stood
        was = ss.my_chats_was = {"language": language, "start": was.get("open", False)}
    box = st.expander(MY_CHATS[n], expanded=was["start"], icon=":material/forum:", key="my_chats", on_change="rerun")
    was["open"] = box.open
    if not box.open:
        return
    with box, st.container(key="bidi_my_chats"):
        found = chat_store.mine(ss.chat_owner)
        count = ss.get("my_chats_shown", MY_CHATS_PAGE)
        if not found:
            st.caption(NO_CHATS[n].format(days=chat_store.days()))
        for chat in found[:count]:
            here = chat["label"] == chat_store.label(ss.chat_id)
            with st.container(gap=None):   # the date stays close to its own chat
                st.caption(friendly_time.moment(chat["saved_at"], language) + (f" · {THIS_CHAT[n]}" if here else ""))
                if st.button(markup.screen_text(chat["title"]), key=f"my_chat_{chat['label']}", type="tertiary", disabled=here):
                    if go_to_chat(chat_store.id_of(chat["label"], ss.chat_owner)):
                        ss.own_steps = ss.get("own_steps", 0) + 1   # the page goes to the end of that chat
                    st.rerun()   # a chat that was deleted a moment ago leaves the list
        if len(found) > count and st.button(updates.heading("older", language), key="my_chats_older"):
            ss.my_chats_shown = count + MY_CHATS_PAGE
            st.rerun()


def open_from_update(me, notification_id: str):
    """
    Open on an update of this homeowner (updates_ui.py has just checked that the login is still open): the chat in which the
    request was made, with the current state of its record at the end (open_update.py). Without that chat it happens in a new
    one. The code writes the message, there is no Gemini call, and it is not in what Gemini remembers. A waiting Yes card moves
    with it, so it stays in sight.
    """
    ss = st.session_state
    page_words.again()   # Open stands in a part that refreshes by itself
    line = open_update.line_of(me, notification_id)
    place = open_update.place(line) if line else None
    if place is None:
        st.rerun()
    updates.mark_read(me, notification_id)
    of = open_update.drawing_of(me, *place)
    if of is not None:   # a drawing, or the request for one: the Drawings page
        drawing_ui.go("drawings", *of, me=me)
        st.rerun()
    drawing_ui.go("chat")
    here = chat_language()
    chat = open_update.chat_label(me, *place)
    if chat != chat_store.label(ss.chat_id) and not go_to_chat(chat_store.id_of(chat, me.id)):
        if ss.messages:
            new_chat()
        open_update.keep_chat(me, *place, chat_store.label(ss.chat_id))   # the next Open of this request leads back here
    language = chat_language() if ss.messages else here
    made = open_update.for_homeowner(me, *place, language)
    last = ss.messages[-1] if ss.messages else {}
    card = last.get("pending")
    if card and card.get("tool") == "forget_me":   # as with a new message: "not now", nothing was deleted
        card = last.get("card_before")
    if last.get("opened") == list(place):   # opened again: one line, as the record is now
        ss.messages.pop()
    elif last:
        last["pending"] = None
    ss.messages.append({"role": "assistant", "text": made["text"], "language": language, "events": made["events"], "notes": [],
                        "steps": [], "opened": list(place), "pending": card})
    ss.own_steps = ss.get("own_steps", 0) + 1   # the page goes to its end, where the record is
    persist()
    st.rerun()


def drop_chat(keep_link=False):
    """Phase 9b: nothing of a chat stays in the browser session when nobody (or another account) is logged in: the history,
    the screen messages with the waiting Yes card, the chat id and the ?chat= link. keep_link: a browser session that
    never had a chat (a refresh, a restart) keeps the link in the address bar, so the right account can open it after login."""
    for key in ("chat_id", "limit_key", "chat_note", "forgot", "queued", "card_pressed", "chat_owner", "my_chats_was",
                "my_chats_shown", drawing_ui.PAGE, "home_page"):   # and the next person begins in the chat, not on the Drawings page
        ss.pop(key, None)
    ss.history, ss.messages = [], []
    if "chat" in st.query_params and not keep_link:
        del st.query_params["chat"]


def open_chat(identity):
    """
    Phase 8b: the first run of a logged-in browser session. A link with ?chat=<id> opens that saved chat (history, screen messages
    with the waiting Yes card, limit key), but only for the account that owns it (phase 9b): another account's link, an old chat
    with no owner, an id that is not exactly 32 hex digits, or a chat that is missing, broken or older than 7 days opens a new
    chat (an id nobody saved is never taken as it is), with the same short note when a link was given.
    """
    asked = st.query_params.get("chat")
    chat_store.purge()
    ss.chat_owner = identity.id
    ss.history, ss.messages = [], []
    if asked:
        state, problem = chat_store.load(asked, identity.id) if chat_store.valid_id(asked) else (None, "missing")
        if state:
            ss.chat_id, ss.history, ss.messages = asked, state["history"], state["messages"]
            ss.limit_key = state["limit_key"] or chat_store.new_limit_key()
            return
        ss.chat_note = True
    ss.chat_id, ss.limit_key = chat_store.new_id(), chat_store.new_limit_key()


def show_feedback(number: int, message: dict):
    """Version 4: 👍 / 👎 under an answer. A 👎 asks why (one of four reasons, own words, or nothing) and becomes a lesson."""
    ss = st.session_state
    if not message.get("prompt"):
        return  # a goodbye, an error message, or a chat from before version 4
    rating = message.get("rating")
    if rating in FEEDBACK_SAVED:
        icon, thanks = FEEDBACK_SAVED[rating]
        st.caption(f"{icon} {say(thanks)}" if message.get("saved", True) else
                   say("Your feedback could not be saved this time. The chat works as before."))
        return
    tools_used = [e["name"] for e in message.get("events") or []]
    if rating == "asking":
        reason = st.pills(say("What was wrong with this answer? (optional)"), list(learning.REASONS), key=f"what{number}",
                          format_func=lambda one: say(learning.REASONS[one]))
        words = st.text_input(say("In your own words (optional)"), key=f"why{number}")
        if st.button(say("Send"), key=f"send{number}", icon=":material/thumb_down:"):
            message["saved"] = one_turn.save_safely(learning.add_feedback, "down", message["prompt"], message["text"], tools_used,
                                           message.get("language", ""), words, chat_store.label(ss.chat_id), reason or "")
            message["rating"] = "down"
            activity.record("feedback", kind="other", record_id="👎",   # phase 4: never the answer or the reason
                            label="Rated an answer (not good)")
            persist()
            st.rerun()
        return
    thumbs = st.container(horizontal=True)   # side by side, also on a phone (columns would stack there)
    if thumbs.button(":material/thumb_up:", key=f"up{number}", help=say("A good answer")):
        message["saved"] = one_turn.save_safely(learning.add_feedback, "up", message["prompt"], message["text"],
                                       tools_used, message.get("language", ""), "", chat_store.label(ss.chat_id))
        message["rating"] = "up"
        activity.record("feedback", kind="other", record_id="👍", label="Rated an answer (good)")
        persist()
        st.rerun()
    if thumbs.button(":material/thumb_down:", key=f"down{number}", help=say("Something was wrong")):
        message["rating"] = "asking"
        persist()
        st.rerun()


# Streamlit keeps a hidden "follow" state for the main area. It is lost when a scroll event is handled while the area is not at
# its end (seen after a Yes, 24 December 2026), and then no new answer comes into view. This goes to the end and moves twice
# there, which gives the state back. Fixed text, nothing from a person; it runs once for each new number.
FOLLOW = ("<script>/*%s*/(()=>{const m=document.getElementById('stMain');if(!m)return;const end=()=>m.scrollHeight-m.clientHeight;"
          "const next=requestAnimationFrame;m.scrollTop=end();next(()=>{m.scrollTop=end()-3;next(()=>{m.scrollTop=end()})})})()</script>")


def show_reply(number: int, message: dict, busy: bool):
    """The words of an answer. A list of architects in it is drawn as cards with two buttons each, and those who are free at one time as
    buttons that book this time (architect_cards.py)."""
    language, events, text = card_language(message.get("language")), message.get("events"), message["text"]
    if (message.get("done") or {}).get("tool") == "consultation_book":   # beside a meeting the note about rates sounds as if the meeting had a price
        text = text.replace(agent.NEGOTIATION_LINE[language], "").rstrip()
    if message.get("again"):   # no answer: it does not look like one
        notices.warning(markup.isolate_english(text) if language == "urdu_script" else text)
        return
    listed, at_once = architect_cards.split(text, events), None
    if not listed:
        listed, at_once = architect_cards.split_free(text, events) or (None, None)
    before, people, after = listed or (text, [], "")
    if before:
        show_text(friendly_time.in_text(before, language), key=f"message{number}")
    if at_once:
        architect_cards.draw_free(number, people, *at_once, language, send_request, busy)
    elif people:
        architect_cards.draw(number, people, language, send_request, busy)
    if after:
        show_text(friendly_time.in_text(after, language), key=f"message{number}_after")


def try_again(number: int, message: dict, busy: bool):
    """Under the last answer, when Gemini was busy or could not be reached and nothing was saved: the same message once more. It takes the
    place of the failed one, so the chat does not hold the question twice."""
    if not message.get("again") or message.get("pending") or number + 1 != len(ss.messages) or not number:
        return
    before = ss.messages[number - 1]
    if before["role"] == "user" and st.button(one_turn.TRY_AGAIN[card_language(message.get("language"))], icon=":material/refresh:", key=f"again_{number}", disabled=busy):
        del ss.messages[number - 1:]
        send_request(before["text"])


def send_request(text: str):
    """Send a ready text as the person's next message: a start card, and View agreement in a notice (updates_ui.py)."""
    drawing_ui.go("chat")
    st.session_state.queued = text
    st.rerun()


def ask(prompt: str, pressed: bool = False):
    """
    Send one message to the agent and keep the answer, with what it did (one_turn.py). pressed: a button of the Yes card sent it.
    The person can press something while the answer is made. Streamlit then stops this run at its next look into the session or at
    its next drawing. So the turn gets all that it needs before it begins, it draws only through live_steps.Page, and the
    next run of the page waits for its end (ss.turn): the answer is always finished and kept.
    """
    ss = st.session_state
    language = agent.reply_language(prompt, ss.history)
    card = one_turn.open_card(ss)   # phase 9c (P11): the Yes card on the screen goes with the message
    if chat_store.forget_phrase(prompt):   # phase 8b: before Gemini, no call and no limit count; a card first
        ask_to_forget(prompt, language, card)
    chat = SimpleNamespace(history=ss.history, messages=ss.messages, chat_id=ss.chat_id, limit_key=ss.limit_key)
    keep = functools.partial(chat_store.save, ss.chat_id, ss.history, ss.messages, ss.limit_key, ss.get("chat_owner", ""))
    pretend = ss.get("test_client")   # the checks answer without Gemini
    shown = card_language(language)
    n = LANGUAGE_INDEX[shown]
    page, over, words = live_steps.Page(), threading.Event(), {what: text[n] for what, text in one_turn.STATUS.items()}
    ss.turn = over
    try:
        taken = one_turn.take(chat, prompt, card)
        page.draw(show_question, taken.kept, len(chat.messages))
        place = page.draw(st.chat_message, "assistant", avatar=AVATARS["assistant"])
        answer = one_turn.answer(chat, prompt, taken, client=lambda: pretend or gemini_client(),
                                 show_steps=lambda events: live_steps.Live(page.draw(place.empty), shown, events, words, page), pressed=pressed)
        if done := one_turn.what_was_done(card, answer["events"]):
            answer["done"] = done
        keep()   # phase 8b: saved after every turn, with its waiting Yes card
    finally:
        over.set()
    st.rerun()


def show_question(text: str, number: int):
    with st.chat_message("user", avatar=AVATARS["user"]):
        show_text(text, key=f"ask{number}")


def ask_to_forget(prompt: str | None, language: str, card: dict | None = None):
    """Phase 8b: the Forget me card, after the words in the chat or the side panel button. No Gemini, nothing deleted yet."""
    one_turn.forget_question(ss, card_language(language), card, prompt)
    persist()
    st.rerun()


def answer_forget(yes: bool):
    """The person answered the Forget me card. No: nothing is deleted. Yes: this chat's file, its waiting card and this chat's
    thumbs and lessons are deleted, a new chat starts (the limit key stays), and the reply says what stays and why."""
    last = ss.messages[-1] if ss.messages else {}
    language = card_language(last.get("language"))
    last["pending"] = None
    if not yes:
        ss.messages.append({"role": "assistant", "text": one_turn.FORGET_KEPT[language], "language": language, "events": [],
                            "notes": [], "pending": last.get("card_before")})   # phase 9c (P11): the Yes card that waited before
        persist()
        st.rerun()
    done = one_turn.forget(ss, agreement_ui.close_card)   # an open card under an agreement closes too
    new_chat()
    ss.forgot = done
    st.rerun()


# ---------- the page ----------
ss = st.session_state
ss.pop(pdf_window.OPEN, None)   # a run of the whole page closes every window
if ss.get("turn"):   # something was pressed while an answer is made: it is finished first (ask), then this run goes on
    ss.turn.wait(ANSWER_PATIENCE)
ss.setdefault("history", [])   # what Gemini sees: the agent's memory
ss.setdefault("messages", [])  # what the screen shows

# Phase 9b: three screens, each with its own login (access.py). A login on one screen never opens another. The tools take
# the homeowner or architect from the login of the screen (accounts.set_current), never from a typed name or from Gemini.
# What is read on the switch (MODES holds its values).
SHOWN = dict(zip(MODES, (":material/chat: Homeowner chat", ":material/architecture: Architect side (demo)",
                         ":material/admin_panel_settings: Admin panel")))
SCREENS = dict(zip(MODES, ("homeowner chat", "architect side", "admin panel")))

if ss.get("open_screen"):   # "I am an architect" in the sign-up (access.py): the switch below shows the other screen
    ss["mode"] = next((m for m, name in SCREENS.items() if name == ss.open_screen), MODES[0])
    ss.pop("open_screen")
# The language switch belongs to the homeowner's page only. The radio below is not drawn yet, but its value is known already.
page_words.begin(ss.get("mode", MODES[0]) == MODES[0])
mcp_link.start()   # in the background: the first visit starts our MCP server, and changed code gets a new one
slack_bot.start()  # and our Slack bot, when its two tokens are set
portfolio_fetch.start()   # and the online copy brings the portfolio PDFs, when its two settings are there
invite.gate()   # with ACCESS_CODE in the Secrets nobody sees anything below without the code
with st.sidebar:
    st.markdown(f"### :material/home: {say('Build Smart AI Assistant')}")
    switch_place = st.container()
    mode = st.radio("Screen", MODES, key="mode", format_func=SHOWN.get, label_visibility="collapsed")
screen = SCREENS[mode]
activity.set_where({"homeowner chat": "chat"}.get(screen, screen))
identity = access.gate(screen)
with st.sidebar:   # who is logged in, a place for the chat's items, then the Account section with Log out at the end
    chat_items, account_items = access.account_box(screen)
if identity is None or mode == MODES[2]:   # the number in the tab's title belongs to a homeowner or an architect
    updates_ui.tab_title(0)
if identity is None:
    if mode == MODES[0]:
        # logged out or locked after 30 minutes: no chat stays in this session. A fresh session (a refresh or a restart)
        # keeps the ?chat= link, so the owner reopens the chat after the login.
        drop_chat(keep_link="chat_id" not in ss and "chat_owner" not in ss)
    st.stop()

if mode == MODES[0]:
    page_words.for_account(identity)   # a login that has just begun: the language this account chose
    with switch_place:
        page_words.switch("side", identity)
# phase 6: fixed text only; each paragraph takes its own direction
st.html(DIRECTION_STYLE + cards.STYLE + live_steps.STYLE + project_steps.STYLE + portfolio_ui.STYLE + drawing_ui.STYLE + architect_cards.STYLE
        + time_picker.STYLE + new_time_ui.STYLE + status_ui.STYLE + card_look.STYLE)

if mode == MODES[1]:
    with account_items:
        conduct_ui.button(identity)
if mode != MODES[0]:   # the end of the sidebar here; the homeowner chat has one more line above it
    with st.sidebar:
        updates_ui.server_line(identity)
if mode == MODES[1]:
    architect_page.show()  # version 5: the architect's side, no AI (phase 9b: of the architect who is logged in)
    st.stop()
if mode == MODES[2]:
    admin_page.show()
    st.stop()

# Phase 8b: the chat id is the key to the saved chat and sits in the page link (?chat=...): 32 random hex digits, never logged
# or saved as it is. Phase 9b: the saved chat also holds its owner, and only that account opens it. open_chat restores the
# chat of the link, or starts one. The id of logs/guard_log.csv is a different random key kept with the saved chat.
if ss.get("chat_owner") != identity.id or "chat_id" not in ss:
    if ss.get("chat_owner") not in (None, identity.id):   # a chat left by another account is dropped, its link too
        drop_chat()
    open_chat(identity)
if st.query_params.get("chat") != ss.chat_id:
    st.query_params["chat"] = ss.chat_id

updates_ui.begin(identity)   # phase 9b-2: the notices waiting at login are shown, with no toast
notice_language = chat_language()
view = {"agreement": functools.partial(send_request, agent.SEE_AGREEMENT[notice_language]),
        "report": functools.partial(send_request, agent.SEE_REPORT[notice_language])}
open_it = functools.partial(open_from_update, identity)
with chat_items:
    # Phase 6: only the homeowner chat has chat items here. The version text, the 5 UX rules, the rulebook with
    # its search box and the key line are in the admin panel's About this app tab (UX2).
    if st.button(say("New chat"), icon=":material/add_comment:", width="stretch", key="new_chat"):
        new_chat()   # phase 8b: a new id; the old chat stays saved until its days are up
        st.rerun()
    my_chats(notice_language)
    # phase 9b-2: the latest 10 notices; UI part 2: Your project with its five steps above them
    updates_ui.homeowner_updates_list(identity, notice_language, view, open_it)
with account_items:
    slack_ui.box(identity, languages.chosen.get())
    conduct_ui.button(identity)
    if st.button(say("Delete this chat"), icon=":material/delete_sweep:", width="stretch", help=page_words.one_of(one_turn.FORGET_ASK)):
        access.close_menu(ss)   # the question stands in the chat
        ask_to_forget(None, agent.reply_language("", ss.history))
with st.sidebar, st.container(key="bidi_saved_line"):   # under Log out, so that the updates stay in view
    saved_line = SAVED_LINE[LANGUAGE_INDEX[notice_language]].format(days=chat_store.days())   # one language: the chat's
    st.caption(markup.isolate_english(saved_line))
with st.sidebar:
    updates_ui.server_line(identity)

# 27 December 2026: a person with a project has two pages, Chat and Drawings, with a red number for a drawing that was not opened yet.
# 30 December 2026: and Status, for everybody who has sent a first request: the same card as in the chat, without asking.
if status_ui.begun(identity):
    drawing_ui.navigation(identity, notice_language)
    if drawing_ui.on_page("status"):
        st.html(card_look.PAGE)
        updates_ui.homeowner_new_updates(identity, notice_language, open_it)
        status_ui.page(identity, notice_language, send_request, open_it)
        st.stop()
    if drawing_ui.on_page() and drawings.projects_of(identity):
        updates_ui.homeowner_new_updates(identity, notice_language, open_it)
        drawing_ui.page(identity, notice_language)
        st.stop()

st.html(card_look.PAGE)
st.title(say("Build Smart AI Assistant"))
st.caption(say("Ask in English, اردو or Roman Urdu. I always ask you before I save anything."))

next_place = st.empty()   # on the start page what comes next in the person's own project stands above everything else (start_cards.py)
updates_ui.homeowner_new_updates(identity, notice_language, open_it)   # phase 9b-2: unread notices, at the top

# Rule 5: no key means a clear next step, not a crash.
if not os.environ.get("GEMINI_API_KEY") and "test_client" not in ss:
    notices.warning("The Gemini key is missing, so the assistant cannot answer now. The Build Smart team can add it: the steps "
                    "are in the README, under How to run it.")
    st.stop()

# Phase 8b: a link whose saved chat could not be opened starts a new chat, with a short note (until the first message)
if ss.get("chat_note") and not ss.messages:
    notices.info(page_words.one_of({name: NOT_FOUND[n].format(days=chat_store.days()) for name, n in LANGUAGE_INDEX.items()}))
if ss.get("forgot") and not ss.messages:
    notices.success(markup.isolate_english(ss.forgot))
elif ss.messages:
    ss.pop("forgot", None)

# The message box stays at the bottom of the page. When Streamlit moves it there by itself, the page opens at its end: right
# for a chat, but on the start screen the new updates and the first cards were out of sight. There the box is put into
# st.bottom, so the page opens at its top.
# While an answer is made the box takes no message (submit_mode, and disabled after a button); then it is ready to type again.
# Its key makes it the same box in both places and in each language: without one Streamlit names it after its place and its example,
# and what was sent from the older box was lost without a word (VT9).
typed = (st if ss.messages else st.bottom).chat_input(
    say("Type your message"),   # short: a longer hint gives the box a second line on a phone
    submit_mode="disable", disabled=bool(ss.get("queued")), key="message_box")
if typed and not ss.messages:   # the first answer moves the box into the chat: until then it stays closed, so no letter is lost
    send_request(typed)
prompt = typed or ss.pop("queued", None)
pressed = bool(ss.pop("card_pressed", False)) and not typed   # phase 9c: the message came from the card's button

# UI part 1: the start cards are in one place, which the first message empties at once (before Gemini is called)
start_place = st.empty()
if ss.messages:   # in a running chat only what is new: a report, a drawing, an agreement or another time that has just come
    with next_place.container():
        start_cards.next_strip(identity, notice_language, send_request, open_it, ss.messages)
if not ss.messages and not prompt:
    with next_place.container():
        start_cards.next_strip(identity, page_language(), send_request, open_it)
    with start_place.container():
        with st.chat_message("assistant", avatar=AVATARS["assistant"]):
            st.markdown(say("Assalam o Alaikum! How can I help with your building project? "
                            "Try one of these, or type your own:"))
            st.caption(say("Names, dates and amounts in my answers are checked automatically."))
        # Phase 7a-3: five cards, one per tool, with their example buttons (start_cards.py)
        start_cards.draw(card_examples(), identity, page_language(), card_tooltip, say, send_request)

for number, message in enumerate(ss.messages):
    with st.chat_message(message["role"], avatar=AVATARS.get(message["role"])), st.container(key=f"bidi_message{number}"):
        if message["role"] == "assistant":
            live_steps.fold(message, number)   # "What I did", above the reply
        # a saved date such as 2026-12-28 is shown as 'Mon, 28 Dec' (after the reply check; the saved reply keeps it)
        if message["role"] == "assistant":
            show_reply(number, message, busy=bool(prompt))
            status_ui.draw(number, ss.messages, identity, card_language(message.get("language")), send_request, open_it, busy=bool(prompt))
        else:
            show_text(message["text"], key=f"message{number}")
        if message["role"] == "assistant":
            if message.get("done"):   # after a yes: what was saved, with a green tick
                done_language = card_language(message.get("language"))
                cards.done_card(str(number), *one_turn.done_words(message["done"], done_language), rtl=done_language == "urdu_script")
            asks = message.get("pending") and number + 1 == len(ss.messages) and not prompt   # its Yes card comes next, so nothing stands between them
            if not asks:
                show_check(number, message)
            waits = agreement_ui.place(number, ss.messages)   # an agreement that waits is a card with its PDF and its two buttons
            with waits or st.container():
                show_downloads(number, message, on_card=bool(waits))
                agreement_ui.show(number, ss.messages, CARD_END, persist, busy=bool(prompt))
            visit_time_ui.show(number, ss.messages, card_language(message.get("language")), busy=bool(prompt))
            new_time_ui.show(number, ss.messages, card_language(message.get("language")), busy=bool(prompt), keep=persist)
            show_sources(number, message)
            if not asks:
                show_feedback(number, message)
            try_again(number, message, busy=bool(prompt))

if prompt:
    # The chat follows the person's own message or click: now, and once more when its answer is drawn (the end of this page).
    # A number of its own each time, so a background refresh moves nothing.
    ss.own_steps = ss.get("own_steps", 0) + 1
    start_place.html(FOLLOW % ss.own_steps, unsafe_allow_javascript=True)
    ask(prompt, pressed)

# Rule 4: the last answer is waiting for the person's OK. Phase 6 (UX1): the card in the person's language.
last = ss.messages[-1] if ss.messages else None
if last and last.get("pending"):
    language = card_language(last.get("language"))
    yes_text, no_text = CONFIRM[language]
    forgetting = last["pending"].get("tool") == "forget_me"
    if forgetting:   # phase 8b: its own two answers, handled here (no Gemini)
        yes_text, no_text = FORGET_BUTTONS[language]
    # UI part 1: the rows are the waiting action itself, the same values the Yes saves; its buttons are inside the card.
    _, left, right = cards.decision_card(
        "waiting", one_turn.CARD_TITLE[language], [] if forgetting else one_turn.card_rows(last["pending"], language), CARD_END[language],
        rtl=language == "urdu_script", text=FORGET_CARD[language] if forgetting else "")
    # A key of its own for each card: a second press on the old one, while its answer was made, is no Yes to the next card
    if left.button(yes_text, type="primary", icon=":material/check:", width="stretch", key=f"card_yes{len(ss.messages)}"):
        if forgetting:
            answer_forget(True)
        ss.queued, ss.card_pressed = yes_text, True
        st.rerun()
    if right.button(no_text, icon=":material/edit:", width="stretch", key=f"card_no{len(ss.messages)}"):
        if forgetting:
            answer_forget(False)
        ss.queued, ss.card_pressed = no_text, True
        st.rerun()
    show_check(len(ss.messages) - 1, last)

elif last and not prompt:   # a consultation with no day yet: free days and times as buttons (time_picker.py)
    pick = time_picker.wanted(ss.messages, identity)
    if pick:
        time_picker.draw(len(ss.messages), *pick, card_language(last.get("language")), send_request)

# The answer to the person's own message or click stands on the screen now: the second and last time for this number
if ss.get("own_steps", 0) > ss.get("own_steps_answered", 0):
    ss.own_steps_answered = ss.own_steps
    start_place.html(FOLLOW % f"{ss.own_steps} answered", unsafe_allow_javascript=True)
    notice = one_turn.city_notice(ss.messages[-1]) if ss.messages else ""   # nobody is in that city: where our architects are
    if notice:
        st.toast(markup.isolate_english(notice), icon=":material/location_city:", duration=CITY_NOTICE_SECONDS)
