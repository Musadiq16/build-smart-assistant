# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Dates and times as people say them, for the screens only (the UI task of 22 December 2026). The saved data does not change:
it keeps "2026-11-09 17:00".

  moment(text, language)             when something happened: "Today, 1:03 PM", "Yesterday, 5:00 PM", "9 Nov, 5:00 PM"
  appointment(day, time, language)   when a meeting or a visit is: "Wed, 2 Dec at 10:00 AM" (the form of the Yes card, phase 6)
  in_text(text, language)            a sentence of the app with its saved dates written in the second form

Today is the app's date (tools.today), so the demo date counts too. A text the code cannot read is shown as it is. The three
languages are the ones of the chat: english, roman_urdu, urdu_script. Admin tables use sortable() instead.
"""
import re
from datetime import date, timedelta

import tools

WEEKDAYS = {
    "english": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
    "roman_urdu": ["Peer", "Mangal", "Budh", "Jumeraat", "Juma", "Hafta", "Itwaar"],
    "urdu_script": ["پیر", "منگل", "بدھ", "جمعرات", "جمعہ", "ہفتہ", "اتوار"],
}
SHORT_MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
URDU_MONTHS = ["جنوری", "فروری", "مارچ", "اپریل", "مئی", "جون", "جولائی", "اگست", "ستمبر", "اکتوبر", "نومبر",
               "دسمبر"]
TODAY = {"english": "Today", "roman_urdu": "Aaj", "urdu_script": "آج"}
# In Urdu "kal" alone can also mean tomorrow, so the past day has its full name.
YESTERDAY = {"english": "Yesterday", "roman_urdu": "Guzishta kal", "urdu_script": "گزشتہ کل"}
SAVED = re.compile(r"(\d{4}-\d{2}-\d{2})(?:[ T](\d{2}):(\d{2})(?::\d{2}(?:\.\d+)?)?)?")
IN_TEXT = re.compile(r"(\d{4}-\d{2}-\d{2})(?:(?: at |, | )(\d{1,2}:\d{2}(?: ?[AaPp][Mm])?))?")
# The agent often names the day before the date. "Wednesday, 2026-12-30" was shown as "Wednesday, Wed, 30 Dec" (28 December 2026)
DAY_WORDS = [r"Mon(?:day)?|Peer|Pir|Somwar|پیر|سوموار", r"Tue(?:s|sday)?|Mangal|منگل", r"Wed(?:nesday)?|Budh|بدھ",
             r"Thu(?:r|rs|rsday)?|Jumera+t|جمعرات", r"Fri(?:day)?|Jumm?a|جمعہ|جمعے", r"Sat(?:urday)?|Hafta|Haftay|ہفتہ|ہفتے",
             r"Sun(?:day)?|It[wv]a+r|اتوار"]
_ANY_DAY = "(?:" + "|".join(f"({words})" for words in DAY_WORDS) + ")"
DAY_BEFORE = re.compile(r"\b" + _ANY_DAY + r"(\s*[,،]\s*|\s*\(\s*|\s+)$", re.IGNORECASE)
DAY_AFTER = re.compile(r"\s*\(" + _ANY_DAY + r"\)", re.IGNORECASE)


def _language(language) -> str:
    return language if language in TODAY else "english"


def _comma(language: str) -> str:
    return "،" if language == "urdu_script" else ","


def _day_and_month(day: date, language: str) -> str:
    """'9 Nov', '9 نومبر'; with the year only when it is not this year."""
    month = (URDU_MONTHS if language == "urdu_script" else SHORT_MONTHS)[day.month - 1]
    return f"{day.day} {month}" + (f" {day.year}" if day.year != tools.today().year else "")


def _clock(text: str) -> str:
    """'10:00 AM' from '10:00 AM' or '10:00'; '' for a time that cannot be read."""
    made = tools.normalize_time(str(text))
    return made.lstrip("0") if re.fullmatch(r"\d{2}:\d{2} [AP]M", made) else ""


def moment(text, language: str = "english") -> str:
    """
    'Today, 1:03 PM', 'Yesterday, 5:00 PM' or '9 Nov, 5:00 PM' from a saved time ('2026-11-09 17:00'). 00:00 is what the app
    writes with a demo date (tools.now_text): nobody knows the hour then, so only the day is shown.
    """
    text, language = str(text or "").strip(), _language(language)
    found = SAVED.fullmatch(text)
    try:
        day = date.fromisoformat(found[1]) if found else None
    except ValueError:
        day = None
    if day is None:
        return text
    if day == tools.today():
        said = TODAY[language]
    elif day == tools.today() - timedelta(days=1):
        said = YESTERDAY[language]
    else:
        said = _day_and_month(day, language)
    clock = _clock(f"{found[2]}:{found[3]}") if found[2] and (found[2], found[3]) != ("00", "00") else ""
    return f"{said}{_comma(language)} {clock}" if clock else said


HOUR_WORDS = {"english": ("hour", "hours"), "roman_urdu": ("ghanta", "ghante"), "urdu_script": ("گھنٹہ", "گھنٹے")}


def hours(value, language: str = "english", unread=str) -> str:
    """'1 hour', '2 hours', '1.5 hours' (Roman Urdu '1 ghanta', Urdu '1 گھنٹہ') from a saved or typed duration."""
    try:
        number = float(str(value).replace(",", ""))
        text = f"{number:g}"   # 2.0 from Gemini is "2"
    except ValueError:
        number, text = 0, unread(value or "")
    one, many = HOUR_WORDS[_language(language)]
    return f"{text} {one if number == 1 else many}"


def appointment(day_text, time_text="", language: str = "english", unread=str) -> str:
    """
    'Wed, 2 Dec at 10:00 AM', 'Budh, 2 Dec, 10:00 AM' or 'بدھ، 2 دسمبر، 10:00 AM'. A date or time the code cannot read is
    shown as typed, through `unread` (the screens give markup.screen_text, so typed text stays text).
    """
    language, day_text, time_text = _language(language), day_text or "", time_text or ""
    try:
        day = date.fromisoformat(tools.normalize_date(str(day_text)))
    except ValueError:
        day = None
    made = (unread(day_text) if day is None
            else f"{WEEKDAYS[language][day.weekday()]}{_comma(language)} {_day_and_month(day, language)}")
    if not time_text:
        return made
    clock = _clock(time_text) or unread(time_text)
    return f"{made} at {clock}" if language == "english" else f"{made}{_comma(language)} {clock}"


def whole(text: str) -> str:
    """The same words with spaces that do not break, so a time is never cut at the end of a line."""
    return str(text).replace(" ", "\u00a0")


def in_text(text, language: str = "english") -> str:
    """The same sentence with each date the app saved ('2026-12-02 at 10:00 AM') in the words of appointment(), each one kept
    on one line. The name of that day is said once: 'Wednesday, 2026-12-02' is 'Wed, 2 Dec', 'Wednesday (2026-12-02)' is
    'Wednesday (2 Dec)'."""
    text = str(text if text is not None else "")
    made, end = [], 0
    for found in IN_TEXT.finditer(text):
        before, words = text[end:found.start()], appointment(found[1], found[2] or "", language)
        day, after = DAY_BEFORE.search(before), DAY_AFTER.match(text, found.end())
        if day and _same_day(day, found[1]):
            if "(" in day[8]:
                words = words.split(" ", 1)[1]   # without its own name of the day
            else:
                before = before[:day.start()]
        made += [before, whole(words)]
        end = after.end() if after and _same_day(after, found[1]) else found.end()
    return "".join(made) + text[end:]


def _same_day(named, saved: str) -> bool:
    """The day that was named is the day of the saved date. Another day stays as it is, so a mistake can be seen."""
    try:
        return bool(named[date.fromisoformat(saved).weekday() + 1])
    except ValueError:
        return False


def sortable(text) -> str:
    """For the admin tables: '2026-11-09 17:00', without the seconds."""
    return str(text or "")[:16].replace("T", " ")
