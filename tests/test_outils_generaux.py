import unittest
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from datacoach.outils_generaux import traiter_demande
from server import app


class OutilsGenerauxTests(unittest.TestCase):
    def test_heure_sans_fichier(self):
        with TestClient(app) as client:
            for question in ("Quelle heure est-il ?", "Lis l’heure à Paris"):
                resultat = client.post("/api/chat", json={"message": question}).json()
                self.assertEqual(resultat["tools"], ["lire_heure"])
                self.assertRegex(resultat["answer"], r"\d{2} h \d{2}")

    @patch("datacoach.outils_generaux.httpx.get")
    def test_wikipedia(self, requete):
        requete.return_value = httpx.Response(200, request=httpx.Request("GET", "https://fr.wikipedia.org"),
            json={"query": {"pages": [{"title": "Dakar", "extract": "Dakar est la capitale du Sénégal."}]}})
        resultat = traiter_demande("Cherche Dakar sur Wikipédia")
        self.assertIn("https://fr.wikipedia.org/wiki/Dakar", resultat["answer"])
        self.assertEqual(requete.call_args.kwargs["params"]["gsrsearch"], "dakar")
        self.assertEqual(resultat["tools"], ["rechercher_wikipedia"])

    @patch("datacoach.outils_generaux.httpx.get", side_effect=httpx.ConnectError("hors ligne"))
    def test_wikipedia_hors_ligne(self, _requete):
        resultat = traiter_demande("Que dit Wikipédia sur Dakar ?")
        self.assertIn("momentanément inaccessible", resultat["answer"])

    def test_question_de_donnees_preservee(self):
        self.assertIsNone(traiter_demande("Quelle est la moyenne des ventes ?"))


if __name__ == "__main__":
    unittest.main()
