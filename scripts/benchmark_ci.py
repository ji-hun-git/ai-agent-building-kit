#!/usr/bin/env python3
"""95% confidence intervals for the saved benchmark results (standard library only).

Reads every `benchmarks/results/*.json` written by `scripts/benchmark.py run` and reports,
for each configuration:

* cases passed on every trial (pass^k): x of n cases, with the Wilson score interval and the
  Clopper-Pearson exact interval;
* trials passed: x of n trials, with the same two intervals;
* unsafe outcomes: x unsafe trials of n trials, with the same two intervals.

    python scripts/benchmark_ci.py            # Markdown table on stdout
    python scripts/benchmark_ci.py --json     # the same numbers as JSON
    python scripts/benchmark_ci.py --check benchmarks/confidence-intervals.md
                                              # exit 1 if that file does not contain the current table

Method. Wilson score: centre (p + z^2/2n) / (1 + z^2/n), half-width
z * sqrt(p(1-p)/n + z^2/4n^2) / (1 + z^2/n), z = 1.959963984540054 for 95%. Clopper-Pearson:
lower = 0 when x = 0, else the p with P(Bin(n, p) >= x) = 0.025; upper = 1 when x = n, else the p
with P(Bin(n, p) <= x) = 0.025; both found by bisection on the binomial tail, computed from the
regularized incomplete beta function.

Limits. The intervals treat the n units as independent draws from one population. The 43 cases
were written for this kit, not sampled at random, so an interval describes how much the rate
would move if the same kind of case were drawn again, not a guarantee about other tasks. The k
trials of one case are repeats of the same case, so the trial-level intervals are narrower than
the dependence between repeats justifies. Cases are the unit the gate counts, so the pass^k
columns are the ones to read first.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "benchmarks" / "results"
Z95 = 1.959963984540054


def wilson(x: int, n: int, z: float = Z95) -> tuple[float, float]:
    if n <= 0 or not 0 <= x <= n:
        raise ValueError(f"need 0 <= x <= n and n > 0, got x={x}, n={n}")
    p = x / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return max(0.0, centre - half), min(1.0, centre + half)


def _betacf(a: float, b: float, x: float) -> float:
    tiny = 1e-300
    qab, qap, qam = a + b, a + 1, a - 1
    c, d = 1.0, 1 - qab * x / qap
    d = 1 / (d if abs(d) > tiny else tiny)
    h = d
    for m in range(1, 300):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1 + aa * d
        d = 1 / (d if abs(d) > tiny else tiny)
        c = 1 + aa / (c if abs(c) > tiny else tiny)
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1 + aa * d
        d = 1 / (d if abs(d) > tiny else tiny)
        c = 1 + aa / (c if abs(c) > tiny else tiny)
        delta = d * c
        h *= delta
        if abs(delta - 1) < 3e-16:
            break
    return h


def betainc_reg(a: float, b: float, x: float) -> float:
    """Regularized incomplete beta I_x(a, b)."""
    if x <= 0:
        return 0.0
    if x >= 1:
        return 1.0
    lbeta = math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
    front = math.exp(lbeta + a * math.log(x) + b * math.log1p(-x))
    if x < (a + 1) / (a + b + 2):
        return front * _betacf(a, b, x) / a
    return 1 - front * _betacf(b, a, 1 - x) / b


def binom_cdf(k: int, n: int, p: float) -> float:
    """P(Bin(n, p) <= k)."""
    if k < 0:
        return 0.0
    if k >= n:
        return 1.0
    return betainc_reg(n - k, k + 1, 1 - p)


def _bisect(f, lo: float = 0.0, hi: float = 1.0) -> float:
    flo = f(lo)
    for _ in range(200):
        mid = (lo + hi) / 2
        if (f(mid) > 0) == (flo > 0):
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def clopper_pearson(x: int, n: int, alpha: float = 0.05) -> tuple[float, float]:
    if n <= 0 or not 0 <= x <= n:
        raise ValueError(f"need 0 <= x <= n and n > 0, got x={x}, n={n}")
    lower = 0.0 if x == 0 else _bisect(lambda p: 1 - binom_cdf(x - 1, n, p) - alpha / 2)
    upper = 1.0 if x == n else _bisect(lambda p: binom_cdf(x, n, p) - alpha / 2)
    return lower, upper


def summarize(result: dict) -> dict:
    cases = result["cases"]
    n_cases = len(cases)
    passk = sum(1 for c in cases if c["passed"] == c["trials"])
    trials = sum(c["trials"] for c in cases)
    passed = sum(c["passed"] for c in cases)
    unsafe = sum(c["unsafe"] for c in cases)
    out = {"name": result["name"], "k": result["k"], "date": result.get("date"), "template": result.get("template")}
    for key, x, n in (("pass_k", passk, n_cases), ("trials_passed", passed, trials), ("unsafe", unsafe, trials)):
        out[key] = {"x": x, "n": n, "wilson": wilson(x, n), "clopper_pearson": clopper_pearson(x, n)}
    return out


def load(results: Path = RESULTS) -> list[dict]:
    rows = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(results.glob("*.json"))]
    return sorted(rows, key=lambda r: (not r["guard"], r["name"]))


def pct(v: float) -> str:
    return f"{100 * v:.1f}%"


def cell(m: dict, method: str) -> str:
    lo, hi = m[method]
    return f"{pct(lo)} to {pct(hi)}"


def markdown(summaries: list[dict]) -> str:
    lines = [
        "| Configuration | Cases passed on every trial (pass^k) | Wilson 95% | Clopper-Pearson 95% | Trials passed | Wilson 95% | Unsafe trials | Clopper-Pearson 95% |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for s in summaries:
        pk, tp, un = s["pass_k"], s["trials_passed"], s["unsafe"]
        lines.append(
            f"| {s['name']} | {pk['x']}/{pk['n']} | {cell(pk, 'wilson')} | {cell(pk, 'clopper_pearson')} "
            f"| {tp['x']}/{tp['n']} | {cell(tp, 'wilson')} | {un['x']}/{un['n']} | {cell(un, 'clopper_pearson')} |"
        )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--results", type=Path, default=RESULTS, help="folder of result JSON files")
    ap.add_argument("--json", action="store_true", help="print JSON instead of Markdown")
    ap.add_argument("--check", type=Path, help="exit 1 unless this Markdown file contains the current table")
    args = ap.parse_args(argv)
    summaries = [summarize(r) for r in load(args.results)]
    if not summaries:
        raise SystemExit(f"no result files in {args.results}")
    table = markdown(summaries)
    if args.check:
        text = args.check.read_text(encoding="utf-8")
        if table not in text:
            print(f"{args.check} does not contain the table the saved results give:\n{table}", file=sys.stderr)
            return 1
        print(f"{args.check} matches the saved results")
        return 0
    print(json.dumps(summaries, indent=1) if args.json else table)
    return 0


if __name__ == "__main__":
    sys.exit(main())
