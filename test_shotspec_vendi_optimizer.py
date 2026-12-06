#!/usr/bin/env python3
"""Unit tests (14 cases) for shotspec_vendi_optimizer.py, Formal-Math Grant ShotSpec v2 package, SRT sync, and v2.2 UI bridge."""

from __future__ import annotations

import copy
import itertools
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
import shotspec_vendi_optimizer as optimizer
from test_flow_dec5_migrator import TagBalanceParser

ROOT = Path(__file__).resolve().parent
GRANT_JSON_PATH = ROOT / "examples" / "shotspec_formal_math_grant_2026_12_06.json"
GRANT_SRT_PATH = ROOT / "examples" / "shotspec_formal_math_grant_2026_12_06.srt"


class TestShotSpecVendiOptimizer(unittest.TestCase):
    def setUp(self) -> None:
        self.raw_json = GRANT_JSON_PATH.read_text(encoding="utf-8")
        self.payload = json.loads(self.raw_json)
        self.raw_srt = GRANT_SRT_PATH.read_text(encoding="utf-8")

    def test_01_formal_math_grant_package_passes_all_five_gates(self) -> None:
        report = validator.validate_shotspec_package(
            self.payload,
            raw_text=self.raw_json,
            source_label=str(GRANT_JSON_PATH),
        )
        self.assertEqual(report["status"], "VALID", report["errors"])
        self.assertEqual(report["error_count"], 0)
        self.assertEqual(report["package_id"], "ATIL-YARATICI-12060350")
        self.assertEqual(report["shot_count"], 12)
        self.assertEqual(report["allocated_model_credits"], 60)
        self.assertAlmostEqual(report["computed_order2_vendi_score"], 9.757, places=3)
        self.assertEqual(self.payload["currency"], "USD")
        self.assertEqual(self.payload["creditBudget"]["reserveBufferCredits"], 120)
        self.assertAlmostEqual(self.payload["creditBudget"]["reserveBufferRatio"], 0.6667, places=4)

    def test_02_formal_math_grant_exact_2_5_wps_bilingual_balance(self) -> None:
        res = actor.validate_shotspec_payload(self.payload, env={})
        self.assertEqual(res["summary"]["status"], "COMPLETED_OK")
        self.assertEqual(len(res["items"]), 12)
        langs = [it["language"] for it in res["items"]]
        self.assertEqual((langs.count("tr"), langs.count("en")), (6, 6))
        total_words = sum(it["word_count"] for it in res["items"])
        total_sec = sum(it["allocated_duration_sec"] for it in res["items"])
        self.assertEqual(total_words, 190)
        self.assertAlmostEqual(total_sec, 76.0, places=6)
        for it in res["items"]:
            self.assertTrue(it["is_valid"], it)
            self.assertEqual(it["warnings"], [])
            self.assertFalse(it["was_split"])
            self.assertEqual(it["required_duration_sec"], it["allocated_duration_sec"])

    def test_03_formal_math_grant_dec5_migrator_idempotent(self) -> None:
        self.assertEqual(migrator.find_unmigrated_models(self.payload), [])
        remigrated = migrator.migrate_spec(self.payload)
        self.assertEqual(remigrated["migration_report"]["migrated_legacy_shots"], 0)
        self.assertEqual(remigrated["migration_report"]["credit_summary"]["migrated_estimated_credits"], 60)

    def test_04_companion_srt_file_exact_sync_and_opsec(self) -> None:
        compiled = optimizer.compile_shotspec_to_srt(self.payload)
        self.assertEqual(self.raw_srt, compiled)
        chk = optimizer.verify_srt_against_shotspec(self.raw_srt, self.payload)
        self.assertEqual(chk["status"], "VALID", chk["errors"])
        self.assertEqual(chk["cue_count"], 12)
        self.assertEqual(chk["error_count"], 0)

    def test_05_permutation_invariance_theorem_exact_zero_drift(self) -> None:
        for n in (4, 6, 8, 10, 12):
            plan = optimizer.optimize_camera_trajectory(n, kernel="rbf_8d", gamma=1.0)
            self.assertLess(plan["vendi_permutation_drift"], 1e-11)
            self.assertEqual(
                plan["order2_vendi_score_before_reorder"],
                plan["order2_vendi_score_after_reorder"],
            )
            self.assertLessEqual(
                plan["optimal_continuity_metrics"]["cumulative_sq_l2"],
                plan["greedy_continuity_metrics"]["cumulative_sq_l2"],
            )
        plan12 = optimizer.optimize_camera_trajectory(12, kernel="rbf_8d", gamma=1.0)
        self.assertGreater(plan12["continuity_sq_l2_reduction_pct"], 45.0)

    def test_06_held_karp_global_optimality_vs_brute_force_s7(self) -> None:
        vecs7 = [
            optimizer.encode_camera_grammar_8d(arch)
            for arch in optimizer.STUDIO_CAMERA_ARCHETYPES[:7]
        ]
        hk_order = optimizer.exact_held_karp_continuity_order(vecs7)
        hk_vecs = [vecs7[i] for i in hk_order]
        hk_metrics = optimizer.compute_continuity_path_metrics(hk_vecs)
        hk_tuple = (
            round(hk_metrics["cumulative_sq_l2"], 6),
            round(hk_metrics["max_step_l2"], 6),
        )

        best_brute = (1e18, 1e18)
        for perm in itertools.permutations(range(7)):
            sq_steps = [optimizer.squared_l2(vecs7[perm[t]], vecs7[perm[t + 1]]) for t in range(6)]
            cand = (round(sum(sq_steps), 6), round(max(s ** 0.5 for s in sq_steps), 6))
            if cand < best_brute:
                best_brute = cand

        self.assertEqual(hk_tuple, best_brute)

    def test_07_multistart_2opt_fallback_for_large_n(self) -> None:
        plan16 = optimizer.optimize_camera_trajectory(16, kernel="rbf_8d", gamma=1.0)
        self.assertEqual(plan16["solver"], "deterministic_multistart_2opt")
        self.assertLess(plan16["vendi_permutation_drift"], 1e-11)
        self.assertLess(
            plan16["optimal_continuity_metrics"]["cumulative_sq_l2"],
            plan16["greedy_continuity_metrics"]["cumulative_sq_l2"],
        )

    def test_08_camera_grammar_8d_encoding_bounds_and_aspect_override(self) -> None:
        for arch in optimizer.STUDIO_CAMERA_ARCHETYPES:
            for asp in (None, "16:9", "9:16", "1:1"):
                v = optimizer.encode_camera_grammar_8d(arch, aspect_override=asp)
                self.assertEqual(len(v), 8)
                self.assertTrue(all(0.0 <= c <= 1.0 for c in v), v)
        with self.assertRaises(ValueError):
            optimizer.optimize_camera_trajectory(4, aspect_override="4:3")

    def test_09_srt_verifier_catches_overlap_malformed_and_dialogue_mismatch(self) -> None:
        bad_overlap = self.raw_srt.replace("00:00:06,000 --> 00:00:12,000", "00:00:04,500 --> 00:00:12,000")
        rep_ov = optimizer.verify_srt_against_shotspec(bad_overlap, self.payload)
        self.assertEqual(rep_ov["status"], "INVALID")
        self.assertTrue(any("SRT_OVERLAPPING_CUES" in e for e in rep_ov["errors"]))

        bad_dlg = self.raw_srt.replace("Reproducible open source", "Tampered wrong text")
        rep_dlg = optimizer.verify_srt_against_shotspec(bad_dlg, self.payload)
        self.assertEqual(rep_dlg["status"], "INVALID")
        self.assertTrue(any("SRT_DIALOGUE_MISMATCH" in e for e in rep_dlg["errors"]))

        bad_sym = self.raw_srt.replace("open source", chr(36) + "open source")
        rep_sym = optimizer.verify_srt_against_shotspec(bad_sym, self.payload)
        self.assertEqual(rep_sym["status"], "INVALID")
        self.assertTrue(any("KURAL3_FORBIDDEN_CHAR36" in e for e in rep_sym["errors"]))

    def test_10_legacy_web_splitter_upgrader_roundtrip_passes_five_gates(self) -> None:
        legacy_single = {
            "schema_version": "2026-12-05.v2",
            "words_per_sec": 2.5,
            "aspect_mode": "16:9",
            "shots": [
                {
                    "clip_index": 1,
                    "slot_seconds": 8,
                    "final_model": "veo_3_1_lite",
                    "dialogue": (
                        "Yeni akıllı masa lambası çalışma alanınızı dönüştürür. "
                        "Gün ışığı sensörü göz yorgunluğunu azaltır. "
                        "Kablosuz şarj tabanı kablo karmaşasına son verir."
                    ),
                }
            ],
        }
        up1 = optimizer.upgrade_splitter_to_shotspec_v2(legacy_single)
        rep1 = validator.validate_shotspec_package(up1)
        self.assertEqual(rep1["status"], "VALID", rep1["errors"])
        self.assertGreaterEqual(rep1["shot_count"], 2)

        legacy_15s = {
            "schema_version": "2026-12-05.v2",
            "words_per_sec": 2.5,
            "shots": [
                {
                    "clip_index": 1,
                    "slot_seconds": 15,
                    "aspect_ratio": "16:9",
                    "final_model": "gemini_omni_flash_1_2",
                    "dialogue": (
                        "One two three four five six seven eight nine ten "
                        "eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty."
                    ),
                },
                {
                    "clip_index": 2,
                    "slot_seconds": 6,
                    "aspect_ratio": "9:16",
                    "final_model": "veo_3_1_lite",
                    "dialogue": "Saf botanik kehribar serum cildinize doğal altın ışıltı ve yoğun nem bariyeri kazandırır.",
                },
            ],
        }
        up2 = optimizer.upgrade_splitter_to_shotspec_v2(legacy_15s)
        rep2 = validator.validate_shotspec_package(up2)
        self.assertEqual(rep2["status"], "VALID", rep2["errors"])
        self.assertFalse(up2["shots"][0]["flow_pipeline"]["upscale_1080p"]["eligible"])
        self.assertTrue(up2["shots"][1]["flow_pipeline"]["upscale_1080p"]["eligible"])

    def test_11_cli_synthesize_export_srt_upgrade_and_audit(self) -> None:
        syn_proc = subprocess.run(
            [sys.executable, str(ROOT / "shotspec_vendi_optimizer.py"), "--synthesize", "6"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(syn_proc.returncode, 0, syn_proc.stderr)
        syn_obj = json.loads(syn_proc.stdout)
        self.assertEqual(syn_obj["shot_count"], 6)

        aud_proc = subprocess.run(
            [sys.executable, str(ROOT / "shotspec_vendi_optimizer.py"), str(GRANT_JSON_PATH)],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(aud_proc.returncode, 0, aud_proc.stderr)
        aud_obj = json.loads(aud_proc.stdout)
        self.assertEqual(aud_obj["package_id"], "ATIL-YARATICI-12060350")

        with tempfile.TemporaryDirectory() as tmp:
            srt_out = Path(tmp) / "out.srt"
            srt_proc = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "shotspec_vendi_optimizer.py"),
                    str(GRANT_JSON_PATH),
                    "--export-srt",
                    "-o",
                    str(srt_out),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(srt_proc.returncode, 0, srt_proc.stderr)
            self.assertEqual(srt_out.read_text(encoding="utf-8"), self.raw_srt)

    def test_12_index_html_v22_schema_contract_and_tag_balance(self) -> None:
        html_txt = (ROOT / "index.html").read_text(encoding="utf-8")
        self.assertIn("schemaVersion: 'shotspec-dec5-2026-v2'", html_txt)
        self.assertIn("Save frame -> First frame", html_txt)
        self.assertIn("computeOrder2VendiRbf", html_txt)
        self.assertIn("zeroBotCdp: true", html_txt)
        self.assertIn(">v2.2</span>", html_txt)
        self.assertNotIn(chr(36), html_txt)
        parser = TagBalanceParser()
        parser.feed(html_txt)
        parser.close()
        self.assertEqual((parser.errors, parser.stack), ([], []))

    def test_13_dual_kernel_rbf_and_cosine_vendi_consistency(self) -> None:
        prev_rbf = 0.0
        for n in (2, 4, 6, 8, 10):
            plan_rbf = optimizer.optimize_camera_trajectory(n, kernel="rbf_8d", gamma=1.0)
            plan_cos = optimizer.optimize_camera_trajectory(n, kernel="cosine_8d", gamma=1.0)
            self.assertGreater(plan_rbf["order2_vendi_score_after_reorder"], prev_rbf)
            prev_rbf = plan_rbf["order2_vendi_score_after_reorder"]
            self.assertGreater(plan_cos["order2_vendi_score_after_reorder"], 1.5)

    def test_14_repo_wide_zero_chr36_and_kural9_opsec_clean(self) -> None:
        sym = chr(36)
        checked = (
            GRANT_JSON_PATH,
            GRANT_SRT_PATH,
            ROOT / "shotspec_vendi_optimizer.py",
            Path(__file__).resolve(),
            ROOT / "index.html",
            ROOT / "README.md",
        )
        for p in checked:
            self.assertNotIn(sym, p.read_text(encoding="utf-8"), f"Forbidden ASCII-36 in {p.name}")
        findings = opsec_gate.audit_target(
            ROOT,
            producer_id="shotspec-v22-builder",
            auditor_id="kural9-opsec-independent-verifier",
        )
        self.assertEqual(findings, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
