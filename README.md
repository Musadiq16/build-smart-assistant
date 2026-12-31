# Build Smart AI Assistant

An AI agent that takes a homeowner in Pakistan from the first question to a signed agreement, the drawings and the visits on the
building site, in English, Urdu or Roman Urdu. **The AI only proposes the next step. Python code checks every rule, and nothing is
saved before the person says yes.**

![The start page in English and in Urdu](docs/pictures/start.png)

A capstone project for the Edversity course "Agentic AI & Automation". It runs on a laptop with the real Gemini, and online on Streamlit
Community Cloud ([docs/DEPLOY.md](docs/DEPLOY.md)); the people who test it have the link. All homeowners, bookings and projects in it are made up.

This is the public copy of the private working repository (219 commits since 30 November 2026), without its history.

## A first look in five minutes

The link that came with the project carries an access code, so it opens with one press. On each side there are buttons under "Look around
without a password". When nobody has used the app for 12 hours, the host puts it to sleep: press *Yes, get this app back up!* and wait a
minute or two. When somebody has tried a step before, *Reset demo data* in the admin panel, under *Demo and about*, puts everything back.
On a phone, the two arrows at the top open the side panel with the three sides.

1. **Homeowner:** press *Hamid Raza*. The page begins with his next step: a drawing waits for his answer. Open it, then approve it or ask for a change.
   Press *Status* on top of the page: the whole project at one look.
2. Go back to *Chat* and write "I need an architect for my 10 marla house in Karachi". Press *Book* on a card, choose a day and a time, and say yes.
3. **Architect:** choose *Architect side (demo)* on the left. The architect you wrote to stands there now: open that page and accept the request.
   Back on the homeowner's side the answer is under *Updates*. Now write "I cannot come to my meeting, can we do it another day?", choose a time,
   and answer that wish on the architect side.
4. **A site visit, from both sides:** on the architect side log out and press *Ar. Fahad*. On the card of Zainab Iqbal's visit press *Create site
   visit report*: the day, some notes, a photo. Look at the finished PDF and send it. In the homeowner chat log out and press *Zainab Iqbal*: the
   orange line on top says that a report has come. (*Nadia Ali* has an agreement to accept or reject.)
5. **Administrator:** choose *Admin panel*, then *Projects*. One press opens a whole project: people, agreement, drawings, visits, reports. The tab
   *Site visits* shows every visit: who with whom, how far it is, and its report.

## What it does

**The homeowner** writes in the chat, or in Slack.

- Find an architect by city, kind of work, rate and free time, and look at the architect's own portfolio. The assistant shows facts and never ranks anybody.
- Book a consultation, only at a time that is really free. When it is not, the reply gives the reason and the nearest free times.
- Hire the architect, once the architect has confirmed that the meeting was held. Read the agreement, then accept or reject it.
- Get the drawings in four stages. Approve a drawing, or write in one's own words what should change. Every version stays.
- Ask for a site visit and read the report with its photos.
- Ask for another time when one cannot come to a meeting or a visit. The old time stays until the architect agrees. When the architect cannot
  come, the architect suggests a time, and the homeowner decides.
- See where the project stands: the steps that are done, whose turn it is, and whether something runs late. The answer comes from the records, so
  it is there also when Gemini is busy. The page *Status* shows the same without a question.
- Ask about rules and fees. The answer comes from a written rulebook, with its source, and says so when the rulebook has no answer.

**The architect** signs up with a portfolio and then works on a page without AI: answer requests, confirm meetings, send agreements,
drawings and reports with photos, look after the portfolio. For a site visit the architect approves the day or gives another one, writes the report on
the card of that visit, looks at the finished PDF and sends it.

**The administrator** sees what waits for whom, every project and every site visit in full, usage and cost, errors, and a log of every action; answers the
sign-ups of architects; and can warn or block an account when somebody reports a problem.

A consultation without typing: the architects as cards, free days and times as buttons, the card that asks, and what was saved.

![Four steps from the list of architects to a saved request](docs/pictures/by_clicks.png)

A site visit from both sides: the card of an approved visit (1), the report in three parts (2), the finished PDF before it is sent (3), and
the line that the homeowner sees on top of the chat (4).

![The architect's card, form and last look, and the homeowner's news](docs/pictures/site_visit.png)

The page *Status* (1): what is done, whose turn it is, how far the drawings and the work are. Another time for a visit: the homeowner picks a free
one (2), and the architect takes it or keeps the old one (3).

![The status of a project, the card for another time, and the architect's answer](docs/pictures/status.png)

| Drawings, version by version | One project, for the administrator |
|---|---|
| ![A drawing that waits for the homeowner's answer](docs/pictures/drawings.png) | ![One project in full](docs/pictures/admin_project.png) |

## How it works

```mermaid
flowchart TD
    W["Website"] --> O["One message<br/>limits, private numbers hidden"]
    S["Slack"] --> O
    O --> G["Gemini<br/>names a tool and its inputs"]
    G <--> M["MCP server: five tools<br/>rules in Python: login, calendar, project"]
    M -->|"would save"| C["Card: Waiting for your OK"]
    C -->|"Yes"| D[("Records")]
    G --> K["Reply check<br/>names, times, amounts, claims"]
    K --> A["Answer on the page or in Slack"]
    P["Architect's page and admin panel<br/>no AI, the same rules"] --> D
```

| Tool | What it can do |
|---|---|
| `find_architects` | search, free times, a portfolio |
| `consultation` | book, list, ask for another time, ask the architect to confirm that the meeting was held |
| `hiring` | send a hire request, show the agreement, accept or reject it, list, the status of the whole project |
| `site_visit` | ask for a visit, ask for another time or answer one, visits and reports; show, request, change or approve drawings |
| `rules_and_fees` | answer from the rulebook: 60 sections, found by words (BM25) and by meaning (embeddings) together |

- **One place for the tools.** `tool_specs.py` names every tool, action and input. The MCP server, the agent and the tests read it.
- **One door for every channel.** The app starts its MCP server itself, over standard input and output, so it has no network address.
  The page and Slack go through the same rules.
- **No agent framework.** The loop is written by hand in `agent.py`, so every step can be tested and explained.

[docs/HOW_IT_WORKS.md](docs/HOW_IT_WORKS.md) describes every part in detail.

## What keeps it safe

- The model has no rights. It can only name one of five tools, and the account comes from the login, never from the message.
- Everything that saves waits on a card. A yes works once, also after a restart or in two windows at the same moment.
- Every reply is checked before it is shown: no invented name, price or time, no "booked" without a booking, no phone number, no link.
- Text that other people typed reaches the model marked as data. Lines that give it orders are taken out, also when they are written in signs that
  nobody sees.
- Passwords are bcrypt hashes. Five wrong tries lock a name for five minutes. Each person sees only their own records.
- Limits for each message, account and day keep the use of the model under control. One switch in the admin panel stops the assistant at once;
  everything without AI goes on.
- Keys live only in `.env` or in the secrets of the host. A scan runs before every push.
- What the agent is made of stays inside. The code runs on the server, so a browser gets the finished page and nothing else. A message that asks
  for the agent's instructions or tools gets a fixed answer, and code compares every reply with them before it goes out (`kept_inside.py`).

## How it is tested

| Layer | Who plays the model | Command |
|---|---|---|
| 39 offline scripts, about 7,300 checks | a script with fixed answers | `uv run check_all.py` (no key, 15 to 70 minutes) |
| Twelve attacks | a script that is fooled on purpose | `uv run attack_check.py` |
| Random presses on all three sides | a script that always says the same | `uv run random_presses.py` (two minutes, another way every time) |
| Live questions | the real Gemini | `uv run check_all.py --live` (uses the free daily limit) |

An answer that a homeowner marks as not good, a reply that code had to correct and a failed test all become lessons. The administrator sees
the open problems, first the one that happened to the most people. A person repairs the cause, and the question becomes a test. The
assistant never changes its own rules.

The errors found so far stand in [docs/REVIEW_FINDINGS.md](docs/REVIEW_FINDINGS.md), each with its fix and a check that failed on the old
code, or with the reason why it is still open. The offline checks also run on Linux on GitHub.

## How to run it

You need Python 3.11 or newer, [uv](https://docs.astral.sh/uv/) and a key for the Gemini API (the free plan is enough).

1. `uv sync`
2. Copy `.env.example` to `.env` and put your key in it: `GEMINI_API_KEY=your key`. The key stays there: never in code, a screenshot or a chat.
3. `uv run make_admin_hash.py` asks for a password for the admin panel and prints one line for `.env`. Only the hash is kept.
4. `uv run reset_demo.py` makes the demo data, with dates around today.
5. `uv run rag.py --build` makes the index of the rulebook (one request to Gemini). Without it the search by words answers alone.
6. `uv run streamlit run app.py --server.address 127.0.0.1` starts the app at http://127.0.0.1:8501, reachable only from this computer.

As a homeowner you can sign up with your own made-up details. The passwords of the demo people are private; the repository holds only their
bcrypt hashes. `uv run make_demo_logins.py --again`, and then step 4 once more, gives you new ones in `local_notes/demo_logins.txt`.

The 15 portfolio PDFs belong to the architects and are not here either: without them the app still works, and a card offers the one-page
summary.

**Build Smart in Slack** is off until two tokens are set, also in the online copy. The steps are in
[docs/HOW_IT_WORKS.md](docs/HOW_IT_WORKS.md#switching-it-on). **All settings** stand in `.env.example`, each with its meaning.

## What is where

| File or folder | What it is |
|---|---|
| `app.py`, `one_turn.py`, `agent.py` | the page; one message and its answer, for the page and for Slack; the loop with Gemini |
| `tool_specs.py`, `mcp_server.py`, `mcp_link.py`, `tools.py` | the tools: their names, the MCP server, the app's link to it, the rules behind them |
| `start_cards.py`, `architect_cards.py`, `time_picker.py`, `cards.py`, `card_look.py` | the start page, architects and free times as cards, the card that asks for a yes, and the look of all of them |
| `project_status.py`, `status_ui.py` | where a project stands: the answer from the records, its card and the page *Status* |
| `new_time.py`, `new_time_ui.py`, `time_words.py` | another time for a meeting or a visit, asked by the homeowner: rules, buttons, and which messages ask for it |
| `rag.py`, `knowledge/` | the rulebook and its search |
| `reply_rules.py`, `guards.py`, `guard_rails.py`, `kept_inside.py`, `limits.py` | the checks before and after the model |
| `architect_page.py`, `architect_signup.py`, `drawings.py`, `visit_time.py`, `visit_report_ui.py`, `portfolio_store.py` | the architect's side |
| `admin_page.py`, `admin_dashboard.py`, `admin_projects.py`, `admin_today.py`, `admin_feedback.py`, `conduct.py` | the administrator's side |
| `learning.py`, `improve.py`, `report.py`, `feedback_tests.csv` | what went wrong, for the team, and the questions of repaired problems |
| `slack_bot.py`, `slack_link.py`, `slack_manifest.json` | Slack |
| `demo_data/`, `demo_drawings/`, `agreements/`, `reports/` | made-up data and files for the demo |
| `test_*.py`, `*_check.py`, `check_all.py`, `random_presses.py` | the checks |
| `docs/` | [every part in detail](docs/HOW_IT_WORKS.md), [the plan](docs/PLAN.md), [findings and lessons](docs/REVIEW_FINDINGS.md), [going online](docs/DEPLOY.md) |

## Limits and next steps

- The records are CSV files. A free host may lose what the app wrote, so an online copy goes back to the demo data after a restart. Next: a database.
- The free plan of Gemini fails now and then. A second model answers then, and the app says plainly when nothing was saved.
- The sign-up does not check that an email address belongs to the person. That comes before real use.
- The architects are 15 practising people, with their consent. Phone numbers, emails and names of clients are covered. Homeowners, bookings,
  prices of projects, agreements and drawings are made up, and the agreements are no legal advice.

## Licence

Copyright (c) 2026 Musadiq Saeed. All rights reserved. The team of the course may read, run and assess the project. Copying it, using a part of
it in another product or rebuilding it from this code, by hand or with an AI tool, needs the written permission of the author: [LICENSE](LICENSE).

Built by Musadiq Saeed with Claude Code and Claude, from his own tasks and decisions, and reviewed with Google Antigravity.
