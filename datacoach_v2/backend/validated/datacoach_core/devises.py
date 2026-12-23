"""Devise explicite, sans taux de change inventé ni somme multidevise."""
import re
import pandas as pd

MOTIFS = {
    "FCFA":re.compile(r"(?<![A-Za-z])(?:FCFA|CFA|F)(?![A-Za-z])",re.I),
    "XOF":re.compile(r"(?<![A-Za-z])XOF(?![A-Za-z])",re.I),
    "XAF":re.compile(r"(?<![A-Za-z])XAF(?![A-Za-z])",re.I),
    "EUR":re.compile(r"€|(?<![A-Za-z])EUR(?![A-Za-z])",re.I),
    "USD":re.compile(r"(?<![A-Za-z])USD(?![A-Za-z])",re.I),
}

def reconnaitre(texte):
    return [devise for devise,motif in MOTIFS.items() if motif.search(str(texte))]

def identifier(colonne,serie):
    explicites = set()
    for valeur in serie.dropna():
        explicites.update(reconnaitre(valeur))
    nom = str(colonne).lower()
    for devise in ("FCFA","XOF","XAF","EUR","USD"):
        code = devise.lower()
        if code in nom.split("_") or re.fullmatch(
            rf"(?:{code}(?:price|cost|amount|value|prix|montant)|(?:price|cost|amount|value|prix|montant){code})", nom
        ):
            explicites.add(devise)
    # Une mention générique CFA n’est pas une preuve de zone monétaire.
    if "FCFA" in explicites and len(explicites & {"XAF","XOF"})==1 and len(explicites)==2:
        explicites.discard("FCFA")
    return explicites

def retirer(texte,devise):
    if pd.isna(texte):
        return texte
    if not devise:
        return texte
    nettoye = MOTIFS[devise].sub("",str(texte))
    if devise in {"XOF","XAF"}:
        nettoye = MOTIFS["FCFA"].sub("",nettoye)
    return nettoye.strip()
