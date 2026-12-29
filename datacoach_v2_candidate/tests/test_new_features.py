"""Tests unitaires ciblés pour le catalogue de graphiques, les libellés temps réel et JSONL."""

from __future__ import annotations

import json
import unittest

from backend.agent.chart_catalog import ALLOWED_BY_DATA_TYPE, build_chart_catalog
from backend.agent.capabilities import TOOL_SCHEMAS
from backend.agent.orchestrator import _describe_tool_call
from backend.data.parsers.jsonl import canonicalize_jsonl
from backend.data.inspector import semantic_role


class TestChartCatalog(unittest.TestCase):
    def test_french_personal_columns_are_excluded_but_business_name_is_kept(self) -> None:
        inspection = {
            "ref": {"filename": "annuaire.csv", "row_count": 50},
            "schema": [
                {"name": "nom", "physical_type": "string"},
                {"name": "Nom de l'élu", "physical_type": "string"},
                {"name": "Date de naissance", "physical_type": "datetime"},
                {"name": "name", "physical_type": "string"},
                {"name": "type", "physical_type": "string"},
                {"name": "url", "physical_type": "string"},
            ],
            "profile": {name: {"distinct_count": count} for name, count in (
                ("nom", 49), ("Nom de l'élu", 45), ("Date de naissance", 30),
                ("name", 20), ("type", 4), ("url", 49))},
            "semantic_map": {name: {"role": semantic_role(name, kind)} for name, kind in (
                ("nom", "string"), ("Nom de l'élu", "string"),
                ("Date de naissance", "datetime"), ("name", "string"),
                ("type", "string"), ("url", "string"))},
        }
        catalog = build_chart_catalog(inspection)
        self.assertEqual(set(catalog["excluded_sensitive_columns"]), {"nom", "Nom de l'élu", "Date de naissance"})
        detected = catalog["detected_columns"]
        self.assertNotIn("nom", detected["categorical_high"])
        self.assertIn("name", detected["categorical_high"])
        self.assertIn("type", detected["categorical_low"])
        self.assertIn("url", catalog["excluded_identifiers"])

    def test_camel_case_passenger_id_is_an_identifier(self) -> None:
        self.assertEqual(semantic_role("PassengerId", "integer"), "identifier")

    def test_sparse_business_measure_does_not_win_default_chart(self) -> None:
        inspection = {
            "ref": {"filename": "disasters.csv", "row_count": 100},
            "schema": [
                {"name": "Year", "physical_type": "integer"},
                {"name": "Disaster Group", "physical_type": "string"},
                {"name": "Total Deaths", "physical_type": "integer"},
                {"name": "Reconstruction Costs ('000 US$)", "physical_type": "integer"},
            ],
            "profile": {
                "Year": {"distinct_count": 50, "missing_fraction": 0.0},
                "Disaster Group": {"distinct_count": 3, "missing_fraction": 0.0},
                "Total Deaths": {"distinct_count": 60, "missing_fraction": 0.2},
                "Reconstruction Costs ('000 US$)": {"distinct_count": 5, "missing_fraction": 0.98},
            },
            "semantic_map": {
                "Year": {"role": "time"}, "Disaster Group": {"role": "category"},
                "Total Deaths": {"role": "measure"},
                "Reconstruction Costs ('000 US$)": {"role": "measure"},
            },
        }
        catalog = build_chart_catalog(inspection)
        self.assertEqual(catalog["recommended_charts"][0]["columns"], ["Year", "Total Deaths"])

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

    def test_inspect_tool_never_accepts_sample_rows(self) -> None:
        tool = next(item["function"] for item in TOOL_SCHEMAS
                    if item["function"]["name"] == "inspect_dataset")
        self.assertEqual(tool["parameters"]["properties"], {})
        self.assertEqual(tool["parameters"]["additionalProperties"], False)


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
