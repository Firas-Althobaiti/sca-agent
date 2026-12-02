"""sca-agent: LangGraph-based supply-chain decision agent.

Ingests ERP, freight, and risk data; analyzes inventory and supplier exposure;
assesses disruption risk; and proposes — but never autonomously executes —
replenishment, supplier-switch, or purchase-order actions. Every side effect is
gated behind human approval (invariant SI-1, see docs/blueprint.md and
docs/adr/002-side-effect-isolation.md).
"""

__version__ = "1.0.0"

__all__ = ["__version__"]
