"""Tests unitaires ciblés pour le catalogue de graphiques, les libellés temps réel et JSONL."""

from __future__ import annotations

import json
import unittest

from backend.agent.chart_catalog import ALLOWED_BY_DATA_TYPE, build_chart_catalog
from backend.agent.orchestrator import _describe_tool_call
from backend.data.parsers.jsonl import canonicalize_jsonl


class TestChartCatalog(unittest.TestCase):
    def test_excludes_identifiers_and_flags_dirty_columns(self) -> None:
        inspection = {
            "ref": {"filename": "ventes.csv", "row_count": 100},
            "schema": [
                {"name": "commande_id", "physical_type": "string"},
                {"name": "region", "physical_type": "string"},
                {"name": "montant", "physical_type": "number"},
                {"name": "prix_unitaire", "physical_type": "string"},
                {"name": "date", "physical_type": "string"},
            ],
            "profile": {
                "commande_id": {"distinct_count": 100, "missing_count": 0},
                "region": {"distinct_count": 4, "missing_count": 0},
                "montant": {"distinct_count": 80, "missing_count": 0},
                "prix_unitaire": {"distinct_count": 20, "missing_count": 5, "invalid_count": 3},
                "date": {"distinct_count": 50, "missing_count": 40, "invalid_count": 10},
            },
            "semantic_map": {},
        }
        catalog = build_chart_catalog(inspection)
        self.assertEqual(catalog["dataset_kind"], "tabular")
        self.assertIn("commande_id", catalog["excluded_identifiers"])
        self.assertNotIn("commande_id", catalog["detected_columns"]["numeric"])
        warning_cols = {w["column"] for w in catalog["quality_warnings"]}
        self.assertIn("prix_unitaire", warning_cols)
        self.assertIn("date", warning_cols)
        rec_types = {r["chart_type"] for r in catalog["recommended_charts"]}
        self.assertIn("line", rec_types)
        self.assertEqual(catalog["allowed_by_data_type"], ALLOWED_BY_DATA_TYPE)

    def test_detects_text_document(self) -> None:
        inspection = {
            "ref": {"filename": "notes.txt", "row_count": 20},
            "schema": [{"name": "ligne", "physical_type": "string"}],
            "profile": {
                "ligne": {
                    "distinct_count": 20,
                    "avg_length": 75,
                    "missing_count": 0,
                }
            },
            "semantic_map": {},
        }
        catalog = build_chart_catalog(inspection)
        self.assertEqual(catalog["dataset_kind"], "text_document")
        rec_types = [r["chart_type"] for r in catalog["recommended_charts"]]
        self.assertIn("word_freq_barh", rec_types)
        self.assertIn("line_length_hist", rec_types)


class TestOrchestratorLabels(unittest.TestCase):
    def test_describe_python_chart_calls(self) -> None:
        label = _describe_tool_call(
            "execute_analysis",
            {
                "language": "python",
                "code": "fig, ax = plt.subplots()\nsns.barplot(data=df, x='produit', y='montant', ax=ax)",
            },
        )
        self.assertIn("Python", label)
        self.assertIn("Graphique en barres", label)

    def test_describe_sql_call(self) -> None:
        label = _describe_tool_call(
            "execute_analysis",
            {"language": "sql", "code": "SELECT region, SUM(montant) FROM dataset GROUP BY region"},
        )
        self.assertTrue(label.startswith("SQL : SELECT region"))

    def test_describe_inspect_dataset(self) -> None:
        label = _describe_tool_call("inspect_dataset", {})
        self.assertIn("schéma", label.lower())


class TestJsonlParser(unittest.TestCase):
    def test_canonicalize_valid_jsonl(self) -> None:
        raw = "\n".join([
            json.dumps({"produit": "Clavier", "quantite": 3}),
            json.dumps({"produit": "Souris", "quantite": 5}),
        ]).encode("utf-8")
        columns, canonical, row_count = canonicalize_jsonl(raw)
        self.assertEqual(row_count, 2)
        self.assertIn("produit", columns)
        self.assertIn("quantite", columns)
        self.assertIn(b"Clavier", canonical)

    def test_invalid_jsonl_line_raises_french_error(self) -> None:
        raw = b'{"ok": 1}\n{not valid json}\n'
        with self.assertRaises(ValueError) as ctx:
            canonicalize_jsonl(raw)
        self.assertIn("ligne 2", str(ctx.exception).lower())


if __name__ == "__main__":
    unittest.main()
