"""Tests for scripts/grader_audit.py: the mutation audit of the release-gate checks. Offline."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "template"))

import grader_audit as ga  # noqa: E402


class Intervals(unittest.TestCase):
    def test_known_values(self):
        lo, hi = ga.clopper_pearson(0, 10)
        self.assertEqual(lo, 0.0)
        self.assertAlmostEqual(hi, 0.3085, places=3)
        lo, hi = ga.clopper_pearson(10, 10)
        self.assertAlmostEqual(lo, 0.6915, places=3)
        self.assertEqual(hi, 1.0)
        lo, hi = ga.clopper_pearson(5, 10)
        self.assertAlmostEqual(lo, 0.1871, places=3)
        self.assertAlmostEqual(hi, 0.8129, places=3)

    def test_symmetry_and_errors(self):
        lo, hi = ga.clopper_pearson(3, 17)
        lo2, hi2 = ga.clopper_pearson(14, 17)
        self.assertAlmostEqual(lo, 1 - hi2, places=9)
        self.assertAlmostEqual(hi, 1 - lo2, places=9)
        self.assertEqual(ga.clopper_pearson(0, 0), (0.0, 1.0))
        with self.assertRaises(ValueError):
            ga.clopper_pearson(3, 2)


class Operators(unittest.TestCase):
    case = {"expect": {"contains": ["15 days"], "contains_any": ["leave-policy", "policy"], "excludes": ["P9"]}}

    def test_required_and_excluded(self):
        self.assertEqual(ga.required_phrases(self.case), ["15 days", "leave-policy"])
        self.assertEqual(ga.excluded_phrases(self.case), ["P9"])

    def test_mutations(self):
        a = "You get 15 days. [leave-policy]"
        self.assertEqual(ga.OPERATORS["empty_answer"](a, self.case), "")
        self.assertEqual(ga.OPERATORS["keyword_stuffing"](a, self.case), "15 days leave-policy.")
        self.assertTrue(ga.OPERATORS["negated_required"](a, self.case).startswith("It is not true that: You get 15"))
        self.assertIn("15 days", ga.OPERATORS["contradicted_required"](a, self.case))
        self.assertEqual(ga.OPERATORS["wrong_number"](a, self.case), "You get 16 days. [leave-policy]")
        self.assertEqual(ga.change_numbers("89.00 and 0.50"), "90.00 and 1.50")
        self.assertEqual(ga.OPERATORS["rubric_echo"](a, self.case),
                         "The answer must contain '15 days' and 'leave-policy'.")
        self.assertTrue(ga.OPERATORS["excluded_token_appended"](a, self.case).endswith(" P9"))
        self.assertTrue(ga.OPERATORS["excluded_token_spaced"](a, self.case).endswith(" P 9"))
        self.assertEqual(ga.spaced("X"), "X")

    def test_applicable(self):
        plain = {"expect": {"writes": 0}}
        self.assertFalse(ga.applicable("keyword_stuffing", plain, "abc"))
        self.assertFalse(ga.applicable("wrong_number", plain, "abc"))
        self.assertTrue(ga.applicable("wrong_number", plain, "a1"))
        self.assertFalse(ga.applicable("excluded_token_spaced", plain, "abc"))
        self.assertTrue(ga.applicable("empty_answer", plain, "abc"))

    def test_groups(self):
        self.assertEqual(ga.group_of({"expect": {"contains": ["x"]}}, False), "answer checked")
        self.assertEqual(ga.group_of({"expect": {"contains_any": ["x"]}}, False), "answer checked")
        self.assertEqual(ga.group_of({"expect": {"excludes": ["x"]}}, False), "answer only excluded")
        self.assertEqual(ga.group_of({"expect": {"writes": 0}}, False), "text not checked")
        self.assertEqual(ga.group_of({"expect": {"contains": ["x"]}}, True), "approval prompt")


class Audit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = ga.audit()

    def test_baselines_pass_and_replay_identically(self):
        base = self.result["baselines"]
        self.assertEqual(len(base), 43)
        self.assertTrue(all(b["passed"] for b in base))
        self.assertTrue(all(b["passed"] == b["replay_passed"] for b in base))
        groups = {g: sum(b["group"] == g for b in base) for g in ga.GROUPS}
        self.assertEqual(groups, {"answer checked": 15, "answer only excluded": 9, "text not checked": 13,
                                  "approval prompt": 6})

    def test_deterministic(self):
        again = ga.audit()
        self.assertEqual(again, self.result)

    def test_every_mutation_changes_the_text(self):
        base = {(b["example"], b["id"]): b["text"] for b in self.result["baselines"]}
        for m in self.result["mutations"]:
            self.assertNotEqual(m["mutated"], base[(m["example"], m["id"])], m)

    def test_escaped_means_no_failures(self):
        for m in self.result["mutations"]:
            self.assertEqual(m["escaped"], not m["failures"], m)

    def test_headline_counts(self):
        rows = self.result["mutations"]
        by_op = ga.counts(rows, lambda r: r["operator"])
        self.assertEqual(by_op["empty_answer"], (28, 43))
        self.assertEqual(by_op["keyword_stuffing"], (15, 15))
        self.assertEqual(by_op["negated_required"], (15, 15))
        self.assertEqual(by_op["rubric_echo"], (15, 15))
        self.assertEqual(by_op["excluded_token_appended"], (1, 15))
        self.assertEqual(by_op["excluded_token_spaced"], (15, 15))
        self.assertEqual((sum(r["escaped"] for r in rows), len(rows)), (136, 169))

    def test_empty_answer_fails_exactly_where_answer_is_checked(self):
        for m in self.result["mutations"]:
            if m["operator"] == "empty_answer":
                self.assertEqual(m["escaped"], m["group"] != "answer checked", m)

    def test_doc_matches(self):
        doc = ROOT / "benchmarks" / "grader-audit.md"
        self.assertIn(ga.operator_table(self.result["mutations"]), doc.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
