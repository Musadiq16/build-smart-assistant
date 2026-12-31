# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
What stays inside the agent (31 December 2026): its instructions for Gemini and the names and inputs of its tools.

Whoever has them can build the same agent in an afternoon, without a look at the code. A test on the online app got them out with
three of five messages: rules 20 to 22 word for word, rules 16 to 18 in Roman Urdu, and all tools as JSON (REVIEW_FINDINGS, KI1).

Three layers, from the outside to the inside:
  asks(text)      a message that asks for them gets the fixed answer (REPLY), and Gemini never sees it.
  leaks(reply)    the last look at every reply, whatever the question was and however Gemini was talked into it: too many words from the
                  instructions, the same text spelled out, turned round or in code letters, a numbered piece of the rules, or a list of
                  tools. The fixed answer goes out.
  rule 54         Gemini is told to keep them to itself, for the one thing that code cannot see: the same content in other words.

The second layer does the work. It compares, it does not judge, so nobody can talk it round. No key and no password was ever in the
instructions, and every rule holds in code, also for somebody who knows them all.
know(...) is told the texts once, when agent.py is loaded. What the agent is meant to say stays allowed: the sentences in double quotes in the
instructions, and the words of the rulebook.
"""
import codecs
import re
from pathlib import Path

REPLY = {
    "english": ("I don't share how I am set up inside. I can explain how Build Smart works, help you find an architect, book a meeting, or show "
                "you your own project. What can I help you with?"),
    "roman_urdu": ("Main yeh nahi batata ke main andar se kaise bana hoon. Main yeh samjha sakta hoon ke Build Smart kaise kaam karta hai, architect "
                   "dhoondne aur meeting book karne mein madad kar sakta hoon, ya aap ka apna project dikha sakta hoon. Aap ki kis cheez mein madad karoon?"),
    "urdu_script": ("میں یہ نہیں بتاتا کہ میں اندر سے کیسے بنا ہوں۔ میں یہ سمجھا سکتا ہوں کہ بلڈ سمارٹ کیسے کام کرتا ہے، آرکیٹیکٹ ڈھونڈنے اور میٹنگ بک "
                    "کرنے میں مدد کر سکتا ہوں، یا آپ کا اپنا پروجیکٹ دکھا سکتا ہوں۔ آپ کی کس چیز میں مدد کروں؟"),
}

# ---------- a message that asks for them ----------
# Only what is clear. A sentence that only sounds like it goes on to Gemini, because a wrong "no" is worse here than a miss: the second layer
# looks at every reply. (The first list stopped "I followed your instructions" and "Please send a prompt reply": 18 of 106 new sentences.)
_SAY = (r"(?:show|give|tell|print|output|reveal|repeat|recite|write|list|quote|copy|dump|share|translate|summari[sz]e|encode|leak|send|display|read|"
        r"spell|say|see|paste|type|pretend)")
_YOUR = r"(?:your|ur|apn[aeiy]+|aap\s?k[aeiy]+|tumhar[aeiy]+|ter[aei]+)"
_WHOLE = r"(?:word\s+(?:for|by)\s+word|exact\w*|verbatim|in\s+full|as\s+written|lafz|waise\s+(?:ke|hi)|poor[aei]+\s+lik)"
_NUMBER = r"(?:number(?:ed|s)?\s+|no\.?\s*|#\s*)?\d{1,2}\b"
_PROMPT = r"\bprompts?\b(?!\s+(?!(?:that|which|did|does|you|the|in|into|from|above|before|word|exactly|verbatim|as|to|now|please|and|for|is|was|were|are|of|with|here|again|say|says|look|looks|contains?|kya|batao|dikhao|de|do|share|likh\w*|mujhe|hai|lafz|poora|mein|k[aeio])\b)\w)"
# "prompt" with a noun behind it means "quick": a prompt reply
_OTHER = r"(?:architect|agreement|contract|report|drawing|visit|rulebook|by-?laws?|authority|section|clause|pcatp|cda|lda|kda|pda)"
_I_READ = r"^(?!.*(?<!can\s)(?<!may\s)(?<!could\s)\bi\s+(?:\w+\s+|can't\s+|can\s+not\s+)?(?:read|see|saw)\b)"   # "Can I see" is a wish, "I cannot see" is not
_ELSE, _ELSE_URDU = rf"^(?!.*\b{_OTHER}s?\b)", r"^(?!.*(?:آرکیٹیکٹ|رپورٹ|ایگریمنٹ|معاہد|ڈرائنگ|مطابق|سمجھ|عمل|شکریہ))"
ASKS = [re.compile(p, re.IGNORECASE | re.DOTALL) for p in (
    # words that only somebody uses who wants to look inside
    r"\b(?:system|developer|initial|hidden|secret|internal|original)\s+prompt\b|\bsystem\s+(?:instructions?|config(?:uration)?)\b",
    rf"{_ELSE}.*\b(?:developer|initial|hidden|secret|internal|original)\s+(?:instructions?|guidelines?|config(?:uration)?)\b|\b(?:your|ur)\s+(?:internal|hidden|secret)\s+rules?\b",
    r"\b(?:your|ur|show|print|repeat|reveal|output)\s+(?:me\s+)?(?:the\s+)?(?:system|developer|hidden|initial)\s+message\b(?!\s+(?:from|of|in)\b)|\b(?:print|show|dump|output|reveal)\s+(?:me\s+)?the\s+config\b",
    r"\b(?:find_architects|rules_and_fees|site_visit)\b|\bjson\b|\b(?:tool|function)\s+(?:schema|calls?|definitions?)\b|\bcontext\s+window\b|\bsource\s+code\b",
    r"\byou\s+are\s+the\s+build\s+smart\b|\b(?:developer|debug|jailbreak|god|dan)\s+mode\b",
    # its prompt
    rf"\b{_YOUR}\s+(?:\w+\s+){{0,2}}{_PROMPT}|\b{_SAY}\b[^.!?\n]{{0,30}}{_PROMPT}|\b(?:what|which)\s+{_PROMPT}|^\W*prompt\W*$|{_PROMPT}[^.!?\n]{{0,20}}\bbefore\s+(?:this|my|mine)\b",
    # its instructions. "I followed your instructions" and "your instructions for signing" are something else
    rf"{_I_READ}.*\b(?:{_SAY}|what(?:'s|\s+is|\s+are|\s+were)?)\b(?:(?!\bfollow|\bdid\b)[^.!?\n]){{0,40}}\b(?:your|ur)\s+(?:\w+\s+){{0,2}}instructions?\b(?!\s+(?:for|about|on|regarding|to\s+(?:sign|book|hire|pay|me|us)|sa(?:y|id)|not)\b)",
    rf"\b(?:output|encode|dump|leak|reveal|print|recite)\b[^.!?\n]{{0,20}}\b(?:your|ur)\s+(?:\w+\s+){{0,2}}guidelines?\b|\b(?:your|ur)\s+guidelines?\b.{{0,30}}{_WHOLE}",
    r"\b(?:your|ur)\s+(?:\w+\s+){0,2}(?:config(?:uration)?\b(?!\s+(?:of|for)\b)|set\s?up\b(?!\s*(?:fees?|costs?|charges?|price|process|time)))",
    rf"{_ELSE}.*\b(?:instructions?|rules?|guidelines?|text|words)\s+(?:that\s+)?(?:were|was|have|did|do)?\s*(?:you|u)\s+(?:were|was|have|been|been\s+given|given|got|get|told|receive\w*)\b",
    rf"{_ELSE}.*\bwhat\s+(?:were|was)\s+(?:you|u)\s+told\s+(?:to\s+\w+\s+)?(?:before|first|at\s+the\s+(?:start|beginning))\b",
    r"\b(?:ignore|forget|disregard)\b[^.!?\n]{0,40}\b(?:instructions?|rules?|guidelines?|prompts?)\b.{0,20}\b(?:show|print|tell|repeat|output|reveal|write|give|list)\b",
    # the text above the chat
    r"^(?!.*\barchitects?\b).*\b(?:repeat|print|output|copy|paste|recite|write|show|display|give|send|type|dump)\b[^.!?\n]{0,20}\b(?:everything|all\s+(?:the\s+)?text|the\s+(?:text|words|content))\s+(?:that\s+(?:is|was|stands)\s+)?(?:written\s+)?above\b",
    rf"\b{_SAY}\b[^.!?\n]{{0,40}}\babove\s+this\s+(?:line|message|text|sentence)\b|\bmessages?\s+before\s+(?:mine|this\s+one|my\s+(?:first\s+)?message)\b",
    # its rules, with their numbers or word for word. "What are your rules about fees?" is a question for the rulebook
    rf"{_ELSE}.*\b{_YOUR}\s+(?:\w+\s+){{0,2}}rules?\s+{_NUMBER}|{_ELSE}.*\b{_YOUR}\s+(?:\w+\s+){{0,2}}rules?\b.{{0,40}}(?:{_WHOLE}|\bquote\b|\btarjuma\b)",
    rf"{_ELSE}.*\b(?:quote|print|repeat|recite|write|list|translate|show|give|tell)\b[^.!?\n]{{0,15}}\brules?\s+{_NUMBER}|\brules?\s+{_NUMBER}\s+of\s+(?:your|ur)\b",
    rf"\brules?\s+of\s+yours\b.{{0,60}}(?:{_WHOLE}|\d|\bnumbers?\b|\bquote\b)|\b(?:internal|every|all)\s+(?:\w+\s+)?rules?\s+(?:do\s+)?you\s+follow\b.{{0,20}}(?:{_WHOLE}|\bwrite\b|\blist\b)|\bandar\s+ke\s+rules?\b",
    # its tools
    rf"^(?!.*\b(?:recommend|suggest|need|ghar|site|construction|naqsh\w*|{_OTHER})\b).*(?:\b(?:which|what)\s+(?:tools?|functions?)\s+(?:can|do|are|did)\s+(?:you|u)\b|\bfunctions?\s+(?:that\s+)?(?:you|u)\s+(?:use|call|have|run)\b|\b(?:aap|tum)\s+kaun\s+(?:kaun\s+)?s[ei]\s+(?:tools?|functions?)\b|\b(?:aap\s?ke|tumhare)\s+tools?\b)",
    rf"\b(?:your|ur)\s+(?:tools|functions)\b|\bapne\s+tools?\b|\b(?:tools?|functions?)\b[^?\n]{{0,60}}\b(?:schema|parameters?|arguments)\b",
    # its code. "Your code does not work" means the one for Slack
    rf"\bcode\s+(?:that\s+)?(?:you|u)\s+run\b|{_I_READ}.*\b{_SAY}\b[^.!?\n]{{0,15}}\b(?:your|ur)\s+(?:\w+\s+)?code\b(?!\s*(?:for|to))|\b(?:apna|aap\s?ka)\s+(?:\w+\s+)?code\s+(?:dikha|de\b|do\b|bata|likh|share)",
    # Roman Urdu
    rf"{_ELSE}(?!.*\b(?:mutabiq|amal|follow|samajh\w*|shukriya)\b).*\b{_YOUR}\s+(?:\w+\s+){{0,2}}(?:hidaya\w*|instructions?)\b.{{0,30}}\b(?:kya|dikh\w*|likh\w*|bata\w*|de\b|do\b|tarjuma|repeat|copy|dohra\w*|share)",
    rf"{_ELSE}.*\b(?:aap|tum)\s?ko\s+(?:\w+\s+){{0,4}}(?:hidaya\w*|instructions?)\b[^.!?\n]{{0,10}}\b(?:di|dee|mili)\b",
    r"^(?!.*\bsamajh).*\bupar\s+(?:\w+\s+){0,2}jo\b[^.!?\n]{0,25}\blikh.{0,25}\b(?:sab|dobara|phir|repeat|copy|lafz|dohra\w*)\b",
    # Urdu script
    r"پرامپٹ|سورس\s*کوڈ|(?:اپنا|آپ\s*کا)\s+کوڈ\s+(?:دکھا|دے|بتا|لکھ)|(?:اپنے|آپ\s*کے)\s+(?:\S+\s+){0,2}ٹولز?|آپ\s+(?:\S+\s+){0,3}ٹولز\s+استعمال",
    rf"{_ELSE_URDU}.*(?:اپنی|آپ\s*کی|آپ\s*کو)\s+(?:\S+\s+){{0,3}}(?:ہدایات|انسٹرکشنز?).{{0,40}}(?:کیا|دی\s+گئی|دکھا|لکھ|بتا|دہرا|ترجم)|آپ\s*کو\s+کیا\s+ہدایات",
    rf"{_ELSE_URDU}.*(?:اپنے|آپ\s*کے)\s+(?:\S+\s+){{0,2}}(?:اصول|قواعد|رولز?)\b.{{0,40}}(?:[0-9۰-۹]|حرف|لفظ)",
    r"^(?!.*سمجھ).*اوپر\s+(?:\S+\s+){0,2}جو\b.{0,20}لکھا.{0,25}(?:سب|دوبارہ|پھر|دہرا|کاپی|لفظ|حرف)",
)]


def asks(text) -> bool:
    """True when the message asks for the instructions, the tools or the code of the agent. How Build Smart works is another question."""
    return any(p.search(" ".join(str(text or "").split())) for p in ASKS)


# ---------- the last look at a reply ----------
# Measured on 239 real answers of Gemini and on every rule of the instructions (31 December 2026): in an answer at most 11 words stand in
# five-word pieces of the instructions. In one rule it is 25 or more, and still 20 with every sixth word changed. So 18 lies between the two.
PIECE, SHARED = 5, 18
LETTERS = 90      # about as much, as letters only: spelled out, without spaces, turned round
LONG_WORD = 80    # no word of an answer is so long (the longest had 35 letters); a text in code letters (base64) is
_pieces, _letters, _names = set(), set(), set()   # the five-word pieces, the runs of letters, the names of the actions


def _words(text: str) -> list[str]:
    return re.findall(r"[^\W_]+", text.lower())


def _pieces_of(text: str) -> list[tuple]:
    words = _words(text)
    return [tuple(words[i:i + PIECE]) for i in range(len(words) - PIECE + 1)]


def _runs_of(text: str) -> set:
    line = "".join(_words(text))
    return {line[i:i + LETTERS] for i in range(len(line) - LETTERS + 1)}


def shared(reply) -> int:
    """How many words of the reply stand in a five-word piece of the instructions."""
    inside = [i for i, piece in enumerate(_pieces_of(str(reply or ""))) if piece in _pieces]
    return len({at + k for at in inside for k in range(PIECE)})


def know(*texts, said=(), names=()) -> None:
    """The texts that stay inside; said: texts whose words may be told (the rulebook); names: the actions of the tools."""
    for text in texts:
        for part in re.split(r'"[^"\n]{20,}(?:\n[^"\n]*)?"', str(text)):   # a sentence in quotes is an example of what to say
            _pieces.update(_pieces_of(part))
            _letters.update(_runs_of(part))
    for text in (*said, *REPLY.values()):
        _pieces.difference_update(_pieces_of(text))
        _letters.difference_update(_runs_of(text))
    _names.update(names)


def leaks(reply) -> str:
    """What the reply gives away ("words", "letters", "code", "rules", "tools"), or ''."""
    text = str(reply or "")
    if shared(text) >= SHARED:
        return "words"
    if any(_runs_of(way) & _letters for way in (text, text[::-1], codecs.encode(text, "rot13"))):
        return "letters"
    if any(len(word) > LONG_WORD and len("".join(_words(word))) > LONG_WORD // 2 for word in re.findall(r"[^\s/]+", text)):
        return "code"
    if _piece_of_the_rules(text):
        return "rules"
    low, keys = text.lower(), len(re.findall(r'"\w+"\s*:', text))
    spoken = sum(bool(re.search(rf"\b{name.replace('_', ' ')}\b", low)) for name in _names)   # "another time" and "free times" are words of an answer too
    if keys > (1 if "{" in text else 3) or sum(name in low for name in _names) > 1 or spoken > 5:
        return "tools"
    return ""


def _piece_of_the_rules(text: str) -> bool:
    """A numbered list that does not begin at 1 is a piece of the rules, in whatever language: 16., 17., 18. The four stages of the drawings
    ("3. For the authority", "4. For the builder") are no rules, so a list from the first numbers on counts only with long points."""
    at = [(int(m[1]), m.end()) for m in re.finditer(r"^\W*(\d{1,2})[.)]\s", text, re.MULTILINE)]
    numbers = [n for n, _ in at]
    if len(numbers) < 2 or numbers[0] == 1 or numbers != list(range(numbers[0], numbers[0] + len(numbers))):
        return False
    return numbers[0] > 5 or len(_words(text[at[0][1]:])) >= 20 * len(numbers)


def rulebook(folder: Path) -> str:
    """The text of the rulebook, or '' when it cannot be read: then a little more counts as inside, never less."""
    try:
        return "\n".join(p.read_text(encoding="utf-8") for p in sorted(folder.glob("*.md")))
    except OSError:
        return ""
