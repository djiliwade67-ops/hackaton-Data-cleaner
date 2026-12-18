"""Interface des dix outils de DataCoach."""
from contextvars import ContextVar
from importlib import import_module
from pathlib import Path
import pandas as pd
import calculs

RACINE=Path(__file__).resolve().parent
DATA=(RACINE/"data").resolve()
DOCS=(RACINE/"documents").resolve()
LIMITE_SORTIE=5800

# --- État par session -------------------------------------------------------
# Chaque conversation web possède son propre tableau. Le mode console reste sur
# la session "local" (avec chargement du fichier de démonstration).
_SESSION=ContextVar("session_datacoach",default="local")
_ETATS={}


def _nouvel_etat():
    return {"tableau":None,"original":None,"nom":None,"journal":[],"graphique":None}


class _EtatSession:
    """Se comporte comme le dictionnaire d'origine, mais pour la session courante."""
    def _e(self):
        return _ETATS.setdefault(_SESSION.get(),_nouvel_etat())
    def __getitem__(self,cle): return self._e()[cle]
    def __setitem__(self,cle,valeur): self._e()[cle]=valeur
    def update(self,**valeurs): self._e().update(**valeurs)
    def get(self,cle,defaut=None): return self._e().get(cle,defaut)


_ETAT=_EtatSession()


def utiliser_session(identifiant):
    """Active la session pour le contexte courant; retourne le jeton à restituer."""
    return _SESSION.set(str(identifiant))


def quitter_session(jeton):
    _SESSION.reset(jeton)


def etat_session(identifiant):
    """Retourne l'état d'une session sans le créer (None si absente)."""
    return _ETATS.get(str(identifiant))


def supprimer_session(identifiant):
    _ETATS.pop(str(identifiant),None)


def charger_depuis_chemin(chemin):
    """Charge un fichier déjà validé (import utilisateur) dans la session courante."""
    chemin=Path(chemin)
    df=import_module("analyseur").charger_fichier(str(chemin))
    if df.empty: raise ValueError("Le fichier ne contient aucune donnée.")
    if len(df.columns)<1: raise ValueError("Le fichier ne contient aucune colonne.")
    _ETAT.update(tableau=df,original=df.copy(deep=True),nom=chemin.name,journal=[],graphique=None)
    return df


def formater_tableau(lignes,colonnes,limite=LIMITE_SORTIE):
    """Formate un tableau texte; tronque sans exposer les lignes brutes."""
    sortie=[" | ".join(map(str,colonnes)),"-+-".join("-"*max(3,len(str(c))) for c in colonnes)]
    ajoutes=0
    for ligne in lignes:
        valeurs=ligne if not isinstance(ligne,dict) else [ligne.get(c,"") for c in colonnes]
        texte=" | ".join("" if v is None or (not isinstance(v,(str,bytes)) and pd.isna(v)) else str(v) for v in valeurs)
        if sum(len(x)+1 for x in sortie)+len(texte)>limite: break
        sortie.append(texte); ajoutes+=1
    if ajoutes<len(lignes): sortie.append(f"... {len(lignes)-ajoutes} lignes omises")
    return "\n".join(sortie)


def _table(retour):
    if isinstance(retour,dict) and "columns" in retour and "rows" in retour:
        texte=formater_tableau(retour["rows"],retour["columns"])
        if retour.get("interpretation"):
            texte+="\n"+str(retour["interpretation"])
        return texte
    if isinstance(retour,dict):
        return "\n".join(f"{k}: {v}" for k,v in retour.items())
    return str(retour)


def _run(fn,*args,**kwargs):
    try: return _table(fn(*args,**kwargs))
    except (KeyError,ValueError,TypeError) as e: return f"Paramètre à vérifier : {e}"
    except Exception as e: return f"Calcul impossible ({type(e).__name__})."


def _df():
    if _ETAT["tableau"] is None and _SESSION.get()=="local": charger_fichier()
    if _ETAT["tableau"] is None: raise ValueError("Aucun fichier chargé : l'utilisateur doit d'abord importer un CSV ou Excel.")
    return _ETAT["tableau"]


def charger_fichier(chemin="data/02_ventes.csv"):
    """Charge un CSV ou Excel du dossier autorisé data/."""
    if _SESSION.get()!="local":
        return "Le fichier est importé par l'utilisateur depuis l'interface; aucun chargement n'est possible ici."
    fichier=(RACINE/str(chemin or "data/02_ventes.csv")).resolve()
    if not fichier.is_relative_to(DATA): return "Le fichier doit se trouver dans data/."
    if not fichier.is_file(): return f"Fichier introuvable : {fichier.name}"
    try:
        df=import_module("analyseur").charger_fichier(str(fichier))
        if df.empty: return "Le fichier ne contient aucune donnée."
        _ETAT.update(tableau=df,original=df.copy(deep=True),nom=fichier.name,journal=[])
        return f"Fichier chargé : {fichier.name} — {len(df)} lignes, {len(df.columns)} colonnes."
    except Exception as e: return f"Chargement impossible ({type(e).__name__})."


def diagnostic_donnees(complet=False):
    """Donne schéma et qualité; complet ajoute le rapport synthétique."""
    try:
        df=_df(); a=import_module("analyseur")
        _,classes=a.preparer_donnees(df); diag=a.analyser_donnees(df)
        lignes=[{"colonne":str(c),"type":str(df[c].dtype),
                 "classification":next((t for t,cs in classes.items() if c in cs),"inconnu"),
                 "manquantes":int(diag["valeurs_manquantes"].get(c,0))}
                for c in df.columns]
        out=f"Fichier: {_ETAT['nom']} | lignes: {len(df)} | doublons: {diag['doublons']}\n"
        out+=formater_tableau(lignes,["colonne","type","classification","manquantes"])
        out+="\nAlertes: "+"; ".join(map(str,diag["alertes"]))
        controle=import_module("nettoyeur").diagnostiquer(df)
        if isinstance(controle,dict):
            out+="\nContrôle du nettoyeur: cellules manquantes="+str(controle.get("total_valeurs_manquantes","n/a"))
            out+="; doublons="+str(controle.get("doublons","n/a"))
        atypiques=a.detecter_anomalies(df)
        if atypiques:
            anomalies=[{"colonne":str(c),"nombre":int(v.get("nombre",0)),
                        "pourcentage":v.get("pourcentage"),"methode":v.get("methode")}
                       for c,v in atypiques.items()]
            out+="\nValeurs atypiques à vérifier (non supprimées):\n"
            out+=formater_tableau(anomalies,["colonne","nombre","pourcentage","methode"])
        if complet:
            r=calculs.rapport(df)
            out+="\nAnalyses possibles: "+"; ".join(map(str,r.get("analyses_proposees",[])))
            stats=r.get("statistiques_numeriques",{})
            if stats:
                lignes_stats=[{"colonne":str(c),**valeurs} for c,valeurs in stats.items()]
                colonnes_stats=["colonne","count","mean","std","min","mediane","max","sum"]
                presentes=[c for c in colonnes_stats if c=="colonne" or any(c in ligne for ligne in lignes_stats)]
                out+="\nStatistiques: (indicateurs descriptifs)\n"+formater_tableau(lignes_stats,presentes)
            kpis=r.get("kpis",{})
            if kpis.get("kpi"):
                out+="\nKPI métier: (montants ambigus exclus)\n"
                out+=formater_tableau(kpis["kpi"],["indicateur","valeur","unite"])
            if kpis.get("constats"):
                out+="\nConstats: "+"; ".join(map(str,kpis["constats"]))
            out+="\nLimites: "+"; ".join(map(str,r.get("limites",[])))
        return out[:LIMITE_SORTIE]
    except Exception as e: return f"Diagnostic impossible ({type(e).__name__})."


def nettoyer_donnees():
    """Nettoie une copie du tableau et retourne le journal des corrections."""
    try:
        df=_df(); propre,journal=import_module("nettoyeur").nettoyer_donnees(df)
        _ETAT.update(tableau=propre,journal=journal)
        colonnes=["date","action","colonne","nombre","methode","statut"]
        return "Nettoyage terminé en mémoire; original intact.\n"+formater_tableau(journal,colonnes)
    except Exception as e: return f"Nettoyage impossible ({type(e).__name__})."


def agreger_donnees(colonne_mesure,operation="sum",colonnes_groupe=None,
                    colonne_date="",periode="",part=False):
    return _run(calculs.agreger,_df(),colonne_mesure,operation,colonnes_groupe or [],
                colonne_date or None,periode or None,part)


def classer_donnees(colonne_groupe,colonne_mesure="montant_total",limite=5,
                    sens="top",mode="classement",colonne_date="",periode=""):
    return _run(calculs.classer,_df(),colonne_mesure,colonne_groupe,limite,sens,
                mode,colonne_date or None,periode or None)


def comparer_periodes(colonne_date,colonne_mesure,periode_1,periode_2,
                      colonne_groupe="",frequence="mois"):
    return _run(calculs.comparer_periodes,_df(),colonne_date,colonne_mesure,
                periode_1,periode_2,colonne_groupe or None,frequence)


def filtrer_agreger(colonne_mesure,operation="sum",colonne_filtre="",
                    valeur_filtre="",colonne_groupe="",operateur="=",filtres=None):
    return _run(calculs.filtrer_agreger,_df(),colonne_mesure,operation,
                colonne_filtre or None,valeur_filtre or None,colonne_groupe or None,
                operateur,filtres)


def serie_temporelle(colonne_date,colonne_mesure,frequence="mois",
                     colonne_groupe="",creer_graphique=False):
    df=_df()
    retour=_run(calculs.serie_temporelle,df,colonne_date,colonne_mesure,
                frequence,colonne_groupe or None)
    if creer_graphique:
        try:
            # analyseur ne lit pas les montants « 25 000 FCFA » : on convertit la mesure
            # avec la même logique que les calculs, sur une copie.
            traces=df.copy()
            traces[colonne_mesure]=calculs._num(df,colonne_mesure)
            _ETAT["graphique"]=import_module("analyseur").creer_graphique(
                traces,colonne_groupe or colonne_date,colonne_mesure,type_graphique="ligne")
            retour+="\nGraphique créé et conservé pour l'interface."
        except Exception as e: retour+=f"\nGraphique impossible ({type(e).__name__})."
    return retour


def correlations(seuil=0.7):
    return _run(calculs.correlations,_df(),seuil)


def chercher_dans_documents(mots):
    """Recherche des passages dans les fiches locales."""
    cles=[m.lower() for m in str(mots).split() if len(m)>2]; trouves=[]
    for f in DOCS.glob("*"):
        if f.suffix.lower() not in (".md",".txt") or not f.is_file(): continue
        try:
            for p in f.read_text(encoding="utf-8-sig").split("\n\n"):
                score=sum(p.lower().count(m) for m in cles)
                if score: trouves.append((score,f.name,p.strip()))
        except (OSError,UnicodeError): pass
    trouves.sort(key=lambda x:(-x[0],x[1]))
    return "\n---\n".join(f"[{n}] {p}" for _,n,p in trouves[:4]) or "Aucune fiche correspondante."


DESCRIPTIONS=[
 {"type":"function","function":{"name":"charger_fichier","description":"Charge un CSV ou Excel placé sous data/. Sans chemin, charge data/02_ventes.csv.","parameters":{"type":"object","properties":{"chemin":{"type":"string"}}}}},
 {"type":"function","function":{"name":"diagnostic_donnees","description":"À appeler avant tout calcul groupé ou temporel. Retourne les noms exacts, types, classifications, manquants, doublons et alertes. complet=true ajoute le rapport, les KPI métier et les constats dérivés.","parameters":{"type":"object","properties":{"complet":{"type":"boolean"}}}}},
 {"type":"function","function":{"name":"nettoyer_donnees","description":"Nettoie le tableau en mémoire et retourne le journal des imputations et corrections. N'écrase pas l'original.","parameters":{"type":"object","properties":{}}}},
 {"type":"function","function":{"name":"agreger_donnees","description":"Agrège sum, mean, count, nunique, median, min, max ou std, globalement ou par plusieurs colonnes/périodes. part=true retourne le pourcentage du total.","parameters":{"type":"object","properties":{"colonne_mesure":{"type":"string"},"operation":{"type":"string","enum":["sum","mean","count","count_rows","nunique","median","min","max","std"]},"colonnes_groupe":{"type":"array","items":{"type":"string"}},"colonne_date":{"type":"string"},"periode":{"type":"string","enum":["jour","mois","trimestre","annee"]},"part":{"type":"boolean"}},"required":["colonne_mesure"]}}},
 {"type":"function","function":{"name":"classer_donnees","description":"Retourne top/bottom N de groupes par mesure; mode=non_vendus trouve les groupes absents d'une période AAAA-MM.","parameters":{"type":"object","properties":{"colonne_groupe":{"type":"string"},"colonne_mesure":{"type":"string"},"limite":{"type":"integer","minimum":1,"maximum":100},"sens":{"type":"string","enum":["top","bottom"]},"mode":{"type":"string","enum":["classement","non_vendus"]},"colonne_date":{"type":"string"},"periode":{"type":"string"}},"required":["colonne_groupe"]}}},
 {"type":"function","function":{"name":"comparer_periodes","description":"Compare deux périodes (mois AAAA-MM, trimestre AAAAQn, année AAAA), globalement ou par groupe; retourne valeurs, delta, pct et sens. colonne_groupe vide = total global.","parameters":{"type":"object","properties":{"colonne_date":{"type":"string"},"colonne_mesure":{"type":"string"},"periode_1":{"type":"string"},"periode_2":{"type":"string"},"colonne_groupe":{"type":"string"},"frequence":{"type":"string","enum":["jour","mois","trimestre","annee"]}},"required":["colonne_date","colonne_mesure","periode_1","periode_2"]}}},
 {"type":"function","function":{"name":"filtrer_agreger","description":"Applique plusieurs filtres (égalité, contient, comparaison numérique ou période AAAA-MM), puis agrège globalement ou par groupe.","parameters":{"type":"object","properties":{"colonne_mesure":{"type":"string"},"operation":{"type":"string","enum":["sum","mean","count","count_rows","nunique","median","min","max","std"]},"colonne_filtre":{"type":"string"},"valeur_filtre":{"type":"string"},"colonne_groupe":{"type":"string"},"operateur":{"type":"string","enum":["=","contient",">",">=","<","<=","periode"]},"filtres":{"type":"array","items":{"type":"object","properties":{"colonne":{"type":"string"},"operateur":{"type":"string","enum":["=","contient",">",">=","<","<=","periode"]},"valeur":{"type":"string"}},"required":["colonne","operateur","valeur"]}}},"required":["colonne_mesure"]}}},
 {"type":"function","function":{"name":"serie_temporelle","description":"Calcule l'évolution par jour/mois/trimestre/année, globalement ou par groupe. creer_graphique=true crée aussi une figure; les mois utilisent AAAA-MM.","parameters":{"type":"object","properties":{"colonne_date":{"type":"string"},"colonne_mesure":{"type":"string"},"frequence":{"type":"string","enum":["jour","mois","trimestre","annee"]},"colonne_groupe":{"type":"string"},"creer_graphique":{"type":"boolean"}},"required":["colonne_date","colonne_mesure"]}}},
 {"type":"function","function":{"name":"correlations","description":"Retourne les corrélations numériques dépassant le seuil; une corrélation ne prouve pas la causalité.","parameters":{"type":"object","properties":{"seuil":{"type":"number","minimum":0,"maximum":1}}}}},
 {"type":"function","function":{"name":"chercher_dans_documents","description":"Recherche une règle ou explication dans les fiches locales.","parameters":{"type":"object","properties":{"mots":{"type":"string"}},"required":["mots"]}}}
]
FONCTIONS={
 "charger_fichier":charger_fichier,"diagnostic_donnees":diagnostic_donnees,
 "nettoyer_donnees":nettoyer_donnees,"agreger_donnees":agreger_donnees,
 "classer_donnees":classer_donnees,"comparer_periodes":comparer_periodes,
 "filtrer_agreger":filtrer_agreger,"serie_temporelle":serie_temporelle,
 "correlations":correlations,"chercher_dans_documents":chercher_dans_documents,
}


def executer(nom,arguments):
    fonction=FONCTIONS.get(nom)
    if fonction is None: return f"Outil inconnu : {nom}"
    try: return fonction(**arguments)
    except (KeyError,ValueError,TypeError) as e: return f"Paramètre à vérifier : {e}"
    except Exception as e: return f"Erreur de l'outil ({type(e).__name__})."
