"""Static checks that CI repeats every local gate and keeps its own configuration safe."""

import importlib.util
import json
import re
import tomllib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CI = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")


def load_script(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / ".github" / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


def xt_yaml() -> dict[str, str]:
    values = {}
    for line in (ROOT / "xt.yaml").read_text(encoding="utf-8").splitlines():
        match = re.match(r'^([a-z_]+): "(.*?)"', line)
        if match:
            values[match.group(1)] = match.group(2)
    return values


class CiConfigTests(unittest.TestCase):
    def test_every_action_is_pinned_to_a_full_commit_sha(self) -> None:
        uses = re.findall(r"(?m)^\s*-?\s*uses: (\S+)", CI)
        self.assertTrue(uses)
        for ref in uses:
            with self.subTest(ref=ref):
                self.assertRegex(ref, r"@[0-9a-f]{40}$")

    def test_untrusted_github_context_never_reaches_a_shell_command_directly(self) -> None:
        # Context such as branch names can be attacker-chosen (head_ref certainly is): pass it through
        # env, never into `run:` text. This covers one-line and multi-line `run: |` blocks.
        lines = CI.splitlines()
        shell_lines: list[str] = []
        index = 0
        while index < len(lines):
            stripped = lines[index].strip()
            if stripped.startswith(("run:", "- run:")):
                indent = len(lines[index]) - len(lines[index].lstrip())
                shell_lines.append(stripped)
                index += 1
                while index < len(lines) and (
                    not lines[index].strip() or len(lines[index]) - len(lines[index].lstrip()) > indent
                ):
                    shell_lines.append(lines[index])
                    index += 1
                continue
            index += 1
        self.assertGreaterEqual(len([s for s in shell_lines if s.strip().startswith("run:")]), 5)
        for line in shell_lines:
            self.assertNotIn("${{", line)
        self.assertIn("BASE_REF: ${{ github.base_ref }}", CI)

    def test_workflow_has_least_privilege_and_never_ignores_failures(self) -> None:
        self.assertRegex(CI, r"(?m)^permissions:\n  contents: read$")
        self.assertNotIn("continue-on-error", CI)
        self.assertNotIn("pull_request_target", CI)

    def test_ci_repeats_every_gate_the_commit_hook_runs(self) -> None:
        commands = xt_yaml()
        for key in ("format_check", "lint", "typecheck", "test"):
            self.assertTrue(commands[key], key)
        self.assertIn("ruff format --check", CI)
        self.assertIn("ruff check", CI)
        self.assertIn("-m mypy src", CI)
        self.assertIn("unittest discover -s tests", CI)
        self.assertIn(".github/scripts", commands["lint"])
        self.assertIn(".github/scripts", commands["format_check"])

    def test_ci_checks_commits_links_and_readme_commands(self) -> None:
        self.assertIn("check_commits.py", CI)
        self.assertIn("check-links.py", CI)
        self.assertIn("readme_smoke.py", CI)
        self.assertIn("check_package.py", CI)
        self.assertIn("fetch-depth: 0", CI)

    def test_ci_scans_the_whole_history_for_secrets_with_a_pinned_verified_binary(self) -> None:
        # AUD-CI-001: the secret scan used to be a hand-run command; it is now a required job.
        job = re.search(r"(?ms)^  secrets:\n(.*?)(?=^  \S|\Z)", CI)
        self.assertIsNotNone(job, "a `secrets` job is required")
        body = job.group(1)  # type: ignore[union-attr]
        self.assertIn("fetch-depth: 0", body)
        self.assertRegex(body, r"(?m)^\s+GITLEAKS_VERSION: \d+\.\d+\.\d+$")
        self.assertIn("gitleaks_${GITLEAKS_VERSION}_linux_x64.tar.gz", body)
        self.assertRegex(body, r"(?m)^\s+GITLEAKS_SHA256: [0-9a-f]{64}$")
        self.assertIn("sha256sum --check", body)
        self.assertRegex(body, r"gitleaks detect --source \. --config \.gitleaks\.toml --redact --no-banner")
        self.assertNotIn("continue-on-error", body)

    def test_dev_tools_in_ci_are_pinned_with_hashes(self) -> None:
        # AUD-DEP-001: versions and hashes live in requirements-dev.txt, which Dependabot reads.
        text = "\n".join(line for line in CI.splitlines() if not line.lstrip().startswith("#"))
        text = re.sub(r"\\\n\s*", " ", text)  # fold shell line continuations
        installs = re.findall(r"(?m)\b(pip3?|pipx|uv)\b(?:\s+\S+)*?\s+install\b(.*)$", text)
        self.assertTrue(installs)
        for tool, arguments in installs:
            self.assertEqual("pip", tool, "install dev tools with plain pip from the hashed lock file")
            self.assertIn(
                " ".join(arguments.split()),
                ("--require-hashes -r requirements-dev.txt", "--no-deps ."),
                "every CI `pip install` must come from the hashed lock file (or be the project itself)",
            )
        lock = (ROOT / "requirements-dev.txt").read_text(encoding="utf-8")
        lines = [line for line in lock.splitlines() if line.strip() and not line.startswith("#")]
        self.assertTrue(lines)
        pins = [line for line in lines if not line.startswith(" ")]
        for line in pins:
            self.assertRegex(line, r"^[A-Za-z0-9_.-]+==\d+(\.\d+)+ \\$", "pins must be exact")
        for line in lines:
            if line.startswith(" "):
                self.assertRegex(line, r"^    --hash=sha256:[0-9a-f]{64}( \\)?$")
        blocks = re.split(r"(?m)^(?=\S)", "\n".join(lines))
        for block in filter(None, blocks):
            self.assertIn("--hash=sha256:", block, block.splitlines()[0])
        names = [line.split("==")[0].lower().replace("_", "-") for line in pins]
        self.assertEqual(len(names), len(set(names)), "a package is pinned twice")
        self.assertTrue({"ruff", "mypy", "build"} <= set(names))

    def test_build_backend_has_an_upper_bound(self) -> None:
        requires = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["build-system"][
            "requires"
        ]
        setuptools = next(item for item in requires if item.startswith("setuptools"))
        self.assertRegex(setuptools, r">=\d+(\.\d+)*,<\d+")

    def test_python_matrix_covers_lowest_and_a_current_supported_version(self) -> None:
        matrix = re.search(r"python-version: \[(.*?)\]", CI)
        versions = re.findall(r'"(\d+\.\d+)"', matrix.group(1))  # type: ignore[union-attr]
        floor = re.search(
            r">=\s*(\d+\.\d+)",
            tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"][
                "requires-python"
            ],
        )
        self.assertIn(floor.group(1), versions)  # type: ignore[union-attr]
        self.assertGreater(len(versions), 1)
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn(f"Python {floor.group(1)}+", readme)  # type: ignore[union-attr]
        self.assertIn(versions[-1], readme)

    def test_commit_checker_accepts_conventional_subjects_and_rejects_others(self) -> None:
        check = load_script("check_commits")
        accepted = [
            "feat: thêm SqliteStore",
            "fix(workflow)!: đổi hành vi send",
            "chore: cài khung X-Templates v3.39.0 với preset safe",
        ]
        rejected = [
            "Add things",
            "feat:missing space",
            "feat: ",
            "unknown(scope): x",
            "feat: " + "x" * 100,
        ]
        for subject in accepted:
            with self.subTest(accepted=subject):
                self.assertIsNone(check.problem(subject))
        for subject in rejected:
            with self.subTest(rejected=subject):
                self.assertIsNotNone(check.problem(subject))

    def test_package_checker_flags_tests_and_secrets_but_accepts_the_expected_layout(self) -> None:
        check = load_script("check_package")
        good = [
            "x-0.1/PKG-INFO",
            "x-0.1/README.md",
            "x-0.1/src/x_advisor/domain.py",
            "x-0.1/src/x_advisor/py.typed",
        ]
        self.assertEqual([], check.unexpected_sdist_members(good))
        bad = [
            "x-0.1/tests/test_a.py",
            "x-0.1/.env",
            "x-0.1/config/deployments.example.json",
            "x-0.1/data.sqlite3",
        ]
        self.assertEqual(bad, check.unexpected_sdist_members(bad))
        self.assertEqual(
            [], check.unexpected_wheel_members(["x_advisor/a.py", "x_advisor-0.1.dist-info/METADATA"])
        )
        self.assertEqual(
            ["tests/a.py", "x_advisor/sub/a.py"],
            check.unexpected_wheel_members(["tests/a.py", "x_advisor/sub/a.py"]),
        )
        # Built at run time so no secret-looking literal sits in the repository or its scans.
        self.assertTrue(check.contains_secret(b"key = " + b"AK" + b"IA" + b"A" * 16))
        self.assertTrue(check.contains_secret(b"-----BEGIN OPENSSH PRIVATE KEY-----"))
        self.assertFalse(check.contains_secret(b"nothing secret here"))

    def test_ruleset_as_code_protects_the_default_branch_and_requires_the_ci_jobs(self) -> None:
        ruleset = json.loads((ROOT / ".github" / "rulesets" / "main.json").read_text(encoding="utf-8"))
        self.assertEqual("active", ruleset["enforcement"])
        self.assertEqual(["~DEFAULT_BRANCH"], ruleset["conditions"]["ref_name"]["include"])
        self.assertEqual([], ruleset["bypass_actors"], "nobody bypasses the rules, including the owner")
        rules = {rule["type"]: rule.get("parameters", {}) for rule in ruleset["rules"]}
        self.assertTrue(
            {"deletion", "non_fast_forward", "pull_request", "required_status_checks"} <= set(rules)
        )
        required = {check["context"] for check in rules["required_status_checks"]["required_status_checks"]}
        matrix = re.search(r"python-version: \[(.*?)\]", CI)
        versions = re.findall(r'"(\d+\.\d+)"', matrix.group(1))  # type: ignore[union-attr]
        self.assertEqual({f"test ({version})" for version in versions} | {"secrets"}, required)
        self.assertTrue(rules["required_status_checks"]["strict_required_status_checks_policy"])

    def test_readme_smoke_copy_leaves_local_env_files_and_caches_behind(self) -> None:
        smoke = load_script("readme_smoke")
        names = [".env", ".env.local", ".git", ".venv", "README.md", "src"]
        self.assertEqual({".env", ".env.local", ".git", ".venv"}, set(smoke.IGNORE(".", names)))

    def test_readme_bash_blocks_are_extracted_exactly(self) -> None:
        smoke = load_script("readme_smoke")
        blocks = smoke.bash_blocks("a\n```bash\nx=1\ny=2\n```\ntext\n```python\nz\n```\n```bash\nq\n```\n")
        self.assertEqual(["x=1\ny=2\n", "q\n"], blocks)
        self.assertGreaterEqual(len(smoke.bash_blocks((ROOT / "README.md").read_text(encoding="utf-8"))), 2)


if __name__ == "__main__":
    unittest.main()
