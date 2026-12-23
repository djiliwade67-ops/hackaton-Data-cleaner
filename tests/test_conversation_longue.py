import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from datacoach import sessions
from server import app


@patch("agent.pret", return_value=False)
class ConversationLongueTests(unittest.TestCase):
    def test_fils_long_sur_plusieurs_structures(self, _pret):
        jeux = [
            ("atelier,brillance,date_mesure\nEst,3,2025-01-01\nOuest,9,2025-02-01\nEst,5,2025-02-02\n", "brillance", "atelier"),
            ("site,temperature,date_releve\nNord,12,2025-01-01\nSud,20,2025-02-01\nNord,14,2025-02-02\n", "temperature", "site"),
            ("produit,montant_total,date_vente\nA,10,2025-01-01\nB,50,2025-02-01\nA,20,2025-02-02\n", "montant total", "produit"),
        ]
        with TestClient(app) as client:
            for contenu, mesure, axe in jeux:
                with self.subTest(axe=axe):
                    sid = client.post("/api/import", files={"fichier":("source.csv", contenu.encode())}).json()["session"]
                    self.addCleanup(sessions.retirer, sid)
                    def ask(question, fil="conversation-1"):
                        response = client.post("/api/chat", json={"session_id":sid,"conversation_id":fil,
                            "message":question,"local_only":True})
                        self.assertEqual(response.status_code, 200, response.text)
                        return response.json()
                    initial = ask(f"Moyenne de {mesure} par {axe}")
                    self.assertIn("analysis", initial)
                    for _ in range(22):
                        ask("Bonjour")
                    top = ask("Et pour celui-là ?")
                    self.assertTrue(top["analysis"]["filters"])
                    self.assertEqual(top["trace"]["lignes_utilisees"], top["trace"]["lignes_filtrees"])
                    autre = ask("Et pour les autres ?")
                    self.assertEqual(autre["analysis"]["filters"][0]["operator"], "ne")
                    annule = ask("Annule le dernier filtre")
                    self.assertEqual(annule["analysis"]["filters"], [])
                    retour = ask("Reviens au calcul précédent")
                    self.assertIn("analysis", retour)
                    periode = ask("Compare avec le mois précédent")
                    self.assertIn("comparer_periodes", periode["tools"])
                    self.assertEqual(periode["trace"]["periodes"], ["2025-01", "2025-02"])
                    variation = ask("Pourquoi ça baisse ?")
                    self.assertIn("ne se confirme pas", variation["answer"])
                    explicite = ask("Pour " + ("Est" if axe == "atelier" else "Nord" if axe == "site" else "A"))
                    self.assertEqual(explicite["analysis"]["filters"][0]["operator"], "eq")
                    self.assertIn("Préférence", ask("Réponds brièvement")["answer"])
                    autre_fil = ask("Et pour celui-là ?", "conversation-2")
                    self.assertIn("Aucun calcul", autre_fil["answer"])

    def test_ambiguite_et_periodes_absentes(self, _pret):
        with TestClient(app) as client:
            sid = client.post("/api/import", files={"fichier":("a.csv", b"site,score\nA,5\nB,5\n")}).json()["session"]
            self.addCleanup(sessions.retirer, sid)
            def ask(q):
                return client.post("/api/chat", json={"session_id":sid,"conversation_id":"fil-ambigu",
                                                       "message":q,"local_only":True}).json()
            ask("Moyenne de score par site")
            self.assertIn("Plusieurs résultats", ask("Pourquoi celui-là ?")["answer"])
            self.assertIn("date", ask("Compare avec le mois précédent")["answer"])
