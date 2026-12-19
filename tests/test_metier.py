"""Contrôles sur des schémas inédits, indépendants des archives Kaggle."""
import unittest
from datacoach.analyse import analyser
from datacoach.chat_calcul import calculer
from datacoach.formats import date
from datacoach.lecture import lire
from datacoach.nettoyage import preparer
from datacoach.requete import mesures
from datacoach.schema import identifiant


def lire_exemple(texte):
    return preparer(lire("inconnu.csv",texte.encode()))


class Metier(unittest.TestCase):
    def test_dates_sans_locale(self):
        for texte in ("February 29, 2024","29 févr. 2024","2024-02-29","2/29/2024 0:00"):
            with self.subTest(texte=texte):
                valeur,etat = date(texte,None)
                self.assertEqual(etat,"ok")
                self.assertEqual(str(valeur.date()),"2024-02-29")
        self.assertEqual(date("February 29, 2023",None)[1],"invalide")
        self.assertEqual(date("2/3/2024 0:00",None)[1],"ambigu")
        self.assertEqual(date("2/29/2024 24:90",None)[1],"invalide")

    def test_codes_compacts(self):
        for nom in ("invoicenumber","productcode","orderlinenumber","transaction_id","order_number"):
            self.assertTrue(identifiant(nom))
        d=lire_exemple("InvoiceNumber,ProductCode,Sales\n0001,110,34\n0001,120,28\n0004,141,26\n")
        self.assertEqual(mesures(d),["sales"])
        self.assertEqual(d.propre.invoicenumber.iloc[0],"0001")
        self.assertIsNone(calculer("Moyenne InvoiceNumber ?",d,"current"))
        self.assertNotIn("montant_total",d.propre)

    def test_commandes_et_annulations(self):
        d=lire_exemple("order_number,order_date,product_line,quantity_ordered,price_each,sales,status\n"
                       "001,3/29/2024 0:00,A,2,100,200,Shipped\n"
                       "001,3/30/2024 0:00,B,1,10,10,Shipped\n"
                       "003,4/11/2024 0:00,B,2,12,24,Cancelled\n")
        r=analyser(d,"inconnu")
        self.assertEqual(r["sector"],"ventes")
        self.assertEqual(r["metrics"][0]["value"],234)
        self.assertEqual(r["metrics"][1]["value"],2)
        self.assertIn("annulées",r["brief"][0]["fact"])
        self.assertEqual(str(d.propre.date_commande.iloc[2].date()),"2024-04-11")
        self.assertNotIn("id_commande",mesures(d))
        self.assertIsNone(calculer("Moyenne order_number ?",d,"current"))

    def test_catalogue_sans_confusion_entre_dates(self):
        d=lire_exemple("title,type,release_year,date_added\nAlpha,Movie,1985,10 juin 2022\nBeta,TV Show,2013,11 juin 2023\nGamma,TV Show,2002,\n")
        r=analyser(d,"inconnu")
        self.assertEqual(r["sector"],"audiovisuel")
        self.assertIn("2013",calculer("Année de sortie la plus récente ?",d,"current"))
        self.assertIn("2 observation",calculer("Combien de séries ?",d,"current"))
        self.assertIn("2022",r["period"])
        self.assertNotIn("1985",r["period"])
        self.assertIn("somme",calculer("Somme release_year ?",d,"current").lower())

    def test_dimensions_et_unites(self):
        d=lire_exemple("species,petal_width_mm,petal_length_mm\nA,3,8\nB,5,9\nC,7,16\n")
        self.assertEqual(analyser(d,"inconnu")["sector"],"botanique")
        self.assertIn("5 mm",calculer("Largeur moyenne des pétales en mm ?",d,"current"))
        self.assertIsNone(calculer("Largeur moyenne des pétales en cm ?",d,"current"))
        self.assertIsNone(calculer("Moyenne des pétales ?",d,"current"))

    def test_aucune_correspondance(self):
        d=lire_exemple("ville,quantite\nLyon,2\nRennes,8\n")
        self.assertIn("Aucune correspondance exacte",calculer("Combien de lignes pour la ville de Nantes ?",d,"current"))
        self.assertIsNone(calculer("Combien de lignes pour la ville de Lyon et Nantes ?",d,"current"))
