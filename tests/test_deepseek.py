"""Vérifie les appels DeepSeek sans compte API ni données réelles."""
import json
import os
import unittest
from unittest.mock import patch

import httpx
import agent
from datacoach.analyse import analyser
from datacoach.lecture import lire
from datacoach.nettoyage import preparer
from datacoach.planification_ia import preparer_plan


def reponse(message):
    return httpx.Response(200,json={"choices":[{"message":message}]},
                          request=httpx.Request("POST","https://api.deepseek.com/chat/completions"))


class DeepSeek(unittest.TestCase):
    def setUp(self):
        self.donnees=preparer(lire("ventes.csv",b"produit,montant_total\nA,10\nA,30\nB,50\n"))
        self.rapport=analyser(self.donnees,"ventes.csv")
        for contexte in (
            patch.object(agent,"FOURNISSEUR","deepseek"),
            patch.object(agent,"MODELE","deepseek-flash"),
            patch.dict(os.environ,DEEPSEEK_API_KEY="cle-fictive",GROQ_API_KEY="autre-cle-fictive"),
        ):
            contexte.start()
            self.addCleanup(contexte.stop)

    def test_calcul_et_redaction(self):
        appel=reponse({"tool_calls":[{"id":"appel-1","type":"function","function":{
            "name":"interroger_donnees",
            "arguments":json.dumps({"operation":"count","groups":["produit"]})}}]})
        with patch("agent.httpx.Client") as client:
            post=client.return_value.__enter__.return_value.post
            post.side_effect=[appel,reponse({"content":"A a 2 ventes."})]
            resultat=agent.repondre("Diagramme des ventes par produit",[],self.donnees,self.rapport)
            self.assertEqual(resultat["mode"],"ia")
            self.assertEqual(resultat["tools"],["interroger_donnees"])
            self.assertEqual(resultat["charts"][0]["values"][0],{"label":"A","value":2})
            for appel in post.call_args_list:
                self.assertEqual(appel.args[0],"https://api.deepseek.com/chat/completions")
                self.assertEqual(appel.kwargs["headers"]["Authorization"],"Bearer cle-fictive")
                payload=appel.kwargs["json"]
                self.assertEqual(payload["model"],"deepseek-flash")
                self.assertEqual(payload["thinking"],{"type":"disabled"})
                self.assertIn("max_tokens",payload)
                self.assertNotIn("max_completion_tokens",payload)
            self.assertIn("tools",post.call_args_list[0].kwargs["json"])
            self.assertNotIn("tools",post.call_args_list[1].kwargs["json"])

    def test_planification(self):
        with patch("agent.httpx.Client") as client:
            post=client.return_value.__enter__.return_value.post
            post.return_value=reponse({"content":json.dumps({"analyses":[]})})
            preparer_plan(self.donnees,"Comparer les ventes")
            self.assertEqual(post.call_args.args[0],"https://api.deepseek.com/chat/completions")
            self.assertEqual(post.call_args.kwargs["json"]["thinking"],{"type":"disabled"})

    def test_cle_deepseek_requise(self):
        self.assertTrue(agent.pret())
        with patch.dict(os.environ,DEEPSEEK_API_KEY=""):
            self.assertFalse(agent.pret())

    def test_solde_insuffisant(self):
        with patch("agent.httpx.Client") as client:
            post=client.return_value.__enter__.return_value.post
            post.return_value=httpx.Response(402,request=httpx.Request("POST","https://api.deepseek.com"))
            resultat=agent.repondre("Bonjour",[])
            self.assertEqual(resultat["mode"],"local")
            self.assertIn("Solde API insuffisant",resultat["fallback_reason"])
            post.assert_called_once()
