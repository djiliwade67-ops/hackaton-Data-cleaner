"""Contrôle conservateur des chiffres rédigés avant affichage."""
import re
import unicodedata
from decimal import Decimal, InvalidOperation

NOMBRE = re.compile(r"(?<![\w])([+−-]?(?:\d{1,3}(?:[ \u202f\xa0]\d{3})+|\d+)(?:[.,]\d+)?(?:[eE][+-]?\d+)?)\s*(%|pour cent\b)?",re.I)


def chiffres(texte):
    for m in NOMBRE.finditer(texte):
        try:
            yield Decimal("".join(m[1].split()).replace(",",".").replace("−","-")),bool(m[2])
        except InvalidOperation:
            continue


APPROX = re.compile(r"\b(plus de|moins de|environ|près de|presque)\s+(\d+(?:[.,]\d+)?)\s*(?:%|pour cent)",re.I)


def verifier(texte,preuves,question="",periode=None):
    # Une affirmation sur les doublons exige un contrôle correspondant.
    normalise=unicodedata.normalize("NFKD",texte.lower()).encode("ascii","ignore").decode()
    if re.search(r"\b(?:doublons?|dupliqu\w*|repetitions? suspectes?)\b",normalise):
        controles=[p["resultat"] for p in preuves
                   if p.get("calcul") in {"compter_doublons","sensibilite","controle_qualite"}]
        sans=re.search(r"\b(?:aucun(?:e)? doublon|pas de doublon|zero doublon)\b",normalise)
        # Sans contrôle, seule une mention prudente, sans nombre ni absence affirmée, passe.
        if not controles and (sans or re.search(r"\d+\s+(?:doublons?|lignes? dupliq|repetitions?)",normalise)):
            return False
        if sans and any(c.get("suspects",0)>0 or c.get("nombre",0)>0 for c in controles):
            return False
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
    pourcents=[v for v,p in valeurs if p]
    def approx(m):
        n=Decimal(m[2].replace(",",".")); mot=m[1].lower()
        ok=any((n<v<=n+5) if mot=="plus de" else (n-5<=v<n) if mot=="moins de" else abs(v-n)<=1 for v in pourcents)
        return "" if ok else m[0]
    texte=APPROX.sub(approx,texte)
    # Arrondis à l'entier des valeurs calculées (au moins 10).
    valeurs |= {(round(v,0),p) for v,p in list(valeurs) if 10<=abs(v)<Decimal("1e15")}
    # Nombres repris de la question et années de la période du fichier.
    valeurs.update(chiffres(question))
    valeurs.update((Decimal(a),False) for a in re.findall(r"(?:19|20)\d\d",str(periode or "")))
    lignes=max((len(p["resultat"].get("rows",[])) for p in preuves),default=0)
    texte=re.sub(r"(?i)\btop\s*(\d+)|\b(\d+)(?= premiers?\b)",
                 lambda m: "" if int(m[1] or m[2])<=lignes else m[0],texte)
    texte=re.sub(r"(?m)^\s*\d+[.)]\s+","",texte)
    return all((v,p) in valeurs or (not p and (v,True) in valeurs) for v,p in chiffres(texte))
