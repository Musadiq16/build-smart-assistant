# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
What the bot writes in Slack (slack_bot.py): its own sentences in the three languages, and the replies of the agent in Slack's
own marks. Nothing here talks to Slack or to Gemini.

    reply_blocks(message)    a reply with its waiting card, the notice on our cities and the small "checked" line, as Slack's blocks
    marked(text)             a text for Slack: bold and lists stay, nothing in it becomes a link, a mention or a picture

Slack's own marks are not Markdown: *bold* has one star, and &, < and > start something (<!channel>, <https://...>). A reply can
hold words an architect typed, so these three are always escaped, and "verbatim" stops Slack from making links by itself.
"""
import re

import friendly_time
import markup
import one_turn
import project_status

LONGEST = 2900        # Slack takes 3,000 characters in one section
MOST_BLOCKS = 48      # and 50 blocks in one message
BOLD = re.compile(r"\*\*(?=\S)(.+?)(?<=\S)\*\*")
HEADING = re.compile(r"^\s*#{1,6}\s+(.*\S)\s*$")
BULLET = re.compile(r"^(\s*)[-*+]\s+")


def escaped(text) -> str:
    return str(text if text is not None else "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def marked(text) -> str:
    out = []
    for line in str(text or "").split("\n"):
        line = escaped(markup.isolate_english(line))
        title = HEADING.match(line)
        line = f"*{title[1]}*" if title else BOLD.sub(r"*\1*", line)
        out.append(BULLET.sub(r"\1• ", line))
    return "\n".join(out).strip()


def pieces(text: str) -> list[str]:
    """A long text in parts of at most LONGEST characters, cut between paragraphs, else between lines, else between words."""
    parts, rest = [], text.strip()
    while len(rest) > LONGEST:
        cut = next((at for mark in ("\n\n", "\n", " ") if (at := rest.rfind(mark, 1, LONGEST)) > LONGEST // 3), LONGEST)
        parts.append(rest[:cut].rstrip())
        rest = rest[cut:].lstrip()
    return parts + ([rest] if rest else [])


def section(text: str) -> dict:
    return {"type": "section", "expand": True, "text": {"type": "mrkdwn", "text": text, "verbatim": True}}


def small(text: str) -> dict:
    return {"type": "context", "elements": [{"type": "mrkdwn", "text": text, "verbatim": True}]}


def card_text(pending: dict, language: str) -> str:
    """The waiting card in words: the values the Yes saves, and how to say yes."""
    rows = one_turn.card_rows(pending, language, shown=str)
    lines = [f"*{one_turn.CARD_TITLE[language]}*", *(f"*{escaped(label)}:* {marked(value)}" for label, value in rows)]
    return "\n".join([*lines, "", f"{one_turn.CARD_END[language]} {SAY_YES[language]}"])


def reply_text(message: dict) -> str:
    """The reply as the page shows it: a saved date such as 2026-12-28 as 'Mon, 28 Dec'."""
    return friendly_time.in_text(message.get("text", ""), one_turn.card_language(message.get("language")))


def reply_blocks(message: dict) -> list[dict]:
    language = one_turn.card_language(message.get("language"))
    blocks = [section(part) for part in pieces(marked(reply_text(message)))]
    status = project_status.shown(message.get("events"))   # the page draws a card for it (status_ui.py); here it is written
    if status:
        blocks += [{"type": "divider"}, *(section(part) for part in pieces(marked(project_status.in_words(status, language))))]
    pending = message.get("pending")
    if pending and pending.get("tool") == "forget_me":
        blocks.append(section(YES_TO_FORGET[language]))
    elif pending:
        blocks += [{"type": "divider"}, *(section(part) for part in pieces(card_text(pending, language)))]
    notice = one_turn.city_notice(message, shown=str)
    if notice:
        blocks.append(small(marked(notice)))
    if message.get("check"):
        blocks.append(small(marked(one_turn.check_line(message["check"], language))))
    return blocks[:MOST_BLOCKS]


def link(url: str, words: str) -> str:
    return f"<{escaped(url)}|{escaped(words)}>"


# ---------- the bot's own sentences: English, Roman Urdu, Urdu script ----------
SAY_YES = {
    "english": "To send it, write *YES*. To change something, write what.",
    "roman_urdu": "Bhejne ke liye *YES* ya *haan* likhein. Kuch badalna ho to likh dein ke kya.",
    "urdu_script": "بھیجنے کے لیے *ہاں* لکھیں۔ کچھ بدلنا ہو تو لکھ دیں کہ کیا۔",
}
YES_TO_FORGET = {
    "english": "To delete it, write *YES*. To keep it, write *no*.",
    "roman_urdu": "Delete karne ke liye *YES* ya *haan* likhein. Rakhne ke liye *nahi* likhein.",
    "urdu_script": "حذف کرنے کے لیے *ہاں* لکھیں۔ رکھنے کے لیے *نہیں* لکھیں۔",
}
STEPS = {
    "english": "1. Open the {app} and log in.\n2. In the side panel, under *Account*, open *Slack* and press *Get a code*.\n"
               "3. Send me the code here.\nNever write your password in Slack.",
    "roman_urdu": "1. {app} kholein aur login karein.\n2. Side panel mein *Account* ke neeche *Slack* kholein aur *Get a code* dabayein.\n"
                  "3. Woh code yahan mujhe bhej dein.\nApna password Slack mein kabhi na likhein.",
    "urdu_script": "1. {app} کھولیں اور لاگ اِن کریں۔\n2. سائیڈ پینل میں *Account* کے نیچے *Slack* کھولیں اور *Get a code* دبائیں۔\n"
                   "3. وہ کوڈ یہاں مجھے بھیج دیں۔\nاپنا پاس ورڈ سلیک میں کبھی نہ لکھیں۔",
}
HELLO = {
    "english": "Assalam o Alaikum! I am the Build Smart AI Assistant. First please connect your Build Smart account:",
    "roman_urdu": "Assalam o Alaikum! Main Build Smart AI Assistant hoon. Pehle apna Build Smart account jor lein:",
    "urdu_script": "السلام علیکم! میں بلڈ سمارٹ اے آئی اسسٹنٹ ہوں۔ پہلے اپنا بلڈ سمارٹ اکاؤنٹ جوڑ لیں:",
}
ENDED = {
    "english": "Your connection to Build Smart has ended: the password or the account changed, or it was not used for {days} days. "
               "Please connect again:",
    "roman_urdu": "Build Smart se aap ka connection khatam ho gaya hai: password ya account badla hai, ya {days} din istemaal nahi hua. "
                  "Barah-e-karam dobara jor lein:",
    "urdu_script": "بلڈ سمارٹ سے آپ کا کنکشن ختم ہو گیا ہے: پاس ورڈ یا اکاؤنٹ بدلا ہے، یا {days} دن استعمال نہیں ہوا۔ براہ کرم دوبارہ جوڑ لیں:",
}
CONNECTED = {
    "english": "You are connected as *{name}*. Write to me here as on the page, in English, اردو or Roman Urdu. For example:\n"
               "• Who is free for a consultation on Monday?\n• Show me my agreement\n• Is a site visit free?\n"
               "I save nothing before I show you all details and you write YES. When an architect answers you, I tell you here.\n"
               "I also know these words: *new chat*, *forget me*, *disconnect*.",
    "roman_urdu": "Aap *{name}* ke naam se jur gaye hain. Yahan bilkul waise likhein jaise page par, English, اردو ya Roman Urdu mein. Misaal:\n"
                  "• Peer ko consultation ke liye kaun free hai?\n• Mujhe mera agreement dikhayein\n• Kya site visit free hai?\n"
                  "Jab tak main sari tafseel na dikhaun aur aap YES na likhein, kuch save nahi hota. Jab architect jawab de ga, main yahan bata doon ga.\n"
                  "Yeh alfaaz bhi samajhta hoon: *new chat*, *forget me*, *disconnect*.",
    "urdu_script": "آپ *{name}* کے نام سے جڑ گئے ہیں۔ یہاں بالکل ویسے لکھیں جیسے صفحے پر، انگریزی، اردو یا رومن اردو میں۔ مثال:\n"
                   "• پیر کو مشاورت کے لیے کون فارغ ہے؟\n• مجھے میرا معاہدہ دکھائیں\n• کیا سائٹ وزٹ مفت ہے؟\n"
                   "جب تک میں ساری تفصیل نہ دکھاؤں اور آپ ہاں نہ لکھیں، کچھ محفوظ نہیں ہوتا۔ جب آرکیٹیکٹ جواب دے گا، میں یہاں بتا دوں گا۔\n"
                   "یہ الفاظ بھی سمجھتا ہوں: *new chat*، *forget me*، *disconnect*۔",
}
WRONG_CODE = {
    "english": "This code does not work. Maybe it is older than {minutes} minutes, or it was used already. Please get a new one in the {app}, "
               "under Account, Slack.",
    "roman_urdu": "Yeh code nahi chala. Shayad {minutes} minute se purana hai, ya istemaal ho chuka hai. {app} mein Account, Slack se naya code lein.",
    "urdu_script": "یہ کوڈ نہیں چلا۔ شاید {minutes} منٹ سے پرانا ہے، یا استعمال ہو چکا ہے۔ {app} میں Account، Slack سے نیا کوڈ لیں۔",
}
TOO_MANY = {
    "english": "Those were too many wrong codes. Please wait {minutes} minutes and try again.",
    "roman_urdu": "Bohat se ghalat code aa gaye. Barah-e-karam {minutes} minute baad dobara koshish karein.",
    "urdu_script": "بہت سے غلط کوڈ آ گئے۔ براہ کرم {minutes} منٹ بعد دوبارہ کوشش کریں۔",
}
NOT_NOW = {
    "english": "I cannot check your account at this moment. Please write again in a minute.",
    "roman_urdu": "Main abhi aap ka account check nahi kar pa raha. Ek minute baad dobara likhein.",
    "urdu_script": "میں ابھی آپ کا اکاؤنٹ چیک نہیں کر پا رہا۔ ایک منٹ بعد دوبارہ لکھیں۔",
}
DISCONNECTED = {
    "english": "You are disconnected. Your bookings and requests stay in Build Smart. To connect again, get a new code in the {app}.",
    "roman_urdu": "Connection khatam ho gaya. Aap ki bookings aur requests Build Smart mein mehfooz hain. Dobara jorne ke liye {app} se naya code lein.",
    "urdu_script": "کنکشن ختم ہو گیا۔ آپ کی بکنگز اور درخواستیں بلڈ سمارٹ میں محفوظ ہیں۔ دوبارہ جوڑنے کے لیے {app} سے نیا کوڈ لیں۔",
}
NEW_CHAT = {
    "english": "This is a new chat. I do not look at the messages above any more.",
    "roman_urdu": "Yeh nayi chat hai. Ab main upar wale messages nahi dekhta.",
    "urdu_script": "یہ نئی چیٹ ہے۔ اب میں اوپر والے پیغامات نہیں دیکھتا۔",
}
LATE_YES = {
    "english": "This request waited for more than {minutes} minutes, so I have not sent it. Please look at it once more:",
    "roman_urdu": "Is request ko {minutes} minute se zyada ho gaye thay, is liye maine isay nahi bheja. Barah-e-karam ek dafa phir dekh lein:",
    "urdu_script": "اس درخواست کو {minutes} منٹ سے زیادہ ہو گئے تھے، اس لیے میں نے اسے نہیں بھیجا۔ براہ کرم ایک بار پھر دیکھ لیں:",
}
WHICH_YES = {   # a yes while the last answer asked something else too
    "english": "To be sure, do you mean this request?",
    "roman_urdu": "Taake ghalti na ho: kya aap ki haan is request ke liye hai?",
    "urdu_script": "تاکہ غلطی نہ ہو: کیا آپ کی ہاں اس درخواست کے لیے ہے؟",
}
READ_FIRST = {   # accept or reject, written while the agreement was still being opened
    "english": "You wrote this before the agreement stood here. Please read it first, then write *accept* or *reject*.",
    "roman_urdu": "Yeh aap ne agreement ke yahan aane se pehle likha tha. Barah-e-karam pehle usay parh lein, phir *accept* ya *reject* likhein.",
    "urdu_script": "یہ آپ نے معاہدہ یہاں آنے سے پہلے لکھا تھا۔ براہ کرم پہلے اسے پڑھ لیں، پھر *قبول ہے* یا *مسترد* لکھیں۔",
}
ONLY_TEXT = {
    "english": "I can read only text here, no files, pictures or voice messages. Please write it to me.",
    "roman_urdu": "Main yahan sirf likha hua parh sakta hoon, file, tasveer ya voice message nahi. Barah-e-karam likh kar bhejein.",
    "urdu_script": "میں یہاں صرف لکھا ہوا پڑھ سکتا ہوں، فائل، تصویر یا وائس میسج نہیں۔ براہ کرم لکھ کر بھیجیں۔",
}
IN_A_CHANNEL = ("I answer only in a direct message, so that your project stays private. Please open my name and write to me there.\n"
                "Main sirf direct message mein jawab deta hoon, taake aap ka project private rahe. Mere naam par click karein aur wahan likhein.")
SLACK_KEEPS = {
    "english": " The messages you see here are kept by Slack; you can delete your own ones there.",
    "roman_urdu": " Jo messages yahan nazar aate hain woh Slack rakhta hai; apne messages aap Slack mein delete kar sakte hain.",
    "urdu_script": " جو پیغامات یہاں نظر آتے ہیں وہ سلیک رکھتا ہے؛ اپنے پیغامات آپ سلیک میں حذف کر سکتے ہیں۔",
}
NOT_SENT_BEFORE = {
    "english": "My last answer did not reach you. Here it is:",
    "roman_urdu": "Mera pichhla jawab aap tak nahi pohancha tha. Yeh raha:",
    "urdu_script": "میرا پچھلا جواب آپ تک نہیں پہنچا تھا۔ یہ رہا:",
}
STILL_NOT_SENT = {   # Slack takes this line, but not the answer before it
    "english": "My last answer still does not arrive here. Please write again in a minute. With *new chat* we go on without it.",
    "roman_urdu": "Mera pichhla jawab abhi bhi yahan nahi pohanch raha. Ek minute baad dobara likhein. *new chat* likhein to hum us ke baghair aage chalte hain.",
    "urdu_script": "میرا پچھلا جواب ابھی بھی یہاں نہیں پہنچ رہا۔ ایک منٹ بعد دوبارہ لکھیں۔ *new chat* لکھیں تو ہم اس کے بغیر آگے چلتے ہیں۔",
}
FULL_PORTFOLIO_HERE = {   # beside the file itself
    "english": "The full portfolio of {name}, their own PDF{pages}:",
    "roman_urdu": "{name} ka poora portfolio, un ki apni PDF{pages}:",
    "urdu_script": "{name} کا پورا پورٹ فولیو، ان کی اپنی PDF{pages}:",
}
ONE_PAGE = {"english": " with 1 page", "roman_urdu": ", 1 safha", "urdu_script": "، 1 صفحہ"}
PAGES = {"english": " with {n} pages", "roman_urdu": ", {n} safhe", "urdu_script": "، {n} صفحے"}
FULL_PORTFOLIO = {   # Slack did not take the file
    "english": "The full portfolio of {name}, their own PDF, opens in the {app}.",
    "roman_urdu": "{name} ka poora portfolio, un ki apni PDF, {app} mein khulta hai.",
    "urdu_script": "{name} کا پورا پورٹ فولیو، ان کی اپنی PDF، {app} میں کھلتا ہے۔",
}
NO_PDF_HERE = {
    "english": "I could not put the PDF here. You can open it in the {app}.",
    "roman_urdu": "Main PDF yahan nahi bhej saka. Aap isay {app} mein khol sakte hain.",
    "urdu_script": "میں PDF یہاں نہیں بھیج سکا۔ آپ اسے {app} میں کھول سکتے ہیں۔",
}
MORE_NEWS = {
    "english": "{n} more updates are in the {app}.",
    "roman_urdu": "{n} aur updates {app} mein hain.",
    "urdu_script": "{n} اور اپ ڈیٹس {app} میں ہیں۔",
}
NEXT = {   # under some news: what the person can write now
    "visit_suggested": {"english": "Write *I accept the time*, or write another date, for example *5 December at 11 AM*. To cancel, write *cancel the visit "
                                   "request*.",
                        "roman_urdu": "Likhein: *yeh waqt qabool hai*, ya koi aur tareekh, jaise *5 December ko 11 AM*. Cancel karne ke liye likhein: "
                                      "*visit request cancel kar dein*.",
                        "urdu_script": "لکھیں: *مجھے یہ وقت قبول ہے*، یا کوئی اور تاریخ، جیسے *5 دسمبر کو 11 AM*۔ منسوخ کرنے کے لیے لکھیں: *وزٹ کی درخواست "
                                       "منسوخ کر دیں*۔"},
    "agreement_sent": {"english": "Write *show my agreement* to read it here.", "roman_urdu": "Yahan parhne ke liye likhein: *mera agreement dikhao*.",
                       "urdu_script": "یہاں پڑھنے کے لیے لکھیں: *میرا معاہدہ دکھائیں*۔"},
    "report_sent": {"english": "Write *show my site visit report* to read it here.",
                    "roman_urdu": "Yahan parhne ke liye likhein: *meri site visit report dikhao*.",
                    "urdu_script": "یہاں پڑھنے کے لیے لکھیں: *میری سائٹ وزٹ رپورٹ دکھائیں*۔"},
    "drawing_sent": {"english": "Write *show my drawing* to see it here.", "roman_urdu": "Yahan dekhne ke liye likhein: *meri drawing dikhao*.",
                     "urdu_script": "یہاں دیکھنے کے لیے لکھیں: *میری ڈرائنگ دکھائیں*۔"},
}
APP = {"english": "Build Smart app", "roman_urdu": "Build Smart app", "urdu_script": "بلڈ سمارٹ ایپ"}
WORKING = {"english": "Reading your message...", "roman_urdu": "Aap ka paigham parh raha hoon...", "urdu_script": "آپ کا پیغام پڑھ رہا ہوں..."}


def say(words: dict, language: str, url: str = "", **values) -> str:
    """One of the sentences above in this language, with a link to the app for {app}. The values are escaped."""
    language = one_turn.card_language(language)
    return words[language].format(app=link(url, APP[language]) if url else APP[language], **{k: escaped(v) for k, v in values.items()})
