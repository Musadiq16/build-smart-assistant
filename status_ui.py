# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
The card about the status of a project (30 December 2026, project_status.py): a ring with the steps that are done, the project's health in
words, whose turn it is with the button for it, then every step with what it says in the records. It stands in two places, and both say the
same because both come from the same records:

    draw(...)   under the answer to "What is the status of my project?" in the chat
    page(...)   on the page Status above the chat, for everybody who has sent a first request (begun). No question, no Gemini; it looks
                for news by itself

This file only draws. The health has its colour, its own sign and its word, so nobody has to know the colours. The texts come from
project_status.card and are escaped here (names, titles and reasons were typed by somebody). The card keeps the moment of its answer ("As of ...").
Its button stands only under the newest answer, and it leads to the same places as "Your next step" on the start page.
"""
import html

import streamlit as st

import accounts
import agent
import markup
import new_time_ui
import project_status
import start_cards
import tools
import updates_ui

TITLE = ("Your project's status", "Aap ke project ka status", "آپ کے پروجیکٹ کا اسٹیٹس")
HINT = ("You can also ask in the chat, for example: {ask}", "Aap chat mein bhi pooch sakte hain, jaise: {ask}", "آپ چیٹ میں بھی پوچھ سکتے ہیں، جیسے: {ask}")
FIRST_STEPS = ("consultations.csv", "hire_requests.csv", "projects.csv")
HIRE = {"english": "I want to hire {name}.", "roman_urdu": "Mujhe {name} ko hire karna hai.", "urdu_script": "مجھے {name} کو ہائر کرنا ہے۔"}


def _sign(path: str) -> str:
    """A small white sign as a mask, so that it takes the colour of its place. Fixed drawings of our own, no file and no other website."""
    return f"url(\"data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%23000' stroke-width='3.2' stroke-linecap='round' stroke-linejoin='round'%3E{path}%3C/svg%3E\")"


CHECK, CLOCK, CROSS, FLAG, DOTS = (_sign(path) for path in (
    "%3Cpath d='M5 12.5l4.6 4.6L19 7.4'/%3E", "%3Ccircle cx='12' cy='12' r='9'/%3E%3Cpath d='M12 7v5.4l3.6 2.2'/%3E", "%3Cpath d='M6.5 6.5l11 11M17.5 6.5l-11 11'/%3E",
    "%3Cpath d='M6 21V4h11.5l-2.4 4 2.4 4H6'/%3E", "%3Cpath d='M6 12h.01M12 12h.01M18 12h.01'/%3E"))
# Each health: its strong colour, the back of its label, the ink on it (all at least 4.5 to 1) and its sign
LOOKS = {"on_track": ("#1E9E4A", "#E6F5EB", "#14622F", CHECK), "late": ("#E08600", "#FFF0DB", "#8A4B00", CLOCK), "stopped": ("#C5392F", "#FCEBE9", "#8C1D18", CROSS),
         "complete": ("#1A73E8", "#E3EDFD", "#1459B8", FLAG), "not_started": ("#8793A8", "#ECEFF5", "#3E485B", DOTS)}

STYLE = """<style>
[class*="st-key-status_card"] { padding: 1.25rem 1.375rem 0.25rem; }
[class*="st-key-status_card_rtl"], [class*="st-key-status_card_rtl"] [class*="st-key-status_turn"] { direction: rtl; }
.bs-st { --c: #1E9E4A; --back: #E6F5EB; --ink: #14622F; --rest: #DCE3EE; color: #1B2333; line-height: 1.45; }
HEALTH
.bs-st p, .bs-st ol { margin: 0; padding: 0; }
.bs-st[dir="rtl"] :is(p, li, b, span, small) { direction: rtl; unicode-bidi: isolate; text-align: right; } .bs-st[dir="rtl"] .bs-st-ring > b, .bs-st[dir="rtl"] .bs-st-ring > b > span { direction: ltr; text-align: center; }
.bs-st-top { display: flex; align-items: center; gap: 1.125rem; }
.bs-st-ring { position: relative; flex: none; width: 92px; height: 92px; display: grid; place-items: center; }
.bs-st-ring > i { position: absolute; inset: 0; border-radius: 50%; background: conic-gradient(from 3deg, var(--s1) 0 66deg, transparent 0 72deg, var(--s2) 0 138deg, transparent 0 144deg, var(--s3) 0 210deg, transparent 0 216deg, var(--s4) 0 282deg, transparent 0 288deg, var(--s5) 0 354deg, transparent 0);
  -webkit-mask: radial-gradient(farthest-side, transparent calc(100% - 12px), #000 calc(100% - 11px)); mask: radial-gradient(farthest-side, transparent calc(100% - 12px), #000 calc(100% - 11px)); }
.bs-st-ring > i { --s1: var(--rest); --s2: var(--rest); --s3: var(--rest); --s4: var(--rest); --s5: var(--rest); }
.bs-st-ring:is(.d1, .d2, .d3, .d4, .d5) > i { --s1: var(--c); } .bs-st-ring:is(.d2, .d3, .d4, .d5) > i { --s2: var(--c); } .bs-st-ring:is(.d3, .d4, .d5) > i { --s3: var(--c); }
.bs-st-ring:is(.d4, .d5) > i { --s4: var(--c); } .bs-st-ring.d5 > i { --s5: var(--c); }
.bs-st-ring > b { position: relative; font-size: 1.75rem; font-weight: 700; line-height: 1; direction: ltr; unicode-bidi: isolate; }
.bs-st-ring > b > span { font-size: 1.0625rem; font-weight: 600; color: #4A5468; }
.bs-st-head { min-width: 0; }
.bs-st-title { font-size: 1.25rem; font-weight: 700; line-height: 1.3; }
.bs-st-who { color: #4A5468; font-size: 0.9375rem; }
.bs-st-health { display: flex; flex-wrap: wrap; align-items: center; gap: 0.25rem 0.625rem; padding-top: 0.5rem !important; font-size: 0.9375rem; color: #3E485B; }
.bs-st-pill { display: inline-flex; align-items: center; gap: 0.4375rem; border-radius: 999px; padding: 0.1875rem 0.75rem 0.1875rem 0.25rem; background: var(--back); color: var(--ink); font-weight: 700; }
[dir="rtl"] .bs-st-pill { padding: 0.1875rem 0.25rem 0.1875rem 0.75rem; }
.bs-st-pill::before { content: ""; width: 1.375rem; height: 1.375rem; border-radius: 50%; background: linear-gradient(#FFF, #FFF) center / 0 0 no-repeat, var(--c); }
.bs-st-pill { position: relative; }
.bs-st-pill::after { content: ""; position: absolute; inset-inline-start: 0.25rem; width: 1.375rem; height: 1.375rem; background: #FFFFFF; -webkit-mask: var(--sign) center / 0.875rem no-repeat; mask: var(--sign) center / 0.875rem no-repeat; }
.bs-st-why { padding-top: 0.375rem !important; font-size: 0.9375rem; color: var(--ink); }
/* whose turn it is: orange when it waits for the person, as everywhere in the app */
[class*="st-key-status_turn"] { border-radius: 14px; border: 1px solid #F6C48D; background: #FFF3E3; padding: 0.875rem 1rem; }
[class*="st-key-status_turn"] > :first-child { flex: 1 1 16rem; min-width: 0; }
.bs-st-box { border-radius: 14px; border: 1px solid #E1E7F0; background: #F6F8FC; padding: 0.875rem 1rem; }
.bs-st-box.next { border-color: #BBD4FA; background: #E9F1FE; }
.bs-st-of { font-size: 0.875rem; font-weight: 700; color: #4A5468; }
.bs-st-you .bs-st-of { color: #8A4B00; } .bs-st-box.next .bs-st-of { color: #1459B8; }
.bs-st-said { font-size: 1rem; }
.bs-st-said + .bs-st-said { padding-top: 0.5rem !important; }
.bs-st-said > small { display: block; font-size: 0.875rem; color: #4A5468; } .bs-st-you .bs-st-said > small { color: #6B4A1C; } .bs-st-said > small.late { color: #8A4B00; font-weight: 600; }
/* the steps, one under the other, joined by a line */
.bs-st-steps.bs-st-steps { list-style: none; margin: 0.125rem 0 0; }
.bs-st-steps > li { position: relative; margin: 0; padding: 0 0 0.875rem; padding-inline-start: 2.25rem; display: grid; grid-template-columns: 9rem 1fr; gap: 0 0.875rem; font-size: 0.9375rem; }
.bs-st-steps > li:last-child { padding-bottom: 0; }
.bs-st-steps > li::before { content: ""; position: absolute; inset-inline-start: 0; top: 0; width: 1.4375rem; height: 1.4375rem; border-radius: 50%; background: #FFFFFF; box-shadow: inset 0 0 0 2px #C3CDDF; z-index: 1; }
.bs-st-steps > li:not(:last-child)::after { content: ""; position: absolute; inset-inline-start: calc(0.71875rem - 1px); top: 1.4375rem; bottom: 0; width: 2px; background: #DCE3EE; }
.bs-st-steps > li.done:not(:last-child)::after { background: #A9DBBB; }
.bs-st-steps > li.done::before { background: #1E9E4A; box-shadow: none; }
.bs-st-steps > li.now::before { background: radial-gradient(#1A73E8 0 0.3125rem, #FFFFFF 0.375rem); box-shadow: inset 0 0 0 2px #1A73E8; }
.bs-st-steps > li.stopped::before { background: #C5392F; box-shadow: none; }
.bs-st-steps > li > i { position: absolute; inset-inline-start: 0; top: 0; width: 1.4375rem; height: 1.4375rem; background: #FFFFFF; z-index: 2; }
.bs-st-steps > li.done > i { -webkit-mask: CHECK center / 0.875rem no-repeat; mask: CHECK center / 0.875rem no-repeat; }
.bs-st-steps > li.stopped > i { -webkit-mask: CROSS center / 0.8125rem no-repeat; mask: CROSS center / 0.8125rem no-repeat; }
.bs-st-steps > li:is(.now, .later) > i { display: none; }
.bs-st-steps b { font-weight: 600; } .bs-st-steps span { color: #3E485B; }
.bs-st-steps .now b { color: #1459B8; } .bs-st-steps .stopped :is(b, span) { color: #8C1D18; } .bs-st-steps .later :is(b, span) { color: #5B6679; font-weight: 400; }
/* the drawings and the work on the site: each with its own bar, side by side */
.bs-st-bars { border-top: 1px solid #E6EBF3; padding-top: 1rem; margin-top: 1.125rem; display: grid; grid-template-columns: repeat(auto-fit, minmax(15rem, 1fr)); gap: 1rem 1.75rem; font-size: 0.9375rem; }
.bs-st-bars > div { display: grid; grid-template-columns: 1fr auto; gap: 0.4375rem 0.75rem; align-content: start; align-items: baseline; }
.bs-st-bars b { font-weight: 600; } .bs-st-bars strong { font-size: 1rem; font-weight: 700; } .bs-st-bars strong.big { direction: ltr; }
.bs-st-bar { grid-column: 1 / -1; height: 10px; border-radius: 5px; background: #DCE3EE; overflow: hidden; display: block; }
.bs-st-bar > i { display: block; height: 100%; min-width: 6px; border-radius: 5px; background: #1A73E8; }
.bs-st-parts { grid-column: 1 / -1; display: flex; gap: 4px; }
.bs-st-parts > i { flex: 1; height: 10px; border-radius: 5px; background: #DCE3EE; } .bs-st-parts > i.done { background: #1E9E4A; } .bs-st-parts > i.open { background: #1A73E8; }
.bs-st-bars span.from { grid-column: 1 / -1; color: #4A5468; font-size: 0.875rem; }
.bs-st-also { border-top: 1px solid #E6EBF3; padding-top: 1rem; margin-top: 1.125rem; font-size: 0.9375rem; }
.bs-st-also li { list-style: none; margin: 0.5rem 0 0; display: flex; flex-wrap: wrap; gap: 0.25rem 0.625rem; align-items: center; }
.bs-st-also ul { margin: 0; padding: 0; }
.bs-st-also .bs-st-line { flex: 1 1 100%; color: #3E485B; }
p.bs-st-asof.bs-st-asof { color: #4A5468; font-size: 0.875rem; margin-top: 1rem; } p.bs-st-asof[dir="rtl"] { direction: rtl; unicode-bidi: isolate; text-align: right; }
@media (max-width: 640px) {
  [class*="st-key-status_card"] { padding: 1.125rem 1rem 1rem; }
  .bs-st-top { gap: 0.875rem; align-items: flex-start; }
  .bs-st-ring { width: 78px; height: 78px; }
  .bs-st-ring > b { font-size: 1.5rem; }
  .bs-st-title { font-size: 1.125rem; }
  .bs-st-steps > li { grid-template-columns: 1fr; }
}
</style>""".replace("HEALTH", "\n".join(f".bs-st .{name}, .bs-st.{name} {{ --c: {strong}; --back: {back}; --ink: {ink}; --sign: {sign}; }}" for name, (strong, back, ink, sign) in LOOKS.items())
                    ).replace("CHECK", CHECK).replace("CROSS", CROSS)


def _html(made: dict, rtl: bool):
    """The three parts of the card that hold no button, as our own fixed HTML with every text escaped."""
    say = (lambda text: html.escape(markup.isolate_english(str(text)))) if rtl else (lambda text: html.escape(str(text)))   # noqa: E731
    way, health = 'dir="rtl"' if rtl else 'dir="ltr"', made["health"]
    said = lambda turns: "".join(f'<p class="bs-st-said">{say(turn["text"])}' + (f'<small{" class=late" if turn["late"] else ""}>{say(turn["since"])}</small>' if turn["since"] else "") + "</p>" for turn in turns)   # noqa: E731
    pill = lambda name, word: f'<span class="{name} bs-st-pill">{say(word)}</span>'   # noqa: E731
    top = (f'<div class="bs-st {health}" {way}><div class="bs-st-top"><div class="bs-st-ring d{made["done"]}" aria-hidden="true"><i></i><b>{made["done"]}<span>/{made["of"]}</span></b></div>'
           f'<div class="bs-st-head"><p class="bs-st-title">{say(made["title"])}</p>' + (f'<p class="bs-st-who">{say(made["architect"])}</p>' if made.get("architect") else "")
           + f'<p class="bs-st-health">{pill(health, made["health_word"])}<span>{say(made["steps"])}</span></p>' + (f'<p class="bs-st-why">{say(made["reason"])}</p>' if made["reason"] else "") + "</div></div></div>")
    you = f'<div class="bs-st bs-st-you" {way}><p class="bs-st-of">{say(made["yours_title"])}</p>{said(made["yours"])}</div>' if made["yours"] else ""
    boxes = "".join(f'<div class="bs-st" {way}><div class="bs-st-box{more}"><p class="bs-st-of">{say(title)}</p>{said(texts)}</div></div>' for title, texts, more in (
        (made["theirs_title"], made["theirs"], ""), (made["next_title"], made["next"], " next")) if texts)
    steps = "".join(f'<li class="{row["state"]}"><i></i><b>{say(row["title"])}</b><span>{"<br>".join(say(part) for part in row["line"].split(chr(10)))}</span></li>' for row in made["rows"])
    rest = f'<div class="bs-st" {way}><ol class="bs-st-steps">{steps}</ol></div>'
    bars, drawn, site = "", made["drawings"], made["site"]
    if drawn:
        parts = "".join(f'<i class="{"done" if stage <= drawn["done"] else "open" if stage == drawn["open"] else "later"}"></i>' for stage in range(1, drawn["of"] + 1))
        bars += (f'<div><b>{say(made["drawings_title"])}</b><strong>{say(drawn["count"])}</strong><span class="bs-st-parts" aria-hidden="true">{parts}</span><span class="from">{say(drawn["line"])}</span></div>')
    if site:
        bars += (f'<div><b>{say(made["site_title"])}</b><strong class="big">{site["percent"]}%</strong><span class="bs-st-bar" aria-hidden="true"><i style="width:{site["percent"]}%"></i></span>'
                 f'<span class="from">{say(site["line"])}</span></div>')
    rest += f'<div class="bs-st bs-st-bars" {way}>{bars}</div>' if bars else ""
    if made["also"]:
        rest += (f'<div class="bs-st bs-st-also" {way}><p class="bs-st-of">{say(made["also_title"])}</p><ul>' + "".join(
            f'<li><b>{say(other["title"])}</b>{pill(other["health"], other["health_word"])}<span class="bs-st-line">{say(other["line"])}</span></li>' for other in made["also"]) + "</ul></div>")
    if made["as_of"]:
        rest += f'<p class="bs-st bs-st-asof" {way}>{say(made["as_of"])}</p>'
    return top, you, boxes, rest


def begun(me) -> bool:
    """This person has sent a first request, so there is a status to show. To look at architects and their work is no step yet."""
    try:
        return any(tools.rows_of(name, me) for name in FIRST_STEPS)
    except (OSError, KeyError, ValueError):
        return False


def card(key: str, made: dict, me, language: str, send, open_it, button: bool = True, busy: bool = False) -> None:
    """One card. button: with the button for what waits for the person. send(text): the question of the button goes into the chat as the person's
    own message. open_it(notification_id): what Open on an update does. busy: an answer is being written, and a press now would cut it off."""
    rtl = language == "urdu_script"
    top, you, boxes, rest = _html(made, rtl)
    with st.container(border=True, key=f"status_card_{'rtl_' if rtl else ''}{key}", gap="small"):
        st.html(top)
        if you:
            with st.container(horizontal=True, vertical_alignment="center", gap="small", key=f"status_turn{'_rtl' if rtl else ''}{key}"):
                st.html(you)
                what = made["button"] if button else None
                if what and st.button(LABELS[what["kind"]][project_status._n(language)], type="primary", key=f"status_go{key}", disabled=busy):
                    go(what, me, language, send, open_it)
        if boxes:
            st.html(boxes)
        st.html(rest)


def draw(number: int, messages: list, me, language: str, send, open_it, busy: bool = False) -> None:
    """The card of this answer in the chat, when it is one about the status. Its button only under the newest answer."""
    result = project_status.shown(messages[number].get("events"))
    made = project_status.card(result, language) if result else None
    if made:
        card(str(number), made, me, language, send, open_it, button=number + 1 == len(messages), busy=busy)


@st.fragment(run_every=updates_ui.POLL_SECONDS)
def page(me, language: str, send, open_it) -> None:
    """The page Status: the same sentence and the same card as in the chat, always as the records are now."""
    if not updates_ui.live(me):
        return
    n, rtl = project_status._n(language), language == "urdu_script"
    say = (lambda text: markup.isolate_english(markup.screen_text(text))) if rtl else markup.screen_text
    with accounts.acting(me):
        result = project_status.show()
    with st.container(key="bidi_status_page"):
        st.title(say(TITLE[n]))
        st.markdown(say(project_status.line({"name": project_status.READ, "result": result}, language)))
        made = project_status.card(result, language)
        if made:
            card("page", made, me, language, send, open_it)
        new_time_ui.on_status(me, language)   # 31 December 2026: "Change the time" of the next meeting or visit
        st.caption(say(HINT[n].format(ask=agent.SEE_STATUS[language])))


LABELS = {**start_cards.BUTTONS, "find": ("Find an architect", "Architect dhoondein", "آرکیٹیکٹ تلاش کریں"), "hire": ("Hire", "Hire karein", "ہائر کریں")}


def go(button: dict, me, language: str, send, open_it) -> None:
    """What the card's button does. A record that is not there any more leads to the question in words, and the agent says how it is now."""
    if button["kind"] == "find":
        send(agent.START_IN.get(language, agent.START_REQUESTS)["Find an architect"])
    elif button["kind"] == "hire":
        send(HIRE[language].format(name=button["architect"]))
    else:
        found = next((one for one in start_cards._waits(me, language) if one["kind"] == button["kind"] and one["id"] == button["id"]), None)
        if found:
            start_cards.go(found, me, language, send, open_it)
        send({"report": agent.SEE_REPORT, "agreement": agent.SEE_AGREEMENT}.get(button["kind"], agent.SEE_STATUS)[language])
