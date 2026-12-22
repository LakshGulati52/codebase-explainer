"""Refuse to commit anything that looks like a secret.

python scripts/check_secrets.py            check staged changes (pre-commit hook)
python scripts/check_secrets.py --tracked  check every tracked file (GitHub Actions)

It reports the file, line and rule, never the matching text.
"""

import re
import subprocess
import sys
from pathlib import PurePosixPath

RULES = {
    "Google API key": r"AIza[0-9A-Za-z_\-]{35}|AQ\.[0-9A-Za-z_\-]{30,}",
    "Anthropic, OpenAI or similar key": r"\bsk-[0-9A-Za-z_\-]{20,}",
    "GitHub token": r"\bgh[pousr]_[0-9A-Za-z]{36,}|\bgithub_pat_[0-9A-Za-z_]{40,}",
    "Neon API key or password": r"\b(?:napi|npg)_[0-9A-Za-z]{10,}",
    "private key": r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
    "database password": r"postgres(?:ql)?(?:\+\w+)?://[^\s:/@]+:[^\s@/]+@(?!127\.0\.0\.1|localhost|host/|HOST/)",
}


def git(*args: str) -> bytes:
    return subprocess.run(["git", *args], check=True, capture_output=True).stdout


def is_env_file(path: str) -> bool:
    name = PurePosixPath(path).name
    return name == ".env" or (name.startswith(".env.") and name != ".env.example")


def scan(path: str, text: str) -> list[str]:
    problems = [f"{path}: .env files must not be committed"] if is_env_file(path) else []
    for number, line in enumerate(text.splitlines(), start=1):
        for rule, pattern in RULES.items():
            if re.search(pattern, line):
                problems.append(f"{path}:{number}: possible {rule}")
    return problems


def main() -> int:
    if "--tracked" in sys.argv:
        listing = git("ls-files", "-z")
    else:
        listing = git("diff", "--cached", "--name-only", "--diff-filter=ACMR", "-z")

    problems: list[str] = []
    for path in filter(None, listing.decode().split("\0")):
        # ':path' reads the staged version, which is exactly what will be committed.
        problems += scan(path, git("show", f":{path}").decode("utf-8", errors="replace"))

    if problems:
        print("Commit blocked: possible secrets found.", *problems, sep="\n  ")
        return 1
    print("Secret check passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
