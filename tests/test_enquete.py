import unittest
from datacoach.enquete import enqueter
from datacoach.lecture import lire
from datacoach.nettoyage import preparer
from datacoach.verification import verifier


def source(csv):
    return preparer(lire("demo.csv",csv.encode()))


class Enquete(unittest.TestCase):
    def setUp(self):
        self.d=source("date_vente,produit,quantite,prix_unitaire\n2025-01-01,A,4,10\n2025-01-02,B,2,10\n2025-02-01,A,1,10\n2025-02-02,B,2,10\n")

    def test_choix(self):
        q="Pourquoi mes ventes diminuent-elles ?"
        r=enqueter(q,self.d,"current")
        self.assertEqual(r["clarification"]["kind"],"measure")
        r=enqueter(q,self.d,"current",{"measure":"montant_total"})
        self.assertIn("Baisse observée",r["answer"])
        self.assertIn("A contribue",r["answer"])
        self.assertIn("quantités représente -30",r["answer"])
        self.assertEqual([x["value"] for x in r["charts"][0]["values"]],[60,30])

    def test_premisse(self):
        r=enqueter("Pourquoi mon chiffre d’affaires augmente-t-il ?",self.d,"current")
        self.assertIn("ne se confirme pas",r["answer"])

    def test_metier_inconnu(self):
        d=source("date_mesure,brillance\n2025-01-01,10\n2025-01-02,20\n2025-03-01,8\n")
        r=enqueter("Explique la baisse de la brillance",d,"current")
        self.assertIn("Moyenne",r["answer"])
        self.assertIn("pas consécutives",r["answer"])
        self.assertEqual(r["charts"][0]["values"][0]["value"],15)

    def test_chiffres(self):
        p=[{"resultat":{"rows":[{"value":1234.56}],"limit":50}}]
        self.assertTrue(verifier("Total de 1 234,56",p))
        self.assertFalse(verifier("Total de 50",p))
        self.assertFalse(verifier("Hausse de 1234,56 %",p))
        self.assertFalse(verifier("Total de 9999",p))
