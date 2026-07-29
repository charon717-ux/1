"""Tool: analyze_deterministic_relations.

Reuses the phase-2 :class:`RequirementRelationService` — it does NOT copy the
rule engine. Returns the full structured deterministic analysis result.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.requirement_relations import (
    ConflictAnalysisRequest,
    ConflictAnalysisResponse,
)
from app.services.requirement_relation_service import (
    RequirementRelationError,
    RequirementRelationService,
)
from app.tools import BaseTool, ToolExecutionError


class AnalyzeDeterministicRelationsArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    requirement_ids: list[str] = Field(min_length=1, max_length=50)
    include_information_gaps: bool = True


class AnalyzeDeterministicRelationsTool(
    BaseTool[AnalyzeDeterministicRelationsArgs, ConflictAnalysisResponse]
):
    name = "analyze_deterministic_relations"
    description = (
        "运行第二阶段确定性规则引擎，返回归一化需求、确定性关系、缺项、依赖图与延期检查。"
        "用于作为稳定基线，不替代任何确定性计算。"
    )
    args_schema = AnalyzeDeterministicRelationsArgs

    def __init__(
        self, service: RequirementRelationService, *, timeout_seconds: float = 15.0
    ) -> None:
        super().__init__(timeout_seconds=timeout_seconds)
        self._service = service

    async def execute(self, args: AnalyzeDeterministicRelationsArgs) -> ConflictAnalysisResponse:
        try:
            return await self._service.analyze(
                ConflictAnalysisRequest(
                    requirement_ids=args.requirement_ids,
                    include_information_gaps=args.include_information_gaps,
                )
            )
        except RequirementRelationError as exc:
            raise ToolExecutionError(
                code=exc.code, message=exc.message, status_code=exc.status_code
            ) from exc

    def _input_summary(self, args: AnalyzeDeterministicRelationsArgs) -> str:
        return (
            f"analyze {len(args.requirement_ids)} requirement(s); "
            f"include_information_gaps={args.include_information_gaps}"
        )

    def _output_summary(
        self,
        args: AnalyzeDeterministicRelationsArgs,
        output: ConflictAnalysisResponse,
    ) -> str:
        return (
            f"{len(output.relations)} relation(s), {len(output.issues)} issue(s), "
            f"{len(output.dependency_graph.node_ids)} graph node(s), "
            f"engine_version={output.engine_version}"
        )
