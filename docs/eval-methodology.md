# Eval methodology

The evaluation harness is fully offline: mock backend fixtures, deterministic
rules, no LLM and no network.

- Gold datasets: `sca/eval/gold/{routing,hitl,sanctions,stockout}.jsonl` —
  one JSON object per line, UTF-8/LF, sorted by `scenario_id`, ≥50 records
  each, synthetic data only. The binding curation contract is
  `sca/eval/gold/README.md` (six keys per record: `scenario_id`, `input`,
  `expected`, `rationale`, `source`, `fetched_at`; gold is curated by hand,
  never auto-generated from agent output — rule 9).
- Metrics: `sca/eval/metrics.py` — `routing_accuracy`, `hitl_recall`,
  `hitl_precision`, `sanctions_recall`, `stockout_detection_f1`,
  `view_compression_ratio`, `idempotency_pass` (HITL Test C, hard gate).
- Run: `python -m sca.eval` (or `make eval`). Prints the metric table,
  writes `artifacts/eval_report.md`, exits 1 on any hard-fail miss.
- Targets live in `sca/eval/__main__.py::TARGETS`. `routing_accuracy` is
  report-only until Phase 5 replaces the supervisor stub with a real router.
- Trace structure (CI-1): `tests/e2e/test_trace_structure.py` compares the
  sorted set of node names per scenario against
  `tests/e2e/baselines/route_path.json` using a local callback handler — no
  LangSmith key required.
