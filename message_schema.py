# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Build Smart AI Assistant, version 6, part 1: the schema check before the intent step.

The instructor asked for a schema before the intent step. In this agent the intent step is
Gemini: it reads the message and decides what the person wants (which tool to use). So before
Gemini sees anything, every message is put into one fixed shape, IncomingMessage below, and the
shape is checked in code:

  text         the message, cleaned of hidden characters, 1 to 1000 characters,
               with at least one letter or number, and no API key or secret in it
  language     english, roman_urdu or urdu_script (unknown is allowed for a message that is
               only a name, a date or a number: the chat around it decides)
  source       where it came from: the chat screen, the terminal or a test
  received_at  when it came, on the real clock

A message that does not fit never reaches Gemini and is never saved in the records. The
homeowner gets a plain answer in their own language, and the error path (error_path.py)
records why.

The second schema check is on Gemini's side, after the intent step: the tool Gemini picks
must exist and its inputs must match that tool's own schema (the declarations in agent.py)
before Python runs it. See agent.tool_call_problem().
"""
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

import language as languages
from language import COMMON_WORDS, language_of

MAX_CHARS = 1000


class IncomingMessage(BaseModel):
    """The fixed shape of every message before Gemini (the intent step) sees it."""
    text: str = Field(min_length=1, max_length=MAX_CHARS,
                      description="The message, cleaned of hidden characters")
    language: Literal["english", "roman_urdu", "urdu_script", "unknown"] = Field(
        description="unknown: only a name, a date or a number, so the chat around it decides")
    source: Literal["chat", "terminal", "test"] = Field(description="Where the message came from")
    received_at: datetime = Field(description="When the message came, on the real clock")


# The rules of the schema in plain words (the README, the guide and the screen show them).
RULES = [
    "Hidden characters (zero-width spaces, direction marks that hide text) are removed first.",
    "text: 1 to 1000 characters, with at least one letter or number.",
    "text: no API key, private key or KEY=value line in it.",
    "language: English, Urdu script or Roman Urdu. Other scripts, Pashto, and messages mostly in French, Spanish "
    "or German are not supported.",
    "language: unknown is allowed for a message that is only a name, a date or a number.",
]

# Hidden characters that change nothing a person can read. Zero-width joiners (U+200C, U+200D)
# stay: Urdu writing uses them. New lines and tabs stay too.
# 31 December 2026: also the Unicode tags and the spare variation selectors. A whole order can be written with them: people see nothing, a
# language model reads it ("ASCII smuggling"). And three joiners or direction marks in a row, which no writing needs.
HIDDEN = re.compile("[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f\u00ad\u034f\u061c\u115f\u1160\u180b-\u180e\u200b\u202a-\u202e"
                    "\u2060-\u206f\u3164\ufe00-\ufe0e\ufeff\uffa0\ufff9-\ufffb\U000e0000-\U000e0fff]|[\u200c-\u200f]{3,}")
# A Google API key (the Gemini key starts with AIza), other common API keys, a Slack token, a private key,
# or a KEY=value line. The person's message is not sent anywhere if it holds one.
# Phase 9b (F13): in any letter case, so "admin_password=..." and "api_key = ..." are caught too.
SECRET = re.compile(r"AIza[0-9A-Za-z_\-]{30,}|\bsk-[A-Za-z0-9_\-]{20,}|\b(?:xox[abeoprs]|xapp)-[0-9A-Za-z-]{10,}"
                    r"|-----BEGIN [A-Z ]*PRIVATE KEY-----"
                    r"|\b(?:[A-Z][A-Z0-9_]*_)?(?:API_KEY|SECRET|TOKEN|PASSWORD)\s*=\s*\S+", re.IGNORECASE)
# Scripts the agent cannot answer in: Greek, Cyrillic, Hebrew, the Indian scripts (Hindi and
# others), Thai, Japanese, Chinese and Korean.
OTHER_SCRIPT = re.compile("[Ͱ-ϿЀ-ӿ֐-׿ऀ-෿฀-๿"
                          "぀-ヿ㐀-鿿가-힯]")
# Letters Pashto uses and Urdu does not (Urdu writes ٹ ڈ ڑ گ ی, Pashto ټ ډ ړ ګ ې and others).
PASHTO_ONLY = re.compile("[ټځڅډړږښګڼۍې]")
# Phase 5, part 3: French, Spanish and German use the same letters as English and Roman Urdu, so a French message
# passed as "Roman Urdu" ('un' is a Roman Urdu word) and Gemini was told to answer in Roman Urdu. These are common
# words of those languages that are never common in English or Roman Urdu: words like se, de, me, la, le, un, par,
# pas, das, es, der, den, mein, para, por, ja and die are left out on purpose, and so is 'pour' ("pour the roof slab").
OTHER_LANGUAGE_WORDS = {
    # French
    "bonjour", "bonsoir", "salut", "merci", "beaucoup", "je", "voudrais", "veux", "besoin", "nous", "vous", "suis",
    "sommes", "êtes", "avec", "dans", "une", "maison", "architecte", "construire", "combien", "coûte",
    "quand", "où", "oui", "très", "à", "ça", "plaît", "demain", "aujourd", "rendez",
    # Spanish
    "hola", "buenos", "buenas", "días", "dias", "tardes", "gracias", "necesito", "quiero", "quisiera", "arquitecto",
    "arquitecta", "una", "construir", "cuánto", "cuanto", "cuesta", "dónde", "donde", "cuándo", "cuando", "usted",
    "puede", "puedo", "tengo", "muy", "señor", "también", "mañana",
    # German
    "guten", "morgen", "abend", "danke", "bitte", "ich", "brauche", "möchte", "mochte", "einen", "eine", "einem",
    "meine", "für", "haus", "bauen", "architekt", "architekten", "wie", "viel", "kostet", "und", "nicht", "ist",
    "wir", "haben", "können", "kann", "nein", "heute",
}
LETTER_WORDS = re.compile(r"[^\W\d_]+")

REPLIES = {
    "empty": {
        "english": "Please type your question in words.",
        "roman_urdu": "Apna sawal alfaaz mein likhein.",
        "urdu_script": "براہ کرم اپنا سوال الفاظ میں لکھیں۔",
    },
    "too_long": {
        "english": f"Your message is too long (more than {MAX_CHARS} characters). Please send a "
                   "shorter message, one request at a time.",
        "roman_urdu": f"Aap ka message bohat lamba hai ({MAX_CHARS} haroof se zyada). Chhota "
                      "message bhejein, ek waqt mein ek kaam.",
        "urdu_script": f"آپ کا پیغام بہت لمبا ہے ({MAX_CHARS} حروف سے زیادہ)۔ مختصر پیغام بھیجیں، "
                       "ایک وقت میں ایک کام۔",
    },
    "secret": {
        "english": "Your message seems to hold an API key or a password, so it was not sent to "
                   "Gemini and not saved. Please never share keys in the chat.",
        "roman_urdu": "Aap ke message mein API key ya password lagta hai, is liye usay Gemini ko "
                      "nahi bheja gaya aur save bhi nahi kiya gaya. Chat mein key kabhi share na karein.",
        "urdu_script": "آپ کے پیغام میں API key یا پاس ورڈ لگتا ہے، اس لیے اسے جیمنائی کو نہیں بھیجا "
                       "گیا اور محفوظ بھی نہیں کیا گیا۔ چیٹ میں key کبھی شیئر نہ کریں۔",
    },
}
# Phase 5, part 3: a message with no words (empty, spaces, only emoji or symbols) has no language to read, so it
# was always answered in English, even in an Urdu chat. The same three lines as above, all of them.
NO_WORDS_REPLY = "\n".join(REPLIES["empty"][language] for language in ("english", "roman_urdu", "urdu_script"))
# A language the agent does not speak: the answer is in all three of its languages.
LANGUAGE_REPLY = ("I can answer only in English, Urdu or Roman Urdu. Please write your message in "
                  "one of these.\nMain sirf English, Urdu ya Roman Urdu mein jawab de sakta hoon.\n"
                  "میں صرف انگریزی، اردو یا رومن اردو میں جواب دے سکتا ہوں۔")

REASONS = {
    "empty": "no letters or numbers",
    "too_long": f"more than {MAX_CHARS} characters",
    "secret": "it holds an API key or a secret",
    "language": "not in English, Urdu or Roman Urdu",
}


@dataclass
class Checked:
    """The result of the schema check for one message."""
    ok: bool
    message: IncomingMessage | None = None
    problem: str = ""            # empty, too_long, secret or language
    reply: str = ""              # what the homeowner is told when the check fails
    characters: int = 0
    language: str = ""
    notes: list[str] = field(default_factory=list)   # what the cleaning changed
    text: str = ""               # the cleaned text, kept only when it holds no secret

    @property
    def error_type(self) -> str:
        """The error path's name for a failed check (error_path.ERROR_TYPES)."""
        return "unsafe_input" if self.problem == "secret" else "bad_input"

    @property
    def reason(self) -> str:
        return REASONS.get(self.problem, "")

    def log_text(self) -> str:
        """A short piece of the message for the error log. Nothing at all if it held a secret."""
        return "" if self.problem == "secret" else self.text[:80]

    def summary(self) -> dict:
        """What the screen shows in "What I did"."""
        return {"ok": self.ok, "language": self.language, "characters": self.characters,
                "problem": self.problem, "reason": self.reason, "notes": list(self.notes)}


def clean(text: str) -> tuple[str, list[str]]:
    """The text without hidden characters, in one Unicode form, without spaces at the ends."""
    notes = []
    text = text or ""
    hidden = HIDDEN.findall(text)
    if hidden:
        text = HIDDEN.sub("", text)
        notes.append(f"removed {len(hidden)} hidden character{'' if len(hidden) == 1 else 's'}")
    return unicodedata.normalize("NFC", text).strip(), notes


def mask(text: str) -> str:
    """Any key or secret in a text, replaced (for logs and lessons)."""
    return SECRET.sub("[secret removed]", text or "")


def unsupported_script(text: str) -> bool:
    """True if the message is mostly in a script the agent does not speak, or in Pashto."""
    letters = sum(ch.isalpha() for ch in text)
    other = len(OTHER_SCRIPT.findall(text))
    return bool(letters and other / letters >= 0.3) or len(PASHTO_ONLY.findall(text)) >= 2


def other_language(text: str) -> bool:
    """
    Phase 5, part 3: True if the message is mostly in French, Spanish or German: it has words from
    OTHER_LANGUAGE_WORDS, and more of them than English and Roman Urdu words. "Bonjour, I need an architect" passes.
    """
    words = LETTER_WORDS.findall(text.lower())
    other = sum(w in OTHER_LANGUAGE_WORDS for w in words)
    ours = sum(w in COMMON_WORDS for w in words)
    return other > 0 and other > ours


def check(raw: str, source: str = "chat") -> Checked:
    """Put one message into the fixed shape, and check it, before Gemini sees it."""
    text, notes = clean(raw)
    language = language_of(text) if text else "unknown"
    answer_in = languages.chosen.get() or (language if language in ("english", "roman_urdu", "urdu_script") else "english")
    base = {"characters": len(text), "language": language, "notes": notes}
    if SECRET.search(text):  # first: a message with a key is never kept, not even in the log
        return Checked(False, problem="secret", reply=REPLIES["secret"][answer_in], **base)
    base["text"] = text
    if not re.search(r"[^\W_]", text):   # part 3: no words, so no language: all three lines
        return Checked(False, problem="empty", reply=NO_WORDS_REPLY, **base)
    if len(text) > MAX_CHARS:
        return Checked(False, problem="too_long", reply=REPLIES["too_long"][answer_in], **base)
    if unsupported_script(text) or other_language(text):
        return Checked(False, problem="language", reply=LANGUAGE_REPLY, **base)
    message = IncomingMessage(text=text, language=language,
                              source=source if source in ("chat", "terminal", "test") else "chat",
                              received_at=datetime.now())
    return Checked(True, message=message, **base)
