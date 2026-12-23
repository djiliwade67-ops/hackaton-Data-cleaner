// Les types de graphiques sont déterminés par le moteur métier, pas par la couleur.
import { $, node, number, icon } from "./dom.js";

const colors = ["#315be8", "#23a6a0", "#8195f5", "#e1aa59", "#8b78c4", "#65758b", "#9bb9c9"];

export function drawMetrics(target, metrics, report = false) {
  target.replaceChildren();
  metrics.forEach((metric, index) => {
    const card = node("article", report ? "live-fact" : "v4-score card" + (index === 0 ? " v4-score-lead" : ""));
    const header = node("div", "v4-score-heading", metric.display_label || metric.label);
    const symbol = node("span", "v4-score-icon");
    symbol.append(icon(["chart-no-axes-combined", "chart-pie", "database", "shield-check"][index % 4]));
    if (!report) header.append(symbol);
    card.append(header, node("strong", "v4-score-value", metric.format==="year" ? String(metric.value) : number(metric.value, metric.unit === "unité source" ? "" : metric.unit)),
      node("p", "v4-score-meta", metric.display_detail || metric.detail));
    if (metric.unit === "unité source") card.append(node("small", "", "Unité non précisée dans le fichier."));
    if (metric.formula) {
      const meta=node("details","kpi-detail");
      meta.append(node("summary","","Voir le calcul"), node("p","",metric.label));
      meta.append(node("small","kpi-criterion",metric.criticality || "À examiner"),
        node("p","", "Calcul : "+metric.formula),
        node("p","", "Action : "+metric.action),
        node("small","",metric.used+" retenues · "+metric.excluded+" exclues"));
      card.append(meta);
    }
    if(!report){
      const open=()=>{
        const fields=[["Comprendre ce chiffre",metric.display_detail||metric.detail],["Calcul",metric.formula],
          ["Interprétation",metric.interpretation],["À vérifier",metric.action],
          ["Base de calcul",metric.used!=null?metric.used+" lignes utilisées · "+(metric.excluded||0)+" exclues":null]];
        const content=$("kpi-content");
        content.replaceChildren(node("h2","",header.textContent),node("strong","",number(metric.value,metric.unit)));
        for(const [label,text] of fields) if(text) content.append(node("h3","",label),node("p","",text));
        $("kpi-sheet").showModal();
      };
      const button=node("button","dc-inspect","Explorer →");
      button.onclick=open;
      card.onclick=e=>{if(e.target!==button && !e.target.closest("details")) open();};
      card.append(button);
    }
    target.append(card);
  });
  if (!metrics.length) target.append(node("p", "live-placeholder", "Aucun indicateur métier fiable ne peut être calculé sans contexte supplémentaire."));
}

export function donut(chart) {
  const container = node("div", "v4-donut-content");
  const total = chart.values.reduce((sum, item) => sum + item.value, 0);
  const ring = node("div", "v4-donut");
  const color=i=>chart.values.length<=colors.length?colors[i]:"hsl("+((214+i*137.508)%360)+" 62% "+(39+(i%3)*8)+"%)";
  let start = 0;
  const segments = chart.values.map((item, index) => {
    const end = start + (item.value / total) * 100;
    const gradient = color(index) + " " + start + "% " + end + "%";
    start = end;
    return gradient;
  });
  ring.style.background = "conic-gradient(" + segments.join(",") + ")";
  const center = node("div", "v4-donut-center");
  center.append(node("strong", "", number(total)), node("span", "", chart.unit || "Total"));
  ring.append(center);
  const legend = node("div", "v4-donut-legend");
  chart.values.forEach((item, index) => {
    const row = node("div");
    const dot = node("b");
    dot.style.background = color(index);
    row.append(dot, node("span", "", item.label), node("strong", "", (chart.unit==="%"?"":number(item.value)+" · ")+number(item.value / total * 100, "%")));
    legend.append(row);
  });
  container.append(ring, legend);
  return container;
}

function bars(chart) {
  const container = node("div", "live-series");
  const max = Math.max(1, ...chart.values.map(item => Math.abs(item.value)));
  const negative = chart.values.some(item => item.value < 0);
  chart.values.forEach(item => {
    const row = node("div", "live-bar-row");
    const track = node("div", "live-bar-track" + (negative ? " diverging" : ""));
    const fill = node("b", item.value < 0 ? "negative" : "");
    fill.style.width = (Math.abs(item.value) / max * (negative ? 50 : 100)) + "%";
    fill.style.setProperty("--bar", colors[0]);
    track.append(fill);
    row.append(node("span", "", item.label), track, node("strong", "", number(item.value, chart.unit)));
    container.append(row);
  });
  return container;
}

const NS="http://www.w3.org/2000/svg";
function svg(tag,attrs={},content) {
  const el=document.createElementNS(NS,tag);
  for(const [key,value] of Object.entries(attrs)) el.setAttribute(key,String(value));
  if(content!==undefined)el.textContent=content;
  return el;
}
const W=700,H=290,L=78,R=48,T=22,B=51;
const blue="#315be8",teal="#159d96",amber="#d59037";
function surface(title,height=H){
  const outer=node("div","decision-plot-scroll");
  const canvas=svg("svg",{viewBox:`0 0 ${W} ${height}`, role:"img","aria-label":title,class:"decision-plot"});
  outer.append(canvas);return {outer,canvas};
}
function domain(values,zero=false){
  let a=Math.min(...values),b=Math.max(...values);
  if(zero){a=Math.min(a,0);b=Math.max(b,0);}
  if(a===b){const pad=Math.abs(a)*.1||1;a-=pad;b+=pad;}
  return [a,b];
}
function scaling(a,b,start,end){return v=>start+(v-a)/(b-a)*(end-start);}
function label(c,x,y,t,opts={}){
  c.append(svg("text",{x,y,fill:"currentColor","font-size":12,...opts},t));
}
function gridY(c,a,b,y,unit=""){
  for(let i=0;i<=4;i++){
    const v=a+(b-a)*i/4,yy=y(v);
    c.append(svg("line",{x1:L,y1:yy,x2:W-R,y2:yy,stroke:"currentColor","stroke-opacity":.14}));
    label(c,L-8,yy+4,number(v),{"text-anchor":"end"});
  }
  if(unit) label(c,L,T-5,unit,{"font-size":11,opacity:.8});
}
function tip(shape,t){shape.append(svg("title",{},t));return shape;}
export function sequence(chart,pareto=false,overview=false) {
  const values=chart.values, good=values.filter(v=>Number.isFinite(v.value));
  if(!good.length)return node("p","live-placeholder","Pas de valeurs exploitables.");
  const {outer,canvas:c}=surface(chart.title);
  const [a,b]=pareto?[0,100]:domain(good.map(v=>v.value));
  const y=scaling(a,b,H-B,T),x=i=>L+(i+.5)*(W-L-R)/values.length;
  gridY(c,a,b,y,chart.unit);
  if (overview && !pareto) {
    const gradient=svg("linearGradient",{id:"trend-wash",x1:0,x2:0,y1:0,y2:1});
    for(const [offset,opacity] of [[0,.25],[1,.01]]) {
      gradient.append(svg("stop",{offset,"stop-color":blue,"stop-opacity":opacity}));
    }
    c.append(gradient);
    let segment=[];
    [...values, {value:null}].forEach((v,i)=>{
      if(Number.isFinite(v.value)) segment.push([x(i),y(v.value)]);
      else if(segment.length){
        const base=y(Math.min(b,Math.max(a,0)));
        c.append(svg("polygon",{points:[[segment[0][0],base],...segment,[segment.at(-1)[0],base]].join(" "),fill:"url(#trend-wash)"}));
        segment=[];
      }
    });
  }
  const every=Math.max(1,Math.ceil(values.length/(overview?4:6)));let prev=null;
  values.forEach((v,i)=>{
    if(pareto){const w=Math.min(45,(W-L-R)/values.length*.62);
      c.append(tip(svg("rect",{x:x(i)-w/2,y:y(v.value),width:w,height:y(0)-y(v.value),rx:3,fill:blue}),v.label+" : "+number(v.value,"%")));}
    if(!pareto&&Number.isFinite(v.value)){
      if(prev)c.append(svg("line",{x1:prev.x,y1:prev.y,x2:x(i),y2:y(v.value),stroke:blue,"stroke-width":2.7,"stroke-linecap":"round"}));
      c.append(tip(svg("circle",{cx:x(i),cy:y(v.value),r:3.7,fill:blue,stroke:"white","stroke-width":.8}),v.label+" : "+number(v.value,chart.unit)));
      prev={x:x(i),y:y(v.value)};
    }else if(!pareto)prev=null;
    if((i%every===0 && (!overview || i===0 || i<=values.length-1-every))||i===values.length-1){
      const short=v.label.length>15?v.label.slice(0,14)+"…":v.label;
      label(c,x(i),H-B+17,short,{"text-anchor":"middle","font-size":10});
    }
  });
  if(pareto){
    const cumulative=chart.cumulative||[];
    c.append(svg("line",{x1:L,y1:y(80),x2:W-R,y2:y(80),stroke:amber,"stroke-dasharray":"5 4"}));
    label(c,W-R+4,y(80)+4,"80%",{"font-size":10,fill:amber});
    cumulative.forEach((v,i)=>{
      if(i)c.append(svg("line",{x1:x(i-1),y1:y(cumulative[i-1]),x2:x(i),y2:y(v),stroke:teal,"stroke-width":2.8}));
      c.append(tip(svg("circle",{cx:x(i),cy:y(v),r:4,fill:teal}),"Cumul : "+number(v,"%")));
    });
    label(c,L,H-7,"■ Part",{"font-size":11,fill:blue});label(c,L+100,H-7,"● Cumul",{"font-size":11,fill:teal});
  }
  return outer;
}
export function boxPlot(chart) {
  const boxes=chart.boxes||[];if(!boxes.length)return node("p","live-placeholder","Données insuffisantes.");
  const height=Math.max(200,boxes.length*39+70), {outer,canvas:c}=surface(chart.title,height);
  const [a,b]=domain(boxes.flatMap(v=>[v.low,v.high])),left=155,right=W-56,x=scaling(a,b,left,right);
  for(let i=0;i<=4;i++){
    const v=a+(b-a)*i/4,xx=x(v);
    c.append(svg("line",{x1:xx,y1:18,x2:xx,y2:height-44,stroke:"currentColor","stroke-opacity":.14}));
    label(c,xx,height-23,number(v),{"text-anchor":"middle","font-size":11});
  }
  boxes.forEach((p,i)=>{
    const y=30+i*((height-70)/boxes.length);
    label(c,left-10,y+4,p.label.length>19?p.label.slice(0,18)+"…":p.label,{"text-anchor":"end","font-size":11});
    c.append(svg("line",{x1:x(p.low),x2:x(p.high),y1:y,y2:y,stroke:blue,"stroke-width":2}));
    for(const v of [p.low,p.high])c.append(svg("line",{x1:x(v),x2:x(v),y1:y-7,y2:y+7,stroke:blue,"stroke-width":2}));
    c.append(tip(svg("rect",{x:x(p.q1),y:y-10,width:Math.max(1,x(p.q3)-x(p.q1)),height:20,rx:2,fill:"#b4c6ff",stroke:blue}),"Q1 "+number(p.q1)+" · Médiane "+number(p.median)+" · Q3 "+number(p.q3)));
    c.append(svg("line",{x1:x(p.median),x2:x(p.median),y1:y-10,y2:y+10,stroke:"#18347f","stroke-width":3}));
    label(c,right+7,y+4,String(p.outliers),{"font-size":10,fill:amber});
  });
  label(c,left,height-3,chart.unit,{"font-size":11});label(c,right+3,12,"Atyp.",{"font-size":10,fill:amber});return outer;
}
export function scatter(chart){
  const pts=chart.points||[];if(pts.length<2)return node("p","live-placeholder","Paires insuffisantes.");
  const {outer,canvas:c}=surface(chart.title),[a,b]=domain(pts.map(v=>v.x)),[d,e]=domain(pts.map(v=>v.y));
  const x=scaling(a,b,L,W-R),y=scaling(d,e,H-B,T);
  gridY(c,d,e,y,chart.y_label);
  for(let i=0;i<=4;i++){const v=a+(b-a)*i/4;label(c,x(v),H-B+18,number(v),{"text-anchor":"middle","font-size":11});}
  const max=Math.max(...pts.map(p=>p.n));
  for(const p of pts)c.append(tip(svg("circle",{cx:x(p.x),cy:y(p.y),r:4+8*Math.sqrt(p.n/max),fill:teal,"fill-opacity":.72,stroke:teal}),number(p.x)+" / "+number(p.y)+" · "+p.n+" paires"));
  label(c,(L+W-R)/2,H-6,chart.x_label,{"text-anchor":"middle","font-size":12});return outer;
}
export function heatmap(chart){
  const outer=node("div","decision-plot-scroll"),table=node("table","decision-heatmap");
  const header=node("tr");header.append(node("th","", ""));
  for(const label of chart.columns)header.append(node("th","",label));table.append(header);
  chart.rows.forEach((name,i)=>{
    const row=node("tr");row.append(node("th","",name));
    chart.cells[i].forEach(cell=>{const td=node("td","",""+number(cell.value,"%")+" · n="+cell.n);
      td.style.background="rgba(49,91,232,"+(.08+.75*cell.value/100)+")";row.append(td);});
    table.append(row);
  });outer.append(table);return outer;
}

export function drawCharts(target, charts) {
  target.replaceChildren();
  for (const chart of charts) {
    const card = node("article", "v4-card live-chart");
    const heading = node("div", "v4-card-heading");
    const title = node("div");
    title.append(node("h2", "", chart.title), node("p", "", chart.note));
    heading.append(title);
    const time = chart.values.length > 1 && chart.values.length <= 24 &&
      chart.values.every(item => /^\d{4}(-\d{2}(-\d{2})?)?$/.test(item.label));
    const plot=chart.type==="pareto"?sequence(chart,true):chart.type==="box"?boxPlot(chart):
      chart.type==="scatter"?scatter(chart):chart.type==="heatmap"?heatmap(chart):
      chart.type==="donut"?donut(chart):chart.type==="line"||time?sequence(chart):bars(chart);
    card.append(heading,plot);
    target.append(card);
  }
  if (!charts.length) target.append(node("p", "live-placeholder", "Pas de graphique justifié par les données exploitables."));
}
