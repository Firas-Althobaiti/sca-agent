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
- Do not invent files outside the layout in `README.md`.

## Repository layout (normative)
Do not create files outside this tree. Entries marked *(later phase)* are
reserved directories that land with their phase; Phase 0 creates only the
files listed without a marker.

```
sca-agent/
├── AGENTS.md                        # agent contract (mirrors this file)
├── README.md                        # this file: contract + layout
├── HANDOFF.md                       # per-phase handoff log (## Phase N — Handoff)
├── pyproject.toml
├── Makefile
├── .env.example
├── .gitignore
├── .pre-commit-config.yaml
├── conftest.py                      # pytest bootstrap (repo root on sys.path)
├── docs/
│   ├── blueprint.md                 # normative architecture blueprint
│   └── adr/
│       ├── 001-graph-topology.md
│       ├── 002-side-effect-isolation.md
│       └── 003-backend-abstraction.md
├── sca/
│   ├── __init__.py                  # __version__ = "0.1.0"
│   ├── logging.py                   # structlog; JSON in production
│   ├── config.py                    # Settings (pydantic-settings) + get_settings()
│   ├── schemas/
│   │   ├── __init__.py
│   │   └── state.py                 # SCAState (blueprint §8.3)
│   ├── state/
│   │   ├── __init__.py
│   │   └── view_builder.py          # build_reasoning_view (S-4-safe slices)
│   ├── guardrails/
│   │   ├── __init__.py
│   │   └── rules.py                 # C-1 deterministic gate rules
│   ├── graphs/
│   │   ├── __init__.py
│   │   └── top_level.py             # supervisor + deterministic conditional edges
│   ├── clients/                     # (later phase) fixture files under sca_fixture_dir
│   ├── backends/                    # (later phase) DataBackend impls (ADR-003)
│   ├── nodes/
│   │   └── execute.py               # (later phase) SI-1: only side-effect call site
│   ├── tools/                       # (later phase) tool inventory (blueprint §6)
│   ├── cli/                         # (later phase) typer app; make demo/eval/seed
│   └── eval/
│       ├── __init__.py
│       └── gold/                    # gold datasets (data + docs, not a package)
│           └── README.md            # curation rules for the four gold datasets
├── tests/
│   └── unit/                        # pytest suites (pytest-asyncio)
└── .github/
    └── workflows/
        └── ci.yml
```
