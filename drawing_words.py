# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
What the assistant says about the drawings, in English, Roman Urdu and Urdu (27 December 2026). No Streamlit here, no Gemini.

Gemini only chooses the step. What the person reads comes from here, made from the record (drawings.py), so nothing about a drawing can be
invented: the title, the stage, the version, who sent it when, the changes and the answers. Nobody reads the drawing itself.

    line(event, language)               the reply of a turn whose last step was about a drawing
    with_own_words(step, args, user_text, earlier)   what goes to the architect is what the person wrote, never Gemini's text
    wants_to_see(user_text, ...)        "show me the drawing": the look-up is made at once
    is_answer(earlier, user_text)       the message answers "What should change?"
"""
import re

import accounts
import drawings
import new_request
import reply_rules
import visit_facts
from project_facts import JOINS, _tokens, _turns

READ, ASK, CHANGE, APPROVE = "site_visit_drawings", "site_visit_ask_drawing", "site_visit_drawing_changes", "site_visit_approve_drawing"
STEPS = (READ, ASK, CHANGE, APPROVE)
CALLS = {CHANGE: ("site_visit", "drawing_changes"), READ: ("site_visit", "drawings")}
# A message about the drawings the architect sends, in the three languages.
DRAWING_RE = re.compile(r"\bdrawings?\b|\bnaq?sh[aeiy]\w*\b|\bnaksh[aeiy]\w*\b|\bfloor\s*plans?\b|\blayouts?\b|\bblueprints?\b|ڈرائنگ|ڈرائینگ|نقش[ہےو]",
                        re.IGNORECASE)

# "Show me an architect who makes drawings" looks for a person, not for a drawing
AN_ARCHITECT_RE = re.compile(r"(?<!\bmy )(?<!\bour )(?<!\bmere )(?<!\bmera )(?<!\bapne )(?<!\bfrom )\barchitects?\b|(?<!میرے )(?<!اپنے )آرکیٹیکٹ", re.IGNORECASE)

# {a} the architect, {title} {v} the drawing, {s} {stage} its stage, {day} a day in words, {n} a number
SAY = {
    "waiting": {
        "english": "Here is {title} from {a}: version {v} of stage {s}, {stage}. Please look at it yourself, then approve it or ask for "
                   "changes.{until}",
        "roman_urdu": "Yeh {a} ki {title} hai: stage {s}, {stage}, ka version {v}. Barah-e-karam isay khud dekhein, phir approve karein ya "
                      "tabdeeli maangein.{until}",
        "urdu_script": "یہ {a} کی {title} ہے: مرحلہ {s}، {stage}، کا ورژن {v}۔ براہ کرم اسے خود دیکھیں، پھر منظور کریں یا تبدیلی مانگیں۔{until}"},
    "answered": {   # a new version after changes
        "english": "{a} sent version {v} of {title} and answered your {changes}. Please look at the drawing yourself before you approve it."
                   "{until}",
        "roman_urdu": "{a} ne {title} ka version {v} bheja hai aur aap ki {changes} ka jawab diya hai. Approve karne se pehle drawing khud "
                      "dekh lein.{until}",
        "urdu_script": "{a} نے {title} کا ورژن {v} بھیجا ہے اور آپ کی {changes} کا جواب دیا ہے۔ منظور کرنے سے پہلے ڈرائنگ خود دیکھ لیں۔{until}"},
    "changes": {
        "english": "You asked {a} for {changes} in {title}, version {v}, on {day}. The next version has not come yet. When it comes, you get "
                   "an update here.",
        "roman_urdu": "Aap ne {day} ko {a} ko {title}, version {v}, mein {changes} karne ko kaha tha. Agla version abhi nahi aaya. Jab aaye "
                      "ga, aap ko yahan update mile ga.",
        "urdu_script": "آپ نے {day} کو {a} کو {title}، ورژن {v}، میں {changes} کرنے کو کہا تھا۔ اگلا ورژن ابھی نہیں آیا۔ جب آئے گا تو آپ کو یہاں "
                       "اپ ڈیٹ ملے گی۔"},
    "approved": {
        "english": "{title}, version {v}, is the final drawing of stage {s}, {stage}. You approved it on {day}.{next}",
        "roman_urdu": "{title}, version {v}, stage {s}, {stage}, ki final drawing hai. Aap ne isay {day} ko approve kiya tha.{next}",
        "urdu_script": "{title}، ورژن {v}، مرحلہ {s}، {stage}، کی حتمی ڈرائنگ ہے۔ آپ نے اسے {day} کو منظور کیا تھا۔{next}"},
    "old": {
        "english": "This is version {v} of {title}, an old version. The new one is version {new}.",
        "roman_urdu": "Yeh {title} ka version {v} hai, purana version. Naya version {new} hai.",
        "urdu_script": "یہ {title} کا ورژن {v} ہے، پرانا ورژن۔ نیا ورژن {new} ہے۔"},
    "none": {
        "english": "{a} has not sent a drawing yet. The next one is stage {s}, {stage}. If you like, tell me: ask for the drawing.",
        "roman_urdu": "{a} ne abhi tak koi drawing nahi bheji. Agli drawing stage {s}, {stage}, ki hai. Agar chahein to mujh se kahein: drawing "
                      "mangwa dein.",
        "urdu_script": "{a} نے ابھی تک کوئی ڈرائنگ نہیں بھیجی۔ اگلی ڈرائنگ مرحلہ {s}، {stage}، کی ہے۔ اگر چاہیں تو مجھ سے کہیں: ڈرائنگ منگوا دیں۔"},
    "none_asked": {
        "english": "{a} has not sent the drawing of stage {s}, {stage}, yet. I passed your message on, on {day}.{promise} When it comes, you "
                   "get an update here.",
        "roman_urdu": "{a} ne stage {s}, {stage}, ki drawing abhi nahi bheji. Main ne aap ka paigham {day} ko pohncha diya tha.{promise} Jab "
                      "aaye gi, aap ko yahan update mile ga.",
        "urdu_script": "{a} نے مرحلہ {s}، {stage}، کی ڈرائنگ ابھی نہیں بھیجی۔ میں نے آپ کا پیغام {day} کو پہنچا دیا تھا۔{promise} جب آئے گی تو آپ کو "
                       "یہاں اپ ڈیٹ ملے گی۔"},
    # the three steps that save: with the card, and after the yes
    "card_ask": {
        "english": "{a} has not sent the drawing of stage {s}, {stage}, yet. Shall I pass your message on?",
        "roman_urdu": "{a} ne stage {s}, {stage}, ki drawing abhi nahi bheji. Kya main aap ka paigham pohncha doon?",
        "urdu_script": "{a} نے مرحلہ {s}، {stage}، کی ڈرائنگ ابھی نہیں بھیجی۔ کیا میں آپ کا پیغام پہنچا دوں؟"},
    "done_ask": {
        "english": "I passed your message on to {a}. As soon as there is an answer, I tell you here.",
        "roman_urdu": "Main ne aap ka paigham {a} ko pohncha diya hai. Jaise hi jawab aaye ga, main aap ko yahan bata doon ga.",
        "urdu_script": "میں نے آپ کا پیغام {a} کو پہنچا دیا ہے۔ جیسے ہی جواب آئے گا، میں آپ کو یہاں بتا دوں گا۔"},
    "card_changes": {
        "english": "I made this list from your words. Is it right?",
        "roman_urdu": "Main ne yeh list aap ke apne alfaaz se banayi hai. Kya yeh theek hai?",
        "urdu_script": "میں نے یہ فہرست آپ کے اپنے الفاظ سے بنائی ہے۔ کیا یہ ٹھیک ہے؟"},
    "done_changes": {
        "english": "I sent {a} your {changes} for {title}, version {v}. When the next version comes, you get an update here.",
        "roman_urdu": "Main ne {title}, version {v}, ke liye aap ki {changes} {a} ko bhej di. Jab agla version aaye ga, aap ko yahan update "
                      "mile ga.",
        "urdu_script": "میں نے {title}، ورژن {v}، کے لیے آپ کی {changes} {a} کو بھیج دی۔ جب اگلا ورژن آئے گا تو آپ کو یہاں اپ ڈیٹ ملے گی۔"},
    "card_approve": {
        "english": "Good. Please read this card once before you say yes.",
        "roman_urdu": "Theek hai. Haan kehne se pehle yeh card aik dafa parh lein.",
        "urdu_script": "ٹھیک ہے۔ ہاں کہنے سے پہلے یہ کارڈ ایک بار پڑھ لیں۔"},
    "done_approve": {
        "english": "You approved {title}, version {v}. {a} gets an update.{next}",
        "roman_urdu": "Aap ne {title}, version {v}, approve kar di. {a} ko update mil jaye ga.{next}",
        "urdu_script": "آپ نے {title}، ورژن {v}، منظور کر دی۔ {a} کو اپ ڈیٹ مل جائے گی۔{next}"},
    # why a step is not possible
    "no_project": {
        "english": "Drawings come from your own project architect, after you accept the agreement. You have no active project yet.",
        "roman_urdu": "Drawings aap ke apne project architect bhejte hain, agreement qabool karne ke baad. Abhi aap ka koi active project nahi "
                      "hai.",
        "urdu_script": "ڈرائنگز آپ کے اپنے پروجیکٹ آرکیٹیکٹ بھیجتے ہیں، معاہدہ قبول کرنے کے بعد۔ ابھی آپ کا کوئی فعال پروجیکٹ نہیں ہے۔"},
    "which": {
        "english": "You have more than one project. Which architect do you mean: {names}?",
        "roman_urdu": "Aap ke aik se zyada project hain. Aap ka matlab kis architect se hai: {names}?",
        "urdu_script": "آپ کے ایک سے زیادہ پروجیکٹ ہیں۔ آپ کا مطلب کس آرکیٹیکٹ سے ہے: {names}؟"},
    "other_architect": {
        "english": "Drawings come only from your own project architect: {names}.",
        "roman_urdu": "Drawings sirf aap ke apne project architect se aati hain: {names}.",
        "urdu_script": "ڈرائنگز صرف آپ کے اپنے پروجیکٹ آرکیٹیکٹ سے آتی ہیں: {names}۔"},
    "nothing_yet": {
        "english": "{a} has not sent a drawing yet, so there is nothing to answer.",
        "roman_urdu": "{a} ne abhi tak koi drawing nahi bheji, is liye abhi jawab dene ko kuch nahi.",
        "urdu_script": "{a} نے ابھی تک کوئی ڈرائنگ نہیں بھیجی، اس لیے ابھی جواب دینے کو کچھ نہیں۔"},
    "asked": {
        "english": "I already passed your message on to {a}, on {day}.{promise} When the drawing comes, you get an update here.",
        "roman_urdu": "Main aap ka paigham {day} ko {a} ko pehle hi pohncha chuka hoon.{promise} Jab drawing aaye gi, aap ko yahan update "
                      "mile ga.",
        "urdu_script": "میں آپ کا پیغام {day} کو {a} کو پہلے ہی پہنچا چکا ہوں۔{promise} جب ڈرائنگ آئے گی تو آپ کو یہاں اپ ڈیٹ ملے گی۔"},
    "waits_for_you": {
        "english": "The drawing is here already: {title}, version {v}. It waits for your answer: approve it or ask for changes.",
        "roman_urdu": "Drawing aa chuki hai: {title}, version {v}. Isay aap ke jawab ka intezar hai: approve karein ya tabdeeli maangein.",
        "urdu_script": "ڈرائنگ آ چکی ہے: {title}، ورژن {v}۔ اسے آپ کے جواب کا انتظار ہے: منظور کریں یا تبدیلی مانگیں۔"},
    "not_seen": {
        "english": "Please look at the drawing first. It is below: {title}, version {v}. Then tell me again.",
        "roman_urdu": "Barah-e-karam pehle drawing dekh lein. Yeh neeche hai: {title}, version {v}. Phir mujhe dobara batayein.",
        "urdu_script": "براہ کرم پہلے ڈرائنگ دیکھ لیں۔ یہ نیچے ہے: {title}، ورژن {v}۔ پھر مجھے دوبارہ بتائیں۔"},
    "changed": {   # the drawing on the card was answered elsewhere, or a newer version came
        "english": "This changed meanwhile, so nothing was saved. The newest drawing is {title}, version {v}. Please look at it and tell me again.",
        "roman_urdu": "Is dauran yeh badal gaya, is liye kuch save nahi hua. Sab se nayi drawing {title}, version {v}, hai. Barah-e-karam isay dekh kar "
                      "mujhe dobara batayein.",
        "urdu_script": "اس دوران یہ بدل گیا، اس لیے کچھ محفوظ نہیں ہوا۔ سب سے نئی ڈرائنگ {title}، ورژن {v}، ہے۔ براہ کرم اسے دیکھ کر مجھے دوبارہ بتائیں۔"},
    "changed_all": {   # and the drawing on the card is not there any more
        "english": "This changed meanwhile, so nothing was saved. Please look at the newest drawing and tell me again.",
        "roman_urdu": "Is dauran yeh badal gaya, is liye kuch save nahi hua. Barah-e-karam sab se nayi drawing dekh kar mujhe dobara batayein.",
        "urdu_script": "اس دوران یہ بدل گیا، اس لیے کچھ محفوظ نہیں ہوا۔ براہ کرم سب سے نئی ڈرائنگ دیکھ کر مجھے دوبارہ بتائیں۔"},
    "no_changes": {
        "english": "What should change in {title}? Please write it in your own words, and I make a clear list for {a}.",
        "roman_urdu": "{title} mein kya badalna chahiye? Barah-e-karam apne alfaaz mein likhein, main {a} ke liye aik saaf list bana doon ga.",
        "urdu_script": "{title} میں کیا بدلنا چاہیے؟ براہ کرم اپنے الفاظ میں لکھیں، میں {a} کے لیے ایک صاف فہرست بنا دوں گا۔"},
    "too_many": {
        "english": "One list holds at most {most} changes. Please name the most important ones.",
        "roman_urdu": "Aik list mein zyada se zyada {most} tabdeeliyan ho sakti hain. Barah-e-karam sab se zaroori batayein.",
        "urdu_script": "ایک فہرست میں زیادہ سے زیادہ {most} تبدیلیاں ہو سکتی ہیں۔ براہ کرم سب سے ضروری بتائیں۔"},
    "all_done": {
        "english": "All four stages are approved. {a} has nothing more to send here.",
        "roman_urdu": "Charon stages approve ho chuki hain. {a} ko yahan aur kuch nahi bhejna.",
        "urdu_script": "چاروں مراحل منظور ہو چکے ہیں۔ {a} کو یہاں اور کچھ نہیں بھیجنا۔"},
    "no_version": {
        "english": "There is no such drawing. {a} sent: {names}.",
        "roman_urdu": "Aisi koi drawing nahi hai. {a} ne yeh bheji hain: {names}.",
        "urdu_script": "ایسی کوئی ڈرائنگ نہیں ہے۔ {a} نے یہ بھیجی ہیں: {names}۔"},
}
UNTIL = {"english": " Your agreement asks for an answer by {day}.", "roman_urdu": " Aap ke agreement ke mutabiq jawab {day} tak dena hai.",
         "urdu_script": " آپ کے معاہدے کے مطابق جواب {day} تک دینا ہے۔"}
PROMISE = {"english": " {a} said that it comes by {day}.", "roman_urdu": " {a} ke mutabiq yeh {day} tak aaye gi.",
           "urdu_script": " {a} کے مطابق یہ {day} تک آئے گی۔"}
NEXT = {"english": " Next comes stage {n}, {name}. A builder needs the drawings of stage 4.",
        "roman_urdu": " Agla marhala stage {n}, {name}, hai. Builder ko stage 4 ki drawings chahiye hoti hain.",
        "urdu_script": " اگلا مرحلہ {n}، {name}، ہے۔ بلڈر کو مرحلہ 4 کی ڈرائنگز چاہیے ہوتی ہیں۔"}
LAST = {"english": " These are the drawings for the builder.", "roman_urdu": " Yeh builder ke liye drawings hain.",
        "urdu_script": " یہ بلڈر کے لیے ڈرائنگز ہیں۔"}
CHANGES = {"english": ("1 change", "{n} changes"), "roman_urdu": ("1 tabdeeli", "{n} tabdeeliyan"), "urdu_script": ("1 تبدیلی", "{n} تبدیلیاں")}
OF_THE_CHANGES = {"english": ("change", "{n} changes"), "roman_urdu": ("tabdeeli", "{n} tabdeeliyon"), "urdu_script": ("تبدیلی", "{n} تبدیلیوں")}
VERSION = {"english": "{title}, version {v}", "roman_urdu": "{title}, version {v}", "urdu_script": "{title}، ورژن {v}"}


def _many(words: dict, count: int, language: str) -> str:
    return words[language][count != 1].format(n=count)


def after(stage: int, language: str) -> str:
    """What comes after an approved stage."""
    name = drawings.stage_name(stage + 1, language)
    return NEXT[language].format(n=stage + 1, name=name) if name else LAST[language]


def _names(items: list, language: str) -> str:
    return ("، " if language == "urdu_script" else ", ").join(items)


def line(event: dict, language: str) -> str:
    """What the person reads for the result of one drawing step, or '' when another lock stopped it (then Gemini explains that one)."""
    step, result = event.get("name"), event.get("result") or {}
    language = language if language in UNTIL else "english"
    if step not in STEPS or result.get("already_done"):
        return ""
    card = (result.get("pending") or {}).get("drawing_card") if result.get("needs_confirmation") else None
    d = card or result.get("drawing") or {}
    day = lambda value: reply_rules.spoken_day(value, language) if value else ""   # noqa: E731
    architect = d.get("architect") or result.get("architect") or ""
    stage = d.get("stage") or result.get("stage") or 0
    count = len(d.get("changes") or d.get("changes_asked") or d.get("answers") or [])
    promised = (card or result).get("promised")
    values = {"a": architect, "title": d.get("title", ""), "v": d.get("version", ""), "s": stage, "stage": drawings.stage_name(stage, language),
              "until": UNTIL[language].format(day=day(d["answer_by"])) if d.get("answer_by") else "", "day": day(d.get("decided_on") or result.get("asked_on")),
              "changes": _many(CHANGES, count, language), "next": after(int(stage or 0), language), "most": drawings.WISHES_MAX, "new": "",
              "promise": PROMISE[language].format(a=architect, day=day(promised)) if promised else "",
              "names": _names(result.get("architects") or [], language)}
    kind = _kind_of(step, result, card, d)
    if kind == "answered":
        values["changes"] = _many(OF_THE_CHANGES, count, language)
    if kind == "old":
        same = [x["version"] for x in result.get("drawings") or [] if x["stage"] == stage]
        values["new"] = max(same, default="")
    if kind == "no_version":
        values["names"] = _names([VERSION[language].format(title=x["title"], v=x["version"]) for x in result.get("versions") or []], language)
    return SAY[kind][language].format(**values) if kind in SAY else ""


def _kind_of(step: str, result: dict, card: dict | None, d: dict) -> str:
    what = {ASK: "ask", CHANGE: "changes", APPROVE: "approve"}.get(step)
    if card is not None:
        return f"card_{what}"
    if not result.get("ok"):
        why = result.get("why", "")
        if why == "changed" and not d:
            return "changed_all"
        return {"changes_sent": "changes", "approved_before": "approved"}.get(why, why)
    if what:
        return f"done_{what}"
    if not d:
        return "none_asked" if result.get("asked_on") else "none"
    if not d.get("newest"):
        return "old"
    return "answered" if d["status"] == drawings.WAITING and d.get("answers") else d["status"]


# ---------- the changes, in the person's own words ----------
SENTENCE_RE = re.compile(r"(?<=[.!?؟۔;؛])\s+|\n+|\s*(?:^|\s)(?:\d{1,2}[.)]|[-•])\s+")
TALK = frozenset(
    "yes ok okay please plz thanks thank shukriya theek thik hai hain haan ji good nice great drawing drawings plan version send tell ask "
    "change changes want need needed some few little bit make her him it this that is was be been i we you your aap ap mujhe hum main "
    "have has had looked look saw seen opened open dekh dekha dekhi dekhli li liya karein kar karna karni karne dein do den de chahiye "
    "chahiyein tabdeeli tabdeeliyan badal badlein badalna badalni naqsha architect ko ne se kuch koi thori thora "
    "جی ہاں شکریہ ٹھیک ہے ہیں ڈرائنگ نقشہ تبدیلی تبدیلیاں کریں کر کرنا کرنی دیں دو آرکیٹیکٹ مجھے کچھ کوئی چاہیے چاہییں چاہئیں براہ کرم میں "
    "نے دیکھ لی لیا دیکھی ہم آپ".split())
SENT_RE = re.compile("When the next version comes|Jab agla version aaye|جب اگلا ورژن آئے گا")   # the list before this one went out
# These words never say which thing is meant. Live run of 27 December 2026: "is" alone put "Is there a new drawing for my house?" on the list
WEAK = TALK | frozenset(
    "there here new old way keep too also still very really more less now then today first second third last next one two house home ghar "
    "makan bhi abhi naya nayi naye purana purani purane wala wali wale گھر مکان بھی ابھی نیا نئی نئے پرانا پرانی پرانے والا والی والے".split())
# A question that is a wish ("Can the kitchen be bigger?"), and none that only asks ("Is the drawing of the kitchen ready?")
WISH_RE = re.compile(r"\b(?:can|could|would|possible)\b|\bsakt[aie]\b|سکت[اےی]", re.IGNORECASE)
ON_RE = re.compile(r"\b(?:on|in|par|pe|mein)\b|پر", re.IGNORECASE)   # "show the stairs on the plan" is a change, "show me the plan" is none


def _says_something(text: str) -> bool:
    return any(word not in JOINS and word not in TALK and len(word) > 1 for word, _, _ in _tokens(text))


def asks(text: str) -> bool:
    """A question, not a wish: "the window must be free" uses a word of the calendar (new_request.py) and asks nothing."""
    return new_request.is_question(text) and not (new_request.FREE_RE.search(text) and not re.search(r"[?؟]", text))


def _sentences(text: str, content: list = ()) -> list[str]:
    """The sentences of a message that can be a change: no thanks, no "I saw it", and no question, except a wish about a thing that Gemini
    put on the list ("Can the kitchen be bigger?")."""
    found = [" ".join(s.split()).strip(" ,،") for s in SENTENCE_RE.split(str(text or "")) if s and s.strip()]
    return [s for s in found if _says_something(s) and (not asks(s) or _wished(s, content))]


def _wished(text: str, content: list) -> bool:
    """It reads as a question and still is a wish: "Can the kitchen be bigger?", "Show the stairs on the plan", but not "Is the drawing of
    the kitchen ready?" and not "Show me the drawing of the kitchen"."""
    if not _about(text, content):
        return False
    if reply_rules.SHOW_VERB_RE.search(text):
        return bool(ON_RE.search(text)) or not (re.search(r"[?؟]", text) or DRAWING_RE.search(text))
    return bool(WISH_RE.search(text))


def _things(sent: str) -> list[str]:
    """The words of Gemini's text that say which thing is meant: the kitchen, the porch."""
    return [word for word in visit_facts._content(sent) if word not in WEAK and len(word) > 1]


def _about(text: str, content: list) -> bool:
    return any(visit_facts._match(word, wanted) for word, _, _ in _tokens(text) for wanted in content)


def own_changes(sent: str, user_text: str, earlier: list) -> str:
    """
    The list of changes, one on each line: the person's own sentences, so no word of the list is Gemini's. Gemini's text only says in
    which of their last messages they are; a message with one of them counts as a whole, because a change that is missing would be worse
    than a sentence too much (the person reads the list before it goes out). '' when nothing was said: then the code asks.
    """
    recent = []
    for before, said in reversed(_turns(earlier, user_text)[-4:]):
        recent.insert(0, said)
        if SENT_RE.search(before):
            break
    content = _things(sent)
    found = [s for said in recent if _about(said, content) for s in _sentences(said, content)]
    return "\n".join((found or _sentences(user_text))[:drawings.WISHES_MAX])


ASKED = tuple(text.split("{")[0 if language == "english" else 1].split("}")[-1].strip() for language, text in SAY["no_changes"].items())


def is_answer(earlier: list, user_text: str) -> bool:
    """The person answers "What should change in the plan?" with something that can be a change."""
    before = _turns(earlier, user_text)[-1][0]
    return any(text and text in before for text in ASKED) and _says_something(user_text) and not asks(user_text) and not (
        new_request._kinds(user_text) or set(w for w, _, _ in _tokens(user_text)) & {"cancel", "stop", "nothing", "منسوخ"})


def own_words(user_text: str, earlier: list) -> str:
    """The message that goes to the architect with "please send me the drawing": the newest one of the person that speaks of it."""
    for _, said in reversed(_turns(earlier, user_text)):
        if DRAWING_RE.search(said):
            return " ".join(said.split())
    return " ".join(str(user_text or "").split())


# "Leave out the second one", "only the kitchen": then the list on the card gets shorter
FEWER_RE = re.compile(r"\b(?:remove|delete|drop|leave\s+out|without|only|just|instead|not|hata|nikal|nikaal|sirf|nahi|nahin|bajaye)\b|ہٹا|نکال|صرف|نہیں|بجائے",
                      re.IGNORECASE)


ALL_RE = re.compile(r"\b(?:both|all|everything|instead|dono|donon|sab|saari|saare|tamam|bajaye)\b|دونوں|سب|تمام|بجائے", re.IGNORECASE)


def with_own_words(step: str, args: dict, user_text: str, earlier: list, card: dict | None = None) -> dict:
    """The inputs of a step with the person's own words in place of Gemini's. card: the request that waits for their Yes: what they
    write now adds to its list."""
    if step == ASK:
        return dict(args, words=own_words(user_text, earlier))
    if step != CHANGE:
        return args
    sent = args.get("changes") or ""
    before = str((card.get("args") or {}).get("changes") or "").splitlines() if card and card.get("tool") == CHANGE else []
    if not before:
        return dict(args, changes=own_changes(sent, user_text, earlier))
    if FEWER_RE.search(user_text):
        left = [line for line in before if _about(line, _things(sent))]
        if not left and _things(sent) and ALL_RE.search(user_text):   # "Forget both, only make the stairs wider"
            return dict(args, changes=own_changes(sent, user_text, []))
        return dict(args, changes="\n".join(left if 0 < len(left) < len(before) else before + _sentences(user_text)))
    return dict(args, changes="\n".join(before + [s for s in _sentences(user_text) if s not in before]))


def wants_to_see(user_text: str, show_verb: re.Pattern, not_a_read: re.Pattern) -> tuple[str, str] | None:
    """The call when a message only asks to see the drawings, and the person has a project; else None."""
    text = str(user_text or "").replace("’", "'")
    if len(text.split()) > 14 or not DRAWING_RE.search(text) or not show_verb.search(text) or not_a_read.search(text) or AN_ARCHITECT_RE.search(text):
        return None
    return CALLS[READ] if drawings.projects_of(accounts.current()) else None
