"""Contrôles de la qualité et des résultats calculés sur des données connues."""
import unittest
from pathlib import Path
from datacoach.lecture import lire
from datacoach.nettoyage import preparer
from datacoach.analyse import analyser
from datacoach.outils import agreger
from datacoach.formats import nombre, date

ROOT = Path(__file__).resolve().parents[1]

class EngineTests(unittest.TestCase):
    def test_sales_and_sensitivity(self):
        p = ROOT / "data/02_ventes.csv"
        d = preparer(lire(p.name, p.read_bytes()))
        r = analyser(d, p.name)
        self.assertEqual(r["sector"], "ventes")
        self.assertEqual(r["metrics"][0]["value"], 167550)
        self.assertEqual(r["suspects"], 1)
        alternative = analyser(d, p.name, scenario="without")
        self.assertEqual(alternative["metrics"][0]["value"], 137550)
        self.assertEqual(len(d.original), r["source_rows"])
        self.assertEqual(agreger(d, {"measure":"montant_total","operation":"sum"})["rows"][0]["value"], 167550)
        with self.assertRaises(ValueError):
            agreger(d, {"operation":"count","groups":["id_client"]})

    def test_ambiguous_formats(self):
        self.assertEqual(nombre("12,345"), (None, "ambigu"))
        self.assertEqual(nombre("12,345 FCFA", True), (12345, "convention_fcfa"))
        self.assertEqual(nombre("9"*400)[1], "invalide")
        self.assertEqual(date("08/09/2025", None)[1], "ambigu")

    def test_industrial_weighted_rate(self):
        raw = b"machine,production,defauts\nA,100,10\nB,900,9\nC,2,5\n"
        r = analyser(preparer(lire("prod.csv", raw)), "prod.csv")
        self.assertEqual(r["sector"], "industrie")
        self.assertAlmostEqual(r["metrics"][0]["value"], 1.9)

    def test_unknown_context(self):
        d = preparer(lire("data.csv", b"a,b\nx,y\nz,t\n"))
        self.assertEqual(analyser(d, "data.csv")["metrics"], [])

if __name__ == "__main__":
    unittest.main()
