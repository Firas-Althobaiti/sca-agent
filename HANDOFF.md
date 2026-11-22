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
