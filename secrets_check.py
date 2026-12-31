# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Phase 8a (guards): secrets_check.py, our own scan for keys and passwords before a commit.

    uv run secrets_check.py             the files git would commit: tracked files, and new files that are not ignored
    uv run secrets_check.py --history   every past commit too (git log -p --all), added lines only

It reads only what `git ls-files --cached --others --exclude-standard` lists. A file that git ignores (.env,
.streamlit/secrets.toml, .approval_secret, learning/, outbox/) is never opened. It shows the file, the line and the
kind of key, never the value. The last line is, like the class's own check:

    secrets_check: N files checked, 0 possible keys found.

The exit code is 1 when a possible key is found, or when .env, .streamlit/secrets.toml or .approval_secret is not
git-ignored or is tracked, or when .env.example holds something that is not a placeholder.

The key patterns below are also the patterns of agent.safe_output (guard_rails.py), which hides anything in a reply
that looks like a key, so the scan and the guard always agree. A line is skipped only when its value is in
KNOWN_TEST_VALUES (a short list of made-up test words that sit in the test files), is an UPPER_CASE setting name, or
is a text with a {placeholder}; the number of lines skipped as known test values is printed.
"""
import argparse
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).parent

# Keys that begin with a fixed prefix (the same patterns hide them in a reply, guard_rails.safe_output).
KEY_PATTERNS = {
    "Google API key": re.compile(r"AIza[0-9A-Za-z_\-]{30,}"),
    "Slack token": re.compile(r"\bxox[abeoprs]-[0-9A-Za-z-]{10,}|\bxapp-[0-9A-Za-z-]{10,}"),
    "Slack webhook": re.compile(r"hooks\.slack\.com/(?:services|workflows)/[A-Za-z0-9/_-]{8,}"),
    "GitHub token": re.compile(r"\bgh[opusr]_[A-Za-z0-9]{30,}|\bgithub_pat_[A-Za-z0-9_]{30,}"),
    "API key (sk-)": re.compile(r"\bsk-[A-Za-z0-9_\-]{20,}"),
    "AWS access key": re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    "Private key block": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
}
# Phase 9b: a bcrypt password hash. The only files that may hold one are the demo accounts (a hash cannot be turned back
# into the password); a hash anywhere else, for example a pasted ADMIN_PASSWORD_HASH, is a finding.
BCRYPT_HASH = re.compile(r"\$2[aby]\$\d{2}\$[./A-Za-z0-9]{53}")
HASH_FILES = ("demo_data/homeowners.csv", "demo_data/architect_logins.csv")
# A password, secret, token or key typed into code as a quoted value: PASSWORD = "...", "token": "...",
# os.environ["SOME_SECRET"] = "...".
ASSIGNED = re.compile(
    r"""(?ix)
    (?P<name>[\w.\-]*(?:password|passwd|secret|token|api[_-]?key|private[_-]?key|access[_-]?key)[\w.\-]*)
    ["'\]]*\s*[:=]\s*
    (?P<quote>["'])(?P<value>[^"'\s]{6,})(?P=quote)""")
# A Gmail app password is four groups of four lowercase letters, written as a value (after =, : or "is") on a line
# with the word password, app, smtp or gmail. Ordinary prose with four short words is not one.
GMAIL_GROUPS = re.compile(r"""(?:[=:]|\bis\b)\s*["']?[a-z]{4}(?:[ -][a-z]{4}){3}\b(?![ -][a-z])""")
GMAIL_WORDS = re.compile(r"password|\bapp\b|smtp|gmail", re.IGNORECASE)
# In a reply, a line like "GEMINI_API_KEY=abc" is hidden too (the same pattern as message_schema.SECRET).
KEY_VALUE_IN_TEXT = re.compile(r"\b(?:[A-Z][A-Z0-9_]*_)?(?:API_KEY|SECRET|TOKEN|PASSWORD)\s*=\s*\S+", re.IGNORECASE)

# Made-up values that sit in the test files and in a document of this repo. Only these exact values are skipped,
# never a value because of its shape: a real password can look like a readable phrase too.
KNOWN_TEST_VALUES = frozenset({
    "test-key-for-the-rule-tests", "test-key-for-the-screen-test", "test-key-for-the-live-screen-check",
    "another-key", "a-new-secret-after-a-restart", "another-secret-for-phase-9b", "pretend-app-password",
    "my-secret", "pretend-key-never-sent", "Made-up-admin-pw-9b", "made-up",
})
PLACEHOLDER_WORDS = ("paste", "your", "choose", "example", "here", "changeme", "xxx")
BINARY_SUFFIXES = {".pdf", ".png", ".jpg", ".jpeg", ".gif", ".ico", ".zip", ".gz", ".pyc", ".woff", ".woff2", ".ttf",
                   ".npy", ".npz", ".bin", ".db", ".sqlite"}
MAX_BYTES = 5_000_000
PROTECTED = (".env", ".streamlit/secrets.toml", ".approval_secret")
PORTFOLIO_FILES = ("portfolios/README.txt", "portfolios/portfolio_manifest.csv")


def hide_keys(text: str, replacement: str) -> str:
    """Anything in a reply that looks like a key, replaced (guard_rails.safe_output)."""
    for pattern in KEY_PATTERNS.values():
        text = pattern.sub(replacement, text)
    return KEY_VALUE_IN_TEXT.sub(replacement, text)


def _is_name(value: str) -> bool:
    """An UPPER_CASE word (ADMIN_PASSWORD) names a setting; it is not a value."""
    return re.fullmatch(r"[A-Z][A-Z0-9_]*", value) is not None


def scan_line(line: str, name: str = "") -> tuple[list[str], int]:
    """(the kinds of key on this line, 1 if a value was skipped as a known test value else 0). name: the file, so the demo
    account files may hold bcrypt hashes and no other file may."""
    kinds = [kind for kind, pattern in KEY_PATTERNS.items() if pattern.search(line)]
    if name not in HASH_FILES and BCRYPT_HASH.search(line):
        kinds.append("bcrypt password hash")
    if GMAIL_GROUPS.search(line) and GMAIL_WORDS.search(line):
        kinds.append("Gmail app password")
    skipped = 0
    for found in ASSIGNED.finditer(line):
        value = found["value"]
        if value in KNOWN_TEST_VALUES:
            skipped += 1
        elif not (_is_name(value) or "{" in value or "}" in value or "%s" in value):
            kinds.append("password, secret, token or key typed as a value")
            break
    return kinds, skipped


def is_placeholder(value: str) -> bool:
    value = value.strip().strip("\"'")
    return not value or any(word in value.lower() for word in PLACEHOLDER_WORDS)


def git(root: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, encoding="utf-8",
                          errors="replace")


def files_git_would_commit(root: Path) -> list[Path]:
    """Tracked files and new files that are not ignored: exactly what a commit with `git add .` would hold."""
    done = subprocess.run(["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"], cwd=root,
                          capture_output=True)
    if done.returncode != 0:
        raise SystemExit("secrets_check: this folder is not a git repository, so there is nothing to check.")
    names = sorted({n for n in done.stdout.decode("utf-8", "replace").split("\0") if n})
    return [root / n for n in names]


def readable_text(path: Path) -> str | None:
    """The text of a file, or None for a missing, large, binary or unreadable file."""
    if path.suffix.lower() in BINARY_SUFFIXES or not path.is_file():
        return None
    try:
        if path.stat().st_size > MAX_BYTES:
            return None
        data = path.read_bytes()
    except OSError:
        return None
    if b"\0" in data[:8192]:
        return None
    return data.decode("utf-8", "replace")


def scan_files(root: Path) -> tuple[int, list[tuple[str, int, str]], int]:
    """(files checked, [(file, line, kind)], lines skipped as known test values)."""
    checked, found, skipped = 0, [], 0
    for path in files_git_would_commit(root):
        text = readable_text(path)
        if text is None:
            continue
        checked += 1
        name = path.relative_to(root).as_posix()
        for number, line in enumerate(text.splitlines(), 1):
            kinds, skip = scan_line(line, name)
            skipped += skip
            found += [(name, number, kind) for kind in kinds]
    return checked, found, skipped


def setup_problems(root: Path) -> list[str]:
    """.env, .streamlit/secrets.toml and .approval_secret ignored and not tracked; .env.example only placeholders."""
    problems = []
    for name in PROTECTED:
        if git(root, "check-ignore", "-q", name).returncode != 0:
            problems.append(f"{name} is not git-ignored")
        if git(root, "ls-files", "--error-unmatch", name).returncode == 0:
            problems.append(f"{name} is tracked by git")
    # 25 December 2026: the architects' PDFs hold private details. Only the list of the originals and the README are shared.
    for name in ("portfolios/An architect.pdf", "portfolios/uploads/AR001/" + "0" * 32 + ".pdf"):
        if (root / "portfolios").is_dir() and git(root, "check-ignore", "-q", "--no-index", name).returncode != 0:
            problems.append(f"a portfolio PDF is not git-ignored ({name.rsplit('/', 1)[0]}/)")
    for name in git(root, "-c", "core.quotepath=off", "ls-files", "--cached", "--others", "--exclude-standard", "portfolios").stdout.splitlines():
        if name not in PORTFOLIO_FILES:
            problems.append(f"git would commit {name}: only {' and '.join(PORTFOLIO_FILES)} may be shared")
    example = root / ".env.example"
    if example.is_file():
        for number, line in enumerate(example.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            setting = re.match(r"\s*#?\s*([A-Z][A-Z0-9_]*)=(\S*)", line)
            if setting and re.search(r"(?:KEY|SECRET|PASSWORD|TOKEN)$", setting[1]) and not is_placeholder(setting[2]):
                problems.append(f".env.example line {number}: {setting[1]} holds a value that is not a placeholder")
    else:
        problems.append(".env.example is missing")
    return problems


def scan_history(root: Path) -> tuple[int, list[tuple[str, str, str]], int]:
    """(commits checked, [(commit, file, kind)], lines skipped): every line ever added, in every commit."""
    command = ["git", "log", "-p", "--all", "--no-color", "-U0", "--format=@@COMMIT@@ %H"]
    process = subprocess.Popen(command, cwd=root, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                               encoding="utf-8", errors="replace")
    commits, found, seen, skipped = 0, [], set(), 0
    commit = name = ""
    for line in process.stdout:
        if line.startswith("@@COMMIT@@ "):
            commits += 1
            commit, name = line.split()[1][:10], ""
        elif line.startswith("diff --git "):
            name = line.rsplit(" b/", 1)[-1].strip()
        elif line.startswith("+") and not line.startswith("+++"):
            kinds, skip = scan_line(line[1:], name)
            skipped += skip
            for kind in kinds:
                if (commit, name, kind) not in seen:
                    seen.add((commit, name, kind))
                    found.append((commit, name, kind))
    process.wait()
    return commits, found, skipped


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Look for keys and passwords in the files git would commit.")
    parser.add_argument("--history", action="store_true", help="also every past commit (added lines only)")
    parser.add_argument("--root", default=str(HERE), help="the git folder to check (default: this project)")
    args = parser.parse_args(argv)
    root = Path(args.root).resolve()
    if args.history:
        commits, found, skipped = scan_history(root)
        for commit, name, kind in found:
            print(f"commit {commit}: {name}: {kind}")
        if skipped:
            print(f"({skipped} lines with known test values were skipped)")
        print(f"secrets_check --history: {commits} commits checked, {len(found)} possible keys found.")
        return 1 if found else 0
    checked, found, skipped = scan_files(root)
    for name, number, kind in found:
        print(f"{name}:{number}: {kind}")
    problems = setup_problems(root)
    for problem in problems:
        print(f"PROBLEM: {problem}")
    if skipped:
        print(f"({skipped} lines with known test values were skipped)")
    print(f"secrets_check: {checked} files checked, {len(found)} possible keys found"
          + (f", {len(problems)} file problems." if problems else "."))
    return 1 if found or problems else 0


if __name__ == "__main__":
    import console
    console.utf8_output()
    sys.exit(main())
