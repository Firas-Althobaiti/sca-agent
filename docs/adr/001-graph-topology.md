# ADR-001 — Graph topology: supervisor + seven subgraphs

- **Status:** Accepted
- **Date:** 2026-11-22
- **Deciders:** Phase 0 architecture freeze

## Context

The agent must chain heterogeneous analyses (ingestion, inventory, supplier
exposure, risk scoring, proposal drafting) with a human-in-the-loop approval
step and a tightly isolated execution step (SI-1). Routing choices considered:

1. **Flat graph** — one graph of ~20 nodes with conditional edges between them.
2. **Supervisor + subgraphs** — one supervisor routes to seven subgraphs, each
   with a single entry/exit, all communicating through `SCAState`.

## Decision

Adopt **supervisor + seven subgraphs** (blueprint §3): `ingest`, `inventory`,
`supplier`, `risk`, `propose`, `approve`, `execute`. Routing logic lives only
in the supervisor; subgraphs are independently testable and independently
interruptible (the HITL gate in `approve` needs a clean interrupt boundary).

## Rejected alternative: flat graph

- Routing conditions would be duplicated across many edges and drift apart.
- The HITL interrupt boundary is blurred — a flat graph makes it easy to
  accidentally resume past the approval gate.
- Testing is all-or-nothing; a subgraph change forces whole-graph trace diffs
  (harder to satisfy CI-1 locally).
- Side-effect isolation (SI-1) is easier to audit when execution is one
  dedicated subgraph with one call site (`sca/nodes/execute.py`).

## Consequences

- Positive: clear single entry/exit per subgraph; clean `interrupt` for HITL;
  per-subgraph unit tests; SI-1 audit reduces to one file.
- Negative: supervisor routing table must be kept in sync with subgraph
  names (mitigated by the routing gold dataset + C-1 trace suites); slightly
  more boilerplate than a flat graph.
- Neutral: state passing is uniform because everything flows through `SCAState`.

## References

- `docs/blueprint.md` §3, §7, §8
- Invariants SI-1, C-1, CI-1 (README.md / AGENTS.md)
