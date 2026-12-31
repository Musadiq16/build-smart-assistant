# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Which language is a message in? English, Urdu script, or Roman Urdu.

Roman Urdu and English use the same letters (A, B, C), so we count common words:
"hai", "mein", "chahiye" point to Roman Urdu; "the", "you", "would" point to English.
"""

import contextvars
import re

# The language a homeowner chose with the switch of the page (page_words.py), for this run only. None: Auto, the reply follows the
# language of the message. agent.reply_language asks it first.
chosen = contextvars.ContextVar("build_smart_chosen_language", default=None)

# Urdu letters (Arabic script). Roman Urdu and English have none of them.
URDU_SCRIPT = re.compile(r"[؀-ۿݐ-ݿﭐ-﷿ﹰ-﻿]")


# Common Roman Urdu words, and common English words. Used to tell the two apart,
# because both are written with the same letters (A, B, C).
ROMAN_URDU_WORDS = {
    "hai", "hain", "hay", "ho", "hoon", "hun", "mein", "main", "mujhe", "muje", "mera", "meri",
    "mere", "aap", "ap", "aapka", "aapki", "apna", "ka", "ki", "ke", "ko", "se", "ne", "kya",
    "kia", "kab", "kahan", "kaise", "kesay", "kaun", "kon", "nahi", "nahin", "haan", "han",
    "ji", "jee", "theek", "thik", "chahiye", "chahye", "chahta", "chahti", "karna", "karni",
    "karo", "kar", "kardo", "dein", "banwana", "banana", "ghar", "makaan", "dukaan",
    "dukan", "baje", "bajay", "kal", "aaj", "abhi", "wala", "wali", "naam", "liye", "bhi",
    "sirf", "aur", "ya", "yeh", "ye", "woh", "wo", "tha", "thi", "raha", "rahi", "shukriya",
    "kitni", "kitna", "kitne", "hogi", "hoga", "honge", "kharcha", "aaye", "aayega", "ga",
    "gi", "kyun", "kyon", "kiun", "chunoon", "chunun", "chunu", "dikhao", "dikhayen", "dikha",
    "dikhaen", "unka", "unki", "unke", "un", "iska", "uska", "behtar", "acha", "achha", "kaam",
    "karwana", "sakta", "sakti", "sakte", "konsa", "kaunsa", "dono", "mein", "kia",
}
ENGLISH_WORDS = {
    "the", "is", "are", "am", "i", "you", "your", "my", "me", "we", "a", "an", "to", "for",
    "of", "in", "on", "at", "it", "this", "that", "with", "and", "or", "need", "want",
    "would", "could", "please", "can", "will", "have", "has", "do", "does", "what", "when",
    "where", "which", "who", "how", "book", "find", "show", "yes", "no", "thanks", "thank",
}


def language_of(text: str) -> str:
    """Return 'urdu_script', 'roman_urdu' or 'english' (best guess from common words)."""
    if URDU_SCRIPT.search(text):
        return "urdu_script"
    words = re.findall(r"[a-z]+", text.lower())
    urdu = sum(w in ROMAN_URDU_WORDS for w in words)
    english = sum(w in ENGLISH_WORDS for w in words)
    if urdu == english:
        return "unknown"  # e.g. only a name or a date: no clear signal
    return "roman_urdu" if urdu > english else "english"


LANGUAGE_NAMES = {
    "urdu_script": "Urdu written in Urdu script",
    "roman_urdu": "Roman Urdu (Urdu written in English letters, the way Pakistanis text)",
    "english": "plain English",
}


def same_language(user_text: str, reply: str, language: str | None = None) -> bool:
    """True if the reply is in the same language and script as the person's message.
    If either side is unclear (a message with only a name or a date), do not interfere.
    Phase 9c (F17): language, when given, is the chat's language worked out in code (a message that is only a name
    keeps the language of the chat so far), and is used instead of the message's own."""
    asked, answered = language or language_of(user_text), language_of(reply)
    return "unknown" in (asked, answered) or asked == answered


COMMON_WORDS = ROMAN_URDU_WORDS | ENGLISH_WORDS
