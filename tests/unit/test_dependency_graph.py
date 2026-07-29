from __future__ import annotations

from app.domain.dependency_graph import build_dependency_graph, edges_from_relations
from app.schemas.requirement_relations import (
    RelationSeverity,
    RelationType,
    RequirementRelation,
    deterministic_relation_id,
)


def dependency_relation(
    prerequisite: str, dependent: str, rule_id: str = "DEPENDENCY_EXPLICIT_REFERENCE"
) -> RequirementRelation:
    pair = tuple(sorted((prerequisite, dependent)))
    return RequirementRelation(
        relation_id=deterministic_relation_id(
            rule_id=rule_id,
            relation_type=RelationType.DEPENDENCY,
            requirement_ids=pair,
            conflicting_fields=["prerequisites"],
        ),
        relation_type=RelationType.DEPENDENCY,
        requirement_ids=(pair[0], pair[1]),
        conflicting_fields=["prerequisites"],
        explanation=f"{dependent} 依赖 {prerequisite}",
        severity=RelationSeverity.MEDIUM,
        confidence=0.9,
        rule_id=rule_id,
        evidence_values={"prerequisite_id": prerequisite, "dependent_id": dependent},
    )


def non_dependency_relation() -> RequirementRelation:
    return RequirementRelation(
        relation_id="rel-not-a-dependency",
        relation_type=RelationType.SPATIAL_CONFLICT,
        requirement_ids=("req-a", "req-b"),
        conflicting_fields=["spatial_scope"],
        explanation="空间冲突",
        severity=RelationSeverity.HIGH,
        confidence=0.9,
        rule_id="SPATIAL_ALLOW_PROHIBIT_OVERLAP",
        evidence_values={},
    )


class TestEdgesFromRelations:
    def test_extracts_directed_edges(self) -> None:
        edges = edges_from_relations([dependency_relation("req-a", "req-b")])
        assert len(edges) == 1
        assert edges[0].prerequisite_id == "req-a"
        assert edges[0].dependent_id == "req-b"

    def test_ignores_non_dependency_relations(self) -> None:
        assert edges_from_relations([non_dependency_relation()]) == []

    def test_skips_relations_without_direction(self) -> None:
        relation = dependency_relation("req-a", "req-b").model_copy(
            update={"evidence_values": {}}
        )
        assert edges_from_relations([relation]) == []

    def test_deduplicates_identical_edges(self) -> None:
        relation = dependency_relation("req-a", "req-b")
        assert len(edges_from_relations([relation, relation])) == 1


class TestBuildDependencyGraph:
    def test_linear_chain_topological_order(self) -> None:
        graph = build_dependency_graph(
            ["req-c", "req-a", "req-b"],
            [
                dependency_relation("req-a", "req-b"),
                dependency_relation("req-b", "req-c"),
            ],
        )
        assert graph.topological_order == ["req-a", "req-b", "req-c"]
        assert graph.cycles == []
        assert graph.unordered_reason is None

    def test_isolated_nodes_are_included(self) -> None:
        graph = build_dependency_graph(
            ["req-x", "req-a", "req-b"],
            [dependency_relation("req-a", "req-b")],
        )
        assert set(graph.topological_order) == {"req-a", "req-b", "req-x"}
        assert graph.topological_order.index("req-a") < graph.topological_order.index(
            "req-b"
        )

    def test_cycle_is_reported_not_raised(self) -> None:
        graph = build_dependency_graph(
            ["req-a", "req-b"],
            [
                dependency_relation("req-a", "req-b"),
                dependency_relation("req-b", "req-a"),
            ],
        )
        assert graph.topological_order == []
        assert graph.cycles == [["req-a", "req-b"]]
        assert graph.unordered_reason is not None

    def test_three_node_cycle_detected_once(self) -> None:
        graph = build_dependency_graph(
            ["req-a", "req-b", "req-c"],
            [
                dependency_relation("req-a", "req-b"),
                dependency_relation("req-b", "req-c"),
                dependency_relation("req-c", "req-a"),
            ],
        )
        assert graph.cycles == [["req-a", "req-b", "req-c"]]

    def test_edges_outside_node_set_are_dropped(self) -> None:
        graph = build_dependency_graph(
            ["req-a"],
            [dependency_relation("req-a", "req-zz")],
        )
        assert graph.edges == []
        assert graph.topological_order == ["req-a"]

    def test_deterministic_output(self) -> None:
        relations = [
            dependency_relation("req-a", "req-b"),
            dependency_relation("req-b", "req-c"),
            dependency_relation("req-a", "req-c"),
        ]
        first = build_dependency_graph(["req-b", "req-c", "req-a"], relations)
        second = build_dependency_graph(["req-a", "req-b", "req-c"], list(reversed(relations)))
        assert first.model_dump() == second.model_dump()
