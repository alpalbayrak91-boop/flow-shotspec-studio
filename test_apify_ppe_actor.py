"""Unit tests (10 tests) for Apify PPE flow-shotspec-validator."""

from __future__ import annotations

import json
from pathlib import Path
import unittest

import flow_shotspec_actor as actor

ROOT = Path(__file__).resolve().parent


class TestFlowShotSpecValidatorPPE(unittest.TestCase):
    def test_01_empty_input(self) -> None:
        for payload in ({}, {"shots": []}, None):
            r = actor.validate_shotspec_payload(payload, env={})
            self.assertEqual((r["items"], r["summary"]["total_ppe_gross_usd"]), ([], 0.0))

    def test_02_tr_2_5_wps_pacing(self) -> None:
        dlg = "Merhaba ekip bugün İstanbul stüdyosunda yeni sinematik yapay zeka görüntü üretim hattımızı birlikte test ediyoruz."
        ok = actor.validate_shotspec_payload({"shots": [{"shot_id": "T1", "dialogue": dlg, "duration_sec": 8}], "autoSplitLongDialogue": False}, env={})["items"][0]
        bad = actor.validate_shotspec_payload({"shots": [{"shot_id": "T2", "dialogue": dlg, "duration_sec": 5}], "autoSplitLongDialogue": False}, env={})["items"][0]
        self.assertEqual((ok["language"], ok["word_count"], ok["required_duration_sec"], ok["is_valid"], bad["is_valid"]), ("tr", 15, 6.0, True, False))

    def test_03_en_2_5_wps_pacing(self) -> None:
        dlg = "Welcome back everyone today we validate camera framing lighting continuity and dialogue timing across every single storyboard sequence before rendering."
        it = actor.validate_shotspec_payload({"shots": [{"shot_id": "E1", "dialogue": dlg, "duration_sec": 8}]}, env={})["items"][0]
        self.assertEqual((it["language"], it["word_count"], it["required_duration_sec"], it["is_valid"]), ("en", 20, 8.0, True))

    def test_04_auto_split_long_dialogue(self) -> None:
        dlg = (
            "Birinci cümlede sahnenin atmosferini kuruyoruz ve kamerayı yavaşça ana karaktere yaklaştırıyoruz. "
            "İkinci cümlede karakterimiz masadaki eski defteri açarak geçmişteki önemli notları dikkatle inceliyor. "
            "Üçüncü cümlede pencereden süzülen sabah ışığı odanın içindeki tüm detayları belirgin hale getiriyor."
        )
        items = actor.validate_shotspec_payload({"shots": [{"shot_id": "L1", "dialogue": dlg, "duration_sec": 8}], "maxShotDurationSec": 8, "wordsPerSecond": 2.5, "autoSplitLongDialogue": True}, env={})["items"]
        self.assertGreaterEqual(len(items), 2)
        self.assertTrue(all(i["was_split"] and i["is_valid"] for i in items))

    def test_05_budget_ceiling_lock(self) -> None:
        shots = [{"shot_id": f"B{i}", "dialogue": "Kısa sahne kontrolü.", "duration_sec": 8} for i in range(6)]
        r = actor.validate_shotspec_payload({"shots": shots}, env={"ACTOR_MAX_PAID_DATASET_ITEMS": "3"})
        self.assertEqual((len(r["items"]), r["summary"]["dropped_by_budget_lock_count"], r["summary"]["total_ppe_gross_usd"], r["summary"]["total_developer_net_usd"]), (3, 3, 0.15, 0.12))

    def test_06_zero_budget_ceiling(self) -> None:
        r = actor.validate_shotspec_payload({"shots": [{"shot_id": "Z1", "dialogue": "Test", "duration_sec": 8}]}, env={"ACTOR_MAX_PAID_DATASET_ITEMS": "0"})
        self.assertEqual((r["items"], r["summary"]["budget_lock_triggered"], r["summary"]["total_ppe_gross_usd"]), ([], True, 0.0))

    def test_07_dec_5_2026_credits(self) -> None:
        it = actor.validate_shotspec_payload({"shots": [{"shot_id": "C1", "dialogue": "Sekiz saniyelik çekim.", "duration_sec": 8}], "productionDate": "2026-12-05"}, env={})["items"][0]
        self.assertEqual((it["total_flow_credits"], it["standard_veo_3_1_credits"], it["credit_savings_pct"]), (14.0, 100.0, 86.0))

    def test_08_pre_cutoff_and_ppe_share(self) -> None:
        it = actor.validate_shotspec_payload({"shots": [{"shot_id": "P1", "dialogue": "Erken dönem.", "duration_sec": 8}], "productionDate": "2026-11-29"}, env={})["items"][0]
        self.assertEqual((it["total_flow_credits"], it["ppe_event_price_usd"], it["developer_net_usd"]), (12.0, 0.05, 0.04))

    def test_09_manifest_and_schema_files(self) -> None:
        cfg = json.loads((ROOT / ".actor" / "actor.json").read_text(encoding="utf-8"))
        schema = json.loads((ROOT / ".actor" / "input_schema.json").read_text(encoding="utf-8"))
        self.assertEqual((cfg["name"], cfg["pricingInfo"]["pricingModel"], "shots" in schema["properties"]), ("flow-shotspec-validator", "PAY_PER_EVENT", True))

    def test_10_zero_chr36_check(self) -> None:
        sym = chr(36)
        for rel in (".actor/actor.json", ".actor/input_schema.json", "Dockerfile", "flow_shotspec_actor.py", "test_apify_ppe_actor.py", "README.md"):
            self.assertNotIn(sym, (ROOT / rel).read_text(encoding="utf-8"))
        out = json.dumps(actor.validate_shotspec_payload({"shots": [{"shot_id": "S1", "dialogue": "Cost " + sym + "20", "duration_sec": 8}]}, env={}), ensure_ascii=False)
        self.assertNotIn(sym, out)


if __name__ == "__main__":
    unittest.main(verbosity=2)
