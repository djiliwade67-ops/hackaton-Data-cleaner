"""Tests de régression sur le parsing numérique/dates et les unités."""
import unittest
from pathlib import Path
import pandas as pd
from datacoach_v2.backend.validated.datacoach_core.devises import identifier
from datacoach_v2.backend.validated.datacoach_core.formats import date, nombre
from datacoach_v2.backend.validated.datacoach_core.lecture import lire
from datacoach_v2.backend.validated.datacoach_core.nettoyage import preparer

ROOT = Path(__file__).resolve().parents[1]


class ParsingRegressionsTests(unittest.TestCase):
    def test_decimaux_inferieurs_a_un_non_ambigus(self):
        self.assertEqual(nombre("0.098"), (0.098, "ok"))
        self.assertEqual(nombre("-0.098"), (-0.098, "ok"))
        self.assertEqual(nombre("0,456"), (0.456, "ok"))
        self.assertEqual(nombre("1,750"), (None, "ambigu"))
        self.assertEqual(nombre("1,750", True), (1750.0, "convention_fcfa"))

    def test_montants_fcfa_decimaux_acceptes(self):
        self.assertEqual(nombre("124.75", True), (124.75, "ok"))
        self.assertEqual(nombre("124,75", True), (124.75, "ok"))

    def test_dates_iso_avec_millisecondes_et_fuseau(self):
        self.assertEqual(date("2025-01-15T10:20:30.123Z", None), (pd.Timestamp("2025-01-15"), "ok"))
        self.assertEqual(date("2025-01-15 10:20:30+00:00", None), (pd.Timestamp("2025-01-15"), "ok"))

    def test_devise_nom_colonne_compact(self):
        self.assertEqual(identifier("usdprice", pd.Series(["0.35"])), {"USD"})
        self.assertEqual(identifier("eur_price", pd.Series(["12"])), {"EUR"})
        self.assertEqual(identifier("price", pd.Series(["100"])), set())

    def test_wfp_reel_sans_faux_positif_ambigu(self):
        chemin = ROOT / "examples" / "v1" / "wfp_food_prices_sen.csv"
        if not chemin.is_file():
            self.skipTest("wfp_food_prices_sen.csv absent")
        donnees = preparer(lire(chemin.name, chemin.read_bytes()))
        self.assertEqual(int(donnees.propre["price"].notna().sum()), 52021)
        self.assertEqual(int(donnees.propre["usdprice"].notna().sum()), 52021)
        self.assertEqual(donnees.unites["usdprice"], "USD")
        self.assertFalse(any("ambigu" in a["titre"].lower() for a in donnees.anomalies))


if __name__ == "__main__":
    unittest.main()

