# Architecture

`START -> ingest -> supervisor -> {safety_stock_escalation -> normalize |
normalize | responder} -> inventory -> supplier -> logistics -> risk -> plan
-> hitl_gate -> {execute | responder} -> responder -> END`

- The seven domain subgraphs in `sca/graphs/subgraphs/` share `SCAState` and
  are added directly as nodes.
- Routing is decided by deterministic conditional-edge functions
  (`route_after_supervisor`, `route_after_hitl` in `sca/graphs/top_level.py`);
  a safety-stock breach **overrides** the supervisor stub and forces the full
  pipeline so `plan` always proposes an action on that path.
- `plan` only proposes (SI-1). `hitl_gate` interrupts when
  `sca/guardrails/hitl.py::should_interrupt` says so; `execute` is the only
  side-effect call site and is idempotent per
  `sha256(thread_id + canonical_json(action))`.
- All state travels in `SCAState` (`sca/schemas/state.py`, blueprint §8.3);
  tabular fields are split-orient dicts (S-1), never DataFrames (S-3), and no
  full DataFrame enters an LLM prompt (S-4).

See [blueprint.md](blueprint.md) for the normative spec and the invariant
index (SI-1, S-1..S-4, C-1, M-1, B-1, CI-1).
