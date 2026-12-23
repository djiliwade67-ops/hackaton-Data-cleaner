import { $, node, number } from "./dom.js";
import { drawMetrics, donut, sequence, scatter, heatmap, boxPlot } from "./charts.js";
import { heroTrend } from "./trend.js";

const clean = text => text.replaceAll("_"," ").replace(/\bmedian\b/g,"valeur du milieu")
  .replace(/\bsum\b/g,"total").replace(/\bcount\b/g,"nombre")
  .replace("Pareto — ","Parts de ").replace("Médiane de ","Valeur du milieu de ");
const isTime = c => c.type === "line" || (c.type === "bar" && c.values.length > 1 &&
  c.values.every(v => /^\d{4}(-\d\d(-\d\d)?|–\d{4})?$/.test(v.label)));
const unit = c => c.unit === "unité source" ? "" : c.unit;
const isRing = c => ["donut","pareto"].includes(c.type) && c.values.length > 1 &&
  (c.type==="donut" || c.values.length <= 7) && c.values.every(v=>Number.isFinite(v.value) && v.value >= 0) &&
  c.values.some(v=>v.value > 0);

function ranking(chart, table=false) {
  const list=node("div","dc-list");
  const values=chart.values.filter(v=>Number.isFinite(v.value));
  const low=Math.min(0,...values.map(v=>v.value));
  const high=Math.max(0,...values.map(v=>v.value));
  const position=v=>100*(v-low)/(high-low || 1)+"%";
  chart.values.forEach((v,i)=>{
    const row=node("div","dc-row");
    row.append(node("span","dc-index",String(i+1).padStart(2,"0")),node("span","",v.label));
    if(!table){
      const track=node("div","dc-track");
      if(Number.isFinite(v.value)){
        const mark=node("b");
        mark.style.left=position(v.value);
        const origin=node("i");
        origin.style.left=position(0);
        track.append(origin,mark);
      }
      row.append(track);
    }
    row.append(node("strong","",Number.isFinite(v.value)?number(v.value,unit(chart)):"Absente"));
    list.append(row);
  });
  if(table) list.className+=" dc-table";
  return list;
}

function panel(choices, initial, secondary=false, hero=false) {
  const card=node("article","dc-panel");
  const toolbar=node("div","dc-tools");
  const title=node("h2");
  const category=node("span","dc-kicker");
  const select=node("select","dc-select");
  select.setAttribute("aria-label",secondary?"Analyse complémentaire":"Analyse principale");
  choices.forEach((c,i)=>select.append(new Option(clean(c.title),String(i))));
  const prompt=new Option("Changer de vue","prompt");
  prompt.disabled=true;
  select.append(prompt);
  select.value="prompt";
  let current=initial;
  select.hidden=choices.length<2;
  const toggle=node("button","dc-switch","Tableau");
  const plot=node("div","dc-plot");
  const note=node("p","dc-caption");
  const readout=node("div","dc-readout");
  toolbar.append(category,select,toggle);
  card.append(toolbar,title,readout,plot,note);
  let table=false;
  function render(){
    const c=current;
    const time=isTime(c), ring=isRing(c);
    card.dataset.kind=time?"time":c.type;
    const data=c.values.filter(v=>Number.isFinite(v.value));
    const type=time?"Évolution":ring?"Répartition":c.type==="scatter"?"Relation":
      c.type==="box"?"Distribution":c.type==="heatmap"?"Croisement":"Comparaison";
    category.textContent=type;
    title.textContent=clean(c.title);
    toggle.hidden=!c.values.length;
    toggle.textContent=table?"Graphique":"Tableau";
    toggle.setAttribute("aria-pressed",String(table));
    readout.replaceChildren();
    note.textContent= c.type==="pareto"?"Chaque part est calculée sur le total des lignes retenues.":
      c.type==="box"?"Le trait central indique la valeur du milieu.":
      c.type==="scatter"?"Les grands cercles regroupent davantage de relevés.":
      c.type==="heatmap"?"La couleur indique la part de chaque groupe dans sa ligne.":
      c.note || "";
    if(c.note?.startsWith("Corrélation de Spearman")) note.textContent="Les deux groupes rassemblent les valeurs les plus basses et les plus hautes. Cette comparaison ne donne pas la cause.";
    if(c.note?.startsWith("Médianes observées")) note.textContent="Chaque groupe compte au moins trois mesures. La moitié des valeurs est de chaque côté du chiffre affiché.";
    if(c.note?.startsWith("48 dernières")) note.textContent="Les interruptions de la courbe indiquent les périodes sans résultat.";
    let view;
    if(table) view=ranking(c,true);
    else if(time){
      view=hero ? heroTrend(c) : sequence({...c,unit:unit(c)},false,true);
      function show(v){
        readout.replaceChildren(node("strong","",number(v.value,unit(c))),node("span","",v.label));
      }
      if(data.length) show(data.at(-1));
      if(!hero) view.querySelectorAll("circle").forEach((dot,i)=>{
        dot.setAttribute("tabindex","0");
        dot.setAttribute("aria-label",data[i].label+" · "+number(data[i].value,unit(c)));
        dot.onpointerenter=dot.onfocus=dot.onclick=()=>show(data[i]);
      });
    } else if(ring) view=donut({...c,unit:unit(c)});
    else if(c.type==="scatter") view=scatter(c);
    else if(c.type==="heatmap") view=heatmap(c);
    else if(c.type==="box") view=boxPlot({...c,unit:unit(c)});
    else view=ranking(c);
    plot.replaceChildren(view);
  }
  toggle.onclick=()=>{table=!table;render();};
  select.onchange=()=>{current=choices[Number(select.value)];select.value="prompt";table=false;render();};
  render();
  return card;
}

export function overview(r,pin=null) {
  const decisions=r.decision_metrics || [];
  const base=r.metrics.slice(0,decisions.length?3:4);
  const warning=r.metrics.find(m=>m.tone==="amber" && m.value);
  if(warning && !base.includes(warning) && base.length>=3) base[2]=warning;
  const candidates=[...(pin?.metrics||[]),...base,...decisions,...r.metrics];
  const selected=[];
  for(const item of candidates){
    if(selected.some(k=>(k.display_label||k.label)===(item.display_label||item.label) ||
        (k.display_detail||k.detail)===(item.display_detail||item.detail) && k.value===item.value)) continue;
    if(!Number.isFinite(item.value)) continue;
    selected.push(item);
    if(selected.length===4) break;
  }
  drawMetrics($("hero-highlight"),selected.slice(0,1));
  drawMetrics($("side-metrics"),selected.slice(1));
  $("side-metrics").hidden=selected.length<2;
  $("side-metrics").style.setProperty("--count", String(Math.max(1, selected.length-1)));
  const extra=[];
  const labels=new Set(selected.map(m=>m.display_label||m.label));
  for(const item of candidates){
    const label=item.display_label||item.label;
    if(!Number.isFinite(item.value)||labels.has(label)) continue;
    labels.add(label);
    extra.push(item);
  }
  $("more-metrics").hidden=!extra.length;
  drawMetrics($("extra-metrics"),extra);
  const charts=[...new Set([...(pin?.charts||[]),...r.charts,...(r.decision_charts||[])])].filter(c=>c.values?.some(v=>Number.isFinite(v.value)) ||
    c.points?.length || c.cells?.length || c.boxes?.length);
  const coverage=(r.diagnostic?.coverage||[]).filter(v=>Number.isFinite(v.coverage));
  if(coverage.length && charts.length<2) charts.push({type:"bar",title:"Valeurs utilisables par colonne",
    unit:"%",values:coverage.map(v=>({label:clean(v.column),value:v.coverage})),note:"Part des lignes avec une valeur utilisable."});
  const target=$("charts");
  target.replaceChildren();
  $("hero-chart").replaceChildren();
  $("extra-charts").replaceChildren();
  $("more-charts").hidden=true;
  $("chart-section").hidden=!charts.length;
  $("metrics").classList.toggle("dc-no-chart",!charts.length);
  if(!charts.length) return;
  const first=charts.find(c=>pin?.charts?.includes(c))||charts.find(isTime)||charts.find(c=>!isRing(c))||charts[0];
  const rest=charts.filter(c=>c!==first);
  const second=rest.find(c=>pin?.charts?.includes(c))||rest.find(isRing)||rest.find(c=>!isTime(c))||rest[0];
  $("hero-chart").append(panel([first],first,false,true));
  const ordered=[...(second?[second]:[]),...rest.filter(c=>c!==second)];
  $("chart-section").hidden=!ordered.length;
  ordered.slice(0,4).forEach(c=>target.append(panel([c],c,true)));
  ordered.slice(4).forEach(c=>$("extra-charts").append(panel([c],c,true)));
  $("more-charts").hidden=ordered.length<=4;
}
