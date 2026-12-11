"""Verify required open-source community health files exist and are non-empty."""
from __future__ import annotations

import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parent

REQUIRED_COMMUNITY_FILES = (
    "README.md",
    "LICENSE",
    "CODE_OF_CONDUCT.md",
    "CONTRIBUTING.md",
    "SECURITY.md",
    ".github/ISSUE_TEMPLATE/bug_report.md",
    ".github/ISSUE_TEMPLATE/feature_request.md",
    ".github/PULL_REQUEST_TEMPLATE.md",
)


class TestCommunityHealthFiles(unittest.TestCase):
    def test_required_files_exist_and_non_empty(self) -> None:
        for rel in REQUIRED_COMMUNITY_FILES:
            path = ROOT / rel
            self.assertTrue(path.is_file(), f"Missing community health file: {rel}")
            content = path.read_text(encoding="utf-8").strip()
            self.assertGreater(len(content), 40, f"Community health file too short: {rel}")

    def test_license_is_mit(self) -> None:
        text = (ROOT / "LICENSE").read_text(encoding="utf-8")
        self.assertIn("MIT License", text)

    def test_code_of_conduct_has_contributor_covenant(self) -> None:
        text = (ROOT / "CODE_OF_CONDUCT.md").read_text(encoding="utf-8")
        self.assertIn("Contributor Covenant", text)


if __name__ == "__main__":
    unittest.main()
