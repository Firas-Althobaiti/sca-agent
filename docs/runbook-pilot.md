# Pilot runbook — sca-agent

Operational guide for running sca-agent in the pilot environment (Helm chart
in `k8s/helm/sca-agent/`, image from `docker/Dockerfile`). The agent **proposes
but never autonomously executes** side effects — every replenishment,
supplier-switch, and PO action waits behind the HITL gate (invariant SI-1,
`docs/adr/002-side-effect-isolation.md`).

## 1. Autonomy levels

| Level | Behavior | When |
|---|---|---|
| `full_hitl` | Every side-effect proposal interrupts at `hitl_gate`; a human approves / rejects / edits via `POST /approvals/{thread_id}/resume`. | **Default. Start here.** |
| `calibrated` | Side-effects below the confidence floor (`SCA_HITL_CONFIDENCE_FLOOR`, default 0.75) still interrupt; above the floor they auto-approve with a full audit trail in `executed_actions`. | Only after the promotion criteria in §2 are met. |

Start every pilot at `full_hitl`. Never enable silent execution (SI-1).

## 2. Promotion criteria to `calibrated`

All of the following must hold before moving off `full_hitl`:

1. **≥ 2 weeks of continuous `full_hitl` operation** in the pilot environment.
2. **HITL rejection rate ≤ 5%** over that window — queryable in LangSmith as
   feedback aggregated by `action_type` (traces carry `thread_id`,
   `shipment_id`, `supplier_id`, `risk_level` metadata).
3. **Business Reviewer sign-off** (recorded in the pilot review notes).
4. **No P0 incidents** in the window (see §4).

## 3. Rollback procedure

If the pilot misbehaves, roll back in this order:

1. `helm rollback sca-agent <revision>` — returns the API and worker
   Deployments to the previous known-good release.
2. Drain workers: `kubectl cordon` each worker node, then wait out the grace
   period (`terminationGracePeriodSeconds: 120`, M-1) so in-flight runs
   flush their checkpoints.
3. Verify `GET /approvals/pending` has **no orphaned threads** (every paused
   thread either resumed or was explicitly rejected).
4. Monitor the HPA metric (`pending_runs_total`, average value target 5) for
   15 minutes to confirm the queue is draining and replica count settles.

## 4. Incident response

- **Stale approvals**: when `/approvals/pending` shows threads older than
  **4 hours**, escalate through the tree:
  on-call supply-chain engineer → Business Reviewer → pilot owner.
  Each thread must be resumed (approve/reject/edit) or explicitly abandoned;
  never leave a thread paused indefinitely.
- **Disable auto-approval entirely** (if `calibrated` is active and
  misbehaving): set `AUTONOMY_LEVEL=full_hitl` and rolling-restart
  (`kubectl rollout restart deployment <release>-api <release>-worker`).
  `full_hitl` means every side effect interrupts — nothing executes without a
  human decision.
- **Sanctions match on a live supplier**: any `SANCTIONS MATCH` in the run
  messages blocks the affected action; the entity-scoped screen
  (`sca/clients/mock.py::screen_sanctions` in mock; the live sanctions feed in
  production) matches on entity name regardless of country.

## 5. Quarterly drills

Run each drill quarterly and record the result:

1. **Graceful-shutdown rehearsal** — kill a worker mid-run (SIGTERM) with a
   thread paused at `hitl_gate`; verify the run resumes from the checkpoint in
   a new worker with the same idempotency key. Automated by
   `tests/integration/test_graceful_shutdown.py` (`make pilot-check`).
2. **Sanctioned-entity incident simulation** — inject a sanctioned entity into
   the supplier feed; verify the proposal is blocked at the gate and recorded
   verbatim.
3. **Stale-data block verification** — serve fixtures older than
   `SCA_DATA_STALENESS_SLA_MINUTES` (default 15); verify `data_freshness`
   flips `sla_met=false` and the run fails safe.
