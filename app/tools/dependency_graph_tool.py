"""Tool: build_requirement_dependency_graph.

Reuses the phase-2 dependency-graph implementation (Kahn topological order and
iterative cycle detection) via ``build_graph_from_edges``. Explicit edges are
supplied by the caller (or the agent) as *directed* prerequisite -> dependent
edges so cycle detection works correctly; direction is read literally.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from app.domain.dependency_graph import build_graph_from_edges
from app.schemas.requirement_relations import DependencyEdge, DependencyGraph
from app.tools import BaseTool


class ExplicitDependencyEdge(BaseModel):
    model_config = ConfigDict(extra="forbid")

    prerequisite_id: str = Field(min_length=1, max_length=128)
    dependent_id: str = Field(min_length=1, max_length=128)


class BuildDependencyGraphArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    requirement_ids: list[str] = Field(min_length=1, max_length=50)
    explicit_dependency_edges: list[ExplicitDependencyEdge] = Field(default_factory=list)


class BuildDependencyGraphOutput(BaseModel):
    graph: DependencyGraph


class BuildRequirementDependencyGraphTool(
    BaseTool[BuildDependencyGraphArgs, BuildDependencyGraphOutput]
):
    name = "build_requirement_dependency_graph"
    description = (
        "根据显式依赖边与需求集合构建依赖关系图，复用第二阶段 Kahn 拓扑排序与"
        "循环检测实现，返回节点、边、拓扑序、循环与未排序原因。"
    )
    args_schema = BuildDependencyGraphArgs

    async def execute(self, args: BuildDependencyGraphArgs) -> BuildDependencyGraphOutput:
        edges: list[DependencyEdge] = []
        seen: set[tuple[str, str]] = set()
        for edge in args.explicit_dependency_edges:
            key = (edge.prerequisite_id, edge.dependent_id)
            if edge.prerequisite_id == edge.dependent_id or key in seen:
                continue
            seen.add(key)
            edges.append(
                DependencyEdge(
                    prerequisite_id=edge.prerequisite_id,
                    dependent_id=edge.dependent_id,
                    reason="explicit_dependency_edge",
                    rule_id="explicit_dependency",
                )
            )
        graph = build_graph_from_edges(args.requirement_ids, edges)
        return BuildDependencyGraphOutput(graph=graph)

    def _input_summary(self, args: BuildDependencyGraphArgs) -> str:
        return (
            f"build dependency graph for {len(args.requirement_ids)} node(s) "
            f"with {len(args.explicit_dependency_edges)} explicit edge(s)"
        )

    def _output_summary(
        self,
        args: BuildDependencyGraphArgs,
        output: BuildDependencyGraphOutput,
    ) -> str:
        return (
            f"{len(output.graph.node_ids)} node(s), {len(output.graph.edges)} edge(s), "
            f"cycles={len(output.graph.cycles)}"
        )
