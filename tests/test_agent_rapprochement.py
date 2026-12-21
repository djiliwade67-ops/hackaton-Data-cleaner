import os
import unittest
from unittest.mock import patch, MagicMock
import httpx
from fastapi.testclient import TestClient
from server import app
import agent
from datacoach import sessions


class Integration(unittest.TestCase):
    def setUp(self):
        self.api=TestClient(app)
        local=patch("agent.pret",return_value=False)
        local.start()
        self.addCleanup(local.stop)

    def source(self,name,raw=None):
        if raw:
            r=self.api.post("/api/import",files={"fichier":(name,raw.encode())})
        else:
            r=self.api.post("/api/exemple/"+name)
        sid=r.json()["session"]
        self.addCleanup(sessions.retirer,sid)
        return {"session_id":sid}

    def test_salut_apres_import(self):
        a=self.source("05_commandes.csv")
        with patch("agent.pret",return_value=True),patch("agent.FOURNISSEUR","groq"),patch.dict(os.environ,GROQ_API_KEY="mock"),patch("agent.httpx.Client") as client:
            post=client.return_value.__enter__.return_value.post
            post.return_value=httpx.Response(200,json={"choices":[{"message":{"content":"Bonjour ! Le fichier actif est prêt."}}]},
                                             request=httpx.Request("POST","https://example.invalid"))
            r=self.api.post("/api/chat",json=dict(a,message="salut")).json()
            post.assert_called_once()
            self.assertEqual(r["mode"],"ia")
            self.assertNotIn("tools",post.call_args.kwargs["json"])
            self.assertIn("Bonjour",r["answer"])
            self.assertTrue(r["social"])

    def test_quota_et_contexte(self):
        a=self.source("05_commandes.csv")
        with patch("agent.pret",return_value=True),patch("agent.FOURNISSEUR","groq"),patch.dict(os.environ,GROQ_API_KEY="mock"),patch("agent.httpx.Client") as client:
            post=client.return_value.__enter__.return_value.post
            post.return_value=httpx.Response(429,request=httpx.Request("POST","https://example.invalid"))
            r=self.api.post("/api/chat",json=dict(a,message="Quelles actions recommandes-tu ?")).json()
            self.assertIn("Limite de requêtes",r["answer"])
            payload=post.call_args.kwargs["json"]
            self.assertNotIn("05_commandes.csv",str(payload))
            self.assertNotIn("decision_charts",str(payload))
            self.assertLess(len(str(payload)),18000)

    def test_reprise(self):
        a=self.source("05_commandes.csv")
        with patch("agent.pret",return_value=True),patch("agent.FOURNISSEUR","groq"),patch.dict(os.environ,GROQ_API_KEY="mock"),patch("agent.httpx.Client") as client:
            post=client.return_value.__enter__.return_value.post
            err=httpx.Response(400,json={"error":{"code":"tool_use_failed"}},request=httpx.Request("POST","https://example.invalid"))
            tool=MagicMock(status_code=200)
            tool.json.return_value={"choices":[{"message":{"tool_calls":[{"id":"a","function":{"name":"controle_qualite","arguments":"{}"}}]}}]}
            final=MagicMock(status_code=200)
            final.json.return_value={"choices":[{"message":{"content":"Résultat vérifié"}}]}
            post.side_effect=[err,tool,final]
            r=self.api.post("/api/chat",json=dict(a,message="Que faut-il vérifier ?")).json()
            self.assertEqual(r["mode"],"ia")
            self.assertEqual(post.call_count,3)

    def test_exemples(self):
        a=self.source("02_ventes.csv")
        b=self.source("04_paiements.csv")
        r=self.api.post("/api/rapprocher",json=dict(a=b,b=a)).json()
        self.assertEqual(r["counts"]["matched"],14)
        self.assertEqual(r["counts"]["equal"],10)
        self.assertEqual(r["counts"]["unmatched"],1)
        r=self.api.post("/api/rapprocher",json=dict(a=dict(a,scenario="without"),b=dict(b,scenario="without"))).json()
        self.assertEqual(r["counts"]["unmatched"],0)
        self.assertEqual(r["counts"]["equal"],11)
        self.assertEqual(self.api.post("/api/rapprocher",json=dict(a=a,b=a)).status_code,422)

    def test_fractionne(self):
        a=self.source("a.csv","id_vente,montant_total_eur\nV1,50\nV2,20\nV2,40\n")
        b=self.source("b.csv","id_vente,id_paiement,montant_paye_eur,statut_paiement\nV1,A,30,paid\nV1,B,20,paid\nV3,C,30,paid\n")
        r=self.api.post("/api/rapprocher",json=dict(a=a,b=b)).json()
        self.assertEqual(r["counts"]["equal"],1)
        self.assertEqual(r["counts"]["ambiguous"],2)
        self.assertEqual(r["counts"]["orphan"],1)
        c=self.source("c.csv","id_vente,montant_paye_usd,statut_paiement\nV1,50,paid\n")
        self.assertNotIn("equal",self.api.post("/api/rapprocher",json=dict(a=a,b=c)).json()["counts"])

    def test_clients_ambigus(self):
        a=self.source("a.csv","id_client,montant_total\nA,10\nB,20\nC,30\n,40\n")
        b=self.source("b.csv","id_client,ville\nA,Paris\nB,Secret1\nB,Secret2\n")
        r=self.api.post("/api/rapprocher",json=dict(a=a,b=b)).json()
        self.assertEqual(r["counts"],dict(matched=1,ambiguous=1,unmatched=1,missing=1))
        self.assertNotIn("Secret",str(r))
