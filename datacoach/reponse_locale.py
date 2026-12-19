"""Réponses de secours déterministes : exposer les preuves déjà calculées."""
from .resultats import fr

def preuves(question, rapport):
    """Select only specific analyses when the question actually requests them."""
    q = question.lower()
    for preuve in rapport.get("evidence",[]):
        identifiant = preuve["id"]
        r = preuve.get("result",{})
        if identifiant=="montant_calcule" and any(m in q for m in (
                "montant brut", "chiffre d'affaires", "chiffre d’affaires",
                "total des ventes", "encaissement")):
            mesure = rapport["metrics"][0]
            if mesure["value"] is not None:
                return (
                    f"Montant brut calculé : {fr(mesure['value'])} {mesure['unit']}. "
                    f"Base : {preuve['used']} lignes exploitables, "
                    f"{preuve['excluded']} exclues. "
                    "Calcul : quantité × prix unitaire. Les remises, taxes et "
                    "encaissements ne sont pas confirmés par ce calcul."
                )
        if identifiant=="marge" and any(m in q for m in ("marge","rentab","profit","coût")):
            return (f"Marge sur les lignes appariées : {fr(preuve.get('value'))} %. Base : {preuve.get('used')} lignes, {preuve.get('excluded')} exclues. Il ne s’agit pas du résultat net comptable.")
        if identifiant=="contribution" and any(m in q for m in ("pareto","80 %","80%","concentration","dominant")):
            lignes = [f"• {v['label']} : {fr(v['share'])} % du total; cumul {fr(v['cumulative'])} %." for v in r["rows"][:5]]
            groupes = "produits" if r.get("group")=="produit" else "catégories"
            return (f"{r['categories_80']} {groupes} sur {r['categories']} atteignent au moins 80 % du montant connu.\n"
                    +"\n".join(lignes)+f"\nBase : {r['used']} montants utilisables, {r['excluded']} exclus. "
                    "Comparer les coûts et la demande avant de modifier le portefeuille.")
        if identifiant=="comparaison_mensuelle" and any(m in q for m in ("écart","période","mois","évolution")):
            t=r["total"]
            lignes = [f"• {x['label']} : {fr(x['delta'])} {r['unit'] or 'unités source'}" for x in r["rows"][:5]]
            return (f"{r['months'][0]} : {fr(t['before'])} → {r['months'][1]} : {fr(t['after'])}. "
                    f"Écart {fr(t['delta'])} {r['unit'] or 'unités source'}.\n"
                    +"\n".join(lignes)+f"\nMontants renseignés : {t['before_used']} et {t['after_used']}. {r['note']}")
        if identifiant=="qualite_par_groupe" and any(m in q for m in ("défaut","qualité","pondéré","non-conformité")):
            lignes=[f"• {x['label']} : {fr(x['rate'])} % ({fr(x['numerator'])}/{fr(x['denominator'])})." for x in r["rows"][:6]]
            return ("Le taux pondéré global est de "+fr(r["total"]["rate"])+" %.\n"
                    +"\n".join(lignes)+f"\n{r['excluded']} lignes exclues. Examiner à la fois le taux et le volume de défauts.")
    return None
