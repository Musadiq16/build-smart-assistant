# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
"What is the status of my project?": one answer from all of a homeowner's records (30 December 2026). No Streamlit here, no Gemini.

Before this, Gemini chose which lists it looked at, so the answer hung on the words of the question: once it was only "active since 29 November",
once everything was in it. Now a question about the status as a whole is one step (hiring, action status), and the code writes the answer.

    asks(text)                  the message asks how far everything is, in the three languages. "Show my agreement" is another step
    show(architect)             the step: every way this person is on, the furthest first: its steps, its health, and whose turn it is
    line(event, language)       the sentence above the card
    card(result, language)      the parts of the card for the screen (status_ui.py)
    in_words(result, language)  the same as text, for Slack and the terminal

What it says and what it does not:
  - The steps are counted ("4 of 5"), never given as one percentage of the project: the steps are not equally long. How much of the building work is
    done is a line of its own, and only from the architect's newest report, with its day.
  - The health comes from fixed rules (health), never from Gemini, and always with its reason. "Late" is what the admin panel calls late (waiting.py).
  - "Nothing is booked yet", never "you have not looked for an architect": who only looked around has no record of it.
"""
import re

import accounts
import drawings
import friendly_time
import project_steps
import tools
import updates
import waiting
from project_steps import LANGUAGES
from tools import order

READ, CALL = "hiring_status", ("hiring", "status")
SCREEN = "for_the_screen"   # the part of the result that only the card needs; Gemini does not get it (agent.py)
OTHERS, OTHER_DAYS = 3, 30   # of the other ways: at most three, and one that was stopped only for a month
STAGES = len(drawings.STAGES)
KEPT = ("architect", "date", "time", "new_date", "new_time", "confirmed_at", "final_cost_pkr", "timeline", "agreement_id", "visit_id")   # of a row, what a line needs

# ---------- the question ----------
PROJECT = r"(?:project|projact|proj|پروجیکٹ|پراجیکٹ|پروجکٹ)"
A_PROJECT = rf"(?:{PROJECT}|house|home|ghar|makan|makaan|گھر|مکان)"
MINE = r"(?:my|our|mera|meri|mere|hamara|hamari|hamare|humara|apna|apni|apne|میرا|میری|میرے|ہمارا|ہماری|ہمارے|اپنا|اپنی|اپنے)"
STATUS = r"(?:status(?:es)?|progress|s(?:oo|u|o)rat\s*-?\s*e?\s*-?\s*haal|اسٹیٹس|سٹیٹس|صورتحال|صورت\s*حال|پیش\s*رفت|پیشرفت)"
WHOLE = re.compile("|".join((
    # the word status itself
    rf"\b{MINE}\b(?:\s+[\w']+){{0,3}}?\s+{STATUS}\b", rf"\b{STATUS}\b(?:\s+[\w']+){{0,4}}?\s+{MINE}\b", rf"\b{A_PROJECT}(?:'s)?\s+(?:ka\s+|ki\s+|کا\s+|کی\s+)?(?:kya\s+)?{STATUS}\b",
    rf"\b(?:full|complete|overall|whole|entire|poora|pura|poori|mukammal|مکمل|پورا|پوری)\s+{STATUS}\b", rf"^\W*(?:the\s+|show\s+)?{STATUS}(?:\s+(?:please|plz|pls|kya\s+hai|kia\s+hai|batao|batayein|dikhao|dikhayein|بتائیں|دکھائیں|کیا\s+ہے))?\W*$",
    # the same in other words, English
    rf"\bhow\s+far\s+(?:along\s+)?(?:is|are|has|have|did)\s+(?:{MINE}\s+(?:\w+\s+)?{A_PROJECT}|the\s+project|we|i)\b(?!.*\bfrom\b)", rf"\bhow(?:'s|\s+is)\s+(?:{MINE}|the)\s+(?:\w+\s+)?{A_PROJECT}\s+(?:going|doing|coming\s+along|progressing)",
    rf"\bwhat(?:'s|\s+is)\s+(?:going\s+on|happening|new)\s+(?:with|on|in)\s+{MINE}\s+(?:\w+\s+)?{A_PROJECT}\b", rf"\bwhere\s+(?:does|is)\s+{MINE}\s+project\s+(?:stand|now|at)\b",
    r"\bwhere\s+(?:do\s+(?:i|we)\s+stand|are\s+we\s+(?:now|at))\b", rf"\b(?:which|what)\s+(?:stage|step|phase)\b.{{0,18}}\b(?:{MINE}\s+{A_PROJECT}|am\s+i|are\s+we)\b",
    rf"\b(?:any|an|the|latest)\s+updates?\s+(?:on|about|of|for)\s+{MINE}\s+(?:\w+\s+)?{A_PROJECT}\b", r"\bwhat\s+(?:have\s+(?:i|we)|has(?:\s+been)?|is)\s+(?:\w+\s+)?(?:done|happened|finished)\s+so\s+far\b",
    r"\bwhat(?:'s|\s+is)?\s+(?:is\s+)?(?:my|our|the)\s+next\s+steps?\b", r"\bwhat\s+(?:should|must|do)\s+(?:i|we)\s+(?:have\s+to\s+)?do\s+(?:next|now)\b", r"^\W*(?:ok(?:ay)?\W+|so\W+)?what(?:'s|\s+is|\s+comes)?\s+next\W*$",
    rf"\b(?:is|are)\s+{MINE}\s+{PROJECT}\s+(?:on\s+time|on\s+track|late|delayed|behind|stuck|active|complete|completed|finished)\b", r"\bwhose\s+turn\b", r"\bwhat\s+(?:is|are)\s+waiting\s+for\s+(?:me|us)\b", r"\bis\s+(?:anything|something)\s+(?:waiting|pending)\b",
    rf"\bhow\s+much\s+of\s+{MINE}\s+{A_PROJECT}\s+is\b", r"\bhow\s+many\s+steps\s+(?:are|is|have|do\s+i\s+have)\b.{0,12}\b(?:done|left|complete|completed|finished)\b", rf"\b(?:show|open|see|view|tell)\s+(?:me\s+)?(?:about\s+)?{MINE}\s+project\W*$", rf"^\W*{MINE}\s+project\W*$",
    # Roman Urdu
    rf"\b{MINE}\s+{A_PROJECT}\b.{{0,20}}\b(?:kahan|kahaan|kidhar|kitna|kitni|kitne|kis\s+(?:step|stage|marhal\w+|qadam|mod))\b", rf"\b{A_PROJECT}\s+ka\s+(?:kya|kia)\s+(?:bana|hua|haal|hal)\b", rf"\b{MINE}\s+project\s+ka\s+ha+l\b",
    r"\bab\s*tak\b.{0,24}\b(?:kya|kia|kitna)\b", r"\b(?:kya|kia)\s+(?:kya\s+|kia\s+)?(?:ho\s+)?(?:chuka|hua|gaya)\b.{0,12}\bab\s*tak\b", r"\bkaam\s+(?:kahan|kitna)\b", r"\bkitna\s+kaam\b",
    r"\b(?:mera|hamara)\s+(?:agla|next)\s+(?:qadam|step)\b", r"\bab\s+(?:mujhe|mujhay|hamein|humein|main|mein)\s+(?:kya|kia)\s+kar\w+\b", r"^\W*ab\s+(?:kya|kia)\s+karna\s+hai\W*$", r"\bkis\s+ki\s+ba+ri\b",
    rf"\b{MINE}\s+project\s+(?:dikha\w*|dekh\w*|(?:ke\s+)?ba+re\s+m\w+\s+bata\w*)\b", rf"\b{MINE}\s+project\b.{{0,14}}\b(?:late|time\s+par|waqt\s+par|ruk\w*|(?:mukammal|complete)(?!\s+kar))\b",
    # Urdu
    rf"(?:میرا|ہمارا|میرے|ہمارے)\s+(?:گھر|مکان|کام|{PROJECT}).{{0,24}}(?:کہاں|کتنا|کس\s+مرحلے)", rf"{PROJECT}\s+کا\s+کیا\s+(?:بنا|ہوا|حال)", rf"میرا\s+{PROJECT}\s+(?:دکھا|لیٹ|وقت\s+پر|رک)", r"اب\s*تک.{0,24}(?:کیا|کتنا)", r"(?:میرا|ہمارا)\s+اگلا\s+(?:قدم|مرحلہ)",
    r"اب\s+(?:مجھے|ہمیں)\s+کیا\s+کرنا", r"کس\s+کی\s+باری", rf"میرے\s+{PROJECT}\s+کے\s+بارے\s+میں\s+بتا")), re.IGNORECASE)
# One of these alone is a question about that thing, and the agent has a step for each. Two of them with "status" is a question about everything.
THINGS = [re.compile(words, re.IGNORECASE) for words in (
    r"\bagreements?\b|\bcontracts?\b|معاہد|کنٹریکٹ|ایگریمنٹ", r"\bdrawings?\b|\bnaq?sh[aeiy]\w*\b|\bnaksh[aeiy]\w*\b|ڈرائنگ|نقش", r"\bvisits?\b|\breports?\b|رپورٹ|وزٹ", r"\bhir(?:e|ing)\b|ہائر",
    r"\bconsultations?\b|\bbookings?\b|\bmeetings?\b|\bappointments?\b|مشاورت|بکنگ|میٹنگ|ملاقات", r"\bportfolios?\b|پورٹ\s*فولیو", r"\bdemo\b|\bslack\b|\baccounts?\b|\bpasswords?\b|\bemails?\b|اکاؤنٹ|پاس\s*ورڈ")]
ANY_STATUS = re.compile(rf"\b{STATUS}\b", re.IGNORECASE)
# Rules, wishes and other people: not a look at one's own records
ELSE = re.compile(
    r"\b(?:mean(?:s|ing)?|matlab|explain|how\s+(?:do|does|can|to|long|many\s+(?!steps)|much\s+(?!of\b))|why|when\s+will|if|rules?|kaise|kaisay|kesay|kyun|kyon|agar|cancel|change|book|send|accept|reject|reschedule|approve|close|mark|delete|cost|"
    r"his|her|their|uska|uski|uske|un\s*ka|un\s*ki|unka|unki|someone|other\s+(?:people|homeowners?|architects?)|example|want\s+to\s+(?:build|find|hire)|banwan\w+|banana)\b"
    r"|\b(?!(?:my|our|project|home|house|what|where|how|it|that|here|let|who)\b)[a-z]+'s\s+(?:project|house|home|status|progress)\b"
    # what it costs, how long it takes, or something that is wrong at the house: Gemini answers that
    r"|\b(?:kharch\w*|lagat|paisa|paise|paisay|rupay\w*|rupees?|qeemat|keemat|price|budget|kitn[aei]\s+(?:mein|me|main|ka|ki|ke|k|paise|paisay|log|din|dinon|mahin\w+|saal|arsa|waqt|time|marla|kanal|bara|bari)|without|permit|permission|noc"
    r"|crack\w*|leak\w*|broke\w*|damag\w*|collaps\w*|problem|issue|tapak\w*|dara+r\w*|toot\w*|kharab|masla|masail|ba+rish|gir\s+(?:gaya|gayi|raha|rahi))\b"
    r"|خرچ|لاگت|پیسے|قیمت|بجٹ|کتن[ےای]\s+(?:میں|کا|کی|کے|پیسے|لوگ|دن|مہین|سال|وقت|عرص|مرل|کنال)|دراڑ|ٹپک|ٹوٹ|خراب|مسئلہ|بارش|گر\s+(?:گیا|گئی|رہا|رہی)|مطلب|کیسے|کیوں|منسوخ|قبول|مسترد|اگر|بنوان|بنانا|اس\s+کا\s+پر", re.IGNORECASE)
LONGEST = 18   # words
# "Hamid Raza ke project ka status": whose project it is. The person's own words, and an architect they are with, are no other person
WHOSE = re.compile(rf"([\w.]+(?:\s+[\w.]+)?)\s+(?:ke|k|kay|کے)\s+{A_PROJECT}\s+(?:ka|ki|ke|k|kay|کا|کی|کے)\b", re.IGNORECASE)
OWN_WORDS = re.compile(rf"\b(?:{MINE}|{A_PROJECT}|is|is\s+waqt|saath|sath|naye|poor[ae]|sar[ae]|construction|اس|ساتھ|نئے|پورے)$", re.IGNORECASE)


def _of_another(text: str) -> bool:
    """The question is about somebody else's project, which nobody else may see: Gemini says so. An architect they are with and a city are no
    other person: "Areeba ke project ka status", "Islamabad ke project ka status"."""
    import new_request   # here, because they need the modules that need this one
    import project_facts
    theirs = {word.lower() for row in _my_rows() for word in tools.name_words(row["architect"]) if len(word) > 2}   # in English letters: in Urdu letters Hamid and Ahmad sound the same here
    return any(not (OWN_WORDS.search(whose) or new_request.architects_in(whose) or theirs & set(re.findall(r"[a-z]+", whose.lower())) or project_facts.cities_in(whose)) for whose in WHOSE.findall(text))


def _my_rows() -> list[dict]:
    me = accounts.current()
    return [row for name in ("consultations.csv", "hire_requests.csv", "projects.csv") for row in tools.read_rows(name) if me and row["homeowner_id"] == me.id]


def asks(text: str) -> bool:
    """True when the message only asks how far the person's own project or everything of theirs is."""
    text = " ".join((text or "").replace("’", "'").split())
    if not text or len(text.split()) > LONGEST or ELSE.search(text) or _of_another(text):
        return False
    things = sum(bool(thing.search(text)) for thing in THINGS)
    if things > 1:
        return bool(ANY_STATUS.search(text) or WHOLE.search(text))
    return not things and bool(WHOLE.search(text))


def wanted(text: str) -> tuple[str, str] | None:
    """The step this message asks for, for the signed-in homeowner (agent.answer_turn), else None."""
    me = accounts.current()
    return CALL if me and me.role == "homeowner" and asks(text) else None


def with_name(text: str) -> dict:
    """The step's input: an architect only when the person named one in this message. What Gemini guessed from the chat does not count."""
    import meeting_held   # here, because it needs the modules that need this one
    named = meeting_held._named(text or "", _my_rows())
    return {"architect": next(iter(named))} if len(named) == 1 else {}


# ---------- the words ----------
# {a} the architect, {when} a day with its time, {day} a day, {since} the day since when, {title} {v} a drawing, {n} a number
HEALTH = {"not_started": ("Not started", "Shuru nahi hua", "شروع نہیں ہوا"), "on_track": ("On track", "Theek chal raha hai", "ٹھیک چل رہا ہے"),
          "late": ("Running late", "Der ho rahi hai", "دیر ہو رہی ہے"), "stopped": ("Stopped", "Ruka hua hai", "رکا ہوا ہے"), "complete": ("Complete", "Mukammal", "مکمل")}
MARKS = {"not_started": "⚪", "on_track": "🟢", "late": "🟠", "stopped": "🔴", "complete": "🔵"}   # Slack and the terminal: beside the word, never alone
STEP_MARKS = {"done": "✅", "now": "🔵", "stopped": "🔴", "later": "⚪"}
OF_FIVE = ("{d} of {n} steps", "{n} mein se {d} qadam", "{n} میں سے {d} مرحلے")
NOTHING = ("Nothing is booked yet", "Abhi kuch book nahi hua", "ابھی کچھ بک نہیں ہوا")
BEFORE = ("On the way with {a}", "{a} ke saath ab tak", "{a} کے ساتھ اب تک")
WITH = ("With {a}", "{a} ke saath", "{a} کے ساتھ")
YOURS, THEIRS, NEXT = ("Your turn", "Aap ki baari", "آپ کی باری"), ("{a}'s turn", "{a} ki baari", "{a} کی باری"), ("What comes next", "Aage kya hai", "آگے کیا ہے")
ALSO = ("Also", "Is ke ilawa", "اس کے علاوہ")
AS_OF = ("As of {t}", "{t} tak ki soorat-e-haal", "{t} تک کی صورتحال")
DRAWINGS = ("Drawings", "Drawings", "ڈرائنگز")
ON_SITE = ("Work on site", "Site par kaam", "سائٹ پر کام")
FROM_REPORT = ("{a}'s report of {day}", "{a} ki {day} ki report se", "{a} کی {day} کی رپورٹ سے")
SINCE = ("Waiting since {since}", "{since} se intezar hai", "{since} سے انتظار ہے")
STAGES_DONE = ("{d} of {n} approved", "{n} mein se {d} approve", "{n} میں سے {d} منظور")
STAGE = {
    "approved": ("All stages are approved", "Saare stage approve ho chuke hain", "تمام مراحل منظور ہو چکے ہیں"),
    "waiting": ("Stage {s}, {stage}: version {v} waits for your answer", "Stage {s}, {stage}: version {v} aap ke jawab ka muntazir hai", "مرحلہ {s}، {stage}: ورژن {v} آپ کے جواب کا منتظر ہے"),
    "changes": ("Stage {s}, {stage}: {a} works on your changes", "Stage {s}, {stage}: {a} aap ki tabdeeliyon par kaam kar rahe hain", "مرحلہ {s}، {stage}: {a} آپ کی تبدیلیوں پر کام کر رہے ہیں"),
    "none": ("Stage {s}, {stage}: not sent yet", "Stage {s}, {stage}: abhi nahi aayi", "مرحلہ {s}، {stage}: ابھی نہیں آئی"),
}
VISITS = {"done": ("{n} done", "{n} ho chuki", "{n} ہو چکے"), "next": ("Next: {when}", "Agli: {when}", "اگلا: {when}"),
          "waiting": ("{n} waiting for an answer", "{n} ka jawab baqi", "{n} کا جواب باقی")}
TURN = {
    # the architect
    "consultation": ("Has to answer your consultation request.", "Aap ki consultation request ka jawab dena hai.", "آپ کی مشاورت کی درخواست کا جواب دینا ہے۔"),
    "new time": ("Has to answer your request for another time: {when}.", "Doosre waqt ki aap ki darkhwast ka jawab dena hai: {when}.", "دوسرے وقت کی آپ کی درخواست کا جواب دینا ہے: {when}۔"),
    "meeting": ("Has to confirm that your meeting was held.", "Tasdeeq karni hai ke meeting ho gayi.", "تصدیق کرنی ہے کہ میٹنگ ہو گئی۔"),
    "hire request": ("Has to answer your hire request.", "Aap ki hire request ka jawab dena hai.", "آپ کی ہائر کی درخواست کا جواب دینا ہے۔"),
    "agreement to send": ("Has to send you the agreement.", "Aap ko agreement bhejna hai.", "آپ کو معاہدہ بھیجنا ہے۔"),
    "site visit": ("Has to answer your site visit request for {when}.", "{when} ki site visit request ka jawab dena hai.", "{when} کی سائٹ وزٹ کی درخواست کا جواب دینا ہے۔"),
    "report": ("Has to send the report of the visit on {day}.", "{day} ke visit ki report bhejni hai.", "{day} کے وزٹ کی رپورٹ بھیجنی ہے۔"),
    "drawing request": ("Has to send the drawing that you asked for.", "Aap ki maangi hui drawing bhejni hai.", "آپ کی مانگی ہوئی ڈرائنگ بھیجنی ہے۔"),
    "drawing changes": ("Has to send the next version of {title}.", "{title} ka agla version bhejna hai.", "{title} کا اگلا ورژن بھیجنا ہے۔"),
    "new agreement": ("Can send you a new agreement.", "Aap ko naya agreement bhej sakte hain.", "آپ کو نیا معاہدہ بھیج سکتے ہیں۔"),
    # the homeowner
    "agreement": ("Read the agreement, then accept or reject it.", "Agreement parhein, phir qabool ya radd karein.", "معاہدہ پڑھیں، پھر قبول یا مسترد کریں۔"),
    "drawing": ("Look at {title}, version {v}. Then approve it or ask for changes.", "{title}, version {v}, dekhein. Phir approve karein ya tabdeeli maangein.",
                "{title}، ورژن {v}، دیکھیں۔ پھر منظور کریں یا تبدیلی مانگیں۔"),
    "suggested time": ("{a} suggests {when} for the site visit. Accept it or give another date.", "{a} ne site visit ke liye {when} ka waqt diya hai. Qabool karein ya koi aur tareekh dein.",
                       "{a} نے سائٹ وزٹ کے لیے {when} کا وقت دیا ہے۔ قبول کریں یا کوئی اور تاریخ دیں۔"),
    "read report": ("Read the report of the visit on {day}.", "{day} ke visit ki report parhein.", "{day} کے وزٹ کی رپورٹ پڑھیں۔"),
    "choose": ("Choose an architect and book a meeting.", "Architect chunein aur meeting book karein.", "آرکیٹیکٹ چنیں اور میٹنگ بک کریں۔"),
    "again": ("Book another time, or choose another architect.", "Doosra waqt book karein, ya doosra architect chunein.", "دوسرا وقت بک کریں، یا دوسرا آرکیٹیکٹ چنیں۔"),
    "hire": ("Send a hire request, if you want to work with {a}.", "Agar {a} ke saath kaam karna chahte hain to hire request bhejein.", "اگر {a} کے ساتھ کام کرنا چاہتے ہیں تو ہائر کی درخواست بھیجیں۔"),
    "hire again": ("Send a new hire request, or choose another architect.", "Nayi hire request bhejein, ya doosra architect chunein.", "ہائر کی نئی درخواست بھیجیں، یا دوسرا آرکیٹیکٹ چنیں۔"),
    "visit again": ("Ask for the site visit at another time.", "Site visit ke liye koi aur waqt maangein.", "سائٹ وزٹ کے لیے کوئی اور وقت مانگیں۔"),
    # nobody: a day that is fixed, or nothing that waits
    "meet": ("Your meeting with {a} is on {when}.", "{a} ke saath aap ki meeting {when} ko hai.", "{a} کے ساتھ آپ کی میٹنگ {when} کو ہے۔"),
    "comes": ("{a} comes to your site on {when}.", "{a} {when} ko aap ki site par aayein ge.", "{a} {when} کو آپ کی سائٹ پر آئیں گے۔"),
    "free": ("Nothing waits right now. You can ask for a site visit or for a drawing.", "Abhi kuch ruka hua nahi. Aap site visit ya drawing maang sakte hain.",
             "ابھی کچھ رکا ہوا نہیں۔ آپ سائٹ وزٹ یا ڈرائنگ مانگ سکتے ہیں۔"),
    "free here": ("You can ask for a site visit or for a drawing.", "Aap site visit ya drawing maang sakte hain.", "آپ سائٹ وزٹ یا ڈرائنگ مانگ سکتے ہیں۔"),   # something waits with another architect
    "nothing": ("Nothing is left for you to do right now.", "Abhi aap ke karne ko kuch nahi.", "ابھی آپ کے کرنے کو کچھ نہیں۔"),
    "promised": ("{a} sends the drawing that you asked for by {day}.", "{a} aap ki maangi hui drawing {day} tak bhejein ge.", "{a} آپ کی مانگی ہوئی ڈرائنگ {day} تک بھیجیں گے۔"),
    "closed": ("The account of {a} is closed at the moment, so {a} cannot answer you in the app. You can ask another architect for a consultation.",
               "{a} ka account is waqt band hai, is liye woh app mein aap ko jawab nahi de sakte. Aap kisi aur architect se consultation maang sakte hain.",
               "{a} کا اکاؤنٹ اس وقت بند ہے، اس لیے وہ ایپ میں آپ کو جواب نہیں دے سکتے۔ آپ کسی اور آرکیٹیکٹ سے مشاورت مانگ سکتے ہیں۔"),
    "over": ("Nothing is left to do.", "Ab kuch baqi nahi.", "اب کچھ باقی نہیں۔"),
}
SAYS = {
    "none": ("Nothing is booked yet, so your project has not started. The first step is a meeting with an architect. Tell me your city and what you want to build, and I look for architects.",
             "Abhi kuch book nahi hua, is liye aap ka project shuru nahi hua. Pehla qadam architect ke saath meeting hai. Mujhe apna shehar aur kya banana hai batayein, main architects dhoondta hoon.",
             "ابھی کچھ بک نہیں ہوا، اس لیے آپ کا پروجیکٹ شروع نہیں ہوا۔ پہلا قدم آرکیٹیکٹ کے ساتھ میٹنگ ہے۔ مجھے اپنا شہر اور کیا بنانا ہے بتائیں، میں آرکیٹیکٹ تلاش کرتا ہوں۔"),
    "none_with": ("You have no request and no project with {a} yet.", "{a} ke saath abhi aap ki koi request ya project nahi.", "{a} کے ساتھ ابھی آپ کی کوئی درخواست یا پروجیکٹ نہیں۔"),
    "project": ("Your project with {a} is active.", "{a} ke saath aap ka project jari hai.", "{a} کے ساتھ آپ کا پروجیکٹ جاری ہے۔"),
    "before": ("With {a}, {d} of {n} steps are done.", "{a} ke saath {n} mein se {d} qadam ho chuke hain.", "{a} کے ساتھ {n} میں سے {d} مرحلے مکمل ہیں۔"),
    "before_one": ("With {a}, {d} of {n} steps is done.", "{a} ke saath {n} mein se {d} qadam ho chuka hai.", "{a} کے ساتھ {n} میں سے {d} مرحلہ مکمل ہے۔"),
    "first": ("You have started with {a}.", "{a} ke saath aap ne shuruaat kar di hai.", "{a} کے ساتھ آپ نے شروعات کر دی ہے۔"),
    "complete": ("Your project with {a} is complete.", "{a} ke saath aap ka project mukammal hai.", "{a} کے ساتھ آپ کا پروجیکٹ مکمل ہے۔"),
    "yours": ("Now it is your turn.", "Ab aap ki baari hai.", "اب آپ کی باری ہے۔"), "theirs": ("Now it is {a}'s turn.", "Ab {a} ki baari hai.", "اب {a} کی باری ہے۔"),
    "yours_with": ("Something waits for you with {a}.", "{a} ke saath kuch aap ke jawab ka muntazir hai.", "{a} کے ساتھ کچھ آپ کے جواب کا منتظر ہے۔"),   # another architect than the one above
    "both": ("Something waits for you, and something for {a}.", "Kuch aap ke jawab ka muntazir hai, aur kuch {a} ke.", "کچھ آپ کے جواب کا منتظر ہے، اور کچھ {a} کے۔"),
    "late": ("It is running late: it has been waiting for {who} since {since}.", "Der ho rahi hai: {since} se {who} ka intezar hai.", "دیر ہو رہی ہے: {since} سے {who} کا انتظار ہے۔"),
    "stopped": ("It has stopped here: {why}", "Yeh yahan ruk gaya hai: {why}", "یہ یہاں رک گیا ہے: {why}"),
    "not_read": ("Some of your records cannot be read right now, so I cannot tell you the whole status. The Build Smart team was told.",
                 "Aap ke kuch records abhi parhe nahi ja sakte, is liye main poora status nahi bata sakta. Build Smart team ko bata diya gaya hai.",
                 "آپ کے کچھ ریکارڈ ابھی پڑھے نہیں جا سکتے، اس لیے میں پورا اسٹیٹس نہیں بتا سکتا۔ بلڈ سمارٹ کی ٹیم کو بتا دیا گیا ہے۔"),
}
LATE_WHY, YOU = ("Waiting for {who} since {since}", "{since} se {who} ka intezar hai", "{since} سے {who} کا انتظار ہے"), ("you", "aap", "آپ")
BUTTON_OF = {"agreement": "agreement", "drawing": "drawing", "suggested time": "visit", "read report": "report", "choose": "find", "hire": "hire"}   # what the card's button does
NEEDS_CHOICE = {"consultation_expired": "again", "consultation_rejected": "again", "hire_rejected": "hire again", "agreement_rejected": "new agreement"}


def _n(language) -> int:
    return LANGUAGES.index(language) if language in LANGUAGES else 0


def _say(words: tuple, number: int, /, **values) -> str:
    """The text of one language, filled in (number: 0 English, 1 Roman Urdu, 2 Urdu)."""
    return words[number].format(**values)


# ---------- the records ----------
def show(architect: str = "") -> dict:
    """The step hiring_status: nothing is saved, and only the signed-in person's own records are read."""
    who, refused = tools.signed_in_homeowner()
    if refused:
        return refused
    name = ""
    if str(architect or "").strip():
        name, problem = tools.resolve_architect(architect)
        if problem:
            return problem
    not_read = tools.unreadable_note(who, (*project_steps.FILES, drawings.FILE, drawings.REQUESTS))
    records = project_steps.records_of(who) if not not_read else None
    try:
        open_items = waiting.items() if records is not None else []
    except (waiting.Unreadable, OSError, KeyError, ValueError):
        records = None
    if records is None:
        return {"ok": True, "projects": [], "records_not_readable": not_read or "Some records cannot be read right now. The Build Smart team was told."}
    ways = project_steps.all_ways(records)
    if name:
        ways = [way for way in ways if tools.same(way["architect"], name)]
    if not ways:
        text = f"{who.name} has no request and no project with {name} yet." if name else f"{who.name} has booked nothing yet: no consultation, no hire request, no project."
        return {"ok": True, "projects": [], "message": text + " " + order("Say that the first step is a consultation with an architect."),
                SCREEN: {"as_of": tools.now_text(), "architect": name, "ways": []}}
    mine = [item for item in open_items if item["homeowner_id"] == who.id]
    seen = [_whole(way, records, mine, who) for way in ways]
    first, rest = seen[0], [one for one in seen[1:] if _still_news(one)][:OTHERS]
    turns = [turn for one in (first, *rest) for turn in one["turns"]]
    if any(turn["since"] for turn in turns):   # "nothing waits right now" is only said when that is true with every architect
        for turn in turns:
            turn["key"] = "free here" if turn["key"] == "free" else turn["key"]
    return {"ok": True, "projects": [_in_english(one) for one in (first, *rest)], "note": order("Only repeat what stands here. The steps are counted, they are no percentage of the work."),
            SCREEN: {"as_of": tools.now_text(), "architect": name, "ways": [first, *rest]}}


def _kept(row: dict | None) -> dict:
    return {key: row[key] for key in KEPT if (row or {}).get(key)}


def _whole(way: dict, records: dict, waits: list[dict], me) -> dict:
    """Everything the card says about one way, as values without a language, so that a saved chat shows the same card in any language."""
    project, why = way["project"], {k: v for k, v in (records.get("why") or {}).items() if k in ((way["agreement"] or {}).get("agreement_id"), way["about"].get("visit_id"))}
    small = {"architect": way["architect"], "consultation": _kept(way["consultation"]) or None, "meeting": _kept(way["meeting"]) or None, "done": way["done"], "state": way["state"],
             "line": way["line"], "about": _kept(way["about"])}
    one = {"way": small, "why": why, "newest": way["newest"], "title": (project or way["agreement"] or {}).get("title") or (way["agreement"] or {}).get("project_title") or "",
           "project": bool(project), "agreement": _kept(way["agreement"]) or None}
    if project:
        one["visits"], one["drawings"], one["site"] = _visits(project, records), _drawings(project), _site(project, records)
    one["turns"] = _turns(way, waits, records, me)
    one["health"] = _health(way, one["turns"])
    return one


def _visits(project: dict, records: dict) -> dict:
    """How many visits are done and wait, and the next one with a fixed day."""
    reports = {r["visit_id"] for r in records.get("site_visit_reports.csv") or []}
    visits = [v for v in records.get("site_visits.csv") or [] if v["project_id"] == project["project_id"]]
    ahead = sorted((v for v in visits if v["status"] == "approved" and v["visit_id"] not in reports and not tools.time_passed(v["date"], v["time"])), key=lambda v: (v["date"], v["time"]))
    return {"done": sum(v["status"] == "done" or v["visit_id"] in reports for v in visits), "next": _kept(ahead[0]) if ahead else None,
            "waiting": sum(v["status"] in ("pending", "suggested") and v["visit_id"] not in reports and not tools.time_passed(v["date"], v["time"]) for v in visits)}


def _drawings(project: dict) -> dict:
    """The stage that is worked on, and where it stands."""
    stage = drawings.open_stage(project["project_id"])
    if stage > STAGES:
        return {"state": "approved", "stage": STAGES}
    newest = drawings.newest(project["project_id"], stage)
    state = {drawings.WAITING: "waiting", drawings.CHANGES: "changes"}.get(newest["status"], "none") if newest else "none"
    return {"state": state, "stage": stage, "version": drawings.number(newest, "version") if newest else 0}


def _site(project: dict, records: dict) -> dict | None:
    """How much of the building work the architect's newest report calls done, and the day of that report."""
    found = sorted((r for r in records.get("site_visit_reports.csv") or [] if r["project_id"] == project["project_id"]), key=lambda r: (r.get("inspection_date") or r["submitted_on"], r["submitted_on"]))
    for report in reversed(found):
        text = str(report.get("completed_work_pct") or "").strip().rstrip("%").strip()
        if re.fullmatch(r"\d{1,3}(?:\.\d+)?", text) and float(text) <= 100:
            return {"percent": round(float(text)), "day": report.get("inspection_date") or report["submitted_on"]}
    return None


def _turns(way: dict, waits: list[dict], records: dict, me) -> list[dict]:
    """Who has to act, the person first, then the architect; the longest wait first. Without anything that waits: the next fixed day, or what is open."""
    project, about, nobody = way["project"], way["about"], {"who": "nobody", "id": "", "since": "", "late": False, "row": {}}
    if project and project["status"] in tools.PROJECT_DONE:
        return [{**nobody, "key": "over"}]
    ids = {str((row or {}).get(key) or "") for row, key in ((way["consultation"], "consultation_id"), (way["hire"], "request_id"), (way["agreement"], "agreement_id"))} - {""}
    visits = {v["visit_id"]: v for v in records.get("site_visits.csv") or [] if project and v["project_id"] == project["project_id"]}
    drawn = {r["drawing_id"]: r for r in drawings.of_project(project["project_id"])} if project else {}
    requests = [q for q in drawings.requests() if project and q["project_id"] == project["project_id"]]
    asked, found = {q["request_id"] for q in requests}, []
    for item in waits:
        kind, record_id = item["kind"], item["id"]
        in_drawings = kind in ("drawing", "drawing changes", "drawing request")
        if not (record_id in drawn or record_id in asked if in_drawings else record_id in visits or record_id in ids):
            continue
        row = visits.get(record_id) or drawn.get(record_id) or about
        if kind == "new time":   # the time they asked for (new_time.py), not the one the meeting or the visit has now
            row = {"date": item["to_date"], "time": item["to_time"]}
        passed = tools.time_passed(row.get("date", ""), row.get("time", ""))
        if kind in ("site visit", "consultation", "suggested time") and passed or kind == "report" and not passed:
            continue   # the day went by without an answer (the open step says so), or the visit of today has not begun yet
        if kind == "agreement to send" and way["line"] == "agreement_rejected":
            found.append({"who": "architect", "key": "new agreement", "id": record_id, "since": "", "late": False, "row": {}})   # it can come, nobody has to
            continue
        found.append({"who": "you" if kind in waiting.FOR_HOMEOWNERS else "architect", "key": kind, "id": record_id, "since": item["since"][:10], "late": item["late"], "row": _kept(row),
                      **({"title": row["title"], "version": drawings.number(row, "version"), "stage": drawings.number(row, "stage")} if record_id in drawn else {})})
    if project:
        reports = {r["report_id"]: r for r in records.get("site_visit_reports.csv") or [] if r["project_id"] == project["project_id"]}
        for line in updates.feed(me):   # a report that was not opened yet
            values = updates.values_of(line)
            if line["event"] == "report_sent" and line["unread"] and values.get("rid") in reports:
                report = reports[values["rid"]]
                found.append({"who": "you", "key": "read report", "id": report["report_id"], "since": report["submitted_on"][:10], "late": False, "row": {"date": report.get("inspection_date") or report["submitted_on"]}})
    found.sort(key=lambda turn: (turn["who"] != "you", turn["since"] or "9"))
    with_them = project or way["agreement"] or way["hire"] or way["consultation"] or {}
    if with_them and tools.account_closed("architect", with_them.get("architect_id", ""), with_them["architect"]):
        found.append({**nobody, "key": "closed"})
    else:   # a day that the architect named for a drawing: nothing waits now, and asking once more is not possible
        found += [{**nobody, "key": "promised", "id": q["request_id"], "row": {"date": q["day"]}} for q in requests if q["status"] == "open" and q["day"] and not drawings.waits_for_architect(q)]
    if not found:
        key, who, row = "free" if project else "nothing", "nobody", {}
        if way["line"] in ("consultation_expired", "consultation_rejected", "hire_rejected", "agreement_rejected"):
            key = NEEDS_CHOICE[way["line"]]
            who = "architect" if key == "new agreement" else "you"
        elif way["line"] in ("visit_rejected", "visit_expired", "visit_suggestion_passed"):
            key, who = "visit again", "you"
        elif way["line"] == "hire_open":
            key, who = "hire", "you"
        elif way["line"] in ("meeting_ahead", "visit_next"):
            key, row = "meet" if way["line"] == "meeting_ahead" else "comes", about
        found = [{"who": who, "key": key, "id": "", "since": "", "late": False, "row": _kept(row)}]
    return found


def _health(way: dict, turns: list[dict]) -> dict:
    """{"state", "turn": the number of the turn that is the reason, or -1}. Fixed rules, the worst one that is true:
    complete     the homeowner marked the project complete and the architect confirmed it
    stopped      before the project began: a request or the agreement was rejected, or its time went by without an answer. At any time: the team
                 has closed the architect's account, so nobody can answer
    late         somebody lets the other one wait longer than the app allows (waiting.LATE_HOURS, the same as in the admin panel)
    on_track     everything else that has begun"""
    if way["line"] == "project_complete":
        return {"state": "complete", "turn": -1}
    closed = next((number for number, turn in enumerate(turns) if turn["key"] == "closed"), -1)
    if closed >= 0 or (way["done"] < 4 and way["state"] == "stopped"):
        return {"state": "stopped", "turn": closed}
    late = sorted((turn["since"], number) for number, turn in enumerate(turns) if turn["late"])
    return {"state": "late", "turn": late[0][1]} if late else {"state": "on_track", "turn": -1}


def _still_news(one: dict) -> bool:
    """Another way that still says something: it goes on, or it ended in the last month."""
    if one["way"]["state"] == "now" or one["health"]["state"] == "complete":
        return True
    moment = waiting._moment(one["newest"])
    return bool(moment) and (tools.current_moment() - moment).days <= OTHER_DAYS


# ---------- the texts ----------
def _name(one: dict) -> str:
    return project_steps.whole_name(one["way"]["architect"])


def _turn(one: dict, turn: dict, n: int) -> dict:
    """{"text", "since", "late"}: what has to be done, and since when it waits ('' for something that nobody waits for)."""
    language, row = LANGUAGES[n], turn["row"]
    day = lambda at="": friendly_time.whole(friendly_time.appointment(row.get("date"), at, language)) if row.get("date") else ""   # noqa: E731
    text = _say(TURN[turn["key"]], n, a=_name(one), when=day(row.get("time") or ""), day=day(), title=turn.get("title", ""), v=turn.get("version", ""))
    return {"text": text, "since": _say(SINCE, n, since=_day(turn["since"], n)) if turn["since"] else "", "late": turn["late"]}


def _with_others(rest: list[dict]) -> list[tuple[dict, dict]]:
    """(the way, the turn) of what waits for the person with the other architects: an agreement, a drawing, a suggested time."""
    return [(other, turn) for other in rest for turn in other["turns"] if turn["who"] == "you" and turn["since"]]


def _named(one: dict, turn: dict, n: int) -> dict:
    """The turn of another way, with the name of its architect in front."""
    said, name = _turn(one, turn, n), _name(one)
    return said if name in said["text"] else {**said, "text": f"{name}: {said['text']}"}


def _in_a_line(said: dict) -> str:
    return f"{said['text']} ({said['since']})" if said["since"] else said["text"]


def _day(day: str, n: int) -> str:
    return friendly_time.whole(friendly_time.appointment(day, "", LANGUAGES[n]))


def _rows(one: dict, n: int) -> list[dict]:
    """{"title", "state", "line"} of the five steps. A line of several parts has them one under the other."""
    language = LANGUAGES[n]
    steps = [{"title": step["title"], "state": step["state"], "line": step["line"]} for step in project_steps.steps_of(one["way"], one["why"], language)]
    if one["agreement"] and one["way"]["done"] > 3:   # what was agreed stands with it
        terms = project_steps._terms(one["agreement"], n, language).rstrip(" .۔")
        steps[3]["line"] = "\n".join(filter(None, (terms, steps[3]["line"])))
    if one["project"] and one["health"]["state"] != "complete":
        visits, when = one["visits"], one["visits"]["next"] or {}
        parts = [_say(VISITS["done"], n, n=visits["done"])] if visits["done"] else []
        if when:
            parts.append(_say(VISITS["next"], n, when=friendly_time.whole(friendly_time.appointment(when.get("date"), when.get("time"), language))))
        parts += [_say(VISITS["waiting"], n, n=visits["waiting"])] if visits["waiting"] else []
        if parts:
            steps[4]["line"] = "\n".join(parts)
    return steps


def _drawn(one: dict, n: int) -> dict | None:
    """The four drawing stages of a project: {"done", "of", "open": the one that is worked on now, "count", "line"}. None without a project, and
    for a finished one in which no drawing was ever sent."""
    found = one.get("drawings")
    if not found or (one["health"]["state"] == "complete" and found["state"] == "none" and found["stage"] == 1):
        return None
    done = STAGES if found["state"] == "approved" else found["stage"] - 1
    line = _say(STAGE[found["state"]], n, s=found["stage"], v=found.get("version", ""), a=_name(one), stage=drawings.stage_name(found["stage"], LANGUAGES[n]))
    return {"done": done, "of": STAGES, "open": found["stage"] if found["state"] in ("waiting", "changes") else 0, "count": _say(STAGES_DONE, n, d=done, n=STAGES), "line": line}


def _reason(one: dict, n: int, short: bool = False) -> str:
    """Why the health is what it is ('' when all is well). short: for the card, beside the word itself."""
    state, number = one["health"]["state"], one["health"]["turn"]
    if state == "late":
        turn = one["turns"][number]
        return _say(LATE_WHY if short else SAYS["late"], n, who=YOU[n] if turn["who"] == "you" else _name(one), since=_day(turn["since"], n))
    if state == "stopped" and not short:   # on the card the step itself says it
        return _say(SAYS["stopped"], n, why=_turn(one, one["turns"][number], n)["text"] if number >= 0 else next(row["line"] for row in _rows(one, n) if row["state"] == "stopped"))
    return ""


def card(result: dict, language: str = "english") -> dict | None:
    """What the card shows: {"title", "health", "health_word", "reason", "done", "of", "rows", "yours", "theirs", "next", "site", "also", "as_of", "button"}.
    None while a record cannot be read. Every text is plain: the screen escapes it."""
    screen, n = result.get(SCREEN), _n(language)
    if not screen:
        return None
    moment = friendly_time.moment(screen["as_of"], LANGUAGES[n])
    moment = moment[:1].lower() + moment[1:] if n == 0 and moment[:5] in ("Today", "Yeste") else moment
    made = {"as_of": _say(AS_OF, n, t=moment) if moment else "", "of": len(project_steps.TITLES), "also": [], "also_title": ALSO[n], "site": None, "site_title": ON_SITE[n],
            "drawings": None, "drawings_title": DRAWINGS[n]}
    if not screen["ways"]:
        steps = project_steps.steps_of(project_steps._furthest([]), {}, LANGUAGES[n])
        return {**made, "title": NOTHING[n], "health": "not_started", "health_word": HEALTH["not_started"][n], "reason": "", "done": 0, "steps": _say(OF_FIVE, n, d=0, n=made["of"]),
                "rows": [{key: step[key] for key in ("title", "state", "line")} for step in steps], "yours": [{"text": TURN["choose"][n], "since": "", "late": False}], "yours_title": YOURS[n], "theirs": [], "theirs_title": "", "next": [],
                "next_title": NEXT[n], "button": {"kind": "find", "id": ""}}
    one, rest = screen["ways"][0], screen["ways"][1:]
    state, turns = one["health"]["state"], one["turns"]
    yours, theirs, open_ones = ([turn for turn in turns if turn["who"] == who] for who in ("you", "architect", "nobody"))
    others = _with_others(rest)
    first, whose = next(((turn, way) for way, turn in (*((one, turn) for turn in yours), *others) if turn["key"] in BUTTON_OF), (None, one))
    made.update(title=one["title"] or _say(BEFORE if state != "stopped" else WITH, n, a=_name(one)), health=state, health_word=HEALTH[state][n], reason=_reason(one, n, short=True), done=min(one["way"]["done"], made["of"]),
                rows=_rows(one, n), yours=[*(_turn(one, turn, n) for turn in yours), *(_named(other, turn, n) for other, turn in others)], theirs=[_turn(one, turn, n) for turn in theirs], next=[_turn(one, turn, n) for turn in open_ones], drawings=_drawn(one, n),
                yours_title=YOURS[n], theirs_title=_say(THEIRS, n, a=_name(one)), next_title=NEXT[n], architect=_name(one) if one["title"] else "",
                button={"kind": BUTTON_OF[first["key"]], "id": first["id"], "architect": whose["way"]["architect"]} if first else None)
    made["steps"] = _say(OF_FIVE, n, d=made["done"], n=made["of"])
    if one.get("site"):
        made["site"] = {"percent": one["site"]["percent"], "line": _say(FROM_REPORT, n, a=_name(one), day=_day(one["site"]["day"], n))}
    for other in rest:
        now = next((row for row in _rows(other, n) if row["state"] in ("now", "stopped")), _rows(other, n)[-1])
        made["also"].append({"health": other["health"]["state"], "health_word": HEALTH[other["health"]["state"]][n], "title": f"{other['title']} ({_name(other)})" if other["title"] else _name(other),
                             "line": f"{now['title']}: {_one_line(now['line'], n)}"})
    return made


def _one_line(text: str, n: int) -> str:
    return text.replace("\n", "۔ " if n == 2 else ". ")


def line(event: dict, language: str = "english") -> str:
    """The sentence above the card: where things stand and whose turn it is. '' when the step was refused (then Gemini explains that)."""
    result, n = event.get("result") or {}, _n(language)
    if event.get("name") != READ or not result.get("ok"):
        return ""
    if result.get("records_not_readable"):
        return SAYS["not_read"][n]
    screen = result.get(SCREEN)
    if not screen:
        return ""
    if not screen["ways"]:
        return _say(SAYS["none_with"], n, a=project_steps.whole_name(screen["architect"])) if screen["architect"] else SAYS["none"][n]
    one = screen["ways"][0]
    state, done, name, who = one["health"]["state"], one["way"]["done"], _name(one), {turn["who"] for turn in one["turns"]}
    begun = "complete" if state == "complete" else "project" if one["project"] else "first" if not done else "before_one" if done == 1 else "before"
    said = [_say(SAYS[begun], n, a=name, d=done, n=len(project_steps.TITLES))]
    if state in ("late", "stopped"):
        said.append(_reason(one, n))
    others = [] if "you" in who else list(dict.fromkeys(_name(other) for other, _ in _with_others(screen["ways"][1:])))
    if state not in ("complete", "stopped") and not (others and one["turns"][0]["key"] == "free here"):
        said.append(_say(SAYS["both"], n, a=name) if {"you", "architect"} <= who else SAYS["yours"][n] if "you" in who else _say(SAYS["theirs"], n, a=name) if "architect" in who
                    else _turn(one, one["turns"][0], n)["text"])
    return " ".join([*said, *(_say(SAYS["yours_with"], n, a=other) for other in others)])


def shown(events) -> dict | None:
    """The result of the newest look at the status in a message's events, or None."""
    return next((event["result"] for event in reversed(events or []) if event.get("name") == READ and (event.get("result") or {}).get(SCREEN)), None)


def in_words(result: dict, language: str = "english") -> str:
    """The card as text with ** for bold: Slack and the terminal, where nothing can be drawn."""
    made, n = card(result, language), _n(language)
    if made is None:
        return ""
    lines = [f"**{made['title']}**" + (f" · {made['architect']}" if made.get("architect") else ""), f"{MARKS[made['health']]} **{made['health_word']}** · {made['steps']}" + (f" · {made['reason']}" if made["reason"] else "")]
    lines += [f"{STEP_MARKS[row['state']]} {row['title']}: {_one_line(row['line'], n)}" for row in made["rows"]]
    if made["drawings"]:
        lines.append(f"📐 {made['drawings_title']}: {_one_line(made['drawings']['count'] + chr(10) + made['drawings']['line'], n)}")
    if made["site"]:
        lines.append(f"🏗️ {made['site_title']}: {made['site']['percent']}% ({made['site']['line']})")
    for title, texts in ((made["yours_title"], made["yours"]), (made["theirs_title"], made["theirs"]), (made["next_title"], made["next"])):
        lines += ["", f"**{title}**", *(f"- {_in_a_line(said)}" for said in texts)] if texts else []
    if made["also"]:
        lines += ["", f"**{made['also_title']}**", *(f"- {MARKS[other['health']]} {other['title']}. {other['line']}" for other in made["also"])]
    return "\n".join(lines)


def _in_english(one: dict) -> dict:
    """The same for Gemini and for other programs (the MCP server): plain English, no codes. An architect's own words stay out (the title of a
    drawing, the reason of a rejected visit), and the title of the project goes into the fence (guard_rails.FENCED_FIELDS)."""
    one = {**one, "why": {}, "turns": [{**turn, **({"title": f"the drawing of stage {turn['stage']}"} if turn.get("title") else {})} for turn in one["turns"]]}
    turns = {who: [_in_a_line(_turn(one, turn, 0)) for turn in one["turns"] if turn["who"] == who] for who in ("you", "architect", "nobody")}
    said = {"architect": one["way"]["architect"], "project": one["title"], "health": HEALTH[one["health"]["state"]][0], "why": _reason(one, 0),
            "steps_done": f"{min(one['way']['done'], len(project_steps.TITLES))} of {len(project_steps.TITLES)}", "steps": [f"{row['title']} ({row['state']}): {_one_line(row['line'], 0)}" for row in _rows(one, 0)],
            "homeowners_turn": turns["you"], "architects_turn": turns["architect"], "next": turns["nobody"]}
    drawn = _drawn(one, 0)
    if drawn:
        said["drawings"] = f"{drawn['count']}. {drawn['line']}"
    if one.get("site"):
        said["work_on_site"] = f"{one['site']['percent']}% done, from the architect's report of {one['site']['day']}"
    return {key: value.replace("\u00a0", " ") if isinstance(value, str) else [text.replace("\u00a0", " ") for text in value] for key, value in said.items() if value}
