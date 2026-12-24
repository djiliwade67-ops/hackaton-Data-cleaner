import { $, node, number, set } from "./dom.js";
import { drawCharts, drawMetrics } from "./charts.js";

const field = key => ({usdprice:"Prix en dollars",price:"Prix",quantite:"Quantité",
  montant_total:"Montant total",date_vente:"Date de vente",prix_unitaire:"Prix par unité",
  date:"Date",humidite:"Humidité"})[key] || key.replaceAll("_"," ");
const nf = n => new Intl.NumberFormat("fr-FR").format(n);

function freshness(d) {
  const x=d.latest;
  if(!x) return "Aucune date exploitable pour situer les relevés dans le temps.";
  const age=x.days<0?"Cette date est dans le futur. Vérifiez son sens.":x.days===0?"Même jour que l’analyse.":
    nf(x.days)+" jours avant le "+x.as_of+".";
  return "Dernière date relevée le "+x.value+" · "+age;
}

function completeness(pct) {
  if(pct===null) return "—";
  if(pct<100 && pct>99.99) return "< 100 %";
  return number(pct,"%");
}

function coverage(item) {
  const box=node("div","check-line");
  const title=node("div","check-label");
  title.append(node("strong","",field(item.column)),node("b","",completeness(item.coverage)));
  const track=node("div","check-track");
  const fill=node("div");
  fill.style.width=item.available<item.total ? "min("+(item.coverage || 0)+"%, calc(100% - 3px))" : "100%";
  track.append(fill);
  const missing=item.total-item.available;
  box.append(title,track,node("small","",nf(item.available)+" sur "+nf(item.total)+" utilisables · "+
    (missing ? nf(missing)+" à vérifier":"colonne complète")));
  return box;
}

export function qualitySummary(r){
  const d=r.diagnostic, root=$("quality-kpis");
  const ring=node("div","check-ring");
  const pct=d.complete_rows===null||!d.rows_used?null:100*d.complete_rows/d.rows_used;
  ring.style.setProperty("--share",(pct||0)+"%");
  const label=completeness(pct);
  ring.append(node("strong","",label));
  const info=node("div","check-info");
  info.append(node("h2","",pct===null?"Aucune mesure vérifiable":"Lignes complètes"),
    node("p","",pct===null?"Vérifiez le rôle des colonnes avant de conclure.":
      nf(d.complete_rows)+" sur "+nf(d.rows_used)+" contiennent une valeur utilisable dans chacun des "+d.checked_fields+" champs numériques ou de date contrôlés."),
    node("small","",freshness(d)));
  const steps=node("div","check-steps");
  for(const [value,text] of [[d.rows_source,"Lignes du fichier"],[d.exact_removed,"Doublons exacts retirés"],
      [d.suspects,r.scenario==="without"?"Répétitions écartées en simulation":"Répétitions possibles conservées"],[d.rows_used,"Lignes analysées"]]){
    const row=node("div");
    row.append(node("span","",text),node("strong","",nf(value)));steps.append(row);
  }
  root.replaceChildren(ring,info,steps);
  const rows=[...d.coverage].sort((a,b)=>a.coverage-b.coverage);
  $("coverage-list").replaceChildren(...rows.map(coverage));
  if(!rows.length) $("coverage-list").append(node("p","","Aucune colonne numérique ni date reconnue."));
  const alerts=$("quality-list");
  alerts.replaceChildren();
  for(const a of r.quality){
    const card=node("article","check-alert");
    const title=node("div","check-label");
    const [name,column]=a.titre.split(" — ");
    title.append(node("strong","",name+(column?" · "+field(column):"")),node("b","",nf(a.nombre)));
    const text=a.titre.includes("Valeurs non exploitables")?"Vérifiez les cellules vides et les formats dans le fichier d’origine.":
      a.titre.includes("Doublons potentiels")?"Comparez les références et les justificatifs avant de retirer ces lignes.":a.detail;
    card.append(title,node("p","",text));
    alerts.append(card);
  }
  if(!r.quality.length) alerts.append(node("p","","Aucune alerte détectée. Vérifiez aussi que la période et les groupes correspondent à votre question."));
}

function prices(rows){
  const wrap=node("div","price-scroll");
  const table=node("table","price-table");
  const head=node("tr");
  ["Produit","Marchés",...rows[0].months,"Écart"].forEach(v=>head.append(node("th","",v)));
  table.append(head);
  for(const x of rows){
    const tr=node("tr"), title=node("td","",x.product);
    title.append(node("small","",x.unit+" · "+x.context.replace("Retail","Détail").replace("Wholesale","Gros").replace("actual","observé")));
    tr.append(title,node("td","",nf(x.markets)),node("td","",number(x.before)),node("td","",number(x.after)),
      node("td",x.change>0?"price-up":x.change<0?"price-down":"",(x.change>0?"+":"")+number(x.change,"%")));
    table.append(tr);
  }
  wrap.append(table);
  return wrap;
}

export function renderBrief(r){
  const d=r.diagnostic, sections=r.brief;
  set("report-title",sections.some(s=>s.prices)?"Prix et couverture des marchés":r.sector_label);
  set("report-period",r.period+" · "+freshness(d));
  const main=sections[0];
  set("report-summary",main.prices
    ? "Les comparaisons portent sur les deux derniers mois renseignés. Actualisez les tarifs avant toute décision à court terme."
    : main.fact);
  const metrics=[...r.metrics,...r.decision_metrics].filter(k=>Number.isFinite(k.value)).slice(0,3);
  if(main.prices) metrics.splice(0,3,
    {label:"Relevés",value:r.rows,detail:"Dans le scénario choisi."},
    {label:"Marchés",value:d.market_count,detail:"Sur toute la période."},
    {label:"Produits",value:d.product_count,detail:"Selon les noms du fichier."});
  drawMetrics($("report-metrics"),metrics,true);
  drawMetrics($("all-metrics"),[...r.metrics,...r.decision_metrics,...r.quality_metrics],true);
  const target=$("report-findings");
  target.replaceChildren();
  sections.forEach((s,i)=>{
    const block=node("section","brief-question");
    const title=node("h2");
    title.append(node("span","",String(i+1).padStart(2,"0")),node("span","",s.question));
    block.append(title);
    if(i || s.prices) block.append(node("p","brief-fact",s.fact));
    if(s.prices) block.append(prices(s.prices));
    if(s.chart){
      const plot=node("div","brief-plot");
      drawCharts(plot,[s.chart]);block.append(plot);
    }
    if(!i && !s.prices && !s.chart) block.append(node("p","brief-fact",s.limit));
    const action=node("div","brief-rule");
    action.append(node("strong","","Décision à préparer"),node("p","",s.action));
    block.append(action);
    if(i || s.chart || s.prices) block.append(node("p","brief-limit",s.limit));
    target.append(block);
  });
  const trust=$("report-actions");
  trust.replaceChildren();
  const weakest=[...d.coverage].sort((a,b)=>a.coverage-b.coverage)[0];
  for(const [title,body] of [
    ["Faits vérifiés",nf(d.rows_used)+" lignes analysées sur "+nf(d.rows_source)+". "+nf(d.exact_removed)+" doublons exacts retirés."],
    ["À confirmer",d.suspects?nf(d.suspects)+(d.suspects===1?" répétition possible.":" répétitions possibles.")+" Vérifiez les pièces d’origine.":r.quality[0]?.detail || "Vérifiez que les groupes étudiés représentent bien la population visée."],
    ["Ce qui manque",weakest && weakest.available<weakest.total ? nf(weakest.total-weakest.available)+(weakest.total-weakest.available===1?" valeur absente ou illisible":" valeurs absentes ou illisibles")+" pour « "+field(weakest.column)+" ».":r.limits[0] || d.warning]]){
    const cell=node("div");cell.append(node("strong","",title),node("p","",body));trust.append(cell);
  }
  if(weakest) trust.append(coverage(weakest));
}
