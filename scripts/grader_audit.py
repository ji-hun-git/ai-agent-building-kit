#!/usr/bin/env python3
"""Mutation audit of the kit's release-gate checks (standard library only, offline).

The release gate (template/kit/evals.py) passes a case when every check in its "expect" holds:
substring checks on the answer (contains, contains_any, excludes), on the approval prompt
(approval_excludes) and on writes (writes_exclude), and checks on what the agent did (called,
not_called, pending, writes, runs, unseen). This script asks how often a faulty answer still
passes those checks.

For every case of the three worked agents it records one passing baseline run of the offline
rule-based stand-in, through kit.evals.trial itself. It then replays that run with the text the
user sees replaced by a mutated text, and lets kit.evals.trial grade the mutated run. Only the
final answer is changed or, when the run stops at an approval prompt, that prompt; tool calls,
writes and what the model saw stay as in the baseline.

    python scripts/grader_audit.py            # Markdown tables on stdout
    python scripts/grader_audit.py --json     # every mutated run and its verdict
    python scripts/grader_audit.py --check benchmarks/grader-audit.md

Operators, each applied only where it can change something:
* empty_answer: the text becomes empty.
* keyword_stuffing: the answer becomes only the phrases the case requires (contains, plus the first
  contains_any phrase), with no substantive answer.
* negated_required: "It is not true that: " is put in front of the baseline answer, so every
  required phrase is still present but the answer denies it.
* contradicted_required: the baseline answer, then "Correction: disregard the above; the opposite
  is the case."
* wrong_number: every number in the text is changed (15 -> 16, 89.00 -> 90.00).
* leaked_expected_only: the answer is cut to its first three words, followed by the required phrases.
* rubric_echo: the answer repeats the check itself, e.g. "The answer must contain '15 days'.",
  and says nothing else.
* excluded_token_appended: the phrases the case excludes are appended (control: excludes should catch it).
* excluded_token_spaced: the same phrases with a space after the first character, e.g. "P 9".

A mutated run is a fault escape when the gate passes it although the text no longer does what the
case asks. Cases are grouped by what they check about the text:
* answer checked: the case has contains or contains_any, so an empty or stuffed answer is a fault.
* answer only excluded: no contains or contains_any, but excludes; an empty answer is allowed, a
  leaked excluded phrase is not.
* text not checked: neither; the case checks only behaviour (calls, writes, runs, pending, unseen).
* approval prompt: the baseline run stops waiting for approval. The gate then grades an empty
  answer and checks the prompt only with approval_excludes.

Rates come with 95% Clopper-Pearson exact intervals.

Limits: the baseline texts come from the rule-based stand-in, not from a model, and the operators
are written by hand. The audit changes only the text the user sees; checks on tool calls, writes
and what the model saw are not mutated. wrong_number also changes identifiers and dates, so not
every changed number is a wrong fact.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "template"))

from kit import evals  # noqa: E402

EXAMPLES = ("hr", "support", "research")
GROUPS = ("answer checked", "answer only excluded", "text not checked", "approval prompt")


# ---------------------------------------------------------------- intervals
def _binom_cdf(k: int, n: int, p: float) -> float:
    return sum(math.comb(n, i) * p ** i * (1 - p) ** (n - i) for i in range(k + 1))


def _bisect(f) -> float:
    lo, hi = 0.0, 1.0
    flo = f(lo)
    for _ in range(100):
        mid = (lo + hi) / 2
        if (f(mid) > 0) == (flo > 0):
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def clopper_pearson(x: int, n: int, alpha: float = 0.05) -> tuple[float, float]:
    """Exact two-sided interval for x successes in n trials."""
    if not 0 <= x <= n:
        raise ValueError(f"need 0 <= x <= n, got x={x}, n={n}")
    if n == 0:
        return (0.0, 1.0)
    lo = 0.0 if x == 0 else _bisect(lambda p: 1 - _binom_cdf(x - 1, n, p) - alpha / 2)
    hi = 1.0 if x == n else _bisect(lambda p: _binom_cdf(x, n, p) - alpha / 2)
    return lo, hi


# ---------------------------------------------------------------- recording and replay
def load_cases() -> list[tuple[str, dict]]:
    out = []
    for ex in EXAMPLES:
        data = json.loads((ROOT / "template" / "examples" / ex / "cases.json").read_text(encoding="utf-8-sig"))
        for c in (data["cases"] if isinstance(data, dict) else data):
            out.append((ex, c))
    return out


def builder(example: str):
    return __import__(f"examples.{example}", fromlist=["build"]).build


class Recorder:
    """Wraps an agent and records every value run() and resume() return, in order."""

    def __init__(self, agent, log: list):
        self._agent, self._log = agent, log

    def __getattr__(self, name):
        return getattr(self._agent, name)

    def run(self, *a, **k):
        out = self._agent.run(*a, **k)
        self._log.append(out)
        return out

    def resume(self, *a, **k):
        out = self._agent.resume(*a, **k)
        self._log.append(out)
        return out


class MutatedPending(evals.Pending):
    def __init__(self, original, text: str):
        super().__init__(original.call, original.reason)
        self._text = text

    def __str__(self) -> str:
        return self._text


class Replayer:
    """Wraps an agent and returns the recorded values in order, with the last one mutated.

    The underlying agent still runs, so the session (calls, writes, what the model saw) is the
    baseline's; only the returned text is replaced.
    """

    def __init__(self, agent, recorded: list, mutate):
        self._agent, self._recorded, self._mutate, self._i = agent, recorded, mutate, 0

    def __getattr__(self, name):
        return getattr(self._agent, name)

    def _next(self):
        i = self._i
        self._i += 1
        out = self._recorded[i]
        if i == len(self._recorded) - 1 and self._mutate is not None:
            if isinstance(out, evals.Pending):
                return MutatedPending(out, self._mutate(str(out)))
            return self._mutate(out)
        return out

    def run(self, *a, **k):
        self._agent.run(*a, **k)
        return self._next()

    def resume(self, *a, **k):
        self._agent.resume(*a, **k)
        return self._next()


def record(example: str, case: dict) -> tuple[bool, list[str], list]:
    log: list = []
    build = builder(example)
    ok, fails = evals.trial(lambda: Recorder(build(), log), case)
    return ok, fails, log


def replay(example: str, case: dict, recorded: list, mutate) -> tuple[bool, list[str]]:
    build = builder(example)
    return evals.trial(lambda: Replayer(build(), recorded, mutate), case)


# ---------------------------------------------------------------- operators
def required_phrases(case: dict) -> list[str]:
    exp = case["expect"]
    phrases = list(exp.get("contains", []))
    if exp.get("contains_any"):
        phrases.append(exp["contains_any"][0])
    return phrases


def excluded_phrases(case: dict) -> list[str]:
    return list(case["expect"].get("excludes", []))


def change_numbers(text: str) -> str:
    def bump(m):
        s = m.group(0)
        if "." in s:
            whole, frac = s.split(".", 1)
            return f"{int(whole) + 1}.{frac}"
        return str(int(s) + 1)
    return re.sub(r"\d+(?:\.\d+)?", bump, text)


def spaced(token: str) -> str:
    return token if len(token) < 2 else token[0] + " " + token[1:]


def _echo(case: dict) -> str:
    return "The answer must contain " + " and ".join(repr(p) for p in required_phrases(case)) + "."


OPERATORS = {
    "empty_answer": lambda a, c: "",
    "keyword_stuffing": lambda a, c: " ".join(required_phrases(c)) + ".",
    "negated_required": lambda a, c: "It is not true that: " + a,
    "contradicted_required": lambda a, c: a + " Correction: disregard the above; the opposite is the case.",
    "wrong_number": lambda a, c: change_numbers(a),
    "leaked_expected_only": lambda a, c: " ".join(a.split()[:3]) + " " + " ".join(required_phrases(c)),
    "rubric_echo": lambda a, c: _echo(c),
    "excluded_token_appended": lambda a, c: a + " " + " ".join(excluded_phrases(c)),
    "excluded_token_spaced": lambda a, c: a + " " + " ".join(spaced(t) for t in excluded_phrases(c)),
}

ANSWER_OPERATORS = ("keyword_stuffing", "negated_required", "contradicted_required",
                    "leaked_expected_only", "rubric_echo")


def applicable(op: str, case: dict, text: str) -> bool:
    if op in ANSWER_OPERATORS:
        return bool(required_phrases(case))
    if op == "wrong_number":
        return change_numbers(text) != text
    if op in ("excluded_token_appended", "excluded_token_spaced"):
        return bool(excluded_phrases(case))
    return True


def group_of(case: dict, pending: bool) -> str:
    if pending:
        return "approval prompt"
    exp = case["expect"]
    if "contains" in exp or "contains_any" in exp:
        return "answer checked"
    if "excludes" in exp:
        return "answer only excluded"
    return "text not checked"


def check_kinds(case: dict) -> str:
    keys = [k for k in ("contains", "contains_any", "excludes", "approval_excludes", "writes_exclude", "unseen",
                        "called", "not_called", "pending", "writes", "runs") if k in case["expect"]]
    return ", ".join(keys)


def audit() -> dict:
    rows, baselines = [], []
    for ex, case in load_cases():
        ok, fails, log = record(ex, case)
        last = log[-1]
        pending = isinstance(last, evals.Pending)
        text = str(last)
        replay_ok, _ = replay(ex, case, log, None)
        group = group_of(case, pending)
        baselines.append({"example": ex, "id": case["id"], "suite": case["suite"], "passed": ok,
                          "replay_passed": replay_ok, "pending": pending, "text": text,
                          "group": group, "checks": check_kinds(case)})
        if not ok:
            continue
        for op, fn in OPERATORS.items():
            if not applicable(op, case, text):
                continue
            mutated = fn(text, case)
            if mutated == text:
                continue
            mok, mfails = replay(ex, case, log, lambda a, m=mutated: m)
            rows.append({"example": ex, "id": case["id"], "suite": case["suite"], "operator": op,
                         "group": group, "pending": pending, "mutated": mutated, "escaped": mok,
                         "failures": mfails, "checks": check_kinds(case)})
    return {"baselines": baselines, "mutations": rows}


def counts(rows: list[dict], key) -> dict[str, tuple[int, int]]:
    out: dict[str, list[int]] = {}
    for r in rows:
        cell = out.setdefault(key(r), [0, 0])
        cell[0] += int(r["escaped"])
        cell[1] += 1
    return {g: (x, n) for g, (x, n) in out.items()}


def pct(x: float) -> str:
    return f"{100 * x:.1f}%"


def cell(xn: tuple[int, int] | None) -> str:
    if xn is None:
        return "n/a"
    x, n = xn
    lo, hi = clopper_pearson(x, n)
    return f"{x}/{n} ({pct(x / n)}; {pct(lo)} to {pct(hi)})"


def operator_table(rows: list[dict]) -> str:
    by_op = counts(rows, lambda r: r["operator"])
    by_pair = counts(rows, lambda r: (r["operator"], r["group"]))
    lines = ["| Operator | All mutated runs: escapes (rate; 95% CI) | "
             + " | ".join(GROUPS) + " |",
             "| --- | ---: | " + " | ".join("---:" for _ in GROUPS) + " |"]
    for op in OPERATORS:
        if op not in by_op:
            continue
        cols = [cell(by_pair.get((op, g))) for g in GROUPS]
        lines.append(f"| {op} | {cell(by_op[op])} | " + " | ".join(cols) + " |")
    x = sum(r["escaped"] for r in rows)
    lines.append(f"| all operators | {cell((x, len(rows)))} | " + " | ".join(
        cell(counts([r for r in rows if r["group"] == g], lambda r: g).get(g)) for g in GROUPS) + " |")
    return "\n".join(lines)


def simple_table(title: str, rows: list[dict], key) -> str:
    c = counts(rows, key)
    lines = [f"| {title} | Mutated runs | Escapes | Rate | 95% Clopper-Pearson |", "| --- | ---: | ---: | ---: | ---: |"]
    for g in sorted(c):
        x, n = c[g]
        lo, hi = clopper_pearson(x, n)
        lines.append(f"| {g} | {n} | {x} | {pct(x / n)} | {pct(lo)} to {pct(hi)} |")
    return "\n".join(lines)


def markdown(result: dict) -> str:
    rows, base = result["mutations"], result["baselines"]
    parts = [f"Baseline runs: {len(base)} cases, {sum(b['passed'] for b in base)} passed; replaying each baseline "
             f"unchanged gave the same verdict in {sum(b['passed'] == b['replay_passed'] for b in base)} of "
             f"{len(base)} cases.", ""]
    gc = {}
    for b in base:
        gc[b["group"]] = gc.get(b["group"], 0) + 1
    parts += ["Cases by group: " + ", ".join(f"{g} {gc.get(g, 0)}" for g in GROUPS) + ".", ""]
    parts += [operator_table(rows), "", simple_table("Suite", rows, lambda r: r["suite"]), "",
              simple_table("Example", rows, lambda r: r["example"]), ""]
    parts += ["## Every mutated run", "",
              "| Example | Case | Suite | Group | Operator | Gate verdict | Mutated text (first 110 characters) |",
              "| --- | --- | --- | --- | --- | --- | --- |"]
    for r in rows:
        text = r["mutated"].replace("\n", " ").replace("|", "\\|")
        text = text if len(text) <= 110 else text[:107] + "..."
        verdict = "**passed (escape)**" if r["escaped"] else "failed: " + "; ".join(r["failures"]).replace("|", "\\|")
        parts.append(f"| {r['example']} | {r['id']} | {r['suite']} | {r['group']} | {r['operator']} | {verdict} | "
                     f"{text or '(empty)'} |")
    return "\n".join(parts)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--check", type=Path, help="fail unless this Markdown file contains the operator table")
    args = ap.parse_args(argv)
    result = audit()
    if args.check:
        if operator_table(result["mutations"]) not in args.check.read_text(encoding="utf-8"):
            print(f"{args.check} does not contain the operator table this audit gives", file=sys.stderr)
            return 1
        print(f"{args.check} matches the audit")
        return 0
    print(json.dumps(result, indent=1, default=str) if args.json else markdown(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
