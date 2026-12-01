"""Report dead external links in Markdown files (blueprint BASE-DOC-006).

Usage: python .github/scripts/check_external_links.py
Internal links are checked offline by the framework script in CI; this one needs network
access and runs from the scheduled workflow only. Exit status 1 lists every dead URL.
"""

import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
URL = re.compile(r"https?://[^\s)>\]\"'`]+")
HOST = re.compile(r"[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)*")
SKIP_DIRS = {".git", ".xtemplates", ".venv", "node_modules", "__pycache__"}
# Placeholders and local addresses are examples, not links meant to resolve.
SKIP_HOSTS = ("localhost", "127.0.0.1", "example.com", "example.org", "example.net")
# RFC 5737 documentation addresses never answer.
DOC_ADDRESS_PREFIXES = ("192.0.2.", "198.51.100.", "203.0.113.")
# Some sites refuse automated clients; a block is not a dead link.
ALIVE_STATUS = {401, 403, 429}


def find_urls(text: str) -> set[str]:
    found = set()
    for raw in URL.findall(text):
        url = raw.rstrip(".,;:!?*_")
        host = url.split("/")[2].split(":")[0].lower()
        if not HOST.fullmatch(host):  # "https://…" is an elision in prose, not a link
            continue
        if (
            host.startswith(DOC_ADDRESS_PREFIXES)
            or host in SKIP_HOSTS
            or host.endswith(".example")
            or "{" in url
            or "<" in url
        ):
            continue
        found.add(url)
    return found


def markdown_files() -> list[Path]:
    return [p for p in sorted(ROOT.rglob("*.md")) if not SKIP_DIRS & set(p.relative_to(ROOT).parts)]


def ascii_url(url: str) -> str:
    # Prose can carry non-ASCII characters (an ellipsis, accents); http.client rejects them.
    return urllib.parse.quote(url, safe=":/?#[]@!$&'()*+,;=%~-._")


def dead(url: str) -> str | None:
    # S310: find_urls only yields http(s) URLs (the URL regex requires the scheme).
    request = urllib.request.Request(ascii_url(url), headers={"User-Agent": "x-advisor-link-check"})  # noqa: S310
    try:
        # S310: same http(s)-only URL as above.
        with urllib.request.urlopen(request, timeout=20):  # noqa: S310
            return None
    except urllib.error.HTTPError as exc:
        return None if exc.code in ALIVE_STATUS else f"HTTP {exc.code}"
    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
        return str(exc)


def main() -> int:
    where: dict[str, list[str]] = {}
    for path in markdown_files():
        for url in find_urls(path.read_text(encoding="utf-8")):
            where.setdefault(url, []).append(str(path.relative_to(ROOT)))
    failures = []
    for url in sorted(where):
        reason = dead(url)
        if reason:
            failures.append(f"{url} ({reason}) in {', '.join(sorted(where[url]))}")
    for line in failures:
        print(line, file=sys.stderr)
    print(f"checked {len(where)} external links, {len(failures)} dead")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
