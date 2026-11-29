#!/usr/bin/env python3
"""Unit tests for Adobe Stock 125-Clip Generator & Auditor."""

import csv
from pathlib import Path
import tempfile
import unittest

import adobe_stock_125_catalog_generator as gen


class TestAdobeStock125Catalog(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.rows = gen.build_catalog()

    def test_01_total_125_and_5_verticals_balance(self) -> None:
        self.assertEqual(len(self.rows), 125)
        for slug, *_ in gen.VERTICALS:
            self.assertEqual(sum(slug in r["Filename"] for r in self.rows), 25)

    def test_02_unique_titles_under_190_chars(self) -> None:
        titles = [r["Title"] for r in self.rows]
        self.assertEqual(len(titles), len({t.lower() for t in titles}))
        self.assertTrue(all(10 <= len(t) <= 190 for t in titles))

    def test_03_keywords_under_49_and_unique_per_clip(self) -> None:
        for r in self.rows:
            kws = [k.strip() for k in r["Keywords"].split(",") if k.strip()]
            self.assertTrue(15 <= len(kws) <= 49)
            self.assertEqual(len(kws), len({k.lower() for k in kws}))

    def test_04_csv_persistence_and_kural3_zero_chr36(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            csv_path = Path(td) / "adobe_stock_125.csv"
            gen.write_catalog_csv(csv_path)
            with csv_path.open("r", encoding="utf-8", newline="") as fh:
                disk_rows = list(csv.DictReader(fh))
            self.assertEqual(len(disk_rows), 125)
            self.assertNotIn(chr(36), csv_path.read_text(encoding="utf-8"))

    def test_05_blocks_persons_trademarks_landmarks_and_limits(self) -> None:
        base = dict(self.rows[0])
        for patch in (
            {"Filename": "v1.mp4", "Title": "Factory directed by Wes Anderson"},
            {"Filename": "v2.mp4", "Title": "Cloud rack with Google hardware"},
            {"Filename": "v3.mp4", "Title": "Morning light at Eiffel Tower"},
            {"Filename": "v4.mp4", "Title": f"Budget {chr(36)}500 industrial clip"},
        ):
            with self.assertRaises(gen.ComplianceError):
                gen.validate_row({**base, **patch}, set(), set())

    def test_06_blocks_duplicate_titles(self) -> None:
        dup = [dict(self.rows[0]), {**self.rows[1], "Title": self.rows[0]["Title"]}]
        with self.assertRaises(gen.ComplianceError):
            gen.validate_catalog(dup, expected_count=None)


if __name__ == "__main__":
    unittest.main(verbosity=2)
