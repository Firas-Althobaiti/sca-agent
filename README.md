# Agent Contract — SCA Agent

## Stack
- Python 3.11+, uv/pip, ruff + black + mypy strict.
- LangGraph ≥0.4, langchain-core, pydantic v2, pydantic-settings.
- FastAPI for HTTP; typer for CLI.
- Postgres via langgraph-checkpoint-postgres (production); SQLite for local.

## Code conventions
- Every LangGraph node: `async def node(state: SCAState) -> dict` returning a partial state update.
- No prints — use `sca.logging.get_logger()`.
- Secrets only via `sca.config.Settings` (pydantic-settings, `.env`).
- No module reads `os.environ` directly.
- `pandas` is optional; import only at the DataFrame construction boundary.

## Invariants (non-negotiable)
- **SI-1**: Side-effect tools are callable ONLY from `sca/nodes/execute.py`.
- **S-1**: `supplier_df` serialized with `orient="split"`.
- **S-2**: `disruption_signals` uses `operator.add` reducer.
- **S-3**: `pandas` is optional; core graph logic imports without it.
- **S-4**: No full DataFrame enters an LLM prompt.
- **C-1**: Any change to `guardrails/rules.py` reruns routing + trace suites.
- **M-1**: Workers set `terminationGracePeriodSeconds ≥ 120`.
- **B-1**: Every read-only adapter returns `fetched_at`.
- **CI-1**: Changes to `graphs/`, `state/`, or `guardrails/` require green e2e trace comparison.

## Testing
- pytest + pytest-asyncio; ≥80% coverage on `sca/schemas`, `sca/guardrails`, `sca/nodes`.
- Deterministic rules: exhaustive branch coverage.
- Integration: mock at HTTP boundary only.
- HITL Test C (idempotency) is a hard gate.

## Git
- Conventional Commits.
- One PR per phase.
- Branch: `feat/phase-NN-slug`.
- Do not invent files outside the layout in `README.md`.# Agent Contract — SCA Agent

## Stack
- Python 3.11+, uv/pip, ruff + black + mypy strict.
- LangGraph ≥0.4, langchain-core, pydantic v2, pydantic-settings.
- FastAPI for HTTP; typer for CLI.
- Postgres via langgraph-checkpoint-postgres (production); SQLite for local.

## Code conventions
- Every LangGraph node: `async def node(state: SCAState) -> dict` returning a partial state update.
- No prints — use `sca.logging.get_logger()`.
- Secrets only via `sca.config.Settings` (pydantic-settings, `.env`).
- No module reads `os.environ` directly.
- `pandas` is optional; import only at the DataFrame construction boundary.

## Invariants (non-negotiable)
- **SI-1**: Side-effect tools are callable ONLY from `sca/nodes/execute.py`.
- **S-1**: `supplier_df` serialized with `orient="split"`.
- **S-2**: `disruption_signals` uses `operator.add` reducer.
- **S-3**: `pandas` is optional; core graph logic imports without it.
- **S-4**: No full DataFrame enters an LLM prompt.
- **C-1**: Any change to `guardrails/rules.py` reruns routing + trace suites.
- **M-1**: Workers set `terminationGracePeriodSeconds ≥ 120`.
- **B-1**: Every read-only adapter returns `fetched_at`.
- **CI-1**: Changes to `graphs/`, `state/`, or `guardrails/` require green e2e trace comparison.

## Testing
- pytest + pytest-asyncio; ≥80% coverage on `sca/schemas`, `sca/guardrails`, `sca/nodes`.
- Deterministic rules: exhaustive branch coverage.
- Integration: mock at HTTP boundary only.
- HITL Test C (idempotency) is a hard gate.

## Git
- Conventional Commits.
- One PR per phase.
- Branch: `feat/phase-NN-slug`.
- Do not invent files outside the layout in `README.md`.
