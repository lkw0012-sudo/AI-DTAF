"""Deterministic DEMA source metrics; these are not maturity/readiness scores."""
from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any, Sequence
from .schema import DEMADataset, DEMARecord


def record_metrics(records: Sequence[DEMARecord]) -> dict[str, Any]:
    fields = ("functional_area", "subfunctional_area", "functional_activity", "data_vessel", "data_format", "storage_location")
    result: dict[str, Any] = {f: sorted({getattr(r, f) for r in records if getattr(r, f)}) for f in fields}
    result.update(
        instance_count=len(records), unique_data_elements=len({r.data_element_id or r.data_element for r in records if r.data_element_id or r.data_element}),
        data_element_identity="Data Element ID when present, otherwise exact name (names may not uniquely identify an element)",
        actors=sorted({a for r in records for a in r.actors}),
        handling_distribution={h: sum(r.manual_handling == h for r in records) for h in ("Manual", "Digital", "Hybrid", "Unknown")},
    )
    return result


def analyze(dataset: DEMADataset) -> dict[str, Any]:
    metrics = record_metrics(dataset.records)
    by_id = {r.instance_id: r for r in dataset.records}
    edges = [{"from": ref, "to": r.instance_id, "handling": r.manual_handling, "source_reference": r.reference}
             for r in dataset.records for ref in r.linked_instance_ids if ref in by_id]
    adjacent: dict[str, set[str]] = {key: set() for key in by_id}
    for edge in edges:
        adjacent[edge["from"]].add(edge["to"])
        adjacent[edge["to"]].add(edge["from"])
    components = []
    remaining = set(adjacent)
    while remaining:
        stack = [min(remaining)]
        component = set()
        while stack:
            current = stack.pop()
            if current in component:
                continue
            component.add(current)
            stack.extend(adjacent[current] - component)
        remaining -= component
        components.append(sorted(component))
    per_activity: dict[str, list[DEMARecord]] = defaultdict(list)
    element_locations: dict[str, set[str]] = defaultdict(set)
    for r in dataset.records:
        per_activity[r.functional_activity].append(r)
        if r.storage_location:
            element_locations[r.data_element_id or r.data_element].add(r.storage_location)
    metrics.update(
        transitions=len(edges), relationships=edges,
        relationship_note="Edges are potential dependencies, not executed transfers. OR alternatives and comma lists are not counted as actual executions.",
        dangling_flows=[{"instance_id": r.instance_id, "missing_id": ref, "source_reference": r.reference} for r in dataset.records for ref in r.linked_instance_ids if ref not in by_id],
        source_instances=[r.instance_id for r in dataset.records if not r.linked_instance_ids and r.resolved_link_expression.strip().casefold() in {"", "n/a", "na", "none", "null", "-"}],
        isolated_instances=sorted(key for key, neighbours in adjacent.items() if not neighbours),
        connected_components=components,
        repeated_data_elements={k: v for k, v in Counter(r.data_element_id or r.data_element for r in dataset.records).items() if k and v > 1},
        repeated_data_vessels={k: v for k, v in Counter(r.data_vessel for r in dataset.records).items() if k and v > 1},
        storage_locations_per_element={k: sorted(v) for k, v in element_locations.items() if len(v) > 1},
        activity_metrics={activity: record_metrics(rows) for activity, rows in per_activity.items()},
        observations=["Repeated names/vessels and multiple storage locations are review candidates; they do not alone prove waste or fragmentation.", "Source instances and isolated components can be legitimate dataset boundaries. Missing references may point beyond the supplied scope."],
    )
    return metrics
