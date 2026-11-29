"""Unit tests (10 tests) for zero-float Code 302 export & domestic B2B suite."""
import ast
from pathlib import Path
import unittest
import b2b_code302_and_domestic_suite as s


class TestB2BCode302(unittest.TestCase):
    def test_01_polar_tiers(self) -> None:
        p29, p59 = s.compute_export_code302("polar", 29), s.compute_export_code302("polar", 59)
        self.assertEqual((p29.payout_cents, p29.net_take_home_cents), (2_744, 2_662))
        self.assertEqual((p59.payout_cents, p59.net_take_home_cents), (5_624, 5_455))

    def test_02_upwork_10pct_tiers(self) -> None:
        res = [(r.payout_cents, r.net_take_home_cents) for r in (s.compute_export_code302("upwork", t) for t in (220, 349, 590))]
        self.assertEqual(res, [(19_800, 19_206), (31_410, 30_468), (53_100, 51_507)])

    def test_03_contra_0pct_tiers(self) -> None:
        rows = [s.compute_export_code302("contra", t) for t in (220, 349, 590)]
        self.assertEqual([(r.payout_cents, r.net_take_home_cents) for r in rows], [(22_000, 21_340), (34_900, 33_853), (59_000, 57_230)])

    def test_04_contra_vs_upwork_delta(self) -> None:
        for t in (220, 349, 590):
            c, u = s.compute_export_code302("contra", t), s.compute_export_code302("upwork", t)
            self.assertEqual(c.payout_cents - u.payout_cents, t * 10)

    def test_05_gvk_89_13_identities(self) -> None:
        for r in s.build_all_export_matrix(income_tax_bps=2_000):
            self.assertEqual(r.gvk_exempt_cents + r.taxable_base_cents, r.payout_cents)

    def test_06_domestic_20pct_vat_quotes(self) -> None:
        q = s.quote_domestic_b2b("OSB_60S_FABRIKA_FILMI")
        self.assertEqual((q.subtotal_kurus, q.vat_kurus, q.gross_total_kurus), (3_200_000, 640_000, 3_840_000))

    def test_07_domestic_revision_guard(self) -> None:
        ex_r = s.evaluate_domestic_revisions("LUKS_VILLA_YURUYUS_TURU", 3)
        self.assertEqual((ex_r.billable_extra_count, ex_r.extra_gross_kurus), (2, 720_000))

    def test_08_strict_int_guards(self) -> None:
        with self.assertRaises(TypeError):
            s.mul_bps_half_up(True, 1_000)

    def test_09_ast_zero_float_and_div(self) -> None:
        base = Path(__file__).resolve().parent
        for fn in ("b2b_code302_and_domestic_suite.py", "test_b2b_code302.py"):
            for node in ast.walk(ast.parse(base.joinpath(fn).read_text(encoding="utf-8"))):
                if isinstance(node, ast.Constant):
                    self.assertIn(type(node.value), (int, str, bool, type(None)))
                self.assertNotIsInstance(node, ast.Div)

    def test_10_kural3_zero_chr36(self) -> None:
        base, bad = Path(__file__).resolve().parent, chr(36)
        for fn in ("b2b_code302_and_domestic_suite.py", "test_b2b_code302.py"):
            self.assertEqual(base.joinpath(fn).read_text(encoding="utf-8").count(bad), 0)
        self.assertEqual(s.render_summary_report().count(bad), 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
