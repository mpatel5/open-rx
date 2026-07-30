"""Export knowledge graph structures for Cytoscape / D3 visualization."""

from __future__ import annotations

import re


def _slug(label: str) -> str:
    token = re.sub(r"[^a-z0-9]+", "_", (label or "").lower()).strip("_")
    return token or "node"


def export_knowledge_graph(
    global_graph: dict | None,
    *,
    recommendations: list[dict] | None = None,
) -> dict:
    """Convert branching graph + recommendations into nodes/edges with weights."""
    graph = global_graph or {}
    nodes: list[dict] = []
    edges: list[dict] = []
    node_index: dict[str, str] = {}

    def ensure_node(label: str, *, node_type: str, weight: float = 1.0) -> str:
        key = _slug(label)
        if key not in node_index:
            node_id = f"node_{len(node_index)}_{key}"
            node_index[key] = node_id
            nodes.append({
                "id": node_id,
                "label": label,
                "type": node_type,
                "weight": weight,
            })
        return node_index[key]

    ensure_node("Patient", node_type="patient", weight=2.0)
    for branch in graph.get("branches") or []:
        hub = branch.get("hub") or "Clinical factor"
        hub_id = ensure_node(hub, node_type="clinical_factor", weight=1.5)
        ensure_node("Patient", node_type="patient")
        edges.append({
            "id": f"edge_patient_{hub_id}",
            "source": node_index[_slug("Patient")],
            "target": hub_id,
            "label": "has",
            "weight": 1.0,
        })
        for path in branch.get("paths") or []:
            prior_id = hub_id
            for step in path:
                step_id = ensure_node(step, node_type="clinical_step", weight=1.0)
                edges.append({
                    "id": f"edge_{prior_id}_{step_id}",
                    "source": prior_id,
                    "target": step_id,
                    "label": "leads to",
                    "weight": 1.0,
                })
                prior_id = step_id

    for rec in recommendations or []:
        rec_id = rec.get("id") or "REC"
        label = rec.get("title") or rec_id
        node_id = ensure_node(f"{rec_id}: {label}", node_type="recommendation", weight=1.8)
        med = rec.get("medication_token") or _slug(rec.get("medication") or "")
        if med:
            med_id = ensure_node(_title_med(rec.get("medication") or med), node_type="medication", weight=1.2)
            edges.append({
                "id": f"edge_{med_id}_{node_id}",
                "source": med_id,
                "target": node_id,
                "label": rec.get("action", {}).get("verb", "change").lower(),
                "weight": 1.2,
            })
        for parent_id in rec.get("depends_on") or []:
            parent = next((item for item in (recommendations or []) if item.get("id") == parent_id), None)
            if not parent:
                continue
            parent_node = ensure_node(
                f"{parent_id}: {parent.get('title')}",
                node_type="recommendation",
                weight=1.8,
            )
            edges.append({
                "id": f"edge_{parent_node}_{node_id}",
                "source": parent_node,
                "target": node_id,
                "label": "enables",
                "weight": 1.5,
            })

    return {
        "nodes": nodes,
        "edges": edges,
        "labels": [node["label"] for node in nodes],
        "node_count": len(nodes),
        "edge_count": len(edges),
        "text_graph": graph.get("graph") or "",
    }


def _title_med(name: str) -> str:
    token = (name or "").strip()
    return token[:1].upper() + token[1:] if token else "Medication"
