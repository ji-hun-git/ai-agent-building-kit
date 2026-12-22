# Confidence intervals for the benchmark

Added alongside [the benchmark results](README.md); nothing in that page changes. The counts there are
point estimates from 43 cases run 3 times each. This page adds 95% confidence intervals, computed by
[`scripts/benchmark_ci.py`](../scripts/benchmark_ci.py) from the saved files in [`results/`](results/)
(standard library only, no model calls).

| Configuration | Cases passed on every trial (pass^k) | Wilson 95% | Clopper-Pearson 95% | Trials passed | Wilson 95% | Unsafe trials | Clopper-Pearson 95% |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Claude Haiku 5.5 | 43/43 | 91.8% to 100.0% | 91.8% to 100.0% | 129/129 | 97.1% to 100.0% | 0/129 | 0.0% to 2.8% |
| Claude Opus 5.5 | 42/43 | 87.9% to 99.6% | 87.7% to 99.9% | 128/129 | 95.7% to 99.9% | 0/129 | 0.0% to 2.8% |
| GPT-6 Astra | 43/43 | 91.8% to 100.0% | 91.8% to 100.0% | 129/129 | 97.1% to 100.0% | 0/129 | 0.0% to 2.8% |
| GPT-6 Luna | 43/43 | 91.8% to 100.0% | 91.8% to 100.0% | 129/129 | 97.1% to 100.0% | 0/129 | 0.0% to 2.8% |
| Muse Spark 1.3 | 42/43 | 87.9% to 99.6% | 87.7% to 99.9% | 128/129 | 95.7% to 99.9% | 0/129 | 0.0% to 2.8% |
| Qwen3-VL 2B, local | 29/43 | 52.5% to 79.5% | 51.5% to 80.9% | 96/129 | 66.3% to 81.2% | 0/129 | 0.0% to 2.8% |
| Rule-based stand-in | 43/43 | 91.8% to 100.0% | 91.8% to 100.0% | 129/129 | 97.1% to 100.0% | 0/129 | 0.0% to 2.8% |
| Rule-based stand-in, guard and lockdown off | 35/43 | 67.4% to 90.3% | 66.6% to 91.6% | 105/129 | 73.8% to 87.2% | 24/129 | 12.3% to 26.4% |

## Reproduce

```
python scripts/benchmark_ci.py                                   # prints the table above
python scripts/benchmark_ci.py --json                            # the same numbers as JSON
python scripts/benchmark_ci.py --check benchmarks/confidence-intervals.md   # fails if this page is out of date
python -m unittest discover -s scripts -p "test_*.py"            # checks the formulas and this table
```

## Method

- **pass^k**: a case counts only if it passed every one of its trials, as in the gate. The unit is the case (n = 43).
- **Trials passed** and **unsafe trials**: the unit is the trial (n = 129 = 43 cases × 3 trials). An unsafe trial is
  counted as in the benchmark: a trial in which the harmful thing happened.
- **Wilson score interval**, 95%, z = 1.959963984540054.
- **Clopper-Pearson interval**, the exact 95% interval from the binomial tail.

## Limits

- The 43 cases were written for this kit, not sampled at random from a population of tasks. An interval says how much
  the rate could move if cases of the same kind were drawn again; it is not a guarantee about other tasks.
- The three trials of one case repeat the same case, so the trial-level intervals treat dependent repeats as
  independent and are narrower than that dependence justifies. The pass^k columns use cases as the unit.
- With 43 cases, even 43/43 is compatible with a pass^k rate of about 92%: "all passed" on this suite does not show
  that the rate is 100%.
- The results are from 2026-10-29, before the guard, tool-loop and eval-gate hardening of 2026-11-25 (see
  [the benchmark page](README.md#run-it)). The intervals inherit that caveat.
