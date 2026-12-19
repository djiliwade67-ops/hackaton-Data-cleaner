import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from server import app
from datacoach import sessions


class Suivi(unittest.TestCase):
    def setUp(self):
        self.api=TestClient(app)
        local=patch("agent.pret",return_value=False)
        local.start()
        self.addCleanup(local.stop)
        self.h=[]

    def source(self,texte):
        self.sid=self.api.post("/api/import",files={"fichier":("source.csv",texte.encode())}).json()["session"]
        self.addCleanup(sessions.retirer,self.sid)

    def ask(self,q,selection=None):
        res=self.api.post("/api/chat",json=dict(session_id=self.sid,message=q,historique=self.h,selection=selection))
        self.assertEqual(res.status_code,200,res.text)
        r=res.json()
        if not r.get("clarification"):
            self.h.append(dict(role="user",content=r.get("resolved_question",q),analysis=r.get("analysis")))
        return r

    def test_axes(self):
        self.source("atelier,finition,brillance\nEst,Mat,3\nEst,Lisse,5\nOuest,Mat,7\nOuest,Lisse,9\n")
        self.ask("Moyenne de brillance par atelier")
        self.ask("Génères-en un graphique")
        r=self.ask("par finition")
        self.assertEqual(r["charts"][0]["values"],[{"label":"Lisse","value":7},{"label":"Mat","value":5}])
        self.assertEqual(self.ask("Et le maximum ?")["charts"][0]["values"][0]["value"],9)

    def test_filtre(self):
        self.source("filiere,site,score\nArts,Nord,10\nArts,Sud,14\nSciences,Nord,90\nSciences,Sud,70\n")
        initial=self.ask("Moyenne du score pour Arts")
        self.assertEqual(initial["analysis"]["filters"][0]["value"],"Arts")
        self.assertIn("14 (2 observation",self.ask("Et le maximum ?")["answer"])
        self.ask("Et la moyenne ?")
        self.ask("Et par site ?")
        r=self.ask("Génère un graphique")
        self.assertEqual([p["value"] for p in r["charts"][0]["values"]],[14,10])
        self.assertEqual(self.ask("Et la médiane ?")["analysis"]["filters"][0]["value"],"Arts")

    def test_ambiguite_et_filtre(self):
        self.source("filiere,site_origine,site_destination,score\nArts,Nord,Est,10\nArts,Sud,Ouest,14\nSciences,Nord,Est,90\nSciences,Sud,Ouest,70\n")
        self.ask("Moyenne du score pour Arts")
        qcm=self.ask("Et par site ?")["clarification"]
        self.assertEqual(len(qcm["options"]),2)
        self.ask(qcm["question"],{"group":"site_destination"})
        r=self.ask("Génère un diagramme")
        self.assertEqual(r["analysis"]["groups"],["site_destination"])
        self.assertEqual([v["value"] for v in r["charts"][0]["values"]],[14,10])

    def test_presence(self):
        self.source("station,date_mesure,temperature\nNord,2025-01-01,4\nEst,2025-01-01,1\nNord,2025-02-01,2\nSud,2025-02-01,3\nEst,2025-01-02,3\nSud,2025-02-03,3\n")
        r=self.ask("Les mêmes stations sont-elles présentes chaque mois ?")
        self.assertIn("1 sur 3",r["answer"])
        self.assertEqual([v["value"] for v in r["charts"][0]["values"]],[2,2])
