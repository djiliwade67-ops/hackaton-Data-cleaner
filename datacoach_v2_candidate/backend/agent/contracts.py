"""Contrats publics utilisés par l’agent et le transport d’exécution."""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from ..data.contracts import DatasetRef, Inspection, InspectRequest, InspectedColumn


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid")


class FilterRule(Contract):
    column: str = Field(min_length=1, max_length=200)
    operator: Literal["eq", "ne", "gt", "gte", "lt", "lte", "in", "not_in", "contains"]
    value: Any


class ExecuteRequest(Contract):
    ref: DatasetRef
    language: Literal["python", "sql"]
    code: str = Field(min_length=1, max_length=50_000)
    parameters: dict[str, Any] = Field(default_factory=dict)
    filters: list[FilterRule] = Field(default_factory=list, max_length=8)
    timeout_seconds: int = Field(default=30, ge=1, le=60)


class ExecutionError(Contract):
    code: str = Field(default="execution_error", max_length=80)
    message: str = Field(max_length=300)


class ExecutionResult(Contract):
    operation_id: str = Field(min_length=1, max_length=128)
    ref: DatasetRef
    language: Literal["python", "sql"]
    status: Literal["succeeded", "failed"]
    code: str = Field(max_length=50_000)
    code_sha256: str = Field(min_length=64, max_length=64)
    parameters: dict[str, Any] = Field(default_factory=dict)
    filters: list[FilterRule] = Field(default_factory=list, max_length=8)
    units: dict[str, str] = Field(default_factory=dict)
    exclusions: list[dict[str, Any]] = Field(default_factory=list)
    results: Any = None
    charts: list[dict[str, Any]] = Field(default_factory=list, max_length=12)
    kpis: list[dict[str, Any]] = Field(default_factory=list, max_length=8)
    warnings: list[str] = Field(default_factory=list)
    duration_ms: int = Field(default=0, ge=0)
    resources: dict[str, Any] = Field(default_factory=dict)
    error: ExecutionError | None = None


__all__ = [
    "Contract", "DatasetRef", "ExecuteRequest", "ExecutionError",
    "ExecutionResult", "Inspection", "InspectRequest", "InspectedColumn",
]
