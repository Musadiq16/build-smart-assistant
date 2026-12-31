# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
The draft of a site visit report (27 December 2026). In the Build Smart design the Send Report screen has Save Draft beside Submit to
Client. No Streamlit here and no Gemini.

An architect who has been at the site starts the report, keeps it, and goes on another time. A draft is only theirs: the
homeowner, the assistant and the admin never see it. It ends when the report is sent (architect.submit_report).

  of(visit_id)      this architect's draft of that visit, or None
  mine()            {visit: draft} of every visit whose report is still to be written
  save(...)         keeps the fields as they are now, also with no text yet, and the photos
  photos(draft)     the photos of a draft that are there

The fields stand in data/report_drafts.csv, the photos in reports/drafts (never in git).
"""
import contextlib
import re

import accounts
import activity
import architect
import safe_files
import tools

FILE = "report_drafts.csv"
COLUMNS = ["visit_id", "architect_id", "report_type", "completed_work_pct", "phase", "observations", "photo_files", "saved_at",
           "inspection_date", "duration_hours", "next_steps"]   # 30 December 2026: the last three. An older file has them empty
FOLDER = "reports/drafts"
PHOTO = re.compile(r"(V\d+)_(\d+)\.(jpg|jpeg|png)", re.IGNORECASE)


def _rows() -> list[dict]:
    return accounts._read(FILE)


def _folder():
    return tools.FILES_DIR / FOLDER


def mine() -> dict[str, dict]:
    me = architect.my_id()
    with_report = {r["visit_id"] for r in tools.read_rows("site_visit_reports.csv")}
    return {r["visit_id"]: r for r in _rows() if me and r["architect_id"] == me and r["visit_id"] not in with_report}


def of(visit_id: str) -> dict | None:
    return mine().get(visit_id)


def photos(draft: dict | None) -> list:
    """The files of a draft's photos, in order. A name that is no photo of a draft is never opened."""
    names = [n for n in ((draft or {}).get("photo_files") or "").split(";") if PHOTO.fullmatch(n)]
    return [path for path in (_folder() / n for n in names) if path.is_file()]


def _remove(names) -> None:
    for name in names:
        if PHOTO.fullmatch(name):
            with contextlib.suppress(OSError):   # a file that is open elsewhere stays: no draft names it any more
                (_folder() / name).unlink()


@activity.action("save_report_draft", role="architect")
@architect.saves_safely("draft of the report")
def save(architect_name: str, visit_id: str, report_type: str, completed_pct, phase: str, observations: str, keep=(), new=(),
         inspection_date: str = "", duration_hours: str = "", next_steps: str = "") -> dict:
    """keep: the names of the draft's photos that stay. new: [(file name, bytes)]. The draft before it stays when something fails."""
    _, _, visit, _, problem = architect.visit_to_report(architect_name, visit_id, inspection_date, duration_hours)
    problem = problem or architect.report_problem(report_type, completed_pct, phase, observations, written=False, next_steps=next_steps)
    if problem:
        return problem
    rows, new = _rows(), list(new or [])
    before = next((r for r in rows if r["visit_id"] == visit_id and r["architect_id"] == architect.my_id()), None)
    had = [p.name for p in photos(before)]
    kept = [name for name in had if name in set(keep or ())]
    if len(kept) + len(new) > architect.MAX_PHOTOS:
        return tools.error(f"A report has at most {architect.MAX_PHOTOS} photos. Please take one out first.")
    wrong = architect.check_photos(new)
    if wrong:
        return tools.error(wrong)
    _folder().mkdir(parents=True, exist_ok=True)
    taken = [int(found[2]) for path in _folder().iterdir() if (found := PHOTO.fullmatch(path.name)) and found[1] == visit_id]
    written = []
    try:
        for number, (name, data) in enumerate(new, max(taken, default=0) + 1):
            file_name = f"{visit_id}_{number}{name[name.rfind('.'):].lower()}"
            safe_files.write_bytes(_folder() / file_name, data)
            written.append(file_name)
        row = {"visit_id": visit_id, "architect_id": architect.my_id(), "report_type": report_type,
               "completed_work_pct": str(int(completed_pct)), "phase": phase, "observations": architect.one_line(observations),
               "photo_files": ";".join(kept + written), "saved_at": tools.now_text(),
               "inspection_date": visit["date"] if inspection_date else "", "duration_hours": visit["duration_hours"] if duration_hours else "",
               "next_steps": architect.one_line(next_steps)}
        accounts._write(FILE, [r for r in rows if r is not before] + [row], COLUMNS)
    except OSError:   # said in plain words by saves_safely
        _remove(written)
        raise
    _remove(name for name in had if name not in kept)
    return {"ok": True, "visit_id": visit_id, "message": f"The draft of the report for visit {visit_id} is saved. Only you can see it."}


def drop(visit_id: str) -> None:
    """The report is sent: its draft goes, with the photos. A file that cannot be written now is no reason to stop: a visit that has
    its report has no draft any more (mine)."""
    with contextlib.suppress(OSError), tools.data_lock():
        rows = _rows()
        gone = [r for r in rows if r["visit_id"] == visit_id]
        if gone:
            accounts._write(FILE, [r for r in rows if r not in gone], COLUMNS)
            for r in gone:
                _remove((r["photo_files"] or "").split(";"))


def clear() -> int:
    """The demo reset: every draft and its photos. Returns how many drafts there were."""
    count = len(_rows())
    (tools.DATA_DIR / FILE).unlink(missing_ok=True)
    if _folder().is_dir():
        _remove(path.name for path in list(_folder().iterdir()))
    return count


def record_bytes() -> bytes:
    """What a draft adds to the state of the demo (tools.demo_fingerprint)."""
    path = tools.DATA_DIR / FILE
    return path.read_bytes() if path.exists() else b""
