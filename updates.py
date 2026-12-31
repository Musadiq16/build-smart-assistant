# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Phase 9b-2 (item 5): notices between a homeowner and an architect, in both directions. No Streamlit here, no Gemini.

Every action between the two that changes a record writes TWO lines in notifications.csv, in the data lock:
  "new"  for the other person (unread, no toast yet), and
  "done" for the person who acted (already read, no toast): the same record on both sides.
The texts are written by this code, in the three languages of the app's fixed texts; a line stores only the event and its
values (names, dates, ids), and the text is made when it is shown. Gemini never writes a notice, and never reads one: with
a new message it only gets the short line of news_since (fixed words, a record ID and the architect's name).
Each person reads only the lines with their own account id (to_role and to_id); only the admin tab reads all of them.

    emit("agreement_sent", row, aid="A004", fee="900,000", timeline="4 months")      row: the record (names and ids)
    feed(identity, limit)  unread(identity)  mark_all_read(identity)
    waiting_toasts(identity)  mark_toasted(identity, ids)  silence_waiting(identity)
    news_since(identity, mark)                               what changed after notice number `mark`, for Gemini

A notice is marked read by mark_all_read (the one button), by its Open (mark_read), and when its person acts on the item it is
about (ANSWERS).
A toast is shown once per notice: toasted_at is saved only after the screen has had it (updates_ui.toast_new).
"""
import json
import re
from types import SimpleNamespace

LANGUAGES = ("english", "roman_urdu", "urdu_script")

# event: (who acts, {direction: {language: text}}). {h} the homeowner, {a} the architect; the other values are named below.
EVENTS = {
    "consultation_booked": ("homeowner", {
        "new": {"english": "{h} asked for a consultation with you on {when} ({cid}). Please accept or reject it.",
                "roman_urdu": "{h} ne {when} ke liye aap se consultation ki request ki hai ({cid}). Barah-e-karam isay "
                              "qabool ya radd karein.",
                "urdu_script": "{h} نے {when} کے لیے آپ سے مشاورت کی درخواست کی ہے ({cid})۔ براہ کرم اسے قبول یا مسترد کریں۔"},
        "done": {"english": "You asked {a} for a consultation on {when} ({cid}). It is waiting for their answer.",
                 "roman_urdu": "Aap ne {a} se {when} ke liye consultation ki request ki ({cid}). Ab un ke jawab ka "
                               "intezar hai.",
                 "urdu_script": "آپ نے {a} سے {when} کے لیے مشاورت کی درخواست کی ({cid})۔ اب ان کے جواب کا انتظار ہے۔"}}),
    "consultation_accepted": ("architect", {
        "new": {"english": "{a} accepted your consultation on {when}.",
                "roman_urdu": "{a} ne aap ki {when} wali consultation qabool kar li.",
                "urdu_script": "{a} نے آپ کی {when} والی مشاورت قبول کر لی۔"},
        "done": {"english": "You accepted {h}'s consultation on {when} ({cid}).",
                 "roman_urdu": "Aap ne {h} ki {when} wali consultation qabool ki ({cid}).",
                 "urdu_script": "آپ نے {h} کی {when} والی مشاورت قبول کی ({cid})۔"}}),
    "consultation_rejected": ("architect", {
        "new": {"english": "{a} rejected your consultation on {when}.",
                "roman_urdu": "{a} ne aap ki {when} wali consultation radd kar di.",
                "urdu_script": "{a} نے آپ کی {when} والی مشاورت مسترد کر دی۔"},
        "done": {"english": "You rejected {h}'s consultation on {when} ({cid}).",
                 "roman_urdu": "Aap ne {h} ki {when} wali consultation radd ki ({cid}).",
                 "urdu_script": "آپ نے {h} کی {when} والی مشاورت مسترد کی ({cid})۔"}}),
    # class of 24 December 2026: the homeowner said in the chat that the meeting was held (meeting_held.py)
    "meeting_ask": ("homeowner", {
        "new": {"english": "{h} says that your meeting on {when} ({cid}) was held, and asks you to confirm it. Please press "
                           "Meeting held if it took place.",
                "roman_urdu": "{h} ke mutabiq {when} wali meeting ({cid}) ho chuki hai, aur woh aap ki tasdeeq chahte hain. Agar "
                              "meeting hui thi to barah-e-karam Meeting held dabayein.",
                "urdu_script": "{h} کے مطابق {when} والی ملاقات ({cid}) ہو چکی ہے، اور وہ آپ کی تصدیق چاہتے ہیں۔ اگر ملاقات ہوئی تھی "
                               "تو براہ کرم Meeting held دبائیں۔"},
        "done": {"english": "You asked {a} to confirm that your meeting on {when} ({cid}) was held. It is waiting for their answer.",
                 "roman_urdu": "Aap ne {a} se {when} wali meeting ({cid}) ki tasdeeq maangi. Ab un ke jawab ka intezar hai.",
                 "urdu_script": "آپ نے {a} سے {when} والی ملاقات ({cid}) کی تصدیق مانگی۔ اب ان کے جواب کا انتظار ہے۔"}}),
    "meeting_held": ("architect", {
        "new": {"english": "{a} confirmed that your consultation meeting took place. You can now send a hire request.",
                "roman_urdu": "{a} ne tasdeeq ki ke aap ki consultation meeting ho chuki hai. Ab aap hire request bhej "
                              "sakte hain.",
                "urdu_script": "{a} نے تصدیق کی کہ آپ کی مشاورتی ملاقات ہو چکی ہے۔ اب آپ ہائر کی درخواست بھیج سکتے ہیں۔"},
        "done": {"english": "You confirmed that the meeting with {h} took place ({cid}).",
                 "roman_urdu": "Aap ne tasdeeq ki ke {h} ke saath meeting ho chuki hai ({cid}).",
                 "urdu_script": "آپ نے تصدیق کی کہ {h} کے ساتھ ملاقات ہو چکی ہے ({cid})۔"}}),
    "hire_sent": ("homeowner", {
        "new": {"english": "{h} sent you a hire request {hid} for a project in {city}: {note}",
                "roman_urdu": "{h} ne aap ko {city} mein project ke liye hire request {hid} bheji hai: {note}",
                "urdu_script": "{h} نے آپ کو {city} میں پروجیکٹ کے لیے ہائر کی درخواست {hid} بھیجی ہے: {note}"},
        "done": {"english": "You sent a hire request {hid} to {a} for a project in {city}.",
                 "roman_urdu": "Aap ne {a} ko {city} mein project ke liye hire request {hid} bheji.",
                 "urdu_script": "آپ نے {a} کو {city} میں پروجیکٹ کے لیے ہائر کی درخواست {hid} بھیجی۔"}}),
    "hire_accepted": ("architect", {
        "new": {"english": "{a} accepted your hire request. The agreement comes next.",
                "roman_urdu": "{a} ne aap ki hire request qabool kar li. Agla qadam agreement hai.",
                "urdu_script": "{a} نے آپ کی ہائر کی درخواست قبول کر لی۔ اگلا مرحلہ معاہدہ ہے۔"},
        "done": {"english": "You accepted {h}'s hire request {hid}. Next: send the agreement.",
                 "roman_urdu": "Aap ne {h} ki hire request {hid} qabool ki. Agla qadam: agreement bhejein.",
                 "urdu_script": "آپ نے {h} کی ہائر کی درخواست {hid} قبول کی۔ اگلا مرحلہ: معاہدہ بھیجیں۔"}}),
    "hire_rejected": ("architect", {
        "new": {"english": "{a} rejected your hire request.",
                "roman_urdu": "{a} ne aap ki hire request radd kar di.",
                "urdu_script": "{a} نے آپ کی ہائر کی درخواست مسترد کر دی۔"},
        "done": {"english": "You rejected {h}'s hire request {hid}.",
                 "roman_urdu": "Aap ne {h} ki hire request {hid} radd ki.",
                 "urdu_script": "آپ نے {h} کی ہائر کی درخواست {hid} مسترد کی۔"}}),
    "agreement_sent": ("architect", {
        "new": {"english": "{a} sent you agreement {aid}: final cost {fee} PKR, timeline {timeline}. Read it, then "
                           "accept or reject it.",
                "roman_urdu": "{a} ne aap ko agreement {aid} bheja hai: final cost {fee} PKR, muddat {timeline}. Isay "
                              "parhein, phir qabool ya radd karein.",
                "urdu_script": "{a} نے آپ کو معاہدہ {aid} بھیجا ہے: حتمی لاگت {fee} روپے، مدت {timeline}۔ اسے پڑھیں، پھر "
                               "قبول یا مسترد کریں۔"},
        "done": {"english": "You sent agreement {aid} to {h}: final cost {fee} PKR, timeline {timeline}.",
                 "roman_urdu": "Aap ne {h} ko agreement {aid} bheja: final cost {fee} PKR, muddat {timeline}.",
                 "urdu_script": "آپ نے {h} کو معاہدہ {aid} بھیجا: حتمی لاگت {fee} روپے، مدت {timeline}۔"}}),
    "agreement_opened": ("homeowner", {
        "new": {"english": "{h} opened agreement {aid}.",
                "roman_urdu": "{h} ne agreement {aid} khola hai.",
                "urdu_script": "{h} نے معاہدہ {aid} کھولا ہے۔"},
        "done": {"english": "You opened agreement {aid} from {a}. Accept or reject it when you are ready.",
                 "roman_urdu": "Aap ne {a} ka agreement {aid} khola. Jab tayyar hon to qabool ya radd karein.",
                 "urdu_script": "آپ نے {a} کا معاہدہ {aid} کھولا۔ جب تیار ہوں تو قبول یا مسترد کریں۔"}}),
    "agreement_accepted": ("homeowner", {
        "new": {"english": "{h} accepted agreement {aid} and wants to continue the project with you. Project {pid} has "
                           "started.",
                "roman_urdu": "{h} ne agreement {aid} qabool kar liya aur project aap ke saath jari rakhne ka faisla kiya "
                              "hai. Project {pid} shuru ho gaya hai.",
                "urdu_script": "{h} نے معاہدہ {aid} قبول کر لیا اور پروجیکٹ آپ کے ساتھ جاری رکھنے کا فیصلہ کیا ہے۔ پروجیکٹ "
                               "{pid} شروع ہو گیا ہے۔"},
        "done": {"english": "You accepted agreement {aid} from {a}. Project {pid} has started.",
                 "roman_urdu": "Aap ne {a} ka agreement {aid} qabool kiya. Project {pid} shuru ho gaya hai.",
                 "urdu_script": "آپ نے {a} کا معاہدہ {aid} قبول کیا۔ پروجیکٹ {pid} شروع ہو گیا ہے۔"}}),
    "agreement_rejected": ("homeowner", {
        "new": {"english": "{h} does not want to continue with agreement {aid}{why_part}. You can send a new agreement.",
                "roman_urdu": "{h} ne agreement {aid} ke saath aage na barhne ka faisla kiya hai{why_part}. Naya agreement "
                              "bheja ja sakta hai.",
                "urdu_script": "{h} نے معاہدہ {aid} کے ساتھ آگے نہ بڑھنے کا فیصلہ کیا ہے{why_part}۔ نیا معاہدہ بھیجا جا سکتا ہے۔"},
        "done": {"english": "You rejected agreement {aid} from {a}.",
                 "roman_urdu": "Aap ne {a} ka agreement {aid} radd kiya.",
                 "urdu_script": "آپ نے {a} کا معاہدہ {aid} مسترد کیا۔"}}),
    "visit_requested": ("homeowner", {
        "new": {"english": "{h} requested a site visit on {when} for {hours} {hour_word}: {purpose}",
                "roman_urdu": "{h} ne {when} ko {hours} ghante ke liye site visit maangi hai: {purpose}",
                "urdu_script": "{h} نے {when} کو {hours} {hour_word} کے لیے سائٹ وزٹ مانگی ہے: {purpose}"},
        "done": {"english": "You asked {a} for a site visit on {when} for {hours} {hour_word} ({vid}).",
                 "roman_urdu": "Aap ne {a} se {when} ko {hours} ghante ke liye site visit maangi ({vid}).",
                 "urdu_script": "آپ نے {a} سے {when} کو {hours} {hour_word} کے لیے سائٹ وزٹ مانگی ({vid})۔"}}),
    "visit_approved": ("architect", {
        "new": {"english": "{a} approved your site visit on {when}.",
                "roman_urdu": "{a} ne aap ki {when} wali site visit manzoor kar li.",
                "urdu_script": "{a} نے آپ کی {when} والی سائٹ وزٹ منظور کر لی۔"},
        "done": {"english": "You approved {h}'s site visit on {when} ({vid}).",
                 "roman_urdu": "Aap ne {h} ki {when} wali site visit manzoor ki ({vid}).",
                 "urdu_script": "آپ نے {h} کی {when} والی سائٹ وزٹ منظور کی ({vid})۔"}}),
    "visit_rejected": ("architect", {
        "new": {"english": "{a} rejected your site visit on {when}.{reason_part}",
                "roman_urdu": "{a} ne aap ki {when} wali site visit radd kar di.{reason_part}",
                "urdu_script": "{a} نے آپ کی {when} والی سائٹ وزٹ مسترد کر دی۔{reason_part}"},
        "done": {"english": "You rejected {h}'s site visit on {when} ({vid}).{reason_part}",
                 "roman_urdu": "Aap ne {h} ki {when} wali site visit radd ki ({vid}).{reason_part}",
                 "urdu_script": "آپ نے {h} کی {when} والی سائٹ وزٹ مسترد کی ({vid})۔{reason_part}"}}),
    "report_sent": ("architect", {
        "new": {"english": "{a} sent you the report of your site visit{day_part}.",
                "roman_urdu": "{a} ne aap ko{day_part} site visit ki report bhej di hai.",
                "urdu_script": "{a} نے آپ کو{day_part} سائٹ وزٹ کی رپورٹ بھیج دی ہے۔"},
        "done": {"english": "You sent site visit report {rid} to {h} ({vid}).",
                 "roman_urdu": "Aap ne {h} ko site visit report {rid} bheji ({vid}).",
                 "urdu_script": "آپ نے {h} کو سائٹ وزٹ رپورٹ {rid} بھیجی ({vid})۔"}}),
}
# 27 December 2026: another time for a site visit (visit_time.py). when: the time that is talked about now, old: the one before.
EVENTS.update({
    "visit_suggested": ("architect", {
        "new": {"english": "{a} suggests another time for your site visit: {when}, instead of {old}.{note_part} Please accept it or give another date.",
                "roman_urdu": "{a} ne aap ki site visit ke liye doosra waqt diya hai: {when} ({old} ke bajaye).{note_part} Barah-e-karam qabool karein "
                              "ya koi aur tareekh dein.",
                "urdu_script": "{a} نے آپ کی سائٹ وزٹ کے لیے دوسرا وقت دیا ہے: {when} ({old} کے بجائے)۔{note_part} براہ کرم قبول کریں یا کوئی اور تاریخ "
                               "دیں۔"},
        "done": {"english": "You suggested {when} to {h} for site visit {vid}.{note_part}",
                 "roman_urdu": "Aap ne {h} ko site visit {vid} ke liye {when} ka waqt diya.{note_part}",
                 "urdu_script": "آپ نے {h} کو سائٹ وزٹ {vid} کے لیے {when} کا وقت دیا۔{note_part}"}}),
    "visit_time_accepted": ("homeowner", {
        "new": {"english": "{h} accepted the time you suggested: site visit {vid} is on {when}.",
                "roman_urdu": "{h} ne aap ka diya hua waqt qabool kar liya: site visit {vid} {when} ko hai.",
                "urdu_script": "{h} نے آپ کا دیا ہوا وقت قبول کر لیا: سائٹ وزٹ {vid} {when} کو ہے۔"},
        "done": {"english": "You accepted the time {a} suggested: your site visit is on {when} ({vid}).",
                 "roman_urdu": "Aap ne {a} ka diya hua waqt qabool kiya: aap ki site visit {when} ko hai ({vid}).",
                 "urdu_script": "آپ نے {a} کا دیا ہوا وقت قبول کیا: آپ کی سائٹ وزٹ {when} کو ہے ({vid})۔"}}),
    "visit_new_date": ("homeowner", {
        "new": {"english": "{h} asks for another date for site visit {vid}: {when}, instead of {old}. Please answer it.",
                "roman_urdu": "{h} ne site visit {vid} ke liye nayi tareekh maangi hai: {when} ({old} ke bajaye). Barah-e-karam jawab dein.",
                "urdu_script": "{h} نے سائٹ وزٹ {vid} کے لیے نئی تاریخ مانگی ہے: {when} ({old} کے بجائے)۔ براہ کرم جواب دیں۔"},
        "done": {"english": "You asked {a} for another date for your site visit: {when} ({vid}).",
                 "roman_urdu": "Aap ne {a} se site visit ke liye nayi tareekh maangi: {when} ({vid}).",
                 "urdu_script": "آپ نے {a} سے سائٹ وزٹ کے لیے نئی تاریخ مانگی: {when} ({vid})۔"}}),
    "visit_cancelled": ("homeowner", {
        "new": {"english": "{h} cancelled the request for site visit {vid} ({when}).",
                "roman_urdu": "{h} ne site visit {vid} ki request cancel kar di ({when}).",
                "urdu_script": "{h} نے سائٹ وزٹ {vid} کی درخواست منسوخ کر دی ({when})۔"},
        "done": {"english": "You cancelled your site visit request with {a} ({vid}).",
                 "roman_urdu": "Aap ne {a} ke saath apni site visit request cancel ki ({vid}).",
                 "urdu_script": "آپ نے {a} کے ساتھ اپنی سائٹ وزٹ کی درخواست منسوخ کی ({vid})۔"}}),
})
# 31 December 2026: another time, asked by the homeowner (new_time.py). when: the new time, old: the one it has. {no}: the number of the meeting or visit.
def _new_time_words(what: str, key: str, name: dict) -> dict:
    """The five updates about a new time, the same words for a meeting and for a site visit. _late: the old time had gone by when it was written
    (its value late), so nothing "stays" on it any more. _last: the third wish, so no other one can follow (its value last)."""
    e, r, u, no = name["english"], name["roman_urdu"], name["urdu_script"], "{" + key + "}"
    return {
        f"{what}_time_asked": ("homeowner", {
            "new": {"english": f"{{h}} asks for another time for {e} {no}: {{when}}, instead of {{old}}. Please answer it. Until then the old time stays.",
                    "roman_urdu": f"{{h}} ne {r} {no} ke liye doosra waqt maanga hai: {{when}} ({{old}} ke bajaye). Barah-e-karam jawab dein. Tab tak purana "
                                  "waqt hi hai.",
                    "urdu_script": f"{{h}} نے {u} {no} کے لیے دوسرا وقت مانگا ہے: {{when}} ({{old}} کے بجائے)۔ براہ کرم جواب دیں۔ تب تک پرانا وقت ہی ہے۔"},
            "done": {"english": f"You asked {{a}} for another time for {e} {no}: {{when}}, instead of {{old}}.",
                     "roman_urdu": f"Aap ne {{a}} se {r} {no} ke liye doosra waqt maanga: {{when}} ({{old}} ke bajaye).",
                     "urdu_script": f"آپ نے {{a}} سے {u} {no} کے لیے دوسرا وقت مانگا: {{when}} ({{old}} کے بجائے)۔"}}),
        f"{what}_time_moved": ("homeowner", {
            "new": {"english": f"{{h}} changed the time of the request for {e} {no}: {{when}}, instead of {{old}}. Please answer it.",
                    "roman_urdu": f"{{h}} ne {r} {no} ki request ka waqt badal diya: {{when}} ({{old}} ke bajaye). Barah-e-karam jawab dein.",
                    "urdu_script": f"{{h}} نے {u} {no} کی درخواست کا وقت بدل دیا: {{when}} ({{old}} کے بجائے)۔ براہ کرم جواب دیں۔"},
            "done": {"english": f"You changed the time of your request for {e} {no} with {{a}}: {{when}}, instead of {{old}}.",
                     "roman_urdu": f"Aap ne {{a}} ke saath {r} {no} ki request ka waqt badla: {{when}} ({{old}} ke bajaye).",
                     "urdu_script": f"آپ نے {{a}} کے ساتھ {u} {no} کی درخواست کا وقت بدلا: {{when}} ({{old}} کے بجائے)۔"}}),
        f"{what}_time_agreed": ("architect", {
            "new": {"english": f"{{a}} agreed: your {e} {no} is on {{when}} now, instead of {{old}}.",
                    "roman_urdu": f"{{a}} ne haan kar di: aap ki {r} {no} ab {{when}} ko hai ({{old}} ke bajaye).",
                    "urdu_script": f"{{a}} نے ہاں کر دی: آپ کی {u} {no} اب {{when}} کو ہے ({{old}} کے بجائے)۔"},
            "done": {"english": f"You agreed to the new time: {e} {no} with {{h}} is on {{when}} now.",
                     "roman_urdu": f"Aap ne naya waqt qabool kiya: {{h}} ke saath {r} {no} ab {{when}} ko hai.",
                     "urdu_script": f"آپ نے نیا وقت قبول کیا: {{h}} کے ساتھ {u} {no} اب {{when}} کو ہے۔"}}),
        f"{what}_time_kept": ("architect", {
            "new": {"english": f"{{a}} is not free on {{when}}, so your {e} {no} stays on {{old}}. You can ask for another time.",
                    "roman_urdu": f"{{a}} {{when}} ko free nahi hain, is liye aap ki {r} {no} {{old}} ko hi hai. Aap koi aur waqt maang sakte hain.",
                    "urdu_script": f"{{a}} {{when}} کو فارغ نہیں ہیں، اس لیے آپ کی {u} {no} {{old}} کو ہی ہے۔ آپ کوئی اور وقت مانگ سکتے ہیں۔"},
            "done": {"english": f"You kept the old time: {e} {no} with {{h}} stays on {{old}}.",
                     "roman_urdu": f"Aap ne purana waqt rakha: {{h}} ke saath {r} {no} {{old}} ko hi hai.",
                     "urdu_script": f"آپ نے پرانا وقت رکھا: {{h}} کے ساتھ {u} {no} {{old}} کو ہی ہے۔"},
            "new_last": {"english": f"{{a}} is not free on {{when}}, so your {e} {no} stays on {{old}}. You asked three times, and that is used up.",
                         "roman_urdu": f"{{a}} {{when}} ko free nahi hain, is liye aap ki {r} {no} {{old}} ko hi hai. Aap teen dafa doosra waqt maang chuke hain, ab aur nahi maang sakte.",
                         "urdu_script": f"{{a}} {{when}} کو فارغ نہیں ہیں، اس لیے آپ کی {u} {no} {{old}} کو ہی ہے۔ آپ تین دفعہ دوسرا وقت مانگ چکے ہیں، اب اور نہیں مانگ سکتے۔"},
            "new_late": {"english": f"{{a}} is not free on {{when}}, and the old time of your {e} {no}, {{old}}, has passed. For a new {e}, tell me the day and the "
                                    "time in the chat.",
                         "roman_urdu": f"{{a}} {{when}} ko free nahi hain, aur aap ki {r} {no} ka purana waqt, {{old}}, guzar chuka hai. Nayi {r} ke liye chat mein "
                                       "din aur waqt batayein.",
                         "urdu_script": f"{{a}} {{when}} کو فارغ نہیں ہیں، اور آپ کی {u} {no} کا پرانا وقت، {{old}}، گزر چکا ہے۔ نئی {u} کے لیے چیٹ میں دن اور وقت "
                                        "بتائیں۔"},
            "done_late": {"english": f"You declined the new time {{when}} for {e} {no} with {{h}}. The old time, {{old}}, has passed.",
                          "roman_urdu": f"Aap ne {{h}} ke saath {r} {no} ka naya waqt {{when}} mana kiya. Purana waqt, {{old}}, guzar chuka hai.",
                          "urdu_script": f"آپ نے {{h}} کے ساتھ {u} {no} کا نیا وقت {{when}} منع کیا۔ پرانا وقت، {{old}}، گزر چکا ہے۔"}}),
        f"{what}_time_back": ("homeowner", {
            "new": {"english": f"{{h}} took back the wish for another time: {e} {no} stays on {{old}}.",
                    "roman_urdu": f"{{h}} ne doosre waqt ki darkhwast wapas le li: {r} {no} {{old}} ko hi hai.",
                    "urdu_script": f"{{h}} نے دوسرے وقت کی درخواست واپس لے لی: {u} {no} {{old}} کو ہی ہے۔"},
            "done": {"english": f"You took back your wish for another time: {e} {no} with {{a}} stays on {{old}}.",
                     "roman_urdu": f"Aap ne doosre waqt ki darkhwast wapas le li: {{a}} ke saath {r} {no} {{old}} ko hi hai.",
                     "urdu_script": f"آپ نے دوسرے وقت کی درخواست واپس لے لی: {{a}} کے ساتھ {u} {no} {{old}} کو ہی ہے۔"},
            "new_late": {"english": f"{{h}} took back the wish for another time for {e} {no}: {{when}}. The old time, {{old}}, has passed.",
                         "roman_urdu": f"{{h}} ne {r} {no} ke doosre waqt ki darkhwast wapas le li: {{when}}. Purana waqt, {{old}}, guzar chuka hai.",
                         "urdu_script": f"{{h}} نے {u} {no} کے دوسرے وقت کی درخواست واپس لے لی: {{when}}۔ پرانا وقت، {{old}}، گزر چکا ہے۔"},
            "done_late": {"english": f"You took back your wish for another time for {e} {no} with {{a}}: {{when}}. The old time, {{old}}, has passed.",
                          "roman_urdu": f"Aap ne {{a}} ke saath {r} {no} ke doosre waqt ki darkhwast wapas le li: {{when}}. Purana waqt, {{old}}, guzar chuka hai.",
                          "urdu_script": f"آپ نے {{a}} کے ساتھ {u} {no} کے دوسرے وقت کی درخواست واپس لے لی: {{when}}۔ پرانا وقت، {{old}}، گزر چکا ہے۔"}})}


EVENTS.update({**_new_time_words("meeting", "cid", {"english": "meeting", "roman_urdu": "meeting", "urdu_script": "ملاقات"}),
               **_new_time_words("visit", "vid", {"english": "site visit", "roman_urdu": "site visit", "urdu_script": "سائٹ وزٹ"})})
del EVENTS["visit_time_moved"]   # a visit request that waits moves in visit_time.py: visit_new_date
NOTE = {"english": " Their note: {note}", "roman_urdu": " Un ka note: {note}", "urdu_script": " ان کا نوٹ: {note}"}
# 27 December 2026: the architect's drawings (drawings.py). stage and version are numbers; stage_part, day_part and the words of a
# count are made in text(). words: what the homeowner wrote, on one line and without a phone or ID number.
EVENTS.update({
    "drawing_asked": ("homeowner", {
        "new": {"english": "{h} asks for the drawing of stage {stage}, {stage_name}: {words}",
                "roman_urdu": "{h} ko stage {stage}, {stage_name}, ki drawing chahiye: {words}",
                "urdu_script": "{h} کو مرحلہ {stage}، {stage_name}، کی ڈرائنگ چاہیے: {words}"},
        "done": {"english": "You asked {a} for the drawing of stage {stage}, {stage_name}.",
                 "roman_urdu": "Aap ne {a} se stage {stage}, {stage_name}, ki drawing maangi.",
                 "urdu_script": "آپ نے {a} سے مرحلہ {stage}، {stage_name}، کی ڈرائنگ مانگی۔"}}),
    "drawing_day": ("architect", {
        "new": {"english": "{a} sends you the drawing of stage {stage}, {stage_name}, by {when}.",
                "roman_urdu": "{a} aap ko stage {stage}, {stage_name}, ki drawing {when} tak bhejein ge.",
                "urdu_script": "{a} آپ کو مرحلہ {stage}، {stage_name}، کی ڈرائنگ {when} تک بھیجیں گے۔"},
        "done": {"english": "You told {h} that the drawing of stage {stage} comes by {when}.",
                 "roman_urdu": "Aap ne {h} ko bataya ke stage {stage} ki drawing {when} tak aaye gi.",
                 "urdu_script": "آپ نے {h} کو بتایا کہ مرحلہ {stage} کی ڈرائنگ {when} تک آئے گی۔"}}),
    "drawing_sent": ("architect", {
        "new": {"english": "{a} sent you a drawing: {title}, version {version}. Please look at it, then approve it or ask for changes.",
                "roman_urdu": "{a} ne aap ko drawing bheji hai: {title}, version {version}. Isay dekh kar approve karein ya tabdeeli "
                              "maangein.",
                "urdu_script": "{a} نے آپ کو ڈرائنگ بھیجی ہے: {title}، ورژن {version}۔ اسے دیکھ کر منظور کریں یا تبدیلی مانگیں۔"},
        "done": {"english": "You sent {h} a drawing: {title}, version {version}.",
                 "roman_urdu": "Aap ne {h} ko drawing bheji: {title}, version {version}.",
                 "urdu_script": "آپ نے {h} کو ڈرائنگ بھیجی: {title}، ورژن {version}۔"}}),
    "drawing_changes": ("homeowner", {
        "new": {"english": "{h} asks for {changes_words} in {title}, version {version}. Please answer them and send the next version.",
                "roman_urdu": "{h} ne {title}, version {version}, mein {changes_words} karne ko kaha hai. Barah-e-karam jawab dein aur agla "
                              "version bhejein.",
                "urdu_script": "{h} نے {title}، ورژن {version}، میں {changes_words} کرنے کو کہا ہے۔ براہ کرم جواب دیں اور اگلا ورژن بھیجیں۔"},
        "done": {"english": "You asked {a} for {changes_words} in {title}, version {version}.",
                 "roman_urdu": "Aap ne {a} ko {title}, version {version}, mein {changes_words} karne ko kaha.",
                 "urdu_script": "آپ نے {a} کو {title}، ورژن {version}، میں {changes_words} کرنے کو کہا۔"}}),
    "drawing_approved": ("homeowner", {
        "new": {"english": "{h} approved {title}, version {version}. Stage {stage}, {stage_name}, is done.{next_part}",
                "roman_urdu": "{h} ne {title}, version {version}, approve kar di. Stage {stage}, {stage_name}, mukammal hai.{next_part}",
                "urdu_script": "{h} نے {title}، ورژن {version}، منظور کر دی۔ مرحلہ {stage}، {stage_name}، مکمل ہے۔{next_part}"},
        "done": {"english": "You approved {title}, version {version}, of stage {stage}, {stage_name}.",
                 "roman_urdu": "Aap ne stage {stage}, {stage_name}, ki {title}, version {version}, approve ki.",
                 "urdu_script": "آپ نے مرحلہ {stage}، {stage_name}، کی {title}، ورژن {version}، منظور کی۔"}}),
})
CHANGES_WORDS = {"english": ("1 change", "{n} changes"), "roman_urdu": ("1 tabdeeli", "{n} tabdeeliyan"), "urdu_script": ("1 تبدیلی", "{n} تبدیلیاں")}
NEXT_STAGE = {"english": " You can send stage {n}, {name}, now.", "roman_urdu": " Ab aap stage {n}, {name}, bhej sakte hain.",
              "urdu_script": " اب آپ مرحلہ {n}، {name}، بھیج سکتے ہیں۔"}
# Phase 13c: what the admin does for a person. The admin is not a person of the app, so such an event writes only the "new"
# line for the person it is about (never a "done" line), and the admin's own record of it is the activity log. A line holds
# no password: it only says that one was set.
EVENTS.update({
    "admin_architect_added": ("admin", {
        "new": {"english": "The Build Smart admin added you to Build Smart. Your profile and your working hours are set. "
                           "Please check them.",
                "roman_urdu": "Build Smart admin ne aap ko Build Smart mein shamil kiya hai. Aap ka profile aur kaam ke "
                              "auqaat set hain. Barah-e-karam unhein check karein.",
                "urdu_script": "بلڈ سمارٹ کے ایڈمن نے آپ کو بلڈ سمارٹ میں شامل کیا ہے۔ آپ کا پروفائل اور کام کے اوقات مقرر ہیں۔ "
                               "براہ کرم انہیں دیکھ لیں۔"}}),
    # 27 December 2026: an architect who signed up (architect_signup.py)
    "signup_approved": ("admin", {
        "new": {"english": "Welcome to Build Smart. The team approved your profile, and homeowners can find you now. Under My "
                           "portfolio you can also list your projects, so that the chat can show them.",
                "roman_urdu": "Build Smart mein khush aamdeed. Team ne aap ka profile manzoor kar liya hai, aur ab homeowners aap "
                              "ko dhoond sakte hain. My portfolio mein aap apne projects bhi likh sakte hain, taake chat unhein "
                              "dikha sake.",
                "urdu_script": "بلڈ سمارٹ میں خوش آمدید۔ ٹیم نے آپ کا پروفائل منظور کر لیا ہے، اور اب گھر بنوانے والے آپ کو تلاش کر "
                               "سکتے ہیں۔ My portfolio میں آپ اپنے پروجیکٹ بھی لکھ سکتے ہیں، تاکہ چیٹ انہیں دکھا سکے۔"}}),
    "admin_login_set": ("admin", {
        "new": {"english": "The Build Smart admin set a new first password for your login. Please choose your own "
                           "password at your next login.",
                "roman_urdu": "Build Smart admin ne aap ke login ka naya pehla password set kiya hai. Agle login par "
                              "apna password chunein.",
                "urdu_script": "بلڈ سمارٹ کے ایڈمن نے آپ کے لاگ ان کا نیا پہلا پاس ورڈ مقرر کیا ہے۔ اگلے لاگ ان پر اپنا "
                               "پاس ورڈ چن لیں۔"}}),
    "admin_homeowner_reset": ("admin", {
        "new": {"english": "The Build Smart admin gave your account a temporary password. Please choose your own "
                           "password at your next login.",
                "roman_urdu": "Build Smart admin ne aap ke account ko aarzi password diya hai. Agle login par apna "
                              "password chunein.",
                "urdu_script": "بلڈ سمارٹ کے ایڈمن نے آپ کے اکاؤنٹ کو عارضی پاس ورڈ دیا ہے۔ اگلے لاگ ان پر اپنا پاس ورڈ "
                               "چن لیں۔"}}),
})
# Class of 24 December 2026: the admin reminds the person a late item waits for (reminders.py). since: the day it waits from.
# A line also keeps "at", the real time it was sent: one reminder for each item in 24 hours.
EVENTS.update({
    "remind_consultation": ("admin", {
        "new": {"english": "Reminder: {h}'s consultation request ({cid}) has been waiting for your answer since {since}. Please "
                           "accept or reject it.",
                "roman_urdu": "Yaad-dehani: {h} ki consultation request ({cid}) ko {since} se aap ke jawab ka intezar hai. "
                              "Barah-e-karam isay qabool ya radd karein.",
                "urdu_script": "یاد دہانی: {h} کی مشاورت کی درخواست ({cid}) کو {since} سے آپ کے جواب کا انتظار ہے۔ براہ کرم اسے "
                               "قبول یا مسترد کریں۔"}}),
    "remind_meeting": ("admin", {
        "new": {"english": "Reminder: your meeting with {h} ({cid}) was on {since}, and {h} is waiting for your confirmation. "
                           "Please press Meeting held if it took place.",
                "roman_urdu": "Yaad-dehani: {h} ke saath aap ki meeting ({cid}) {since} ko thi, aur {h} ko aap ki tasdeeq ka "
                              "intezar hai. Agar meeting hui thi to barah-e-karam Meeting held dabayein.",
                "urdu_script": "یاد دہانی: {h} کے ساتھ آپ کی ملاقات ({cid}) {since} کو تھی، اور {h} کو آپ کی تصدیق کا انتظار ہے۔ "
                               "اگر ملاقات ہوئی تھی تو براہ کرم Meeting held دبائیں۔"}}),
    "remind_hire": ("admin", {
        "new": {"english": "Reminder: {h}'s hire request {hid} has been waiting for your answer since {since}. Please accept or "
                           "reject it.",
                "roman_urdu": "Yaad-dehani: {h} ki hire request {hid} ko {since} se aap ke jawab ka intezar hai. "
                              "Barah-e-karam isay qabool ya radd karein.",
                "urdu_script": "یاد دہانی: {h} کی ہائر کی درخواست {hid} کو {since} سے آپ کے جواب کا انتظار ہے۔ براہ کرم اسے قبول "
                               "یا مسترد کریں۔"}}),
    "remind_agreement_to_send": ("admin", {
        "new": {"english": "Reminder: {h} has been waiting for your agreement for hire request {hid} since {since}. Please send "
                           "it.",
                "roman_urdu": "Yaad-dehani: {h} ko {since} se hire request {hid} ke agreement ka intezar hai. Barah-e-karam "
                              "agreement bhejein.",
                "urdu_script": "یاد دہانی: {h} کو {since} سے ہائر کی درخواست {hid} کے معاہدے کا انتظار ہے۔ براہ کرم معاہدہ "
                               "بھیجیں۔"}}),
    "remind_agreement": ("admin", {
        "new": {"english": "Reminder: agreement {aid} from {a} has been waiting for your decision since {since}. Please accept or "
                           "reject it.",
                "roman_urdu": "Yaad-dehani: {a} ke agreement {aid} ko {since} se aap ke faislay ka intezar hai. Barah-e-karam "
                              "isay qabool ya radd karein.",
                "urdu_script": "یاد دہانی: {a} کے معاہدے {aid} کو {since} سے آپ کے فیصلے کا انتظار ہے۔ براہ کرم اسے قبول یا "
                               "مسترد کریں۔"}}),
    "remind_visit": ("admin", {
        "new": {"english": "Reminder: {h}'s site visit request {vid} has been waiting for your answer since {since}. Please "
                           "approve or reject it.",
                "roman_urdu": "Yaad-dehani: {h} ki site visit request {vid} ko {since} se aap ke jawab ka intezar hai. "
                              "Barah-e-karam isay manzoor ya radd karein.",
                "urdu_script": "یاد دہانی: {h} کی سائٹ وزٹ کی درخواست {vid} کو {since} سے آپ کے جواب کا انتظار ہے۔ براہ کرم اسے "
                               "منظور یا مسترد کریں۔"}}),
    "remind_visit_time": ("admin", {
        "new": {"english": "Reminder: {a} suggested another time for site visit {vid}, and it has been waiting for your answer since {since}. Please "
                           "accept it, give another date or cancel the request.",
                "roman_urdu": "Yaad-dehani: {a} ne site visit {vid} ke liye doosra waqt diya tha, {since} se aap ke jawab ka intezar hai. "
                              "Barah-e-karam qabool karein, koi aur tareekh dein ya request cancel karein.",
                "urdu_script": "یاد دہانی: {a} نے سائٹ وزٹ {vid} کے لیے دوسرا وقت دیا تھا، {since} سے آپ کے جواب کا انتظار ہے۔ براہ کرم قبول کریں، "
                               "کوئی اور تاریخ دیں یا درخواست منسوخ کریں۔"}}),
    "remind_new_time": ("admin", {
        "new": {"english": "Reminder: {h} asked for another time for {iid} on {since}, and that waits for your answer. Please accept it, or say that you are "
                           "not free then.",
                "roman_urdu": "Yaad-dehani: {h} ne {since} ko {iid} ke liye doosra waqt maanga tha, aap ke jawab ka intezar hai. Barah-e-karam qabool "
                              "karein, ya batayein ke aap us waqt free nahi.",
                "urdu_script": "یاد دہانی: {h} نے {since} کو {iid} کے لیے دوسرا وقت مانگا تھا، آپ کے جواب کا انتظار ہے۔ براہ کرم قبول کریں، یا بتائیں کہ آپ اس "
                               "وقت فارغ نہیں۔"}}),
    "remind_drawing": ("admin", {
        "new": {"english": "Reminder: the drawing {title} from {a} has been waiting for your answer since {since}. Please approve it or ask "
                           "for changes.",
                "roman_urdu": "Yaad-dehani: {a} ki drawing {title} ko {since} se aap ke jawab ka intezar hai. Barah-e-karam isay approve "
                              "karein ya tabdeeli maangein.",
                "urdu_script": "یاد دہانی: {a} کی ڈرائنگ {title} کو {since} سے آپ کے جواب کا انتظار ہے۔ براہ کرم اسے منظور کریں یا تبدیلی "
                               "مانگیں۔"}}),
    "remind_drawing_request": ("admin", {
        "new": {"english": "Reminder: {h} has been waiting for a drawing since {since}. Please send it, or name a day.",
                "roman_urdu": "Yaad-dehani: {h} ko {since} se drawing ka intezar hai. Barah-e-karam drawing bhejein, ya koi din batayein.",
                "urdu_script": "یاد دہانی: {h} کو {since} سے ڈرائنگ کا انتظار ہے۔ براہ کرم ڈرائنگ بھیجیں، یا کوئی دن بتائیں۔"}}),
    "remind_drawing_changes": ("admin", {
        "new": {"english": "Reminder: {h} asked for changes in {title} on {since}. Please send the next version.",
                "roman_urdu": "Yaad-dehani: {h} ne {since} ko {title} mein tabdeeli maangi thi. Barah-e-karam agla version bhejein.",
                "urdu_script": "یاد دہانی: {h} نے {since} کو {title} میں تبدیلی مانگی تھی۔ براہ کرم اگلا ورژن بھیجیں۔"}}),
    "remind_report": ("admin", {
        "new": {"english": "Reminder: {h} has been waiting for the report of site visit {vid} since {since}. Please send it.",
                "roman_urdu": "Yaad-dehani: {h} ko {since} se site visit {vid} ki report ka intezar hai. Barah-e-karam report "
                              "bhejein.",
                "urdu_script": "یاد دہانی: {h} کو {since} سے سائٹ وزٹ {vid} کی رپورٹ کا انتظار ہے۔ براہ کرم رپورٹ بھیجیں۔"}}),
})
# 27 December 2026 (conduct.py): what the Build Smart team does about a problem. text: what the team wrote, without phone or ID numbers.
# A block is never called one to the others: they only read that the account is closed at the moment.
EVENTS.update({
    "warning_homeowner": ("admin", {
        "new": {"english": "The Build Smart team gives you a warning: {text} If it happens again, your account can be blocked.",
                "roman_urdu": "Build Smart ki team aap ko tanbeeh karti hai: {text} Agar dobara aisa hua to aap ka account band ho sakta hai.",
                "urdu_script": "بلڈ سمارٹ کی ٹیم آپ کو تنبیہ کرتی ہے: {text} اگر دوبارہ ایسا ہوا تو آپ کا اکاؤنٹ بند ہو سکتا ہے۔"}}),
    "warning_architect": ("admin", {
        "new": {"english": "The Build Smart team gives you a warning: {text} If it happens again, your account can be blocked.",
                "roman_urdu": "Build Smart ki team aap ko tanbeeh karti hai: {text} Agar dobara aisa hua to aap ka account band ho sakta hai.",
                "urdu_script": "بلڈ سمارٹ کی ٹیم آپ کو تنبیہ کرتی ہے: {text} اگر دوبارہ ایسا ہوا تو آپ کا اکاؤنٹ بند ہو سکتا ہے۔"}}),
    "report_answered_homeowner": ("admin", {
        "new": {"english": "The Build Smart team answers the problem you reported ({bid}): {text}",
                "roman_urdu": "Aap ne jo masla bataya tha ({bid}), us par Build Smart ki team ka jawab: {text}",
                "urdu_script": "آپ نے جو مسئلہ بتایا تھا ({bid})، اس پر بلڈ سمارٹ کی ٹیم کا جواب: {text}"}}),
    "report_answered_architect": ("admin", {
        "new": {"english": "The Build Smart team answers the problem you reported ({bid}): {text}",
                "roman_urdu": "Aap ne jo masla bataya tha ({bid}), us par Build Smart ki team ka jawab: {text}",
                "urdu_script": "آپ نے جو مسئلہ بتایا تھا ({bid})، اس پر بلڈ سمارٹ کی ٹیم کا جواب: {text}"}}),
    "unblocked_homeowner": ("admin", {
        "new": {"english": "Your account is open again. Welcome back.",
                "roman_urdu": "Aap ka account dobara khul gaya hai. Khush aamdeed.",
                "urdu_script": "آپ کا اکاؤنٹ دوبارہ کھل گیا ہے۔ خوش آمدید۔"}}),
    "unblocked_architect": ("admin", {
        "new": {"english": "Your account is open again. Welcome back.",
                "roman_urdu": "Aap ka account dobara khul gaya hai. Khush aamdeed.",
                "urdu_script": "آپ کا اکاؤنٹ دوبارہ کھل گیا ہے۔ خوش آمدید۔"}}),
    "architect_blocked": ("admin", {
        "new": {"english": "The account of {a} is closed at the moment, so {a} cannot answer you in the app. Your records and your agreement "
                           "stay as they are. You can ask another architect for a consultation.",
                "roman_urdu": "{a} ka account is waqt band hai, is liye woh app mein aap ko jawab nahi de sakte. Aap ke records aur aap ka "
                              "agreement waise hi rehte hain. Aap kisi aur architect se consultation maang sakte hain.",
                "urdu_script": "{a} کا اکاؤنٹ اس وقت بند ہے، اس لیے وہ ایپ میں آپ کو جواب نہیں دے سکتے۔ آپ کے ریکارڈ اور آپ کا معاہدہ ویسے ہی رہتے "
                               "ہیں۔ آپ کسی اور آرکیٹیکٹ سے مشاورت مانگ سکتے ہیں۔"}}),
    "homeowner_blocked": ("admin", {
        "new": {"english": "The account of {h} is closed at the moment, so {h} cannot answer you in the app. Your records stay as they are.",
                "roman_urdu": "{h} ka account is waqt band hai, is liye woh app mein aap ko jawab nahi de sakte. Aap ke records waise hi rehte hain.",
                "urdu_script": "{h} کا اکاؤنٹ اس وقت بند ہے، اس لیے وہ ایپ میں آپ کو جواب نہیں دے سکتے۔ آپ کے ریکارڈ ویسے ہی رہتے ہیں۔"}}),
})
ADMIN_TO = {"admin_architect_added": "architect", "signup_approved": "architect", "admin_login_set": "architect", "admin_homeowner_reset": "homeowner",
            "remind_consultation": "architect", "remind_meeting": "architect", "remind_hire": "architect",
            "remind_agreement_to_send": "architect", "remind_visit": "architect", "remind_report": "architect",
            "remind_agreement": "homeowner", "remind_visit_time": "homeowner", "remind_new_time": "architect",
            "remind_drawing": "homeowner", "remind_drawing_request": "architect", "remind_drawing_changes": "architect",
            **{f"{event}_{role}": role for event in ("warning", "report_answered", "unblocked") for role in ("homeowner", "architect")},
            "architect_blocked": "homeowner", "homeowner_blocked": "architect"}
# Live rehearsal of 23 December 2026: what an architect did, for Gemini (news_since). Only these words, the record's ID and the
# architect's name: never what a person typed, such as a reject reason. event: (the value that holds the ID, the words)
NEWS = {
    "consultation_accepted": ("cid", "accepted consultation {id}"),
    "consultation_rejected": ("cid", "rejected consultation {id}"),
    "meeting_held": ("cid", "confirmed that the meeting of consultation {id} was held"),
    "hire_accepted": ("hid", "accepted hire request {id}"),
    "hire_rejected": ("hid", "rejected hire request {id}"),
    "agreement_sent": ("aid", "sent agreement {id}"),
    "visit_approved": ("vid", "approved site visit {id}"),
    "visit_rejected": ("vid", "rejected site visit {id}"),
    "visit_suggested": ("vid", "suggested another time for site visit {id}, which waits for the homeowner's answer"),
    "meeting_time_agreed": ("cid", "agreed to the new time of consultation {id}"),
    "meeting_time_kept": ("cid", "kept the old time of consultation {id}, because the new one does not suit them"),
    "visit_time_agreed": ("vid", "agreed to the new time of site visit {id}"),
    "visit_time_kept": ("vid", "kept the old time of site visit {id}, because the new one does not suit them"),
    "report_sent": ("rid", "sent site visit report {id}"),
    "drawing_sent": ("gid", "sent the drawing {id}"),
    "drawing_day": ("qid", "said by which day the drawing comes ({id})"),
}
# The person's own decision with the buttons under their agreement (agreement_ui.py) or a drawing (drawing_ui.py), for Gemini too: it was made without a
# message, so the chat does not hold it. A typed decision is in the chat already. Fixed words, IDs and the architect's name;
# never the reason.
OWN_NEWS = {
    "agreement_accepted": "they accepted agreement {aid} from {a}, and project {pid} has started",
    "agreement_rejected": "they rejected agreement {aid} from {a}",
    "visit_time_accepted": "they accepted the time {a} suggested for site visit {vid}",
    "visit_new_date": "they gave {a} another date for site visit {vid}",
    "visit_cancelled": "they cancelled the request for site visit {vid} with {a}",
    "meeting_time_asked": "they asked {a} for another time for consultation {cid}",
    "meeting_time_moved": "they moved their request for consultation {cid} with {a} to another time",
    "meeting_time_back": "they took back their wish for another time for consultation {cid} with {a}",
    "visit_time_asked": "they asked {a} for another time for site visit {vid}",
    "visit_time_back": "they took back their wish for another time for site visit {vid} with {a}",
    "drawing_changes": "they asked {a} for changes in the drawing {gid}",
    "drawing_approved": "they approved the drawing {gid} from {a}",
    "drawing_asked": "they asked {a} for the drawing ({qid})",
}
# The four fixed reasons of the Reject card, as the architect reads them. A notice stores only the key ("price"), so no free
# text can get in; a typed rejection has none.
REASONS = {
    "price": {"english": "the price is above their budget", "roman_urdu": "qeemat un ke budget se zyada hai",
              "urdu_script": "قیمت ان کے بجٹ سے زیادہ ہے"},
    "timeline": {"english": "the timeline is too long", "roman_urdu": "muddat bohat lambi hai",
                 "urdu_script": "مدت بہت لمبی ہے"},
    "personal": {"english": "a personal reason", "roman_urdu": "zaati wajah", "urdu_script": "ذاتی وجہ"},
    "other": {"english": "another reason", "roman_urdu": "koi aur wajah", "urdu_script": "کوئی اور وجہ"},
}
WHY = {   # how each of the four ends the architect's sentence: "... with agreement A002 for a personal reason."
    "price": {"english": " because the price is above their budget",
              "roman_urdu": ", kyun ke qeemat un ke budget se zyada hai",
              "urdu_script": "، کیونکہ قیمت ان کے بجٹ سے زیادہ ہے"},
    "timeline": {"english": " because the timeline is too long", "roman_urdu": ", kyun ke muddat bohat lambi hai",
                 "urdu_script": "، کیونکہ مدت بہت لمبی ہے"},
    "personal": {"english": " for a personal reason", "roman_urdu": ", zaati wajah se", "urdu_script": "، ذاتی وجہ سے"},
    "other": {"english": " for another reason", "roman_urdu": ", kisi aur wajah se", "urdu_script": "، کسی اور وجہ سے"},
}
RECORD_ID = re.compile(r"[A-Z]\d+")
FSI, PDI = "\u2068", "\u2069"   # first strong isolate, pop directional isolate (Unicode bidi marks, no HTML)
ISOLATED = ("h", "a", "city", "when", "old", "cid", "hid", "aid", "pid", "vid", "iid", "rid", "bid", "text", "fee", "hours", "timeline", "since", "title", "version",
            "stage", "words")
# An action that answers a notice marks that notice as read for the person who acted.
# event: (the value that names the item, or None; the events of the notices it answers)
ANSWERS = {
    "consultation_accepted": ("cid", ("consultation_booked", "remind_consultation", "meeting_time_moved")),
    "consultation_rejected": ("cid", ("consultation_booked", "remind_consultation", "meeting_time_moved")),
    "meeting_held": ("cid", ("consultation_booked", "remind_meeting", "meeting_ask", "meeting_time_asked")),
    **{f"{what}_time_{answer}": ("iid", (f"{what}_time_asked", "remind_new_time")) for what in ("meeting", "visit") for answer in ("agreed", "kept")},
    **{f"{what}_time_asked": ("iid", (f"{what}_time_kept",)) for what in ("meeting", "visit")},
    "hire_sent": (None, ("meeting_held",)),   # "you can now send a hire request": that architect's meeting line
    "hire_accepted": ("hid", ("hire_sent", "remind_hire")),
    "hire_rejected": ("hid", ("hire_sent", "remind_hire")),
    "agreement_sent": ("hid", ("remind_agreement_to_send",)),
    "agreement_opened": ("aid", ("agreement_sent",)),
    "agreement_accepted": ("aid", ("agreement_sent", "remind_agreement")),
    "agreement_rejected": ("aid", ("agreement_sent", "remind_agreement")),
    "visit_approved": ("vid", ("visit_requested", "visit_new_date", "remind_visit")),
    "visit_rejected": ("vid", ("visit_requested", "visit_new_date", "remind_visit")),
    "visit_suggested": ("vid", ("visit_requested", "visit_new_date", "remind_visit")),
    "visit_time_accepted": ("vid", ("visit_suggested", "remind_visit_time")),
    "visit_new_date": ("vid", ("visit_suggested", "remind_visit_time")),
    "visit_cancelled": ("vid", ("visit_suggested", "remind_visit_time")),
    "report_sent": ("vid", ("visit_requested", "remind_report")),
    "drawing_day": ("qid", ("drawing_asked", "remind_drawing_request")),
    "drawing_sent": ("qid", ("drawing_asked", "remind_drawing_request")),
    "drawing_changes": ("gid", ("drawing_sent", "remind_drawing")),
    "drawing_approved": ("gid", ("drawing_sent", "remind_drawing")),
}
REASON = {"english": " Reason: {reason}", "roman_urdu": " Wajah: {reason}", "urdu_script": " وجہ: {reason}"}
DAY = {"english": " on {day}", "roman_urdu": " {day} ki", "urdu_script": f" {FSI}{{day}}{PDI} کی"}
BY_EMAIL = {"english": " (answered with the buttons in the email)", "roman_urdu": " (email ke buttons se jawab diya gaya)",
            "urdu_script": " (ای میل کے بٹنوں سے جواب دیا گیا)"}
HEADINGS = {   # the box titles, in the three languages of the chat
    "new_updates": {"english": "New updates", "roman_urdu": "Naye updates", "urdu_script": "نئی اپ ڈیٹس"},
    "updates": {"english": "Updates", "roman_urdu": "Updates", "urdu_script": "اپ ڈیٹس"},
    "mark_read": {"english": "Mark all as read", "roman_urdu": "Sab ko parha hua mark karein",
                  "urdu_script": "سب کو پڑھا ہوا نشان زد کریں"},
    "older": {"english": "Show older", "roman_urdu": "Purane dikhayein", "urdu_script": "پرانی اپ ڈیٹس دکھائیں"},
    "in_sidebar": {"english": "All updates are in the sidebar.", "roman_urdu": "Tamam updates sidebar mein hain.",
                   "urdu_script": "تمام اپ ڈیٹس سائیڈ بار میں ہیں۔"},
    "none": {"english": "No updates yet.", "roman_urdu": "Abhi koi update nahi.", "urdu_script": "ابھی کوئی اپ ڈیٹ نہیں۔"},
    "new_mark": {"english": "NEW", "roman_urdu": "NAYA", "urdu_script": "نیا"},
    "done": {"english": "Done", "roman_urdu": "Ho gaya", "urdu_script": "مکمل"},
    "view_agreement": {"english": "View agreement", "roman_urdu": "Agreement dekhein", "urdu_script": "معاہدہ دیکھیں"},
    "view_report": {"english": "View report", "roman_urdu": "Report dekhein", "urdu_script": "رپورٹ دیکھیں"},
    "answer": {"english": "Answer", "roman_urdu": "Jawab dein", "urdu_script": "جواب دیں"},   # a time the architect suggested
    "open": {"english": "Open", "roman_urdu": "Kholein", "urdu_script": "کھولیں"},   # class of 24 December 2026 (open_update.py)
}


class _Missing(dict):
    def __missing__(self, key):
        return ""


def _tools():
    import tools   # here, not at the top: tools.py imports this module
    return tools


def _number(value: str) -> int:
    digits = re.sub(r"\D", "", value or "")
    return int(digits) if digits else 0


def values_of(row: dict) -> dict:
    """The saved values of a line (an empty dict when the line has none or they cannot be read)."""
    try:
        values = json.loads(row.get("params") or "{}")
    except ValueError:
        return {}
    return values if isinstance(values, dict) else {}


def reason_words(key, language: str = "english") -> str:
    """The words of one of the four fixed reasons, or "" for anything else."""
    return REASONS.get(str(key or ""), {}).get(language, "")


FIRST_SENTENCE = re.compile(r"(?<=[.۔])\s")   # in a template, before the values: "Ar. Fahad" is only {a} there


def text(row: dict, language: str = "english", short: bool = False) -> str:
    """
    The words of one line, in a language of the app. A line from before this phase (no event) shows its saved English
    message. The text is plain: the screen escapes it (markup.screen_text) like every stored text. short: only its first
    sentence, the news itself, without the next step (for the box above the chat).
    """
    event = row.get("event") or ""
    if event not in EVENTS:
        return row.get("message") or ""
    language = language if language in LANGUAGES else "english"
    direction = row.get("direction") or "new"
    values = values_of(row)
    reason = str(values.get("reason") or "").strip()
    values["reason_part"] = REASON[language].format(reason=reason) if reason else ""
    values["why_part"] = WHY.get(str(values.get("why") or ""), {}).get(language, "")   # a fixed key only, never free text
    note = str(values.get("note") or "").strip()
    values["note_part"] = NOTE[language].format(note=note) if note else ""   # the architect's words to a suggested time
    values["day_part"] = DAY[language].format(day=values["day"]) if values.get("day") else ""   # the day of a visit; an older line has none
    for key in ("when", "old") if language != "english" else ():
        if values.get(key):
            values[key] = str(values[key]).replace(" at ", ", ", 1)   # "2026-12-02, 11:00 AM": no English "at" in these lines
    if values.get("hours") not in (None, ""):   # "1 hour", and in Urdu "1 گھنٹے", not the plural
        one = str(values["hours"]) == "1"
        values["hour_word"] = {"english": "hour" if one else "hours",
                               "urdu_script": "گھنٹے" if one else "گھنٹوں"}.get(language, "")
    if values.get("stage"):   # 27 December 2026: a drawing names its stage in the reader's language
        import drawings   # here, because drawings needs this module
        number = int(values["stage"]) if str(values["stage"]).isdecimal() else 0
        values["stage_name"] = drawings.stage_name(number, language)
        name = drawings.stage_name(number + 1, language)
        values["next_part"] = NEXT_STAGE[language].format(n=number + 1, name=name) if name else ""
    if event == "drawing_changes":
        one, many = CHANGES_WORDS[language]
        values["changes_words"] = one if str(values.get("count")) == "1" else many.format(n=values.get("count", ""))
    if language == "urdu_script":   # a date, an id or a number keeps its order inside right-to-left text
        for key in ISOLATED:
            if values.get(key) not in (None, ""):
                values[key] = f"{FSI}{values[key]}{PDI}"
    words, way = EVENTS[event][1], direction if direction in ("new", "done") else "new"
    template = words[next((f"{way}_{more}" for more in ("late", "last") if values.get(more) and f"{way}_{more}" in words), way)][language]
    if short:
        template = template.replace("{note_part}", "")   # the architect's words stand in the full line
        template = FIRST_SENTENCE.split(template, maxsplit=1)[0]
    made = template.format_map(_Missing(values))
    if direction == "done" and values.get("via") == "email":
        made += BY_EMAIL[language]
    return made


def heading(key: str, language: str = "english") -> str:
    return HEADINGS[key][language if language in LANGUAGES else "english"]


# ---------- writing: two lines for each action ----------
def emit(event: str, row: dict, via: str = "screen", missing_only: str = "", **values) -> None:
    """
    Write the two lines of one action (the caller is inside the data lock of the action; this takes it again if not).
    row: the record the action is about (homeowner_name, homeowner_id, architect, architect_id). The line of the person who
    acted is written first and the other person's last, so the newest line of the file is the one for the other person.
    missing_only: the value that names the record ("cid", ...). Then a line that is already there is not written again: the
    program stopped between two lines, and the rest is added (tools.finish_saved).
    """
    actor, _ = EVENTS[event]
    other = ADMIN_TO[event] if actor == "admin" else ("architect" if actor == "homeowner" else "homeowner")
    names = {"homeowner": (row.get("homeowner_name", ""), row.get("homeowner_id", "")),
             "architect": (row.get("architect", ""), row.get("architect_id", ""))}
    saved = dict(values, h=names["homeowner"][0], a=names["architect"][0],
                 via=via if via in ("screen", "email", "button") else "screen")
    tools = _tools()
    with tools.data_lock():
        now = tools.now_text()
        if actor != "admin":   # the admin answers no notice
            _read_answered(event, actor, names[actor][1], names[other][1], saved)
        for direction, role in ((("new", other),) if actor == "admin" else (("done", actor), ("new", other))):
            rows = tools.read_rows("notifications.csv")
            if missing_only and any(r.get("event") == event and r.get("direction") == direction and r.get("to_id") == names[role][1]
                                    and values_of(r).get(missing_only) == values.get(missing_only) for r in rows):
                continue
            line = {"notification_id": tools.next_id(rows, "notification_id", "N"), "to_role": role,
                    "to_name": names[role][0], "to_id": names[role][1], "created_at": now,
                    "event": event, "params": json.dumps(saved, ensure_ascii=False), "direction": direction,
                    "from_id": "admin" if actor == "admin" else names[actor][1],
                    "seen_at": now if direction == "done" else "", "toasted_at": now if direction == "done" else ""}
            line["message"] = text(line, "english")
            tools.append_row("notifications.csv", line)


def _read_answered(event: str, role: str, person_id: str, other_id: str, values: dict) -> None:
    """The unread notices that this action answers are read now, for the person who acted and nobody else."""
    if event not in ANSWERS or not person_id:
        return
    key, events = ANSWERS[event]

    def about(line: dict) -> bool:
        if line.get("event") not in events:
            return False
        if key is None:
            return bool(other_id) and line.get("from_id") == other_id
        item = str(values.get(key) or "")
        return bool(item) and str(values_of(line).get(key) or "") == item

    _change(SimpleNamespace(role=role, id=person_id), "seen_at", lambda r: is_unread(r) and about(r))


# ---------- reading: each person reads only their own lines ----------
def _mine(rows: list[dict], identity) -> list[dict]:
    if identity is None or identity.role not in ("homeowner", "architect") or not identity.id:
        return []
    return [r for r in rows if r.get("to_role") == identity.role and r.get("to_id") == identity.id]


def _newest_first(rows: list[dict]) -> list[dict]:
    return sorted(rows, key=lambda r: _number(r.get("notification_id", "")), reverse=True)


def feed(identity, limit: int | None = None) -> list[dict]:
    """The person's own lines, newest first (limit: how many; None: all). Each has "unread": True for a new, unread line."""
    mine = _newest_first(_mine(_tools().read_rows("notifications.csv"), identity))
    shown = mine if limit is None else mine[:limit]
    return [dict(r, unread=is_unread(r)) for r in shown]


def is_unread(row: dict) -> bool:
    return (row.get("direction") or "new") == "new" and not (row.get("seen_at") or "").strip()


def unread(identity) -> list[dict]:
    """The person's unread lines, newest first."""
    return [r for r in feed(identity) if r["unread"]]


def unread_count(identity) -> int:
    return len(unread(identity))


def total(identity) -> int:
    return len(_mine(_tools().read_rows("notifications.csv"), identity))


def _change(identity, field: str, only) -> list[dict]:
    """Set `field` to now on the person's own lines that `only` picks, in one locked write; returns those lines."""
    tools = _tools()
    if identity is None or identity.role not in ("homeowner", "architect") or not identity.id:
        return []
    with tools.data_lock():
        rows = tools.read_rows("notifications.csv")
        picked = [r for r in _mine(rows, identity) if only(r)]
        if not picked:
            return []
        now = tools.now_text()
        for r in picked:
            r[field] = now
        tools.write_rows("notifications.csv", rows, tools.records.columns_of(tools.DATA_DIR, "notifications.csv"))
        return picked


def mark_all_read(identity) -> int:
    """The one button: every unread line of this person is read now."""
    picked = _change(identity, "seen_at", is_unread)
    return len(picked)


def mark_read(identity, notification_id: str) -> int:
    """Open on one line of this person: that line is read now."""
    return len(_change(identity, "seen_at", lambda r: r.get("notification_id") == notification_id and is_unread(r)))


def _not_toasted(row: dict) -> bool:
    return (row.get("direction") or "new") == "new" and not (row.get("toasted_at") or "").strip()


def waiting_toasts(identity) -> list[dict]:
    """The lines that still need their toast (unread and not shown as one), oldest first. Reading them changes nothing."""
    return [r for r in reversed(feed(identity)) if r["unread"] and _not_toasted(r)]


def mark_toasted(identity, ids) -> int:
    """The screen has had the toasts of these lines: they get no second one."""
    return len(_change(identity, "toasted_at", lambda r: r.get("notification_id") in ids and _not_toasted(r)))


def silence_waiting(identity) -> int:
    """Right after a login the waiting lines are shown in the box, so they get no toast."""
    return len(_change(identity, "toasted_at", _not_toasted))


# ---------- for Gemini ----------
def news_since(identity, mark: int | None) -> tuple[str, int]:
    """
    (what architects did on this homeowner's own records after notice number `mark`, and what the person decided with the
    buttons under their agreement, oldest first, or ""; the number of the person's newest notice, the mark for their next
    message). By number, not by time: the demo date can be moved. mark None: the first message of a chat, nothing in it can
    be out of date. After a demo reset the numbers start lower: no news.
    """
    mine = feed(identity)
    newest = _number(mine[0].get("notification_id", "")) if mine else 0
    if mark is None or mark >= newest:
        return "", newest
    names = {a["architect_id"]: a["architect"] for a in _tools().read_rows("architects.csv")}
    news = []
    for row in reversed(mine):
        if _number(row.get("notification_id", "")) <= mark:
            continue
        if row.get("event") in OWN_NEWS:
            news += _own_decision(row, set(names.values()))
            continue
        if row.get("event") not in NEWS:
            continue
        key, words = NEWS[row["event"]]
        name, item = names.get(row.get("from_id")), str(values_of(row).get(key) or "")
        if name and RECORD_ID.fullmatch(item):
            news.append(f"{name} {words.format(id=item)}")
    return "; ".join(news), newest


def _own_decision(row: dict, architects: set[str]) -> list[str]:
    """The words for a decision the person made with the buttons (one item), or nothing for a typed one."""
    values, words = values_of(row), OWN_NEWS[row["event"]]
    ids = {key: str(values.get(key) or "") for key in ("aid", "pid", "gid", "qid", "vid", "cid") if "{%s}" % key in words}
    if values.get("via") != "button" or values.get("a") not in architects or not all(map(RECORD_ID.fullmatch, ids.values())):
        return []
    return [words.format(a=values["a"], **ids)]


# ---------- the admin tab ----------
def admin_rows(person_id: str = "") -> list[dict]:
    """Every line, newest first, for the read-only admin tab; person_id (an HO or AR id): only that person's lines."""
    rows = _tools().read_rows("notifications.csv")
    if person_id:
        rows = [r for r in rows if person_id in (r.get("to_id"), r.get("from_id"))]
    return _newest_first(rows)
