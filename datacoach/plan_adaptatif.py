"""Le modèle choisit des opérations autorisées, jamais des chiffres ni du code."""
from .inference import exclue
from .schema import groupe_autorise

OPERATIONS = {"comparaison", "evolution", "ratio", "contribution", "association"}

def catalogue(donnees):
    df = donnees.propre
    mesures = []
    for col in donnees.numeriques:
        if exclue(col):
            continue
        serie = df[col].dropna()
        if len(serie) < 3:
            continue
        mesures.append({"column":col, "unit":donnees.unites.get(col,""),
                        "available":len(serie), "integer":bool(serie.mod(1).eq(0).all()),
                        "inferred":col in donnees.types_inferes})
    groupes = [c for c in df if groupe_autorise(c) and not exclue(c)
               and c not in donnees.numeriques and c not in donnees.dates
               and 2 <= df[c].nunique() <= 30]
    dates = [c for c in donnees.dates if not exclue(c) and df[c].nunique() >= 2]
    return {"measures":mesures[:40], "groups":groupes[:20], "dates":dates[:10],
            "rows":len(df)}

def valider(plan, infos):
    """Ignore tout champ étranger au contrat (p. ex. valeurs, code ou commandes)."""
    if not isinstance(plan,dict) or not isinstance(plan.get("analyses"),list):
        return []
    mesures = {m["column"] for m in infos["measures"]}
    resultat = []
    for item in plan["analyses"][:6]:
        if not isinstance(item,dict):
            continue
        op = item.get("operation")
        if not isinstance(op,str) or op not in OPERATIONS:
            continue
        m = item.get("measure")
        if not isinstance(m,str) or m not in mesures:
            continue
        choix = {"operation":op,"measure":m}
        if op=="association":
            autre = item.get("related")
            if isinstance(autre,str) and autre in mesures and autre!=m:
                choix["related"] = autre
                if choix not in resultat:
                    resultat.append(choix)
            continue
        cle = "date" if op=="evolution" else "group"
        autorises = infos["dates"] if cle=="date" else infos["groups"]
        dimension = item.get(cle)
        if op != "ratio" or dimension is not None:
            if not isinstance(dimension,str) or dimension not in autorises:
                continue
            choix[cle] = dimension
        if op=="ratio":
            den = item.get("denominator")
            if not isinstance(den,str) or den not in mesures or den==m:
                continue
            choix["denominator"] = den
        if choix not in resultat:
            resultat.append(choix)
    return resultat[:3]

def plan_local(infos, objectif):
    """Sans IA : comparaison de mesures observées, sans supposer leur additivité."""
    mots = objectif.lower().replace("_"," ").split()
    mesures = sorted(infos["measures"],
        key=lambda m:sum(mot in m["column"] for mot in mots if len(mot)>3),reverse=True)
    choix = []
    for mesure in mesures[:4]:
        nom = mesure["column"]
        if infos["groups"]:
            choix.append({"operation":"comparaison","measure":nom,"group":infos["groups"][0]})
        if infos["dates"]:
            choix.append({"operation":"evolution","measure":nom,"date":infos["dates"][0]})
    if len(mesures)>=2:
        for autre in mesures[1:4]:
            choix.append({"operation":"association","measure":mesures[0]["column"],"related":autre["column"]})
    return choix[:10]
