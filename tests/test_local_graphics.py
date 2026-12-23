import unittest
from pathlib import Path

import agent
from datacoach.lecture import lire
from datacoach.nettoyage import preparer


class GraphiquesLocauxTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fichier = Path(__file__).resolve().parents[1] / "data" / "02_ventes.csv"
        cls.donnees = preparer(lire(fichier.name, fichier.read_bytes()))

    def test_barres_montant_par_produit_sans_modele(self):
        resultat = agent.graphique_local(
            "Montre un diagramme en barres du montant des ventes par produit",
            [], self.donnees,
        )
        self.assertEqual(resultat["mode"], "local")
        graphique = resultat["charts"][0]
        self.assertEqual(graphique["type"], "bar")
        valeurs = {item["label"]: item["value"] for item in graphique["values"]}
        self.assertEqual(valeurs["Riz parfumé"], 105000)

    def test_circulaire_chiffre_affaires_par_produit(self):
        resultat = agent.graphique_local(
            "Répartition du chiffre d’affaires par produit en diagramme circulaire",
            [], self.donnees,
        )
        self.assertEqual(resultat["charts"][0]["type"], "donut")

    def test_comptage_par_produit(self):
        resultat = agent.graphique_local(
            "Fais un diagramme en barres des ventes par produit", [], self.donnees,
        )
        self.assertEqual(resultat["charts"][0]["type"], "bar")
        self.assertEqual(resultat["charts"][0]["values"][0]["label"], "Riz parfumé")

    def test_nuage_de_points_entre_deux_mesures(self):
        resultat = agent.graphique_local(
            "Fais un nuage de points entre la quantité et le montant total",
            [], self.donnees,
        )
        graphique = resultat["charts"][0]
        self.assertEqual(graphique["type"], "scatter")
        self.assertEqual(graphique["x_label"], "quantité")
        self.assertEqual(graphique["y_label"], "montant total (FCFA)")
        self.assertEqual(len(graphique["points"]), 13)


if __name__ == "__main__":
    unittest.main()
