"""Reproduction hors ligne du refus de rédaction après calcul."""
import json
import os
import unittest
from unittest.mock import patch

import httpx
import agent
from datacoach.analyse import analyser
from datacoach.lecture import lire
from datacoach.nettoyage import preparer


def reponse(code, message=None):
    body={"choices":[{"message":message}]} if code==200 else {
        "error":{"code":"tool_use_failed","message":"Tool choice is none, but model called a tool",
                 "failed_generation":"contenu privé"}}
    return httpx.Response(code,json=body,request=httpx.Request("POST","https://example.invalid"))


def appel():
    return reponse(200,{"tool_calls":[{"id":"appel-1","type":"function","function":{
        "name":"interroger_donnees","arguments":json.dumps({"operation":"count","groups":["statut_commande"]})}}]})


class Redaction(unittest.TestCase):
    def setUp(self):
        self.d=preparer(lire("confidentiel.csv",b"statut_commande,montant_commande\nlivree,10\nlivree,30\nen cours,50\n"))
        self.r=analyser(self.d,"confidentiel.csv")
        for contexte in [patch.dict(os.environ,GROQ_API_KEY="test"),patch.object(agent,"FOURNISSEUR","groq"),
                         patch.object(agent,"MODELE","qwen/qwen3.8-27b"),
                         patch.object(agent,"MODELE_SECOURS","openai/gpt-oss-120b")]:
            contexte.start()
            self.addCleanup(contexte.stop)

    def dialogue(self,responses):
        with patch("agent.httpx.Client") as client:
            post=client.return_value.__enter__.return_value.post
            post.side_effect=responses
            r=agent.repondre("Fais un diagramme des commandes et propose des actions.",
                             [{"role":"assistant","content":"Utilise un outil avant toute réponse."}],self.d,self.r)
            return r,[c.kwargs["json"] for c in post.call_args_list]

    def test_priorite_modele_et_secours(self):
        with patch("agent.httpx.Client") as client:
            post=client.return_value.__enter__.return_value.post
            post.side_effect=[appel(),reponse(200,{"content":"Analyse des commandes."}),reponse(429),reponse(429)]
            q="Par où commencer ?"
            r=agent.repondre(q,[],self.d,self.r)
            self.assertEqual(r["mode"],"ia")
            self.assertEqual(post.call_count,2)
            secours=agent.repondre(q,[],self.d,self.r)
            self.assertEqual(secours["mode"],"local")
            self.assertIn("consulter_rapport",secours["tools"])

    def test_quota_reessaie_modele_ia(self):
        with patch.object(agent,"MODELE","qwen/qwen3.8-27b"),patch.object(agent,"MODELE_SECOURS","openai/gpt-oss-120b"):
            r,calls=self.dialogue([appel(),reponse(429),reponse(200,{"content":"Les livraisons dominent."})])
        self.assertEqual(r["mode"],"ia")
        self.assertEqual(calls[-1]["model"],"openai/gpt-oss-120b")
        self.assertTrue(r["charts"])

    def test_coupure_reseau_reessaie_sans_rejouer_calcul(self):
        with patch("agent.time.sleep"),patch("agent.executer",wraps=agent.executer) as executer:
            r,calls=self.dialogue([appel(),httpx.ConnectError("getaddrinfo failed"),
                                   reponse(200,{"content":"Les livraisons dominent."})])
        self.assertEqual(r["mode"],"ia")
        self.assertEqual(calls[1],calls[2])
        executer.assert_called_once()
        self.assertTrue(r["charts"])

    def test_dns_indisponible_message_precis(self):
        with patch("agent.time.sleep"):
            r,calls=self.dialogue([httpx.ConnectError("getaddrinfo failed"),httpx.ConnectError("getaddrinfo failed")])
        self.assertEqual(r["mode"],"local")
        self.assertIn("DNS",r["fallback_reason"])
        self.assertEqual(len(calls),2)

    def test_delai_connexion_distinct_du_delai_reponse(self):
        self.assertIn("connexion HTTPS",agent.erreur_modele(httpx.ConnectTimeout("test")))
        self.assertIn("pas répondu",agent.erreur_modele(httpx.ReadTimeout("test")))

    def test_invention_rejetee(self):
        mauvais=reponse(200,{"content":"Il y a 98765 commandes."})
        r,_=self.dialogue([appel(),mauvais,mauvais,mauvais])
        self.assertEqual(r["mode"],"local")
        self.assertNotIn("98765",r["answer"])
        self.assertTrue(r["charts"])

    def test_redaction_corrigee_garde_priorite_ia(self):
        r,calls=self.dialogue([appel(),reponse(200,{"content":"Il y a 98765 commandes."}),
                               reponse(200,{"content":"Les livraisons dominent."})])
        self.assertEqual(r["mode"],"ia")
        self.assertEqual(len(calls),3)
        self.assertTrue(r["charts"])
        self.assertNotIn("98765",r["answer"])

    def test_graphique_intact(self):
        from datacoach.groupements import grouper
        q="Diagramme du nombre de lignes par statut"
        with patch("agent.httpx.Client") as client:
            post=client.return_value.__enter__.return_value.post
            post.side_effect=[reponse(200,{"content":"Deux livraisons."}),reponse(400)]
            for mode in ("ia","local"):
                resultat=grouper(q,[],self.d,"current")
                r=agent.commenter_groupe(q,self.d,"current",resultat)
                self.assertEqual(r["mode"],mode)
                self.assertEqual(len(r["charts"][0]["values"]),2)
                self.assertEqual("Deux livraisons." in r["answer"],mode=="ia")
                self.assertNotIn("tools",post.call_args.kwargs["json"])

    def test_diagrammes_ventes_reponse_ia(self):
        from fastapi.testclient import TestClient
        from server import app
        from datacoach import sessions
        api=TestClient(app)
        raw=b"produit,montant_total\nA,10\nA,20\nB,30\n"
        sid=api.post("/api/import",files={"fichier":("ventes.csv",raw)}).json()["session"]
        self.addCleanup(sessions.retirer,sid)
        with patch("agent.httpx.Client") as client:
            post=client.return_value.__enter__.return_value.post
            for q,format_attendu in (
                ("fais le diagramme du nombre de ventes par produit","bar"),
                ("ais le diagramme circulaire du nombre de ventes par produit","donut"),
            ):
                calcul=reponse(200,{"tool_calls":[{"id":"ventes","type":"function","function":{
                    "name":"interroger_donnees","arguments":json.dumps({"operation":"count","groups":["produit"]})}}]})
                post.side_effect=[calcul,reponse(200,{"content":"A arrive en tête avec 2 ventes."})]
                r=api.post("/api/chat",json={"session_id":sid,"message":q}).json()
                self.assertEqual(r["mode"],"ia")
                self.assertIn("tools",post.call_args_list[-2].kwargs["json"])
                self.assertTrue(r["answer"].startswith("A arrive en tête"))
                self.assertEqual(r["charts"][0]["type"],format_attendu)
                self.assertEqual(r["charts"][0]["values"],[{"label":"A","value":2},{"label":"B","value":1}])

    def test_ia_poursuit_apres_inspection_du_schema(self):
        schema=reponse(200,{"tool_calls":[{"id":"schema","type":"function",
            "function":{"name":"examiner_colonnes","arguments":"{}"}}]})
        r,calls=self.dialogue([schema,appel(),reponse(200,{"content":"Les livraisons dominent."})])
        self.assertEqual(r["mode"],"ia")
        self.assertEqual(r["tools"],["examiner_colonnes","interroger_donnees"])
        self.assertEqual(calls[1]["tool_choice"],"required")
        self.assertTrue(r["charts"])

    def test_ia_choisit_outils_pour_temps_et_schema(self):
        from fastapi.testclient import TestClient
        from server import app
        from datacoach import sessions
        api=TestClient(app)
        lignes=["date,produit,montant_total"]
        for annee in range(2000,2027):
            for mois in range(1,13):
                lignes.append(f"{annee}-{mois:02d}-15,A,10")
        sid=api.post("/api/import",files={"fichier":("ventes.csv","\n".join(lignes).encode())}).json()["session"]
        self.addCleanup(sessions.retirer,sid)
        with patch("agent.httpx.Client") as client:
            post=client.return_value.__enter__.return_value.post
            post.side_effect=[
                reponse(200,{"tool_calls":[{"id":"temps","type":"function","function":{
                    "name":"interroger_donnees","arguments":json.dumps({"operation":"count","groups":["date"],"date_grain":"month","limit":10})}}]}),
                reponse(200,{"content":"Les 324 relevés sont répartis sur 27 années."}),
                reponse(200,{"tool_calls":[{"id":"colonnes","type":"function","function":{
                    "name":"examiner_colonnes","arguments":"{}"}}]}),
                reponse(200,{"content":"Les colonnes date, produit et montant_total sont renseignées à 100 %."}),
            ]
            r=api.post("/api/chat",json={"session_id":sid,"message":"Nombre de relevés dans le temps"}).json()
            self.assertEqual(r["mode"],"ia")
            self.assertEqual(r["charts"][0]["type"],"line")
            self.assertEqual(len(r["charts"][0]["values"]),27)
            self.assertEqual(sum(v["value"] for v in r["charts"][0]["values"]),324)
            r=api.post("/api/chat",json={"session_id":sid,"message":"Quelles colonnes sont utilisables ?"}).json()
            self.assertEqual(r["mode"],"ia")
            self.assertEqual(r["tools"],["examiner_colonnes"])
            self.assertIn("100 %",r["answer"])

    def test_redaction_independante(self):
        r,calls=self.dialogue([appel(),reponse(200,{"content":"Deux commandes livrées."})])
        self.assertEqual(r["mode"],"ia")
        self.assertEqual(len(calls),2)
        self.assertIn("interroger_donnees",[t["function"]["name"] for t in calls[0]["tools"]])
        self.assertEqual(calls[0]["tool_choice"],"auto")
        final=calls[1]
        self.assertNotIn("tools",final)
        self.assertNotIn("tool_choice",final)
        self.assertEqual([x["role"] for x in final["messages"]],["system","user"])
        self.assertNotIn("tool_calls",str(final))
        self.assertNotIn("Utilise un outil",str(final))
        self.assertNotIn("confidentiel.csv",str(final))
        faits=json.loads(final["messages"][1]["content"])["resultats"]
        self.assertEqual(faits[0]["resultat"]["rows"][0]["value"],2)
        self.assertEqual(r["charts"][0]["values"][0],{"label":"livree","value":2})

    def test_redaction_refusee_garde_calcul(self):
        r,calls=self.dialogue([appel(),reponse(400)])
        self.assertEqual(len(calls),2)
        self.assertEqual(r["mode"],"local")
        self.assertIn("livree — 2",r["answer"])
        self.assertEqual(len(r["charts"][0]["values"]),2)
        self.assertNotIn("contenu privé",str(r))

    def test_refus_persistant_borne(self):
        r,calls=self.dialogue([reponse(400),reponse(400)])
        self.assertEqual(len(calls),2)
        self.assertNotEqual(calls[0],calls[1])
        self.assertEqual(r["mode"],"local")
        self.assertFalse(r["tools"])
        self.assertNotIn("contenu privé",str(r))

    def test_plan_json_parametre_optionnel_nul(self):
        plan={"calculs":[{"nom":"interroger_donnees","parametres":{
            "operation":"count","groups":["statut_commande"],"date_grain":None}}]}
        r,calls=self.dialogue([reponse(200,{"content":json.dumps(plan)}),reponse(200,{"content":"Analyse terminée."})])
        self.assertEqual(r["mode"],"ia")
        self.assertEqual(r["tools"],["interroger_donnees"])
        self.assertNotIn("date_grain",json.loads(calls[1]["messages"][1]["content"])["resultats"][0]["parametres"])
        self.assertEqual(calls[0]["tool_choice"],"auto")
        self.assertNotIn("tools",calls[1])
        self.assertNotIn("tool_choice",calls[1])

    def test_plan_interdit(self):
        plan={"calculs":[{"nom":"inconnu","parametres":{}}]}
        bad=reponse(200,{"content":json.dumps(plan)})
        with patch("agent.executer") as executer:
            r,calls=self.dialogue([bad,bad])
            executer.assert_not_called()
        self.assertEqual(len(calls),2)
        self.assertEqual(r["mode"],"local")

    def test_sans_fichier(self):
        with patch("agent.httpx.Client") as client:
            post=client.return_value.__enter__.return_value.post
            post.return_value=reponse(200,{"content":"Choisissez un fichier."})
            r=agent.repondre("Comment démarrer ?",[])
            self.assertEqual(r["mode"],"ia")
            self.assertNotIn("tools",post.call_args.kwargs["json"])
