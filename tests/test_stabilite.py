"""Régressions : cohérence des contrats, cas limites et dégradation du modèle."""
import csv
import io
import unittest
from unittest.mock import MagicMock, patch
from fastapi.testclient import TestClient
from server import app
from datacoach.profils import PROFILS
import agent

class StabiliteTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def test_all_profiles_and_scenarios(self):
        fichiers = self.client.get("/api/exemples").json()["files"]
        for fichier in fichiers:
            session = self.client.post("/api/exemple/"+fichier).json()["session"]
            for secteur in ["auto",*PROFILS]:
                for scenario in ["current","without"]:
                    with self.subTest(fichier=fichier,secteur=secteur,scenario=scenario):
                        r=self.client.get("/api/rapport",params={"session_id":session,"secteur":secteur,"scenario":scenario})
                        self.assertEqual(r.status_code,200,r.text)
                        d=r.json()
                        self.assertEqual(d["rows"],d["diagnostic"]["rows_used"])
                        self.assertEqual(d["scenario"],scenario)
                        self.assertIn("detected_sector",d)
                        self.assertIsInstance(d["questions"],list)
                        self.assertIsInstance(d["metrics"],list)
            self.client.delete("/api/fichier",params={"session_id":session})

    def test_export_matches_selected_scenario(self):
        d = self.client.post("/api/exemple/02_ventes.csv").json()
        for scenario in ["current","without"]:
            params={"session_id":d["session"],"scenario":scenario}
            r=self.client.get("/api/rapport",params=params).json()
            csv_export=self.client.get("/api/export",params=params)
            lignes=list(csv.DictReader(io.StringIO(csv_export.content.decode("utf-8-sig")),delimiter=";"))
            self.assertEqual(len(lignes),r["rows"])
            montant=sum(float(x["montant_total"]) for x in lignes if x["montant_total"])
            self.assertEqual(montant,r["metrics"][0]["value"])
        self.assertEqual(self.client.get("/api/export",params={"session_id":d["session"],"scenario":"inconnu"}).status_code,400)

    def test_malformed_csv_rejected(self):
        for contenu in [b"a;b\nx;1;2\n",b'a,b\n"ligne,12\n',b"a\tb\nx\t1\t2\n"]:
            with self.subTest(contenu=contenu):
                self.assertEqual(self.client.post("/api/import",files={"fichier":("bad.csv",contenu)}).status_code,422)

    def test_single_column_valid_csv(self):
        r=self.client.post("/api/import",files={"fichier":("single.csv",b"montant_total\n1\n2\n")})
        self.assertEqual(r.status_code,200)
        self.assertEqual(r.json()["report"]["rows"],2)

    def test_all_missing_not_zero(self):
        d=self.client.post("/api/import",files={"fichier":("a.csv",b"produit,montant_total\nA,\nA,\n")}).json()
        r=d["report"]
        self.assertIsNone(r["metrics"][0]["value"])
        self.assertFalse(any(x["title"]=="Sensibilité aux doublons" for x in r["charts"]))

    def test_questions_local_no_fake_answers(self):
        for fichier in self.client.get("/api/exemples").json()["files"]:
            d=self.client.post("/api/exemple/"+fichier).json()
            for question in d["report"]["questions"]:
                with patch("agent.pret",return_value=False):
                    r=self.client.post("/api/chat",json={"session_id":d["session"],"message":question["question"]})
                self.assertEqual(r.status_code,200)
                self.assertNotIn("ne sait pas interpréter",r.json()["answer"])
            self.client.delete("/api/fichier",params={"session_id":d["session"]})

    def test_invalid_history_and_empty_message(self):
        self.assertEqual(self.client.post("/api/chat",json={"message":"   "}).status_code,422)
        self.assertEqual(self.client.post("/api/chat",json={"message":"Bonjour","historique":[{"role":"system","content":"x"}]}).status_code,422)

    def test_model_invalid_content_falls_back(self):
        resp=MagicMock()
        resp.json.return_value={"choices":[{"message":{"content":{"unexpected":1}}}]}
        with patch("agent.pret",return_value=True),patch("agent.FOURNISSEUR","ollama"),patch("agent.httpx.Client") as client:
            client.return_value.__enter__.return_value.post.return_value=resp
            result=agent.repondre("Bonjour",[])
        self.assertEqual(result["mode"],"local")
        self.assertIsInstance(result["answer"],str)
