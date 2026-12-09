# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions follow
SemVer. The release tag (`git tag v1.0.0`) is cut by the release process,
not by the feature phase.

## [Unreleased]

## [1.0.1] — Pilot-readiness fixes (not yet tagged; tag cut by the release process)

### Fixed

- **Reducer double-application (pilot blocker)** — the seven domain stages
  were compiled single-node subgraphs sharing `SCAState`; every subgraph
  boundary re-applied the S-2 `operator.add` reducers, so one unseeded run
  produced 288 `disruption_signals` (fixtures have 3) and an inflated
  `risk_level`. `build_*_subgraph()` now returns the plain async node
  function and the top-level graph registers them directly; signal dedupe
  moved to ingest, the single writer of the `disruption_signals` channel.
  Regression: `tests/integration/test_reducer_no_double_application.py`.
- **Unauthenticated approvals (pilot blocker)** — `GET /approvals/pending` and
  `POST /approvals/{thread_id}/resume` now require a caller resolved by
  `sca/api/deps.py::get_current_approver` (OIDC bearer JWT via
  `SCA_OIDC_*` settings in non-development; `X-Dev-Approver: <email>:<role>`
  header in development only). Missing/invalid token → 401; role mismatch
  with the pending action's `required_role` → 403; `decided_by` is stamped
  from the token, never from the request body or `user_context`.
- **Reproducible image builds** — `uv.lock` committed; the `docker/Dockerfile`
  builder stage now installs pinned dependencies via `uv sync --frozen`.
  The CI `docker` job builds the image and smoke-tests `/health` on every
  push.
- **Checkpointer / idempotency pooling + reconnect** — Postgres now uses a
  process-wide shared pool (`sca/clients/checkpoint_pool.py`:
  `AsyncConnectionPool` min 2 / max 10 for the checkpointer, shared sync pool
  for the idempotency store — no more per-op connects). The pool re-opens
  broken connections on checkout, so a DB restart is survived without a
  process restart; transient `psycopg.OperationalError` is retried with
  exponential backoff (3 tries, 100ms→2s). Regression:
  `tests/integration/test_checkpointer_reconnect.py`.
- **`/health` probes DB connectivity** — runs `SELECT 1` through the saver
  (2s timeout) and reports `"db": "up"` / `"db": "down"`; HTTP 503 with
  `"status": "degraded"` when the DB is unreachable.
- **HPA disabled by default** — `autoscaling.enabled: false` in the Helm
  values: `pending_runs_total` is not yet emitted by the app, so a
  queue-depth HPA would never trigger. The worker queue, the real metric
  emitter, and re-enabling the HPA land in v1.1.0; until then scale workers
  manually (`kubectl scale`). The HPA template stays, gated by
  `autoscaling.enabled`.

### Tests

- `tests/integration/test_reducer_no_double_application.py` (would fail on
  v1.0.0), `tests/integration/test_approvals_auth.py` (401/403/role-scoping/
  decided_by-from-token).

## [1.0.0] — 2026-12-02

### Phases 0–4 summary

- **Phase 0–1** — scaffold, `SCAState` (blueprint §8.3), `Settings`
  (pydantic-settings; the only module reading env vars), structlog logging,
  deterministic guardrail rules (`sca/guardrails/rules.py`, C-1), top-level
  graph with supervisor + conditional edges, reasoning view builder (S-4).
- **Phase 2** — seven domain subgraphs (ingest, normalize, inventory,
  supplier, logistics, risk, plan) over the `DataBackend` abstraction
  (ADR-003; mock fixtures + live HTTP clients), B-1 `fetched_at` on every
  read-only record, SI-1: `plan` proposes only, never executes.
- **Phase 2.5** — state-field reconciliation to the canonical blueprint §8.3
  names (documented rename map in `HANDOFF.md`).
- **Phase 3** — HITL gate (`sca/nodes/hitl_gate.py`) + `execute`
  (`sca/nodes/execute.py`, the only side-effect call site, SI-1), idempotent
  side effects keyed by `sha256(thread_id + canonical_json(action))` over
  SQLite/Postgres, approvals API (`GET /approvals/pending`,
  `POST /approvals/{thread_id}/resume`), safety-stock escalation path with
  forced `risk_level="critical"`.
- **Phase 4** — offline eval harness (`python -m sca.eval`) over four gold
  datasets (`sca/eval/gold/`), seven metrics with hard-fail targets,
  LangSmith tracing metadata (`thread_id`, `shipment_id`, `supplier_id`,
  `risk_level`), CI matrix (py 3.11–3.13 × Postgres 16 service), mkdocs site.

### Phase 5 (this release)

- Supervisor routing fixed: the safe path now runs the full pipeline through
  `plan` (`routing_accuracy` is back to a hard-fail target of 1.00).
- Sanctions screening is country-agnostic (entity-scoped), matching real
  designation semantics.
- Containerization: multi-stage `docker/Dockerfile` (non-root `sca` user,
  `/health` HEALTHCHECK) + `docker-compose.yml` (Postgres 16 + agent).
- Helm chart `k8s/helm/sca-agent/`: API + worker Deployments, ClusterIP
  Service, ConfigMap/Secret, HPA on `pending_runs_total` (never CPU), worker
  `terminationGracePeriodSeconds: 120` (M-1).
- Graceful-shutdown HITL durability test
  (`tests/integration/test_graceful_shutdown.py`).
- Pilot runbook (`docs/runbook-pilot.md`): autonomy levels, promotion
  criteria, rollback, incident response, quarterly drills.

### Known limitations (carried to 1.1.0)

- Gold dual-review (`sca/eval/gold/README.md` rule 5) is deferred.
- `get_checkpointer` returns a live connection that callers must close; a
  context-manager pattern is planned for 1.1.0.
- The Postgres checkpointer test is CI-only (skipped locally without
  `DATABASE_URL`).
- `routing_accuracy` is now a hard-fail eval target (1.00) and sanctions
  matching is country-agnostic — both were Phase 4 documented limitations,
  now closed.
