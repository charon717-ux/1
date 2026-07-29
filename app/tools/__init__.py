"""Real, schema-validated tools for the hybrid conflict agent (phase 3).

Each tool:

* accepts a strict Pydantic ``args_schema``;
* executes a real operation (reusing phase-2 services, never copying them);
* returns a truthful :class:`ToolExecutionRecord` containing a *redacted*
  input/output summary, latency and status;
* never returns API keys or sensitive full text;
* handles parameter validation, execution errors and timeouts explicitly.

The agent dispatches tools via :class:`ToolRegistry`; an unknown tool name is
rejected rather than guessed.
"""

from __future__ import annotations

from typing import Any, Generic, TypeVar

from app.schemas.semantic_conflict import TokenUsage, ToolExecutionRecord, ToolResultStatus

__all__: list[str] = [
    "ToolExecutionError",
    "BaseTool",
    "ToolRegistry",
]

ArgsT = TypeVar("ArgsT", bound=object)
OutT = TypeVar("OutT", bound=object)


class ToolExecutionError(Exception):
    """Stable, machine-readable tool failure."""

    def __init__(self, *, code: str, message: str, status_code: int = 400) -> None:
        self.code = code
        self.message = message
        self.status_code = status_code
        super().__init__(message)


class BaseTool(Generic[ArgsT, OutT]):
    name: str = "base_tool"
    description: str = ""
    args_schema: type = object  # override with a Pydantic model

    def __init__(self, *, timeout_seconds: float = 10.0) -> None:
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        self._timeout_seconds = timeout_seconds

    # -- public API -------------------------------------------------------- #
    async def run(self, args: ArgsT) -> tuple[ToolExecutionRecord, OutT | None]:
        """Execute the tool and always return a truthful record.

        On validation failure, timeout or execution error the record carries a
        stable ``error_code`` and the second element is ``None`` so the caller
        can decide how to proceed without an unbounded loop.
        """

        import asyncio
        from time import perf_counter

        started = perf_counter()
        # Normalize incoming args into the validated model. Tool-calling agents
        # dispatch plain dicts (parsed from the model's JSON), while direct
        # callers may pass a typed model. Subclasses rely on typed attributes
        # (e.g. ``args.requirement``), so we coerce at the boundary instead of
        # forcing every caller to pre-parse.
        schema = getattr(self, "args_schema", None)
        if (
            schema is not None
            and hasattr(schema, "model_validate")
            and not isinstance(args, schema)
        ):
            try:
                args = schema.model_validate(args)
            except Exception:  # noqa: BLE001 - surface as a stable arg error
                return (
                    ToolExecutionRecord.from_failure(
                        tool_name=self.name,
                        input_summary=f"{self.name} invoked",
                        error_code="TOOL_INVALID_ARGS",
                        latency_ms=int((perf_counter() - started) * 1000),
                        status=ToolResultStatus.REJECTED,
                    ),
                    None,
                )
        input_summary = self._input_summary(args)
        try:
            self._validate_args(args)
        except ToolExecutionError as exc:
            return (
                ToolExecutionRecord.from_failure(
                    tool_name=self.name,
                    input_summary=input_summary,
                    error_code=exc.code,
                    latency_ms=int((perf_counter() - started) * 1000),
                    status=ToolResultStatus.REJECTED,
                ),
                None,
            )
        try:
            output = await asyncio.wait_for(self.execute(args), timeout=self._timeout_seconds)
        except TimeoutError:
            return (
                ToolExecutionRecord.from_failure(
                    tool_name=self.name,
                    input_summary=input_summary,
                    error_code="TOOL_TIMEOUT",
                    latency_ms=int((perf_counter() - started) * 1000),
                    status=ToolResultStatus.TIMEOUT,
                ),
                None,
            )
        except ToolExecutionError as exc:
            return (
                ToolExecutionRecord.from_failure(
                    tool_name=self.name,
                    input_summary=input_summary,
                    error_code=exc.code,
                    latency_ms=int((perf_counter() - started) * 1000),
                ),
                None,
            )
        except Exception:  # noqa: BLE001 - surface as a stable tool error
            return (
                ToolExecutionRecord.from_failure(
                    tool_name=self.name,
                    input_summary=input_summary,
                    error_code="TOOL_EXECUTION_ERROR",
                    latency_ms=int((perf_counter() - started) * 1000),
                ),
                None,
            )
        latency_ms = int((perf_counter() - started) * 1000)
        output_summary = self._output_summary(args, output)
        record = ToolExecutionRecord.from_success(
            tool_name=self.name,
            input_summary=input_summary,
            output_summary=output_summary,
            latency_ms=latency_ms,
            token_usage=TokenUsage.empty(),
        )
        return record, output

    # -- subclass contract ------------------------------------------------- #
    async def execute(self, args: ArgsT) -> OutT:
        raise NotImplementedError

    # -- summaries (overridable) ------------------------------------------- #
    def _validate_args(self, args: ArgsT) -> None:
        schema = getattr(self, "args_schema", None)
        if schema is not None and hasattr(schema, "model_validate"):
            try:
                schema.model_validate(args)
            except Exception as exc:  # noqa: BLE001
                raise ToolExecutionError(
                    code="TOOL_INVALID_ARGS",
                    message=f"{self.name} argument validation failed: {exc}",
                    status_code=422,
                ) from exc

    def _input_summary(self, args: ArgsT) -> str:
        return f"{self.name} invoked"

    def _output_summary(self, args: ArgsT, output: OutT) -> str:
        # Default: a truthful, truncated view of the real output — never a
        # fixed placeholder. Tools override this with a redacted summary.
        text = str(output)
        if len(text) > 200:
            text = text[:200] + "…"
        return f"{self.name} -> {text}"


class ToolRegistry:
    """Dispatches tool calls by name; rejects unknown tools."""

    def __init__(self) -> None:
        self._tools: dict[str, BaseTool[Any, Any]] = {}

    def register(self, tool: BaseTool[Any, Any]) -> None:
        if tool.name in self._tools:
            raise ValueError(f"tool already registered: {tool.name}")
        self._tools[tool.name] = tool

    def get(self, name: str) -> BaseTool[Any, Any]:
        tool = self._tools.get(name)
        if tool is None:
            raise ToolExecutionError(
                code="TOOL_NOT_FOUND",
                message=f"unknown tool: {name}",
                status_code=404,
            )
        return tool

    def names(self) -> list[str]:
        return sorted(self._tools)

    async def dispatch(self, name: str, args: object) -> tuple[ToolExecutionRecord, object | None]:
        tool = self.get(name)
        return await tool.run(args)
