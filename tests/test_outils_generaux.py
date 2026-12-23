import unittest
import json
import os
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from datacoach.outils_generaux import traiter_demande
from server import app
import agent


class OutilsGenerauxTests(unittest.TestCase):
    def test_gemini_appel_natif_sans_fichier(self):
        reponse = httpx.Response(200, request=httpx.Request("POST", "https://example.invalid"),
            json={"choices": [{"message": {"tool_calls": [{"id": "1", "type": "function",
                "function": {"name": "lire_heure", "arguments": json.dumps({"lieu": "Tokyo"})}}]}}]})
        with patch.object(agent, "FOURNISSEUR", "gemini"), patch.dict(os.environ, GEMINI_API_KEY="test"), \
                patch("agent.httpx.Client") as client:
            post = client.return_value.__enter__.return_value.post
            post.return_value = reponse
            resultat = agent.repondre("Peux-tu me donner l'heure à Tokyo ?", [])
        noms = {o["function"]["name"] for o in post.call_args.kwargs["json"]["tools"]}
        self.assertTrue({"lire_heure", "rechercher_wikipedia"} <= noms)
        self.assertEqual(resultat["tools"], ["lire_heure"])
        self.assertIn("Tokyo", resultat["answer"])

    @patch("datacoach.outils_generaux.httpx.get")
    def test_gemini_wikipedia_natif(self, requete):
        requete.return_value = httpx.Response(200, request=httpx.Request("GET", "https://fr.wikipedia.org"),
            json={"query": {"pages": [{"title": "Dakar", "extract": "Capitale du Sénégal."}]}})
        reponse = httpx.Response(200, request=httpx.Request("POST", "https://example.invalid"),
            json={"choices": [{"message": {"tool_calls": [{"id": "2", "type": "function",
                "function": {"name": "rechercher_wikipedia", "arguments": '{"sujet":"Dakar"}'}}]}}]})
        with patch.object(agent, "FOURNISSEUR", "gemini"), patch.dict(os.environ, GEMINI_API_KEY="test"), \
                patch("agent.httpx.Client") as client:
            client.return_value.__enter__.return_value.post.return_value = reponse
            resultat = agent.repondre("Renseigne-moi sur Dakar avec une source encyclopédique", [])
        self.assertEqual(resultat["tools"], ["rechercher_wikipedia"])
        self.assertIn("https://fr.wikipedia.org/wiki/Dakar", resultat["answer"])

    def test_gemini_catalogue_avec_fichier(self):
        from datacoach.lecture import lire
        from datacoach.nettoyage import preparer
        from datacoach.analyse import analyser
        donnees = preparer(lire("ventes.csv", b"produit,montant_total\nA,10\nB,20\n"))
        rapport = analyser(donnees, "ventes.csv")
        reponse = httpx.Response(200, request=httpx.Request("POST", "https://example.invalid"),
            json={"choices": [{"message": {"tool_calls": [{"id": "3", "type": "function",
                "function": {"name": "lire_heure", "arguments": '{"lieu":"Paris"}'}}]}}]})
        with patch.object(agent, "FOURNISSEUR", "gemini"), patch.dict(os.environ, GEMINI_API_KEY="test"), \
                patch("agent.httpx.Client") as client:
            post = client.return_value.__enter__.return_value.post
            post.return_value = reponse
            resultat = agent.repondre("Calcule la moyenne des ventes", [], donnees, rapport)
        noms = {o["function"]["name"] for o in post.call_args.kwargs["json"]["tools"]}
        self.assertTrue({"interroger_donnees", "lire_heure", "rechercher_wikipedia"} <= noms)
        self.assertEqual(resultat["tools"], ["lire_heure"])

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
