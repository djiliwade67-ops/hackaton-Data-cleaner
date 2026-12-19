"""Mémoire locale et isolation des calculs."""
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from server import app
from datacoach import sessions


class Memoire(unittest.TestCase):
    def setUp(self):
        self.client=TestClient(app)
        self.local=patch("agent.pret",return_value=False)
        self.local.start()
        self.addCleanup(self.local.stop)

    def importer(self,raw):
        sid=self.client.post("/api/import",files={"fichier":("source.csv",raw)}).json()["session"]
        self.addCleanup(sessions.retirer,sid)
        return sid

    def test_couverture_commune(self):
        a=self.importer(b"produit,quantite\nAlpha,1\nBeta,2\n")
        b=self.importer(b"produit,quantite\nBeta,3\nGamma,4\n")
        r=self.client.post("/api/rapprocher",json={"a":{"session_id":a},"b":{"session_id":b}}).json()
        self.assertEqual(r["counts"]["axes"],1)
        self.assertIn("1 en commun",r["answer"])
        self.assertNotIn("Beta",str(r))

    def test_objectif_et_filtre(self):
        sid=self.importer(b"produit,montant_total\nAlpha,1\nBeta,2\nAlpha,3\nBeta,4\n")
        r=self.client.post("/api/objectif",json={"session_id":sid,"objectif":"Comparer les produits"}).json()
        self.addCleanup(sessions.retirer,r["session"])
        self.assertEqual(r["report"]["objective"],"Comparer les produits")
        params={"session_id":r["session"],"colonne":"produit","valeur":"Alpha"}
        self.assertEqual(self.client.post("/api/explorer",json=params).json()["rows"],2)
        self.assertEqual(self.client.post("/api/explorer",json=dict(params,colonne="montant_total")).status_code,422)
        self.assertEqual(self.client.get("/api/rapport",params={"session_id":r["session"]}).json()["rows"],4)

    def test_calcul_sans_transmission(self):
        sid=self.importer(b"ville,quantite\nParis,3\nLyon,9\n")
        with patch("agent.repondre",side_effect=AssertionError("Envoi inattendu")):
            def ask(q):
                return self.client.post("/api/chat",json={"session_id":sid,"message":q,"local_only":True}).json()
            self.assertIn("6 (2",ask("Moyenne quantite ?")["answer"])
            self.assertFalse(ask("Moyenne du prix ?")["tools"])

    def test_correction_sans_eviction(self):
        with patch.object(sessions,"MAX",2), patch.object(sessions,"_sessions",sessions.OrderedDict()):
            a=self.importer(b"ville,quantite\nParis,3\n")
            b=self.importer(b"ville,quantite\nLyon,4\n")
            new=self.client.post("/api/mapping",json={"session_id":b,"remplacer":True}).json()["session"]
            self.assertIsNotNone(sessions.obtenir(a))
            self.assertIsNone(sessions.obtenir(b))
            self.assertIsNotNone(sessions.obtenir(new))

    def test_suivi_sans_contexte(self):
        sid=self.importer(b"ville,quantite\nParis,3\nLyon,9\n")
        q={"session_id":sid,"message":"Et pour Lyon ?"}
        self.assertFalse(self.client.post("/api/chat",json=q).json()["tools"])
        debut="Moyenne de quantite pour Paris ?"
        answer=self.client.post("/api/chat",json=dict(q,message=debut)).json()["answer"]
        q["historique"]=[{"role":"user","content":debut},{"role":"assistant","content":answer}]
        result=self.client.post("/api/chat",json=q).json()
        self.assertIn("9 (1",result["answer"])
        self.assertNotIn("Paris",result["resolved_question"])
