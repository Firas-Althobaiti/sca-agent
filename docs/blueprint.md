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
    thread_id: str  # run/thread id (checkpointing, tracing)
    shipment_id: str | None  # optional shipment in focus
    user_context: dict[str, Any]  # caller context; tenant at user_context["tenant_id"]
    supplier_df: dict[str, Any]  # S-1: orient="split"
    inventory_snapshot: dict[str, Any]  # S-1: orient="split" (ERP inventory)
    freight_quotes: list[dict[str, Any]]  # raw quote records (B-1 fetched_at)
    disruption_signals: Annotated[list[dict], operator.add]  # S-2
    data_freshness: dict[str, Any]  # per-source {source: {fetched_at, sla_met}} (B-1)
    risk_level: Literal["low", "medium", "high", "critical"]  # deterministic, risk subgraph
    pending_actions: Annotated[list[dict], operator.add]  # SI-1: proposals only
    approval_status: (
        Literal["pending", "approved", "rejected", "edited"] | None
    )  # ONE value, not a list
    executed_actions: Annotated[
        list[dict], operator.add
    ]  # written only by execute.py post-approval
    reasoning_view: NotRequired[dict[str, Any]]  # transient; S-4: summaries only
    next_node: NotRequired[str]  # supervisor routing decision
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

## 8.6 Deterministic guardrails

All guardrail decisions are pure functions in `sca/guardrails/rules.py` — no
LLM, no network (C-1: any change to this module reruns the routing + trace
suites):

- `check_safety_stock(snapshot, safety_days)` — True when any SKU's
  `days_of_cover` (`(on_hand + in_transit - committed) / daily_demand`, `inf`
  when demand is 0) is below `SCA_SAFETY_STOCK_DAYS` (default 21).
- `check_supplier_concentration(supplier_df, threshold)` — True when any
  supplier's `share` >= `SCA_SUPPLIER_CONCENTRATION_THRESHOLD` (default 0.40);
  an empty frame is not a violation.
- `check_data_staleness(freshness, sla_minutes)` — True when data is older
  than `SCA_DATA_STALENESS_SLA_MINUTES` (default 15); unknown fails safe.
- `compute_risk_level(signals)` — `critical` if any severity >= 0.9 or the
  score >= 2.0; `high` if >= 1.2; `medium` if >= 0.5; otherwise `low`.

## 8.7 HITL trigger policy

`sca/guardrails/hitl.py::should_interrupt` decides, fail-safe, whether the
latest proposal (`pending_actions[-1]`, Phase 1 option B) must pause: a
side-effecting `action_type` (`switch_supplier` / `create_purchase_order` /
`adjust_safety_stock`), `confidence` below `SCA_HITL_CONFIDENCE_FLOOR`
(default 0.75), a supplier-concentration violation, or `risk_level ==
"critical"`. `sca/nodes/hitl_gate.py` calls `interrupt(payload)`; the
operator resumes with `{"status": "approved" | "rejected" | "edited",
"edits": ...}`. `sca/nodes/execute.py` is the only side-effect call site
(SI-1, ADR-002) and is idempotent per `sha256(thread_id +
canonical_json(action))`; rejections are audited without touching the
side-effect tool.

## 8.8 Checkpoint durability

`sca/config.py::get_checkpointer(settings)` is async on purpose (the async
savers bind to the running event loop) and calls `await saver.setup()`:
`sqlite` (default) -> `AsyncSqliteSaver` over an aiosqlite connection at
`SCA_CHECKPOINT_SQLITE_PATH`; `postgres` -> `AsyncPostgresSaver` over
`DATABASE_URL` with `psycopg.rows.dict_row`. `MemorySaver` is used only in
tests and in the eval harness — eval does not test durability; the
dedicated tests are `tests/integration/test_checkpointer_sqlite.py` (real
file, two saver connections) and `tests/integration/test_checkpointer_postgres.py`
(skipped without `DATABASE_URL`, exercised by the CI `test` job).

## 8.9 Backend abstraction (ADR-003)

Nodes never call HTTP directly; they use a `DataBackend` protocol
(`sca/clients/base.py`) obtained via `sca.clients.get_backend(settings)`:
`SCA_BACKEND=mock` -> `MockBackend` over the static JSON fixtures in
`sca/clients/fixtures/`; `live` -> `LiveBackend` composing the HTTP clients
(`sca/clients/erp.py`, `freight.py`, `sanctions.py`, risk). Every read-only
record carries `fetched_at` (B-1).

## 8.10 Evaluation harness

`sca/eval/metrics.py` exposes seven metrics — `routing_accuracy`,
`hitl_recall`, `hitl_precision`, `sanctions_recall`, `stockout_detection_f1`,
`view_compression_ratio`, `idempotency_pass` (HITL Test C, hard gate) — plus
`load_cases`. Gold datasets live in `sca/eval/gold/` (`routing.jsonl`,
`hitl.jsonl`, `sanctions.jsonl`, `stockout.jsonl`), curated per the binding
rules in `sca/eval/gold/README.md` (≥50 records per dataset, six keys per
record, synthetic data only, never auto-generated from agent output).
`python -m sca.eval` (`make eval`) prints the metric table, writes
`artifacts/eval_report.md`, and exits 1 on any hard-fail miss; targets are in
`sca/eval/__main__.py::TARGETS`. Since Phase 5 Step 0a the supervisor routes
the safe path through the pipeline (`plan` runs on every path), so
`routing_accuracy` is a hard-fail target (1.00).

## 8.11 Deployment posture

Phase 5 lands `docker/` (`Dockerfile` + `docker-compose.yml`) and
`k8s/helm/sca-agent/` (API + worker Deployments, ClusterIP Service, HPA on
`pending_runs_total`). No CPU-based HPA rule; workers set
`terminationGracePeriodSeconds >= 120` (M-1). Autonomy is progressive:
`full_hitl` now, calibrated automation later — never silent execution (SI-1).

## 8.12 Change control

The normative invariants — SI-1, S-1..S-4, C-1, M-1, B-1, CI-1 (index in §12)
— may only change through an ADR plus an explicit gate reopening; see
`docs/adr/` and the per-phase Decisions in `HANDOFF.md`.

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
