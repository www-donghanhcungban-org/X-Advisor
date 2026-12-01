"""Public API surface report (blueprint PRF-LIB-002, PRF-LIB-010).

The surface is ``x_advisor.__all__``. ``docs/api-report.txt`` records it; a change to the
surface fails this test until the report is regenerated, so the diff shows up in review:

    PYTHONPATH=src python3 tests/test_public_api.py --write

The report holds names, kinds, bases, dataclass fields and parameter names with default
markers, but no type annotations, so it is the same on every supported Python version.
"""

import dataclasses
import inspect
import sys
import unittest
from pathlib import Path

import x_advisor

REPORT = Path(__file__).resolve().parent.parent / "docs" / "api-report.txt"
HEADER = "# API công khai của x_advisor — sinh bởi tests/test_public_api.py --write; không sửa tay.\n"


def parameters(callable_: object) -> str:
    parts: list[str] = []
    star_added = False
    for name, param in inspect.signature(callable_).parameters.items():  # type: ignore[arg-type]
        if name == "self":
            continue
        if param.kind is inspect.Parameter.KEYWORD_ONLY and not star_added:
            parts.append("*")
            star_added = True
        suffix = "=..." if param.default is not inspect.Parameter.empty else ""
        parts.append(f"{name}{suffix}")
    return ", ".join(parts)


def describe(name: str) -> list[str]:
    obj = getattr(x_advisor, name)
    if inspect.isclass(obj):
        bases = ", ".join(b.__name__ for b in obj.__bases__ if b is not object)
        kind = "exception" if issubclass(obj, BaseException) else "class"
        lines = [f"{kind} {name}({bases})"]
        if dataclasses.is_dataclass(obj):
            lines.append("  fields: " + ", ".join(f.name for f in dataclasses.fields(obj)))
        members = {
            member: value
            for member, value in vars(obj).items()
            if not member.startswith("_") and (inspect.isfunction(value) or isinstance(value, classmethod))
        }
        for member in sorted(members):
            func = getattr(obj, member)
            lines.append(f"  method {member}({parameters(func)})")
        if hasattr(obj, "__members__"):
            lines.append("  members: " + ", ".join(obj.__members__))
        plain = not (
            dataclasses.is_dataclass(obj)
            or kind == "exception"
            or hasattr(obj, "__members__")
            or getattr(obj, "_is_protocol", False)
        )
        if plain:
            lines.insert(1, f"  init({parameters(obj)})")
        return lines
    if callable(obj):
        return [f"function {name}({parameters(obj)})"]
    return [f"value {name}"]


def generate() -> str:
    lines = [HEADER.rstrip("\n")]
    for name in sorted(x_advisor.__all__):
        lines.extend(describe(name))
    return "\n".join(lines) + "\n"


class PublicApiTests(unittest.TestCase):
    def test_report_matches_the_exported_surface(self) -> None:
        self.assertEqual(
            REPORT.read_text(encoding="utf-8"),
            generate(),
            "public API changed; regenerate docs/api-report.txt and mark the PR as breaking or feature",
        )

    def test_all_lists_only_public_names_that_exist_without_duplicates(self) -> None:
        names = x_advisor.__all__
        self.assertEqual(len(names), len(set(names)))
        for name in names:
            with self.subTest(name=name):
                self.assertFalse(name.startswith("_"))
                self.assertTrue(hasattr(x_advisor, name))

    def test_exported_errors_have_their_own_types_and_documentation(self) -> None:
        errors = [
            getattr(x_advisor, n) for n in x_advisor.__all__ if issubclass_of_exception(getattr(x_advisor, n))
        ]
        self.assertGreaterEqual(len(errors), 6)
        for error in errors:
            with self.subTest(error=error.__name__):
                self.assertIsNot(error, Exception)
                self.assertTrue(error.__doc__ and error.__doc__.strip(), "undocumented error type")

    def test_import_has_no_side_effects(self) -> None:
        import os
        import subprocess
        import tempfile

        code = (
            "import os, sys\n"
            "before = set(os.listdir('.'))\n"
            "import x_advisor, x_advisor.sqlite_store\n"
            "assert set(os.listdir('.')) == before, 'import created files'\n"
            "side = ('socket', 'urllib.request', 'http.client', 'subprocess', 'logging')\n"
            "heavy = [m for m in side if m in sys.modules]\n"
            "assert not heavy, heavy\n"
        )
        src = str(Path(x_advisor.__file__).resolve().parent.parent)
        with tempfile.TemporaryDirectory() as cwd:
            result = subprocess.run(
                [sys.executable, "-c", code],
                cwd=cwd,
                env={**os.environ, "PYTHONPATH": src},
                capture_output=True,
                text=True,
                check=False,
            )
        self.assertEqual("", result.stdout)
        self.assertEqual("", result.stderr)
        self.assertEqual(0, result.returncode)


def issubclass_of_exception(obj: object) -> bool:
    return inspect.isclass(obj) and issubclass(obj, BaseException)


if __name__ == "__main__":
    if sys.argv[1:] == ["--write"]:
        REPORT.write_text(generate(), encoding="utf-8")
        print(f"wrote {REPORT}")
    else:
        unittest.main()
