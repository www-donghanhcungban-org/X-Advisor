"""Machine checks for repository hygiene files (blueprint BASE-REPO/BASE-DATA/BASE-DEP/BASE-SEC)."""

import re
import subprocess
import tomllib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKIP_DIRS = {
    ".git",
    ".xtemplates",
    ".autopilot",
    ".claude",
    ".venv",
    "__pycache__",
    ".ruff_cache",
    ".mypy_cache",
}
BINARY_SUFFIXES = {".docx", ".sqlite3", ".db", ".pyc"}
CHANGELOG_SECTIONS = {"Added", "Changed", "Deprecated", "Removed", "Fixed", "Security"}
# Hand-written Keep a Changelog heading, or the one release-please generates (compare link, then date).
VERSION_HEADING = re.compile(
    r"^\[\d+\.\d+\.\d+[^\]]*\]( - \d{4}-\d{2}-\d{2}|\(\S+\) \(\d{4}-\d{2}-\d{2}\))$",
)


def changelog_problems(text: str) -> list[str]:
    headings = re.findall(r"(?m)^## (.+)$", text)
    problems = []
    if headings.count("[Unreleased]") != 1:
        problems.append("expected exactly one [Unreleased] heading")
    elif headings[0] != "[Unreleased]":
        # release-please inserts a new release above it; fix by hand (seen in 0.2.0 and 0.2.1).
        problems.append("[Unreleased] must be the first heading")
    problems += [
        f"bad heading: {h}" for h in headings if h != "[Unreleased]" and not VERSION_HEADING.match(h)
    ]
    problems += [f"bad section: {s}" for s in set(re.findall(r"(?m)^### (.+)$", text)) - CHANGELOG_SECTIONS]
    return problems


def text_files(root: Path = ROOT) -> list[Path]:
    """Files the repository owns: tracked or new, never ignored (a local .coverage is not ours)."""
    try:
        # S603: lệnh git cố định, đối số là thư mục của chính repo.
        # S607: git nằm trong PATH; không có đường dẫn tuyệt đối ổn định.
        listing = subprocess.run(  # noqa: S603
            ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],  # noqa: S607
            cwd=root,
            check=True,
            capture_output=True,
        ).stdout.decode("utf-8")
        candidates = [root / name for name in listing.split("\0") if name]
    except (OSError, subprocess.CalledProcessError):
        candidates = list(root.rglob("*"))  # an sdist or archive has no git metadata
    files = []
    for path in candidates:
        parts = set(path.relative_to(root).parts)
        if path.is_file() and not parts & SKIP_DIRS and path.suffix not in BINARY_SUFFIXES:
            files.append(path)
    return files


class RepoHygieneTests(unittest.TestCase):
    def test_every_text_file_is_utf8_without_bom(self) -> None:
        self.assertGreater(len(text_files()), 20)
        for path in text_files():
            data = path.read_bytes()
            with self.subTest(path=str(path.relative_to(ROOT))):
                self.assertFalse(data.startswith(b"\xef\xbb\xbf"), "BOM")
                data.decode("utf-8")

    def test_ignored_local_files_are_not_scanned(self) -> None:
        # AUD-TEST-001: a gitignored binary such as .coverage must not turn the gate red.
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # S603: lệnh git cố định trong thư mục tạm.
            # S607: git nằm trong PATH; không có đường dẫn tuyệt đối ổn định.
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)  # noqa: S603, S607
            (root / ".gitignore").write_text("ignored.bin\n", encoding="utf-8")
            (root / "ignored.bin").write_bytes(b"\xff\xfe\x00binary")
            (root / "new.txt").write_text("không có BOM\n", encoding="utf-8")
            names = {p.name for p in text_files(root)}
        self.assertIn("new.txt", names)
        self.assertNotIn("ignored.bin", names)

    def test_gitattributes_normalizes_line_endings(self) -> None:
        lines = (ROOT / ".gitattributes").read_text(encoding="utf-8").splitlines()
        self.assertIn("* text=auto", lines)
        self.assertIn("*.sh text eol=lf", lines)

    def test_editorconfig_declares_utf8_and_lf(self) -> None:
        text = (ROOT / ".editorconfig").read_text(encoding="utf-8")
        self.assertRegex(text, r"(?m)^charset = utf-8$")
        self.assertRegex(text, r"(?m)^end_of_line = lf$")

    def test_changelog_follows_keep_a_changelog(self) -> None:
        text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertEqual([], changelog_problems(text))

    def test_changelog_check_accepts_release_please_headings_and_rejects_junk(self) -> None:
        # release-please writes `## [0.2.0](compare-url) (date)` above [Unreleased]; the release PR
        # must move [Unreleased] back to the top by hand (Keep a Changelog 1.1.0).
        generated = (
            "# Changelog\n\n## [0.2.0](https://github.com/o/r/compare/v0.1.0...v0.2.0) (2026-12-01)\n\n"
            "### Added\n- x\n\n## [Unreleased]\n\n### Fixed\n- y\n\n## [0.1.0] - 2026-11-01\n"
        )
        self.assertEqual(["[Unreleased] must be the first heading"], changelog_problems(generated))
        fixed = (
            "# Changelog\n\n## [Unreleased]\n\n## [0.2.0](https://github.com/o/r/compare/v0.1.0...v0.2.0)"
            " (2026-12-01)\n\n### Added\n- x\n\n## [0.1.0] - 2026-11-01\n"
        )
        self.assertEqual([], changelog_problems(fixed))
        self.assertTrue(changelog_problems("## [Unreleased]\n\n## Version 2\n"))
        self.assertTrue(changelog_problems("## [0.1.0] - 2026-11-01\n"))  # no [Unreleased] at all
        self.assertTrue(changelog_problems("## [Unreleased]\n\n### Misc\n- z\n"))

    def test_gate_and_ci_paths_require_owner_review(self) -> None:
        owners = (ROOT / ".github" / "CODEOWNERS").read_text(encoding="utf-8")
        for path in ("/.github/", "/pyproject.toml", "/xt.yaml", "/.claude/"):
            self.assertRegex(owners, rf"(?m)^{re.escape(path)} @\S+$")

    def test_dependabot_covers_every_ecosystem_in_the_repo(self) -> None:
        config = (ROOT / ".github" / "dependabot.yml").read_text(encoding="utf-8")
        self.assertIn("version: 2", config)
        self.assertIn('package-ecosystem: "pip"', config)
        self.assertIn('package-ecosystem: "github-actions"', config)
        self.assertTrue(list((ROOT / ".github" / "workflows").glob("*.yml")))
        self.assertFalse(list(ROOT.glob("Dockerfile*")), "add a docker ecosystem to dependabot.yml")
        self.assertFalse((ROOT / "package.json").exists(), "add an npm ecosystem to dependabot.yml")

    def test_security_policy_names_a_channel_and_response_time(self) -> None:
        text = (ROOT / "SECURITY.md").read_text(encoding="utf-8")
        self.assertIn("Report a vulnerability", text)
        self.assertRegex(text, r"14 ngày")

    def test_package_ships_type_information_and_no_runtime_dependencies(self) -> None:
        project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        self.assertTrue((ROOT / "src" / "x_advisor" / "py.typed").exists())
        self.assertEqual(["py.typed"], project["tool"]["setuptools"]["package-data"]["x_advisor"])
        self.assertEqual([], project["project"]["dependencies"])

    def test_pinned_python_matches_supported_range(self) -> None:
        pinned = (ROOT / ".python-version").read_text(encoding="utf-8").strip()
        minimum = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"][
            "requires-python"
        ]
        self.assertRegex(pinned, r"^\d+\.\d+$")
        floor = tuple(int(part) for part in re.search(r">=\s*(\d+\.\d+)", minimum).group(1).split("."))  # type: ignore[union-attr]
        self.assertGreaterEqual(tuple(int(part) for part in pinned.split(".")), floor)

    def test_no_environment_files_with_values_are_committed(self) -> None:
        # Look at what is tracked (any depth); a gitignored local .env must not fail the test.
        try:
            tracked = subprocess.run(
                ["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=False
            )
            listed = tracked.stdout.splitlines() if tracked.returncode == 0 else []
        except OSError:  # git is not installed
            listed = []
        # Without a git checkout (for example the README smoke copy), scan the tree instead.
        names = [Path(line).name for line in listed] if listed else [p.name for p in text_files()]
        env_files = [n for n in names if n.startswith(".env") and n != ".env.example"]
        self.assertEqual([], env_files)

    def test_license_file_matches_the_declared_spdx_identifier(self) -> None:
        project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
        text = (ROOT / "LICENSE").read_text(encoding="utf-8")
        self.assertEqual("MIT", project["license"])
        self.assertEqual(["LICENSE"], project["license-files"])
        self.assertTrue(text.startswith("MIT License\n"))
        self.assertRegex(text, r"(?m)^Copyright \(c\) 2026 \S+$")
        self.assertIn("THE SOFTWARE IS PROVIDED", text)

    def test_dependabot_commits_follow_conventional_commits(self) -> None:
        config = (ROOT / ".github" / "dependabot.yml").read_text(encoding="utf-8")
        self.assertEqual(2, len(re.findall(r'(?m)^\s+prefix: "(chore|ci|build)"$', config)))

    def test_readme_has_the_required_sections_and_documents_every_cli_option(self) -> None:
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        for needle in (
            "Nền tảng tư vấn",  # what it is and for whom
            "Yêu cầu Python 3.11+",  # environment
            "python3 -m pip install -e .",  # install
            "x-advisor demo",  # run
            "unittest discover -s tests",  # tests
            "## Cấu hình, đóng góp và báo lỗi",  # configuration and contributing
            "CONTRIBUTING.md",
            "SECURITY.md",
        ):
            with self.subTest(needle=needle):
                self.assertIn(needle, readme)
        main_source = (ROOT / "src" / "x_advisor" / "__main__.py").read_text(encoding="utf-8")
        for flag in re.findall(r'add_argument\(\s*"(--[a-z-]+)"', main_source):
            with self.subTest(flag=flag):
                self.assertIn(flag, readme)

    def test_architecture_decisions_follow_the_template_headings(self) -> None:
        records = sorted((ROOT / "docs" / "adr").glob("[0-9][0-9][0-9][0-9]-*.md"))
        self.assertGreaterEqual(len(records), 1)
        for record in records:
            text = record.read_text(encoding="utf-8")
            with self.subTest(record=record.name):
                self.assertRegex(
                    text, r"(?m)^status: (proposed|accepted|deprecated|superseded by ADR-\d{4})$"
                )
                for heading in (
                    "## Bối cảnh và vấn đề",
                    "## Yếu tố quyết định",
                    "## Các phương án đã cân nhắc",
                    "## Quyết định",
                    "### Hệ quả",
                    "### Xác nhận",
                ):
                    self.assertIn(heading, text)

    def test_pull_request_template_asks_for_new_dependencies(self) -> None:
        text = (ROOT / ".github" / "pull_request_template.md").read_text(encoding="utf-8")
        self.assertIn("## Phụ thuộc mới", text)


if __name__ == "__main__":
    unittest.main()
