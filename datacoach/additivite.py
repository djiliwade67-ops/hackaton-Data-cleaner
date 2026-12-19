"""Règle commune aux KPI, outils IA et requêtes locales."""
ADDITIF={"montant_total","montant_commande","montant_paye","cout_total","production","quantite","defauts","revenue","sales","volume","inscrits","admis","passagers","units_sold","reussites","echecs","succes","successes","failures","accepted","rejected","admissions","inscriptions","capacite","capacity","utilises","used","traites","processed","incidents","events","pertes","losses"}

def additive(c):
    return c in ADDITIF or (c.startswith(("nombre_","nb_","total_","quantite_","montant_","volume_","count_")) and not any(x in c for x in ("prix","price","taux","rate","stock","score","ratio","temperature","duree","time","pct","pourcent","percent","moyen","average","median")))

def exiger_additive(mesure):
    if not additive(mesure):
        raise ValueError("Somme impossible : additivité non établie pour cette mesure.")
