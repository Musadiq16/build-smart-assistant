# How the screens look, and why

Read this before you change anything on a screen. The colours and fonts come from the Build Smart design. The values are in
`.streamlit/config.toml`; what Streamlit cannot set there is one `STYLE` text in the file that draws the part, and for all cards together in
`card_look.py`. All these texts go to the page in one place (`app.py`, after the login), and none of them ever holds a word that a person typed.
They only use the keys of our own containers and Streamlit's test ids. Nothing of Streamlit is hidden.

## Colours, each with one meaning

| Colour | Where | What it says |
|---|---|---|
| Blue `#1A73E8` | the main button, links, the current step, the chosen tab | this is the next thing to do |
| Dark blue `#1459B8` | words that can be pressed, on white | opens or asks for something |
| Page `#F3F5F9`; cards white, line `#E1E7F0`, a soft shadow | the chat, the login pages, the architect's page | a card is one thing with its own buttons |
| Orange `#FFF3E3`, line `#F6C48D` | "Your next step", on the start page and in a running chat | this waits for you |
| Light blue `#E9F1FE`, line `#BBD4FA`; `#E3EDFD` | "Your next step" when nothing waits for you; your own message | where things stand |
| Green `#16A34A`; `#F1FAF4`, line `#B7DFC3` | a tick; the card after a yes, and every message that something was saved | this is done and saved. Never: this is good or recommended |
| Orange `#B45309` | the lock in "What I did" | a rule stopped this step |
| Red `#D93025` | the number at Drawings, an error | not opened yet, or something went wrong |
| Text `#242424`; on cards `#1B2333` and `#4A5468`; lines `#D5DAE3` | everywhere | |
| Edge of a field `#858D9B` | every box to write or choose in | here you can fill something in (3.3 to 1 on white) |
| Admin panel: page `#F5F6FA`, columns `#1A73E8`, `#E8710A`, `#7B4FE0` | `admin_dashboard.py` | consultations, hire requests, site visits; always with a legend |

Text has a contrast of at least 4.5 to 1 on its ground, icons at least 3 to 1. A colour never says something alone: an icon or a word stands with it.

## Type

Noto Sans, and Noto Naskh Arabic for Urdu, both from `static/`, so no other website is asked. 16 px for text, 15 px on buttons of cards, 14 px for small text, nothing smaller.
A date or a time is never cut at the end of a line (`friendly_time.whole`). Naskh letters are drawn much smaller than Latin ones, so the Urdu font grows
by 18% in itself (`size-adjust`): both languages look alike in one line, and no size had to be changed.

## The parts

| Part | File | Use it for |
|---|---|---|
| Yes card | `cards.decision_card` | everything that is saved or deleted after a question |
| Card with the green tick | `cards.done_card` | what a yes saved: the same rows as on the card that asked |
| Start page | `start_cards.py` | what comes next for this person, five cards, three architects |
| Look of all cards | `card_look.py` | the page, the cards, their buttons and rows; one place, so all sides look alike |
| Architect cards | `architect_cards.py` | a list of architects in a reply; at most 8, all of them alike. Everybody who is free at one time: one button each |
| A file | `cards.file_row` | a PDF with Open and Download |
| Days and times | `time_picker.py` | a consultation without a day |
| Messages | `notices.py` | success, info, warning, error: one box and one icon for each |
| Steps | `live_steps.py`, `project_steps.py` | what the assistant does now; where the project stands |
| A PDF | `pdf_window.py` | looking at any file without a download |
| Steps of a visit | `cards.way` | four short lines with a word each: green is done, blue is now, gray is to come. The same for the architect and the admin |
| A site visit | `visit_report_ui.py` | its card after the approval, the report in three parts, the look at it before it is sent |
| Numbers and graphs | `admin_dashboard.py` | the admin's Overview |

## Rules

1. One blue button in each part of a screen. The other buttons are white.
2. A button says what it does: "Accept", "Send this date", not "OK". A button that only sends a sentence into the chat shows the sentence in its help.
3. A button in the chat saves nothing. It sends a sentence, and the Yes card comes before anything is saved. Typing always works too.
4. Build Smart does not rank architects: no stars, no "best", no colour for one of them. The order is the order of the reply.
5. What is used every day is in sight; what is used seldom is in the Account menu. Log out is always in sight, on all three sides.
6. An empty place says what will come there and what the person can do now.
7. Icons are Material Symbols (`:material/...:`). No emoji in a text. No icon on the name of a card, and no picture that only decorates.
8. Nothing moves by itself. A card rises 3 pixels under a mouse and a button goes down 1 pixel when it is pressed, so that both feel like something
   to press; on a phone nothing rises, and nothing moves for people who have switched movement off.
9. Fixed words of the homeowner's side come in English, Roman Urdu and Urdu. In Urdu the page reads from the right, and names, times and numbers
   in English keep their order (`markup.isolate_english`, `cards.in_order`).
10. No card inside a card. A form has its labels above its fields.
11. What a button did is said where the person looks: in its place in the chat, and on the architect's page on the card itself and as a short message.
    A card stays where it is after a press, so that no other button comes under the mouse.
12. No is asked once more, with room for a reason; yes is one press where the card shows everything that it saves. What goes to another person as a file
    is looked at first.
13. A form starts empty where a wrong value would cost somebody money. What is only likely may stand there, with a line that says where it comes from.
14. On a touch screen everything to press is at least 44 pixels high.
15. The Drawings pages keep their own white sheet and their quiet look. `card_look.py` leaves them alone.

## Before it is done

Look at it in a browser: 1920, 1366 and 390 pixels wide, in English and in Urdu, with a long name and with nothing to show. Then squint: the first
thing you still see must be the next thing to do. Then `uv run test_ui.py` and `uv run test_chat_cards.py`.
