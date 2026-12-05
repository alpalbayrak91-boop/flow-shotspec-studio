#!/usr/bin/env python3
"""Unit tests (12 cases) for shotspec_schema_validator.py and showcase ShotSpec JSON package."""

from __future__ import annotations

import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import flow_dec5_migrator as migrator
import flow_shotspec_actor as actor
import public_release_opsec_gate as opsec_gate
import shotspec_schema_validator as validator

ROOT = Path(__file__).resolve().parent
SHOWCASE_PATH = ROOT / "examples" / "shotspec_vendi_showcase_2026_12_05.json"
LEGACY_FORMULA_SAMPLE_PATH = ROOT / "examples" / "sample_dialogue_second_studio_2026.json"
SCHEMA_PATH = ROOT / "schemas" / "shotspec_package_v2.schema.json"


class TestShotSpecSchemaPackage(unittest.TestCase):
    def setUp(self) -> None:
        self.raw_text = SHOWCASE_PATH.read_text(encoding="utf-8")
        self.payload = json.loads(self.raw_text)

    def test_01_showcase_package_passes_all_five_gates(self) -> None:
        report = validator.validate_shotspec_package(
            self.payload,
            raw_text=self.raw_text,
            source_label=str(SHOWCASE_PATH),
        )
        self.assertEqual(report["status"], "VALID", report["errors"])
        self.assertEqual(report["error_count"], 0)
        self.assertEqual(report["shot_count"], 10)
        self.assertEqual(report["allocated_model_credits"], 50)
        self.assertGreaterEqual(report["computed_order2_vendi_score"], 7.5)

    def test_02_actor_input_schema_exact_2_5_wps_compatibility(self) -> None:
        res = actor.validate_shotspec_payload(self.payload, env={})
        self.assertEqual(res["summary"]["status"], "COMPLETED_OK")
        self.assertEqual(len(res["items"]), 10)
        langs = [it["language"] for it in res["items"]]
        self.assertEqual((langs.count("tr"), langs.count("en")), (5, 5))
        for it in res["items"]:
            self.assertTrue(it["is_valid"], it)
            self.assertEqual(it["warnings"], [])
            self.assertFalse(it["was_split"])
            self.assertEqual(it["required_duration_sec"], it["allocated_duration_sec"])
            self.assertEqual(it["pricing_schedule"], "2026-12-05_VEO_3_1_LITE_OFFICIAL")

    def test_03_dec5_migrator_zero_legacy_and_idempotent(self) -> None:
        self.assertEqual(migrator.find_unmigrated_models(self.payload), [])
        remigrated = migrator.migrate_spec(self.payload)
        self.assertEqual(remigrated["migration_report"]["migrated_legacy_shots"], 0)
        self.assertEqual(remigrated["migration_report"]["credit_summary"]["migrated_estimated_credits"], 50)

    def test_04_rejects_missing_shots_in_formula_only_json(self) -> None:
        raw_formula = LEGACY_FORMULA_SAMPLE_PATH.read_text(encoding="utf-8")
        formula_obj = json.loads(raw_formula)
        rep = validator.validate_shotspec_package(formula_obj, raw_text=raw_formula)
        self.assertEqual(rep["status"], "INVALID")
        self.assertIn("EMPTY_OR_MISSING_SHOTS_ARRAY", rep["errors"])

    def test_05_rejects_retired_pre_dec5_models(self) -> None:
        bad = copy.deepcopy(self.payload)
        bad["shots"][0]["model"] = "Veo 3.1 Fast"
        rep = validator.validate_shotspec_package(bad)
        self.assertEqual(rep["status"], "INVALID")
        self.assertTrue(any("RETIRED_MODEL" in e or "UNMIGRATED_LEGACY_MODELS" in e for e in rep["errors"]))

    def test_06_rejects_dialogue_pacing_overflow_and_sparse_underflow(self) -> None:
        overflow = copy.deepcopy(self.payload)
        overflow["shots"][0]["dialogue"] = (
            "Bir iki üç dört beş altı yedi sekiz dokuz on onbir oniki onüç ondört onbeş onaltı."
        )
        rep_over = validator.validate_shotspec_package(overflow)
        self.assertEqual(rep_over["status"], "INVALID")
        self.assertTrue(any("PACING_OVERFLOW" in e for e in rep_over["errors"]))

        sparse = copy.deepcopy(self.payload)
        sparse["shots"][1]["dialogue"] = "Short test."
        rep_sparse = validator.validate_shotspec_package(sparse)
        self.assertEqual(rep_sparse["status"], "INVALID")
        self.assertTrue(any("PACING_SPARSE" in e for e in rep_sparse["errors"]))

    def test_07_order2_vendi_identities_clone_collapse_and_nan_guard(self) -> None:
        orth = [[1.0 if i == j else 0.0 for j in range(4)] for i in range(4)]
        self.assertAlmostEqual(validator.compute_order2_vendi_score(orth, kernel="cosine_8d"), 4.0, places=9)

        clones = [[0.5] * 8 for _ in range(6)]
        self.assertAlmostEqual(validator.compute_order2_vendi_score(clones, kernel="rbf_8d", gamma=1.0), 1.0, places=9)

        collapsed = copy.deepcopy(self.payload)
        for s in collapsed["shots"]:
            s["visual_feature_vector_8d"] = [0.5] * 8
        collapsed["vendiDiversityAudit"]["order2VendiScore"] = 1.0
        rep_col = validator.validate_shotspec_package(collapsed)
        self.assertEqual(rep_col["status"], "INVALID")
        self.assertTrue(any("VENDI_CLONE_COLLAPSE" in e for e in rep_col["errors"]))

        with self.assertRaises(ValueError):
            validator.compute_order2_vendi_score([[float("nan")] + [0.1] * 7, [0.2] * 8])
        with self.assertRaises(ValueError):
            validator.compute_order2_vendi_score([[float("inf")] + [0.1] * 7, [0.2] * 8])

    def test_08_rejects_broken_continuity_chain(self) -> None:
        bad = copy.deepcopy(self.payload)
        bad["shots"][2]["continuity_chain"]["first_frame_source"] = "prev_shot:WRONG_ID:saved_last_frame"
        rep = validator.validate_shotspec_package(bad)
        self.assertEqual(rep["status"], "INVALID")
        self.assertTrue(any("BROKEN_CONTINUITY_SOURCE" in e for e in rep["errors"]))

    def test_09_rejects_bot_cdp_or_creative_reserve_breach(self) -> None:
        bad_bot = copy.deepcopy(self.payload)
        bad_bot["executionPolicy"]["zeroBotCdp"] = False
        bad_bot["executionPolicy"]["browserAutomationAllowed"] = True
        rep_bot = validator.validate_shotspec_package(bad_bot)
        self.assertEqual(rep_bot["status"], "INVALID")
        self.assertIn("POLICY_VIOLATION:zeroBotCdp_must_be_true", rep_bot["errors"])
        self.assertIn("POLICY_VIOLATION:browserAutomationAllowed_must_be_false", rep_bot["errors"])

        bad_res = copy.deepcopy(self.payload)
        bad_res["executionPolicy"]["minCreativeReserveRatio"] = 0.05
        rep_res = validator.validate_shotspec_package(bad_res)
        self.assertEqual(rep_res["status"], "INVALID")
        self.assertIn("POLICY_VIOLATION:minCreativeReserveRatio_below_0_10", rep_res["errors"])

    def test_10_rejects_non_usd_forbidden_ascii36_and_private_email(self) -> None:
        bad_cur = copy.deepcopy(self.payload)
        bad_cur["currency"] = "EUR"
        rep_cur = validator.validate_shotspec_package(bad_cur)
        self.assertEqual(rep_cur["status"], "INVALID")
        self.assertTrue(any("INVALID_CURRENCY" in e for e in rep_cur["errors"]))

        raw_with_sym = self.raw_text.replace("USD", chr(36) + "USD", 1)
        rep_sym = validator.validate_shotspec_package(self.payload, raw_text=raw_with_sym)
        self.assertEqual(rep_sym["status"], "INVALID")
        self.assertTrue(any("KURAL3_FORBIDDEN_CHAR36" in e for e in rep_sym["errors"]))

        bad_mail = copy.deepcopy(self.payload)
        bad_mail["maintainer"] = "private_user" + "@" + "gmail.com"
        rep_mail = validator.validate_shotspec_package(bad_mail)
        self.assertEqual(rep_mail["status"], "INVALID")
        self.assertTrue(any("OPSEC_PRIVATE_EMAIL" in e for e in rep_mail["errors"]))

    def test_11_cli_exit_codes_and_json_report(self) -> None:
        ok_proc = subprocess.run(
            [sys.executable, str(ROOT / "shotspec_schema_validator.py"), str(SHOWCASE_PATH), "--json"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(ok_proc.returncode, 0, ok_proc.stdout + ok_proc.stderr)
        parsed = json.loads(ok_proc.stdout)
        self.assertEqual(parsed["status"], "VALID")

        with tempfile.TemporaryDirectory() as tmp:
            bad_file = Path(tmp) / "invalid_spec.json"
            bad_file.write_text(json.dumps({"schemaVersion": "wrong"}), encoding="utf-8")
            bad_proc = subprocess.run(
                [sys.executable, str(ROOT / "shotspec_schema_validator.py"), str(bad_file)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(bad_proc.returncode, 1)

    def test_12_repo_wide_zero_chr36_and_opsec_gate(self) -> None:
        sym = chr(36)
        for p in (SCHEMA_PATH, SHOWCASE_PATH, ROOT / "shotspec_schema_validator.py", Path(__file__).resolve(), ROOT / "README.md"):
            self.assertNotIn(sym, p.read_text(encoding="utf-8"), f"Forbidden ASCII-36 in {p.name}")
        findings = opsec_gate.audit_target(ROOT, producer_id="shotspec-v2-builder", auditor_id="kural9-opsec-verifier")
        self.assertEqual(findings, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
