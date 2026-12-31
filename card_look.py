# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
The look of the cards (29 December 2026). The project owner found the old ones pale and chose this one out of three designs: white cards on a
light gray page that rise a little under the mouse, big buttons that go down when they are pressed, dark words, and no icon and no picture on a
card. It has to be easy for everybody, from a pupil to a grandfather: every button is at least 44 pixels high.

Only looks. The words, the order and the actions are where they were. The cards are found by the keys of their containers, as Streamlit
recommends for styling, and nothing of Streamlit is hidden.

  STYLE   the cards of the chat, of the login pages and of the architect's page
  PAGE    the gray page behind the chat. The Drawings page keeps its white sheet
  LOGIN   the same gray page behind the three login pages, with their forms as cards
  WORK    the same for the architect's page, also there without its Drawings
"""
CARDS = ("start_card_", "archcard", "freecard_", "decision_card", "done_card", "fact_card", "pick_card", "pfcard_", "filecard_", "workcard_", "demo_box_", "bidi_new_updates_box", "status_card")
PEOPLE = ':is(.st-key-start_people, [class*="st-key-freepeople_"])'   # one button for each architect
ROWS = ':is([class*="st-key-start_rows_"], [class*="st-key-demo_rows_"])'   # buttons that are the last lines of a card
EVERY = ":is(" + ", ".join(f'[class*="st-key-{name}"]' for name in CARDS) + ")"
RISING = ':is([class*="st-key-start_card_"], [class*="st-key-archcard"])'

# Small gray words and the open tab: on the gray page they need to be a little darker than Streamlit's own to be easy to read (4.5 to 1)
SMALL = """:where(.stMain) [data-testid="stCaptionContainer"], [data-testid="stChatMessage"] [data-testid="stExpander"] summary { opacity: .72; }
[data-testid="stTab"][aria-selected="true"], [data-testid="stTab"][aria-selected="true"] p { color: #1459B8; }
"""
# what was saved looks the same everywhere: the green of the card after a yes
SAVED = """[data-testid="stAlertContainer"]:has([data-testid="stAlertContentSuccess"]) { background: #F1FAF4; border: 1px solid #B7DFC3; border-radius: 12px; }"""
# A field whose edge is hard to see is hard to find for older eyes and in the sun: 3.3 to 1 on white (WCAG 1.4.11 asks for 3 to 1)
FIELDS = """:is([data-testid="stTextInputRootElement"], [data-testid="stTextAreaRootElement"], [data-testid="stNumberInputContainer"], [data-testid="stDateInputField"],
  [data-testid="stSelectbox"] [role="group"], [data-testid="stFileUploaderDropzone"]):not(:focus-within):not([aria-invalid="true"]),
[data-testid="stRadioOption"]:not([data-selected]) > div > div:first-child, [data-testid="stCheckbox"] label:not([data-selected]) > div:first-of-type { border-color: #858D9B; }
"""
# On a phone or a tablet everything that can be pressed has room for a finger (44 pixels). A mouse is more exact
TOUCH = """@media (pointer: coarse) {
  [data-testid="stButtonGroup"] button[role="radio"], [data-testid="stBaseButton-secondary"], [data-testid="stBaseButton-primary"], [data-testid="stPopoverButton"] { min-height: 44px; }
  [data-testid="stChatMessage"] [data-testid="stBaseButton-secondary"] { min-width: 44px; }
  [data-testid="stRadioOption"] { min-height: 44px; align-items: center; }
  [class*="st-key-start_card_"] .stMarkdown p .stTooltipIcon { opacity: .75; }
  [class*="st-key-start_card_"] .stMarkdown p .stTooltipIcon svg { width: 1.375rem; height: 1.375rem; }
}
"""
# Naskh letters are drawn much smaller than Latin ones of the same size. So the Urdu font grows by a fifth, on the chat and the login pages
URDU = """@font-face { font-family: "Noto Naskh Arabic"; font-weight: 400; size-adjust: 118%; src: url("app/static/noto-naskh-arabic-arabic-400-normal.woff2") format("woff2"); }
@font-face { font-family: "Noto Naskh Arabic"; font-weight: 600; size-adjust: 118%; src: url("app/static/noto-naskh-arabic-arabic-600-normal.woff2") format("woff2"); }
"""
PAGE = """<style>
URDUFIELDSTOUCHSMALL[data-testid="stAppViewContainer"], [data-testid="stBottom"] > div { background: #F3F5F9; }
[data-testid="stChatInput"] > div { background: #FFFFFF; box-shadow: 0 10px 26px -14px rgba(22, 34, 66, .35); }
.st-key-home_page [role="radiogroup"] { background: #FFFFFF; border-radius: 8px; box-shadow: 0 6px 18px -8px rgba(22, 34, 66, .3); }
.st-key-new_chat button > div, .st-key-new_chat button > div > span { width: 100%; justify-content: flex-start; }
.st-key-my_chats summary { background: #FFFFFF; }
[data-testid="stChatMessage"]:has([aria-label="Chat message from user"]) { background: #E3EDFD; }
[class*="st-key-sources_"] details { background: #FFFFFF; border-color: #E1E7F0; border-radius: 12px; }
SAVED
@media (max-width: 767px) {
  [data-testid="stHeader"] { background: #F3F5F9; }   /* only there Streamlit gives it a colour */
  [data-testid="stChatMessage"]:has([aria-label="Chat message from assistant"]) { padding-inline: 0; }   /* more room for the cards */
  [data-testid="stMain"] [data-testid="stHeading"] h1 { font-size: 1.7rem; }   /* the name of the app in one line */
}
</style>""".replace("URDU", URDU).replace("FIELDS", FIELDS).replace("TOUCH", TOUCH).replace("SMALL", SMALL).replace("SAVED", SAVED)

LOGIN = """<style>
URDUFIELDSTOUCHSMALL[data-testid="stAppViewContainer"] { background: #F3F5F9; }
[data-testid="stForm"] { background: #FFFFFF; border-color: #E1E7F0; border-radius: 16px; padding: 1.25rem; box-shadow: 0 1px 2px rgba(22, 34, 66, .05), 0 12px 24px -16px rgba(22, 34, 66, .28); }
[data-testid="stForm"] button[data-testid="stBaseButton-primaryFormSubmit"] { min-height: 44px; border-radius: 10px; }
[data-testid="stButtonGroup"] [role="radiogroup"] { background: #FFFFFF; border-radius: 8px; }
[data-testid="stButtonGroup"] button[aria-checked="true"], [data-testid="stButtonGroup"] button[aria-checked="true"] p { color: #1459B8; }
@media (max-width: 767px) { [data-testid="stHeader"] { background: #F3F5F9; } }
</style>""".replace("URDU", URDU).replace("FIELDS", FIELDS).replace("TOUCH", TOUCH).replace("SMALL", SMALL)

WORK = """<style>
FIELDSTOUCHSMALL[data-testid="stAppViewContainer"] { background: #F3F5F9; }
[data-testid="stMain"] [data-testid="stExpander"] details { background: #FFFFFF; border-color: #E1E7F0; border-radius: 12px; }
SAVED
[data-testid="stFileUploaderDropzone"] button { min-height: 44px; border-radius: 10px; }
[data-testid="stMetric"] { background: #FFFFFF; border-color: #E1E7F0; border-radius: 16px; box-shadow: 0 1px 2px rgba(22, 34, 66, .05), 0 12px 24px -16px rgba(22, 34, 66, .28); }
@media (max-width: 767px) { [data-testid="stHeader"] { background: #F3F5F9; } }
</style>""".replace("FIELDS", FIELDS).replace("TOUCH", TOUCH).replace("SMALL", SMALL).replace("SAVED", SAVED)

STYLE = """<style>
EVERY { background: #FFFFFF; border-color: #E1E7F0; border-radius: 16px; box-shadow: 0 1px 2px rgba(22, 34, 66, .05), 0 12px 24px -16px rgba(22, 34, 66, .28); }
[data-testid="stSidebar"] :where([data-testid="stCaptionContainer"]) { opacity: .72; }
/* the Account menu: its buttons begin on the left, like New chat and My chats */
[data-testid="stPopoverBody"] button > div, [data-testid="stPopoverBody"] button > div > span { width: 100%; justify-content: flex-start; }
/* Streamlit's gray is a warm one; beside our blue it looks brown. The drawings keep it */
:is(EVERY, [data-testid="stSidebar"], [data-testid="stChatMessage"] [data-testid="stExpander"]) .stMarkdownColoredText[style*="104, 98, 85"] { color: #4A5468 !important; }
EVERY [data-testid="stCaptionContainer"] { opacity: 1; }
EVERY [data-testid="stCaptionContainer"] p { color: #4A5468; }
RISING { transition: transform .16s, box-shadow .16s, border-color .16s; }
/* the buttons on a card: big enough for a thumb, and they go down when they are pressed */
EVERY :is([data-testid^="stBaseButton-secondary"], [data-testid^="stBaseButton-primary"]) { min-height: 44px; border-radius: 10px; font-weight: 600; transition: transform .08s, box-shadow .08s; }
EVERY :is([data-testid^="stBaseButton-secondary"], [data-testid^="stBaseButton-primary"]) p { font-size: 0.9375rem; font-weight: 600; }
EVERY [data-testid^="stBaseButton-secondary"]:not(:disabled) { background: linear-gradient(#FFFFFF, #F6F8FC); border-color: #CDD6E6; color: #1B2333; box-shadow: 0 1px 0 #C3CDDF, inset 0 1px 0 #FFFFFF; }
EVERY [data-testid^="stBaseButton-primary"]:not(:disabled) { border-color: #1766D0; box-shadow: 0 1px 0 #1459B8, inset 0 1px 0 rgba(255, 255, 255, .28); }
EVERY :is([data-testid^="stBaseButton-secondary"], [data-testid^="stBaseButton-primary"]):not(:disabled):active { transform: translateY(1px); box-shadow: none; }

/* ---------- the start cards ---------- */
[class*="st-key-start_card_"] { padding: 1.125rem 1.25rem 0; overflow: hidden; gap: 0.625rem; }
[class*="st-key-start_card_"] > :last-child { margin-top: auto; }
[class*="st-key-start_card_"] .stMarkdown p:has(.stTooltipIcon) { position: relative; flex-wrap: wrap; gap: 0 0.75rem; padding-inline-end: 1.75rem; line-height: 1.45; }
[class*="st-key-start_card_"] .stMarkdown p:has(.stTooltipIcon) > strong { font-size: 1.125rem; font-weight: 700; color: #1B2333; }
[class*="st-key-start_card_"] .stMarkdown p > span:has(.stTooltipIcon) { position: absolute; top: 0.2rem; inset-inline-end: 0; }
[class*="st-key-start_card_"] [data-testid="stCaptionContainer"] { opacity: 1; }
[class*="st-key-start_card_"] [data-testid="stCaptionContainer"] p { color: #3E485B; font-size: 0.9375rem; line-height: 1.5; }
/* the ? of a card is quiet until the card is in use; without a mouse it stays, but pale */
[class*="st-key-start_card_"] .stMarkdown p .stTooltipIcon { opacity: 0.45; }
@media (hover: hover) {
  [class*="st-key-start_card_"] .stMarkdown p .stTooltipIcon { opacity: 0; transition: opacity .15s; }
  [class*="st-key-start_card_"]:is(:hover, :focus-within) .stMarkdown p .stTooltipIcon { opacity: 1; }
}
/* what comes next: blue, or orange when it waits for the person */
:is([class*="st-key-start_next_"], [class*="st-key-chat_next_"]) { border-radius: 14px; border-color: #BBD4FA; background: #E9F1FE; padding: 0.75rem 1rem 0.75rem 1.25rem; }
:is(.st-key-start_next_you, .st-key-start_next_stopped, .st-key-chat_next_you) { border-color: #F6C48D; background: #FFF3E3; }
:is([class*="st-key-start_next_"], [class*="st-key-chat_next_"]) > :first-child { flex: 1 1 18rem; min-width: 0; }
:is([class*="st-key-start_next_"], [class*="st-key-chat_next_"]) .stMarkdown p { color: #1B2333; font-size: 1rem; line-height: 1.5; }
:is([class*="st-key-start_next_"], [class*="st-key-chat_next_"]) .stMarkdown p > span:first-child { color: #1459B8; font-size: 0.875rem !important; font-weight: 600; }
:is(.st-key-start_next_you, .st-key-start_next_stopped, .st-key-chat_next_you) .stMarkdown p > span:first-child { color: #8A4B00; }
.st-key-next_step_go button { min-height: 44px; border-radius: 10px; }
.st-key-next_step_go button p { font-weight: 600; font-size: 0.9375rem; }
/* in a running chat it stays in sight on top. While the chat moves under it, no words of the chat stand above it (a browser that does not know
   scroll-state leaves them there, nothing else changes) */
[data-testid="stMainBlockContainer"] > [data-testid="stVerticalBlock"] > [data-testid="stLayoutWrapper"]:has(.st-key-chat_next_you) { position: sticky; top: 3.75rem; z-index: 49; container-type: scroll-state; }
.st-key-chat_next_you { position: relative; box-shadow: 0 10px 24px -14px rgba(120, 66, 0, .55); }
@container scroll-state(stuck: top) {
  .st-key-chat_next_you::before { content: ""; position: absolute; z-index: -1; inset: -4.25rem -0.75rem 1rem; background: #F3F5F9; }
}
/* the buttons of a small card are the last lines of the card, from edge to edge */
ROWS { margin: 0.25rem -1.25rem 0; width: calc(100% + 2.5rem); max-width: none; }
ROWS [data-testid="stBaseButton-secondary"]:not(:disabled) { width: 100%; justify-content: space-between; border: 0; border-top: 1px solid #E6EBF3; border-radius: 0; background: #FFFFFF;
  box-shadow: none; padding: 0.625rem 1.25rem; min-height: 46px; color: #1459B8; }
ROWS [data-testid="stBaseButton-secondary"]:not(:disabled):active { background: #EDF4FF; color: #0F4796; transform: none; }
ROWS button > div, ROWS button > div > span { width: 100%; justify-content: space-between; }
ROWS [data-testid="stIconMaterial"] { transition: transform .12s; }
/* the first card, with three architects beside it */
.st-key-start_card_find_architects { padding: 0; }
.st-key-start_lead { padding: 1.375rem 1.25rem 1.5rem 1.375rem; gap: 0.75rem; }
.st-key-start_card_find_architects .stMarkdown p:has(.stTooltipIcon) > strong { font-size: 1.4375rem; }
.st-key-start_card_find_architects [data-testid="stCaptionContainer"] p { font-size: 1rem; }
.st-key-start_people { background: #EAF1FD; padding: 0.75rem 0.875rem 0.875rem; }
.st-key-start_people > * > .stMarkdown p { color: #3E485B; font-size: 0.875rem; font-weight: 600; }
PEOPLE button { padding: 0.3rem 0.75rem !important; }
PEOPLE button > div, PEOPLE button > div > span, PEOPLE button [data-testid="stMarkdownContainer"] { width: 100%; }
PEOPLE button p { display: grid; grid-template-columns: 1fr auto; column-gap: 0.375rem; text-align: start; line-height: 1.35; font-size: 0.875rem !important; font-weight: 400 !important; }
PEOPLE button p > strong { font-size: 0.875rem; }
PEOPLE button p > .stMarkdownColoredText { grid-row: 2; color: #4A5468 !important; }
PEOPLE button p > :nth-child(3) { grid-area: 1 / 2; text-align: end; font-weight: 600; align-self: center; }
PEOPLE button p > :nth-child(4) { grid-area: 2 / 2; text-align: end; color: #4A5468; font-size: 0.875rem !important; }
/* everybody who is free at one time: what a press does stands beside the name */
[class*="st-key-freepeople_"] button p > :nth-child(3) { color: #1459B8; }
[class*="st-key-freecard_"] { padding: 1.125rem 1.25rem 1.25rem; }
[class*="st-key-freecard_"] h5 { font-size: 1.1875rem; font-weight: 700; color: #1B2333; }
[class*="st-key-freepeople_"] { display: grid; grid-template-columns: repeat(auto-fill, minmax(12.5rem, 1fr)); gap: 0.625rem; }
/* the login pages: look around without a password */
[class*="st-key-demo_box_"] { padding: 1.25rem 1.25rem 0; overflow: hidden; gap: 0.625rem; }
[class*="st-key-demo_box_"] > :first-child strong { font-size: 1.25rem; font-weight: 700; color: #1B2333; }
[class*="st-key-demo_rows_"] button p { display: flex; flex-direction: column; align-items: flex-start; gap: 0.125rem; line-height: 1.4; }
[class*="st-key-demo_rows_"] button p > strong { font-size: 1.0625rem; }
[class*="st-key-demo_rows_"] button p > .stMarkdownColoredText { font-weight: 400; }
/* ---------- the other cards ---------- */
[class*="st-key-bidi_new_updates_box"] { padding: 0.875rem 1.25rem; }
[class*="st-key-news_rtl"] { direction: rtl; }
[class*="st-key-news_line_"] { border-top: 1px solid #E6EBF3; padding-top: 0.5rem; }
[class*="st-key-news_line_"] > :first-child { flex: 1 1 14rem; min-width: 0; }
[class*="st-key-archcard"] { padding: 1.125rem 1.125rem 1.25rem; }
[class*="st-key-archbuttons"] > * { flex: 1 1 0; }
[class*="st-key-workcard_"] { padding: 1.125rem 1.25rem 1.25rem; gap: 0.625rem; }
[class*="st-key-workcard_"] > :first-child .stMarkdown strong { font-size: 1.0625rem; font-weight: 700; color: #1B2333; }
[class*="st-key-workcard_"] [data-testid="stCaptionContainer"] { opacity: 1; }
[class*="st-key-workcard_"] [data-testid="stCaptionContainer"] p { color: #3E485B; }
/* the parts of a report, one after the other */
[class*="st-key-report_part"]:not([class*="st-key-report_part1"]) { border-top: 1px solid #E6EBF3; padding-top: 1.125rem; margin-top: 0.25rem; }
[class*="st-key-report_part1"] { margin-top: 0.625rem; }
[class*="st-key-report_part"] > :first-child .stMarkdownBadge { background: #E3EDFD !important; color: #1459B8 !important; border-radius: 50%; display: inline-grid; place-items: center;
  width: 1.75rem; height: 1.75rem; padding: 0; margin-inline-end: 0.375rem; font-size: 0.9375rem; font-weight: 700; }
[class*="st-key-done_card"] { background: #F1FAF4; border-color: #B7DFC3; }
:is([class*="st-key-decision_card"], [class*="st-key-fact_card"]) h4 { color: #1B2333; font-weight: 700; }
:is([class*="st-key-decision_card"], [class*="st-key-done_card"], [class*="st-key-fact_card"]) [data-testid="stHorizontalBlock"]:has(> * .stMarkdown) { border-top: 1px solid #E6EBF3; padding-top: 0.625rem; }
[class*="st-key-done_card"] [data-testid="stHorizontalBlock"]:has(> * .stMarkdown) { border-color: #D3ECDB; }
[class*="st-key-decision_card"] [data-testid="stRadioOption"] { min-height: 44px; align-items: center; }
FILES { padding: 1.125rem 1.25rem; }
FILES [data-testid="stHorizontalBlock"] > :first-child:has(.stMarkdown) { flex: 1 1 13rem; min-width: 0; }
[class*="st-key-pick_card"] h5 { font-size: 1.1875rem; font-weight: 700; color: #1B2333; }
/* the days are leaves of a calendar, the times stand in even columns */
:is([class*="st-key-pick_day"], [class*="st-key-pick_time"]) [role="radiogroup"] { display: grid; width: 100%; gap: 8px; grid-template-columns: repeat(auto-fill, minmax(96px, 1fr)); }
[class*="st-key-pick_day"] [role="radiogroup"] { grid-template-columns: repeat(auto-fit, minmax(66px, 1fr)); }
[class*="st-key-pick_card"] button[role="radio"] { width: 100%; max-width: none; height: auto; min-height: 46px; padding: 0.375rem 0.25rem; border-radius: 12px; border-color: #CDD6E6; }
[class*="st-key-pick_card"] button[role="radio"] p { font-size: 0.9375rem; font-weight: 500; }
[class*="st-key-pick_day"] button[role="radio"] p { display: flex; flex-direction: column; align-items: center; font-size: 0.875rem; line-height: 1.3; }
[class*="st-key-pick_day"] button[role="radio"] p strong { font-size: 1.375rem; font-weight: 700; line-height: 1.25; }
[class*="st-key-pick_card"] button[aria-checked="true"] { background: #1A73E8 !important; border-color: #1A73E8; }
[class*="st-key-pick_card"] button[aria-checked="true"] p { color: #FFFFFF; font-weight: 600; }
[class*="st-key-pick_foot"] { border-top: 1px solid #E6EBF3; padding-top: 0.875rem; margin-top: 0.25rem; }
[class*="st-key-pick_foot"] .stMarkdown p { font-size: 1.0625rem; }
[class*="st-key-pick_foot"] button { min-width: 8.5rem; }
/* under a mouse. A phone keeps the last touched place as "hover", so there the next card would look touched already */
@media (hover: hover) {
  RISING:hover { transform: translateY(-3px); border-color: #9CC2F9; box-shadow: 0 2px 4px rgba(22, 34, 66, .06), 0 22px 32px -18px rgba(26, 115, 232, .45); }
  EVERY [data-testid^="stBaseButton-secondary"]:not(:disabled):hover { border-color: #1A73E8; color: #1459B8; }
  ROWS [data-testid="stBaseButton-secondary"]:not(:disabled):hover { background: #EDF4FF; color: #0F4796; transform: none; }
  ROWS button:hover [data-testid="stIconMaterial"] { transform: translateX(3px); }
  [class*="st-key-pick_card"] button[role="radio"]:hover { border-color: #1A73E8; background: #F2F7FF; }
}
/* ... and there the last touched button keeps its own colour */
@media (hover: none) {
  EVERY [data-testid^="stBaseButton-primary"]:not(:disabled) { background-color: #1A73E8; }
  :is([class*="st-key-pick_card"], [class*="st-key-language_switch"]) button[role="radio"]:not([aria-checked="true"]) { background: #FFFFFF; }
}
@media (prefers-reduced-motion: reduce) { EVERY, EVERY button { transition: none !important; } RISING:hover { transform: none; } }
</style>""".replace("EVERY", EVERY).replace("RISING", RISING).replace("PEOPLE", PEOPLE).replace("ROWS", ROWS).replace("FILES", ':is([class*="st-key-pfcard_"], [class*="st-key-filecard_"])')
