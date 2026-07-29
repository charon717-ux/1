"""Deterministic dependency graph construction.

Edges come from DEPENDENCY relations produced by the rule engine; direction
is read from ``evidence_values['prerequisite_id'/'dependent_id']`` written by
the dependency rules — the builder never re-derives direction heuristically.

Topological order uses Kahn's algorithm with lexicographic tie-breaking so
identical inputs always yield identical output. Cycles are reported as
explicit node lists instead of raising, because a cycle among requirements is
an analysis *finding*, not a programming error.
"""

from __future__ import annotations

from collections import defaultdict

from app.schemas.requirement_relations import (
    DependencyEdge,
    DependencyGraph,
    RelationType,
    RequirementRelation,
)


def edges_from_relations(
    relations: list[RequirementRelation],
) -> list[DependencyEdge]:
    """Extract directed edges from DEPENDENCY relations (deterministic order)."""

    edges: dict[tuple[str, str, str], DependencyEdge] = {}
    for relation in relations:
        if relation.relation_type is not RelationType.DEPENDENCY:
            continue
        prerequisite = relation.evidence_values.get("prerequisite_id")
        dependent = relation.evidence_values.get("dependent_id")
        if not isinstance(prerequisite, str) or not isinstance(dependent, str):
            # A dependency relation without explicit direction cannot become
            # an edge; skip rather than guess.
            continue
        if prerequisite == dependent:
            continue
        key = (prerequisite, dependent, relation.rule_id)
        if key in edges:
            continue
        edges[key] = DependencyEdge(
            prerequisite_id=prerequisite,
            dependent_id=dependent,
            reason=relation.explanation,
            rule_id=relation.rule_id,
        )
    return [edges[key] for key in sorted(edges)]


def build_dependency_graph(
    node_ids: list[str],
    relations: list[RequirementRelation],
) -> DependencyGraph:
    """Build the graph for the analyzed requirement set.

    ``node_ids`` should be the full set of analyzed requirements so isolated
    nodes still appear in the topological order.
    """

    nodes = sorted(set(node_ids))
    node_set = set(nodes)
    edges = [
        edge
        for edge in edges_from_relations(relations)
        if edge.prerequisite_id in node_set and edge.dependent_id in node_set
    ]

    order, cyclic_nodes = _kahn_topological_sort(nodes, edges)
    cycles = _find_cycles(cyclic_nodes, edges) if cyclic_nodes else []

    return DependencyGraph(
        node_ids=nodes,
        edges=edges,
        topological_order=order if not cycles else [],
        cycles=cycles,
        unordered_reason=(
            "依赖关系中存在循环，无法给出完整拓扑顺序，需人工裁决循环内需求的先后关系。"
            if cycles
            else None
        ),
    )


def build_graph_from_edges(
    node_ids: list[str],
    edges: list[DependencyEdge],
) -> DependencyGraph:
    """Build a graph from explicit edges, reusing the same deterministic sort.

    This is the phase-3 entry point for the dependency-graph tool so it can
    reuse the Kahn topological order and cycle detection without fabricating
    ``RequirementRelation`` objects.
    """

    nodes = sorted(set(node_ids))
    node_set = set(nodes)
    scoped_edges = [
        edge for edge in edges if edge.prerequisite_id in node_set and edge.dependent_id in node_set
    ]
    order, cyclic_nodes = _kahn_topological_sort(nodes, scoped_edges)
    cycles = _find_cycles(cyclic_nodes, scoped_edges) if cyclic_nodes else []
    return DependencyGraph(
        node_ids=nodes,
        edges=scoped_edges,
        topological_order=order if not cycles else [],
        cycles=cycles,
        unordered_reason=(
            "依赖关系中存在循环，无法给出完整拓扑顺序，需人工裁决循环内需求的先后关系。"
            if cycles
            else None
        ),
    )


def _kahn_topological_sort(
    nodes: list[str],
    edges: list[DependencyEdge],
) -> tuple[list[str], set[str]]:
    """Kahn's algorithm with sorted tie-breaking.

    Returns ``(order, cyclic_nodes)``; ``cyclic_nodes`` is empty when the
    graph is acyclic, otherwise it contains every node left unsorted.
    """

    successors: dict[str, set[str]] = defaultdict(set)
    indegree: dict[str, int] = dict.fromkeys(nodes, 0)
    for edge in edges:
        if edge.dependent_id not in successors[edge.prerequisite_id]:
            successors[edge.prerequisite_id].add(edge.dependent_id)
            indegree[edge.dependent_id] += 1

    ready = sorted(node for node, degree in indegree.items() if degree == 0)
    order: list[str] = []
    while ready:
        # Always take the lexicographically smallest ready node.
        current = ready.pop(0)
        order.append(current)
        newly_ready: list[str] = []
        for successor in successors[current]:
            indegree[successor] -= 1
            if indegree[successor] == 0:
                newly_ready.append(successor)
        if newly_ready:
            ready = sorted([*ready, *newly_ready])

    cyclic_nodes = {node for node in nodes if node not in set(order)}
    return order, cyclic_nodes


def _find_cycles(
    cyclic_nodes: set[str],
    edges: list[DependencyEdge],
) -> list[list[str]]:
    """Enumerate elementary cycles inside the cyclic subgraph.

    Uses iterative DFS restricted to nodes that Kahn's algorithm could not
    order. Each cycle is canonicalized (rotated so its smallest node comes
    first) and the cycle list is sorted, keeping output deterministic.
    """

    successors: dict[str, list[str]] = defaultdict(list)
    for edge in edges:
        if edge.prerequisite_id in cyclic_nodes and edge.dependent_id in cyclic_nodes:
            if edge.dependent_id not in successors[edge.prerequisite_id]:
                successors[edge.prerequisite_id].append(edge.dependent_id)
    for node in successors:
        successors[node].sort()

    cycles: set[tuple[str, ...]] = set()

    for start in sorted(cyclic_nodes):
        # DFS for cycles that return to ``start``; path is the current stack.
        stack: list[tuple[str, list[str]]] = [(start, [start])]
        while stack:
            current, path = stack.pop()
            for successor in successors.get(current, []):
                if successor == start:
                    cycles.add(_canonical_cycle(path))
                elif successor not in path and successor > start:
                    # Only extend through larger nodes: every elementary
                    # cycle is discovered from its smallest node exactly once.
                    stack.append((successor, [*path, successor]))

    return [list(cycle) for cycle in sorted(cycles)]


def _canonical_cycle(path: list[str]) -> tuple[str, ...]:
    """Rotate the cycle so the smallest node comes first."""

    smallest_index = min(range(len(path)), key=lambda index: path[index])
    return tuple(path[smallest_index:] + path[:smallest_index])
