"""Vérification légère des résultats avant de les présenter comme preuves."""

import re
from typing import Any

from .contracts import DatasetRef, ExecutionResult

_NUMBER = re.compile(r"(?<![\w])[-+]?(?:\d{1,3}(?:[ ,.]\d{3})+|\d+)(?:[.,]\d+)?(?:e[-+]?\d+)?%?(?![\w])", re.I)


def _numbers(value: Any):
    if isinstance(value, bool) or value is None:
        return []
    if isinstance(value, (int, float)):
        return [float(value)]
    if isinstance(value, str):
        result = []
        for token in _NUMBER.findall(value):
            cleaned = token.rstrip("%").replace(" ", "")
            if "," in cleaned and "." in cleaned:
                cleaned = cleaned.replace(",", "")
            else:
                cleaned = cleaned.replace(",", ".")
            try:
                result.append(float(cleaned))
            except ValueError:
                pass
        return result
    if isinstance(value, dict):
        return [number for item in value.values() for number in _numbers(item)]
    if isinstance(value, (list, tuple)):
        return [number for item in value for number in _numbers(item)]
    return []


def numeric_claims_supported(answer: str, evidence: list[dict[str, Any]]) -> bool:
    supported = _numbers(evidence)
    return all(any(abs(claim - value) <= max(1e-8, abs(value) * 1e-8)
                   for value in supported) for claim in _numbers(answer))


def validate_execution(result: ExecutionResult, expected_ref: DatasetRef) -> ExecutionResult:
    if result.ref != expected_ref:
        raise ValueError("La preuve d’exécution appartient à une autre version du dataset.")
    if result.status == "succeeded" and result.error is not None:
        raise ValueError("Une exécution réussie ne peut pas contenir une erreur.")
    if result.status == "failed" and result.error is None:
        raise ValueError("Une exécution échouée doit fournir une erreur structurée.")
    return result
