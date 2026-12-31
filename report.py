# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Build Smart AI Assistant, version 4: the weekly knowledge-gap report.

    uv run report.py              the last 7 days
    uv run report.py --days 30    the last 30 days

No Gemini, no API key: it only reads the learning/ folder and writes
learning/report_YYYY-MM-DD.md. It answers five questions for the team:
  1. Where does the agent still go wrong? (the open problems, first the one that happened to the most different people)
  2. What do homeowners think? (👍 and 👎, and the reasons they gave)
  3. Which rules does Gemini forget most? (the locks in code that had to step in)
  4. What did the team repair? (the lessons that were closed or opened again, with the reason)
  5. Version 6: which errors happened, how the agent handled them, and which ones need
     the team (from learning/errors.csv, written by error_path.py)
"""
import argparse
from collections import Counter
from datetime import datetime, timedelta

import error_path
import learning

SOURCE_NAMES = {"test": "test runs", "chat": "chat checks", "lock": "locks in code",
                "homeowner": "homeowners (👎)"}


def in_period(text: str, since: datetime) -> bool:
    try:
        return datetime.strptime(text[:16], "%Y-%m-%d %H:%M") >= since
    except ValueError:
        return False


def changelog_lines(since: datetime) -> list[str]:
    p = learning.file("changelog.md")
    if not p.exists():
        return []
    return [line for line in p.read_text(encoding="utf-8").splitlines()
            if line.startswith("- ") and in_period(line[2:18], since)]


def build(days: int = 7, now: datetime | None = None) -> str:
    now = now or datetime.now()
    since = now - timedelta(days=days)
    lessons = learning.lessons()
    recent = [r for r in lessons if in_period(r["last_seen"], since)]
    feedback = [f for f in learning.read("feedback.csv") if in_period(f["created_at"], since)]
    groups = learning.groups()
    log = changelog_lines(since)

    up = sum(f["rating"] == "up" for f in feedback)
    down = sum(f["rating"] == "down" for f in feedback)
    by_source = Counter(row["source"] for row in recent)
    # Version 6: the errors recorded by the error path (error_path.py) in this period.
    errors = [e for e in learning.read("errors.csv") if in_period(e["time"], since)]
    for_team = [e for e in errors if e["needs_team"] == "yes"]

    out = ["# Build Smart AI Assistant: knowledge-gap report",
           "",
           f"{since:%d %B %Y} to {now:%d %B %Y} ({days} days). Made by report.py from the learning folder.",
           "",
           "## In short",
           "",
           f"- Lessons seen in these days: {len(recent)} "
           + (f"({', '.join(f'{n} from {SOURCE_NAMES.get(s, s)}' for s, n in by_source.most_common())})"
              if by_source else "(none)"),
           f"- Open problems: {len(groups)}",
           f"- Homeowner feedback: {up} 👍, {down} 👎"
           + (f" ({up / (up + down):.0%} good)" if up + down else ""),
           f"- Errors recorded: {len(errors)} ({len(errors) - len(for_team)} handled by the agent, "
           f"{len(for_team)} for the team)",
           "",
           "## 1. Where the agent still goes wrong",
           ""]
    if groups:
        out += ["The one that happened to the most different people comes first. Ask one again with: `uv run improve.py --replay N`", "",
                "| N | Times | From | Problem | Example message |", "|---|---|---|---|---|"]
        for number, g in enumerate(groups[:10], 1):
            example = g["lessons"][0]
            out.append(f"| {number} | {g['total']} | {SOURCE_NAMES.get(g['source'], g['source'])} | "
                       f"{cell(example['problem'], 120)} | {cell(example['message'], 80)} |")
    else:
        out.append("No open problems.")

    out += ["", "## 2. What homeowners said", ""]
    downs = [f for f in feedback if f["rating"] == "down"]
    if downs:
        out += ["| Message | Answer (start) | Reason given |", "|---|---|---|"]
        for f in downs[:15]:
            why = ". ".join(w for w in (learning.REASONS.get(f.get("reason"), ""), f["comment"]) if w)
            out.append(f"| {cell(f['message'], 80)} | {cell(f['reply'], 100)} | {cell(why or '(none)', 80)} |")
    else:
        out.append("No 👎 in this period." if feedback else "No feedback in this period.")

    out += ["", "## 3. Rules Gemini forgets most (the locks in code stepped in)", ""]
    locks, examples = Counter(), {}
    for row in recent:
        if row["source"] == "lock":
            key = learning.group_key(row)
            locks[key] += int(row["count"] or 1)
            examples.setdefault(key, row["problem"])
    if locks:
        out += ["| Times | What the lock fixed (one example) |", "|---|---|"]
        out += [f"| {n} | {cell(examples[key], 140)} |" for key, n in locks.most_common(10)]
        out += ["", "The locks keep the answers safe. A clearer instruction can make them step in less often."]
    else:
        out.append("No lock had to step in.")

    out += ["", "## 4. What the team repaired", ""]
    out += log or ["No lesson was closed."]

    out += ["", "## 5. Errors and how they were handled (version 6)", ""]
    if errors:
        by_type = Counter(e["type"] for e in errors)
        out += ["| Type | Times | Where it happens | Automatic fix |", "|---|---|---|---|"]
        out += [f"| {kind} | {n} | {error_path.ERROR_TYPES.get(kind, {}).get('step', '')} | "
                f"{cell(error_path.ERROR_TYPES.get(kind, {}).get('fix', ''), 120)} |"
                for kind, n in by_type.most_common()]
        if for_team:
            out += ["", "For the team (the newest first):", "",
                    "| Id | Time | Type | What happened | What the team does |", "|---|---|---|---|---|"]
            out += [f"| {e['error_id']} | {e['time']} | {e['type']} | {cell(e['what_happened'], 120)} | "
                    f"{cell(error_path.ERROR_TYPES.get(e['type'], {}).get('team', ''), 100)} |"
                    for e in list(reversed(for_team))[:10]]
    else:
        out.append("No errors were recorded.")
    out += ["", "---", "Test runs, chat checks, locks and 👎 make lessons. The team repairs the cause, asks the question again "
                "(`uv run improve.py --replay N`) and closes the lesson. The agent never changes its own rules."]
    return "\n".join(out) + "\n"


def cell(text: str, limit: int) -> str:
    """Text for one table cell: one line, no |, not too long."""
    text = " ".join((text or "").split()).replace("|", "/")
    return text if len(text) <= limit else text[:limit - 3] + "..."


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--days", type=int, default=7, help="how many days back")
    args = parser.parse_args()
    report = build(args.days)
    target = learning.path(f"report_{datetime.now():%Y-%m-%d}.md")
    target.write_text(report, encoding="utf-8")
    print(report)
    print(f"Saved to {target}")


if __name__ == "__main__":
    import console
    console.utf8_output()   # phase 5: emoji and Urdu also through a pipe on Windows
    main()
