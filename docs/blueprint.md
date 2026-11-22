# SCA-Agent — Architectural Blueprint (normative)

- **Status:** Accepted — Phase 0 baseline (frozen)
- **Version:** 0.1.0 · **Date:** 2026-11-22
- **Authority:** This document is the normative reference for all later phases.
  Any change to topology, state schema, tool inventory, or invariants requires a
  new ADR in `docs/adr/` plus a blueprint version bump. The contributor-facing
  contract is in `AGENTS.md` / `README.md`; this blueprint binds the architecture.

## 1. Purpose and scope

sca-agent is a LangGraph-based supply-chain agent that:

1. ingests ERP, freight, and risk data through a backend abstraction (B-1, ADR-003);
2. analyzes inventory levels and supplier exposure;
3. assesses disruption risk from correlated signals;
4. **proposes** — but never autonomously executes — replenishment, supplier-switch,
   or purchase-order actions. Every side effect is gated behind human approval
   (SI-1, ADR-002).

Out of scope: autonomous execution, payment handling, and any LLM prompt that
contains a full DataFrame (S-4).

## 2. System context

```
ERP ─┐
     ├─► DataBackend (mock | live) ─► supervisor ─► inventory / supplier / risk
freight ─┤                                              │
risk ────┘                                              ▼
                                        propose ─► HITL gate (approve)
                                                        │ approved only
                                                        ▼
                                        sca/nodes/execute.py ─► ERP / PO systems
                                                        │
                                                        ▼
                                              execution_receipts (audit)
```

The agent sits between read-only ingestion and approval-gated execution. No
component other than `sca/nodes/execute.py` may cause an external side effect.

## 3. Graph topology (ADR-001)

One **supervisor** node routes to **seven subgraphs**, each with a single entry
and a single exit, all communicating exclusively through `SCAState`:

1. `ingest` — pulls ERP, freight, and risk data via the `DataBackend` and writes
   snapshots into state.
2. `inventory` — stockout / days-of-cover analysis over `inventory_df`.
3. `supplier` — exposure and concentration analysis over `supplier_df` (S-1).
4. `risk` — correlates `disruption_signals` into a scored `risk_assessment`.
5. `propose` — drafts replenishment / supplier-switch / PO proposals into
   `pending_actions` (append-only). **No side effects.**
6. `approve` — HITL gate: renders proposals to the human, records the decision
   in `approvals`, interrupts until resolved.
7. `execute` — `sca/nodes/execute.py`: runs **only approved** actions through
   the live backend and records `execution_receipts`.

The flat-graph alternative (one graph, ~20 nodes, conditional edges everywhere)
was rejected — see ADR-001.

## 4. Side-effect isolation (SI-1, ADR-002)

Normative pattern: **propose → gate → approve → execute**.

- **propose**: subgraph 5 appends proposal dicts to `pending_actions`.
- **gate**: `sca/guardrails/rules.py` validates proposals (sanctions screening,
  budget caps, concentration limits). Guardrail changes rerun routing + trace
  suites (C-1).
- **approve**: subgraph 6 records a human decision in `approvals[action_id]`.
- **execute**: only `sca/nodes/execute.py` may call side-effect tools, and only
  with a matching recorded approval. Execution results land in
  `execution_receipts` for audit.

## 5. Backend abstraction (B-1, ADR-003)

All external I/O goes through the `DataBackend` protocol (ADR-003 sketches the
interface). `SCA_BACKEND=mock` (default) serves deterministic seeded data
offline; `SCA_BACKEND=live` uses httpx + tenacity against real ERP / freight /
risk APIs. **Every read-only adapter returns `fetched_at` (B-1).** Nodes never
import httpx directly.

## 6. Tool inventory (frozen at Phase 0)

| Tool | Kind | Side effect |
|---|---|---|
| `fetch_inventory` | read-only | none; returns `fetched_at` (B-1) |
| `fetch_supplier_exposure` | read-only | none; returns `fetched_at` (B-1) |
| `fetch_freight_events` | read-only | none; returns `fetched_at` (B-1) |
| `fetch_risk_signals` | read-only | none; returns `fetched_at` (B-1) |
| `screen_sanctions` | read-only | none; returns verdict + `fetched_at` |
| `propose_replenishment` | proposal | none; appends to `pending_actions` |
| `propose_supplier_switch` | proposal | none; appends to `pending_actions` |
| `propose_purchase_order` | proposal | none; appends to `pending_actions` |
| `execute_action` | gated | **yes** — callable ONLY from `sca/nodes/execute.py` with a recorded approval (SI-1) |

## 7. Communication contract (C-1)

- Every node has the signature `async def node(state: SCAState) -> dict`,
  returning a **partial** state update; LangGraph merges it into `SCAState`.
- Routing happens only in the supervisor; subgraphs have one entry, one exit.
- `SCAState` is the sole inter-node channel — no module-level mutable state.
- Any change to `guardrails/rules.py` reruns the routing + trace suites (C-1).

## 8. State schema

### 8.1 Principles (S-1 … S-4)

- **S-1**: `supplier_df` is serialized with `orient="split"` (pandas split
  orientation) and stored as a plain dict.
- **S-2**: `disruption_signals` (and `messages`) use the `operator.add`
  reducer — append-only.
- **S-3**: `pandas` is optional; core graph logic imports without it. Therefore
  every `*_df` field is a plain `dict` (split-orient JSON), never a DataFrame.
- **S-4**: No full DataFrame enters an LLM prompt. `reasoning_view` carries only
  aggregates / summaries.

### 8.2 Reducer semantics

Fields annotated `Annotated[list, operator.add]` are concatenated on merge.
Nodes must return **new lists**; mutating existing state is forbidden. All
other fields are last-write-wins.

### 8.3 `SCAState` — normative definition

Implemented in `sca/schemas/state.py` (stdlib-only, per S-3). Field names are
canonical as of the Phase 2.5 reconciliation (see HANDOFF.md for the rename
map from the Phase 0 names):

```python
class SCAState(TypedDict, total=False):
    messages: Annotated[list, operator.add]
    thread_id: str                              # run/thread id (checkpointing, tracing)
    shipment_id: str | None                     # optional shipment in focus
    user_context: dict[str, Any]                # caller context; tenant at user_context["tenant_id"]
    supplier_df: dict[str, Any]                 # S-1: orient="split"
    inventory_snapshot: dict[str, Any]          # S-1: orient="split" (ERP inventory)
    freight_quotes: list[dict[str, Any]]        # raw quote records (B-1 fetched_at)
    disruption_signals: Annotated[list[dict], operator.add]      # S-2
    data_freshness: dict[str, Any]              # per-source {source: {fetched_at, sla_met}} (B-1)
    risk_level: Literal["low","medium","high","critical"]        # deterministic, risk subgraph
    pending_actions: Annotated[list[dict], operator.add]         # SI-1: proposals only
    approval_status: Literal["pending","approved","rejected","edited"] | None  # ONE value, not a list
    executed_actions: Annotated[list[dict], operator.add]        # written only by execute.py post-approval
    reasoning_view: NotRequired[dict[str, Any]]  # transient; S-4: summaries only
    next_node: NotRequired[str]                  # supervisor routing decision
```

| Field | Reducer | Notes |
|---|---|---|
| `messages` | `operator.add` | conversation / trace messages |
| `disruption_signals` | `operator.add` | S-2; appended by ingest + risk |
| `pending_actions` | `operator.add` | SI-1: proposals accumulate, never executed here |
| `executed_actions` | `operator.add` | audit trail written only after approval (ADR-002) |
| `reasoning_view` | last-write, `NotRequired` | transient per-node scratch; S-4: never a full DataFrame |
| `next_node` | last-write, `NotRequired` | supervisor routing decision; read by the conditional edges |
| all others | last-write | `total=False` ⇒ every node returns partial updates |

Clarification (Phase 2.5): `approval_status` is a **single** HITL decision for
the current pending action — one `Literal` value or `None` — not a per-action
map; per-action history lives in the `messages`/`executed_actions` audit
channels.

### 8.5 Action-selection semantics (added Phase 1 — decision: option B)

`pending_actions` stays plural: it is the frozen Phase 0 public symbol and the
append-only audit trail (SI-1). Downstream consumers (`hitl_gate`, `execute`)
select the latest proposal via `pending_actions[-1]`. No Phase 0 symbol was
renamed. See HANDOFF.md, Phase 1 / Decisions.

## 9. Observability, evaluation, and operations

- **Logging**: structlog; single-line JSON in production (`SCA_ENV=production`),
  console in development — `sca/logging.py`.
- **Tracing**: LangSmith (`LANGCHAIN_TRACING_V2`, `LANGCHAIN_PROJECT`).
- **Evaluation (M-1 gate context)**: four gold datasets — routing, HITL,
  sanctions, stockout — curated per `sca/eval/gold/README.md`; eval runs via
  `make eval`.
- **Operations**: workers set `terminationGracePeriodSeconds ≥ 120` (M-1).
- **CI gate**: changes to `graphs/`, `state/`, or `guardrails/` require a green
  e2e trace comparison (CI-1).

## 10. Configuration

All configuration via env vars documented in `.env.example`: `SCA_BACKEND`,
`SCA_CHECKPOINTER`, `SCA_LLM`, decision thresholds, `SCA_APPROVAL_REQUIRED`,
`SCA_ENV` / `SCA_LOG_LEVEL`, and LangSmith vars. Secrets are never hardcoded;
from the config phase onward they load only through `sca.config.Settings`.

## 11. Repository layout

Normative tree in `README.md` ("Repository layout"). Do not create files outside
it.

## 12. Invariant index

| ID | Invariant | Source |
|---|---|---|
| SI-1 | Side-effect tools are callable ONLY from `sca/nodes/execute.py`; pattern propose → gate → approve → execute | contract, ADR-002 |
| S-1 | `supplier_df` serialized with `orient="split"` | contract |
| S-2 | `disruption_signals` uses `operator.add` reducer | contract |
| S-3 | `pandas` is optional; core graph logic imports without it | contract |
| S-4 | No full DataFrame enters an LLM prompt | contract |
| C-1 | Any change to `guardrails/rules.py` reruns routing + trace suites | contract |
| M-1 | Workers set `terminationGracePeriodSeconds ≥ 120` | contract |
| B-1 | Every read-only adapter returns `fetched_at` | contract, ADR-003 |
| CI-1 | Changes to `graphs/`, `state/`, or `guardrails/` require green e2e trace comparison | contract |
