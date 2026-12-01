"""Check that the built sdist and wheel contain only what should ship (blueprint PRF-LIB-009).

Usage: python .github/scripts/check_package.py [--dist DIR]
Without --dist it builds both artifacts with ``python -m build`` into a temporary directory.
"""

import re
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SDIST_ROOT_FILES = {"LICENSE", "MANIFEST.in", "PKG-INFO", "README.md", "pyproject.toml", "setup.cfg"}
SDIST_PREFIXES = ("src/x_advisor/", "src/x_advisor.egg-info/")
SDIST_BUDGET = 200_000
WHEEL_BUDGET = 100_000
SECRET_PATTERNS = (
    re.compile(rb"AKIA[0-9A-Z]{16}"),
    re.compile(rb"-----BEGIN (RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    re.compile(rb"gh[pousr]_[A-Za-z0-9]{36,}"),
    re.compile(rb"sk-[A-Za-z0-9]{32,}"),
)


def unexpected_sdist_members(names: list[str]) -> list[str]:
    bad = []
    for name in names:
        _, _, relative = name.partition("/")
        if not relative or relative in SDIST_ROOT_FILES or relative.endswith("/"):
            continue
        if relative.startswith(SDIST_PREFIXES) and not relative.endswith((".pyc", ".sqlite3", ".db")):
            continue
        bad.append(name)
    return bad


def unexpected_wheel_members(names: list[str]) -> list[str]:
    return [
        n
        for n in names
        if not re.match(r"^(x_advisor/[^/]+|x_advisor-[^/]+\.dist-info/(licenses/)?[^/]+)$", n)
    ]


def contains_secret(data: bytes) -> bool:
    return any(pattern.search(data) for pattern in SECRET_PATTERNS)


def check(dist: Path) -> list[str]:
    problems: list[str] = []
    sdists = sorted(dist.glob("*.tar.gz"))
    wheels = sorted(dist.glob("*.whl"))
    if len(sdists) != 1 or len(wheels) != 1:
        return [f"expected exactly one sdist and one wheel in {dist}"]
    if sdists[0].stat().st_size > SDIST_BUDGET or wheels[0].stat().st_size > WHEEL_BUDGET:
        problems.append("artifact larger than its size budget")
    with tarfile.open(sdists[0]) as archive:
        files = [m.name for m in archive.getmembers() if not m.isdir()]
        problems += [f"sdist: {n}" for n in unexpected_sdist_members(files)]
        for member in archive.getmembers():
            handle = archive.extractfile(member)
            if handle is not None and contains_secret(handle.read()):
                problems.append(f"sdist: secret-like content in {member.name}")
    with zipfile.ZipFile(wheels[0]) as archive:
        problems += [f"wheel: {n}" for n in unexpected_wheel_members(archive.namelist())]
        for name in archive.namelist():
            if contains_secret(archive.read(name)):
                problems.append(f"wheel: secret-like content in {name}")
    return problems


def main(argv: list[str]) -> int:
    if len(argv) == 3 and argv[1] == "--dist":
        problems = check(Path(argv[2]))
    elif len(argv) == 1:
        with tempfile.TemporaryDirectory() as tmp:
            # S603: lệnh cố định chạy bằng chính trình thông dịch hiện tại; đối số là đường dẫn của repo.
            subprocess.run([sys.executable, "-m", "build", "--outdir", tmp, str(ROOT)], check=True)  # noqa: S603
            problems = check(Path(tmp))
    else:
        print(__doc__, file=sys.stderr)
        return 2
    for problem in problems:
        print(problem, file=sys.stderr)
    print("package contents OK" if not problems else f"{len(problems)} problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
