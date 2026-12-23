import unittest

from datacoach.analyse import analyser
from datacoach.lecture import lire
from datacoach.nettoyage import preparer


class BilanNettoyageTests(unittest.TestCase):
    def test_operations_et_scenario(self):
        contenu = (b"id_vente,produit,quantite,prix_unitaire,statut,date_vente\n"
                   b"1,A,2,10,Paid,2025-01-01\n"
                   b"1,A,2,10,Paid,2025-01-01\n"
                   b"2,B,3,20,Pending,2025-01-02\n"
                   b"3,B,3,20,Pending,2025-01-02\n")
        d = preparer(lire("ventes.csv", contenu))
        courant = analyser(d, "ventes.csv")["quality_audit"]
        sans = analyser(d, "ventes.csv", scenario="without")["quality_audit"]
        self.assertEqual(courant["lignes_source"], 4)
        self.assertEqual(courant["exactes_retirees"], 1)
        self.assertEqual(courant["lignes_copie"], 3)
        self.assertEqual(sans["lignes_utilisees"], 2)
        operations = {o["operation"] for o in sans["operations"]}
        self.assertTrue({"Conversion numérique", "Conversion des dates", "Harmonisation des statuts",
                         "Déduplication exacte", "Colonne calculée", "Exclusion du scénario"} <= operations)
        montant = next(c for c in sans["colonnes"] if c["colonne"] == "montant_total")
        self.assertIsNone(montant["avant"])
        self.assertEqual(montant["utilise"], 2)

    def test_valeurs_invalides_non_imputees(self):
        d = preparer(lire("mesures.csv", b"temperature,date_mesure\n12,2025-01-01\nbad,invalid\n"))
        r = analyser(d, "mesures.csv")["quality_audit"]
        temperature = next(c for c in r["colonnes"] if c["colonne"] == "temperature")
        self.assertEqual(temperature["avant"], 2)
        self.assertEqual(temperature["apres"], 1)
        self.assertEqual(temperature["absents"], 1)
