# HANDOFF — sca-agent

## Phase 0 — Handoff

### (a) Public symbols exported

- `sca.__version__ = "0.1.0"` (`sca/__init__.py`).
- `sca.schemas.state.SCAState` (re-exported from `sca.schemas`) — `TypedDict(total=False)`
  with fields: `run_id`, `tenant_id`, `messages`, `disruption_signals`, `inventory_df`,
  `supplier_df`, `freight_df`, `risk_assessment`, `pending_actions`, `approvals`,
  `execution_receipts`, `reasoning_view` (`NotRequired`, transient). Reducers:
  `messages`, `disruption_signals`, `pending_actions` are `Annotated[list, operator.add]`.
  Note: written as `Annotated[list[Any], operator.add]` because a bare `list` fails
  `mypy --strict` (`type-arg`); reducer semantics are identical.
- `sca.logging.configure_logging(*, level=None, json_logs=None)` and
  `sca.logging.get_logger(name=None)` — structlog; `JSONRenderer` when
  `SCA_ENV=production`, `ConsoleRenderer` in development.
- Normative docs: `docs/blueprint.md` (§8.3 = state schema; §12 invariant index:
  SI-1, S-1–S-4, C-1, M-1, B-1, CI-1), `docs/adr/001-graph-topology.md`,
  `docs/adr/002-side-effect-isolation.md`, `docs/adr/003-backend-abstraction.md`,
  `sca/eval/gold/README.md` (curation rules for routing / hitl / sanctions / stockout).
- Scaffold: `pyproject.toml`, `Makefile`, `.pre-commit-config.yaml`, `.env.example`,
  `.github/workflows/ci.yml` (skeleton), `conftest.py`, `.gitignore`.
- Tests: `tests/unit/test_state.py`, `tests/unit/test_logging.py`.

### (b) Known TODOs

- `README.md` contained the agent contract duplicated verbatim (old lines 37–73 =
  1–36); deduplicated in this phase and appended the normative "Repository layout"
  section. Invariant text unchanged.
- `sca/logging.py` reads `SCA_ENV` / `SCA_LOG_LEVEL` through one private `_env()`
  helper as a Phase-0 stand-in; it must move to `sca.config.Settings` when the config
  phase lands (contract: no module reads `os.environ` directly).
- `Makefile` targets `demo` / `eval` / `seed` / `docs-build` / `up` / `down` reference
  modules that land in later phases (`sca.cli`, mkdocs, docker compose);
  `pilot-check` works from Phase 0.
- No `make` binary in this Windows container — targets verified via the underlying
  commands directly (section d).
- `ruff` / `mypy` binaries are not on `PATH` in this container; invoked as
  `python3 -m ruff` / `python3 -m mypy` (ruff 0.17.5, mypy 2.4.1).
- `sca/config.py`, `sca/backends/`, `sca/guardrails/`, `sca/nodes/`, `sca/graphs/`,
  `sca/tools/`, `sca/cli/` are reserved in the README layout but intentionally not
  created yet.

### (c) Env vars added (documented in `.env.example`)

- `SCA_BACKEND` (`mock` default | `live`), `SCA_CHECKPOINTER` (`memory` | `sqlite` |
  `postgres`) plus commented `SCA_CHECKPOINT_SQLITE_PATH`, `SCA_CHECKPOINT_POSTGRES_DSN`.
- `SCA_LLM` (+ commented `SCA_LLM_API_KEY`).
- Thresholds: `SCA_STOCKOUT_DAYS_THRESHOLD`, `SCA_RISK_SCORE_THRESHOLD`,
  `SCA_EXPOSURE_CONCENTRATION_THRESHOLD`, `SCA_SANCTIONS_CLEARANCE_REQUIRED`.
- Safety: `SCA_APPROVAL_REQUIRED` (SI-1).
- Ops: `SCA_ENV`, `SCA_LOG_LEVEL`.
- LangSmith: `LANGCHAIN_TRACING_V2`, `LANGCHAIN_API_KEY`, `LANGCHAIN_PROJECT`.

### (d) Verification commands run and their output

Working directory `C:\Users\Firas\sca-agent`, Python 3.14.9:

- `python3 -c "from sca.schemas.state import SCAState"` → exit 0;
  `import OK: ['approvals', 'disruption_signals', 'execution_receipts', 'freight_df', 'inventory_df', 'messages', 'pending_actions', 'reasoning_view', 'risk_assessment', 'run_id', 'supplier_df', 'tenant_id']`
- `python3 -m ruff check .` → `All checks passed!` (exit 0)
- `python3 -m black --check .` → `All done! 8 files would be left unchanged.` (exit 0)
- `python3 -m mypy sca/schemas --strict` → `Success: no issues found in 2 source files` (exit 0)
- `python3 -m mypy sca --strict` → `Success: no issues found in 5 source files` (exit 0)
- `python3 -m pytest -q` → `9 passed, 17 warnings in 0.05s` (exit 0)
- `docs/blueprint.md` contains §8.3 and invariant tokens: SI-1 ×6, S-1 ×5, S-2 ×4,
  S-3 ×3, S-4 ×6, C-1 ×4, M-1 ×3, B-1 ×8, CI-1 ×2; `docs/adr/` contains
  001-graph-topology.md, 002-side-effect-isolation.md, 003-backend-abstraction.md.

## Phase 1 — Handoff

### Decisions

- **`pending_action` vs `pending_actions`: chose (B) — keep plural.** Instruction 3
  forbids renaming Phase 0 public symbols in `sca/schemas/state.py`, and the shipped
  Phase 0 blueprint (§8.3) defines the plural field — note the Phase 1 brief's
  reference to a "blueprint §8.5 singular `pending_action`" did not exist in the
  repo; §8.5 was added in this phase documenting that `hitl_gate`/`execute` select
  `pending_actions[-1]`. Blueprint §8.3/§8.5 updated accordingly.
- **`messages` reducer stays `operator.add`** (frozen in Phase 0, blueprint §8.3).
  The brief's "use the `add_messages` reducer already present in `SCAState`" does not
  match the shipped schema; stub nodes append plain message dicts, which
  `operator.add` merges correctly.
- **`SCAState.next_node: NotRequired[str]` added** (schema extension, not a rename):
  carries the supervisor stub's routing decision to the conditional edge.
- **Routing mechanism: conditional edges with a path map** (not `Command(goto=...)`),
  because the safety-stock guardrail must override the supervisor's own suggestion;
  documented in a code comment in `sca/graphs/top_level.py`.
- **`Settings` gained two fields beyond the brief's list** — `sca_env` ("development")
  and `sca_log_level` ("INFO") — so `sca/logging.py` can read them via
  `get_settings()` with zero `os.environ` reads outside `sca/config.py` and no
  behavior change (same defaults as before).

### (a) Public symbols exported

- `sca.config.Settings` (BaseSettings; all brief-listed fields + `sca_env`,
  `sca_log_level`; `model_config = SettingsConfigDict(env_file=".env", extra="ignore")`)
  and `sca.config.get_settings()` (`@lru_cache`).
- `sca.logging.configure_logging(*, level=None, json_logs=None)` — now resolves
  defaults from `get_settings()`; `_env()` removed. `sca.logging.get_logger(name=None)`.
- `sca.schemas.state.SCAState` — unchanged symbols; added `next_node: NotRequired[str]`.
- `sca.state.view_builder.build_reasoning_view(state, task_type)` (+ `TaskType`),
  re-exported from `sca.state`. S-4-safe slices only; no pandas import (S-3).
- `sca.guardrails.rules`: `check_safety_stock`, `check_supplier_concentration`,
  `check_data_staleness`, `compute_risk_level`, `split_rows`, `RiskLevel` — re-exported
  from `sca.guardrails`. All pure, fully type-annotated; `check_*` return True on
  violation (fail-safe).
- `sca.graphs.top_level`: `ingress`, `supervisor` (stub → `next_node="responder"`),
  `responder`, `risk_assessor`, `inventory_analyst`, `logistics_planner`,
  `route_after_supervisor`, `build_top_level_graph() -> CompiledStateGraph[SCAState]`;
  re-exported from `sca.graphs`.
- Tests: `tests/unit/test_config.py`, `test_rules.py`, `test_view_builder.py`,
  `test_routing.py` (C-1 routing assertion); `test_state.py` updated for `next_node`.

### (b) Known TODOs / deferred

- `sca/cli.py`, backend adapters (`sca/backends/`, `sca/clients/fixtures`), `sca/tools/`,
  `sca/nodes/execute.py` still not created; `make demo` / `eval` / `seed` / `up` / `down`
  / `docs-build` remain inactive until those phases land.
- Supervisor and specialist nodes are stubs (fixed `next_node`, canned messages); LLM
  wiring is intentionally deferred (`sca_llm="mock"`).
- Ingress uses inline mock snapshots; fixture-file loading under `sca_fixture_dir`
  lands with the backend phase.
- `SCA_APPROVAL_REQUIRED` in `.env.example` is documentation-only until the execute
  phase (Settings has `extra="ignore"`).
- Old Phase 0 threshold var names (`SCA_STOCKOUT_DAYS_THRESHOLD`,
  `SCA_RISK_SCORE_THRESHOLD`, `SCA_EXPOSURE_CONCENTRATION_THRESHOLD`,
  `SCA_SANCTIONS_CLEARANCE_REQUIRED`) were replaced in `.env.example` by the
  canonical `Settings` fields.

### (c) Env vars added / changed (all read only by `sca.config.Settings`)

- Added as Settings fields: `SCA_BACKEND` (mock|live), `SCA_CHECKPOINTER`
  (sqlite|postgres — `memory` removed per brief), `SCA_LLM` (mock|openai),
  `SCA_SAFETY_STOCK_DAYS`, `SCA_SUPPLIER_CONCENTRATION_THRESHOLD`,
  `SCA_DATA_STALENESS_SLA_MINUTES`, `SCA_HITL_CONFIDENCE_FLOOR`, `DATABASE_URL`,
  `OPENAI_API_KEY`, `LANGCHAIN_TRACING_V2`, `LANGSMITH_API_KEY`, `LANGCHAIN_PROJECT`,
  `SCA_FIXTURE_DIR`, `SCA_ARTIFACT_DIR`, `SCA_ENV`, `SCA_LOG_LEVEL`.
- Removed from `.env.example`: `SCA_CHECKPOINT_POSTGRES_DSN` (superseded by
  `DATABASE_URL`), `SCA_LLM_API_KEY` (superseded by `OPENAI_API_KEY`), and the four
  old threshold names above.

### (d) Gate verification

Working directory `C:\Users\Firas\sca-agent`, Python 3.14.9 (commands verbatim):

- `python3 -m pytest tests/unit -q` → `38 passed, 17 warnings in 0.66s` (exit 0)
- `python3 -m pytest tests/unit/test_routing.py -q` → `5 passed, 17 warnings in 0.42s`
  (includes the C-1 assertion: under-safety-stock SKU routes to `risk_assessor` even
  when the supervisor stub returns `responder`)
- `python3 -m mypy sca --strict` → `Success: no issues found in 12 source files` (exit 0)
- `python3 -m ruff check .` → `All checks passed!` (exit 0)
- `python3 -m black --check .` → `19 files would be left unchanged.` (exit 0)
- `grep -rn "os.environ" sca/ --include="*.py"` → matches only inside `sca/config.py`
  (docstring/comment); no code reads
- `grep -rn "^import pandas" sca/ --include="*.py"` → no matches (S-3)
- `grep -rn "type: ignore" sca/ --include="*.py"` → no matches

## Phase 2 — Handoff

### Decisions / mismatch resolution

- The Phase 2 brief's prerequisite assumed `pending_action` (singular, "Phase 1
  Option A"). The repo's recorded Phase 1 decision is **Option B** (plural
  `pending_actions`, consumers select `[-1]`), and the brief's own instruction 3
  forbids renaming Phase 1 symbols. The clarification prompt timed out
  unanswered, so this phase proceeds with the recorded decision: **`plan.py`
  appends the proposal to `pending_actions`**; the plan test asserts
  `pending_actions[-1]` has the six keys. Blueprint §8.5 unchanged.
- `inventory_snapshot`, `freight_quotes`, `data_freshness`, `risk_level` did not
  exist in `SCAState`; added as new optional fields (extension, no renames).
- `Settings` extended with `sca_erp_base_url`, `sca_freight_base_url`,
  `sca_freight_api_key`, `sca_sanctions_base_url`, `sca_risk_base_url` (all
  defaulted; only used when `sca_backend="live"`).
- `TaskType` extended with `"supplier"` (additive; existing literals unchanged).
- `check_safety_stock` now derives `days_of_cover` from
  `on_hand/in_transit/committed/daily_demand` when the column is absent
  (new public helpers `available_units`, `days_of_cover` in `rules.py`).
- `respx` added to dev deps and installed (0.23.1) for HTTP-boundary tests.

### Fixture set (`sca/clients/fixtures/`, every record carries `fetched_at`)

- `inventory.json` — 8 SKUs across WH-EAST/WH-WEST with
  `on_hand, in_transit, committed, daily_demand` (5 SKUs under the 21-day
  safety stock by the formula below).
- `suppliers.json` — 4 suppliers; Acme Supplies has share 0.55 (> 0.40
  threshold → concentration violation).
- `freight_quotes.json` — 3 quotes (SHA→LAX ×2, HAM→NYC) with `eta_days`,
  `eta_variance_days`.
- `risk_signals.json` — 3 signals, severities 0.7/0.6/0.4 (score 1.7 → `high`),
  each with `raw_excerpt`.
- `sanctions.json` — 2 cases: DELTA METALS/CN positive match (score 0.97),
  ACME SUPPLIES/US clear.

### `daily_demand` formula (documented in `subgraphs/inventory.py`)

`days_of_cover = (on_hand + in_transit - committed) / daily_demand`;
under safety stock iff `days_of_cover < settings.sca_safety_stock_days`
(default 21). `daily_demand` is read from the fixture record.

### Subgraph node names added to `top_level.py`

`ingest, normalize, inventory, supplier, logistics, risk, plan` (each the
compiled subgraph added directly as a node, sharing `SCAState`), plus the
Phase 1 nodes `supervisor`, `responder`, `risk_assessor` (forced-route leaf).
Flow: `START → ingest → supervisor → {risk_assessor | normalize → inventory →
supplier → logistics → risk → plan → responder → END}`. The Phase 1 `ingress`
stub remains an exported symbol but is no longer the entry node — the ingest
subgraph now populates `inventory_df`/`inventory_snapshot` before the
supervisor's safety-stock check runs.

### (a) Public symbols exported

- `sca.clients`: `DataBackend` (runtime-checkable Protocol, async methods,
  `fetched_at` on every record per B-1), `MockBackend`, `LiveBackend`,
  `get_backend(settings)` factory; `sca.clients.erp.ErpClient`,
  `sca.clients.freight.FreightClient`, `sca.clients.sanctions.SanctionsClient`.
- `sca.graphs.subgraphs`: `build_{ingest,normalize,inventory,supplier,logistics,risk,plan}_subgraph`
  + node functions + `ACTION_TYPES`; `normalize.slug`.
- `sca.guardrails.rules`: + `available_units`, `days_of_cover`.
- `sca.state.view_builder`: `TaskType` now includes `"supplier"`.
- `SCAState`: + `inventory_snapshot`, `freight_quotes`, `data_freshness`,
  `risk_level` (all optional; no renames).
- Tests: `tests/integration/test_{ingest,inventory,risk,plan}_subgraph.py`,
  `test_live_adapters.py` (respx at the HTTP boundary).

### (b) Known TODOs / deferred

- `sca/nodes/execute.py`, `sca/tools/`, `sca/cli/`, HITL gate, and the
  `demo`/`eval`/`seed` Makefile targets remain inactive (later phases).
- Supervisor is still the fixed stub (`next_node="responder"`); the pipeline
  branch is exercised by integration tests invoking subgraphs directly.
- Live risk-signals feed in `LiveBackend.fetch_risk_signals` uses
  `SCA_RISK_BASE_URL` (no dedicated client class yet); live adapters are only
  covered with respx-mocked HTTP, not against real APIs.
- Sanctions positives are recorded verbatim in `messages`; a dedicated
  structured state field lands with the HITL/plan phases.

### (c) Env vars added

- `SCA_ERP_BASE_URL`, `SCA_FREIGHT_BASE_URL`, `SCA_FREIGHT_API_KEY`,
  `SCA_SANCTIONS_BASE_URL`, `SCA_RISK_BASE_URL` (all in `.env.example`,
  read only by `sca.config.Settings`).

### (d) Gate verification

Working directory `C:\Users\Firas\sca-agent`, Python 3.14.9:

- `python3 -m pytest tests/unit tests/integration -q` → `49 passed, 17 warnings in 0.65s` (exit 0)
- `python3 -m mypy sca --strict` → `Success: no issues found in 27 source files` (exit 0)
- `python3 -m ruff check .` → `All checks passed!` (exit 0)
- `python3 -m black --check .` → `39 files would be left unchanged.` (exit 0)
- `grep -rn "execute_side_effect" sca/graphs/subgraphs/` → no matches (SI-1)
- `grep -rn "^import pandas" sca/ --include="*.py"` → no matches (S-3)
- `grep -rn "os.environ" sca/ --include="*.py"` → only `sca/config.py` comments
- `grep -rn "type: ignore" sca/ --include="*.py"` → no matches
- Graph smoke: `build_top_level_graph()` nodes =
  `ingest, inventory, logistics, normalize, plan, responder, risk, risk_assessor, supervisor, supplier`;
  forced path last message `risk_assessor: stub analysis`; default path last
  message `responder: summary (stub)`.

## Phase 2.5 — Reconciliation

Reconciliation commit (not a feature phase): `SCAState` field names aligned to
blueprint §8.3. This intentionally overrides the standing no-rename rule — the
brief explicitly deprecates the Phase 0 names. `docs/blueprint.md` §8.3 was
rewritten to the canonical set and now states that `approval_status` is a
single value, not a list.

### Rename map (old → new)

| Old (deprecated) | New (canonical §8.3) | Type change |
|---|---|---|
| `run_id` | `thread_id` | same (`str`) |
| `tenant_id` | `user_context["tenant_id"]` | field removed; nested in `user_context: dict[str, Any]` (new) |
| `inventory_df` | `inventory_snapshot` | now the split-orient **dict** (S-1); Phase 2's raw-record list folded into it with derived `days_of_cover`/`at_risk` columns |
| `freight_df` | `freight_quotes` | now the raw quote record **list** (B-1) |
| `risk_assessment` | `risk_level` | `dict` → `Literal["low","medium","high","critical"]` (aliases `RiskLevel`, `ApprovalStatus` exported from `sca.schemas.state`) |
| `approvals` | `approval_status` | `dict[str, dict]` → single `Literal["pending","approved","rejected","edited"] \| None` |
| `execution_receipts` | `executed_actions` | same; reducer `operator.add` kept |
| — | `shipment_id: str \| None` | added |
| `data_freshness` | kept, retyped | `list[dict]` → per-source `dict` keyed by source (`{source: {fetched_at, sla_met}}`) |

### Files touched

- `sca/schemas/state.py` — canonical schema; new `RiskLevel`/`ApprovalStatus` aliases.
- `sca/graphs/top_level.py` — `ingress` writes `thread_id`/`inventory_snapshot`/`freight_quotes`; `route_after_supervisor` reads `inventory_snapshot`; mock constants renamed (`MOCK_INVENTORY_SNAPSHOT`, `MOCK_FREIGHT_QUOTES` as record list).
- `sca/graphs/subgraphs/ingest.py` — tenant from `user_context`; `inventory_snapshot` split dict (only when absent, so seeded routing tests win); `data_freshness` dict.
- `sca/graphs/subgraphs/{normalize,inventory,plan}.py` — read/write `inventory_snapshot` as split dict via `split_rows`.
- `sca/graphs/subgraphs/risk.py` — `risk_assessment` write removed; only `risk_level`.
- `sca/state/view_builder.py` — inventory branch reads `inventory_snapshot`; risk branch exposes `recorded_risk_level` instead of the old assessment dict; logistics branch consumes the `freight_quotes` record list (lanes `ORIGIN->DEST`, delayed = `status` in {delayed, at_risk} or `eta_variance_days >= 3`).
- `docs/blueprint.md` — §8.3 rewritten to canonical fields + `approval_status` single-value clarification; §8.5 unchanged (Option B stands).
- `tests/` — `test_state.py` (frozen field set = 15 canonical fields, reducers incl. `executed_actions`), `test_routing.py`, `test_view_builder.py`, `test_{ingest,inventory,risk,plan}_subgraph.py` updated to new names/shapes.

### (a) Public symbols

- `sca.schemas.state`: `SCAState`, plus new `RiskLevel`, `ApprovalStatus` (in `__all__`).
- No public symbol from Phases 0–2 was deleted; six fields renamed per the map above (documented exception to the no-rename rule).

### (b) Known TODOs

- None new; all Phase 2 TODOs unchanged.

### (c) Env vars added

- None.

### (d) Verification commands and verbatim outputs (Python 3.14.9, `uv pip install --system -e ".[dev]"` run first: `+ sca-agent==0.1.0 (from file:///C:/Users/Firas/sca-agent)`, `respx 0.23.1` importable)

- `python3 -m pytest tests/unit tests/integration -q` → `49 passed, 17 warnings in 1.05s`
- `python3 -m mypy sca --strict` → `Success: no issues found in 27 source files`
- `python3 -m ruff check .` → `All checks passed!`
- `python3 -m black --check .` → `39 files would be left unchanged.`
- Acceptance grep `grep -rn "inventory_df\|freight_df\|risk_assessment\|execution_receipts\|\"approvals\"\|run_id" sca/ --include="*.py"` → **no matches** (exit 1)
- `python3 -c "from sca.schemas.state import SCAState; print(sorted(SCAState.__annotations__))"` → `['approval_status', 'data_freshness', 'disruption_signals', 'executed_actions', 'freight_quotes', 'inventory_snapshot', 'messages', 'next_node', 'pending_actions', 'reasoning_view', 'risk_level', 'shipment_id', 'supplier_df', 'thread_id', 'user_context']`

## Phase 3 — Handoff

### Step 0 — prerequisite fixes (verified green before Step 1)

- **0a routing fix (Flag 3)**: the `risk_assessor` leaf node is deleted from
  `sca/graphs/top_level.py` (and from `sca/graphs/__init__.py` exports). When
  `check_safety_stock` is True, `route_after_supervisor` now returns `"escalate"`
  → new node `safety_stock_escalation` sets `risk_level="critical"` (only if not
  already set) and continues into the full pipeline
  `normalize → inventory → supplier → logistics → risk → plan`. The risk
  subgraph never downgrades a forced `critical` (`risk.py`). `plan` then appends
  a proposal to `pending_actions` and sets `approval_status="pending"`.
  `tests/unit/test_routing.py` rewritten: asserts non-empty `pending_actions` at
  graph exit (paused at the HITL gate), `risk_level=="critical"`, node sequence
  contains `plan` before `responder` (across the interrupt + resume), and the
  old risk leaf symbol is absent from the compiled graph's nodes.
- **0b test gaps (Flag 2)**: added `tests/integration/test_normalize_subgraph.py`
  (upper-case SKU/supplier/region/lane slugs; `(source, severity,
  affected_regions)` dedupe preserving `raw_excerpt`), `test_supplier_subgraph.py`
  (Acme 0.55 share flagged `concentration VIOLATED` by
  `check_supplier_concentration`; DELTA METALS/CN `matched=True`, score 0.97,
  matched_entity recorded verbatim in `messages`), `test_logistics_subgraph.py`
  (3 freight quotes aggregate: `3 quotes, 2 delayed, avg eta variance 4.5d`,
  lanes `HAM->NYC`, `SHA->LAX`; ETA variance surfaced in `reasoning_view`).

### Decisions / deviations (recorded)

- **Blueprint sections**: `docs/blueprint.md` has no §8.6/§8.7 (it ends at §8.5);
  §8.3/§8.5 were the applicable sections.
- **`get_checkpointer` is `async`** (`sca/config.py`): the async savers bind to
  the running event loop at construction and all nodes are `async def`, so graphs
  are driven with `ainvoke`. It returns `AsyncSqliteSaver` (sqlite, at
  `SCA_CHECKPOINT_SQLITE_PATH`) or `AsyncPostgresSaver` (postgres, over
  `DATABASE_URL`) — both subclasses of `BaseCheckpointSaver[Any]`. The in-memory
  saver is deliberately not offered in `sca/` (tests only).
- **Wiring deviation**: the brief's edge list said `rejected → responder`, but
  `execute` must run on rejection too — SI-1 says `executed_actions` is written
  only by `sca/nodes/execute.py`, and Test D requires
  `executed_actions[-1]["status"]=="rejected"`. So `route_after_hitl` sends
  `approved`/`edited`/`rejected` all to `execute`, then `execute → responder`.
- **README layout**: extended with `sca/api/` (`app.py`, `routers/approvals.py`),
  `sca/nodes/{__init__,hitl_gate,execute}.py`, `sca/clients/side_effects.py` —
  the brief's CREATE block explicitly names `sca/api/routers/approvals.py`.
- **`SCAState` gained `current_action_edits: NotRequired[dict]`** (additive; no
  renames). `Settings` gained `sca_checkpoint_sqlite_path` and
  `sca_side_effect_sqlite_path` (additive). `.env.example` updated; `artifacts/`
  gitignored.
- **Dependencies** (recorded in `pyproject.toml` in this commit): `fastapi` +
  `langgraph-checkpoint-sqlite` in main deps, `uvicorn` in dev, new `postgres`
  extra (`langgraph-checkpoint-postgres`, `psycopg[binary]`). Installed with pip:
  fastapi 0.165.0, langgraph-checkpoint-postgres 3.2.1, psycopg 3.3.9
  (`psycopg[binary]` for libpq).
- **API checkpointer lifecycle**: `create_app(settings, checkpointer=None)` builds
  the saver inside the FastAPI **lifespan** via `await get_checkpointer(settings)`
  (single event loop shared with the graph); tests can pass their own saver.
  `sca.api.app:app` is the module-level ASGI app.

### Semantics (canonical, Phase 3)

- **`pending_actions[-1]` convention** (Phase 1 Option B, unchanged): `hitl_gate`
  and `execute` both select the latest proposal via `pending_actions[-1]`.
- **`executed_actions` semantics**: append-only audit written ONLY by
  `sca/nodes/execute.py`. Entry shape:
  `{action, status, result?, idempotency_key, decided_at, decided_by}` where
  `status ∈ {"executed", "rejected"}` (`result` only on execution).
  `approval_status` is the single HITL decision for the pending action;
  on `edited`, `hitl_gate` writes `current_action_edits` and `execute`
  deep-merges it into the action BEFORE computing the idempotency key.
- **Idempotency**: `idempotency_key = sha256(thread_id + canonical_json(action))`
  (`canonical_json` = sorted-keys compact JSON). `execute_side_effect` consults
  the idempotency store keyed by that key; a duplicate returns the prior result
  verbatim without re-executing, and `execute` does not append a second
  `executed_actions` entry for a known key. Store backend follows
  `SCA_CHECKPOINTER`: SQLite (`get_idempotency_store` →
  `SqliteIdempotencyStore` at `SCA_SIDE_EFFECT_SQLITE_PATH`) or Postgres
  (`PostgresIdempotencyStore` over `DATABASE_URL`).
- **HITL gate** (`sca/guardrails/hitl.py::should_interrupt`): interrupts if
  `action_type ∈ {switch_supplier, create_purchase_order, adjust_safety_stock}`
  OR `confidence < sca_hitl_confidence_floor` OR `not supplier_concentration_ok`
  OR `risk_level == "critical"`. Empty `pending_actions` → pass-through
  `approval_status="approved"`. Interrupt payload:
  `{proposed_action, reason, impact_scope, confidence, evidence_refs, required_role}`;
  resume via `Command(resume={"status": approved|rejected|edited, "edits"?})`.
- **Approvals API**: `GET /approvals/pending` scans the checkpointer
  (`alist(None)`, latest checkpoint per thread by `ts`) for threads with
  non-empty `pending_actions` and `approval_status ∈ {None, "pending"}` and
  returns `{thread_id, approval_status, proposed_action, interrupts}` (interrupt
  payloads read from the checkpoint's `__interrupt__` pending writes).
  `POST /approvals/{thread_id}/resume` with `{status, edits?}` resumes via
  `Command(resume=...)` and returns `{thread_id, approval_status, pending_actions,
  executed_actions}`.

### (a) Public symbols exported

- `sca.guardrails.hitl`: `should_interrupt`, `HITL_ACTION_TYPES` (re-exported from
  `sca.guardrails`).
- `sca.nodes`: `hitl_gate_node`, `execute_node`, `deep_merge`, `canonical_json`,
  `compute_idempotency_key`.
- `sca.clients.side_effects`: `execute_side_effect`, `get_idempotency_store`,
  `IdempotencyStore`, `SqliteIdempotencyStore`, `PostgresIdempotencyStore`.
- `sca.config`: `get_checkpointer` (async) + new Settings fields.
- `sca.graphs.top_level`: `safety_stock_escalation`, `route_after_hitl`,
  `build_top_level_graph(checkpointer=None)` (risk leaf symbol removed);
  re-exported from `sca.graphs`.
- `sca.api`: `create_app`, module-level `app`; `sca.api.routers.approvals.router`.
- `sca.schemas.state`: `SCAState` + `current_action_edits`.
- Tests: `tests/unit/test_hitl_rules.py`, rewritten `test_routing.py`, updated
  `test_state.py`, `tests/integration/test_{normalize,supplier,logistics}_subgraph.py`,
  `test_hitl_flow.py`, `test_approvals_router.py`.

### (b) Known TODOs / deferred

- `_perform_side_effect` simulates the ERP/OMS write (deterministic
  `EXEC-<key>` reference); real HTTP side-effect calls land with the live
  backend wiring.
- `get_checkpointer` postgres path is import- and unit-level only here (no live
  Postgres in this environment); the sqlite path is exercised end-to-end via the
  approvals router test.
- The Phase 2 latent reducer accumulation (append-only `disruption_signals`
  re-appended by `normalize` in a full pipeline run) is unchanged — out of scope
  for this phase.

### (c) Env vars added

- `SCA_CHECKPOINT_SQLITE_PATH` (default `artifacts/checkpoints.sqlite3`),
  `SCA_SIDE_EFFECT_SQLITE_PATH` (default `artifacts/side_effects.sqlite3`);
  `DATABASE_URL` is now actually consumed when `SCA_CHECKPOINTER=postgres`.

### (d) Gate verification (working dir `C:\Users\Firas\sca-agent`, Python 3.14.9)

- `python3 -m pytest tests/unit tests/integration -q` → `78 passed, 17 warnings in 2.26s`
- Phase 3 suites verbose: `34 passed` — incl. Test A
  `test_A_switch_supplier_at_0_9_interrupts_on_action_type PASSED`, Test B
  `test_B_edited_resume_applies_edits_before_execution PASSED`, Test C
  `test_C_duplicate_resume_executes_exactly_once PASSED` (2 `execute_side_effect`
  calls, same key, prior result returned, 1 underlying effect, 1
  `executed_actions` entry), Test D
  `test_D_rejection_records_without_side_effect PASSED` (side-effect spy never
  called, `executed_actions[-1]["status"]=="rejected"`); approvals router:
  paused thread in `GET /approvals/pending`, resume clears it, state moves to
  `approved`/`rejected` — all PASSED.
- Pre-requisite assertion: `test_safety_stock_breach_produces_pending_action_and_plan_before_responder`
  PASSED — safety-stock breach yields non-empty `pending_actions` at graph exit
  with `plan` before `responder` in the node sequence.
- `python3 -m mypy sca --strict` → `Success: no issues found in 36 source files`
- `python3 -m ruff check .` → `All checks passed!`
- `python3 -m black --check .` → `54 files would be left unchanged.`
- Acceptance greps over `sca/**/*.py`: in-memory saver token → none; old risk
  leaf token → none (Flag 3); `execute_side_effect` in `sca/graphs/subgraphs/` →
  none (SI-1); `^import pandas` → none (S-3); `os.environ` outside
  `sca/config.py` → none; `type: ignore` → none.
