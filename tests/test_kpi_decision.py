import json
import unittest
from unittest.mock import patch,MagicMock
from fastapi.testclient import TestClient
from datacoach.lecture import lire
from datacoach.nettoyage import preparer
from datacoach.kpi_decision import evaluer
from datacoach.analyse import analyser
from server import app
import agent

def d(text):return preparer(lire("fiction.csv",text.encode()))
def values(r):return {k["label"]:k["value"] for k in r["metrics"]}
def response(message):
    m=MagicMock();m.json.return_value={"choices":[{"message":message}]};return m

class DecisionTests(unittest.TestCase):
    def test_concentration_exact_pareto(self):
        data=d("canal,montant_total\nA,70\nB,20\nC,5\nD,5\n")
        x=evaluer(data,{"operation":"concentration","measure":"montant_total","group":"canal"})
        v=values(x)
        self.assertAlmostEqual(v["Concentration HHI"],.535)
        self.assertEqual(v["Contribution dominante"],70)
        self.assertEqual(v["Concentration CR4"],100)
        self.assertEqual(x["charts"][0]["type"],"pareto")
        self.assertAlmostEqual(x["charts"][0]["cumulative"][-1],100)
        with self.assertRaises(ValueError):
            evaluer(d("canal,prix\nA,70\nB,20\n"),{"operation":"concentration","measure":"prix","group":"canal"})
    def test_dispersion_box_and_variation(self):
        data=d("temperature\n1\n2\n2\n3\n3\n3\n4\n100\n")
        x=evaluer(data,{"operation":"dispersion","measure":"temperature"})
        self.assertEqual(values(x)["Part de valeurs atypiques (IQR)"],12.5)
        self.assertNotIn("Coefficient de variation",values(x))
        self.assertEqual(x["charts"][0]["boxes"][0]["outliers"],1)
        self.assertEqual(x["charts"][0]["type"],"box")
    def test_evolution_gaps_and_no_false_growth(self):
        data=d("date,prix\n2026-01-01,10\n2026-02-01,20\n2026-04-03,30\n")
        x=evaluer(data,{"operation":"evolution","measure":"prix","date":"date"})
        self.assertEqual(values(x)["Variation relative"],200)
        self.assertEqual(x["charts"][0]["type"],"line")
        self.assertIsNone(x["charts"][0]["values"][2]["value"])
        with self.assertRaises(ValueError):
            evaluer(data,{"operation":"evolution","measure":"prix","date":"date","aggregation":"sum"})
    def test_relationship_on_unseen_schema(self):
        rows=["intensite,amplitude"]+[f"{i*2},{i*3}" for i in range(1,49)]
        data=d("\n".join(rows))
        x=evaluer(data,{"operation":"association","measure":"intensite","related":"amplitude"})
        self.assertAlmostEqual(values(x)["Corrélation de Pearson"],1)
        self.assertEqual(x["charts"][0]["type"],"scatter")
        self.assertTrue(all(x["n"]>=3 for x in x["charts"][0]["points"]))
    def test_cramer_heatmap(self):
        rows=["secteur,type"]+["A,X"]*30+["A,Y"]*10+["B,X"]*10+["B,Y"]*30
        x=evaluer(d("\n".join(rows)),{"operation":"association_categories","group":"secteur","related":"type"})
        self.assertAlmostEqual(values(x)["V de Cramér"],.5)
        self.assertEqual(x["charts"][0]["type"],"heatmap")
        self.assertEqual(x["charts"][0]["cells"][0][0]["value"],75)
    def test_weighted_ratio_and_filter(self):
        data=d("filiere,admis,inscrits\nA,10,20\nA,30,40\nA,40,40\nB,1,100\n")
        x=evaluer(data,{"operation":"ratio","measure":"admis","denominator":"inscrits","filters":[{"column":"filiere","operator":"eq","value":"A"}]})
        self.assertEqual(x["metrics"][0]["value"],80)
        self.assertEqual(x["metrics"][0]["used"],3)
        self.assertEqual(x["metrics"][0]["criticality"],"Hypothèse métier")
    def test_targets_status_and_units(self):
        data=d("production,cible_minimale\n10,8\n4,8\n9,8\n")
        x=evaluer(data,{"operation":"objectif","measure":"production","target":"cible_minimale","direction":"min"})
        self.assertAlmostEqual(values(x)["Taux d'atteinte des objectifs"],200/3)
        data=d("market,price,currency\nA,7,USD\nB,2,XOF\nA,9,USD\nB,4,XOF\n")
        with self.assertRaises(ValueError):evaluer(data,{"operation":"disparite","measure":"price","group":"market"})
    def test_report_selection_and_chat_kpis(self):
        data=d("site,production\nA,10\nA,20\nA,30\nB,20\nB,30\nB,40\n")
        r=analyser(data,"fiction.csv",objectif="concentration de production")
        self.assertEqual(r["decision_plan"][0]["operation"],"concentration")
        self.assertTrue(r["decision_metrics"])
        with patch("agent.pret",return_value=False):
            c=TestClient(app)
            resp=c.post("/api/import",files={"fichier":("fiction.csv",b"site,production\nA,10\nA,20\nA,30\nB,20\nB,30\nB,40\n")})
            r=c.post("/api/chat",json={"session_id":resp.json()["session"],"message":"Calcule le HHI de production par site."})
        self.assertEqual(r.status_code,200,r.text); self.assertEqual(r.json()["tools"],["evaluer_kpi"])
        self.assertEqual(r.json()["charts"][0]["type"],"pareto")
        self.assertIn("parts sont égales", r.json()["answer"])
        self.assertNotIn("HHI", r.json()["answer"])
        self.assertTrue(all(k["display_detail"] and k["formula"] for k in r.json()["metrics"]))
    def test_model_complex_question_returns_grounded_artifacts(self):
        data=d("site,production\nA,10\nA,20\nA,30\nB,20\nB,30\nB,40\n")
        tool=lambda id,op:{"id":id,"type":"function","function":{"name":"evaluer_kpi","arguments":json.dumps({"operation":op,"measure":"production","group":"site"})}}
        first=response({"content":None,"tool_calls":[tool("a","concentration"),tool("b","disparite")]})
        second=response({"content":"Le HHI et l'écart de production éclairent deux aspects différents."})
        with patch("agent.pret",return_value=True),patch("agent.FOURNISSEUR","ollama"),patch("agent.httpx.Client") as client:
            post=client.return_value.__enter__.return_value.post;post.side_effect=[first,second]
            result=agent.repondre("Analyse la concentration et les disparités de production pour prioriser les actions",[],data,analyser(data,"fiction.csv"))
            self.assertEqual(result["mode"],"ia")
            self.assertEqual({x["type"] for x in result["charts"]},{"pareto","box"})
            self.assertIn("Concentration HHI",{x["label"] for x in result["metrics"]})
            sent=post.call_args_list[0].kwargs["json"]["messages"][0]["content"]
            self.assertIn("Decision Intelligence",sent)
            self.assertIn("V de Cramér",sent)

    def test_local_multiple_kpis(self):
        data=d("site,production\nX,10\nX,20\nX,30\nY,20\nY,30\nY,40\n")
        with patch("agent.pret",return_value=False):
            result=agent.repondre("Analyse concentration et disparites de production par site.",[],data,analyser(data,"x.csv"))
        self.assertEqual(result["tools"],["evaluer_kpi"])
        self.assertEqual({x["type"] for x in result["charts"]},{"pareto","box"})
