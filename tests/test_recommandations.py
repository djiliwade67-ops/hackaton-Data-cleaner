import unittest
import json
import os
from unittest.mock import patch

import httpx
import agent
from fastapi.testclient import TestClient

from datacoach import sessions
from datacoach.lecture import lire
from datacoach.nettoyage import preparer
from datacoach.recommandations import (construire_recommandations, identifiant_demande,
                                      planifier_action, evaluer_cible, plan_demande)
from datacoach.registre import executer, OUTILS
from server import app


class RecommandationsTests(unittest.TestCase):
    def test_gemini_appelle_les_outils(self):
        from datacoach.analyse import analyser
        d = preparer(lire("ventes.csv", b"produit,montant_total\nA,10\nB,20\n"))
        rapport = analyser(d, "ventes.csv")
        def reponse(message):
            return httpx.Response(200, request=httpx.Request("POST", "https://example.invalid"),
                                  json={"choices":[{"message":message}]})
        appel = reponse({"tool_calls":[{"id":"1", "type":"function", "function":{
            "name":"recommander_actions", "arguments":json.dumps({"limite":2})}}]})
        with patch.object(agent, "FOURNISSEUR", "gemini"), patch.dict(os.environ, GEMINI_API_KEY="test"), \
                patch("agent.httpx.Client") as client:
            post = client.return_value.__enter__.return_value.post
            post.side_effect = [appel, reponse({"content":"Vérifiez les justificatifs avant de décider."})]
            resultat = agent.repondre("Comment agir sur les résultats ?", [], d, rapport)
        noms = {o["function"]["name"] for o in post.call_args_list[0].kwargs["json"]["tools"]}
        self.assertTrue({"recommander_actions", "planifier_action", "evaluer_cible", "comparer_recommandations"} <= noms)
        self.assertIn("recommander_actions", resultat["tools"])

    def test_classement_et_limites(self):
        rapport = {"scenario":"current", "diagnostic":{"suspects":2, "coverage":[
            {"column":"prix", "available":3, "total":5}]}, "actions":[
            {"title":"Examiner les stocks", "detail":"Vérifier les inventaires", "priority":"Prioritaire"}]}
        resultat = construire_recommandations(rapport, limite=2)["recommandations"]
        self.assertEqual([r["id"] for r in resultat], ["doublons", "couverture-0"])
        self.assertIn("3 valeurs", resultat[1]["preuve"])
        with self.assertRaises(ValueError):
            construire_recommandations(rapport, limite=0)

    def test_objectif_departage_les_actions(self):
        rapport = {"actions":[{"title":"Examiner les stocks", "detail":"Vérifier les inventaires"},
                               {"title":"Examiner les paiements", "detail":"Vérifier les règlements"}]}
        resultat = construire_recommandations(rapport, "paiements", 1)
        self.assertEqual(resultat["recommandations"][0]["id"], "action-1")

    def test_registre_et_explication(self):
        d = preparer(lire("ventes.csv", b"produit,montant_total\nA,10\nA,10\nB,20\n"))
        resultat = executer(d, "recommander_actions", {"limite":2})
        self.assertTrue(resultat["recommandations"])
        ident = resultat["recommandations"][0]["id"]
        detail = executer(d, "expliquer_recommandation", {"id":ident})
        self.assertEqual(detail["recommandation"]["id"], ident)
        with self.assertRaises(ValueError):
            executer(d, "expliquer_recommandation", {"id":"inconnu"})
        with self.assertRaises(ValueError):
            executer(d, "recommander_actions", {"limite":True})
        noms = {o["function"]["name"] for o in OUTILS}
        self.assertTrue({"recommander_actions", "expliquer_recommandation"} <= noms)

    def test_plan_et_scenarios(self):
        d = preparer(lire("ventes.csv", b"produit,montant_total\nA,10\nA,10\nB,20\n"))
        rec = executer(d, "recommander_actions", {"limite":10})["recommandations"][0]
        plan = executer(d, "planifier_action", {"id":rec["id"], "responsable":"Équipe", "echeance":"Vendredi"})
        self.assertEqual(plan["responsable"], "Équipe")
        self.assertEqual(plan["statut"], "À valider")
        self.assertEqual(len(plan["etapes"]), 3)
        comparaison = executer(d, "comparer_scenarios", {})
        self.assertEqual(comparaison["scenarios"], ["current", "without"])
        self.assertEqual(comparaison["observed"], len(d.propre))
        classement = executer(d, "comparer_recommandations", {})
        self.assertTrue(classement["comparaison"])
        doublons = next(x for x in classement["comparaison"] if x["titre"] == "Confirmer les répétitions possibles")
        self.assertIsNone(doublons["rang_sans_repetitions"])
        self.assertEqual(plan_demande("Prépare un plan d’action pour la recommandation doublons"), "doublons")

    def test_cible_explicitement_fournie(self):
        indicateur = {"label":"Taux", "value":8, "unit":"%"}
        self.assertTrue(evaluer_cible(indicateur, 10, "maximum")["atteinte"])
        self.assertFalse(evaluer_cible(indicateur, 10, "minimum")["atteinte"])
        self.assertEqual(evaluer_cible(indicateur, 10, "minimum")["ecart_signe"], -2)
        with self.assertRaises(ValueError):
            evaluer_cible(indicateur, float("nan"), "minimum")
        with self.assertRaises(ValueError):
            evaluer_cible({"value":None}, 1, "minimum")

    def test_cible_registre_et_unite(self):
        d = preparer(lire("ventes.csv", b"produit,montant_total\nA,10\nB,20\n"))
        indicateurs = executer(d, "recommander_actions", {})["indicateurs"]
        indicateur = next(i for i in indicateurs if i["unite"] == "%")
        args = {"id":indicateur["id"], "cible":50, "sens":"maximum", "unite":"%"}
        resultat = executer(d, "evaluer_cible", args)
        self.assertEqual(resultat["observe"], indicateur["valeur"])
        with self.assertRaises(ValueError):
            executer(d, "evaluer_cible", {**args, "unite":"EUR"})

    @patch("agent.pret", return_value=False)
    def test_chat_et_identifiant(self, _pret):
        with TestClient(app) as client:
            sid = client.post("/api/import", files={"fichier":("ventes.csv", b"produit,montant_total\nA,10\nB,20\n")}).json()["session"]
            self.addCleanup(sessions.retirer, sid)
            r = client.post("/api/chat", json={"session_id":sid,"message":"Quelles sont les recommandations ?"}).json()
            self.assertEqual(r["tools"], ["recommander_actions"])
            ident = r["recommendations"]["recommandations"][0]["id"]
            self.assertEqual(identifiant_demande(f"Explique la recommandation {ident}"), ident)
            detail = client.post("/api/chat", json={"session_id":sid,"message":f"Explique la recommandation {ident}"}).json()
            self.assertEqual(detail["tools"], ["expliquer_recommandation"])
