import unittest
from pathlib import Path
from unittest.mock import patch

from datacoach.analyse import analyser
from datacoach.lecture import lire
from datacoach.nettoyage import preparer
from datacoach.selection_kpi import selectionner


class DashboardVisualisationsTests(unittest.TestCase):
    def test_ventes_preserve_plusieurs_formes(self):
        fichier = Path(__file__).resolve().parents[1] / "data" / "02_ventes.csv"
        donnees = preparer(lire(fichier.name, fichier.read_bytes()))
        rapport = analyser(donnees, fichier.name)
        types = {c["type"] for c in rapport["charts"] + rapport["decision_charts"]}
        self.assertTrue({"line", "donut", "bar", "pareto", "box"} <= types)
        self.assertTrue(rapport["brief"])
        self.assertTrue(rapport["recommendations"]["recommandations"])

    def test_complements_conservent_les_kpi_prioritaires(self):
        plans = [{"operation": op} for op in
                 ("evolution", "concentration", "disparite", "association", "association_categories")]
        types = dict(zip((p["operation"] for p in plans), ("line", "pareto", "box", "scatter", "heatmap")))

        def calcul(d, p, scenario):
            op = p["operation"]
            return {"metrics": [{"label":op, "display_label":op, "action":"Vérifier",
                                 "criticality":"À examiner", "formula":"f", "used":3,
                                 "excluded":0, "interpretation":"i"}],
                    "charts":[{"type":types[op]}]}

        with patch("datacoach.selection_kpi.plan_local", return_value=plans), \
             patch("datacoach.selection_kpi.valider_plans", return_value=[]), \
             patch("datacoach.selection_kpi.evaluer", side_effect=calcul):
            class Donnees:
                plan = {}
            resultat = selectionner(Donnees(), "", "current")
        self.assertEqual(len(resultat["decision_metrics"]), 3)
        self.assertEqual({c["type"] for c in resultat["decision_charts"]}, set(types.values()))
