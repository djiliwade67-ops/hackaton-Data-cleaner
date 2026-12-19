"""Tests d'intégration sans clé API et sans navigateur externe."""
import unittest
from unittest.mock import patch
from io import BytesIO
import pandas as pd
from fastapi.testclient import TestClient
from server import app

class ApiTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def test_examples_and_report(self):
        examples = self.client.get("/api/exemples").json()["files"]
        expected = {"01_clients.csv":"clients", "02_ventes.csv":"ventes",
                    "03_produits.csv":"stock", "04_paiements.csv":"paiements",
                    "05_commandes.csv":"commandes"}
        self.assertTrue(expected.keys() <= set(examples))
        self.assertEqual(len(examples), len(set(examples)))
        for filename, sector in expected.items():
            response = self.client.post("/api/exemple/" + filename)
            self.assertEqual(response.status_code, 200, response.text)
            d = response.json()
            self.assertEqual(d["report"]["sector"], sector)
            self.assertEqual(self.client.get("/api/export", params={"session_id":d["session"]}).status_code, 200)
            self.client.delete("/api/fichier", params={"session_id":d["session"]})
            self.assertEqual(self.client.get("/api/rapport", params={"session_id":d["session"]}).status_code, 404)

    def test_import_scenario_chat(self):
        result = self.client.post("/api/exemple/02_ventes.csv").json()
        sid = result["session"]
        r = self.client.get("/api/rapport", params={"session_id":sid,"scenario":"without"})
        self.assertEqual(r.json()["metrics"][0]["value"], 137550)
        with patch("agent.pret", return_value=False):
            answer = self.client.post("/api/chat", json={"session_id":sid,"message":"Quels risques et décisions ?"})
        self.assertEqual(answer.status_code, 200)
        self.assertEqual(answer.json()["mode"], "local")
        self.assertIn("30", answer.json()["answer"])
        override = self.client.get("/api/rapport", params={"session_id":sid,"secteur":"generique"})
        self.assertEqual(override.json()["sector"], "generique")

    def test_csv_upload_and_validation(self):
        data = b"produit,montant_total\nA,200\nB,300\n"
        r = self.client.post("/api/import", files={"fichier":("test.csv",data)}, data={"objectif":"Concentration"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["report"]["metrics"][0]["value"], 500)
        self.assertEqual(r.json()["report"]["objective"], "Concentration")
        for filename in ("bad.txt","bad.xlsx"):
            self.assertEqual(self.client.post("/api/import", files={"fichier":(filename,b"not valid")}).status_code, 422)

    def test_xlsx(self):
        buffer = BytesIO()
        pd.DataFrame({"produit":["A","B"],"montant_total":[12,8]}).to_excel(buffer,index=False)
        r = self.client.post("/api/import", files={"fichier":("test.xlsx",buffer.getvalue())})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["report"]["metrics"][0]["value"],20)

    def test_static_resources(self):
        import re
        r = self.client.get("/")
        self.assertEqual(r.status_code, 200)
        for path in re.findall(r'(?:src|href)="(/static/[^"]+)"',r.text):
            self.assertEqual(self.client.get(path).status_code,200,path)

if __name__ == "__main__":
    unittest.main()
