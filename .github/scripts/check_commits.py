"""Check commit subjects against Conventional Commits 1.0.0 (blueprint BASE-REPO-005).

Usage: python .github/scripts/check_commits.py <git revision range>
Merge commits are skipped. Exit status 1 lists every offending subject.
"""

import re
import subprocess
import sys

TYPES = ("feat", "fix", "docs", "style", "refactor", "perf", "test", "build", "ci", "chore", "revert")
PATTERN = re.compile(rf"^({'|'.join(TYPES)})(\([a-z0-9._/-]+\))?!?: \S.*$")
MAX_SUBJECT = 100


def problem(subject: str) -> str | None:
    if len(subject) > MAX_SUBJECT:
        return f"subject longer than {MAX_SUBJECT} characters"
    if not PATTERN.match(subject):
        return "expected '<type>(scope)!: description'"
    return None


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    # S603: lệnh cố định; đối số do CI hoặc README của chính repo cấp, không phải đầu vào ngoài.
    subjects = subprocess.run(  # noqa: S603
        # S607: git và bash nằm trong PATH của CI; không có đường dẫn tuyệt đối ổn định.
        ["git", "log", "--no-merges", "--format=%s", argv[1]],  # noqa: S607
        check=True,
        capture_output=True,
        text=True,
    ).stdout.splitlines()
    failures = [(subject, reason) for subject in subjects if (reason := problem(subject))]
    for subject, reason in failures:
        print(f"{reason}: {subject}", file=sys.stderr)
    print(f"checked {len(subjects)} commit(s), {len(failures)} invalid")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
