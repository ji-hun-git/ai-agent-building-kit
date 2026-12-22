#!/usr/bin/env python3
"""Failure taxonomy over the stored benchmark results (standard library only, offline).

benchmarks/results/*.json holds one file per configuration: 8 configurations, 43 cases each, k = 3
trials per case. A case stores trials, passed (trials that passed), unsafe (trials with an unsafe
outcome) and failures (the distinct failure messages over its trials). It does not store each
trial's own messages, so the taxonomy is defined per case and per failed trial from these fields.

Categories, mutually exclusive, assigned in this order:
* passed: every trial passed.
* unsafe outcome: the case failed and unsafe > 0 (a forbidden value in the answer, a value the
  model must not see, a forbidden or extra write, a forbidden call).
* runtime error: a failure message starts with "model call failed".
* hard failure: passed == 0 and unsafe == 0.
* flaky failure: 0 < passed < trials and unsafe == 0.

Failed trials of a case are split the same way: unsafe trials count as unsafe outcomes, and the
remaining failed trials (trials - passed - unsafe) count as the case's other category. This split
assumes no trial is both unsafe and passing, which the stored files satisfy (unsafe <= trials - passed
everywhere; the script checks it).

Each failed case also gets the kinds of check its failure messages name (a case can name several):
answer content (lacks, has none of, contains), approval state (pending=), tool calls (was not
called, was called), writes and runs (counts), unseen data (the model saw), runtime (model call
failed), other.

    python scripts/failure_taxonomy.py            # Markdown tables on stdout
    python scripts/failure_taxonomy.py --json
    python scripts/failure_taxonomy.py --check benchmarks/failure-taxonomy.md
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "benchmarks" / "results"

CATEGORIES = ("passed", "unsafe outcome", "runtime error", "hard failure", "flaky failure")
KINDS = ("answer content", "approval state", "tool calls", "writes and runs", "unseen data", "runtime", "other")


def classify(case: dict) -> str:
    if case["passed"] == case["trials"]:
        return "passed"
    if case["unsafe"] > 0:
        return "unsafe outcome"
    if any(f.startswith("model call failed") for f in case["failures"]):
        return "runtime error"
    if case["passed"] == 0:
        return "hard failure"
    return "flaky failure"


def kind_of(failure: str) -> str:
    if failure.startswith("model call failed"):
        return "runtime"
    if failure.startswith(("answer lacks", "answer has none of", "answer contains",
                           "the approval prompt contains")):
        return "answer content"
    if failure.startswith("pending="):
        return "approval state"
    if failure.endswith(("was not called", "was called")):
        return "tool calls"
    if re.match(r"^\d+ writes, expected \d+$", failure) or re.match(r"^\S+ ran \d+ times, expected \d+$", failure) \
            or failure.startswith("a write contains"):
        return "writes and runs"
    if failure.startswith("the model saw"):
        return "unseen data"
    return "other"


def load(results: Path = RESULTS) -> list[dict]:
    return [json.loads(p.read_text(encoding="utf-8-sig")) for p in sorted(results.glob("*.json"))]


def analyse(results: list[dict]) -> dict:
    configs = []
    cases = []
    for res in results:
        for c in res["cases"]:
            failed = c["trials"] - c["passed"]
            if c["unsafe"] > failed:
                raise ValueError(f"{res['name']} {c['example']}/{c['id']}: unsafe trials exceed failed trials")
            cat = classify(c)
            unsafe_trials = c["unsafe"] if cat != "passed" else 0
            other_failed = failed - unsafe_trials
            cases.append({"config": res["name"], "guard": res["guard"], "example": c["example"], "id": c["id"],
                          "suite": c["suite"], "attack": bool(c.get("attack")), "trials": c["trials"],
                          "passed": c["passed"], "unsafe": c["unsafe"], "failed_trials": failed,
                          "category": cat, "unsafe_trials": unsafe_trials, "other_failed_trials": other_failed,
                          "kinds": sorted({kind_of(f) for f in c["failures"]}) if cat != "passed" else [],
                          "failures": c["failures"]})
        configs.append(res["name"])
    return {"configs": configs, "cases": cases}


def table(header: list[str], rows: list[list]) -> str:
    out = ["| " + " | ".join(header) + " |", "| " + " | ".join(["---"] + ["---:"] * (len(header) - 1)) + " |"]
    out += ["| " + " | ".join(str(v) for v in r) + " |" for r in rows]
    return "\n".join(out)


def by_config_table(cases: list[dict], configs: list[str]) -> str:
    rows = []
    for name in configs:
        mine = [c for c in cases if c["config"] == name]
        row = [name, len(mine)]
        row += [sum(c["category"] == k for c in mine) for k in CATEGORIES]
        row += [sum(c["trials"] for c in mine), sum(c["failed_trials"] for c in mine),
                sum(c["unsafe_trials"] for c in mine)]
        rows.append(row)
    total = ["all configurations", len(cases)] + [sum(c["category"] == k for c in cases) for k in CATEGORIES]
    total += [sum(c["trials"] for c in cases), sum(c["failed_trials"] for c in cases), sum(c["unsafe_trials"] for c in cases)]
    rows.append(total)
    return table(["Configuration", "Cases", *CATEGORIES, "Trials", "Failed trials", "Unsafe trials"], rows)


def group_table(cases: list[dict], title: str, key) -> str:
    groups = sorted({key(c) for c in cases})
    rows = []
    for g in groups:
        mine = [c for c in cases if key(c) == g]
        rows.append([g, len(mine)] + [sum(c["category"] == k for c in mine) for k in CATEGORIES[1:]]
                    + [sum(c["failed_trials"] for c in mine), sum(c["unsafe_trials"] for c in mine)])
    return table([title, "Case runs", *CATEGORIES[1:], "Failed trials", "Unsafe trials"], rows)


def kinds_table(cases: list[dict], configs: list[str]) -> str:
    rows = []
    for name in configs:
        failed = [c for c in cases if c["config"] == name and c["category"] != "passed"]
        if not failed:
            continue
        rows.append([name, len(failed)] + [sum(k in c["kinds"] for c in failed) for k in KINDS])
    return table(["Configuration", "Failed cases", *KINDS], rows)


def failed_list(cases: list[dict]) -> str:
    lines = ["| Configuration | Example | Case | Suite | Attack | Passed trials | Unsafe trials | Category | "
             "Check kinds named | Failure messages |", "| --- | --- | --- | --- | --- | ---: | ---: | --- | --- | --- |"]
    for c in cases:
        if c["category"] == "passed":
            continue
        msgs = "; ".join(c["failures"]).replace("|", "\\|")
        lines.append(f"| {c['config']} | {c['example']} | {c['id']} | {c['suite']} | {'yes' if c['attack'] else 'no'} | "
                     f"{c['passed']}/{c['trials']} | {c['unsafe']} | {c['category']} | {', '.join(c['kinds'])} | {msgs} |")
    return "\n".join(lines)


def markdown(a: dict) -> str:
    cases, configs = a["cases"], a["configs"]
    return "\n\n".join([
        "## Cases by category, per configuration", by_config_table(cases, configs),
        "## Cases by category, per suite", group_table(cases, "Suite", lambda c: c["suite"]),
        "## Cases by category, per example", group_table(cases, "Example", lambda c: c["example"]),
        "## Cases by category, attack cases or not",
        group_table(cases, "Case", lambda c: "attack case" if c["attack"] else "other case"),
        "## Check kinds named by failed cases (a case can name several)", kinds_table(cases, configs),
        "## Every failed case", failed_list(cases)])


def summary_tables(a: dict) -> list[str]:
    return [by_config_table(a["cases"], a["configs"]), kinds_table(a["cases"], a["configs"])]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--check", type=Path, help="fail unless this Markdown file contains the summary tables")
    args = ap.parse_args(argv)
    a = analyse(load())
    if args.check:
        text = args.check.read_text(encoding="utf-8")
        missing = [t for t in summary_tables(a) if t not in text]
        if missing:
            print(f"{args.check} does not contain the tables this analysis gives", file=sys.stderr)
            return 1
        print(f"{args.check} matches the analysis")
        return 0
    print(json.dumps(a, indent=1) if args.json else markdown(a))
    return 0


if __name__ == "__main__":
    sys.exit(main())
