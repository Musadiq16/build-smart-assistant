# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
A new request ends in a Yes card, never in a false sentence.

Live run of 24 December 2026: asked for a site visit, Gemini only looked up the visits and wrote that the request was
sent; the rewrite of the reply check said "received" and "waiting for the architect's approval". Nothing was saved and
no card waited. So when a reply says a new request was made, sent, received, booked or is waiting (or asks for a yes in
words), agent.py does not ask for another text: it asks Gemini once more with the one request tool forced, and the code's
own sentence stands under the Yes card. If that cannot make a card, the fixed sentence here says that nothing has been
sent, and how to go on. No rule of a request changes: the forced call runs through the same checks as any other.

The same when a card already waits. A card never stands under a text about another request: when the kind of request, the
architect, the day or the time is another one, or the person changes the waiting request, the old card goes, and the new
request gets its own card or the fixed sentence. A question keeps the card and never makes a new one.
"""
import re
from datetime import date, timedelta

import guards
import reply_rules
import tools

# The one request step of each kind: what the forced call may do.
STEPS = {"visit": ("site_visit", "request"), "consultation": ("consultation", "book"),
         "hire": ("hiring", "send_request")}

# ---------- what the reply says ----------

# Words that say a request was made, sent, received, booked or is waiting.
SAID_RE = re.compile(
    reply_rules.RECEIVED_RE.pattern + "|" + reply_rules.AT_ARCHITECT_RE.pattern
    + r"|\b(?:booked|sent|submitted|scheduled|placed|requested)\b|\bbeen\s+(?:made|created)\b"
    r"|\b(?:book|send|bhej|request)\s+(?:kar\s+)?(?:di|diya|dia|dee|li|liya)\b"
    r"|\b(?:book|send)\s+ho\s+(?:gayi|gaya|gai|chuki|chuka)\b|\bbhej\s+di\s+(?:gayi|gai)\b"
    r"|منتظر|بھیج\s*(?:دی|دیا)|بک\s*(?:ہو|کر)|درخواست\s+(?:کر|دے)\s*(?:دی|دیا)", re.IGNORECASE)
# ... said about this request: "your request", "I have sent". A busy time ("he is booked at 10 AM"), a general rule ("visits
# must be requested one day ahead") and an architect's own confirmation are no claim.
THIS_ONE_RE = re.compile(
    r"\b(?:your|this|that|the)\s+(?:[\w.'’-]+\s+){0,4}?(?:request|consultation|booking|visit|appointment)\b"
    r"|\byour\s+meeting\b[^.!?\n]{0,40}\b(?:booked|scheduled)\b|\b(?:it|this)\s+(?:is|was|has\s+been)\s+(?:now\s+)?\w+"
    r"|\b(?:i|we)(?:\s*['’]ve|\s+have|\s+had)?\s+(?:just\s+|now\s+|already\s+|successfully\s+)*(?:sent|booked|submitted|"
    r"scheduled|requested|placed|made|recorded|saved|registered|noted|received)\b|\brequest\s+sent\b"
    r"|\b(?:aap\s*k[iea]|aapk[iea]|yeh|ye|is)\s+(?:[\w.'’-]+\s+){0,8}?(?:request|consultation|booking|visit)\b"
    r"|\brequest\s+(?:bhej|send|submit|receive|book|save)\b|\bmain\s*ne\b"
    r"|درخواست|بکنگ|(?:آپ\s*ک[یاے]|یہ|اس)\s[^۔\n]*(?:مشاورت|وزٹ|ملاقات)|میں\s*نے", re.IGNORECASE)
# A question in words that asks for the yes only a card may ask for.
ASKS_RE = re.compile(
    r"\b(?:shall|should|can|may)\s+i\s+(?:now\s+)?(?:send|book|go\s+ahead|proceed|request|submit)\b"
    r"|\b(?:do\s+you\s+want|would\s+you\s+like)\s+me\s+to\s+(?:send|book|go\s+ahead|proceed|request|submit)\b"
    r"|\bplease\s+confirm\b|\b(?:bhej|book\s+kar|send\s+kar)\s*(?:doon|dun|dein|den)\b|\bconfirm\s+kar(?:ein|en|dein|den)\b"
    r"|(?:بھیج|بک\s*کر)\s*(?:دوں|دیں)\s*[؟?]|تصدیق\s+کریں", re.IGNORECASE)
WHICH_RE = re.compile(r"\b(?:which|what|when|where|who|how|another|other|different|kis|kaun|kon|kaunsa|kaunsi|kab|kitn\w*|"
                      r"doosr\w*)\b|کون|کس\s|کب|کتن|دوسر", re.IGNORECASE)
# A refusal in Gemini's own words, without trying the request step: only the code's rules may refuse a request (live run of
# 24 December 2026: "Main aapki taraf se nayi request nahi bhej sakta", with a rule that does not exist).
REFUSES_RE = re.compile(
    r"\b(?:cannot|can't|can\s+not|unable\s+to|not\s+able\s+to|could\s+not|couldn't)\b[^.!?\n]{0,40}"
    r"\b(?:send|book|request|submit|make|place|schedule|arrange)\b"
    r"|\b(?:nahi|nahin)\s+(?:bhej|book\s+kar|book|kar)\s*(?:sakta|sakti|sakte|paunga|paungi)\b"
    r"|\b(?:bhej|book\s+kar)\s+(?:nahi|nahin)\s+(?:sakta|sakti|sakte)\b"
    r"|نہیں\s*(?:بھیج|بک\s*کر|کر)\s*(?:سکتا|سکتی|سکتے)|(?:بھیج|بک\s*کر)\s*نہیں\s*(?:سکتا|سکتی|سکتے)", re.IGNORECASE)
# The claim has not happened yet: "it will be sent", "you can request a visit".
NOT_YET_RE = re.compile(r"\b(?:will|can|could|may|might|must|shall|would|should|to)\b[^.!?\n]{0,25}$", re.IGNORECASE)
# The sentence is about an earlier record: an ID, "already", "last time", an agreement.
EARLIER_RE = re.compile(r"\balready\b|\bearlier\b|\bprevious\w*|\blast\b|\bpehle\b|پہلے|پچھل", re.IGNORECASE)
AGREEMENT_RE = re.compile(r"\bagreement\b|معاہدہ|معاہدے", re.IGNORECASE)
RECORD_FILES = ("consultations.csv", "hire_requests.csv", "site_visits.csv")

# ---------- what the person asks for ----------

QUESTION_RE = re.compile(r"^\W*(?:why|what|when|where|who|which|how|is|are|am|did|do|does|has|have|was|were|kab|kyun|kyu|"
                         r"kahan|kaun|کیوں|کب|کہاں|کون)\b|^\W*(?:kya|کیا)\s+(?!(?:aap|ap|آپ))", re.IGNORECASE)
WANTS_RE = re.compile(
    r"\bi\s+(?:want|need|would\s+like)\b|\bi'd\s+like\b|\b(?:book|send|hire|arrange|schedule)\b|\brequest\s+(?:a|an|the)\b"
    r"|\b(?:chahta|chahti|chahte|chahiye|karwa\w*|bhej\w*|bula\w*|aayen|aaen|ayen)\b|\bkar\s*(?:do|dein|den|dijiye)\b"
    r"|چاہتا|چاہتی|چاہتے|چاہیے|بھیج|بک\s+کر|ہائر\s+کر|کروا|کر\s*دیں|کر\s*دیجیے|بلا(?:ئیں|نا)|آئیں|آ\s*جائیں", re.IGNORECASE)
# A message about something that is read, not asked for: it starts no request unless it names a day and a time.
LOOK_RE = re.compile(r"\breports?\b|\bagreements?\b|\bportfolio\b|\bstatus\b|\bfees?\b|\brates?\b|\bcost\b|رپورٹ|معاہدہ|"
                     r"پورٹ\s*فولیو|فیس", re.IGNORECASE)
TIME_RE = re.compile(r"\d{1,2}(?::\d{2})?\s*(?:a\.?m\b|p\.?m\b|baje|bajay|o'?clock|بجے)|\b\d{1,2}:\d{2}\b"
                     r"|\bnoon\b|\bdopahar\b|دوپہر", re.IGNORECASE)
WHEN_RE = re.compile(r"\b(?:today|tomorrow|day\s+after|monday|tuesday|wednesday|thursday|friday|saturday|sunday|"
                     r"next\s+week|kal|parson|parso|aaj|agle|peer|mangal|budh|jumm?e?raa?t|jumm?(?:a|ah|e|ay)|itwaa?r)\b|کل|پرسوں|آج|اگلے|"
                     r"منگل|بدھ|جمعرات|جمعہ|اتوار|\b\d{1,2}[/.-]\d{1,2}\b", re.IGNORECASE)
KIND_WORDS = (
    ("visit", re.compile(r"\bvisit\b|\bsite\s+(?:pe|par)\b|\b(?:on|to)\s+(?:the\s+|my\s+)?site\b|وزٹ|دورہ|سائٹ\s*(?:پر|پہ)",
                         re.IGNORECASE)),
    ("hire", re.compile(r"\bhir(?:e|ing|ed)\b|ہائر", re.IGNORECASE)),
    ("consultation", re.compile(r"\bconsult\w*|\bappointment\b|\bmeeting\b|\bmulaqat\b|مشاورت|ملاقات|کنسلٹ", re.IGNORECASE)),
)

# ---------- a question, a change, or another request: what happens to a card that waits ----------
# Live run of 24 December 2026: the card for 29 December still stood under a text about a new visit on 30 December.

# "Who" makes a question wherever it stands; the other question words only before a day, a time or an order.
WHO_RE = re.compile(r"\b(?:who|whom|which|kaun\w*|kon(?:s[ai]|se)?|kis)\b|\b(?:کون\w*|کس)\b", re.IGNORECASE)
ASKING_RE = re.compile(r"\b(?:what|when|where|why|how|kab|kahan|kidhar|kyun|kyu|kyon|kais[aei]|kitn\w*)\b"
                       r"|\b(?:کب|کہاں|کیوں|کیس[ایے]|کتن\w*)\b", re.IGNORECASE)
FREE_RE = re.compile(r"\b(?:free|available|khali|farigh)\b(?!\s+(?:of|from)\b)|\b(?:فارغ|خالی|فری|دستیاب)\b", re.IGNORECASE)
OWN_FREE_RE = re.compile(r"\b(?:i\s+am|i'm|we\s+are|we're)\s+(?:not\s+|only\s+|also\s+)*(?:free|available)\b"
                         r"|\b(?:free|available|khali|farigh)\s+(?:nahi\s+|nahin\s+)?(?:hun|hoon|hu)\b"
                         r"|\b(?:فارغ|خالی|فری|دستیاب)\s+(?:نہیں\s+)?ہوں\b", re.IGNORECASE)
SHOW_RE = re.compile(r"\b(?:show|list|tell\s+me|send\s+me|find|search|compare|explain|dikha\w*|bata\w*|dhoo?n\w*|samjha\w*)\b"
                     r"|\b(?:دکھا\w*|بتا\w*|ڈھون\w*|تلاش|سمجھا\w*)\b", re.IGNORECASE)
TO_KNOW_RE = re.compile(r"\b(?:i\s+(?:want|need|would\s+like)|i'd\s+like)\s+to\s+(?:know|see|ask|check|find\s+out|hear)\b|\bsend\s+me\b"
                        r"|\b(?:jaan?na|poo?chh?na)\s+chah\w+|(?:جاننا|پوچھنا)\s+چاہ\w+", re.IGNORECASE)
HAVE_RE = re.compile(r"\W*(?:have|do)\b", re.IGNORECASE)   # "Have the architect visit ...": an order, without a question mark
# "Can I hire two architects?" asks for a rule. With the day and the time in it ("can I book ... on 28 December at 3 PM?"), or
# as a change ("can I make it 3 PM?"), it asks for a request.
CAN_I_RE = re.compile(r"^\W*(?:(?:can|could|may)\s+(?:i|we)|(?:kya|کیا)\s+(?:main|mein|mai|hum|میں|ہم))\b", re.IGNORECASE)
HOW_ABOUT_RE = re.compile(r"^\W*(?:how|what)\s+about\b", re.IGNORECASE)
WISH_RE = re.compile(r"\bi\s+(?:want|need|would\s+like)\b|\bi'd\s+like\b|\b(?:can|could|may)\s+i\s+(?:have|get)\b"
                     r"|\b(?:chahta|chahti|chahte|chahiye)\b|چاہتا|چاہتی|چاہتے|چاہیے", re.IGNORECASE)
# A change of the request that waits: "make it 30 December instead", "isay 3 baje kar dein".
CHANGE_RE = re.compile(
    r"\bmake\s+(?:it|this|that|the)\b|\b(?:change|move|shift|reschedul\w*|postpone|instead|rather)\b|\bput\s+it\b"
    r"|\bbadal\w*|\btabdeel\w*|\bk[ie]\s+jag(?:ah|a|eh)\b|\bke\s+baja\w*|\brakh\s*(?:do|dein|den|lein|len|dijiye)\b"
    r"|\b(?:isay|ise|isey|is\s*ko|usay)\b[^.!?\n]*\bkar\s*(?:do|dein|den|dijiye|sak\w*)\b"
    r"|بدل|تبدیل|کی\s+جگہ|کے\s+بجائے|رکھ\s*(?:دیں|دو|لیں)|\bاسے\s[^۔؟\n]*کر\s*(?:دیں|دو|سک\w*)", re.IGNORECASE)
ORDER_RE = re.compile(r"\b(?:book|send|hire|arrange|schedule)\b|\brequest\s+(?:a|an|the)\b|\b(?:karwa\w*|bhej\w*|bula\w*|aayen|aaen|"
                      r"ayen)\b|\bkar\s*(?:do|dein|den|dijiye)\b|بھیج|بک\s+کر|ہائر\s+کر|کروا|کر\s*دیں|کر\s*دیجیے|بلا(?:ئیں|نا)|آئیں|"
                      r"آ\s*جائیں|" + CHANGE_RE.pattern, re.IGNORECASE)
OTHER_ARCHITECT_RE = re.compile(r"\b(?:another|other|different|doosr\w+|koi\s+aur|kisi\s+aur)\s+architect\b"
                                r"|(?:دوسر\w+|کوئی\s+اور|کسی\s+اور)\s+آرکیٹیکٹ", re.IGNORECASE)
CARD_KINDS = {**{f"{tool}_{action}": kind for kind, (tool, action) in STEPS.items()}, "site_visit_another_time": "visit",   # visit_time.py
              "consultation_another_time": "consultation"}   # new_time.py

CLOCK_RE = re.compile(r"\b(\d{1,2})(?::(\d{2}))?\s*(a\.?m\b|p\.?m\b|baje\b|bajay\b|bje\b|o'?clock\b|بجے)|\b(\d{1,2}):(\d{2})\b",
                      re.IGNORECASE)
NUMBER_DATE_RE = re.compile(r"\b\d{1,2}/\d{1,2}(?:/\d{4})?\b|\b\d{1,2}[.-]\d{1,2}[.-]\d{4}\b")
HOURS_RE = re.compile(r"\b(\d+(?:\.\d+)?)\s*(?:hours?\b|hrs?\b|ghant|گھنٹ)", re.IGNORECASE)
DAY_ALONE_RE = re.compile(r"\b(?:on|to|the)\s+(\d{1,2})(?:st|nd|rd|th)\b(?!\s+(?:floor|storey|story|slab))"
                          r"|\b(\d{1,2})\s*(?:tareekh|tarikh|ko|تاریخ|کو)\b", re.IGNORECASE)
NO_FIRST_RE = re.compile(r"^\W*(?:no|nope|nahi|nahin|na|نہیں|نہ)\b", re.IGNORECASE)
SOMETHING_RE = re.compile(r"\b(?:something|kuch|کچھ)\b", re.IGNORECASE)   # the No button: "No, change something"
AHEAD = ((2, re.compile(r"\bday\s+after\s+tomorrow\b|\bpars(?:on|o)\b|\bپرسوں\b", re.IGNORECASE)),
         (1, re.compile(r"\btomorrow\b|\bkal\b|\bکل\b", re.IGNORECASE)))
WEEKDAYS = [re.compile(rf"\b(?:{words})\b", re.IGNORECASE) for words in (
    "monday|peer|پیر", "tuesday|mangal|منگل", "wednesday|budh|بدھ", "thursday|jumm?e?raa?t|جمعرات", "friday|jumm?(?:a|ah|e|ay)|جمع[ہے]",
    "saturday|hafta|hafte ko|ہفتہ|ہفتے کو", "sunday|itwaa?r|اتوار")]

# The consonants of a name, the same for "Ahmed" and "احمد": people write an architect's name in Urdu letters too, and the
# records have it only in English letters. Vowels, and the letters that are often one (w, v, y, a last h), are left out.
URDU_SOUNDS = dict(zip("بپتٹثجحدڈذرڑزسصضطظفقکكگلمنںہهھ", "bpttsjhddzrrzssztzfqkkglmnnhhh")) | {"ش": "S", "خ": "K", "غ": "G", "چ": "C"}
LATIN_SOUNDS = (("sh", "S"), ("kh", "K"), ("gh", "G"), ("ch", "C"), ("ph", "f"))


def _sounds(word: str) -> str:
    word = word.lower()
    for letters, sound in LATIN_SOUNDS:
        word = word.replace(letters, sound)
    kept = "".join(URDU_SOUNDS.get(c, c if c.isascii() and c.isalnum() and c not in "aeiouywv" else "")
                   for c in re.sub(r"[hہه]$", "", word))
    return re.sub(r"(.)\1+", r"\1", kept)


def _urdu_sounds(text: str) -> set[str]:
    return {_sounds(word) for word in re.findall(r"\w+", text) if not word.isascii()} - {""}


def architects_in(text: str) -> set[str]:
    """The architects a text names (lower case), in English or in Urdu letters."""
    heard = _urdu_sounds(text)
    return {name for name in guards.architect_names()
            if reply_rules._names_architect(text, name) or (heard and {_sounds(w) for w in tools.name_words(name)} <= heard)}


def _clocks(text: str) -> list[set[str]]:
    """Each time a text names, as the times it can mean: "10 baje" is 10 AM or 10 PM."""
    found = []
    for hour, minute, half, hour_only, minute_only in CLOCK_RE.findall(text):
        letters = half.lower().replace(".", "")
        halves = [letters] if letters in ("am", "pm") else ["am", "pm"]
        if int(hour or hour_only) > 12:
            found.append({tools.normalize_time(f"{int(hour or hour_only)}:{minute or minute_only or '00'}")})
        else:
            found.append({tools.normalize_time(f"{int(hour or hour_only)}:{minute or minute_only or '00'} {h}") for h in halves})
    return found


def _other_day(text: str, day: str) -> bool:
    """The text names a day that is not this one (2026-12-29): a date, "30 ko", a weekday, tomorrow."""
    try:
        this = date.fromisoformat(tools.normalize_date(day))
    except ValueError:
        return _has_day(text)
    named = reply_rules.days_in(text) | guards._days(text)
    named |= {iso[5:] for iso in map(tools.normalize_date, NUMBER_DATE_RE.findall(text)) if guards.ISO_RE.fullmatch(iso)}
    if named - {this.isoformat()[5:]} or any(int(a or b) != this.day for a, b in DAY_ALONE_RE.findall(text)):
        return True
    for ahead, words in AHEAD:
        text, said = words.subn(" ", text)
        if said and tools.today() + timedelta(days=ahead) != this:
            return True
    return any(words.search(text) and number != this.weekday() for number, words in enumerate(WEEKDAYS))


def names_day(text: str, day: str) -> bool:
    """The text names this day (2026-12-29), perhaps beside another one: a date, "29 ko", its weekday, tomorrow."""
    try:
        this = date.fromisoformat(tools.normalize_date(day))
    except ValueError:
        return False
    named = reply_rules.days_in(text) | guards._days(text)
    named |= {iso[5:] for iso in map(tools.normalize_date, NUMBER_DATE_RE.findall(text)) if guards.ISO_RE.fullmatch(iso)}
    if this.isoformat()[5:] in named or any(int(a or b) == this.day for a, b in DAY_ALONE_RE.findall(text)):
        return True
    for ahead, words in AHEAD:
        text, said = words.subn(" ", text)
        if said and tools.today() + timedelta(days=ahead) == this:
            return True
    return bool(WEEKDAYS[this.weekday()].search(text))


def _kinds(text: str) -> set[str]:
    """The kinds of request a text names. "Meeting" and "appointment" alone may mean any of them."""
    found = {kind for kind, words in KIND_WORDS if words.search(text)}
    return found if found != {"consultation"} or re.search(r"consult|مشاورت|کنسلٹ", text, re.IGNORECASE) else set()


def _other_architect(card: dict, text: str) -> bool:
    held = architects_in(str((card.get("args") or {}).get("architect") or ""))
    return bool(OTHER_ARCHITECT_RE.search(text) or (held and architects_in(text) - held))


def differs(card: dict, text: str) -> bool:
    """The text names another kind of request, architect, day or time than the card (or other hours of a visit). A hire
    request has no day and time."""
    args, kind, kinds = card.get("args") or {}, CARD_KINDS.get(card.get("tool"), ""), _kinds(text)
    if (kinds and kind not in kinds) or _other_architect(card, text):
        return True
    if kind == "visit" and any(float(h) != float(args.get("duration_hours") or h) for h in HOURS_RE.findall(text)):
        return True
    clock = tools.normalize_time(str(args.get("time") or ""))
    return kind != "hire" and (_other_day(text, str(args.get("date_text") or ""))
                               or any(clock not in meant for meant in _clocks(text)))


def _asks(part: str) -> bool:
    """One sentence asks about something. "Can you book ...?" and "how about 3 PM?" ask for a request, "who can I book?" does not."""
    if HOW_ABOUT_RE.search(part) and (_has_day(part) or _clocks(part) or architects_in(part)):
        return False
    if CAN_I_RE.search(part):
        day, clock = _has_day(part), bool(_clocks(part))
        return not ((day and clock and (ORDER_RE.search(part) or WISH_RE.search(part)))
                    or (CHANGE_RE.search(part) and (day or clock or architects_in(part))))
    mark = reply_rules.is_question(part)
    if QUESTION_RE.search(part) and (mark or not HAVE_RE.match(part)):
        return True
    text = TO_KNOW_RE.sub(" ", part)
    order, wish, who, other = (words.search(text) for words in (ORDER_RE, WISH_RE, WHO_RE, ASKING_RE))
    first = min((found.start() for found in (order, wish) if found), default=len(text))
    if who and (who.start() < first or (FREE_RE.search(text) and SHOW_RE.search(part))):
        return True
    if other and other.start() < first and (mark or not (_has_day(text[:other.start()]) or _clocks(text[:other.start()]))):
        return True
    if order:
        return False
    if LOOK_RE.search(text) or SHOW_RE.search(part):
        return True
    return not wish and (mark or bool(FREE_RE.search(text) and not OWN_FREE_RE.search(text)))


def is_question(text: str) -> bool:
    """
    The message asks about something (who is free, when, how much, "show me") and for no request. Such a message keeps the
    card that waits and never makes a new one. "Is X free at 10 AM? If yes, book it." asks for a request.
    """
    parts = [part for part in reply_rules.all_sentences(text) if re.search(r"\w", part)]
    asks = [_asks(part) for part in parts]
    return any(asks) and not any(ORDER_RE.search(part) for part, asked in zip(parts, asks) if not asked)


def only_asks(text: str) -> bool:
    """A question about free times, a day or a kind of request: no request may start from it, also not by Gemini's own call."""
    return is_question(text) and bool(re.search(r"[?؟]", text) or FREE_RE.search(text)) and bool(
        FREE_RE.search(text) or _has_day(text) or _clocks(text) or _kinds(text))


def is_change(card: dict, text: str) -> bool:
    """The message changes the request that waits: "make it 30 December instead", or another day, time or name without a kind."""
    if is_question(text) or (_kinds(text) and CARD_KINDS.get(card.get("tool"), "") not in _kinds(text)):
        return False
    rest = NO_FIRST_RE.sub(" ", text)   # "No, make it 3 hours"
    if CHANGE_RE.search(rest) and not (reply_rules.NO_RE.search(rest) or SOMETHING_RE.search(rest)):
        return True
    return not _kinds(text) and differs(card, text) and kind_asked(card, [text]) == CARD_KINDS.get(card.get("tool"), "")


def leaves(card: dict, user_text: str, reply: str = "", yes: bool = False) -> bool:
    """
    The card that waits goes, because it is not about this message any more: the person asks for another request or changes
    this one, or the reply asks for a yes to another one. A question keeps the card. In doubt the card goes: then nothing
    that the person did not mean can be sent.
    """
    if is_question(user_text):
        return False
    if not yes and (differs(card, user_text) or is_change(card, user_text)):
        return True
    return any(differs(card, sentence) for sentence in false_sentences(reply))


def kind_asked(card: dict | None, texts: list[str]) -> str:
    """The kind of request this message (texts[0]) is about: the one it names, else the one of the card it changes."""
    if card is None or _kinds(texts[0]):
        return kind_of(texts)
    kind = CARD_KINDS.get(card.get("tool"), "")
    if (kind == "visit" and _other_architect(card, texts[0])) or (
            kind == "hire" and _has_day(texts[0]) and _clocks(texts[0])):
        return "consultation"   # only the project's own architect visits, and a hire request has no day and time
    return kind


def details_known(card: dict | None, kind: str, texts: list[str]) -> bool:
    """What a card needs is known: the waiting card has the rest of a change; another request must name it in this message."""
    if card is None:
        return details_given(kind, texts)
    return is_change(card, texts[0]) or details_given(kind, texts[:1])


def asks_detail(reply: str) -> bool:
    """The reply asks for something that is missing: which day, which time, for how long. Not "what else can I do?"."""
    return any((WHICH_RE.search(s) and reply_rules.is_question(s)) or (TELL_RE.search(s) and DETAIL_RE.search(s))
               for s in reply_rules.all_sentences(reply) if not ELSE_RE.search(s))


TELL_RE = re.compile(r"\bplease\s+(?:tell|give|share|provide|choose|let\s+me\s+know)\b|\b(?:batayein|bataen|bataiye|bata\s+dein)\b"
                     r"|بتائیں|بتائیے|بتا\s+دیں", re.IGNORECASE)
DETAIL_RE = re.compile(r"\b(?:dates?|days?|times?|hours?|purpose|architect|city|details?|project|tareekh|din|waqt|ghante|maqsad|shehar|"
                       r"tafseel)\b|تاریخ|دن|وقت|گھنٹ|مقصد|آرکیٹیکٹ|شہر|تفصیل|پروجیکٹ", re.IGNORECASE)
ELSE_RE = re.compile(r"\b(?:else|mazeed|if\s+you|agar)\b|\baur\s+kuch\b|مزید|اور\s+کچھ|اگر", re.IGNORECASE)
# What in a message says that this input changes; the other inputs of a change stay as they are on the card.
NAMES_INPUT = {
    "date": r"\b(?:day|date|week|din|tareekh|tarikh|hafte)\b|دن|تاریخ|ہفتے",
    "time": r"\b(?:time|morning|afternoon|evening|noon|earlier|later|subah|dopahar|shaam|sham|waqt|pehle|baad)\b|وقت|صبح|دوپہر|شام|پہلے|بعد",
    "duration_hours": r"\b(?:hours?|hrs?|longer|shorter|duration|ghant\w*)\b|گھنٹ|دورانیہ",
    "purpose": r"\b(?:purpose|maqsad)\b|مقصد", "notes": r"\bnotes?\b|نوٹ", "message": r"\b(?:message|paigham)\b|پیغام",
    "project_note": r"\b(?:project|details?|tafseel)\b|پروجیکٹ|تفصیل", "project_city": r"\b(?:city|shehar|sheher)\b|شہر"}


def _names(key: str, new, old, text: str) -> bool:
    """The message names this input: by its own word, or with a word of the new value that the card does not have."""
    if re.search(NAMES_INPUT.get(key, r"(?!)"), text, re.IGNORECASE):
        return True
    if key == "date":
        return bool(_has_day(text) or DAY_ALONE_RE.search(text))
    if key == "time":
        return bool(_clocks(text))
    if key == "architect" and OTHER_ARCHITECT_RE.search(text):
        return True
    rest = CLOCK_RE.sub(" ", reply_rules.DAY_RE.sub(" ", text)) if key != "architect" else text
    fresh = set(re.findall(r"\w+", str(new or "").casefold())) - set(re.findall(r"\w+", str(old).casefold())) - EMPTY_WORDS
    return bool(fresh & set(re.findall(r"\w+", rest.casefold())) or {s for w in fresh if len(s := _sounds(w)) > 1} & _urdu_sounds(rest))


def with_card_details(card: dict, inputs: dict, text: str) -> dict:
    """Gemini's inputs for a change of the waiting request: every detail the message does not name stays as it is on the card."""
    kept = dict(inputs)
    for key, old in (card.get("args") or {}).items():
        if key == "seen":   # the code's own input, which belongs to the old card
            continue
        key = "date" if key == "date_text" else key   # Gemini's own name for it
        if old not in (None, "") and not _names(key, inputs.get(key), old, text):
            kept[key] = old
    return kept


# ---------- a note that only says the purpose again ----------

# Words that add nothing to a purpose. Left out on purpose, so a note with them stays: every "not", "only" and "again", and
# numbers in words (Roman Urdu "do" is also two).
EMPTY_WORDS = frozenset(
    "the a an of to for on in my our i we please be need needs want wants should must ka ki ke ko mein par pe mujhe hamein "
    "karna karni karne karein karen kar karwana karwani karwane karwa karana karani karane "
    "کا کی کے کو میں پر مجھے ہمیں براہ کرم کرنا کرنی کرنے کریں کر کروانا کروانی کروانے کروائیں کروا کرانا کرانی کرانے".split())
# Looking at something, which is what a visit is for: these words count as one.
LOOK_WORDS = frozenset("check checks checking inspect inspects inspecting inspection see dekhna dekhni dekhne dekhein dekhen dekh "
                       "چیک معائنہ دیکھنا دیکھنی دیکھنے دیکھیں دیکھ".split())
# These add nothing only right after such a verb: "check karni hai", "kar lein", "be checked". "Check ki hai", "is checked"
# and "چیک کی ہے" say that it was done, which is something new.
AFTER_A_VERB = frozenset("hai hain hoga hogi chahiye lein len dein den checked inspected ہے ہیں ہوگا ہوگی چاہیے چاہیئے لیں دیں".split())
A_VERB_RE = re.compile(r"be|(?:kar|karwa|kara|dekh)(?:n[aie]|ein|en)?|(?:کر|کروا|کرا|دیکھ)(?:ن[ایے]|یں|ئیں)?")


def _own_words(text) -> tuple[list[str], bool]:
    """The words of a purpose or a note that say something, in their order, and whether it says "check" in any form."""
    kept, looks, before = [], False, ""
    for word in re.findall(r"\w+", str(text or "").casefold()):
        if word in LOOK_WORDS or (word in ("checked", "inspected") and before == "be"):
            looks = True
        elif not (word in EMPTY_WORDS or (word in AFTER_A_VERB and A_VERB_RE.fullmatch(before))):
            kept.append(word)
        before = word
    return kept, looks


def only_repeats(note, purpose) -> bool:
    """The note has no word that the purpose does not have, in the same order. In doubt it is not a repeat."""
    (said, looks), (asked, asked_to_look) = _own_words(note), _own_words(purpose)
    if (looks and not asked_to_look) or (reply_rules.NO_RE.search(str(purpose or "")) and said != asked):
        return False
    rest = iter(asked)
    return all(word in rest for word in said)


def without_repeated_note(args: dict) -> dict:
    """A visit request's inputs without a note that only says the purpose again (Gemini often gives the same words twice)."""
    if args.get("notes") and args.get("purpose") and only_repeats(args["notes"], args["purpose"]):
        return {key: value for key, value in args.items() if key != "notes"}
    return args


# ---------- the code's own sentences ----------

NOTHING_SENT = {"english": "Nothing has been sent yet.", "roman_urdu": "Abhi kuch nahi bheja gaya.",
                "urdu_script": "ابھی کچھ نہیں بھیجا گیا۔"}
CARD_LINE = {"english": "Please check the details below. Nothing is sent until you say yes.",
             "roman_urdu": "Neeche di gayi tafseel check kar lein. Jab tak aap haan nahi kahenge, kuch nahi bheja jayega.",
             "urdu_script": "نیچے دی گئی تفصیل دیکھ لیں۔ جب تک آپ ہاں نہیں کہیں گے، کچھ نہیں بھیجا جائے گا۔"}
NEED = {
    "visit": {"english": "To ask for a site visit, tell me the date, the start time, how many hours and what the architect "
                         "should check.",
              "roman_urdu": "Site visit maangne ke liye tareekh, shuru hone ka waqt, kitne ghante aur architect kya check "
                            "kare, yeh batayein.",
              "urdu_script": "سائٹ وزٹ مانگنے کے لیے تاریخ، شروع ہونے کا وقت، کتنے گھنٹے اور آرکیٹیکٹ کیا چیک کرے، یہ بتائیں۔"},
    "consultation": {"english": "To book a consultation, tell me the architect, the date and the time.",
                     "roman_urdu": "Consultation book karne ke liye architect, tareekh aur waqt batayein.",
                     "urdu_script": "مشاورت بک کرنے کے لیے آرکیٹیکٹ، تاریخ اور وقت بتائیں۔"},
    "hire": {"english": "To send a hire request, tell me the architect, the city of the project and a few words about it.",
             "roman_urdu": "Hire request bhejne ke liye architect, project ka shehar aur us ke baare mein chand lafz "
                           "batayein.",
             "urdu_script": "ہائر کی درخواست بھیجنے کے لیے آرکیٹیکٹ، پروجیکٹ کا شہر اور اس کے بارے میں چند الفاظ بتائیں۔"},
    "": {"english": "Tell me if you want a consultation, a hire request or a site visit, with the details.",
         "roman_urdu": "Batayein aap consultation, hire request ya site visit chahte hain, tafseel ke saath.",
         "urdu_script": "بتائیں آپ مشاورت، ہائر کی درخواست یا سائٹ وزٹ چاہتے ہیں، تفصیل کے ساتھ۔"}}
AGAIN = {"english": "Please send your request again.", "roman_urdu": "Apni request dobara bhejein.",
         "urdu_script": "اپنی درخواست دوبارہ بھیجیں۔"}   # the details were there; the call for the card failed
GO_ON = {"english": "Tell me what you would like to change.", "roman_urdu": "Batayein aap kya badalna chahte hain.",
         "urdu_script": "بتائیں آپ کیا بدلنا چاہتے ہیں۔"}


def _claims(sentence: str) -> bool:
    """The sentence says a request was made, sent, received, booked or is waiting (not a question, not a "not yet")."""
    if reply_rules.is_question(sentence) or AGREEMENT_RE.search(sentence) or not THIS_ONE_RE.search(sentence):
        return False
    for found in SAID_RE.finditer(sentence):
        before = sentence[:found.start()]
        if not (NOT_YET_RE.search(before) or guards.CONDITION_RE.search(before) or reply_rules.NO_RE.search(sentence)):
            return True
    return False


def _about_a_record(sentence: str, kind: str = "") -> bool:
    """
    A claim that is about something already in the person's records: a true status, which stays. kind: what the person asks
    for now; a sentence that names only another kind ("your consultation is waiting", to a hire request) is about that one.
    """
    if re.search(r"\b[VCHA]\d{3}\b", sentence):
        return True
    rows = [r for name in RECORD_FILES for r in reply_rules._mine(name)]
    named = {k for k, words in KIND_WORDS if words.search(sentence)}
    if kind and named and kind not in named and any(reply_rules._mine(reply_rules.KINDS[k][0]) for k in named):
        return True
    days = reply_rules.days_in(sentence)
    if days:
        return days <= {str(r.get("date", ""))[5:] for r in rows}
    return bool(rows and EARLIER_RE.search(sentence))


def false_sentences(reply: str, kind: str = "") -> list[str]:
    """The sentences that claim a new request, or ask for a yes in words, that no record and no card stands behind."""
    found = []
    for sentence in reply_rules.all_sentences(reply_rules.without_own_lines(reply)):
        if (ASKS_RE.search(sentence) and not WHICH_RE.search(sentence)) or (
                _claims(sentence) and not _about_a_record(sentence, kind)):
            found.append(sentence)
    return found


def refuses_in_words(reply: str) -> bool:
    """The reply says it cannot send or book, and asks nothing (the caller asks only when no request step was tried)."""
    return bool(REFUSES_RE.search(reply or "")) and not any(
        reply_rules.is_question(s) for s in reply_rules.all_sentences(reply))


def _has_day(text: str) -> bool:
    return bool(reply_rules.days_in(text) or WHEN_RE.search(text))


def asked_for_yes(text: str) -> bool:
    """The agent's words asked for a yes to a request ("shall I send it?"), with no card."""
    return any(ASKS_RE.search(s) and not WHICH_RE.search(s) for s in reply_rules.all_sentences(text))


def asks_for_new(user_text: str, yes_to_words: bool) -> bool:
    """
    The message asks for something new: a day with a time, a wish or an order about a visit, a consultation or a hire,
    or a yes to a question in words. Not a question about records.
    """
    if yes_to_words:
        return True
    if is_question(user_text):
        return False
    if _has_day(user_text) and TIME_RE.search(user_text):
        return True
    return bool(WANTS_RE.search(user_text) and not LOOK_RE.search(user_text)
                and any(words.search(user_text) for _, words in KIND_WORDS))


def kind_of(texts: list[str]) -> str:
    """The kind of the request, from the first text that names one: the person's own words come first."""
    for text in texts:
        kind = next((kind for kind, words in KIND_WORDS if words.search(text or "")), "")
        if kind:
            return kind
    return ""


def details_given(kind: str, texts: list[str]) -> bool:
    """The chat holds what a card needs: a day and a time (a visit, a consultation) or an architect (a hire request)."""
    all_text = "\n".join(texts)
    if kind == "hire":
        return bool(architects_in(all_text))
    return bool(kind) and _has_day(all_text) and bool(TIME_RE.search(all_text))


def nothing_sent(reply: str, language: str) -> str:
    """The reply after the waiting card went and no new one came: it starts with "nothing has been sent yet"."""
    return reply if reply.startswith(NOTHING_SENT[language]) else f"{NOTHING_SENT[language]} {reply}"


def call_failed(language: str) -> str:
    return f"{NOTHING_SENT[language]} {AGAIN[language]}"


def refusal(kind: str, result: dict | None, language: str) -> str:
    """The fixed sentence when no card can be made: nothing has been sent, and what is missing or how to go on."""
    import live_steps   # the fixed reasons of a refused step, the same words as the lock on the screen
    key = live_steps.reason_key(result or {}) if result else "missing"
    if key in ("missing", "schema", "other", ""):
        return f"{NOTHING_SENT[language]} {NEED[kind][language]}"
    reason = live_steps.REASONS[key][live_steps.LANGUAGES.index(language)]
    stop = "۔" if language == "urdu_script" else "."
    return f"{NOTHING_SENT[language]} {reason}{stop} {GO_ON[language]}"
