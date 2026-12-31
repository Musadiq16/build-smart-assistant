# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
The city and the kind of a project come only from the person.

Class of 24 December 2026: in a new chat, "i want to hire her for a porject" became a hire request for a "Residential
project, Islamabad". Nobody had said that city: it was the city of the person's account. The project was in Clifton,
Karachi. So the code checks both before a hire request gets its Yes card, as it does with the homeowner's name. Each must be

- in the person's own words in this chat, or
- in their own earlier record with the same architect, or
- the person's answer to the one short question that the code asks here. That question offers the city of the account as a
  suggestion ("Your account says Islamabad."), and a plain yes to it means that city. In no other way does the city of the
  account get on a request.

Gemini reads the words; the code only checks that what Gemini sends was really said, in English, Roman Urdu or Urdu.

26 December 2026: the text of the project is the person's own words too (_project). First what they wrote about it in this chat,
then the text of their booking with this architect, never a word that only Gemini wrote: "house" for a "Villa design on 8 marla"
is not taken, although both are homes, and neither is a translation. The note of a booking follows the same rule.
"""
import difflib
import functools
import re

import accounts
import mcp_link
import meeting_held
import new_request
import tools

HIRE, BOOK = "hiring_send_request", "consultation_book"

# The cities people name here, with their name in Urdu letters. Any other city works too: the person types it.
CITY_IN_URDU = {
    "Peshawar": "پشاور", "Islamabad": "اسلام آباد", "Karachi": "کراچی", "Lahore": "لاہور", "Abbottabad": "ایبٹ آباد",
    "Abu Dhabi": "ابوظہبی", "Rawalpindi": "راولپنڈی", "Faisalabad": "فیصل آباد", "Multan": "ملتان", "Quetta": "کوئٹہ",
    "Hyderabad": "حیدرآباد", "Gujranwala": "گوجرانوالہ", "Sialkot": "سیالکوٹ", "Gujrat": "گجرات", "Sargodha": "سرگودھا",
    "Bahawalpur": "بہاولپور", "Sukkur": "سکھر", "Larkana": "لاڑکانہ", "Mardan": "مردان", "Swat": "سوات", "Swabi": "صوابی",
    "Nowshera": "نوشہرہ", "Charsadda": "چارسدہ", "Kohat": "کوہاٹ", "Mansehra": "مانسہرہ", "Haripur": "ہری پور",
    "Muzaffarabad": "مظفرآباد", "Mirpur": "میرپور", "Murree": "مری", "Attock": "اٹک", "Jhelum": "جہلم", "Chakwal": "چکوال",
    "Taxila": "ٹیکسلا", "Dera Ismail Khan": "ڈیرہ اسماعیل خان", "Bannu": "بنوں", "Gwadar": "گوادر", "Sahiwal": "ساہیوال",
    "Okara": "اوکاڑہ", "Sheikhupura": "شیخوپورہ", "Kasur": "قصور", "Jhang": "جھنگ", "Rahim Yar Khan": "رحیم یار خان",
    "Gilgit": "گلگت", "Skardu": "اسکردو", "Chitral": "چترال"}
NOT_CITIES = frozenset(("pakistan", "punjab", "sindh", "balochistan", "khyber pakhtunkhwa", "kpk", "kp", "azad kashmir", "ajk", "uae"))
SHORT_NAMES = {"pindi": "Rawalpindi", "rwp": "Rawalpindi", "پنڈی": "Rawalpindi", "isb": "Islamabad", "khi": "Karachi",
               "lhr": "Lahore", "fsd": "Faisalabad"}

# The words that name a kind of project, in the three languages.
KIND_WORDS = {
    "Residential": "house houses home homes ghar makan makaan residence residential villa villas bungalow apartment apartments "
                   "flat flats kothi farmhouse duplex گھر گھروں مکان مکانات رہائشی ولا بنگلہ فلیٹ کوٹھی اپارٹمنٹ",
    "Commercial": "shop shops office offices plaza commercial dukan dukaan dukanein market mall showroom warehouse factory "
                  "restaurant cafe دکان دکانیں دفتر آفس پلازہ کمرشل مارکیٹ شوروم گودام فیکٹری ریسٹورنٹ",
    "Interior": "interior interiors انٹیریئر اندرونی",
    "Healthcare": "clinic hospital کلینک ہسپتال اسپتال",
    "Education": "school schools college university classroom classrooms academy madrasa madrassa اسکول سکول کالج یونیورسٹی مدرسہ",
    "Hospitality": "hotel hotels guesthouse resort ہوٹل",
    "Religious": "mosque masjid مسجد",
    "Cultural": "museum library میوزیم لائبریری"}
KIND_OF_WORD = {word: kind for kind, words in KIND_WORDS.items() for word in words.split()}
LONG_KIND_WORDS = [word for word in KIND_OF_WORD if word.isascii() and len(word) > 3]

YES = frozenset("yes yeah yep yup haan han haa ji jee ok okay sure theek thik right correct sahi bilkul "
                "جی ہاں ٹھیک بالکل صحیح درست".split())
NOT = frozenset("not no nope nahi nahin nai na mat never نہیں نہ مت".split())
AFTER_A_CITY = frozenset("mein main me ka ki ke par میں کا کی کے پر".split())   # "Islamabad mein nahi"
STOP = frozenset("cancel stop leave forget later wait thanks thank rehne chhoro choro baad shukriya "
                 "منسوخ رہنے چھوڑیں چھوڑو بعد شکریہ".split())
# Words that say nothing about a city or a kind, so "yes, it is in the same city" is a plain yes.
PLAIN = frozenset(
    "a an the it is its that this there here in at for of my our your me we i be will and also too same city project please "
    "sir madam good great fine account says like mera meri mere hamara hamari hamare hai hain he ho hoga hogi wahi wohi usi "
    "isi yehi yahi waheen shehar sheher aur bhi par mein main me ka ki ke ko kar karo karein dein do please ge "
    "go ahead send bhej bhejo bhejein کر کرو کریں دو دیں بھیج بھیجیں پلیز "
    "ہے ہیں ہو ہوگا ہوگی وہی اسی یہی میں کا کی کے کو پر میرا میری میرے ہمارا ہماری ہمارے شہر پروجیکٹ اور بھی یہ وہ ہم".split())
# Words of every project: they do not say what this one is ("Project on 8 marla").
GENERAL = PLAIN | YES | NOT | frozenset(
    "new hire hiring architect request send design work plan plans build building construction construct make want need with on "
    "to from her him them she he marla marlas kanal sqft square feet foot storey story stories floor ground first second plot "
    "size small big naya nayi naye banana banwana kaam zameen نیا نئی نئے ہائر آرکیٹیکٹ درخواست ڈیزائن کام مرلہ کنال منزلہ بنانا "
    "بنوانا پلاٹ".split())

# ---------- the question ----------
CITY_ASK = {"english": "Which city is the project in?", "roman_urdu": "Project kis shehar mein hai?",
            "urdu_script": "پروجیکٹ کس شہر میں ہے؟"}
ACCOUNT_SAYS = {"english": "Your account says {city}.", "roman_urdu": "Aap ke account mein {city} likha hai.",
                "urdu_script": "آپ کے اکاؤنٹ میں {city} لکھا ہے۔"}
KIND_ASK = {"english": "What kind of project is it? For example a house, a shop, an office or interior work.",
            "roman_urdu": "Yeh kis qisam ka project hai? Maslan ghar, dukaan, office ya interior ka kaam.",
            "urdu_script": "یہ کس قسم کا پروجیکٹ ہے؟ مثلاً گھر، دکان، دفتر یا انٹیریئر کا کام۔"}
KIND_TOO = {"english": "And what kind of project is it, for example a house, a shop, an office or interior work?",
            "roman_urdu": "Aur yeh kis qisam ka project hai, maslan ghar, dukaan, office ya interior ka kaam?",
            "urdu_script": "اور یہ کس قسم کا پروجیکٹ ہے، مثلاً گھر، دکان، دفتر یا انٹیریئر کا کام؟"}


def _offer(language: str, city: str) -> str:
    return ACCOUNT_SAYS[language].format(city=CITY_IN_URDU.get(city, city) if language == "urdu_script" else city)


def question(asks: list[str], language: str) -> str:
    """The one short question for what is missing ("city", "kind"), in the person's language."""
    if "city" not in asks:
        return KIND_ASK[language]
    city = _account_city()
    return " ".join([CITY_ASK[language], *([_offer(language, city)] if city else []),
                     *([KIND_TOO[language]] if "kind" in asks else [])])


# ---------- reading words ----------

def _words(text) -> list[str]:
    return re.findall(r"[^\W_]+", re.sub(r"n['’]t\b", " not", str(text or "").casefold()))


def _sound(words: list[str]) -> str:
    """The consonants of a city's name, the same for "Karachee", "Karachi" and "کراچی"."""
    joined = "".join(new_request._sounds(word) for word in words).replace("q", "k")
    return re.sub(r"(.)\1+", r"\1", joined)


@functools.lru_cache(maxsize=256)
def _city(city: str) -> tuple:
    """(its words, its words in Urdu letters, its consonants)."""
    name = _words(city)
    return name, _words(CITY_IN_URDU.get(" ".join(name).title(), "")), _sound(name)


@functools.lru_cache(maxsize=512)
def _parts(text: str) -> tuple:
    """Every one to three words of a text that may be a city's name, with their consonants and the words around them."""
    words = _words(text)
    return tuple((words[start:end], _sound(words[start:end]), words[max(0, start - 2):start], words[end:end + 2])
                 for start in range(len(words)) for end in range(start + 1, min(start + 4, len(words) + 1)))


# Letters that people type for one another in Urdu: "لاھور" is "لاہور", "اسلام اباد" is "اسلام آباد".
SAME_LETTERS = str.maketrans("كيىھۃةآأ", "کییہہہاا")


def _is_city(part: list[str], heard: str, city: str) -> bool:
    """These words are the name of the city: written the same, in Urdu letters, a short name, or only misspelled."""
    name, urdu, sound = _city(city)
    if part in (name, urdu) or (len(part) == 1 and SHORT_NAMES.get(part[0], "").casefold() == " ".join(name)):
        return True
    if sound != heard:
        return False
    if not all(word.isascii() for word in part):   # the consonants alone are not enough: "for hire" ("لیے ہائر") has those of Lahore
        if not urdu:   # a city that is not on the list: its spelling in Urdu is not known
            return len(sound) > 2 and len(part) == len(name)
        said, wanted = ("".join(words).translate(SAME_LETTERS) for words in (part, urdu))
        return said == wanted or (len(wanted) > 4 and difflib.SequenceMatcher(None, said, wanted).ratio() >= 0.8)
    said, wanted = "".join(part), "".join(name)
    return len(sound) > 2 and said[0] == wanted[0] and difflib.SequenceMatcher(None, said, wanted).ratio() >= 0.7


def names_city(city: str, text: str) -> bool:
    """The text names this city, and does not say that it is another one ("not in Islamabad", "Islamabad mein nahi")."""
    return any(_is_city(part, heard, city) and not (
        "not" in before or (after[:1] and after[0] in NOT)
        or (len(after) > 1 and after[0] in AFTER_A_CITY and after[1] in NOT)) for part, heard, before, after in _parts(text))


def cities_in(text: str) -> set[str]:
    """The cities of the list that a text names."""
    return {city for city in CITY_IN_URDU if names_city(city, text)}


def city_alone(place: str) -> str:
    """The city of a place that has more than a city: "Clifton, Karachi" is Karachi, "Khuzdar, Balochistan" is Khuzdar (live check of
    26 December 2026: the comma was refused). Letters and spaces only, or two cities of the list: it stays as it is."""
    if re.fullmatch(r"[A-Za-z ]*", place):
        return place
    parts = [" ".join(part.split()) for part in re.split(r"[,،;/()]", place)]
    parts = [part for part in parts if part and part.casefold() not in NOT_CITIES]
    listed = {city for part in parts for city in CITY_IN_URDU if _is_city(_words(part), _sound(_words(part)), city)}
    if not listed and any(ch.isdigit() for ch in place):   # "DHA Phase 6 Karachi"
        listed = cities_in(place)
    return listed.pop() if len(listed) == 1 else place if listed or not parts else parts[-1]


def _kind(word: str, spelling: bool = False) -> str:
    if word not in KIND_OF_WORD and spelling and word.isascii() and len(word) > 3:
        word = next(iter(difflib.get_close_matches(word, LONG_KIND_WORDS, 1, 0.88)), word)
    return KIND_OF_WORD.get(word, "")


def kinds_in(text: str, spelling: bool = False) -> set[str]:
    """The kinds of project a text names. spelling: a small spelling mistake counts too (what a person typed)."""
    return {_kind(word, spelling) for word in _words(text)} - {""}


def _other_words(text: str) -> set[str]:
    """The words that may be a city or a kind that is on no list ("petrol pump", "Kamra")."""
    return {w for w in _words(text) if not (w in GENERAL or w in KIND_OF_WORD or w in STOP or w.isdigit())}


# ---------- the person's own words about the project ----------
# Parts of a building and work on one: they say what the project is, as a kind does.
PART_WORDS = frozenset("kitchen kitchens bathroom bathrooms washroom basement rooftop renovation extension کچن باتھ واش بیسمنٹ مرمت "
                       "توسیع".split())
# Words that may stand beside such a word: "8 marla double storey house with a lawn".
BESIDE = frozenset(
    "one two three four five six seven eight nine ten single double triple marla marlas kanal kanals sqft sq ft square feet foot "
    "yard yards gaz storey storeys story stories floor floors ground first second upper lower portion plot size small big large new "
    "old modern simple design plan map work project building construction bedroom bedrooms bed room rooms bath lawn garden garage "
    "roof wall boundary front elevation manzil manzila manzilah naya nayi naye purana purani purane chota choti chhota chhoti bara "
    "bari kamra kamre kamron naqsha kaam teen char paanch panch مرلہ مرلے کنال منزل منزلہ نیا نئی نئے پرانا پرانی پرانے چھوٹا چھوٹی بڑا "
    "بڑی بڑے تین چار پانچ ڈیزائن نقشہ کمرہ کمرے کمروں پلاٹ مربع فٹ گز کام تعمیر عمارت لان".split())
# Words that join the others. They say nothing alone, so a text never starts or ends with one.
JOINS = frozenset("a an the of in on at with and or to for my our its mera meri mere apna apni apne hamara hamari hamare ka ki ke ko mein "
                  "main me par pe aur ya wala wali wale کا کی کے کو میں پر اور یا والا والی والے میرا میری میرے اپنا اپنی اپنے ہمارا ہماری "
                  "ہمارے".split())
MY = frozenset("my our mera meri mere apna apni apne hamara hamari hamare میرا میری میرے اپنا اپنی اپنے ہمارا ہماری ہمارے".split())
GIVE_OR_TWO = frozenset(("do", "دو"))   # "do manzila ghar" is two storeys, "hire kar do" is not
OTHERS = frozenset("at her his their your unka unki unke aapka aapki aapke".split())   # "at her office"
OTHERS_BEFORE_KE = frozenset("un aap at ان آپ".split())   # "un ke office mein", "at the office"
MAKERS = frozenset("architect architects designer designers engineer engineers آرکیٹیکٹ ڈیزائنر انجینئر".split())   # "a residential architect"
# Words of the talk with the architect, not of the project.
OF_THE_TALK = frozenset("meeting meetings held confirmed confirm consultation consult accepted request discuss discussion talk about "
                        "book booking visit site mulaqat baat ملاقات مشاورت میٹنگ بات بک".split())
BREAK_RE = re.compile(r"[?!؟۔;؛:.\n]")
ONE_WORD_RE = re.compile(r"\d+|[^\W\d_]+")


def _tokens(text: str) -> list[tuple[str, int, int]]:
    """The words of a text in their order, each with its place in it: "5marla" is "5" and "marla", "۵" is "5"."""
    return [(str(int(m[0])) if m[0].isdecimal() else m[0].casefold(), m.start(), m.end()) for m in ONE_WORD_RE.finditer(str(text or ""))]


def _same_word(said: str, sent: str) -> bool:
    """The same word, also in the plural or with a small spelling mistake. A translation is another word."""
    if said == sent or said.isdecimal() or sent.isdecimal():
        return said == sent
    short, long = sorted((said, sent), key=len)
    return (len(short) > 3 and long.startswith(short) and len(long) - len(short) < 3) or (
        len(sent) > 4 and said[0] == sent[0] and difflib.SequenceMatcher(None, said, sent).ratio() >= 0.85)


def _heard_as(said: str, sent: str) -> bool:
    """The same word in the other letters: "پیٹرول" is "petrol". It finds the person's word, it never puts Gemini's in its place."""
    return said.isascii() != sent.isascii() and len(sound := new_request._sounds(said)) > 2 and sound == new_request._sounds(sent)


def _only_said(note: str, texts: list[str]) -> bool:
    """Every word of the note is in the person's own texts."""
    said = {word for text in texts for word, _, _ in _tokens(text)}
    return all(word in said or word in JOINS or any(_same_word(other, word) for other in said) for word, _, _ in _tokens(note))


def _parts_of_project(text: str, note: str = "") -> list[str]:
    """
    What a text of the person says about their project, word for word, the longest part first: "Hire her for my 5 marla house in
    Clifton" gives "5 marla house". note: Gemini's text; it shows which other words are about the project ("petrol pump"). Not
    theirs: "not a house", "at her office", "a residential architect".
    """
    tokens, text = _tokens(text), str(text or "")
    words = [word for word, _, _ in tokens]
    names = {word for name in new_request.architects_in(text) for word in _words(name)}
    hints = _other_words(note) - OF_THE_TALK - names

    def joined(left: int) -> bool:
        """No end of a sentence between this word and the next one ("1.5" is one number)."""
        between = text[tokens[left][2]:tokens[left + 1][1]]
        return not BREAK_RE.search(between) or (between == "." and words[left].isdecimal() and words[left + 1].isdecimal())

    def names_it(at: int) -> bool:
        word, before = words[at], words[max(0, at - 3):at]
        if not (_kind(word, True) or word in PART_WORDS or any(_same_word(word, h) or _heard_as(word, h) for h in hints)):
            return False
        after, near = words[at + 1:at + 3], before[-1:]
        return not ("not" in before or (after[:1] and after[0] in NOT - {"not", "no"}) or (after[:1] and after[0] in MAKERS)
                    or (near and near[0] in OTHERS) or (near and near[0] in JOINS and before[-2:-1] and before[-2] in OTHERS_BEFORE_KE))

    about = [names_it(at) for at in range(len(words))]
    listed = any(good and (_kind(word, True) or word in PART_WORDS) for good, word in zip(about, words))
    shared = [h for h in hints if any(_same_word(word, h) or _heard_as(word, h) for word in words)]
    if not listed and len(shared) * 2 < len(hints):   # one stray word in common ("call") is no project
        return []

    def fits(at: int) -> bool:
        word = words[at]
        if word in GIVE_OR_TWO:
            return at + 1 < len(words) and words[at + 1].startswith(("man", "mar", "kan", "kam", "منز", "مرل", "کنا", "کمر"))
        return about[at] or word.isdecimal() or word in BESIDE or word in JOINS - {"for", "to"}

    found = []
    for at in (at for at, good in enumerate(about) if good):
        start = end = at
        while start and joined(start - 1) and fits(start - 1):
            start -= 1
        while end + 1 < len(words) and joined(end) and fits(end + 1):
            end += 1
        while words[start] in JOINS and start < at:
            start += 1
        while words[end] in JOINS and end > at:
            end -= 1
        found.append((text[tokens[start][1]:tokens[end][2]], bool(set(words[max(0, start - 2):end]) & MY)))
    if new_request.is_question(text):   # "which architects design villas?" is not about their own project
        found = [part for part in found if part[1]]
    return sorted((part for part, _ in found), key=len, reverse=True)


# ---------- what is known ----------

def _turns(earlier: list, user_text: str) -> list[tuple[str, str]]:
    """The chat as (what the agent said last, what the person then wrote), oldest first, this message last."""
    turns, before = [], ""
    for content in earlier:
        text = "".join(p.text for p in (content.parts or []) if p.text and not p.thought)
        if text and content.role == "model":
            before = text
        elif text:
            turns.append((before, text.split("\n\n[Reply language:")[0]))
            before = ""
    return [*turns, (before, user_text)]


def _account_city() -> str:
    """The city of the signed-in person's account, as a request would save it, or ''."""
    me = accounts.current()
    row = accounts.homeowner_by_id(me.id) if me is not None and me.role == "homeowner" else None
    return tools.clean_project_city((row or {}).get("city"))[0] if row else ""


def _asked(before: str, what: str) -> bool:
    """The agent's last text was the code's question for the city or for the kind."""
    texts = CITY_ASK.values() if what == "city" else [*KIND_ASK.values(), *KIND_TOO.values()]
    return any(text in before for text in texts)


def _plain_yes(text: str) -> bool:
    """A yes to the city that the question offered. It may also say the kind ("yes, a house"), never another city."""
    words = set(_words(text))
    city = set(_words(_account_city()))
    return bool(words & YES) and not words & (NOT | STOP) and all(
        w in YES or w in PLAIN or w in city or w in KIND_OF_WORD or w in ("marla", "kanal") or w.isdigit() for w in words)


def _agreed(turns: list) -> bool:
    """The person said yes to the city of their account, and has named no other city since."""
    city, agreed = _account_city(), False
    for before, said in turns:
        if city and any(_offer(language, city) in before for language in ACCOUNT_SAYS) and _plain_yes(said):
            agreed = True
        elif cities_in(said) - {city}:
            agreed = False
    return agreed


def _answer(turns: list, what: str) -> str:
    """What the person last answered to the code's question for the city or the kind, when it holds an answer."""
    for before, said in reversed(turns):
        if _asked(before, what) and not new_request.is_question(said) and (
                (_other_words(said) and not (what == "kind" and _only_a_place(said)))
                or (kinds_in(said, True) if what == "kind" else cities_in(said))):
            return " ".join(said.split())
    return ""


def _only_a_place(said: str) -> bool:
    """The answer says where the project is, not what it is: "Karachi", "Clifton, Karachi"."""
    last = re.split(r"[,،]", said)
    return bool(cities_in(last[-1])) and (len(last) > 1 or not _other_words(said) - {
        word for part, heard, _, _ in _parts(said) if any(_is_city(part, heard, city) for city in CITY_IN_URDU) for word in part})


def _records(architect: str) -> tuple[list[str], list[str]]:
    """(the texts, the cities) of the signed-in person's own earlier records with this architect, newest first; the texts of their
    bookings come before all others, then those of their hire requests."""
    me = accounts.current()
    arch = tools.find_architect_row(architect) if architect else None
    if me is None or not arch:
        return [], []
    texts, cities = [], []
    for name, fields in (("consultations.csv", ("message", "")), ("hire_requests.csv", ("project_note", "project_city")),
                         ("projects.csv", ("title", "city")), ("agreements.csv", ("project_title", ""))):
        mine = [r for r in tools.read_rows_if_any(name) if r.get("homeowner_id") == me.id
                and tools.same(r.get("architect", ""), arch["architect"])]
        texts += [r[fields[0]] for r in reversed(mine) if r.get(fields[0])]
        cities += [r[fields[1]] for r in reversed(mine) if fields[1] and r.get(fields[1])]
    return texts, cities


def _without_city(note: str, city: str) -> str:
    """The note without a city nobody named: "House in Islamabad" becomes "House"."""
    cut = re.sub(rf"[\s,]*\b(?:in|at|for)?\s*\b{re.escape(city)}\b", "", note, flags=re.IGNORECASE)
    return " ".join(cut.split()).strip(" ,")


def _project(note: str, turns: list, old_texts: list[str]) -> str:
    """
    The text of the project, in the person's own words: what they wrote about it in this chat (as Gemini put it, when every word is
    theirs), else their answer to the code's question, else the text of an earlier record, their booking first. '' when none of
    them names a project: then the code asks.
    """
    said = [text for _, text in turns]
    parts = [found for text in reversed(said) if (found := _parts_of_project(text, note))]   # the newest message first
    if parts:
        theirs = {word for found in parts for part in found for word, _, _ in _tokens(part)}
        named = [word for word, _, _ in _tokens(note) if _kind(word) or word in PART_WORDS or word in _other_words(note)]
        good = named and _only_said(note, said) and all(any(_same_word(word, sent) for word in theirs) for sent in named if _kind(sent))
        return note if good else parts[0][0]
    return _answer(turns, "kind") or next((text for text in old_texts if kinds_in(text, True) or PART_WORDS & set(_words(text))), "")


def check(step: str, args: dict, user_text: str, earlier: list) -> tuple[dict, list[str]]:
    """
    (the inputs, what must be asked: "city", "kind"). For a hire request: a city or a project that nobody named is asked; what an
    earlier record or the person's answer already gives is filled in, and the project is their own text (_project). For a booking,
    whose note is optional: a note with a word the person never wrote gives way to their own words, or is left out. Any other
    step stays as it is.
    """
    if step not in (HIRE, BOOK):
        return args, []
    args, turns = dict(args), _turns(earlier, user_text)
    texts = [said for _, said in turns]
    old_texts, old_cities = _records(str(args.get("architect") or ""))

    def said_city(city: str) -> bool:
        return any(names_city(city, text) for text in [*texts, *old_texts]) or any(tools.same(city, c) for c in old_cities)

    note = str(args.get("message" if step == BOOK else "project_note") or "").strip()
    if step == BOOK:
        if note and not (_only_said(note, [*texts, *old_texts]) and all(said_city(city) for city in cities_in(note))):
            own = next((found[0] for text in reversed(texts) if (found := _parts_of_project(text, note))), "")
            args.pop("message")
            args |= {"message": own[:200]} if own else {}
        return args, []

    asks, account, agreed = [], _account_city(), _agreed(turns)
    city, answer = city_alone(" ".join(str(args.get("project_city") or "").split())), _answer(turns, "city")
    args["project_city"] = city
    if not city:   # Gemini left it out: what the person's record or answer gives
        now = cities_in(user_text)
        city = next(iter(old_cities), "") or (account if agreed else "") or (now.pop() if len(now) == 1 else "")
        args["project_city"] = city
    if not (city and (said_city(city) or (tools.same(city, account) and agreed)
                      or (answer and _other_words(answer) and not tools.same(city, account)))):
        asks.append("city")

    note = _project(note, turns, old_texts)
    if not note:
        asks.append("kind")
    for other in cities_in(note):   # the request has its own field for the city
        if not (tools.same(other, city) or said_city(other)):
            note = _without_city(note, other)
    args["project_note"] = note[:200]
    return args, asks


# Gemini asks for the city or the kind of the project in its own words.
ASKS_FACT_RE = re.compile(
    r"\b(?:which|what)\s+(?:city|town)\b|\bcity\b[^.!?\n]*\?|\bname\s+of\s+(?:the|your)\s+city\b|\bkis\s+(?:shehar|sheher|shehr|city)\b"
    r"|\b(?:shehar|sheher|shehr|city)\s+ka\s+naam\b|\b(?:what|which)\s+(?:kind|type|sort)\s+of\s+(?:project|building|work)\b"
    r"|\bkis\s+(?:qisam|kism|type)\s+k[aie]\b|\bkya\s+noiyat\b|کس\s+شہر|شہر\s+کا\s+نام|کس\s+(?:قسم|نوعیت)\s+ک", re.IGNORECASE)


def asked_in_words(reply: str, user_text: str, earlier: list) -> list[str]:
    """
    What the code must ask itself, because Gemini asked for it in its own words and did not try the hire request (live check of 26
    December 2026, in Roman Urdu and Urdu). Only the code's question offers the city of the account, and only after it a plain yes
    means that city. [] when the reply asks for something else, the person does not ask to hire, asks something too (the answer to
    it must not be lost), no architect is named, or hiring is not open.
    """
    asked_too = bool(re.search(r"[?؟]", user_text)) or new_request.is_question(user_text)
    if asked_too or not ASKS_FACT_RE.search(reply) or "hire" not in new_request._kinds(user_text):
        return []
    mine = meeting_held._accepted()
    named = meeting_held._named(user_text, mine) or meeting_held._named(reply, mine)
    names = {c["architect"] for c in mine if c["architect"].lower() in named}
    open_now = [name for name in names if mcp_link.check_step(HIRE, filled({"architect": name})).get("ok")]
    return check(HIRE, {"architect": open_now[0]}, user_text, earlier)[1] if len(open_now) == 1 else []


def only_missing(problem: str) -> bool:
    """The schema check only misses the city or the note, which the code asks for itself."""
    return bool(re.search(r"needs the input '(?:project_city|project_note)', and it is missing", problem or ""))


def filled(args: dict) -> dict:
    """The inputs with something in place of what must be asked, so that the hiring rule can be checked first."""
    return dict(args, project_city=tools.clean_project_city(args.get("project_city"))[0] or "Lahore",
                project_note=args.get("project_note") or "project")


def is_answer(earlier: list, user_text: str) -> bool:
    """The message answers the code's question, so Gemini must now prepare the request (its one call is forced)."""
    before = _turns(earlier, user_text)[-1][0]
    if not (_asked(before, "city") or _asked(before, "kind")) or new_request.is_question(user_text):
        return False
    words = set(_words(user_text))
    if new_request._kinds(user_text) - {"hire"} or words & STOP or len(user_text.split()) > 15:
        return False
    named = bool(cities_in(user_text) or kinds_in(user_text, True))
    return named or _plain_yes(user_text) or bool(_other_words(user_text) and not words & (NOT | YES) and len(words) < 7)
