"""Contrôle conservateur des chiffres rédigés avant affichage."""
import re
from decimal import Decimal, InvalidOperation

NOMBRE = re.compile(r"(?<![\w])([+−-]?(?:\d{1,3}(?:[ \u202f\xa0]\d{3})+|\d+)(?:[.,]\d+)?(?:[eE][+-]?\d+)?)\s*(%|pour cent\b)?",re.I)


def chiffres(texte):
    for m in NOMBRE.finditer(texte):
        try:
            yield Decimal("".join(m[1].split()).replace(",",".").replace("−","-")),bool(m[2])
        except InvalidOperation:
            continue


def verifier(texte,preuves):
    valeurs=set()
    def ajouter(v,pct=False):
        if isinstance(v,dict):
            for k,x in v.items():
                if k not in {"limit","offset","filters","order","parametres","id"}:
                    ajouter(x,v.get("unit")=="%" or k=="coverage" or "percent" in k or "pct" in k or "share" in k or "part" in k)
        elif isinstance(v,list):
            for x in v:
                ajouter(x,pct)
        elif isinstance(v,(float,int)) and not isinstance(v,bool):
            n=Decimal(str(v))
            if n.is_finite():
                valeurs.add((n,pct))
                if abs(n)<Decimal("1e24"):
                    for places in (1,2):
                        valeurs.add((round(n,places),pct))
        elif isinstance(v,str):
            valeurs.update(chiffres(v))
    for preuve in preuves:
        ajouter(preuve["resultat"])
    texte=re.sub(r"(?m)^\s*\d+[.)]\s+","",texte)
    return all((v,p) in valeurs or (not p and (v,True) in valeurs) for v,p in chiffres(texte))
