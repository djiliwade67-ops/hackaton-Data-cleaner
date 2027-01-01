"""Capacités générales injectées par l’API; aucune analyse métier figée ici."""

import json
from typing import Any, Callable

from .contracts import DatasetRef, ExecuteRequest, InspectRequest


TOOL_SCHEMAS = [
    {"type": "function", "function": {
        "name": "inspect_dataset",
        "description": "Inspecte le schéma, le profil agrégé et la carte sémantique. Les valeurs des lignes ne sont jamais incluses.",
        "parameters": {"type": "object", "properties": {}, "additionalProperties": False}}},
    {"type": "function", "function": {
        "name": "execute_analysis",
        "description": "Exécute une analyse sur le dataset actif. En Python, df est déjà un DataFrame contenant les données; pandas, numpy, scipy.stats, matplotlib.pyplot (plt) et seaborn (sns) sont disponibles. Chaque appel démarre dans un interpréteur neuf : le code doit contenir ses imports et redéfinir toutes ses variables (seul df est fourni). Utilise les colonnes de df, n’ouvre aucun fichier, affecte les tableaux de bord à result et les indicateurs calculés à kpis. Pour les graphiques simples, ajoute des spécifications à charts; pour Matplotlib/Seaborn, crée une figure avec plt.subplots() et les graphiques seront capturés automatiquement. Les filtres structurés sont appliqués avant le calcul. En SQL, interroge uniquement la table dataset par une seule requête SELECT ou WITH; combine les étapes dans des CTE, sans accès fichiers, tables système ou paramètres SQL nommés. Après une erreur, corrige le code selon son message.",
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
            "timeout_seconds": {"type": "integer", "minimum": 1, "maximum": 60, "default": 60}},
            "required": ["language", "code"], "additionalProperties": False}}},
    {"type": "function", "function": {
        "name": "plan_charts",
        "description": "Analyse statistiquement les vraies valeurs du dataset (asymétrie/skewness, plafonnement/winsorisation au max ou min, valeurs aberrantes IQR, concentration catégorielle, variance expliquée eta² entre catégories et cible numérique, corrélations de Pearson) et renvoie un plan de graphiques classé, avec l’agrégation adaptée (médiane vs moyenne vs somme), les alertes qualité et un helper Python de formatage lisible (k/M/Md). Appelle cet outil AVANT de tracer des graphiques exploratoires ou un tableau de bord.",
        "parameters": {"type": "object", "properties": {
            "target_column": {"type": "string", "maxLength": 120,
                "description": "Colonne numérique cible optionnelle (laisse vide pour détection automatique)."},
            "question": {"type": "string", "maxLength": 500,
                "description": "Question utilisateur pour orienter la cible si pertinente."},
            "max_charts": {"type": "integer", "minimum": 1, "maximum": 8, "default": 5}},
            "additionalProperties": False}}},
]


class CapabilitySet:
    def __init__(self, ref: DatasetRef,
                 inspect: Callable[[InspectRequest], Any],
                 execute: Callable[[ExecuteRequest], Any],
                 plan_charts: Callable[[dict[str, Any]], Any] | None = None):
        self.ref = ref
        self._inspect = inspect
        self._execute = execute
        self._plan_charts = plan_charts

    def call(self, name: str, arguments: dict[str, Any]):
        if name == "inspect_dataset":
            request = InspectRequest(ref=self.ref, include_samples=False, sample_limit=0)
            return self._inspect(request)
        if name == "execute_analysis":
            request = ExecuteRequest(ref=self.ref, **arguments)
            return self._execute(request)
        if name == "plan_charts" and self._plan_charts is not None:
            return self._plan_charts(arguments or {})
        raise ValueError("Capacité inconnue.")

    @staticmethod
    def tool_result(value: Any, max_chars: int = 20_000):
        if hasattr(value, "model_dump"):
            value = value.model_dump(mode="json")
        if isinstance(value, dict) and isinstance(value.get("charts"), list):
            value = dict(value)
            value["charts"] = [
                {key: item for key, item in chart.items() if key != "figure_svg"}
                if isinstance(chart, dict) else chart
                for chart in value["charts"]
            ]
        encoded = json.dumps(value, ensure_ascii=False, default=str, separators=(",", ":"))
        if len(encoded) <= max_chars:
            return encoded
        if isinstance(value, dict):
            compact = dict(value)
            compact["truncated"] = True
            compact["truncation_note"] = "Sortie d’outil réduite pour rester dans le budget JSON valide."
            res = compact.get("results")
            if isinstance(res, dict):
                res = dict(res)
                if isinstance(res.get("output"), str) and len(res["output"]) > 4000:
                    res["output"] = res["output"][:4000] + "…"
                if isinstance(res.get("rows"), list) and len(res["rows"]) > 20:
                    res["rows"] = res["rows"][:20]
                    res["rows_truncated"] = True
                if isinstance(res.get("tables"), list):
                    res["tables"] = [
                        {**t, "rows": (t.get("rows") or [])[:15], "truncated": True}
                        if isinstance(t, dict) else t
                        for t in res["tables"][:3]
                    ]
                compact["results"] = res
            compact_enc = json.dumps(compact, ensure_ascii=False, default=str, separators=(",", ":"))
            if len(compact_enc) <= max_chars:
                return compact_enc
            summary = {
                "status": compact.get("status"),
                "truncated": True,
                "kpis": (compact.get("kpis") or [])[:8],
                "warnings": (compact.get("warnings") or [])[:8],
                "error": compact.get("error"),
                "truncation_note": "Résultat trop volumineux : agrège ou limite le nombre de lignes dans ta requête.",
            }
            return json.dumps(summary, ensure_ascii=False, default=str, separators=(",", ":"))
        return json.dumps({"truncated": True, "preview": encoded[:max_chars - 120]}, ensure_ascii=False, separators=(",", ":"))
