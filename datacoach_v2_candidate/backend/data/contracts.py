"""Références et résultats appartenant au périmètre données/workspace."""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class DataContract(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DatasetRef(DataContract):
    project_id: str = Field(min_length=1, max_length=128)
    dataset_id: str = Field(min_length=1, max_length=128)
    version_id: str = Field(min_length=1, max_length=128)


class InspectRequest(DataContract):
    ref: DatasetRef
    include_samples: bool = False
    sample_limit: int = Field(default=0, ge=0, le=10)


class InspectedColumn(DataContract):
    name: str
    physical_type: str
    nullable: bool


class QualityIssue(DataContract):
    issue_id: str
    ref: DatasetRef
    category: Literal["missing_values", "profile_capped", "invalid_dates",
                      "invalid_numeric_values", "numeric_outliers"]
    severity: Literal["info", "warning"]
    column: str
    observed_count: int = Field(ge=0)
    total_rows: int = Field(ge=0)
    message: str = Field(max_length=300)
    status: Literal["open", "accepted", "resolved", "ignored"] = "open"


class PreparationAction(DataContract):
    kind: Literal["trim_text", "remove_exact_duplicates"]
    columns: list[str] = Field(default_factory=list, max_length=500)


class PreparationChange(DataContract):
    row_number: int = Field(ge=2)
    column: str | None = None
    before: str | None = None
    after: str | None = None
    duplicate_of_row: int | None = Field(default=None, ge=2)
    values: dict[str, str] = Field(default_factory=dict)


class PreparationRecord(DataContract):
    operation_id: str
    actor_id: str
    created_at: str
    kind: Literal["trim_text", "remove_exact_duplicates"]
    columns: list[str] = Field(default_factory=list)
    rows_before: int = Field(ge=0)
    rows_after: int = Field(ge=0)
    affected_cells: int = Field(default=0, ge=0)
    reason: str = Field(default="", max_length=300)
    detail: str = Field(max_length=300)
    changes: list[PreparationChange] = Field(default_factory=list, max_length=100)


class Inspection(DataContract):
    quality_version: int = Field(default=2, ge=1)
    ref: DatasetRef
    schema: list[InspectedColumn]
    profile: dict[str, dict[str, Any]]
    semantic_map: dict[str, dict[str, Any]]
    quality_issues: list[QualityIssue] = Field(default_factory=list)
    suspect_count: int = Field(default=0, ge=0)
    suspect_rows: list[dict[str, Any]] = Field(default_factory=list, max_length=30)
    suspect_rules: list[dict[str, Any]] = Field(default_factory=list, max_length=500)
    samples: list[dict[str, str]] = Field(default_factory=list)
    truncated: bool = False
