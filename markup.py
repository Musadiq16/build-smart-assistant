# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Phase 5, part 3: stored text is data, never markup.

Text a person typed and the app saved (a name, a project note, a visit purpose, a notification) is shown in two
places that read markup: the screens (Streamlit Markdown, with its own extras: $...$ is LaTeX, :red[...] is a color)
and the agreement PDF (reportlab's Paragraph reads a small HTML: <b>, <a href=...> makes a link, <img src=...> reads
a file from this computer into the PDF). Before part 3, a hire request note typed in the chat could put a clickable
link into the agreement PDF, and a name or note showed as a link, an image or a heading on the architect side.

  screen_text(text)   for st.markdown, st.caption, st.info, st.warning, st.success and st.error: every Markdown
                      character gets a backslash, so it shows exactly as typed and does nothing
  reply_text(text)    for a reply of the agent and the person's own message: bold and lists work, but nothing in it becomes a
                      link, a picture or HTML
  pdf_text(text)      for reportlab's Paragraph: &, < and > become &amp;, &lt; and &gt;

F10 (25 December 2026): the page also makes a link of a bare address ("www.example.com", "https://...", an email) by itself, and
it does so after it has read the backslashes. So both screen functions put an invisible mark into an address (no_address).

Use them on every stored value, never on the app's own fixed text (that may use **bold** on purpose).
The Slack messages of phase 7 need the same escaping (Slack's mrkdwn: &, < and >).

Phase 9c, for the screen only:
  isolate_english(text)  in a line with Urdu letters, each English part (a time, a date with a month name, an ID, a
                      name) goes between the marks U+2066 and U+2069, so it keeps its own order: "02:00 PM" no longer
                      shows as "PM 02:00". Never in what is stored, checked or logged.
  keep_whole(text)    a date with its time stays on one line (a narrow sidebar broke "2026-12-23" at its hyphen).
  line_breaks(text)   a single line break shows as one (Markdown joins the two lines into one).
"""
import html
import re

from language import URDU_SCRIPT

# CommonMark's backslash escapes, Streamlit's $ (LaTeX) and : (:red[...], :material/...:), and & (an HTML entity
# like &amp; would show as &).
MARKDOWN_CHARACTERS = frozenset("\\`*_{}[]()#+-.!|<>~:$&")


JOINER = "\u2060"   # word joiner: it is not seen, takes no place and breaks no line


def no_address(text: str) -> str:
    """
    A web address or an email with an invisible mark inside, so the page does not turn it into a link. It looks the same. Tried
    in a browser (Streamlit 1.67.0): http://, https://, www. and an email become links also when every sign has a backslash.
    """
    text = re.sub(r"(?i)(https?\\*:)(?=\\*/\\*/)", rf"\1{JOINER}", text)
    text = re.sub(r"(?i)(www)(?=\\*\.)", rf"\1{JOINER}", text)
    return re.sub(r"(?<=[-.\w+])(?=\\*@[-\w])", JOINER, text)


def screen_text(text) -> str:
    """Stored text for a Streamlit text element: every Markdown character escaped, so it shows exactly as typed."""
    return "".join("\\" + ch if ch in MARKDOWN_CHARACTERS else ch for ch in no_address(str(text if text is not None else "")))


# In a reply: [ and ] (a link, a picture, a color), < (HTML, a link), $ (LaTeX), and an & that starts an HTML entity ("&#58;" is
# read as ":", so an address could hide in it). One that already has its backslash is left alone.
REPLY_CHARACTERS = re.compile(r"(?<!\\)((?:\\\\)*)([\[\]<$]|&(?=#?\w+;))")


def reply_text(text) -> str:
    """
    A reply of the agent for the screen, the last step before st.markdown. Bold, lists and tables stay Markdown. A picture would
    load by itself from another server, also without http (![x](//host/p.png)), so nothing in a reply can be one.
    """
    return no_address(REPLY_CHARACTERS.sub(r"\1\\\2", str(text if text is not None else "")))


LRI, PDI = "\u2066", "\u2069"   # left-to-right isolate, pop directional isolate (Unicode bidi, no HTML)
RLM = "\u200f"                     # right-to-left mark: a line with no letter of its own starts on the right
LIST_MARK = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+")
# A run that starts and ends with a Latin letter or digit and may hold spaces, digits and . , : / - _ ' & + %, the backslash of
# an escaped character (markup.screen_text) and the invisible mark of an address (no_address). Only a run with a Latin letter is
# marked: a plain number ("2", "480,000") already keeps its order in an Urdu line.
ENGLISH_PART = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9 .,:/_'&+%\\\u00a0\u2011\u2060-]*[A-Za-z0-9])?")
# A date with its time, as the notices show them: "2026-12-23", "2026-12-23 at 10:00 AM", "2026-12-20 14:05".
DATE_TIME = re.compile(r"\d{4}-\d{2}-\d{2}(?:(?: at |, | )\d{1,2}:\d{2}(?: ?[AaPp][Mm])?)?")


def isolate_english(text) -> str:
    """Phase 9c: the text for the screen, with each English part of an Urdu-script line between direction marks."""
    out = []
    for line in str(text if text is not None else "").split("\n"):
        if URDU_SCRIPT.search(line):
            mark = LIST_MARK.match(line)
            start = mark.end() if mark else 0
            line = line[:start] + ENGLISH_PART.sub(
                lambda m: f"{LRI}{m[0]}{PDI}" if re.search(r"[A-Za-z]", m[0]) else m[0], line[start:])
        out.append(line)
    return "\n".join(out)


def keep_whole(text) -> str:
    """
    Screen only: a date and its time never break across two lines (hyphens and spaces that do not break). In a text with
    Urdu letters each one also goes between LRI and PDI, so its parts keep their order.
    """
    text = str(text if text is not None else "")
    urdu = bool(URDU_SCRIPT.search(text))

    def whole(found):
        part = found[0].replace("-", "\u2011").replace(" ", "\u00a0")
        return f"{LRI}{part}{PDI}" if urdu else part

    return DATE_TIME.sub(whole, text)


def line_breaks(text) -> str:
    """Screen only: two spaces before a single line break, so Markdown shows it. Paragraphs and lists stay as they are."""
    return re.sub(r"(?<=\S)[ \t]*\r?\n(?=[ \t]*\S)", "  \n", str(text if text is not None else ""))


def pdf_text(text) -> str:
    """Stored text for reportlab's Paragraph: &, < and > escaped, so no tag in it is read."""
    return html.escape(str(text if text is not None else ""), quote=False)
