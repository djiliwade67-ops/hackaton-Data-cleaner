import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from datacoach import sessions
from datacoach.lecture import lire
from datacoach.nettoyage import preparer
from datacoach.relances import proposer_relances, executer_relance, repondre_adaptatif
from server import app


class RelancesTests(unittest.TestCase):
    def setUp(self):
        self.d = preparer(lire("mesures.csv", b"atelier,finition,brillance,date_mesure\nEst,Mat,3,2025-01-01\nEst,Lisse,5,2025-02-01\nOuest,Mat,7,2025-01-02\nOuest,Lisse,9,2025-02-02\n"))

    def test_colonnes_reelles_et_calculs_executables(self):
        suggestions = proposer_relances(self.d)
        self.assertTrue(suggestions)
        for s in suggestions:
            resultat = executer_relance(self.d, "current", s["analysis"])
            self.assertIn("interroger_donnees", resultat["tools"])
            self.assertIn("brillance", s["analysis"]["measure"])
        self.assertTrue(any("atelier" in s["question"] for s in suggestions))

    def test_conserve_filtres_et_evite_repetition(self):
        plan = {"operation":"mean", "measure":"brillance", "groups":["atelier"], "visual":"table",
                "filters":[{"column":"atelier", "operator":"eq", "value":"Est"}]}
        historique = [{"role":"user", "content":"Moyenne de brillance par finition"}]
        suggestions = proposer_relances(self.d, analyse=plan, historique=historique)
        self.assertTrue(suggestions)
        for s in suggestions:
            self.assertEqual(s["analysis"]["filters"], plan["filters"])
            self.assertNotEqual(s["question"].lower(), historique[0]["content"].lower())
            executer_relance(self.d, "current", s["analysis"])

    @patch("agent.pret", return_value=False)
    def test_chat_actualise_les_relances(self, _pret):
        with TestClient(app) as client:
            raw = b"atelier,finition,brillance\nEst,Mat,3\nEst,Lisse,5\nOuest,Mat,7\nOuest,Lisse,9\n"
            importation = client.post("/api/import", files={"fichier":("a.csv", raw)}).json()
            sid = importation["session"]
            self.addCleanup(sessions.retirer, sid)
            suggestion = importation["report"]["relances"][0]
            reponse = client.post("/api/chat", json={"session_id":sid, "message":suggestion["question"],
                                                     "relance":suggestion["analysis"]})
            self.assertEqual(reponse.status_code, 200, reponse.text)
            resultat = reponse.json()
            self.assertIn("relances", resultat)
            self.assertNotIn(suggestion["question"], [s["question"] for s in resultat["relances"]])
            mauvais = client.post("/api/chat", json={"session_id":sid, "message":"Test", "relance":{
                "operation":"mean", "measure":"inconnue", "groups":["atelier"]}})
            self.assertEqual(mauvais.status_code, 422)

    def test_mesure_seule(self):
        d = preparer(lire("mesure.csv", b"temperature\n12\n15\n18\n"))
        suggestions = proposer_relances(d)
        self.assertTrue(suggestions)
        for s in suggestions:
            self.assertIn("answer", executer_relance(d, "current", s["analysis"]))

    def test_question_adaptative_utilise_sa_preuve(self):
        rapport = {"adaptive_questions":[{"question":"Que révèle le ratio admis / inscrits ?"}],
                   "evidence":[{"id":"ratio_adaptatif", "method":"Paires valides", "result":{
                       "total":{"rate":75, "numerator":3, "denominator":4, "used":2}}}]}
        resultat = repondre_adaptatif("Que révèle le ratio admis / inscrits ?", rapport)
        self.assertIn("75 %", resultat["answer"])
        self.assertIsNone(repondre_adaptatif("Une autre question", rapport))

    @patch("agent.pret", return_value=False)
    def test_relances_recommandations(self, _pret):
        with TestClient(app) as client:
            r = client.post("/api/import", files={"fichier":("ventes.csv", b"produit,montant_total\nA,10\nA,10\nB,20\n")}).json()
            sid = r["session"]
            self.addCleanup(sessions.retirer, sid)
            reponse = client.post("/api/chat", json={"session_id":sid,"message":"Quelles sont les recommandations ?"}).json()
            suggestion = reponse["relances"][0]["question"]
            self.assertTrue(suggestion.startswith("Explique la recommandation"))
            suite = client.post("/api/chat", json={"session_id":sid,"message":suggestion}).json()
            self.assertTrue(suite["relances"][0]["question"].startswith("Prépare un plan"))
