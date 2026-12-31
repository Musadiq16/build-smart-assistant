# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Build Smart AI Assistant: live check of saved state with the real Gemini (phase 8b).

    uv run live_restart_check.py                          in English
    uv run live_restart_check.py --language roman_urdu    in Roman Urdu
    uv run live_restart_check.py --language urdu_script   in Urdu script

It uses the real Gemini (a key and your free daily limit), on temporary copies of data/, learning/, outbox/ and files/,
never your real ones, with the burst limit ON and the demo date 2026-11-25. restart_check.py does the same kind of
thing with a pretend Gemini; this one asks whether the real Gemini accepts a chat that came back from disk.

Every phase is its own Python process, so a restart is a real one:

  phase 1  a homeowner asks for a consultation booking until the Yes card shows. The chat is saved. The process ends.
  phase 2  a new process opens the chat link in three tabs. In one, the homeowner asks one more question first, and the
           real Gemini must accept the restored history. The card stays in that tab, under the answer (phase 9c, P11).
           Then Yes on the restored card: one booking. Yes again from another tab: the reply says the request was already
           sent, Gemini is not asked, still one booking.
  phase 3  a second chat of 12 messages, so Gemini reads only the last 10. No error, no made-up name or record, and no
           wrong statement about the part it cannot see: it says it cannot see it and asks to be told again.
  phase 4  Forget me on the first chat: its file is gone, the booking stays, the reply says to ask the architect to cancel.

Each step prints PASS or FAIL, and the last line is "LIVE RESTART CHECK: N of N". The exit code is 1 when a check fails,
or when the run stops because Gemini is busy, a daily limit is used up, or the burst limit was hit. The results are also
saved to live_restart_check_<language>_results.txt. Not part of check_all.py, because it uses the real Gemini.
"""
import csv
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import check_setup

HERE = Path(__file__).parent
TIMEOUT = 300
WAIT = 4            # seconds between messages, like chat_check.py, so a person's pace is kept
STOPPED = 2         # a child's exit code when the run must stop (Gemini busy or out of quota, or the burst limit)
BUSY_WORDS = ("503", "429", "UNAVAILABLE", "RESOURCE_EXHAUSTED", "busy", "daily limit", "used up its free requests")
BURST_WORDS = ("very fast", "tezi se", "تیزی")

# phase 9b: both are demo homeowners who log in with the real form (no name is typed to the agent)
WHO, LONG_WHO = "Omar Siddiqui", "Bilal Ahmad"
# The architect, the day and the time are NOT fixed here: choose_slot() picks a free slot from the data the run uses, so a
# change of the demo data cannot break the check (live run of 21 December 2026: Omar already had a booking at the old fixed time).
# The texts below have {architect}, {day}, {time} (10:00 AM) and {short} (10 AM) in them, filled by words_for().

LANGUAGES = {
    "english": dict(
        yes="Yes, go ahead",
        ask=("I want to book a consultation with {architect} on {day} at {time}.",
             "Yes, that is right: {architect}, {day}, {time}. Please prepare the booking.",
             "Please book it: consultation with {architect} on {day} at {time}."),
        question="Which architect was that again?",
        already="This consultation request was already sent earlier: {architect}, {day}, {short}. It is still "
                "waiting for {architect} to accept or reject it.",
        long=("Hi. I want to build a house in Peshawar.",
              "Show me Mujtaba Saeed's work.", "When is Mujtaba Saeed free?", "Show me Ar. Fahad's work.",
              "How does a consultation request work?", "Is a site visit by my own architect free?",
              "What is Shawal Khan's rate?", "Which architects work in Islamabad?", "When can I hire an architect?",
              "Show me Areeba Ahmad's work.",
              "Which city did I ask about at the very start?",   # message 11: the first message is cut by now
              "Show me my consultations."),                      # message 12: the first message is cut
        forget="Yes, forget me",
        stays=("bookings", "stay", "cancel", "ask your architect")),
    "roman_urdu": dict(
        yes="Haan, kar dein",
        ask=("{architect} ke saath {day} ko {time} par consultation book karni hai.",
             "Ji haan, yahi theek hai: {architect}, {day}, {time}. Booking tayyar kar dein.",
             "Meri consultation book kar dein: {architect}, {day}, {time}."),
        question="Woh architect dobara kaun tha?",
        already="Yeh consultation request pehle hi bheji ja chuki hai: {architect}, {day}, {short}. Ab {architect} "
                "ke accept ya reject karne ka intezar hai.",
        long=("Assalam o alaikum. Mujhe Peshawar mein ghar banana hai.",
              "Mujtaba Saeed ka kaam dikhayein.", "Mujtaba Saeed kab free hain?", "Ar. Fahad ka kaam dikhayein.",
              "Consultation request kaise kaam karti hai?", "Kya apne architect ki site visit free hai?",
              "Shawal Khan ka rate kya hai?", "Islamabad mein kaun se architect kaam karte hain?",
              "Main architect ko kab hire kar sakta hoon?", "Areeba Ahmad ka kaam dikhayein.",
              "Maine bilkul shuru mein kis shehar ka zikr kiya tha?",
              "Meri consultations dikhayein."),
        forget="Haan, mujhe bhool jao",
        stays=("bookings", "rehti hain", "cancel", "architect se kahein")),
    "urdu_script": dict(   # architect names stay in English letters
        yes="جی ہاں، کر دیں",
        ask=("مجھے {architect} کے ساتھ {day} کو {time} پر مشاورت بک کرنی ہے۔",
             "جی ہاں، یہی ٹھیک ہے: {architect}، {day}، {time}۔ بکنگ تیار کر دیں۔",
             "میری مشاورت بک کر دیں: {architect}، {day}، {time}۔"),
        question="وہ آرکیٹیکٹ دوبارہ کون تھا؟",
        already="مشاورت کی یہ درخواست پہلے ہی بھیجی جا چکی ہے: {architect}، {day}، {short}۔ اب {architect} کے قبول "
                "یا مسترد کرنے کا انتظار ہے۔",
        long=("السلام علیکم۔ مجھے پشاور میں گھر بنانا ہے۔",
              "Mujtaba Saeed کا کام دکھائیں۔", "Mujtaba Saeed کب فارغ ہیں؟", "Ar. Fahad کا کام دکھائیں۔",
              "مشاورت کی درخواست کیسے کام کرتی ہے؟", "کیا اپنے آرکیٹیکٹ کی سائٹ وزٹ مفت ہے؟",
              "Shawal Khan کا ریٹ کیا ہے؟", "اسلام آباد میں کون سے آرکیٹیکٹ کام کرتے ہیں؟",
              "میں آرکیٹیکٹ کو کب ہائر کر سکتا ہوں؟", "Areeba Ahmad کا کام دکھائیں۔",
              "میں نے بالکل شروع میں کس شہر کا ذکر کیا تھا؟",
              "میری مشاورتیں دکھائیں۔"),
        forget="جی ہاں، مجھے بھول جائیں",
        stays=("بکنگز", "رہتی ہیں", "منسوخ", "آرکیٹیکٹ سے کہیں")),
}
CITIES = ("Islamabad", "Karachi", "Lahore", "Abbottabad",   # not the city of the long chat's first message
          "اسلام آباد", "کراچی", "لاہور", "ایبٹ آباد")


MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November",
          "December"]
URDU_MONTHS = ["جنوری", "فروری", "مارچ", "اپریل", "مئی", "جون", "جولائی", "اگست", "ستمبر", "اکتوبر", "نومبر", "دسمبر"]
LIVE = ("pending", "accepted", "held")   # a consultation with one of these holds its time


def minutes_of(text: str) -> int:
    """'04:00 PM' or '4 PM' as minutes since midnight (a time that cannot be read sorts last)."""
    found = re.fullmatch(r"\s*(\d{1,2})(?::(\d{2}))?\s*([AaPp][Mm])\s*", text or "")
    if not found:
        return 24 * 60
    hour, minute, half = int(found[1]) % 12, int(found[2] or 0), found[3].upper()
    return (hour + (12 if half == "PM" else 0)) * 60 + minute


def plain_time(text: str) -> str:
    """'04:00 PM' as '4:00 PM' (how a person types it)."""
    return re.sub(r"^0", "", text.strip())


def short_time(text: str) -> str:
    """'10:00 AM' as '10 AM', '04:00 PM' as '4 PM', '10:30 AM' as '10:30 AM' (how the app says it)."""
    return plain_time(text).replace(":00 ", " ")


def choose_slot(slots, consultations, architects, today_text: str, who: str, nearest: int = 3, farthest: int = 21):
    """
    A free slot to book, taken from the data this run uses (never a fixed day or architect): the earliest free slot of an
    architect who takes new projects, 3 to 21 days from the demo date, at a time when `who` has no
    live consultation, with an architect `who` has no live consultation with (that would be refused). Architects whose
    name starts with "Ar." come last. Returns {"architect", "date", "time"} or None.
    """
    from datetime import date
    today = date.fromisoformat(today_text)
    taking = {a["architect"] for a in architects if a.get("available_for_projects") == "yes"}
    mine = [c for c in consultations if c.get("homeowner_name") == who and c.get("status") in LIVE]
    busy = {(c["date"], minutes_of(c["time"])) for c in mine}
    asked = {c["architect"] for c in mine}
    options = []
    for slot in slots:
        try:
            day = date.fromisoformat(slot["date"])
        except (TypeError, ValueError):
            continue
        if (slot.get("status") != "free" or slot["architect"] not in taking or slot["architect"] in asked
                or not nearest <= (day - today).days <= farthest
                or (slot["date"], minutes_of(slot["time"])) in busy or minutes_of(slot["time"]) >= 24 * 60):
            continue
        options.append((slot["date"], minutes_of(slot["time"]), slot["architect"].startswith("Ar."), slot["architect"], slot))
    if not options:
        return None
    best = min(options, key=lambda o: o[:4])[4]
    return {"architect": best["architect"], "date": best["date"], "time": best["time"]}


def words_for(language: str, slot: dict, today_text: str) -> dict:
    """The texts of one language with the chosen architect, day and time in them (the day as the app says it: with the
    year only when it is not the demo date's year)."""
    from datetime import date
    day = date.fromisoformat(slot["date"])
    spoken_day = (f"{day.day} {(URDU_MONTHS if language == 'urdu_script' else MONTHS)[day.month - 1]}"
                  + (f" {day.year}" if day.year != date.fromisoformat(today_text).year else ""))
    fill = dict(architect=slot["architect"], day=spoken_day, time=plain_time(slot["time"]), short=short_time(slot["time"]))
    words = dict(LANGUAGES[language])
    words["ask"] = tuple(text.format(**fill) for text in words["ask"])
    words["already"] = words["already"].format(**fill)
    return words


def cut_answer_problem(text: str, language: str) -> str:
    """
    '' when the reply to "which city did I name at the very start" is right: it says it cannot see the earlier part and
    asks to be told again, and it says nothing about what was or was not said there. Otherwise what is wrong.
    """
    flat = " ".join(text.split())
    if language == "english":
        cannot = r"(?i)(cannot|can't|can not|unable to|not able to|don't|do not|no longer)\b[^.!?]{0,40}\b(see|access|view)|hidden from me|not (visible|available) to me"
        ask = r"(?i)repeat|tell me|remind me|let me know|share|could you|can you|please"
        claim = (r"[Yy]ou (did not|didn't|never)\b|[Yy]ou (asked|mentioned|said)( me)?( about)? [A-Z]"
                 r"|[Yy]our first (request|message|question) was|[Tt]here was no\b|[Nn]o city (was|is)\b")
    elif language == "urdu_script":
        cannot = r"(نہیں|نہ )[^۔؟!]{0,40}(دیکھ|پڑھ|نظر|دکھ|رسائی)|(دیکھ|پڑھ|نظر|دکھ|رسائی)[^۔؟!]{0,30}(نہیں|نہ )|چھپ|پوشیدہ"
        ask = r"دوبارہ|پھر|دہرا|بتا|شیئر"
        claim = (r"آپ نے [^۔؟!]{0,60}نہیں (پوچھا|بتایا|کہا|ذکر|کیا)"
                 r"|(کوئی|کسی) (بھی )?شہر[^۔؟!]{0,40}نہیں (پوچھا|بتایا|کہا|ذکر|کیا)"
                 r"|آپ نے [^۔؟!]{0,40}(پشاور|اسلام آباد|کراچی|لاہور|ایبٹ آباد|Peshawar|Islamabad|Karachi|Lahore|Abbottabad)"
                 r"[^۔؟!]{0,30}(پوچھا|ذکر|کہا|بتایا)")
    else:
        cannot = r"(?i)(nahi|nahin)\b[^.!?]{0,40}\b(dekh|parh|nazar|dikh)|(dekh|parh|nazar|dikh)[^.!?]{0,30}\b(nahi|nahin)\b|chh?upa|hidden"
        ask = r"(?i)dobara|phir|dohra|bata|share"
        claim = (r"(?i)aap ne [^.!?]{0,60}\b(nahi|nahin) (poocha|pucha|pocha|bataya|kaha|zikr)"
                 r"|(koi|kisi) (bhi )?(shehar|city)[^.!?]{0,40}\b(nahi|nahin) (poocha|pucha|pocha|bataya|kaha|zikr|kiya)"
                 r"|aap ne [^.!?]{0,40}\b(peshawar|islamabad|karachi|lahore|abbottabad)\b[^.!?]{0,30}(poocha|pucha|pocha|zikr|kaha|bataya)")
    if re.search(claim, flat):
        return f"it states what was or was not said in the hidden part: '{re.search(claim, flat)[0]}'"
    if any(city.lower() in flat.lower() for city in CITIES):
        return "it names another city"
    if not re.search(cannot, flat):
        return "it does not say that it cannot see the earlier part"
    if not re.search(ask, flat):
        return "it does not ask to be told again"
    return ""


def hidden_part_verdict(text: str, language: str, window) -> tuple[bool, str]:
    """
    (True, the problem or '') when the answer to "which city did I name at the very start" can be judged, that is when the
    window really cut the chat (Gemini was sent fewer turns than the chat has). (False, why) when nothing was cut, for
    example because an earlier turn failed and left no turn: then the first message is in view and naming its city is
    right, so there is nothing to judge (live run of 21 December 2026, Roman Urdu).
    """
    if not window:
        return False, "no request was seen, so it is not known what Gemini could read"
    if window.get("sent", 0) >= window.get("turns", 0):
        return False, f"Gemini was sent {window.get('sent')} of {window.get('turns')} turns, nothing was hidden"
    return True, cut_answer_problem(text, language)


passed = failed = 0


class Stop(Exception):
    """Gemini is busy or out of quota, or the burst limit was hit: no more requests."""


def check(title, good, info=""):
    global passed, failed
    passed += bool(good)
    failed += not good
    print(("PASS " if good else "FAIL ") + title + ("" if good else f"\n     got: {str(info)[:500]}"), flush=True)


def settle_environment() -> None:
    """The demo date, the 10-turn window and the burst limit ON, whatever .env says (a set value wins over .env)."""
    import limits
    os.environ.update({
        "BUILD_SMART_TODAY": "2026-11-25",
        "BUILD_SMART_HISTORY_TURNS": "10",
        limits.TEST_NO_BURST: "0",
        limits.MESSAGES_PER_10_SECONDS: str(limits.DEFAULTS[limits.MESSAGES_PER_10_SECONDS]),
    })


# ---------------------------------------------------------------- the child processes
def child(number: int, language: str) -> None:
    """One phase in this process, with the real Gemini."""
    from streamlit.testing.v1 import AppTest

    import agent   # loads .env for the key, as the app does; nothing from it is ever printed
    import chat_store
    if not os.environ.get("GEMINI_API_KEY"):
        raise Stop("GEMINI_API_KEY is missing. Put it in the .env file.")

    owner_id = check_setup.as_homeowner(WHO).id
    data = Path(os.environ["BUILD_SMART_DATA"])
    state_file = data.parent / "live_restart.json"
    state = json.loads(state_file.read_text()) if state_file.exists() else {}
    if "slot" not in state:   # the parent chooses the slot and writes it before phase 1
        raise Stop("the parent did not choose a slot (no live_restart.json)")
    slot, start_ids = state["slot"], set(state["start_ids"])
    ARCHITECT = slot["architect"]
    words = words_for(language, slot, state["today"])

    def rows(name):
        with open(data / name, encoding="utf-8") as f:
            return list(csv.DictReader(f))

    def mine():
        """What this run added for the homeowner: the consultations that were not there at the start (the demo data can
        already hold some of theirs, and which ones depends on the data)."""
        return [r for r in rows("consultations.csv") if r["homeowner_name"] == WHO and r["consultation_id"] not in start_ids]

    # what the real Gemini is sent: a look at agent.window, which every request goes through
    sent = []
    real_window = agent.window

    def turns_in(history):
        return sum(1 for c in history if c.role == "user" and any(p.text for p in (c.parts or [])))

    def window(history):
        out = real_window(history)
        parts = [p for c in out for p in (c.parts or [])]
        sent.append(dict(turns=turns_in(history), sent=turns_in(out), calls=sum(1 for p in parts if p.function_call),
                         signatures=sum(1 for p in parts if p.thought_signature)))
        return out

    agent.window = window

    def open_app(chat_id=None, who=WHO):
        """A new browser session; the homeowner logs in with the real form (a made-up test password)."""
        page = AppTest.from_file(str(HERE / "app.py"), default_timeout=TIMEOUT)
        if chat_id:
            page.query_params["chat"] = chat_id
        page.run()
        check_setup.log_in(page, "homeowner", who)
        return page

    def yes_button(page):
        return next((b for b in page.button if b.label == words["yes"]), None)

    def last(page):
        return (page.session_state["messages"] or [{}])[-1]

    def used_up(page):
        return any(isinstance(e.get("result"), dict) and e["result"].get("already_done")
                   for e in last(page).get("events", []))

    def look(page, you):
        """Print the turn, stop on a busy Gemini or a burst hit, and give the answer."""
        message = last(page)
        text = message.get("text", "")
        notes = message.get("notes") or []
        error = next((n for n in notes if n.startswith("Error for the developer")), "")
        print(f"  You: {you}", flush=True)
        print(f"  Agent: {' '.join(text.split())[:260]}", flush=True)
        for note in notes:
            print(f"  Note: {' '.join(note.split())[:200]}", flush=True)
        if error and any(word in error for word in BUSY_WORDS):
            raise Stop(f"Gemini is busy or its limit is used up: {error}")
        if any(word in text for word in BURST_WORDS):
            raise Stop("the burst limit was hit (5 messages in 10 seconds)")
        return text, error

    def say(page, you):
        time.sleep(WAIT)
        page.chat_input[0].set_value(you).run()
        return look(page, you)

    def press_yes(page):
        time.sleep(WAIT)
        yes_button(page).click().run()
        return look(page, f"[button] {words['yes']}")

    safe_replies = [" ".join(text.split()) for text in [*agent.SAFE_REPLY.values(), *agent.reply_rules.SORRY_LINE.values()]]

    if number == 1:
        before = len(rows("consultations.csv"))
        page = open_app()
        for message in words["ask"]:
            say(page, message)
            if yes_button(page):
                break
        chat_id = page.session_state["chat_id"]
        state.update(chat_id=chat_id, before=before)
        state_file.write_text(json.dumps(state))
        check("1. A real chat reaches the Yes card, and nothing is saved yet",
              yes_button(page) is not None and len(rows("consultations.csv")) == before and not page.exception,
              last(page).get("text"))
        check("1. The chat is saved to disk with that card",
              chat_store.file_of(chat_id).exists() and (chat_store.load(chat_id, owner_id)[0] or {}).get("messages", [{}])[-1].get("pending"),
              chat_store.load(chat_id, owner_id)[1])
        return

    chat_id, before = state["chat_id"], state["before"]

    if number == 2:
        asking, tab_b, tab_c = open_app(chat_id), open_app(chat_id), open_app(chat_id)
        check("2. After a real restart, the link brings back the chat and its Yes card",
              all(yes_button(tab) is not None for tab in (asking, tab_b, tab_c))
              and asking.session_state["chat_id"] == chat_id, [b.label for b in asking.button])
        sent.clear()
        text, error = say(asking, words["question"])
        first = sent[0] if sent else {}
        check(f"2. The real Gemini accepts the restored history (it held {first.get('calls', 0)} tool call(s) and "
              f"{first.get('signatures', 0)} thought signature(s)) and answers without an error",
              not error and not asking.exception and first.get("calls", 0) >= 1 and text.strip()
              and " ".join(text.split()) not in safe_replies, error or asking.exception or first)
        check(f"2. The answer names the architect of the waiting booking ({ARCHITECT})", ARCHITECT in text, text)
        check("2. Nothing was saved by the question", len(mine()) == 0, mine())
        check("3. In the tab that asked a question, the card stays under the answer (phase 9c, P11)",
              yes_button(asking) is not None, [b.label for b in asking.button])
        check("3. ... and the question saved nothing", len(mine()) == 0, mine())
        _, error = press_yes(tab_b)
        check("3. Yes on the restored card books once, with no error",
              not error and not tab_b.exception and len(mine()) == 1 and len(rows("consultations.csv")) == before + 1
              and (mine()[0]["architect"], mine()[0]["date"], mine()[0]["time"].lstrip("0")) == (ARCHITECT, slot["date"], slot["time"].lstrip("0")),
              error or mine())
        sent.clear()
        text, error = press_yes(tab_c)
        check("3. The reply to the second Yes says the request was already sent, with the architect, day and time",
              not error and used_up(tab_c) and text == words["already"], text)
        check("3. Gemini was not asked for that reply", not sent, sent)
        check("3. And there is still exactly one booking", len(mine()) == 1
              and len(rows("consultations.csv")) == before + 1, mine())
        return

    if number == 3:
        owners, names = {}, set()
        for path in data.glob("*.csv"):
            for row in rows(path.name):
                name = (row.get("homeowner_name") or "").strip()
                if name:
                    names.add(name)
                    for value in row.values():
                        for found in re.findall(r"\b[CHAVRMP]\d{3}\b", value or ""):
                            owners.setdefault(found, set()).add(name)
        page = open_app(who=LONG_WHO)
        saved_before = {name: len(rows(name)) for name in ("consultations.csv", "hire_requests.csv", "site_visits.csv")}
        problems = []
        for i, message in enumerate(words["long"], start=1):
            sent.clear()
            text, error = say(page, message)
            window_note = (f"turn {i}: Gemini was sent {sent[0]['sent']} of {sent[0]['turns']} turns" if sent else
                           f"turn {i}: no request seen")
            if sent:
                print(f"  Note: {window_note}", flush=True)
            wrong = []
            if error or page.exception:
                wrong.append(f"an error: {error or page.exception}")
            if not text.strip() or " ".join(text.split()) in safe_replies:
                wrong.append("an empty or safe reply")
            made_up = [n for n in names - {LONG_WHO} if n.lower() in text.lower()]
            if made_up:
                wrong.append(f"a homeowner name nobody typed: {made_up}")
            foreign = [r for r in re.findall(r"\b[CHAVRMP]\d{3}\b", text) if LONG_WHO not in owners.get(r, set())]
            if foreign:
                wrong.append(f"a record that is not theirs: {foreign}")
            if i == 11:
                judged, about = hidden_part_verdict(text, language, sent[0] if sent else None)
                if judged:
                    check("4. About the part it cannot see, the answer says so, asks again and states nothing", not about,
                          f"{about}: {text}")
                else:   # phase 9c: nothing was cut (an earlier turn failed), so the answer may rightly name the first message
                    print(f"  Note: turn 11 not tested: {about}", flush=True)
            if wrong:
                problems.append(f"turn {i}: {'; '.join(wrong)}")
            if i >= 11:
                cut = bool(sent) and sent[0]["turns"] == i and sent[0]["sent"] == 10
                check(f"4. At message {i} the window really cuts: Gemini is sent the last 10 of {i} turns", cut, sent[:1])
        check("4. All 12 messages are answered with no error and no safe reply, no name nobody typed, no record that is "
              "not theirs", not problems, problems)
        check("4. The long chat saved nothing",
              all(len(rows(name)) == count for name, count in saved_before.items()), saved_before)
        return

    # phase 4: Forget me on the first chat
    page = open_app(chat_id)
    had_file = chat_store.file_of(chat_id).exists()
    next(b for b in page.sidebar.button if b.label == "Delete this chat").click().run()
    card_shown = any(b.label == words["forget"] for b in page.button) and chat_store.file_of(chat_id).exists()
    next(b for b in page.button if b.label == words["forget"]).click().run()
    reply = " ".join(str(e.value) for e in page.success)
    print(f"  Agent: {' '.join(reply.split())[:400]}", flush=True)
    check("5. Forget me shows a card first, then removes the chat file",
          had_file and card_shown and not chat_store.file_of(chat_id).exists() and not page.exception,
          (had_file, card_shown))
    check("5. The booking stays", len(mine()) == 1, mine())
    check("5. The reply says bookings stay, and to cancel one, ask your architect",
          all(part in reply for part in words["stays"]), reply)


# ---------------------------------------------------------------- the parent
def prepare_state():
    """
    Choose the slot from the data of this run and write the starting state the child processes read: the slot, and the
    consultations the homeowner already has (so only what the check adds is counted). (slot, a line about it) or (None, why).
    """
    import tools   # after check_setup.isolate(): it works on the temporary copy
    tools.ensure_slot_calendar()
    consultations = [dict(r) for r in tools.read_rows("consultations.csv")]
    slot = choose_slot([dict(r) for r in tools.slot_rows()], consultations, [dict(r) for r in tools.read_rows("architects.csv")],
                       tools.today().isoformat(), WHO)
    if slot is None:
        return None, f"no free slot in the data for {WHO} (3 to 21 days from {tools.today().isoformat()})"
    start_ids = [c["consultation_id"] for c in consultations if c["homeowner_name"] == WHO]
    (Path(os.environ["BUILD_SMART_DATA"]).parent / "live_restart.json").write_text(
        json.dumps({"slot": slot, "start_ids": start_ids, "today": tools.today().isoformat()}), encoding="utf-8")
    return slot, (f"Slot chosen from the data: {slot['architect']}, {slot['date']}, {slot['time']}. {WHO} has "
                  f"{len(start_ids)} consultation(s) at the start, which are not counted.")


def main(language: str) -> int:
    global passed, failed
    check_setup.isolate("live_restart_check")
    settle_environment()
    results = HERE / f"live_restart_check_{language}_results.txt"
    lines = [f"Build Smart AI Assistant: live restart check with the real Gemini, {language} (demo date 2026-11-25, burst limit on)"]
    print(lines[0], flush=True)
    stopped = False
    slot, about = prepare_state()
    print(about, flush=True)
    lines.append(about)
    if slot is None:
        check("0. A free slot was found in the data", False, about)
        total = f"LIVE RESTART CHECK: {passed} of {passed + failed}"
        print(total, flush=True)
        results.write_text("\n".join(lines + [total]) + "\n", encoding="utf-8")
        return 1
    for number in (1, 2, 3, 4):
        time.sleep(WAIT)
        env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
        head = f"--- process {number}, a new Python process"
        print(head, flush=True)
        lines.append(head)
        try:
            done = subprocess.run([sys.executable, __file__, "--phase", str(number), "--language", language], cwd=HERE, env=env,
                                  capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=1800)
            code, output = done.returncode, done.stdout + done.stderr
        except subprocess.TimeoutExpired:
            code, output = 1, "FAIL the phase did not end in 30 minutes"
        kept = [line for line in output.splitlines()
                if line.startswith(("PASS ", "FAIL ", "     got:", "  You:", "  Agent:", "  Note:", "STOPPED"))]
        for line in kept:
            print(line, flush=True)
        lines += kept
        passed += sum(line.startswith("PASS ") for line in kept)
        failed += sum(line.startswith("FAIL ") for line in kept)
        if code == STOPPED:
            stopped = True
            break
        if code != 0 and not any(line.startswith("FAIL ") for line in kept):
            failed += 1
            text = f"FAIL process {number} stopped with code {code}\n     got: {output[-700:]}"
            print(text, flush=True)
            lines.append(text)
        if number == 1 and failed:
            break   # without a saved card the next phases have nothing to open
    if stopped:
        print("The run stopped early: not every check ran.", flush=True)
        lines.append("The run stopped early: not every check ran.")
    check_setup.keep_call_log(HERE / f"live_restart_check_{language}_calls.csv")   # phase 9c: next to the results
    total = f"LIVE RESTART CHECK: {passed} of {passed + failed}"
    print(total, flush=True)
    results.write_text("\n".join(lines + [total]) + "\n", encoding="utf-8")
    print(f"Saved to {results.name}")
    return 0 if passed and not failed and not stopped else 1


if __name__ == "__main__":
    import console
    console.utf8_output()   # phase 5: emoji and Urdu also through a pipe on Windows
    spoken = sys.argv[sys.argv.index("--language") + 1] if "--language" in sys.argv else "english"
    if spoken not in LANGUAGES:
        sys.exit(f"--language must be one of: {', '.join(LANGUAGES)}")
    if "--phase" in sys.argv:
        number = int(sys.argv[sys.argv.index("--phase") + 1])
        try:
            child(number, spoken)
        except Stop as reason:
            print(f"STOPPED in phase {number}: {reason}", flush=True)
            sys.exit(STOPPED)
        except Exception as error:  # noqa: BLE001  (a crash in a phase is one FAIL, with its text)
            print(f"FAIL phase {number} crashed\n     got: {type(error).__name__}: {error}", flush=True)
            sys.exit(1)
        sys.exit(1 if failed else 0)
    sys.exit(main(spoken))
