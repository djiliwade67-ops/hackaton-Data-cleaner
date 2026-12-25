"""Capacités générales injectées par l’API; aucune analyse métier figée ici."""

import json
from typing import Any, Callable

from .contracts import DatasetRef, ExecuteRequest, InspectRequest


TOOL_SCHEMAS = [
    {"type": "function", "function": {
        "name": "inspect_dataset",
        "description": "Inspecte schéma, profil et carte sémantique; demande peu ou pas de valeurs d’exemple.",
        "parameters": {"type": "object", "properties": {
            "include_samples": {"type": "boolean"},
            "sample_limit": {"type": "integer", "minimum": 0, "maximum": 10}},
            "additionalProperties": False}}},
    {"type": "function", "function": {
        "name": "execute_analysis",
        "description": "Exécute une analyse sur le dataset actif. En Python, df est déjà un DataFrame contenant les données; pandas, numpy et scipy.stats sont disponibles. Utilise les colonnes de df, n’ouvre aucun fichier, affecte les tableaux de bord à result, ajoute les indicateurs calculés à kpis et les graphiques calculés à charts. Ces deux listes existent déjà dans le worker. Les filtres structurés sont appliqués avant le calcul. En SQL, interroge uniquement la table dataset par une seule requête SELECT ou WITH; aucun accès fichiers, tables système ou paramètres SQL nommés. Après une erreur, corrige le code selon son message.",
        "parameters": {"type": "object", "properties": {
            "language": {"type": "string", "enum": ["python", "sql"]},
            "code": {"type": "string", "maxLength": 50000,
                "description": "Python: utilise df déjà chargé. SQL: SELECT/WITH sur dataset uniquement."},
            "parameters": {"type": "object"},
            "filters": {"type": "array", "maxItems": 8, "items": {"type": "object",
                "properties": {"column": {"type": "string"},
                    "operator": {"type": "string", "enum": ["eq", "ne", "gt", "gte", "lt", "lte", "in", "not_in", "contains"]},
                    "value": {"anyOf": [{"type": "string"}, {"type": "number"},
                                           {"type": "boolean"}, {"type": "array",
                                            "items": {"type": ["string", "number", "boolean"]}}]}},
                "required": ["column", "operator", "value"],
                "additionalProperties": False}},
            "timeout_seconds": {"type": "integer", "minimum": 1, "maximum": 60}},
            "required": ["language", "code"], "additionalProperties": False}}},
]


class CapabilitySet:
    def __init__(self, ref: DatasetRef,
                 inspect: Callable[[InspectRequest], Any],
                 execute: Callable[[ExecuteRequest], Any]):
        self.ref = ref
        self._inspect = inspect
        self._execute = execute

    def call(self, name: str, arguments: dict[str, Any]):
        if name == "inspect_dataset":
            request = InspectRequest(ref=self.ref, **arguments)
            return self._inspect(request)
        if name == "execute_analysis":
            request = ExecuteRequest(ref=self.ref, **arguments)
            return self._execute(request)
        raise ValueError("Capacité inconnue.")

    @staticmethod
    def tool_result(value: Any):
        if hasattr(value, "model_dump"):
            value = value.model_dump(mode="json")
        return json.dumps(value, ensure_ascii=False, default=str, separators=(",", ":"))[:20_000]
