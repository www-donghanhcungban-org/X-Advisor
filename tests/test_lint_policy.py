"""Policy checks that ruff alone does not enforce (blueprint BASE-GATE-003, BASE-ERR-001, PRF-LIB-010)."""

import ast
import re
import tomllib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCES = [*sorted((ROOT / "src").rglob("*.py")), *sorted((ROOT / ".github" / "scripts").glob("*.py"))]
ALL_PYTHON = [*SOURCES, *sorted((ROOT / "tests").glob("*.py"))]
ENTRY_POINT = ROOT / "src" / "x_advisor" / "__main__.py"


class LintPolicyTests(unittest.TestCase):
    def test_every_noqa_has_a_reason_at_the_place_it_is_used(self) -> None:
        found = 0
        for path in ALL_PYTHON:
            lines = path.read_text(encoding="utf-8").splitlines()
            for number, line in enumerate(lines):
                match = re.search(r"# noqa: ([A-Z0-9, ]+)", line)
                if not match:
                    continue
                found += 1
                nearby = " ".join(lines[max(0, number - 3) : number + 1])
                for code in (c.strip() for c in match.group(1).split(",") if c.strip()):
                    with self.subTest(path=path.name, line=number + 1, code=code):
                        self.assertRegex(nearby, rf"# {code}: \S")
        self.assertGreater(found, 0, "the check itself must see the existing suppressions")

    def test_ruff_security_rules_are_on_and_only_tests_are_exempt(self) -> None:
        config = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["tool"]["ruff"]["lint"]
        self.assertTrue({"S", "BLE", "B", "F"} <= set(config["select"]))
        self.assertEqual({"tests/*"}, set(config["per-file-ignores"]))
        self.assertEqual(["UP042"], config["ignore"])

    def test_no_swallowed_errors_in_shipped_code(self) -> None:
        for path in SOURCES:
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if not isinstance(node, ast.ExceptHandler):
                    continue
                with self.subTest(path=path.name, line=node.lineno):
                    self.assertIsNotNone(node.type, "bare except")
                    swallowed = all(
                        isinstance(stmt, ast.Pass)
                        or (isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant))
                        for stmt in node.body
                    )
                    self.assertFalse(swallowed, "handler does nothing")

    def test_library_modules_never_exit_the_process(self) -> None:
        for path in sorted((ROOT / "src").rglob("*.py")):
            if path == ENTRY_POINT:
                continue
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                with self.subTest(path=path.name):
                    if isinstance(node, ast.Name):
                        self.assertNotEqual("SystemExit", node.id)
                    if isinstance(node, ast.Attribute):
                        self.assertFalse(
                            isinstance(node.value, ast.Name)
                            and node.value.id == "sys"
                            and node.attr == "exit",
                        )

    def test_type_checker_runs_in_strict_mode(self) -> None:
        config = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["tool"]["mypy"]
        self.assertIs(config["strict"], True)


if __name__ == "__main__":
    unittest.main()
