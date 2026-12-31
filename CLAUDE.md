# Build Smart AI Assistant

A Gemini tool-calling agent for homeowners and architects (Edversity capstone).
Before every task, read docs/PLAN.md (what we build and what is next) and
docs/REVIEW_FINDINGS.md (mistakes found by the review: never repeat them).

## Commands
- Install: `uv sync`
- Run the screen: `uv run streamlit run app.py --server.address 127.0.0.1`
- Offline checks, no key, 15 to 70 minutes: `uv run check_all.py`
- Live checks with Gemini (use the free daily limit): `uv run check_all.py --live`, or one chat: `uv run chat_check.py --chat K`
- Move the demo story to today: `uv run reset_demo.py`
- After a rulebook change: `uv run rag.py --build`

## Stack
- Python 3.11+, uv, Streamlit, google-genai (Gemini function calling), pydantic, reportlab.
- Records are CSV files in data/; demo_data/ is the clean copy. Rules live in code
  (tools.py, architect.py, guards.py, agent.py), never only in the prompt.

## Rules
- Gemini only chooses a tool; Python checks every rule before anything is saved. Keep it so.
- Do not change the core logic (hiring rule, slot rules, the agreement decision lock)
  unless the task asks for it.
- Only change what the task needs. List anything else you noticed at the end.
- Before any change of a screen read docs/DESIGN.md: the colours, the parts and their rules. Use a part that is there before you make a new one.
- A new or changed part is described in docs/HOW_IT_WORKS.md. The README stays short: what the app does, not how it grew.
- Ask me before adding a library or deleting a file.
- A new feature or anything with choices: plan first, ask me questions, wait for my OK.
- Every bug fix gets a regression test that fails before the fix.
- All demo data is made up. Never add real customer data, phone numbers or email addresses. Demo accounts need an
  email: use made-up ones on the reserved `.invalid` domain only (for example `ali.khan@demo.invalid`).
- Text the user sees: simple English (or the user's language), no em dashes.

## Secrets
- Never open, print, copy or commit `.env` or `.streamlit/secrets.toml`.
- Never commit: .env, .venv/, learning/, outbox/, local_notes/ (the private demo login list is
  `local_notes/demo_logins.txt`), any plain list of logins or passwords, the value of ADMIN_PASSWORD_HASH,
  .approval_secret, reports/photos/, .agents/, .claude/, any PDF in portfolios/ or its subfolders, data/.demo_day. The only bcrypt hashes
  allowed in git are in demo_data/homeowners.csv and demo_data/architect_logins.csv.

## Done means
- `uv run check_all.py` ends with 0 failed, and you show me its summary table.
- You say what you could not check. Never say a test ran if it did not.

## After every finished task
1. Scan the files to be committed for keys, passwords and tokens.
2. Commit with a clear message, run the secret scan again, and push to the private GitHub repository.
3. Report back as a short table: step, result, key numbers.

## Gotchas
- Run commands from D:\BuildSmartAgent\build-smart-agent.
- Tests run on temporary copies; they must never write into data/, agreements/ or reports/.
- With BUILD_SMART_TODAY in .env the demo never moves to today; keep that line commented out.
- Stop any app or server you start for a check when the check ends.
- Streamlit stops a page at its next drawing or look into `st.session_state` when the person presses something. Inside a turn
  (`app.ask`) use neither; draw through `live_steps.Page`.

## Kept from the old CLAUDE.md

- If the secret scan finds a key or password, stop and tell me instead of committing.
- At the end of each task, tell me the commit message and confirm the push worked.
- The working repository is private, and this is its public copy. The same care holds for both: the secret scan runs before every push, and
  nothing from the "Never commit" list, no real personal data and no real phone number or email address may ever be
  committed (a commit cannot be taken back from the history).
- What the secret scan checks. Scan every file git would commit
  (`git ls-files --cached --others --exclude-standard`), never the ignored ones, and never print a
  real value in the chat. Look for:
  - Google / Gemini API keys: text starting with `AIza`
  - `GEMINI_API_KEY=` or `EMAIL_APP_PASSWORD=` with a real value (placeholders like
    `paste_your_key_here` or `your key` are fine)
  - `password`, `secret`, `token` or `api_key` set to a quoted value
  - Gmail app passwords (four groups of four letters near "password", "app", "smtp" or "gmail")
  - Other keys: `sk-...`, GitHub tokens (`ghp_`, `gho_`, `github_pat_`), `AKIA...`,
    `-----BEGIN ... PRIVATE KEY-----`
## Every report

- At the end of every report, add a section "Changes I made that you did not ask for" and list each one (the file and one line on why), or write "None".
- An old check that is removed or replaced is always named in the report, with the reason.
