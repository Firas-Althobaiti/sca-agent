"""SI-1 nodes: ``hitl_gate`` (human approval) and ``execute`` (side effects)."""

from sca.nodes.execute import canonical_json, compute_idempotency_key, deep_merge, execute_node
from sca.nodes.hitl_gate import hitl_gate_node

__all__ = [
    "canonical_json",
    "compute_idempotency_key",
    "deep_merge",
    "execute_node",
    "hitl_gate_node",
]
