# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Build Smart AI Assistant, phase 9b (review finding F2): every setting the app reads, in one place.

The app reads its settings from the environment (os.environ): the .env file on this computer, or the
Streamlit secrets on Streamlit Community Cloud. Before phase 9b app.py copied only the Gemini key, the admin
password and the limits from the secrets, so APPROVAL_SECRET, APP_URL and the email settings put in the secrets
were not used where Streamlit does not copy them into the environment by itself.

SETTING_NAMES is the one list: exactly the settings named in .env.example (a test checks that the two agree).
copy_from_streamlit() copies each one from the secrets into the environment, unless it is already set there.
Nothing here is printed, logged or written to a file.
"""
import os

SETTING_NAMES = (
    "GEMINI_API_KEY",
    "GEMINI_MODEL",
    "ADMIN_USERNAME",
    "ADMIN_PASSWORD_HASH",
    "APPROVAL_SECRET",
    "BUILD_SMART_TODAY",
    "EMAIL_ADDRESS",
    "EMAIL_APP_PASSWORD",
    "ARCHITECT_INBOX",
    "SMTP_HOST",
    "SMTP_PORT",
    "APP_URL",
    "RAG_MIN_SCORE",
    "BUILD_SMART_MESSAGES_PER_HOUR",
    "BUILD_SMART_MESSAGES_PER_10_SECONDS",
    "BUILD_SMART_GEMINI_CALLS_PER_DAY",
    "BUILD_SMART_GEMINI_CALLS_PER_ACCOUNT_PER_DAY",
    "BUILD_SMART_CALLS_PER_MESSAGE",
    "BUILD_SMART_TOKENS_PER_MESSAGE",
    "BUILD_SMART_SEARCHES_PER_DAY",
    "BUILD_SMART_SEARCHES_PER_ACCOUNT_PER_DAY",
    "BUILD_SMART_CHAT_DAYS",
    "BUILD_SMART_HISTORY_TURNS",
    "BUILD_SMART_SIGNUPS_PER_HOUR",
    "BUILD_SMART_SIGNUPS_PER_DAY",
    "BUILD_SMART_DEPLOYED",
    "BUILD_SMART_PKR_PER_USD",
    "SLACK_BOT_TOKEN",
    "SLACK_APP_TOKEN",
    "PORTFOLIO_DATASET",
    "PORTFOLIO_TOKEN",
    "ACCESS_CODE",
    "DEMO_DOOR",
)


def deployed() -> bool:
    """This is the online copy (BUILD_SMART_DEPLOYED=yes in the host's secrets)."""
    return os.environ.get("BUILD_SMART_DEPLOYED", "").strip().lower() in ("1", "yes", "true")


def copy_from_streamlit(secrets, environ=None) -> list[str]:
    """
    Copy every setting in SETTING_NAMES from the Streamlit secrets (root level) into the environment, unless the
    environment already has it. Returns the names copied (never the values). environ: os.environ, or a dict in a test.
    """
    environ = os.environ if environ is None else environ
    copied = []
    for name in SETTING_NAMES:
        if name in secrets and name not in environ:
            environ[name] = str(secrets[name])
            copied.append(name)
    return copied
