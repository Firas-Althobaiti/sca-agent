# sca-agent

LangGraph supply-chain agent. It ingests ERP inventory, supplier, freight,
and risk-signal data, assesses disruption risk deterministically, and
**proposes** replenishment / supplier-switch / PO actions behind a human
approval gate — side effects are only ever executed from
`sca/nodes/execute.py` (invariant SI-1).

- [Quickstart](quickstart.md)
- [Architecture](architecture.md)
- [Normative blueprint](blueprint.md)
- [Eval methodology](eval-methodology.md)
- [Pilot runbook](runbook-pilot.md)
- ADRs under `docs/adr/` (see nav)
