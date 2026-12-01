"""Run the README's fenced bash blocks from a clean copy of the tree (blueprint BASE-DOC-005).

The commands are taken from the README itself, so documentation that drifts from
the code fails CI. Usage: python .github/scripts/readme_smoke.py
"""

import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
# Local, untracked files must not leak into the "clean" copy: .env files (a developer's own secrets
# or settings) and tool caches. No .env.example exists, so ".env.*" drops nothing the README needs.
IGNORE = shutil.ignore_patterns(
    ".git",
    ".venv",
    "__pycache__",
    ".ruff_cache",
    ".mypy_cache",
    ".autopilot",
    "*.egg-info",
    "build",
    ".env",
    ".env.*",
)


def bash_blocks(text: str) -> list[str]:
    return re.findall(r"```bash\n(.*?)```", text, flags=re.DOTALL)


def main() -> int:
    blocks = bash_blocks((ROOT / "README.md").read_text(encoding="utf-8"))
    if not blocks:
        print("README.md has no bash blocks to run", file=sys.stderr)
        return 1
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp) / "clone"
        shutil.copytree(ROOT, work, ignore=IGNORE)
        for index, block in enumerate(blocks, start=1):
            print(f"--- README bash block {index} ---")
            # S603: lệnh cố định; đối số do CI hoặc README của chính repo cấp, không phải đầu vào ngoài.
            # S607: git và bash nằm trong PATH của CI; không có đường dẫn tuyệt đối ổn định.
            result = subprocess.run(["bash", "-eo", "pipefail", "-c", block], cwd=work, check=False)  # noqa: S603, S607
            if result.returncode != 0:
                print(f"README bash block {index} failed with exit {result.returncode}", file=sys.stderr)
                return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
