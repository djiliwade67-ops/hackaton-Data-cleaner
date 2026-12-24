"""Détection d’anomalies descriptives sans transformer les valeurs."""

import hashlib
from typing import Any

from .contracts import DatasetRef, QualityIssue


def inspect_quality(ref: DatasetRef, profile: dict[str, dict[str, Any]]) -> list[QualityIssue]:
    issues = []
    for column, values in profile.items():
        rows = int(values.get("rows", 0))
        missing = int(values.get("missing", 0))
        if missing:
            fraction = missing / rows if rows else 0
            category = "missing_values"
            stable = f"{ref.project_id}:{ref.dataset_id}:{ref.version_id}:{category}:{column}"
            issues.append(QualityIssue(
                issue_id=hashlib.sha256(stable.encode("utf-8")).hexdigest()[:24],
                ref=ref, category=category,
                severity="warning" if fraction >= 0.2 else "info",
                column=column, observed_count=missing, total_rows=rows,
                message=f"{missing} valeur(s) manquante(s) sur {rows} ligne(s)."))
        if values.get("distinct_count_exact") is False:
            category = "profile_capped"
            stable = f"{ref.project_id}:{ref.dataset_id}:{ref.version_id}:{category}:{column}"
            issues.append(QualityIssue(
                issue_id=hashlib.sha256(stable.encode("utf-8")).hexdigest()[:24],
                ref=ref, category=category, severity="info", column=column,
                observed_count=int(values.get("distinct_count", 0)), total_rows=rows,
                message="La cardinalité est une borne; le comptage distinct a atteint sa limite."))
    return issues
