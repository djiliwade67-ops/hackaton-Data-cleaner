"""Détection d’anomalies descriptives sans transformer les valeurs."""

import hashlib
import re
from datetime import date, datetime
from typing import Any

from .contracts import DatasetRef, QualityIssue


DATE_NAME = re.compile(
    r"(^|[\s_.-])(date|datetime|timestamp|time|period|birth|naissance|year|month|année|annee)(?=$|[\s_.-])",
    re.I,
)


def is_date_column(name: str):
    camel_spaced = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", name)
    return bool(DATE_NAME.search(camel_spaced))


def parse_date_value(value: str):
    value = value.strip()
    if not value:
        return None
    normalized = value.replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(normalized)
    except ValueError:
        pass
    try:
        return date.fromisoformat(value)
    except ValueError:
        pass
    for pattern in ("%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y", "%Y/%m/%d",
                    "%d/%m/%Y %H:%M:%S", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(value, pattern)
        except ValueError:
            continue
    return None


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
        for key, category, label in (
            ("invalid_date_count", "invalid_dates", "date(s) invalide(s)"),
            ("invalid_numeric_count", "invalid_numeric_values", "valeur(s) numérique(s) invalide(s)"),
            ("outlier_count", "numeric_outliers", "valeur(s) atypique(s) selon la règle IQR"),
        ):
            count = int(values.get(key, 0) or 0)
            if count:
                stable = f"{ref.project_id}:{ref.dataset_id}:{ref.version_id}:{category}:{column}"
                issues.append(QualityIssue(
                    issue_id=hashlib.sha256(stable.encode("utf-8")).hexdigest()[:24],
                    ref=ref, category=category, severity="warning",
                    column=column, observed_count=count, total_rows=rows,
                    message=f"{count} {label} repérée(s) sur {rows} ligne(s)."))
    return issues
