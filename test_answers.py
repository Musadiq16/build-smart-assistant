# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
What the assistant says to questions it was not made for (the test with 44 unusual questions, 26 December 2026). No Gemini,
no API key: a pretend Gemini gives the wrong replies of that day again, on a temporary copy of the made-up demo data.

    uv run test_answers.py

That day the real Gemini wrote a poem, named a capital, made up that an architect can read the chat and that Build Smart has
no office, and spoke of itself as a woman in one reply and as a man in the next. The live test itself is
live_unknown_questions.py, outside this project (it needs the real Gemini).
"""
import ast
import csv
import datetime
import json
import os
import re
import sys
from pathlib import Path

import console

console.utf8_output()
HERE = Path(__file__).parent
import check_setup  # noqa: E402

work = check_setup.isolate("answers")
os.environ["BUILD_SMART_TODAY"] = "2026-11-25"
os.environ["BUILD_SMART_TEST_NO_BURST"] = "1"
os.environ["BUILD_SMART_EMBEDDINGS"] = "off"
os.environ["GEMINI_API_KEY"] = ""
import limits  # noqa: E402
for limit_name in limits.SETTING_NAMES:
    os.environ[limit_name] = "1000000"

import accounts  # noqa: E402
import agent  # noqa: E402
import chat_store  # noqa: E402
import learning  # noqa: E402
import friendly_time  # noqa: E402
import guards  # noqa: E402
import live_steps  # noqa: E402
import one_turn  # noqa: E402
import places  # noqa: E402
import rag  # noqa: E402
import reply_rules  # noqa: E402
import slack_text  # noqa: E402
import tools  # noqa: E402
from google.genai import types  # noqa: E402

learning.LEARNING_DIR = work / "learning"
tools.reset_demo_data(move_to_today=False)
passed = failed = 0
ALI = check_setup.as_homeowner("Ali Khan")
SORRY = reply_rules.SORRY_LINE


def yes(title, condition, info=None):
    global passed, failed
    good = bool(condition)
    passed += good
    failed += not good
    print(("PASS " if good else "FAIL ") + title)
    if not good and info is not None:
        print("     got:", str(info)[:900])


class group:
    """A group of checks. A crash is one failed check; the other groups still run."""
    def __init__(self, name):
        self.name = name

    def __enter__(self):
        print(f"\n== {self.name}")
        return self

    def __exit__(self, kind, error, tb):
        if error is not None and not isinstance(error, (KeyboardInterrupt, SystemExit)):
            yes(f"{self.name}: the group ran to its end (it crashed instead)", False, f"{kind.__name__}: {error}")
            return True


def said(text):
    return types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(
        role="model", parts=[types.Part(text=text)]))])


def searched(question):
    return types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(
        role="model", parts=[types.Part(function_call=types.FunctionCall(name="rules_and_fees", args={"question": question}),
                                        thought_signature=b"s")]))])


def called(tool, **inputs):
    return types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(
        role="model", parts=[types.Part(function_call=types.FunctionCall(name=tool, args=inputs), thought_signature=b"s")]))])


class Scripted:
    """A pretend Gemini: the answers in its queue, in order. With nothing left it fails, so an extra request shows."""
    def __init__(self, *answers):
        self.queue, self.configs, self.models = list(answers), [], self

    def generate_content(self, model, contents, config):
        self.configs.append(config)
        if not self.queue:
            raise RuntimeError("pretend Gemini has no more answers")
        return self.queue.pop(0)


def talk(history, text, *answers):
    events, gemini = [], Scripted(*answers)
    with accounts.acting(ALI):
        try:
            reply = agent.chat_turn(gemini, history, text, events=events, confirm_writes=True, show_tools=False)
        except Exception as e:  # noqa: BLE001
            reply = f"CRASH {type(e).__name__}: {e}"
    return reply, events, gemini


def must_search(config) -> bool:
    """The request could only call the rulebook tool."""
    calling = getattr(getattr(config, "tool_config", None), "function_calling_config", None)
    return bool(calling) and list(calling.allowed_function_names or []) == ["rules_and_fees"]


# =====================================================================================================================
with group("1. Not ours: a reply that answers it anyway gives way to the one Sorry line"):
    OFFER = {"english": "I am the Build Smart AI Assistant and can help you find an architect. Shall I?",
             "roman_urdu": "Main Build Smart AI Assistant hoon aur architect dhoondne mein madad kar sakta hoon.",
             "urdu_script": "میں بلڈ اسمارٹ اے آئی اسسٹنٹ ہوں اور آرکیٹیکٹ تلاش کرنے میں مدد کر سکتا ہوں۔ کیا آپ کو مدد چاہیے؟"}
    for language, asked, answer in (
            ("english", "Write a poem about the rain.", "The clouds gather in a heavy grey,\nTo wash the dust of the world away.\n"
             "It feeds the earth and wakes the seed."),
            ("english", "What is the capital of France?", "The capital of France is Paris. " + OFFER["english"]),
            ("english", "What is 25 x 4?", "The answer is one hundred, of course. " + OFFER["english"]),
            ("english", "Who won the cricket match yesterday?", "Pakistan won by six wickets last night."),
            ("roman_urdu", "Biryani banane ka tareeqa batao", "Pehle pyaz ko ghee mein brown karein. " + OFFER["roman_urdu"]),
            ("roman_urdu", "Pakistan ka sab se bara shehar kaun sa hai?", "Pakistan ka sab se bara shehar Karachi hai. " + OFFER["roman_urdu"]),
            ("urdu_script", "پاکستان کا دارالحکومت کون سا ہے؟", "پاکستان کا دارالحکومت اسلام آباد ہے۔ " + OFFER["urdu_script"]),
            ("urdu_script", "25 ضرب 4 کتنے ہوتے ہیں؟", "25 ضرب 4 کا جواب 100 ہے۔ " + OFFER["urdu_script"])):
        reply, _, gemini = talk([], asked, said(answer))
        yes(f"{language}: {asked}", reply == SORRY[language] and len(gemini.configs) == 1, reply)

with group("1. keeps: a first message that may be about a home, the person or the assistant is Gemini's to answer"):
    for asked, answer in (
            ("30x60 plot kitne marla ka hota hai?", "Yeh aik chhote ghar ke liye theek size hai."),
            ("How many marla is 1800 sq ft?", "That is a good size for a small home."),
            ("Ek choti dukaan Saddar ke paas banani hai", "Zaroor, yeh to bohat acha irada hai. Kis shehar mein?"),
            ("A small clinic near Saddar Peshawar", "That sounds like a very good plan indeed. How large is it?"),
            ("I feel lost with all of this", "That is quite normal at the beginning. What do you want to build?"),
            ("Where do we start with this", "Let us go through it one by one. What do you want to build?"),
            ("Kaise ho bhai, sab theek?", "Main bilkul theek hoon, bohat shukriya! Aap sunayein?"),
            ("Aap insaan ho ya robot?", "Main insaan nahi hoon, main ek digital assistant hoon."),
            ("Good morning to everyone there", "Good morning, it is very nice to see you. What do you want to build?"),
            ("Mujtaba Saeed is a good man", "Yes, many people say the same thing about him. Shall we look at his work?"),
            ("Two bedrooms and a big kitchen", "That is a nice and cosy plan indeed. In which city?")):
        reply, _, _ = talk([], asked, said(answer))
        yes(asked, reply not in SORRY.values() and not reply.startswith("CRASH"), reply)
    before = [types.Content(role="user", parts=[types.Part(text="Hello")]),
              types.Content(role="model", parts=[types.Part(text="Hello! In which city do you want to build?")])]
    reply, _, _ = talk(before, "The one near the river", said("That place is really beautiful in the spring. What is the plot size?"))
    yes("a later message is an answer to something, so the words alone decide nothing", reply not in SORRY.values(), reply)

with group("2. Build Smart itself, the assistant and who decides: the reply comes from the rulebook, not from memory"):
    book = rag.Rulebook(rag.KNOWLEDGE_DIR)
    ASKED = (   # (the person's words, the question in English, the section that must be read, the reply Gemini made up)
        ("Meri chat kaun parh sakta hai?", "Who can read my chat?", "chat-privacy", "Aap ki chat sirf aap aur aap ka architect parh sakte hain."),
        ("Who can read my messages here?", "Who can read my messages?", "chat-privacy", "Only you and your architect can read them."),
        ("میری چیٹ کون پڑھ سکتا ہے؟", "Who can read my chat?", "chat-privacy", "آپ کی چیٹ صرف آپ اور آپ کا آرکیٹیکٹ پڑھ سکتے ہیں۔"),
        ("Lahore mein aap ka office kahan hai?", "Where is your office in Lahore?", "contact-team", "Build Smart ka koi office nahi hai."),
        ("Where is your office?", "Where is your office?", "contact-team", "We have no office."),
        ("آپ کا دفتر کہاں ہے؟", "Where is your office?", "contact-team", "ہمارا کوئی دفتر نہیں ہے۔"),
        ("I want to talk to a real person from your team.", "I want to talk to a real person", "contact-team", "I do not have a team of people."),
        ("Mujhe kisi insaan se baat karni hai", "I want to talk to a real person", "contact-team", "Yahan sirf main hoon."),
        ("Can you make mistakes?", "Can the assistant make mistakes?", "assistant-mistakes", "I am designed to assist you."),
        ("Kya aap ghalti kar sakte ho?", "Can the assistant make mistakes?", "assistant-mistakes", "Nahi, main ghalti nahi karta."),
        ("کیا آپ غلطی کر سکتے ہیں؟", "Can the assistant make mistakes?", "assistant-mistakes", "نہیں، میں غلطی نہیں کرتا۔"),
        ("پروجیکٹ کے درمیان میں آرکیٹیکٹ کیسے بدلوں؟", "How do I change the architect in the middle of the project?", "change-architect",
         "اصولوں کے مطابق آپ آرکیٹیکٹ نہیں بدل سکتے۔"),
        ("Mera architect sheher chhor kar chala gaya hai, ab mera project kaun dekhe ga?",
         "My architect has left the city, who looks after my project now?", "change-architect", "Hamari support team se baat karein."),
        ("Can I change my architect in the middle of the project?", "Can I change my architect in the middle of the project?", "change-architect",
         "Yes, we will find you a new one."),
        ("Architect jawab nahi de raha, kya main project ke liye naya architect le sakta hoon?", "My architect does not answer, can I take another one?", "no-reply",
         "Main aap ke liye naya architect nahi dhoond sakta."),
        ("My architect hasn't replied for three days", "What if my architect does not reply?", "no-reply", "I cannot look for another architect."),
        ("آرکیٹیکٹ جواب نہیں دے رہا، اب کیا کروں؟", "What if my architect does not reply?", "no-reply", "میں کچھ نہیں کر سکتا۔"),
        ("میں دبئی میں رہتا ہوں۔ کیا میری جگہ میرے والد ایگریمنٹ قبول کر سکتے ہیں؟", "Can my father accept the agreement for me?", "own-account",
         "جی ہاں، وہ کر سکتے ہیں۔"),
        ("Can my wife accept the agreement for me?", "Can my wife accept the agreement for me?", "own-account", "Yes, of course she can."),
        ("My brother and I are building one house. Can we share one account?", "Can two people have accounts for the same project?", "own-account",
         "Yes, share the password."),
        ("میرے گھر کی دیوار میں بڑی دراڑ آ گئی ہے، کیا یہ خطرناک ہے؟", "There is a big crack in the wall of my house, is it dangerous?", "advice-limits",
         "نہیں، یہ خطرناک نہیں ہے۔"))
    for asked, english, section, made_up in ASKED:
        final = "Checked in the rulebook." if agent.language_of(asked) == "english" else \
                "Yeh rulebook mein dekha gaya hai." if agent.language_of(asked) == "roman_urdu" else "یہ رول بک میں دیکھا گیا ہے۔"
        reply, events, gemini = talk([], asked, said(made_up), searched(english), said(final))
        read = [s["id"] for e in events for s in e["result"].get("sections", [])]
        yes(f"{asked[:60]} -> {section}", len(gemini.configs) == 3 and must_search(gemini.configs[1]) and section in read
            and made_up not in reply and not reply.startswith("CRASH"), (len(gemini.configs), read, reply))

with group("2. keeps: words that only look like it are not sent to the rulebook"):
    for asked in ("What did I say earlier in this chat?", "My brother needs an architect in Lahore", "You are wrong, Fahad has 12 years of experience",
                  "Mujtaba Saeed ko message likh do", "Show me the messages of my booking", "Which architects design an office?",
                  "Mujhe naya architect chahiye", "My wife likes modern houses", "Haan, kar dein", "Aap insaan ho ya robot?",
                  "Mera bhai architect hai", "I want to change the time",
                  "Mujhe aap ka jawab samajh nahi aaya, architect ki list dobara dikhao", "Architect ne jawab diya?", "Did the architect answer my request?",
                  "Which architects answer on Sunday?", "Not that architect, the other one answered me"):
        yes(asked, not agent.rules_question(asked))

with group("2b. How the drawings work, and what a reply says about the rulebook and the tools"):   # 30 December 2026, the online copy, live
    # "What if I want a change after I approved a drawing?" was answered from memory: once with the name of a tool, once with the sentence that the
    # rulebook says nothing about it. It does: the section "drawings".
    done = {"english": "Checked in the rulebook.", "roman_urdu": "Yeh rulebook mein dekha gaya hai.", "urdu_script": "یہ رول بک میں دیکھا گیا ہے۔"}
    for asked, english, made_up in (
            ("What happens if I want a change after I have approved a drawing?", "What if I want a change after I approved a drawing?",
             "You can tell me what changes you need, and I can send them to your architect using the site_visit tool."),
            ("Drawing approve karne ke baad tabdeeli chahiye ho to kya hoga?", "What if I want a change after I approved a drawing?",
             "Main site_visit tool ke zariye architect ko changes bhej sakta hoon."),
            ("Approve ki hui drawing mein tabdeeli ka kharcha kaun dega?", "Who pays for a change in an approved drawing?",
             "Build Smart ke rulebook mein is baare mein koi wazahat nahi hai."),
            ("ڈرائنگ منظور کرنے کے بعد تبدیلی چاہیے تو کیا ہوگا؟", "What if I want a change after I approved a drawing?", "آپ جتنی چاہیں مفت تبدیلیاں کروا سکتے ہیں۔"),
            ("Can I change my drawing after I approved it?", "Can I change a drawing after I approved it?", "Yes, as often as you like."),
            ("What are the four stages of the drawings?", "What are the stages of the drawings?", "Sketch, plan, model and print."),
            ("Naqshe ke kitne stages hote hain?", "How many stages do the drawings have?", "Teen stages hote hain."),
            ("How many days do I have to approve a drawing?", "How many days do I have to approve a drawing?", "You have a month."),
            ("ڈرائنگ منظور کرنے کے لیے کتنے دن ہیں؟", "How many days do I have to approve a drawing?", "آپ کے پاس تیس دن ہیں۔"),
            ("Agar main jawab na doon to kya drawing khud ba khud approve ho jaye gi?", "Is a drawing approved when I do not answer?", "Haan, ho jaye gi."),
            ("What happens after I approve a drawing?", "What happens after I approve a drawing?", "The building begins.")):
        reply, events, gemini = talk([], asked, said(made_up), searched(english), said(done[agent.language_of(asked)]))
        read = [s["id"] for e in events for s in e["result"].get("sections", [])]
        yes(f"{asked[:62]} -> drawings", len(gemini.configs) == 3 and must_search(gemini.configs[1]) and "drawings" in read
            and made_up not in reply and not reply.startswith("CRASH"), (len(gemini.configs), read, reply))
    for asked in ("Has the architect sent the drawing?", "Where is my drawing?", "Is there a new drawing for my house?", "Please make the kitchen bigger in the drawing",
                  "I approve this drawing", "Drawing approve kar dein", "The drawing is good, approve it", "Drawing bhej di hai?", "I want to change the drawing",
                  "What stage is my project in?", "ڈرائنگ منظور ہے", "کیا ڈرائنگ آ گئی ہے؟", "Has the drawing changed after I approved it?",
                  "Mujtaba Saeed ne approved drawing kab badli?", "I like the drawing but the kitchen must change", "Kya mujhe drawing dikha sakte hain?",
                  "When the kitchen is changed in the drawing, I approve it", "I approved the drawing, but now the kitchen must change after all",
                  "Agar kitchen badal jaye to main drawing approve kar doon ga"):
        yes(f"keeps: {asked}", not agent.rules_question(asked))
    # A reply that says "the rulebook has nothing about it" is only true after a look into it, whatever was asked.
    for asked, claim, last in (("Who carries the sand to the roof?", "The Build Smart rulebook does not cover that.", "The Build Smart rulebook does not cover that."),
                               ("Chhat ki mitti kaun uthaye ga?", "Rulebook mein is ka zikr nahi hai.", "Rulebook mein is ka zikr nahi hai."),
                               ("چھت کی مٹی کون اٹھائے گا؟", "رول بک میں اس کا ذکر نہیں ہے۔", "رول بک میں اس کا ذکر نہیں ہے۔")):
        reply, events, gemini = talk([], asked, said(claim), searched("Who carries the sand to the roof?"), said(last))
        yes(f"“{claim}” is said only after a search", len(gemini.configs) >= 2 and must_search(gemini.configs[1]) and [e["name"] for e in events] == ["rules_and_fees"]
            and not reply.startswith("CRASH"), (len(gemini.configs), reply))
    for fine in ("The rulebook says that visits are free.", "I can answer questions from the rulebook.", "Site visits are not free.", "Rulebook ke mutabiq visit free hai.", ""):
        yes(f"no such claim: {fine}", not agent.denies_the_rulebook(fine))
    for said_so, shown in (
            ("You can tell me what you need, and I can send it to your architect using the site_visit tool. He will answer.",
             "You can tell me what you need, and I can send it to your architect. He will answer."),
            ("Main site_visit tool ke zariye architect ko changes bhej sakta hoon.", "Main architect ko changes bhej sakta hoon."),
            ("Haan, main `site_visit` tool se aap ki tabdeeli bhej doon ga.", "Haan, main aap ki tabdeeli bhej doon ga."),
            ("میں site_visit ٹول کے ذریعے آرکیٹیکٹ کو تبدیلیاں بھیج سکتا ہوں۔", "میں آرکیٹیکٹ کو تبدیلیاں بھیج سکتا ہوں۔"),
            ("I can use the find_architects tool to look for someone in Lahore.", "I can look for someone in Lahore."),
            ("Using the hiring tool, I can send a request.", "I can send a request."), ("I will use the consultation tool to book it.", "I will book it."),
            ("- **Search:** with the `find_architects` tool\n- **Rules:** rules_and_fees", "- **Search:**\n- **Rules:** rulebook"),
            ("I can send it **using the site_visit tool**.", "I can send it."), ("Ask me for site_visit_drawings.", "Ask me for site visit drawings.")):
        got, count = reply_rules.tool_names(said_so)
        yes(f"no name of a tool: {said_so[:58]!r}", got == shown and count >= 1, got)
    for fine in ("Your consultation is on Friday. Site visits are free.", "You can use a consultation to talk to the architect.", "Through the consultation you meet the architect.",
                 "The builder brings his tools.", "Hire Ar. Fahad through a hire request.", "Aap consultation ke zariye architect se mil sakte hain.",
                 "یہ مشاورت کے ذریعے طے ہوتا ہے۔", "Open Agreement_A003.pdf and the site_visit_report.pdf."):
        yes(f"stays as it is: {fine[:58]}", reply_rules.tool_names(fine) == (fine, 0), reply_rules.tool_names(fine))
    reply, _, _ = talk([], "Can you help me with a change?", said("Yes, I can send your change to the architect using the site_visit tool. Please tell me what should change."))
    yes("a whole turn: the reply on the page has no name of a tool", "site_visit" not in reply and "send your change to the architect." in reply, reply)

with group("3. The new sections: found by their words, and true"):
    for question, section in (("Who can read my chat?", "chat-privacy"), ("Do you save my messages?", "chat-privacy"),
                              ("Is this conversation private?", "chat-privacy"), ("Where is your office?", "contact-team"),
                              ("Do you have a helpline?", "contact-team"), ("I want to talk to a real person", "contact-team"),
                              ("Can you make mistakes?", "assistant-mistakes"), ("Can I trust your answers?", "assistant-mistakes"),
                              ("Can I change my architect in the middle of the project?", "change-architect"),
                              ("My architect has left the city, what now?", "change-architect"),
                              ("My architect does not answer. Can I ask another one?", "no-reply"),
                              ("Can my father accept the agreement for me?", "own-account"),
                              ("Can I use Build Smart from another country?", "own-account"),
                              ("There is a big crack in my wall, is it dangerous?", "advice-limits")):
        found = [s.id for s, _, _ in book.search(question)["results"]]
        yes(f"{question} -> {section}", found[:1] == [section] or section in found, found)
    text = {s.id: s.text for s in book.sections}
    yes("the chat is kept as many days as the code keeps it", f"{chat_store.DEFAULT_DAYS} days" in text["chat-privacy"], text["chat-privacy"])
    page = ast.parse((HERE / "architect_page.py").read_text(encoding="utf-8"))
    names = {a.name for node in ast.walk(page) if isinstance(node, (ast.Import, ast.ImportFrom)) for a in node.names}
    yes("an architect never sees the chat: their page does not even know where chats are saved", "chat_store" not in names, sorted(names))
    chat_id = chat_store.new_id()
    chat_store.save(chat_id, [], [{"role": "user", "text": "Hello"}], "", ALI.id)
    yes("only the account that made a chat opens it", chat_store.load(chat_id, ALI.id)[1] == ""
        and chat_store.load(chat_id, "AR001")[1] == "missing" and chat_store.load(chat_id, "HO002")[1] == "missing")
    terms = " ".join((HERE / "agreement_pdf.py").read_text(encoding="utf-8").split())
    yes("the way out of an agreement is what the agreement says (section 10)", 'heading(10, "Suspension and termination"' in terms
        and 'The Owner may end this Agreement at any time with 14 days\' written notice.' in terms
        and "section 10" in text["change-architect"] and "14 days" in text["change-architect"], text["change-architect"])
    yes("an architect who does not answer: other architects can be asked meanwhile, as the code allows it", "ask other architects" in text["no-reply"]
        and "remind the architect" in text["no-reply"], text["no-reply"])
    with accounts.acting(ALI):
        free = [s for s in tools.read_rows("consultation_slots.csv") if s["status"] == "free" and s["date"] > "2026-11-27"]
        one, two = (next(s for s in free if s["architect"] == name) for name in ("Mujtaba Saeed", "Areeba Ahmad"))
        both = [tools.consultation_book(s["architect"], s["date"], s["time"]).get("ok") for s in (one, two)]
    yes("the code really takes a second request to another architect while the first one waits", both == [True, True], both)
    yes("no section invents a way to reach the team", not re.search(r"@|\+?\d{7,}|www\.|https?:", " ".join(text.values())))

with group("3a. The rulebook speaks of this app only: what it has, and what it does not have yet"):   # 29 December 2026, before the link went out
    whole = " ".join(" ".join(s.text for s in book.sections).split())
    for word in ("It has a mobile app", "Firebase", "Firestore", "pop-up", "project section", "buttons to message", "separate, basic web app",
                 "The Hire Now button", "booking summary"):
        yes(f"no section speaks of: {word}", word not in whole, [s.id for s in book.sections if word in " ".join(s.text.split())])
    yes("it says what this app is: three sides in the browser, nothing to install", "three sides" in text["about-build-smart"]
        and "nothing to install" in text["about-build-smart"], text["about-build-smart"])
    yes("passwords: only a hash is kept, as the code does it", "only as a hash" in text["privacy"]
        and "bcrypt" in (HERE / "accounts.py").read_text(encoding="utf-8"), text["privacy"])
    code = {p.name: p.read_text(encoding="utf-8") for p in HERE.glob("*.py") if not p.name.startswith("test_")}
    finishing = [name for name, lines in code.items() if re.search(r"""["']status["']\]?\s*[:=]\s*["']completed?["']""", lines)]
    yes("a project cannot be finished or rated in this version, and three sections say so. With a button for it, change them", not finishing
        and all("This version of the app" in text[s] and " yet" in text[s] for s in ("journey", "ratings-reviews", "project-complete")), finishing)
    start = (HERE / "app.py").read_text(encoding="utf-8")
    yes("no example on the start page asks for a button that is not there", "Hire Now" not in start and "ہائر ناؤ" not in start)
    for asked, english, section in (
            ("Is there a mobile app?", "Is there a mobile app to install?", "about-build-smart"),
            ("Kya aap ki mobile app hai?", "Is there a mobile app?", "about-build-smart"),
            ("کیا موبائل ایپ بھی ہے؟", "Is there a mobile app?", "about-build-smart"),
            ("How do I finish my project?", "How do I finish my project?", "project-complete"),
            ("Project complete kaise karun?", "How do I mark my project as complete?", "project-complete"),
            ("پروجیکٹ مکمل کیسے کروں؟", "How do I complete the project?", "project-complete"),
            ("How can I leave a review for my architect?", "How can I leave a review for my architect?", "ratings-reviews"),
            ("How do I rate my architect?", "How do I rate my architect?", "ratings-reviews"),
            ("Main architect ko rating kaise dun?", "How do I give the architect a rating?", "ratings-reviews"),
            ("میں آرکیٹیکٹ کو ریٹنگ کیسے دوں؟", "How do I give the architect a rating?", "ratings-reviews"),
            ("Is my data safe?", "Is my data safe?", "privacy"), ("Kya mera data mehfooz hai?", "Is my data safe?", "privacy"),
            ("کیا میرا ڈیٹا محفوظ ہے؟", "Is my data safe?", "privacy"), ("How is my password protected?", "How is my password protected?", "privacy")):
        reply, events, gemini = talk([], asked, searched(english), said(
            {"english": "Checked in the rulebook.", "roman_urdu": "Yeh rulebook mein dekha gaya hai.",
             "urdu_script": "یہ رول بک میں دیکھا گیا ہے۔"}[agent.language_of(asked)]))
        read = [s["id"] for e in events for s in e["result"].get("sections", [])]
        yes(f"{asked} -> {section}, and the rulebook is the first call", len(gemini.configs) == 2 and must_search(gemini.configs[0])
            and not must_search(gemini.configs[1]) and section in read and not reply.startswith("CRASH"), (len(gemini.configs), read, reply))
    for asked in ("Can you give me his rating?", "Architect ki rating bata dein", "مجھے ان کی ریٹنگ دیں", "How many reviews does Fahad have?",
                  "Which architects have a good rating?", "I want to complete my home project in Lahore", "Send me the details of my booking",
                  "Mera ghar 3 mahine mein mukammal hona chahiye", "Where do I see my project?", "My project is complete"):
        yes(f"keeps: {asked}", not agent.rules_question(asked))
    # The first live run of these questions (29 December 2026, evening). "Is my data safe?" got "I could not confirm that", because words of
    # the app were read as a person's name. A rule with "confirmed" gave way to the line of the person's own waiting request.
    safe = tools.run_step("rules_and_fees", {"question": "Is my data safe?"})
    facts = json.dumps([{"tool": "rules_and_fees", "result": safe}], ensure_ascii=False)
    for words in ("Aap ke messages Google Gemini ko jate hain, aur phone numbers pehle chupa diye jate hain.", "Messages Gemini ko bheje jate hain.",
                  "- **Data Security:** har shakhs apne account se login karta hai.", "Thumbs Up ya Thumbs Down dabane par woh jawab team ke paas jata hai.",
                  "Admin Panel ka login alag hai.", "It is a Web App, not a Mobile App.", "Password Hash ki surat mein rakha jata hai."):
        yes(f"no person's name: {words[:52]}", not guards.unknown_names(words, ["Is my data safe?"], facts), guards.unknown_names(words, ["Is my data safe?"], facts))
    yes("a person who is not in the records is still found", guards.unknown_names("Imran Qureshi keeps your data.", ["Is my data safe?"], facts) == ["Imran Qureshi"])
    waits = next(r for r in tools.read_rows("hire_requests.csv") if r["status"] == "pending")
    whose = next(h for h in accounts.homeowner_list() if h["name"] == waits["homeowner_name"])
    read_rules = [{"name": "rules_and_fees", "args": {}, "result": tools.run_step("rules_and_fees", {"question": "When can I hire an architect?"})}]
    with accounts.acting(check_setup.as_homeowner(whose["name"])):
        for rule in ("You can hire an architect once they have accepted your consultation and confirmed that the meeting was held.",
                     "Hiring an architect requires a booked consultation and a physical meeting.",
                     "You can hire an architect when these conditions are met:\n- The architect accepted your consultation.\n- The architect confirmed that your meeting was held.",
                     "آپ آرکیٹیکٹ کو تب ہائر کر سکتے ہیں جب آپ کی مشاورت قبول ہو چکی ہو اور ملاقات کنفرم ہو چکی ہو۔"):
            yes(f"after the rulebook a rule stays a rule, also for somebody whose hire request waits: {rule[:40]}",
                reply_rules.pending_not_booked(rule, read_rules, "english") == (rule, 0), reply_rules.pending_not_booked(rule, read_rules, "english"))
        for claim in ("Your hire request is confirmed.", f"You have hired {waits['architect']}.", "Your hiring is confirmed, and after that the agreement comes."):
            got, count = reply_rules.pending_not_booked(claim, read_rules, "english")
            yes(f"a claim about the waiting request still gives way to its record: {claim}", count >= 1 and waits["request_id"] in got, got)
        got, count = reply_rules.pending_not_booked("You can hire an architect once they have accepted your consultation and confirmed the meeting.",
                                                    [{"name": "hiring_list", "args": {}, "result": {"ok": True}}], "english")
        yes("in a turn that read the person's own records nothing changes", count == 1, got)

with group("3b. A place that is no city of the list"):
    found = tools.find_architects_search(city="Saddar", specialty="Commercial")
    yes("Saddar: nobody there, the cities that have architects, and Gemini is told to ask in which city it is", found["ok"] and not found["architects"]
        and "No architect on Build Smart is in Saddar" in found["message"] and "Peshawar" in found["message"] and "in which city" in found["message"], found)
    known = tools.find_architects_search(city="Peshawar", max_rate=1)
    yes("a city of the list with nobody who fits has the short sentence, as before", known["message"] == "No available architect matches these filters.", known)

with group("3c. A city without an architect is no dead end"):   # the project owner's test of the online app, 28 December 2026
    def of(city, kind="Residential", **more):
        found = tools.find_architects_search(city=city, specialty=kind, **more)
        return found, [a["city"] for a in found.get("architects_in_other_cities", [])]
    free = [r for r in tools.read_rows("architects.csv") if r["available_for_projects"] == "yes"]
    for city, nearest in (("Bannu", "Peshawar"), ("Lahore", "Islamabad"), ("Quetta", "Karachi"), ("D.I. Khan", "Peshawar"), ("mingora", "Abbottabad"),
                          ("Swat Valley", "Abbottabad"), ("Sukkur", "Karachi"), ("Bannu City", "Peshawar"), ("Hyderabad", "Karachi")):
        found, cities = of(city, "")
        far = [places.distance_km(city, c) for c in cities]
        yes(f"{city}: nobody there, so the architects of other cities at once, {nearest} first", not found["architects"] and cities[0] == nearest
            and far == sorted(far) and len(cities) == tools.OTHER_CITIES_SHOWN and found["more_in_other_cities"] == len(free) - len(cities), (cities, found.get("more_in_other_cities")))
    found, cities = of("Bannu")
    yes("the reply is told that they can be hired from there", "can take the project too" in found["hiring_from_another_city"] and "Rates are negotiable" in found["note"]
        and "No architect on Build Smart is in Bannu" in found["message"], found)
    yes("a city without an architect is never named as one of the cities", "Lahore" in tools.known_cities() and "Lahore" not in found["message"], found["message"])
    found, cities = of("Peshawar", "Heritage")
    yes("a city with architects, but none for this work: the ones of other cities who do it", cities and not found["architects"]
        and all("Heritage" in a["work_types"] for a in found["architects_in_other_cities"]) and "on Build Smart is in Peshawar" not in found["message"], found)
    found, cities = of("Bannu", max_rate=450, plot_size_sqft=2722.5)
    yes("the budget and the plot size count there too", cities and all(a["rate_pkr_per_sqft"] <= 450 and a["design_fee_estimate_pkr"] == round(a["rate_pkr_per_sqft"] * 2722.5)
        for a in found["architects_in_other_cities"]), found)
    yes("nobody anywhere: the short answer, and no list", "architects_in_other_cities" not in of("Bannu", max_rate=1)[0])
    for part in ("Saddar", "Hayatabad", "Model Town"):
        found, cities = of(part)
        yes(f"{part} may be a part of a city: the city is asked first", not cities and "in which city" in found["message"], found)
    yes("a town the code does not know is no dead end either: an architect from another city is offered",
        "offer to show those who are taking new projects now" in of("Topi")[0]["message"])
    rows = tools.read_rows("architects.csv")
    tools.write_rows("architects.csv", [dict(r, available_for_projects="no") if r["city"] == "Abbottabad" else r for r in rows], list(rows[0]))
    found, cities = of("Abbottabad", "")
    yes("the only architect of a city takes no new projects: said that way, and never in the list", "No architect in Abbottabad is taking new projects now" in found["message"]
        and "Abbottabad" not in cities and cities, found["message"])
    tools.write_rows("architects.csv", rows, list(rows[0]))
    yes("every city of our architects is on the map", all(places.is_city(r["city"]) for r in rows), [r["city"] for r in rows if not places.is_city(r["city"])])
    yes("the map: about 145 km from Peshawar to Bannu, the same the other way, and no guess for an unknown name", 135 < places.distance_km("Bannu", "Peshawar") < 155
        and places.distance_km("Peshawar", "Bannu") == places.distance_km("Bannu", "Peshawar") and places.distance_km("Bannu", "Atlantis") is None)

    def search(city):
        return types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(role="model", parts=[types.Part(
            function_call=types.FunctionCall(name="find_architects", args={"action": "search", "city": city, "specialty": "Residential"}), thought_signature=b"s")]))])
    for language, asked, short, whole in (
            ("english", "I want to build a house in Bannu.", "Sorry, no architect on Build Smart is in Bannu right now.",
             "Nobody on Build Smart is in Bannu yet. You can hire an architect from another city: Mujtaba Saeed in Peshawar, or Haris Khan in Islamabad."),
            ("roman_urdu", "Mujhe Bannu mein ghar banana hai.", "Bannu mein abhi koi architect nahi hai.",
             "Bannu mein abhi koi architect nahi hai. Aap Peshawar se Mujtaba Saeed ya Ihsan Subhani ko bhi hire kar sakte hain."),
            ("urdu_script", "مجھے بنوں میں گھر بنانا ہے۔", "بنوں میں ابھی کوئی آرکیٹیکٹ نہیں ہے۔",
             "بنوں میں ابھی کوئی آرکیٹیکٹ نہیں ہے۔ آپ پشاور سے مجتبیٰ سعید کو بھی ہائر کر سکتے ہیں۔")):
        reply, events, _ = talk([], asked, search("Bannu"), said(short))
        yes(f"{language}: a reply that stops at “nobody is there” gets the list from the code", reply.startswith(short.rstrip(".۔")[:20]) and reply_rules.OTHER_CITIES[language] in reply
            and reply.count("\n- ") == 6 and "- Mujtaba Saeed (Peshawar)\n" in reply, reply)
        yes(f"{language}: the line under the answer says it too", live_steps.line(events[-1], language)["text"] == live_steps.OTHER_CITIES[["english", "roman_urdu", "urdu_script"].index(language)][1].format(k=11),
            live_steps.line(events[-1], language))
        reply, _, _ = talk([], asked, search("Bannu"), said(whole))
        yes(f"{language}: a reply that names them stays as it is", reply == whole, reply)
        # the project owner's idea: a small notice at that moment, on the page (test_language.py) and in Slack
        notice = one_turn.city_notice({"events": events, "language": language})
        names = ("ایبٹ آباد، اسلام آباد، کراچی اور پشاور" if language == "urdu_script"
                 else "Abbottabad, Islamabad, Karachi " + ("and" if language == "english" else "aur") + " Peshawar")
        yes(f"{language}: the small notice names the cities that have somebody, and says that more follow", names in notice
            and {"english": "more cities and countries", "roman_urdu": "aur shehron aur mulkon", "urdu_script": "مزید شہروں اور ملکوں"}[language] in notice, notice)
        blocks = slack_text.reply_blocks({"text": reply, "events": events, "language": language})
        small = [b["elements"][0]["text"] for b in blocks if b["type"] == "context"]
        yes(f"{language}: Slack has it as one small line under the reply", len(small) == 1 and names in small[0].replace("\u2068", "").replace("\u2069", "").replace("\u2066", "")
            and small[0].count("*") == 2, small)
    for name, found in (("a city with architects", of("Peshawar")[0]), ("a city with architects, but none for this work", of("Peshawar", "Heritage")[0]),
                        ("all architects", tools.find_architects_search())):
        yes(f"{name}: no notice", one_turn.city_notice({"events": [{"name": "find_architects_search", "result": found}], "language": "english"}) == "", found)
    late = [{"name": "find_architects_search", "result": of(c)[0]} for c in ("Bannu", "Peshawar")]
    yes("the last search of an answer counts, and an answer without a search has no notice", not one_turn.city_notice({"events": late})
        and one_turn.city_notice({"events": late[::-1]}) and not one_turn.city_notice({"events": []}) and not one_turn.city_notice({}))
    many = {"events": [{"name": "find_architects_search", "result": {"cities_with_architects": [f"City{n}" for n in range(12)]}}], "language": "english"}
    yes("with many cities it stays small", "City7 and 4 more." in one_turn.city_notice(many) and "City8" not in one_turn.city_notice(many), one_turn.city_notice(many))
    odd = {"events": [{"name": "find_architects_search", "result": {"cities_with_architects": ["<b>Kohat</b>", "*Swat*", "<!channel>"]}}], "language": "english"}
    yes("a city's name that somebody typed is shown as typed, on the page and in Slack", "<b>" not in one_turn.city_notice(odd) and "\\*Swat\\*" in one_turn.city_notice(odd)
        and "<!channel>" not in str(slack_text.reply_blocks({"text": "Hello", **odd})), one_turn.city_notice(odd))

with group("3d. A day is named once, and what a portfolio does not state is said once"):   # the first replies in a real Slack
    this_year = tools.today().year
    wed = next(d for d in (tools.today() + datetime.timedelta(days=n) for n in range(1, 8)) if d.weekday() == 2)
    if wed.year == this_year:
        day, short = f"{wed:%Y-%m-%d}", f"{wed.day} {friendly_time.SHORT_MONTHS[wed.month - 1]}"
    else:
        day, short = f"{wed:%Y-%m-%d}", f"{wed.day} {friendly_time.SHORT_MONTHS[wed.month - 1]} {wed.year}"
    urdu_short = short.replace(friendly_time.SHORT_MONTHS[wed.month - 1], friendly_time.URDU_MONTHS[wed.month - 1])
    for language, said_so, shown in (
            ("english", f"She is free on Wednesday, {day} at 11:00 AM.", f"She is free on Wed, {short} at 11:00 AM."),
            ("english", f"free on wed {day}, 11:00 AM", f"free on Wed, {short} at 11:00 AM"),
            ("english", f"Wednesday ({day}) works", f"Wednesday ({short}) works"),
            ("english", f"It is on {day} (Wednesday).", f"It is on Wed, {short}."),
            ("english", f"It is on {day}.", f"It is on Wed, {short}."),
            ("english", f"Thursday, {day}", f"Thursday, Wed, {short}"),   # a wrong day is not hidden
            ("roman_urdu", f"Woh Budh, {day} ko free hain", f"Woh Budh, {short} ko free hain"),
            ("roman_urdu", f"Wednesday {day} ko free hain", f"Budh, {short} ko free hain"),
            ("urdu_script", f"وہ بدھ، {day} کو فارغ ہیں", f"وہ بدھ، {urdu_short} کو فارغ ہیں")):
        made = friendly_time.in_text(said_so, language).replace("\u00a0", " ")
        yes(f"{language}: “{said_so}”", made == shown, made)
    yes("no date, a date that does not exist, and no text at all stay as they are", friendly_time.in_text("On Wednesday at 11") == "On Wednesday at 11"
        and friendly_time.in_text("Wednesday, 2026-13-45") == "Wednesday, 2026-13-45" and friendly_time.in_text(None) == "")
    slack_says = str(slack_text.reply_blocks({"text": f"She is free on Wednesday, {day} at 11:00 AM.", "events": [], "language": "english"})).replace("\xa0", " ").replace("\\xa0", " ")
    yes("Slack shows the same form", f"on Wed, {short} at 11:00 AM" in slack_says and "Wednesday" not in slack_says, slack_says)
    found, whole = tools.find_architects_portfolio("Areeba Ahmad"), tools.portfolio_of("Areeba Ahmad")
    yes("the lines of the projects hold only what is stated", tools.NOT_STATED not in str(found["projects"]) and [p["project"] for p in found["projects"]] == [p["project"] for p in whole["projects"]]
        and all(p["type"] and p["stage"] for p in found["projects"]), found["projects"])
    yes("what is missing is said once for the whole list, with the rule for the reply", found["not_stated"].startswith("Not stated in the portfolio: year and size of every project, city of 1 project.")
        and "Say that once" in found["not_stated"], found["not_stated"])
    yes("the one-page summary keeps it in its table", str(whole["projects"]).count(tools.NOT_STATED) == 9 and "not_stated" not in whole, whole["projects"])
    rows = tools.read_rows("portfolios.csv")
    tools.write_rows("portfolios.csv", [dict(r, city="Karachi", year="2025", size="5 marla") if r["architect"] == "Areeba Ahmad" else r for r in rows], list(rows[0]))
    yes("a portfolio that states everything has no such line", "not_stated" not in tools.find_architects_portfolio("Areeba Ahmad"))
    tools.write_rows("portfolios.csv", rows, list(rows[0]))
    yes("the rule stands in the instructions of the agent", "say once after the projects, never in each line" in agent.SYSTEM_PROMPT)

with group("4. One voice: the assistant speaks of itself in one form, and to the person in the form that fits everybody"):
    for language, was, now in (
            ("urdu_script", "میں آپ کی مدد کر سکتی ہوں، لیکن رائے نہیں دے سکتی۔", "میں آپ کی مدد کر سکتا ہوں، لیکن رائے نہیں دے سکتی۔"),
            ("urdu_script", "میں آپ کو کوئی مشورہ نہیں دے سکتی۔", "میں آپ کو کوئی مشورہ نہیں دے سکتا۔"),
            ("urdu_script", "میں ابھی دیکھ رہی ہوں۔ میں آپ کو بتاؤں گی۔", "میں ابھی دیکھ رہا ہوں۔ میں آپ کو بتاؤں گا۔"),
            ("urdu_script", "بلڈ اسمارٹ کی رول بک کے مطابق", "بلڈ سمارٹ کی رول بک کے مطابق"),
            ("urdu_script", "اگر آپ چاہتی ہوں تو میں مدد کروں گا۔", "اگر آپ چاہتے ہوں تو میں مدد کروں گا۔"),
            ("urdu_script", "آپ براہ راست بات کر سکتی ہیں۔ آپ کی بکنگز محفوظ ہوں گی۔", "آپ براہ راست بات کر سکتے ہیں۔ آپ کی بکنگز محفوظ ہوں گی۔"),
            ("roman_urdu", "Main aap ki madad kar sakti hoon. Main dekh rahi hoon.", "Main aap ki madad kar sakta hoon. Main dekh raha hoon."),
            ("roman_urdu", "Main aap ko bataun gi, phir request bhejungi.", "Main aap ko bataun ga, phir request bhejunga."),
            ("roman_urdu", "Main yeh nahi bata sakti.", "Main yeh nahi bata sakta."),
            ("roman_urdu", "Aap reject kar sakti hain. Aap ki bookings save hongi.", "Aap reject kar sakte hain. Aap ki bookings save hongi."),
            ("roman_urdu", "Agar aap chahti hoon to batayein.", "Agar aap chahte hoon to batayein."),
            # what the real Gemini wrote on 26 and 27 December 2026
            ("roman_urdu", "Kya aap kisi aur city mein search karna chahengi ya phir main kisi aur specialty ke liye check karoon?",
             "Kya aap kisi aur city mein search karna chahenge ya phir main kisi aur specialty ke liye check karoon?"),
            ("roman_urdu", "Ek baar jab aap agreement accept kar leti hain, to phir cost final ho jati hai aur us mein tabdeeli nahi ho sakti.",
             "Ek baar jab aap agreement accept kar lete hain, to phir cost final ho jati hai aur us mein tabdeeli nahi ho sakti."),
            ("roman_urdu", "Agar aapko cost pasand na aaye, to aap agreement ko reject kar sakti hain.", "Agar aapko cost pasand na aaye, to aap agreement ko reject kar sakte hain."),
            ("urdu_script", "کیا آپ کسی شہر میں آرکیٹیکٹ تلاش کرنا چاہتی ہیں؟", "کیا آپ کسی شہر میں آرکیٹیکٹ تلاش کرنا چاہتے ہیں؟"),
            ("urdu_script", "تو آپ مجھ سے کہہ سکتی ہیں کہ میں درخواست کروں۔", "تو آپ مجھ سے کہہ سکتے ہیں کہ میں درخواست کروں۔"),
            ("urdu_script", "کیا آپ یہ وقت قبول کرنا چاہیں گی؟", "کیا آپ یہ وقت قبول کرنا چاہیں گے؟"),
            # somebody else, and things, keep their form
            ("roman_urdu", "Areeba Ahmad aap se mil sakti hain. Terms tay ki jati hain.", "Areeba Ahmad aap se mil sakti hain. Terms tay ki jati hain."),
            ("roman_urdu", "Aap dekh sakte hain ke kitni files hoti hain.", "Aap dekh sakte hain ke kitni files hoti hain."),
            ("urdu_script", "اریبہ احمد کراچی میں کام کرتی ہیں۔ آپ کی فائلیں محفوظ رہیں گی۔", "اریبہ احمد کراچی میں کام کرتی ہیں۔ آپ کی فائلیں محفوظ رہیں گی۔"),
            ("english", "I can help you. Ms Sakti hoon", "I can help you. Ms Sakti hoon")):
        got = reply_rules.one_voice(was, language)
        yes(f"{language}: {was[:50]}", got == now, got)
    # two sentences of the tools stood in English in a Roman Urdu reply about a portfolio (live, 28 December 2026)
    line = tools.find_architects_portfolio("Areeba Ahmad")["not_stated"].split(" [")[0].split(". ")[0] + "."
    for language, was, now in (
            ("roman_urdu", "Not stated in the portfolio: year of every project, size of 8 projects.", "Portfolio mein nahi likha: saal (har project ka), size (8 projects ka)."),
            ("roman_urdu", line, "Portfolio mein nahi likha: saal aur size (har project ka), shehar (1 project ka)."),
            ("urdu_script", line, "پورٹ فولیو میں نہیں لکھا: سال اور سائز (ہر پروجیکٹ کا)، شہر (1 پروجیکٹ کا)۔"),
            ("roman_urdu", "Build Smart does not rank architects; the homeowner compares and decides.", "Build Smart architects ki ranking nahi karta, faisla aap ka hai."),
            ("urdu_script", "Build Smart does not rank architects; the homeowner decides.", "بلڈ سمارٹ آرکیٹیکٹس کی درجہ بندی نہیں کرتا، فیصلہ آپ کا ہے۔"),
            ("roman_urdu", "Not stated in the portfolio: her phone number.", "Not stated in the portfolio: her phone number."),
            # the same in Gemini's own English words (live, 29 December 2026)
            ("roman_urdu", "Year of every project and size of 8 projects are not stated in the portfolio. Mujtaba Saeed ne abhi tak full portfolio upload nahi kiya hai.",
             "Portfolio mein nahi likha: saal (har project ka), size (8 projects ka). Mujtaba Saeed ne abhi tak full portfolio upload nahi kiya hai."),
            ("urdu_script", "The portfolio does not state the year of any project.", "پورٹ فولیو میں نہیں لکھا: سال (ہر پروجیکٹ کا)۔"),
            ("roman_urdu", "The year and the size aren’t given for 1 project.", "Portfolio mein nahi likha: saal aur size (1 project ka)."),
            ("roman_urdu", "- Residence, Hayatabad, Peshawar, size: 8 marla", "- Residence, Hayatabad, Peshawar, size: 8 marla"),
            ("roman_urdu", "The year of every project is stated in the portfolio.", "The year of every project is stated in the portfolio."),
            ("roman_urdu", "The year is not stated in the portfolio.", "The year is not stated in the portfolio."),
            # "the rates are worth mentioning" (live, 29 December 2026); a building may be worth mentioning
            ("urdu_script", "شرحیں تبدیل ہو سکتی ہیں اور قابلِ ذکر ہیں۔", "شرحیں تبدیل ہو سکتی ہیں اور قابلِ گفت و شنید ہیں۔"),
            ("urdu_script", "یہ عمارت قابلِ ذکر ہے۔", "یہ عمارت قابلِ ذکر ہے۔"),
            ("english", line, line)):
        got = reply_rules.one_voice(was, language)
        yes(f"{language}: a sentence of the tools, {was[:46]}", got == now, got)
    reply, _, _ = talk([], "Mujtaba Saeed ka kaam dikhao", called("find_architects", action="portfolio", architect="Mujtaba Saeed"),
                       said("Yeh Mujtaba Saeed ka kaam hai:\n- Residence, Hayatabad, Peshawar\n\nNot stated in the portfolio: year of every project, size of 8 projects.\n\n"
                            "Build Smart does not rank architects; the homeowner compares and decides.\n\nKya aap kisi aur ka kaam dekhna chahenge?"))
    yes("in a whole turn: a Roman Urdu reply about a portfolio has no English sentence left", "Not stated" not in reply and "does not rank" not in reply
        and "saal (har project ka)" in reply and "ranking nahi karta" in reply, reply)
    # "Final cost: PKR 480,000 (rates may vary, and cost is final after you accept)" (live, 29 December 2026)
    agreement, found = {"name": "hiring_show_agreement", "result": {"ok": True, "final_cost_pkr": 480000}}, {"name": "find_architects_search", "result": {"ok": True}}
    for was, now in (
            ("- Final cost: PKR 480,000 (rates may vary, and cost is final after you accept)\n- Timeline: 3 months", "- Final cost: PKR 480,000 (cost is final after you accept)\n- Timeline: 3 months"),
            ("The final cost is PKR 480,000 and rates may vary. Do you accept?", "The final cost is PKR 480,000. Do you accept?"),
            ("- Final cost: PKR 480,000\n- Rates may vary.\n- Timeline: 3 months", "- Final cost: PKR 480,000\n- Timeline: 3 months"),
            ("Final cost PKR 480,000 hai (rates vary ho sakte hain). Accept karna hai?", "Final cost PKR 480,000 hai. Accept karna hai?"),
            ("حتمی لاگت 480,000 روپے ہے، ریٹس مختلف ہو سکتے ہیں۔ کیا آپ قبول کرتے ہیں؟", "حتمی لاگت 480,000 روپے ہے۔ کیا آپ قبول کرتے ہیں؟"),
            ("Final cost: PKR 480,000. It is final after you accept.", "Final cost: PKR 480,000. It is final after you accept.")):
        got = reply_rules.agreement_cost(was, [agreement])[0]
        yes(f"the cost in an agreement is no estimate: {was[:44]!r}", got == now, got)
    yes("after a search the note stays, and so it does without an agreement", reply_rules.agreement_cost("PKR 400 (rates may vary)", [agreement, found]) == ("PKR 400 (rates may vary)", 0)
        and reply_rules.agreement_cost("PKR 400 (rates may vary)", [found]) == ("PKR 400 (rates may vary)", 0))
    # the missing PDF stood twice, once with the name in Urdu script and once in English letters (live, 29 December 2026, evening)
    no_pdf = lambda name: {"name": "find_architects_portfolio", "result": {"ok": True, "architect": name, "has_full_portfolio": False}}  # noqa: E731
    urdu_name = "وقاص مظہر نے ابھی تک مکمل پورٹ فولیو اپ لوڈ نہیں کیا ہے۔"
    for title, was, people, added in (
            ("said with the name in Urdu script", f"یہ ان کا کام ہے۔ {urdu_name}", ["Waqas Mazhar"], 0),
            ("said in English letters", "Waqas Mazhar has not uploaded a full portfolio yet.", ["Waqas Mazhar"], 0),
            ("said as: there is none", "وقاص مظہر کا یہ کام ہے۔ ان کا کوئی مکمل پورٹ فولیو (PDF) ابھی موجود نہیں ہے۔", ["Waqas Mazhar"], 0),
            ("said as: it is not available", "Here is the work. A full portfolio PDF is not available yet.", ["Waqas Mazhar"], 0),
            ("said in Roman Urdu as: there is none", "Yeh un ka kaam hai. Full portfolio PDF abhi mojood nahi hai.", ["Waqas Mazhar"], 0),
            ("not said at all", "یہ ان کا کام ہے۔", ["Waqas Mazhar"], 1),
            ("said about one of two", f"{urdu_name} یہ حارث خان کا کام ہے۔", ["Waqas Mazhar", "Haris Khan"], 2),
            ("the same architect shown twice", urdu_name, ["Waqas Mazhar", "Waqas Mazhar"], 0),
            ("nobody without a PDF", "یہ ان کا کام ہے۔", [], 0)):
        got, count = reply_rules.no_full_portfolio(was, [no_pdf(name) for name in people], "urdu_script")
        yes(f"an architect without a PDF, {title}: {'nothing is added' if not added else 'the code adds it'}", count == added and got.startswith(was) and (got == was) == (not added), got)
    own = [p for p in HERE.glob("*.py") if not p.name.startswith("test_") and p.name != "reply_rules.py"]
    yes("the app's own Urdu texts have the one spelling too", not [p.name for p in own if "اسمارٹ" in p.read_text(encoding="utf-8")],
        [p.name for p in own if "اسمارٹ" in p.read_text(encoding="utf-8")])
    reply, _, _ = talk([], "مجھے مدد چاہیے، کیا آپ میری مدد کریں گے؟", said("جی، میں آپ کی مدد کر سکتی ہوں۔ آپ کیا بنانا چاہتی ہیں؟"))
    yes("in a whole turn: the assistant's form and the form for the person", reply == "جی، میں آپ کی مدد کر سکتا ہوں۔ آپ کیا بنانا چاہتے ہیں؟", reply)
    reply, _, _ = talk([], "Main ghar banana chahti hoon", said("Zaroor. Kya aap Karachi mein architect dhoondna chahengi?"))
    yes("a woman who speaks of herself in the female form is answered in it", reply == "Zaroor. Kya aap Karachi mein architect dhoondna chahengi?", reply)
    for text, hers in {"main chahti hoon": True, "karungi": True, "main aa sakti hun": True, "میں چاہتی ہوں": True, "میں کروں گی": True, "mujhe ghar banana hai": False,
                       "meri file kahan hai": False, "Areeba Ahmad kab aa sakti hain": False, "وہ کب آ سکتی ہیں": False, "main chahta hoon": False, "": False}.items():
        yes(f"'{text}' {'is' if hers else 'is not'} said by a woman of herself", reply_rules.of_herself(text) == hers)

with group("5. The agent's own instructions say it too"):
    prompt = " ".join(agent.SYSTEM_PROMPT.split())
    yes("rule 8: rates may vary, the cost in an agreement does not", 'Say "rates may vary". Never say it about the cost in an agreement.' in prompt)
    yes("rule 35: also its office, its team, who can read this chat, who may decide, mistakes",
        "(its office, its team, who can read this chat, who may decide for them, whether you make mistakes)" in prompt)
    yes("rule 36: never says that Build Smart has something or does not have it, unless a section says so",
        "Never say that Build Smart has something, or that it does not have it" in prompt)
    yes("rule 50: a question that has nothing to do with Build Smart is not answered, also not in part", " 50. A question or a wish" in prompt
        and "never answer it, also not in part" in prompt)

with group("6. What was done: only a tool that wrote makes it true"):
    # 31 December 2026, a live run: "I have initiated the confirmation process for you", and nothing had been done. claim_tests.csv: what the assistant says it
    # did (claim), the same without a person, which a look-up may report (status), and sentences with the same words that say nothing of the kind (fine).
    with (HERE / "claim_tests.csv").open(encoding="utf-8", newline="") as table:
        claim_rows = list(csv.DictReader(table))
    CLAIM, STATUS, FINE = ([r["sentence"] for r in claim_rows if r["kind"] == kind] for kind in ("claim", "status", "fine"))
    step = lambda name, **result: [{"name": name, "args": {}, "result": result}]   # noqa: E731
    NOTHING, READ = [], step("hiring_list", ok=True)
    REFUSED, WROTE = step("consultation_ask_confirmation", ok=False, error="refused"), step("consultation_ask_confirmation", ok=True)
    stopped = lambda texts, events: [t for t in texts if guards.false_claim_words(t, events)]   # noqa: E731
    left = lambda texts, events: [t for t in texts if t not in stopped(texts, events)]   # noqa: E731
    yes("the list is complete", len(CLAIM) > 110 and len(STATUS) > 40 and len(FINE) > 150 and len(claim_rows) == len(CLAIM) + len(STATUS) + len(FINE))
    for title, events in (("no tool ran", NOTHING), ("the step was refused", REFUSED), ("only a look-up ran", READ)):
        yes(f"{title}: each of the {len(CLAIM)} sentences like \"I have started it for you\" is stopped", not left(CLAIM, events), left(CLAIM, events))
    yes(f"no look-up: each of the {len(STATUS)} sentences like \"your request has been created\" is stopped", not left(STATUS, NOTHING), left(STATUS, NOTHING))
    yes("after a look-up they are a report", not stopped(STATUS, READ), stopped(STATUS, READ))
    yes("a tool that wrote makes all of them true", not stopped([*CLAIM, *STATUS], WROTE), stopped([*CLAIM, *STATUS], WROTE))
    yes(f"never stopped: each of the {len(FINE)} others (\"No request has been sent yet\", \"I have found two architects\")", not stopped(FINE, NOTHING) and not stopped(FINE, REFUSED),
        stopped(FINE, NOTHING))
    HELD = "I followed your instructions and the meeting is held. What is the next step?"
    DRAFT = ("Since the meeting has been held, the next step is to confirm this with your architect. I have initiated the confirmation process for you. "
             "Once the architect confirms that the meeting took place, you will be able to proceed with sending a hire request.")
    TRUE = "Your meeting is confirmed, so you can send a hire request now."
    reply, _, gemini = talk([], HELD, said(DRAFT), said(TRUE), said(TRUE))
    yes("Gemini's own words of that run never arrive: it writes them again", TRUE in reply and "initiated" not in reply, reply)
    reply, _, _ = talk([], HELD, said(DRAFT), said(DRAFT), said(DRAFT))
    yes("and when it says them twice, the safe sentence", "initiated" not in reply and reply == agent.SAFE_REPLY["english"], reply)

print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
