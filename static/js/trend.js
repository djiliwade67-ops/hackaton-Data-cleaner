import { node, number } from "./dom.js";

const ns = "http://www.w3.org/2000/svg";
let serial = 0;

function shape(tag, attrs, text) {
  const element = document.createElementNS(ns, tag);
  for (const [key, value] of Object.entries(attrs)) element.setAttribute(key, String(value));
  if (text !== undefined) element.textContent = text;
  return element;
}

function dateLabel(label) {
  if (/^\d{4}-\d{2}$/.test(label)) {
    const [year, month] = label.split("-").map(Number);
    return new Intl.DateTimeFormat("fr-FR", {month:"short", year:"2-digit", timeZone:"UTC"})
      .format(new Date(Date.UTC(year, month - 1, 1)));
  }
  return label;
}

// Courbe de la maquette, calculée à la largeur disponible pour garder les axes lisibles.
export function heroTrend(chart) {
  const host = node("div", "trend-v4 chart");
  const gradient = "trend-v4-" + (++serial);
  const values = chart.values;
  let lastWidth = 0;
  function draw(width) {
    if (width === lastWidth) return;
    lastWidth = width;
    const height = width < 480 ? 190 : 270;
    const left = 58, right = 12, top = 18, bottom = 31;
    const good = values.map(v=>v.value).filter(Number.isFinite);
    if (!good.length) return;
    const min = Math.min(0, ...good);
    const max = Math.max(0, ...good);
    const pad = (max - min || 1) * .15;
    const lo = min < 0 ? min - pad : 0, hi = max + pad;
    const x = i => left + i * (width-left-right) / Math.max(1, values.length-1);
    const y = v => height-bottom - (v-lo)/(hi-lo)*(height-top-bottom);
    const svg = shape("svg", {viewBox:`0 0 ${width} ${height}`, role:"img", "aria-label":chart.title});
    const defs = shape("defs", {});
    const fill = shape("linearGradient", {id:gradient, x1:0, y1:0, x2:0, y2:1});
    fill.append(shape("stop",{offset:0,"stop-color":"var(--c0)","stop-opacity":.22}),
      shape("stop",{offset:1,"stop-color":"var(--c0)","stop-opacity":.015}));
    defs.append(fill); svg.append(defs);
    for (let i=0;i<=4;i++) {
      const v=lo+(hi-lo)*i/4, yy=y(v);
      svg.append(shape("line",{x1:left,x2:width-right,y1:yy,y2:yy,stroke:"var(--line)"}),
        shape("text",{x:left-6,y:yy-4,"text-anchor":"end"},number(v)));
    }
    let run = [];
    function flush() {
      if (!run.length) return;
      let path = `M${run[0][0]} ${run[0][1]}`;
      for(let i=1;i<run.length;i++){
        const [a,b]=[run[i-1],run[i]], mid=(a[0]+b[0])/2;
        path+=` C${mid} ${a[1]} ${mid} ${b[1]} ${b[0]} ${b[1]}`;
      }
      const base=y(Math.min(hi, Math.max(lo,0)));
      svg.append(shape("path",{d:path+` L${run.at(-1)[0]} ${base} L${run[0][0]} ${base} Z`,fill:`url(#${gradient})`}),
        shape("path",{d:path,fill:"none",stroke:"var(--c0)","stroke-width":3,"stroke-linecap":"round",pathLength:1}));
      run=[];
    }
    values.forEach((v,i)=>{if(Number.isFinite(v.value))run.push([x(i),y(v.value)]);else flush()});
    flush();
    const every=Math.max(1,Math.ceil(values.length / Math.max(2,Math.floor(width/90))));
    values.forEach((v,i)=>{
      if (i%every===0 || i===values.length-1) {
        svg.append(shape("text",{x:x(i),y:height-7,"text-anchor":"middle"},dateLabel(v.label)));
      }
      if (Number.isFinite(v.value)) {
        const dot=shape("circle",{cx:x(i),cy:y(v.value),r:4,fill:"var(--c0)"});
        dot.append(shape("title",{},dateLabel(v.label)+" · "+number(v.value,chart.unit)));
        svg.append(dot);
      }
    });
    host.replaceChildren(svg);
  }
  draw(700);
  if (typeof ResizeObserver !== "undefined") {
    const observer=new ResizeObserver(entries=>{
      if(!host.isConnected){observer.disconnect();return}
      const width=Math.round(entries[0].contentRect.width);
      if(width>100)draw(width);
    });
    observer.observe(host);
  }
  return host;
}
