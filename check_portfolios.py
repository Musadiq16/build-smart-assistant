# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Check the portfolio PDFs and the portfolio data. No Gemini, no API key needed.

    uv run check_portfolios.py

It checks that:
  - every architect in demo_data/architects.csv has projects in portfolios.csv,
    and the project count matches
  - every project row is complete (type, stage) and names a real architect
  - each architect's PDF is in the portfolios folder with the exact file name
  - that PDF is the one in portfolios/portfolio_manifest.csv (sha256), and find_architects_portfolio says its pages
  - no phone number, email or website is in the agent's data
  - version 3: every site visit report was sent to the homeowner, and its PDF is there
"""

import csv
import hashlib
import os
import re
import shutil
import sys
from pathlib import Path

import check_setup
import console

console.utf8_output()   # phase 5: emoji and Urdu also through a pipe on Windows
HERE = Path(__file__).parent
# Phase 5: errors, lessons, emails, PDFs and the secret only in temporary copies, like every check.
check_setup.isolate("check_portfolios")
# Phase 4: the tools run on a copy of demo_data (lesson 8), so nothing they record (the activity log,
# the lock file) ever lands in demo_data. The checks below still read demo_data itself. The copy is a
# hidden folder in the project folder, because find_architects_portfolio finds the PDFs next to the data folder.
WORK = check_setup.temp_folder(".check_portfolios_", dir=HERE)   # removed when the check ends
shutil.copytree(HERE / "demo_data", WORK, dirs_exist_ok=True)
os.environ["BUILD_SMART_DATA"] = str(WORK)
os.environ["BUILD_SMART_PORTFOLIOS"] = str(HERE / "portfolios")   # the real PDFs, only read

import tools  # noqa: E402  (after the data folder is set)

problems, notes = [], []


def finish():
    """Review fix B7: the problems, then exit code 1 if there is any, 0 if all data checks passed."""
    for problem in problems:
        print("PROBLEM", problem)
    print("\nData checks: " + ("all passed" if not problems else f"{len(problems)} problem(s)"))
    sys.exit(1 if problems else 0)


# Review fix B7: BUILD_SMART_EXIT_TEST=fail or pass runs one pretend check and stops, so
# test_rules.py can test the exit code in a second. Never set it otherwise.
if os.environ.get("BUILD_SMART_EXIT_TEST") == "isolation":
    import check_setup
    check_setup.pretend_writes()   # phase 5, test_rules.py only: where this script's files go (no Gemini)
if os.environ.get("BUILD_SMART_EXIT_TEST"):
    if os.environ["BUILD_SMART_EXIT_TEST"] != "pass":
        problems.append("exit code test (review fix B7)")
    finish()

architects = list(csv.DictReader(open(HERE / "demo_data" / "architects.csv", encoding="utf-8")))
projects = list(csv.DictReader(open(HERE / "demo_data" / "portfolios.csv", encoding="utf-8")))
names = {a["architect"] for a in architects}

for p in projects:
    if p["architect"] not in names:
        problems.append(f"portfolios.csv names an unknown architect: {p['architect']}")
    if not p["type"] or p["stage"] not in ("Professional", "Academic"):
        problems.append(f"incomplete project row: {p['architect']} / {p['project']}")

with open(HERE / "portfolios" / "portfolio_manifest.csv", newline="", encoding="utf-8") as f:
    manifest = {r["file"]: r for r in csv.DictReader(f)}
if {r["architect"]: name for name, r in manifest.items()} != {a["architect"]: Path(a["portfolio_file"]).name for a in architects}:
    problems.append("portfolio_manifest.csv does not name the same 15 files as architects.csv")

found = 0
# On GitHub and in any fresh clone there is no PDF at all (they are not in git): one line says so, not one per architect.
here = any((HERE / a["portfolio_file"]).exists() for a in architects)
if not here:
    print("skipped: none of the 15 portfolio PDFs is on this computer, so the files themselves are not checked; their data is.")
for a in architects:
    count = sum(1 for p in projects if p["architect"] == a["architect"])
    if count != int(a["portfolio_projects"]):
        problems.append(f"{a['architect']}: architects.csv says {a['portfolio_projects']} "
                        f"projects, portfolios.csv has {count}")
    pdf = HERE / a["portfolio_file"]
    if pdf.exists():
        found += 1
        listed = manifest.get(pdf.name, {})   # 25 December 2026: the file must be exactly the one in the manifest
        if hashlib.sha256(pdf.read_bytes()).hexdigest() != listed.get("sha256") or listed.get("architect") != a["architect"]:
            problems.append(f"{a['architect']}: {pdf.name} is not the file in portfolio_manifest.csv")
        shown = tools.find_architects_portfolio(a["architect"])["portfolio_pdf"]
        if f"{listed.get('pages')} page" not in shown:
            problems.append(f"{a['architect']}: PDF is there but find_architects_portfolio says '{shown}'")
        size = pdf.stat().st_size / 1_000_000
        print(f"OK      {a['architect']:16} {pdf.name} ({size:.1f} MB)")
    elif here:
        notes.append(a["portfolio_file"])
        print(f"MISSING {a['architect']:16} {pdf.name}")

contact = re.compile(r"[\w.+-]+@[\w-]+\.\w+|www\.|https?://|(?:\+92|\b0)3\d{2}[\s-]?\d{7}")
for file in ("architects.csv", "portfolios.csv"):
    text = (HERE / "demo_data" / file).read_text(encoding="utf-8")
    if contact.search(text):
        problems.append(f"{file} contains a phone number, email or website")

# Version 3: who got the visit reports.
read = lambda file: list(csv.DictReader(open(HERE / "demo_data" / file, encoding="utf-8")))
visits = {v["visit_id"]: v for v in read("site_visits.csv")}
for r in read("site_visit_reports.csv"):
    v = visits.get(r["visit_id"], {})
    receivers = [n.strip() for n in r.get("sent_to", "").split(";")]
    if v.get("homeowner_name") not in receivers:
        problems.append(f"report {r['report_id']} was not sent to the homeowner")
    # L5: the demo PDFs are not in git; isolate() makes them in the copy, from demo_data, when they are missing
    if not (Path(os.environ["BUILD_SMART_FILES"]) / r["pdf_file"]).exists():
        problems.append(f"report {r['report_id']}: {r['pdf_file']} is missing")
print(f"\nPDFs in the portfolios folder: {found} of {len(architects)}")
print(f"Projects in portfolios.csv: {len(projects)} "
      f"({sum(p['stage'] == 'Professional' for p in projects)} real client work, "
      f"{sum(p['stage'] == 'Academic' for p in projects)} academic)")
if notes:
    print("Copy the missing PDFs into the portfolios folder with exactly these names.")
    print("Without them the agent still works; it says the PDF is not on this computer.")
finish()
