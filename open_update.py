# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Where an update leads: "Open" on an update (class of 24 December 2026). No Streamlit here, no Gemini.

LEADS_TO is the one table. A new kind of update needs one line in it: the name of the record's ID in the update, and the kind of
record. A kind of record has its file in RECORDS, its words for the homeowner in STATE and its lines for the architect in
for_architect.

  homeowner   app.py opens the chat in which the request was made (chat_label) and writes the record's current state at its end:
              an agreement that waits with its PDF, Accept and Reject; a report with its PDF; else one line with the state and
              the next step (for_homeowner)
  architect   architect_page.py shows the section with that request first; a record that waits nowhere has one line with its state
  both        a drawing or a request for one opens the Drawings page or tab, with that project and that drawing (drawing_of)

Only the owner can open a record: line_of finds only the person's own updates, and every record is read by the account's ID.
"""
import accounts
import architect
import drawing_words
import drawings
import error_path
import mcp_link
import new_time
import once_only
import reply_rules
import tools
import updates
import visit_time

CONSULTATION, HIRE, AGREEMENT, VISIT = "consultation", "hire request", "agreement", "site visit"
DRAWING, DRAWING_REQUEST = "drawing", "drawing request"   # 27 December 2026: these two lead to the Drawings page or tab
LEADS_TO = {   # update: (the name of the record's ID in it, the kind of record)
    "consultation_booked": ("cid", CONSULTATION),
    "consultation_accepted": ("cid", CONSULTATION),
    "consultation_rejected": ("cid", CONSULTATION),
    "meeting_ask": ("cid", CONSULTATION),
    "meeting_held": ("cid", CONSULTATION),
    "hire_sent": ("hid", HIRE),
    "hire_accepted": ("hid", HIRE),
    "hire_rejected": ("hid", HIRE),
    "agreement_sent": ("aid", AGREEMENT),
    "agreement_opened": ("aid", AGREEMENT),
    "agreement_accepted": ("aid", AGREEMENT),
    "agreement_rejected": ("aid", AGREEMENT),
    "visit_requested": ("vid", VISIT),
    "visit_approved": ("vid", VISIT),
    "visit_rejected": ("vid", VISIT),
    "visit_suggested": ("vid", VISIT),   # 27 December 2026, visit_time.py
    "visit_time_accepted": ("vid", VISIT),
    "visit_new_date": ("vid", VISIT),
    "visit_cancelled": ("vid", VISIT),
    "remind_visit_time": ("vid", VISIT),
    **dict.fromkeys(("meeting_time_asked", "meeting_time_moved", "meeting_time_agreed", "meeting_time_kept", "meeting_time_back"), ("cid", CONSULTATION)),
    **dict.fromkeys(("visit_time_asked", "visit_time_agreed", "visit_time_kept", "visit_time_back"), ("vid", VISIT)),   # 31 December 2026, new_time.py
    "remind_new_time": ("iid", ""),   # a consultation or a site visit: the letter of its number says which (place)
    "report_sent": ("vid", VISIT),
    "remind_consultation": ("cid", CONSULTATION),
    "remind_meeting": ("cid", CONSULTATION),
    "remind_hire": ("hid", HIRE),
    "remind_agreement_to_send": ("hid", HIRE),
    "remind_agreement": ("aid", AGREEMENT),
    "remind_visit": ("vid", VISIT),
    "remind_report": ("vid", VISIT),
    "drawing_asked": ("qid", DRAWING_REQUEST),
    "drawing_day": ("qid", DRAWING_REQUEST),
    "drawing_sent": ("gid", DRAWING),
    "drawing_changes": ("gid", DRAWING),
    "drawing_approved": ("gid", DRAWING),
    "remind_drawing": ("gid", DRAWING),
    "remind_drawing_request": ("qid", DRAWING_REQUEST),
    "remind_drawing_changes": ("gid", DRAWING),
}   # an account notice of the admin leads nowhere, so it has no Open
RECORDS = {   # kind of record: (its file, its ID there)
    CONSULTATION: ("consultations.csv", "consultation_id"),
    HIRE: ("hire_requests.csv", "request_id"),
    AGREEMENT: ("agreements.csv", "agreement_id"),
    VISIT: ("site_visits.csv", "visit_id"),
    DRAWING: ("drawings.csv", "drawing_id"),
    DRAWING_REQUEST: ("drawing_requests.csv", "request_id"),
}
STATE = {   # {id} the record, {a} the architect, {when} its day and time; a rejected visit's reason stands in its update
    "consultation_waits": {
        "english": "Consultation {id} with {a} on {when} is waiting for their answer.",
        "roman_urdu": "{a} ke saath consultation {id} ({when}): un ke jawab ka intezar hai.",
        "urdu_script": "{a} کے ساتھ مشاورت {id} ({when}): ان کے جواب کا انتظار ہے۔"},
    "consultation_expired": {
        "english": "{a} did not answer consultation {id} before {when}. Next: choose a new time here in the chat.",
        "roman_urdu": "{a} ne consultation {id} ka {when} tak jawab nahi diya. Agla qadam: yahan chat mein naya waqt chunein.",
        "urdu_script": "{a} نے مشاورت {id} کا {when} تک جواب نہیں دیا۔ اگلا مرحلہ: یہاں چیٹ میں نیا وقت چنیں۔"},
    "consultation_rejected": {
        "english": "{a} rejected consultation {id} on {when}. Next: choose another time or architect here in the chat.",
        "roman_urdu": "{a} ne consultation {id} ({when}) radd kar di. Agla qadam: yahan chat mein doosra waqt ya architect "
                      "chunein.",
        "urdu_script": "{a} نے مشاورت {id} ({when}) مسترد کر دی۔ اگلا مرحلہ: یہاں چیٹ میں دوسرا وقت یا آرکیٹیکٹ چنیں۔"},
    "meeting_ahead": {
        "english": "{a} accepted consultation {id} on {when}. Next: the meeting. After it, {a} confirms it, and you can send a "
                   "hire request.",
        "roman_urdu": "{a} ne consultation {id} ({when}) qabool kar li. Agla qadam: meeting. Us ke baad {a} tasdeeq karein ge, "
                      "phir aap hire request bhej sakte hain.",
        "urdu_script": "{a} نے مشاورت {id} ({when}) قبول کر لی۔ اگلا مرحلہ: ملاقات۔ اس کے بعد {a} تصدیق کریں گے، پھر آپ ہائر کی "
                       "درخواست بھیج سکتے ہیں۔"},
    "meeting_waits": {
        "english": "Your meeting with {a} ({id}) was on {when}. Next: {a} confirms it, and then you can send a hire request.",
        "roman_urdu": "{a} ke saath aap ki meeting ({id}) {when} ko thi. Agla qadam: {a} is ki tasdeeq karein ge, phir aap hire "
                      "request bhej sakte hain.",
        "urdu_script": "{a} کے ساتھ آپ کی ملاقات ({id}) {when} کو تھی۔ اگلا مرحلہ: {a} اس کی تصدیق کریں گے، پھر آپ ہائر کی درخواست "
                       "بھیج سکتے ہیں۔"},
    "meeting_confirmed": {
        "english": "{a} confirmed your meeting ({id}). Next: send the hire request, just ask me here in the chat.",
        "roman_urdu": "{a} ne aap ki meeting ({id}) ki tasdeeq kar di. Agla qadam: hire request bhejein, yahan chat mein mujh se "
                      "kahein.",
        "urdu_script": "{a} نے آپ کی ملاقات ({id}) کی تصدیق کر دی۔ اگلا مرحلہ: ہائر کی درخواست بھیجیں، یہاں چیٹ میں مجھ سے کہیں۔"},
    "hire_waits": {
        "english": "Hire request {id} to {a} is waiting for their answer.",
        "roman_urdu": "{a} ko bheji gayi hire request {id}: un ke jawab ka intezar hai.",
        "urdu_script": "{a} کو بھیجی گئی ہائر کی درخواست {id}: ان کے جواب کا انتظار ہے۔"},
    "hire_rejected": {
        "english": "{a} rejected hire request {id}. Next: send a new one or choose another architect here in the chat.",
        "roman_urdu": "{a} ne hire request {id} radd kar di. Agla qadam: yahan chat mein nayi bhejein ya doosra architect "
                      "chunein.",
        "urdu_script": "{a} نے ہائر کی درخواست {id} مسترد کر دی۔ اگلا مرحلہ: یہاں چیٹ میں نئی بھیجیں یا دوسرا آرکیٹیکٹ چنیں۔"},
    "hire_accepted": {
        "english": "{a} accepted hire request {id}. Next: {a} sends the agreement, then you accept or reject it.",
        "roman_urdu": "{a} ne hire request {id} qabool kar li. Agla qadam: {a} agreement bhejein ge, phir aap qabool ya radd "
                      "karein.",
        "urdu_script": "{a} نے ہائر کی درخواست {id} قبول کر لی۔ اگلا مرحلہ: {a} معاہدہ بھیجیں گے، پھر آپ قبول یا مسترد کریں۔"},
    "agreement_waits": {
        "english": "Agreement {id} from {a} waits for your decision: final cost {cost} PKR, timeline {timeline}. Next: read the "
                   "PDF below, then accept or reject it.",
        "roman_urdu": "{a} ke agreement {id} ko aap ke faislay ka intezar hai: final cost {cost} PKR, muddat {timeline}. Agla "
                      "qadam: neeche PDF parhein, phir qabool ya radd karein.",
        "urdu_script": "{a} کے معاہدے {id} کو آپ کے فیصلے کا انتظار ہے: حتمی لاگت {cost} روپے، مدت {timeline}۔ اگلا مرحلہ: نیچے PDF "
                       "پڑھیں، پھر قبول یا مسترد کریں۔"},
    "agreement_accepted": {
        "english": "You accepted agreement {id} from {a}. Next: ask me here in the chat when you want a site visit.",
        "roman_urdu": "Aap ne {a} ka agreement {id} qabool kar liya. Agla qadam: site visit chahiye to yahan chat mein mujh se "
                      "kahein.",
        "urdu_script": "آپ نے {a} کا معاہدہ {id} قبول کر لیا۔ اگلا مرحلہ: سائٹ وزٹ چاہیے تو یہاں چیٹ میں مجھ سے کہیں۔"},
    "agreement_rejected": {
        "english": "You rejected agreement {id} from {a}. Next: {a} can send you a new one.",
        "roman_urdu": "Aap ne {a} ka agreement {id} radd kar diya. Agla qadam: {a} naya agreement bhej sakte hain.",
        "urdu_script": "آپ نے {a} کا معاہدہ {id} مسترد کر دیا۔ اگلا مرحلہ: {a} نیا معاہدہ بھیج سکتے ہیں۔"},
    "visit_waits": {
        "english": "Site visit {id} with {a} on {when} is waiting for their answer.",
        "roman_urdu": "{a} ke saath site visit {id} ({when}): un ke jawab ka intezar hai.",
        "urdu_script": "{a} کے ساتھ سائٹ وزٹ {id} ({when}): ان کے جواب کا انتظار ہے۔"},
    "visit_expired": {
        "english": "{a} did not answer site visit {id} before {when}. Next: ask me here in the chat for a new time.",
        "roman_urdu": "{a} ne site visit {id} ka {when} tak jawab nahi diya. Agla qadam: yahan chat mein naye waqt ke liye "
                      "kahein.",
        "urdu_script": "{a} نے سائٹ وزٹ {id} کا {when} تک جواب نہیں دیا۔ اگلا مرحلہ: یہاں چیٹ میں نئے وقت کے لیے کہیں۔"},
    "visit_rejected": {
        "english": "{a} rejected site visit {id} on {when}. Next: ask me here in the chat for another time.",
        "roman_urdu": "{a} ne site visit {id} ({when}) radd kar di. Agla qadam: yahan chat mein doosre waqt ke liye kahein.",
        "urdu_script": "{a} نے سائٹ وزٹ {id} ({when}) مسترد کر دی۔ اگلا مرحلہ: یہاں چیٹ میں دوسرے وقت کے لیے کہیں۔"},
    "visit_suggested": {
        "english": "{a} suggests {when} for your site visit {id}, instead of {old}. Next: accept this time, give another date or cancel the request, "
                   "here below.",
        "roman_urdu": "{a} ne aap ki site visit {id} ke liye {when} ka waqt diya hai ({old} ke bajaye). Agla qadam: yahan neeche yeh waqt qabool "
                      "karein, koi aur tareekh dein ya request cancel karein.",
        "urdu_script": "{a} نے آپ کی سائٹ وزٹ {id} کے لیے {when} کا وقت دیا ہے ({old} کے بجائے)۔ اگلا مرحلہ: یہاں نیچے یہ وقت قبول کریں، کوئی اور "
                       "تاریخ دیں یا درخواست منسوخ کریں۔"},
    "visit_suggestion_passed": {
        "english": "{a} suggested {when} for your site visit {id}, and that time has passed. Next: give another date or cancel the request, here "
                   "below.",
        "roman_urdu": "{a} ne aap ki site visit {id} ke liye {when} ka waqt diya tha, aur woh waqt guzar chuka hai. Agla qadam: yahan neeche koi aur "
                      "tareekh dein ya request cancel karein.",
        "urdu_script": "{a} نے آپ کی سائٹ وزٹ {id} کے لیے {when} کا وقت دیا تھا، اور وہ وقت گزر چکا ہے۔ اگلا مرحلہ: یہاں نیچے کوئی اور تاریخ دیں یا "
                       "درخواست منسوخ کریں۔"},
    "visit_cancelled": {
        "english": "You cancelled the request for site visit {id} with {a}. Next: ask me here in the chat when you want a new visit.",
        "roman_urdu": "Aap ne {a} ke saath site visit {id} ki request cancel kar di. Agla qadam: naya visit chahiye to yahan chat mein kahein.",
        "urdu_script": "آپ نے {a} کے ساتھ سائٹ وزٹ {id} کی درخواست منسوخ کر دی۔ اگلا مرحلہ: نیا وزٹ چاہیے تو یہاں چیٹ میں کہیں۔"},
    "visit_ahead": {
        "english": "{a} approved site visit {id} on {when}. Next: the visit. After it, {a} sends you the report.",
        "roman_urdu": "{a} ne site visit {id} ({when}) manzoor kar li. Agla qadam: visit. Us ke baad {a} aap ko report bhejein "
                      "ge.",
        "urdu_script": "{a} نے سائٹ وزٹ {id} ({when}) منظور کر لی۔ اگلا مرحلہ: وزٹ۔ اس کے بعد {a} آپ کو رپورٹ بھیجیں گے۔"},
    "report_waits": {
        "english": "Site visit {id} with {a} was on {when}. Next: {a} sends you the report.",
        "roman_urdu": "{a} ke saath site visit {id} {when} ko thi. Agla qadam: {a} aap ko report bhejein ge.",
        "urdu_script": "{a} کے ساتھ سائٹ وزٹ {id} {when} کو تھی۔ اگلا مرحلہ: {a} آپ کو رپورٹ بھیجیں گے۔"},
    "report_ready": {
        "english": "The report of your site visit with {a} on {day} is ready, its PDF is below.{todo} When you want a new visit, ask me here in the chat.",
        "roman_urdu": "{a} ke saath {day} ki site visit ki report tayyar hai, PDF neeche hai.{todo} Naye visit ke liye yahan chat mein kahein.",
        "urdu_script": "{a} کے ساتھ {day} کی سائٹ وزٹ کی رپورٹ تیار ہے، PDF نیچے ہے۔{todo} نئے وزٹ کے لیے یہاں چیٹ میں کہیں۔"},
    "new_time_waits": {   # new_time.py: {id} is a consultation or a site visit, {new} the time they asked for
        "english": "You asked {a} for another time for {id}: {new}. Next: {a} answers. Until then it stays on {when}.",
        "roman_urdu": "Aap ne {a} se {id} ke liye doosra waqt maanga hai: {new}. Agla qadam: {a} jawab dein ge. Tab tak yeh {when} ko hi hai.",
        "urdu_script": "آپ نے {a} سے {id} کے لیے دوسرا وقت مانگا ہے: {new}۔ اگلا مرحلہ: {a} جواب دیں گے۔ تب تک یہ {when} کو ہی ہے۔"},
    "new_time_waits_late": {   # the old time went by before the answer: it stays no longer
        "english": "You asked {a} for another time for {id}: {new}. Next: {a} answers. The old time, {when}, has passed.",
        "roman_urdu": "Aap ne {a} se {id} ke liye doosra waqt maanga hai: {new}. Agla qadam: {a} jawab dein ge. Purana waqt, {when}, guzar chuka hai.",
        "urdu_script": "آپ نے {a} سے {id} کے لیے دوسرا وقت مانگا ہے: {new}۔ اگلا مرحلہ: {a} جواب دیں گے۔ پرانا وقت، {when}، گزر چکا ہے۔"},
    "gone": {
        "english": "This cannot be shown now: it is not in your records, or the file cannot be read. Please try again in a moment.",
        "roman_urdu": "Yeh abhi dikhaya nahi ja sakta: yeh aap ke records mein nahi hai, ya file parhi nahi ja sakti. Thori der "
                      "baad dobara koshish karein.",
        "urdu_script": "یہ ابھی دکھایا نہیں جا سکتا: یہ آپ کے ریکارڈ میں نہیں ہے، یا فائل پڑھی نہیں جا سکتی۔ تھوڑی دیر بعد دوبارہ "
                       "کوشش کریں۔"},
}


TO_DO = {"english": " What to do next, in the words of {a}: \"{todo}.\"", "roman_urdu": " Ab kya karna hai, {a} ke alfaz mein: \"{todo}.\"",
         "urdu_script": " اب کیا کرنا ہے، {a} کے الفاظ میں: \"{todo}۔\""}


# ---------- which record ----------
def place(line: dict) -> tuple[str, str] | None:
    """(the kind of record, its ID) an update leads to, or None: an account notice, or an old line that holds no ID."""
    key, kind = LEADS_TO.get(line.get("event"), ("", ""))
    record_id = str(updates.values_of(line).get(key) or "")
    kind = kind or {"C": CONSULTATION, "V": VISIT}.get(record_id[:1], "")
    return (kind, record_id) if kind and updates.RECORD_ID.fullmatch(record_id) else None


def line_of(me, notification_id: str) -> dict | None:
    """This person's own update with this number. Another person's update is never found."""
    return next((line for line in updates.feed(me) if line["notification_id"] == notification_id), None)


def _record(me, kind: str, record_id: str) -> dict | None:
    """The record, only when it belongs to this person."""
    name, key = RECORDS[kind]
    owner = "homeowner_id" if me.role == "homeowner" else "architect_id"
    return next((r for r in tools.read_rows(name) if r.get(key) == record_id and me.id and r.get(owner) == me.id), None)


def drawing_of(me, kind: str, record_id: str) -> tuple[str, str] | None:
    """(the project, the drawing or '') when an update leads to the Drawings page or tab, else None. Only a record of this person."""
    if kind not in (DRAWING, DRAWING_REQUEST):
        return None
    row = _record(me, kind, record_id) or {}
    return row.get("project_id", ""), row.get("drawing_id", "")


# ---------- the homeowner ----------
def _request(me, kind: str, record_id: str) -> tuple[str, str]:
    """(the step, the ID) of the request behind this person's record, or ('', ''): an agreement comes from its hire request."""
    if kind == AGREEMENT:
        kind, record_id = HIRE, (_record(me, kind, record_id) or {}).get("hire_request_id", "")
    step = next((step for step, (name, _) in once_only.RECORDS.items() if name == RECORDS[kind][0]), "")
    return (step, record_id) if record_id and _record(me, kind, record_id) else ("", "")


def chat_label(me, kind: str, record_id: str) -> str:
    """The label of the chat of the request behind this record, or '': the chat in which it was made, or the one that Open had to
    start for it (keep_chat)."""
    try:
        step, request_id = _request(me, kind, record_id)
        return once_only.chat_of(step, request_id) if step else ""
    except OSError:
        return ""


def keep_chat(me, kind: str, record_id: str, chat: str) -> None:
    """Open had to start this chat: every later Open of the same request leads back to it, also after a new login."""
    try:
        step, request_id = _request(me, kind, record_id)
        if step:
            once_only.set_chat(step, request_id, chat)
    except OSError:
        pass   # the record is shown all the same


def for_homeowner(me, kind: str, record_id: str, language: str = "english") -> dict:
    """{"text": the state of the record and the next step, "events": what the tool gave when it has a PDF or buttons}."""
    language = language if language in updates.LANGUAGES else "english"
    made = None
    try:
        with accounts.acting(me):
            row = _record(me, kind, record_id)
            made = _SHOW[kind](me, row, language) if row else None
    except (OSError, KeyError, ValueError):
        pass   # a file or a value that cannot be read
    except mcp_link.ServerDown as down:
        error_path.record(error_path.classify(down), f"Open: {down}", "The person was asked to try again in a moment.", saved=False,
                          details=error_path.details_of(down))
    return made or {"text": STATE["gone"][language], "events": []}


def _said(state: str, language: str, row: dict, record_id: str, events: list | None = None, **values) -> dict:
    when = f"{row.get('date', '')}{' at ' if language == 'english' else ', '}{row.get('time', '')}"   # the screen says it in words
    return {"text": STATE[state][language].format(id=record_id, a=row["architect"], when=when, **values), "events": events or []}


def _wish(kind: str, row: dict, record_id: str, language: str) -> dict | None:
    """The homeowner asked for another time, and that waits for the architect (new_time.py)."""
    wish = new_time.of(kind, record_id)
    if not wish:
        return None
    return _said("new_time_waits_late" if new_time.late(wish) else "new_time_waits", language, row, record_id,
                 new=f"{wish['to_date']}{' at ' if language == 'english' else ', '}{wish['to_time']}")


def _consultation(me, row: dict, language: str) -> dict:
    cid, passed = row["consultation_id"], tools.time_passed(row["date"], row["time"])
    meeting = tools.confirmation_of(row, tools.read_rows("meeting_confirmations.csv"))
    if meeting:   # the hire request that followed it is where this stands now
        hires = [h for h in tools.rows_of("hire_requests.csv", me) if h.get("meeting_confirmation_id") == meeting["confirmation_id"]]
        return _hire(me, hires[-1], language) if hires else _said("meeting_confirmed", language, row, cid)
    if waits := _wish(new_time.MEETING, row, cid, language):
        return waits
    state = {"pending": "consultation_expired" if passed else "consultation_waits", "rejected": "consultation_rejected"}.get(
        row["status"], "meeting_waits" if passed else "meeting_ahead")
    return _said(state, language, row, cid)


def _hire(me, row: dict, language: str) -> dict:
    agreements = [a for a in tools.rows_of("agreements.csv", me) if a.get("hire_request_id") == row["request_id"]]
    if row["status"] == "accepted" and agreements:   # the next step is there already
        return _agreement(me, agreements[-1], language)
    return _said({"pending": "hire_waits", "rejected": "hire_rejected"}.get(row["status"], "hire_accepted"), language, row,
                 row["request_id"])


def _agreement(me, row: dict, language: str) -> dict | None:
    if row["status"] != "sent":
        return _said(f"agreement_{row['status']}", language, row, row["agreement_id"])
    args = {"architect": row["architect"]}
    result = mcp_link.run_step("hiring_show_agreement", args)   # as in the chat: the architect sees that it was opened
    view = result.get("agreement") if result.get("ok") else None
    if not isinstance(view, dict) or view.get("final_cost_pkr") is None:
        return None
    timeline = (reply_rules._timeline(view["timeline"], language, dict.fromkeys(updates.LANGUAGES, "{t}")) or view["timeline"])
    return _said("agreement_waits", language, row, view["agreement_id"], cost=f"{view['final_cost_pkr']:,}", timeline=timeline,
                 events=[{"name": "hiring_show_agreement", "args": args, "result": result}])


def _visit(me, row: dict, language: str) -> dict | None:
    vid = row["visit_id"]
    report = next((r for r in tools.read_rows("site_visit_reports.csv") if r.get("visit_id") == vid), None)
    if report:
        args = {"architect": row["architect"]}
        result = mcp_link.run_step("site_visit_list", args)
        mine = [v for v in result.get("visits") or [] if isinstance(v.get("report"), dict)
                and v["report"].get("report_id") == report["report_id"]]
        # only the day: the architect says on which one they were there, not at what time (30 December 2026)
        todo = TO_DO[language].format(a=row["architect"], todo=report["next_steps"].rstrip(" .۔")) if report.get("next_steps") else ""
        return _said("report_ready", language, row, vid, day=row["date"], todo=todo, events=[
            {"name": "site_visit_list", "args": args, "result": dict(result, visits=mine)}]) if mine else None
    if row["status"] == "pending":
        return _said("visit_expired" if architect.visit_passed(row) else "visit_waits", language, row, vid)
    if row["status"] == "suggested":   # its buttons stand under the line (visit_time_ui.py)
        args = {"architect": row["architect"]}
        result = mcp_link.run_step("site_visit_list", args)
        mine = [v for v in result.get("visits") or [] if v.get("visit_id") == vid]
        told = visit_time.view(row)
        old = f"{told['asked_date']}{' at ' if language == 'english' else ', '}{told['asked_time']}"
        return _said("visit_suggestion_passed" if tools.time_passed(row["date"], row["time"]) else "visit_suggested", language, row, vid, old=old,
                     events=[{"name": "site_visit_list", "args": args, "result": dict(result, visits=mine)}]) if mine else None
    if row["status"] in ("rejected", "cancelled"):
        return _said(f"visit_{row['status']}", language, row, vid)
    if waits := _wish(new_time.VISIT, row, vid, language):
        return waits
    return _said("report_waits" if tools.time_passed(row["date"], row["time"]) else "visit_ahead", language, row, vid)


def _drawing(me, row: dict, language: str) -> dict | None:
    """The state of a drawing, or of a request for one, in the assistant's own words. (On the page Open leads to the Drawings page.)"""
    args = {"architect": row["architect"], **({"stage": int(row["stage"]), "version": int(row["version"])} if "version" in row else {})}
    event = {"name": "site_visit_drawings", "args": args, "result": mcp_link.run_step("site_visit_drawings", args)}
    said = drawing_words.line(event, language)
    return {"text": said, "events": [event]} if said else None


_SHOW = {CONSULTATION: _consultation, HIRE: _hire, AGREEMENT: _agreement, VISIT: _visit, DRAWING: _drawing, DRAWING_REQUEST: _drawing}


# ---------- the architect ----------
def for_architect(me, kind: str, record_id: str) -> tuple[list[str], str]:
    """(the IDs to look for in the sections of the page, one line for a record that waits in none of them), or ([], "") for a
    record that is not theirs."""
    row = _record(me, kind, record_id) if kind in RECORDS else None
    if row is None:
        return [], ""
    who, status = row["homeowner_name"], row["status"]
    if kind == DRAWING_REQUEST:
        return [record_id], f"{who} asked for the drawing of stage {row['stage']}, {drawings.stage_name(row['stage'])}."
    if kind == DRAWING:
        return [record_id], f"{row['title']}, version {row['version']}: " + {
            drawings.WAITING: f"it waits for the answer of {who}.", drawings.CHANGES: f"{who} asked for changes."}.get(status, f"{who} approved it.")
    if kind == AGREEMENT:   # after a rejection its hire request waits for a new agreement
        return [record_id, row.get("hire_request_id", "")], {
            "sent": f"Agreement {record_id} waits for the decision of {who}.",
            "accepted": f"{who} accepted agreement {record_id}."}.get(status, f"{who} rejected agreement {record_id}.")
    if kind in (CONSULTATION, VISIT) and (wish := new_time.of(new_time.MEETING if kind == CONSULTATION else new_time.VISIT, record_id)):   # 31 December 2026
        return [record_id], f"{who} asks for another time for {kind} {record_id}: {wish['to_date']} at {wish['to_time']}."
    if kind == VISIT and status == "suggested":   # 27 December 2026
        return [record_id], f"You suggested {row['date']} at {row['time']} for site visit {record_id}. It waits for the answer of {who}."
    if status == "cancelled":
        return [record_id], f"{who} cancelled the request for site visit {record_id}."
    if status == "rejected":
        return [record_id], f"You rejected {kind} {record_id} of {who}."
    if kind == HIRE:
        sent = [a for a in tools.read_rows("agreements.csv") if a.get("hire_request_id") == record_id and a.get("architect_id") == me.id]
        return [record_id], (f"You accepted hire request {record_id} of {who}. "
                             + (for_architect(me, AGREEMENT, sent[-1]["agreement_id"])[1] if sent else "")).strip()
    if kind == CONSULTATION:
        return [record_id], f"You confirmed the meeting of consultation {record_id} with {who}."
    if any(r.get("visit_id") == record_id for r in tools.read_rows("site_visit_reports.csv")):
        return [record_id], f"You sent the report of site visit {record_id} to {who}."
    last = visit_time.last_change(row)
    if last.get("by") == "homeowner" and not last["to_date"]:   # they accepted the time this architect suggested
        return [record_id], (f"{who} accepted your time for site visit {record_id}: {row['date']} at {row['time']}. "
                             "When you have been there, write the report of the visit.")
    return [record_id], f"You approved site visit {record_id} of {who}. When you have been there, write the report of the visit."
