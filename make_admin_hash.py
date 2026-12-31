# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Phase 9b: make the hash of the admin password for .env. You run it; nobody else sees the password.

    uv run make_admin_hash.py

It asks for the new admin password twice (what you type is not shown) and prints ONE line:

    ADMIN_PASSWORD_HASH='...'

Paste that line into your .env file (replace the old ADMIN_PASSWORD_HASH line), together with ADMIN_USERNAME=admin, or put the
same two settings in the app's Streamlit secrets on a server. The single quotes are needed because a hash holds dollar signs.
The password itself is never printed or saved anywhere. Never put the .env file or the hash in git or in a chat.
"""
import getpass
import sys

import accounts


def main() -> int:
    first = getpass.getpass("New admin password (not shown): ")
    problem = accounts.password_problem(first)
    if problem:
        print(problem)
        return 1
    if getpass.getpass("Again: ") != first:
        print("The two passwords are not the same. Nothing was made.")
        return 1
    print("\nPut this line in .env (and ADMIN_USERNAME=admin):\n")
    print(f"ADMIN_PASSWORD_HASH='{accounts.hash_password(first)}'")
    return 0


if __name__ == "__main__":
    import console
    console.utf8_output()
    sys.exit(main())
