# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
"The meeting was held": the homeowner says so in the chat (class of 24 December 2026). No Streamlit here, no Gemini.

Only the architect's own confirmation (Meeting held on the architect side) opens hiring; the homeowner's word never does. In class
the homeowner wrote "meeting was held with areeba, now i want to hire her", and nothing of it reached the architect. Now the agent
asks, with the usual Yes card, whether it should ask the architect for that confirmation. After Yes the architect gets one update
for that consultation, once (tools.consultation_ask_confirmation), and its Open leads to Meetings to confirm.

    said_held(text)              the person says that a meeting took place: no question, no plan, no "not" (three languages)
    wants_it(text)               the person asks for it in so many words: "please ask Areeba to confirm the meeting"
    asks_for_it(text, earlier)   this message starts the step: there is a meeting to ask about (or the person names which one)
    line(event, language)        the code's own words: above the card, after Yes, and why it is not possible
"""
import re

import accounts
import new_request
import reply_rules
import tools

STEP = "consultation_ask_confirmation"
CALL = ("consultation", "ask_confirmation")

# ---------- "the meeting was held" in English, Roman Urdu and Urdu ----------
MEETING = r"(?:meetings?|meating|consultations?|mula+qa+t|میٹنگ|ملاقات|مشاورت|کنسلٹیشن)"
FEW = r"(?:\s+[\w'’.]+){0,5}?"   # "the meeting (with Areeba Ahmad) was held"
HELD_RE = re.compile("|".join((
    rf"\b{MEETING}{FEW}\s+(?:(?:was|is|were|has\s+been|have\s+been|got)\s+(?:already\s+|just\s+|now\s+|finally\s+|also\s+)*"
    r"(?:held|done|over|finished|completed?|conducted)|(?:has\s+|have\s+)?tak(?:en|es)\s+place|took\s+place|happened|went\s+\w+"
    r"|held|done|completed|finished)\b",
    r"\b(?:we|i)(?:['’]ve|\s+have|\s+had)?(?:\s+(?:already|just|also|both|finally))*\s+met\b|^\W*(?:already\s+)?met\s+\w+",
    r"\b(?:we|i)(?:['’]ve|\s+have)?(?:\s+(?:already|just|also|both|finally))*\s+(?:had|held|attended|finished|completed|done)"
    rf"(?:\s+(?:the|our|my|a|this|that|first|one|good|great|nice|short|online|consultation))*\s+{MEETING}\b",
    rf"\b{MEETING}{FEW}\s+(?:ho\s*(?:ga+(?:y?[iey]+|ya)|gy[iea]+|chuk\w+)|hu[iw]y?i?|kar\s*(?:li|liya|chuk\w+)|mukam+al|khatam)\b",
    r"\bse\s+mil\s+(?:chuk\w+|li\w+|aa?y\w+)\b|\bhum\s+(?:\w+\s+)?mil\s+chuke\b|\bse\s+mil[aeiy]\s+(?:th[aei]|hain?|hoon|hun)\b",
    rf"\b{MEETING}(?:\s+\S+){{0,5}}?\s+(?:ہو\s*گ(?:ئی|ئ|یی|یا)|ہو\s*چک\w+|ہوئی|ہوئ|کر\s*لی|کر\s*چک\w+|مکمل)",
    r"سے\s+مل\s+(?:چک\w+|لی\w+|آی\w+)|ہم\s+(?:\S+\s+)?مل\s+چکے|سے\s+(?:ملا|ملی|ملے)\s+(?:تھ\w|ہ\w+)")), re.IGNORECASE)
# The parts of a message that can each be a statement: "the meeting was held, | can I hire her?"
PART_RE = re.compile(r"([.,;:!?؟۔،\n]+)|\b(?:but|and|so|then|now|lekin|magar|aur|phir|ab)\b|(?<!\w)(?:لیکن|مگر|اور|پھر|اب)(?!\w)",
                     re.IGNORECASE)
NOT_RE = re.compile(r"\b(?:not|no|never|without|\w+n['’]t|nahi|nahin|nahe|nai|na|mat|baghair|bina)\b|نہیں|(?<!\w)نہ(?!\w)|بغیر",
                    re.IGNORECASE)
PLAN_RE = re.compile(   # before the statement: a plan or a condition, not something that took place
    r"\b(?:will|shall|should|would|must|can|could|may|might|to\s+be|going\s+to|if|when|whenever|unless|until|till|whether|after|"
    r"(?:once|before)\s+(?:the|our|my|we|i)|agar|jab|jaise|tomorrow)\b|(?<!\w)(?:اگر|جب|جیسے)(?!\w)", re.IGNORECASE)
ASKS_BEFORE_RE = re.compile(r"(?:^|\s)(?:was|is|has|have|did|were|does|do|when|what|why|how|who|which|where|kya|kia|kab|کیا|کب)"
                            r"(?:\s+(?:the|our|my|your|this|that|we|i|you|meri|hamari|hum|ہماری|میری|ہم))*\s*$", re.IGNORECASE)
ASKS_AFTER_RE = re.compile(r"^(?:\s+(?:hai|he|hain|thi|ہے|تھی))?\s+(?:kya|kia|کیا)(?!\w)", re.IGNORECASE)


ASK_THEM_RE = re.compile(   # "please ask Areeba to confirm the meeting"
    r"\b(?:ask|tell|request|remind|message|inform)\b.{0,60}\bconfirm"
    r"|\b(?:tasdeeq|confirm\w*)\b.{0,40}\b(?:kar[wv]a\w*|maa?ng\w*|poo?ch\w*)\b"
    r"|\b(?:kahein|kehein|kahen|kaho|bolein|bolo|poochein|poochen|pochein)\b.{0,60}\b(?:tasdeeq|confirm)"
    r"|تصدیق.{0,40}(?:مانگ|کروا|پوچھ)|(?:کہیں|پوچھیں|بولیں).{0,60}تصدیق", re.IGNORECASE)
OTHER_THING_RE = re.compile(r"\b(?:hire|hiring|agreements?|contracts?|visits?|reports?|bookings?|slots?|times?)\b|ہائر|معاہد|وزٹ|رپورٹ|بکنگ",
                            re.IGNORECASE)
DID_YOU_RE = re.compile(r"^\W*(?:did|have|has|had|when|why|who|kab|kyun|kisne|kya\s+(?:aap|ap)\s+ne)\b|^\W*(?:کب|کیوں|کیا\s+آپ\s+نے)",
                        re.IGNORECASE)


def _parts(text: str) -> list[tuple[str, str]]:
    """(one part, the marks right behind it): 'The meeting was held?' is one part with '?' behind it."""
    found, start = [], 0
    for mark in PART_RE.finditer(text):
        found.append((text[start:mark.start()], mark[1] or ""))
        start = mark.end()
    return [*found, (text[start:], "")]


def said_held(text: str) -> bool:
    """The person says that a meeting or consultation took place: a statement, no question, no plan, no "not"."""
    for part, behind in _parts(str(text or "")):
        for held in HELD_RE.finditer(part):
            before, after = part[:held.start()], part[held.end():]
            near = held[0] + " " + " ".join(after.split()[:2])   # "meeting hui nahi": the "not" can stand behind
            if (NOT_RE.search(near) or NOT_RE.search(" ".join(before.split()[-3:])) or PLAN_RE.search(before + held[0])
                    or ASKS_BEFORE_RE.search(before) or ASKS_AFTER_RE.search(after)):
                continue
            if re.search(r"[?؟]", behind) and len(after.split()) < 4:   # "held?" asks, "held can I hire her now?" says it first
                continue
            return True
    return False


def wants_it(text: str) -> bool:
    """The person asks for the confirmation itself, not whether it was asked for, and not about another thing."""
    text = str(text or "")
    return bool(ASK_THEM_RE.search(text)) and not (OTHER_THING_RE.search(text) or NOT_RE.search(text) or DID_YOU_RE.search(text))


# ---------- when a message starts the step ----------
def _accepted() -> list[dict]:
    """The signed-in homeowner's accepted consultations."""
    me = accounts.current()
    return [c for c in tools.rows_of("consultations.csv", me) if c["status"] == "accepted"] if me and me.role == "homeowner" else []


def _named(text: str, mine: list[dict]) -> set[str]:
    """The architects a text names (lower case); of the person's own architects, one word of the name is enough ("areeba")."""
    full = new_request.architects_in(text)
    if full:
        return {name.lower() for name in full}
    words, heard = set(re.findall(r"[a-z]+", text.lower())), new_request._urdu_sounds(text)
    return {c["architect"].lower() for c in mine if any(
        len(w) > 2 and (w in words or new_request._sounds(w) in heard) for w in tools.name_words(c["architect"]))}


def asks_for_it(user_text: str, earlier: list) -> bool:
    """
    The person says that the meeting was held, and there is one to ask about: accepted, with no confirmation yet. Also when they
    answer the code's question "which architect did you meet?" with a name. Where the architect has already confirmed a meeting
    and no other one has started, hiring is open, and the message takes the usual way.
    """
    before = next(("".join(p.text or "" for p in (c.parts or []) if not p.thought) for c in reversed(earlier)
                   if c.role == "model" and any(p.text for p in (c.parts or []))), "")
    answers = any(words in before for words in WHICH_WORDS.values()) and not new_request.is_question(user_text)
    if not (answers or said_held(user_text) or wants_it(user_text)):
        return False
    mine = _accepted()
    named = _named(user_text, mine)
    if answers and not named and not (said_held(user_text) or wants_it(user_text)):
        return False
    mine = [c for c in mine if not named or c["architect"].lower() in named]
    confirmations = tools.read_rows("meeting_confirmations.csv")
    open_ones = [c for c in mine if not tools.confirmation_of(c, confirmations)]
    return any(tools.time_passed(c["date"], c["time"]) for c in open_ones) or bool(open_ones and len(open_ones) == len(mine))


def with_name(args: dict, user_text: str) -> dict:
    """The architect the person named in this message counts, whatever Gemini sent."""
    named = _named(user_text, _accepted())
    return dict(args, architect=next(iter(named))) if len(named) == 1 else args


# ---------- the code's own words ----------
WHICH_WORDS = {"english": "Which architect did you meet", "roman_urdu": "Aap kis architect se mile the",
               "urdu_script": "آپ کس آرکیٹیکٹ سے ملے تھے"}
LINES = {   # {a} the architect, {when} the day and time of the meeting, {asked} the day it was asked
    "card": {
        "english": "Only {a} can confirm that your meeting on {when} was held, and that opens hiring. Should I ask {a} for the "
                   "confirmation?",
        "roman_urdu": "Sirf {a} tasdeeq kar sakte hain ke {when} wali meeting ho chuki hai, aur isi se hiring khulti hai. Kya main "
                      "{a} se tasdeeq maangun?",
        "urdu_script": "صرف {a} تصدیق کر سکتے ہیں کہ {when} والی ملاقات ہو چکی ہے، اور اسی سے ہائرنگ کھلتی ہے۔ کیا میں {a} سے تصدیق "
                       "مانگوں؟"},
    "sent": {
        "english": "I asked {a} to confirm your meeting on {when}. When they confirm it, you get an update here, and then you can "
                   "send the hire request.",
        "roman_urdu": "Main ne {a} se {when} wali meeting ki tasdeeq maang li hai. Jab woh tasdeeq karein ge, aap ko yahan update "
                      "mile ga, phir aap hire request bhej sakte hain.",
        "urdu_script": "میں نے {a} سے {when} والی ملاقات کی تصدیق مانگ لی ہے۔ جب وہ تصدیق کریں گے تو آپ کو یہاں اپ ڈیٹ ملے گی، پھر آپ "
                       "ہائر کی درخواست بھیج سکتے ہیں۔"},
    "asked": {
        "english": "{a} was already asked to confirm your meeting on {when} (on {asked}). When they confirm it, you get an update "
                   "here, and hiring opens.",
        "roman_urdu": "{a} se {when} wali meeting ki tasdeeq pehle hi maangi ja chuki hai ({asked} ko). Jab woh tasdeeq karein ge, "
                      "aap ko yahan update mile ga aur hiring khul jaye gi.",
        "urdu_script": "{a} سے {when} والی ملاقات کی تصدیق پہلے ہی مانگی جا چکی ہے ({asked} کو)۔ جب وہ تصدیق کریں گے تو آپ کو یہاں اپ "
                       "ڈیٹ ملے گی اور ہائرنگ کھل جائے گی۔"},
    "not_started": {
        "english": "Your meeting with {a} is on {when}. I can ask {a} to confirm it only after it has started. Tell me then.",
        "roman_urdu": "{a} ke saath aap ki meeting {when} ko hai. Main tasdeeq us ke shuru hone ke baad hi maang sakta hoon. Us waqt "
                      "mujhe batayein.",
        "urdu_script": "{a} کے ساتھ آپ کی ملاقات {when} کو ہے۔ میں تصدیق اس کے شروع ہونے کے بعد ہی مانگ سکتا ہوں۔ اس وقت مجھے "
                       "بتائیں۔"},
    "confirmed": {
        "english": "{a} has already confirmed your meeting on {when}, so hiring is open. Tell me about your project and I prepare the "
                   "hire request.",
        "roman_urdu": "{a} aap ki {when} wali meeting ki tasdeeq pehle hi kar chuke hain, is liye hiring khuli hai. Apne project ke "
                      "baare mein batayein, main hire request tayyar karta hoon.",
        "urdu_script": "{a} آپ کی {when} والی ملاقات کی تصدیق پہلے ہی کر چکے ہیں، اس لیے ہائرنگ کھلی ہے۔ اپنے پروجیکٹ کے بارے میں "
                       "بتائیں، میں ہائر کی درخواست تیار کرتا ہوں۔"},
    "no_meeting": {
        "english": "I find no accepted consultation of yours that waits for this confirmation. First book a consultation, and the "
                   "architect accepts it.",
        "roman_urdu": "Mujhe aap ki koi accept ki hui consultation nahi mili jise tasdeeq ka intezar ho. Pehle consultation book "
                      "karein, phir architect use accept karein ge.",
        "urdu_script": "مجھے آپ کی کوئی قبول کی ہوئی مشاورت نہیں ملی جسے تصدیق کا انتظار ہو۔ پہلے مشاورت بک کریں، پھر آرکیٹیکٹ اسے "
                       "قبول کریں گے۔"},
    "which": {language: words + {"english": ": {names}?", "roman_urdu": ": {names}?", "urdu_script": ": {names}؟"}[language]
              for language, words in WHICH_WORDS.items()},
}
OR = {"english": " or ", "roman_urdu": " ya ", "urdu_script": " یا "}


def _when(day: str, time: str, language: str) -> str:
    return " ".join(x for x in (reply_rules.spoken_day(day, language), reply_rules.spoken_time(time or "")) if x).strip()


def line(event: dict, language: str) -> str:
    """What the person reads for this step's result, or '' when another lock stopped it (then Gemini explains that one)."""
    result = event.get("result") or {}
    language = language if language in WHICH_WORDS else "english"
    waits = result.get("needs_confirmation")
    kind = "card" if waits else "sent" if result.get("ok") else result.get("why", "")
    if kind not in LINES:
        return ""
    about = ((result.get("pending") or {}).get("meeting") if waits else result.get("meeting")) or {}
    return LINES[kind][language].format(
        a=about.get("architect", ""), when=_when(about.get("date", ""), about.get("time", ""), language),
        asked=reply_rules.spoken_day(str(result.get("asked_at") or "")[:10], language),
        names=OR[language].join(result.get("architects") or []))
