"""Catalogue décisionnel exécutable. Aucun calcul arbitraire, aucune prédiction."""
import math
from .additivite import additive
import numpy as np
import pandas as pd
from .requete import dimensions, mesures, table, filtrer, valeur_sure, norm, desc, STR, enum, OUTILS_REQUETE
from .resultats import fr, nom, lien
from .inference import exclue

CATALOGUE = {
 "concentration": "HHI (0–1), CR4, part dominante, Shannon et Gini des parts; dimension catégorielle, mesure additive non négative facultative. Sans mesure: répartition des observations, pas des revenus.",
 "dispersion": "Coefficient de variation (échelle de ratio, zéro significatif confirmé), écart interquartile, part des valeurs atypiques selon IQR (pas erreurs prouvées), boxplot.",
 "evolution": "Variation relative et absolue, volatilité des variations sur périodes consécutives; date et mesure, médianes par défaut, somme seulement si additive; période observée, couverture.",
 "disparite": "Écart médian absolu et relatif entre groupes suffisamment documentés; distribution par groupe, pas classement de qualité sans objectif.",
 "association": "Pearson et Spearman, paires numériques complètes, relation descriptive, nuage agrégé par intervalles.",
 "association_categories": "V de Cramér, tableau croisé, couverture et effectifs attendus; ne pas déduire la causalité.",
 "ratio": "Ratio pondéré réussite/échec/conversion/utilisation/perte/non-conformité uniquement pour numérateur et dénominateur compatibles définis comme sous-ensemble.",
 "objectif": "Taux d'atteinte des objectifs explicites, direction min/max, mesure et colonne cible comparables; jamais de seuil inventé.",
 "statut": "Part d'un état explicitement demandé parmi les statuts renseignés, contexte métier à confirmer.",
 "qualite": "Complétude des champs choisis, validité de format, doublons suspects non confirmés; pas de score global arbitraire."
}
FILTRES=OUTILS_REQUETE[1]["function"]["parameters"]["properties"]["filters"]
OUTIL_KPI=desc("evaluer_kpi","Calcule des KPI décisionnels et leurs preuves/visualisations localement. "+ " ".join(f"{k}: {v}" for k,v in CATALOGUE.items()),{
 "operation":enum(list(CATALOGUE)), "measure":STR,"group":STR,"related":STR,"date":STR,"denominator":STR,
 "target":STR,"direction":enum(["min","max"]),"status":STR,"aggregation":enum(["median","sum","count"]),
 "grain":enum(["month","year","day"]),"ratio_scale":{"type":"boolean"},"filters":FILTRES
},["operation"])

def metric(label,v,unit,formula,used,base,interpretation,action,criticality="À examiner"):
    if not math.isfinite(float(v)): raise ValueError("KPI non fini.")
    return {"label":label,"value":float(v),"unit":unit,"detail":f"{interpretation} · {used}/{base} observations",
            "formula":formula,"used":int(used),"excluded":int(base-used),
            "interpretation":interpretation,"action":action,"criticality":criticality,"tone":"blue"}

def chart(title,kind,values,unit="",note="",**extra):
    return {"title":title,"type":kind,"values":values,"unit":unit,"note":note,**extra}

def points(series):
    return [{"label":str(k),"value":float(v)} for k,v in series.items()]

def safe_groups(df,c):
    return df[c].map(lambda v:str(v) if pd.notna(v) and valeur_sure(v) else None)

def compatibilite(df,measure):
    for c in ("currency","devise","unit","unite","pricetype","price_type"):
        if c in df and df[c].dropna().nunique()>1:
            raise ValueError("Plusieurs unités, devises ou types de mesure: filtrez "+c+" avant de comparer.")
    # Des montants avec plusieurs monnaies ne peuvent pas être agrégés.
    return True

def unite(d,df,m):
    return d.unites.get(m) or " ".join(str(df[c].dropna().iloc[0]) for c in ("currency","devise","unit","unite") if c in df and df[c].dropna().nunique()==1) or "unité source"

def evaluer(d,args,scenario="current"):
    op=args.get("operation")
    if op not in CATALOGUE: raise ValueError("KPI inconnu.")
    df=filtrer(d,table(d,scenario),args.get("filters",[]))
    n=len(df)
    if not n: raise ValueError("Aucune observation après filtrage.")
    m=args.get("measure"); g=args.get("group"); r=args.get("related"); date=args.get("date")
    nums=mesures(d); cats=dimensions(d); dates=[c for c in d.dates if not exclue(c)]
    metrics=[]; charts=[]; warnings=[]
    sujet = nom(m) if m else "nombre de lignes"

    def expliquer(titre, texte):
        metrics[-1].update(display_label=titre, display_detail=texte)

    def add(label,v,unit,formula,used,interpretation,action,crit="À examiner"):
        metrics.append(metric(label,v,unit,formula,used,n,interpretation,action,crit))
    def num(c):
        if c not in nums: raise ValueError("Mesure numérique autorisée requise.")
    def cat(c):
        if c not in cats: raise ValueError("Dimension catégorielle autorisée requise.")
    def enough(s,minimum=5):
        if len(s)<minimum: raise ValueError(f"Au moins {minimum} observations exploitables requises.")
    if op=="qualite":
        cols=[m] if m else nums+dates
        if not cols or any(c not in nums+dates+cats for c in cols): raise ValueError("Colonne exploitable requise.")
        values=[]
        for c in cols:
            valid=int(df[c].notna().sum())
            values.append({"label":c,"value":100*valid/n})
        worst=min(values,key=lambda x:x["value"])
        add("Couverture minimale des champs",worst["value"],"%","valeurs exploitables / observations × 100",round(n*worst["value"]/100),f"{worst['label']} est le champ le moins couvert","Vérifier les absences avant d'interpréter les écarts.", "À vérifier" if worst["value"]<100 else "Information")
        expliquer(f"Valeurs utilisables dans la colonne la moins complète", f"Dans « {nom(worst['label'])} », {round(n*worst['value']/100)} lignes sur {n} contiennent une valeur utilisable.")
        charts.append(chart("Couverture des champs exploitables","bar",sorted(values,key=lambda x:x["value"])[:12],"%","Les valeurs invalides converties en absences sont incluses."))
        # Distinguer absence initiale et valeur fournie mais non interprétable.
        from .formats import texte_propre
        formats=[]
        for c in cols:
            source=next((x for x,y in d.mapping.items() if y==c),c)
            if source not in d.original or c not in nums+dates:continue
            supplied=d.original.loc[df.index,source].map(texte_propre).notna()
            count=int(supplied.sum())
            if count:formats.append((c,100*int((supplied&df[c].notna()).sum())/count,count))
        if formats:
            c,valid,den=min(formats,key=lambda x:x[1])
            metrics.append(metric("Validité de format minimale",valid,"%","valeurs interprétables / valeurs source renseignées × 100",den,n,f"{c} : taux parmi {den} valeurs source renseignées","Contrôler les formats non interprétables; ne pas confondre avec la validité métier."))
            expliquer(f"Valeurs lisibles dans la colonne la plus difficile à lire", f"Dans « {nom(c)} », DataCoach a pu lire {round(den*valid/100)} des {den} valeurs renseignées.")

        if not args.get("filters"):
            suspects=len(set(df.index)&set(d.suspects))
            add("Part des répétitions suspectes",100*suspects/n,"%","répétitions suspectes / observations × 100",n,f"{suspects} répétitions suspectes encore présentes","Confirmer avant exclusion; la répétition n'est pas une erreur prouvée.")
            expliquer(f"Lignes qui pourraient être en double", f"Sur {n} lignes, {suspects} restent à vérifier avant toute suppression.")
    elif op=="concentration":
        cat(g)
        labels=safe_groups(df,g)
        if m:
            num(m); compatibilite(df,m)
            if not additive(m): raise ValueError("Additivité non établie : utilisez la concentration des observations ou une mesure de volume/montant explicite.")
            t=df[m].dropna()
            if (t<0).any(): raise ValueError("Concentration exige une mesure non négative.")
            keep=labels.notna()&df[m].notna()
            s=df.loc[keep,m].groupby(labels[keep]).sum()
        else:
            keep=labels.notna(); s=labels[keep].value_counts()
        used=int(keep.sum())
        if len(s)<2 or s.sum()<=0: raise ValueError("Deux catégories au total positif sont nécessaires.")
        s=s.sort_values(ascending=False); shares=s/s.sum(); pos=shares[shares>0]; hhi=float((shares**2).sum()); k=len(s)
        base=f"{m or 'observations'} par {g}"; top=str(s.index[0])
        add("Concentration HHI",hhi,"","Σ(part²), parts entre 0 et 1",used,f"{base} : {k} catégories; {top} représente {fr(100*shares.iloc[0])} %","Examiner la dépendance aux catégories dominantes; comparer à une répartition uniforme (1/n).")
        expliquer(f"Poids des grandes catégories", f"Pour « {sujet} » par {nom(g)}, le score vaut {fr(1/k)} si les {k} parts sont égales et 1 si une seule catégorie représente tout.")
        add("Contribution dominante",100*shares.iloc[0],"%","plus grande part × 100",used,f"{top} domine la répartition de {m or 'observations'}","Examiner la dépendance ou la représentativité de cette catégorie.")
        if g in {"produit", "nom_produit", "commodity"} and m in {"quantite","montant_total"}:
            critere = "en quantité" if m == "quantite" else "en montant"
            total = "des quantités renseignées" if m == "quantite" else "du montant total connu"
            expliquer(f"Part du premier produit {critere}", f"« {top} » arrive en tête parmi {k} produits et représente {fr(100*shares.iloc[0])} % {total}.")
        else:
            expliquer(f"Part de « {top} » dans « {sujet} »", f"Ce groupe arrive en tête parmi les {k} groupes de la colonne « {nom(g)} ».")
        if k>=4:
            add("Concentration CR4",100*shares.iloc[:4].sum(),"%","somme des quatre premières parts × 100",used,f"Quatre catégories sur {k} concentrent cette part","Examiner les quatre contributions principales.")
            expliquer(f"Part des quatre premières catégories", f"Ces quatre catégories sur {k} représentent ensemble cette part de « {sujet} ».")
        add("Diversité de Shannon",float(-(pos*np.log(pos)).sum()),"","−Σ(p × ln p)",used,f"Maximum théorique ln({k}) = {fr(math.log(k))}","Comparer uniquement des partitions de même périmètre.")
        expliquer(f"Diversité des catégories", f"Pour « {sujet} », le score va de 0 si une seule catégorie compte à {fr(math.log(k))} si les {k} parts sont égales.")
        asc=np.sort(shares.to_numpy()); gini=float(np.sum((2*np.arange(1,k+1)-k-1)*asc)/k)
        add("Gini des contributions",gini,"","Σ((2i−n−1)×part triée)/n",used,"0 = répartition égale des contributions","Vérifier les déséquilibres, sans présumer qu'ils sont indésirables.")
        expliquer(f"Inégalité des parts", f"Pour « {sujet} », 0 signifie que les parts sont égales. Plus le score augmente, plus elles diffèrent.")
        shown=shares.iloc[:10]*100
        if len(shares)>10: shown=pd.concat([shown,pd.Series({"Autres catégories":100*shares.iloc[10:].sum()})])
        cumul=shown.cumsum()
        charts.append(chart(f"Pareto — {base}","pareto",points(shown),"%","Parts et cumul; repère 80 % descriptif, pas objectif.",cumulative=[float(x) for x in cumul]))
    elif op=="dispersion":
        num(m); compatibilite(df,m); s=df[m].dropna(); enough(s,8)
        q1,med,q3=[float(x) for x in s.quantile([.25,.5,.75])]
        iqr=q3-q1; low=q1-1.5*iqr; high=q3+1.5*iqr
        atyp=(s.lt(low)|s.gt(high)); count=int(atyp.sum())
        unit=unite(d,df,m)
        add("Part de valeurs atypiques (IQR)",100*count/len(s),"%","hors [Q1−1,5×IQR ; Q3+1,5×IQR] / valeurs valides ×100",len(s),f"{count} observations atypiques de {m}; bornes {fr(low)} à {fr(high)} {unit}","Vérifier conditions et mesures extrêmes sans les supprimer automatiquement.")
        expliquer(f"Valeurs inhabituelles de « {sujet} »", f"Sur {len(s)} valeurs, {count} se situent en dehors de la plage de {fr(low)} à {fr(high)}. Vérifiez-les avant de les écarter.")
        if args.get("ratio_scale") is True and s.min()>=0 and s.mean()>0:
            add("Coefficient de variation",100*s.std(ddof=0)/s.mean(),"%","écart-type population / moyenne × 100",len(s),f"Dispersion relative de {m} (zéro significatif supposé/confirmé par contexte)","Comparer la variabilité à une mesure de même nature.")
            expliquer(f"Écarts autour de la moyenne de « {sujet} »", f"La moyenne est de {fr(s.mean())}. Les valeurs s’en écartent généralement d’environ {fr(s.std(ddof=0))}, soit ce pourcentage de la moyenne.")
        add("Écart interquartile",iqr,unit,"Q3 − Q1",len(s),f"50 % des valeurs centrales entre {fr(q1)} et {fr(q3)}","Évaluer la dispersion habituelle avant de fixer une tolérance.")
        expliquer(f"Écart au milieu des valeurs de « {sujet} »", f"La moitié centrale des valeurs se situe entre {fr(q1)} et {fr(q3)}.")
        inner=s[~atyp]
        charts.append(chart(f"Distribution — {m}","box",[],unit,"Boîte Q1–Q3, médiane et moustaches de Tukey; valeurs hors moustaches comptées.",boxes=[{"label":m,"low":float(inner.min()),"q1":q1,"median":med,"q3":q3,"high":float(inner.max()),"outliers":count}]))
    elif op=="disparite":
        num(m);cat(g);compatibilite(df,m)
        grouped=df[m].groupby(safe_groups(df,g))
        stats=grouped.agg(["count","size","median"])
        stats=stats[(stats["count"]>=3)&(stats["count"]/stats["size"]>=.6)].sort_values("median",ascending=False)
        if len(stats)<2: raise ValueError("Au moins deux groupes avec trois valeurs et 60 % de couverture.")
        hi,lo=stats.iloc[0],stats.iloc[-1]; u=unite(d,df,m); used=int(stats["count"].sum())
        add("Écart entre groupes",hi["median"]-lo["median"],u,"médiane maximale − médiane minimale",used,f"{stats.index[0]} ({fr(hi['median'])}) contre {stats.index[-1]} ({fr(lo['median'])})","Comparer les conditions et la composition des deux groupes.")
        expliquer(f"Écart entre les deux groupes extrêmes", f"Pour « {sujet} », la valeur du milieu est de {fr(lo['median'])} chez « {stats.index[-1]} » et de {fr(hi['median'])} chez « {stats.index[0]} ».")
        if lo["median"]>0:
            add("Écart relatif entre groupes",100*(hi["median"]-lo["median"])/lo["median"],"%","écart / médiane du groupe bas × 100",used,f"Référence observée : {stats.index[-1]}","Vérifier si l'écart reflète une différence réelle ou la structure des observations.")
            expliquer(f"Écart en pourcentage pour « {sujet} »", f"On compare la valeur du milieu de « {stats.index[0]} » à celle de « {stats.index[-1]} », prise comme référence.")
        boxes=[]
        for label in stats.index[:10]:
            s=grouped.get_group(label).dropna(); q1,med,q3=s.quantile([.25,.5,.75]); iqr=q3-q1
            inner=s[s.between(q1-1.5*iqr,q3+1.5*iqr)]
            boxes.append({"label":str(label),"low":float(inner.min()),"q1":float(q1),"median":float(med),"q3":float(q3),"high":float(inner.max()),"outliers":int(len(s)-len(inner))})
        charts.append(chart(f"Distributions de {m} par {g}","box",[],u,"Groupes suffisamment couverts; 10 au maximum.",boxes=boxes))
    elif op=="evolution":
        num(m);compatibilite(df,m)
        if date not in dates: raise ValueError("Date autorisée requise.")
        grain=args.get("grain","month"); agg=args.get("aggregation","median")
        if grain not in {"day","month","year"} or agg not in {"median","sum","count"}: raise ValueError("Granularité ou agrégat non autorisé.")
        if agg=="sum" and not additive(m): raise ValueError("Somme : mesure additive explicite requise.")
        p=df[date].dt.to_period({"day":"D","month":"M","year":"Y"}[grain])
        grp=df[m].groupby(p); stats=grp.agg(["count","size",agg]).rename(columns={agg: "value"}) if agg!="count" else grp.agg(["count","size"]).assign(value=lambda x:x["count"])
        stats=stats[(stats["count"]>=1)&(stats["count"]/stats["size"]>=.6)].sort_index()
        if len(stats)<2: raise ValueError("Deux périodes exploitables nécessaires.")
        s=stats["value"]; used=int(stats["count"].sum()); u=unite(d,df,m) if agg!="count" else "observations"
        type_valeur = {"median":"La valeur du milieu", "count":"Le nombre de valeurs", "sum":"Le total"}[agg]
        first,last=float(s.iloc[0]),float(s.iloc[-1])
        add("Évolution observée",last-first,u,"dernier agrégat − premier agrégat",used,f"{s.index[0]} : {fr(first)} → {s.index[-1]} : {fr(last)}","Vérifier la couverture et la comparabilité des périodes avant d'agir.")
        sens = "Hausse" if last > first else "Baisse" if last < first else "Aucun changement"
        expliquer(f"{sens} pour « {sujet} »", f"{type_valeur} passe de {fr(first)} ({s.index[0]}) à {fr(last)} ({s.index[-1]}).")
        if first>0:
            add("Variation relative",100*(last-first)/first,"%","(dernier − premier) / premier × 100",used,f"Variation sur les périodes observées, agrégat {agg}","Comparer des périodes de même couverture; ce n'est pas une prévision.")
            expliquer(f"{sens} en pourcentage pour « {sujet} »", f"Le calcul prend comme point de départ la valeur de {fr(first)} en {s.index[0]} et la compare à celle de {s.index[-1]}.")
        full=s.reindex(pd.period_range(s.index[0],s.index[-1],freq=s.index.freq))
        changes=full.pct_change(fill_method=None).where(full.shift(1)>0).replace([np.inf,-np.inf],np.nan).dropna()
        if len(changes)>=3:
            add("Volatilité des variations",100*changes.std(ddof=0),"points %","écart-type des variations relatives entre périodes consécutives",used,f"{len(changes)} transitions exploitables","Identifier les périodes instables; vérifier volume et couverture.")
            expliquer(f"Régularité des changements de « {sujet} »", f"Sur {len(changes)} changements successifs, un chiffre proche de zéro indique que les pourcentages de changement se ressemblent.")
        # Cap chart without collapsing gaps; KPI uses all periods.
        tail=full.tail(48)
        charts.append(chart(f"Évolution de {m} ({agg})","line",[{"label":str(k),"value":None if pd.isna(v) else float(v)} for k,v in tail.items()],u,"48 dernières périodes au maximum; lacunes non interpolées. Périodes incomplètes possibles."))
    elif op=="association":
        num(m);num(r)
        if m==r: raise ValueError("Deux mesures distinctes requises.")
        compatibilite(df,m)
        p=df[[m,r]].dropna(); enough(p,12)
        if min(p.nunique())<3: raise ValueError("Variabilité insuffisante.")
        pearson=float(p[m].corr(p[r])); spearman=float(p[m].rank().corr(p[r].rank()))
        add("Corrélation de Spearman",spearman,"","corrélation des rangs appariés",len(p),f"Association monotone observée entre {m} et {r}","Examiner les facteurs communs, les sous-groupes et les biais; pas de causalité.")
        expliquer(f"Les deux mesures suivent-elles le même ordre ?", f"{lien(m,r)}")
        add("Corrélation de Pearson",pearson,"","covariance / produit des écarts-types",len(p),f"Association linéaire observée entre {m} et {r}","Comparer Pearson et Spearman; vérifier la forme de la relation.")
        expliquer(f"Les deux mesures changent-elles à un rythme lié ?", f"{lien(m,r)}")
        bins=pd.qcut(p[r],q=min(12,p[r].nunique()),duplicates="drop")
        grouped=p.groupby(bins,observed=True).agg(x=(r,"median"),y=(m,"median"),n=(m,"size"))
        pts=[{"x":float(a.x),"y":float(a.y),"n":int(a.n)} for a in grouped.itertuples() if a.n>=3]
        if len(pts)>=2: charts.append(chart(f"Relation {r} / {m}","scatter",[],"","Points agrégés : médianes par quantiles, au moins 3 paires par point.",points=pts,x_label=r,y_label=m))
    elif op=="association_categories":
        cat(g);cat(r)
        if g==r: raise ValueError("Deux dimensions différentes requises.")
        cross=pd.crosstab(safe_groups(df,g),safe_groups(df,r)); used=int(cross.to_numpy().sum())
        if min(cross.shape)<2 or max(cross.shape)>12 or used<20: raise ValueError("Table croisée 2–12 modalités, au moins 20 paires.")
        expected=np.outer(cross.sum(axis=1),cross.sum(axis=0))/used
        if (expected<5).any(): raise ValueError("Effectifs attendus insuffisants pour une association interprétable.")
        chi=float(((cross.to_numpy()-expected)**2/expected).sum())
        v=math.sqrt(chi/(used*(min(cross.shape)-1)))
        add("V de Cramér",v,"","√(χ² / (n × min(r−1,c−1)))",used,f"Association catégorielle {g} / {r}","Identifier les combinaisons sur/sous-représentées; ne pas inférer de cause.")
        expliquer(f"Lien entre « {nom(g)} » et « {nom(r)} »", f"Plus ce chiffre est proche de 1, plus les deux catégories sont liées. Proche de 0, le lien est faible. Cela ne donne pas la cause.")
        pct=cross.div(cross.sum(axis=1),axis=0)*100
        charts.append(chart(f"Répartition de {r} selon {g}","heatmap",[],"%","Parts par ligne (%), effectifs visibles.",rows=[str(x) for x in cross.index],columns=[str(x) for x in cross.columns],cells=[[{"value":float(pct.iloc[i,j]),"n":int(cross.iloc[i,j])} for j in range(cross.shape[1])] for i in range(cross.shape[0])]))
    elif op=="ratio":
        num(m);den=args.get("denominator");num(den)
        if m==den or not additive(m) or not additive(den): raise ValueError("Numérateur et dénominateur additifs distincts requis.")
        compatibilite(df,m)
        if d.unites.get(m)!=d.unites.get(den): raise ValueError("Unités différentes.")
        p=df[[m,den]].dropna();p=p[(p[m]>=0)&(p[den]>0)&(p[m]<=p[den])];enough(p,3)
        total=float(p[den].sum())
        add(f"Ratio pondéré {m} / {den}",100*p[m].sum()/total,"%","Σ(numérateur) / Σ(dénominateur) × 100",len(p),f"Sur mêmes lignes, {fr(p[m].sum())} / {fr(total)}","Confirmer que le numérateur est un sous-ensemble du dénominateur, dans le même périmètre.","Hypothèse métier")
        expliquer(f"Part de « {sujet} » dans « {nom(den)} »", f"On compte {fr(p[m].sum())} sur {fr(total)} au total. Vérifiez que le premier nombre fait bien partie du second.")
        if g:
            cat(g); p=p.assign(_group=safe_groups(df,g).loc[p.index]); t=p.groupby("_group")[[m,den]].sum(); counts=p.groupby("_group").size()
            s=(100*t[m]/t[den])[counts>=3].sort_values(ascending=False).head(12)
            if len(s)>=2: charts.append(chart("Ratios pondérés par groupe","bar",points(s),"%","Paires valides; hypothèse de sous-ensemble à confirmer."))
    elif op=="objectif":
        num(m); target=args.get("target"); num(target); direction=args.get("direction")
        if target==m or direction not in {"min","max"} or not any(w in target for w in ("cible","target","objectif","goal","seuil","limit")): raise ValueError("Cible explicite et direction min (au moins) / max (au plus) requises.")
        compatibilite(df,m)
        if d.unites.get(m)!=d.unites.get(target): raise ValueError("Unités incompatibles.")
        p=df[[m,target]].dropna();enough(p,3); success=p[m].ge(p[target]) if direction=="min" else p[m].le(p[target])
        add("Taux d'atteinte des objectifs",100*success.mean(),"%","observations conformes à la cible / paires valides × 100",len(p),f"{int(success.sum())} observations satisfont la cible explicite {target}","Examiner les écarts à la cible; confirmer sens et unité du seuil.")
        expliquer(f"Objectifs atteints", f"Sur {len(p)} résultats comparables, {int(success.sum())} atteignent l’objectif fixé dans « {nom(target)} ».")
        charts.append(chart("Atteinte de la cible","donut",[{"label":"Cible atteinte","value":int(success.sum())},{"label":"Non atteinte","value":int((~success).sum())}],"observations"))
    elif op=="statut":
        cat(g);status=args.get("status")
        if not isinstance(status,str) or not status.strip(): raise ValueError("Statut exact requis.")
        s=safe_groups(df,g).dropna();enough(s,3)
        yes=s.map(norm).eq(norm(status))
        if not yes.any(): raise ValueError("Statut absent : rechercher la catégorie avant de conclure.")
        add(f"Part du statut {status}",100*yes.mean(),"%","observations du statut / statuts renseignés × 100",len(s),f"{int(yes.sum())} observations sur {len(s)}","Confirmer que ce statut correspond à l'issue métier visée.")
        expliquer(f"Part des lignes au statut « {status} »", f"Ce statut apparaît {int(yes.sum())} fois sur {len(s)} lignes où le statut est renseigné.")
        shares=s.value_counts(); top=shares.head(8)
        if len(shares)>8:top=pd.concat([top,pd.Series({"Autres":shares.iloc[8:].sum()})])
        charts.append(chart(f"Répartition de {g}","donut",points(top),"observations"))
    return {"operation":op,"metrics":metrics,"charts":charts,"matched":n,"filters":args.get("filters",[]),"warnings":warnings,
            "note":"Calculs locaux descriptifs sur les observations admissibles, sans prédiction ni causalité. Criticité métier à confirmer."}
