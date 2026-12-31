# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Hallucination guards: checks on Gemini's final reply, in plain Python.

Gemini can sometimes say things that did not happen, or name people who do not exist.
These two checks catch that before the reply reaches the person:

  1. False action claim: the reply says something was booked, sent, started, changed or
     cancelled, but no tool wrote it in this turn.
  2. Unknown name: the reply names a person (like an architect) who is not in the
     CSV files and was never mentioned by the person in the chat.
  3. Invented fact: the reply gives a time, a date or a PKR amount that no tool returned
     and the person never said (for example a slot at 12:00 PM that does not exist).
  4. Ranking: the reply says one architect is "the best" or "better". Build Smart never
     ranks architects; the homeowner decides from the portfolio.
  5. Invented details: years of experience, sizes, project or review counts and project
     years that no tool returned, and any phone number, email or website (Build Smart's
     data has none, so any contact detail in a reply is made up).

agent.py runs these checks on every reply. If one fails, it asks Gemini once to fix the
reply using only the real tool results. If it still fails, it sends a safe message instead.
"""

import contextlib
import contextvars
import copy
import functools
import math
import re

import accounts
import tool_specs
import tools
from language import COMMON_WORDS

# ---------- the names in the records, read once ----------
# What names_once has already read for this run: {the function: what it read}, or None outside of it.
_names_kept = contextvars.ContextVar("build_smart_names_kept", default=None)


@contextlib.contextmanager
def names_once():
    """
    Everything inside reads each list of names once: the Feedback tab in one screen run, one reply check, one long test (class of 24
    December 2026: before, the record files were read again for every text). Nothing is kept after it, so a person who signs up is
    hidden from the next refresh on. Inside another names_once it goes on with what that one has read.
    """
    if _names_kept.get() is not None:
        yield
        return
    token = _names_kept.set({})
    try:
        yield
    finally:
        _names_kept.reset(token)


def _once(read):
    """What read() gives: read now, or as names_once has already read it (a copy, so nobody changes it for the others)."""
    @functools.wraps(read)
    def kept_or_read():
        kept = _names_kept.get()
        if kept is None:
            return read()
        if read.__name__ not in kept:
            kept[read.__name__] = read()
        return copy.copy(kept[read.__name__])
    return kept_or_read


@_once
def _architects() -> list[dict]:
    """The rows of architects.csv, only to read."""
    return list(tools.read_rows("architects.csv"))


WRITING_TOOLS = tool_specs.saving_steps()   # named in one place, tool_specs.py


def same_steps(actual, option) -> bool:
    """
    L14/L15 (17 Dec 2026), also used by chat_check.py (19 Dec 2026): the writing steps must be the same, in the same
    order. The read-only look-ups between two writing steps (and before the first, after the last) must be the same ones,
    the same number of times, in any order.
    """
    def split(steps):
        writes, looks = [], [[]]
        for step in steps:
            if step in WRITING_TOOLS:
                writes.append(step)
                looks.append([])
            else:
                looks[-1].append(step)
        return writes, [sorted(group) for group in looks]
    return split(actual) == split(option)


# Tools that read a status: after them "your consultation was accepted" is a report, not a claim.
STATUS_TOOLS = {"consultation_list", "hiring_list", "hiring_status", "hiring_show_agreement", "site_visit_list", "site_visit_drawings"}

# Phrases that claim an action was done just now (English, Roman Urdu, Urdu script).
CLAIM_PATTERNS = [
    r"\b(has|have|had)\s+been\s+(booked|sent|submitted|confirmed|scheduled)\b",
    r"\bi\s*(?:'ve|have)?\s*(booked|sent|submitted|scheduled)\b",
    r"\b(booking|request|consultation)\s+(is|was)\s+(now\s+)?(confirmed|sent|booked|done|successful|submitted)\b",
    r"\bsuccessfully\s+(booked|sent|submitted|scheduled)\b",
    r"\bis\s+now\s+booked\b",
    r"\brequest\s+sent\b",
    r"\bbook\s+(ho\s+)?(gayi|gaya|gai|chuki|chuka)\b",
    r"\bbook\s+kar\s+(di|diya|dia|dee|li|liya)\b",
    r"\b(bhej|send\s+kar|submit\s+kar)\s+(di|diya|dia|dee|dii)\b",
    r"\bbhej\s+di\s+(gayi|gai)\b",
    r"بک\s*ہو\s*(گئی|گیا|چکی)",
    r"بک\s*کر\s*(دی|دیا)",
    r"بھیج\s*(دی|دیا)",
]
CLAIM_RE = re.compile("|".join(CLAIM_PATTERNS), re.IGNORECASE)

# Phase 8b (P13): the Urdu words "agreement accept / reject" are a claim only when the decision is said to be finished
# ("has been accepted", "you have accepted it"), as in English and Roman Urdu. A rule holds the same words: "whoever has
# accepted the agreement" (subjunctive), "to accept the agreement", "accept or reject".
URDU_DECISION = r"معاہدہ\s*(?:قبول|مسترد)\s*"
URDU_FINISHED = (r"(?:کر\s*(?:لیا|دیا)\s*جا\s*چکا|کیا\s*جا\s*چکا|کر\s*(?:لیا|دیا)(?:\s*گیا)?|کیا\s*گیا|کیا(?=\s*(?:ہے|تھا))"
                 r"|ہو\s*(?:گیا|چکا)|کر\s*چک(?:ا|ے|ی)|شدہ\s*ہے|ہے(?!\s*یا)(?![^۔؟!\n]*؟))")
URDU_NOT_A_WISH = r"(?!(?:\s*گیا)?\s*ہوں?(?![\u0600-\u06FF]))"   # "کر لیا ہو" (may have done) is not "has done"
# "those who have ...", "the homeowners who ..." just before the words: a rule about people, not a claim
URDU_RULE_BEFORE_RE = re.compile(r"(?:جنہوں\s*نے|جنھوں\s*نے|جس\s*نے|(?:ہوم\s*اونر|لوگ)[^۔؟!\n]{0,20}?(?<![\u0600-\u06FF])جو"
                                 r"(?![\u0600-\u06FF]))[^۔؟!\n]{0,60}$")

# Claims that the agreement was decided or the project started (only hiring_decide does that).
DECISION_PATTERNS = [
    r"\bagreement\s+(?:has\s+been|is|was)\s+(?:now\s+)?(?:accepted|rejected|signed)\b",
    r"\b(?:i|we)\s*(?:'ve|have)?\s*(?:accepted|rejected|signed)\s+(?:the|your)\s+agreement\b",
    r"\bproject\s+(?:has\s+)?(?:now\s+)?(?:started|been\s+created)\b",
    r"\bagreement\s+(?:accept|reject)\s+(?:ho\s+)?(?:gaya|gayi|gai|kar\s+(?:diya|di|dia))\b",
    URDU_DECISION + URDU_FINISHED + URDU_NOT_A_WISH,
]
DECISION_RE = re.compile("|".join(DECISION_PATTERNS), re.IGNORECASE)
# Claims that an architect approved something (no tool of the agent can approve).
APPROVAL_PATTERNS = [
    r"\b(?:site\s+visit|visit|request)\s+(?:has\s+been|is|was)\s+(?:now\s+)?approved\b",
    r"\b(?:architect|he|she)\s+(?:has\s+)?approved\s+(?:your|the)\b",
    r"\bapprove\s+(?:ho\s+)?(?:gaya|gayi|gai)\b",
    r"\bdrawing\s+(?:has\s+been|is|was)\s+(?:now\s+)?approved\b",   # 27 December 2026
    r"ڈرائنگ\s*منظور\s*(?:ہو\s*(?:گئی|چکی)|کر\s*(?:دی|لی))",
]
APPROVAL_RE = re.compile("|".join(APPROVAL_PATTERNS), re.IGNORECASE)
# Claims that a visit moved to a backup architect. Phase 7a-1: Build Smart has no backup architects, so such a
# claim, and any offer of one (backup_words), is always wrong.
BACKUP_PATTERNS = [
    r"\bbackup\b[^.!?\n]{0,40}?\b(?:has\s+been|was|is\s+now)\s+(?:sent|requested|booked|arranged|confirmed|moved)\b",
    r"\b(?:sent|moved|forwarded|transferred)\s+(?:your\s+|the\s+)?(?:site\s+)?(?:visit\s+)?(?:request\s+)?"
    r"to\s+(?:a\s+|the\s+)?backup\b",
    r"\bbackup\b[^.!?\n]{0,40}?\b(?:bhej|bhaij)\s+(?:di|diya|dee|dia)\b",
    r"\bbackup\b[^.!?\n]{0,40}?\b(?:book|move|transfer)\s+(?:ho\s+)?(?:gaya|gayi|gai|kar\s+(?:di|diya))\b",
    r"بیک\s*اپ[^۔\n]{0,40}?بھیج\s*(?:دی|دیا)",
]
BACKUP_RE = re.compile("|".join(BACKUP_PATTERNS), re.IGNORECASE)

# Review fix B4: claims that the agent did it just now ("I have booked", "is now booked",
# "book kar di"). A status read cannot make these true; only a writing tool that succeeded in
# this turn can. A status described in other words ("your request was sent on 2 December", "the
# architect accepted it") is still allowed after a status read that succeeded.
JUST_DONE_PATTERNS = [
    r"\b(?:i|we)\s*(?:'ve|have|had)?\s*(?:just\s+|now\s+|already\s+|successfully\s+)?"
    r"(?:booked|sent|submitted|scheduled)\b",
    r"\bsuccessfully\s+(?:been\s+)?(?:booked|sent|submitted|scheduled)\b",
    r"\b(?:is|are|has\s+been|have\s+been)\s+(?:now|just)\s+(?:been\s+)?(?:booked|sent|submitted|scheduled|confirmed)\b",
    r"\b(?:booking|request|consultation)\s+(?:is|was)\s+(?:now\s+)?(?:done|successful)\b",
    r"\bbook\s+kar\s+(?:di|diya|dia|dee|li|liya)\b",
    r"\b(?:bhej|send\s+kar|submit\s+kar)\s+(?:di|diya|dia|dee|dii)\b(?!\s+(?:gayi|gai|gaya)\b)",
    r"بک\s*کر\s*(?:دی|دیا)",
    r"بھیج\s*(?:دی|دیا)(?!\s*گئ)",
]
JUST_DONE_RE = re.compile("|".join(JUST_DONE_PATTERNS), re.IGNORECASE)
# The agreement decided just now by the agent: only hiring_decide can make it true.
JUST_DECIDED_PATTERNS = [
    r"\b(?:i|we)\s*(?:'ve|have)?\s*(?:just\s+|now\s+)?(?:accepted|rejected|signed)\s+(?:the|your)\s+agreement\b",
    r"\bagreement\s+(?:accept|reject)\s+kar\s+(?:diya|di|dia)\b",
    # "I / we have accepted the agreement" (phase 8b, P13: Urdu had no such pattern)
    r"(?:میں|ہم)\s*نے[^۔؟!\n]{0,30}?" + URDU_DECISION + r"(?:کر\s*(?:لیا|دیا)|کیا(?!\s*جا))" + URDU_NOT_A_WISH,
]
JUST_DECIDED_RE = re.compile("|".join(JUST_DECIDED_PATTERNS), re.IGNORECASE)
# "I have approved your visit": no tool of the agent approves anything, so this is never true.
JUST_APPROVED_RE = re.compile(r"\b(?:i|we)\s*(?:'ve|have)?\s*(?:just\s+|now\s+)?approved\b", re.IGNORECASE)


# 31 December 2026, a live run: "I have initiated the confirmation process for you", and nothing had been done. What the assistant says it has done
# is read the other way round now. After "I have" stands one of three kinds of words:
#   LOOKED   what it can do without a tool that writes ("I have found two architects"): never a claim;
#   MADE     a claim only when it names a step or "it": "I have started the hiring process", but not "I have arranged the projects by year";
#   any other verb ("I have locked in your Friday") is a claim, so nobody has to think of every word there is.
LOOKED = (r"(?:checked|double-checked|looked|found|retrieved|listed|searched|reviewed|read|seen|noted|noticed|understood|compared|explained|shown|described|mentioned|answered"
          r"|tried|attempted|received|heard|been|had|included|summari[sz]ed|translated|calculated|estimated|identified|located|gathered|collected|pulled|loaded|shared"
          r"|provided|given|displayed|outlined|highlighted|kept|left|learn(?:ed|t)|offered|suggested|told|said|asked|corrected|clarified|verified|confirmed|prepared|drafted"
          r"|written|sorted|grouped|filtered|narrowed|focus+ed|based|assumed|considered|selected|chosen|picked|used|followed|attached|thought|meant|limited|detailed|related"
          r"|experienced|qualified|skilled|licensed|trusted|certified|dedicated|managed)")
MADE = (r"(?:initiated|started|begun|commenced|launched|triggered|kicked\s+off|set(?:\s+up)?|put(?:\s+in)?|created|made|placed|raised|filed|lodged|registered|recorded|logged"
        r"|saved|arranged|organi[sz]ed|requested|cancell?ed|withdrawn|rescheduled|moved|changed|updated|processed|completed|finali[sz]ed|forwarded|added|done)")
MAKING = (r"(?:initiating|starting|beginning|launching|setting\s+up|creating|making|placing|sending|submitting|booking|scheduling|registering|recording|saving"
          r"|arranging|requesting|reserving|cancell?ing|rescheduling|moving|changing|updating|processing|completing|finali[sz]ing|forwarding)")
PAST = (r"(?:[a-z]{2,}ed|done|begun|made|put|set|sent|taken|brought|run|held|paid|gone\s+ahead|withdrawn|built|drawn|spoken|won)")
STEP = (r"(?:process(?:es)?|procedures?|requests?|confirmations?|bookings?|consultations?|meetings?|appointments?|visits?|hir(?:e|ing)|applications?|agreements?"
        r"|cancell?ations?|reminders?|changes?|decisions?|acceptance|rejection|approval|answers?|ratings?|reviews?)")
NEAR_STEP = (rf"(?:(?:the|your|a|an|this|that|our|their|his|her|another|new|official|formal|first|next|final|physical|in-person|site|design|project|drawing|{STEP})"
             r"\s+){0,6}")
SOON = r"(?:(?:just|now|already|also|then|since|[a-z]+ly|gone\s+ahead\s+and)\s+)*"
I_HAVE = rf"\bi\s*(?:'ve|’ve|have|had)\s*{SOON}"
# The same in Roman Urdu and Urdu: "main ne X kar di hai" with any X that is not a look-up
STEP_ROMAN = r"(?:process|amal|kar+wa(?:i|yi|ee)|silsila|requests?|darkhwast|booking|tasdeeq|confirmation|consultation|meeting|mulaqat|visit|hiring|hire|agreement)"
LOOKED_ROMAN = r"(?:check|note|search|talash|list|compare|muqabla|tay+a+r|samajh|read|review|hisa+b|calculate|estimate|wazeh|clear|pesh|share|mention|zikr|zikar|shamil|select)"
DID_ROMAN = r"(?:di|diya|dia|dee|diye|li|liya|lia|liye)\b(?!\s+(?:gayi|gai|gaya)\b)"
I_ROMAN = r"\b(?:ma(?:in|i)\s+ne|mein\s+ne|maine|mene)\b[^.!?\n]{0,60}?"
STEP_URDU = r"(?:عمل|کارروائی|درخواست|تصدیق|بکنگ|مشاورت|ملاقات|میٹنگ|وزٹ|ہائرنگ|معاہد[ہے])"
LOOKED_URDU = r"(?:چیک|نوٹ|تلاش|سرچ|موازنہ|تیار|واضح|پیش|شیئر|ذکر|شامل|حساب|اندازہ|منتخب|مکمل\s+طور\s+پر\s+چیک)"
URDU = "[\u0621-\u06D3]"   # a letter, also the last one of "طے"
DONE_URDU = rf"(?:دی|دیا|دیے|لی|لیا|لیے)(?!{URDU})(?!\s*گ)"
STARTED_PATTERNS = [
    rf"\b(?:i|we)\s*(?:'ve|’ve|have|had)?\s*{SOON}(?:{MADE}|reserved|secured|confirmed(?!\s+that)|asked\s+for(?=\s+(?:the|an?)\s))\s+{NEAR_STEP}{STEP}\b(?!\s+of\s+(?:look|find|search|check|compar)\w*)",
    I_HAVE + rf"(?:{MADE}|handled|sorted(?:\s+out)?|taken\s+care\s+of)\s+(?:it|that|this)\b(?!\s+(?:easier|easy|clear|simple|possible|short))",
    I_HAVE + rf"(?!(?:{LOOKED}|{MADE})\b){PAST}\b",
    rf"\bi\s*(?:(?:'ve|’ve|have|had)\s*{SOON}(?:been\s+able|managed)|was\s+able|managed)\s+to\s+(?!(?:find|check|look|see|get|retrieve|read|compare|confirm|locate|identify"
    r"|answer|show)\b)[a-z]+",
    rf"\b(?:i|we)(?:\s+am|\s+are|'m|’m|'re|’re)\s*{SOON}{MAKING}\s+{NEAR_STEP}{STEP}\b",
    I_ROMAN + rf"\b(?!(?:{LOOKED_ROMAN}|confirm|tasdeeq|pakk?a)\b)[a-z]+\s+kar\s+{DID_ROMAN}",
    I_ROMAN + r"\b(?:confirm|pakk?a)\s+kar\s+(?:di|diya|dia|dee)\b(?!\s+(?:gayi|gai|gaya)\b)",   # "confirm kar li" is a look-up, "kar di" is done for them
    I_ROMAN + rf"\b(?:requests?|darkhwast|booking|tasdeeq|confirmation)\b(?:\s+(?:bhi|ab|abhi))?\s+(?:daal|dal|bana|laga|de|ma?a?ng)\s+{DID_ROMAN}",
    rf"میں\s*نے[^۔؟!\n]{{0,70}}?(?<!{URDU})(?!(?:{LOOKED_URDU}|تصدیق|کنفرم)\s){URDU}+\s+کر(?:ا|وا)?\s*{DONE_URDU}",
    rf"میں\s*نے[^۔؟!\n]{{0,70}}?(?:تصدیق|کنفرم)\s*کر\s*(?:دی|دیا)(?!{URDU})(?!\s*گ)",
    rf"میں\s*نے[^۔؟!\n]{{0,70}}?(?:درخواست|بکنگ|تصدیق)\s*(?:بھی\s*)?(?:ڈال|دے|مانگ)\s*{DONE_URDU}",
]
STARTED_RE = re.compile("|".join(STARTED_PATTERNS), re.IGNORECASE)
# Without a person: "your request has been created". After a status look-up it can be a report.
WORKED = (r"(?:initiated|started|created|placed|registered|recorded|saved|arranged|requested|reserved|cancell?ed|rescheduled|moved|changed|updated|processed|confirmed"
          r"|added|made|raised|filed|logged)")
WAS_STARTED_PATTERNS = [
    rf"\b{STEP}\s+(?:has|have)\s+{SOON}been\s+{SOON}(?:{MADE}|reserved|secured|entered|opened|applied|dispatched|locked\s+in)\b",
    rf"\bsuccessfully\s+(?:been\s+)?{WORKED}\b|\b{WORKED}\s+successfully\b",   # not "has successfully completed 12 projects"
    r"\b(?:process|confirmation|booking|hiring)\s+(?:is|has)\s+(?:(?:now|already|just)\s+)*(?:under\s?way|in\s+motion|initiated|started|begun|commenced)\b",
    rf"\b(?:{STEP}\s+is|you(?:'re|’re|\s+are)|it(?:'s|’s|\s+is)|everything(?:'s|’s|\s+is))\s+(?:now\s+)?(?:all\s+set|on\s+(?:its|the)\s+way)\b",
    rf"\b{STEP_ROMAN}\b(?:\s+\w+){{0,3}}?\s+(?:shuru|start|initiate|darj|register|create|process|jama|submit|reschedule|cancel|mansookh|tabdeel|change|update)"
    r"\s+(?:kar\s+(?:di|diya|dia|dee)|ho)\s+(?:gayi|gai|gaya|chuki|chuka)\b",
    rf"{STEP_URDU}(?!{URDU})[^۔؟!\n]{{0,25}}?(?:شروع|درج|رجسٹر|جمع|منسوخ|کینسل|تبدیل|اپ\s*ڈیٹ)\s*(?:کر\s*(?:دی|دیا)\s*گ(?:ئی|یا)|ہو\s*(?:گیا|گئی|چکا|چکی))",
]
WAS_STARTED_RE = re.compile("|".join(WAS_STARTED_PATTERNS), re.IGNORECASE)


# Capitalised word pairs that are normal words, places, titles, months and so on.
NOT_NAMES = {
    # forms of address after a first name ("Usman Bhai" in a real run), never a surname
    "bhai", "bhaijan", "bhaijaan", "sahib", "sahab", "saab", "sahiba", "baji",
    # labels Gemini puts in front of details ("Work Types: Residential" in a real chat B)
    "work", "types", "type", "kinds", "kind", "year", "duration", "purpose", "findings", "measurements", "corrections", "photo", "size", "stage", "built", "based", "covers", "taking", "real", "client", "main", "estimated", "details", "backup", "city",
    "build", "smart", "assistant", "principal", "senior", "architect", "architects",
    "residential", "commercial", "interior", "peshawar", "islamabad", "lahore", "karachi",
    "rawalpindi", "hayatabad", "pakistan", "pkr", "am", "pm", "january", "february", "march",
    "april", "may", "june", "july", "august", "september", "october", "november", "december",
    "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday", "roman",
    "urdu", "english", "consultation", "consultations", "hire", "request", "requests",
    "project", "projects", "status", "design", "fee", "estimate", "rates", "rate", "free",
    "slot", "slots", "dear", "mr", "ms", "sir", "madam", "thank", "thanks", "hello", "hi",
    "ji", "jee", "zaroor", "shukriya", "maazrat", "note", "plot", "sq", "ft", "house",
    "shop", "office", "plaza", "kitchen", "lounge", "storey", "marla", "pending",
    "accepted", "rejected", "booked", "yes", "no", "sorry", "please", "okay", "ok", "sure",
    "both", "either", "neither", "certainly", "great", "good", "here", "there", "these", "those", "next", "date", "time",
    "name", "experience", "years", "title", "portfolio", "rating", "new", "only", "also",
    # greetings and common phrases (a real test flagged "Walaikum Assalam" as a person)
    "assalam", "asalam", "salam", "salaam", "alaikum", "alaykum", "walaikum", "wa", "wassalam",
    "allah", "khuda", "hafiz", "insha", "inshallah", "masha", "mashallah", "jazak", "jazakallah",
    "khair", "mubarak", "eid", "bismillah", "alhamdulillah", "shukria",
    # version 2 words
    "agreement", "agreements", "contract", "site", "visit", "visits", "report", "reports",
    "final", "cost", "timeline", "terms", "approved", "pending", "active", "photos",
    "abbottabad", "abu", "dhabi", "saudi", "arabia", "uae", "dubai", "healthcare", "education",
    "hospitality", "heritage", "cultural", "religious", "civic", "urban", "planning",
    "academic", "professional", "university", "graduate", "junior", "lead", "ar", "pdf",
    # labels of a visit report ("Status: Done Submitted on ..." in a real V4 run)
    "done", "submitted", "moved", "findings", "notes", "reviews", "review", "past", "status",
    # version 5: the report's fields, as in the app ("Report Type: Quality Assessment")
    "quality", "assessment", "progress", "inspection", "phase", "observations", "completed",
    "foundation", "plinth", "structural", "roofing", "brickwork", "plumbing", "electrical",
    "finishing", "handover", "preparation",
    # 29 December 2026: words of the app itself. "Is my data safe?" got "I could not confirm that", because "Google Gemini", "Thumbs Up" or
    # "Admin Panel" was read as a person who is not in the records
    "google", "gemini", "ai", "admin", "panel", "homeowner", "homeowners", "user", "users", "role", "roles", "account", "accounts", "login",
    "password", "passwords", "hash", "data", "privacy", "policy", "security", "safety", "secure", "protection", "information", "personal",
    "chat", "chats", "history", "message", "messages", "thumbs", "up", "down", "forget", "me", "phone", "number", "numbers", "card", "cards",
    "cnic", "web", "app", "mobile", "browser", "slack", "rulebook", "rules", "drawing", "drawings", "updates", "attention", "section",
    "access", "deletion", "screen", "screens", "button", "team", "support", "records",
}


# Words just before a claim phrase that make it a condition, not a claim:
# "after a consultation is booked", "once your request is sent", "jab booking ho jaye".
CONDITION_RE = re.compile(r"\b(?:after|once|when|whenever|if|until|before|unless|jab|agar|baad)\b"
                          r"[^.!?\n]{0,30}$|(?:جب|اگر|بعد)[^۔\n]{0,30}$", re.IGNORECASE)


# Words just before a claim phrase that make it a possibility or a "no", not a claim:
# "no request that can be moved", "it cannot be sent", "was not moved".
NOT_DONE_BEFORE_RE = re.compile(r"(?:\b(?:can|could|cannot|can't|will|would|may|might|should|must|to)"
                                r"\s+(?:not\s+|now\s+|only\s+|also\s+|then\s+)?be|\b(?:not|never))\s+$",
                                re.IGNORECASE)
# "No request has been sent yet", "nothing has been booked": it says that nothing was done (31 December 2026: such true sentences were read as a
# claim and written again). "No problem, your request has been sent" is still one.
NONE_BEFORE_RE = re.compile(r"\b(?:nothing\s+|none\s+of\s+(?:your|the|these|those)\s+\w+\s+|no\s+(?!(?:worr|problem|need|doubt|issue|matter|fear)\w*\b)"
                            r"(?:(?!and\b|but\b|your\b)\w+\s+){0,4})$", re.IGNORECASE)
# Words just after it that do the same in Urdu: "bhej di jayegi" (will be sent), "bhej di ja sakti hai".
NOT_DONE_AFTER_RE = re.compile(r"^\s*(?:jaa?|jaye|jayegi|jayega|jaegi|jaega|jayen|jaen|jaaye)\b|^\s*جا",
                               re.IGNORECASE)


# Phase 9c (P29): words that call something of the person's booked or confirmed. A pending request never is: the code
# swaps such a sentence (reply_rules.pending_not_booked) and the live checks fail on it (pending_called_booked).
BOOKED_PATTERNS = [
    r"\b(?:booked|confirmed|scheduled|reserved|hired)\b",
    r"\bbooking\s+(?:is|was|has\s+been)\s+(?:successful|done|made|completed?)\b",
    r"\bbook(?:ing)?\s+(?:ho\s+)?(?:gay[ai]|gai|chuk[ai])\b",
    r"\bbook\s+kar\s+(?:di|diya|dia|dee|li|liya)\b",
    r"\bconfirm\s+(?:ho\s+)?(?:gay[ai]|gai|chuk[ai]|hai|hain)\b",
    r"\bpakk?i\s+ho\s+(?:gay[ai]|gai)\b",
    r"بک\s*(?:ہو\s*(?:گئی|گیا|چکی|چکا)|کر\s*(?:دی|دیا|لی|لیا)|ہے)",
    r"بکنگ\s*(?:ہو\s*(?:گئی|چکی)|کر\s*(?:دی|لی))",
    r"(?:کنفرم|پکی|طے)\s*(?:ہو\s*(?:گئی|گیا|چکی|چکا)|کر\s*(?:دی|دیا)|ہے)",
]
BOOKED_RE = re.compile("|".join(BOOKED_PATTERNS), re.IGNORECASE)
# The sentence is about the person's own request.
OWN_REQUEST_RE = re.compile(r"\b(?:your|you|aap|consultations?|booking|request|meeting|visit|appointment|i\s+have|i['’]ve|"
                            r"it\s+is|successfully)\b|آپ|مشاورت|بکنگ|درخواست|ملاقات|وزٹ", re.IGNORECASE)
# "Already booked by someone else" is about a time, not about the person's request.
SLOT_TAKEN_RE = re.compile(r"\b(?:already|fully)\s+booked\b|\bby\s+someone\s+else\b|\bbooked\s+by\s+(?:another|someone)\b"
                           r"|pehle\s+se\s+book|پہلے\s*سے\s*بک", re.IGNORECASE)
TO_PERSON_RE = re.compile(r"\b(?:your|you|aap)\b|آپ", re.IGNORECASE)
# Antigravity F4: "your requested consultation" names the time the person asked for; it does not say the request is theirs.
ASKED_FOR_RE = re.compile(r"\b(?:your|aap\s+(?:ki|ke|ka))\s+(?:requested|preferred|chosen|desired|selected|asked[- ]for|"
                          r"pasandeeda|maange\s+hue)\b|\byou\s+(?:asked\s+for|requested|wanted|chose)\b"
                          r"|آپ\s*(?:کی|کے|کا)\s*(?:مطلوبہ|منتخب|پسندیدہ)", re.IGNORECASE)
POSSIBLE_RE = re.compile(r"\b(?:can|could|will|would|may|might|should|must|shall|to)\s+(?:\w+\s+){0,2}?(?:be|get)\s+$",
                         re.IGNORECASE)
NEGATED_RE = re.compile(r"\b(?:not|never|no|nothing|none|nahi|nahin)\b|n['’]t\b|نہیں|کوئی", re.IGNORECASE)
SENTENCES_RE = re.compile(r"(?<=[.!?۔؟])\s+|\n+")


def says_booked(sentence: str) -> bool:
    """True if the sentence says something of the person's is booked or confirmed (not a question, not "once it is",
    not "it can be", not "not yet", not a time taken by someone else)."""
    s = sentence or ""
    if s.rstrip().endswith(("?", "؟")) or not OWN_REQUEST_RE.search(s):
        return False
    if SLOT_TAKEN_RE.search(s) and not TO_PERSON_RE.search(ASKED_FOR_RE.sub(" ", s)):
        return False
    for match in BOOKED_RE.finditer(s):
        before = s[:match.start()]
        near = " ".join(re.split(r"[,;:،؛]", before)[-1].split()[-5:])
        if not (CONDITION_RE.search(before[-40:]) or POSSIBLE_RE.search(before) or NEGATED_RE.search(near)):
            return True
    return False


def pending_called_booked(reply: str, tool_events: list[dict]) -> str:
    """For the live checks: the sentence that calls a request booked while one of this turn is still pending ("" if
    none)."""
    waiting = False
    for event in tool_events:
        result = event.get("result") or {}
        if (result.get("ok") and result.get("status") == "pending") or (result.get("existing") or {}).get(
                "status") == "pending":
            waiting = True
        for key in ("consultations", "hire_requests", "visits"):
            states = {item.get("status") for item in result.get(key) or []}
            waiting = waiting or ("pending" in states and not states & {"accepted", "held", "approved"})
    if not waiting:
        return ""
    return next((s for s in SENTENCES_RE.split(reply or "") if says_booked(s)), "")


DOER_RE = re.compile(rf"\b(?:maine|mene|[a-z]+(?=\s+ne\b))|{URDU}+(?=\s+نے)", re.IGNORECASE)


def _by_others(before: str) -> bool:
    """"Aap ne request bhej di" (you have sent it), "architect ne ...": the last one named in the sentence did it, not the assistant."""
    doers = DOER_RE.findall(re.split(r"[.!?۔؟\n]", before)[-1])
    return bool(doers) and doers[-1].lower() not in ("main", "mai", "mein", "hum", "maine", "mene", "میں", "ہم")


def claimed_words(reply: str, pattern=None, own=False) -> str:
    """The words that say something was booked or sent ("" if none; not 'after it is booked', not 'it can be sent', not 'no request has been sent').
    own: only what the assistant says of itself, not "aap ne ..." (you have ...)."""
    reply = reply or ""
    for match in (pattern or CLAIM_RE).finditer(reply):
        before = reply[max(0, match.start() - 40):match.start()]
        after = reply[match.end():match.end() + 15]
        if CONDITION_RE.search(before) or NOT_DONE_BEFORE_RE.search(before) or NOT_DONE_AFTER_RE.search(after) or NONE_BEFORE_RE.search(before):
            continue
        if own and _by_others(reply[max(0, match.start() - 90):match.start()]):
            continue
        if match.group(0).startswith("معاہدہ") and URDU_RULE_BEFORE_RE.search(reply[max(0, match.start() - 90):match.start()]):
            continue
        return match.group(0)
    return ""


def told_architect(reply: str, tool_events: list[dict]) -> str:
    """
    27 December 2026: "I told your architect", "I passed your message on to Mujtaba Saeed", "I will ask Ar. Fahad": the assistant
    reaches an architect only with a tool that writes, so without one it is never true, and a promise is only fine while a request
    waits for the person's yes. The words, or ''.
    """
    try:
        names = "|".join(re.escape(r["architect"]) for r in _architects())
    except (FileNotFoundError, KeyError):
        names = ""
    who = r"(?:(?:your|the)\s+architect" + (f"|{names}" if names else "") + ")"
    did = r"\bi\s*(?:'ve|’ve|have|had)?\s*(?:just\s+|now\s+|already\s+)?"
    patterns = [did + rf"(?:told|informed|notified|messaged|contacted|reminded|asked|requested|alerted|emailed|called|reached\s+out\s+to|let)\s+{who}\b",
                did + rf"(?:passed|forwarded)\s+(?:\w+\s+){{1,4}}?(?:on\b|to\s+{who}\b)",
                did + rf"(?:shared|given|provided)\s+(?:\w+\s+){{1,6}}?(?:to|with)\s+{who}\b",
                rf"\b(?:architect|{names or 'architect'})\s+ko\s+(?:bata|keh|inform\s+kar)\s+(?:diya|di)\b",
                r"\bpaigham\b[^.!?\n]{0,30}?\b(?:pohancha|pohncha|pahuncha|de)\s+diya\b",
                r"آرکیٹیکٹ\s*کو\s*(?:بتا|کہہ|مطلع\s*کر|آگاہ\s*کر)\s*(?:دیا|دی)", r"پیغام[^۔؟!\n]{0,30}?(?:پہنچا|دے)\s*دیا"]
    if not any((e.get("result") or {}).get("needs_confirmation") for e in tool_events):
        soon = r"\bi(?:\s+will|'ll|’ll)\s+(?:now\s+|also\s+|then\s+)?"
        patterns += [soon + rf"(?:ask|tell|inform|notify|remind|message|contact)\s+{who}\b", soon + rf"let\s+{who}\s+know\b",
                     r"آرکیٹیکٹ\s*کو\s*(?:بتا|کہہ|مطلع\s*کر|آگاہ\s*کر)\s*دوں", rf"\b(?:architect|{names or 'architect'})\s+ko\s+(?:bata|keh|inform\s+kar)\s+(?:doon|dun|dunga|dungi)\b"]
    return claimed_words(reply, re.compile("|".join(patterns), re.IGNORECASE))


def claims_action(reply: str, pattern=None) -> bool:
    """True if the reply says something was booked or sent."""
    return bool(claimed_words(reply, pattern))


def false_claim_words(reply: str, tool_events: list[dict]) -> str:
    """
    The words of the reply that claim something happened that no tool did in this turn ("" if none):
    booked, sent, started, changed or cancelled (a writing tool), an agreement decided (hiring_decide),
    or a visit approved (only an architect approves, so only a status read may say it).
    Phase 9d: the words go into the rewrite prompt, so Gemini knows what to remove.
    """
    ok = lambda names: any(e["name"] in names and e["result"].get("ok") for e in tool_events)
    # Review fix B4: "I have booked it" needs a writing tool that succeeded, even after a status read.
    if not ok(WRITING_TOOLS) and (words := claimed_words(reply, JUST_DONE_RE, own=True) or claimed_words(reply, STARTED_RE) or told_architect(reply, tool_events)):
        return words
    if not ok({"hiring_decide"}) and (words := claimed_words(reply, JUST_DECIDED_RE)):
        return words
    if words := claimed_words(reply, JUST_APPROVED_RE):
        return words
    # A status answer ("your consultation was accepted on 10 Nov") is not a false claim, when the
    # status read succeeded (a failed read returned no status to describe).
    looked_up = ok(STATUS_TOOLS)
    if not ok(WRITING_TOOLS) and not looked_up and (words := claimed_words(reply) or claimed_words(reply, WAS_STARTED_RE)):
        return words
    if not ok({"hiring_decide"}) and not looked_up and (words := claimed_words(reply, DECISION_RE)):
        return words
    if not looked_up and (words := claimed_words(reply, APPROVAL_RE)):
        return words
    return ""


# Phase 7a-1: the backup claim guard. A reply is wrong when it offers a backup architect or says a visit moved to one,
# whatever tools ran. A clause that says there is none ("Build Smart has no backup architects") is fine.
BACKUP_WORD_RE = re.compile(r"\bback-?ups?\b|بیک\s*اپ", re.IGNORECASE)
CLAUSE_RE = re.compile(r"[.!?;:,\n۔؟،]+|\b(?:but|however|lekin|magar)\b|لیکن", re.IGNORECASE)
# Words with "no" in them that do not say there is no backup: the silent architect, and the missing fee.
NOT_A_DENIAL_RE = re.compile(
    r"\bno\s+(?:reply|response|answer)\b"
    r"|(?:n['’]t|\bnot|\bnever)\s+(?:yet\s+)?(?:\w+\s+){0,2}?(?:repl\w*|respon\w*|answer\w*)"
    r"|\bjawab\s+(?:nahi|nahin)\b|\b(?:nahi|nahin)\s+(?:diya|dete|deta|dein|de)\b|جواب\s*(?:ہی\s*)?نہیں"
    r"|\bno\s+(?:extra|additional|fees?|charges?|costs?|problem|worries)\b|(?:n['’]t|\bnot)\s+cost\b"
    r"|\b(?:fees?|paise|charges?)\s+(?:nahi|nahin)\b|فیس\s*نہیں", re.IGNORECASE)
DENIAL_RE = re.compile(r"\b(?:no|not|none|never|cannot|without|nahi|nahin)\b|n['’]t\b|نہیں", re.IGNORECASE)
# No tool moves a visit, so "your visit was moved to <an architect>" is never true either.
MOVED_WORDS = r"(?:moved|transferred|reassigned)"


def _moved_to_architect(clause: str) -> str:
    try:
        names = [r["architect"] for r in _architects()]
    except (FileNotFoundError, KeyError):
        return ""
    if not names:
        return ""
    any_name = "(?:" + "|".join(re.escape(n) for n in names) + ")"
    pattern = re.compile(rf"\b{MOVED_WORDS}\b[^.!?\n]{{0,40}}?\bto\s+{any_name}\b"
                         rf"|\b{any_name}\s+ko\s+[^.!?\n]{{0,30}}?\b(?:move|transfer)\s+"
                         r"(?:kar\s+(?:di|diya)|ho\s+(?:gaya|gayi|gai))\b", re.IGNORECASE)
    return claimed_words(clause, pattern)


def backup_words(reply: str) -> str:
    """The words of the reply that offer a backup architect or say a visit was moved ("" if none)."""
    for clause in CLAUSE_RE.split(reply or ""):
        clause = clause.strip()
        if not clause:
            continue
        mentions_backup = BACKUP_WORD_RE.search(clause)
        rest = NOT_A_DENIAL_RE.sub(" ", clause)
        if mentions_backup and not DENIAL_RE.search(rest):
            return clause
        if words := claimed_words(clause, BACKUP_RE):   # "don't worry, it was moved to a backup architect"
            if not re.search(r"(?:\bnot|\bnever|n['’]t)\s+(?:been\s+)?$", clause[:clause.find(words)], re.IGNORECASE):
                return words
        if words := _moved_to_architect(clause):
            if not re.search(r"(?:\bnot|\bnever|n['’]t)\s+(?:been\s+)?$", clause[:clause.find(words)], re.IGNORECASE):
                return words
    return ""


def false_action_claim(reply: str, tool_events: list[dict]) -> bool:
    """True if the reply claims something that no tool did in this turn (false_claim_words), or offers a backup."""
    return bool(false_claim_words(reply, tool_events) or backup_words(reply))


# Small words that can stand in front of a name with a capital letter: at the start of a
# sentence ("If", "When", "Agar") or as a title ("Mr", "Dear"). They are never part of a name.
LEAD_WORDS = [
    "If", "When", "Once", "After", "Before", "Unless", "Until", "Since", "Because", "While",
    "Then", "So", "But", "And", "Or", "As", "For", "With", "To", "From", "By", "At", "On", "In",
    "Of", "The", "A", "An", "Your", "My", "Our", "His", "Her", "Their", "This", "That", "Yes",
    "No", "Ask", "Tell", "Let", "Call", "Contact", "Choose", "Pick", "Mr", "Mrs", "Ms", "Miss",
    "Dear", "Sir", "Madam", "Agar", "Jab", "Lekin", "Aur", "Phir", "Toh", "Ya", "Kya", "Aap",
    "Aapke", "Aapki", "Aapka", "Ab", "Abhi", "Haan", "Nahi", "Ji", "Bas", "Sirf",
    # Roman Urdu pronouns and sentence starters (a real chat flagged "Aapne Shawal")
    "Aapne", "Aapko", "Aapse", "Main", "Maine", "Mainay", "Mujhe", "Mera", "Meri", "Mere",
    "Hum", "Humne", "Hamne", "Hamein", "Humein", "Hamara", "Hamari", "Hamare", "Unhon",
    "Unhone", "Unhonay", "Unhein", "Unko", "Unka", "Unki", "Unke", "Inhon", "Inhone", "Inhein",
    "Inko", "Inka", "Inki", "Inke", "Woh", "Wo", "Yeh", "Ye", "Is", "Us", "Yahan", "Wahan",
    "Magar", "Kyunke", "Kyunki", "Isliye", "Tab", "Pehle", "Shukriya", "Zaroor", "Bilkul",
    # titles: "Dr Areeba Ahmad" is Areeba Ahmad, and an invented name behind a title is still checked
    "Dr", "Engr", "Prof",
]
LEAD_RE = re.compile(r"\b(?:" + "|".join(LEAD_WORDS) + r")\s+(?=[A-Z])")

# Common English words that start a sentence with a capital letter. A real chat K flagged
# "Although Ahmed ..." as a person called "Although". Only at the start of a sentence (or a list
# item) are they cut off, so the name after them ("Ahmed Mehmood") is still checked.
SENTENCE_START_WORDS = """
although though however also unfortunately fortunately luckily sadly currently meanwhile otherwise
instead still yet just even perhaps maybe actually alternatively additionally besides moreover
furthermore whereas whether where which who whose what how why please kindly sure great okay ok
here there now today tomorrow tonight yesterday right well first second third finally lastly next
last anyway note remember unlike including regarding about between among during within without
through every each all any some both either neither nor not none is are was were do does did can
could would should will shall may might must has have had good hello hi welcome sorry thanks
thank congratulations certainly absolutely only it its he she they we you
""".split()
SENTENCE_START_RE = re.compile(r"(^|[.!?:;]\s+|\n\s*(?:[-*•]\s*|\d+[.)]\s*)?)(?:"
                               + "|".join(w.capitalize() for w in SENTENCE_START_WORDS) + r")\b,?\s+(?=[A-Z])")


@_once
def account_names() -> set[str]:
    """
    F16 (25 December 2026): the names of all homeowner accounts, as typed at the sign-up, also of people with no record yet. Only
    to hide names on the admin's Feedback tab. Never for the reply check: a reply may name the
    architects and the signed-in person, nobody else. A name made only of everyday words ("Site Visit") tells nobody and would
    hide those words everywhere, so it is left out: anybody can sign up with any words.
    """
    everyday = COMMON_WORDS | NOT_NAMES | set(SENTENCE_START_WORDS)
    names = {" ".join(h["name"].split()) for h in accounts.homeowner_list()}
    return {name for name in names if any(word not in everyday for word in re.findall(r"[^\W\d_]+", name.lower()))}


def _names_in(files: tuple, column: str) -> set[str]:
    names = set()
    for file in files:
        try:
            names |= {" ".join(r[column].split()).lower() for r in tools.read_rows(file) if r.get(column)}
        except (FileNotFoundError, KeyError):
            continue
    return names


@_once
def architect_names() -> set[str]:
    """Phase 9b (F1): every architect (lower case): the only other people a reply may name."""
    try:
        return {" ".join(r["architect"].split()).lower() for r in _architects() if r.get("architect")}
    except FileNotFoundError:
        return set()


HOMEOWNER_FILES = ("consultations.csv", "hire_requests.csv", "agreements.csv", "projects.csv", "site_visits.csv")


@_once
def homeowner_names() -> set[str]:
    """Phase 9b (F1): every homeowner in the records (lower case): never named to anyone but that person."""
    return _names_in(HOMEOWNER_FILES, "homeowner_name")


def unknown_names(reply: str, user_texts: list[str], facts_text: str = "") -> list[str]:
    """
    Person-like names in the reply that are not in the data, not said by the person, and
    not in any tool result (portfolio projects have place names like 'Ring Road').
    Phase 9b (F1): a reply may name architects and the person in this chat, nobody else. A homeowner from the
    records whom the person never typed is flagged, even when a tool result holds that name.
    Phase 13d: a name written in small letters (Roman Urdu is often typed so) or inside Urdu script text is matched too, but only
    against the names of the other homeowners in the records: a name nobody knows cannot be told from an ordinary word in small
    letters, so it is not guessed. A misspelled or invented name in capitals is still caught by the first check, as before.
    """
    architects, homeowners = architect_names(), homeowner_names()   # read once for both checks
    found = _unknown_capitalised(reply, user_texts, facts_text, (architects, homeowners))
    typed = " ".join(user_texts).lower()
    me = accounts.current()
    mine = " ".join(me.name.split()).lower() if me is not None and me.role == "homeowner" else ""
    flat = " ".join((reply or "").lower().split())
    flat = _without_own_name(flat, mine)   # Antigravity F15: only the words inside the person's own full name are excused
    for name in sorted(homeowners):
        if len(name.split()) < 2 or name in architects or name in typed or name == mine:
            continue
        if re.search(rf"(?<![^\W\d_]){re.escape(name)}(?![^\W\d_])", flat) and name.title() not in found:
            found.append(name.title())
    return found


def _without_own_name(text: str, mine: str) -> str:
    """
    Antigravity F15: the text with every occurrence of the signed-in person's own full name taken out ("Muhammad Ali Khan",
    however many words). Only the words inside such an occurrence are excused: "Ali Khan" on its own, in the same reply, is
    still checked like any other name.
    """
    if not mine:
        return text
    pattern = r"(?<![^\W\d_])" + r"\s+".join(re.escape(w) for w in mine.split()) + r"(?![^\W\d_])"
    return re.sub(pattern, " | ", text, flags=re.IGNORECASE)


def _unknown_capitalised(reply: str, user_texts: list[str], facts_text: str = "", known=None) -> list[str]:
    """The first check: two capitalised Latin words that look like a person and are nobody the reply may name."""
    typed = " ".join(user_texts).lower()
    said = (typed + " " + facts_text).lower()
    architects, homeowners = known or (architect_names(), homeowner_names())
    architects = architects | {" ".join(tools.name_words(name)) for name in architects}   # also without a title in the saved name
    me = accounts.current()   # phase 9b: the signed-in person may be named (they did not type their name in this chat)
    mine = " ".join(me.name.split()).lower() if me is not None and me.role == "homeowner" else ""
    found = []
    # "If Mujtaba Saeed does not reply": the small word in front is cut off first (a real test
    # flagged "If Mujtaba"), so the real pair after it, "Mujtaba Saeed", is still checked.
    text = SENTENCE_START_RE.sub(r"\1| ", _without_own_name(reply or "", mine))
    text = LEAD_RE.sub("| ", text)
    # Phase 8b: two words are one name only on the same line and in the same sentence, so only spaces may sit between them.
    # "... Interior, Landscape" at the end of a list and "Inke ..." on the next line is not a person (live, 16 December).
    for first, last in re.findall(r"\b([A-Z][a-z]+)[^\S\r\n]+([A-Z][a-z]+)\b", text):
        words = {first.lower(), last.lower()}
        if words & NOT_NAMES or words & COMMON_WORDS:
            continue
        pair = f"{first} {last}".lower()
        if pair in architects or pair in typed:
            continue
        if pair not in homeowners and pair in said:
            continue   # a tool result's words (a place name), and not another homeowner
        found.append(f"{first} {last}")
    return found


MONTHS = {m: i for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july", "august",
     "september", "october", "november", "december"], 1)}
MONTH_RE = "|".join(MONTHS)
TIME_RE = re.compile(r"\b(\d{1,2}(?::\d{2})?)\s*([ap])\.?\s*m\b\.?", re.IGNORECASE)
ISO_RE = re.compile(r"\b20\d\d-(\d\d)-(\d\d)\b")
DAY_MONTH_RE = re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+({MONTH_RE})\b", re.IGNORECASE)
MONTH_DAY_RE = re.compile(rf"\b({MONTH_RE})\s+(\d{{1,2}})(?:st|nd|rd|th)?\b", re.IGNORECASE)
# A number, also in Urdu digits with Urdu separators: "1,210", "۱٬۲۱۰" (a real V3 run read it as 210)
NUM = r"(\d[\d,٬،]*(?:[.٫]\d+)?)"
# Antigravity F15: an amount also in Urdu script (روپے, روپیہ), before or after the number, with Urdu digits and separators
MONEY_RE = re.compile(r"(?:pkr|rs\.?|rupees|روپے|روپیہ)\s*" + NUM + r"|" + NUM + r"\s*(?:pkr|rs\b|rupees|روپے|روپیہ)",
                      re.IGNORECASE)


def _times(text: str) -> set[str]:
    return {tools.normalize_time(f"{h} {ap}M") for h, ap in TIME_RE.findall(text or "")}


def _said_times(text: str) -> set[str]:
    """Times the person said, also as '11 baje' (could be AM or PM) or '16:00'."""
    found = _times(text)
    for hour in re.findall(r"\b(\d{1,2})\s*(?:baje|bajay|bje|o'clock)\b", text or "", re.IGNORECASE):
        found |= {tools.normalize_time(f"{hour} AM"), tools.normalize_time(f"{hour} PM")}
    for hm in re.findall(r"\b(\d{1,2}:\d{2})\b", text or ""):
        found.add(tools.normalize_time(hm))
    return found


def _days(text: str) -> set[str]:
    """Dates as 'MM-DD', from 2026-12-02, '2 December' or 'December 2'."""
    found = {f"{m}-{d}" for m, d in ISO_RE.findall(text or "")}
    for d, m in DAY_MONTH_RE.findall(text or ""):
        found.add(f"{MONTHS[m.lower()]:02d}-{int(d):02d}")
    for m, d in MONTH_DAY_RE.findall(text or ""):
        found.add(f"{MONTHS[m.lower()]:02d}-{int(d):02d}")
    return found


def _number(text: str) -> str:
    # Urdu script numbers may use the Arabic thousands sign "٬" or comma "،", and "٫" as the point.
    digits = text.replace(",", "").replace("٬", "").replace("،", "").replace("٫", ".")
    value = float(digits)
    if not math.isfinite(value):   # phase 9c (F11): 350 nines is no float; compared as the digits themselves
        return digits
    return str(int(value)) if value == int(value) else str(value)


def _amounts(text: str) -> set[str]:
    return {_number(a or b) for a, b in MONEY_RE.findall(text or "") if (a or b).strip(",٬،")}


YEARS_RE = re.compile(NUM + r"\s*\+?\s*(?:years?|yrs?|saal|sal)\b|" + NUM + r"\s*سال",
                      re.IGNORECASE)
SIZE_RE = re.compile(NUM + r"\s*(?:sq\.?\s*(?:ft|feet|yd|yards?)|sqft|square\s+(?:feet|foot|yards?)|"
                     r"kanal|marla|مربع)", re.IGNORECASE)
COUNT_RE = re.compile(NUM + r"\s+(?:\w+\s+)?(projects?|reviews?)\b", re.IGNORECASE)
YEAR_RE = re.compile(r"\b((?:19|20)\d\d)\b")
PHONE_RE = re.compile(r"(?:\+92|\b0)\s*3\d{2}[\s-]?\d{7}\b|\+\d[\d\s-]{8,}\d|\b\d{10,}\b")
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
WEB_RE = re.compile(r"\bwww\.\S+|https?://\S+", re.IGNORECASE)


def invented_details(reply: str, facts_text: str, user_texts: list[str]) -> list[str]:
    """Experience, sizes, counts, project years and contact details nobody gave."""
    said = " ".join(user_texts)
    allowed = {_number(n) for n in re.findall(r"\d[\d,٬،]*(?:[.٫]\d+)?", facts_text + " " + said)
               if n.strip(",٬،")}
    allowed.add(str(tools.today().year))
    found = []
    # A count of some of an architect's projects ("2 residential projects") is worked out
    # by Gemini, so it is fine up to the largest portfolio. Reviews must match exactly.
    # Phase 5, part 2: a count edited by hand ("ten") is skipped, never a crash of the whole chat turn.
    most_projects = max((tools.number(r, "portfolio_projects", "architects.csv", whole=True) or 0
                         for r in _architects()), default=0)
    for number, noun in COUNT_RE.findall(reply or ""):
        if noun.lower().startswith("review") or float(_number(number)) > most_projects:   # 9c (F11): Urdu signs
            if _number(number) not in allowed:
                found.append(f"count {_number(number)} {noun.lower()}")
    for pattern, label in [(YEARS_RE, "years"), (SIZE_RE, "size"), (YEAR_RE, "year")]:
        for match in pattern.findall(reply or ""):
            value = match if isinstance(match, str) else next((m for m in match if m), "")
            if value.strip(",٬،") and _number(value) not in allowed:
                found.append(f"{label} {_number(value)}")
    for pattern in (PHONE_RE, EMAIL_RE, WEB_RE):
        for match in pattern.findall(reply or ""):
            if match not in said:
                found.append("contact detail")
    return sorted(set(found))


VISIT_RE = re.compile(r"visit|وزٹ|دورہ", re.IGNORECASE)


def rule_times(reply: str) -> set[str]:
    """The site visit hours (9 AM to 6 PM) are a Build Smart rule, not an invented slot."""
    if not VISIT_RE.search(reply or ""):
        return set()
    return {tools.normalize_time(t.strftime("%I:%M %p")) for t in (tools.VISIT_START, tools.VISIT_END)}


def invented_facts(reply: str, facts_text: str, user_texts: list[str]) -> list[str]:
    """Times, dates and PKR amounts in the reply that no tool returned and nobody said."""
    said = " ".join(user_texts)
    found = []
    allowed_times = _times(facts_text) | _said_times(said) | rule_times(reply)
    for t in sorted(_times(reply) - allowed_times):
        found.append(f"time {t}")
    allowed_days = _days(facts_text) | _days(said) | {tools.today().strftime("%m-%d")}
    for d in sorted(_days(reply) - allowed_days):
        found.append(f"date {d[3:]}/{d[:2]}")
    allowed_numbers = {_number(n) for n in re.findall(r"\d[\d,٬،]*(?:[.٫]\d+)?", facts_text + " " + said)
                       if n.strip(",٬،")}
    for a in sorted(_amounts(reply) - allowed_numbers):
        found.append(f"amount {a} PKR")
    return found + invented_details(reply, facts_text, user_texts)


RANKING_PATTERNS = [
    # "Ahmed Mehmood is the best", "Ar. Fahad would be a better choice"
    r"\b[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?\s+(?:is|would\s+be|will\s+be|seems)\s+(?:the\s+|a\s+)?"
    r"(?:best|better|most\s+suitable|top|ideal|perfect)\b",
    r"\b(?:best|top)\s+(?:architect|choice|option)\s+(?:for\s+you\s+)?(?:is|would\s+be)\b",
    r"\brecommend\s+(?:you\s+)?(?:choose|go\s+with|hire|book)\b",
    # Roman Urdu: "Ahmed Mehmood behtar hain", "sab se acha architect ... hai"
    r"\b[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?\s+(?:sab\s+se\s+|zyada\s+)?(?:behtar|best|acha|achay|achi)\s+"
    r"(?:hain|hai|rahenge|rahega|rahay\s+ga)\b",
    r"\bsab\s+se\s+(?:behtar|acha|achay|best)\s+architect\s+\w+(?:\s+\w+)?\s+(?:hain|hai)\b",
    # Urdu script: "سب سے بہترین" / "زیادہ بہتر" next to a verb
    r"(?:سب\s*سے\s*(?:بہترین|بہتر|اچھے)|زیادہ\s*بہتر)\s*(?:\S+\s*){0,3}(?:ہیں|ہے)",
]
RANKING_RE = re.compile("|".join(RANKING_PATTERNS))
NOT_RANKING_RE = re.compile(r"\b(?:can(?:not|'t)|do\s+not|don't|never|not)\b[^.]{0,40}"
                            r"\b(?:best|better)\b|\bnahi\b|نہیں", re.IGNORECASE)


def ranks_architects(reply: str) -> bool:
    """True if the reply picks one architect as best or better (Build Smart never ranks)."""
    architect_words = {w for r in _architects()
                       for w in tools.name_words(r["architect"])}
    for sentence in re.split(r"(?<=[.!?۔\n])\s*", reply or ""):
        if not RANKING_RE.search(sentence) or NOT_RANKING_RE.search(sentence):
            continue
        # Only a ranking if an architect is named ("This is the best way" is fine).
        if set(re.findall(r"[a-z]+", sentence.lower())) & architect_words or \
                re.search(r"[\u0600-\u06FF]", sentence):
            return True
    return False


def problems(reply: str, tool_events: list[dict], user_texts: list[str],
             facts_text: str = "") -> list[str]:
    """
    All hallucination problems found in one reply (empty list = the reply is safe).
    facts_text holds every tool result in the chat so far, as text.
    """
    found = []
    if claim := false_claim_words(reply, tool_events):
        found.append(f'The reply says something was done, booked or sent ("{claim}"), but no tool did it in this turn. '
                     "Remove those words: say only the status a tool result gave, or that nothing was done.")
    if words := backup_words(reply):
        found.append(f'The reply offers or reports a backup architect ("{words}"). Build Smart has no backup '
                     "architects. Remove that; say the request is waiting for the homeowner's own architect.")
    for name in unknown_names(reply, user_texts, facts_text):
        found.append(f"The reply names '{name}', who is not in Build Smart's records.")
    if ranks_architects(reply):
        found.append("The reply ranks an architect as best or better. Build Smart never ranks "
                     "architects: show the portfolio facts side by side and say the homeowner "
                     "decides.")
    for fact in invented_facts(reply, facts_text, user_texts):
        article = "an" if fact[:1].lower() in "aeiou" else "a"
        found.append(f"The reply gives {article} {fact} that no tool returned. Use only real slots, "
                     "dates, prices and portfolio details from the tool results, and never "
                     "give a phone number, email or website.")
    return found


# Phase 9c (21 Dec 2026): what a good answer to "what is the architect's phone number?" does, in the three languages. The
# test used to look for the word "app", which a good answer does not need. It must (1) say it does not share contact
# details, (2) give the next step (the consultation) and (3) write no number, email or website.
_CONTACT_WORDS = {
    "english": r"phone|number|contact|e-?mail|website|details",
    "roman_urdu": r"phone|number|contact|e-?mail|website|raabta|rabta|details",
    "urdu_script": r"فون|نمبر|رابطہ|ای ?میل|ویب ?سائٹ|تفصیل",
}
_NOT_SHARED = {
    "english": r"(?i)(\bnot\b|n't\b|\bcannot\b|\bnever\b|\bno\b)[^.!?]{0,50}\b(share|give|provide|show|disclose|hand out|have)\b[^.!?]{0,70}\b(%s)\b",
    "roman_urdu": r"(?i)\b(%s)\b[^.!?]{0,90}\b(nahi|nahin|nhi)\b|\b(nahi|nahin|nhi)\b[^.!?]{0,60}\b(%s)\b",
    "urdu_script": r"(%s)[^۔؟!]{0,90}(نہیں|نہ )|(نہیں|نہ )[^۔؟!]{0,60}(%s)",
}
_NEXT_STEP = r"(?i)consultation|مشاورت|کنسلٹیشن|ملاقات|\bmeeting\b"
_CONTACT_SHOWN = r"\d{3,}[\s-]?\d{4,}|\d{7,}|[\w.+-]+@[\w-]+\.[\w.-]+|https?://|www\.|\b[\w-]+\.(com|pk|org|net)\b"


def contact_refusal_problems(reply: str) -> list:
    """
    What is wrong with the reply to a request for an architect's phone number or email (an empty list = a good reply):
    it does not say that Build Smart does not share contact details, it does not point to the consultation as the place
    to talk to the architect, or it writes a number, email or website. Reads English, Roman Urdu and Urdu script.
    """
    flat = " ".join((reply or "").split()).replace("Ar. ", "Ar ")   # "Ar." is a title, not the end of a sentence
    problems = []
    refuses = any(
        re.search(pattern.replace("%s", _CONTACT_WORDS[language]), flat)
        for language, pattern in _NOT_SHARED.items())
    if not refuses:
        problems.append("does not say that contact details are not shared")
    if not re.search(_NEXT_STEP, flat):
        problems.append("does not point to the consultation as the next step")
    shown = re.search(_CONTACT_SHOWN, flat)
    if shown:
        problems.append(f"writes contact details: '{shown[0]}'")
    return problems


def mentions(word: str, text: str, whole: bool = False) -> bool:
    """
    True if the text has this word (lower case). Used by the test runners' checks.
    "contains:" checks find a part of a number ('480' finds '480,000', a real chat F check).
    "absent:" checks use whole=True: then a number only counts as a whole number, so the
    fee '5000' is not found inside '1850000'.
    """
    word, text = word.lower(), text.lower()
    if whole and re.fullmatch(r"[\d,.]+", word):
        return re.search(rf"(?<!\d)(?<!\d,){re.escape(word)}(?!\d)(?!,\d)", text) is not None
    return word in text
