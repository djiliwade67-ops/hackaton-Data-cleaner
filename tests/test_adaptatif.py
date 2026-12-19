"""Secteurs non codés, plan IA simulé, absence de réseau et cohérence API."""
import json
import unittest
from unittest.mock import patch, MagicMock
import httpx
from fastapi.testclient import TestClient
from server import app
from datacoach.lecture import lire
from datacoach.nettoyage import preparer
from datacoach.analyse import analyser
from datacoach.plan_adaptatif import catalogue, valider

AGRI = ("culture,rendement_kg_ha,pluie_mm,date_releve,code_parcelle\n"
        "Mil,100,20,2026-01-01,001\nMil,120,30,2026-01-01,002\n"
        "Mil,140,40,2026-01-01,003\nRiz,200,50,2026-02-01,004\n"
        "Riz,220,60,2026-02-01,005\nRiz,240,70,2026-02-01,006\n")
EDU = ("filiere,admis,inscrits\nA,8,10\nA,18,20\nA,24,30\n"
       "B,4,10\nB,10,20\nB,15,30\n")

def donnees(csv):
    return preparer(lire("test.csv",csv.encode()))

class AdaptatifTests(unittest.TestCase):
    def test_agriculture_unknown_columns(self):
        d=donnees(AGRI)
        r=analyser(d,"test.csv")
        self.assertEqual(r["sector"],"generique")
        self.assertEqual(r["adaptive_mode"],"local")
        self.assertIn("rendement_kg_ha",d.numeriques)
        self.assertIn("pluie_mm",d.numeriques)
        self.assertNotIn("code_parcelle",d.numeriques)
        self.assertEqual(r["metrics"][0]["value"],100)
        self.assertTrue(r["charts"])
        self.assertTrue(r["questions"])
        self.assertTrue(r["evidence"])
        self.assertIn("001",d.propre.code_parcelle.tolist())

    def test_transport_medians_not_sum(self):
        d=donnees("route,attente_minutes\nA,5\nA,10\nA,15\nB,35\nB,40\nB,45\n")
        r=analyser(d,"transport.csv")
        self.assertEqual(r["metrics"][0]["value"],30)
        self.assertEqual(r["charts"][0]["values"][0]["value"],40)

    def test_no_groups_association(self):
        raw="humidite,pression\n"+"\n".join(f"{10+i*2},{50+i*3}" for i in range(12))
        r=analyser(donnees(raw),"capteurs.csv")
        self.assertEqual(r["adaptive_mode"],"local")
        self.assertAlmostEqual(r["metrics"][0]["value"],1)
        self.assertEqual(r["evidence"][0]["id"],"association_adaptative")
        from datacoach.registre import executer
        self.assertAlmostEqual(executer(donnees(raw),"associer_mesures",{"measure":"humidite","related":"pression"})["coefficient"],1)

    def test_identifiers_and_empty_context(self):
        d=donnees("serial_number,code,sequence,texte\n001,100,1,A\n002,200,2,B\n003,300,3,C\n")
        self.assertEqual(catalogue(d)["measures"],[])
        self.assertEqual(analyser(d,"x.csv")["metrics"],[])

    def test_small_or_low_coverage_groups(self):
        d=donnees("culture,rendement\nA,20\nA,30\nA,40\nB,50\nB,60\nB,\n")
        self.assertEqual(analyser(d,"x.csv")["metrics"],[])

    def test_malicious_plan_rejected(self):
        d=donnees(AGRI)
        p={"analyses":[{"operation":"exec","measure":"pluie_mm"},
            {"operation":"comparaison","measure":"code_parcelle","group":"culture"},
            {"operation":"evolution","measure":[],"date":"date_releve"},
            {"operation":"comparaison","measure":"pluie_mm","group":"code_parcelle"},
            {"operation":"comparaison","measure":"pluie_mm","group":"culture","value":999999}]}
        result=valider(p,catalogue(d))
        self.assertEqual(result,[{"operation":"comparaison","measure":"pluie_mm","group":"culture"}])

    def test_ia_plan_and_report_reuse(self):
        client=TestClient(app)
        response=MagicMock()
        plan={"sector_hint":"Éducation","analyses":[{"operation":"ratio","measure":"admis","denominator":"inscrits","group":"filiere","value":999}]}
        response.json.return_value={"choices":[{"message":{"content":json.dumps(plan)}}]}
        with patch("agent.pret",return_value=True),patch("agent.FOURNISSEUR","ollama"),patch("datacoach.planification_ia.httpx.Client") as provider:
            post=provider.return_value.__enter__.return_value.post
            post.return_value=response
            result=client.post("/api/import",files={"fichier":("education.csv",EDU.encode())})
            self.assertEqual(result.status_code,200,result.text)
            r=result.json()["report"]
            self.assertEqual(r["adaptive_mode"],"ia")
            self.assertEqual(r["sector_label"],"Éducation · hypothèse IA")
            self.assertAlmostEqual(r["metrics"][0]["value"],79/120*100)
            self.assertEqual(r["evidence"][0]["result"]["total"]["used"],6)
            # No raw rows, values, file name or credentials in the plan request.
            sent=post.call_args.kwargs["json"]["messages"][1]["content"]
            self.assertNotIn("education.csv",sent)
            self.assertNotIn("A,8,10",sent)
            sid=result.json()["session"]
            again=client.get("/api/rapport",params={"session_id":sid}).json()
            self.assertEqual(again["metrics"],r["metrics"])
            self.assertEqual(post.call_count,1)
        with patch("agent.pret",return_value=False):
            chat=client.post("/api/chat",json={"session_id":sid,"message":r["questions"][0]["question"]})
            self.assertEqual(chat.status_code,200)
            self.assertIn("79",chat.json()["answer"])

    def test_provider_failure_keeps_local_report(self):
        client=TestClient(app)
        with patch("agent.pret",return_value=True),patch("agent.FOURNISSEUR","ollama"),patch("datacoach.planification_ia.httpx.Client") as provider:
            provider.return_value.__enter__.return_value.post.side_effect=httpx.ConnectError("test")
            result=client.post("/api/import",files={"fichier":("agri.csv",AGRI.encode())})
        self.assertEqual(result.status_code,200,result.text)
        self.assertEqual(result.json()["report"]["adaptive_mode"],"local")
        self.assertTrue(any("indisponible" in x for x in result.json()["report"]["limits"]))

if __name__=="__main__":
    unittest.main()
