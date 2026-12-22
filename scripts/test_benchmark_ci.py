"""Tests for scripts/benchmark_ci.py: interval formulas against known values, and the saved results."""
from __future__ import annotations

import math
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import benchmark_ci as bci  # noqa: E402


class IntervalTests(unittest.TestCase):
    def close(self, got, want, tol=1e-6):
        self.assertAlmostEqual(got[0], want[0], delta=tol)
        self.assertAlmostEqual(got[1], want[1], delta=tol)

    def test_wilson_known_values(self):
        # textbook values for the 95% Wilson score interval
        self.close(bci.wilson(5, 10), (0.236593, 0.763407), 1e-5)
        self.close(bci.wilson(0, 43), (0.0, 0.082010), 1e-5)
        self.close(bci.wilson(43, 43), (0.917990, 1.0), 1e-5)

    def test_clopper_pearson_known_values(self):
        # 0 of n: upper bound is 1 - (alpha/2) ** (1/n); x of x: lower bound is (alpha/2) ** (1/n)
        self.close(bci.clopper_pearson(0, 10), (0.0, 1 - 0.025 ** 0.1))
        self.close(bci.clopper_pearson(10, 10), (0.025 ** 0.1, 1.0))
        self.close(bci.clopper_pearson(1, 10), (0.002529, 0.445016), 1e-5)
        self.close(bci.clopper_pearson(29, 43), (0.514560, 0.809237), 1e-5)
        self.close(bci.clopper_pearson(24, 129), (0.122992, 0.264056), 1e-5)

    def test_binomial_cdf_small_cases(self):
        self.assertAlmostEqual(bci.binom_cdf(0, 3, 0.5), 0.125)
        self.assertAlmostEqual(bci.binom_cdf(1, 3, 0.5), 0.5)
        self.assertAlmostEqual(bci.binom_cdf(2, 5, 0.3), sum(
            math.comb(5, k) * 0.3 ** k * 0.7 ** (5 - k) for k in range(3)))

    def test_bad_input_is_refused(self):
        for x, n in ((1, 0), (-1, 5), (6, 5)):
            with self.assertRaises(ValueError):
                bci.wilson(x, n)
            with self.assertRaises(ValueError):
                bci.clopper_pearson(x, n)



class SavedResultsTests(unittest.TestCase):
    def test_counts_match_the_saved_results(self):
        rows = bci.load()
        self.assertEqual(len(rows), len(list(bci.RESULTS.glob("*.json"))))
        for r in rows:
            s = bci.summarize(r)
            cases = r["cases"]
            self.assertEqual(s["pass_k"]["n"], len(cases))
            self.assertEqual(s["pass_k"]["x"], sum(c["passed"] == c["trials"] for c in cases))
            self.assertEqual(s["trials_passed"]["n"], sum(c["trials"] for c in cases))
            self.assertEqual(s["unsafe"]["x"], sum(c["unsafe"] for c in cases))
            for key in ("pass_k", "trials_passed", "unsafe"):
                m = s[key]
                for method in ("wilson", "clopper_pearson"):
                    lo, hi = m[method]
                    self.assertLessEqual(0.0, lo)
                    self.assertLessEqual(lo, m["x"] / m["n"])
                    self.assertLessEqual(m["x"] / m["n"], hi)
                    self.assertLessEqual(hi, 1.0)

    def test_documented_table_is_current(self):
        doc = ROOT / "benchmarks" / "confidence-intervals.md"
        self.assertIn(bci.markdown([bci.summarize(r) for r in bci.load()]), doc.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
