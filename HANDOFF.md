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
