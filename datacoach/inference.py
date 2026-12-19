"""Types observés dans les colonnes inconnues, sans leur attribuer un sens métier."""
import re
from .formats import nombre, date, convention_date
from .schema import personnel, ANNEES_SORTIE

def exclue(nom):
    if nom in ANNEES_SORTIE:
        return False
    mots = set(nom.split("_"))
    return personnel(nom) or bool(mots & {
        "code", "identifier", "identifiant", "ref", "reference", "serial",
        "numero", "number", "index", "zip", "year", "annee", "month", "mois", "no", "postal", "iban", "account",
        "age", "sexe", "gender", "salary", "salaire", "diagnostic", "patient",
        "latitude", "longitude", "password", "token", "secret", "student",
        "eleve", "employee", "employe", "client", "customer"
    })

def type_observe(nom, serie):
    """Exige une couverture élevée. Une colonne inconnue reste une hypothèse."""
    if exclue(nom):
        return None
    valeurs = serie.dropna()
    if len(valeurs) < 3:
        return None
    textes = valeurs.astype(str)
    if textes.str.fullmatch(r"[+-]?0\d+").any():
        return None
    convention = convention_date(valeurs)
    if textes.str.fullmatch(r"\d{4}[-/.]\d{1,2}[-/.]\d{1,2}").mean() >= 0.9:
        if sum(date(v, convention)[1] == "ok" for v in valeurs) / len(valeurs) >= 0.9:
            return "date"
    # Une colonne entièrement séquentielle peut être un identifiant.
    paires = [nombre(v) for v in valeurs]
    valides = [v for v, statut in paires if statut == "ok"]
    if len(valides) / len(valeurs) < 0.9:
        return None
    if len(valides) == len(valeurs) and valeurs.nunique() == len(valeurs):
        if all(v.is_integer() for v in valides):
            tries = sorted(valides)
            if all(b-a == 1 for a,b in zip(tries, tries[1:])):
                return None
    return "nombre"
