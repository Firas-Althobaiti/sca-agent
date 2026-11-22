# ADR-002 — Side-effect isolation (invariant SI-1)

- **Status:** Accepted
- **Date:** 2026-11-22
- **Deciders:** Phase 0 architecture freeze

## Context

The agent proposes replenishment, supplier-switch, and purchase-order actions.
An LLM-driven graph must never be able to create a PO, switch a supplier, or
send anything on its own: a misrouted tool call is a real-world side effect.

## Decision

Record invariant **SI-1**: *side-effect tools are callable ONLY from
`sca/nodes/execute.py`.* The normative lifecycle is:

```
propose → gate → approve → execute
```

1. **propose** — the `propose` subgraph appends proposal dicts to
   `pending_actions` (append-only `operator.add` reducer). Proposal tools have
   no side effects.
2. **gate** — `sca/guardrails/rules.py` validates each proposal (sanctions
   screening, budget caps, concentration limits). Guardrail changes rerun the
   routing + trace suites (C-1).
3. **approve** — the `approve` subgraph interrupts for a human decision and
   records it in `approvals[action_id] = {decision, approver, timestamp}`.
   Idempotency of this step is HITL Test C, a hard gate.
4. **execute** — `sca/nodes/execute.py` is the only module that may call
   side-effect tools, and only for actions with a matching recorded approval
   (`SCA_APPROVAL_REQUIRED=true`). Results are appended to
   `execution_receipts` for audit.

## Rejected alternatives

- **Execution inside the propose node** — removes the auditable gap between
  "the model wants" and "the world changes"; rejected.
- **Tool-level permission flags** — enforcement scattered across tools; a single
  call-site (`sca/nodes/execute.py`) is auditable in one file; rejected.

## Consequences

- Positive: every side effect is preceded by a recorded human approval; audit
  trail via `execution_receipts` + LangSmith traces; static checks can grep for
  tool imports outside `sca/nodes/execute.py`.
- Negative: an extra graph hop (propose → approve → execute) and an interrupt
  round-trip in the HITL loop.

## References

- `docs/blueprint.md` §4, §6
- Invariants SI-1, C-1 (README.md / AGENTS.md); HITL Test C (testing contract)
