"""API and mocked provider integration: no credentials required."""
import json
import unittest
from unittest.mock import patch, MagicMock
from fastapi.testclient import TestClient
from server import app
from datacoach.lecture import lire
from datacoach.nettoyage import preparer
from datacoach.analyse import analyser
import agent

class ToolsApiTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def test_remap_and_tools(self):
        r = self.client.post("/api/import",files={"fichier":("a.csv",b"item,valeur\nA,10\nB,30\n")})
        sid = r.json()["session"]
        mapped = self.client.post("/api/mapping",json={"session_id":sid,"corrections":{"item":"produit","valeur":"montant_total"}})
        self.assertEqual(mapped.status_code,200,mapped.text)
        d = mapped.json()
        self.assertEqual(d["report"]["metrics"][0]["value"],40)
        r = self.client.post("/api/analyse",json={"session_id":d["session"],"outil":"contribution","params":{"measure":"montant_total","group":"produit"}})
        self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(r.json()["result"]["total"],40)
        rejected = self.client.post("/api/analyse",json={"session_id":d["session"],"outil":"exec","params":{}})
        self.assertEqual(rejected.status_code,422)
        self.assertEqual(self.client.get("/api/schema",params={"session_id":sid}).status_code,200)
        self.assertEqual(self.client.get("/api/rapport",params={"session_id":sid}).json()["metrics"],[])

    def test_mocked_model_tool_call(self):
        d = preparer(lire("x.csv",b"produit,montant_total\nA,10\nB,30\n"))
        r = analyser(d,"x.csv")
        premiere = MagicMock()
        premiere.json.return_value={"choices":[{"message":{"content":None,"tool_calls":[{
            "id":"call1","type":"function","function":{"name":"contribution",
            "arguments":json.dumps({"measure":"montant_total","group":"produit"})}}]}}]}
        seconde = MagicMock()
        seconde.json.return_value={"choices":[{"message":{"content":"B représente 75 %."}}]}
        with patch("agent.pret",return_value=True), patch("agent.FOURNISSEUR","ollama"),patch("agent.httpx.Client") as client:
            post = client.return_value.__enter__.return_value.post
            post.side_effect=[premiere,seconde]
            result=agent.repondre("Analyse de contribution",[],d,r)
            self.assertEqual(result["mode"],"ia")
            self.assertEqual(result["tools"],["contribution"])
            self.assertIn("75 %",result["answer"])
            sent = post.call_args_list[1].kwargs["json"]["messages"][-1]
            self.assertEqual(json.loads(sent["content"])["total"],40)

    def test_tool_validation(self):
        d = preparer(lire("x.csv",b"produit,montant_total\nA,10\nB,30\n"))
        with patch("agent.pret",return_value=False):
            result=agent.repondre("Quels sont les produits qui couvrent 80 % ?",[],d,analyser(d,"x.csv"))
        self.assertIn("80 %",result["answer"])
        self.assertEqual(result["mode"],"local")
