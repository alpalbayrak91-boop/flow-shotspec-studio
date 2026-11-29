#!/usr/bin/env python3
"""Unit tests for flow_dec5_migrator.py and HTML pages."""

from html.parser import HTMLParser
import json
from pathlib import Path
import tempfile
import unittest

import flow_dec5_migrator as mig

VOID_TAGS = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}


class TagBalanceParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.stack = []
        self.errors = []

    def handle_startendtag(self, tag: str, attrs) -> None:
        pass

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag.lower() not in VOID_TAGS:
            self.stack.append(tag.lower())

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in VOID_TAGS:
            return
        if not self.stack or self.stack.pop() != t:
            self.errors.append(f"mismatch:{t}")


class TestFlowDec5Migrator(unittest.TestCase):
    def test_01_veo_fast_migrates_to_veo_lite_5_credits(self) -> None:
        res = mig.migrate_spec({"shots": [{"shot_id": "s1", "model": "Veo 3.1 Fast", "duration_sec": 6, "number_of_outputs": 2}]})
        self.assertEqual((res["shots"][0]["model"], res["shots"][0]["model_credits"], res["shots"][0]["number_of_outputs"]), ("Veo 3.1 Lite", 5, 1))

    def test_02_veo_quality_migrates_to_omni_flash(self) -> None:
        res = mig.migrate_spec({"shots": [{"shot_id": "q1", "model": "Veo 3.1 Quality", "duration_sec": 8}]})
        self.assertEqual(res["shots"][0]["model"], "Gemini Omni Flash 1.2")

    def test_03_upscale_1080p_zero_credits_up_to_10s(self) -> None:
        res = mig.migrate_spec({"shots": [{"shot_id": "c8", "model": "Veo 3.1 Fast", "duration": "8s"}]})
        self.assertEqual(res["shots"][0]["flow_pipeline"]["upscale_1080p"]["extra_credits"], 0)

    def test_04_clips_over_10s_no_free_upscale(self) -> None:
        res = mig.migrate_spec({"shots": [{"shot_id": "l1", "model": "Veo 3.1 Fast", "duration_sec": 12.5}]})
        self.assertFalse(res["shots"][0]["flow_pipeline"]["upscale_1080p"]["eligible"])

    def test_05_clamps_num_outputs(self) -> None:
        res = mig.migrate_spec({"shots": [{"shot_id": "m1", "model": "Veo 3.1 Quality", "num_outputs": 4, "duration_sec": 5}]})
        self.assertEqual(res["shots"][0]["number_of_outputs"], 1)

    def test_06_continuity_chain(self) -> None:
        res = mig.migrate_spec({"shots": [{"shot_id": "a", "model": "Veo 3.1 Fast"}, {"shot_id": "b", "model": "Veo 3.1 Fast"}]})
        self.assertEqual(res["shots"][1]["continuity_chain"]["first_frame_source"], "prev_shot:a:saved_last_frame")

    def test_07_idempotency(self) -> None:
        first = mig.migrate_spec({"shots": [{"shot_id": "s1", "model": "Veo 3.1 Fast"}]})
        second = mig.migrate_spec(first)
        self.assertEqual(second["migration_report"]["migrated_legacy_shots"], 0)

    def test_08_strategy_overrides(self) -> None:
        res = mig.migrate_spec({"shots": [{"shot_id": "b", "model": "Veo 3.1 Quality"}]}, strategy="lite")
        self.assertEqual(res["shots"][0]["model"], "Veo 3.1 Lite")

    def test_09_cli_check_and_migrate(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            src, dst = Path(tmp) / "in.json", Path(tmp) / "out.json"
            src.write_text(json.dumps({"shots": [{"shot_id": "x1", "model": "Veo 3.1 Quality"}]}), encoding="utf-8")
            self.assertEqual(mig.main(["--check", str(src)]), 2)
            self.assertEqual(mig.main([str(src), "-o", str(dst)]), 0)
            self.assertEqual(mig.main(["--check", str(dst)]), 0)

    def test_10_all_html_pages_valid_and_zero_chr36(self) -> None:
        base = Path(__file__).resolve().parent
        for html_name in ("index.html", "ecommerce_demo.html", "about.html", "privacy.html", "terms.html"):
            txt = (base / html_name).read_text(encoding="utf-8")
            self.assertNotIn(chr(36), txt)
            p = TagBalanceParser()
            p.feed(txt)
            p.close()
            self.assertEqual((p.errors, p.stack), ([], []), f"HTML tag mismatch in {html_name}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
