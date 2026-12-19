"""Régressions de la V2 : qualité, mappings, preuves et outils de calcul."""
import unittest
from datacoach.lecture import lire
from datacoach.nettoyage import preparer
from datacoach.analyse import analyser
from datacoach.registre import executer

def data(texte, corrections=None):
    return preparer(lire("test.csv",texte.encode("utf-8")),corrections)

class AdvancedTests(unittest.TestCase):
    def test_duplicate_without_key(self):
        d = data("produit,montant_total\nA,10\nA,10\nB,20\n")
        self.assertEqual(len(d.propre),3)
        self.assertEqual(len(d.suspects),1)
        self.assertEqual(analyser(d,"x.csv")["metrics"][0]["value"],40)
        self.assertEqual(analyser(d,"x.csv",scenario="without")["metrics"][0]["value"],30)

    def test_exact_duplicate_with_key(self):
        d = data("id_vente,produit,montant_total\n1,A,10\n1,A,10\n2,B,20\n")
        self.assertEqual(len(d.propre),2)
        self.assertEqual(len(d.original),3)

    def test_conflicting_key_preserved(self):
        d = data("id_vente,produit,montant_total\n1,A,10\n1,A,12\n2,B,20\n")
        self.assertEqual(len(d.propre),3)
        self.assertTrue(any("Identifiants répétés" in a["titre"] for a in d.anomalies))

    def test_english_aliases(self):
        d = data("product,sales_amount,sale_date\nA,100,2026-01-10\nB,300,2026-02-12\n")
        r = analyser(d,"x.csv")
        self.assertEqual(r["sector"],"ventes")
        self.assertEqual(r["metrics"][0]["value"],400)
        self.assertEqual(d.mapping["sales_amount"],"montant_total")
        self.assertIn("sales_amount",d.original.columns)

    def test_mapping_unknown_objective(self):
        d = data("ligne,mesure_xyz,exigence\nA,12,10\nB,8,10\nC,11,10\n",
                 {"mesure_xyz":"mesure","exigence":"cible_minimale","ligne":"groupe"})
        r = analyser(d,"x.csv")
        self.assertAlmostEqual(r["metrics"][0]["value"],66.6667,places=3)
        self.assertEqual(r["metrics"][1]["value"],1)

    def test_personal_mapping_forbidden(self):
        with self.assertRaises(ValueError):
            data("email,montant_total\na@b.fr,20\n",{"email":"mesure"})

    def test_mixed_currency_excluded(self):
        d = data("produit,montant_total\nA,100 EUR\nB,200 FCFA\n")
        self.assertTrue(d.propre.montant_total.isna().all())
        self.assertIsNone(analyser(d,"x.csv")["metrics"][0]["value"])

    def test_pareto_full_denominator(self):
        d = data("produit,montant_total\nA,50\nB,30\nC,20\n")
        r = executer(d,"contribution",{"measure":"montant_total","group":"produit"})
        self.assertEqual(r["categories_80"],2)
        self.assertAlmostEqual(r["rows"][1]["cumulative"],80)
        self.assertEqual(r["total"],100)

    def test_weighted_ratio(self):
        d = data("machine,production,defauts\nA,100,10\nB,900,9\nC,2,5\n")
        r = executer(d,"ratio_pondere",{"numerator":"defauts","denominator":"production","group":"machine"})
        self.assertAlmostEqual(r["total"]["rate"],1.9)
        self.assertEqual(r["excluded"],1)

    def test_period_gap_not_zero(self):
        d = data("date_vente,produit,montant_total\n2026-01-01,A,100\n2026-02-01,B,200\n")
        r = executer(d,"comparer_mois",{"measure":"montant_total","date":"date_vente","before":"2026-01","after":"2026-02","group":"produit"})
        self.assertEqual(r["total"]["delta"],100)
        self.assertTrue(all(x["delta"] is None for x in r["rows"]))

    def test_coverage_gap(self):
        d = data("produit,montant_total\nA,10\nA,20\nA,30\nB,10\nB,\nB,\n")
        # duplicate without key retained, so denominator is unchanged
        r = analyser(d,"x.csv")
        self.assertTrue(r["diagnostic"]["bias_checks"])

    def test_duplicate_headers_rejected(self):
        with self.assertRaises(ValueError):
            data("prix,prix\n1,2\n")

    def test_invalid_row_rejected(self):
        with self.assertRaises(ValueError):
            data("produit,montant_total\nA,10,20\n")

    def test_sensitivity_tool(self):
        d = data("produit,montant_total\nA,10\nA,10\nB,20\n")
        r = executer(d,"sensibilite",{"measure":"montant_total"})
        self.assertEqual((r["observed"],r["simulated"],r["delta"]),(40,30,-10))
