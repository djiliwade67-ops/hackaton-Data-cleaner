"""Reconnaissance des colonnes : les noms sont normalisés, les valeurs restent intactes."""
import re
import unicodedata

def normaliser(texte):
    texte = unicodedata.normalize("NFKD", str(texte))
    texte = "".join(c for c in texte if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", "_", texte.lower()).strip("_")

ANNEES_SORTIE = {"release_year", "releaseyear", "annee_sortie", "annee_de_sortie", "year_released"}


def identifiant(nom):
    compact = nom.replace("_","")
    if re.fullmatch(r"(?:order|orderline|invoice|customer|product|transaction|account|ticket|tracking|serial|client|commande|facture|reservation|item|show)(?:id|code|number|no|numero)", compact):
        return True
    return nom == "id" or nom.startswith("id_") or nom.endswith("_id") or nom in {"code", "reference", "code_client"}

def personnel(nom):
    if nom in {"product_name", "machine_name", "site_name"}:
        return False
    mots = {"email", "mail", "telephone", "phone", "adresse", "nom_complet",
            "prenom", "personne", "matricule", "password", "nom_client", "nom_employe",
            "name", "firstname", "lastname", "ip", "ssn", "birth", "naissance"}
    return any(mot in nom for mot in mots - {"ip", "name"}) or bool(set(nom.split("_")) & {"ip", "name"}) or identifiant(nom) or nom in {"nom", "client", "patient"} or bool(set(nom.split("_")) & {"matricule", "identifier", "identifiant", "ssn", "iban", "student", "employee", "eleve", "employe", "patient", "secret", "token"})

def date_colonne(nom):
    return "date" in nom.split("_") or nom in {"timestamp", "jour", "datetime"}

def nombre_colonne(nom):
    if nom in {"priceflag","price_flag","pricetype","price_type","type_prix","type_de_prix"}:
        return False
    if personnel(nom) or date_colonne(nom):
        return False
    return nom in ANNEES_SORTIE or nom in {"mesure","cible_minimale","cible_maximale"} or any(m in nom for m in (
        "montant", "prix", "cout", "ca_total", "revenue", "chiffre_affaires",
        "quantite", "stock", "duree", "temps", "consommation", "energie", "kwh",
        "temperature", "defaut", "production", "volume", "nb_", "nombre",
        "taux", "score", "note", "distance", "budget", "depense", "retard",
        "amount", "price", "quantity", "sales", "cost", "defect", "units"))

def devise_colonne(nom):
    return any(m in nom for m in ("montant", "prix", "cout", "revenue",
                                   "chiffre_affaires", "budget", "depense", "amount", "price", "cost"))

def groupe_autorise(nom):
    return not personnel(nom) and any(m in nom for m in (
        "espece", "format", "genre", "produit", "product", "commodity", "marchandise", "marche", "market", "pays", "country", "currency", "devise", "unite", "unit", "pricetype", "priceflag", "admin1", "admin2", "categorie", "category", "statut", "status",
        "ville", "region", "secteur", "mode_paiement", "site", "atelier",
        "machine", "canal", "type", "filiere", "segment", "service", "groupe",
        "culture", "crop", "parcelle", "plot", "classe", "class", "formation", "programme",
        "program", "cohorte", "cohort", "route", "trajet", "ligne", "zone", "region",
        "department", "departement", "campus", "branch", "fleet", "equipement", "variete", "station", "location", "lieu", "municipality", "commune", "district", "province", "warehouse", "entrepot", "channel", "segment", "batch", "lot", "species", "espece", "material", "materiau", "process", "processus", "department", "division", "class", "model", "modele", "scenario"))
