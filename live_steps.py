# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
What the agent does, while it does it (UI part 1, C). Each real step appears when it starts and gets its tick when it ends;
when the reply is there, the steps fold into the one line "What I did", above the reply.

Only real events make a step: the message is read (the code's own checks), the first call to Gemini, each tool call, a retry or a change to the backup model, and the reply
check. Every word is the code's own, chosen from the tool's result: no tool name, input, ID or JSON, and nothing about
other people. A refused step shows the lock and its reason, never a tick. Nothing here calls Gemini or waits.

Page (27 December 2026): the page while an answer is made. A press or a message in that time does not cut the answer off.

Words come in three: English, Roman Urdu, Urdu script.
"""
import re

import streamlit as st
from streamlit.runtime.scriptrunner import RerunException, StopException, get_script_run_ctx

import friendly_time
import markup
import project_status

LANGUAGES = ("english", "roman_urdu", "urdu_script")
MARKS = {"done": (":green[:material/check_circle:]", ":material/check_circle:"),
         "lock": (":orange[:material/lock:]", ":material/lock:"),
         "wait": (":blue[:material/pause_circle:]", ":material/pause_circle:")}
# Green only on a tick; the lock orange. The finished steps are found by their keys (st-key-step_done..., step_lock...).
# The Urdu steps read right to left even where a line starts with an icon (its name is English to the browser).
STYLE = """<style>
[class*="st-key-step_done"] [data-testid="stIconMaterial"] { color: #16A34A; }
[class*="st-key-step_lock"] [data-testid="stIconMaterial"] { color: #B45309; }
[class*="st-key-bidi_check_rtl_steps"] p { direction: rtl; unicode-bidi: isolate; text-align: right; }
</style>"""

TITLE = ("What I did", "Maine kya kiya", "میں نے کیا کیا")
COUNT = (("step", "steps"), ("qadam", "qadam"), ("مرحلہ", "مراحل"))
READ = ("Read your message", "Aap ka paigham parh liya", "آپ کا پیغام پڑھ لیا")
LANGUAGE_WORD = ("English", "Roman Urdu", "اردو")
CALLED = ("Called Gemini", "Gemini ko call kiya", "جیمنائی کو کال کیا")
ITS_PART = ("Google's AI chose the next step", "Google ke AI ne agla qadam chuna", "گوگل کے اے آئی نے اگلا قدم چنا")
# 26 December 2026: every tool call of the turn ran in our own MCP server (mcp_server.py)
THROUGH_SERVER = ("Done through the MCP server", "MCP server ke zariye kiya gaya", "MCP سرور کے ذریعے کیا گیا")
WROTE = ("Wrote the reply", "Jawab likh diya", "جواب لکھ دیا")
FAILED = ("Could not finish", "Mukammal nahi ho saka", "مکمل نہیں ہو سکا")
CHECKED = {   # what the reply check did, under "Wrote the reply"
    "checked": ("Names, dates and amounts checked against the records", "Naam, tareekhein aur raqam records se check ki",
                "نام، تاریخیں اور رقمیں ریکارڈ سے جانچیں"),
    "fixed": ("Checked against the records and corrected where needed", "Records se check kiya aur jahan zaroorat thi theek kiya",
              "ریکارڈ سے جانچا اور جہاں ضرورت تھی درست کیا"),
    "rewritten": ("Checked against the records and written again", "Records se check kiya aur dobara likha",
                  "ریکارڈ سے جانچا اور دوبارہ لکھا"),
    "safe": ("It could not be confirmed, so a safe reply is shown", "Tasdeeq nahi ho saki, is liye mehfooz jawab dikhaya",
             "تصدیق نہ ہو سکی، اس لیے محتاط جواب دکھایا"),
}
RETRY = {
    "slow": ("Google's AI is slow, trying the backup model", "Google ka AI slow hai, backup model try kar raha hoon",
             "گوگل کا اے آئی سست ہے، بیک اپ ماڈل آزما رہا ہوں"),
    "again": ("Google's AI is slow, trying again", "Google ka AI slow hai, dobara try kar raha hoon",
              "گوگل کا اے آئی سست ہے، دوبارہ کوشش کر رہا ہوں"),
    "switch": ("Trying the backup model", "Backup model try kar raha hoon", "بیک اپ ماڈل آزما رہا ہوں"),
}

# ---------- one tool call, from its result ----------
SENT = {
    "consultation_book": ("Sent your consultation request", "Aap ki consultation request bhej di",
                          "آپ کی مشاورت کی درخواست بھیج دی"),
    "consultation_ask_confirmation": ("Asked the architect to confirm the meeting", "Architect se meeting ki tasdeeq maangi",
                                      "آرکیٹیکٹ سے ملاقات کی تصدیق مانگی"),
    "hiring_send_request": ("Sent your hire request", "Aap ki hire request bhej di", "آپ کی ہائر کی درخواست بھیج دی"),
    "site_visit_request": ("Sent your site visit request", "Aap ki site visit ki request bhej di",
                           "آپ کی سائٹ وزٹ کی درخواست بھیج دی"),
}
SENT.update({   # 27 December 2026, drawings.py
    "site_visit_ask_drawing": ("Passed your message on to the architect", "Aap ka paigham architect ko pohncha diya", "آپ کا پیغام آرکیٹیکٹ کو پہنچا دیا"),
    "site_visit_drawing_changes": ("Sent your list of changes", "Aap ki tabdeeliyon ki list bhej di", "آپ کی تبدیلیوں کی فہرست بھیج دی"),
    "site_visit_approve_drawing": ("Saved your approval", "Aap ki manzoori save kar li", "آپ کی منظوری محفوظ کر لی"),
    # visit_time.py: the answer to a time the architect suggested
    "site_visit_accept_time": ("Accepted the suggested time", "Diya hua waqt qabool kar liya", "دیا ہوا وقت قبول کر لیا"),
    "site_visit_another_time": ("Sent your new date", "Aap ki nayi tareekh bhej di", "آپ کی نئی تاریخ بھیج دی"),
    "site_visit_cancel_request": ("Cancelled your site visit request", "Aap ki site visit request cancel kar di", "آپ کی سائٹ وزٹ کی درخواست منسوخ کر دی"),
    # new_time.py: another time that the homeowner asks for
    "consultation_another_time": ("Sent the new time to the architect", "Naya waqt architect ko bhej diya", "نیا وقت آرکیٹیکٹ کو بھیج دیا"),
    "consultation_keep_time": ("Took the request back, the old time stays", "Darkhwast wapas le li, purana waqt hi hai", "درخواست واپس لے لی، پرانا وقت ہی ہے"),
    "site_visit_keep_time": ("Took the request back, the old time stays", "Darkhwast wapas le li, purana waqt hi hai", "درخواست واپس لے لی، پرانا وقت ہی ہے"),
})
DECIDED = {"accepted": ("Accepted the agreement", "Agreement accept kar liya", "معاہدہ قبول کر لیا"),
           "rejected": ("Rejected the agreement", "Agreement reject kar diya", "معاہدہ مسترد کر دیا")}
ASKED = {   # a write that waits for the person's OK
    "consultation_book": ("Checked the booking", "Booking check kar li", "بکنگ جانچ لی"),
    "consultation_ask_confirmation": ("Found the meeting to confirm", "Tasdeeq wali meeting mil gayi", "تصدیق والی ملاقات مل گئی"),
    "hiring_send_request": ("Checked the hire request", "Hire request check kar li", "ہائر کی درخواست جانچ لی"),
    "site_visit_request": ("Checked the site visit request", "Site visit ki request check kar li",
                           "سائٹ وزٹ کی درخواست جانچ لی"),
    "hiring_decide": ("Checked your decision", "Aap ka faisla check kar liya", "آپ کا فیصلہ جانچ لیا"),
}
ASKED.update({
    "site_visit_ask_drawing": ("Prepared your message to the architect", "Architect ke liye aap ka paigham tayyar kiya", "آرکیٹیکٹ کے لیے آپ کا پیغام تیار کیا"),
    "site_visit_drawing_changes": ("Made a list of your changes", "Aap ki tabdeeliyon ki list banayi", "آپ کی تبدیلیوں کی فہرست بنائی"),
    "site_visit_approve_drawing": ("Found the drawing to approve", "Approve karne wali drawing mil gayi", "منظور کرنے والی ڈرائنگ مل گئی"),
    "site_visit_accept_time": ("Checked the suggested time", "Diya hua waqt check kar liya", "دیا ہوا وقت جانچ لیا"),
    "site_visit_another_time": ("Checked your new date", "Aap ki nayi tareekh check kar li", "آپ کی نئی تاریخ جانچ لی"),
    "site_visit_cancel_request": ("Found the site visit request", "Site visit ki request mil gayi", "سائٹ وزٹ کی درخواست مل گئی"),
    "consultation_another_time": ("Checked the new time", "Naya waqt check kar liya", "نیا وقت جانچ لیا"),
    "consultation_keep_time": ("Found your request", "Aap ki darkhwast mil gayi", "آپ کی درخواست مل گئی"),
    "site_visit_keep_time": ("Found your request", "Aap ki darkhwast mil gayi", "آپ کی درخواست مل گئی"),
})
ASKED_BACK = ("no_date", "which", "same")   # new_time.py: the code asked for the day, or which meeting: a question, no refusal
DRAWINGS = (("Found {k} drawing", "Found {k} drawings"), ("{k} drawing mili", "{k} drawings milin"), ("{k} ڈرائنگ ملی", "{k} ڈرائنگز ملیں"))
NO_DRAWINGS = ("No drawing yet", "Abhi koi drawing nahi", "ابھی کوئی ڈرائنگ نہیں")
WAITING = ("Waiting for your OK, nothing saved yet", "Aap ki manzoori ka intezar, abhi kuch save nahi hua",
           "آپ کی منظوری کا انتظار، ابھی کچھ محفوظ نہیں ہوا")
ASKS_YOU = ("One detail is missing, so I asked you", "Aik baat baqi thi, is liye aap se poocha", "ایک بات باقی تھی، اس لیے آپ سے پوچھا")
ALREADY = ("Already saved earlier", "Pehle hi save ho chuka tha", "پہلے ہی محفوظ ہو چکا تھا")
NOTHING_TWICE = ("Nothing was saved twice", "Dobara kuch save nahi hua", "دوبارہ کچھ محفوظ نہیں ہوا")
# (one, many) per language; {k} is the number, {city} the one city all the results share
ARCHITECTS = (("Found {k} architect", "Found {k} architects"), ("{k} architect mila", "{k} architects mile"),
              ("{k} آرکیٹیکٹ ملا", "{k} آرکیٹیکٹس ملے"))
ARCHITECTS_IN = (("Found {k} architect in {city}", "Found {k} architects in {city}"),
                 ("{city} mein {k} architect mila", "{city} mein {k} architects mile"),
                 ("شہر {city} میں {k} آرکیٹیکٹ ملا", "شہر {city} میں {k} آرکیٹیکٹس ملے"))
NO_ARCHITECTS = ("No architect matches", "Koi architect nahi mila", "کوئی آرکیٹیکٹ نہیں ملا")
OTHER_CITIES = (("Nobody in that city. Found {k} architect in other cities", "Nobody in that city. Found {k} architects in other cities"),
                ("Is sheher mein koi nahi. Doosre shehron mein {k} architect mila", "Is sheher mein koi nahi. Doosre shehron mein {k} architects mile"),
                ("اس شہر میں کوئی نہیں۔ دوسرے شہروں میں {k} آرکیٹیکٹ ملا", "اس شہر میں کوئی نہیں۔ دوسرے شہروں میں {k} آرکیٹیکٹس ملے"))
TIMES = (("Found {k} free time", "Found {k} free times"), ("{k} khali waqt mila", "{k} khali auqaat mile"),
         ("{k} خالی وقت ملا", "{k} خالی اوقات ملے"))
NO_TIMES = ("No free time found", "Koi khali waqt nahi mila", "کوئی خالی وقت نہیں ملا")
PORTFOLIO = ("Opened the portfolio of {architect}", "{architect} ka portfolio khola", "پورٹ فولیو کھولا: {architect}")
YOURS_WITH = ("Found your consultation with {architect}", "{architect} ke saath aap ki consultation mili",
              "آپ کی مشاورت ملی: {architect}")
CONSULTATIONS = (("Found {k} consultation", "Found {k} consultations"), ("{k} consultation mili", "{k} consultations milin"),
                 ("{k} مشاورت ملی", "{k} مشاورتیں ملیں"))
NO_CONSULTATIONS = ("No consultations yet", "Abhi koi consultation nahi", "ابھی کوئی مشاورت نہیں")
HIRES = (("Found {k} hire request", "Found {k} hire requests"), ("{k} hire request mili", "{k} hire requests milin"),
         ("ہائر کی {k} درخواست ملی", "ہائر کی {k} درخواستیں ملیں"))
NO_HIRES = ("No hire requests yet", "Abhi koi hire request nahi", "ابھی ہائر کی کوئی درخواست نہیں")
YOUR_AGREEMENT = ("Opened your agreement with {architect}", "{architect} ke saath aap ka agreement khola",
                  "آپ کا معاہدہ کھولا: {architect}")
AGREEMENTS = (("Found {k} agreement", "Found {k} agreements"), ("{k} agreement mila", "{k} agreements mile"),
              ("{k} معاہدہ ملا", "{k} معاہدے ملے"))
NO_AGREEMENT = ("No agreement yet", "Abhi koi agreement nahi", "ابھی کوئی معاہدہ نہیں")
VISITS = (("Found {k} site visit", "Found {k} site visits"), ("{k} site visit mila", "{k} site visits mile"),
          ("{k} سائٹ وزٹ ملا", "{k} سائٹ وزٹ ملے"))
REPORTS = (("{k} report", "{k} reports"), ("{k} report", "{k} reports"), ("{k} رپورٹ", "{k} رپورٹس"))
AND = (" and ", " aur ", " اور ")
NO_VISITS = ("No site visits yet", "Abhi koi site visit nahi", "ابھی کوئی سائٹ وزٹ نہیں")
SECTIONS = (("Read {k} rulebook section", "Read {k} rulebook sections"), ("Rulebook ka {k} hissa parha", "Rulebook ke {k} hisse parhe"),
            ("رول بک کا {k} حصہ پڑھا", "رول بک کے {k} حصے پڑھے"))
NOTHING_CLOSE = ("Nothing close enough in the rulebook", "Rulebook mein kuch qareeb nahi mila", "رول بک میں کچھ قریب نہیں ملا")
WHOLE_STATUS = ("Read all records: {d} of {n} steps are done", "Saare records parhe: {n} mein se {d} qadam ho chuke", "تمام ریکارڈ پڑھے: {n} میں سے {d} مرحلے مکمل")
NO_STATUS = ("Read all records: nothing is booked yet", "Saare records parhe: abhi kuch book nahi", "تمام ریکارڈ پڑھے: ابھی کچھ بک نہیں")
NOT_READ = ("Some records could not be read", "Kuch records parhe nahi ja sake", "کچھ ریکارڈ پڑھے نہیں جا سکے")
OTHER_DONE = ("Done", "Ho gaya", "ہو گیا")
STATUS_WORDS = {"pending": ("waiting for a reply", "jawab ka intezar", "جواب کا انتظار"),
                "accepted": ("accepted", "accept ho chuki hai", "قبول"), "rejected": ("rejected", "reject ho gayi", "مسترد"),
                "held": ("accepted", "accept ho chuki hai", "قبول")}

# ---------- a refusal: a title for the step and one fixed reason from the code's own words ----------
REFUSED = {
    "consultation_book": ("Booking not possible", "Booking mumkin nahi", "بکنگ ممکن نہیں"),
    "consultation_ask_confirmation": ("The architect was not asked", "Architect se nahi poocha", "آرکیٹیکٹ سے نہیں پوچھا"),
    "hiring_send_request": ("Hire request not possible", "Hire request mumkin nahi", "ہائر کی درخواست ممکن نہیں"),
    "hiring_decide": ("Decision not recorded", "Faisla save nahi hua", "فیصلہ محفوظ نہیں ہوا"),
    "site_visit_request": ("Site visit request not possible", "Site visit ki request mumkin nahi",
                           "سائٹ وزٹ کی درخواست ممکن نہیں"),
    "site_visit_ask_drawing": ("The architect was not asked", "Architect se nahi poocha", "آرکیٹیکٹ سے نہیں پوچھا"),
    "site_visit_drawing_changes": ("No changes were sent", "Koi tabdeeli nahi bheji", "کوئی تبدیلی نہیں بھیجی"),
    "site_visit_approve_drawing": ("Nothing was approved", "Kuch approve nahi hua", "کچھ منظور نہیں ہوا"),
    "site_visit_drawings": ("Drawings not shown", "Drawings nahi dikhayi", "ڈرائنگز نہیں دکھائیں"),
    "site_visit_accept_time": ("The time was not accepted", "Waqt qabool nahi hua", "وقت قبول نہیں ہوا"),
    "site_visit_another_time": ("No new date was sent", "Nayi tareekh nahi bheji", "نئی تاریخ نہیں بھیجی"),
    "site_visit_cancel_request": ("Nothing was cancelled", "Kuch cancel nahi hua", "کچھ منسوخ نہیں ہوا"),
    "consultation_another_time": ("No new time was sent", "Naya waqt nahi bheja", "نیا وقت نہیں بھیجا"),
    "consultation_keep_time": ("Nothing was changed", "Kuch nahi badla", "کچھ نہیں بدلا"),
    "site_visit_keep_time": ("Nothing was changed", "Kuch nahi badla", "کچھ نہیں بدلا"),
    "find_architects_search": ("Search not possible", "Talash mumkin nahi", "تلاش ممکن نہیں"),
    "find_architects_free_times": ("Free times not shown", "Khali auqaat nahi dikhaye", "خالی اوقات نہیں دکھائے"),
    "find_architects_portfolio": ("Portfolio not opened", "Portfolio nahi khula", "پورٹ فولیو نہیں کھلا"),
    "consultation_list": ("Records not shown", "Records nahi dikhaye", "ریکارڈ نہیں دکھائے"),
    "hiring_list": ("Records not shown", "Records nahi dikhaye", "ریکارڈ نہیں دکھائے"),
    "hiring_status": ("Status not shown", "Status nahi dikhaya", "اسٹیٹس نہیں دکھایا"),
    "site_visit_list": ("Records not shown", "Records nahi dikhaye", "ریکارڈ نہیں دکھائے"),
    "hiring_show_agreement": ("Agreement not opened", "Agreement nahi khula", "معاہدہ نہیں کھلا"),
    "rules_and_fees": ("Rulebook not searched", "Rulebook mein nahi dhoonda", "رول بک میں تلاش نہیں کیا"),
    # a call the schema check refused has no action yet: it is named by its card
    "find_architects": ("Find an architect: not done", "Architect dhoondein: nahi hua", "آرکیٹیکٹ تلاش کریں: نہیں ہوا"),
    "consultation": ("Consultations: not done", "Consultations: nahi hua", "مشاورتیں: نہیں ہوا"),
    "hiring": ("Hiring and agreement: not done", "Hiring aur agreement: nahi hua", "ہائرنگ اور معاہدہ: نہیں ہوا"),
    "site_visit": ("Site visits and drawings: not done", "Site visits aur drawings: nahi hua", "سائٹ وزٹ اور ڈرائنگز: نہیں ہوا"),
}
HIRING_CLOSED = ("Hiring is not open yet", "Hiring abhi khuli nahi", "ہائرنگ ابھی کھلی نہیں")
OTHER_REFUSED = ("Step not done", "Yeh qadam nahi hua", "یہ مرحلہ نہیں ہوا")
REASONS = {
    "not_signed_in": ("Please sign in first", "Pehle sign in karein", "پہلے سائن ان کریں"),
    "one_change": ("One change in each message", "Har message mein aik hi tabdeeli", "ہر پیغام میں ایک ہی تبدیلی"),
    "ask_first": ("First I need the details", "Pehle tafseel chahiye", "پہلے تفصیل چاہیے"),
    "question": ("You asked a question, so no request was started", "Aap ne sawal poocha, is liye koi request shuru nahi ki",
                 "آپ نے سوال پوچھا، اس لیے کوئی درخواست شروع نہیں کی"),
    "schema": ("The request was not clear", "Request wazeh nahi thi", "درخواست واضح نہیں تھی"),
    "failed": ("Something went wrong", "Kuch masla ho gaya", "کچھ مسئلہ ہو گیا"),
    "shown_first": ("Please read the agreement first", "Pehle agreement parh lein", "پہلے معاہدہ پڑھ لیں"),
    "say_decision": ("Please write clearly: accept or reject", "Saaf likhein: accept ya reject", "صاف لکھیں: accept یا reject"),
    "concern": ("You raised a concern", "Aap ne aik khadsha bataya", "آپ نے ایک خدشہ بتایا"),
    "records": ("The records cannot be read right now", "Records abhi parhe nahi ja sakte", "ریکارڈ ابھی پڑھے نہیں جا سکتے"),
    "own_records": ("You can only see your own records", "Aap sirf apne records dekh sakte hain",
                    "آپ صرف اپنے ریکارڈ دیکھ سکتے ہیں"),
    "which_architect": ("More than one architect has that name", "Is naam ke aik se zyada architect hain",
                        "اس نام کے ایک سے زیادہ آرکیٹیکٹ ہیں"),
    "no_architect": ("No architect by that name", "Is naam ka koi architect nahi", "اس نام کا کوئی آرکیٹیکٹ نہیں"),
    "not_taking": ("The architect is not taking new projects", "Architect ki taraf se naye projects band hain",
                   "آرکیٹیکٹ کی طرف سے نئے پروجیکٹ بند ہیں"),
    "account_closed": ("This account is closed at the moment", "Yeh account is waqt band hai", "یہ اکاؤنٹ اس وقت بند ہے"),
    "open_consultation": ("You already have a consultation with this architect",
                          "Is architect ke saath aap ki consultation pehle se hai",
                          "اس آرکیٹیکٹ کے ساتھ آپ کی مشاورت پہلے سے ہے"),
    "past": ("That time has already passed", "Woh waqt guzar chuka hai", "وہ وقت گزر چکا ہے"),
    "window": ("That date is too far ahead", "Woh tareekh bohat door hai", "وہ تاریخ بہت دور ہے"),
    "not_free": ("The architect is not free then", "Us waqt architect free nahi", "اس وقت آرکیٹیکٹ فارغ نہیں"),
    "no_consultation": ("You have no consultation with this architect yet",
                        "Is architect ke saath abhi aap ki koi consultation nahi",
                        "اس آرکیٹیکٹ کے ساتھ ابھی آپ کی کوئی مشاورت نہیں"),
    "not_accepted": ("The architect has not accepted your consultation", "Architect ne aap ki consultation accept nahi ki",
                     "آرکیٹیکٹ نے آپ کی مشاورت قبول نہیں کی"),
    "not_confirmed": ("The architect has not confirmed the meeting", "Architect ne meeting confirm nahi ki",
                      "آرکیٹیکٹ نے میٹنگ کی تصدیق نہیں کی"),
    "meeting_ahead": ("The meeting has not started yet", "Meeting abhi shuru nahi hui", "ملاقات ابھی شروع نہیں ہوئی"),
    "meeting_confirmed": ("The architect already confirmed the meeting", "Architect meeting ki tasdeeq pehle hi kar chuke hain",
                          "آرکیٹیکٹ ملاقات کی تصدیق پہلے ہی کر چکے ہیں"),
    "meeting_asked": ("The architect was already asked", "Architect se pehle hi poocha ja chuka hai", "آرکیٹیکٹ سے پہلے ہی پوچھا جا چکا ہے"),
    "which_meeting": ("Two or more architects have not confirmed a meeting", "Do ya zyada architects ki tasdeeq baqi hai",
                      "دو یا زیادہ آرکیٹیکٹس کی تصدیق باقی ہے"),
    "no_meeting": ("No accepted consultation waits for this", "Koi accept ki hui consultation is ki muntazir nahi",
                   "کوئی قبول کی ہوئی مشاورت اس کی منتظر نہیں"),
    "pending_hire": ("You already sent this architect a hire request", "Is architect ko aap ki hire request pehle se gayi hui hai",
                     "اس آرکیٹیکٹ کو آپ کی ہائر کی درخواست پہلے ہی جا چکی ہے"),
    "waiting_agreement": ("This architect already accepted your hire request", "Is architect ne aap ki hire request pehle hi accept ki hai",
                          "اس آرکیٹیکٹ نے آپ کی ہائر کی درخواست پہلے ہی قبول کی ہے"),
    "rejected_agreement": ("You rejected this architect's agreement", "Aap ne is architect ka agreement reject kiya tha",
                           "آپ نے اس آرکیٹیکٹ کا معاہدہ مسترد کیا تھا"),
    "already_architect": ("This architect is already on your project", "Yeh architect pehle se aap ke project par hai",
                          "یہ آرکیٹیکٹ پہلے سے آپ کے پروجیکٹ پر ہے"),
    "no_agreement": ("There is no agreement from this architect", "Is architect ki taraf se koi agreement nahi",
                     "اس آرکیٹیکٹ کی طرف سے کوئی معاہدہ نہیں"),
    "decided": ("The agreement was already decided", "Is agreement ka faisla pehle hi ho chuka hai",
                "اس معاہدے کا فیصلہ پہلے ہی ہو چکا ہے"),
    "own_architect": ("Only your own project architect can visit", "Sirf aap ke project ka architect visit kar sakta hai",
                      "صرف آپ کے پروجیکٹ کا آرکیٹیکٹ وزٹ کر سکتا ہے"),
    "agreement_not_accepted": ("Your agreement is not accepted yet", "Aap ka agreement abhi accept nahi hua",
                               "آپ کا معاہدہ ابھی قبول نہیں ہوا"),
    "no_project": ("You have no active project yet", "Abhi aap ka koi active project nahi", "ابھی آپ کا کوئی فعال پروجیکٹ نہیں"),
    "day_ahead": ("A visit needs at least one day's notice", "Visit kam az kam aik din pehle maangein",
                  "وزٹ کم از کم ایک دن پہلے مانگیں"),
    "duration": ("A visit lasts 1 to 4 hours", "Visit 1 se 4 ghante ka hota hai", "وزٹ 1 سے 4 گھنٹے کا ہوتا ہے"),
    "hours": ("Visits run from 9 AM to 6 PM", "Visits 9 AM se 6 PM tak hote hain", "وزٹ صبح 9 سے شام 6 بجے تک ہوتے ہیں"),
    # 27 December 2026: another time for a visit (visit_time.py), then the drawings (drawings.py)
    "nothing_suggested": ("No suggested time waits for your answer", "Koi diya hua waqt aap ke jawab ka muntazir nahi",
                          "کوئی دیا ہوا وقت آپ کے جواب کا منتظر نہیں"),
    "suggestion_waits": ("The architect suggested another time, please answer it first", "Architect ne doosra waqt diya hai, pehle us ka jawab dein",
                         "آرکیٹیکٹ نے دوسرا وقت دیا ہے، پہلے اس کا جواب دیں"),
    "changed": ("It changed meanwhile, so nothing was saved", "Is dauran yeh badal gaya, is liye kuch save nahi hua",
                "اس دوران یہ بدل گیا، اس لیے کچھ محفوظ نہیں ہوا"),
    "visit_answered": ("This request was answered already", "Is request ka jawab diya ja chuka hai", "اس درخواست کا جواب دیا جا چکا ہے"),
    "same_time": ("That is the suggested time itself", "Yeh wahi diya hua waqt hai", "یہ وہی دیا ہوا وقت ہے"),
    # 31 December 2026: another time that the homeowner asks for (new_time.py)
    "same_now": ("It has this time already", "Is ka waqt pehle hi yehi hai", "اس کا وقت پہلے ہی یہی ہے"),
    "time_asked": ("The architect was asked for this time already", "Is waqt ke liye architect se pehle hi pooch chuke hain", "اس وقت کے لیے آرکیٹیکٹ سے پہلے ہی پوچھ چکے ہیں"),
    "time_limit": ("Another time was asked for 3 times already", "3 dafa doosra waqt maanga ja chuka hai", "3 دفعہ دوسرا وقت مانگا جا چکا ہے"),
    "nothing_to_move": ("There is nothing with a time that can change", "Aisa kuch nahi jis ka waqt badal sake", "ایسا کچھ نہیں جس کا وقت بدل سکے"),
    "not_movable": ("Its time cannot change any more", "Is ka waqt ab nahi badal sakta", "اس کا وقت اب نہیں بدل سکتا"),
    "no_wish": ("No request for another time is waiting", "Doosre waqt ki koi darkhwast baqi nahi", "دوسرے وقت کی کوئی درخواست باقی نہیں"),
    "no_drawing": ("The architect has not sent a drawing yet", "Architect ne abhi koi drawing nahi bheji", "آرکیٹیکٹ نے ابھی کوئی ڈرائنگ نہیں بھیجی"),
    "not_opened": ("Please look at the drawing first", "Pehle drawing dekh lein", "پہلے ڈرائنگ دیکھ لیں"),
    "drawing_asked": ("The architect was already asked", "Architect se pehle hi kaha ja chuka hai", "آرکیٹیکٹ سے پہلے ہی کہا جا چکا ہے"),
    "drawing_there": ("The drawing is here already", "Drawing pehle hi aa chuki hai", "ڈرائنگ پہلے ہی آ چکی ہے"),
    "drawing_answered": ("You already answered this drawing", "Aap is drawing ka jawab de chuke hain", "آپ اس ڈرائنگ کا جواب دے چکے ہیں"),
    "say_changes": ("I asked you what should change", "Main ne poocha ke kya badalna chahiye", "میں نے پوچھا کہ کیا بدلنا چاہیے"),
    "which_project": ("You have more than one project", "Aap ke aik se zyada project hain", "آپ کے ایک سے زیادہ پروجیکٹ ہیں"),
    "no_version": ("There is no such version", "Aisa koi version nahi", "ایسا کوئی ورژن نہیں"),
    "all_stages": ("All four stages are approved", "Charon stages approve ho chuki hain", "چاروں مراحل منظور ہو چکے ہیں"),
    "own_drawings": ("Drawings come only from your own project architect", "Drawings sirf aap ke apne project architect se aati hain",
                     "ڈرائنگز صرف آپ کے اپنے پروجیکٹ آرکیٹیکٹ سے آتی ہیں"),
    "missing": ("A detail is missing or not clear", "Koi tafseel reh gayi ya wazeh nahi", "کوئی تفصیل رہ گئی یا واضح نہیں"),
    "other": ("It is not possible right now", "Abhi yeh mumkin nahi", "ابھی یہ ممکن نہیں"),
}
LOCKS = {"One change": "one_change", "Ask first": "ask_first", "Schema check": "schema"}
# The first pattern that fits the error text wins (tools.py and agent.py write them).
PATTERNS = [
    ("not_signed_in", r"not signed in"), ("one_change", r"^One change per message"), ("ask_first", r"^Ask first"),
    ("question", r"^The homeowner asked a question"),
    ("schema", r"^Schema check|^Unknown tool|^Wrong inputs"), ("failed", r"^The tool \w+ failed"),
    ("shown_first", r"must be shown to the homeowner first|was not shown|has not been shown to the homeowner"),
    ("say_decision", r"has not clearly said accept or reject|decision must be accept or reject"),
    ("concern", r"raised a concern"),
    ("records", r"cannot be read|could not be read|appears twice|has a broken|record has a broken"),
    ("changed", r"changed meanwhile|or there is a newer one"), ("visit_answered", r"was answered meanwhile"),
    ("nothing_suggested", r"^No suggested time waits"), ("suggestion_waits", r"and that waits for the homeowner's answer"),
    ("same_time", r"^This is the suggested time"),
    ("same_now", r"^It has this time already"), ("time_asked", r"was asked for this time already"), ("time_limit", r"asked for another time \d+ times already"),
    ("nothing_to_move", r"has nothing with a time that could be moved"), ("not_movable", r"cannot be moved any more"), ("no_wish", r"^No wish for another time"),
    ("no_drawing", r"has not sent a drawing yet"), ("not_opened", r"has not opened this drawing"),
    ("drawing_there", r"^The drawing of this stage"), ("drawing_answered", r"^This drawing was answered"), ("say_changes", r"what should change|^At most \d+ changes"),
    ("which_project", r"^There is more than one project"), ("no_version", r"no such version"), ("all_stages", r"^All four stages"),
    ("own_drawings", r"^Drawings come from the person's own"), ("drawing_asked", r"was already asked on"),
    ("own_records", r"only see their own records"), ("which_architect", r"More than one architect fits"),
    ("no_architect", r"There is no architect called"), ("not_taking", r"not taking new projects"), ("account_closed", r"^The account of .+ is closed at the moment"),
    ("open_consultation", r"already has a \w+ consultation"), ("past", r"already passed"),
    ("window", r"up to \d+ days ahead"),
    ("not_free", r"has no slot on|is already booked on|cannot be booked on|is busy then|is not free then"),
    ("no_consultation", r"has no consultation with"), ("not_accepted", r"is \w+, not accepted"),
    ("meeting_ahead", r"asked to confirm it only after it has started"), ("meeting_confirmed", r"is already confirmed by"),
    ("meeting_asked", r"was already asked to confirm the meeting"),
    ("which_meeting", r"^Meetings with more than one architect"), ("no_meeting", r"no accepted consultation that waits"),
    ("not_confirmed", r"has not confirmed that the meeting was held"), ("pending_hire", r"is already pending \(sent on"),
    ("rejected_agreement", r"and agreement \S+ was rejected"),
    ("waiting_agreement", r"already accepted the hire request"), ("already_architect", r"already the homeowner's architect"),
    ("no_agreement", r"There is no agreement from"), ("decided", r"already (accepted|rejected) on"),
    ("own_architect", r"your own project architect"), ("agreement_not_accepted", r"agreement is not accepted yet"),
    ("no_project", r"has no active project"), ("day_ahead", r"at least one day ahead"),
    ("duration", r"1 to 4 hours|duration is missing"), ("hours", r"between 09:00 AM and 06:00 PM"),
    ("missing", r"is missing|longer than|not clear|English letters|one of the four fixed reasons|plot size|needs the name|"
                r"city name"),
]


def reason_key(result: dict, lock: str = "") -> str:
    """Which fixed reason a refusal gets, from the lock that stepped in or the code's own error text; "" when none fits."""
    if lock in LOCKS:
        return LOCKS[lock]
    if result.get("reservation"):
        return "concern"
    text = str(result.get("error") or "")
    return next((key for key, pattern in PATTERNS if re.search(pattern, text)), "")


def _step(mark: str, text: str, detail: str = "") -> dict:
    return {"mark": mark, "text": text, "detail": detail}


def _many(pair: tuple, count: int, **values) -> str:
    return pair[count != 1].format(k=count, **values)


def _done(step: str, result: dict, n: int) -> tuple[str, str]:
    """The sentence and detail of a step that ran, from its result."""
    if step == "find_architects_search":
        found = result.get("architects") or []
        if not found:
            others = len(result.get("architects_in_other_cities") or []) + int(result.get("more_in_other_cities") or 0)
            return (_many(OTHER_CITIES[n], others) if others else NO_ARCHITECTS[n]), ""
        cities = {a.get("city") for a in found}
        if len(cities) == 1 and all(cities):
            return _many(ARCHITECTS_IN[n], len(found), city=cities.pop()), ""
        return _many(ARCHITECTS[n], len(found)), ""
    if step == "find_architects_free_times":
        count = len(result.get("free_slots") or []) + int(result.get("more_free_slots") or 0)
        return (_many(TIMES[n], count) if count else NO_TIMES[n]), ""
    if step == "find_architects_portfolio":
        return PORTFOLIO[n].format(architect=result.get("architect", "")), ""
    if step == "consultation_list":
        mine = result.get("consultations") or []
        if len(mine) == 1:
            one = mine[0]
            when = friendly_time.appointment(one.get("date"), one.get("time"), LANGUAGES[n])
            status = STATUS_WORDS.get(one.get("status"), (one.get("status", ""),) * 3)[n]
            return YOURS_WITH[n].format(architect=one.get("architect", "")), f"{when}, {status}"
        if mine:
            return _many(CONSULTATIONS[n], len(mine)), ""
        return (NOT_READ[n] if result.get("records_not_readable") else NO_CONSULTATIONS[n]), ""
    if step == "hiring_list":
        hires = result.get("hire_requests") or []
        if hires:
            return _many(HIRES[n], len(hires)), ""
        return (NOT_READ[n] if result.get("records_not_readable") else NO_HIRES[n]), ""
    if step == project_status.READ:
        made = project_status.card(result, LANGUAGES[n])
        if made is None:
            return NOT_READ[n], ""
        begun = result[project_status.SCREEN]["ways"]
        return (WHOLE_STATUS[n].format(d=made["done"], n=made["of"]) if begun else NO_STATUS[n]), made["health_word"] if begun else ""
    if step == "hiring_show_agreement":
        if result.get("agreement"):
            return YOUR_AGREEMENT[n].format(architect=result["agreement"].get("architect", "")), ""
        if result.get("agreements"):
            return _many(AGREEMENTS[n], len(result["agreements"])), ""
        return (NOT_READ[n] if result.get("records_not_readable") else NO_AGREEMENT[n]), ""
    if step == "site_visit_list":
        visits = result.get("visits") or []
        reports = sum(isinstance(v.get("report"), dict) for v in visits)
        if visits:
            text = _many(VISITS[n], len(visits))
            return (text + AND[n] + _many(REPORTS[n], reports) if reports else text), ""
        return (NOT_READ[n] if result.get("records_not_readable") else NO_VISITS[n]), ""
    if step == "site_visit_drawings":
        found = result.get("drawings") or []
        return (_many(DRAWINGS[n], len(found)) if found else (NOT_READ if result.get("records_not_readable") else NO_DRAWINGS)[n]), ""
    if step == "rules_and_fees":
        if not result.get("found"):
            return NOTHING_CLOSE[n], ""
        return _many(SECTIONS[n], len(result.get("sections") or [])), ""
    if step == "hiring_decide":
        return DECIDED.get(result.get("status"), OTHER_DONE)[n], ""
    return SENT.get(step, OTHER_DONE)[n], ""


def line(event: dict, language: str) -> dict:
    """The finished step of one tool call: its mark (done, lock or wait), the sentence and a detail, from the result."""
    n = LANGUAGES.index(language) if language in LANGUAGES else 0
    step, result = event.get("name", ""), event.get("result") or {}
    if result.get("needs_confirmation"):
        return _step("wait", ASKED.get(step, OTHER_DONE)[n], WAITING[n])
    if result.get("asks") or (result.get("why") in ASKED_BACK and result.get("item", result.get("items"))):   # project_facts.py, new_time.py: a question, no refusal
        return _step("done", ASKED.get(step, OTHER_DONE)[n], ASKS_YOU[n])
    if not result.get("ok"):
        key = reason_key(result, event.get("lock", "")) or "other"
        closed = step == "hiring_send_request" and key in ("no_consultation", "not_accepted", "not_confirmed")
        title = HIRING_CLOSED if closed else REFUSED.get(step, OTHER_REFUSED)
        return _step("lock", title[n], REASONS[key][n])
    if result.get("already_done"):
        return _step("done", ALREADY[n], NOTHING_TWICE[n])
    return _step("done", *_done(step, result, n))


class Nowhere:
    """A place on the page that takes every drawing and shows nothing."""

    def __getattr__(self, name: str):
        return lambda *args, **kwargs: self


class Page:
    """
    The page while an answer is made (app.ask). When the person presses or writes something in that time, Streamlit stops the page
    at its next drawing: the question stayed without an answer, what was just saved without a word, and Gemini's memory had a call
    without its result, so it refused every message after that. So a turn draws only through draw(). From the first stop on
    nothing more is drawn, the answer is finished and kept, and then the page does what was pressed.
    """

    def __init__(self):
        self.stopped = False

    def draw(self, what, *args, **kwargs):
        """What this drawing call gives, or a place that shows nothing."""
        if not self.stopped:
            try:
                return what(*args, **kwargs)
            except StopException:   # the next run of the page has begun already, beside this one, and waits (app.py), or the tab is closed
                self.stopped = True
            except RerunException as wish:   # it begins when this one ends (runner.fastReruns = false): Streamlit gets the wish back
                self.stopped = True
                get_script_run_ctx().script_requests.request_rerun(wish.rerun_data)
        return Nowhere()


class Live:
    """
    The steps of one turn while it runs, one slot each: a running step is a status, a finished one an expander that holds
    its detail. events is the turn's own list, filled by the agent as it works; words are the running words of the reading,
    of the first call to Gemini and of the call that writes the reply (one_turn.STATUS, in this language). Every drawing goes
    through page (Page).
    """

    def __init__(self, place, language: str, events: list, words: dict, page: Page):
        self.language = language if language in LANGUAGES else "english"
        self.n, self.events, self.draw = LANGUAGES.index(self.language), events, page.draw
        self.box = self.draw(place.container, key="bidi_check_rtl_steps_live" if self.language == "urdu_script" else "bidi_steps_live")
        self.words = words
        self.running = None        # [kind ("read", "call", "tool" or "write"), its slot, its status box, its label]
        self.steps, self.shown = [], 0   # the finished steps, and how many events have one
        self.called = self.checked = False

    def _start(self, kind: str, label: str):
        slot = self.draw(self.box.empty)

        def status():
            with slot:
                return st.status(label, type="step", state="running")
        self.running = [kind, slot, self.draw(status), label]

    def _label(self, label: str):
        if label != self.running[3]:
            self.draw(self.running[2].update, label=label)
            self.running[3] = label

    def _end(self, step: dict):
        """The running step ends: its slot shows the finished one."""
        slot = self.running[1] if self.running else self.draw(self.box.empty)
        self.running = None
        key = f"step_{step['mark']}_{len(self.steps)}"
        self.steps.append(step)
        self.draw(slot.empty)
        shown = self.draw(slot.expander, self._shown(step["text"]), type="step", key=key, icon=MARKS[step["mark"]][1])
        self.draw(shown.caption, self._shown(step["detail"]) if step["detail"] else "\u00a0")   # a step needs something inside

    def _shown(self, text: str) -> str:
        text = markup.screen_text(text)
        return markup.isolate_english(text) if self.language == "urdu_script" else text

    def _settle(self):
        """The running step ends when the next real event comes: the reading and the first call end, a tool gets its result's
        line. A later call that was writing and asked for another tool leaves no step."""
        kind = self.running[0] if self.running else ""
        if kind == "read":
            self._end(_step("done", READ[self.n], LANGUAGE_WORD[self.n]))
        elif kind == "call":
            self._end(_step("done", CALLED[self.n], ITS_PART[self.n]))
        elif kind == "write":
            self.draw(self.running[1].empty)
            self.running = None
        while len(self.events) > self.shown:   # the tool that just ran (or a Yes pressed twice, which ran nothing)
            self.shown += 1
            self._end(line(self.events[self.shown - 1], self.language))

    def tool(self, label: str):
        """A tool call starts (agent's on_tool)."""
        self._settle()
        self._start("tool", label + "...")

    def tools_done(self):
        """The tools of a round have run (agent.tools_done_to)."""
        self._settle()

    def told(self, what: str, number: int = 1, again: bool = False, slow: bool = False):
        """The agent's own events (agent.turn_watch_to): the message is read, a Gemini try starts, or the reply check starts."""
        if what == "read":
            return self._start("read", self.words["reading"])
        if what == "check":
            self.checked = True
            if self.running and self.running[0] == "write":
                self._label(self.words["writing"])
            else:
                self._settle()
                self._start("write", self.words["writing"])
            return
        kind = "write" if self.called else "call"
        if number > 1:   # a retry: the running step says so
            words = RETRY["again" if again else "slow"] if slow else RETRY["switch"]
            if self.running:
                self._label(words[self.n] + "...")
            else:
                self._start(kind, words[self.n] + "...")
        elif not self.running or self.running[0] == "read":
            self._settle()
            self._start(kind, self.words["writing" if self.called else "calling"])
        self.called = True

    def finish(self, failed: bool, check: dict | None) -> list[dict]:
        """The turn is over: the last step ends. Returns the finished steps, to keep with the answer."""
        if failed and self.running:
            self._end(_step("lock", FAILED[self.n]))
        elif self.checked and check and self.running and self.running[0] == "write":
            state = check.get("state") if check.get("state") in CHECKED else "checked"
            self._end(_step("done", WROTE[self.n], CHECKED[state][self.n]))
        else:
            self._settle()
        return self.steps


def fold(message: dict, number: int):
    """The one line "What I did", above the reply; opened, one line per real step. Kept with the answer in the chat."""
    language = message.get("language") if message.get("language") in LANGUAGES else "english"
    n = LANGUAGES.index(language)
    steps = message.get("steps")
    if steps is None:   # a chat saved before the live steps: its tool calls
        steps = [line(event, language) for event in message.get("events") or []]
    if not steps:
        return
    urdu = language == "urdu_script"
    count = f"{len(steps)} {COUNT[n][len(steps) != 1]}"
    seconds = f" · {message['seconds']:.1f} s" if message.get("seconds") else ""
    # Phase 9c: in Urdu "4.1 s" showed as "s 4.1"; the English parts keep their order
    with st.expander(markup.isolate_english(f"{TITLE[n]} · {count}{seconds}"), type="compact"):
        with st.container(key=f"bidi_check_rtl_steps{number}" if urdu else f"bidi_steps{number}", gap="xxsmall"):
            for step in steps:
                shown = lambda text: (markup.isolate_english(markup.screen_text(text)) if urdu   # noqa: E731
                                      else markup.screen_text(text))
                detail = f" :gray[{shown(step['detail'])}]" if step.get("detail") else ""
                st.markdown(f"{MARKS[step['mark']][0]} {shown(step['text'])}{'۔' if urdu else '.'}{detail}")
            if message.get("server"):   # a tool of this answer ran there
                st.caption(markup.isolate_english(THROUGH_SERVER[n]) if urdu else THROUGH_SERVER[n])
