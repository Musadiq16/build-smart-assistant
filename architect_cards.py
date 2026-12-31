# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
A list of architects as cards (29 December 2026, an idea the project owner liked in the first design talks). The agent writes a list of
names; the page draws each line of it as a card: the facts from the records and two buttons, Portfolio and Book. Only the page does this:
the saved reply, Slack and what Gemini remembers keep the list as it was written.

  split(text, events)        the words before the list, its architects and the words after it. None: the text is shown as it is
  draw(...)                  the cards, two beside each other (one on a phone), in the order of the reply
  split_free, draw_free      the same for "Who is free at 10 AM on 30 December?": a button for each of them that books this time

A button only sends a sentence, as if the person had written it, so every rule of the chat holds: nothing is booked by a card. The cards
look all the same, because Build Smart does not rank architects. Their look is in card_look.py too (white, no icons, big buttons).
"""
import html
import re

import streamlit as st

import cards
import friendly_time
import markup
import new_request   # it knows the names in Urdu letters too
import project_facts
import time_picker
import tools

MOST = 8   # so many cards at most
ITEM = re.compile(r"^(?:[-*•]|\d{1,2}[.)])\s+\S")
# "Rate: 400 PKR per sqft" on a line of its own under a name, not set in (live, 29 December 2026, in Urdu). A note or a question is none.
FACT = re.compile(r"(?!\W*(?:note|نوٹ)\b)(?:[^\s:?؟]+ ?){1,3}:[ \t]*[^\s?؟][^?؟]*$", re.IGNORECASE)
MOMENT = re.compile(r"\d{1,2}:\d{2}|\b\d{4}-\d{2}-\d{2}\b|\b\d{1,2}\s*(?:am|pm|baje|بجے)\b", re.IGNORECASE)   # a list of free times is no list of people
WORDS = {
    "english": {"portfolio": "Portfolio", "book": "Book", "years": "{n} years of experience", "year": "1 year of experience",
                "projects": "{n} projects in the portfolio", "project": "1 project in the portfolio", "rate": "{n} PKR per sq ft", "fee": "about {n} PKR for your plot", "your_plot": "Fee for your plot, about", "sized_plot": "Fee for your {n} sq ft plot, about",
                "marla": "Fee for your {m} marla plot ({n} sq ft), about", "kanal": "Fee for your {m} kanal plot ({n} sq ft), about",
                "short": "{n} projects", "short_one": "1 project",
                "book_at": "Book for {when}", "choose": "Choose an architect. I ask you once more before I send it.",
                "show": "Show me {name}'s portfolio", "ask": "I want to book a consultation with {name}"},
    "roman_urdu": {"portfolio": "Portfolio", "book": "Book karein", "years": "{n} saal ka tajurba", "year": "1 saal ka tajurba",
                   "projects": "portfolio mein {n} projects", "project": "portfolio mein 1 project", "rate": "{n} PKR per sq ft", "fee": "aap ke plot ke liye taqreeban {n} PKR", "your_plot": "Aap ke plot ki fee, taqreeban",
                   "sized_plot": "Aap ke {n} sq ft plot ki fee, taqreeban",
                   "marla": "Aap ke {m} marla plot ({n} sq ft) ki fee, taqreeban", "kanal": "Aap ke {m} kanal plot ({n} sq ft) ki fee, taqreeban", "short": "{n} projects", "short_one": "1 project",
                   "book_at": "{when} ke liye book karein", "choose": "Architect chunein. Bhejne se pehle main aap se ek dafa aur poochunga.",
                   "show": "{name} ka portfolio dikhayein", "ask": "Mujhe {name} ke sath consultation book karni hai"},
    "urdu_script": {"portfolio": "پورٹ فولیو", "book": "بک کریں", "years": "{n} سال کا تجربہ", "year": "1 سال کا تجربہ",
                    "projects": "پورٹ فولیو میں {n} پروجیکٹس", "project": "پورٹ فولیو میں 1 پروجیکٹ", "rate": "{n} PKR فی مربع فٹ", "fee": "آپ کے پلاٹ کے لیے تقریباً {n} PKR", "your_plot": "آپ کے پلاٹ کی فیس، تقریباً",
                    "sized_plot": "آپ کے {n} مربع فٹ پلاٹ کی فیس، تقریباً",
                    "marla": "آپ کے {m} مرلہ پلاٹ ({n} مربع فٹ) کی فیس، تقریباً", "kanal": "آپ کے {m} کنال پلاٹ ({n} مربع فٹ) کی فیس، تقریباً", "short": "{n} پروجیکٹس", "short_one": "1 پروجیکٹ",
                    "book_at": "{when} کے لیے بک کریں", "choose": "آرکیٹیکٹ چنیں۔ بھیجنے سے پہلے میں آپ سے ایک دفعہ اور پوچھوں گا۔",
                    "show": "{name} کا پورٹ فولیو دکھائیں", "ask": "مجھے {name} کے ساتھ مشاورت بک کرنی ہے"},
}
WORK_IN_URDU = {"Civic": "عوامی عمارات", "Commercial": "کمرشل", "Cultural": "ثقافتی", "Education": "تعلیمی", "Healthcare": "ہسپتال اور کلینک", "Heritage": "تاریخی عمارات",
                "Hospitality": "ہوٹل", "Interior": "انٹیریئر", "Landscape": "لینڈ اسکیپ", "Religious": "مذہبی عمارات", "Research": "تحقیق",
                "Residential": "رہائشی", "Urban planning": "شہری منصوبہ بندی"}
TITLE_IN_URDU = {"Architect": "آرکیٹیکٹ", "Graduate Architect": "گریجویٹ آرکیٹیکٹ", "Junior Architect": "جونیئر آرکیٹیکٹ", "Lead Architect": "لیڈ آرکیٹیکٹ",
                 "Principal Architect": "پرنسپل آرکیٹیکٹ", "Senior Architect": "سینئر آرکیٹیکٹ"}
STYLE = """<style>
.archcard-top { display: flex; justify-content: space-between; gap: 12px; }
.archcard-name { font-size: 1.125rem; font-weight: 700; line-height: 1.35; color: #1B2333; }
.archcard-facts { color: #3E485B; font-size: .875rem; line-height: 1.5; }
.archcard-rate { flex: none; text-align: end; color: #4A5468; font-size: .875rem; line-height: 1.35; }
.archcard-rate b { display: block; font-size: 1.25rem; line-height: 1.25; color: #1B2333; }
.archcard-fee { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 0 10px; margin: 12px 0 8px; padding: 10px 14px; border-radius: 10px;
  background: #EDF3FD; color: #3E485B; font-size: .875rem; }
.archcard-fee b { font-size: 1.1875rem; color: #1B2333; }
</style>"""


def _rows(events) -> dict:
    """The architects of the last search of this answer, by their names in small letters."""
    searches = [e for e in events or [] if e.get("name") == "find_architects_search"]
    found = searches[-1].get("result") or {} if searches else {}
    if not found.get("ok"):
        return {}
    args = searches[-1].get("args") or {}
    asked = {"asked_work": args.get("specialty") or "", "plot": args.get("plot_size_sqft") or ""}
    return {str(r["architect"]).lower(): {**r, **asked} for r in found.get("architects") or found.get("architects_in_other_cities") or []}


def split(text: str, events) -> tuple[str, list[dict], str] | None:
    """
    (words before, architects, words after). None for a list with a day or a time: then it says more than the cards do, and it stays as it
    is. So does a long list (MOST): a list of eleven names is read faster than eleven cards.
    """
    found = _cut(text, _rows(events))
    return found[:3] if found and len(found[1]) <= MOST and not MOMENT.search(found[3]) else None


def split_free(text: str, events) -> tuple | None:
    """
    The same for "Who is free at 10 AM on 30 December?": ((before, architects, after), (day, time)). Only when the look at the calendar
    was for everybody and found one time, which has not passed: then one press on a name is a complete request (29 December 2026: the
    answer was a list of eleven names, and the next step was to type one of them).
    """
    looks = [e for e in events or [] if e.get("name") == time_picker.FREE]
    slots = (looks[-1].get("result") or {}).get("free_slots") or [] if looks and not (looks[-1].get("args") or {}).get("architect") else []
    moments = {(slot["date"], slot["time"]) for slot in slots}
    if len(moments) != 1 or tools.is_past(*next(iter(moments))):
        return None
    free = {slot["architect"].lower() for slot in slots}
    found = _cut(text, {r["architect"].lower(): r for r in tools.read_rows("architects.csv") if r["architect"].lower() in free})
    return (found[:3], next(iter(moments))) if found else None


def _cut(text: str, rows: dict) -> tuple[str, list[dict], str, str] | None:
    """(before, the rows of the list, after, the list as it was written). None unless one run of list lines names one architect of rows on
    each line: a line that names nobody or two people, or the same person twice, is another kind of list."""
    if not rows:
        return None
    lines, first, last, chosen = str(text or "").split("\n"), None, None, []
    for number, line in enumerate(lines):
        if ITEM.match(line):
            names = new_request.architects_in(line) & set(rows)
            if len(names) != 1:
                if first is None:
                    continue   # another list before it
                return None
            first = number if first is None else first
            last = number
            chosen.append(names.pop())
        elif first is not None and line.strip():
            if not line.startswith((" ", "\t")) and not (number == last + 1 and FACT.match(line)):
                break   # the words after the list
            last = number   # a line of its own under an architect
    if not chosen or len(set(chosen)) != len(chosen):
        return None
    if any(ITEM.match(line) and new_request.architects_in(line) & set(rows) for line in lines[last + 1:]):
        return None   # a second list of the same people
    return "\n".join(lines[:first]).rstrip(), [rows[name] for name in chosen], "\n".join(lines[last + 1:]).strip(), "\n".join(lines[first:last + 1])


def number(value) -> str:
    try:
        return f"{float(value):,.0f}"
    except (TypeError, ValueError):
        return ""


def fee_words(plot, language: str) -> str:
    """'Fee for your 10 marla plot (2,722 sq ft), about'. The search knows the size in square feet only. When that is a whole number of marla
    (272.25 sq ft) or kanal (20 marla), the person said it so, and most people think in it."""
    words, size = WORDS[language], number(plot)
    if not size:
        return words["your_plot"]
    whole = round(float(plot) / 272.25)
    if not 1 <= whole <= 200 or abs(float(plot) - whole * 272.25) > 1:
        text = words["sized_plot"].format(n=size)
    else:
        text = words["kanal" if whole % 20 == 0 else "marla"].format(m=whole // 20 if whole % 20 == 0 else whole, n=size)
    return text.replace(f"{size} sq ft", f"{size}\u00a0sq\u00a0ft")   # never cut in the middle at the end of a line


def parts(row: dict, language: str) -> dict:
    """The facts of one architect in words: title, work and city, the experience and the projects if the portfolio states them, the rate, the
    estimate for the plot. What is not known is empty."""
    words, years, projects = WORDS[language], str(row.get("years_experience") or ""), number(row.get("portfolio_projects"))
    rate, fee = number(row.get("rate_pkr_per_sqft")), number(row.get("design_fee_estimate_pkr"))
    title, work, city = (str(row.get(key) or "") for key in ("title", "main_work", "city"))
    # the kind of work that was asked for, when the main one is another: for a house a card said only "Healthcare" (online, 29 December 2026)
    also = next((kind for kind in row.get("work_types") or [] if kind.lower() == str(row.get("asked_work") or "").lower() != work.lower()), "")
    if language == "urdu_script":
        title, work, also, city = TITLE_IN_URDU.get(title, title), WORK_IN_URDU.get(work, work), WORK_IN_URDU.get(also, also), project_facts.CITY_IN_URDU.get(city, city)
    work = ("، " if language == "urdu_script" else ", ").join(part for part in (work, also) if part)
    return {"title": title, "work": work, "city": city, "rate_number": rate, "fee_number": fee,
            "short": "" if projects in ("", "0") else words["short_one"] if projects == "1" else words["short"].format(n=projects),
            "years": words["year"] if years == "1" else words["years"].format(n=years) if re.fullmatch(r"\d+\+?", years) else "",
            "projects": "" if projects in ("", "0") else words["project"] if projects == "1" else words["projects"].format(n=projects),
            "rate": words["rate"].format(n=rate) if rate else "", "fee": words["fee"].format(n=fee) if fee else ""}


def facts(row: dict, language: str) -> list[str]:
    """The same facts as lines, one under the other."""
    p = parts(row, language)
    return [line for line in (p["title"], " · ".join(part for part in (p["work"], p["city"]) if part), p["years"], p["projects"], p["rate"], p["fee"]) if line]


def card_html(row: dict, language: str) -> str:
    """One card without its buttons: who it is, the rate on the other side, the estimate for this plot, what the portfolio states."""
    p, words, urdu, say = parts(row, language), WORDS[language], language == "urdu_script", html.escape
    comma = "، " if urdu else ", "
    lines = "".join(f'<div class="archcard-facts">{say(line)}</div>' for line in (comma.join(part for part in (p["title"], p["city"]) if part), p["work"]) if line)
    rate = f'<div class="archcard-rate"><b>{say(p["rate_number"])}</b>{say(words["rate"].format(n="").strip())}</div>' if p["rate"] else ""
    fee = f'<div class="archcard-fee"><span>{say(fee_words(row.get("plot"), language))}</span><b><bdi>{say(p["fee_number"])} PKR</bdi></b></div>' if p["fee"] else ""
    stated = comma.join(part for part in (p["short"], p["years"]) if part)
    return (f'<div class="archcard"{' dir="rtl"' if urdu else ""}><div class="archcard-top"><div><div class="archcard-name"><bdi>{say(str(row["architect"]))}</bdi></div>{lines}</div>{rate}</div>'
            f'{fee}{f"""<div class="archcard-facts">{say(stated)}</div>""" if stated else ""}</div>')


def person_label(row: dict, language: str, action: str = "") -> str:
    """The words of a button that stands for one architect: the name, the city, and the rate on the other side (card_look.py puts them there).
    action: what a press does ("Book"). It stands beside the name, and the rate beside the city."""
    urdu, words, rate = language == "urdu_script", WORDS[language], number(row["rate_pkr_per_sqft"])
    city = project_facts.CITY_IN_URDU.get(row["city"], row["city"]) if urdu else row["city"]
    amount, each = f"{rate} PKR", words["rate"].partition("PKR")[2].strip()   # "600 PKR", and "per sq ft" under it
    if action:
        whole = f"{amount} {each}"
        return (f"**{markup.screen_text(row['architect'])}** :gray[{markup.screen_text(city)}] :small[{action}]"
                + (f" :small[{markup.isolate_english(whole) if urdu else whole}]" if rate else ""))
    return (f"**{markup.screen_text(row['architect'])}** :gray[{markup.screen_text(city)}]"
            + (f" :small[{markup.LRI + amount + markup.PDI if urdu else amount}] :small[{each}]" if rate else ""))


def draw_free(place_of_message: int, people: list[dict], day: str, clock: str, language: str, send, busy: bool = False) -> None:
    """Who is free at one time: a press on a name sends the request for this architect, day and time, so the Yes card comes next."""
    words, rtl = WORDS[language], language == "urdu_script"
    when = friendly_time.appointment(day, clock, language)
    with st.container(border=True, gap="small", key=f"freecard_{'rtl_' if rtl else ''}{place_of_message}"):
        st.markdown(f"##### {words['book_at'].format(when=cards.in_order(when) if rtl else when)}")
        st.caption(words["choose"])
        with st.container(key=f"freepeople_{place_of_message}"):
            for place, row in enumerate(people):
                text = time_picker.sentence(row["architect"], day, clock, language)
                if st.button(person_label(row, language, words["book"]), key=f"arch_free_{place_of_message}_{place}", width="stretch", disabled=busy, help=text):
                    send(text)


def draw(place_of_message: int, people: list[dict], language: str, send, busy: bool = False) -> None:
    """send(text): the sentence of a button goes into the chat as the person's own message."""
    words = WORDS[language]
    for start in range(0, len(people), 2):
        for column, (place, row) in zip(st.columns(2), list(enumerate(people))[start:start + 2]):
            with column.container(border=True, height="stretch", gap="small", vertical_alignment="distribute", key=f"archcard_{place_of_message}_{place}"):
                st.html(card_html(row, language))
                with st.container(horizontal=True, gap="small", key=f"archbuttons_{place_of_message}_{place}"):
                    for kind, sentence, look in (("portfolio", "show", "secondary"), ("book", "ask", "primary")):
                        text = words[sentence].format(name=str(row["architect"]))   # as on the start cards, the help says what the button sends
                        if st.button(words[kind], key=f"arch_{sentence}_{place_of_message}_{place}", type=look, width="stretch", disabled=busy, help=text):
                            send(text)
