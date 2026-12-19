"""Association descriptive entre deux mesures, sans hypothèse de causalité."""
from .resultats import nom, lien, kpi, constat, fr
from .visualisation import graphique

def associer(df, donnees, choix):
    mesure, autre = choix["measure"], choix["related"]
    paires = df[[mesure,autre]].dropna()
    if len(paires)<12 or len(paires)<len(df)*0.6:
        return None
    if min(paires.nunique())<4:
        return None
    # Corrélation des rangs : mesure monotone, insensible aux unités.
    coefficient = float(paires[mesure].rank().corr(paires[autre].rank()))
    if not -1.000001 <= coefficient <= 1.000001:
        return None
    q1, q3 = paires[autre].quantile([0.25,0.75])
    if q1>=q3:
        return None
    bas = paires[paires[autre]<=q1][mesure]
    haut = paires[paires[autre]>=q3][mesure]
    if min(len(bas),len(haut))<3:
        return None
    labels = [f"{autre} ≤ {fr(q1)}",f"{autre} ≥ {fr(q3)}"]
    lignes = [{"label":labels[0],"value":float(bas.median()),"used":len(bas)},
              {"label":labels[1],"value":float(haut.median()),"used":len(haut)}]
    note = "Corrélation de Spearman sur paires complètes; quartiles descriptifs, pas des seuils métier ni une preuve causale."
    unite = donnees.unites.get(mesure) or "unité source"
    return {
        "metric":kpi(f"Lien entre « {nom(mesure)} » et « {nom(autre)} »",coefficient,"",lien(mesure, autre)),
        "chart":graphique(f"Médiane de {mesure} aux extrêmes de {autre}",lignes,unite,"bar",note),
        "finding":constat("Relation observée entre mesures",
            f"Corrélation de rang {fr(coefficient)} sur {len(paires)}/{len(df)} paires; "
            f"médianes {fr(bas.median())} et {fr(haut.median())} {unite} dans les deux groupes extrêmes."),
        "action":constat("Examiner les facteurs associés",
            "Vérifier les facteurs communs, la granularité et la stabilité de la relation avant d'en tirer une décision."),
        "evidence":{"id":"association_adaptative","method":note,
            "result":{"measure":mesure,"related":autre,"coefficient":coefficient,
                      "rows":lignes,"used":len(paires),"excluded":len(df)-len(paires)}},
        "question":{"question":f"Dans quelle mesure {autre} est-il associé à {mesure}, et quelles autres causes faut-il examiner ?",
                    "context":"Association des rangs, comparaison des quartiles et limites."}
    }
