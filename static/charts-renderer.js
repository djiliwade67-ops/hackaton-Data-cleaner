/* Visualisations communes au tableau de bord, au rapport et au chat. */
(function (root) {
  const escape = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const format = n => Number(n).toLocaleString('fr-FR', {maximumFractionDigits: 2});
  const valid = n => typeof n === 'number' && Number.isFinite(n);
  const palette=['var(--c0)','var(--c1)','var(--c2)','var(--c3)','#8861b8','#478ea8','#b86e39','#69863d','#ad578d'];
  const color = i => palette[i % palette.length];
  const label = (x, y, s, anchor = 'middle') => `<text x="${x}" y="${y}" text-anchor="${anchor}">${escape(s)}</text>`;
  const title = s => `<title>${escape(s)}</title>`;
  const svg = (c, w, h, body) => `<svg class="viz-svg" viewBox="0 0 ${w} ${h}" role="img" aria-label="${escape(c.title)}">${title(c.title)}${body}</svg>`;
  const short = (s, n = 15) => String(s).length > n ? String(s).slice(0, n - 1) + '…' : String(s);
  const table = (heads, rows) => `<details class="viz-data"><summary>Données du graphique</summary><div class="viz-scroll"><table><thead><tr>${heads.map(x=>`<th>${escape(x)}</th>`).join('')}</tr></thead><tbody>${rows.map(r=>`<tr>${r.map(x=>`<td>${escape(x)}</td>`).join('')}</tr>`).join('')}</tbody></table></div></details>`;
  const valueText = (v, u) => valid(v) ? format(v) + (u ? ' ' + u : '') : 'Non renseigné';

  function render(c) {
    if (!c) return '';
    const values = Array.isArray(c.values) ? c.values : [];
    let body = '', data = '';
    const rows = values.map(v => [v.label, valueText(v.value, c.unit)]);
    const numeric = values.filter(v => valid(v.value));
    if (c.type === 'box' && Array.isArray(c.boxes)) {
      const boxes = c.boxes.filter(b=>[b.low,b.q1,b.median,b.q3,b.high].every(valid));
      if (boxes.length) {
        const lo = Math.min(...boxes.map(b=>b.low)), hi = Math.max(...boxes.map(b=>b.high));
        const x = n => 145 + (n-lo)/(hi-lo || 1)*300;
        body = svg(c, 470, boxes.length*42+35, boxes.map((b,i)=>{
          const y=22+i*42;
          return label(138,y+4,short(b.label,20),'end') + `<g>${title(`${b.label} · médiane ${valueText(b.median,c.unit)}`)}<path d="M${x(b.low)} ${y}H${x(b.high)} M${x(b.low)} ${y-7}v14 M${x(b.high)} ${y-7}v14" stroke="var(--c0)" fill="none"/><rect x="${x(b.q1)}" y="${y-11}" width="${Math.max(1,x(b.q3)-x(b.q1))}" height="22" fill="var(--tint)" stroke="var(--c0)"/><path d="M${x(b.median)} ${y-11}v22" stroke="var(--c0)" stroke-width="2"/></g>`;
        }).join('')+label(145,boxes.length*42+24,format(lo),'start')+label(445,boxes.length*42+24,format(hi),'end'));
        data=table(['Groupe','Minimum','Q1','Médiane','Q3','Maximum','Valeurs atypiques'],boxes.map(b=>[b.label,...[b.low,b.q1,b.median,b.q3,b.high].map(v=>valueText(v,c.unit)),b.outliers]));
      }
    } else if (c.type === 'scatter' && Array.isArray(c.points)) {
      const pts=c.points.filter(p=>valid(p.x)&&valid(p.y));
      if(pts.length){
        const xmin=Math.min(...pts.map(p=>p.x)),xmax=Math.max(...pts.map(p=>p.x)),ymin=Math.min(...pts.map(p=>p.y)),ymax=Math.max(...pts.map(p=>p.y));
        const x=n=>66+(n-xmin)/(xmax-xmin||1)*350,y=n=>210-(n-ymin)/(ymax-ymin||1)*175;
        body=svg(c,470,270,`<path d="M66 30V210H425" class="viz-axis"/>`+label(66,228,format(xmin),'start')+label(416,228,format(xmax),'end')+label(60,210,format(ymin),'end')+label(60,35,format(ymax),'end')+label(240,257,c.x_label)+label(70,18,c.y_label,'start')+pts.map(p=>`<circle cx="${x(p.x)}" cy="${y(p.y)}" r="5" fill="var(--c0)">${title(`${c.x_label} ${format(p.x)} · ${c.y_label} ${format(p.y)} · n=${p.n}`)}</circle>`).join(''));
        data=table([c.x_label,c.y_label,'Effectif'],pts.map(p=>[format(p.x),format(p.y),p.n]));
      }
    } else if(c.type === 'heatmap' && Array.isArray(c.cells)) {
      const w=300/Math.max(1,c.columns.length),h=30;
      body=svg(c,470,65+c.rows.length*h,c.columns.map((s,j)=>label(160+j*w+w/2,24,short(s,10))).join('')+c.rows.map((s,i)=>label(152,51+i*h,short(s,20),'end')+(c.cells[i]||[]).map((v,j)=>`<rect x="${160+j*w}" y="${32+i*h}" width="${w-1}" height="${h-1}" fill="var(--c0)" opacity="${.12+.88*Math.max(0,Math.min(100,v.value))/100}">${title(`${s} · ${c.columns[j]} · ${valueText(v.value,'%')} · n=${v.n}`)}</rect>`+(w>=32?`<text x="${160+j*w+w/2}" y="${51+i*h}" text-anchor="middle" style="fill:${v.value>=55?'white':'var(--ink)'}">${Math.round(v.value)}%</text>`:'')).join('')).join(''));
      data=table(['Ligne','Colonne','Part','Effectif'],c.cells.flatMap((r,i)=>r.map((v,j)=>[c.rows[i],c.columns[j],valueText(v.value,'%'),v.n])));
    } else if (c.type === 'donut' && numeric.length === values.length && numeric.every(v=>v.value>=0) && numeric.reduce((a,v)=>a+v.value,0)>0) {
      const total=numeric.reduce((a,v)=>a+v.value,0);let offset=0;
      body=svg(c,200,200,numeric.map((v,i)=>{const len=v.value/total*100, s=`<circle cx="100" cy="100" r="70" fill="none" stroke="${color(i)}" stroke-width="36" pathLength="100" stroke-dasharray="${len} ${100-len}" stroke-dashoffset="${-offset}" transform="rotate(-90 100 100)">${title(`${v.label} · ${valueText(v.value,c.unit)}`)}</circle>`;offset+=len;return s}).join(''))+`<ul class="viz-legend">${numeric.map((v,i)=>`<li><i style="background:${color(i)}"></i>${escape(v.label)} <b>${escape(valueText(v.value,c.unit))}</b></li>`).join('')}</ul>`;
    } else if (c.type === 'bar' && numeric.length) {
      const lo=Math.min(0,...numeric.map(v=>v.value)),hi=Math.max(0,...numeric.map(v=>v.value));
      const y=v=>205-(v-lo)/(hi-lo||1)*165, zero=y(0), slot=365/values.length, width=Math.min(44,slot*.66);
      let plot=`<path d="M55 30V205H425" class="viz-axis"/>`;
      for(let i=0;i<=4;i++){
        const v=lo+(hi-lo)*i/4,yy=y(v);
        plot+=`<path d="M55 ${yy}H425" stroke="currentColor" stroke-opacity=".14"/>`+label(49,yy+4,format(v),'end');
      }
      plot+=values.map((v,i)=>{
        if(!valid(v.value))return '';
        const x=55+(i+.5)*slot-width/2,yy=y(v.value),top=Math.min(yy,zero),height=Math.max(1,Math.abs(zero-yy));
        return `<rect x="${x}" y="${top}" width="${width}" height="${height}" rx="2" fill="${color(i)}">${title(`${v.label} · ${valueText(v.value,c.unit)}`)}</rect>`+
          label(x+width/2,Math.max(23,top-6),format(v.value))+
          label(x+width/2,225,short(v.label,12));
      }).join('');
      body=svg(c,470,245,plot);
      data=table(['Catégorie',`Valeur${c.unit?' ('+c.unit+')':''}`],rows);
    } else if ((c.type === 'line' || c.type === 'pareto') && numeric.length) {
      const lo=Math.min(0,...numeric.map(v=>v.value)),hi=Math.max(0,...numeric.map(v=>v.value));
      const x=i=>55+(values.length<2?0.5:i/(values.length-1))*365,y=v=>205-(v-lo)/(hi-lo||1)*170;
      let path='', pen=false;
      values.forEach((v,i)=>{if(!valid(v.value)){pen=false;return}path+=(pen?'L':'M')+x(i)+' '+y(v.value)+' ';pen=true});
      const step=Math.max(1,Math.ceil(values.length/5));
      let plot=`<path d="M55 30V205H425" class="viz-axis"/>`+label(50,35,format(hi),'end')+label(50,205,format(lo),'end');
      if(c.type==='pareto'){
        plot+=values.map((v,i)=>valid(v.value)?`<rect x="${55+i*365/values.length+2}" y="${Math.min(y(v.value),y(0))}" width="${Math.max(1,365/values.length-4)}" height="${Math.abs(y(v.value)-y(0))}" fill="var(--c1)">${title(`${v.label} · ${valueText(v.value,c.unit)}`)}</rect>`:'').join('');
        if(Array.isArray(c.cumulative)&&c.cumulative.length===values.length) plot+=`<polyline points="${c.cumulative.map((v,i)=>`${55+(i+.5)*365/values.length},${205-v/100*170}`).join(' ')}" fill="none" stroke="var(--c0)" stroke-width="3"/>`+label(465,35,'100 %','end')+label(465,205,'0 %','end');
      } else plot+=`<path d="${path}" fill="none" stroke="var(--c0)" stroke-width="3"/>`+values.map((v,i)=>valid(v.value)?`<circle cx="${x(i)}" cy="${y(v.value)}" r="3" fill="var(--c0)">${title(`${v.label} · ${valueText(v.value,c.unit)}`)}</circle>`:'').join('');
      plot+=values.map((v,i)=>i%step===0?label(c.type==='pareto'?55+(i+.5)*365/values.length:x(i),226,short(v.label,10)):'').join('');
      body=svg(c,470,245,plot);
      if(c.type==='pareto') body+='<p class="sm mut">Barres · contribution par catégorie. Courbe · part cumulée.</p>';
      if(c.type==='pareto' && c.cumulative) data=table(['Catégorie',`Valeur${c.unit?' ('+c.unit+')':''}`,'Cumul (%)'],values.map((v,i)=>[v.label,valueText(v.value,c.unit),valid(c.cumulative[i])?format(c.cumulative[i]):'—']));
    }
    if(!body && numeric.length){
      const lo=Math.min(0,...numeric.map(v=>v.value)), hi=Math.max(0,...numeric.map(v=>v.value)), range=hi-lo||1, zero=-lo/range*100;
      body=`<div class="viz-bars">${values.map((v,i)=>`<div><div class="viz-bar-label"><span>${escape(v.label)}</span><b>${escape(valueText(v.value,c.unit))}</b></div><div class="viz-track"><i style="margin-left:${valid(v.value)?Math.min(zero,(v.value-lo)/range*100):zero}%;width:${valid(v.value)?Math.abs(v.value)/range*100:0}%;background:${color(i)}"></i></div></div>`).join('')}</div>`;
    }
    if(!body) return '';
    return `<div class="viz">${body}${data||table(['Libellé','Valeur'],rows)}</div>`;
  }
  const api={render};
  root.DataCoachCharts=api;
  if(typeof module!=='undefined' && module.exports) module.exports=api;
})(typeof globalThis!=='undefined'?globalThis:this);
