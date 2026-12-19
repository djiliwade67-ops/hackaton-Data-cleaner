import json
import unittest
from unittest.mock import patch, MagicMock
from fastapi.testclient import TestClient
from server import app
from datacoach.lecture import lire
from datacoach.nettoyage import preparer
from datacoach.registre import executer
from datacoach.analyse import analyser
import agent

def data(s): return preparer(lire("synthetique.csv",s.encode()))
def mock_response(message):
    r=MagicMock()
    r.json.return_value={"choices":[{"message":message}]}
    return r

class ChatGenerique(unittest.TestCase):
    def test_market_real_query_with_more_than_twenty_days(self):
        rows=["market,commodity,date,price,currency,unit"]
        for i in range(1,29):
            rows.append(f"Marché A,Cowpeas (Niébé),2025-01-{i:02d},{100+i},XOF,KG")
        rows += ["Marché B,Cowpeas (Niébé),2025-02-04,49,XOF,KG",
                 "Marché C,Cowpeas (Niébé),2025-02-05,49,XOF,KG",
                 "Marché Z,Rice,2025-02-05,1,XOF,KG"]
        with patch("agent.pret",return_value=False):
            c=TestClient(app)
            r=c.post("/api/import",files={"fichier":("wfp_fictif.csv","\n".join(rows).encode())})
            self.assertEqual(r.status_code,200,r.text)
            result=c.post("/api/chat",json={"session_id":r.json()["session"],"message":"Dans quel marché et à quelle date le niébé était-il le moins cher ?"}).json()
        self.assertIn("Marché B",result["answer"]); self.assertIn("Marché C",result["answer"])
        self.assertIn("2025-02-04",result["answer"]); self.assertIn("49 XOF KG",result["answer"])
        self.assertNotIn("Marché Z",result["answer"]); self.assertEqual(result["tools"],["interroger_donnees"])

    def test_sensors_and_education(self):
        d=data("station,date,temperature\nAlpha,2025-01-01,7\nBeta,2025-01-03,18\nAlpha,2025-01-04,12\n")
        result=agent.repondre("Quelle station et quelle date ont la température maximale ?",[],d,analyser(d,"a.csv"))
        self.assertIn("Beta",result["answer"]); self.assertIn("2025-01-03",result["answer"]); self.assertIn("18",result["answer"])
        d=data("filiere,score\nA,10\nA,16\nB,20\n")
        result=executer(d,"interroger_donnees",{"operation":"mean","measure":"score","groups":["filiere"]})
        self.assertEqual(result["rows"][1]["value"],13)

    def test_filters_and_count(self):
        d=data("route,date,duree\nA,2025-01-01,12\nA,2025-02-01,15\nB,2025-02-02,33\n")
        r=executer(d,"interroger_donnees",{"operation":"count","groups":["route"],"filters":[{"column":"date","operator":"ge","value":"2025-02-01"},{"column":"duree","operator":"gt","value":"20"}]})
        self.assertEqual(r["rows"],[{"group":{"route":"B"},"value":1.0,"used":1}])
        r=executer(d,"interroger_donnees",{"operation":"distinct_count","measure":"route"})
        self.assertEqual(r["rows"][0]["value"],2)

    def test_currency_and_personal_protection(self):
        d=data("market,price,currency,email\nA,10,EUR,a@example.org\nB,20,XOF,b@example.org\n")
        r=executer(d,"interroger_donnees",{"operation":"min","measure":"price","groups":["market"]})
        self.assertIn("error",r)
        with self.assertRaises(ValueError): executer(d,"interroger_donnees",{"operation":"count","groups":["email"]})

    def test_model_must_query_even_if_initially_refuses(self):
        d=data("route,date,duree\nA,2025-01-01,12\nB,2025-01-02,22\n")
        refus=mock_response({"content":"Je n'ai pas accès aux lignes."})
        appel=mock_response({"content":None,"tool_calls":[{"id":"x","type":"function","function":{"name":"interroger_donnees","arguments":json.dumps({"operation":"mean","measure":"duree"})}}]})
        fin=mock_response({"content":"La moyenne est de 17."})
        with patch("agent.pret",return_value=True),patch("agent.FOURNISSEUR","ollama"),patch("agent.httpx.Client") as client:
            post=client.return_value.__enter__.return_value.post
            post.side_effect=[refus,appel,fin]
            result=agent.repondre("Peux-tu calculer la durée moyenne de la période et comparer les observations ?",[],d,analyser(d,"test.csv"))
            self.assertEqual(result["tools"],["interroger_donnees"])
            self.assertEqual(post.call_count,3)
            self.assertEqual(post.call_args_list[1].kwargs["json"]["tool_choice"],"required")
            self.assertEqual(json.loads(post.call_args_list[2].kwargs["json"]["messages"][-1]["content"])["rows"][0]["value"],17)

    def test_category_search_and_unknown_dimensions(self):
        d=data("service,score\nÉquipe A,10\nEquipe B,12\n")
        r=executer(d,"rechercher_categorie",{"column":"service","query":"equipe"})
        self.assertEqual(r["total_matches"],2)
        d=data("axe_inconnu,score\nAlpha,1\nBeta,2\nAlpha,3\nBeta,4\n")
        r=executer(d,"interroger_donnees",{"operation":"mean","measure":"score","groups":["axe_inconnu"]})
        self.assertEqual(r["rows"][0]["group"]["axe_inconnu"],"Beta")
        # A novel category with insufficient evidence can be explicitly mapped.
        d=preparer(lire("x.csv",b"xyz,score\nA,12\nB,40\n"),{"xyz":"groupe"})
        r=executer(d,"interroger_donnees",{"operation":"max","measure":"score","groups":["groupe"]})
        self.assertEqual(r["rows"][0]["group"]["groupe"],"B")
