"""The seven domain nodes (blueprint §3), each sharing `SCAState`.

Phase 6: ``build_*_subgraph()`` returns the plain async node function — the
compiled single-node subgraph wrappers were removed because each subgraph
boundary re-applied the S-2 ``operator.add`` reducers and multiplied the
append-only channels.
"""

from sca.graphs.subgraphs.ingest import build_ingest_subgraph, ingest_node
from sca.graphs.subgraphs.inventory import build_inventory_subgraph, inventory_node
from sca.graphs.subgraphs.logistics import build_logistics_subgraph, logistics_node
from sca.graphs.subgraphs.normalize import build_normalize_subgraph, normalize_node
from sca.graphs.subgraphs.plan import ACTION_TYPES, build_plan_subgraph, plan_node
from sca.graphs.subgraphs.risk import build_risk_subgraph, risk_node
from sca.graphs.subgraphs.supplier import build_supplier_subgraph, supplier_node

__all__ = [
    "ACTION_TYPES",
    "build_ingest_subgraph",
    "build_inventory_subgraph",
    "build_logistics_subgraph",
    "build_normalize_subgraph",
    "build_plan_subgraph",
    "build_risk_subgraph",
    "build_supplier_subgraph",
    "ingest_node",
    "inventory_node",
    "logistics_node",
    "normalize_node",
    "plan_node",
    "risk_node",
    "supplier_node",
]
