#!/usr/bin/env python3
"""Unit tests (8 cases) for KURAL-9 Socratic & OPSEC Red-Team Release Gate."""
from __future__ import annotations

from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipfile

import public_release_opsec_gate as gate

GATE_PATH = Path(__file__).resolve().parent / "public_release_opsec_gate.py"
TEST_PATH = Path(__file__).resolve()


class TestPublicReleaseOpsecGate(unittest.TestCase):
    def _run_cli(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run([sys.executable, str(GATE_PATH), *args], capture_output=True, text=True, check=False)

    def test_01_clean_release_directory_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "README.md").write_text("Budget: 96,000 USD. Contact: noreply@users.noreply.github.com\n", encoding="utf-8")
            res = self._run_cli(tmp, "--producer-id", "wave2-builder", "--auditor-id", "wave2-redteam")
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    def test_02_kural9_same_producer_and_auditor_exits_nonzero(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "ok.py").write_text("VALUE_USD = 100\n", encoding="utf-8")
            res = self._run_cli(tmp, "--producer-id", "agent-alpha", "--auditor-id", "AGENT-ALPHA")
            self.assertEqual(res.returncode, 1)

    def test_03_all_seven_secret_prefixes_caught(self) -> None:
        for idx, tok in enumerate(["polar_" + "act_9988", "polar_" + "acl_1122", "gh" + "o_AbCdEf12", "gh" + "p_XyZ987", "apify_" + "api_tok1", "s" + "k-proj-98765", "SUPABASE_" + "SERVICE_ROLE=eyJ"]):
            with tempfile.TemporaryDirectory() as tmp:
                f = Path(tmp) / f"c_{idx}.txt"
                f.write_text(tok, encoding="utf-8")
                self.assertEqual(self._run_cli(str(f)).returncode, 1)

    def test_04_false_positive_guard_for_sk_hyphen_words(self) -> None:
        self.assertEqual(gate.scan_text("task-manager risk-assessment disk-cache\n", "notes.md"), [])

    def test_05_private_emails_blocked(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "cfg.yaml"
            f.write_text("owner: founder" + "@" + "gmail.com\n", encoding="utf-8")
            self.assertEqual(self._run_cli(str(f)).returncode, 1)

    def test_06_codenames_blocked(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "r.md"
            f.write_text("gizli" + "oda\n", encoding="utf-8")
            self.assertEqual(self._run_cli(str(f)).returncode, 1)

    def test_07_kural3_forbidden_ascii36_symbol_blocked(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "p.md"
            f.write_text(bytes([36]).decode("ascii") + "100\n", encoding="utf-8")
            self.assertEqual(self._run_cli(str(f)).returncode, 1)

    def test_08_zip_and_repo_opsec_audit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            zpath = Path(tmp) / "bundle.zip"
            with zipfile.ZipFile(zpath, "w") as zf:
                zf.writestr("s.ini", "TOKEN=" + "gh" + "p_Leak999\n")
            self.assertEqual(self._run_cli(str(zpath)).returncode, 1)
        res_repo = self._run_cli(str(GATE_PATH.parent), "--producer-id", "wave-builders", "--auditor-id", "kural9-opsec-auditor")
        self.assertEqual(res_repo.returncode, 0, res_repo.stdout + res_repo.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
