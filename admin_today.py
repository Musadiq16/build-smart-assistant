# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Phase 13a: two tabs of the admin panel's "Today" group: Waiting (everything that waits for someone, with its age) and Usage
(each account's messages, Gemini calls and refused messages for today, next to the app totals). Nothing here changes a record.
From Waiting the admin sends reminders (reminders.py, class of 24 December 2026): the person a late item waits for gets a new
update. Usage also shows what the last 7 days would cost on the paid plan (spending.py, prices.py) and how fast Gemini answered.
The Overview, its alerts (phase 13b) and the tables stay in admin_page.py. table() draws every table of the admin panel in one way
(UI task).
"""
import streamlit as st

import access
import accounts
import cards
import friendly_time
import limits
import markup
import notices
import prices
import reminders
import spending
import switches
import waiting

# ---------- one table of the admin panel (UI task) ----------
ROWS_SHOWN, ROW, BORDER = 15, 35, 2   # Streamlit draws the header and each row 35 pixels high, with a thin line around it


def table(rows: list[dict], key: str, widths: dict | None = None, columns: dict | None = None) -> None:
    """
    It ends with a whole row: a short table shows every row, a longer one shows 15 and scrolls (Streamlit's own height cuts the
    next row to a strip, which looks like an empty row). widths: the pixels of each column for a table that would be too wide,
    904 in all (the place on a laptop screen of 1366 pixels), so no column is cut; a wider screen shares out the rest.
    columns: a column with its own configuration (a button in each row).
    """
    st.dataframe(rows, hide_index=True, key=key,
                 height="content" if len(rows) <= ROWS_SHOWN else ROW * (ROWS_SHOWN + 1) + BORDER,
                 column_config={**{name: st.column_config.Column(width=pixels) for name, pixels in (widths or {}).items()},
                                **(columns or {})} or None)


# ---------- Waiting ----------
def waiting_now() -> tuple[list[dict] | None, str]:
    """(the waiting items, ""), or (None, why) when a file cannot be read: an unread list is never shown as an empty one."""
    try:
        return waiting.items(), ""
    except (waiting.Unreadable, OSError) as problem:
        return None, (f"The waiting list cannot be made now, because a file cannot be read ({problem}). See the Data check "
                      "tab.")


REMIND, REMIND_WIDTH = "Remind", 90   # short: the longer words pushed the last column of the table off a laptop screen (30 December 2026)


def _tell(state, result: dict) -> None:
    """What the last reminder did, shown above the list once."""
    state["waiting_told"] = (bool(result.get("ok")), result.get("message") or result.get("error", ""))


def remind_row(state, number) -> None:
    """A press on Send a reminder. The row number counts in the list as it was on the screen (waiting_shown)."""
    shown = state.get("waiting_shown") or []
    if isinstance(number, int) and 0 <= number < len(shown):
        _tell(state, reminders.remind(state, *shown[number]))


def remind_everyone_box(left: int) -> None:
    """One reminder for every late item that may get one now. It asks once more, then sends."""
    ss = st.session_state
    if not left:
        ss.pop("remind_everyone", None)
    elif ss.get("remind_everyone"):
        many = f"{left} reminder{'' if left == 1 else 's'}"
        _, yes, no = cards.decision_card(
            "remind_everyone", f"Send {many}?", [("To", "Everyone a late item waits for"), ("They get", "A new update in the app")],
            "Nothing is sent until you say yes.")
        if yes.button(f"Yes, send {many}", key="remind_everyone_yes", icon=":material/check:", width="stretch", type="primary"):
            ss.pop("remind_everyone", None)
            _tell(ss, reminders.remind_all(ss))
            st.rerun()
        if no.button("No, send nothing", key="remind_everyone_no", icon=":material/close:", width="stretch"):
            ss.pop("remind_everyone", None)
            st.rerun()
    elif st.button(f"Remind everyone who is late ({left})", key="remind_everyone_ask", icon=":material/notifications_active:"):
        ss["remind_everyone"] = True
        st.rerun()


def waiting_tab():
    st.caption("Everything that waits for an answer, the oldest first. The architect answers on the architect side or with the "
               "buttons in the email, and the homeowner decides an agreement in the chat. A late row has waited longer than the "
               "Overview's limits (48 hours for a site visit or another time, 3 days for a request, 7 days for an agreement). Remind "
               "gives the person it waits for a new update, once in 24 hours for each row. The age is counted to the date in the "
               "app (Demo tools).")
    click = st.session_state.get("waiting_remind")   # a press on a row's button, only in the run it starts
    if click:
        remind_row(st.session_state, click["row"])
    told = st.session_state.pop("waiting_told", None)
    if told:
        (notices.success if told[0] else notices.error)(markup.screen_text(told[1]))
    found, problem = waiting_now()
    if found is None:
        notices.error(problem)
        return
    late = sum(w["late"] for w in found)
    st.caption(f"{len(found)} waiting, {late} late.")
    sent = reminders.last_sent()
    remind_everyone_box(sum(reminders.may_remind(w, sent) for w in found))
    only_late = st.toggle("Only the late ones", key="waiting_only_late")
    shown = [w for w in found if w["late"] or not only_late]
    st.session_state["waiting_shown"] = [(w["kind"], w["id"]) for w in shown]
    if not shown:
        st.caption("Nothing is waiting." if not only_late else "Nothing is late.")
        return
    def late_text(w):
        at = reminders.just_reminded(w, sent) if w["late"] else None
        return reminders.words(at) if at else "late" if w["late"] else ""

    # The button, Late and Age come first: on a laptop the table is wider than the page, and these must be in sight. Late has a width of
    # its own, because a table keeps the widths it was first drawn with: "Reminded today, 8:05 PM" was cut. It is wide only when it holds
    # such words (27 December 2026: always wide, it pushed Since and Age out of sight), and then the table is a new one (its key).
    rows = [{"Reminder": REMIND if reminders.may_remind(w, sent) else None, "Late": late_text(w),
             "Age": waiting.age_text(w["age_hours"], minutes=w["age_minutes"]) if w["age_hours"] is not None else "unknown",
             "What": w["kind"].capitalize(), "ID": w["id"], "Waiting for": w["waiting_for"], "Homeowner": w["homeowner"],
             "Architect": w["architect"], "Since": friendly_time.moment(w["since"]) if w["since"] else "unknown"} for w in shown]
    told_in_it = any(row["Late"] not in ("", "late") for row in rows)
    table(rows, "waiting_table_told" if told_in_it else "waiting_table", widths={"Late": 225 if told_in_it else 60},
          columns={"Reminder": st.column_config.ButtonColumn(key="waiting_remind", pinned=True, width=REMIND_WIDTH)})


# ---------- Usage ----------
NO_ACCOUNT = "No account (checks, scripts, a removed account)"


def names_of_accounts() -> dict:
    """{the hash an account is counted under: (role, name)}."""
    people = {}
    for h in accounts.homeowner_list():
        people[accounts.limit_key(accounts.Identity("homeowner", h["homeowner_id"], h["name"]))] = ("homeowner", h["name"])
    for a in accounts.roster():
        people[accounts.limit_key(accounts.Identity("architect", a["architect_id"], a["architect"]))] = ("architect", a["architect"])
    people[accounts.limit_key(accounts.Identity("admin", "admin", "admin"))] = ("admin", "admin")
    return {limits.session_id(key): who for key, who in people.items()}


def usage_rows(used: dict) -> list[dict]:
    """The accounts' use for today with their names, and the app total. Pure: the tests read it too."""
    cap = used["limits"][limits.ACCOUNT_CALLS_PER_DAY]
    by_key = names_of_accounts()
    rows, tied = [], {"messages": 0, "calls": 0, "refused": 0}
    for key, numbers in used["accounts_used"].items():
        role, name = by_key.get(key, ("", ""))
        if not role:
            continue
        for field in tied:
            tied[field] += numbers[field]
        rows.append({"Account": name, "Role": role, "Messages": numbers["messages"],
                     "Gemini calls": f"{numbers['calls']:,} of {cap:,}", "Refused": numbers["refused"],
                     "_calls": numbers["calls"]})
    rows.sort(key=lambda r: (-r["_calls"], r["Account"]))
    for row in rows:
        del row["_calls"]
    other = {field: used[field] - tied[field] for field in tied}
    if any(other.values()):
        rows.append({"Account": NO_ACCOUNT, "Role": "",
                     "Messages": max(other["messages"], 0), "Gemini calls": f"{max(other['calls'], 0):,}",
                     "Refused": max(other["refused"], 0)})
    rows.append({"Account": "App total", "Role": "", "Messages": used["messages"],
                 "Gemini calls": f"{used['calls']:,} of {used['limits'][limits.GEMINI_CALLS_PER_DAY]:,}",
                 "Refused": used["refused"]})
    return rows


def usage_tab():
    used = limits.today()
    st.caption(f"Today since midnight US Pacific time (next reset: {limits.pakistan_time(used['resets'])} Pakistan time). Each "
               f"account may use {used['limits'][limits.ACCOUNT_CALLS_PER_DAY]} Gemini calls a day and the whole app "
               f"{used['limits'][limits.GEMINI_CALLS_PER_DAY]}. The counts come from the same counter that holds the limits, "
               "so they are the real ones. A message refused by a limit counts as refused for the account that sent it.")
    table(usage_rows(used), "usage_table")
    assistant_switch_box()
    cost_section()
    times_section()


def switch(label: str, is_on: bool, key: str, turn, may_turn: bool = True) -> None:
    """
    One switch of the panel. It always shows what the file says, and only a press in this very window turns it: turn(new value) saves it. The
    page used to compare the two instead. Then a second window of the admin, opened before the press, put the switch back as soon as it was
    drawn again. may_turn is worked out on the server in this run, so a press that a browser sends all the same changes nothing.
    """
    ss, seen = st.session_state, f"{key}_seen"   # seen: what this window showed when it was drawn last
    pressed = seen in ss and key in ss and bool(ss[key]) != ss[seen]
    if pressed and may_turn:
        ss[seen] = bool(ss[key])
        if ss[seen] != is_on:
            turn(ss[seen])
        st.rerun()   # the lines above the switch show it too
    ss[key] = ss[seen] = is_on
    st.toggle(label, key=key, disabled=not may_turn)


def assistant_switch_box() -> None:
    """31 December 2026: the switch that stops the AI at once. Whoever only looks around without a password sees it and cannot turn it."""
    me = access.admin_here(st.session_state)
    if me is None:
        return
    own = access.with_password(st.session_state, "admin")
    st.markdown("**The assistant**")
    st.caption("When something looks wrong, one switch stops the assistant for everybody, on the page and in Slack: no request to Gemini, no tool. "
               "Everything without AI goes on: the status, updates, drawings, the architects and this panel." + ("" if own else " Only the admin who logged in with the password can turn it."))
    switch("Pause the assistant", switches.assistant_paused(), "assistant_pause_toggle", lambda on: switches.set_assistant_paused(on, me.id), own)


# ---------- what it would cost on the paid plan (class of 24 December 2026) ----------
def _many(number: int, word: str) -> str:
    return f"{number:,} {word}{'' if number == 1 else 's'}"


def cost_by_account(spent: dict) -> list[dict]:
    """What each account's messages would cost, the most expensive first. Estimated days belong to no account."""
    by_key, rows, nobody = names_of_accounts(), [], [0.0, 0.0]
    for key, (today, week) in spent["accounts"].items():
        role, name = by_key.get(key, ("", ""))
        if name:
            rows.append((week, {"Account": name, "Role": role, "Today": prices.money(today), "Last 7 days": prices.money(week)}))
        else:
            nobody = [nobody[0] + today, nobody[1] + week]
    found = [row for _, row in sorted(rows, key=lambda r: (-r[0], r[1]["Account"]))]
    if any(nobody):
        found.append({"Account": NO_ACCOUNT[:-1] + ", an estimated day)", "Role": "", "Today": prices.money(nobody[0]),
                      "Last 7 days": prices.money(nobody[1])})
    return found


def cost_section():
    spent = spending.summary()
    st.markdown("**Cost of the last 7 days**")
    st.markdown(f"Paid: 0, we are on the free plan. On the paid plan this would cost about {prices.money(spent['week'])}.")
    for model, requests in spent["unknown"].items():
        st.caption(markup.screen_text(f"{_many(requests, 'request')} to {model} {'is' if requests == 1 else 'are'} not in this sum: "
                                      f"{prices.NOT_KNOWN}."))
    table([{"On the paid plan": "Today", "Cost": prices.money(spent["today"])},
           {"On the paid plan": "Last 7 days", "Cost": prices.money(spent["week"])},
           {"On the paid plan": "Average per chat", "Cost": "no chat was counted yet" if spent["per_chat"] is None else
            f"{prices.money(spent['per_chat'])}, from {_many(spent['chats'], 'chat')}"}], "cost_table")
    by_account = cost_by_account(spent)
    if by_account:
        table(by_account, "cost_accounts")
    if spent["models"]:
        with st.expander("Cost by model and by day"):
            table([{"Model": m["model"], "Requests": m["requests"], "Tokens in": f"{m['in']:,}", "Tokens out": f"{m['out']:,}",
                    "Price of 1 million (in, out)": ", ".join(f"{p:.2f} USD" for p in prices.PER_MILLION[m["model"]])
                    if m["model"] in prices.PER_MILLION else prices.NOT_KNOWN,
                    "Cost": prices.NOT_KNOWN if m["usd"] is None else prices.money(m["usd"])} for m in spent["models"]], "cost_models")
            table([{"Day": f"{d['day']:%d %B %Y}".lstrip("0"), "Requests": d["requests"], "Cost": prices.money(d["usd"]),
                    "Counted or estimated": "estimated" if d["estimated"] else "counted" if d["requests"] else ""}
                   for d in spent["days"]], "cost_days")
    source = prices.SOURCE.removeprefix("https://")   # as text: the panel has no links
    st.caption(f"Prices of the paid plan, read on {prices.READ_ON} at {source}. Tokens out include the thinking tokens. "
               f"{prices.rate_words()}. A day starts at midnight US Pacific time. Days from before the counting began are estimated "
               "from the call log: they have no rulebook searches, and belong to no account and no chat. A rulebook search is always "
               "an estimate: 4 characters count as one token. Runs on a copy (the live checks) are not in it.")


def times_section():
    """The usual time, the slow time and the failed requests, from the call log. Nothing when it has no request of these 7 days."""
    took = spending.times()
    if not took:
        return
    st.markdown("**Speed and errors of the last 7 days, per Gemini request**")
    rows = [] if took["usual"] is None else [
        {"Per Gemini request": "Usual time (median)", "Last 7 days": f"{took['usual']:.1f} seconds"},
        {"Per Gemini request": "Slow time (95 of 100 are faster)", "Last 7 days": f"{took['slow']:.1f} seconds"}]
    table([*rows, {"Per Gemini request": "Failed requests", "Last 7 days": f"{took['failed']:,} of {took['requests']:,} "
                                                                           f"({100 * took['failed'] / took['requests']:.0f}%)"}], "times_table")
    st.caption("From the call log. One message can need several requests, so a person waits longer than one of these times. The times "
               "are those of the answered requests. After a failed request the agent tries the backup model by itself.")
