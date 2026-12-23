"""Bilan des transformations effectivement appliquées à la copie de travail."""


def bilan_nettoyage(donnees, df, scenario):
    sources = {role: source for source, role in donnees.mapping.items()}
    colonnes = []
    for col in donnees.propre:
        source = sources.get(col, col)
        derivee = col in donnees.derivees
        avant = donnees.comptes_source.get(source) if not derivee else None
        apres = int(donnees.propre[col].notna().sum())
        utilise = int(df[col].notna().sum())
        role = ("Calculée" if derivee else "Date" if col in donnees.dates
                else "Nombre" if col in donnees.numeriques else "Texte")
        colonnes.append({"colonne":col,"source":None if derivee else source,"type":role,
                         "avant":avant,"apres":apres,"utilise":utilise,
                         "absents":len(df)-utilise})
    operations = list(donnees.audit)
    if scenario == "without":
        operations.append({"operation":"Exclusion du scénario","colonne":"Toutes",
                           "nombre":len(donnees.propre)-len(df),
                           "detail":"Répétitions suspectes retirées de ce scénario uniquement."})
    return {"lignes_source":len(donnees.original),"lignes_copie":len(donnees.propre),
            "lignes_utilisees":len(df),"exactes_retirees":len(donnees.original)-len(donnees.propre),
            "suspectes":len(donnees.suspects),"operations":operations,"colonnes":colonnes,
            "note":"La source est conservée. Les valeurs absentes ou invalides ne sont pas imputées. "
                   "Les comptes par colonne sont mesurés avant déduplication, après nettoyage et dans le scénario actif."}
