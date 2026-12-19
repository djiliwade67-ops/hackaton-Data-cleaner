"""Contrôles indépendants des calculs et des changements de périmètre."""
import unittest

import pandas as pd

from datacoach.analyse import analyser
from datacoach.diagnostic import examiner_biais
from datacoach.lecture import lire
from datacoach.nettoyage import preparer
from datacoach.registre import executer
from datacoach.visualisation import temporalite_ventes


def donnees(csv):
    return preparer(lire("test.csv", csv.encode()))


class Corrections(unittest.TestCase):
    def test_comparaison_des_prix_sur_marches_communs(self):
        csv = "date,market,commodity,unit,currency,priceflag,pricetype,price\n"
        for mois,prix in [(1,100),(2,120)]:
            for marche in ["Nord","Est","Sud"]:
                csv += f"2026-0{mois}-01,{marche},Mil,KG,XOF,actual,Retail,{prix}\n"
        csv += "2026-02-01,Ouest,Mil,KG,XOF,actual,Retail,500\n"
        csv += "2026-02-01,Nord,Mil,KG,XOF,actual,Wholesale,600\n"
        d = donnees(csv)
        self.assertNotIn("pricetype",d.numeriques)
        self.assertNotIn("priceflag",d.numeriques)
        r = analyser(d,"prix.csv")
        ligne = r["brief"][0]["prices"][0]
        self.assertEqual((ligne["markets"],ligne["change"]),(3,20))
        self.assertEqual(r["diagnostic"]["complete_rows"],8)

    def test_lignes_completes_sans_double_comptage(self):
        d = donnees("produit,montant_total,quantite\nA,12,1\nB,,\nC,9,2\n")
        r = analyser(d,"test.csv")
        self.assertEqual(r["diagnostic"]["complete_rows"],2)
        self.assertTrue(all(s["action"] and s["limit"] for s in r["brief"]))

    def test_unites_multiples(self):
        d = donnees("market,price,unit,date\n" + "".join(
            f"{lieu},{i+1},{unite},2026-0{i+1}-01\n"
            for lieu,unite in [("Nord","kg"),("Sud","litre")] for i in range(4)))
        r = analyser(d,"autre.csv")
        self.assertEqual(r["metrics"][0]["value"], 8)
        self.assertTrue(r["charts"])
        self.assertTrue(all(c["unit"] == "relevés" for c in r["charts"]))

    def test_prix_non_additif(self):
        d = donnees("produit,prix_unitaire,quantite\nA,10,4\nB,30,2\n")
        for outil, params in [
            ("agreger", {"operation":"sum"}),
            ("interroger_donnees", {"operation":"sum"}),
            ("sensibilite", {}),
            ("contribution", {"group":"produit"}),
            ("comparer_mois", {"date":"date", "before":"2025-01", "after":"2025-02"}),
        ]:
            with self.subTest(outil=outil), self.assertRaisesRegex(ValueError, "additivité"):
                executer(d, outil, dict(params, measure="prix_unitaire"))
        moyenne = executer(d, "agreger", {"operation":"mean", "measure":"prix_unitaire"})
        self.assertEqual(moyenne["rows"][0]["value"], 20)

    def test_inventaires_successifs(self):
        d = donnees("date_stock,stock,produit\n2026-01-01,10,A\n2026-02-01,8,A\n")
        r = analyser(d, "x")
        self.assertEqual(r["metrics"][0]["value"], 2)
        self.assertFalse(r["charts"])
        self.assertIn("suspendu", r["limits"][0])

    def test_statuts_distincts(self):
        d = donnees("statut_paiement,montant_paye\npending,7\nfailed,20\nunpaid,30\npaid,8\n")
        valeurs = {m["label"]:m["value"] for m in analyser(d,"x", "paiements")["metrics"]}
        self.assertEqual(valeurs["Montants en cours / attente"], 7)
        self.assertEqual(valeurs["Paiements échoués"], 20)
        self.assertEqual(valeurs["Impayés"], 30)

    def test_produit_inconnu(self):
        d = donnees("produit,montant_total\n,70\nA,20\nB,10\n")
        r = analyser(d, "x", "ventes")
        m = next(m for m in r["metrics"] if m["label"].startswith("Part du premier"))
        self.assertEqual((m["detail"],m["value"]), ("A",20))

    def test_repetition_incomplete(self):
        d = donnees("id_vente,produit,montant_total,ville\n1,A,12,\n2,A,12,\n")
        self.assertTrue(any("incomplètes" in a["titre"] for a in d.anomalies))
        self.assertEqual(analyser(d,"x",scenario="without")["rows"], 2)

    def test_series_longues(self):
        for n in (25, 301):
            df = pd.DataFrame({"date":pd.date_range("1990-01-01", periods=n, freq="MS"), "v":2})
            titre, serie = temporalite_ventes(df,"date","v")
            self.assertNotIn("mois", titre)
            self.assertLessEqual(len(serie), 24)
            self.assertEqual(sum(p["value"] for p in serie), 2*n)

    def test_couverture_independante_de_ordre(self):
        d = donnees("ville,region,site,canal,montant_total\n" + "A,A,A,A,12\n"*3 + "B,B,B,B,\n"*3)
        alertes = examiner_biais(d.propre, d)
        self.assertEqual(len(alertes), 4)
        self.assertEqual(alertes, examiner_biais(d.propre.iloc[:,::-1], d))
