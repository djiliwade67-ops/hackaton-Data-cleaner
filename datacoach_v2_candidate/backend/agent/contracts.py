"""Contrats publics utilisés par l’agent et le transport d’exécution."""

import hashlib
import json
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
    timeout_seconds: int = Field(default=60, ge=1, le=60)


class ExecutionError(Contract):
    code: str = Field(default="execution_error", max_length=80)
    message: str = Field(max_length=300)
    traceback: str = Field(default="", max_length=8_000)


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
    # Traçabilité Étape 1 (tous optionnels pour préserver la rétrocompatibilité)
    user_id: str | None = Field(default=None, max_length=128)
    thread_id: str | None = Field(default=None, max_length=128)
    message_id: str | None = Field(default=None, max_length=128)
    dataset_sha256: str | None = Field(default=None, max_length=128)
    input_fingerprint: str | None = Field(default=None, max_length=64)
    started_at: str | None = Field(default=None, max_length=64)
    executed_at: str | None = Field(default=None, max_length=64)
    runtime_versions: dict[str, str] = Field(default_factory=dict)
    source: str = Field(default="agent", max_length=40)


def compute_code_sha256(code: str) -> str:
    return hashlib.sha256((code or "").encode("utf-8")).hexdigest()


def compute_input_fingerprint(
    *,
    language: str,
    code_sha256: str,
    dataset_sha256: str = "",
    parameters: dict[str, Any] | None = None,
    filters: list[Any] | None = None,
) -> str:
    """Empreinte SHA-256 déterministe des entrées d’une analyse (code + dataset + paramètres + filtres)."""
    canonical = {
        "language": (language or "").strip().lower(),
        "code_sha256": (code_sha256 or "").strip().lower(),
        "dataset_sha256": (dataset_sha256 or "").strip().lower(),
        "parameters": parameters or {},
        "filters": [
            f.model_dump() if hasattr(f, "model_dump") else f
            for f in (filters or [])
        ],
    }
    encoded = json.dumps(canonical, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


__all__ = [
    "Contract", "DatasetRef", "ExecuteRequest", "ExecutionError",
    "ExecutionResult", "Inspection", "InspectRequest", "InspectedColumn",
    "compute_code_sha256", "compute_input_fingerprint",
]
