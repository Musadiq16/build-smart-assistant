# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Build Smart AI Assistant: is Gemini ready? One short request to each model the agent uses.

    uv run gemini_check.py

For each model it prints one of these:
  READY              the model answered.
  DAILY LIMIT USED   the free requests for today are used up. Google resets them at midnight
                     US Pacific time (1 PM in Pakistan); the line also shows Google's own time.
  BUSY               too many requests in this minute, or Google's servers are full right now.
                     Try again in a few minutes.
  KEY PROBLEM        the API key in .env is wrong, or not allowed.
  MODEL NOT FOUND    Google renamed or removed this model.
  OTHER              anything else, with Google's own message.

It sends at most one short request per model, so it hardly uses your daily limit.
Run it before a big test run, to know if Gemini is ready.
"""
import os
import re
import sys
from datetime import datetime, timedelta

from dotenv import load_dotenv
from google import genai
from google.genai import errors

load_dotenv()
if __name__ == "__main__":
    import check_setup
    check_setup.isolate("gemini_check")   # phase 5: never your real folders, like every check
import agent  # noqa: E402  (the same list of models the agent uses)


def status_of(error) -> str:
    """Sort a Gemini error into one of the words above, from its code and Google's message."""
    code, text = getattr(error, "code", None), str(error)
    if code == 429 and ("PerDay" in text or "per day" in text.lower()):
        return "DAILY LIMIT USED"
    if code in (429, 503):
        return "BUSY"
    if code in (400, 401, 403) and any(w in text for w in ("API key", "API_KEY", "PERMISSION", "UNAUTHENTICATED")):
        return "KEY PROBLEM"
    if code == 404:
        return "MODEL NOT FOUND"
    return "OTHER"


def reset_at(error, now=None) -> str:
    """When Google says to try again ("Please retry in 15h22m37s"), as a clock time on this computer."""
    m = re.search(r"retry in (?:(\d+)h)?(?:(\d+)m)?(?:([\d.]+)s)?", str(error))
    if not m or not any(m.groups()):
        return ""
    wait = timedelta(hours=int(m[1] or 0), minutes=int(m[2] or 0), seconds=float(m[3] or 0))
    return ((now or datetime.now()) + wait).strftime("%d %b, %I:%M %p")


def main(client=None):
    if os.environ.get("BUILD_SMART_EXIT_TEST") == "isolation":
        import check_setup
        check_setup.pretend_writes()   # phase 5, test_rules.py only: where this script's files go (no Gemini)
    if client is None:
        if not os.environ.get("GEMINI_API_KEY"):
            sys.exit("GEMINI_API_KEY is missing. Put it in the .env file.")
        client = genai.Client()
    print("Build Smart AI Assistant: Gemini check, one short request per model\n")
    ready, statuses = 0, []
    for model in agent.MODELS:
        try:
            client.models.generate_content(model=model, contents="Reply with the word OK.")
            status, line = "READY", f"  {model:24} READY"
        except errors.APIError as e:
            status = status_of(e)
            line = f"  {model:24} {status}"
            if status == "DAILY LIMIT USED" and reset_at(e):
                line += f" (Google says: try again after about {reset_at(e)})"
            else:   # phase 9d: a BUSY line shows Google's message too, so the error can be named
                line += f": {str(e)[:200]}"
        except Exception as e:  # no internet, a proxy, and the like
            status, line = "NO CONNECTION", f"  {model:24} NO CONNECTION: {str(e)[:200]}"
        ready += status == "READY"
        statuses.append(status)
        print(line)
    print(f"\n{ready} of {len(agent.MODELS)} models ready.")
    if ready == len(agent.MODELS):
        print("All good: you can run the tests.")
    elif ready:
        print("The agent can work: it moves to a ready model by itself. A big test run may still run out.")
    elif all(s == "DAILY LIMIT USED" for s in statuses):
        print("Only the daily limit: nothing is wrong with the agent. Wait for the time above.")
    else:
        print("No model is ready. Read the reasons above.")
    return statuses


if __name__ == "__main__":
    import console
    console.utf8_output()   # phase 5: emoji and Urdu also through a pipe on Windows
    main()
