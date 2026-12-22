# Changelog

Notable changes to `ai-agent-building-kit`, grounded in the repository commit history.

## 2026-12-22

- Added an animated hero overview GIF (`docs/figures/hero.gif`) and a recorded CLI demo GIF (`docs/figures/demo.gif`) to `README.md` (#5, #6).
- Added a grader mutation audit and a failure taxonomy over the stored benchmark results (#4).
- Added 95% confidence intervals for the saved `pass^k` benchmark results (#3).

## 2026-11-25

- Hardened the guard, tool loop, and evaluation gate (#1).
- Fixed CI checks, SDK ports, installers, and documentation from the second review (#2).

## 2026-10-29 — `2026.10.29`

- Prepared the `2026.10.29` release.
- Red-teamed the example agents on flagship models and added a fifth guard checkpoint.
- Added a benchmark on real models, support and research examples, SDK ports, and a teaching path.
- Hardened money, key, and evaluation handling from live runs across three providers.

## 2026-10-28

- Ensured safety rules hold under `python -O` and idempotent writes execute once across restarts.
- Reported explicitly when model answers stop at the token limit.
