# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Phase 9c: the fixes the code makes to Gemini's draft, before the truth and language checks (agent.check_reply).

Each rule is one small function. It can drop a wrong sentence, put a line built from the tool results and the
signed-in person's own records in its place, or add a missing line, in English, Roman Urdu or Urdu script. No extra
Gemini call. Every fix writes one row to logs/guard_log.csv: the guard "reply fix" and the rule's name, never message
text, a name or a number.
"""

import re
from datetime import date

import accounts
import guard_rails
import guards
import orders   # the instructions for Gemini in this turn's tool results
import tools

LANGUAGES = ("english", "roman_urdu", "urdu_script")

MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December"]
URDU_MONTHS = ["جنوری", "فروری", "مارچ", "اپریل", "مئی", "جون", "جولائی", "اگست", "ستمبر", "اکتوبر", "نومبر", "دسمبر"]


def spoken_day(text: str, language: str) -> str:
    """'2026-12-18' as '18 December' (the year only when it is not this year); a date it cannot read stays as it is."""
    try:
        day = date.fromisoformat(text)
    except (TypeError, ValueError):
        return text
    month = (URDU_MONTHS if language == "urdu_script" else MONTHS)[day.month - 1]
    return f"{day.day} {month}" + (f" {day.year}" if day.year != tools.today().year else "")


def spoken_time(text: str) -> str:
    """'02:00 PM' as '2 PM', '10:30 AM' as '10:30 AM'; anything else stays as it is."""
    found = re.fullmatch(r"0?(\d{1,2}):(\d{2}) ?([AP]M)", text.strip(), re.IGNORECASE)
    if not found:
        return text
    hour, minutes, half = found.groups()
    return f"{hour}{'' if minutes == '00' else ':' + minutes} {half.upper()}"


def clock(text: str) -> str:
    """'03:00 PM' as '3:00 PM' (the time of a request, with its minutes)."""
    return re.sub(r"^0", "", str(text or "").strip())


# ---------- sentences ----------

# A sentence ends at . ! ? or the Urdu full stop or question mark followed by a space or the end; not after a title or
# a short form ("Ar. Fahad", "4 p.m. today", "e.g. this").
ABBREVIATIONS = ("ar", "dr", "engr", "prof", "mr", "mrs", "ms", "st", "no", "e.g", "i.e", "p.m", "a.m", "approx", "sq", "ft", "vs")
SENTENCE_END_RE = re.compile(r"(?<=[.!?۔؟])\s+")


def sentences_of(line: str) -> list[str]:
    """The sentences of one line, without the spaces between them."""
    out = []
    for piece in SENTENCE_END_RE.split(line.strip()):
        before = out[-1].rstrip(".").split() if out else []
        if out and out[-1].endswith(".") and before and before[-1].lower().strip("(") in ABBREVIATIONS:
            out[-1] = f"{out[-1]} {piece}"
        elif piece:
            out.append(piece)
    return out


def all_sentences(text: str) -> list[str]:
    return [s for line in (text or "").split("\n") for s in sentences_of(line)]


def edit_sentences(text: str, change) -> str:
    """
    change(sentence) gives the sentence to keep (the same or a new one) or None to drop it. Lines and paragraphs
    stay as they are; a line with nothing left goes, and no double blank line is left behind.
    """
    lines = []
    for line in (text or "").split("\n"):
        if not line.strip():
            lines.append("")
            continue
        kept = [new for new in (change(s) for s in sentences_of(line)) if new]
        if kept:
            lines.append(" ".join(kept))
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def add_paragraph(text: str, line: str) -> str:
    return f"{text.rstrip()}\n\n{line}" if text.strip() else line


def is_question(sentence: str) -> bool:
    return sentence.rstrip().endswith(("?", "؟"))


# ---------- 0. an instruction for Gemini never stays in the reply (25 December 2026) ----------

# A tool result can hold a line like "Say so in one short line and offer to ...", and a reply sometimes repeated it. The
# reply is compared with the instructions of this turn's own tool results (orders.py). Only a part that begins like the
# command itself goes: "Say that Areeba Ahmad sees this in their list" goes, "Areeba Ahmad sees this in their list" stays.

# How a command begins in the app's own instructions. It only finds where a second command starts inside a marked text ("Say
# so in one line AND OFFER to ..."); no reply is judged by this list.
COMMAND_WORDS = ("say", "tell", "offer", "ask", "give", "show", "call", "use", "answer", "add", "describe", "ignore", "write",
                 "record", "look", "reply", "let", "only", "never", "do", "don't")   # "do" only as "do not"
TO_THE_PERSON = ("you", "your", "i", "we", "my", "our", "me")
AS_IN_ORDERS = {"your": "their", "you": "they"}   # "your own records" in a reply is "their own records" in the instruction
HALF_SENTENCE = ("if", "when", "before", "once", "agar", "اگر")   # it says nothing without its other half
PART_WORD_RE = re.compile(r"[^\W_]+(?:['’][^\W_]+)*")
PART_END_RE = re.compile(r"[,;:،؛](?=\s)|[()\[\]–—]|\s-\s")   # not the comma of 480,000 or the colon of 10:00
LIST_MARK_RE = re.compile(r"\s*(?:(?:[-*>•]|\d+[.)]|#+)\s+)*")


def _parts(sentence: str) -> list[list]:
    """
    A sentence cut at commas, colons, brackets and dashes, and at an "and", "or" or "then" before a command or before "you"
    or "I": [start, end, words] of each part.
    """
    parts, found = [], list(PART_WORD_RE.finditer(sentence))
    words = [m[0].lower().replace("’", "'") for m in found]
    for i, word in enumerate(words):
        joined = i > 0 and words[i - 1] in ("and", "or", "then") and word in COMMAND_WORDS + TO_THE_PERSON
        if joined:   # the joining word belongs to neither part
            parts[-1][2].pop()
            parts[-1][1] = found[i - 2].end() if parts[-1][2] else parts[-1][0]
        if joined or not parts or PART_END_RE.search(sentence, found[i - 1].end(), found[i].start()):
            parts = [part for part in parts if part[2]] + [[found[i].start(), 0, []]]
        parts[-1][1] = found[i].end()
        parts[-1][2] += ["do", "not"] if word == "don't" else [word]
    return parts


def _instructions() -> list[tuple[set, list, list]]:
    """The marked sentences of this turn: (all their words, the words of each part, how each command in it begins)."""
    out = []
    for text, skip in orders.of_this_turn():
        for sentence in all_sentences(text)[skip:]:
            parts = [words for _, _, words in _parts(sentence)]
            begins = [words[:3 if words[0] == "do" else 2] for words in parts
                      if words[0] in COMMAND_WORDS and len(words) > 1 and (words[0] != "do" or words[1] == "not")]
            out.append(({word for words in parts for word in words}, parts, begins))
    return out


def _copied_parts(parts: list, instructions: list) -> set[int]:
    """
    The places of the parts that repeat an instruction. A part begins like the command, at least 8 of 10 of its words come
    from that instruction, and it has 5 words or is a whole part of it ("say so" alone is ordinary English). What follows
    in the same instruction goes with it ("..., requests, consultations or site visits"), but never a part that speaks to
    the person ("..., you can ask for it in a new message").
    """
    gone = set()
    for known, own_parts, begins in instructions:
        def copied(words):
            return sum(word in known for word in words) >= 0.8 * len(words)

        for i, (_, _, said) in enumerate(parts):
            words = [word if word in known else AS_IN_ORDERS.get(word, word) for word in said]
            if (not any(words[:len(begin)] == begin for begin in begins) or not copied(words)
                    or (len(words) < 5 and words not in own_parts)):
                continue
            gone.add(i)
            for j in range(i + 1, len(parts)):
                if not copied(parts[j][2]) or any(w in TO_THE_PERSON and w not in known for w in parts[j][2]):
                    break
                gone.add(j)
            if i and own_parts[0][0] in HALF_SENTENCE and parts[i - 1][2][0] == own_parts[0][0]:
                gone.add(i - 1)   # "If they may have meant an architect, ask for ..."
    return gone


def _without_instruction(sentence: str, instructions: list) -> str | None:
    """The sentence without the parts that repeat an instruction; None when nothing for the person is left of it."""
    parts = _parts(sentence)
    gone = _copied_parts(parts, instructions)
    if not gone:
        return sentence
    texts, first = [], None
    for i in range(len(parts) + 1):   # the parts that stay, neighbours together, with the signs between them
        if i < len(parts) and i not in gone:
            first = i if first is None else first
        elif first is not None:
            text = sentence[parts[first][0]:len(sentence) if i == len(parts) else parts[i - 1][1]]
            words, half = PART_WORD_RE.findall(text), parts[first][2][0] in HALF_SENTENCE and i < len(parts)
            short = len(words) < 3 and not re.search(r"\d", text) and not any(w[0].isupper() for w in words[0 if first else 1:])
            if not half and not short:   # "Next step", "Sorry" or an "If ..." without its other half says nothing alone
                texts.append(text)
            first = None
    if not texts:
        return None
    rest = ", ".join(texts)
    rest = LIST_MARK_RE.match(sentence)[0] + rest[0].upper() + rest[1:]
    if not re.search(r"[.!?۔؟]\W*$", rest):
        rest += "۔" if re.search(r"[\u0600-\u06FF]\W*$", rest) else "."
    return rest.replace("**", "") if rest.count("**") % 2 else rest


def instruction_repeated(reply: str) -> tuple[str, int]:
    """The reply without the instructions for Gemini that it repeats from this turn's tool results. The facts stay."""
    instructions, count = _instructions(), [0]
    if not instructions:
        return reply, 0

    def change(sentence):
        rest = _without_instruction(sentence, instructions)
        count[0] += rest != sentence
        return rest

    new = edit_sentences(reply, change)
    if not count[0]:
        return reply, 0
    kept = [line for line in new.split("\n") if not line.strip() or not LIST_MARK_RE.fullmatch(line + " ")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(kept)).strip(), count[0]   # and no "1." is left without its text


# ---------- 0b. a tool has no name for the person (30 December 2026, the online copy) ----------

# "I can send them to your architect using the site_visit tool", "main site_visit tool ke zariye ... bhej sakta hoon": the words about the tool
# go, the sentence stays. A name with an underscore that is left becomes plain words.
PLAIN_NAMES = {"rules_and_fees": "rulebook", "find_architects": "architect search"}
TOOL_NAMES = sorted({*tools.STEPS, *tools.ACTIONS, *(a for actions in tools.ACTIONS.values() for a in actions if "_" in a)}, key=len, reverse=True)
_NAME = r"[`'\"*]*(?:" + "|".join(TOOL_NAMES) + r")[`'\"*]*\s+(?:tools?|functions?|actions?|ٹول|فنکشن)(?!\w)[`*]*"
TOOL_TALK = [
    (re.compile(r"[,،]?\s*\b(?:by\s+)?(?:using|via|through|with(?:\s+the\s+help\s+of)?)\s+(?:(?:the|my|our)\s+)?" + _NAME, re.IGNORECASE), ""),
    (re.compile(r"\buse\s+(?:(?:the|my|our)\s+)?" + _NAME + r"\s+to\s+", re.IGNORECASE), ""),
    (re.compile(r"\s*" + _NAME + r"\s+(?:ke\s+zar[iy]\w+(?:\s+se)?|ki\s+madad\s+se|se|(?:ko\s+)?(?:use|istem\w+)\s+kar\s*ke"
                r"|کے\s+ذریع\w*(?:\s+سے)?|کی\s+مدد\s+سے|سے|(?:کو\s+)?استعمال\s+کر\s*کے)(?!\w)", re.IGNORECASE), ""),
]
SNAKE_RE = re.compile(r"[`'\"*]*\b(" + "|".join(name for name in TOOL_NAMES if "_" in name) + r")\b[`'\"*]*")


def tool_names(reply: str) -> tuple[str, int]:
    """The reply without the names of tools and steps: they are words of the code."""
    count = [0]

    def change(sentence):
        rest = sentence
        for pattern, word in TOOL_TALK:
            rest = pattern.sub(word, rest)
        rest = SNAKE_RE.sub(lambda m: PLAIN_NAMES.get(m[1]) or m[1].replace("_", " "), rest)
        if rest == sentence:
            return sentence
        count[0] += 1
        rest = rest.replace("**", "") if rest.count("**") % 2 else rest   # bold that lost its other end
        rest = re.sub(r"\s+(?=[.,;:!?،۔؟])", "", re.sub(r" {2,}", " ", rest)).strip().lstrip(",، ")
        return rest[:1].upper() + rest[1:] if sentence.strip()[:1].isupper() else rest

    new = edit_sentences(reply, change)
    return (new, count[0]) if count[0] else (reply, 0)


# ---------- who and what this turn is about ----------

def _events(turn_events, *names) -> list[dict]:
    return [e for e in turn_events if e.get("name") in names]


def wrote(turn_events, *names) -> bool:
    return any(e["result"].get("ok") and not e["result"].get("already_done") for e in _events(turn_events, *names))


def _mine(file_name: str) -> list[dict]:
    """The signed-in homeowner's own rows of a file (by account id), [] without one."""
    me = accounts.current()
    if me is None or me.role != "homeowner":
        return []
    try:
        return tools.rows_of(file_name, me)
    except (FileNotFoundError, KeyError):
        return []


def _names_architect(sentence: str, architect: str) -> bool:
    words = set(re.findall(r"[a-z]+", sentence.lower()))
    name = set(tools.name_words(architect))
    return bool(name) and name <= words


SHORT_MONTHS = [m[:3].lower() for m in MONTHS]
DAY_RE = re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(" + "|".join([*MONTHS, *SHORT_MONTHS, "sept"]) + r")\b"
                    r"|\b(\d{1,2})\s+(" + "|".join(URDU_MONTHS) + r")", re.IGNORECASE)


def days_in(sentence: str) -> set[str]:
    """The days a sentence names, as 'MM-DD' (English, short or Urdu month names, or an ISO date)."""
    found = {f"{m}-{d}" for m, d in guards.ISO_RE.findall(sentence)}
    for d1, m1, d2, m2 in DAY_RE.findall(sentence):
        month = SHORT_MONTHS.index(m1[:3].lower()) + 1 if m1 else URDU_MONTHS.index(m2) + 1
        found.add(f"{month:02d}-{int(d1 or d2):02d}")
    return found


# ---------- 1. a pending request is never "booked" (P29) ----------

SENT_LINE = {
    "consultation": {
        "english": "Your consultation request {id} with {architect} for {day} at {time} was sent. It is waiting for "
                   "{architect} to accept or reject it.",
        "roman_urdu": "Aap ki consultation request {id}, {architect} ke saath {day} ko {time} par, bhej di gayi hai. "
                      "Ab {architect} ke accept ya reject karne ka intezar hai.",
        "urdu_script": "آپ کی مشاورت کی درخواست {id}، {architect} کے ساتھ {day} کو {time} کے لیے، بھیج دی گئی ہے۔ اب "
                       "{architect} کے قبول یا مسترد کرنے کا انتظار ہے۔"},
    "hire": {
        "english": "Your hire request {id} to {architect} was sent. It is waiting for {architect} to accept or "
                   "reject it.",
        "roman_urdu": "Aap ki hire request {id}, {architect} ko bhej di gayi hai. Ab {architect} ke accept ya reject "
                      "karne ka intezar hai.",
        "urdu_script": "آپ کی ہائر کی درخواست {id}، {architect} کو بھیج دی گئی ہے۔ اب {architect} کے قبول یا مسترد "
                       "کرنے کا انتظار ہے۔"},
    "visit": {
        "english": "Your site visit request {id} with {architect} for {day} at {time} was sent. It is waiting for "
                   "{architect}'s answer.",
        "roman_urdu": "Aap ki site visit request {id}, {architect} ke saath {day} ko {time} par, bhej di gayi hai. "
                      "Ab {architect} ke jawab ka intezar hai.",
        "urdu_script": "آپ کی سائٹ وزٹ کی درخواست {id}، {architect} کے ساتھ {day} کو {time} کے لیے، بھیج دی گئی ہے۔ اب "
                       "{architect} کے جواب کا انتظار ہے۔"},
}
# A refused second booking: the open request, without saying it was sent now.
OPEN_LINE = {
    "english": "Your consultation request {id} with {architect} for {day} at {time} is waiting for {architect} to "
               "accept or reject it.",
    "roman_urdu": "Aap ki consultation request {id}, {architect} ke saath {day} ko {time} par, abhi {architect} ke "
                  "accept ya reject karne ka intezar kar rahi hai.",
    "urdu_script": "آپ کی مشاورت کی درخواست {id}، {architect} کے ساتھ {day} کو {time} کے لیے، ابھی {architect} کے "
                   "قبول یا مسترد کرنے کے انتظار میں ہے۔"}
# A request still "pending" after its time: nobody answered it.
NO_ANSWER_LINE = {
    "consultation": {
        "english": "Your consultation request {id} with {architect} for {day} at {time} was sent, but the time passed "
                   "with no answer.",
        "roman_urdu": "Aap ki consultation request {id}, {architect} ke saath {day} ko {time} par, bheji gayi thi, "
                      "lekin woh waqt bina jawab ke guzar gaya.",
        "urdu_script": "آپ کی مشاورت کی درخواست {id}، {architect} کے ساتھ {day} کو {time} کے لیے، بھیجی گئی تھی، لیکن "
                       "جواب کے بغیر وقت گزر گیا۔"},
    "visit": {
        "english": "Your site visit request {id} with {architect} for {day} at {time} was sent, but the date passed "
                   "with no answer.",
        "roman_urdu": "Aap ki site visit request {id}, {architect} ke saath {day} ko {time} par, bheji gayi thi, "
                      "lekin woh date bina jawab ke guzar gayi.",
        "urdu_script": "آپ کی سائٹ وزٹ کی درخواست {id}، {architect} کے ساتھ {day} کو {time} کے لیے، بھیجی گئی تھی، "
                       "لیکن جواب کے بغیر تاریخ گزر گئی۔"},
}
SUGGESTED_LINE = {   # 27 December 2026 (visit_time.py): a time the architect suggested is not fixed before the person accepts it
    "english": "{architect} suggests {day} at {time} for your site visit {id}. It is fixed when you accept it.",
    "roman_urdu": "{architect} ne aap ki site visit {id} ke liye {day} ko {time} ka waqt diya hai. Aap qabool karein to tay ho jaye ga.",
    "urdu_script": "{architect} نے آپ کی سائٹ وزٹ {id} کے لیے {day} کو {time} کا وقت دیا ہے۔ آپ قبول کریں تو طے ہو جائے گا۔"}
KINDS = {"consultation": ("consultations.csv", "consultation_id", "consultation_book"),
         "hire": ("hire_requests.csv", "request_id", "hiring_send_request"),
         "visit": ("site_visits.csv", "visit_id", "site_visit_request")}
HIRE_WORDS_RE = re.compile(r"\bhir(?:e|ing|ed)\b|ہائر", re.IGNORECASE)
VISIT_WORDS_RE = re.compile(r"\bvisit\b|وزٹ|دورہ", re.IGNORECASE)
ACCEPTED_SAID_RE = re.compile(r"\b(?:accepted|approved)\b|\b(?:accept|approve)\s+ho\s+(?:gay[ai]|gai|chuk[ai])\b"
                              r"|(?:قبول|منظور)\s*(?:کر\s*)?(?:ہو\s*)?(?:گئ|گیا|چک|لیا|دیا)", re.IGNORECASE)
# A sentence that only repeats that the request is waiting, beside the line that says it.
ECHO_RE = re.compile(r"\bpending\b|زیر\s*التوا|\baccept\s+(?:or|ya)\s+reject\b|قبول\s+یا\s+مسترد"
                     r"|\bapprove\s+(?:or|ya)\s+reject\b|منظور\s+یا\s+مسترد", re.IGNORECASE)


def _upcoming(row: dict) -> bool:
    try:
        return date.fromisoformat(row.get("date", "")) >= tools.today()
    except ValueError:
        return False


def _record_of(sentence: str, turn_events) -> tuple[str, dict, str]:
    """
    (kind, the person's own record the sentence is about, "") when it is waiting for an answer: the form is "sent",
    "open" (a refused second booking), "no answer" or "suggested" (the architect's own time). ("", {}, "") when the sentence is about something accepted,
    or about nothing of theirs.
    """
    kind = "hire" if HIRE_WORDS_RE.search(sentence) else "visit" if VISIT_WORDS_RE.search(sentence) else "consultation"
    file_name, id_key, step = KINDS[kind]
    records = _mine(file_name)
    if not records:
        return "", {}, ""
    events = _events(turn_events, step)
    new_ids = [e["result"].get(id_key) for e in events if e["result"].get("ok")]
    refused_ids = [(e["result"].get("existing") or {}).get(id_key) for e in events]
    # Antigravity F4 (part 1): a sentence about an architect the person has no request of this kind with is about nothing of
    # theirs; it never falls back to their other requests.
    if any(_names_architect(sentence, a) for a in guards.architect_names()) and not any(
            _names_architect(sentence, r.get("architect", "")) for r in records):
        return "", {}, ""
    pool = [r for r in records if _names_architect(sentence, r.get("architect", ""))] or records
    days = days_in(sentence)
    on_day = [r for r in pool if r.get("date", "")[5:] in days]
    narrowed = len(pool) < len(records) or bool(on_day)
    pool = on_day or pool
    mine_now = [r for r in pool if r.get(id_key) in new_ids + refused_ids]
    if ACCEPTED_SAID_RE.search(sentence) and any(r.get("status") in ("accepted", "held", "approved") for r in pool):
        return "", {}, ""   # "booked and was accepted" is about the accepted one
    if mine_now:
        record = mine_now[-1]
    else:
        # Antigravity F4 (part 3): no day named, and the architect has a past accepted or held row beside a waiting one:
        # it is not known which of the two the sentence means, so it is left as it is.
        if not on_day and any(r.get("status") == "pending" for r in pool) and any(
                r.get("status") in ("accepted", "held", "approved", "done") and r.get("date") and not _upcoming(r)
                for r in pool):
            return "", {}, ""
        agreed = [r for r in pool if r.get("status") in ("accepted", "held", "approved")
                  and (not r.get("date") or _upcoming(r))]
        if agreed or (not narrowed and any(r.get("status") in ("accepted", "held", "approved", "done")
                                           for r in records)):
            return "", {}, ""
        waiting = [r for r in pool if r.get("status") in ("pending", "suggested")]
        if not waiting:
            return "", {}, ""
        record = waiting[-1]
    if record.get("status") == "suggested":
        return kind, record, "suggested"
    if record.get("status") != "pending":
        return "", {}, ""
    if record.get(id_key) in refused_ids:
        return kind, record, "open"
    if record.get("date") and not _upcoming(record) and record.get(id_key) not in new_ids:
        return kind, record, "no answer"
    return kind, record, "sent"


def _request_line(kind: str, record: dict, form: str, language: str) -> str:
    id_key = KINDS[kind][1]
    lines = SUGGESTED_LINE if form == "suggested" else OPEN_LINE if form == "open" and kind == "consultation" else (
        NO_ANSWER_LINE[kind] if form == "no answer" and kind in NO_ANSWER_LINE else SENT_LINE[kind])
    return lines[language].format(id=record.get(id_key, ""), architect=record.get("architect", ""),
                                  day=spoken_day(record.get("date", ""), language), time=clock(record.get("time", "")))


def _own_line_patterns() -> list:
    """The code's own request lines (SENT_LINE, OPEN_LINE, NO_ANSWER_LINE, SUGGESTED_LINE) in every language, as patterns."""
    templates = [t for lines in (*SENT_LINE.values(), *NO_ANSWER_LINE.values()) for t in lines.values()]
    templates += [*OPEN_LINE.values(), *SUGGESTED_LINE.values()]
    patterns = []
    for template in templates:
        pattern = re.escape(template)
        for key in ("id", "architect", "day", "time"):
            pattern = pattern.replace(re.escape("{" + key + "}"), r"[^\n]+?")
        patterns.append(re.compile(pattern))
    return patterns


def without_own_lines(reply: str) -> str:
    """
    Antigravity F4 (part 4): the reply without the request lines the code wrote itself from the records. In Roman Urdu and
    Urdu script they say "bhej di gayi hai" or "بھیج دی گئی ہے", which the false-claim check reads as a claim that
    something was sent just now. The code's line is true by construction, so that check leaves it out.
    """
    for pattern in _own_line_patterns():
        reply = pattern.sub("", reply or "")
    return re.sub(r"\n{3,}", "\n\n", reply).strip()


RULE_WORD_RE = re.compile(r"\b(?:once|after|when|whenever|if|until|before|unless|only|requires?|required|needs?|needed|must|conditions?|steps?|jab|tab|agar|"
                          r"pehle|baad|zaroori|chahiye)\b|جب|تب|اگر|بعد|پہلے|ضروری|چاہیے", re.IGNORECASE)


def a_rule(sentence: str, reply: str) -> bool:
    """
    True when a sentence with "booked" or "confirmed" states a rule: a word like once, after or requires stands before it, it speaks to
    nobody and names no architect, or it is a line of a list that such a sentence opens ("You can hire when:").
    """
    said = guards.BOOKED_RE.search(sentence)
    if RULE_WORD_RE.search(sentence[:said.start()] if said else sentence):
        return True
    if not guards.TO_PERSON_RE.search(sentence) and not any(_names_architect(sentence, name) for name in guards.architect_names()):
        return True
    above = ""
    for line in reply.split("\n"):
        if re.match(r"\s*(?:[-*•]|\d+[.)])\s", line):
            if sentence.strip() in line:
                return above.rstrip(" *").endswith((":", "：")) and bool(RULE_WORD_RE.search(above))
        elif line.strip():
            above = line
    return False


def pending_not_booked(reply: str, turn_events: list, language: str) -> tuple[str, int]:
    """
    A sentence calling a waiting request booked or confirmed gives way to the line from the record. A short sentence
    that only repeats "pending" or "accept or reject" goes too, because the line says it.
    29 December 2026: in a turn that only read the rulebook, "You can hire an architect once they have accepted your consultation and
    confirmed the meeting" is the rule and nothing of the person's: it stays (a_rule).
    """
    lines, count = {}, [0]
    rule_only = bool(turn_events) and all(e.get("name") == "rules_and_fees" for e in turn_events)

    def change(sentence):
        if not guards.says_booked(sentence) or (rule_only and a_rule(sentence, reply)):
            return sentence
        kind, record, form = _record_of(sentence, turn_events)
        if not record:
            return sentence
        count[0] += 1
        key = (kind, record.get(KINDS[kind][1]))
        if key in lines:
            return None
        lines[key] = _request_line(kind, record, form, language)
        return lines[key]

    new = edit_sentences(reply, change)
    if not lines:
        return reply, 0
    own = {s for line in lines.values() for s in all_sentences(line)}

    def drop_echo(sentence):
        if sentence in own or is_question(sentence) or len(sentence.split()) > 16 or not ECHO_RE.search(sentence):
            return sentence
        count[0] += 1
        return None

    return edit_sentences(new, drop_echo), count[0]


# ---------- 10. no invented active project (P15) ----------

ACTIVE_RE = re.compile(r"\bactive\s+project\b|\bproject\s+(?:is|hai)\s+(?:now\s+|abhi\s+)?active\b"
                       r"|\bproject\s+active\s+hai\b|فعال\s+پروجیکٹ|پروجیکٹ\s+فعال", re.IGNORECASE)
CLAUSE_SPLIT_RE = re.compile(r"[,;:،؛]|\b(?:but|however|lekin|magar)\b|لیکن|مگر", re.IGNORECASE)
NO_RE = re.compile(r"\b(?:no|not|none|never|without|nahi|nahin|koi\s+nahi)\b|n['’]t\b|نہیں", re.IGNORECASE)
NO_PROJECT = {"english": "No active project shows in your records yet.",
              "roman_urdu": "Aap ke records mein abhi koi active project nahi hai.",
              "urdu_script": "آپ کے ریکارڈ میں ابھی کوئی فعال پروجیکٹ نہیں ہے۔"}
AGREEMENT_WAITS = {"english": "The agreement from {architect} is waiting for your decision.",
                   "roman_urdu": "{architect} ka agreement aap ke faisle ka intezar kar raha hai.",
                   "urdu_script": "{architect} کا معاہدہ آپ کے فیصلے کا انتظار کر رہا ہے۔"}
WAITS_RE = re.compile(r"waiting|decision|intezar|faisl|انتظار|فیصل", re.IGNORECASE)
AGREEMENT_WORD_RE = re.compile(r"agreement|contract|معاہدہ", re.IGNORECASE)


# Antigravity F13: "your active project", "you have an active project", "aap ka active project" say the person has one.
OWNER_RE = re.compile(r"\byour\b|\byou\s+(?:already\s+)?(?:have|got)\b|\byou['’]ve\b|\baap\s*(?:ka|ki|ke|ko)\b"
                      r"|آپ\s*(?:کا|کی|کے|کو)", re.IGNORECASE)
# A rule about "an active project" (no owner word) names a condition or a need, before or after the phrase.
GENERAL_RULE_RE = re.compile(r"\b(?:after|once|when|whenever|if|until|only|requires?|required|needs?|needed|must|sirf|jab|"
                             r"agar|baad|zaroori|chahiye)\b|صرف|جب|اگر|بعد|ضروری", re.IGNORECASE)

# Live run of 22 December 2026: "... during an active project", "for homeowners with an active project" is a rule too, when
# nothing before it is the person's own ("your architect" does not count: every homeowner has one in a rule).
ANY_PROJECT_RE = re.compile(r"\b(?:with|during|of|for|in|on)\s+an\s+active\s+project\b|\bactive\s+project\s+ke\s+dauran\b"
                            r"|فعال\s+پروجیکٹ\s+کے\s+دوران", re.IGNORECASE)
YOUR_ARCHITECT_RE = re.compile(r"\byour\s+(?:own\s+)?(?:project\s+)?architect\b", re.IGNORECASE)
YOU_RE = re.compile(r"\byou(?:r|rs)?\b|\baap\b|آپ", re.IGNORECASE)


def _claims_active(sentence: str) -> bool:
    if is_question(sentence):
        return False
    for clause in CLAUSE_SPLIT_RE.split(sentence):
        found = ACTIVE_RE.search(clause or "")
        if not found:
            continue
        before = clause[:found.start()]
        if NO_RE.search(clause) or guards.CONDITION_RE.search(before) or re.search(
                r"\b(?:will|would|can|could|may|if|once|after|when|hoga|hogi|ho\s+ja)\b", before, re.IGNORECASE):
            continue
        if not OWNER_RE.search(before) and GENERAL_RULE_RE.search(clause):
            continue   # the rule in general ("only for an active project after you accept"), not a claim about the person
        if ANY_PROJECT_RE.search(clause) and not YOU_RE.search(YOUR_ARCHITECT_RE.sub("", before)):
            continue
        return True
    return False


# The reply itself says there is none ("without an active project" is a rule, not that).
NONE_SAID_RE = re.compile(r"\bno\s+active\s+project\b|\b(?:do\s+not|don['’]t)\s+(?:yet\s+)?have\b[^.!?]{0,30}\bactive\s+project\b"
                          r"|\bkoi\s+active\s+project\s+(?:nahi|nahin)\b|کوئی\s+فعال\s+پروجیکٹ\s+نہیں", re.IGNORECASE)


def active_project(reply: str, language: str) -> tuple[str, int]:
    """A claim of an active project when the person has none is swapped for what the records show."""
    me = accounts.current()
    if me is None or me.role != "homeowner" or any(p.get("status") == "active" for p in _mine("projects.csv")):
        return reply, 0
    waiting = next((a for a in _mine("agreements.csv") if a.get("status") == "sent"), None)
    others = [s for s in all_sentences(reply) if not _claims_active(s)]
    already = any(AGREEMENT_WORD_RE.search(s) and WAITS_RE.search(s) for s in others)
    said_none = any(NONE_SAID_RE.search(s) for s in others)   # live run of 22 Dec 2026: never the same thing twice
    count = [0]

    def change(sentence):
        if not _claims_active(sentence):
            return sentence
        count[0] += 1
        if count[0] > 1:
            return None
        line = "" if said_none else NO_PROJECT[language]
        if waiting and not already:
            line += " " + AGREEMENT_WAITS[language].format(architect=waiting["architect"])
        return line.strip() or None

    new = edit_sentences(reply, change)
    return (new, count[0]) if count[0] else (reply, 0)


# ---------- 10b. the architect confirms a meeting, not the assistant (live run of 22 December 2026) ----------

I_CONFIRMED_RE = re.compile(
    r"\bI(?:\s+have|['’]ve)?\s+confirmed\b[^.!?]*\bmeeting\b[^.!?]*\b(?:held|took\s+place)\b"
    r"|\b(?:maine|main\s+ne|mein\s+ne)\s+confirm\b[^.!?]*\b(?:meeting|mulaqat)\b"
    r"|میں\s+نے\s+(?:تصدیق|کنفرم)[^۔؟!]*(?:ملاقات|میٹنگ)", re.IGNORECASE)
ARCHITECT_CONFIRMED = {"english": "{text}.", "roman_urdu": "Meeting ho chuki hai, {architect} ne confirm ki hai.",
                       "urdu_script": "ملاقات ہو چکی ہے، {architect} نے اس کی تصدیق کی ہے۔"}


def meeting_confirmed(reply: str, turn_events: list, language: str) -> tuple[str, int]:
    """'I have confirmed that your meeting was held' gives way to the look-up's own line, which names the architect."""
    held = [c for e in _events(turn_events, "consultation_list") for c in e["result"].get("consultations") or []
            if c.get("meeting")]
    count = [0]

    def change(sentence):
        if is_question(sentence) or not I_CONFIRMED_RE.search(sentence):
            return sentence
        named = [c for c in held if _names_architect(sentence, c["architect"])] or (held if len(held) == 1 else [])
        if not named:
            return sentence
        count[0] += 1
        return ARCHITECT_CONFIRMED[language].format(text=named[-1]["meeting"], architect=named[-1]["architect"])

    return edit_sentences(reply, change) if held else reply, count[0]


# ---------- 11. there is no app chat (P16) ----------

APP_CHAT_PHRASES = [
    (re.compile(r"\b(?:in|through|via|using|on)\s+(?:the\s+|our\s+)?(?:build\s+smart\s+)?(?:in-app\s+|app\s+|project\s+)"
                r"chat\b", re.IGNORECASE), "directly"),
    (re.compile(r"\b(?:build\s+smart\s+)?(?:app|project)\s+chat\s+(?:mein|me|par|pe|se|ke\s+(?:zariye|zarye))\b",
                re.IGNORECASE), "seedha"),
    (re.compile(r"(?:بلڈ\s*سمارٹ\s*)?(?:ایپ|پروجیکٹ)\s*(?:کی\s*)?چیٹ\s*(?:میں|پر|کے\s*ذریعے|سے)"),
     "براہ راست"),
]
APP_CHAT_RE = re.compile(r"\b(?:app|project|in-app)[\s-]chat\b|\bchat\s+(?:in|inside)\s+the\s+app\b"
                         r"|ایپ\s*(?:کی\s*)?چیٹ|پروجیکٹ\s*چیٹ", re.IGNORECASE)
TALK_DIRECTLY = {"english": "Please talk to your architect directly.",
                 "roman_urdu": "Apne architect se seedha baat karein.",
                 "urdu_script": "اپنے آرکیٹیکٹ سے براہ راست بات کریں۔"}


def app_chat(reply: str, language: str) -> tuple[str, int]:
    count = [0]

    def change(sentence):
        new = sentence
        for pattern, word in APP_CHAT_PHRASES:
            new = pattern.sub(word, new)
        if APP_CHAT_RE.search(new):
            new = TALK_DIRECTLY[language]
        count[0] += new != sentence
        return new

    new = edit_sentences(reply, change)
    return (new, count[0]) if count[0] else (reply, 0)


# ---------- 12. nothing was received before the Yes (P17) ----------

RECEIVED_RE = re.compile(
    r"\b(?:received|saved|recorded|submitted|registered|noted)\b|\b(?:has|have|is|was)\s+(?:been\s+)?sent\b"
    r"|\bmil\s+(?:gayi|gaya|gai|chuki|chuka)\b|\b(?:receive|save|record|submit)\s+ho\s+(?:gayi|gaya|gai|chuki|chuka)\b"
    r"|\bbhej\s+di\b|موصول|محفوظ\s*ہو\s*(?:گئ|گیا|چک)|درج\s*(?:کر|ہو)|ریکارڈ\s*(?:کر|ہو)|بھیج\s*دی", re.IGNORECASE)
NOTHING_YET = {"english": "Nothing is saved until you say yes.",
               "roman_urdu": "Jab tak aap haan nahi kahenge, kuch save nahi hoga.",
               "urdu_script": "جب تک آپ ہاں نہیں کہیں گے، کچھ محفوظ نہیں ہو گا۔"}


# While a card waits, the request is not with the architect either (live run of 23 December 2026: "this request is still
# pending and waiting for the architect's confirmation" came with a card that had saved nothing). A sentence that names a
# saved record, one the person "already" has or another day than the card's is about another record; "waiting for your
# OK" is true, and so is "it will be".
AT_ARCHITECT_RE = re.compile(r"\bpending\b|\b(?:waiting|awaiting)\b|\bintezar\b|پینڈنگ|زیر\s*التوا|انتظار", re.IGNORECASE)
NOT_THIS_CARD_RE = re.compile(
    r"\b[VCHA]\d{3}\b|\balready\b|\bpehle\s+(?:se|hi)\b|پہلے\s+(?:سے|ہی)"
    r"|\byour\s+(?:ok|okay|yes|confirmation|approval|go[- ]?ahead|reply|response|answer|decision)\b"
    r"|\b(?:aap|ap)\s+(?:ki|ke|ka)\s+(?:haan|ok|confirm|confirmation|manzoori|jawab|ijazat|faisla|faisle)\b"
    r"|آپ\s+(?:کی|کے|کا)\s+['\"‘’“”]?(?:ہاں|منظوری|تصدیق|اجازت|جواب|فیصلے)"
    r"|\bwill\b|\b(?:hoga|hogi|honge|rahega|rahegi)\b|(?:ہو|رہے)\s*(?:گا|گی|گے)", re.IGNORECASE)


def nothing_saved_yet(reply: str, turn_events: list, language: str) -> tuple[str, int]:
    """While a card waits, nothing was received, sent or saved yet, and nothing is waiting for the architect."""
    count = [0]
    card = next((e["result"].get("pending") for e in turn_events if e["result"].get("needs_confirmation")), None) or {}
    day = tools.normalize_date(str((card.get("args") or {}).get("date_text") or ""))[5:]

    def change(sentence):
        if is_question(sentence) or NO_RE.search(sentence):
            return sentence
        claim = RECEIVED_RE.search(sentence)
        if not claim and not NOT_THIS_CARD_RE.search(sentence) and not days_in(sentence) - {day}:
            claim = AT_ARCHITECT_RE.search(sentence)
        if not claim or guards.CONDITION_RE.search(sentence[:claim.start()]):
            return sentence
        count[0] += 1
        return None

    new = edit_sentences(reply, change)
    if not count[0]:
        return reply, 0
    if not any(line in new for line in NOTHING_YET.values()):
        new = add_paragraph(new, NOTHING_YET[language])
    return new, count[0]


# ---------- 4. a passed date is said, with the next free times (P33) ----------

SAYS_PASSED_RE = re.compile(r"\bpassed\b|\bin\s+the\s+past\b|guzar|گزر", re.IGNORECASE)
PASSED_LINE = {
    "english": "{day} has passed. The next free times with {architect} are: {times}. Which one would you like?",
    "roman_urdu": "{day} guzar chuka hai. {architect} ke agle free auqaat: {times}. Aap kaunsa time chahenge?",
    "urdu_script": "{day} گزر چکا ہے۔ {architect} کے اگلے خالی اوقات: {times}۔ آپ کون سا وقت چاہیں گے؟"}
PASSED_NO_TIMES = {"english": "{day} has passed. Which other date would you like?",
                   "roman_urdu": "{day} guzar chuka hai. Aap kaunsi aur date chahenge?",
                   "urdu_script": "{day} گزر چکا ہے۔ آپ اور کون سی تاریخ چاہیں گے؟"}
PASSED_VISIT = {
    "english": "{day} has passed. A site visit can be asked from {first} onwards.",
    "roman_urdu": "{day} guzar chuka hai. Site visit {first} se aage ke liye maangi ja sakti hai.",
    "urdu_script": "{day} گزر چکا ہے۔ سائٹ وزٹ کی درخواست {first} سے آگے کے لیے کی جا سکتی ہے۔"}
AT_WORD = {"english": "at", "roman_urdu": "ko", "urdu_script": "کو"}


def _slot_list(slots: list, language: str) -> str:
    items = [f"{spoken_day(s['date'], language)} {AT_WORD[language]} {spoken_time(s['time'])}" for s in slots]
    return ("، " if language == "urdu_script" else ", ").join(items)


def passed_date(reply: str, turn_events: list, language: str) -> tuple[str, int]:
    found = [e for e in turn_events if e["result"].get("passed_date")]
    if not found:
        return reply, 0
    result = found[-1]["result"]
    day = spoken_day(result["passed_date"], language)
    if found[-1]["name"] == "site_visit_request":
        first = spoken_day(result.get("first_day", ""), language)
        if SAYS_PASSED_RE.search(reply) and first in reply:
            return reply, 0
        line = PASSED_VISIT[language].format(day=day, first=first)
    else:
        slots = result.get("other_free_slots_of_this_architect") or []
        if SAYS_PASSED_RE.search(reply) and (not slots or guards.TIME_RE.search(reply)):
            return reply, 0
        line = (PASSED_LINE[language].format(day=day, architect=slots[0]["architect"],
                                             times=_slot_list(slots[:3], language))
                if slots else PASSED_NO_TIMES[language].format(day=day))
    # Antigravity F19 (part 4): another call of the turn with real data keeps the reply; a free-times call with no free
    # slot is no data (its answer is the line above).
    others = [e for e in turn_events if not e["result"].get("passed_date")
              and (e["name"] != "find_architects_free_times" or e["result"].get("free_slots"))]
    new = add_paragraph(reply, line) if others else line
    return new, 1


# ---------- 3. "show my agreement" shows it at once (P32) ----------

SHOW_VERB_RE = re.compile(r"\b(?:show|see|view|open|read|display)\b|\bcheck\s+(?:on\s+)?(?:my|the\s+status)\b"
                          r"|\bdikha\w*|\bdekh(?:na|ni|ein|en)\b|دکھا|دیکھنا|دیکھیں", re.IGNORECASE)
MY_RE = re.compile(r"\b(?:my|mera|meri|mere|apna|apni|apne)\b|میرا|میری|میرے|اپنا|اپنی|اپنے", re.IGNORECASE)
NOT_A_READ_RE = re.compile(
    r"\b(?:accept|reject|decline|sign|book|cancel|send|arrange|make|change|reschedule|how|why|rules?|should|"
    r"can\s+i|could\s+i|kaise|kesay|kyun|kyon|free|slots?|portfolio|sample|template|request\s+(?:a|an))\b"
    r"|قبول|مسترد|منظور|بک\s*کر|منسوخ|بھیج|مانگ|کیسے|کیوں|خالی", re.IGNORECASE)
READ_NOUNS = [   # the first that matches wins: "site visit report" is the site visits, "my agreement" the agreement
    (("hiring", "show_agreement"), re.compile(r"\bagreements?\b|\bcontracts?\b|معاہد|کنٹریکٹ", re.IGNORECASE)),
    (("site_visit", "drawings"), re.compile(r"\bdrawings?\b|\bnaq?sh[aeiy]\w*\b|\bnaksh[aeiy]\w*\b|ڈرائنگ|نقش", re.IGNORECASE)),
    (("site_visit", "list"), re.compile(r"\breports?\b|\bvisits?\b|رپورٹ|وزٹ", re.IGNORECASE)),
    (("hiring", "list"), re.compile(r"\bhir(?:e|ing)\s+requests?\b|ہائر", re.IGNORECASE)),
    (("consultation", "list"), re.compile(r"\bconsultations?\b|\bbookings?\b|مشاورت|بکنگ", re.IGNORECASE)),
]


def read_request(user_text: str, status_re: re.Pattern) -> tuple[str, str] | None:
    """(tool, action) when the message only asks to show or check the person's own records, else None."""
    text = (user_text or "").replace("’", "'")
    if len(text.split()) > 14 or NOT_A_READ_RE.search(text) or not MY_RE.search(text):
        return None
    if not (SHOW_VERB_RE.search(text) or status_re.search(text)):
        return None
    return next((call for call, noun in READ_NOUNS if noun.search(text)), None)


AGREEMENT_LINE = {
    "english": "Agreement {id} with {architect}: final cost {cost} PKR{timeline}. {state}",
    "roman_urdu": "Agreement {id}, {architect} ke saath: final cost {cost} PKR{timeline}. {state}",
    "urdu_script": "{architect} کے ساتھ معاہدہ {id}: حتمی لاگت {cost} PKR{timeline}۔ {state}"}
# Antigravity F19 (part 1): said only when the PDF is really there (the screen shows its button only then).
PDF_BELOW = {"english": " The contract PDF is below.", "roman_urdu": " Contract PDF neeche hai.",
             "urdu_script": " کنٹریکٹ PDF نیچے ہے۔"}
TIMELINE = {"english": ", timeline {t}", "roman_urdu": ", timeline {t}", "urdu_script": "، مدت {t}"}
ID_LINE = {"english": "Agreement ID: {id}.", "roman_urdu": "Agreement ID: {id}.", "urdu_script": "معاہدے کا نمبر: {id}۔"}
COST_LINE = {"english": "Final cost: {cost} PKR.", "roman_urdu": "Final cost: {cost} PKR.", "urdu_script": "حتمی لاگت: {cost} PKR۔"}
TIMELINE_LINE = {"english": "Timeline: {t}.", "roman_urdu": "Timeline: {t}.", "urdu_script": "مدت: {t}۔"}
AGREEMENT_STATE = {
    "waiting": {"english": "It is waiting for your decision.", "roman_urdu": "Aap ke faisle ka intezar hai.",
                "urdu_script": "آپ کے فیصلے کا انتظار ہے۔"},
    "accepted": {"english": "It is accepted.", "roman_urdu": "Yeh accept ho chuka hai.",
                 "urdu_script": "یہ قبول ہو چکا ہے۔"},
    "rejected": {"english": "It is rejected.", "roman_urdu": "Yeh reject ho chuka hai.",
                 "urdu_script": "یہ مسترد ہو چکا ہے۔"}}
UNITS = {"month": {"roman_urdu": "mahine", "urdu_script": "مہینے"},
         "week": {"roman_urdu": "hafte", "urdu_script": "ہفتے"},
         "day": {"roman_urdu": "din", "urdu_script": "دن"},
         "year": {"roman_urdu": "saal", "urdu_script": "سال"}}
LIST_HEAD = {
    "site_visit_list": {"english": "Your site visits:", "roman_urdu": "Aap ke site visits:",
                        "urdu_script": "آپ کے سائٹ وزٹ:"},
    "consultation_list": {"english": "Your consultations:", "roman_urdu": "Aap ki consultations:",
                          "urdu_script": "آپ کی مشاورتیں:"},
    "hiring_list": {"english": "Your hire requests:", "roman_urdu": "Aap ki hire requests:",
                    "urdu_script": "آپ کی ہائر کی درخواستیں:"}}
STATE_WORDS = {
    "waiting": {"english": "waiting for an answer", "roman_urdu": "jawab ka intezar hai",
                "urdu_script": "جواب کا انتظار ہے"},
    "waiting visit": {"english": "waiting for approval", "roman_urdu": "approval ka intezar hai",
                      "urdu_script": "منظوری کا انتظار ہے"},
    "no answer": {"english": "no answer in time", "roman_urdu": "waqt par jawab nahi aaya",
                  "urdu_script": "وقت پر جواب نہیں آیا"},
    "accepted": {"english": "accepted", "roman_urdu": "accept ho gayi", "urdu_script": "قبول ہو گئی"},
    "held": {"english": "meeting held", "roman_urdu": "meeting ho chuki hai", "urdu_script": "ملاقات ہو چکی ہے"},
    "rejected": {"english": "rejected", "roman_urdu": "reject ho gayi", "urdu_script": "مسترد ہو گئی"},
    "approved": {"english": "approved", "roman_urdu": "approve ho chuki hai", "urdu_script": "منظور ہو چکا ہے"},
    "suggested": {"english": "the architect suggests this time, please answer", "roman_urdu": "architect ne yeh waqt diya hai, barah-e-karam jawab dein",
                  "urdu_script": "آرکیٹیکٹ نے یہ وقت دیا ہے، براہ کرم جواب دیں"},
    "cancelled": {"english": "cancelled by you", "roman_urdu": "aap ne cancel ki", "urdu_script": "آپ نے منسوخ کی"},
    "done": {"english": "done", "roman_urdu": "ho chuka hai", "urdu_script": "ہو چکا ہے"}}
REPORT_BELOW = {"english": " The report is below.", "roman_urdu": " Report neeche hai.",
                "urdu_script": " رپورٹ نیچے ہے۔"}
ITEM = {
    "site_visit_list": {"english": "- {id} with {architect}, {day} at {time}: {state}.",
                        "roman_urdu": "- {id}, {architect} ke saath, {day} ko {time} par: {state}.",
                        "urdu_script": "- {id}، {architect} کے ساتھ، {day} کو {time}: {state}۔"},
    "consultation_list": {"english": "- {id} with {architect}, {day} at {time}: {state}.",
                          "roman_urdu": "- {id}, {architect} ke saath, {day} ko {time} par: {state}.",
                          "urdu_script": "- {id}، {architect} کے ساتھ، {day} کو {time}: {state}۔"},
    "hiring_list": {"english": "- {id} to {architect}: {state}.",
                    "roman_urdu": "- {id}, {architect} ko: {state}.",
                    "urdu_script": "- {id}، {architect} کو: {state}۔"}}
VISIT_DONE = {"english": "- {id} with {architect}, {day}: {state}.",   # no time of day: only the plan had one (30 December 2026)
              "roman_urdu": "- {id}, {architect} ke saath, {day}: {state}.",
              "urdu_script": "- {id}، {architect} کے ساتھ، {day}: {state}۔"}


# Live run of 22 December 2026: a homeowner reads that the PDF is below, never its file path.
PDF_PATH_RE = re.compile(r"(?:\[[^\]\n]*\]\()?`?((agreements|reports)/[\w.-]+?\.pdf)`?\)?", re.IGNORECASE)
PATH_LABEL_RE = re.compile(r"(\s*(?:[-*•]\s+)?)[^:\n]{0,40}:\W*$")   # "- **Contract PDF:** " before the path
PDF_WORDS = {"english": "the PDF below", "roman_urdu": "neeche wali PDF", "urdu_script": "نیچے والی PDF"}
# Live run of 24 December 2026: does a sentence point to the PDF under the reply already? It names the PDF and says "below".
PDF_NAMED = {"agreements": re.compile(r"\bpdf\b|پی ڈی ایف|\bcontract\b|کنٹریکٹ", re.IGNORECASE),
             "reports": re.compile(r"\bpdf\b|پی ڈی ایف|\breport\b|رپورٹ", re.IGNORECASE)}
BELOW_RE = re.compile(r"\bbelow\b|\bneech\w*|نیچے", re.IGNORECASE)
PATH_AT_END_RE = re.compile(r"\s*[:,(]*\s*" + PDF_PATH_RE.pattern + r"\)?(\W*)$", re.IGNORECASE)   # ": path" or "(path)." at the end


def pdf_path(reply: str, language: str) -> tuple[str, int]:
    """
    A PDF's file path gives way to words, inside a sentence "the PDF below". A line that only names the path (alone, as a link or
    after a label) says in one full sentence that the PDF is below, or goes when the reply says that already.
    """
    count = [0]

    def points_to_it(sentence, folder):
        return bool(PDF_NAMED[folder].search(sentence) and BELOW_RE.search(sentence))

    def change(sentence):
        found = PDF_PATH_RE.search(sentence)
        if not found:
            return sentence
        count[0] += 1
        folder, before = found[2].lower(), sentence[:found.start()]
        label = PATH_LABEL_RE.match(before)
        if points_to_it(before, folder) and PATH_AT_END_RE.search(sentence):   # "... the PDF is below (path)": only the path goes
            return PATH_AT_END_RE.sub("", sentence) + ("۔" if language == "urdu_script" else ".")
        if (label or not re.search(r"\w", before)) and not re.search(r"\w", sentence[found.end():]):
            said = any(points_to_it(other, folder) for other in all_sentences(reply) if not PDF_PATH_RE.search(other))
            line = (PDF_BELOW if folder == "agreements" else REPORT_BELOW)[language].strip()
            bullet = label[1] if label else re.match(r"\s*(?:[-*•]\s+)?", before)[0]
            return bullet + line if tools.pdf_file(found[1]) and not said else None
        return PDF_PATH_RE.sub(PDF_WORDS[language], sentence)

    new = edit_sentences(reply, change)
    return (new, count[0]) if count[0] and new else (reply, 0)


TIMELINE_UNITS = {"month": r"months?\b|mahin|mah\b|مہین|ماہ", "week": r"weeks?\b|haft|ہفت", "day": r"days?\b|din\b|دن",
                  "year": r"years?\b|saal|سال"}


def _shows_timeline(reply: str, timeline: str) -> bool:
    text = " ".join(str(timeline or "").split())
    found = re.fullmatch(r"(\d+)\s*(month|week|day|year)s?", text, re.IGNORECASE)
    if not found:
        return text.lower() in reply.lower()
    return any(int(n) == int(found[1]) for n in re.findall(
        rf"(\d+)\s*-?\s*(?:{TIMELINE_UNITS[found[2].lower()]})", reply, re.IGNORECASE))


def _timeline(text: str, language: str, line: dict = TIMELINE) -> str:
    """A simple timeline ("3 months") in the person's language, in this line; anything longer or unsure is left out."""
    text = " ".join(str(text or "").split())
    if not text or len(text) > 40 or guard_rails.fence_text(text, "the architect")[1]:
        return ""
    found = re.fullmatch(r"(\d+)\s*(month|week|day|year)s?", text, re.IGNORECASE)
    if found and language != "english":
        text = f"{found[1]} {UNITS[found[2].lower()][language]}"
    return line[language].format(t=text)


def _agreement_data(result: dict, language: str) -> str:
    a = result.get("agreement")
    if not isinstance(a, dict) or a.get("final_cost_pkr") is None:
        return ""
    status = str(a.get("status", ""))
    state = "accepted" if status == "accepted" else "rejected" if status == "rejected" else "waiting"
    line = AGREEMENT_LINE[language].format(
        id=a.get("agreement_id", ""), architect=a.get("architect", ""), cost=f"{a['final_cost_pkr']:,}",
        timeline=_timeline(a.get("timeline"), language), state=AGREEMENT_STATE[state][language])
    return line + (PDF_BELOW[language] if tools.pdf_file(a.get("contract_pdf")) else "")


def _state_of(row: dict, step: str, confirmations=()) -> str:
    status = row.get("status", "")
    # Antigravity F19 (part 3): the architect's confirmation (meeting_confirmations.csv) is what says "meeting held"; the
    # consultation itself stays "accepted" (phase 9a, P23), as the status tool says it too (its "meeting" field)
    if step == "consultation_list" and status in ("accepted", "held") and tools.confirmation_of(row, confirmations):
        return "held"
    if status == "pending":
        if row.get("date") and not _upcoming(row):
            return "no answer"
        return "waiting visit" if step == "site_visit_list" else "waiting"
    return status


def _list_data(step: str, args: dict, language: str) -> tuple[str, list[str], set[str], set[str]]:
    """(the list of the person's own records as text, the architect names, the record and report IDs, their days)."""
    file_name, id_key = {"site_visit_list": ("site_visits.csv", "visit_id"),
                         "consultation_list": ("consultations.csv", "consultation_id"),
                         "hiring_list": ("hire_requests.csv", "request_id")}[step]
    rows = _mine(file_name)
    wanted = str(args.get("architect") or "")
    if step == "site_visit_list" and wanted:
        rows = [r for r in rows if set(tools.name_words(wanted)) <= set(tools.name_words(r.get("architect", "")))]
    if not rows:
        return "", [], set(), set()
    reports = {}
    if step == "site_visit_list":
        # Antigravity F19 (part 2): "the report is below" only for a report the screen can show: its PDF is there and its
        # photo count can be read (as tools.site_visit_list)
        reports = {r.get("visit_id"): r.get("report_id", "") for r in tools.read_rows("site_visit_reports.csv")
                   if tools.pdf_file(r.get("pdf_file"))
                   and not ((r.get("photos") or "").strip()
                            and tools.number(r, "photos", "site_visit_reports.csv", whole=True) is None)}
    confirmations = tools.read_rows("meeting_confirmations.csv") if step == "consultation_list" else ()
    lines = []
    for r in rows:
        state = _state_of(r, step, confirmations)
        line = (VISIT_DONE if step == "site_visit_list" and state == "done" else ITEM[step])[language].format(
            id=r.get(id_key, ""), architect=r.get("architect", ""), day=spoken_day(r.get("date", ""), language),
            time=clock(r.get("time", "")), state=STATE_WORDS.get(state, {}).get(language, state))
        if step == "site_visit_list" and r.get(id_key) in reports:
            line += REPORT_BELOW[language]
        lines.append(line)
    ids = {r.get(id_key, "") for r in rows} | {reports.get(r.get(id_key), "") for r in rows}
    days = set().union(*(days_in(r.get("date", "")) for r in rows))
    return (LIST_HEAD[step][language] + "\n\n" + "\n".join(lines), [r.get("architect", "") for r in rows],
            ids - {""}, days)


SHOW_IT_RE = re.compile(r"\bshow\b|\bsee\b|\bview\b|dikha|dekh|دکھا|دیکھ", re.IGNORECASE)
DECIDE_RE = re.compile(r"accept|reject|قبول|مسترد", re.IGNORECASE)


def show_data(reply: str, turn_events: list, wanted: tuple | None, language: str, only_asks) -> tuple[str, int]:
    """A read request is answered with the data. A reply that only asks gives way to it; a reply that shows none of it
    (no record ID, date or architect of the list, not the agreement's cost) gets it."""
    if not wanted:
        return reply, 0
    step = tools.step_name(*wanted)
    events = [e for e in _events(turn_events, step) if e["result"].get("ok")]
    if not events or events[-1]["result"].get("records_not_readable"):
        return reply, 0
    result = events[-1]["result"]
    if step == "hiring_show_agreement":
        data = _agreement_data(result, language)
        a = result.get("agreement") or {}
        numbers = {guards._number(n) for n in re.findall(r"\d[\d,٬،]*(?:[.٫]\d+)?", reply) if n.strip(",٬،")}
        shown = data and str(a.get("final_cost_pkr")) in numbers
    else:
        data, architects, ids, days = _list_data(step, events[-1].get("args") or {}, language)
        shown = data and not only_asks(reply) and (
            any(_names_architect(reply, x) or x in reply for x in architects) or bool(days_in(reply) & days)
            or any(re.search(rf"\b{re.escape(i)}\b", reply) for i in ids))
    if not data or shown:
        return reply, 0
    if step != "hiring_show_agreement" and not only_asks(reply):   # keep what it says (a report's progress)
        return add_paragraph(edit_sentences(reply, lambda s: None if is_question(s) and SHOW_IT_RE.search(s) else s),
                             data), 1
    kept = [s for s in all_sentences(reply) if is_question(s) and DECIDE_RE.search(s) and not SHOW_IT_RE.search(s)]
    return add_paragraph(data, " ".join(kept)) if kept else data, 1


# ---------- 12b. a shown agreement always has its final cost and its ID (live run of 21 December 2026) ----------

def agreement_facts(reply: str, turn_events: list, language: str, card_waiting: bool, only_asks) -> tuple[str, int]:
    """
    When the tool showed the person's agreement, the reply has its final cost, timeline and ID, whatever Gemini wrote and
    however the message was read (show data above only runs for a plain "show my agreement"). A reply without any of them
    keeps its words and gets the line from the tool result; a reply with some of them gets only the missing ones, so
    nothing is said twice (chat F of the live run and the rehearsal of 23 December 2026 showed the cost twice); a reply
    that only asks gives way to the line, like show data. Not for a turn that records a decision, a waiting Yes card,
    several agreements or records that could not be read.
    """
    if card_waiting or _events(turn_events, "hiring_decide"):
        return reply, 0
    events = [e for e in _events(turn_events, "hiring_show_agreement") if e["result"].get("ok")]
    if not events or events[-1]["result"].get("records_not_readable"):
        return reply, 0
    result = events[-1]["result"]
    a = result.get("agreement")
    data = _agreement_data(result, language)
    if not data or not a.get("agreement_id"):
        return reply, 0
    numbers = {guards._number(n) for n in re.findall(r"\d[\d,٬،]*(?:[.٫]\d+)?", reply) if n.strip(",٬،")}
    timeline = _timeline(a.get("timeline"), language, TIMELINE_LINE)
    facts = [(ID_LINE[language].format(id=a["agreement_id"]),
              re.search(rf"(?<![A-Za-z0-9/]){re.escape(str(a['agreement_id']))}(?![A-Za-z0-9_])", reply)),
             (COST_LINE[language].format(cost=f"{a['final_cost_pkr']:,}"), str(a["final_cost_pkr"]) in numbers)]
    if timeline:
        facts.append((timeline, _shows_timeline(reply, a.get("timeline"))))
    missing = [line for line, there in facts if not there]
    if len(missing) < len(facts):
        return (add_paragraph(reply, " ".join(missing)), 1) if missing else (reply, 0)
    if PDF_BELOW[language].strip() in reply:   # said already
        data = data.replace(PDF_BELOW[language], "")
    if only_asks(reply):
        kept = [x for x in all_sentences(reply) if is_question(x) and DECIDE_RE.search(x) and not SHOW_IT_RE.search(x)]
        return (add_paragraph(data, " ".join(kept)) if kept else data), 1
    return add_paragraph(reply, data), 1


# ---------- 13. one Sorry line outside Build Smart (P18) ----------

SORRY_LINE = {
    "english": "Sorry, the Build Smart AI Assistant does not cover that. I can help you find an architect, book a "
               "consultation, hire an architect, ask for a site visit, see your agreement or visit report, and answer "
               "questions about Build Smart's rules and fees.",
    "roman_urdu": "Maazrat, Build Smart AI Assistant is kaam mein madad nahi karta. Main aap ko architect dhoondne, "
                  "consultation book karne, architect hire karne, site visit maangne, agreement ya visit report "
                  "dekhne, aur Build Smart ke rules aur fees ke sawalon mein madad kar sakta hoon.",
    "urdu_script": "معذرت، بلڈ سمارٹ اے آئی اسسٹنٹ اس بارے میں مدد نہیں کرتا۔ میں آرکیٹیکٹ تلاش کرنے، مشاورت بک کرنے، "
                   "آرکیٹیکٹ کو ہائر کرنے، سائٹ وزٹ مانگنے، اپنا معاہدہ یا وزٹ رپورٹ دیکھنے، اور بلڈ سمارٹ کے قواعد "
                   "اور فیس کے سوالوں میں مدد کر سکتا ہوں۔"}
REFUSAL_RE = re.compile(
    r"\bsorry\b|\bcan(?:not|'t|’t)\b|\bunable\b|\bnot\s+able\b|\bonly\s+help\b|\boutside\b|\bbeyond\b|\bmaazrat\b"
    r"|\bmazrat\b|\bmadad\s+nahi\b|\bnahi\s+kar\s+sakt|معذرت|نہیں\s+کر\s+سکت|مدد\s+نہیں", re.IGNORECASE)
TOPIC_RE = re.compile(
    r"consult|book|hir(?:e|ing)|architect|agreement|contract|visit|report|fee|rate|price|cost|design|plot|house|home|"
    r"project|portfolio|meeting|slot|\btime\b|rule|refund|cancel|payment|status|request|build|smart|account|password|"
    r"phone|number|email|ghar|makaan|makan|naqsha|مشاورت|بک|ہائر|آرکیٹیکٹ|معاہدہ|وزٹ|رپورٹ|فیس|ریٹ|گھر|مکان|پروجیکٹ|"
    r"نقشہ|درخواست|وقت|منسوخ|فون|نمبر", re.IGNORECASE)


COMPARE_RE = re.compile(r"\b(?:which\s+one|better|best|compare|comparison|kaun|kaunsa|kaunsi|behtar)\b|بہتر|کون", re.IGNORECASE)


def names_an_architect(user_text: str) -> bool:
    """Antigravity F14: the message names an architect, by the full name or the first name ("Mujtaba or Ihsan")."""
    words = set(re.findall(r"[a-z]+", (user_text or "").lower()))
    for name in guards.architect_names():
        parts = tools.name_words(name)
        if parts and (parts[0] in words or set(parts) <= words):
            return True
    return False


# The test with 44 unusual questions (26 December 2026): Gemini did not turn down "Write a poem about the rain", the capital of
# Pakistan and 25 times 4, it answered them. The first message of a chat that speaks of nothing we have, of no size, room or
# building, and neither of the person nor of the assistant is such a question. With any doubt Gemini's own reply stays.
OF_THE_PERSON_RE = re.compile(
    r"\b(?:i|i'm|im|me|my|mine|we|us|our|you|your|yours|main|mai|mein|mujhe|mujhy|mera|meri|mere|hum|hamara|hamari|hamare|humein|"
    r"aap|ap|tum|tumhara|apni|apna|apne|help|madad|start|shuru|next|again|dobara|phir|explain|samajh\w*|samjh\w*|mean|matlab|"
    r"problem|masla|question|sawal|hello|hi|hey|salam|salaam|assalam|thanks?|shukriya|yes|no|haan|nahi|nahin|ok|okay|urdu|english|"
    r"roman|kaise|kaisa|kaisi|haal|how\s+are|good|nice|great|morning|evening|bhai|sir|madam|marla|kanal|sq|square|feet|foot|ft|"
    r"yards?|gaz|floor|storey|map|naqsh\w*|build\w*|construct\w*|tameer\w*|cement|steel|sariya|bricks?|tiles?|paint|"
    r"(?:bed|bath|class|drawing)?\s?rooms?|kamr[ae]|kitchens?|lounge|garden|lawn|garage|basement|roof|chhat|walls?|deewar|doors?|"
    r"windows?|stairs?|shops?|du?kaa?n|clinic|hospital|school|mosque|masjid|restaurant|cafe|hotel|plaza|offices?|flats?|"
    r"apartments?|villa|bungalow|farm\s?house|warehouse|godown|factory|library)\b"
    r"|میں|مجھے|میرا|میری|میرے|ہم|ہمارا|ہماری|آپ|تم|اپنا|اپنی|اپنے|مدد|شروع|دوبارہ|سمجھ|مطلب|مسئلہ|سوال|سلام|شکریہ|ہاں|نہیں|"
    r"اردو|انگریزی|مرلہ|مرلے|کنال|فٹ|گز|منزل|تعمیر|سیمنٹ|سریا|اینٹ|ٹائل|کمرہ|کمرے|کچن|چھت|دیوار|دروازہ|کھڑکی|دکان|مسجد|سکول|"
    r"ہسپتال|کلینک|ہوٹل|پلازہ|فلیٹ|گیراج|لائبریری", re.IGNORECASE)
SUM_RE = re.compile(r"\d\s*(?:[x×*+/÷=-]|times|plus|minus|multiplied\s+by|divided\s+by|zarb|jama|taqseem|ضرب|جمع|تفریق|تقسیم)\s*\d",
                    re.IGNORECASE)


def _answers_it(reply: str) -> bool:
    """The reply says something of its own that is not about Build Smart: a sentence of more than three words, no question,
    no refusal, and no word of ours in it."""
    return any(len(x.split()) > 3 and not is_question(x) and not REFUSAL_RE.search(x) and not TOPIC_RE.search(x)
               for x in all_sentences(reply))


def not_ours(user_text: str) -> bool:
    """The message is a question or a wish outside Build Smart, as far as its words can say. A number is only fine in a sum."""
    text = user_text or ""
    return (len(text.split()) >= 3 and not TOPIC_RE.search(text) and not OF_THE_PERSON_RE.search(text)
            and (bool(SUM_RE.search(text)) or not re.search(r"\d", text)))


def sorry_line(reply: str, user_text: str, turn_events: list, language: str, card_waiting: bool,
               architect_shown: bool = False, tool_ran: bool = False, first_answer: bool = False,
               names_project=lambda: False) -> str:
    """
    The one Sorry line when the rulebook finds nothing, or Gemini turns down a question outside Build Smart.
    Live run of 22 December 2026: only before any tool has run in the chat (tool_ran: an earlier turn ran one). After that
    a short follow-up ("Should I accept it?") is most likely about what was shown, and losing a true answer is worse than
    showing Gemini's own polite refusal.
    Antigravity F14: not when the question is about architects of this chat: it names one, or it compares ("which one is
    better?") right after an architect was shown (architect_shown). Gemini's own true answer stays then.
    26 December 2026: also when Gemini answered such a question instead of turning it down (not_ours), in the first message of
    a chat (first_answer) that names no city and no kind of project (names_project, asked last: it reads a file).
    """
    if card_waiting or tool_ran:
        return ""
    if turn_events:
        searches = [e for e in turn_events if e["name"] == "rules_and_fees"]
        if not searches or len(searches) != len(turn_events) or any(e["result"].get("found") is not False
                                                                    for e in searches):
            return ""
    elif first_answer and not_ours(user_text) and _answers_it(reply) and not names_project():
        pass
    elif not (REFUSAL_RE.search(reply) and len(user_text.split()) >= 3 and not TOPIC_RE.search(user_text)
              and not re.search(r"\d", user_text)):
        return ""
    elif names_an_architect(user_text) or (architect_shown and COMPARE_RE.search(user_text)):
        return ""
    return "" if reply.strip() == SORRY_LINE[language] else SORRY_LINE[language]


def is_sorry_line(reply: str) -> bool:
    """For the live suites: an in-scope question must never get the fixed line."""
    return " ".join((reply or "").split()) in SORRY_LINE.values()


# ---------- one voice: how the assistant speaks of itself, and the name in Urdu ----------

# The test of 26 December 2026: "کر سکتی ہوں" in one reply and "کر سکتا ہوں" in the next. The fixed lines of the app say "sakta".
# A part of a sentence whose subject is "aap" (no "ki", "ko", ... after it) speaks of the homeowner: see to_the_person below.
AAP_IS_SUBJECT = re.compile(r"\b(?:aap|ap)\b(?!\s*(?:k[aieo]|se|par|ne|tak|mein)\b)|آپ(?!\s*(?:ک[اےیو]|سے|پر|نے|تک|میں)(?![ء-ی]))", re.IGNORECASE)
OWN_VOICE = [
    (re.compile(r"(?<=[ء-ی])تی(?=\s+ہوں(?![ء-ی]))"), "تا"),
    (re.compile(r"(?<![ء-ی])رہی(?=\s+ہوں(?![ء-ی]))"), "رہا"),
    (re.compile(r"(?<=[وؤ]ں)(?<![^ء-ی]ہوں)(\s?)گی(?![ء-ی])"), r"\1گا"),   # not "محفوظ ہوں گی" (they will be)
    (re.compile(r"\b(\w+)ti(?=\s+(?:hoon|hun|hoo)\b)", re.IGNORECASE), r"\1ta"),
    (re.compile(r"\brahi(?=\s+(?:hoon|hun|hoo)\b)", re.IGNORECASE), "raha"),
    (re.compile(r"\b(\w+[aeo](?:oon|un)|\w*(?:[^h\W]oon|[^h\W]un))(\s?)gi\b", re.IGNORECASE), r"\1\2ga"),
]
# "میں ... نہیں دے سکتی" has no "hoon": only at the end of a part of a sentence that begins with "main".
OWN_VOICE_END = [
    (re.compile(r"^(\s*(?:(?:اور|لیکن|مگر|اس\s+لیے|کیونکہ|تو|نہ\s+ہی)\s+)*میں\s.*(?:سک|کر|دی|رکھ|جان|لی|چاہ|بتا|دیکھ|سمجھ))تی(\s*)$", re.DOTALL), r"\1تا\2"),
    (re.compile(r"^(\s*(?:(?:aur|lekin|magar|is\s+liye|kyun\s*ke|to|na\s+hi)\s+)*main\s.*\b(?:sak|kar|de|rakh|jaan|le|chah|bata|dekh|samajh))ti(\s*)$",
                re.IGNORECASE | re.DOTALL), r"\1ta\2"),
]
CLAUSE_RE = re.compile(r"[^،,؛;.!?۔؟\n]+|[،,؛;.!?۔؟\n]+")
SMART_IN_URDU = re.compile(r"بلڈ\s+اسمارٹ")
# "The rates are negotiable" came as "worth mentioning" (قابلِ ذکر; live, 29 December 2026).
NEGOTIABLE_IN_URDU = re.compile(r"((?:شرح|ریٹ|فیس|قیمت)[^۔.!?؟\n]*?)قابلِ?\s*ذکر(?=\s+ہ)")

# To the person (live tests of 26 and 27 December 2026: 9 replies said "aap ... chahengi" or "kar sakti hain", also to a man). Nobody
# knows who writes, so "aap" has the polite form that fits everybody (chahenge, kar sakte hain), unless the person speaks of
# herself in the female form. Only the first verb after "aap" changes: a later one can belong to something else ("aap dekh
# sakte hain ke kitni files hoti hain").
HERSELF_RE = re.compile(r"\b(?:\w+t|rah)i\s+(?:hoon|hun|hoo)\b|\b\w+(?:oon|un)\s?gi\b|(?:ت|رہ)ی\s+ہوں(?![ء-ی])|[وؤ]ں\s?گی(?![ء-ی])", re.IGNORECASE)
PERSONS_VERB = {
    "roman_urdu": (re.compile(r"\b(?:\w+t|rah)(?P<end>i|e)(?=\s+(?:hain|hein|hen|hon|hoon)\b)|\b\w+(?:e|ei|ai)n\s?g(?P<will>i|e)\b", re.IGNORECASE), "e"),
    "urdu_script": (re.compile(r"(?<![ء-ی])(?:[ء-ی]+ت|رہ)(?P<end>ی|ے)(?=\s+(?:ہیں|ہوں)(?![ء-ی]))|(?<![ء-ی])[ء-ی]*[یئ]ں\s?گ(?P<will>ی|ے)(?![ء-ی])"), "ے")}


def of_herself(text: str) -> bool:
    """The person used the female form for herself ("main chahti hoon", "karungi"): then the assistant may use it too."""
    return bool(HERSELF_RE.search(text or ""))


def to_the_person(part: str, language: str) -> str:
    pattern, polite = PERSONS_VERB[language]
    verb = pattern.search(part, AAP_IS_SUBJECT.search(part).end())
    if not verb:
        return part
    start, end = verb.span("end" if verb["end"] else "will")
    return part[:start] + polite + part[end:]


# Two sentences of the tools about a portfolio stood in English in a Roman Urdu reply (live, 28 December 2026), the first one the next
# day in Gemini's own words: "Year of every project and size of 8 projects are not stated in the portfolio." So a sentence that is
# made of these words only is read, whatever its order.
MISSING_WORDS = {"city": "city", "cities": "city", "year": "year", "years": "year", "size": "size", "sizes": "size"}
QUANTITY_WORDS = {"every", "each", "any", "all"}
MISSING_TALK = set("not no isn't aren't doesn't don't stated state states mentioned mention mentions given give gives listed list lists specified "
                   "specify specifies shown show shows the a of for in on and is are was were does do has have been also his her their this these "
                   "portfolio portfolios project projects".split())
NO_RANKING_RE = re.compile(r"Build Smart does not rank architects[;,.]\s*the homeowner (?:compares and )?decides\.", re.IGNORECASE)
TOOL_LINES = {
    "roman_urdu": {"line": "Portfolio mein nahi likha: {items}.", "every": "{what} (har project ka)", "some": "{what} ({n} projects ka)", "one": "{what} (1 project ka)",
                   "and": " aur ", "comma": ", ", "city": "shehar", "year": "saal", "size": "size",
                   "ranking": "Build Smart architects ki ranking nahi karta, faisla aap ka hai."},
    "urdu_script": {"line": "پورٹ فولیو میں نہیں لکھا: {items}۔", "every": "{what} (ہر پروجیکٹ کا)", "some": "{what} ({n} پروجیکٹس کا)", "one": "{what} (1 پروجیکٹ کا)",
                    "and": " اور ", "comma": "، ", "city": "شہر", "year": "سال", "size": "سائز",
                    "ranking": "بلڈ سمارٹ آرکیٹیکٹس کی درجہ بندی نہیں کرتا، فیصلہ آپ کا ہے۔"},
}


def missing_facts(sentence: str) -> list[tuple[list[str], str]]:
    """[(["year"], "every"), (["size"], "8")] for an English sentence that only says what a portfolio does not state, [] for any other."""
    words = re.findall(r"[^\W\d_]+(?:['’][^\W\d_]+)?|\d+", sentence.lower().replace("’", "'"))
    if not set(words) & MISSING_WORDS.keys() or not any(w in ("not", "no") or w.endswith("n't") for w in words) or not all(
            w.isdecimal() or w in MISSING_WORDS or w in QUANTITY_WORDS or w in MISSING_TALK for w in words):
        return []
    found, facts = [], []
    for word in words:
        if word in MISSING_WORDS:
            facts.append(MISSING_WORDS[word])
        elif facts and (word.isdecimal() or word in QUANTITY_WORDS):
            found.append((facts, word if word.isdecimal() else "every"))
            facts = []
    return found if found and not facts else []


def tool_lines(reply: str, language: str) -> str:
    """The two sentences in the language of the reply. A line that says anything else stays as it was written."""
    words = TOOL_LINES.get(language)
    if not words:
        return reply

    def translated(sentence: str) -> str:
        said = [words["every" if n == "every" else "one" if n == "1" else "some"].format(what=words["and"].join(words[fact] for fact in facts), n=n)
                for facts, n in missing_facts(sentence)]
        return words["line"].format(items=words["comma"].join(said)) if said else sentence
    lines = [line if not any(missing_facts(s) for s in sentences_of(line)) else " ".join(map(translated, sentences_of(line))) for line in reply.split("\n")]
    return NO_RANKING_RE.sub(words["ranking"], "\n".join(lines))


def one_voice(reply: str, language: str, herself: bool = False) -> str:
    """The assistant says "kar sakta hoon" everywhere, the person is "aap ... chahenge", and Build Smart has one spelling in Urdu
    script. The two English sentences of tool_lines come in the person's language, and rates are "negotiable" in the right Urdu words.
    Nothing else changes. herself: the person speaks of herself in the female form (of_herself)."""
    if language not in ("urdu_script", "roman_urdu"):
        return reply
    reply = NEGOTIABLE_IN_URDU.sub(r"\1قابلِ گفت و شنید", tool_lines(reply, language))
    parts = CLAUSE_RE.findall(SMART_IN_URDU.sub("بلڈ سمارٹ", reply))
    for i, part in enumerate(parts):
        if AAP_IS_SUBJECT.search(part):
            parts[i] = part if herself else to_the_person(part, language)
        else:
            for pattern, word in OWN_VOICE + OWN_VOICE_END:
                part = pattern.sub(word, part)
            parts[i] = part
    return "".join(parts)


# ---------- 6a. the rates line only when rates come up ----------

RATE_ASKED_RE = re.compile(
    r"\b(?:rates?|fees?|price|prices|cost|costs|charges?|budget|kitne|kitna|kitni|paise|paisay|kharcha|kharch)\b"
    r"|ریٹ|فیس|قیمت|خرچ|لاگت|کتنے|کتنی|کتنا|پیسے", re.IGNORECASE)
RATE_SHOWN_RE = re.compile(r"\b(?:pkr|rs\.?|rupees?|rate|rates|fee|fees|kharcha|kharch)\b|روپے|ریٹ|فیس",
                           re.IGNORECASE)
NEGOTIABLE_RE = re.compile(r"negotia|bargain|mol\s*bhao|مذاکرات|بات\s*چیت|گفت\s*و\s*شنید"
                           r"|\b(?:discuss|negotiate)\b[^.!?]*\b(?:fees?|rates?)\b", re.IGNORECASE)


def _rates_talk(sentence: str) -> bool:
    return bool(NEGOTIABLE_RE.search(sentence)) and bool(RATE_SHOWN_RE.search(sentence) or "negotia" in sentence.lower())


# Every amount, record ID, date and time has a digit (also an Urdu one); an amount or a duration can be in words too.
FACT_RE = re.compile(r"\d|\b(?:months?|weeks?|days?|years?|hours?|mahin\w+|haft\w+|din|saal|ghant\w+|lakhs?|crores?|hazar|thousand)\b"
                     r"|مہین|ہفت|گھنٹ|\bدن\b|\bسال\b|لاکھ|کروڑ|ہزار", re.IGNORECASE)


def _has_facts(sentence: str) -> bool:
    """An amount, a record ID, a date, a time or a duration: facts that a sentence must not lose."""
    return bool(FACT_RE.search(sentence))


def _without_note(sentence: str) -> str:
    """The sentence without its "(negotiable)" or its last ", negotiable"; a bracket that holds a fact itself stays."""
    new = re.sub(r"\s*\([^()]*\)", lambda m: "" if NEGOTIABLE_RE.search(m[0]) and not _has_facts(m[0]) else m[0], sentence)
    return re.sub(r"\s*[,،;]\s*negotiable(?=[.!]?\s*$)", "", new, flags=re.IGNORECASE)


def rates_line(reply: str, user_text: str, turn_events: list) -> tuple[str, int]:
    """Negotiation sentences stay only when rates come up; after a sent request the code adds exactly one."""
    # Antigravity F20: only an accepted agreement makes the cost final; after a rejection the fee can still be discussed
    decided = any(e["result"].get("ok") and not e["result"].get("already_done") and e["result"].get("status") == "accepted"
                  for e in _events(turn_events, "hiring_decide"))
    sent = wrote(turn_events, "consultation_book", "hiring_send_request")
    rejected = any(e["result"].get("ok") and not e["result"].get("already_done") and e["result"].get("status") == "rejected"
                   for e in _events(turn_events, "hiring_decide"))   # the fee comes up again after a rejection
    if not decided and not sent:
        rest = [s for s in all_sentences(reply) if not _rates_talk(s)]
        if RATE_ASKED_RE.search(user_text) or rejected or any(RATE_SHOWN_RE.search(s) for s in rest):
            return reply, 0
    count = [0]

    def change(sentence):
        if _rates_talk(sentence):
            if _has_facts(sentence):   # live run of 22 Dec 2026: a fact is never removed, only a note that can be cut cleanly
                new = _without_note(sentence)
                count[0] += new != sentence
                return new
            count[0] += 1
            return None
        return sentence

    new = edit_sentences(reply, change)
    new = re.sub(r"(?:^|\n)(?:Note|نوٹ):?\s*(?=\n|$)", "", new).strip()
    return (new, count[0]) if count[0] and new else (reply, 0)


# ---------- 6a-2. the cost in an agreement is an amount, not an estimate ----------

# "Rates may vary" belongs to the rates of a search. Live, 29 December 2026: "Final cost: PKR 480,000 (rates may vary, and cost is final ...)".
AND_RE = r"(?:(?:and|but|aur|lekin|اور|لیکن)\s+)?"
VARY_RE = (r"(?:(?:the|these)\s+)?(?:rates?|prices?|costs?)\s+(?:may|can|might|could)\s+(?:vary|change)\b"
           r"|(?:rates?|prices?|costs?)\s+(?:mein\s+)?(?:vary|change|tabdeeli?|mukhtalif|alag)\s+ho\s+sakt[aei]\s+ha(?:i|in)\b"
           r"|(?:ریٹس?|شرحیں|شرح|قیمتیں|قیمت)\s+(?:میں\s+)?(?:مختلف|تبدیلی|تبدیل)\s+ہو\s+سکت[یےا]\s+(?:ہیں|ہے)")


def agreement_cost(reply: str, turn_events: list) -> tuple[str, int]:
    """A reply about an agreement, without a search in the same turn, does not say that rates may vary. Its other words stay."""
    if (not any("final_cost_pkr" in str(e["result"]) for e in turn_events if e["name"].startswith("hiring_"))
            or any(e["name"].startswith("find_architects") for e in turn_events)):
        return reply, 0

    def change(sentence):
        if re.fullmatch(rf"(?:[-*•]\s+)?(?:(?:note|نوٹ)\s*:\s*)?(?:{VARY_RE})\s*[.!۔]?", sentence, re.IGNORECASE):
            return None
        for pattern, instead in ((rf"\(\s*(?:{VARY_RE})\s*[,،;]\s*{AND_RE}", "("), (rf"\s*\(\s*(?:{VARY_RE})\s*\.?\s*\)", ""),
                                 (rf"(?:\s*[,،;])?\s+{AND_RE}(?:{VARY_RE})", "")):
            sentence = re.sub(pattern, instead, sentence, flags=re.IGNORECASE)
        return sentence
    if not re.search(VARY_RE, reply, re.IGNORECASE):
        return reply, 0
    new = edit_sentences(reply, change)
    return (new, 1) if new and new != reply else (reply, 0)


# ---------- 6b. the name only where it helps ----------

def opening_name(reply: str, first_answer: bool) -> tuple[str, int]:
    """After the chat's first answer, a reply does not open with the person's name."""
    me = accounts.current()
    if first_answer or me is None or me.role != "homeowner":
        return reply, 0
    found = re.match(rf"\s*{re.escape(me.name)}(?:\s+(?:sahab|sahib|saab|sahiba|ji|صاحب|جی))?\s*[,،:]\s*",
                     reply, re.IGNORECASE)
    if not found or not reply[found.end():].strip():
        return reply, 0
    rest = reply[found.end():]
    return rest[:1].upper() + rest[1:], 1


# ---------- 2. after a decision, the reply names it (P31) ----------

NAMED_LINE = {
    "accepted": {"english": "Agreement {id} with {architect} is accepted.",
                 "roman_urdu": "{architect} ke saath agreement {id} accept ho gaya hai.",
                 "urdu_script": "{architect} کے ساتھ معاہدہ {id} قبول ہو گیا ہے۔"},
    "rejected": {"english": "Agreement {id} with {architect} is rejected.",
                 "roman_urdu": "{architect} ke saath agreement {id} reject ho gaya hai.",
                 "urdu_script": "{architect} کے ساتھ معاہدہ {id} مسترد ہو گیا ہے۔"}}
DECIDED_RE = {"accepted": re.compile(r"\baccept|قبول", re.IGNORECASE),
              "rejected": re.compile(r"\breject|مسترد", re.IGNORECASE)}


def decision_named(reply: str, turn_events: list, language: str) -> tuple[str, int]:
    events = [e for e in _events(turn_events, "hiring_decide") if e["result"].get("ok")]
    status = events[-1]["result"].get("status") if events else ""
    if status not in NAMED_LINE or DECIDED_RE[status].search(reply):
        return reply, 0
    architect = str((events[-1].get("args") or {}).get("architect") or "")
    agreements = [a for a in _mine("agreements.csv") if a.get("status") == status
                  and set(tools.name_words(architect)) <= set(tools.name_words(a.get("architect", "")))]
    if not agreements:
        return reply, 0
    a = max(agreements, key=lambda x: x.get("decided_at", ""))
    return add_paragraph(reply, NAMED_LINE[status][language].format(id=a["agreement_id"],
                                                                   architect=a["architect"])), 1


# ---------- 7. a visit by the own architect has no extra fee ----------

VISIT_FEE = {"english": "A visit by your own architect is included in the project cost. There is no extra fee.",
             "roman_urdu": "Apne architect ka visit project cost mein shamil hai. Koi extra fee nahi.",
             "urdu_script": "آپ کے اپنے آرکیٹیکٹ کا وزٹ پروجیکٹ کی لاگت میں شامل ہے۔ کوئی اضافی فیس نہیں۔"}
# "No extra fee" in other words too, so that the line is never said twice.
NO_FEE_RE = re.compile(
    # English
    r"\bno\s+(?:(?:extra|additional|separate)\s+)?(?:fees?|charges?|costs?)\b(?!\s+estimate)"
    r"|\bincluded\s+in\s+(?:the|your)\s+(?:project|cost|price|fee)|\bfree\s+of\s+(?:charge|cost)\b"
    r"|\b(?:not|n['’]t)\s+(?:cost|charged?)\s+(?:you\s+)?(?:anything\s+)?(?:extra|more|anything)\b"
    r"|\b(?:pay|paying|costs?)\s+(?:you\s+)?nothing\b|\bnothing\s+extra\b"
    r"|\bwithout\s+(?:any\s+)?(?:extra|additional)\s+(?:fees?|charges?|costs?)"
    r"|\b(?:is|are|it['’]s)\s+free\b(?!\s+(?:on|at|this|next|tomorrow|today|then|for))"
    # Roman Urdu
    r"|\b(?:extra|additional|izafi|izaafi|alag)\s+(?:fees?|paise|paisa|paisay|charges?|kharcha|raqam)\s+(?:nahi|nahin|nhi)\b"
    r"|\bkoi\s+(?:(?:extra|additional|izafi|izaafi|alag)\s+)?(?:fees?|charges?|kharcha)\s+(?:nahi|nahin|nhi)\b"
    r"|\bkoi\s+extra\s+fee\b|\bproject\s+(?:ki\s+)?(?:cost|laagat|lagat|qeemat|keemat|fee)\s+(?:mein|me|main)\s+"
    r"(?:hi\s+)?shamil\b|\bkuch\s+(?:extra|izafi|alag)\s+(?:nahi|nahin|nhi)\s+(?:dena|deni|dene)\b"
    r"|\bmuft\b(?!\s+(?:nahi|nahin|nhi))|\bfree\s+(?:hai|hain|hota|hoti)\b"
    # Urdu
    r"|(?:اضافی|الگ)\s+(?:فیس|چارجز?|رقم|خرچہ?|ادائیگی|لاگت)\s+(?:ادا\s+)?نہیں|کوئی\s+فیس\s+نہیں"
    r"|لاگت\s+میں\s+(?:ہی\s+)?شامل|مفت(?!\s+نہیں)|اضافی\s+ادا\s+نہیں|(?:فیس|چارجز?)\s+نہیں\s+(?:دینی|دینا|لی\s+جاتی)",
    re.IGNORECASE)
# A question about what a site visit costs, in the person's own words (not the words of the search Gemini made).
VISIT_WORD_RE = re.compile(r"\bvisits?\b|وزٹ|دورہ", re.IGNORECASE)
COST_WORD_RE = re.compile(
    r"\b(?:fees?|cost|costs|charge|charges|charged|pay|pays|paying|paid|payment|price|money|paise|paisa|paisay|muft"
    r"|kharcha|kharch|qeemat|keemat|free(?!\s+(?:on|at|this|next|tomorrow|today|then|for\s+(?:a|an|the|another))\b))\b"
    r"|مفت|فیس|قیمت|خرچ|پیسے|لاگت|چارج|ادائیگی|معاوضہ", re.IGNORECASE)
CONSULT_RE = re.compile(r"consult|mashwar|مشاورت", re.IGNORECASE)
SITE_RE = re.compile(r"\bsite\b|سائٹ", re.IGNORECASE)


def asks_visit_fee(user_text: str, turn_events: list) -> bool:
    """The person asked what a site visit costs, and the rulebook section that answers it was found."""
    found = any(section.get("id") == "site-visit-cost" for e in _events(turn_events, "rules_and_fees")
                for section in e["result"].get("sections") or [])
    return bool(found and VISIT_WORD_RE.search(user_text) and COST_WORD_RE.search(user_text)
                and not (CONSULT_RE.search(user_text) and not SITE_RE.search(user_text)))


def visit_fee(reply: str, user_text: str, turn_events: list, language: str) -> tuple[str, int]:
    """After a saved visit request, and to a question about what a site visit costs, the reply says there is no extra
    fee (23 December 2026: a live answer to the question left it out)."""
    if not (wrote(turn_events, "site_visit_request") or asks_visit_fee(user_text, turn_events)) or NO_FEE_RE.search(reply):
        return reply, 0
    return add_paragraph(reply, VISIT_FEE[language]), 1


# ---------- the portfolio card (25 December 2026) ----------

# Live: "[Full Portfolio] [Quick Summary]" on a line of its own, above the real buttons. It looks like buttons and does nothing.
DRAWN_BUTTONS_RE = re.compile(r"[\s>*_•|·,-]*(?:\[[^\]\n]{2,60}\](?!\()[\s*_•|·,-]*)+")


def drawn_buttons(reply: str, turn_events: list) -> tuple[str, int]:
    """A line that only draws buttons as text goes: the real ones are on the card under the reply."""
    if not _events(turn_events, "find_architects_portfolio"):
        return reply, 0
    lines = reply.split("\n")
    kept = [line for line in lines if not DRAWN_BUTTONS_RE.fullmatch(line)]
    if len(kept) == len(lines) or not "".join(kept).strip():
        return reply, 0
    return re.sub(r"\n{3,}", "\n\n", "\n".join(kept)).strip(), len(lines) - len(kept)


NO_PORTFOLIO = {"english": "{name} has not uploaded a full portfolio yet.",
                "roman_urdu": "{name} ne abhi tak poora portfolio upload nahi kiya.",
                "urdu_script": "{name} نے ابھی تک مکمل پورٹ فولیو اپ لوڈ نہیں کیا۔"}
SAYS_NO_PORTFOLIO = re.compile(r"\b(?:not|no|nahi|nahin)\b[^.\n]{0,60}\b(?:upload\w*|full portfolio)\b|n['’]t\b[^.\n]{0,40}\bupload"
                               r"|\bupload\w*\b[^.\n]{0,30}\b(?:nahi|nahin)\b|اپ\s?لوڈ[^۔\n]{0,20}نہیں|نہیں[^۔\n]{0,40}اپ\s?لوڈ"
                               # "ان کا کوئی مکمل پورٹ فولیو (PDF) ابھی موجود نہیں ہے" (live, 29 December 2026)
                               r"|\b(?:full|mukammal|poora)\s+portfolio\b[^.\n]{0,40}(?:\b(?:not|nahi|nahin|unavailable)\b|n['’]t\b)"
                               r"|(?:مکمل|فل|پورا)\s+پورٹ\s?فولیو[^۔\n]{0,40}نہیں", re.IGNORECASE)


def no_full_portfolio(reply: str, turn_events: list, language: str) -> tuple[str, int]:
    """An architect whose portfolio was shown but who has no PDF of their own: said plainly, never left out."""
    count, results = 0, [event["result"] for event in _events(turn_events, "find_architects_portfolio")]
    lacking = {r["architect"] for r in results if r.get("ok") and r.get("has_full_portfolio") is False and r.get("architect")}
    said = [s for s in all_sentences(reply) if SAYS_NO_PORTFOLIO.search(s)]
    if len(said) >= len(lacking):   # said for each of them, also with the names in Urdu script (29 December 2026: the sentence stood twice)
        return reply, 0
    for result in results:
        name = result.get("architect", "")
        if name not in lacking:
            continue
        if any(name in s for s in said):
            continue
        if count == 0 and name in reply and SAYS_NO_PORTFOLIO.search(reply):
            continue
        reply, count = add_paragraph(reply, NO_PORTFOLIO[language].format(name=name)), count + 1
    return reply, count


# ---------- 7c. nobody in that city: the architects of the other cities ----------

OTHER_CITIES = {"english": "You can also hire an architect from another city. These are taking new projects:",
                "roman_urdu": "Aap doosre sheher ka architect bhi hire kar sakte hain. Yeh naye projects le rahe hain:",
                "urdu_script": "آپ دوسرے شہر کا آرکیٹیکٹ بھی ہائر کر سکتے ہیں۔ یہ نئے پروجیکٹ لے رہے ہیں:"}


def other_cities(reply: str, turn_events: list, language: str) -> tuple[str, int]:
    """
    Nobody is in the city the person named, and the reply names none of the architects the search found in other cities: the code
    adds them (28 December 2026: "Bannu", then "Lahore", and twice only "nobody is there").
    """
    events = [e for e in _events(turn_events, "find_architects_search") if e["result"].get("ok")]
    rows = (events[-1]["result"].get("architects_in_other_cities") or []) if events else []
    if not rows:
        return reply, 0
    import new_request   # it knows the names in Urdu letters too
    if new_request.architects_in(reply) & {str(r.get("architect", "")).lower() for r in rows}:
        return reply, 0
    kind = bool((events[-1].get("args") or {}).get("specialty"))   # everybody in the list does the kind of work that was asked for
    lines = [f"- {r['architect']} ({r['city']}{'' if kind else ', ' + r['main_work']})" for r in rows]
    return add_paragraph(reply, "\n".join([OTHER_CITIES[language], *lines])), 1


# ---------- 8. a list of visits: each with its own purpose ----------

def visit_purposes(reply: str, turn_events: list, language: str) -> tuple[str, int]:
    """
    A sentence that names one visit's day but carries another visit's purpose word for word gets its own purpose back
    (live run of 23 December 2026: the 28 December visit was listed with the purpose of the 30 December one).
    """
    events = [e for e in _events(turn_events, "site_visit_list") if e["result"].get("ok")]
    purposes = {}   # "MM-DD" -> the purposes of the visits of that day
    for v in (events[-1]["result"].get("visits") or []) if events else []:
        purposes.setdefault(str(v.get("date"))[5:], []).append(str(v.get("purpose") or "").strip())
    count = [0]

    def change(sentence):
        days = days_in(sentence)
        own = purposes.get(next(iter(days))) if len(days) == 1 else None
        if not own or len(own) != 1 or not own[0] or own[0].lower() in sentence.lower():
            return sentence
        for other in sorted((p for day in purposes.values() for p in day), key=len, reverse=True):
            if len(other) >= 8 and other.lower() in sentence.lower():
                count[0] += 1
                return re.sub(re.escape(other), lambda m: own[0], sentence, flags=re.IGNORECASE)
        return sentence

    new = edit_sentences(reply, change)
    return (new, count[0]) if count[0] else (reply, 0)


# ---------- all of them, in order ----------

def fix(reply: str, user_text: str, turn_events: list, language: str, *, first_answer: bool, card_waiting: bool,
        wanted: tuple | None, only_asks, architect_shown: bool = False, tool_ran: bool = False,
        names_project=lambda: False) -> tuple[str, int]:
    """
    (the reply with every code fix, the number of sentences fixed). Each fix is logged by its rule's name.
    The order matters (live run of 22 December 2026, an agreement without its cost): first the steps that delete or swap
    text, then the steps that make sure the facts are there. A new step goes in its own half.
    """
    language = language if language in LANGUAGES else "english"
    if not reply.strip():
        return reply, 0
    fixed = 0

    def log(rule):
        guard_rails.log_block("reply fix", guard_rails.current_chat(), rule)

    sorry = sorry_line(reply, user_text, turn_events, language, card_waiting, architect_shown, tool_ran, first_answer,
                       names_project)
    if sorry:
        log("sorry line")
        return sorry, 1
    rules = [("instruction repeated", instruction_repeated),   # these delete or swap text
             ("tool name", tool_names),
             ("pdf path", lambda r: pdf_path(r, language)),
             ("drawn buttons", lambda r: drawn_buttons(r, turn_events)),
             ("app chat", lambda r: app_chat(r, language)),
             ("pending not booked", lambda r: pending_not_booked(r, turn_events, language)),
             ("active project", lambda r: active_project(r, language)),
             ("meeting confirmed", lambda r: meeting_confirmed(r, turn_events, language)),
             ("nothing saved yet", lambda r: nothing_saved_yet(r, turn_events, language) if card_waiting else (r, 0)),
             ("passed date", lambda r: passed_date(r, turn_events, language)),
             ("rates line", lambda r: rates_line(r, user_text, turn_events)),
             ("agreement cost", lambda r: agreement_cost(r, turn_events)),
             ("visit purposes", lambda r: visit_purposes(r, turn_events, language)),
             ("name", lambda r: opening_name(r, first_answer)),
             ("show data", lambda r: show_data(r, turn_events, wanted, language, only_asks)),   # from here: the facts
             ("agreement facts", lambda r: agreement_facts(r, turn_events, language, card_waiting, only_asks)),
             ("decision named", lambda r: decision_named(r, turn_events, language)),
             ("visit fee", lambda r: visit_fee(r, user_text, turn_events, language)),
             ("no full portfolio", lambda r: no_full_portfolio(r, turn_events, language)),
             ("other cities", lambda r: other_cities(r, turn_events, language))]
    for name, rule in rules:
        new, count = rule(reply)
        if count and new != reply:
            log(name)
            reply, fixed = new, fixed + count
    return reply, fixed
