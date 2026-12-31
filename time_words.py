# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Another time for a meeting or a site visit: which messages ask for it (31 December 2026). No Streamlit here, no Gemini. The rules, the
records and the sentences are in new_time.py.

  wants(text, earlier, booking)   the step that the message asks for: another time, or the old time after all; '' for everything else.
                                  earlier: the chat before it; booking: a Yes card for something new waits

The agent then makes Gemini call exactly this step, so a move never ends as a second booking. In doubt it is '': Gemini decides with the whole
chat in front of it, and its Yes card shows what would be saved. A step that is forced by mistake takes the person where they did not want to
go, and that is the worse mistake of the two (independent review of 31 December 2026, docs/REVIEW_FINDINGS.md).

How a message is read, part by part (a comma or a "but" begins a new part):
  an order      "move my meeting", "meeting ka waqt badal dein"        what is changed must be the appointment or its time, not its topic or place
  a day for it  "meeting Friday ko rakh lein", "put it on Friday"      only for a meeting they have, and on another day than the one it has
  a wish        "another day", "Friday instead"                        only for something they have, and not while a new booking is talked about
  no way        "I cannot come", "Thursday does not suit me"           the person, and nobody who goes in their place
  a question    "what is the new time?", "meeting ki jagah kya hai?"   asks for information: no move
  no change     "don't move it", "take the request back"               no move; with a wish that waits it is the old time after all
"""
import re

import accounts
import new_request
import new_time
import tools
import visit_time
from new_time import ASK_OF, KEEP_OF, KINDS, MEETING, VISIT

LONGEST = 45   # words

# ---------- words ----------
NAHI = r"n(?:ah[iy]n?|ahee|h[iy]n?|ai|ae)"   # nahi, nahin, nhi, nai ...
MEET = r"(?:meetings?|meting|mulaqat|mulakat|consultations?|appointments?|bookings?|ملاقات|میٹنگ|مشاورت|کنسلٹیشن|اپائنٹمنٹ|بکنگ)"
VISITS = r"(?:site\s+visits?|visits?|وزٹ|دور[ہے])"
ITEM = rf"(?:{MEET}|{VISITS})"
TIME = r"(?:times?|timings?|dates?|days?|slots?|waqt|vaqt|tareekh|tarikh|tarekh|din|وقت|ٹائم|تاریخ|دن)"
DAYISH = (r"(?:(?:mon|tues|wednes|thurs|fri|satur|sun)day|peer|mangal|budh|jumm?e?raa?t|jumm?[aey]h?|hafta|itwar|kal|parson|\d{1,2}(?::\d\d)?(?:\s*(?:am|pm|baje|ko|tareekh))?"
          r"|(?:january|february|march|april|may|june|july|august|september|october|november|december)|us|uss|is|iss|subah|dopahar|dopehar|shaam|sham"
          r"|پیر|منگل|بدھ|جمعرات|جمع[ہے]|ہفتہ|ہفتے|اتوار|کل|پرسوں|بجے|جنوری|فروری|مارچ|اپریل|مئی|جون|جولائی|اگست|ستمبر|اکتوبر|نومبر|دسمبر|اس|صبح|دوپہر|شام)")
THE = r"(?:(?:the|my|our|this|that)\s+)"
# What is no appointment and no time. "Change the topic of the meeting" and "meeting ki jagah badal dein" (its place) are about these.
OTHER_THING = (r"(?:topics?|agenda|subjects?|messages?|notes?|purposes?|titles?|places?|locations?|venues?|address(?:es)?|summar\w+|reports?|minutes|details?|links?|reminders?|payments?|samples?|architects?|designs?|"
               r"plans?|drawings?|maps?|kitchen|walls?|roof|floors?|rooms?|house|home|office|city|language|password|name|budget|prices?|costs?|fees?|rates?|number|phone|email|plot|size|material\w*|agreements?|"
               r"contracts?|portfolios?|sure|mind|naq?sh\w+|naksh\w+|ghar|makan|shehar|sheher|zaban|naam|jaga|jagah|pata|maqsad|mauzu\w*|paigham|kharch\w*|"
               r"جگہ|پتہ|پتا|موضوع|مقصد|پیغام|نقش\w+|ڈرائنگ|گھر|مکان|دفتر|شہر|زبان|پاس\s*ورڈ|نام|آرکیٹیکٹ|ڈیزائن|پلان|بجٹ|قیمت|فیس|پلاٹ|سائز|رپورٹ|معاہد\w+)")
OTHER_THING_RE = re.compile(rf"\b{OTHER_THING}\b", re.IGNORECASE)
WITH_THE_ARCHITECT_RE = re.compile(r"\b(?:with|meet|ask|see)\s+(?:the|my|our)\s+architect\b|\b(?:apne\s+|mere\s+)?architect\s+(?:ke|k|kay|se|say)\b(?:\s+sa+th)?|آرکیٹیکٹ\s+(?:کے\s+ساتھ|سے)", re.IGNORECASE)
VISIT_RE = re.compile(r"\bvisits?\b|\bsite\b|وزٹ|سائٹ|دور[ہے]", re.IGNORECASE)
MEETING_RE = re.compile(r"\b(?:consult\w*|meet|meeting|meetings|meting|appointments?|mulaqat|mulakat|bookings?)\b|مشاورت|ملاقات|میٹنگ|کنسلٹ|اپائنٹمنٹ|بکنگ", re.IGNORECASE)

# ---------- an order: the time of the appointment is to change ----------
# Roman Urdu: "kar dein", "krdo", "karwana hai", "ho sakta"; a past form ("kar diya", "badal gaya") tells what happened and orders nothing.
KARO = r"(?:k(?:a)?r(?:(?:wa?|va)\w*)?\s*(?:d(?:o|ein|en|ain|ay|e|ijiye|ijie|ejiye|eejiye)|l(?:o|ein|en|ain)|sak\w*|n[aie]|ain|ein|en|iye|o|wao)|k(?:a)?r(?:wa|va)\w*|ho\s+sak\w*|barh?a\w*|badha\w*)"
CHANGE = r"(?:ch[ae]?n[ae]?[gj]e?|tabdee?l|shift|postpone|prepone|move|switch|delay|extend|late|aagay|agay|aage|agey|age|pehle|peechay|peeche|pechay|mo'?akh+ar|re-?\s?s?c?h?e?d\w+)"
BADAL = r"(?:badal?(?:n[aie]|ein|en|ain|o|oon|un|wa\w*)|bada?l\s+(?!(?:di(?:ya|a|ye)?|ga\w+|chuk\w*|rah\w*)\b)(?:d|l|s|j|k|w)\w+)"
KARO_UR = r"(?:کر(?:یں|و|نا|نی|نے|وا\w*|\s*(?:دیں|دو|دیجیے|دیجئے|لیں|لو|سک\w*))|ہو\s*سک\w*|بڑھا\w*)"
CHANGE_UR = r"(?:تبدیل|چینج|شفٹ|آگے|پہلے|پیچھے|پوسٹ\s*پون|موو|لیٹ|ڈیلے|مؤخر|موخر|ملتوی|ری\s*-?\s*شیڈول)"
BADAL_UR = r"(?:بدل(?:یں|و|وں|نا|نی|نے|وا\w*)|بدل\s+(?:دیں|دو|دیجیے|دیجئے|لیں|لو|سک\w*))"
NOT_ITS_OBJECT = r"(?!\s+(?:k[ei]|kay|k|کے)\s+(?:liye|liey|lye|baad|bad|dauran|doran|ba+re|لیے|لئے|بعد|دوران|بارے)\b|\s+s[ey]\s+pehle|\s+سے\s+پہلے|\s+(?:mein|main|me|par|pe|per|میں|پر|پہ)\b)"   # "meeting ke baad ghar shift ..."
ORDER_RE = re.compile("|".join((
    r"\bre[\s-]?(?:schedul|shedul|schdul|scedul|sched)\w*", r"\b(?:postpon|prepon)(?:e|ing)\b", r"\bbring\b[^.!?\n]{0,30}\bforward\b", rf"\bpush\s+{THE}?(?:\w+\s+)?(?:{ITEM}|{TIME}|it)\b[^.!?\n]{{0,16}}\b(?:back|to|by|forward)\b",
    rf"\b(?:move|shift|change|switch|delay|extend)\s+{THE}?(?:\w+\s+){{0,2}}?(?:{TIME}\s+(?:of|for)\s+{THE}?(?:\w+\s+)?)?(?:{ITEM}|{TIME}|it)\b",
    rf"\b(?:can|could|may|should|must|to)\s+{THE}?(?:\w+\s+)?(?:{ITEM}|{TIME}(?:\s+(?:of|for)\s+{THE}?{ITEM})?|it)\s+be\s+(?:moved|shifted|changed|switched|delayed|postponed|rescheduled|pushed)\b",
    rf"\b{ITEM}\b[^.!?\n]{{0,30}}\b(?:has|have|needs?|must|should|can|could)\s+(?:to\s+)?be\s+(?:moved|shifted|changed|switched|delayed|postponed|rescheduled|pushed)\b",
    rf"\b(?:{ITEM}|{TIME})\b{NOT_ITS_OBJECT}[^.!?\n]{{0,45}}?\b(?<!se\s)(?:{CHANGE}\s*{KARO}|{BADAL}|barh?a\s*\w+)\b",
    rf"(?:{ITEM}|{TIME})\b{NOT_ITS_OBJECT}[^؟۔\n]{{0,45}}?(?:(?<!سے\s){CHANGE_UR}\s*{KARO_UR}|{BADAL_UR})")), re.IGNORECASE)

# ---------- a wish: another day or time, without the word "change" ----------
WISH_RE = re.compile("|".join((
    rf"\b(?:another|other|different|new|later|earlier|alternat\w+)\s+{TIME}\b", rf"\brather\s+than\s+(?:on\s+|the\s+)*{DAYISH}\b", rf"\binstead\b(?!\s+of\b(?!\s+(?:the\s+|on\s+)?(?:{DAYISH}|{TIME}|that|this)\b))",
    rf"\b(?:doosr|dusr|dosr)\w+\s+{TIME}\b", rf"\b(?:koi|kisi|koe|kise|ksi)\s+(?:aur|or|doosr\w+|dusr\w+)\s+{TIME}\b", rf"\bna(?:ya|yi|ye)\s+{TIME}\s+(?:chah\w+|rakh\w*|de\w*)",
    rf"\b{DAYISH}\s+k[ie]\s+jag(?:ah|a|eh|hah)\b", rf"\b{DAYISH}\s+ke\s+baja\w+",
    rf"دوسر[ایے]\s+{TIME}", rf"(?:کوئی|کسی)\s+(?:اور|دوسر[ایے])\s+{TIME}", rf"{DAYISH}\s+کی\s+جگہ", rf"{DAYISH}\s+کے\s+بجائے")), re.IGNORECASE)
SAID_OTHER = re.compile(rf"\b(?:another|other|different|doosr\w+|dusr\w+|(?:koi|kisi|koe|kise)\s+(?:aur|or))\s+{TIME}\b|(?:دوسر[ایے]|(?:کوئی|کسی)\s+اور)\s+{TIME}", re.IGNORECASE)

# ---------- a day for the meeting they have ----------
SET_RE = re.compile("|".join((
    rf"\b(?:can|could|may|shall|should|let'?s|lets|let\s+us|please|plz|pls)\b[^.!?\n]{{0,30}}\b(?:(?:have|do|hold|make|keep|put|set|arrange|schedule)\s+{THE}?(?:\w+\s+)?{MEET}|meet)\b", rf"\b(?:can|could)\b[^.!?\n]{{0,30}}\b(?:{MEET}|it)\s+be\b",
    rf"^\W*(?:make|put|set|keep|have|do|hold)\s+{THE}?(?:\w+\s+)?(?:{MEET}|it)\b", rf"\bpossible\s+(?:for\s+(?:me|us)\s+)?to\s+(?:have|do|hold|meet)\b", r"\b(?:would\s+be|is|works?|suits?(?:\s+(?:me|us))?)\s+(?:much\s+)?(?:better|best)\b", r"\b(?:i|we)(?:'d|\s+would)?\s+prefer\b",
    r"\brakh\s*(?:l[aei]\w*|d[aeio]\w*|sak\w*)\b", r"(?<!baat )\bk(?:a)?r\s*(?:l[aei]\w*|d[aeio]\w*|sak\w*)\b", r"\ble\s+ja\w+\b", r"\bho\s+sak\w*\b", r"رکھ\s*(?:لیں|دیں|لو|دو|لے|سک)", r"کر\s*(?:لیں|دیں|لو|دو|سک)", r"ہو\s*سک", r"لے\s+جائ")), re.IGNORECASE)
ONE_MORE_RE = re.compile(r"\b(?:an?|ek|aik|some|any|kisi|koi)\s+(?:\w+\s+)?(?:meeting|consultation|appointment|mulaqat|architect)\b|کسی\s+آرکیٹیکٹ|ایک\s+(?:میٹنگ|ملاقات|مشاورت)", re.IGNORECASE)
SOONER_RE = re.compile(r"\b(?:earlier|later|sooner|next\s+(?:week|month)|agl[aey]\w*\s+(?:ha?ft\w+|week|mahin\w+)|baad\s+mein|(?:thor[ai]|ghant[ae])\s+(?:\w+\s+)?(?:late|baad|pehle)|(?:din|ghant[ae]|ha?ft[ae])\s+(?:baad|pehle)|der\s+baad)\b|(?:دن|گھنٹ[ےہ]|ہفت[ےہ])\s+(?:بعد|پہلے)|اگل[ےی]\s+(?:ہفت|مہین)|بعد\s+میں", re.IGNORECASE)
CLOCK_WORD_RE = re.compile(r"\b(?:at\s+)?\w+\s+(?:baje|bajay|o'?clock)\b|\S+\s+بجے|\bat\s+\d{1,2}\b", re.IGNORECASE)
AROUND_IT_RE = re.compile(rf"\b(?:{MEET}|{VISITS})\s+(?:k[ei]|kay|k)\s+(?:baad|bad|dauran|doran)\b|\b(?:{MEET}|{VISITS})\s+s[ey]\s+pehle\b|\b(?:after|before|during|at)\s+{THE}?(?:{MEET}|{VISITS})\b|(?:{MEET}|{VISITS})\s+(?:کے\s+(?:بعد|دوران)|سے\s+پہلے)", re.IGNORECASE)

# ---------- no way: the person cannot come then ----------
CANNOT_RE = re.compile("|".join((
    r"\b(?:i|we)(?:'ll|\s+will|\s+would|\s+might|\s+have\s+to|\s+am\s+going\s+to)\s+miss\b",
    r"\b(?:can'?t|cannot|can\s+not|won'?t|will\s+not|unable\s+to|not\s+able\s+to|couldn'?t|may\s+not|might\s+not)\b[^.!?\n]{0,25}\b(?:come|make\s+it|attend|join|be\s+(?:there|home|free|available|able|around|at|on|in)|reach|meet)\b",
    r"\bnot\s+(?:possible|available|free)\b", r"\b(?:does\s*n'?t|does\s+not|do\s*n'?t|do\s+not|won'?t|will\s+not|not)\s+(?:work|suit)\b",
    rf"\b{NAHI}\s+(?:aa?|pohan?ch|pahun?ch|pohonch|mil|ja|(?:attend|join|come)\s+(?:kar|kr))\s*(?:sak|pa)\w*", rf"\b(?:aa?|pohan?ch|pahun?ch|pohonch|mil|attend|join|come)\s+{NAHI}\s+(?:(?:kar|kr)\s*)?(?:sak|pa)\w*",
    rf"\b{NAHI}\s+(?:aa?u?oo?n?g[aie]|aayenge|aa\s+rah\w+|ho+n?\s*g[ai]|hunga|hungi)\b", rf"\b(?:{ITEM})\b[^.!?\n]{{0,24}}\b{NAHI}\s+ho\s+(?:sak|pa)\w*",
    rf"\b(?:available|free|farigh|farig|khali|dastyab|mojood|maujood)\s+{NAHI}\s+h\w+", rf"\b(?:mumkin|possible)\s+{NAHI}\b|\b{NAHI}\s+mumkin\b", rf"\bsuit\s+{NAHI}\s+k\w+",
    r"نہیں\s+(?:آ|پہنچ|مل|جا)\s*(?:سک|پا)", r"(?:آ|پہنچ|مل)\s+نہیں\s+(?:سک|پا)", r"نہیں\s+(?:آؤں|آونگ|آؤنگ|آئیں\s+گے|ہوں\s+گ)", r"(?:فارغ|دستیاب|فری|موجود)\s+نہیں\s+ہ", r"ممکن\s+نہیں")), re.IGNORECASE)
NO_MEETING_RE = re.compile(r"\b(?:budget|prices?|costs?|fees?|agreements?|contract|rooms?|walls?|deadline|requirements?|architects?|portfolio|password|code|link|pdf|file)\b", re.IGNORECASE)   # "I can't meet the budget"
HYPOTHESIS_RE = re.compile(r"\b(?:if|in\s+case)\s+(?:i\s+(?:can'?t|cannot|can\s+not|am\b|miss|do\s*n'?t|could\s*n'?t)|something|anything|we\s+(?:can'?t|cannot))|\b(?:after|when|once)\s+(?:my|the|an)\s+architect\s+\w+s\b|\bagar\b(?!\s+(?:ho\s+sak|mumkin|possible))|اگر(?!\s+(?:ہو\s+سک|ممکن))", re.IGNORECASE)
# Only a reason. It counts with the meeting, its day or "that day" beside it: "I am busy these days" alone moves nothing
AWAY_RE = re.compile("|".join((
    r"\b(?:i\s+am|i'm|im|we\s+are|we're|i\s+will\s+be|i'll\s+be|we\s+will\s+be|we'll\s+be)\s+(?:not\s+(?:free|available|home|there|in\s+town|well)|busy|away|sick|ill|out\s+of\s+(?:town|city|station|the\s+(?:city|country))|travell?ing)\b",
    r"\b(?:main|mein|mai|hum|mujhe|mujhay)\b[^.!?\n]{0,30}\b(?:masroof|busy|shehar\s+se\s+bahar|sheher\s+se\s+bahar|bahar\s+(?:h\w+))\b", r"مصروف", r"شہر\s+سے\s+باہر")), re.IGNORECASE)
# Somebody else cannot come, or goes for the person: "my wife cannot come, is it okay if I come alone?"
SOMEBODY_RE = re.compile(r"\b(?:alone|akel[aie]|brothers?|sisters?|wife|husband|father|mother|son|daughter|cousin|uncle|friend|contractor|bhai|behen|bivi|biwi|begum|shohar|walid|walida|abbu|ammi|beta|beti|dost|chacha|mamu|thekedar)\b"
                         r"|بھائی|بہن|بیوی|بیگم|شوہر|والد|ابو|امی|بیٹا|بیٹی|دوست|چچا|ماموں|ٹھیکیدار|اکیل", re.IGNORECASE)
WHEN_THEN_RE = re.compile(r"\b(?:then|that\s+day|on\s+the\s+day|us\s+din|us\s+waqt)\b|اس\s+(?:دن|وقت)", re.IGNORECASE)

# ---------- a question for information, or about what others do ----------
INFO_RE = re.compile("|".join((
    r"^\W*(?:and\s+|so\s+|ok(?:ay)?\s+)?(?:what|when|where|who|whom|whose|why|which|how)\b(?!\s+about)",
    r"^\W*(?:and\s+|so\s+)?(?:(?:is|are|was|were|does|did|has|had|will|would)\b|(?:do|have)\s+(?:i|we|you|they|all|any|the\s+architects?)\b)(?!\s+(?:it|that)\s+(?:be\s+)?possible\s+(?:for\s+(?:me|us)\s+)?to\b|\s+you\b|\s+there\b|\s+(?:the\s+|my\s+)?architect\s+have\s+(?:another|any\s+other|a\s+different)\b)",
    r"^\W*(?:can|could|will|may|might)\s+(?:the|my|our)\s+architect\b|^\W*(?:can|could|will|may|might)\s+(?:she|he|they)\b|\bfor\s+(?:the|my|our)\s+architect\s+to\b",
    r"\b(?:tell|remind|show|inform)\s+(?:me|us)\b|\blet\s+(?:me|us)\s+know\b|\bsend\s+me\b",
    r"\b(?:kab|kahan|kahaan|kidhar|kaun|kon|kis|kisne|kisko|kyun|kyu|kyon|kitn\w+|kais\w+|konsa|kaunsa|konsi|kaunsi)\b", r"\b(?:kya|kia)\s+(?:hai|he|tha|thi|hoga|hogi|ho\s*ga|discuss|kuch|chahiye|lana|laana)\b", r"\b(?:bata|batla|dikha|sun[ao])\w*\b|\byaad\s+dila\w*",
    r"کب|کہاں|کون|کس(?!ی)|کیوں|کتن|کیس[ےای]", r"کیا\s+(?:ہے|تھا|تھی|ہو\s*گا|ہوگی)", r"بتا|دکھا|یاد\s+دلا")), re.IGNORECASE)
RULE_RE = re.compile(r"\bwhat\s+(?:happens|if)\b|\bhow\s+(?:many|often|much|late|long)\b|\brules?\b|\b(?:fees?|fine\s+for|charges?|charged|penalty|jurmana)\b|\bkitn[ie]\s+(?:dafa|baar|bar|martaba)\b|\b(?:kya|kia)\s+hoga\b"
                     r"|کیا\s+ہو\s*گا|کتنی\s+(?:دفعہ|بار|مرتبہ)|فیس|جرمانہ|چارج|\b(?:online|zoom|video\s*call|phone|whatsapp)\b|آن\s*لائن|واٹس\s*ایپ", re.IGNORECASE)
# One more appointment, or what the architect did: no wish of this person
NEW_ONE_RE = re.compile(r"\bbook\b|\b(?:second|one\s+more|another|a\s+new|nayi|naya|aik\s+aur|ek\s+aur|doosri|dusri)\s+(?:site\s+)?(?:meeting|consultation|visit|appointment|mulaqat|booking)\b|\b(?:too|also|as\s+well|bhi)\W*$|بک\s+کر|ایک\s+اور|نئی\s+(?:ملاقات|میٹنگ|وزٹ|مشاورت)"
                        r"|\barchitect\b[^.!?\n]{0,24}\b(?:has|have|had|did|changed|moved|accepted|agreed|answered|replied)\b|\b(?:architect|she|he|they)\s+(?:wants?|wanted|would\s+like|asked|asks|is\s+asking|needs?|chaht\w+|keh\w*)\b"
                        r"|\bne\b[^.!?\n]{0,45}\b(?:badal\s+di\w*|badla|change\s+ki\w*|(?:qabool|qubool|accept|manzoor|approve)\s+(?:kar\s+)?(?:li|di|ki)\w*|maan\s+li\w*|jawab)\b|نے\s[^؟۔\n]{0,45}(?:بدل\s+دی|بدلا|مان\s+لی|قبول\s+کر\s+لی|جواب)", re.IGNORECASE)

# ---------- no change, a cancellation, the old time after all ----------
NO_CHANGE_RE = re.compile("|".join((
    r"\b(?:do\s*n'?t|do\s+not|never|no\s+need\s+to|not\s+necessary\s+to|need\s*n'?t|not\s+(?:want|going)\s+to|n'?t\s+want\s+to)\s+(?:want\s+to\s+|need\s+to\s+|have\s+to\s+)?(?:change|move|shift|re-?schedule|postpone|switch|delay)\b",
    r"\b(?:do\s*n'?t|do\s+not|no\s+longer|not)\s+(?:want|need|require)\s+(?:an?\s+|any\s+|the\s+)?(?:other|another|new|different)\b", rf"\bno\s+(?:other|new|different)\s+{TIME}\b", r"\bno\s+(?:change|need\s+(?:of|for)\s+(?:a\s+)?change)\b",
    rf"\b{CHANGE}\s+(?:mat|na|{NAHI})\s+k(?:a)?r\w*", rf"\b(?:mat|na)\s+(?:bada?l|{CHANGE})\w*", rf"\bbada?ln[aie]\s+{NAHI}\b", rf"\b{NAHI}\s+bada?l(?:n[aie]|w)\w*", rf"\b(?:{CHANGE}|bada?ln[ei])\s+(?:k[ie]\s+)?z[aeu]roo?ra?t\s+{NAHI}\b",
    rf"\b(?:doosr|dusr|dosr|nay|nai|aur|or)\w*\s+{TIME}\b[^.!?\n]{{0,12}}\b{NAHI}\s+ch\w+",
    r"(?:تبدیل|چینج|شفٹ)\s+(?:نہ|مت|نہیں)\s+کر", r"(?:نہ|مت)\s+(?:بدل|تبدیل|چینج)", r"بدلن[ایے]\s+نہیں|نہیں\s+بدل(?:ن|و)", rf"(?:دوسر[ایے]|نی[اے]|نئ[ےی]|اور)\s+{TIME}[^؟۔\n]{{0,12}}نہیں\s+چاہ", r"(?:تبدیل\w*|بدلنے)\s+کی\s+ضرورت\s+نہیں")), re.IGNORECASE)
CANCEL_RE = re.compile(rf"\b(?:cancel|call\s+off)\b(?!\s+{NAHI})|منسوخ|کینسل", re.IGNORECASE)
# The request itself goes: "take back my request", "darkhwast wapas le lein", "cancel the change"
REQUEST = r"(?:requests?|wish|darkhwast|darkhuast|application|(?:time\s+)?change|درخواست|تبدیلی)"
TAKE_BACK_RE = re.compile("|".join((
    rf"\b(?:take\s+back|withdraw|cancel|drop|forget|undo)\s+(?:the\s+|my\s+|this\s+|that\s+)?(?:\w+\s+)?(?:{REQUEST}|(?:new|other|another|different)\s+{TIME})\b", rf"\btake\s+(?:the\s+|my\s+)?(?:\w+\s+)?{REQUEST}\s+back\b", r"^\W*undo(?:\s+(?:it|that|this))?\W*$",
    rf"\b(?:{REQUEST}|na(?:ya|yi|ye)\s+{TIME}|doosr\w+\s+{TIME})\b[^.!?\n]{{0,20}}\b(?:wapas|cancel|rehne\s+d\w+|chor\w*|chhor\w*)\b",
    rf"(?:{REQUEST}|(?:نئے|نئی|نیا|دوسر[ایے])\s+{TIME})[^؟۔\n]{{0,25}}(?:رہنے|منسوخ|واپس|چھوڑ|کینسل)")), re.IGNORECASE)
NEW_REQUEST_RE = re.compile(r"\b(?:other|new|nayi|naya|drawing|hire|hiring)\s+(?:\w+\s+)?(?:request|darkhwast)\b|\brequest\s+for\s+(?:a\s+)?(?:new|another)\s+(?:site\s+)?(?:visit|meeting|consultation)\b", re.IGNORECASE)
OLD = r"(?:old|original|first|previous|same|earlier)"
FINE = r"(?:fine|ok|okay|good|works?|suits?|better|stays?|theek|thik|sahi|behtar|hi|ٹھیک|صحیح|ہی)"
OLD_TIME_RE = re.compile("|".join((
    rf"\b(?:keep|leave|stay|stick|use|have|back)\b[^.!?\n]{{0,25}}\b{OLD}\s+(?:{TIME}|one|{ITEM})\b", rf"\b{OLD}\s+(?:{TIME}|one)\b[^.!?\n]{{0,20}}\b{FINE}\b",
    rf"\b(?:puran|pehl|pahl)[aie]\s*(?:wal[aie]\s+)?(?:{TIME}\b[^.!?\n]{{0,25}}\b(?:{FINE}|rehn\w*|rakh\w*|p[ae]r?|aa)\b|hi\s+(?:theek|thik|sahi))", rf"\b(?:rehne\s+d\w+|rakh\w*)\s+(?:puran|pehl)[aie]\b",
    rf"(?:پران[ایے]|پہل[ایے])\s+(?:وال[ایے]\s+)?(?:{TIME}[^؟۔\n]{{0,25}}(?:ٹھیک|رہنے|رکھ|ہی|پر)|ہی\s+(?:ٹھیک|صحیح))")), re.IGNORECASE)
CAN_COME_RE = re.compile(rf"\b(?:i|we)\s+(?:can|will|am\s+able\s+to)\s+(?:now\s+|still\s+)?(?:come|make\s+it|attend|be\s+there|join)\b|\b(?:main|mein|mai|hum)\b[^.!?\n]{{0,30}}(?<!nahi )(?<!nahin )(?<!nhi )(?<!nai )\baa?\s*(?:sakt\w*|ja?o+n\s*g\w+|jaun\s*g\w+|rah[aie])"
                         r"|میں\s[^؟۔\n]{0,30}(?<!نہیں )آ\s*(?:سکت\w*|جاؤں|رہ)", re.IGNORECASE)
AS_IT_WAS_RE = re.compile(rf"\b(?:keep|leave)\s+(?:it|{THE}?{ITEM})\s+(?:as\s+(?:it\s+)?(?:is|was)|on|at)\b|\b{ITEM}\b[^.!?\n]{{0,25}}\bhi\s+(?:rehn\w*|rakh\w*)|{ITEM}[^؟۔\n]{{0,25}}ہی\s+(?:رہنے|رکھ)", re.IGNORECASE)

# ---------- the answer to a question of the code ----------
CHOICE_RE = re.compile(r"\b(?:first|second|third|last|any|either|1st|2nd|3rd|pehl[aie]|doosr[aie]|dusr[aie]|teesr[aie]|aakhri|akhri|koi\s+bhi|jo\s+bhi)\b|پہل[ایے]|دوسر[ایے]|تیسر[ایے]|آخری|کوئی\s+بھی|جو\s+بھی", re.IGNORECASE)
PART_OF_DAY_RE = re.compile(r"\b(?:morning|noon|afternoon|evening|subah|dopahar|dopehar|shaam|sham)\b|صبح|دوپہر|شام", re.IGNORECASE)
LEAVE_RE = re.compile(r"\b(?:never\s*mind|leave\s+it|forget\s+it|rehne\s+d\w+|chor\w*|chhor\w*|cancel|nothing)\b|رہنے\s+د|چھوڑ|منسوخ|کینسل", re.IGNORECASE)
# How the code's own questions end (new_time.SAY): the next message that names a day or a time is the answer
ASKED_TIME = ("Which day and time do you want instead?", "Which other day and time do you want?", "Which time shall I ask for?", "Which time do you want instead?",
              "Is ke bajaye kaun sa din aur waqt chahiye?", "Kaun sa doosra din aur waqt chahiye?", "Kaun sa waqt maangoon?", "Is ke bajaye kaun sa waqt chahiye?",
              "اس کے بجائے کون سا دن اور وقت چاہیے؟", "کون سا دوسرا دن اور وقت چاہیے؟", "کون سا وقت مانگوں؟", "اس کے بجائے کون سا وقت چاہیے؟")
ASKED_WHICH = ("Which one shall I move?", "Kaun si badloon?", "کون سی بدلوں؟")
ASKED = (*ASKED_TIME, *ASKED_WHICH)


def _parts(text: str) -> list[str]:
    """The message in the parts that say one thing each."""
    return [part.strip() for sentence in re.split(r"(?<=[.!?؟۔])\s+|\n+", text) for part in re.split(r"[,،;؛]\s*|\s+-\s+|\b(?:but|because|lekin|magar|kyunke|so)\b|مگر|لیکن|کیونکہ", sentence, flags=re.IGNORECASE) if re.search(r"\w", part)]


def _has_time(text: str) -> bool:
    """It names a day, a clock time, or "next week", "later"."""
    return bool(new_request._has_day(text) or new_request._clocks(text) or new_request.DAY_ALONE_RE.search(text) or SOONER_RE.search(text) or CLOCK_WORD_RE.search(text) or PART_OF_DAY_RE.search(text) or any(day.search(text) for day in new_request.WEEKDAYS))


MONTH = r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?|جنوری|فروری|مارچ|اپریل|مئی|جون|جولائی|اگست|ستمبر|اکتوبر|نومبر|دسمبر)"
DATE_RE = re.compile(rf"\b\d{{1,2}}(?:st|nd|rd|th)?\s+(?:of\s+)?{MONTH}\b(?:\s+\d{{4}})?|\b{MONTH}\s+\d{{1,2}}(?:st|nd|rd|th)?\b|\b\d{{4}}-\d\d-\d\d\b|\b\d{{1,2}}[/-]\d{{1,2}}(?:[/-]\d{{2,4}})?\b|\b\d{{1,2}}\.\d{{1,2}}\.\d{{2,4}}\b", re.IGNORECASE)   # "3.30 baje" is a clock time


def said(texts: list[str]) -> tuple[bool, bool]:
    """(they said a day, they said a clock time), in any of these messages of the person. "The first one" is both: a time that was offered."""
    day = clock = False
    for text in texts:
        text = " ".join((text or "").split())
        rest = new_request.DAY_ALONE_RE.sub(" ", DATE_RE.sub(" ", text))
        both = bool(CHOICE_RE.search(text) or SOONER_RE.search(text))
        timed = bool(new_request._clocks(rest) or CLOCK_WORD_RE.search(rest) or PART_OF_DAY_RE.search(rest))
        a_number = bool(re.search(r"\d", CLOCK_WORD_RE.sub(" ", new_request.CLOCK_RE.sub(" ", rest))))   # "Friday 3": a day or a clock time, so it may be either
        day = day or both or a_number or rest != text or bool(new_request._has_day(text) or any(word.search(text) for word in new_request.WEEKDAYS))
        clock = clock or both or a_number or timed
    return day, clock


def only_said(args: dict, text: str, earlier: list) -> dict:
    """Gemini's day and clock time without what nobody said: "move it to Friday" keeps the clock time of the meeting, "make it 4 PM" its day
    (new_time.moment_of). When the person said neither, only a day that the assistant has just offered counts ("yes, please")."""
    told = [p.text.split("\n\n[Reply language:")[0] for c in reversed(list(earlier)) if c.role == "user" for p in (c.parts or []) if p.text]
    day, clock = said([text, *told][:3])
    if not (day or clock):
        day = clock = new_request.names_day(_said_before(list(earlier)), str(args.get("date_text") or ""))
    return {key: value for key, value in args.items() if not (key == "time" and not clock or key == "date_text" and not day)}


def _informs(part: str) -> bool:
    """The part asks for information. "Tell me another day" asks for a move all the same."""
    return bool(INFO_RE.search(part)) and not (SAID_OTHER.search(part) and not re.match(r"\W*(?:what|when|where|who|why|how|which|is|are|does|did|has)\b", part, re.IGNORECASE))


def _orders(part: str) -> bool:
    """An order to change the appointment or its time, and nothing else of it: "change the message of my consultation" is none."""
    rest = WITH_THE_ARCHITECT_RE.sub(" ", part)
    for found in ORDER_RE.finditer(rest):
        if not OTHER_THING_RE.search(found.group(0)) and not OTHER_THING_RE.match(rest[found.end():].lstrip()):
            return True
    return False


def _sets_day(part: str, text: str) -> bool:
    """A day or a time is put for the meeting: "meeting Friday ko rakh lein", "Friday would be better for the meeting"."""
    part = re.sub(r"\b(?:cancel|confirm)\s+k\w+(?:\s+[dl]\w+)?", " ", part, flags=re.IGNORECASE)   # "Friday ki meeting cancel kar dein" puts nothing
    it = re.search(r"\bit\b", part, re.IGNORECASE) and MEETING_RE.search(text)   # "I will miss the meeting, can it be Saturday?"
    return bool(SET_RE.search(part) and (MEETING_RE.search(part) or it) and _has_time(part) and not (
        ONE_MORE_RE.search(part) or OTHER_THING_RE.search(WITH_THE_ARCHITECT_RE.sub(" ", part)) or AROUND_IT_RE.search(part) or VISIT_RE.search(part)))


def _said_before(earlier: list) -> str:
    """The assistant's last words."""
    return next(("".join(p.text or "" for p in (c.parts or []) if not p.thought) for c in reversed(earlier) if c.role == "model" and any(p.text for p in (c.parts or []))), "")


def _talk(earlier: list) -> str:
    """What the assistant's last turn left open: "booking" when it is in the middle of a new request (it asks for the day, the time or the
    architect of it, or one was just refused), "question" when it asked anything else, else ''."""
    before = _said_before(earlier)
    if any(question in before for question in ASKED):
        return ""
    last = next((p.function_response for c in reversed(earlier) for p in reversed(c.parts or []) if p.function_response or (c.role == "user" and p.text)), None)
    refused = last is not None and last.name in KINDS and isinstance(last.response, dict) and any(key in last.response for key in ("other_free_slots_of_this_architect", "free_slots"))
    if refused or new_request.asks_detail(before):
        return "booking"
    return "question" if re.search(r"[?؟]", before) else ""


def _kind_named(text: str, movable_ones: dict) -> str:
    """Is it about the meeting or the site visit? The word they use, held against what can be moved: many call a site visit a meeting too."""
    visit, meeting = bool(VISIT_RE.search(text)), bool(MEETING_RE.search(text))
    if visit != meeting:
        kind, other = (VISIT, MEETING) if visit else (MEETING, VISIT)
        elsewhere = meeting and not movable_ones[kind] and movable_ones[other] and not re.search(r"consult|مشاورت|کنسلٹ", text, re.IGNORECASE)
        return other if elsewhere else kind
    with_day = {kind for kind, found in movable_ones.items() if any(new_request.names_day(text, r["date"]) for r in found)}
    there = with_day if len(with_day) == 1 else {kind for kind, found in movable_ones.items() if found}
    return next(iter(there)) if len(there) == 1 else (VISIT if visit else "")


def _somebody_new(text: str, ones: list[dict]) -> bool:
    """The message names an architect with whom nothing can move: "a consultation with Shawal Khan on another day" is a new booking. A name
    that nobody has here counts too."""
    named, theirs = new_request.architects_in(text), {r["architect"].lower() for r in ones}
    if named:
        return not named & theirs
    said = re.findall(r"\bwith\s+((?:[A-Z][\w.'-]+\s*){2,3})|((?:[A-Z][\w.'-]+\s+){2,3})ke\s+sa+th\b", text)
    words = {w.lower() for r in ones for w in re.findall(r"\w+", r["architect"])}
    return any(not words & set(re.findall(r"\w+", "".join(name).lower())) for name in said)


def _old_time(text: str, waiting: list[dict], earlier: list) -> str:
    """The kind of the wish that they take back ("keep the old time", "don't move it", "I can come after all"), or ''."""
    text = re.sub(r"\bnever\s*mind\b\W*", "", text, flags=re.IGNORECASE)
    asks = text.rstrip().endswith(("?", "؟")) and not re.match(r"\W*(?:can|could|may|shall)\s+(?:i|we|you)\b", text, re.IGNORECASE)   # "can we keep the old time?" is a wish
    if asks or RULE_RE.search(text) or OTHER_THING_RE.search(WITH_THE_ARCHITECT_RE.sub(" ", text)) or SOMEBODY_RE.search(text) or any(_informs(part) for part in _parts(text)):
        return ""
    own_days = [c["from_date"] for c in waiting]
    other_day = _has_time(text) and not any(not new_request._other_day(text, day) and new_request.names_day(text, day) for day in own_days)   # "I can come on Saturday" is another wish
    back = (OLD_TIME_RE.search(text) or NO_CHANGE_RE.search(text)
            or (TAKE_BACK_RE.search(text) and not NEW_REQUEST_RE.search(text) and _only_this_waits())
            or (not other_day and CAN_COME_RE.search(text))
            or (not other_day and any(re.search(rf"\b{FINE}\b|ٹھیک|صحیح", part, re.IGNORECASE) and new_request.names_day(part, day) for part in _parts(text) for day in own_days))   # "Thursday is fine now"
            or (AS_IT_WAS_RE.search(text) and not other_day))
    if not back:
        return ""
    kinds = {c["kind"] for c in waiting}
    named = _kind_named(text, {kind: new_time.mine(kind)[0] if kind in kinds else [] for kind in KINDS})
    return named if named in kinds else max(waiting, key=lambda c: (c["asked_at"], c["change_id"]))["kind"]   # both wait and none is named: the newest wish. Its Yes card names it


def _only_this_waits() -> bool:
    """Nothing else that the person asked for waits for an answer: "take back my request" can only mean the wish."""
    me = accounts.current()
    return not any(r["homeowner_id"] == me.id and r["status"] == "pending" for name in ("consultations.csv", "hire_requests.csv", "site_visits.csv") for r in tools.read_rows(name))


def _answers(text: str, earlier: list) -> str:
    """The kind of item the code just asked about ("Which day and time do you want instead?"), when this message answers it, else ''."""
    before = _said_before(earlier)
    if not any(question in before for question in ASKED) or LEAVE_RE.search(text) or NO_CHANGE_RE.search(text) or RULE_RE.search(text):
        return ""
    kind = next((p.function_response.name for c in reversed(earlier) for p in (c.parts or []) if p.function_response and p.function_response.name in KINDS), "")
    ones = new_time.mine(kind)[0] if kind else []
    day = _has_time(text) or PART_OF_DAY_RE.search(text)
    if not ones or _somebody_new(text, ones) or (VISIT_RE.search(text) and kind == MEETING) or (kind == VISIT and re.search(r"consult|مشاورت|کنسلٹ", text, re.IGNORECASE)) or OTHER_THING_RE.search(WITH_THE_ARCHITECT_RE.sub(" ", text)):
        return ""   # something else: another architect, another kind of appointment, a drawing
    if re.match(r"\W*(?:what|when|where|who|why|did|has|have|was|were|kab|kahan|kyun|kaun)\b", text, re.IGNORECASE) or (new_request.is_question(text) and not day):
        return ""
    if len(ones) == 1 and new_request.names_day(text, ones[0]["date"]) and not new_request._other_day(text, ones[0]["date"]) and not new_request._clocks(text) and re.search(rf"\b{FINE}\b|ٹھیک|صحیح|ہی", text, re.IGNORECASE):
        return ""   # "No, Thursday is fine": it stays as it is
    if any(question in before for question in ASKED_WHICH):
        return kind if day or CHOICE_RE.search(text) or new_request.architects_in(text) else ""
    return kind if day or (CHOICE_RE.search(text) and len(text.split()) <= 8) else ""


def wants(text: str, earlier: list = (), booking: bool = False) -> str:
    """The step this message of the signed-in homeowner asks for: another time for a meeting or a visit they have, or the old time after
    all. '' for everything else. booking: a Yes card for a new request waits, so "another day" is about that one."""
    me = accounts.current()
    text = " ".join((text or "").replace("’", "'").split())
    if me is None or me.role != "homeowner" or not text or len(text.split()) > LONGEST:
        return ""
    waiting, earlier = new_time.open_changes(homeowner_id=me.id), list(earlier)
    if waiting and (kind := _old_time(text, waiting, earlier)):
        return KEEP_OF[kind]
    if not booking and (kind := _answers(text, earlier)):
        return ASK_OF[kind]
    if NO_CHANGE_RE.search(text) or RULE_RE.search(text) or NEW_ONE_RE.search(text) or HYPOTHESIS_RE.search(text) or any(question in _said_before(earlier) for question in ASKED) and LEAVE_RE.search(text):
        return ""
    parts = [part for part in _parts(text) if not (CANNOT_RE.search(part) and NO_MEETING_RE.search(WITH_THE_ARCHITECT_RE.sub(" ", part)))]
    asks = any(_informs(part) for part in parts)
    order = any(_orders(part) and not _informs(part) for part in parts)
    puts = any(_sets_day(part, text) and not _informs(part) for part in parts)
    wish = any(WISH_RE.search(part) and not _informs(part) for part in parts)
    cannot, away = (any(words.search(part) for part in parts) and not SOMEBODY_RE.search(text) for words in (CANNOT_RE, AWAY_RE))
    if not order and (asks or (CANCEL_RE.search(text) and (not (puts or wish) or TAKE_BACK_RE.search(text)))):
        return ""   # they want to know something, or to cancel: Gemini answers
    if not (order or puts or wish or cannot or away):
        return ""
    ones = {kind: new_time.mine(kind)[0] for kind in KINDS}
    suggested, named = visit_time.waits(), VISIT_RE.search(text) or MEETING_RE.search(text)
    if not named and not (cannot or away or re.search(r"\bre[\s-]?s\w*hedul|postpon|prepon|ری\s*شیڈول|ملتوی", text, re.IGNORECASE)):
        return ""   # "change it", "another day": of what?
    if not any(ones.values()) and not suggested and new_request.is_question(text):
        return ""   # nothing is booked: a question about the rule
    kind = _kind_named(text, ones) or (VISIT if suggested else "")
    if not kind:
        return ""
    theirs = [r for r in ones[kind] if not new_request.architects_in(text) or r["architect"].lower() in new_request.architects_in(text)]
    there = bool(theirs) or (kind == VISIT and suggested)
    talk = "booking" if booking else _talk(earlier)
    by_name = bool(theirs) and bool(new_request.architects_in(text))
    its_day = (cannot or away) and any(new_request.names_day(part, r["date"]) for part in parts if CANNOT_RE.search(part) or AWAY_RE.search(part) for r in ones[kind])
    if talk == "booking" and not (by_name or its_day):
        return ""   # the day they talk about is the day of the new booking
    if order:
        return ASK_OF[kind]   # with nothing to move, the tool says why
    if not there or _somebody_new(text, ones[kind]):
        return ""
    if (cannot or away) and not puts and not wish:
        return ASK_OF[kind] if cannot or named or its_day or WHEN_THEN_RE.search(text) else ""
    if talk == "question" and not (by_name or its_day or re.search(r"\b(?:my|our|meri|hamari)\b|میری|ہماری", text, re.IGNORECASE)):
        return ""
    if puts and not (wish or cannot or away):   # "the meeting on Friday, please" is a move only when it is on another day or time now
        clocks = set().union(*new_request._clocks(text)) if new_request._clocks(text) else set()
        as_it_is = any(new_request.names_day(text, r["date"]) and not new_request._other_day(text, r["date"]) and (not clocks or tools.normalize_time(r["time"]) in clocks) for r in theirs)
        return ASK_OF[kind] if kind == MEETING and not as_it_is else ""
    return ASK_OF[kind]
