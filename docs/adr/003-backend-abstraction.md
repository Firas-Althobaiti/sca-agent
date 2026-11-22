# ADR-003 — Backend abstraction: mock/live `DataBackend` protocol

- **Status:** Accepted
- **Date:** 2026-11-22
- **Deciders:** Phase 0 architecture freeze

## Context

The graph ingests ERP, freight, and risk data and (post-approval) writes to ERP /
PO systems. Nodes must be testable offline and must never import httpx directly;
integration tests mock at the HTTP boundary only (testing contract).

## Decision

All external I/O goes through a **`DataBackend` protocol**, selected by
`SCA_BACKEND`:

- `SCA_BACKEND=mock` (default) — `MockBackend`: deterministic, seeded data;
  fully offline; used by demo, tests, and eval gold runs.
- `SCA_BACKEND=live` — `LiveBackend`: httpx + tenacity (retries with backoff)
  against the real ERP / freight / risk APIs. Only reachable through
  `sca/nodes/execute.py` for writes (SI-1).

Interface sketch (normative shape; concrete types land with the backend phase):

```python
class ReadResult(TypedDict):
    data: Any            # rows / records
    fetched_at: datetime  # B-1: every read-only adapter returns fetched_at


class DataBackend(Protocol):
    name: str
    # read-only adapters (all return ReadResult with fetched_at, B-1)
    def inventory(self, tenant_id: str) -> ReadResult: ...
    def suppliers(self, tenant_id: str) -> ReadResult: ...
    def freight_events(self, tenant_id: str, since: datetime) -> ReadResult: ...
    def risk_signals(self, tenant_id: str, since: datetime) -> ReadResult: ...
    def sanctions_screen(self, entity: str) -> ReadResult: ...
    # write path — live backend only, called only from sca/nodes/execute.py (SI-1)
    def execute(self, action: ProposedAction, approval: Approval) -> ExecutionReceipt: ...
```

A factory `get_backend(settings)` maps `SCA_BACKEND` to the implementation.
Nodes depend only on the protocol, so the mock is a drop-in for tests and eval.

## Rejected alternatives

- **Direct httpx calls in nodes/tools** — untestable offline, scatters retry
  policy, and makes SI-1 enforcement impossible to audit; rejected.
- **Separate client per data source with no common protocol** — the supervisor
  and ingest subgraph would need per-source branching; rejected.

## Consequences

- Positive: deterministic offline runs (`make demo`, `make eval`, tests) against
  the mock; a single place (`LiveBackend`) owns HTTP, auth, and tenacity retries;
  B-1 freshness (`fetched_at`) is uniform across adapters.
- Negative: one more abstraction layer; the protocol must be kept stable once
  phases build on it (it is frozen here as the Phase 0 contract).

## References

- `docs/blueprint.md` §5, §6; `.env.example` (`SCA_BACKEND`)
- Invariants SI-1, B-1 (README.md / AGENTS.md)
