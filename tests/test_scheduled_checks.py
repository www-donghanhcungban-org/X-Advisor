"""Offline tests for the scheduled EOL and external-link checks."""

import re
import unittest
from datetime import date
from pathlib import Path

from tests.test_ci_config import load_script

ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = (ROOT / ".github" / "workflows" / "scheduled.yml").read_text(encoding="utf-8")
eol = load_script("check_eol")
links = load_script("check_external_links")

RELEASES = [
    {"cycle": "3.13", "eol": "2029-10-31"},
    {"cycle": "3.9", "eol": "2025-10-31"},
    {"cycle": "3.99", "eol": False},
]
TODAY = date(2026, 12, 1)


class EolTests(unittest.TestCase):
    def test_supported_cycle_passes(self) -> None:
        self.assertIsNone(eol.problem("3.13", RELEASES, TODAY, 90))

    def test_cycle_without_end_date_passes(self) -> None:
        self.assertIsNone(eol.problem("3.99", RELEASES, TODAY, 90))

    def test_expired_and_unknown_cycles_fail(self) -> None:
        self.assertIn("end of life", eol.problem("3.9", RELEASES, TODAY, 90))
        self.assertIn("not listed", eol.problem("2.7", RELEASES, TODAY, 90))

    def test_end_date_inside_the_window_fails_and_the_boundary_is_inclusive(self) -> None:
        releases = [{"cycle": "3.13", "eol": "2027-03-01"}]  # exactly 90 days after TODAY
        self.assertIn("end of life", eol.problem("3.13", releases, TODAY, 90))
        self.assertIsNone(eol.problem("3.13", releases, TODAY, 89))

    def test_cycle_is_read_from_python_version_text(self) -> None:
        self.assertEqual(eol.cycle_of("3.13\n"), "3.13")
        self.assertEqual(eol.cycle_of("3.12.4"), "3.12")
        with self.assertRaises(ValueError):
            eol.cycle_of("system")


class LinkTests(unittest.TestCase):
    def test_urls_are_found_and_trailing_punctuation_is_trimmed(self) -> None:
        text = "See [x](https://a.test/p). Also <https://b.test/q>, and https://c.test/r;"
        self.assertEqual(links.find_urls(text), {"https://a.test/p", "https://b.test/q", "https://c.test/r"})

    def test_placeholders_and_local_hosts_are_skipped(self) -> None:
        text = "http://localhost:8080/x https://example.com/y https://{host}/z https://api.example/w"
        text += " http://203.0.113.5/ https://pypi.org/pypi/<pkg>/json"
        self.assertEqual(links.find_urls(text), set())

    def test_an_elided_host_is_not_a_link(self) -> None:
        self.assertEqual(links.find_urls("pattern https://…/path and https://ok.test/"), {"https://ok.test/"})

    def test_non_ascii_characters_are_percent_encoded_before_the_request(self) -> None:
        url = "https://a.test/x…y?q=1&r=%20"
        self.assertEqual(links.ascii_url(url), "https://a.test/x%E2%80%A6y?q=1&r=%20")

    def test_the_framework_copy_is_not_scanned(self) -> None:
        files = links.markdown_files()
        self.assertTrue(files)
        self.assertFalse(any(".xtemplates" in p.parts for p in files))


class WorkflowTests(unittest.TestCase):
    def test_runs_weekly_and_by_hand_without_write_permission(self) -> None:
        self.assertRegex(WORKFLOW, r'cron: "\d+ \d+ \* \* \d"')
        self.assertIn("workflow_dispatch:", WORKFLOW)
        self.assertIn("contents: read", WORKFLOW)
        self.assertNotRegex(WORKFLOW, r"(?m)^\s+pull_request")

    def test_every_action_is_pinned_and_both_scripts_are_called(self) -> None:
        for ref in re.findall(r"(?m)^\s*-?\s*uses: (\S+)", WORKFLOW):
            self.assertRegex(ref, r"@[0-9a-f]{40}$")
        self.assertIn("check_eol.py --days 90", WORKFLOW)
        self.assertIn("check_external_links.py", WORKFLOW)

    def test_python_version_file_exists_for_the_runtime_pin(self) -> None:
        self.assertIn("python-version-file: .python-version", WORKFLOW)
        self.assertTrue((ROOT / ".python-version").is_file())


if __name__ == "__main__":
    unittest.main()
