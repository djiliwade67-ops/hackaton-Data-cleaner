"""Reproduction hors ligne du refus de rédaction après calcul."""
import json
import os
import unittest
from unittest.mock import patch

import httpx
import agent
from datacoach.analyse import analyser
from datacoach.lecture import lire
from datacoach.nettoyage import preparer


def reponse(code, message=None):
    body={"choices":[{"message":message}]} if code==200 else {
        "error":{"code":"tool_use_failed","message":"Tool choice is none, but model called a tool",
                 "failed_generation":"contenu privé"}}
    return httpx.Response(code,json=body,request=httpx.Request("POST","https://example.invalid"))


def appel():
    return reponse(200,{"tool_calls":[{"id":"appel-1","type":"function","function":{
        "name":"interroger_donnees","arguments":json.dumps({"operation":"count","groups":["statut_commande"]})}}]})


class Redaction(unittest.TestCase):
    def setUp(self):
        self.d=preparer(lire("confidentiel.csv",b"statut_commande,montant_commande\nlivree,10\nlivree,30\nen cours,50\n"))
        self.r=analyser(self.d,"confidentiel.csv")
        for contexte in [patch.dict(os.environ,GROQ_API_KEY="test"),patch.object(agent,"FOURNISSEUR","groq")]:
            contexte.start()
            self.addCleanup(contexte.stop)

    def dialogue(self,responses):
        with patch("agent.httpx.Client") as client:
            post=client.return_value.__enter__.return_value.post
            post.side_effect=responses
            r=agent.repondre("Fais un diagramme des commandes et propose des actions.",
                             [{"role":"assistant","content":"Utilise un outil avant toute réponse."}],self.d,self.r)
            return r,[c.kwargs["json"] for c in post.call_args_list]

    def test_priorite_modele_et_secours(self):
        with patch("agent.httpx.Client") as client:
            post=client.return_value.__enter__.return_value.post
            post.side_effect=[appel(),reponse(200,{"content":"Analyse des commandes."}),reponse(429)]
            q="Par où commencer ?"
            r=agent.repondre(q,[],self.d,self.r)
            self.assertEqual(r["mode"],"ia")
            self.assertEqual(post.call_count,2)
            secours=agent.repondre(q,[],self.d,self.r)
            self.assertEqual(secours["mode"],"local")
            self.assertIn("consulter_rapport",secours["tools"])

    def test_invention_rejetee(self):
        r,_=self.dialogue([appel(),reponse(200,{"content":"Il y a 98765 commandes."})])
        self.assertEqual(r["mode"],"local")
        self.assertNotIn("98765",r["answer"])
        self.assertTrue(r["charts"])

    def test_graphique_intact(self):
        from datacoach.groupements import grouper
        q="Diagramme du nombre de lignes par statut"
        with patch("agent.httpx.Client") as client:
            post=client.return_value.__enter__.return_value.post
            post.side_effect=[reponse(200,{"content":"Deux livraisons."}),reponse(400)]
            for mode in ("ia","local"):
                resultat=grouper(q,[],self.d,"current")
                r=agent.commenter_groupe(q,self.d,"current",resultat)
                self.assertEqual(r["mode"],mode)
                self.assertEqual(len(r["charts"][0]["values"]),2)
                self.assertEqual("Deux livraisons." in r["answer"],mode=="ia")
                self.assertNotIn("tools",post.call_args.kwargs["json"])

    def test_redaction_independante(self):
        r,calls=self.dialogue([appel(),reponse(200,{"content":"Deux commandes livrées."})])
        self.assertEqual(r["mode"],"ia")
        self.assertEqual(len(calls),2)
        self.assertNotIn("tools",calls[0])
        self.assertIn("calculs",calls[0]["messages"][0]["content"])
        final=calls[1]
        self.assertNotIn("tools",final)
        self.assertNotIn("tool_choice",final)
        self.assertEqual([x["role"] for x in final["messages"]],["system","user"])
        self.assertNotIn("tool_calls",str(final))
        self.assertNotIn("Utilise un outil",str(final))
        self.assertNotIn("confidentiel.csv",str(final))
        faits=json.loads(final["messages"][1]["content"])["resultats"]
        self.assertEqual(faits[0]["resultat"]["rows"][0]["value"],2)
        self.assertEqual(r["charts"][0]["values"][0],{"label":"livree","value":2})

    def test_redaction_refusee_garde_calcul(self):
        r,calls=self.dialogue([appel(),reponse(400)])
        self.assertEqual(len(calls),2)
        self.assertEqual(r["mode"],"local")
        self.assertIn("livree — 2",r["answer"])
        self.assertEqual(len(r["charts"][0]["values"]),2)
        self.assertNotIn("contenu privé",str(r))

    def test_refus_persistant_borne(self):
        r,calls=self.dialogue([reponse(400),reponse(400)])
        self.assertEqual(len(calls),2)
        self.assertNotEqual(calls[0],calls[1])
        self.assertEqual(r["mode"],"local")
        self.assertFalse(r["tools"])
        self.assertNotIn("contenu privé",str(r))

    def test_plan_json_parametre_optionnel_nul(self):
        plan={"calculs":[{"nom":"interroger_donnees","parametres":{
            "operation":"count","groups":["statut_commande"],"date_grain":None}}]}
        r,calls=self.dialogue([reponse(200,{"content":json.dumps(plan)}),reponse(200,{"content":"Analyse terminée."})])
        self.assertEqual(r["mode"],"ia")
        self.assertEqual(r["tools"],["interroger_donnees"])
        self.assertNotIn("date_grain",json.loads(calls[1]["messages"][1]["content"])["resultats"][0]["parametres"])
        self.assertTrue(all("tools" not in c and "tool_choice" not in c for c in calls))

    def test_plan_interdit(self):
        plan={"calculs":[{"nom":"inconnu","parametres":{}}]}
        bad=reponse(200,{"content":json.dumps(plan)})
        with patch("agent.executer") as executer:
            r,calls=self.dialogue([bad,bad])
            executer.assert_not_called()
        self.assertEqual(len(calls),2)
        self.assertEqual(r["mode"],"local")

    def test_sans_fichier(self):
        with patch("agent.httpx.Client") as client:
            post=client.return_value.__enter__.return_value.post
            post.return_value=reponse(200,{"content":"Choisissez un fichier."})
            r=agent.repondre("Comment démarrer ?",[])
            self.assertEqual(r["mode"],"ia")
            self.assertNotIn("tools",post.call_args.kwargs["json"])
