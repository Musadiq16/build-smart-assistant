# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Phase 9b: make the demo logins. YOU run this once; the assistant never runs it and never sees a password.

    uv run make_demo_logins.py            first time
    uv run make_demo_logins.py --again    make new passwords (the old list stops working)

What it does:
  - makes a random password (14 letters and digits, easy to copy) for each demo homeowner (HO001...) and each architect
    (AR001...) in demo_data/;
  - writes ONLY the bcrypt hashes into demo_data/homeowners.csv and demo_data/architect_logins.csv (accounts made here
    never have to change the password at the first login, so the list keeps working for every grader);
  - writes the plain list (login and password) ONLY to local_notes/demo_logins.txt, which git must ignore. If git does not
    ignore local_notes/, it stops before doing anything;
  - prints counts only, never a password.
Keep local_notes/demo_logins.txt private: give it to the graders yourself. The reset button puts these hashes back, so the
list stays valid. The demo email addresses are made up, on the reserved .invalid domain.
"""
import csv
import secrets
import string
import subprocess
import sys
from pathlib import Path

import accounts

HERE = Path(__file__).parent
DEMO = HERE / "demo_data"
LIST = HERE / "local_notes" / "demo_logins.txt"
ALPHABET = string.ascii_letters.replace("l", "").replace("I", "").replace("O", "") + string.digits.replace("0", "").replace("1", "")
LENGTH = 14


def password() -> str:
    return "".join(secrets.choice(ALPHABET) for _ in range(LENGTH))


def read(name: str) -> tuple[list[str], list[dict]]:
    with open(DEMO / name, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        return list(reader.fieldnames or []), list(reader)


def write(name: str, columns: list[str], rows: list[dict]) -> None:
    with open(DEMO / name, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def main() -> int:
    again = "--again" in sys.argv
    ignored = subprocess.run(["git", "check-ignore", "-q", "local_notes/demo_logins.txt"], cwd=HERE).returncode == 0
    if not ignored:
        print("Stopped: git does not ignore local_notes/. Add 'local_notes/' to .gitignore first. Nothing was changed.")
        return 1
    columns_h, homeowners = read(accounts.HOMEOWNERS)
    columns_a, architects = read(accounts.ARCHITECTS)
    if not again and (LIST.exists() or any(r.get("password_hash") for r in homeowners + architects)):
        print("Demo logins were made before. Run with --again to make new passwords (the old list stops working).")
        return 1
    accounts.ROUNDS = 12
    lines = ["Build Smart demo logins (made-up accounts, private: do not commit, do not post).", "",
             "HOMEOWNER CHAT: log in with the email and the password", ""]
    for row in homeowners:
        plain = password()
        row["password_hash"], row["must_change"] = accounts.hash_password(plain), "no"
        lines.append(f"  {row['name']:<16} {row['email']:<34} {plain}")
    lines += ["", "ARCHITECT SIDE: log in with the login name and the password", ""]
    for row in architects:
        plain = password()
        row["password_hash"], row["must_change"] = accounts.hash_password(plain), "no"
        lines.append(f"  {row['architect']:<20} {row['login_name']:<22} {plain}")
    lines += ["", "ADMIN PANEL: the user name and password you chose with make_admin_hash.py", ""]
    LIST.parent.mkdir(exist_ok=True)
    LIST.write_text("\n".join(lines) + "\n", encoding="utf-8")
    write(accounts.HOMEOWNERS, columns_h, homeowners)
    write(accounts.ARCHITECTS, columns_a, architects)
    print(f"Made {len(homeowners)} homeowner logins and {len(architects)} architect logins.")
    print("Hashes are in demo_data/. The list with the passwords is in local_notes/demo_logins.txt (private).")
    print("Now run once: uv run reset_demo.py. The app reads the accounts from data/, and only the reset brings the new hashes there.")
    return 0


if __name__ == "__main__":
    import console
    console.utf8_output()
    sys.exit(main())
