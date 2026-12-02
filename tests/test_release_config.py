"""The release tooling stays consistent with the package and publishes nothing (PRF-LIB-001)."""

import json
import re
import tomllib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = (ROOT / ".github" / "workflows" / "release-please.yml").read_text(encoding="utf-8")


def load(name: str) -> dict:
    return json.loads((ROOT / name).read_text(encoding="utf-8"))


class ReleaseConfigTests(unittest.TestCase):
    def test_manifest_version_matches_pyproject(self) -> None:
        project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
        self.assertEqual(load(".release-please-manifest.json")["."], project["version"])

    def test_version_file_matches_pyproject(self) -> None:
        # release-please does not touch VERSION (D-011): a release PR that forgets it fails here.
        project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
        version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
        self.assertEqual(project["version"], version)

    def test_version_flag_follows_the_package_metadata_not_a_hardcoded_string(self) -> None:
        import contextlib
        import io
        from importlib import metadata
        from unittest import mock

        from x_advisor.__main__ import main

        def version_output() -> str:
            out = io.StringIO()
            with contextlib.redirect_stdout(out), self.assertRaises(SystemExit):
                main(["--version"])
            return out.getvalue().strip()

        # release-please bumps pyproject.toml; the flag must follow whatever the installed metadata says.
        with mock.patch.object(metadata, "version", return_value="9.8.7"):
            self.assertEqual("x-advisor 9.8.7", version_output())
        # Run from a source tree that is not installed: say so rather than crash or invent a number.
        with mock.patch.object(metadata, "version", side_effect=metadata.PackageNotFoundError):
            self.assertEqual("x-advisor (not installed)", version_output())

    def test_config_targets_the_python_package_and_the_existing_changelog(self) -> None:
        config = load("release-please-config.json")
        self.assertEqual(config["release-type"], "python")
        self.assertEqual(config["packages"]["."]["package-name"], "x-advisor")
        self.assertTrue((ROOT / config["changelog-path"]).is_file())
        # Pre-1.0 breaking changes bump the minor version, never straight to 1.0.0.
        self.assertTrue(config["bump-minor-pre-major"])

    def test_changelog_sections_use_keep_a_changelog_names(self) -> None:
        allowed = {"Added", "Changed", "Deprecated", "Removed", "Fixed", "Security"}
        sections = {s["section"] for s in load("release-please-config.json")["changelog-sections"]}
        self.assertLessEqual(sections, allowed)
        self.assertLessEqual({"Added", "Fixed"}, sections)

    def test_workflow_pins_the_action_and_only_runs_on_demand(self) -> None:
        for ref in re.findall(r"(?m)^\s*-?\s*uses: (\S+)", WORKFLOW):
            self.assertRegex(ref, r"@[0-9a-f]{40}$")
        # On demand only: a release PR recreated after every push to main blocks `gh pr ready`
        # for later PRs (LOOP-STOP-031, D-012).
        self.assertRegex(WORKFLOW, r"(?s)\non:\s+workflow_dispatch:\s*\n\s*\npermissions:")
        self.assertNotRegex(WORKFLOW, r"(?m)^\s+(push|pull_request|schedule)\b")

    def test_workflow_publishes_to_no_registry(self) -> None:
        # No registry credentials or OIDC publishing until a pilot exists (D-005).
        for forbidden in ("id-token", "PYPI", "twine", "pypa/gh-action-pypi-publish", "NPM_TOKEN"):
            self.assertNotIn(forbidden, WORKFLOW)


if __name__ == "__main__":
    unittest.main()
