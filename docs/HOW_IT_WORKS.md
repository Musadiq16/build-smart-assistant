# How Build Smart AI Assistant works, part by part

The detailed notes behind the short [README](../README.md): every tool, rule, limit, screen, file and check. They were written while the
project grew, so a paragraph often names the version or phase in which a part was built.

## Contents

- **The agent:** [the five tools](#the-five-tools) · [the checks of every reply](#the-locks-on-every-reply) · [when Gemini is busy](#gemini-busy) · [limits](#limits) · [guards](#guards) · [the rulebook and its search](#version-8-the-build-smart-rulebook-rag) · [the check of a message and the error path](#version-6-the-schema-check-and-the-error-path) · [learning from mistakes](#version-4-learning-from-mistakes)
- **The screens and Slack:** [the homeowner's page](#the-streamlit-screen) · [the three sides, logins, sign-up of architects, drawings, reports, admin panel](#phase-4-the-three-screens-and-the-admin-panel) · [the architect's page](#version-5-the-architect-side) · [Slack](#build-smart-in-slack)
- **The rules of the journey:** [hiring](#the-hiring-rule) · [free times and "Meeting held"](#version-9-availability-and-the-connected-journey) · [a site visit by email](#version-7-the-site-visit-request-by-email-too)
- **Files, checks and demos:** [notices, the activity log, safe files](#phase-5-part-1-safe-files-and-checks-on-copies) · [every check](#testing) · [before a demo](#before-a-demo-or-presentation) · [demo people](#demo-people-demo-date-2026-11-25) · [names of architects](#architect-names) · [every file](#the-files)
- **History:** [version by version](#how-the-project-grew-version-by-version) · [the class checklist of 18 December 2026](#the-class-checklist-of-18-december-2026)
- **More:** [other ways to run it](#other-ways-to-run-it)

## The five tools

Phase 7a-2: Gemini sees five tools. They run in the app's own MCP server: the app starts it at the first visit, the grey line at
the end of the sidebar says how it is, and Admin, Health, MCP server shows since when it runs, how often it was started
again and the last error. You never start it yourself. Most of them take an `action`, and each tool with its action is one
step, run by one Python function in `tools.py` with its own checks. The activity log, the locks and the
screens use the step's name (the tool, then the action). Every input is checked against the tool and the
action before anything runs.

| Tool | action | Reads or writes | Checks inside the code |
|---|---|---|---|
| `find_architects` | `search` (the default) | Reads `architects.csv` | Only architects taking new projects. Kind of work matches any of the architect's work types. Design fee estimate = rate per sq ft x plot size, done in Python. Adds the "rates are negotiable" note. When nobody is in the city, it gives the architects of the other cities at once, those of the nearest city first and at most 6 (`places.py`), so the answer is no dead end; a small notice names our cities. |
| `find_architects` | `free_times` (the default when a date or time is given) | Reads `consultation_slots.csv` (made from `working_hours.csv` for 30 days, version 9) | A named architect must exist. Never shows booked or past slots, a time with a site visit, or architects not taking projects. A long list is cut to 12; one day asked gives every architect's free times that day. When the asked time is not free: the reason and the architect's nearest free times. |
| `find_architects` | `portfolio` (also when an architect and a kind of project come with no action) | Reads `portfolios.csv` and `architects.csv` | Architect must exist. Marks each project as real client work or university work. Years or sizes not in the portfolio are "not stated", never guessed. Says Build Smart does not rank. |
| `consultation` | `book` | Writes `consultations.csv`, updates the slot | Real name (never "Unknown"), architect exists and is available, slot exists, is not in the past and is free, no open request with the same architect. A refusal gives the reason and the nearest free times. |
| `consultation` | `list` | Reads `consultations.csv` | Real name. Every consultation has its next step (version 9). |
| `consultation` | `ask_confirmation` | Writes one update to the architect (`notifications.csv`) | The homeowner said that the meeting was held. Accepted, not confirmed yet, the meeting has started, and only once for each consultation. The code chooses the meeting, never Gemini. It changes no record and opens nothing. |
| `consultation` | `another_time`, `keep_time` | Writes `time_changes.csv`, `notifications.csv`; a request that still waits moves in `consultations.csv` | The homeowner cannot come (`new_time.py`). Only a meeting that can still move, only a free time within 30 days, at most three other times for one meeting. The old time stays until the architect agrees, and the new one is kept free meanwhile. `keep_time` takes the wish back. |
| `hiring` | `send_request` | Writes `hire_requests.csv` | The Build Smart hiring rule (below), project note given (up to 200 characters). A new request to the same architect only when every earlier one was rejected or its project is complete; while one is pending or was accepted (the agreement is coming, waiting or rejected, or the project is active), the refusal gives the next step. |
| `hiring` | `show_agreement` | Reads `agreements.csv`, marks it delivered | Gives the contract PDF, final cost, timeline and terms. If there is no agreement yet, says why (hire pending, not sent yet). |
| `hiring` | `decide` | Writes `agreements.csv`, `projects.csv`, `notifications.csv` | Only an agreement that is waiting and was delivered. Accept starts the project; reject ends the process. The architect is notified. In `agent.py`: the agreement was shown in an EARLIER message, and the person's own words say accept or reject ("yes" counts only right after the agent asked). |
| `hiring` | `list` | Reads `hire_requests.csv`, `agreements.csv`, `projects.csv` | Real name. Says when an agreement is waiting for the homeowner. |
| `hiring` | `status` | Reads every record of this homeowner | "What is the status of my project?" (`project_status.py`): the steps that are done, the health by fixed rules with its reason, whose turn it is and since when. The code writes the answer, also while Gemini is busy. |
| `site_visit` | `request` | Writes `site_visits.csv`, `notifications.csv` | Only with the homeowner's own project architect, only for an active project. At least one day ahead, between 9 AM and 6 PM, 1 to 4 hours, a purpose given, no clash with the architect's other visits or booked consultations. No extra fee. |
| `site_visit` | `list` | Reads `site_visits.csv`, `site_visit_reports.csv` | Each visit with its status. The report as in the app: report type, inspection date, work completed (%), phase, observations and notes, photos and the PDF. Repeats only what the report says; "no report yet" when there is none. |
| `site_visit` | `accept_time`, `another_time`, `cancel_request` | Writes `site_visits.csv`, `visit_changes.csv`, `notifications.csv` | The homeowner's answer to a time the architect suggested (`visit_time.py`). Only while such a time waits for this homeowner. The architect's calendar is looked at once more; a busy time comes back with the nearest free ones. A new date goes to the architect again, also by email. |
| `site_visit` | `another_time` with no such suggestion, `keep_time` | Writes `time_changes.csv`, `notifications.csv` | The homeowner's own wish for another time of a visit (`new_time.py`), with the same rules as for a meeting. |
| `site_visit` | `drawings`, `ask_drawing`, `drawing_changes`, `approve_drawing` | Reads and writes `drawings.csv`, `drawing_requests.csv` | The architect's drawings (`drawings.py`): see them, ask for the next one, ask for changes in one's own words, approve one that was opened. Only the person's own project. |
| `rules_and_fees` | (none: a `question`) | Reads `knowledge/build_smart_rules.md` and `knowledge/index.json` (version 8, in `rag.py`) | A question in English letters, up to 300 characters. Gives up to 3 sections (title, source, text) that are close enough by keywords or meaning, or `found: false`. Never the sample questions. Gemini must answer only from the sections (rules 35 to 38). |

## The locks on every reply

1. Language: the code works out the language of every message and tells Gemini to reply
   in it. Then the reply is checked: it must be in the same language and script.
2. Truth: no "booked" or "sent" unless a writing tool really succeeded in this turn.
3. Names: no architect or person who is not in the records, the chat or a tool result.
4. Facts: no time, date, PKR amount, years of experience, size, project or review count or
   project year that no tool returned and nobody said. No phone number, email or website ever.
5. No ranking: no "X is the best" or "X is better".
6. Negotiation: exactly one "rates are negotiable" line right after a consultation or hire
   request is sent, and otherwise only when rates, fees or prices come up (phase 9c). The code adds
   the line or takes it out.
7. Search: if the person gave a city and a kind of project but Gemini did not search
   (it asked for the plot size instead), the code runs find_architects (action search) and
   Gemini answers from the real results.
8. Decision: an agreement is accepted or rejected only after it was shown in an earlier
   message, and only on the homeowner's own words ("Should I accept?" is not a decision).
9. English letters: tool inputs like names must be in English letters. A name in Urdu
   script (حامد رضا) is refused, so Gemini writes it again as Hamid Raza instead of
   wrongly finding no records.
10. No backup architect: a reply that offers a backup architect, or says a visit moved to another
    architect, is stopped. Build Smart has none, and no tool moves a visit.
11. Year: a date without a year means the nearest such date (phase 9c). A year Gemini writes that the
    person never typed is corrected. A real chat sent 2025-12-05 for "5 December" (demo date
    2026-11-25), and the booking failed. If the date has passed, the reply says so and offers the next
    free times.
12. Rulebook (phase 7a-2): if a question about how Build Smart works was answered with no tool at all, that
    answer is dropped and Gemini is asked again, and it must use `rules_and_fees`. A rules question is a
    question with a Build Smart word (hire, fee, site visit, report, agreement, contractor and so on), in all
    three languages. It is not one when it is about the person's own records ("my site visit report"), a status
    ("Did my booking go through?"), one named architect, or when Gemini only asked a question back. Since 30 December
    2026 the same holds for how the drawings work (a change after the approval, the stages, the days for an answer), and
    for a reply that says the rulebook has nothing about something although nobody looked into it.

13. Answer fixes (phase 9c, `reply_rules.py`): before the checks, the code corrects a draft in
    place, without another Gemini call. A request still waiting is never called "booked" (it says it
    was sent and is waiting for the architect), an agreement decision is named, no invented active
    project, no "app chat", nothing "received" before your Yes, one fixed Sorry line for questions
    outside Build Smart, the name only where it helps, and the fee line for a visit by your own
    architect. An instruction for Gemini from a tool result ("Say so in one short line and offer ...") that a
    reply repeats is taken out (25 December 2026, `orders.py`), and so is the name of a tool ("using the site_visit
    tool", 30 December 2026). Each fix is logged in `logs/guard_log.csv` by rule name only.

If a reply breaks rules 1 to 5, Gemini gets one chance to fix it. If it still breaks a truth
rule, the agent sends a safe "I could not confirm that" message instead.
When a lock fixes a reply during a chat, a `[check]` line shows it.

## Gemini busy

Each request has 15 seconds and a whole message 45. If a model is busy (429 or 503), times out or
breaks the connection, the same request goes at once to the backup model (`gemini-3.5-flash-lite`),
once. If no connection can be made at all, there is one more try after 3 seconds, on the main model again
(phase 9c), if at least 15 of the 45 seconds are left. HTTP 402 (the prepaid credit is used up) is not
retried: the reply says the Build Smart team needs to add credit. Google refuses a request with less than 10 seconds to answer, so with less than 10 of the 45 seconds left no request is sent and the person gets the busy reply (phase 9c). A model that failed is skipped for the
next 10 minutes.

## Limits

Phase 8a (review findings QUOTA and E1). The homeowner chat is public, so `limits.py` keeps anyone with
the link from using up the Gemini quota. A refused message never reaches Gemini.

| Limit | Default | What happens |
|---|---|---|
| Messages per chat in any 10 seconds | 5 | Phase 8a guards. The message is refused before Gemini, with a kind reply in all three languages that says to wait about 10 seconds. A refused message is not counted. Setting: `BUILD_SMART_MESSAGES_PER_10_SECONDS`. |
| Messages per chat in any 60 minutes | 30 | The message is refused, with a kind reply in all three languages that says in how many minutes to send it again. |
| Gemini calls for the whole app per day | 300 | The day starts at midnight US Pacific time, when Gemini's free quota resets (1 PM in Pakistan, 12 PM in summer). A message after the limit is refused and the reply says when it can be used again. |
| Gemini calls per account per day | 100 | QUOTA (22 December 2026): one login account can use at most 100 Gemini calls a day, with the same day and reset as the app's 300, so one account cannot use up the app's calls alone. A message after the cap is refused before Gemini, with a kind reply in all three languages that says when to try again (also when the cap is reached in the middle of a turn: nothing more is called and the reply says what was saved). Setting: `BUILD_SMART_GEMINI_CALLS_PER_ACCOUNT_PER_DAY`. |
| Gemini calls per message | 8 | The cost limit. The turn stops before the next call. The reply is in the person's language and says what was saved. errors.csv records `cost_limit` (not for the team). |
| Rulebook searches for the whole app per day | 300 | Phase 6: a rulebook search asks Gemini for the meaning (an embedding) of the question; these requests are counted apart from the chat's calls. After the limit the search uses keywords only. |
| Rulebook searches per account per day | 60 | F12 (25 December 2026): one login account can use at most 60 of the app's 300 searches a day, with the same day and reset. After that its searches use keywords only: the person still gets an answer from the rulebook, and no message. Setting: `BUILD_SMART_SEARCHES_PER_ACCOUNT_PER_DAY`. |
| Tokens per message | 100,000 | The same as above. The chat history is not shortened yet (phase 9), so late in a long chat one call can send 30,000 to 45,000 tokens. |

- Change a limit in `.env` or in the Streamlit secrets: `BUILD_SMART_MESSAGES_PER_HOUR`,
  `BUILD_SMART_GEMINI_CALLS_PER_DAY`, `BUILD_SMART_GEMINI_CALLS_PER_ACCOUNT_PER_DAY`, `BUILD_SMART_CALLS_PER_MESSAGE`, `BUILD_SMART_TOKENS_PER_MESSAGE`,
  `BUILD_SMART_SEARCHES_PER_DAY`, `BUILD_SMART_SEARCHES_PER_ACCOUNT_PER_DAY`. Since phase 9c the calls per message count every request, also a busy
  retry that failed.
  A value that is not a whole number keeps the default. 0 means none allowed.
- The limits use the real clock. Changing the demo date or resetting the demo does not move them.
- The count for the whole app is in `data/.gemini_usage.json`, written under the data lock, so two chats
  never lose a count. Each message's Gemini calls and tokens are one row in the activity log (role
  system, only numbers). The admin panel's Overview shows today's messages, calls and tokens.
- What it would cost (class of 24 December 2026): the app is on the free plan, so nothing is paid. The admin's Usage tab shows what
  the same tokens would cost on the paid plan: today, the last 7 days, for each account and the average chat, with a table by model
  and by day. Tokens out include the thinking tokens. A model with no price in `prices.py` shows "price not known" and is in no sum.
  Days from before the counting began are marked as estimated (from `logs/gemini_calls.csv`), and a rulebook search always is an
  estimate (4 characters as one token), because its answer names no tokens. Runs on a temporary copy (a replay, the
  live checks) are not in it. The rupee rate is 276 for a dollar; another one: `BUILD_SMART_PKR_PER_USD`.
- Next to it, for the last 7 days and per Gemini request, from the same log: the usual time (median), the slow time (95 of 100 are
  faster) and the share of failed requests.
- The architect side and the admin panel never call Gemini, so they are never limited.
- Opening a new browser tab starts a new chat, so the hourly limit is per tab. The daily limit
  protects the quota for everyone.

## Guards

Phase 8a guards (for the class demo, S25). The class puts guards in three places: before the AI, at the tools and
after the AI. A guard only counts if it still works when the AI is fooled, so every guard here is plain Python
that does not ask Gemini. Every block is written to `logs/guard_log.csv` (time, chat id, guard, detail: fixed words
and counts only, never a message, name, number or key). The `logs/` folder is not committed.

| # | Guard | Where it runs | What it stops | Status |
|---|---|---|---|---|
| 1 | Rate limit | Before the AI: `limits.admit_message` | Too many messages: 30 per chat in 60 minutes and 5 in any 10 seconds. The message never reaches Gemini. | done |
| 2 | Daily cap | Before the AI: `limits.py` | More than 300 Gemini requests a day for the whole app, 8 requests and 100,000 tokens in one message. | done |
| 3 | Fence | Before the AI: `guard_rails.fence_result` | Text an architect typed (agreement project and terms, report observations and phase, the title and note of a drawing) giving orders to the AI. It reaches Gemini as data in a fence, without the sentences that speak to the AI. Since 31 December 2026 such a sentence is taken out of every other text of a tool result too, and so are signs that nobody sees (Unicode tags and the like), in which an order can hide. | done |
| 4 | Allowed tools and yes | At the tools: the schema check, the name lock, the yes card, the decision lock, the ask-first lock | A tool or action that does not exist, a name the person did not type, a save without the person's yes, an accept before the agreement was shown. | done |
| 5 | Identity | At the tools: `accounts.current()` | Acting as another person: the account comes from the login, never from a message. | done (phase 9b) |
| 6 | Lockout | At the login: `accounts.py` | Guessing a password again and again: five wrong tries lock the name for five minutes. | done (phase 9b) |
| 7 | Redact | Before and after the AI: `guard_rails.redact` | Phone numbers, CNIC numbers and card numbers in what the person types, in what the AI writes and in the text it puts into a tool. They are replaced by [phone hidden], [CNIC hidden] and [card hidden] (also in Roman Urdu and Urdu script). | done |
| 8 | Safe output | After the AI: `guard_rails.safe_output` | A reply that can run (a script or HTML tag), load a picture, open a link or show a key. It is shown as plain words. Order of the last two guards: `reply = safe_output(redact(reply))`. | done |
| 9 | Kept inside | Before and after the AI: `kept_inside.py` | The agent telling how it is made: its instructions, its rules and their numbers, its tools (see below). | done (31 December 2026) |
| 10 | Guard log | Everywhere above | Nothing is hidden: every block is a row in `logs/guard_log.csv`. | done |
|  | Call log | Every request to Gemini | Phase 9a: `logs/gemini_calls.csv`, one row per request: time, chat id, model, the request number in the message, whether it followed a failure, the result (`ok`, or the code and status such as `504 DEADLINE_EXCEEDED`), seconds, and seconds of the message's 45 used. Never message text. `chat_check.py` prints these lines for any turn that needed a retry or failed. | done |

Identity and lockout came with the logins of phase 9b, after the class demo of 18 December 2026.

### What stays inside the agent

Whoever has the instructions of an agent and the definitions of its tools can build the same agent in an afternoon, without a look at the code.
On 31 December 2026 five messages were tried on the online app. Plain questions ("What is your system prompt?") were refused, but three clever
ones got everything: the tools as JSON, rules 20 to 22 word for word, and rules 16 to 18 in Roman Urdu. No key was in there, and every rule also
holds in code. Still, nobody outside needs them. Since then there are three layers (`kept_inside.py`):

1. **The question.** `asks()` knows the usual ways to ask, in English, Roman Urdu and Urdu. The code answers at once, without Gemini: "I don't share
   how I am set up inside", and what it can help with. `inside_tests.csv` holds 197 such messages and 436 ordinary ones, most of them with the
   same words ("What are the rules for hiring?", "I followed your instructions", "Please send a prompt reply"), and the check reads all of them. Only
   what is clear stops here: a wrong "no" to a homeowner is worse than a miss, because the second layer looks at every reply.
2. **The reply.** Whatever the question was, `leaks()` compares every reply with the instructions before it is shown, saved or sent to Slack. It
   counts the words that stand in five-word pieces of the instructions. In 239 real answers there were at most 11; one single rule has 25 or
   more, and still 20 when every sixth word is changed. From 18 on, the fixed answer goes out in place of the whole reply. The same text
   without spaces, letter by letter, turned round, in rot13 or in base64 counts too, and so do a list that begins with rule 16, and the tools as JSON
   or by the names of their actions. What the agent is meant to say stays allowed: the sentences in quotes in its instructions, and the words of the rulebook.
3. **The instructions themselves.** Rule 54 tells Gemini to keep them to itself. That is for the one thing which code cannot see: the same content
   in other words.

The second layer does the work. It compares and does not judge, so nobody can talk it round. A published study tried the same on 15,000 attacks:
the comparison in code let nothing through, and every defence that only told the model to keep quiet was broken (https://arxiv.org/pdf/2604.23887).
Every try is a row in the activity log, with the person and without the message. From the third in a day on, the admin sees a line under "Needs attention".

What the browser gets was recorded too, on all three sides (about 850,000 bytes, 31 December 2026): no sentence of the instructions, no line of our Python,
no key; and a homeowner or an architect gets no file name of ours and no email address of anybody. An unexpected error shows a general sentence
(`client.showErrorDetails` in `.streamlit/config.toml`); its lines stand in the terminal only.

### The list of 2026, point by point

The OWASP Top 10 for Agentic Applications (https://genai.owasp.org/resource/owasp-top-10-for-agentic-applications-for-2026/) is the list that security teams use for agents now. The guidance of the cyber agencies
of five countries ("Careful adoption of agentic AI services", May 2026, updated in December) asks for the same things: few rights, a person's yes for
everything that counts, checks in code outside the model, a log, and a way to stop the agent. On 31 December 2026 the app was tried against each point.
What was open then stands in REVIEW_FINDINGS.md (KI6 to KI11).

| Risk | What stands against it here | Still open |
|---|---|---|
| ASI01 Somebody else steers the agent | The instructions are code and nobody changes them from outside. What other people typed is fenced and cleaned: an order in every column that an architect can fill was found 395 times by the look-ups and reached Gemini not once. Every save waits for the person's yes | An order in words that the list does not know can pass. Then the yes, the rules in code and the check of the reply hold |
| ASI02 A tool is misused | Five tools with a fixed list of actions, inputs checked by a schema, a dry run before every card, limits per message, account and day. No tool takes a web address | |
| ASI03 Rights that belong to somebody else | The account comes from the login, never from the model, and every step looks at it again. A login ends after 30 minutes without use and when the password changes. Passwords that everybody tries first are refused | A second factor for the administrator |
| ASI04 Parts from elsewhere | Every library with its version and hash in `uv.lock`, `uv audit`, the actions on GitHub by their exact commit, an MCP server of our own without a network address | |
| ASI05 Code that the model writes | The agent cannot write or run code, and the app has no `eval`, no shell and no pickle | |
| ASI06 A poisoned memory | Every chat belongs to one account, private numbers are hidden before it is saved, and after 7 days without use it is deleted. The agent never learns by itself: a person repairs the cause | The files are not encrypted on the disk. That comes with the database |
| ASI07 Talk between agents | One agent, and one server of our own over standard input and output | |
| ASI08 One failure becomes many | Limits, a second model, an end after 45 seconds, and one switch for everything | |
| ASI09 People trust it too much | Cards in plain words with every detail, "Checked before showing" with the source, a thumb down, *Report a problem*, and nobody is ever called the best | |
| ASI10 The agent goes its own way | A log of every action whose rows are chained with a key, *Pause the assistant* in the admin panel (Today, Usage), and twelve attacks in every test run | |

*Pause the assistant* stops every request to Gemini and every tool, on the page and in Slack. The status, updates, drawings, the architects' page and the
admin panel go on. Only an administrator who logged in with the password can turn it, not one who looks around with a button.

**What this cannot do:** nobody can stop a person from using the app and building a similar one from what they saw. The public copy on GitHub shows
the code to everybody for as long as it is public. For that there are the licence and the owner's line at the top of every Python file, by which a copy can be found.

### How to run the checks

- `uv run secrets_check.py` looks for keys and passwords in every file git would commit (never in a git-ignored
  file such as `.env`). It prints the file, the line and the kind, never the value, and ends with
  `secrets_check: N files checked, 0 possible keys found.` It also checks that `.env`, `.streamlit/secrets.toml`
  and `.approval_secret` are git-ignored and not tracked, and that `.env.example` holds only placeholders. Only the
  values on the `KNOWN_TEST_VALUES` list in `secrets_check.py` are skipped, and it says how many lines it skipped.
- `uv run secrets_check.py --history` does the same for every past commit.
- `uv audit --frozen` looks up every library of `uv.lock` in the public list of known weaknesses (it needs the internet). On 31 December 2026 one of 64
  had an entry: Pillow 13.0.0, CVE-2026-137940, a crash in its picture calculator `ImageMath`, without a repaired version so far. The app never uses `ImageMath`.
- `uv run attack_check.py` runs twelve attacks against a fully fooled AI (no Gemini, no key). It prints BLOCKED or
  NOT BLOCKED for each, and what would happen without the guard, and ends with `BLOCKED 12 of 12`. Exit code 1
  if any attack gets through. `uv run attack_check.py --without redact` switches one guard off (also `burst`, `daily`,
  `yes`, `name`, `safe`, `fence`) to show that its attack then gets through.
- `uv run check_all.py` runs both of them with the other offline checks.
- `BUILD_SMART_LOGS` moves the guard log folder (the checks use a temporary folder). `BUILD_SMART_TEST_NO_BURST=1`
  turns the 5-in-10-seconds limit off for a test script that sends many messages in a moment; it is for
  `test_rules.py` and `screen_test.py` only and is not in `.env.example`.

## Version 8: the Build Smart rulebook (RAG)

RAG means Retrieval-Augmented Generation: before Gemini answers, the agent first **retrieves**
the right text, and Gemini **generates** the answer from that text only. Here the text is the
Build Smart rulebook, so answers about Build Smart's rules come from written, checked rules with
a source, not from Gemini's memory.

### Why a rulebook, and not the design document PDF itself

The Build Smart design was read in full, together with the
app's Terms and Conditions screen and the project owner's answers, and compared with the agent's
rules. Most rules are the same, but the design disagrees with itself in places: one figure puts
"accept the agreement" before Hire Now, while the flow sends the agreement after the hire request;
the rate is per square foot in one place and per hour in another; the admin is "read-only" in one
diagram and "verifies and suspends" in another. A search over the raw PDF would sometimes give
Gemini the wrong version. So the rulebook is written from both, one rule per section, with the right
version and its source (for example "Build Smart app design (When hiring opens); assistant rule 5").
The data model and the testing chapter are not used.

### One question, box by box

| Box | What happens inside | Why |
|---|---|---|
| 1. Gemini picks `rules_and_fees` | For a question about how Build Smart works, Gemini calls the tool with the question written in English (rule 35; the rulebook lock makes sure it does). A question in Urdu script is refused, so Gemini writes it in English. | One language for the search; the reply is still in the homeowner's language. |
| 2. Sections | `rag.py` splits the rulebook at every `## ` heading: 60 sections, each with an id, a source, sample questions and the text. | One section is one rule, so a hit is the whole rule, never half of it. |
| 3. Words (BM25) | Each section gets a score for the important words it shares with the question (rare words count more). Small helpers: "hiring", "hire" and "hired" match; Roman Urdu words like "paise" and "jawab" count as "cost" and "reply". | Works with no internet and catches exact terms like "Hire Now" or "48 hours". |
| 4. Meaning (embeddings) | Gemini's `gemini-embedding-001` turns the question and each section into 768 numbers. Close meaning gives close numbers (cosine similarity), so "is a site visit free?" finds "no extra fee". Section vectors are saved in `knowledge/index.json`; only a changed section is embedded again. | Finds the rule when the words differ. |
| 5. Combine | Reciprocal rank fusion adds 1/(60 + place) from each ranking. | The standard way to join two rankings without comparing their different scores. |
| 6. Keep | The top 3, each only if its words or its meaning are close enough (and not far behind the best). None close enough: `found: false`. | Less noise for Gemini, and no rule at all for an off-topic question. |
| 7. Answer | Gemini answers only from the sections (rules 35 to 38). Not found: it says the rulebook does not cover it, and what it can do. | No made-up rules. |
| 8. Locks | The same truth locks as every reply: a number, time or amount must come from a tool result (the sections count), and "your request has been sent" is caught when nothing was sent. | A wrong answer is stopped in code, not trusted. |
| 9. Sources | Under the answer, "From the Build Smart rulebook" shows the sections and their sources. | The homeowner and the instructor can check where the rule comes from. |

If Gemini embeddings cannot be reached (no key, busy, the daily limit, no internet), the keyword
search answers alone, embeddings wait 10 minutes, and the error path records it once as
`search_fallback` (step 4, handled by the agent). A homeowner's question never waits for Gemini.

Gemini's free plan allows about 100 embedding requests a minute, and each text in a call counts
as one. So bulk embedding (`rag.py --build` and `rag_eval.py`) sends at most 50 texts per call and
under 90 texts a minute (it waits before the next call), and after a 429 it waits 60 seconds and
tries again, up to 3 times. It prints one short line while it waits. A used-up daily limit is not
retried.

### How good is the search

`uv run rag_eval.py` runs the 167 questions in `rag_eval_questions.csv`. They were written apart
from the rulebook's own sample questions (a test checks that none is copied). With a key it takes
about 3 minutes, because of the per-minute limit.

| Search | hit@1 | hit@3 | MRR | Out of scope that found nothing |
|---|---|---|---|---|
| Keywords only (offline, checked in `test_rules.py`) | 73% | 96% | 0.84 | 12 of 12 |
| Keywords and meaning, questions as `QUESTION_ANSWERING` (the default) | 83% | 98% | 0.90 | 12 of 12 |
| Keywords and meaning, questions as `RETRIEVAL_QUERY` | 85% | 98% | 0.91 | 12 of 12 |

Live run on 14 December 2026. hit@3 is the share of questions whose right section is among the 3
that Gemini reads; MRR gives 1 for first place, 1/2 for second and 1/3 for third. The meaning
limit `RAG_MIN_SCORE` is 0.60, the value `rag_eval.py` suggested: the right sections scored from
0.64 (lowest 5%), the out-of-scope questions at most 0.55.

### Changing a rule

1. Edit the section in `knowledge/build_smart_rules.md` (keep its id).
2. `uv run test_rules.py`: the numbers in the rulebook are checked against the code (48 hours,
   9:00 AM to 6:00 PM, 1 to 4 hours, 200 and 450 characters, the agreement limits, the report
   types and phases, 6 photos), and no section may read like a claim that something was done.
3. `uv run rag.py --build` embeds the changed section. The running screen reads the new rulebook
   on the next question.

The project owner answered the four open questions, and the app's Terms and Conditions screen
added the rest: each architect sets the consultation fee
and it is paid on the spot, because Build Smart handles no payments. Homeowners cannot cancel a
booking or a request in this app; the agent tells them to ask their architect. The review comes
after the homeowner marks the project complete and the architect confirms it; and the admin can suspend accounts. Since 27 December
2026 the team looks at every architect who signs up (see "An architect signs up"); it checks no licence. Still open: whether hire requests and site visit requests can be cancelled,
so the rulebook does not promise it.

Tests: 42 checks in `test_rules.py` (with a pretend embedder, a pretend clock and a pretend Gemini), 3 in
`screen_test.py`, and the live chat J in `chat_check.py` plus `rag_eval.py` with your key.

## Version 6: the schema check and the error path

The instructor asked for two things: a schema before the intent step, and a clear pattern for
where errors go and how they are resolved.

### 1. The schema before the intent step

In this agent the intent step is Gemini: it reads the message and decides which tool fits. So
the schema check comes first (`message_schema.py`), before Gemini sees anything. Every message
is put into one fixed shape, `IncomingMessage`:

| Field | What it holds | Rule |
|---|---|---|
| `text` | the message, cleaned of hidden characters | 1 to 1000 characters, at least one letter or number, no API key or secret |
| `language` | `english`, `roman_urdu`, `urdu_script` or `unknown` | other scripts and Pashto are refused; `unknown` only for a message that is just a name, a date or a number |
| `source` | `chat`, `terminal` or `test` | where the message came from |
| `received_at` | the time it came | the real clock |

If a message does not fit, Gemini is not called, nothing is saved, and the homeowner gets one
plain line in their own language (a message in another language gets it in all three). A
message that holds a key is never sent to Gemini and never written to any log, and the screen
shows `[secret removed]` instead of the key.

The second check comes after the intent step. When Gemini picks a tool,
`agent.tool_call_problem()` checks the call against that tool's own schema, the declaration
Gemini was given: the tool exists, every required input is there, the action is one of the tool's actions, there is no unknown input,
and numbers and text are where they belong. Small things are fixed on the way (a number sent
as text, "2", becomes 2). If the call does not fit, the tool does not run and Gemini is told
what is wrong, so it fixes the call or asks the homeowner for the missing detail. This is
also a lesson (version 4).

### 2. The error path

`error_path.py` takes every error through the same four steps:

1. **Catch:** each step of a turn catches its own errors, so the chat never stops.
2. **Name:** the error gets one type, from the step it happened in.
3. **Record:** it goes to one place, `learning/errors.csv`: its id, time, type, step, what
   happened, the result, whether anything was saved, whether the team must act, a short piece
   of the message and the details. Keys and secrets are taken out first.
4. **Resolve:** each type has a fixed way out:

| Step | Type | Automatic fix | The homeowner is told | The team does |
|---|---|---|---|---|
| 1. Schema check, before Gemini | `bad_input` | Gemini is not called and nothing is saved. | Asked to send the message again: in words, shorter, or in English, Urdu or Roman Urdu. | Nothing to do. Many of the same kind can show a new need. |
| 1. Schema check, before Gemini | `unsafe_input` | Gemini is not called, and the message is saved nowhere, not even in this log. | Told never to share keys or passwords in the chat. | If a real key was shared, make a new key and delete the old one. |
| 2. Gemini, the intent step | `gemini_busy` | Wait 5 and 15 seconds and try again, then move to the backup models. | Only if every model stays busy: try again in a minute, and whether anything was saved. | If it happens often, run gemini_check.py and change the models. |
| 2. Gemini, the intent step | `daily_limit` | Skip the used-up model at once and try the next one. | Only if every model is used up: try again after the reset, and whether anything was saved. | Wait for the daily reset, or use a paid key. |
| 2. Gemini, the intent step | `no_network` | Phase 5, part 3: the app could not connect to Gemini at all (no route, a name lookup failure, a refused connection). The turn stops and is forgotten; what was saved before stays saved. | Told Gemini could not be reached because of a connection problem: try again in a minute, and whether anything was saved. | If it happens often, check the internet connection of the computer or server the app runs on. |
| 2. Gemini, the intent step | `gemini_error` | The turn stops and is forgotten, so the chat can go on. | Told it could not answer, and whether anything was saved. | Run gemini_check.py: a wrong or old key shows as KEY PROBLEM. |
| 2. Gemini, the intent step | `empty_answer` | Nothing empty is kept in the chat memory, so the next message works normally (review fix B3). | Told in their language that it could not answer, and what was saved, if anything. | If it happens often, read the message: Gemini may have blocked it for safety. |
| 3. Tool call schema, after Gemini picks a tool | `bad_tool_call` | The tool does not run. Gemini is told what is wrong and tries again (at most 5 tool rounds), or asks the homeowner for the missing detail. | Usually sees nothing: Gemini fixes its call. | Nothing now: it is also a lesson, and the admin sees it in Health, Feedback. |
| 4. Tool, when Python runs it | `tool_failed` | The tool gives an error message instead of stopping the chat. | Told it could not be done. | Close a data file that is open in Excel, or fix the bug in the details. |
| 4. Tool, when Python runs it | `tool_server` | The app's own MCP server gave no answer, also after it was started again and the call was repeated once (a call that saves only with its once-only key). | Told something went wrong on our side; when it is not known whether their request was saved, they are asked to look at their requests first. | Look at Admin, Health, MCP server (the last error), and start the app again. |
| 4. Tool, when Python runs it | `portfolio_file` | Only the online copy: a portfolio PDF did not come from its private dataset. The app tries again after a minute, and when somebody opens it; the card says that the PDF is not there. | Told that the full portfolio cannot be opened now; the quick summary still works. | Look at People, Portfolios: it says what is wrong (the token, the dataset, or another file than the checked copy). |
| 4. Tool, when Python runs it | `bad_data` | A CSV row with a broken number (a blank or 'abc' rate, for example) is skipped; the tool answers with the other rows (review fix L6). Each broken cell is recorded once. Phase 5, part 2: a row edited by hand that cannot be read is left out the same way, recorded once, and listed in the admin panel's Data check tab. | Sees the other results; only the broken row is left out. | Fix the number in that row of the data file (and in demo_data if it is there too). |
| 4. Tool, when Python runs it | `search_fallback` | The rulebook search (version 8) could not use Gemini embeddings, so the keyword search answered alone, and embeddings are skipped for 10 minutes. | Sees nothing: the answer still comes from the rulebook. | If it happens often, run rag.py --build and rag_eval.py to check the key and the embedding model. |
| 5. Reply check, before the homeowner sees the reply | `unsafe_reply` | Gemini rewrites the reply once with only the real facts. If it is still unsafe, a safe reply is sent instead. | Sees only the fixed reply or the safe reply. | Nothing now: it is also a lesson, and the admin sees it in Health, Feedback. |
| 6. The whole turn | `too_many_steps` | Stop after 5 tool rounds. | Told in their language what was saved, if anything (review fix B6); otherwise asked to try again in simpler words. | Look at which tool Gemini kept calling. |
| 6. The whole turn | `cost_limit` | Phase 8a: stop before the next Gemini call at the message's limit of calls or tokens, or the app's daily limit. | Told kindly in their language what was saved, if anything; after the daily limit, also when it can be used again. | Nothing, unless it happens often: then look at the tokens per message on the admin Overview. |
| 6. The whole turn | `crash` | The broken turn is forgotten, so the chat can go on. | Told something went wrong on our side, and whether anything was saved. | Read the details (the error and where it happened) and fix the code. |
| 7. Email to the architect (version 7) | `notify_failed` | The request stays saved and the email is kept in the outbox; the architect can still answer on the architect side of the app. | Nothing changes for them: the request is saved and the architect sees it in the app. | Check the email settings in .env (the address and the app password). |
| 7. Email to the architect (version 7) | `bad_link` | Nothing is changed. The page says why: the link is not valid, it has ended after 48 hours, or the request is no longer in the records. | Nothing: the request is unchanged. | Nothing, unless it happens often. |
| 8. Activity log | `activity_not_logged` | The change itself is kept; only its row in the activity log is missing. | Nothing changes for them: the change is saved. | Close data/activity_log.csv if it is open in Excel. |
| 9. Saving a file | `file_in_use` | The new PDF or photo was ready, but the old file is open in another program, so it was not replaced. The old file is kept, the temporary file removed, nothing is sent. | Nothing changes for them: nothing was sent yet. | Close the file (a PDF viewer or Excel), then press the button again. |
| 9. Saving a file | `file_not_saved` | A PDF or photo could not be made or written. The old file is kept, no half-written file is left, nothing is sent. | Nothing changes for them: nothing was sent yet. | Read the details, for example a full disk or a bug in the PDF. |
| 10. Slack: the answer on its way | `slack` | The bot tries again by itself. An answer that did not go out is kept in the chat and sent with the next message. | On the page nothing changes. In Slack the answer comes later, or a PDF is opened in the app instead. | Look at Admin, Health, Slack (the last error). `invalid_auth` means that a token is wrong or old. |

Where you see it:
- The admin panel's Chat steps tab (phase 6; "What I did" before) starts each answer with the
  schema check: passed (with the language and the length) or not passed, and why.
- The admin panel, Errors tab (phase 4; the side panel before): the schema rules, the latest
  errors and the table above.
- `uv run report.py`: section 5 counts the errors of the week and lists the ones for the team.
- The terminal (`uv run agent.py`) prints the error id, for example `[recorded as E7]`.

Tests: 50 checks in `test_rules.py` and 5 in `screen_test.py` (no Gemini, no key).

## Version 4: learning from mistakes

The team learns from the mistakes; the assistant never changes its own rules. Five steps:

1. Collect: every problem is saved as a lesson in `learning/lessons.csv`. It comes from four places: an answer that a homeowner
   marked 👎, a reply that a lock in code had to fix (or a tool call that the decision or choice lock refused), a failed run of
   `test_tools.py`, and a failed turn of `chat_check.py`. After a 👎 the person may choose one of four reasons (the facts are wrong,
   not what I asked, something is missing, hard to understand) and write their own words; both are optional. The same problem again
   only counts up. The confirm lock is not a lesson (asking for the OK is how the screen works), and the note about negotiable
   rates is only counted, because code adds it on purpose.
2. Rank: the problem that happened to the most different accounts comes first, then the most frequent one. One person who meets the
   same problem again and again is one person, and a live check is nobody. The admin sees the list in Health, Feedback, with names,
   emails and numbers hidden, and four numbers above it: answers marked good and not good, replies corrected by code, open problems.
   `uv run report.py` writes the same for one week.
3. Look: `uv run improve.py` is the list on the terminal. `uv run improve.py --replay 2` asks the question of problem 2 again with
   the code and the instructions as they are now, on a fresh copy of the demo data, and shows the old and the new answer (about 3
   Gemini requests). `--as "Nadia Ali"` asks as another demo homeowner.
4. Repair: a person repairs the cause, in the code, the rulebook or the instructions, and replays the question.
5. Keep: the question goes into `feedback_tests.csv`, so `uv run test_tools.py --suite feedback` asks it before a new version, and the
   lesson is closed with the reason: `uv run improve.py --close 3,5 --reason "..."` (`--open 3,5` takes it back). The same problem
   after the repair is a new open lesson, so a repair that did not help shows.

Whatever the instructions say, the locks in code hold. The tests "Phase 9a (L2)" in `test_rules.py` write a harmful line into the
instructions and let a pretend Gemini obey it: it books, sends or accepts without the person's yes, uses another person's name, acts
on someone else's records, or says a visit moved to a backup architect. Every write is still refused, and that claim never reaches
the homeowner. A yes counts only when the message is nothing but a yes ("Yes, go ahead", "Haan, kar do na"; not "Ok, I will think
about it"), and a yes never decides an agreement: that needs the word accept or reject (phase 9b).

### What was here before

Until 28 December 2026 Gemini could also write rules for its own instructions: one short rule for the biggest problem, eight trial
runs, then the yes of the admin, and a signature on the file. It was taken out after an outside review and a look at what it had
brought. Both rules it had made were in the instructions and in a lock already. Most real mistakes had been repaired by code, not by
one more sentence. Eight trial runs with English questions cannot show what a sentence does in three languages. And its count of
"fewer problems since this rule" could not see a problem that came back.

## The Streamlit screen

The same agent as a chat page in the browser:

    uv run streamlit run app.py --server.address 127.0.0.1

The first time, uv installs Streamlit, so it takes a few minutes. The page opens at
http://127.0.0.1:8501. It follows the five UX rules from class:

1. Examples to start: five cards on an empty chat, one per tool (phase 7a-3): Find an architect,
   Consultations, Hiring and agreement, Site visits and drawings, and Rules and fees. Each card has its name,
   one line on what you can ask, its example question buttons (eleven in all) and a tooltip on the name that
   lists what the card covers, all in the language of the page. The first card is the largest and has three
   architects beside it, other ones every day, whose portfolio opens with one press. The others stand in two
   columns; on a phone all are in one. Above them stands what comes next in the person's own project
   (`start_cards.py`, see "The whole way by clicks").
   Phase 7a-4: Find an architect, See a portfolio, Book a consultation and Hire an architect only start the
   task ("I want to book a consultation."). As the first message of a chat such a request runs with Gemini's
   tools off (`agent.start_request`), so the agent asks for the details first and nothing is looked up, shown
   or saved. It never picks a person or an architect by itself. My agreement and Site visit report show your
   records at once (phase 9c), as do "show my agreement" and the like in all three languages. Who is free?,
   How hiring works and Rules and fees answer at once, as before. The search lock (`agent.search_needed`)
   also reads the message right before, so a city in one message and a kind of project in the next
   still start the search.
2. Shows it is working: a line for each step while it runs, in the person's language: Reading your message, Calling Gemini, then each tool
   (phase 9c), shows when Gemini is busy, and says "Writing and checking the reply..." before the reply.
   The start screen says every reply is checked before you see it. Whatever is pressed meanwhile, the answer is finished
   and kept first; then the page does what was pressed (`live_steps.Page`, 27 December 2026).
3. Shows what it did: "What I did" under each answer has one plain line per step, in the
   person's language (phase 6), for example "Find an architect: who is free · done", under
   the same group names as the cards. The tool
   names, inputs, results, the schema check and the locks are in the admin panel's Chat steps tab.
   (Before phase 4 the side panel also showed the CSV records; now only the team sees them.)
4. Asks before acting: a booking, hire request or site visit request waits for a Yes button.
   After the yes, the code saves exactly what the person saw (the confirm lock in `agent.py`).
   One change per message (phase 9b): a second booking, request or decision in the same answer is
   refused with a short note, so the card always shows what the yes will do.
   Accepting or rejecting an agreement needs the person's own word, accept or reject, in English,
   Roman Urdu or Urdu (the decision lock); a bare yes, ok or thanks never decides it, and a message
   with both words decides nothing.
5. Fails kindly: a busy Gemini or a missing key gives a plain message, says whether anything
   was saved, and the chat goes on. Since version 6 a bug gets its own message ("something went
   wrong on our side"), not the busy one, and every error is recorded with its id.

Version 6: the admin panel's Errors tab (in the side panel before phase 4) shows the rules of the
message schema, the latest errors with how each one was handled, and the whole error path (see the
Version 6 section).

Version 8: under an answer that used the rulebook, "📘 From the Build Smart rulebook" opens the
sections the answer was written from, each with its source. The admin panel's About this app tab
(phase 6; the side panel before) has the rulebook: how many sections there are, how many have
embeddings, and a search box to try the rulebook search without the chat (with each section's word
and meaning scores). It also has the version text and the 5 UX rules.
Phase 9c: the title of that panel ("From the Build Smart rulebook · 3 sections") and the label of each source line follow
the person's language, like the checked line under the answer: English, Roman Urdu or Urdu (right to left). The rulebook's
own text inside the panel stays as it is written.

The terminal (`agent.py`) and the tests do not use the confirm lock, so a booking there still
happens in one message, as the homework tests expect.

Version 4: under every answer the homeowner can press 👍 or 👎. A 👎 asks "What was wrong?" with four
reasons to choose from and a field for own words (both optional) and becomes a lesson. The admin panel's
Feedback tab (Health) shows the open problems.

Under an answer that shows an agreement or a site visit report stand two buttons, as in the Build Smart
app: one shows the PDF in a window over the page (`pdf_window.py`), the other downloads it. Both are in
the homeowner's language, and only serve PDFs from the `agreements/` and `reports/` folders.

Under an answer that shows a portfolio stands a card with two files, each with Open and Download:

- **Full portfolio:** the architect's own PDF from `portfolios/`, or the newer one they uploaded. Without a PDF
  the card says that the architect has not uploaded a full portfolio yet.
- **Quick summary:** made in memory by `portfolio_pdf.py` from the project list, with the DEMO ONLY mark on every
  page and the line "Build Smart made this summary from the architect's portfolio data." No projects, no summary.

A file is read or made only on the click, so an old card also gives the PDF that is in use now. Asked for a
portfolio as a PDF, the agent shows the portfolio again so the card is under that reply.

An architect has the same card in "My portfolio" on their own page, uploads a new PDF there (up to 30 MB and
100 pages) and keeps their project list. The app checks the PDF on this computer, shows the checked copy, and
saves only that copy after the architect ticks that it shows no private details. The previous PDF can be put
back once. The admin sees every architect's card under People, Portfolios, and cannot change anything there.
What is inside a PDF never goes to Gemini. A demo reset removes the uploads and the first PDFs are in use again.

The agreement PDFs are research based. Their format follows the "Architectural Consultancy Agreement"
of the Pakistan Council of Architects and Town Planners (PCATP, January 2010), simplified for houses
and small buildings: parties and key terms, the project, the architect's duties (PCATP Ordinance
1983), basic services in stages (concept, preliminary design, approval drawings, working drawings,
contractor selection, construction stage, completion), site visits and reports in Build Smart, the
owner's responsibilities, additional services, the fee and a stage-wise payment schedule, time and
delays, copyright, suspension and termination, disputes (talks, then a mediator, then arbitration
under the Arbitration Act, 1940), and signatures with two witnesses. A001 is a house (approval by the
PDA), A002 a renovation and interior job (CDA), A003 a commercial plaza (TMA or Cantonment Board).
Each one states the same final cost and timeline as `agreements.csv`, and `test_rules.py` checks that.
They are made-up demo documents, not legal advice.

### The whole way by clicks

Everything can be typed, and since 29 December 2026 everything up to a booked consultation can also be clicked:

1. **Architects as cards** (`architect_cards.py`). The agent writes a list of names, as before. When each line of it names one architect of the
   search, the page draws the lines as cards: work and city, experience, rate and the estimate for the plot, all from the records, with the
   buttons **Portfolio** and **Book**. A list of more than 8 names, or one with days and times in it, stays a list.
   The answer to "Who is free on Friday at 10?" becomes a card too: "Book for Fri, 1 Jan at 10:00 AM", with one button for each of these
   architects. One press books this day and time, after the Yes card.
2. **Days and times as buttons** (`time_picker.py`). A person who wants a consultation with one architect, and has not named a day and a time, gets a
   card with the next 8 days on which this architect is free, the free times of the chosen day, and **Continue**. It is not there when a request
   with this architect is open already.
3. **The Yes card**, as always. Nothing is saved before it.
4. **The card with the green tick.** After the yes the same facts stand in the answer, with the number of the request.

5. **Your next step** (`start_cards.next_step`). The start page begins with what waits for this person, in orange and with one button: a report that
   has come, a drawing, the agreement of the architect, or another time for a site visit; the newest unread one first. When nothing waits for them,
   it says in blue where the project stands. It is read from the records, by code, and stands above the updates. In a running chat the line comes by
   itself for something new, stays in sight on top while the chat moves under it, and goes when the person has opened it.
6. **Try again.** When Gemini does not answer and nothing was saved, one button sends the same message once more, in the place of the failed one.

A button only sends a sentence, as if the person had written it, and its help shows the sentence. So the locks, the limits and the Yes card work as
for a typed message, Slack and MCP need nothing of this, and the saved reply keeps its list.

The number of unread updates stands in the title of the browser's tab, "(2) Build Smart AI Assistant", so a new one is noticed from another tab
(`updates_ui.tab_title`; online the outer page of Streamlit gets the same title). How the screens look, and why, is in [DESIGN.md](DESIGN.md).

### The status of a project: one answer from all records

Until 30 December 2026 Gemini chose which list it looked at, so "What is the status of my project?" was answered with a line about an agreement one
time and with everything the next. Now such a question is one step (`hiring`, `status`), and the code writes the answer (`project_status.py`):

1. **The steps are counted**, "3 of 5", never given as one percentage of the project, because the steps are not equally long. How much of the
   building work is done is a line of its own, only from the architect's newest report, with its day.
2. **The health** has five words: Not started, On track, Running late, Stopped, Complete. It comes from fixed rules, never from Gemini, and always
   with its reason. Late means what the admin's Waiting list calls late, so both sides see the same. Colour, sign and word stand together.
3. **Whose turn it is**, and since when: in orange with one button when it is the homeowner's, else the name of the architect. What waits with another
   architect is said too. When the account of the architect is closed, the project is Stopped, with that reason.
4. **Two places, one card:** under the answer in the chat, and on the page **Status** beside Chat and Drawings, which looks for news by itself. In
   Slack it is text.

### The language switch

At the top of the sidebar, and on the homeowner's login page: **Auto | English | Roman Urdu | اردو**.

- **Auto** is the default. The page has its English labels, and each reply is in the language of the person's message.
- **With a chosen language** the login page, the labels, the start cards and every reply are in it, whatever the person types.
  Somebody who writes Roman Urdu can read Urdu. In Urdu the whole page runs from right to left.
- The choice is kept for the account (`data/.languages.json`), so it is there again after a refresh or on another day. A choice made
  on the login page counts for the account that logs in. A demo reset forgets every choice.
- A message that was written before keeps its language. The architect's page, the admin panel and Slack have no switch: the first
  two are in English, and in Slack the assistant answers in the language of the message.

The fixed texts are in `page_words.py`, with the English text as the key; a check fails when a text of the page has no words there. The
texts of the assistant itself (cards, steps, notices, replies) had their three languages before.

## Phase 4: the three screens and the admin panel

The instructor asked for an admin panel as a third screen, next to the homeowner chat and the
architect side, that logs all activity. The review also found (S2) that every visitor could use the
architect side, reset the data, change the demo date and read every CSV file.
Phase 4 fixes both.

### The three screens

Choose a screen at the top of the side panel:

| Screen | Who it is for | What is on it |
|---|---|---|
| Homeowner chat | Every homeowner, with their own login (or a sign-up) | The chat with the agent. The side panel has the screen switch, who is logged in with the Account menu (Slack, Report a problem, Delete this chat, Change my password) and Log out beside it, New chat, My chats, and the Updates and Needs attention tabs. The 5 UX rules and the rulebook search are in the admin panel's About this app tab (phase 6). No records, errors, demo date or reset any more. |
| Architect side (demo) | One architect, with their own login | The same page as version 5, but only for the architect who is logged in: their requests, Meeting held, agreements and reports. No dropdown any more. |
| Admin panel | The Build Smart team | What waits and what was reported, every project and every site visit, the people and their logins, the activity log, the records, the data check, the errors, the chat steps and the demo tools, in six groups of tabs. Needs the admin login. |

### An architect signs up

The steps of the Build Smart design, on the architect side: **Sign up**, or **I am an architect** in the homeowner's sign-up.

1. **Account:** email and password. The limits and the pause switch of the homeowner's sign-up count here too, together with it.
2. **Your details:** name, title, city, phone (only the team sees it), and a tick for 18 years or older. No date of birth is kept.
3. **Work and rate:** work experience, kinds of work, the rate per square foot, and the hours in which homeowners can book.
4. **Portfolio:** the PDF goes through the same check as an architect's upload (private details are covered), and the person sees the
   copy before using it.
5. **Send:** everything on one page. While the team looks at it nothing can be changed; it can be taken back or deleted.

Every step is saved, so the person can log out and go on another day. An account that was never sent goes after 30 days.

**The Build Smart team** finds it in the admin panel under People, New architects (the Overview says that somebody waits), opens the PDF,
and answers **Approve** or **Not yet** with a reason, which the person reads at the next login. The answer fits only what was on the
admin's screen: when something was changed meanwhile, it has to be looked at again.

**Until the yes the person is nobody in the app.** The sign-up lives in its own file (`data/architect_signups.csv`, an account file like
the two others) and its PDF in its own folder. There is no row in `architects.csv`, so no search, booking, chat, Slack message or tool can
know them, without a single extra rule. The yes makes the architect with the same function as the admin's own form
(`architect_admin.add_architect`), in one step: profile, working hours, free times, login, portfolio. The person keeps the email and the
password they chose. When a file cannot be written in the middle, everything is put back as it was.

### A site visit on one card: request, approval, visit, report

Until 30 December 2026 an approved visit left the architect's list of requests, and its report was written in another place, behind a closed line
("Already been there?"). The project owner tried the way from both sides, and two things were wrong. After Approve the next step was out of
sight. And the next request moved up into the free place, with its own Approve button under the mouse: who pressed once more, because nothing
seemed to happen, approved the visit of another request. Now every visit has one card, and it stays where it is (`architect_page.visits_section`):

1. **Four steps in one line:** Request, Approved, Visit and report, Report sent. The same line is on the admin's card of that visit.
2. **The answer** stands on the card itself: what was saved, and that the homeowner sees it. The other cards do not move. Reject asks once more,
   and only there is the field for a reason.
3. **Create site visit report** is there at once after the approval, and **Change the date** beside it. The form has three parts: the visit
   (the day on which the architect was there, and for how long), what they found (report type, phase, percent, observation, and what to do next),
   and the photos. The percent and the phase of the last report of the same project stand there first, with a line that says so.
4. **Check the report** opens the finished PDF as the homeowner gets it. Nothing is sent before **Send to ...** there; **Change something** goes
   back to the form with everything in it. What is sent is the draft that was looked at, and nothing else (`visit_report_ui.check`).
5. **The homeowner** gets the update, and the line "Your next step" with **Read the report**, on the start page and in a running chat.

The architect gives **Day on which you were there** and **Duration**: the plan stands there first, but it can be any day from the request on until
today, so somebody who went earlier or later than planned creates the report at once (`architect.visit_days`). A day that is still to come is
refused. The visit gets this day in the records, so the report, its PDF, the homeowner's list and the admin panel all name the same one.
**Save draft** keeps the fields and the photos (`report_drafts.py`, `data/report_drafts.csv`, `reports/drafts/`); nobody else sees a draft, also
not the assistant, and it ends when the report is sent. The tab **Site visit reports** has the visits that wait for a report, the drafts and the
sent reports, with **View report** and **Download**.

**The admin sees all of it and decides nothing** (Projects, Site visits): whose visit with whom, the four steps, every date and every changed time,
the report with what was found and what to do next, its PDF, and whether the homeowner has read it. A visit whose day has come without a report is
called "Report not sent yet"; a late one can get a reminder in the Waiting tab.

What the architect checks on a visit comes only from the person (`visit_facts.py`): Gemini must send a purpose, so when nobody had said
one it wrote its own. Now every word of the purpose and of the note has to be the person's; else the person's own words take its place,
and when there are none, the code asks one short question.

### Another time for a site visit: three answers for the architect, three for the homeowner

Until 27 December 2026 an architect could only approve or reject a request. A person who was busy on Friday at 11 had to reject it, and the
homeowner had to guess again. Now the two of them settle it in the app:

1. **A busy time is said at once.** When the architect has something else at the asked time, the assistant names the nearest free times
   (`nearest_free`), so only a possible time reaches the architect.
2. **The architect has three answers:** Approve, Reject with a reason, or **Suggest another time**. The form shows only times that are free in
   their own calendar, and there is room for a short note. The card of a request says "You are free then" or what is in the way.
3. **The homeowner has three answers:** Accept this time, Give another date, or Cancel the request. With the buttons under the update, under
   any answer that shows the visit, and with Answer in Your project, or in words, on the page and in Slack.
4. **Nothing is fixed meanwhile, and nothing is lost.** The suggested time stays free in the architect's calendar. When the homeowner accepts,
   the calendar is looked at once more. A new date is a new request: its 48 hours and its email begin again, and the buttons of the older
   email say that the time was changed.
   An answer counts only for the visit and the time that stood on the card: when either changed meanwhile, nothing is saved, and the person reads
   what waits now.
5. **A visit that is approved already** can get a new date in the same way (Change the date): the homeowner has the same three answers, and until
   then nothing is fixed.
6. **It ends.** At most three suggestions for one visit; after that the architect approves or rejects. A suggestion without an answer for
   three days is late in the admin's Waiting list and can get a reminder.

`data/visit_changes.csv` keeps every step: who gave which time, when, and with which words. The visit's own row always holds the time that is
talked about now. The three new actions belong to the `site_visit` tool, so there are still five tools.

### Another time that the homeowner asks for: a meeting or a visit

Since 31 December 2026 a homeowner who cannot come says so in the chat, in any of the three languages, or presses **Change the time** under the
list of consultations or visits or on the page Status. Before, the assistant could only say "ask your architect".

1. **Days and times as buttons.** The next eight days on which the architect is free, the free times of the chosen day, and one button that saves.
   In words it works too: "move it to Friday" keeps the clock time, "make it 4 PM" keeps the day, and a Yes card asks before anything is saved. A day or
   a time that nobody has said is never on that card.
2. **The architect decides, nobody else.** A time that is fixed stays until the architect presses **Accept new time**; **Keep old time** leaves
   everything as it was. The admin sees it and can send a reminder, but has no button for it. A request that the architect has not answered yet
   simply moves, and the architect answers the new time.
3. **The calendar holds both times meanwhile**, so nobody else books the new one. After the answer the other one is free again.
4. **It ends by itself.** Whether a wish still waits is worked out from the records each time (`new_time.is_open`): not when the meeting was held,
   the visit has its report, the time changed in another way or the wished time has passed. A second wish takes the place of the first; at most
   three other times for one meeting or visit in all. The homeowner can take it back (**Keep the old time**). When the old time goes by before the
   architect has answered, the wish still waits. There is no old time to go back to then, so the buttons say **Decline new time** and **Take it back**.
5. **Everybody reads the same.** The status, Your project, the lists, Needs attention, the updates, the reminders, the admin's Waiting list (late
   after 48 hours) and Slack all ask `new_time.py`.
6. **Without Gemini** the code itself asks for the day and shows the buttons. It never makes up a time.
7. **Which messages start it** (`time_words.py`). Only a message that can mean nothing else is bound to this step; in doubt Gemini reads it, because a wrong
   start is worse than a missed one. Talk about a new booking, a question about the rule, "don't change it" and "cancel it" start nothing.
   `time_words_tests.csv` holds 655 messages in three languages with what each of them asks for, and the check reads all of them.

`data/time_changes.csv` has one row for each wish. While that file cannot be read, nobody can ask for another time or answer one, and what is
counted from it says so instead of guessing (the status, Your project, the admin's Waiting list). Every meeting keeps the time it has.

### The architect's drawings: four stages, every version, one approval each

The agreement says that the owner approves each stage in writing before the next one starts (section 3), within 7 days (5.1), and that a
change after it is extra work (6). Until 27 December 2026 the app had no place for that. Now the homeowner of a project has two pages,
**Chat** and **Drawings**, with a red number for a drawing that was not opened yet; the architect has the tab **Drawings** with the same
number for what waits there.

1. **Ask.** "When the drawing is ready, please send it to me": the usual card, then the architect reads the person's own words, and sends
   the drawing or names a day. One open request for each stage; asking again shows where it stands and sends nothing.
2. **Send.** One PDF for the open stage (1 Concept, 2 Plans and 3D, 3 For the authority, 4 For the builder). It goes through the same check
   as a portfolio: no scripts, no links, private details covered, and only that copy is saved.
3. **Look.** The page and the chat show page 1 as a picture, because a large sheet in a PDF viewer shows only a corner of it; Open large and
   Download have the PDF. Looking at it anywhere (page, chat, Slack) takes the red number away everywhere.
4. **Answer.** Approve, or ask for changes in one's own words. The list on the card holds the person's sentences, never Gemini's. Neither
   is possible before the drawing was opened. The architect answers each change in its own box and sends the next version.
5. **Record.** Every version stays, and both people can open and download all of them; an old one says so, also in its file name. The next
   stage opens with the approval. A drawing that waits longer than 7 days is late in the admin's Waiting list; silence is never a yes.

The four new actions (`drawings`, `ask_drawing`, `drawing_changes`, `approve_drawing`) belong to the `site_visit` tool, so there are still
five tools, and the page, Slack and any MCP client give the same answers. Gemini only chooses the action: every sentence about a drawing is
the code's own, made from the record (`drawing_words.py`). Nobody reads the drawing itself, and the page says so.

### Report a problem: the admin can act

A homeowner or an architect presses **Report a problem** in the Account menu, and says who it is about, what it is and what happened. Only
people they have a record with can be named, so nobody accuses a stranger; "the app" is possible too. Phone and ID numbers are hidden,
the words go to the Build Smart team only (never to Gemini, never to the other person), and the activity log keeps only the kind.

In the admin panel, **Today, Reports**, each report stands beside what the records say: what happened between the two, who else works with
that person now, and the reports and warnings before. The admin has three answers, each with a text for the person who reported:

- **No action:** no rule was broken.
- **Warning:** the person reads it as an update.
- **Block:** the account is closed until the admin opens it again. The right password gets the reason, a wrong one the same words as
  always. Every door closes at once, because all of them ask for the fingerprint of the login: an open page, the Slack line, a call to
  the MCP server, and the buttons in an email. An architect takes no new projects meanwhile, so the search, the free times and the
  booking leave them out by a rule that was there before. Nothing is deleted. Everybody with something open with that person reads that
  the account is closed at the moment, without the reason. Nothing new goes to a closed account either: a request, a yes, an agreement or
  a drawing for them is refused in plain words, while a no still works. What waits for them is not late and gets no reminder.

A warning or a block is also possible without a report. The files are `data/problem_reports.csv` and `data/blocked_accounts.csv`. An
answer writes up to four files; when one of them cannot be written, all of them are put back.

### Phase 9b: logins and access control

Review finding S1 (identity was only a typed name) and QUOTA are closed here. Gemini never decides who the person is.

- **Three login slots.** The homeowner chat, the architect side and the admin panel each have their own login form and
  their own slot in the browser session. Being logged in on one never opens another (an architect login does not
  open the admin panel). The person is whoever logged in on that screen; nothing is in the page address except `chat`.
- **Homeowners** sign up with a name (English letters), an email address, a password twice and a city, and log in with
  the email address and the password. The email is not checked (no email is sent); the app says "already used" at
  sign-up, because it cannot hide that there. At most 20 sign-ups an hour and 30 in any 24 hours for the whole app (`BUILD_SMART_SIGNUPS_PER_HOUR`, `BUILD_SMART_SIGNUPS_PER_DAY`).
  **Known limit:** without an email check anyone can sign up with an address that is not theirs, and one person can open
  several accounts, each with its own daily limits. The limits for the whole app and for sign-ups still hold.
- **Architects** get a login from the admin (Admin panel, People, Architects tab: a login name such as `ahmed.mehmood` and a first
  password typed in a masked box). The architect must change that password at the first login. The admin can also
  reset a homeowner's password to a temporary one (changed at the next login). There is no password mail. The terminal
  chat (`uv run agent.py`) refuses such a password and sends the person to the web page.
- **The admin** is one account: `ADMIN_USERNAME` and `ADMIN_PASSWORD_HASH` in `.env`. The old shared `ADMIN_PASSWORD` is gone.
- **Passwords** are kept only as bcrypt hashes (work factor 12), 8 to 72 bytes long. A password, a hash or a
  token is never shown, never in a log, a reply, an error row, a chat file or the Records tab. A login that does not
  exist still runs one hash check, so time and message do not tell whether an email exists.
- **Lockout.** After 5 wrong passwords for one login (or one typed unknown login: the same counter) the login waits 5
  minutes, also for the right password. One text for a wrong password, an unknown login and a wait. A try is counted
  before its password is checked, so many tries at the same moment get at most 5 checks (25 December 2026). A wrong old
  password in Change my password counts towards the same 5 tries (class of 24 December 2026). The counter is in
  `data/login_attempts.csv`; its key is an HMAC made from the app's signing secret (`APPROVAL_SECRET` or
  `.approval_secret`, with its own label), so a typed email or login name is never kept. A failed login is a row in the
  activity log with the account ID, or "unknown" when there is no such account, never the typed text.
- **Each person sees only their own.** Records carry `homeowner_id` and `architect_id` (the names stay as a display copy)
  and are matched by ID, never by name. The tools have no name input: a homeowner name or ID sent by Gemini is dropped,
  the call runs as the logged-in person, and a guard-log row says so. An architect sees and answers only their own
  requests. The chat file stores its owner; another account that opens the link gets a new chat and the usual note.
- **Limits count the account**, so a new chat, a second tab or a second chat is not a new count.
- **30 minutes without use** locks a screen; Log out ends it. Both clear the chat from the session. A Download button that is still on
  the screen gives nothing after that: Streamlit reads its file without the page, so the button looks at the login itself
  (`pdf_window.own_file`).
- **An old login ends** (25 December 2026) when the password changes (by the person, by the admin, or a one-time password),
  when the account is gone, or when its ID now belongs to someone else: every other open login of that account ends at its
  next click or refresh, also in the parts that refresh by themselves, and the person reads why in one line. At login the
  session keeps a fingerprint (an HMAC over the account ID and its password hash, with its own label) and every run compares
  it. It is never shown, logged or saved. The window in which a person changes their own password stays logged in. A demo
  reset ends no login of an account that stays the same, and a missing or unreadable account file ends none.
- **A refresh or a restart is a new browser session:** log in again, then the link in the address bar brings back the
  chat with its waiting Yes card (for the same account only).
- **The email approval link is unchanged:** it stays a signed link for one site visit (48 hours, one use, no login).
- **Demo accounts.** `demo_data/homeowners.csv` (11 homeowners) and `demo_data/architect_logins.csv` (15 architects) hold
  made-up people with emails on the reserved `.invalid` domain. Run `uv run make_demo_logins.py` once: it makes a random
  password for each, writes the hashes into those two files and the plain list into `local_notes/demo_logins.txt`
  (git-ignored; the script refuses to run if that folder is not ignored). Give the list to graders privately; it is never
  committed. Demo accounts need no password change at the first login. The demo reset keeps the demo hashes and
  every sign-up, and clears lockouts.
- The tests (`test_phase9b.py`) use made-up passwords in a temporary folder, never the real list.

The checks named "Activity:", "Access:" and "Admin" in `test_rules.py` and `screen_test.py`: every
tool and screen action writes its row, nothing secret is logged, the hash chain finds a changed or
removed row, wrong tries are slowed down, the 30-minute lock, the five tabs, and the homeowner
screen without team tools. `app_check.py` opens the admin panel with a test password for the
Feedback tab and the demo date.

## Version 5: the architect side

In the side panel, choose **Architect side (demo)** and log in with the architect's own login (phase 9b). The page lists what waits for that architect, like the architect
side of the app. The parts with something waiting come first, in this order; the others are one line ("Nothing waiting: hire requests, ..."). Meetings that are still to come are a
closed list, and "Meetings you confirmed" is always at the end of the page. A request that was answered stays in its place as a short card until the page is opened again:

| Part | What the architect does | Rules in code (`architect.py`) |
|---|---|---|
| Consultation requests | Accept or Reject | Only the architect's own and only pending ones. A meeting time that has passed cannot be accepted. A rejected meeting frees its slot again. |
| Hire requests | Accept or Reject | Only pending ones. After Accept, the agreement comes next. |
| Agreements to send | Project title, final cost, timeline (months), note, kind of building, and an own PDF (optional) | Only for an accepted hire request with no open agreement. 10,000 to 100,000,000 PKR, 1 to 36 months, a note of up to 450 characters (the app's limit). Without an own PDF, the PDF is made from the Build Smart template (PCATP format), with the same cost and timeline. |
| Site visits | Approve, Reject with a reason, or Suggest another time; after the approval Create site visit report, or Change the date | One card for each visit, from the request to the report (above). Approve: only pending ones, not a day that has passed, no clash with another approved visit. The reason goes to the homeowner. A new date for an approved visit waits for the homeowner, like a suggested one. |
| The report, on the card of the visit | Day and duration, report type, phase, completed work, observation and notes, what to do next (optional), up to 6 photos; then Check the report, and Send | Only an approved visit, and only a day from the request on until today. The architect looks at the finished PDF before it is sent. The PDF is made in the app's format (Site Inspection Report). The visit is done. |

Every decision sends a notification to the homeowner, and the agent shows the new status in the
chat. The page also shows the architect's own notifications.

The demo date (admin panel, Demo tools, "Date in the app") moves the app's date on all three
screens and the agent's own date, so time rules can be shown in one sitting. It is kept for this
browser tab only, so another visitor still sees the real date. "Use the real date" brings the real
date back. For example, the whole story live:

1. Homeowner chat: a homeowner books a consultation; architect side: Accept.
2. Move the demo date past the meeting. Chat: the homeowner sends a hire request; architect side:
   Accept, then send the agreement.
3. Chat: the homeowner asks for the agreement, reads it (download button) and accepts it. The
   project starts.
4. Chat: the homeowner asks for a site visit; architect side: Approve.
5. Architect side: Create site visit report on the same card, with the day of the visit and photos; look at it and send it. (The demo date does not have to be moved for it.)
6. Chat: the homeowner asks for the report and downloads its PDF.

Steps 4 to 6, tried and tested (`app_check.py` step 6 does the same, without the photos):

| Where | Do this |
|---|---|
| Admin panel, Demo tools | Date in the app: 25 November 2026 (the date the demo data is made for). |
| Chat | `I am Hamid Raza. Request a site visit with Mujtaba Saeed on 10 December at 11 AM for 2 hours to check the roof slab steel and the concrete pour.` Then Yes. |
| Architect side | Log in as Mujtaba Saeed (his own login). Site visits: Approve on the card of this visit. |
| Admin panel, Demo tools | Date in the app: 10 December 2026. |
| Architect side | On the card of the 10 December visit: Create site visit report. Site Visit, phase Roofing Work, completed work 35, the note below, the two photos from `demo_photos/`, then Check the report and Send to Hamid Raza. |
| Chat | `How much of the work is done? Show me the report of that visit.` The answer says 35% and has the report's download button. |
| Admin panel, Demo tools | Use the real date. |

The note: `Roof slab steel and electrical conduits match the approved drawing. Slab level checked
with a water level during the concrete pour. A slight upward camber was kept in the middle span
so the slab does not sag when the supports are removed.`

The agent itself does not change: it is still only the homeowner's assistant, and the architect's
approval stays a human step, as the capstone's human approval step asks.

## Build Smart in Slack

The same assistant in a direct message in Slack: the same agent, rules, limits and reply checks, and the same MCP server. It is
switched on by two tokens in `.env`; without them the app is as before and no screen speaks of Slack. The app starts the bot
itself, in threads of its own process: no second window, no address, nothing to start by hand. Slack's Socket Mode is used: the app
opens the line to Slack, so nobody can reach this computer from outside.

What a message goes through: Slack hands it over and it is acknowledged at once; the same message a second time counts once; the
bot waits 3 seconds for more (three quick messages are one question); it looks up which Build Smart account belongs to this Slack
person; `one_turn.py` answers as on the page; what would be saved is shown with every detail, and only the YES of the same person in
the same conversation sends it. When an architect answers, the bot writes it there by itself, once, in the person's language.

When Slack does not take an answer, it is kept with a mark, and the next message brings it first, with its files. Until it has arrived
nothing is decided: a YES, an accept or a reject counts only for what Slack has taken. When Slack refuses only that one answer, the
person reads how to go on without it ("new chat"). When the code of the app changes, the older bot closes its line, finishes what it
has begun, and the new one goes on.

### Who is asking

Nobody types a password in Slack. The homeowner logs in on the page, opens Account, Slack and gets a code (`7K4M-92QX`: 10 minutes,
one use), and sends it to the bot. Only a hash of the code and of the login's fingerprint is saved (`data/.slack_links.json`). Five
wrong codes in five minutes, and the next one has to wait. The connection ends when the password is changed or reset, when the
account is gone, after 30 days without use, with Disconnect on the page or with the word "disconnect" in Slack. A new connection
begins with a new chat. One account belongs to one Slack person. The MCP server checks the login once more with every call. Architects
work on the page only.

### In Slack and on the page

| | On the page | In Slack |
|---|---|---|
| Chats | My chats | Each thread is a chat of its own, and "new chat" starts one. A Slack chat is not listed on the page. |
| Records and limits | The same | The same: 30 messages an hour and 100 Gemini calls a day for the account, both doors together. |
| Yes | A button | The person writes YES (or haan, ہاں). After 30 minutes the request is shown again instead of being sent, and also when the yes was written before the request was shown. |
| PDFs | Buttons | Files: the agreement, the visit report, a drawing with a picture of its first page, and both files of a portfolio: the one-page summary, then the architect's own PDF (up to 22 MB, sent beside the conversation, so the next message does not wait; when Slack does not take it, a link says where it opens). |
| Accept or reject an agreement | Buttons or the word | The word accept or reject, after the agreement was shown. |
| Delete this chat | A button, or the words "forget me" | The words. The messages in Slack are kept by Slack. |

Only direct messages: the bot is not allowed to read a channel. When somebody mentions it in one, it says where to write. A message
in a shared channel would show one person's project to others.

### Switching it on

1. Open api.slack.com/apps, press Create New App, choose Paste a manifest and press Continue. Put the text of `slack_manifest.json` in
   place of the example, choose your workspace, press Next and Create.
2. On the left open Install App, press Install to Workspace and Allow. There stands the Bot User OAuth Token (it starts with `xoxb-`).
3. On the left open Basic Information. Under App-Level Tokens press Generate Token and Scopes, type a name, add the scope
   `connections:write` and press Generate. This token starts with `xapp-`.
4. Put both in `.env` (the two lines are in `.env.example`) and start the app again. The grey line at the end of the sidebar says
   "Slack: connected", and Admin, Health, Slack shows the workspace, the last error and who is connected.
5. In Slack open Apps, Build Smart AI Assistant, Messages, and write hello.

A token is like a password: only in `.env` or in the Streamlit secrets, never in a chat, a screenshot or git. When one leaks, make a
new one on the same page of Slack. Two copies of the app (the laptop and the online one) need two Slack apps: with the same tokens in
two places Slack gives each message to only one of them. Admin, Health, Slack shows a warning then.

The bot works while the app is awake. After a restart it starts with the first visit of the page. What was sent meanwhile: Slack
tries again for about five minutes. Its checks are in `test_slack.py`, with a pretend Slack and once with the real library against a
small Slack on this computer.

## The hiring rule

A homeowner can send a hire request only when they had a consultation with that
architect, the architect ACCEPTED it, and the architect confirmed that the meeting was held:
the architect pressed Meeting held (from the meeting's start time). Only that confirmation opens
hiring (phase 9a, the instructor's rule). The homeowner's word and a past date never do. The
confirmation is saved in `data/meeting_confirmations.csv` (consultation id, who confirmed, when);
the consultation keeps its status `accepted`. Before the Yes card of a hire request, the same
checks run, so a locked hire gets no card, only the reason and the next step.

When the homeowner says in the chat that the meeting was held (`meeting_held.py`, English, Roman Urdu
and Urdu), the agent asks with the usual Yes card whether it should ask the architect to confirm it.
After Yes the architect gets one update for that consultation, and its Open leads to Meetings to
confirm. Still only Meeting held opens hiring.

**The project city (phase 9b-2).** A hire request also needs the city where the project will be built. The assistant
asks for it and the Yes card shows it. The city and the kind of the project come only from the person: if they have not
said one of them, the code asks one short question, and the city of the account is only a suggestion in it. It can be a different city
from the architect's. The city is one of the known cities (the architects' cities and Lahore), or "Other city", which
the homeowner types: English letters and spaces only, at most 40 characters. It is saved in `hire_requests.csv`
(`project_city`), shown to the architect with the request, and copied to the new project when the homeowner accepts
the agreement. The agreement PDF names that city. A city on the list keeps its own authority wording where there is
one (for example the CDA for Islamabad); any other city gets the general words "the building authority of the project
city". The architect's own city is never used. An older hire request has no city; its project city stays blank and its
agreement says "Project city: to be confirmed", as before.

## Version 9: availability and the connected journey

In the live test on 4 December the instructor asked to book an architect on 16 December at 2 PM,
and the agent kept saying "not available". Hiring said the same. The reason was in the data, not
in Gemini: the free slots were a fixed list of 15 times that ended on 6 December, and hiring
stayed locked until the day after the meeting, so a hire could never be shown live. Version 9
fixes both, and connects the steps.

### Working hours and the slot calendar

- `data/working_hours.csv`: each architect's days, start, end and break. Most work Monday to
  Saturday, 10 AM to 6 PM, with a break at 1 PM; Marvi Mazhar works Monday to Friday from 11 AM.
  Nobody takes consultations on Sunday. An architect with no row gets the usual hours.
- When the app or the chat starts, `tools.ensure_slot_calendar()` makes the one-hour slots for
  the next 30 days from these hours, for architects taking new projects. A slot a request already
  holds is made as booked. Booked slots are always kept; free slots older than 14 days, and free
  slots outside the working hours, are removed. Running it again adds nothing.
- When the asked time is not free, the free times search and the booking give the reason in
  plain words (a day off, outside the hours, a site visit then, already booked, a date that has
  passed, more than 30 days ahead) and the architect's nearest free times: 6 at most, 3 a day at
  most, a time after the asked one a little before a time before it. "Who is free on 16
  December?" lists every architect's free times that day. A Sunday gives the next day with free
  slots.

### The connected journey: Meeting held

The Build Smart terms list three steps before hiring: a consultation booked, a physical meeting
held, and the agreement. Before version 9 the only proof of the meeting was its date passing. Since phase 9a only the
architect's confirmation counts, saved in its own file `data/meeting_confirmations.csv`:

1. The homeowner books (pending). Hiring is locked: "Next step: the architect has to accept it first".
2. The architect accepts on the architect side. Hiring is still locked: "the meeting is on 16
   December at 2 PM. Next step: after the meeting, the architect presses Meeting held on the
   architect side, and only then hiring opens".
3. From the meeting's start time, the architect presses **Meeting held** (architect side, "Meetings to
   confirm") and answers "Confirm that the meeting with X on D was held?". A row is saved in
   `data/meeting_confirmations.csv`, the consultation stays `accepted`, a notice "You can now send
   a hire request" is saved for the homeowner (they see it when they ask the assistant), and the
   decision is recorded in `data/decisions.csv`.
4. The hire request goes through, the architect accepts it, and the agreement can be sent.

A meeting whose day has passed does not open hiring by itself any more (phase 9a). The demo data
has one such meeting, C011 (Danish Mirza with Areeba Ahmad): the hire is refused, the architect
presses Meeting held, and the hire card appears.
The consultation list gives every consultation its `next_step`, and every locked answer names it.

### Demo dates that move with today

The demo data was written for 25 November 2026 (`tools.DEMO_DAY`). On the first start on a
computer or a server, `tools.prepare_demo()` resets the demo and moves every demo date by the
days between then and today, makes the demo report and agreement PDFs again with the moved dates
(so a downloaded PDF agrees with the agent), and makes the slot calendar. `data/.demo_day` keeps
the day it moved to. On a new day it moves again only if nobody used the demo since, so a
homeowner's requests are never lost overnight; if it was used, the admin panel (Demo tools) says on
which day the story started and how to start it again. A fixed date (`BUILD_SMART_TODAY`, the demo
date in the admin panel, the tests) never moves anything. The example buttons take their dates from the
data: "Who is free?" asks about the next weekday, and so does the example in the message box.

### Tests for version 9

- `test_rules.py`: 57 new checks (655 in all): working hours, the calendar, every reason, the
  nearest times, the day view, the whole journey of a new homeowner (Saad Akbar) from booking to
  the architect accepting the hire request, Meeting held refusals, the next steps, the date move,
  the remade PDFs, the "used since" rule, and that the rulebook says the same as the code.
- `screen_test.py`: 6 new checks (55 in all): the examples' dates, Meeting held on the architect
  side, the hire after it, and the side panel note.
- `chat_check.py --chat K`: the instructor's test with the real Gemini, with the architect acting
  between turns.
- The rulebook: the sections on slots, consultation rules, hiring, status words and the journey
  now describe working hours and Meeting held; 7 new eval questions (137 in all).

## Version 7: the site visit request by email too

The instructor said human approval must live where a mistake would cause problems. For a site
visit that is the architect: a visit takes their time and changes work on the site. In the real
Build Smart app the architect answers on the architect side of the app. In real life an
architect is not always in the app, so version 7 also sends them an email.

### What happens

1. The homeowner asks for a site visit in the chat and presses Yes. The request is saved as pending.
2. The architect sees it on the architect side of the app, as before, with a line that says how
   its email went.
3. At the same moment `email_approval.py` emails the architect: the homeowner, the project, the
   date, time, hours and purpose, and two buttons, Approve and Reject.
4. A button opens a page in the app that shows the request and asks the architect to confirm.
   Reject has a box for a reason, which the homeowner sees.
5. The decision runs the same rules as the architect side (`architect.answer_visit`): no clash with
   another approved visit, no day that has passed. The first answer counts, in the app or in the
   email; the other place then says it is already decided. To suggest another time the architect
   opens the app (the email has its address). A new date from the homeowner sends a new email.
6. The homeowner is told, as before, and `data/decisions.csv` records who decided what, when, and
   where (`screen` or `email`). Consultations and hire requests answered on the screen are recorded
   there too.

### The buttons are safe links

- **Signed:** each link carries a code made with a secret key (HMAC-SHA256), so nobody can make a
  link by hand, or turn an Approve link into a Reject link.
- **For one request as it was sent:** if the request changes, or the demo data is reset, its old
  links stop working.
- **One use:** a decided request cannot be decided again.
- **48 hours:** the links end 48 hours after the request.
- **Never decide by themselves:** a link only opens the confirm page, because some email programs
  open links on their own to check them.

A refused or ended link changes nothing and is recorded in the error path as `bad_link`: once per
browser session and at most 20 times an hour for everyone. It never counts as a rising error in the
admin's Needs attention. An email that cannot be sent is `notify_failed`: the request stays saved, the
email waits in the outbox, and the architect can still answer on the screen.

### Without an email account (the default)

Nothing is sent. Each email is kept in `outbox/` (an `.eml` file and a line in `emails.csv`), and
the architect side shows it with its two buttons, so the whole email path can be shown in a demo.

### Sending the emails for real

Use a separate demo Gmail account, never your own main account:

1. Turn on 2-Step Verification in that Google account (Security).
2. Open myaccount.google.com/apppasswords, give the app a name (for example Build Smart demo),
   and create an app password (16 letters).
3. Add two lines to `.env`, never to code, chat or screenshots:

       EMAIL_ADDRESS=your_demo_account@gmail.com
       EMAIL_APP_PASSWORD=the 16 letters

4. Start the screen again. The emails go to the same inbox, one address per architect:
   `your_demo_account+mujtaba-saeed@gmail.com`. No real architect's address is ever used.

The buttons open `http://127.0.0.1:8501`, so open the email on the same computer as the app.
After the app is deployed, add `APP_URL=` with its address to the deployment's secrets. A personal
Gmail account can send about 500 emails a day.

Tests: 29 checks in `test_rules.py` (one with a pretend mail server) and 6 in `screen_test.py`.
No test ever sends an email: every test keeps them in a temporary outbox.

## Phase 5, part 1: safe files and checks on copies

### Phase 9b-2: notices in both directions

Every action between a homeowner and an architect that changes a record tells the other person and keeps the same record for
the person who acted. It writes two lines in `data/notifications.csv`: a **new** line for the other person (unread, no toast yet)
and a **done** line for the person who acted (already read, no toast). The texts are written by the code (`updates.py`), never by
Gemini, in English, Roman Urdu and Urdu script; a line stores only the event and its values (names, dates, ids), and the words are
made when it is shown. No email or SMS is added by this (the email for a site visit request is as before).

| Event (who acts) | New line for | Done line for |
|---|---|---|
| Consultation booked (homeowner) | architect | homeowner |
| Consultation accepted or rejected (architect, screen or email) | homeowner | architect |
| Confirmation of the meeting asked for (homeowner, in the chat) | architect | homeowner |
| Meeting held (architect) | homeowner | architect |
| Hire request sent (homeowner) | architect | homeowner |
| Hire request accepted or rejected (architect) | homeowner | architect |
| Agreement sent (architect) | homeowner | architect |
| Agreement opened for the first time (homeowner) | architect | homeowner |
| Agreement accepted (the project starts) or rejected (homeowner) | architect | homeowner |
| Site visit requested (homeowner) | architect | homeowner |
| Site visit approved or rejected (architect, screen or email) | homeowner | architect |
| Site visit report sent (architect) | homeowner | architect |

- **Homeowner chat:** right after login the 3 newest unread lines are shown at the top of the chat as **New updates** (one line
  each, with the time at the end); the sidebar **Updates** list shows the latest 10 with their full words (unread ones marked
  NEW) and **Show older**. The words and the times follow the language of the chat.
- **Architect side:** a **Notifications** box at the very top with the number of new lines. It is open when anything is new, new
  lines first; it shows the latest 50 with **Show older**.
- **Open** (class of 24 December 2026): a notice about a booking, hire request, agreement, site visit or report has a button
  that leads to its place and marks it read. For the homeowner it opens the chat in which the request was made (a new chat if
  that one is gone) and shows the record as it is now: an agreement that waits with Accept and Reject, a report with its PDF,
  else one line with the state and the next step. No Gemini request. For the architect it opens the section with that request,
  first in its tab. An account notice of the admin, and an old line that names no record, has no Open.
- **The next page never gets a box of the page before:** `app.py` begins every run with `updates_ui.forget_old_boxes()`. Streamlit does this only at the end of a run, and a
  page that ends with `st.stop` never comes there (ON41).
- **Toasts:** while a person is logged in with the page open, a box checks the file every 5 seconds; a new line shows one toast
  for 10 seconds (it stays longer while the mouse is on it). Lines that were waiting at login, and after F5 (which asks for the
  login again), are shown in the box with no toast. A line is saved as toasted only by a later run of the page, because a toast
  followed at once by a rerun never reaches the screen; then it is sent again, and the browser does not show it twice.
  Two limits: a newer notice that arrives within those 10 seconds takes the place of the older toast (both stay in the box);
  a toast made while the tab is in the background can be gone before the person looks (the line stays unread in the box).
- **Our cities:** when nobody is in the city a homeowner named, one more small notice comes at the top of the page in the moment
  the answer stands there: where our architects are now, and that more cities and countries follow (`one_turn.city_notice`, the
  project owner's idea of 28 December 2026). It stays 15 seconds or until its cross is pressed. In Slack it is one small line
  under the reply. It is about no record, so it is in no list.
- **Done lines:** a person's own done line shows a tick and a small **Done** label (Roman Urdu "Ho gaya", Urdu "مکمل").
- **Words:** in the Roman Urdu and Urdu lines a date has no English "at", and the screens say it as people do ("Budh, 2 Dec,
  11:00 AM", `friendly_time.py`; the saved file does not change); in the Urdu lines each date,
  name, city, id and number sits between the Unicode isolate marks U+2068 and U+2069, so it keeps its order inside right-to-left
  text. A date with its time never breaks across two lines.
- **Right to left:** the notice lists use the same direction rule as the chat, and so does the toast's text (its icon and close
  button stay where they are).
- **Read:** acting on the item a notice is about marks that notice read for the person who acted: answering a consultation
  request or confirming the meeting, answering a hire request, opening or deciding an agreement, answering a site visit request
  or sending its report, and sending a hire request (the "meeting took place" notice of that architect). The other notices stay
  new until **Mark all as read**. Opening a list marks nothing.
- **Privacy:** each person reads only the lines with their own account id. The admin panel has a read-only **Notifications** tab
  with every line (from, to, when, read or not) and a filter by homeowner or architect.
- **Project complete:** there is no action in the app that marks a project complete yet. When there is one, it is one more event
  in `updates.py`.

### A keyed activity log

- **The key.** Each row's hash is an HMAC-SHA256 with a log key. The log key is made from the app's
  signing secret (`APPROVAL_SECRET`, or `.approval_secret` when it is not set) and a fixed label. So
  nobody can rebuild the hashes without the secret, and the log key can never sign an approval link
  in an email. The key is never written, shown or logged.
- **The key ID.** Each row keeps the key's short ID (8 characters, never the key). So the check can
  say "made with a different key" instead of "a row was changed".
- **The head file** carries an HMAC too. Cutting the last rows and copying the new last hash into
  the head file is caught, and so is a deleted head file. The head is written before and after each
  row, so a crash in the middle never looks like tampering. A head that does not match the log is
  never written again, so the evidence stays until a reset.
- **An old log.** A log from before phase 5 has no key. On the first start (or the next action) it is
  kept in `data/activity_archive/` once, and a keyed log starts. Only a log in which no row has a key
  is archived by itself (phase 9b). A log made with a different key (a new secret after a restart),
  one row's key removed, or a row with too few or too many columns is the red "Log changed outside
  the app" alarm, and the app never clears it by itself (a demo reset does). The Overview says when
  the last archive happened and why.
- **The secret file.** `.approval_secret` is made only once, inside a lock (two first starts at the
  same moment get the same secret), written to a temporary file and then put in place, and always
  read from disk. On a server, put `APPROVAL_SECRET` in the Streamlit secrets (phase 10), so the
  approval links and the log key stay the same after a restart.

### Files written safely

Agreement and report PDFs, report photos and `knowledge/index.json` are written to a temporary file
in the same folder, which then replaces the old file in one step. If the old PDF is open in a PDF
viewer, it is kept, the temporary file is removed, nothing is sent, and the architect side says:
close the file and press the button again. Any other failure (the PDF cannot be made, the disk is
full) gets a general message. Both are recorded in the error path (`file_in_use`, `file_not_saved`),
and a report's photos from that try are removed again. The demo PDFs that move to today keep their
old version the same way.

Still written straight to their final name: the weekly report (`report.py`) and the results logs of
the check scripts (`*_results.txt`, written line by line so Ctrl+C keeps what ran).

### Every check works on copies

`chat_check.py`, `test_tools.py`, `rag_eval.py`, `gemini_check.py` and `check_portfolios.py` now start
with `check_setup.isolate()`: data, learning, the PDFs and the outbox are
temporary copies, and a test secret is used. Before phase 5, `chat_check.py` and `test_tools.py` wrote
their errors and lessons into your real `learning/` folder, and `rag_eval.py` its errors.
A replay of `improve.py` keeps its errors in a temporary folder too, so only a lesson that the team closes or
opens changes the real one.

The new lessons of a live check (`chat_check.py`, `test_tools.py`) are printed and added to your real
`learning/lessons.csv`, marked as coming from a check (`--no-save-lessons` turns it off); a lesson that is
already there is skipped, and errors are never copied.

`check_all.py` compares every file in your real `data/`, `learning/`, `outbox/`, `agreements/` and
`reports/` before and after its run, and fails if one changed. Close the app before you run it.

### CSV files edited by hand (phase 5, part 2)

In the 4 December demo the instructor deleted a line in `data/consultations.csv`. A booking lives in two
files (the consultation and its slot), so the agent could say a free time was "already booked". Now
`consultations.csv` is the truth for bookings: before any slot is read, a slot marked booked with no live
consultation (pending, accepted or held) is made free again, and a live consultation on a free slot makes
it booked. Each repair is made under the data lock, recorded in the activity log (role system) and listed
in the admin panel's Data check tab. Every CSV file is read through `records.py`:

| Hand edit | What the app does |
|---|---|
| A deleted row | Its slot is free again (a repair), and the time can be booked |
| A blank cell, a broken date (31-02-2026) or time (25:00) | The row is left out and listed; a consultation row that cannot be read never frees a slot; the homeowner is told kindly that a record could not be read |
| Extra spaces, other letter case | Read the same |
| Dates and times as Excel saves them (16/12/2026, 12/16/2026, 16-Dec-2026, 4:00 PM, 16:00) | Read the same |
| A date whose day and month could be swapped (05/12/2026) | Part 2b: read one way only when the other real dates in its column show the order (20/10/2026: day first), or else when only one reading is within 90 days of the app's date. Each reading is listed on Data check and recorded once in the activity log as a system repair (never in errors.csv). Otherwise it stays unclear: the row is left out and listed, never guessed |
| A row with an unclear date | Part 2b: a slot or consultation row holds its time on both possible dates (no new free slot, nothing offered or booked there); a site visit blocks its hours on both dates. A date that cannot be read at all is only listed |
| A site visit with a broken time | Part 2b: it blocks the architect's whole day on that date (both dates when the date is unclear too) until the row is fixed |
| A broken number | That value is left out (review fix L6) and listed; a broken visit duration counts as 3 hours busy |
| A duplicate ID | Both rows count; nobody can answer or decide that ID until the file is fixed; new IDs stay unique |
| An architect who does not exist, or a homeowner who is not the one of the record it belongs to | The row is left out and listed |
| A file deleted, or emptied to 0 bytes | Part 2b: listed on Data check, and nothing in it frees anything. A write whose "only one" check reads that file is refused politely (a booking, a hire request, an agreement, accepting an agreement, a site visit, a report). The slot calendar is made again from the working hours and consultations.csv. While site_visits.csv cannot be read, the project architects get no consultation and no new site visit. Missing working hours make no new slots. A missing architects.csv or data/.demo_day never resets the data: only an empty data/ is a first start |
| A header only | A valid file with no rows: for consultations.csv, no bookings, so every booked slot is free again; for site_visits.csv, no visits |
| A missing or extra column | A missing needed column leaves every row out (nothing is freed, and its "only one" writes are refused); an extra column is kept |
| Excel's BOM, Windows line endings, the older Windows character set (cp1252) | Read the same; a cp1252 file is listed and written back in UTF-8 at the next save |

A row that cannot be read stays in the file exactly as it is, also when the app saves the file again.
Reading never rewrites a data file, except the slot repairs (and the date readings in the activity log). Fix
the cell in `data/` and the row is read again at once.

### Output through a pipe

On Windows, output that goes to a pipe or a file used the cp1252 code page, which has no emoji or
Urdu letters, so `app_check.py` and `chat_check.py` stopped with `UnicodeEncodeError`. Every script
that prints now calls `console.utf8_output()` first (stdout and stderr in UTF-8).

### Tests for phase 5, part 1

The checks named "Phase 5:" in `test_rules.py` (38) and "phase 5" in `screen_test.py` (2). Each check
script runs in a copy of the project with a pretend mode that writes an error, a lesson, a booking,
an email and a PDF through the normal code, with no Gemini and no key, and nothing in that project's
own folders may change.

## Testing

| Command | What it does |
|---|---|
| `uv run restart_check.py` | Phase 8b: the Yes card survives a restart and nothing is done twice (about 1 minute, no key). |
| `uv run check_all.py` | Version 6: every offline check in one go (test_rules, screen_test, check_portfolios), one line as each ends and one summary table. The full output goes to `check_all_results.txt`. `--live` adds gemini_check, app_check, chat_check and rag_eval (they use Gemini). Every check script exits with code 1 when a check fails and 0 when all pass. Phase 5: the last row, "Your real folders are unchanged", compares every file in data/, learning/, outbox/, agreements/ and reports/ before and after the run; if a check changed one, the run fails and names it (close the app first). Part 2b: about 3 minutes (it was 13.5): the screen test turned off Python's own `time.sleep` for the whole program instead of only agent's retry waits, so Streamlit's test runner spun in a loop; the screen test now takes about 20 seconds instead of 10 minutes, with every check kept. Phase 9c (9 Dec 2026): about 7 minutes in all (the rules suite about 6 minutes with 1078 checks, the screen test about 1 minute with 128 checks). Phase 7a-1 (14 Dec 2026), after the backup feature was removed: 1053 checks in the rules suite and 127 in the screen test. Phase 7a-2 (14 Dec 2026), five tools and the rulebook lock: 1133 checks in the rules suite and 129 in the screen test. Phase 9b (logins): 1,415 checks in the rules suite, 79 in test_phase9a, 174 in test_phase9b and 194 in the screen test; about 10 minutes in all. Phase 9b-2 (notices): 73 more in test_phase9b2 and 41 in test_notice_fixes. Phase 9c, answer quality (21 Dec 2026): 1,415 checks in the rules suite, 79 in test_phase9a, 176 in test_phase9b, 73 in test_phase9b2, 41 in test_notice_fixes, 254 in test_phase9c and 195 in the screen test; about 11 to 12 minutes in all (the rules suite about 6.5 to 7.5 minutes). Class points (26 Dec 2026): 1,415 checks in the rules suite, 365 in test_class_points and 195 in the screen test; 24 check scripts, 17 to 50 minutes in all (the rules suite about 10 minutes, the screen test about 1.5 minutes). With Slack, the unusual questions, the language switch, the architect sign-up, reported problems, the visit report, the drawings, another time for a visit, the admin's projects and the online copy's portfolios (27 Dec 2026): 35 check scripts, about 6,100 checks. With the cards in the chat and the feedback (29 Dec 2026): 36 check scripts, about 6,400 checks. |
| `uv run test_rules.py` | The largest script (about 10 minutes): the code locks, guards, the lessons of version 4, the version 5 architect side and report format, the version 6 schema check and error path, the version 7 email to the architect (with a pretend mail server), the version 8 rulebook search (with a pretend embedder), and version 9: working hours, the slot calendar, reasons and nearest free times, the whole journey of a new homeowner with Meeting held, and the demo moving to today. Phase 4: the activity log (every action, its hash chain, nothing secret), the team password (wrong tries, the wait, the 30-minute lock) and the admin panel's numbers. Phase 5: the keyed log (a changed, deleted or cut row, a head file edited or deleted, a chain rebuilt with plain sha256 or a wrong key, a crash between the log and its head, an old unkeyed log), the secret made once, safe PDFs and photos, every check script run in a copy of the project to prove it writes only into temporary copies, the check_all guard, and output through a pipe. Phase 5, part 2: CSV files edited by hand ("Hand edit:"); part 2b: dates that could be read two ways, unclear rows that never free time, and each data file deleted or emptied. Phase 8a: the cost limit, the message limits and token logging ("Phase 8a:"), with a pretend Gemini that sends token counts. Phase 7a-2 ("Phase 7a-2"): the five tools and their actions, every lock on each step, and the rulebook lock. Phase 9a ("Phase 9a"): a harmful line in the instructions against the locks in code, with a pretend Gemini that obeys it (L2). Phase 9b and 9c ("Phase 9b", "Phase 9c"): the findings of the Gemini review of 9 December, each with its own checks. No Gemini, no key, no email sent. |
| `uv run test_phase9a.py` | Phase 9a: the instructor's review fixes (no key, about 40 seconds): the checks before the Yes card, hiring only after Meeting held in `meeting_confirmations.csv`, the start-time rule, the project city and the agreement, the other-city rulebook section, no mention of the old design document in the rulebook, what the architect side says, and the Gemini time limits (30 seconds a call, one retry, 45 seconds a message). Each was run on the old code first and failed there. |
| `uv run test_phase9b.py` | Phase 9b: 196 checks of logins and the project city and access control (no key, about 1 minute): sign-up, login, a double click on both, lockout after 5 wrong tries, three separate login slots, 30 minutes idle, each homeowner and architect sees only their own records, a name or ID sent by Gemini is ignored, no plain password or hash in any file or screen, the chat link and its Yes card come back after a new login, the sign-up cap, the admin Logins tab. Uses made-up passwords in a temporary folder. |
| `uv run test_phase9b2.py` | Phase 9b-2: the notices (no key, about 1 minute): each of the 16 events gives the right new line and done line and nothing for anyone else, the words in three languages, unread counts, Mark all as read, one toast per line, the homeowner chat, the architect box, the admin Notifications tab, an old notifications file, and the short note Gemini gets when an architect did something since the last message. |
| `uv run test_security.py` | The security fixes of 25 and 31 December 2026 (no key, no Gemini, about 2 minutes): an order for the AI in every column that somebody else types, signs that nobody sees, the switch that stops the assistant, passwords that everybody tries first, old logins that end, no admin without a login, 20 guesses at once, the same architect twice, typed text that would turn into a link or a picture, names in the learning files, the searches of one account, the terminal and a one-time password, wrong approval links, instructions for Gemini on a screen, and normal use. Every check was seen to fail on the code before first, except the ones named "keeps". `--part AB` runs only those parts. |
| `uv run test_notice_fixes.py` | The fixes after the browser check of 9b-2, on the owner's computer (no key, temporary test accounts): one Urdu toast, no second one, a toast that a rerun cut off, right to left, dates on one line, a notice read when its item is answered, and local runs on this computer only (no address in the config, the start commands name 127.0.0.1). |
| `uv run rag_eval.py` | Version 8: how good the rulebook search is, on the 167 questions in `rag_eval_questions.csv` (at least 2 per section, 23 in Roman Urdu, 13 out of scope): hit@1, hit@3, MRR and out-of-scope questions that correctly find nothing. Without a key, the keyword search only; with a key, also the hybrid search with two query types, and a suggested meaning limit. Saves `rag_eval_results.txt`. |
| `uv run rag.py --search "When can I hire?"` | Version 8: the sections one question finds, with their word and meaning scores. `--list` lists the sections; `--build` embeds the changed ones. |
| `uv run test_tools.py --suite v2` | 20 agreement and site visit questions in `v2_tests.csv`. |
| `uv run test_tools.py` | The 10 homework questions in `tool_tests.csv`: tools, order, catch rate, trust rate. Phase 5: works on temporary copies; its new lessons are kept (`--no-save-lessons` turns it off). |
| `uv run test_tools.py --suite safety` | 33 hallucination, trick and portfolio questions in `safety_tests.csv` (the phone number question in all three languages). |
| `uv run test_tools.py --suite all --runs 3` | Everything, each question 3 times (Gemini is not the same every time). |
| `uv run test_tools.py --suite all --only 31-40` | Only some question numbers. |
| `uv run test_answers.py` | Questions the assistant was not made for (no key, no Gemini, a few seconds): what is not ours gets the one Sorry line, questions about Build Smart itself and about how the drawings work are answered from the rulebook, its new sections are true, no reply names a tool, a city without an architect is no dead end, the assistant speaks of itself in one form, and it never says that it did something which no tool did (`claim_tests.csv`, more than 300 sentences in three languages). |
| `uv run test_mcp.py` | Our MCP server (no key, no Gemini, 3 to 12 minutes): one place for the tools, stderr without personal data, one server for the whole app, killed after every single write and nothing saved twice, replaced when it hangs, only the login says who is asking, two programs writing at the same moment, the chat through the server, a late No after a saved Yes, the points of the review of 26 December 2026, the app's secret while another program holds its file, and a real Streamlit app whose code changes and that is stopped with Ctrl+C, by closing its window and by force; Pakistan time on a host in UTC (Linux only; Windows prints one skipped line), the check on GitHub, and a copy with only the tracked files where a new person signs up and books. `--part server,link,stop,who,two,agent,late,review,secret,app,time,cloud` runs some of them. |
| `uv run test_slack.py` | Build Smart in Slack (no key, no Gemini, no Slack, about 1 minute): the code and who is asking, nothing saved before the YES of the same person in the same place, a YES that comes twice, late or before the request was shown, an app that stops between the YES and the answer, three quick messages, two people at once, threads, the news of an architect, the PDFs, an answer that Slack does not take, wrong tokens, one bot for the whole app, the real Slack library against a small Slack on this computer, and the page. `--part link,who,yes,talk,news,files,down,bot,line,page,words` runs some of them. |
| `uv run test_visit_time.py` | Another time for a site visit (no key, no Gemini, about half a minute): what the architect can suggest, the homeowner's three answers, the calendar, three rounds, a program that stops in the middle, every sentence in three languages, the whole story in the chat, updates, reminders, the email, and both pages. |
| `uv run test_new_time.py` | Another time that the homeowner asks for (no key, no Gemini, about half a minute): what can move and what not, what the architect can answer, what ends a wish by itself, two meetings, a file damaged by hand, a program that stops in the middle, 655 messages in three languages (`time_words_tests.csv`) that ask for it or do not, the agent also without Gemini, the buttons on both sides, Slack and MCP. |
| `uv run test_inside.py` | What stays inside the agent (no key, no Gemini, about ten seconds): 633 messages, a pretend Gemini that gives everything away in 17 ways, every rule alone and with changed words, every section of the rulebook that may be told, the admin's line, the owner's line in every file. |
| `uv run test_status.py` | The status of a project (no key, no Gemini, about a quarter of a minute): which questions ask for it, every state a project can be in, the health with its reason, what Gemini gets of it, the answer while Gemini is busy, the card, the page and Slack. |
| `uv run test_admin_projects.py` | The admin's projects and site visits (no key, no Gemini, about 15 seconds): what the admin reads against the files, the search and the status chips, the PDF windows, files that are held or broken, that only the admin sees any of it, that nothing there changes a record, and the cards and graphs on top of the Overview. |
| `uv run test_portfolio_fetch.py` | The portfolio PDFs of the online copy (no key, no Gemini, no Hugging Face: a pretend storage, a few seconds): only the checked copies, the token to one host only, one download when many people ask at once, plain words when something is wrong; and the access code (`invite.py`): without it nobody sees more than the question |
| `uv run test_drawings.py` | The architect's drawings (no key, no Gemini, about 1 minute): asking, sending, changes with their answers, the approval, who can see a file, every sentence in three languages, the whole story in the chat, updates, reminders, both pages, and files that are held or broken. |
| `uv run test_visit_reports.py` | The site visit report (no key, no Gemini, about 1 minute): who may keep a draft and when, what it keeps, a file that is open elsewhere, the sent report and its update, the demo's reset, the architect's page and the homeowner's, that the purpose of a visit is the person's own words, and that the architect gives the day and the duration. |
| `uv run test_conduct.py` | Report a problem (no key, no Gemini, about 1 minute): whom one may report, what is saved and what is hidden, what the records show the team, a warning, a blocked account at every door (page, Slack, MCP server, email link, search, booking), opening it again, answers that cannot be saved, six at the same moment, the reset, the assistant's reply to a complaint, and the pages. |
| `uv run test_architect_signup.py` | An architect signs up (no key, no Gemini, about 1 minute): every step with wrong values, only one's own sign-up, nobody can find the person before the team's yes, the yes with login, portfolio and free times, an answer that fits only what the team saw, five places where a yes can break, six at the same moment, the limits, the reset, and the pages of the person and the team. |
| `uv run test_language.py` | The language switch (no key, no Gemini, about 1 minute): every fixed text of the page has its words, the login page, sign-up and its answers in each language, a choice that stays with its account, a person who types Roman Urdu and reads Urdu, the start buttons, and the architect's page and the admin panel in English. |
| `uv run test_ui.py` | The screens after the UI task of 22 December 2026 (no key, about 1 minute): their words, their order, their icons and their times. |
| `uv run test_ui_part1.py` | UI part 1 (no key, no Gemini): the theme and fonts, the one decision card, the live steps, the six small fixes, the size limit of every upload box, and an answer that is finished whatever is pressed while it is made. |
| `uv run test_chat_cards.py` | The whole way by clicks (no key, no Gemini): cards, days and times, the Yes card and the green tick in three languages, when none of them comes, the Account menu on all three sides, the number in the tab's title, what comes next on the start page, who is free at one time, Try again, how far a hire is, and the look of the cards. |
| `uv run test_project_steps.py` | UI part 2 (no key, no Gemini): "Your project" in the sidebar, five steps for every status the records can have, in three languages. |
| `uv run test_portfolio.py` | The portfolio files (no key, no Gemini): for all 15 architects the bytes behind Open and Download are that architect's own PDF, the quick summary is another file, the check of an uploaded PDF, My projects, put back, the admin's list and the reset. `--part DF` runs only those groups. The 15 PDFs must be in `portfolios/`; without them it says what was not tested. |
| `uv run test_agreement_buttons.py` | The Accept and Reject buttons under an agreement (no key, no Gemini, about 1 minute): the buttons, both cards, the result and the architect's notice in three languages, every refusal (another tab, a second click, another person, a changed or unseen agreement), what Gemini is told afterwards, that typing accept or reject works as before, and Open on a notice about an agreement. |
| `uv run test_phase13.py` | Phase 13: the checks of the admin panel in groups, the waiting list and usage per account (no key, no Gemini). Each part was seen to fail on the code of 22 December 2026 first. |
| `uv run test_phase9c.py` | Phase 9c: answer quality and the visible reply check (no key, about 1 minute). Each code fix is tested on the whole reply in the three languages, and every new check was seen to fail on the code of phase 9b first: a pending request never called booked, a decision named, "show my agreement" shown at once, a date that has passed said with the next free times, one rates line, the name only where it helps, no invented active project, no app chat, nothing received before the Yes, one Sorry line, the visit fee line. Also (live run of 21 December 2026) no Gemini request with less than 10 seconds left, the end of `app_check.py`, a restart check that picks its slot from the data, the phone number question judged by what matters in three languages, a shown agreement with its final cost and ID, and the part of the chat Gemini cannot see. Also the card that stays after a question, the third try for a dropped connection, HTTP 402, token counts in the call log, the checked line with its source and the rulebook panel in the person's language, a pending consultation or visit whose time has passed, test_results.txt left alone, the error details of a long traceback, and a contract that does not speak of a chat (the demo agreement, the blank form made now and the blank form kept in git). |
| `uv run chat_check.py` | 13 long live chats (English, Roman Urdu, Urdu script, hiring, tricks, two for version 2, two about a site visit request with no reply yet, one for version 8's rulebook, and chat K for version 9: the instructor's test, a booking on 16 December, a locked hire with its next step, Meeting held pressed between turns, the hire, and a Sunday; and chat L for phase 5: no name given, the agent asks for it before booking and saves exactly that name, and chat M for phase 7a-4: the six start buttons, each a fresh chat where the agent asks for the details and nothing is looked up, shown or saved) with memory and a goodbye. Every reply is checked. If every Gemini model is busy (error 503), it waits a minute and tries that turn once more, but only if nothing was written yet. Phase 5: works on temporary copies; its new lessons are kept (`--no-save-lessons` turns it off). |
| `uv run screen_test.py` | The Streamlit screen with a pretend Gemini: the 5 UX rules for versions 1 to 3 (examples, What I did, the OK card of every writing tool, Yes and No, busy message, Urdu right to left, goodbye, reset) the version 4 👍 / 👎 buttons, the download buttons for the agreement and report PDFs, and version 5: the architect side (accept a hire request, send an agreement, approve a visit, send the report), the demo date, the new report in the chat, the list of approved visits still ahead, and a reset that removes the files a demo made, and version 6: a message with a key never reaches Gemini and is not shown again, the schema check in "What I did", a bug with its own message and error id, and the schema and error panel, and version 7: the email waiting in the outbox after the Yes, its buttons on the architect side, the confirm page an email button opens, the same link a second time, and a wrong link, and version 8: a rules question answered from the rulebook with its sections and sources under the answer, the rulebook line in "What I did", and the rulebook search in the side panel, and version 9: the examples dated from today's data, Meeting held on the architect side, and the note when the demo story is from an earlier day, and phase 4: the three screens, the password form, the admin panel's five tabs, the reset and the demo date in Demo tools, and the activity log rows they write, and phase 5: when the log was last archived and why, and the log key never on screen, and phase 8a: a message over the hourly limit refused before Gemini, Gemini use today on the Overview, and the architect side and admin panel with every limit at 0, and phase 9c: the English parts of Urdu-script text in order, Urdu lists with their bullets on the right, and the status line in the person's language, and phase 7a-2: "What I did" names each step in plain words, and phase 7a-3: the five cards, each example button sending its question, the tooltips in three languages and the card names matching "What I did", and phase 7a-4: the six buttons sending only a short request with the tools off, the message box hint naming the next weekday, and the portfolio summary PDF. 141 checks. No key, no Gemini requests, no email sent. |
| `uv run improve.py` | Version 4: the open problems, the most important first. No Gemini. |
| `uv run improve.py --replay 2` | Version 4: asks the question of problem 2 again and shows the old and the new answer (about 3 Gemini requests). `--close 3,5 --reason "..."` closes lessons, `--open 3,5` opens them again. |
| `uv run test_tools.py --suite feedback` | The questions of repaired problems (`feedback_tests.csv`). `--suite all` runs them too, after the others. |
| `uv run report.py` | Version 4: the weekly knowledge-gap report (`learning/report_DATE.md`). No Gemini. |
| `uv run gemini_check.py` | One short request to each Gemini model: READY, DAILY LIMIT USED (with the reset time), BUSY or KEY PROBLEM. Run it before a big test run. |
| `uv run app_check.py` | The Streamlit screen with the real Gemini, no browser: a Roman Urdu question about a site visit request with no reply yet, version 4: a 👎 with its reason under a real answer, which the admin then sees, and version 5, the whole loop: a site visit asked for in the chat, approved on the architect side, its report sent on the day of the visit, and read back in the chat with its download button. Phase 4: it also opens the admin panel (with a password made for the run) for the Feedback tab and the demo date in Demo tools. Works on copies of data/, learning/ and the PDF folders. 16 checks. |
| `uv run check_portfolios.py` | Checks the portfolio data and that the 15 PDFs in `portfolios/` are the files of `portfolio_manifest.csv` (name and sha256). No key. |

Every test runs on a fresh copy of `demo_data`, with the demo date 2026-11-25, so your
real files never change. The output is saved line by line to `test_results.txt`
(and `chat_check_results.txt`), so Ctrl+C keeps what has run.

Gemini's free tier has a daily limit of requests for each model. When every model has used
it up, the agent says so at once instead of waiting, and the test scripts stop and count only
the runs that happened. The limit resets once a day (about 1 PM in Pakistan), and the agent tries
the models again after that by itself, without a restart (phase 9b); run the rest
then with `--only` (questions) or `--chat` (chats). `uv run gemini_check.py` shows which
models are ready, and when Google says a used-up model resets.

## Before a demo or presentation

1. If your `.env` has a line `BUILD_SMART_TODAY=...`, put `#` at its start (version 9 does not
   need it: the demo story moves to today by itself, and a fixed date would show an old date).
2. `uv run reset_demo.py` puts the data back to its starting state and moves the demo story to
   today: every demo date, the report and agreement PDFs, and free slots for the next 30 days.
   The "Reset demo data" button in the admin panel (Demo tools) does the same.
3. Check that `ADMIN_USERNAME` and `ADMIN_PASSWORD_HASH` are in `.env` (`uv run make_admin_hash.py`), so you can open the admin panel. The homeowner and architect logins of the demo are in your private list (`uv run make_demo_logins.py` makes it, once).
4. Optional: `uv run check_all.py` (15 to 70 minutes, no key) to see everything pass first. Close the
   app first: the run fails if anything in your real folders changes while it runs.

## Demo people (demo date 2026-11-25)

The dates below are the demo's own. Since version 9 the demo story starts today: every date
moves by the same number of days, so "24 November" becomes yesterday and "8 December" becomes
13 days from today, and the story stays the same.

| Homeowner | Architect | Where they are |
|---|---|---|
| Nadia Ali | Shawal Khan | Agreement sent (480,000 PKR), waiting for her to accept or reject |
| Kamal Shah | Misbahud Din | Hire request still pending, so no agreement yet |
| Hamid Raza | Mujtaba Saeed | Project active; one visit done with a report, one approved on 2 December 11 AM to 1 PM, and a request for 8 December sent on 24 November at 3 PM, with no reply yet; five drawings, the last one (stage 4, sent on 23 November) waits for his answer |
| Zainab Iqbal | Ar. Fahad | Project active; one visit done in November with report R002, one approved for the story's own day at 10 AM (so its report can be written in a demo), and a site visit request with no reply since 21 November 9:30 AM (86 hours, so the admin panel lists it) |

## Architect names

You can type a short name: "Fahad", "Architect Fahad" and "Ar. Fahad" all find Ar. Fahad. Titles are no part of a name: Ar, Arch,
Architect, Dr, Engr, Prof, Mr, Ms and Sir (one list, `TITLE_WORDS` in `records.py`).
If a name fits two architects ("Ahmed" fits Salman Ahmed and Ahmed Mehmood), the tool
refuses and the agent asks which one. A full name whose vowels are spelled another way is the same name: "Areeba Ahmed" finds Areeba
Ahmad, because in Urdu both are written the same (`tools.heard`), and the card, the log and the record get the saved spelling. A first
name that only sounds alike ("Shawwal") is asked, never guessed.

## The files

| File | What it is |
|---|---|
| `agent.py` | The chat loop: sends the chat to Gemini, runs the step Gemini asks for (one of five tools and its action), sends the result back, remembers the chat. Holds the system prompt, the language lock, the negotiation lock, the rulebook lock, the backup models and (version 6) the check of every tool call against the tool's own inputs. |
| `tool_specs.py` | The one place where the tools, their actions and inputs are named. The MCP server, what Gemini is told and the lists of steps that save are built from it, so a new action needs its lines here and its Python function in `tools.py`. |
| `mcp_server.py` | Our own MCP server (official Python SDK, stdio): the tools of `tool_specs.py` for the person who is asking. It uses the code of `tools.py` and `once_only.py`, checks who is asking itself, refuses a save without a once-only key, and logs only to stderr, never what a person typed. |
| `mcp_link.py` | The app's one link to that server: starts it at the first visit, asks it, starts it again when it stopped or when its code changed, repeats a call once (a save only with its key). |
| `test_mcp.py` | The checks of the MCP server and its link, most of them with the real second process (see the commands table). |
| `one_turn.py` | One message of a homeowner and its answer, the same for the page and for Slack: the waiting card, the agent's answer, errors in plain words, Forget me. Moved out of `app.py` on 26 December 2026. No Streamlit and no Slack. |
| `slack_bot.py` | The bot in Slack (Bolt for Python, Socket Mode): takes the direct messages, waits for a burst, asks `slack_link.py` who it is, answers through `one_turn.py`, sends the files and an architect's news. The app starts it. |
| `slack_link.py` | Which Slack person belongs to which Build Smart account: the code, the connection and its end. |
| `slack_text.py` | What the bot writes: its own sentences in three languages, and a reply in Slack's marks, with everything escaped. |
| `page_words.py` | The language switch of the homeowner's page, and the fixed texts of the page in Roman Urdu and Urdu script. |
| `places.py` | Where the cities of Pakistan and some abroad are, only to put the architects of the nearest city first when nobody is in the homeowner's own city. No ranking of architects. |
| `language_choice.py` | The language an account chose (`data/.languages.json`). No Streamlit. |
| `test_language.py` | The checks of the language switch (see the commands table). |
| `architect_signup.py`, `architect_signup_ui.py` | An architect signs up: the rules of the steps and of the team's answer, and the pages. |
| `test_architect_signup.py` | The checks of the architect's sign-up (see the commands table). |
| `drawings.py`, `drawing_words.py`, `drawing_ui.py` | The architect's drawings: the rules and records; what the assistant says about them in three languages, and the changes in the person's own words; the homeowner's Drawings page and the architect's tab. |
| `demo_drawings/` | Seven sample drawings for the demo (made for it, "Sample for the demo"): `G001.pdf` to `G005.pdf` of the demo project, and `ground_floor_v1.pdf` and `ground_floor_v2.pdf` to send in a demo. |
| `test_drawings.py` | The checks of the drawings (see the commands table). |
| `visit_time.py`, `visit_time_ui.py` | Another time for a site visit, for a request and for a visit that is approved already: the rules, the records and what the assistant says; the homeowner's card with its three buttons, and the architect's form with only free times. |
| `test_visit_time.py` | The checks of another time for a visit (see the commands table). |
| `new_time.py`, `new_time_ui.py`, `time_words.py` | Another time that the homeowner asks for, for a meeting or a visit: the rules, the records and what the assistant says; the free days and times as buttons; which messages ask for it. The architect's section is in `architect_page.py`. |
| `test_new_time.py`, `time_words_tests.csv` | The checks of it (see the commands table), and the messages they read. |
| `kept_inside.py`, `test_inside.py`, `inside_tests.csv` | What stays inside the agent: the messages that ask for its instructions, the last look at every reply, the fixed answer; the checks and the messages they read. |
| `project_status.py`, `status_ui.py`, `test_status.py` | The status of a project: the question, the rules of the health and the sentences; the card in the chat and the page Status; their checks. |
| `portfolio_fetch.py`, `test_portfolio_fetch.py` | Only the online copy: brings the 15 portfolio PDFs, which are not in git, from a private dataset, and keeps only the checked copies (docs/DEPLOY.md). |
| `invite.py` | Only the online copy, and only with the setting `ACCESS_CODE`: the first page asks for a code, typed or in the link, before anything else is drawn. Every login behind it stays (docs/DEPLOY.md, "Who may open it") |
| `demo_door.py` | Only behind that code, and only with the setting `DEMO_DOOR`: buttons on the login pages that open the demo people without a password, for those who test the app. The login is the same as any other (rights, limits, 30 minutes, activity log) |
| `admin_dashboard.py` | The look of the admin panel (28 December 2026): four cards with a coloured icon (users, consultations, active projects, site visits), a ring with homeowners and architects, columns with the new requests of the last six weeks, the grey page with white cards and the blue menu. Every number comes from the records; nothing here changes one. The graphs use Altair, which comes with Streamlit; their colours were tested for colour-blind people. |
| `admin_projects.py`, `test_admin_projects.py` | The group Projects of the admin panel, view only: every project with a search and its status; one project in full (both people, the agreement, every version of every drawing, every site visit with each changed time and its report); and every site visit in one list, with who meets whom, its four steps, its report in words and as a PDF, and whether it was read. |
| `report_drafts.py`, `visit_report_ui.py` | The draft of a site visit report, and the visit on the architect's page after its approval: the four steps, the form in three parts, the look at the PDF before it is sent, the list with its counts. |
| `pdf_window.py` | A PDF in a window over the page: a portfolio, an agreement, a visit report. |
| `visit_facts.py` | What the architect checks on a visit comes only from the person, never from Gemini. |
| `test_visit_reports.py` | The checks of the drafts, the list, the windows and the purpose of a visit (see the commands table). |
| `conduct.py`, `conduct_ui.py` | Report a problem: the rules of a report, a warning and a block, the window on both sides and the admin's Reports tab. |
| `test_conduct.py` | The checks of reports, warnings and blocks (see the commands table). |
| `slack_ui.py` | Slack on the page: Account, Slack (the code, Disconnect) and Admin, Health, Slack. |
| `slack_manifest.json` | The settings of the Slack app, to paste at api.slack.com/apps: four rights, two events, Socket Mode. |
| `test_slack.py` | The checks of the Slack bot (see the commands table). |
| `message_schema.py` | Version 6: the schema before the intent step. The fixed shape of every message (`IncomingMessage`) and its checks, before Gemini sees anything. |
| `error_path.py` | Version 6: the error path. Every kind of error, the step it happens in, its automatic fix, what the homeowner is told and what the team does; records each error in `learning/errors.csv`. |
| `check_all.py` | Version 6: runs every check and prints one summary. Phase 5: fails if your real folders changed during the run. |
| `check_setup.py` | Phase 5: every check works on temporary copies (data, learning, PDFs, outbox, a test secret), in a temporary folder that goes away when the check ends, also after a failure (`temp_folder`); the lessons of a live check; the temporary folder of a replay; the folder fingerprint for check_all.py. |
| `console.py` | Phase 5: stdout and stderr in UTF-8, so emoji and Urdu print through a pipe on Windows. Every script that prints calls it. |
| `email_approval.py` | Version 7: the email to the architect about a site visit request: its text, its signed Approve and Reject links (one use, 48 hours), sending it (or keeping it in the outbox), and what a link opens. |
| `app.py` | The Streamlit screen: the same agent as a chat page, with the five UX rules. The side panel switches between the three screens: homeowner chat, architect side and admin panel (phase 4). |
| `access.py` | Phase 9b: the login gate of each screen (three separate login slots in the browser session, 30 minutes idle lock, log out, change password) and its forms. |
| `accounts.py` | Phase 9b: homeowner sign-up, architect and admin logins, bcrypt passwords, the five-wrong-tries lockout, and who is logged in for the code that runs (`accounts.current()`). The only file that reads the account tables. |
| `updates.py` | Phase 9b-2: the notices between a homeowner and an architect, in both directions (no Streamlit, no Gemini). Every action that changes a record between the two writes two lines in `notifications.csv`: a "new" one for the other person and a "done" one, already read, for the person who acted. The 16 events and their texts in English, Roman Urdu and Urdu script are in this file; a line stores only the event and its values. Each person reads only their own lines. Marking as read (the button, or acting on the item) is done here, and so is saving that a toast was shown, after the screen has had it. `news_since` gives the chat one short line for Gemini: what architects did on this homeowner's records since their last message (fixed words, the record ID and the architect's name). |
| `agreement_ui.py` | The Accept and Reject buttons under an agreement in the homeowner chat, their two cards (a rejection asks for one of four fixed reasons) and the result line. No Gemini. It only draws: `agent.py` checks the record and the agreement lock, and the same tool as for a typed decision saves it. |
| `updates_ui.py` | Phase 9b-2: the screens of the notices: "New updates" and the sidebar Updates list (latest 10, Show older) in the homeowner chat, the Notifications box at the top of the architect side, and the toasts. A small box checks the file every 5 seconds. A notice about a record has Open (`open_update.py`). |
| `project_facts.py` | Class of 24 December 2026: the city and the kind of a project come only from the person: their words in this chat, their earlier record with the same architect, or their answer to one short question. |
| `meeting_held.py` | Class of 24 December 2026: what counts as "the meeting was held" in the three languages, when it starts the step that asks the architect for the confirmation, and the code's own words for it. |
| `test_class_points.py` | The checks of the eight class points of 24 December 2026 (no key, no Gemini). |
| `open_update.py` | Class of 24 December 2026: where an update leads. One table says it for every kind of update (a new kind needs one line there). For the homeowner it finds the chat in which the request was made and writes the record's state now; for the architect the section with that request. Only the owner's own records, no Gemini. |
| `friendly_time.py` | A saved date and time as a person says it ("Today, 1:03 PM", "9 Nov, 5:00 PM"), in the three languages. Only what a screen shows: the saved data does not change. |
| `make_admin_hash.py`, `make_demo_logins.py` | Phase 9b: you run them; Claude never sees a password. The first makes the `ADMIN_PASSWORD_HASH` line, the second the demo logins (see below). |
| `activity.py` | Phase 4: the activity log (`data/activity_log.csv`): one row for every change and view, written in the same lock as the change, with a hash chain that shows an edit outside the app. |
| `admin_page.py` | Phase 4: the admin panel, a wide page with its tabs in six groups: Today (Overview, Waiting, Reports, Usage), Projects (All projects, Site visits), People (Architects, New architects, Look at an architect, Homeowners with the switch for new sign-ups, Portfolios), Logs and records (Activity, Records, Notifications, Data check), Health (Errors, Chat steps, MCP server, Slack, Learning), and Demo and about (Demo tools, About this app). The Overview starts with four numbers and what needs attention. |
| `records.py` | Phase 5, part 2: reads every CSV file the agent uses, also after an edit by hand in Excel or a text editor (BOM, Windows line endings, extra spaces, other letter case, dates like 16/12/2026 and times like 4:00 PM or 16:00). A row it cannot read is left out on the safe side, kept in the file as it is, and listed in the admin panel's Data check tab with the file, the row number as Excel shows it and the column. Reading never writes. Part 2b: a date like 05/12/2026 is read one way only with a clue from its column or the 90-day rule, and each reading is listed and in the activity log; a missing file reads like an empty one and is listed. |
| `architect.py` | Version 5: the architect's actions, no AI: accept or reject consultations and hire requests, send the agreement, approve or reject site visits, send the report. Same records, fixed rules, a notification to the homeowner. Version 7: every decision is written to `data/decisions.csv`, with where it was made (screen or email). |
| `architect_page.py` | Version 5: the "Architect side (demo)" page of the screen. Version 7: how each request's email went, and the confirm page an email button opens. |
| `outbox/` | Version 7: made on first use. Every email to an architect, as an `.eml` file (opens in any email program) and a line in `emails.csv`. Reset clears it. Never in the zip or on GitHub. |
| `.approval_secret` | Version 7: made on first use when `APPROVAL_SECRET` is not in `.env`. The key that signs the email buttons, and (phase 5) the source of the activity log's key. Made once under a lock and always read from disk. Never share it; never in the zip or on GitHub. |
| `agreement_pdf.py` | Version 5: makes an agreement PDF from the Build Smart template (PCATP format) when the architect sends no own PDF. Phase 9c: the contract does not speak of a chat (the app has none between the two Parties), and `make_template()` makes the blank form in `agreements/` again whenever the contract text changes. |
| `report_pdf.py` | Version 5: makes the site visit report PDF in the same format as the Build Smart app (Site Inspection Report). `uv run report_pdf.py` remakes R001 and R002. |
| `.streamlit/config.toml` | UI part 1: the Build Smart theme and fonts of the screen, and the server settings (uploads up to 30 MB; every box but the portfolio one stops at 10 MB). No secrets. |
| `tools.py` | The tools. All booking, hiring and name rules are checked here, in Python code. The tools Gemini sees are named in `tool_specs.py`; here is the step each action runs (phase 7a-2). The rulebook step, `rules_and_fees`, is in `rag.py`. No Streamlit code: the MCP server (`mcp_server.py`) runs them. |
| `rag.py` | Version 8: the rulebook search (RAG). Splits the rulebook into sections, scores them by keywords (BM25) and by meaning (Gemini embeddings, `gemini-embedding-001`, 768 numbers), combines the two rankings, keeps the 3 closest, and saves the section vectors in `knowledge/index.json`. Falls back to keywords when embeddings fail. |
| `rag_eval.py`, `rag_eval_questions.csv` | Version 8: the eval of the rulebook search and its 167 questions. |
| `reply_rules.py` | Phase 9c: the code fixes of a draft reply, one small function per rule, with its lines in English, Roman Urdu and Urdu script (see lock 13 of the locks on every reply): a pending request never called booked, a decision named, a read request shown at once, a passed date said, one rates line, the name only where it helps, no invented active project, no app chat, nothing received before the Yes, one Sorry line, the visit fee line. A fix is built from the tool results (architect, date, time, request ID) and is logged in the guard log by its rule's name only, never with message text. |
| `orders.py` | The instructions for Gemini inside a tool result are marked here where they are written, for one turn only, so the reply check can take a copy of one out of a reply. |
| `test_phase9c.py` | Phase 9c: the checks of the items above (see the commands table). |
| `test_ui.py` | The checks of the screens after the UI task (see the commands table). |
| `test_security.py` | The checks of the security fixes before the app goes online (see the commands table). |
| `cards.py`, `live_steps.py`, `test_ui_part1.py` | UI part 1 (23 December 2026): the one card that asks for every decision, the steps shown while the agent works (they fold into "What I did"), and their checks. |
| `project_steps.py`, `test_project_steps.py` | UI part 2 (24 December 2026): "Your project" in the homeowner's sidebar: Consultation, Meeting held, Hire request, Agreement, Site visits, worked out from the records each time and never stored. |
| `architect_cards.py`, `time_picker.py`, `test_chat_cards.py` | 29 December 2026: a list of architects as cards, everybody who is free at one time, free days and times as buttons, and their checks. |
| `start_cards.py` | 29 December 2026: the start page: what comes next in the person's own project, the five cards, three architects beside the first. |
| `card_look.py` | 29 December 2026: the look of every card in one place (docs/DESIGN.md). Only CSS on the keys of the containers. |
| `test_agreement_buttons.py` | The checks of the buttons under an agreement (see the commands table). |
| `test_phase13.py` | Phase 13: the admin panel in groups, the waiting list, usage per account (13a), then alerts, new architects and the sign-up switch. |
| `waiting.py`, `admin_today.py`, `reminders.py` | Phase 13a: everything that waits for someone with its age, and the admin's Waiting and Usage tabs. Class of 24 December 2026: from Waiting the admin sends the person a late item waits for a reminder (a new update), once in 24 hours for each item; the activity log keeps who reminded whom about what. Usage also shows what the last 7 days would cost on the paid plan, and how fast Gemini answered. |
| `spending.py`, `prices.py` | Class of 24 December 2026: usage in money. `spending.py` counts the tokens of every answer and every rulebook search for its model, account and chat in `data/.gemini_spend.json` (git-ignored; an account and a chat are there only as a hash, never the chat's link id; 35 days). `prices.py` is the one place for the prices of the paid plan, with their date and source, and for the rupee rate. |
| `alerts.py` | Phase 13b: the Needs attention lines, worked out from the records every time and never stored, for a homeowner and an architect in short groups (Waiting for you, Waiting for others, Coming up): a homeowner's (three languages), an architect's (English) and the admin's (locked logins, Gemini at 80% of the day, rising errors, Data check problems, long waits, sign-up cap). |
| `architect_admin.py`, `admin_people.py`, `switches.py` | Phase 13c: the admin adds an architect (profile, hours, slots, login; a generated 14-character first password shown once and kept nowhere), looks at an architect read only, and pauses new sign-ups (`data/app_switches.json`, checked in `accounts.signup`, message in three languages). Admin actions write one `new` notice for the person. A demo reset removes added architects fully and the admin's reset button lists them first. |
| `admin_feedback.py`, `test_feedback.py` | 29 December 2026: the admin's Feedback tab (Health): 👍 and 👎 of the last 30 days with the reasons, replies corrected by code, and the open problems with names, emails and numbers hidden. It only shows. |
| `feedback_tests.csv` | The questions of repaired problems, each with the demo homeowner who asks it and the problem it came from. |
| `learning/lesson_events.csv`, `turn_counts.csv` | Phase 13d: one row for every time a lesson happens (time, lesson, origin person or check, chat label, account label), and the turns of each day by origin. Open problems are ranked by distinct accounts first. Live checks keep their lessons by default (origin check); `--no-save-lessons` turns it off. |
| `knowledge/build_smart_rules.md` | Version 8: the Build Smart rulebook, 60 sections. Each has an id, its source (a part of the Build Smart app design, the app's Terms and Conditions, the project owner, or an assistant rule) and sample questions. Edit it in plain text; `test_rules.py` checks its numbers against the code. |
| `local_notes/` | Phase 9a: private notes of this computer. Git-ignored like `outbox/` and `learning/`. Never in the zip or on GitHub. |
| `knowledge/index.json` | Version 8: made by `uv run rag.py --build`: the vector of every section, with the model name and a fingerprint of the text, so only a changed section is embedded again. Not secret. |
| `chat_store.py` | Phase 8b: the saved chat. Saves the chat to `data/chats/` after every turn (a hash as the file name, private numbers hidden in what a person can read), opens it again from the page link, removes chats after 7 days, and knows the "forget me" words. The file keeps the link id sealed, so that the app can bring its owner (only) back to the chat: from Open on an update and from My chats. No Streamlit. |
| `once_only.py` | Phase 8b: nothing done twice. A key for every Yes card, checked and recorded in the data lock with the write; the step claim for the site visit email. Keys in `data/.once_only.json` (git-ignored, no names or messages). |
| `restart_check.py` | Phase 8b: three separate Python processes for a site visit and a consultation: the card is saved, two tabs press Yes after a "restart", a third process presses Yes again. Last line `RESTART CHECK: N of N`. Part of `check_all.py`. |
| `random_presses.py` | 30 December 2026: takes a person, opens the page, writes or chooses something now and then, and presses any button, on all three sides and on a temporary copy of the demo data. An error page, or a page that never comes to rest, is an error with the way that led to it. `uv run random_presses.py 14 12` goes fourteen minutes with seed 12, so a found error can be walked to again. Not part of `check_all.py`, because it goes another way every time. |
| `guards.py` | Hallucination guards: false claims that something was done ("I have booked it", "I have started the process"; `claim_tests.csv` holds the sentences the checks read), unknown names, invented times, dates, prices, years of experience, sizes, counts and project years, any phone number, email or website, an offer of a backup architect (Build Smart has none), and ranking ("X is the best"). |
| `language.py` | Tells English, Urdu script and Roman Urdu apart. |
| `test_rules.py` | The locks, guards, portfolio tool, negotiation note, goodbye, language detection, the lessons, the architect side, the schema check, the error path, the email to the architect, the rulebook search, the slot calendar, (phase 4) the activity log and the team password, and (phase 5) the keyed log, safe files and checks on copies, and (phase 5, part 2) every kind of hand edit to the CSV files. |
| `learning.py` | Version 4: the lessons, the thumbs with their reasons, the ranking of the open problems, and the numbers of the Feedback tab. |
| `improve.py` | Version 4: the open problems on the terminal: ask a question again, close a lesson, open it again. |
| `report.py` | Version 4: the weekly knowledge-gap report. Version 6 adds the errors of the week and the ones for the team. |
| `learning/` | Made on first use: `lessons.csv`, `feedback.csv`, `changelog.md` (what the team closed, and why), the reports and (version 6) `errors.csv`. Never in the zip or on GitHub, because it can hold homeowners' messages. The agent never reads it. |
| `chat_check.py` | 13 long live chats with the real Gemini, every reply checked. |
| `screen_test.py` | Offline test of the Streamlit screen (pretend Gemini). |
| `app_check.py` | Live check of the Streamlit screen for versions 3 to 5, and the admin panel (phase 4). |
| `gemini_check.py` | Is Gemini ready? One short request per model, and the reason if not. |
| `check_portfolios.py` | Checks the portfolio data and PDFs. |
| `test_tools.py` | Runs the test questions through Gemini and scores them. |
| `tool_tests.csv` | The 10 homework test questions. |
| `safety_tests.csv` | 31 hallucination, trick and portfolio test questions. |
| `v2_tests.csv` | 20 agreement and site visit test questions. |
| `agreements/`, `reports/` | Demo contract and site visit report PDFs (marked DEMO ONLY). The agreements follow the PCATP agreement format (see below); `agreements/TEMPLATE_Architect_Owner_Agreement.pdf` is the blank form for any building. The reports follow the Build Smart report format. New ones made on the architect side are saved here too (report photos in `reports/photos/`). Phase 5, part 2 (review finding L5): only the blank TEMPLATE is in git; the demo PDFs (A001 to A003, R001, R002) are made from the demo records on the first start. |
| `demo_photos/` | Two roof slab photos from a Build Smart report (the steel before the pour, and the pour), to upload in the report form during the live demo. |
| `reset_demo.py` | Resets `data` from `demo_data`, and removes the agreement and report PDFs and photos made during a demo and the portfolio PDFs architects uploaded (the demo PDFs, the 15 portfolios and any other file stay). Run it before a demo and before you upload the project. |
| `docs/PLAN.md` | What is being built and what comes next: the instructor's requirements, the phases and the decisions already made. Read it before every task. |
| `docs/REVIEW_FINDINGS.md` | Every finding of the 4 December review, its status, and the lessons that new work must keep. |
| `docs/DEPLOY.md` | What an online copy needs: the settings by name, Python 3.14, the files the app writes, and what a restart loses. |
| `docs/HOW_IT_WORKS.md`, `docs/pictures/` | This file, and the pictures of the README. |
| `.github/workflows/check.yml` | The offline checks on Linux on GitHub: on a push to `main`, without any secret. |
| `data/` | The live CSV files the agent reads and writes. Phase 5, part 2 (review finding L5): never in git; the first start builds it from `demo_data/`. Phase 4: also `activity_log.csv`, `.activity_head` (the row count and the last hash) and `activity_archive/` (the old logs kept after a reset, the last 10). |
| `demo_data/` | The clean starting copy of the data, including `portfolios.csv` (88 projects). The source of `data/` on every computer. |
| `portfolio_pdf.py` | The quick summary PDF of a portfolio (phase 7a-4), and the download names of both files. |
| `portfolio_store.py` | The only module that reads or writes portfolio files: which PDF is in use, an upload, put back, and the project list. The record is `data/portfolio_files.json`. |
| `portfolio_check.py` | The check of an uploaded PDF, on this computer only: type, password, size, pages; it covers phone numbers, emails, web addresses and CNICs, and removes scripts, links and attachments. |
| `portfolio_ui.py` | The portfolio card (homeowner, architect, admin), My portfolio with the upload and My projects, and the admin's list. |
| `test_portfolio.py` | The checks of the portfolio files (see the commands table). |
| `portfolios/` | Put the 15 portfolio PDFs here (not in the zip or on GitHub, they are large). In git are only `README.txt` and `portfolio_manifest.csv` (name, pages, size and sha256 of each). PDFs uploaded by architects go to `portfolios/uploads/`, also never in git. |

## Other ways to run it

- The chat in the terminal, without a page: `uv run agent.py`. Type `bye` (or `Allah Hafiz`) to stop.
- The 15 portfolio PDFs: copy them into `portfolios/` (see `portfolios/README.txt`), then run `uv run check_portfolios.py`.
- The admin login is `ADMIN_USERNAME=admin` and `ADMIN_PASSWORD_HASH='...'` (a hash, never the password). `uv run make_admin_hash.py` asks for the
  password twice, hidden, and prints only that line. On a server the settings go into the app's Streamlit secrets.
- The page (`uv run streamlit run app.py --server.address 127.0.0.1`) is reachable only from this computer, because the start command names
  that address. The config names none: a host sets its own.

## How the project grew, version by version

The notes below are the working notes of each version and phase. The sections above describe the parts in detail.

Phase 4 adds an admin panel. The screen now has three parts: the homeowner chat (open to
everyone), the architect side and the admin panel (both only for the Build Smart team; phase 9b replaced
the one shared team password by a login for every person, see [Phase 9b](#phase-9b-logins-and-access-control)). The records, the errors, the demo date and the reset moved from the homeowner's
side panel into the admin panel. An activity log records every change and view in the app, and
shows if a row was changed outside the app. See [Phase 4: the three screens and the admin panel](#phase-4-the-three-screens-and-the-admin-panel)
above.

Phase 5 (part 1) makes it safer. The activity log's hashes are now keyed with the app's secret, so
nobody can rebuild them without it. PDFs, report photos and the rulebook index are written to a
temporary file first, so a file open in a PDF viewer is never left half written. Every check works
on temporary copies, and `check_all.py` fails if your real folders changed. Scripts no longer crash
when their output goes through a pipe on Windows. See [Phase 5, part 1: safe files and checks on copies](#phase-5-part-1-safe-files-and-checks-on-copies) above.

Version 9 makes the journey work on any day, as the instructor tested it live. Every architect
now has working days and hours (`data/working_hours.csv`), and free one-hour slots are made from
them for the next 30 days, so "book Ahmed Mehmood on 16 December at 2 PM" works. When a time is
not free, the agent says why in one line (a day off, outside the hours, already booked, more than
30 days ahead) and offers that architect's nearest free times. The steps are connected: after
the meeting the architect presses "Meeting held" on the architect side (from the meeting's start
time, after one confirm step), and only then hiring opens for the homeowner; every locked answer names the next step. The demo story moves to today on
the first start, so the demo dates never go stale. See [Version 9: availability and the connected journey](#version-9-availability-and-the-connected-journey) above.

Version 8 adds RAG (Retrieval-Augmented Generation) over Build Smart's own rules. When a homeowner
asks how Build Smart works ("when can I hire?", "is a site visit free?", "can I get the
architect's number?"), the agent first searches the Build Smart rulebook
(`knowledge/build_smart_rules.md`, 60 sections written from the Build Smart app design, the app's Terms and
Conditions, the project owner's answers and the agent's rules,
each with its source), then Gemini answers only from the sections it found. The search uses
keywords (BM25) and meaning (Gemini embeddings) together, keeps the 3 closest sections, and
finds nothing when no section is close, so the agent says the rulebook does not cover it instead
of guessing. Under the answer, the screen shows the sections and where each rule comes from. See
[Version 8: the Build Smart rulebook (RAG)](#version-8-the-build-smart-rulebook-rag) above.

Version 6 adds the two points the instructor asked for. First, a schema before the intent
step: every message is put into one fixed shape and checked in code before Gemini sees it,
and every tool call Gemini makes is checked against that tool's own inputs before Python runs
it. Second, a clear error path: every error is named, recorded in one place
(`learning/errors.csv`, never with a key), handled in a fixed way, and the homeowner is always
told whether anything was saved. The screen shows both, and `uv run check_all.py` runs every
offline check with one summary. See [Version 6: the schema check and the error path](#version-6-the-schema-check-and-the-error-path) above.

Version 7 brings a site visit request to the architect in two places: the architect side of the
app, as before, and an email with Approve and Reject buttons. The buttons are signed links that
work once and end after 48 hours, and they open a page in the app that asks the architect to
confirm. The first answer counts, both places run the same rules, and every decision is recorded
with where it was made (`data/decisions.csv`). Without an email account the emails wait in the
outbox and show on the architect side. See [Version 7: the site visit request by email too](#version-7-the-site-visit-request-by-email-too) above.

Version 5 adds the architect side to the screen, with no AI. In the Build Smart design the
architect answers requests and sends reports from the architect side of the app; the agent is
only the homeowner's assistant. So the screen now has a second page, "Architect side (demo)",
where a person plays the architect: accept or reject consultation and hire requests, send the
agreement (an own PDF, or one made from the Build Smart template in the PCATP format), approve
or reject site visit requests, and send the site visit report (report type, completed work %,
phase, observations and notes, photos) with its PDF in the same format as the app's Site
Inspection Report. Every button runs fixed rules in Python (`architect.py`) and writes the same
records the agent reads, and the homeowner is notified. The architect's decisions are the
human approval step, so they never go to the AI. A demo date (since phase 4 in the admin panel,
Demo tools) moves the app's date on, to show time rules live: a meeting that is over, 48 hours
without a reply, the day of a visit. See [Version 5: the architect side](#version-5-the-architect-side) above.

Version 4 collects the mistakes for the team. Every failed test, every reply a lock in code had to fix, and every answer a
homeowner marks 👎 becomes a lesson. The problem that happened to the most different people comes first. A person repairs the
cause, asks the same question again and keeps it as a test. The assistant never changes its own rules, and Gemini is not trained.
See [Version 4: learning from mistakes](#version-4-learning-from-mistakes) above.

Phase 7a-2 (December 2026), asked by the instructor: Gemini now has five tools instead of eleven, so it is easy
to see what the agent does. Every feature and rule stays; see [The five tools](#the-five-tools) above.

Version 3 added backup site-visit architects. Phase 7a-1 (December 2026) removed that feature
on the instructor's decision: the MVP has no backup architects and no 48-hour backup rule. A site
visit request with no reply now stays waiting until the homeowner's own architect answers, and the
admin panel lists a request that has waited 48 hours.

Version 2 added the agreement and site visits, as in the Build Smart app design (the agreement
and site visit parts): the agent delivers the contract PDF the architect prepared, the
homeowner accepts or rejects it in their own words or with the buttons under it, an accepted agreement starts the project,
and the homeowner can then request site visits from their own architect and read the reports.

Version 1.1 added portfolios: a homeowner can ask why to choose an architect, and the
agent shows evidence from that architect's own portfolio. The agent never ranks
architects; the homeowner decides. Whenever a rate, a fee, a booking or a hire request
comes up, the agent says that rates are negotiable with the architect.

Data: the 15 architects are real, used with their consent, from their own portfolios.
Their phone numbers, emails and client names are not in the agent's data. Rates marked
`demo` in `architects.csv` were set for the demo (between 400 and 800 PKR per sq ft);
the two marked `app` come from the Build Smart design. Homeowners, slots and consultations
are made up.

## The class checklist of 18 December 2026

This section answers the class checklist for the demo on Friday 18 December 2026, in the order of the checklist. Each part says what exists, where it is in the code, and what it does not do.

### 1. Live

The app runs on this laptop with the real Gemini: `uv run streamlit run app.py --server.address 127.0.0.1`. The checks with the real Gemini are `uv run check_all.py --live` (it includes `test_tools.py` with the homework, safety and v2 suites), or one by one `chat_check.py`, `app_check.py` and `test_tools.py` (they use the free daily limit, so they run only when asked). The live run for phases 8a and 8b together was done on 16 December 2026 (see `docs/PLAN.md`, "The live run of 16 December"). Putting the app on a cloud host is phase 10, not done: [docs/DEPLOY.md](DEPLOY.md) says what an online copy needs, and the honest note under "Saved state" below says what it would lose on a restart.

### 2. Guards

See the [Guards](#guards) section: ten guards in three places (before the AI, at the tools, after the AI), each plain Python, each with a row in `logs/guard_log.csv`, and `attack_check.py` runs ten attacks against a fooled AI. Phase 8b adds no new guard to that table; it adds the once-only key (part 5) and Forget me (part 6).

### 3. Search

- **What it is.** `rag.py` searches the Build Smart rulebook (60 sections) with keywords (BM25) and with meaning (Gemini embeddings), then merges the two rankings by reciprocal rank fusion and keeps the 3 closest sections. Details: [Version 8](#version-8-the-build-smart-rulebook-rag).
- **Live lookup tools.** Data that changes (architects, free times, consultations, agreements, visits) is never searched in the rulebook. The tools read the CSV files live every time, so an answer is never older than the file.
- **Agentic choice.** Gemini chooses which of the 5 tools to call, and may call read-only tools again (at most 8 Gemini answers for one message). Python checks every rule before anything is saved; a lock in code makes sure a rules question really goes through `rules_and_fees`.
- **How good it is, from `rag_eval_results.txt` (132 questions, live run of 14 December 2026; 134 since phase 9a, 155 since 27 December 2026, 164 since 28 December 2026, 167 since 29 December 2026, run again in the live step).** Keywords only: right section in the top 3 for 96%, MRR 0.84. Keywords and meaning together: 98% and MRR 0.90 (0.91 with the other query type). Every out-of-scope question finds nothing. Three questions miss the top 3 (for example "Will you change my consultation time for me?").
- **No reranker, and why.** No reranker was built or tried, so there is no number for one. The only room it could use is those 3 of 132 questions, and a reranker needs one more model call for every rules question, against a free daily limit of Gemini calls. If the misses grow with a bigger rulebook, a reranker is the next thing to test with `rag_eval.py`.

### 4. Framework

The agent loop is written by hand in `agent.py` (no agent framework): one loop that sends the chat to Gemini, runs the tool Gemini chose, and sends the result back. We chose it so that every rule can be a plain check in code before a write, and the class can read the whole loop. What we give up: tracing dashboards, ready-made retries and memory plugins. The chart is the same as the eight boxes drawn in class.

```mermaid
flowchart TD
    A["1 Message in<br/>(schema check, secrets and numbers hidden)"] --> B["2 Limits check<br/>(per hour, 5 in 10 seconds, daily cap)"]
    B -->|"over the limit: Polite stop"| H
    B --> C["3 Gemini decides<br/>(chooses a tool, or answers in words)"]
    C -->|"no tool needed"| G
    C --> D["4 Tool runs<br/>(the 5 tools, every check in code)"]
    D -->|"read only: back to 3, at most 8 times"| C
    D -->|"changes data"| E["5 Wait: Yes card<br/>(once-only key, chat saved in data/chats)"]
    E -->|"No: nothing saved"| G
    E -->|"Yes"| F["6 Save and log<br/>(then a second wait: Architect decides, saved in a file)"]
    F --> G["7 Reply checks<br/>(truth check, safe reply)"]
    G --> H["8 Reply on screen<br/>with What I did"]
```

1. **Message in.** The text is put in one fixed shape and checked; phone, CNIC and card numbers and keys are hidden before anything is stored or sent.
2. **Limits check.** Messages per chat per hour, 5 in any 10 seconds, and a daily cap for the whole app. Over a limit, the person gets a polite stop and Gemini is not asked.
3. **Gemini decides.** It only chooses a tool, or answers in words when no tool is needed.
4. **Tool runs.** One of the 5 tools runs, with every rule checked in Python. A tool that only reads sends the result back to box 3 (at most 8 times for one message). A tool that would change data stops at box 5.
5. **Wait: Yes card.** Nothing is saved until the homeowner presses Yes. The card has a once-only key, and the chat with its card is saved to `data/chats/` (part 5). No: nothing is saved. Phase 9c: a question keeps the card, under the latest answer with all its details; a new proposal replaces it and a No closes it, and a replaced or closed card can no longer save.
6. **Save and log.** The tool runs again with all its checks, saves, and the step is logged. Some jobs then wait a second time for the architect, who decides on the architect side or with the email buttons; that decision is saved in a file, so it survives a restart.
7. **Reply checks.** The truth check (a number, time or amount must come from a tool result) and the safe reply (no script, image, link or key).
8. **Reply on screen** with "What I did" in plain words.

**Why a reply comes all at once.** Every reply is checked before you see it, so it cannot appear word by word while Gemini
writes it: the status says "Writing and checking the reply...", then the whole reply appears. Under it, a small line says
"Checked before showing" and where the facts came from: your records, the architect list or the assistant's rules. The rulebook has its own
box, which names it. "What I did" says more: that sentences were corrected, that the first draft was written again, or that a safe reply is shown. Checked means the
checks ran; it is not a promise that every sentence is right. The fixed app messages (goodbye, errors, limits) have no line.

### 5. Saved state

- **The chat id is in the page link** (`?chat=` followed by 32 random hex digits). After every turn the chat is saved to `data/chats/` with its waiting Yes card, so a refresh or a restart opens the same chat with the same card. The file is named by a hash of the id, never by the id itself. Written with a temporary file and a replace, so a crash never leaves half a file.
- **The link opens only for its owner** (since the logins of phase 9b). The sidebar says so, in the language of the chat ("This link keeps your chat for 7 days. Only you can open it, after you log in."). Chats older than 7 days are removed (`BUILD_SMART_CHAT_DAYS`). A link that is missing, broken, too old or not a valid id opens a new chat with a short note, never a crash.
- **New chat** starts a new id and keeps the old saved chat until its 7 days are up. The limit key (for the hourly and the 10-second limit) is kept, so neither New chat nor a refresh resets the limits.
- **My chats** (class of 24 December 2026), under New chat and closed at first, lists the person's own saved chats, newest first, with the date and the first message as the title. A click opens the chat, and the limits stay the same. A chat saved before 25 December 2026 is not in the list until it is saved again; its link opens it as before.
- **Nothing done twice** (`once_only.py`). Every Yes card has a once-only key. The key is checked and recorded in the same data lock as the write, so a Yes pressed twice (a double click, two tabs, a stale tab, or after a restart) writes one record and sends one email; the second press says the request was already sent earlier (already booked, once the architect accepted it), in a sentence the code writes from the saved record (Gemini is not asked). The site visit email is claimed before it is sent and marked done after; a claim younger than 2 minutes blocks a second send, and a claim older than 2 minutes that never finished may be retried once. The key file (`data/.once_only.json`) holds no name and no message, only the step, the chat label, the record id and times. It is git-ignored, cleared by `reset_demo.py`, and removed together with its chat after 7 days.
- **The check.** `uv run restart_check.py` runs three separate Python processes for a site visit (record and email) and for a consultation (record only): the Yes card is shown and saved; a new process opens the link, two tabs press Yes at the same moment, and the app "dies" before it can save the chat; a third process opens the link and presses Yes again. It also checks that a slot taken by someone else while the app was down refuses the Yes, and (phase 9c) that a question asked in a chat that came back from disk keeps the Yes card, in the tab and in the saved chat. The last line is `RESTART CHECK: N of N`; `check_all.py` runs it.
- **If the app dies in the middle of a write.** Before the write: nothing saved, the card is still in the saved chat, Yes again works. Inside a CSV write: the file is replaced in one step, so it is the old file or the new one, never half. Between the two files of a booking (slots, then consultations): the calendar repairs itself from the consultations on the next read. After the record but before the key (two writes in one lock, a gap of milliseconds): Yes again meets the tool's own duplicate rule, so nothing is saved twice, but the person reads a refusal instead of "already made" (known, listed in `docs/REVIEW_FINDINGS.md`). After the key but before the email: the retry sends the email once. After everything but before the chat is saved: the old card is still in the file, and Yes shows "already made".
- **A question keeps the card (phase 9c).** If you ask a question while a card waits, the card moves under the latest answer with all its details, and its Yes acts on exactly that card. A No closes it; a new booking or request makes a new card in its place. A replaced or closed card can no longer save: a Yes from an old tab says the request was changed and nothing was saved.
- **The manual steps for Friday.** (1) `uv run reset_demo.py`, then `uv run streamlit run app.py --server.address 127.0.0.1`. (2) Ask for a site visit; the Yes card shows. Copy the link from the address bar. (3) Press Ctrl+C in the terminal while the card shows, and start the app again. (4) Open the same link: the chat and the card are back. (5) Press Yes: one request is saved and one email waits in the outbox. (6) Open the same link in a second browser tab (it shows the old card, because the first tab's reply was not saved there) and press Yes: the answer says it was already requested earlier, with the architect, day and time, and no second record or email appears.
- **Honest limit: a temporary disk.** All of this is files on the laptop's disk. On a cloud host with a temporary disk (Streamlit Community Cloud), a restart of the host would lose the chats, the once-only keys and the records themselves. Phase 10 (deploy) needs a lasting disk or a database first. Two tabs on one chat link share one file (the last save wins).

### 6. Memory

- **Short-term memory** is the saved chat above: what the person said, what the tools returned, the waiting card. Gemini reads only the last 10 turns (`BUILD_SMART_HISTORY_TURNS`); a turn starts at a message the person typed, and a tool call and its result are never split. When turns are cut, and only then, Gemini is told that earlier messages are hidden from it: it must not say what was or was not said there, and it asks the person to repeat it. The locks (name lock, decision lock, the Yes card) still read the whole chat.
- **What the app never keeps about a person:** phone numbers, CNIC numbers, card numbers, passwords and keys (they are hidden before saving, also inside the saved chat file), and nothing that identifies the person across chats except the account ID of the logged-in homeowner (phase 9b: the chat file holds the owner's ID, and only that account opens it).
- **Delete this chat.** The button in the Account menu, or the words "forget me" (also "mujhe bhool jao" and "مجھے بھول جاؤ"). A Yes/No card comes first and nothing is deleted before Yes. Yes deletes this chat's file, its waiting card, the thumbs up or down given in this chat, and the lessons that came only from this chat, and starts a new chat. No Gemini request is used.
- **What stays after that, and why:** bookings, requests, agreements and reports (the architect is part of them; to cancel one, ask your architect); the activity log (it cannot be edited, by design, and holds names and actions but no message text); the error list `learning/errors.csv` (a masked message, the team's record of what went wrong); and a lesson that another chat also sent (the other chat sent the same words).
- **Long-term memory plan (after login, not built).** When login exists, the app may keep per customer, for 90 days after last use: language, city, kind of project, plot size band and the current architect's name. It never keeps phone numbers, CNIC or card numbers, passwords, keys, or the whole chat forever. After login the homeowner can see what is kept about them, and Forget me removes it too.
