# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
The look of the admin panel (28 December 2026), after the Build Smart design: cards with a coloured icon, a ring with the
people and columns with the requests of the last weeks. Only the look: every number comes from the records, and nothing here changes one.

  numbers()   what the cards and the two graphs show (tested in test_admin_projects.py)
  show()      the four cards and the two graphs, at the top of the Overview
  look()      the grey page, the white cards and the blue tabs of the whole admin panel

The colours of the columns were tested for colour-blind people and against white. Each graph has its numbers in words too.
"""
import html
from datetime import date, timedelta

import altair
import streamlit as st

import card_look
import accounts
import tools

WEEKS = 6
BLUE, LIGHT, ORANGE, VIOLET = "#1A73E8", "#8AB4F8", "#E8710A", "#7B4FE0"
KINDS = {"Consultations": ("consultations.csv", BLUE), "Hire requests": ("hire_requests.csv", ORANGE), "Site visits": ("site_visits.csv", VIOLET)}
INK, SOFT, LINE, FONT = "#242424", "#5F6368", "#E3E7EE", "Noto Sans, Noto Naskh Arabic, sans-serif"

LOOK = """<style>
[data-testid="stMain"], [data-testid="stAppViewContainer"], [data-testid="stHeader"] { background: #F5F6FA; }
[data-testid="stSidebar"] { background: #FFFFFF; }
/* small gray words and the open tab inside a group: dark enough to read on the grey page */
:where(.stMain) [data-testid="stCaptionContainer"] { opacity: .72; }
[data-testid="stTabPanel"] [data-testid="stTab"][aria-selected="true"], [data-testid="stTabPanel"] [data-testid="stTab"][aria-selected="true"] p { color: #1459B8; }
/* what stood on a white page is a white card on the grey one: numbers, lists, forms, boxes and every field */
.st-key-admin_panel [data-testid="stMetric"], .st-key-admin_panel [data-testid="stExpander"] details, .st-key-admin_panel [data-testid="stForm"],
.st-key-admin_panel [data-testid="stDataFrame"], .st-key-admin_panel [data-testid="stTable"] table, .st-key-admin_panel [class*="st-key-admin_project_card"],
.st-key-admin_panel [class*="st-key-admin_visit_"], .st-key-admin_panel [class*="st-key-admin_box_"], .st-key-admin_panel [class*="st-key-pfcard"],
.st-key-admin_panel [class*="st-key-conduct_"], .st-key-admin_panel [class*="st-key-signup_"], [class*="st-key-dash_card"] { background-color: #FFFFFF; }
.st-key-admin_panel [data-testid="stTextInputRootElement"], .st-key-admin_panel [data-testid="stTextInputRootElement"] *,
.st-key-admin_panel [data-testid="stDateInput"] > div, .st-key-admin_panel [data-testid="stDateInput"] > div *:not(svg):not(path),
.st-key-admin_panel [data-testid="stNumberInputContainer"], .st-key-admin_panel [data-testid="stNumberInputContainer"] input,
.st-key-admin_panel [data-testid="stTextAreaRootElement"], .st-key-admin_panel [data-testid="stTextAreaRootElement"] textarea,
.st-key-admin_panel :is([data-testid="stMultiSelect"], [data-testid="stSelectbox"]) > div,
.st-key-admin_panel :is([data-testid="stMultiSelect"], [data-testid="stSelectbox"]) > div > div { background-color: #FFFFFF; }
FIELDS.st-key-admin_panel :is([data-testid="stMetric"], [class*="st-key-admin_visit_"]), [class*="st-key-dash_card"], [class*="st-key-admin_project_card"] { border-radius: 14px; border-color: #ECEEF3;
  box-shadow: 0 6px 24px rgba(31, 45, 80, .06); }
/* the six groups as buttons with an icon, the open one in blue; the tabs inside a group stay as they are */
OUTER > div > [role="tablist"] { gap: 10px; border: 0; padding: 4px 2px 12px; }
OUTER > div > [role="tablist"]::after, OUTER > div > [role="tablist"] > * .react-aria-SelectionIndicator { display: none; }
OUTER > div > [role="tablist"] > [role="tab"] { background: #FFFFFF; border: 1px solid #ECEEF3; border-radius: 10px; padding: 9px 13px; color: #242424;
  height: auto; display: flex; align-items: center; gap: 8px; box-shadow: 0 2px 8px rgba(31, 45, 80, .05); }
OUTER > div > [role="tablist"] > [role="tab"] p { color: inherit; font-weight: 500; }
OUTER > div > [role="tablist"] > [role="tab"][aria-selected="true"] { background: #1A73E8; border-color: #1A73E8; color: #FFFFFF; }
OUTER > div > [role="tablist"] > [role="tab"]:hover:not([aria-selected="true"]) { border-color: #1A73E8; color: #1A5FC4; }
OUTER > div > [role="tablist"] > [role="tab"]::before { font-family: "Material Symbols Rounded"; font-feature-settings: "liga"; font-size: 20px; line-height: 1; }
ICONS
.st-key-admin_panel .dash { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 16px; }
.dash-one { background: #FFFFFF; border: 1px solid #ECEEF3; border-radius: 14px; padding: 16px 18px; box-shadow: 0 6px 24px rgba(31, 45, 80, .06);
  display: flex; flex-direction: column; gap: 6px; min-width: 0; }
.dash-top { display: flex; justify-content: space-between; align-items: flex-start; gap: 8px; }
.dash-name { color: #5F6368; font-size: .95rem; }
.dash-number { color: #242424; font-size: 1.9rem; font-weight: 700; line-height: 1.2; }
.dash-icon { font-family: "Material Symbols Rounded"; font-size: 26px; line-height: 1; width: 46px; height: 46px; border-radius: 16px;
  display: flex; align-items: center; justify-content: center; flex: none; font-feature-settings: "liga"; overflow: hidden; }
.dash-foot { color: #5F6368; font-size: .85rem; display: flex; flex-wrap: wrap; gap: 6px; }
.dash-chip { border-radius: 6px; padding: 1px 8px; font-weight: 600; white-space: nowrap; }
OUTER > div > [role="tablist"] { flex-wrap: wrap; overflow: visible; }   /* no group is cut off, on a small laptop or on a phone */
@media (max-width: 900px) { .st-key-admin_panel .dash { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
@media (max-width: 420px) { .dash-icon { width: 38px; height: 38px; font-size: 22px; border-radius: 12px; } .dash-one { padding: 12px; } }
</style>"""
OUTER = '.st-key-admin_panel [data-testid="stTabs"]:not([data-testid="stTabPanel"] [data-testid="stTabs"])'
ICONS = ("dashboard", "home_work", "group", "receipt_long", "monitor_heart", "info")   # in the order of admin_page.GROUPS
TONES = {"violet": ("#E9E5FF", "#6A4FD8"), "yellow": ("#FFF1D0", "#8A5C00"), "green": ("#DDF5E6", "#13733A"), "blue": ("#E3EDFD", "#1A5FC4"),
         "red": ("#FDE4E1", "#B3261E"), "gray": ("#EEF0F4", "#4B5563")}


def look() -> None:
    """The icons are drawn before the words of a tab and have no words of their own, so a screen reader says only "Projects"."""
    icons = "\n".join(f'OUTER > div > [role="tablist"] > [role="tab"]:nth-of-type({n})::before {{ content: "{icon}"; content: "{icon}" / ""; }}' for n, icon in enumerate(ICONS, 1))
    st.html(LOOK.replace("ICONS", icons).replace("OUTER", OUTER).replace("FIELDS", card_look.FIELDS))


def _day(saved) -> date | None:
    try:
        return date.fromisoformat(str(saved or "")[:10])
    except ValueError:
        return None


def numbers() -> dict:
    """What the cards and the graphs show. Raises OSError when a file cannot be read: an unread file is never a zero."""
    today, rows = tools.today(), {kind: tools.read_rows(name) for kind, (name, _) in KINDS.items()}
    monday = today - timedelta(days=today.weekday())
    weeks = [monday - timedelta(weeks=n) for n in range(WEEKS - 1, -1, -1)]
    per_week = {kind: [sum(1 for r in found if (day := _day(r.get("created_at"))) and week <= day < week + timedelta(days=7)) for week in weeks]
                for kind, found in rows.items()}
    states = {kind: {} for kind in KINDS}
    for kind, found in rows.items():
        for r in found:
            states[kind][r["status"]] = states[kind].get(r["status"], 0) + 1
    people, projects = accounts.homeowner_list(), tools.read_rows("projects.csv")
    done = sum(1 for p in projects if p["status"].startswith("complete"))
    return {"homeowners": len(people), "architects": len(tools.read_rows("architects.csv")),
            "new_homeowners": sum(1 for p in people if (day := _day(p.get("created_at"))) and today - timedelta(days=7) < day <= today),
            "active": sum(1 for p in projects if p["status"] == "active"), "completed": done, "states": states,
            "all": {kind: len(found) for kind, found in rows.items()}, "weeks": weeks, "per_week": per_week}


# ---------- the four cards ----------
def chip(tone: str, text: str) -> str:
    back, ink = TONES[tone]
    return f'<span class="dash-chip" style="background:{back};color:{ink}">{html.escape(text)}</span>'


def card(name: str, number: int, icon: str, tone: str, foot: str) -> str:
    back, ink = TONES[tone]
    return (f'<div class="dash-one"><div class="dash-top"><div><div class="dash-name">{html.escape(name)}</div><div class="dash-number">{number:,}</div></div>'
            f'<div class="dash-icon" aria-hidden="true" style="background:{back};color:{ink}">{icon}</div></div><div class="dash-foot">{foot}</div></div>')


def cards_html(n: dict) -> str:
    meetings, visits = n["states"]["Consultations"], n["states"]["Site visits"]
    waiting = visits.get("pending", 0) + visits.get("suggested", 0)
    return '<div class="dash">' + "".join([
        card("Users", n["homeowners"] + n["architects"], "group", "violet",
              chip("violet", f"{n['new_homeowners']} new this week") if n["new_homeowners"] else "No new account this week"),
        card("Consultations", n["all"]["Consultations"], "event_available", "yellow",
              chip("green", f"{meetings.get('accepted', 0)} accepted") + chip("yellow", f"{meetings.get('pending', 0)} waiting")
              + chip("red", f"{meetings.get('rejected', 0)} rejected")),
        card("Active projects", n["active"], "monitoring", "green", chip("gray", f"{n['completed']} completed")),
        card("Site visits", n["all"]["Site visits"], "location_on", "blue",
              chip("yellow", f"{waiting} waiting") + chip("blue", f"{visits.get('approved', 0)} approved") + chip("green", f"{visits.get('done', 0)} done")),
    ]) + "</div>"


# ---------- the two graphs ----------
def _plain(chart):
    """No frame, quiet lines, the font of the app."""
    return (chart.configure(font=FONT, background="#FFFFFF").configure_view(stroke=None)
            .configure_axis(labelColor=SOFT, titleColor=SOFT, gridColor=LINE, domain=False, ticks=False, labelFontSize=12)
            .configure_legend(labelColor=INK, labelFontSize=12, title=None, orient="top", symbolType="circle", symbolSize=90))


def people_ring(n: dict):
    who = [{"who": "Homeowners", "number": n["homeowners"], "order": 0}, {"who": "Architects", "number": n["architects"], "order": 1}]
    ring = altair.Chart(altair.Data(values=who)).mark_arc(innerRadius=62, outerRadius=88, cornerRadius=4, padAngle=0.03).encode(
        theta=altair.Theta("number:Q", stack=True), order=altair.Order("order:Q"),
        color=altair.Color("who:N", scale=altair.Scale(domain=["Homeowners", "Architects"], range=[BLUE, LIGHT]), legend=None),
        tooltip=[altair.Tooltip("who:N", title="Who"), altair.Tooltip("number:Q", title="Accounts")])
    middle = altair.Chart(altair.Data(values=[{"all": f"{n['homeowners'] + n['architects']:,}"}])).mark_text(fontSize=26, fontWeight=700, color=INK).encode(
        text="all:N", tooltip=altair.value(None))
    return _plain((ring + middle).properties(height=200))


def requests_columns(n: dict):
    names = [f"{week.day} {week:%b}" for week in n["weeks"]]
    rows = [{"week": name, "kind": kind, "number": count, "order": place} for place, (kind, counts) in enumerate(n["per_week"].items())
            for name, count in zip(names, counts) if count]
    most = max([sum(counts) for counts in zip(*n["per_week"].values())] + [1])
    step = max(1, -(-most // 4))   # whole numbers, at most five lines
    lines = list(range(0, most + step, step))
    return _plain(altair.Chart(altair.Data(values=rows)).mark_bar(size=24, stroke="#FFFFFF", strokeWidth=2, cornerRadius=4).encode(
        x=altair.X("week:N", scale=altair.Scale(domain=names), title=None, axis=altair.Axis(labelAngle=0, labelPadding=8)),
        y=altair.Y("number:Q", title=None, scale=altair.Scale(domain=[0, lines[-1]]), axis=altair.Axis(format="d", values=lines, grid=True, labelPadding=8)),
        color=altair.Color("kind:N", scale=altair.Scale(domain=list(KINDS), range=[colour for _, colour in KINDS.values()])),
        order=altair.Order("order:Q"),
        tooltip=[altair.Tooltip("week:N", title="Week of"), altair.Tooltip("kind:N", title="Kind"), altair.Tooltip("number:Q", title="New requests")],
    ).properties(height=230))


def show() -> None:
    try:
        n = numbers()
    except OSError:
        st.caption("The cards and the graphs cannot be made now, because a file cannot be read. See the Data check tab.")
        return
    st.html(cards_html(n))
    left, right = st.columns([1, 2])
    with left.container(border=True, key="dash_card_people", height="stretch"):
        st.markdown("**People on Build Smart**")
        st.altair_chart(people_ring(n), width="stretch", key="dash_people")
        st.html('<div class="dash-foot" style="justify-content:center;gap:20px">'
                f'<span><span style="color:{BLUE}">●</span> <b>{n["homeowners"]:,}</b> homeowners</span>'
                f'<span><span style="color:{LIGHT}">●</span> <b>{n["architects"]:,}</b> architects</span></div>')
    with right.container(border=True, key="dash_card_requests", height="stretch"):
        st.markdown("**New requests, week by week**")
        st.altair_chart(requests_columns(n), width="stretch", key="dash_requests")
        in_words = ", ".join(f"{sum(counts)} {kind.lower()}" for kind, counts in n["per_week"].items())
        st.caption(f"The last {WEEKS} weeks, each from Monday: {in_words}.")
