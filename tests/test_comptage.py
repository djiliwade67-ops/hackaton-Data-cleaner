import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from server import app
from datacoach import sessions


class Comptage(unittest.TestCase):
    def setUp(self):
        self.client=TestClient(app)
        raw="admin1,price\n"+"\n".join(f"Zone{i},10" for i in range(14))+"\nZone0,\n,42\n"
        with patch("agent.pret",return_value=False):
            self.sid=self.client.post("/api/import",files={"fichier":("demo.csv",raw.encode())}).json()["session"]
        self.addCleanup(sessions.retirer,self.sid)

    def ask(self,q,**args):
        with patch("agent.repondre",side_effect=AssertionError("Modèle inutile")):
            return self.client.post("/api/chat",json=dict(session_id=self.sid,message=q,**args)).json()

    def test_complet(self):
        q="Quel est le nombre de releves par region"
        res=self.ask(q)
        self.assertEqual(res["answer"].count("| Zone"),14)
        self.assertIn("15 relevés",res["answer"])
        for demande in ["envoie le diagramme pour le nombre de releves par region","Et le graphique ?"]:
            r=self.ask(demande,historique=[{"role":"user","content":q}])
            valeurs=r["charts"][0]["values"]
            self.assertEqual(len(valeurs),14)
            self.assertEqual(valeurs[0],{"label":"Zone0","value":2})

    def test_parts_suivi(self):
        histoire=[{"role":"user","content":"Nombre de lignes par région"}]
        r=self.ask("Quel est leur pourcentage ?",historique=histoire)
        self.assertIn("| Zone0 | 2 | 13,33 % |",r["answer"])
        histoire.append({"role":"user","content":r["resolved_question"]})
        chart=self.ask("Et le graphique ?",historique=histoire)["charts"][0]
        self.assertEqual(chart["unit"],"%")
        self.assertAlmostEqual(sum(x["value"] for x in chart["values"]),100)

    def test_autre_colonne(self):
        r=self.ask("Montre-moi un graphique des observations par admin1",local_only=True)
        self.assertEqual(sum(v["value"] for v in r["charts"][0]["values"]),15)
