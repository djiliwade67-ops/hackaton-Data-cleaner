"""Non-régression : une vente peut être décrite par prix et quantité."""
import csv
import io
import unittest
from fastapi.testclient import TestClient
from datacoach.lecture import lire
from datacoach.nettoyage import preparer
from datacoach.analyse import analyser
from datacoach.registre import executer
from server import app

def donnees(texte):
    return preparer(lire("test.csv",texte.encode("utf-8")))

class VentesNouveauSchemaTests(unittest.TestCase):
    def test_french_without_total(self):
        d=donnees("id_vente,date,produit,categorie,quantite,prix_unitaire,code_client\n1,2026-11-02,A,C1,2,450,0042\n2,2026-11-03,B,C2,3,700,0008\n")
        r=analyser(d,"test.csv",objectif="analyse")
        self.assertEqual(r["sector"],"ventes")
        self.assertEqual(r["metrics"][0]["value"],3000)
        self.assertEqual(r["metrics"][0]["label"],"Montant brut calculé")
        self.assertEqual(r["metrics"][0]["unit"],"unité source")
        self.assertEqual(r["objective_status"],"Analyse exploratoire.")
        self.assertNotIn("montant_total",d.original.columns)
        self.assertEqual(d.propre.id_client.iloc[0],"0042")
        self.assertIn("quantite × prix_unitaire",r["method"])
        self.assertIn("Montants observés par jour",[x["title"] for x in r["charts"]])
        self.assertEqual([x["value"] for x in r["charts"][0]["values"]],[900,2100])
        self.assertEqual(executer(d,"agreger",{"operation":"sum","measure":"montant_total"})["rows"][0]["value"],3000)

    def test_aliases_with_currency(self):
        d=donnees("sale_id,product,qty,unit_price_eur\n1,A,2,10.50\n2,B,3,20\n")
        r=analyser(d,"test.csv")
        self.assertEqual(r["sector"],"ventes")
        self.assertEqual(r["metrics"][0]["value"],81)
        self.assertEqual(r["metrics"][0]["unit"],"EUR")

    def test_preserve_declared_total(self):
        d=donnees("produit,quantite,prix_unitaire,montant_total\nA,2,100,180\nB,3,100,\n")
        self.assertEqual(analyser(d,"test.csv")["metrics"][0]["value"],180)
        self.assertEqual(d.derivees,{})
        self.assertTrue(d.propre.montant_total.isna().iloc[1])

    def test_missing_negative_and_zero(self):
        d=donnees("produit,quantite,prix_unitaire\nA,2,100\nB,,50\nC,-1,40\nD,0,25\nE,2,-3\n")
        r=analyser(d,"test.csv")
        self.assertEqual(r["metrics"][0]["value"],200)
        self.assertEqual(d.propre.montant_total.notna().sum(),2)
        self.assertTrue(any(x["titre"]=="Montants bruts non calculables" and x["nombre"]==3 for x in r["quality"]))

    def test_mixed_curr_not_aggregated(self):
        d=donnees("produit,quantite,prix_unitaire\nA,2,10 EUR\nB,3,20 FCFA\n")
        self.assertTrue(d.propre.montant_total.isna().all())
        self.assertIsNone(analyser(d,"test.csv")["metrics"][0]["value"])

    def test_non_sales_not_forced(self):
        d=donnees("produit,stock,quantite,prix_unitaire\nA,100,2,25\n")
        self.assertEqual(analyser(d,"test.csv")["sector"],"stock")
        self.assertNotIn("montant_total",d.propre)

    def test_sale_key_without_declared_total(self):
        d=donnees("id_vente,produit,quantite,prix_unitaire\n1,A,2,10\n1,A,2,10\n2,A,2,10\n")
        self.assertEqual(len(d.propre),2)
        self.assertEqual(analyser(d,"test.csv")["metrics"][0]["value"],40)
        self.assertEqual(analyser(d,"test.csv",scenario="without")["metrics"][0]["value"],20)

    def test_report_export_and_tools_same_amount(self):
        c=TestClient(app)
        r=c.post("/api/import",files={"fichier":("boutique.csv",b"produit,quantite,prix_unitaire\nA,2,100\nB,3,10\n")})
        self.assertEqual(r.status_code,200,r.text)
        session=r.json()["session"]
        rapport=c.get("/api/rapport",params={"session_id":session}).json()
        csv_export=c.get("/api/export",params={"session_id":session}).content.decode("utf-8-sig")
        lignes=csv.DictReader(io.StringIO(csv_export),delimiter=";")
        self.assertEqual(sum(float(x["montant_total"]) for x in lignes),rapport["metrics"][0]["value"])
        outil=c.post("/api/analyse",json={"session_id":session,"outil":"agreger","params":{"operation":"sum","measure":"montant_total"}}).json()
        self.assertEqual(outil["result"]["rows"][0]["value"],230)

if __name__=="__main__":
    unittest.main()
