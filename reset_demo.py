# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Put the demo data back to its starting state.

    uv run reset_demo.py

It copies every CSV file from demo_data into data, and removes the files a demo made: new
agreement and report PDFs (like A004_Kamal_Shah.pdf or R003_Hamid_Raza.pdf) and the report
photos the architect page saved, and the portfolio PDFs architects uploaded. The demo PDFs (A001 to A003, the template, R001 and R002) and
any other file stay. Use it before a demo or a presentation, so the chats work exactly as they
did in testing, and before you upload the project anywhere.

Version 9: the demo dates move to today (the demo was written for 25 November 2026), the demo
agreement and report PDFs are made again with the moved dates, and the architects' free slots
are made for the next 30 days from their working hours. Use it before every presentation.

Phase 9a: the live demo of the hiring rule is C011, Danish Mirza with Areeba Ahmad: an accepted meeting
two days in the past that the architect has not confirmed. Hiring is refused, then Areeba Ahmad presses
Meeting held (architect side), then the hire request goes through. The other past meetings are
confirmed in meeting_confirmations.csv.
"""

import console
import tools

console.utf8_output()   # phase 5: emoji and Urdu also through a pipe on Windows
import accounts   # noqa: E402

for added in accounts.added_architects():   # phase 13c: said before it is done, as the admin's reset button does
    print(f"Warning: {added['architect']} ({added['architect_id']}), added by the admin, will be removed with their "
          "working hours, slots and login.")
for line in tools.reset_demo_data(move_to_today=True):
    print(line)
print("Done. The demo data is back to its starting state.")
