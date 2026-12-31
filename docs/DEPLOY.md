# Putting Build Smart online (Streamlit Community Cloud)

What an online copy needs, and in which order.

## Creating the app

- Repository: the one with this code. The app that was handed in runs from the private working repository, and Community Cloud needs access
  to that. Main file: `app.py`.
- The libraries come from `uv.lock`: Community Cloud takes it before `pyproject.toml`.
- **Python: choose 3.14 under "Advanced settings".** When nobody chooses, Community Cloud takes 3.12. The Streamlit
  docs describe this choice only while the app is being created. The checks run on 3.14.
- Settings go in the "Secrets" box (in "Advanced settings", or later in the app's settings), one line per setting: the
  name, an equals sign and the value in quotes. Never put a value in git.
- There is nothing to set for the MCP server or the time: the app starts its own server, and both use Pakistan time by
  themselves (UTC+5), also on a host that runs in UTC.

## Required settings

| Setting | Why |
|---|---|
| `BUILD_SMART_DEPLOYED=yes` | The login page says that this is a demo copy and that made-up details are enough |
| `GEMINI_API_KEY` | The chat cannot answer without it |
| `APPROVAL_SECRET` | Signs the email approval links and the activity log, and hides who a lesson came from. Any long random text; keep it the same, because old links and the saved log do not fit another one |
| `ADMIN_PASSWORD_HASH` | The admin login. Make it with `uv run make_admin_hash.py`. Without it the admin panel stays locked |

## The 15 portfolio PDFs

They belong to the architects, so they are not in git. The online copy brings them from a private dataset on Hugging Face
(`portfolio_fetch.py`) and keeps only a file whose size and sha256 are those in `portfolios/portfolio_manifest.csv`: another PDF under the
same name is never shown.

1. On your computer: `uv run check_portfolios.py`. It must end with "all passed": then the 15 files are the checked copies.
2. In the private dataset, "Files and versions", upload the 15 PDFs from `portfolios/` (not the folder `uploads/`).
3. Make a token that can only read this dataset. This address fills in the form; look at it, then press "Create token":
   `https://huggingface.co/settings/tokens/new?tokenType=fineGrained&displayName=build-smart-online&repos=dataset:OWNER/NAME&repoPermissions=repo.content.read`
4. Put two lines into the "Secrets" box, and the token nowhere else: `PORTFOLIO_DATASET` with the name of the dataset (OWNER/NAME), and
   `PORTFOLIO_TOKEN` with the token (it starts with hf).
5. After the start: Admin panel, People, Portfolios says "15 of 15 are here", or which one is missing and why.

Without these two settings a portfolio card says that the PDF is not there. The quick summary always works.

## Who may open it

The app takes over the setting of the repository: from a private repository it is private too, and only invited email addresses can open it.

1. **By email address (first choice).** In Streamlit: the app, "Share", invite the addresses. Every visitor signs in with that address.
2. **By a link with a code**, when the addresses are not known. The copy that was handed in uses this way. `uv run invite.py YOUR-APP.streamlit.app`
   makes a code and prints the lines for the "Secrets" and the link. Paste the lines there, then "Reboot app". Open the app yourself, without the
   code: the page must show nothing but the question for it. Only then, under "Share", make the app public. The link is for the invited people;
   the code is part of it. A full stop or a bracket that was copied behind it does no harm. To shut the door again, put another code into the Secrets and reboot, or make the app private.

The code is not a login. Homeowner, architect and admin still need their accounts.

**For people who only test it:** with `DEMO_DOOR=yes` the login page of each screen has buttons that open a demo account without a password:
Hamid Raza or Ali Khan, the architect of each of them, up to three more architects for whom something waits, and the admin panel. So one
person can send a request on one side and answer it on the other. Accounts that people made themselves are never among them. It works only
together with the access code. Take the line out, and the buttons are gone. All testers share these few accounts, so the command also prints
two lines that give one account more room: 90 messages an hour and 200 calls a day. The whole app stays at its 300 calls a day.

## Optional settings (leave one out to keep its default)

| Setting | What it does, and the default |
|---|---|
| `ADMIN_USERNAME` | The admin's user name (admin) |
| `APP_URL` | The address the email buttons open. Set it to the online address when emails are on; without it they point to this computer |
| `EMAIL_ADDRESS`, `EMAIL_APP_PASSWORD` | A separate demo email account, to send the site visit emails for real. Without both, the emails are only kept in the app's outbox |
| `ARCHITECT_INBOX` | Where the architects' emails go in the demo (without it, to `EMAIL_ADDRESS`) |
| `SMTP_HOST`, `SMTP_PORT` | Another mail server (smtp.gmail.com, 587) |
| `SLACK_BOT_TOKEN`, `SLACK_APP_TOKEN` | Both together switch the Slack bot on (off without them). Use a Slack app of its own for the online copy, never the one of the laptop: with the same tokens in two places Slack gives each message to only one of them. README, "Build Smart in Slack" |
| `PORTFOLIO_DATASET`, `PORTFOLIO_TOKEN` | Both together bring the 15 portfolio PDFs (see above) |
| `ACCESS_CODE` | The first page asks for this code (nothing is asked without it). See "Who may open it" |
| `DEMO_DOOR` | `yes`: buttons on the login pages that open the demo people without a password, only behind the access code (no) |
| `GEMINI_MODEL` | The main model (gemini-3.1-flash-lite) |
| `RAG_MIN_SCORE` | How close a rulebook section has to be to count, 0 to 1 (0.60) |
| `BUILD_SMART_MESSAGES_PER_HOUR` | Messages per chat in any 60 minutes (30) |
| `BUILD_SMART_MESSAGES_PER_10_SECONDS` | Messages per chat in any 10 seconds (5) |
| `BUILD_SMART_GEMINI_CALLS_PER_DAY` | Gemini calls a day for the whole app (300) |
| `BUILD_SMART_GEMINI_CALLS_PER_ACCOUNT_PER_DAY` | Gemini calls a day for one account (100) |
| `BUILD_SMART_CALLS_PER_MESSAGE` | Gemini calls for one message (8) |
| `BUILD_SMART_TOKENS_PER_MESSAGE` | Tokens for one message (100000) |
| `BUILD_SMART_SEARCHES_PER_DAY` | Rulebook searches a day for the whole app (300) |
| `BUILD_SMART_SEARCHES_PER_ACCOUNT_PER_DAY` | Rulebook searches a day for one account (60) |
| `BUILD_SMART_CHAT_DAYS` | How long a saved chat is kept (7) |
| `BUILD_SMART_HISTORY_TURNS` | How many of the last turns of a chat Gemini reads (10) |
| `BUILD_SMART_SIGNUPS_PER_HOUR` | New sign-ups in one hour (20) |
| `BUILD_SMART_SIGNUPS_PER_DAY` | New sign-ups in 24 hours (30) |
| `BUILD_SMART_PKR_PER_USD` | Rupees per US dollar, for the admin's cost view (276) |
| `BUILD_SMART_TODAY` | For tests only: fixes the app's date. Do not set it online |

## What the app writes

The repository holds only the source. The app writes these while it runs:

| Where | What |
|---|---|
| `data/` | The records (built from `demo_data/` on the first start), saved chats (`data/chats/`), once-only keys, the connections to Slack, the chosen languages, Gemini use counters, the activity log with its copies (`data/activity_archive/`), the sign-up switch, the list of uploaded portfolios, and lock files |
| `agreements/` | Agreement PDFs |
| `reports/` | Site visit report PDFs and their photos (`reports/photos/`) |
| `drawings/` | The drawings the architects sent (PDFs); the five of the demo project come back from `demo_drawings/` |
| `portfolios/uploads/` | Portfolio PDFs that architects upload |
| `outbox/` | Emails, when real sending is not set |
| `logs/` | What the guards blocked, and one line per Gemini request (no message text) |
| `learning/` | Lessons, errors and feedback |
| `.approval_secret` | Made only when `APPROVAL_SECRET` is not set |
| `knowledge/index.json` | Written again only when it does not fit the rulebook. This file is in git |

## The disk online is not permanent

Community Cloud does not promise to keep files the app writes. After a restart or a reboot, expect the records to begin
again with the demo data: new accounts, bookings, chats, uploads and the activity log are gone, and the daily counters
start at zero. The connections to Slack are gone too, so a homeowner gets a new code. An app with no visitors for 12 hours goes
to sleep, and its Slack bot with it. The bot starts again with the first visit of the page, so open the page once before you
show it in Slack. The 15 portfolio PDFs
come again from their private dataset. A lasting disk or a database is needed before real use.

## Many people at once, and an update while people use the app

Tried on 28 December 2026 on a computer with two cores, with the app started as it runs online and a script in the place of Gemini.

- Ten people at the same time (five homeowners, four architects, the admin) need less than 900 MB of memory for a moment, and 350 to
  450 MB after they have left. It does not grow from round to round. Community Cloud gives an app at least 690 MB and at most 2.7 GB,
  so a few people at once are fine.
- New code in the running app: a Yes card that was waiting, an answer that was being made and a new login all went on, and the request
  was saved once. While the files change, a page can show an error for one or two seconds; then reload it. Community Cloud can also
  start the app anew with an update. Then everybody logs in again, and the demo data is back.
