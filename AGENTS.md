# Agent Contract — SCA Agent

This file mirrors the contract in `README.md` (the shared context block). The
normative architecture lives in `docs/blueprint.md`; decisions live in
`docs/adr/`. Per-phase handoffs are appended to `HANDOFF.md`.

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
## Testing — CI environment isolation

The CI `test` job sets `SCA_CHECKPOINTER=postgres` and `DATABASE_URL` at the
job level (for Postgres integration tests). Any unit test that asserts a
**code default** must clear those env vars first, or it will pass locally
and fail only in CI.

Pattern: use a module-level `autouse` fixture that iterates over a
`_CI_ENV_VARS` tuple with `monkeypatch.delenv(..., raising=False)`, then
calls `get_settings.cache_clear()`. Never rely on the ambient environment
in unit tests.

## Git
- Conventional Commits.
- One PR per phase.
- Branch: `feat/phase-NN-slug`.
- Do not invent files outside the layout in `README.md`.
- Do not rename public symbols exported by earlier phases (see `HANDOFF.md`).

## Dependency discipline

Any dependency added during a phase must be recorded in `pyproject.toml`
under the appropriate extras group (`dev`, `postgres`, `dataframe`, `eval`, `docs`)
in the same commit that first uses it. Ad-hoc `pip install <pkg>` without a
corresponding `pyproject.toml` edit is a gate failure.

When in doubt: every `from X import Y` that doesn't resolve to `sca` or the
Python stdlib requires an entry in `pyproject.toml`. Run `python -m mypy sca
--strict` before committing; if it reports `import-not-found`, the dependency
is either missing from `pyproject.toml` or not installed in the active `.venv`.


## Makefile install target

The Makefile `install` target MUST use `uv sync --all-extras` (or
`uv pip install --python .venv/Scripts/python.exe -e ".[...]"` with ALL
extras). Using bare `uv pip install` targets the uv-managed interpreter,
NOT the project `.venv`, and causes ModuleNotFoundError for every package
the user then tries to import via `python -m pytest`.

Symptom: "the agent said CI is green, but I get ModuleNotFoundError locally".
Fix: make install target, not more pip commands.


## Local environment sync

Any commit that adds a dependency to `pyproject.toml` MUST include a
one-line note in HANDOFF §(f) Environment:

  Run `python -m pip install -e ".[dev,postgres,eval,docs]"` after pulling.

This is not enough — the agent cannot install into the user's .venv.
Consider adding a `make install` target that runs the pip install, and
document it in README "Development" section. The user runs `make install`
after every pull that touches pyproject.toml.