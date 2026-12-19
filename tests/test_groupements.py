"""Essais sur des domaines non prévus dans le lexique métier."""
import unittest
from datacoach.analyse import analyser
from datacoach.groupements import grouper
from datacoach.lecture import lire
from datacoach.nettoyage import preparer
from datacoach.plan_adaptatif import catalogue


def source(csv, mapping=None):
    return preparer(lire("sans_indice.csv",csv.encode()),mapping)


class Groupements(unittest.TestCase):
    def setUp(self):
        self.d=source("texture,brillance,date_mesure\nMat,7,2025-02-03\nMat,5,2025-02-06\nLisse,9,2025-01-05\nLisse,3,2025-01-04\nLisse,12,2025-01-05\n")

    def test_dashboard_et_rapport(self):
        d=source("finition,brillance\nMat,2\nMat,4\nMat,8\nSatin,10\nSatin,13\nSatin,19\n")
        r=analyser(d,"autre.csv")
        self.assertEqual(r["charts"][0]["values"][0]["value"],13)
        self.assertIn("finition",r["brief"][0]["question"])

    def test_inedit(self):
        self.assertIn("texture",catalogue(self.d)["groups"])
        for terme,attendu in [("moyenne",8),("maximum",12),("minimum",3),("médiane",9)]:
            with self.subTest(operation=terme):
                q=f"Montre le graphique de la {terme} de brillance par texture"
                rep=grouper(q,[],self.d,"current")
                points=rep["charts"][0]["values"]
                self.assertEqual(dict((x["label"],x["value"]) for x in points)["Lisse"],attendu)

    def test_chronologie(self):
        r=grouper("Graphique du nombre de lignes par mois",[],self.d,"current")
        self.assertEqual(r["charts"][0]["type"],"line")
        self.assertEqual([x["value"] for x in r["charts"][0]["values"]],[3,2])

    def test_pas_de_somme_injustifiee(self):
        r=grouper("Somme de brillance par texture",[],self.d,"current")
        self.assertIn("additivité",r["answer"])
        self.assertNotIn("charts",r)

    def test_noms_origine_et_scenario(self):
        d=source("motif,volume\nChevron,10\nChevron,10\nPois,20\nPois,21\n",
                 {"motif":"groupe","volume":"quantite"})
        for scenario,valeur in [("current",20),("without",10)]:
            r=grouper("Diagramme du total de volume par motifs",[],d,scenario)
            self.assertEqual(r["charts"][0]["values"][1]["value"],valeur)

    def test_ambiguite(self):
        d=source("texture_avant,texture_apres,brillance\nA,B,4\nA,B,8\nB,A,3\nB,A,9\n")
        r=grouper("Nombre de lignes par texture",[],d,"current")
        self.assertIn("texture avant",r["answer"])
        self.assertIn("texture apres",r["answer"])
        self.assertNotIn("charts",r)

    def test_qcm_en_chaine(self):
        d=source("texture_avant,texture_apres,eclat_avant,eclat_apres\nA,B,4,7\nA,B,8,3\nB,A,3,2\nB,A,9,4\n")
        q="Graphique de la moyenne de eclat par texture"
        r=grouper(q,[],d,"current",{"group":"absente"})
        self.assertEqual(len(r["clarification"]["options"]),2)
        r=grouper(q,[],d,"current",{"group":"texture_avant"})
        self.assertEqual(r["clarification"]["kind"],"measure")
        selection={**r["clarification"]["selection"],"measure":"eclat_apres"}
        r=grouper(q,[],d,"current",selection)
        self.assertEqual(r["charts"][0]["values"][0]["value"],5)
        suite=grouper("Et le tableau ?",[{"role":"user","content":r["resolved_question"],
                                           "selection":r["selection"]}],d,"current")
        self.assertIn("texture avant",suite["answer"])

    def test_changement_axe(self):
        d=source("texture,atelier,brillance\nMat,A,7\nMat,B,5\nLisse,A,9\nLisse,B,3\n")
        h=[{"role":"user","content":"Graphique de la moyenne de brillance par texture"}]
        r=grouper("Et par atelier ?",h,d,"current")
        self.assertEqual(r["charts"][0]["values"][0]["value"],8)
        self.assertIsNone(grouper("Et par atelier ?",[],d,"current"))

    def test_conseil_metier(self):
        from datacoach.priorites import conseiller
        for csv,mot in [("produit,stock\nA,0\nB,3\n","réserve"),
                        ("produit,montant_total\nA,10\nB,30\n","marge")]:
            r=analyser(source(csv),"test.csv")
            self.assertIn(mot,conseiller("Par où commencer ?",r)["answer"])
            self.assertIsNone(conseiller("Que surveiller en 2024 ?",r))

    def test_objectif(self):
        from datacoach.selection_kpi import plan_local
        d=source("canal,produit,montant_total,date_vente\nWeb,A,3,2025-02-01\nWeb,B,4,2025-02-02\nTel,A,9,2025-03-02\nTel,B,6,2025-03-03\n")
        self.assertEqual(plan_local(d,"Le chiffre d’affaires progresse-t-il ?")[0]["operation"],"evolution")
        for objectif,g in [("","produit"),("Comparer les canaux par canal","canal")]:
            self.assertEqual(next(p["group"] for p in plan_local(d,objectif) if "group" in p),g)

    def test_relance_circulaire(self):
        q="Quel est le nombre de lignes par texture ?"
        r=grouper("Génères en un diagramme circulaire",[{"role":"user","content":q}],self.d,"current")
        self.assertEqual(r["charts"][0]["type"],"donut")
        self.assertEqual(sum(x["value"] for x in r["charts"][0]["values"]),5)
        r=grouper("Diagramme circulaire de la moyenne de brillance par texture",[],self.d,"current")
        self.assertEqual(r["charts"][0]["type"],"bar")
        self.assertIn("trompeur",r["answer"])

    def test_reprise(self):
        q="Brillance moyenne par texture"
        r=grouper(q,[],self.d,"current")
        suite=grouper("Et le diagramme ?",[{"role":"user","content":r["resolved_question"]}],self.d,"current")
        self.assertEqual(suite["charts"][0]["values"][0]["value"],8)

    def test_non_divulgation(self):
        d=source("email,texture\nx@test.fr,A\nx@test.fr,A\ny@test.fr,B\ny@test.fr,B\n")
        r=grouper("Nombre de lignes par email",[],d,"current")
        self.assertNotIn("@",str(r))
        self.assertNotIn("charts",r)
