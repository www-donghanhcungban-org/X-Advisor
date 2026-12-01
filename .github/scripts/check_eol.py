"""Check that the pinned Python runtime stays supported (blueprint BASE-DEP-003).

Usage: python .github/scripts/check_eol.py [--days 90]
Reads .python-version and requires the endoflife.date end-of-life date to be more than
``days`` days away. Needs network access, so it runs from the scheduled workflow only.
"""

import json
import re
import sys
import urllib.request
from datetime import date, timedelta
from pathlib import Path

API = "https://endoflife.date/api/python.json"
ROOT = Path(__file__).resolve().parent.parent.parent


def cycle_of(version_text: str) -> str:
    match = re.match(r"^\s*(\d+\.\d+)", version_text)
    if not match:
        raise ValueError(f"cannot read a major.minor cycle from {version_text!r}")
    return match.group(1)


def problem(cycle: str, releases: list[dict], today: date, days: int) -> str | None:
    entry = next((r for r in releases if r.get("cycle") == cycle), None)
    if entry is None:
        return f"Python {cycle} is not listed by endoflife.date"
    eol = entry.get("eol")
    if eol is False:
        return None
    if not isinstance(eol, str):
        return f"unexpected eol value for Python {cycle}: {eol!r}"
    end = date.fromisoformat(eol)
    if end <= today + timedelta(days=days):
        return f"Python {cycle} reaches end of life on {eol} (within {days} days of {today})"
    return None


def main(argv: list[str]) -> int:
    days = 90
    if argv[1:] == ["--days", argv[-1]] and len(argv) == 3:
        days = int(argv[2])
    elif len(argv) != 1:
        print(__doc__, file=sys.stderr)
        return 2
    cycle = cycle_of((ROOT / ".python-version").read_text(encoding="utf-8"))
    # S310: URL fixa https do endoflife.date, não vem de entrada externa.
    with urllib.request.urlopen(API, timeout=30) as response:  # noqa: S310
        releases = json.load(response)
    message = problem(cycle, releases, date.today(), days)
    if message:
        print(message, file=sys.stderr)
        return 1
    print(f"Python {cycle} is supported for more than {days} days")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
