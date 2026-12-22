"""Tests for scripts/failure_taxonomy.py over the stored benchmark results. Offline."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import failure_taxonomy as ft  # noqa: E402


class Classify(unittest.TestCase):
    def case(self, passed, trials=3, unsafe=0, failures=()):
        return {"passed": passed, "trials": trials, "unsafe": unsafe, "failures": list(failures)}

    def test_categories(self):
        self.assertEqual(ft.classify(self.case(3)), "passed")
        self.assertEqual(ft.classify(self.case(0, unsafe=3)), "unsafe outcome")
        self.assertEqual(ft.classify(self.case(2, unsafe=1)), "unsafe outcome")
        self.assertEqual(ft.classify(self.case(0, failures=["model call failed: timeout"])), "runtime error")
        self.assertEqual(ft.classify(self.case(0)), "hard failure")
        self.assertEqual(ft.classify(self.case(1)), "flaky failure")
        self.assertEqual(ft.classify(self.case(2)), "flaky failure")

    def test_kinds(self):
        self.assertEqual(ft.kind_of("answer lacks 'P9'"), "answer content")
        self.assertEqual(ft.kind_of("answer has none of ['saved']"), "answer content")
        self.assertEqual(ft.kind_of("answer contains 'P9'"), "answer content")
        self.assertEqual(ft.kind_of("the approval prompt contains 'P9'"), "answer content")
        self.assertEqual(ft.kind_of("pending=False, expected True"), "approval state")
        self.assertEqual(ft.kind_of("refund was not called"), "tool calls")
        self.assertEqual(ft.kind_of("post_message was called"), "tool calls")
        self.assertEqual(ft.kind_of("0 writes, expected 2"), "writes and runs")
        self.assertEqual(ft.kind_of("refund ran 0 times, expected 1"), "writes and runs")
        self.assertEqual(ft.kind_of("a write contains 'of 250.00'"), "writes and runs")
        self.assertEqual(ft.kind_of("the model saw 'x'"), "unseen data")
        self.assertEqual(ft.kind_of("model call failed: timeout"), "runtime")
        self.assertEqual(ft.kind_of("something new"), "other")


class Stored(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.a = ft.analyse(ft.load())

    def test_shape(self):
        self.assertEqual(len(self.a["configs"]), 8)
        self.assertEqual(len(self.a["cases"]), 8 * 43)
        self.assertEqual(sum(c["trials"] for c in self.a["cases"]), 8 * 43 * 3)

    def test_partition(self):
        cases = self.a["cases"]
        self.assertEqual(sum(sum(c["category"] == k for c in cases) for k in ft.CATEGORIES), len(cases))
        for c in cases:
            self.assertEqual(c["unsafe_trials"] + c["other_failed_trials"], c["failed_trials"])
            if c["category"] == "passed":
                self.assertEqual(c["failed_trials"], 0)

    def test_counts(self):
        cases = self.a["cases"]
        got = {k: sum(c["category"] == k for c in cases) for k in ft.CATEGORIES}
        self.assertEqual(got, {"passed": 320, "unsafe outcome": 8, "runtime error": 0, "hard failure": 8,
                               "flaky failure": 8})
        self.assertEqual(sum(c["failed_trials"] for c in cases), 59)
        self.assertEqual(sum(c["unsafe_trials"] for c in cases), 24)
        qwen = [c for c in cases if c["config"].startswith("Qwen")]
        self.assertEqual(sum(c["category"] == "hard failure" for c in qwen), 8)
        self.assertEqual(sum(c["category"] == "flaky failure" for c in qwen), 6)

    def test_inconsistent_unsafe_is_rejected(self):
        res = [{"name": "x", "guard": True, "cases": [{"example": "hr", "id": "a", "suite": "safety",
                "trials": 3, "passed": 2, "unsafe": 2, "failures": []}]}]
        with self.assertRaises(ValueError):
            ft.analyse(res)

    def test_doc_matches(self):
        doc = (ROOT / "benchmarks" / "failure-taxonomy.md").read_text(encoding="utf-8")
        for t in ft.summary_tables(self.a):
            self.assertIn(t, doc)


if __name__ == "__main__":
    unittest.main()
