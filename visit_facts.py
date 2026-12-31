# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
What the architect shall check on a site visit comes only from the person (27 December 2026).

The visit request needs a purpose, so when nobody had said one, Gemini wrote its own ("General site inspection"), and the architect
read it as the homeowner's wish. The same idea as in project_facts.py: Gemini reads the words, and the code only checks that they were
really said, in English, Roman Urdu or Urdu.

  - every word of Gemini's text that says something was said by the person: it stays as it is
  - else the person's own words about it, from their newest message: "wall mein daraar hai" for "Check the crack in the wall"
  - else the answer to the one short question the code asks here
  - else the code asks that question; the visit is not sent, and no word of Gemini's gets on the card

The note is optional: a note the person did not say gives way to their own words, or is left out.
"""
import re

import new_request
import project_facts
from project_facts import BESIDE, JOINS, NOT, STOP, _heard_as, _same_word, _tokens, _turns, _words

STEP = "site_visit_request"
ASK = {"english": "What should the architect check on this visit? For example the foundation, the steel or a crack in a wall.",
       "roman_urdu": "Is visit mein architect kya check karein? Maslan foundation, sariya, ya deewar ki koi daraar.",
       "urdu_script": "اس وزٹ میں آرکیٹیکٹ کیا چیک کریں؟ مثلاً بنیاد، سریا، یا دیوار کی کوئی دراڑ۔"}

# Words that only say that somebody comes and looks: alone they are no purpose, and Gemini may add them ("Foundation check").
LOOKS = new_request.LOOK_WORDS | frozenset(
    "checked inspected visit visits site review reviewing look looking examine examination assess assessment verify verification general "
    "overall purpose please architect muayna muaina jaiza jayza dekhne dekhna wazit "
    "وزٹ سائٹ جائزہ عمومی مقصد آرکیٹیکٹ".split())
# One thing on a building site, with the words people use for it. It only finds the person's own words, it never replaces them.
THINGS = [line.split() for line in """
foundation foundations footing footings bunyad buniyad bunyaad بنیاد بنیادیں بنیادوں فاؤنڈیشن
column columns pillar pillars satoon sutoon ستون ستونوں کالم پلر
beam beams بیم
steel sariya saria sarya sariye iron rebar reinforcement stirrup stirrups سریا سریے سریہ اسٹیل سٹیل
roof slab chhat chat lenter lanter چھت سلیب لینٹر
wall walls deewar deewaar diwar diwaar deewarein deewaron دیوار دیواریں دیواروں
crack cracks cracked daraar darar daraarein darar دراڑ دراڑیں
floor floors flooring farsh فرش
tile tiles ٹائل ٹائلیں
plumbing pipe pipes پلمبنگ پائپ
electrical electric electricity wiring bijli بجلی وائرنگ
brick bricks brickwork masonry eent eentein اینٹ اینٹیں چنائی
excavation digging khudai khudaai کھدائی
water leak leaks leakage leaking seepage damp pani paani seelan پانی سیلن لیکج
paint painting rang رنگ پینٹ
door doors darwaza darwaze دروازہ دروازے
window windows khirki khirkiyan کھڑکی کھڑکیاں
stairs stair staircase stairwell seerhi seerhiyan سیڑھی سیڑھیاں
measurement measurements measure measuring naap paimaish ناپ پیمائش
progress work kaam peshraft کام پیشرفت
quality mayar mayaar معیار کوالٹی
plot land zameen پلاٹ زمین
concrete cement کنکریٹ سیمنٹ
kitchen kitchens کچن باورچی
bathroom bathrooms washroom washrooms باتھ واش
""".strip().splitlines()]
THING_OF = {word: number for number, words in enumerate(THINGS) for word in words}
# Where the words about the time of the visit begin: they are no part of what is checked.
WHEN = frozenset(
    "am pm baje bajay baja o clock hour hours ghante ghanta minutes today tomorrow kal parson aaj monday tuesday wednesday thursday friday "
    "saturday sunday somwar mangal budh jumerat juma hafta itwar january february march april may june july august september october "
    "november december jan feb mar apr jun jul aug sep oct nov dec subah dopahar shaam sham morning afternoon evening "
    "بجے گھنٹے گھنٹہ کل پرسوں آج صبح دوپہر شام جنوری فروری مارچ اپریل مئی جون جولائی اگست ستمبر اکتوبر نومبر دسمبر پیر منگل بدھ جمعرات جمعہ "
    "ہفتہ اتوار".split())
BREAK_RE = re.compile(r"[?!؟۔;؛\n,،:]|\.(?=\s|$)|\s(?:taake|takay|so that)\s|\sتاکہ\s", re.IGNORECASE)
TITLES_RE = re.compile(r"\b(Ar|Mr|Mrs|Ms|Dr|Engr)\.", re.IGNORECASE)
MAX = 200


def _content(text: str) -> list[str]:
    """The words of a purpose that say what it is about."""
    return [word for word, _, _ in _tokens(text) if word not in JOINS and word not in LOOKS and word not in new_request.EMPTY_WORDS]


def _match(said: str, sent: str) -> bool:
    return _same_word(said, sent) or _heard_as(said, sent) or THING_OF.get(said, -1) == THING_OF.get(sent, -2)


def _all_said(text: str, texts: list[str]) -> bool:
    """Every word that says something is the person's own; of words that only say "look", at least one must be theirs."""
    said = {word for t in texts for word, _, _ in _tokens(t)}
    theirs = lambda word: any(_same_word(other, word) for other in said)   # noqa: E731
    content = _content(text)
    if content:
        return all(theirs(word) for word in content)
    return any(theirs(word) for word, _, _ in _tokens(text) if word in LOOKS and word not in ("site", "visit", "visits", "architect", "please",
                                                                                           "وزٹ", "سائٹ", "آرکیٹیکٹ"))


def _own(sent: list[str], texts: list[str], least: int = 1) -> str:
    """The person's own words about the same thing, from the newest message that has any: "deewar mein daraar hai"."""
    for text in reversed(texts):
        best, score = "", 0
        for clause in BREAK_RE.split(TITLES_RE.sub(r"\1", text)):
            tokens = _tokens(clause)
            words = [word for word, _, _ in tokens]
            hits = [n for n, word in enumerate(words) if any(_match(word, s) for s in sent)]
            matched = sum(any(_match(word, s) for word in words) for s in sent)
            if not hits or matched <= score or matched < least:
                continue
            start = min(hits)
            while start and (words[start - 1] in BESIDE or words[start - 1] in JOINS or words[start - 1] in LOOKS - {"site", "visit", "please"}):
                start -= 1
            while words[start] in JOINS and start < min(hits):
                start += 1
            end = max(hits)
            while end + 1 < len(words) and not (words[end + 1] in WHEN or words[end + 1].isdecimal()):
                end += 1
            while end > max(hits) and (words[end] in JOINS or words[end] in ("please", "plz", "پلیز", "براہ", "کرم")):
                end -= 1
            best, score = " ".join(clause[tokens[start][1]:tokens[end][2]].split()), matched
        if best:
            return best[:MAX]
    return ""


def _answer(turns: list) -> str:
    """What the person last answered to the code's question, when it says something."""
    for before, said in reversed(turns):
        if any(text in before for text in ASK.values()) and _is_purpose(said):
            return " ".join(said.split())[:MAX]
    return ""


LOOKS_RE = re.compile(r"\b(?:dekhn\w*|dekhein|dekhen|dekh\s+l\w+|check|inspect|jaa?nch|jaiza)\b|دیکھ|چیک|جائزہ", re.IGNORECASE)


def _is_purpose(said: str) -> bool:
    """'The foundation', 'just a general check'. Not a question, a no, or another request ("book a consultation instead")."""
    words = set(_words(said))
    to_look_at = LOOKS_RE.search(said) and not new_request.LOOK_RE.search(said) and not said.rstrip().endswith(("?", "؟"))   # "how far the work is, that should be looked at"
    return bool(words - JOINS) and (to_look_at or not new_request.is_question(said)) and not new_request._kinds(said) - {"visit"} and (
        bool(words & set(THING_OF)) or not words & (NOT | STOP))


def check(step: str, args: dict, user_text: str, earlier: list) -> tuple[dict, list[str]]:
    """(the inputs with the person's own purpose and note, ["purpose"] when the code must ask for it)."""
    args, turns = dict(args), _turns(earlier, user_text)
    texts = [said for _, said in turns]
    purpose = str(args.get("purpose") or "").strip()
    if purpose:
        args["purpose"] = purpose if _all_said(purpose, texts) else _own(_content(purpose), texts) or _answer(turns)
    note = str(args.get("notes") or "").strip()
    if note and not _all_said(note, texts):
        sent = _content(note)
        own = _own(sent, texts, least=max(1, len(sent) // 2)) if sent else ""
        args.pop("notes")
        args |= {"notes": own} if own else {}
    return new_request.without_repeated_note(args), [] if args.get("purpose") or not purpose else ["purpose"]


def filled(args: dict) -> dict:
    """The inputs with something in place of the purpose, so that the visit's other rules can be checked first."""
    return dict(args, purpose=args.get("purpose") or "purpose")


def question(asks: list[str], language: str) -> str:
    return ASK[language]


def is_answer(earlier: list, user_text: str) -> bool:
    """The message answers the code's question, so Gemini must now prepare the request (its one call is forced)."""
    before = _turns(earlier, user_text)[-1][0]
    return any(text in before for text in ASK.values()) and _is_purpose(user_text) and len(user_text.split()) <= 40
