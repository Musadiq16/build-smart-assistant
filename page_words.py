# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
The language switch of the homeowner's page (27 December 2026): Auto, English, Roman Urdu or اردو.

Auto is the page as it was: English labels, and each reply in the language of the person's message. With a chosen language the
login page, the labels, the start cards and every reply are in it, whatever the person types: someone who writes Roman Urdu can
read Urdu. The choice is kept for the account (language_choice.py). The architect's page and the admin panel stay in English.

    begin(homeowner)    at the start of every run, before anything is drawn: the choice of this browser session
    for_account(me)     after the login: the choice this account made before, or the one just made on the login page
    switch(place)       the switch itself
    say(text)           a fixed text of the page. The English text is the key, so English never changes; {name} is filled in

A text of the assistant (steps, cards, notices, replies) has its three languages in its own file, as before.
"""
import re

import language
import language_choice

AUTO = "auto"
OPTIONS = (AUTO, "english", "roman_urdu", "urdu_script")
NAMES = {AUTO: "Auto", "english": "English", "roman_urdu": "Roman Urdu", "urdu_script": "اردو"}
HELP = ("Auto: I answer in the language you write in. With a language of your choice, the page and my answers are in it.\n\n"
        "Auto: jis zaban mein aap likhein, usi mein jawab. Zaban chun lein to page aur jawab usi mein honge.\n\n"
        "\u2067Auto: جس زبان میں آپ لکھیں، اسی میں جواب۔ زبان چن لیں تو صفحہ اور جواب اسی میں ہوں گے۔\u2069")

# The switch: one line in the sidebar, and the same order on an Urdu page.
STYLE = """<style>
[class*="st-key-language_switch_"] [role="radiogroup"] { direction: ltr; flex-wrap: nowrap; }
[class*="st-key-language_switch_side"] [role="radio"] { padding: 0.1rem 0.3rem; min-height: 2.25rem; }
[class*="st-key-language_switch_side"] [role="radio"] p { font-size: 0.875rem; }
</style>"""
# The page itself from right to left when it is in Urdu script. Texts keep their own direction (app.DIRECTION_STYLE).
RTL_STYLE = """<style>
[data-testid="stMainBlockContainer"], [data-testid="stBottomBlockContainer"], [data-testid="stSidebarUserContent"] { direction: rtl; }
[data-testid="stMainBlockContainer"] :is(h1, h2, h3, p, label), [data-testid="stSidebarUserContent"] :is(h1, h2, h3, p, label) { text-align: start; }
[data-testid="stTextInput"] input, [data-testid="stSelectbox"] div[data-baseweb] { text-align: start; }
:is([class*="st-key-start_rows_"], [class*="st-key-demo_rows_"]) button [data-testid="stIconMaterial"] { transform: scaleX(-1) !important; }
.st-key-home_page button[role="radio"]:first-child { border-radius: 0 8px 8px 0; }   /* the round corners are on the outside here too */
.st-key-home_page button[role="radio"]:last-child { border-radius: 8px 0 0 8px; }
</style>"""

WORDS = {   # the English text: (Roman Urdu, Urdu script)
    # ---------- the login page (access.py) ----------
    "Log in to Build Smart": ("Build Smart mein log in karein", "بلڈ سمارٹ میں لاگ اِن کریں"),
    "Log in to chat with the Build Smart AI Assistant. Your chats and requests are only yours.": (
        "Build Smart AI Assistant se baat karne ke liye log in karein. Aap ki chats aur requests sirf aap ki hain.",
        "بلڈ سمارٹ اے آئی اسسٹنٹ سے بات کرنے کے لیے لاگ اِن کریں۔ آپ کی چیٹس اور درخواستیں صرف آپ کی ہیں۔"),
    "This is a demo copy: the homeowners, bookings and projects in it are made up. Log in with the demo login you received, or sign up with "
    "made-up details. What you save here goes away when the app starts again.": (
        "Yeh ek demo copy hai: is ke homeowners, bookings aur projects farzi hain. Jo demo login aap ko mila hai us se log in karein, ya farzi "
        "details se naya account banayein. App dobara shuru hone par yahan save ki hui cheezein khatam ho jati hain.",
        "یہ ایک ڈیمو کاپی ہے: اس کے گھر بنوانے والے لوگ، بکنگز اور پروجیکٹ فرضی ہیں۔ جو ڈیمو لاگ اِن آپ کو ملا ہے اس سے لاگ اِن کریں، یا فرضی "
        "تفصیلات سے نیا اکاؤنٹ بنائیں۔ ایپ دوبارہ شروع ہونے پر یہاں محفوظ کی ہوئی چیزیں ختم ہو جاتی ہیں۔"),
    "Look around without a password": ("Password ke baghair dekhein", "پاس ورڈ کے بغیر دیکھیں"),
    "These people are made up for the demo. Choose one, or log in below.": (
        "Yeh log demo ke liye farzi hain. Kisi ek ko chunein, ya neeche log in karein.", "یہ لوگ ڈیمو کے لیے فرضی ہیں۔ کسی ایک کو چنیں، یا نیچے لاگ اِن کریں۔"),
    "What you send waits on the architect side. That side and the admin panel are in the side panel. On a phone, the two arrows at the top open it.": (
        "Aap jo bhejein ge woh architect side par intezar karega. Architect side aur admin panel side panel mein hain. Phone par upar wale do teer "
        "isay kholte hain.",
        "آپ جو بھیجیں گے وہ آرکیٹیکٹ والے صفحے پر انتظار کرے گا۔ وہ صفحہ اور ایڈمن پینل سائیڈ پینل میں ہیں۔ فون پر اوپر والے دو تیر اسے کھولتے "
        "ہیں۔"),
    "This is a demo, so please use made-up details. What you save here goes away when the app starts again.": (
        "Yeh ek demo hai, is liye farzi details likhein. App dobara shuru hone par yahan save ki hui cheezein khatam ho jati hain.",
        "یہ ایک ڈیمو ہے، اس لیے فرضی تفصیلات لکھیں۔ ایپ دوبارہ شروع ہونے پر یہاں محفوظ کی ہوئی چیزیں ختم ہو جاتی ہیں۔"),
    "A project with drawings and site visits": ("Drawings aur site visits wala project", "ڈرائنگز اور سائٹ وزٹس والا پروجیکٹ"),
    "An agreement waits for the answer": ("Agreement jawab ka intezar kar raha hai", "معاہدہ جواب کا منتظر ہے"),
    "Has met the architect, hiring comes next": ("Architect se mil chuke hain, ab hiring", "آرکیٹیکٹ سے مل چکے ہیں، اب ہائرنگ"),
    "Waits for the report of a site visit": ("Site visit ki report ka intezar hai", "سائٹ وزٹ کی رپورٹ کا انتظار ہے"),
    "This demo account is closed at the moment. Please choose another one, or log in.": (
        "Yeh demo account abhi band hai. Koi aur chunein, ya log in karein.", "یہ ڈیمو اکاؤنٹ ابھی بند ہے۔ کوئی اور چنیں، یا لاگ اِن کریں۔"),
    "Log in": ("Log in", "لاگ اِن"),
    "Sign up": ("Naya account banayein", "نیا اکاؤنٹ بنائیں"),
    "Who are you?": ("Aap kaun hain?", "آپ کون ہیں؟"),
    "I want to build": ("Mujhe ghar banwana hai", "مجھے گھر بنوانا ہے"),
    "I am an architect": ("Main architect hoon", "میں آرکیٹیکٹ ہوں"),
    "Your email": ("Aap ki email", "آپ کی ای میل"),
    "Password": ("Password", "پاس ورڈ"),
    "Your name (English letters)": ("Aap ka naam (English haroof mein)", "آپ کا نام (انگریزی حروف میں)"),
    "Your city": ("Aap ka shehar", "آپ کا شہر"),
    "Other city": ("Koi aur shehar", "کوئی اور شہر"),
    "If your city is not in the list, write it here (letters and spaces only)": (
        "Agar aap ka shehar list mein nahi hai to yahan likhein (sirf English haroof aur space)",
        "اگر آپ کا شہر فہرست میں نہیں ہے تو یہاں لکھیں (صرف انگریزی حروف اور خالی جگہ)"),
    "Password (at least 8 characters)": ("Password (kam az kam 8 haroof)", "پاس ورڈ (کم از کم 8 حروف)"),
    "Password again": ("Password dobara", "پاس ورڈ دوبارہ"),
    "Please choose your city, or write it if it is not in the list.": ("Barah-e-karam apna shehar chunein, ya list mein na ho to likh dein.",
                                                                       "براہ کرم اپنا شہر چنیں، یا فہرست میں نہ ہو تو لکھ دیں۔"),
    "The two passwords are not the same.": ("Dono passwords ek jaise nahi hain.", "دونوں پاس ورڈ ایک جیسے نہیں ہیں۔"),
    "Old password": ("Purana password", "پرانا پاس ورڈ"),
    "Your current (temporary) password": ("Aap ka maujooda (aarzi) password", "آپ کا موجودہ (عارضی) پاس ورڈ"),
    "New password (at least 8 characters)": ("Naya password (kam az kam 8 haroof)", "نیا پاس ورڈ (کم از کم 8 حروف)"),
    "New password again": ("Naya password dobara", "نیا پاس ورڈ دوبارہ"),
    "Change password": ("Password badlein", "پاس ورڈ بدلیں"),
    "The two new passwords are not the same.": ("Dono naye passwords ek jaise nahi hain.", "دونوں نئے پاس ورڈ ایک جیسے نہیں ہیں۔"),
    "Choose a new password": ("Naya password chunein", "نیا پاس ورڈ چنیں"),
    "Your password was set for you. Please choose your own password now. The screen opens after that.": (
        "Aap ka password aap ke liye rakha gaya tha. Ab apna password khud chunein. Us ke baad screen khulegi.",
        "آپ کا پاس ورڈ آپ کے لیے رکھا گیا تھا۔ اب اپنا پاس ورڈ خود چنیں۔ اس کے بعد اسکرین کھلے گی۔"),
    "Logged in as **{name}** (homeowner)": ("**{name}** ke naam se log in", "**{name}** کے نام سے لاگ اِن"),
    "Your password was changed.": ("Aap ka password badal gaya hai.", "آپ کا پاس ورڈ بدل گیا ہے۔"),
    "Account": ("Account", "اکاؤنٹ"),
    "Change my password": ("Apna password badlein", "اپنا پاس ورڈ بدلیں"),
    "Log out": ("Log out", "لاگ آؤٹ"),
    # ---------- what an account answers (accounts.py) ----------
    "The login or password is not right.": ("Login ya password durust nahi hai.", "لاگ اِن یا پاس ورڈ درست نہیں ہے۔"),
    "The login cannot be checked at this moment. Please try again in a minute.": (
        "Is waqt login check nahi ho sakta. Ek minute baad dobara koshish karein.",
        "اس وقت لاگ اِن چیک نہیں ہو سکتا۔ ایک منٹ بعد دوبارہ کوشش کریں۔"),
    "Too many wrong tries. Please wait {n} minute and try again.": (
        "Bohat dafa ghalat likha gaya. {n} minute ruk kar dobara koshish karein.",
        "کئی بار غلط لکھا گیا۔ {n} منٹ رک کر دوبارہ کوشش کریں۔"),
    "Too many wrong tries. Please wait {n} minutes and try again.": (
        "Bohat dafa ghalat likha gaya. {n} minute ruk kar dobara koshish karein.",
        "کئی بار غلط لکھا گیا۔ {n} منٹ رک کر دوبارہ کوشش کریں۔"),
    "Too many new accounts were made in the last hour. Please try again later.": (
        "Pichhle ek ghante mein bohat se naye accounts ban chuke hain. Thori der baad koshish karein.",
        "پچھلے ایک گھنٹے میں بہت سے نئے اکاؤنٹ بن چکے ہیں۔ تھوڑی دیر بعد کوشش کریں۔"),
    "Too many new accounts were made in the last 24 hours. Please try again tomorrow.": (
        "Pichhle 24 ghanton mein bohat se naye accounts ban chuke hain. Kal dobara koshish karein.",
        "پچھلے 24 گھنٹوں میں بہت سے نئے اکاؤنٹ بن چکے ہیں۔ کل دوبارہ کوشش کریں۔"),
    "The password must have at least {n} characters.": ("Password mein kam az kam {n} haroof hone chahiyein.",
                                                       "پاس ورڈ میں کم از کم {n} حروف ہونے چاہییں۔"),
    "The password is too long (at most {n} bytes).": ("Password bohat lamba hai (zyada se zyada {n} bytes).",
                                                     "پاس ورڈ بہت لمبا ہے (زیادہ سے زیادہ {n} بائٹس)۔"),
    "The password must not be the same as your name, email or login name.": (
        "Password aap ke naam, email ya login name jaisa nahi hona chahiye.",
        "پاس ورڈ آپ کے نام، ای میل یا لاگ اِن نام جیسا نہیں ہونا چاہیے۔"),
    "This password is one of the first that people try. Please choose another one, for example three words that only you put together.": (
        "Yeh password un mein se hai jo log sab se pehle try karte hain. Koi aur chunein, jaise teen lafz jo sirf aap ne jore hon.",
        "یہ پاس ورڈ ان میں سے ہے جو لوگ سب سے پہلے آزماتے ہیں۔ کوئی اور چنیں، جیسے تین لفظ جو صرف آپ نے جوڑے ہوں۔"),
    "Please write your name in English letters (2 to 60 characters).": (
        "Barah-e-karam apna naam English haroof mein likhein (2 se 60 haroof).",
        "براہ کرم اپنا نام انگریزی حروف میں لکھیں (2 سے 60 حروف)۔"),
    "Please write the city with letters and spaces only (at most 40 characters).": (
        "Barah-e-karam shehar ka naam sirf English haroof aur space se likhein (zyada se zyada 40 haroof).",
        "براہ کرم شہر کا نام صرف انگریزی حروف اور خالی جگہ سے لکھیں (زیادہ سے زیادہ 40 حروف)۔"),
    "Please write a real email address.": ("Barah-e-karam durust email address likhein.", "براہ کرم درست ای میل پتہ لکھیں۔"),
    "This email already has an account. Please log in instead.": (
        "Is email ka account pehle se hai. Barah-e-karam log in karein.",
        "اس ای میل کا اکاؤنٹ پہلے سے ہے۔ براہ کرم لاگ اِن کریں۔"),
    "The old password is not right.": ("Purana password durust nahi hai.", "پرانا پاس ورڈ درست نہیں ہے۔"),
    # ---------- the chat page (app.py) ----------
    "New chat": ("Nayi chat", "نئی چیٹ"),
    "Delete this chat": ("Yeh chat delete karein", "یہ چیٹ حذف کریں"),
    "Build Smart AI Assistant": ("Build Smart AI Assistant", "بلڈ سمارٹ اے آئی اسسٹنٹ"),
    "Ask in English, اردو or Roman Urdu. I always ask you before I save anything.": (
        "English, اردو ya Roman Urdu mein poochein. Kuch bhi save karne se pehle main hamesha aap se poochta hoon.",
        "انگریزی، اردو یا رومن اردو میں پوچھیں۔ کچھ بھی محفوظ کرنے سے پہلے میں ہمیشہ آپ سے پوچھتا ہوں۔"),
    "Type your message": ("Apna paigham likhein", "اپنا پیغام لکھیں"),
    "Assalam o Alaikum! How can I help with your building project? Try one of these, or type your own:": (
        "Assalam o Alaikum! Aap ke building project mein kya madad karoon? In mein se kuch chunein, ya apna sawal likhein:",
        "السلام علیکم! آپ کے تعمیراتی پروجیکٹ میں کیا مدد کروں؟ ان میں سے کچھ چنیں، یا اپنا سوال لکھیں:"),
    "Names, dates and amounts in my answers are checked automatically.": (
        "Mere jawabon mein naam, tareekhein aur raqmein khud ba khud check hoti hain.",
        "میرے جوابات میں نام، تاریخیں اور رقمیں خودکار طور پر جانچی جاتی ہیں۔"),
    "A good answer": ("Acha jawab", "اچھا جواب"),
    "Something was wrong": ("Kuch ghalat tha", "کچھ غلط تھا"),
    "Thank you for the feedback.": ("Aap ki raye ka shukriya.", "آپ کی رائے کا شکریہ۔"),
    "Thank you. The Build Smart team will look at this answer.": ("Shukriya. Build Smart ki team is jawab ko dekhegi.",
                                                                 "شکریہ۔ بلڈ سمارٹ کی ٹیم اس جواب کو دیکھے گی۔"),
    "Your feedback could not be saved this time. The chat works as before.": (
        "Is dafa aap ki raye save nahi ho saki. Chat pehle ki tarah chalti hai.",
        "اس بار آپ کی رائے محفوظ نہیں ہو سکی۔ چیٹ پہلے کی طرح چلتی ہے۔"),
    "What was wrong with this answer? (optional)": ("Is jawab mein kya ghalat tha? (zaroori nahi)",
                                                   "اس جواب میں کیا غلط تھا؟ (ضروری نہیں)"),
    "The facts are wrong": ("Maloomat ghalat hain", "معلومات غلط ہیں"),
    "Not what I asked": ("Main ne kuch aur poocha tha", "میں نے کچھ اور پوچھا تھا"),
    "Something is missing": ("Kuch reh gaya hai", "کچھ رہ گیا ہے"),
    "Hard to understand": ("Samajhna mushkil hai", "سمجھنا مشکل ہے"),
    "In your own words (optional)": ("Apne alfaaz mein (zaroori nahi)", "اپنے الفاظ میں (ضروری نہیں)"),
    "Send": ("Bhejein", "بھیجیں"),
    # ---------- the buttons of the start cards ----------
    "Find an architect": ("Architect dhoondein", "آرکیٹیکٹ تلاش کریں"),
    "Who is free?": ("Kaun free hai?", "کون فارغ ہے؟"),
    "See a portfolio": ("Portfolio dekhein", "پورٹ فولیو دیکھیں"),
    "Book a consultation": ("Consultation book karein", "مشاورت بک کریں"),
    "My consultations": ("Meri consultations", "میری مشاورتیں"),
    "Hire an architect": ("Architect hire karein", "آرکیٹیکٹ کو ہائر کریں"),
    "My agreement": ("Mera agreement", "میرا معاہدہ"),
    "Ask for a site visit": ("Site visit ki request karein", "سائٹ وزٹ کی درخواست کریں"),
    "Site visit report": ("Site visit report", "سائٹ وزٹ کی رپورٹ"),
    "My drawings": ("Meri drawings", "میری ڈرائنگز"),
    "How hiring works": ("Hiring kaise hoti hai", "ہائرنگ کیسے ہوتی ہے"),
    "Rules and fees": ("Rules aur fees", "قواعد اور فیس"),
    # ---------- Report a problem (conduct_ui.py, conduct.py) ----------
    "Your account is blocked by the Build Smart team.": ("Build Smart ki team ne aap ka account band kar diya hai.",
                                                        "بلڈ سمارٹ کی ٹیم نے آپ کا اکاؤنٹ بند کر دیا ہے۔"),
    "Reason": ("Wajah", "وجہ"),
    "Report a problem": ("Masla batayein", "مسئلہ بتائیں"),
    "Only the Build Smart team reads this. The other person is not told who wrote it.": (
        "Yeh sirf Build Smart ki team parhti hai. Doosre shakhs ko nahi bataya jata ke kis ne likha.",
        "یہ صرف بلڈ سمارٹ کی ٹیم پڑھتی ہے۔ دوسرے شخص کو نہیں بتایا جاتا کہ کس نے لکھا۔"),
    "Who is it about?": ("Yeh kis ke baare mein hai?", "یہ کس کے بارے میں ہے؟"),
    "The app, or something else": ("App, ya koi aur baat", "ایپ، یا کوئی اور بات"),
    "What is the problem?": ("Kya masla hai?", "کیا مسئلہ ہے؟"),
    "Please choose": ("Yahan se chunein", "یہاں سے چنیں"),
    "Rude or offensive words": ("Badtameezi ya bura bartao", "بدتمیزی یا برا برتاؤ"),
    "Did not come to a meeting or a visit": ("Meeting ya visit par nahi aaye", "ملاقات یا وزٹ پر نہیں آئے"),
    "Wrong or false information": ("Ghalat ya jhooti maloomat", "غلط یا جھوٹی معلومات"),
    "Money outside the agreement": ("Agreement ke bahar paise maange", "معاہدے کے باہر پیسے مانگے"),
    "Something else": ("Koi aur baat", "کوئی اور بات"),
    "What happened, and when?": ("Kya hua, aur kab?", "کیا ہوا، اور کب؟"),
    "Thank you. The Build Smart team reads it and answers you in the app.": (
        "Shukriya. Build Smart ki team isay parhegi aur app mein aap ko jawab degi.",
        "شکریہ۔ بلڈ سمارٹ کی ٹیم اسے پڑھے گی اور ایپ میں آپ کو جواب دے گی۔"),
    "Please choose who it is about.": ("Barah-e-karam batayein ke yeh kis ke baare mein hai.", "براہ کرم بتائیں کہ یہ کس کے بارے میں ہے۔"),
    "Please choose what happened.": ("Barah-e-karam batayein ke kya masla hai.", "براہ کرم بتائیں کہ کیا مسئلہ ہے۔"),
    "Please write what happened, in 10 to 500 characters.": ("Barah-e-karam likhein ke kya hua (10 se 500 haroof).",
                                                            "براہ کرم لکھیں کہ کیا ہوا (10 سے 500 حروف)۔"),
    "You already told us about this person. The Build Smart team is looking at it.": (
        "Aap is shakhs ke baare mein pehle bata chuke hain. Build Smart ki team isay dekh rahi hai.",
        "آپ اس شخص کے بارے میں پہلے بتا چکے ہیں۔ بلڈ سمارٹ کی ٹیم اسے دیکھ رہی ہے۔"),
    "You can send 5 reports in 24 hours at most. Please try again tomorrow.": (
        "Aap 24 ghante mein zyada se zyada 5 baar masla bata sakte hain. Kal dobara koshish karein.",
        "آپ 24 گھنٹے میں زیادہ سے زیادہ 5 بار مسئلہ بتا سکتے ہیں۔ کل دوبارہ کوشش کریں۔"),
    # ---------- Slack in the Account section (slack_ui.py) ----------
    "You can write to the assistant in Slack too, in a direct message. Your password is never needed there.": (
        "Aap assistant ko Slack mein bhi direct message bhej sakte hain. Wahan aap ke password ki kabhi zaroorat nahi.",
        "آپ اسسٹنٹ کو Slack میں بھی براہ راست پیغام بھیج سکتے ہیں۔ وہاں آپ کے پاس ورڈ کی کبھی ضرورت نہیں۔"),
    "Get a code": ("Code lein", "کوڈ لیں"),
    "The code could not be made right now. Please try again in a minute.": (
        "Code abhi nahi ban saka. Ek minute baad dobara koshish karein.", "کوڈ ابھی نہیں بن سکا۔ ایک منٹ بعد دوبارہ کوشش کریں۔"),
    "Send this line to the app **{app}** in Slack within {n} minutes. It works once. Never show it to anybody else.": (
        "Yeh line {n} minute ke andar Slack mein **{app}** app ko bhejein. Yeh ek dafa chalti hai. Kisi aur ko kabhi na dikhayein.",
        "یہ لائن {n} منٹ کے اندر Slack میں **{app}** ایپ کو بھیجیں۔ یہ ایک بار چلتی ہے۔ کسی اور کو کبھی نہ دکھائیں۔"),
    "Connected since {since}.": ("Jura hua hai: {since}.", "جڑا ہوا ہے: {since}۔"),
    "Connected in the workspace **{workspace}** since {since}.": ("Workspace **{workspace}** se jura hua hai: {since}.",
                                                                 "ورک اسپیس **{workspace}** سے جڑا ہوا ہے: {since}۔"),
    "In a direct message the assistant knows you, and tells you there when an architect answers.": (
        "Direct message mein assistant aap ko pehchanta hai, aur jab architect jawab de to wahin bata deta hai.",
        "براہ راست پیغام میں اسسٹنٹ آپ کو پہچانتا ہے، اور جب آرکیٹیکٹ جواب دے تو وہیں بتا دیتا ہے۔"),
    "Disconnect": ("Alag karein", "الگ کریں"),
}
KEYS = {"login": "page_language_login", "side": "page_language_side"}   # the two places of the switch
NUMBER = re.compile(r"\d+")


def say(text: str, choice: str | None = None, **values) -> str:
    """This fixed text in the chosen language. choice: for a part that refreshes by itself, because it runs without begin()."""
    choice = choice or language.chosen.get()
    if choice in ("roman_urdu", "urdu_script"):
        found = WORDS.get(text)
        if found is None and len(numbers := NUMBER.findall(text)) == 1:   # "Please wait 5 minutes": the number is not part of the key
            found, values = WORDS.get(NUMBER.sub("{n}", text)), {**values, "n": numbers[0]}
        text = found[choice == "urdu_script"] if found else text
    return text.format(**values) if values else text


def one_of(texts: dict) -> str:
    """A text that a page shows in all three languages, one under the other: with a chosen language only in that one."""
    return texts.get(language.chosen.get()) or "\n\n".join(texts.values())


# ---------- the choice of this browser session ----------
def begin(homeowner: bool) -> None:
    import streamlit as st
    choice = st.session_state.get("page_language", AUTO) if homeowner else AUTO
    language.chosen.set(None if choice == AUTO else choice)
    if choice == "urdu_script":
        st.html(RTL_STYLE)


def again() -> None:
    """For a press in a part that refreshes by itself (the updates in the side panel): it runs without begin(), so the language this browser
    session chose is set here, before something is written into the chat."""
    import streamlit as st
    choice = st.session_state.get("page_language", AUTO)
    language.chosen.set(None if choice == AUTO else choice)


def for_account(me) -> None:
    """The first run after a login (access.start). What was picked on the login page counts, also over an older choice of the account."""
    import streamlit as st
    ss = st.session_state
    if ss.get("page_language_of") == me.id:
        return
    ss.page_language_of = me.id
    for key in KEYS.values():   # what the switch showed for the person before is no choice of this one
        ss.pop(key, None)
    before = ss.get("page_language", AUTO)
    if ss.pop("page_language_picked", False):
        language_choice.keep(me, None if before == AUTO else before)
        return
    ss.page_language = language_choice.of(me) or AUTO
    if ss.page_language != before:
        st.rerun()   # drawn again from the top in this language


def switch(place: str, me=None) -> None:
    import streamlit as st
    ss = st.session_state
    now = ss.get("page_language", AUTO)
    st.html(STYLE)
    with st.container(key=f"language_switch_{place}"):
        picked = st.segmented_control("Language · زبان", OPTIONS, default=now, required=True, format_func=NAMES.get, help=HELP,
                                      key=KEYS[place])
    if picked and picked != now:
        ss.page_language = picked
        if me is None:
            ss.page_language_picked = True
        else:
            language_choice.keep(me, None if picked == AUTO else picked)
        st.rerun()
