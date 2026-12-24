// Une conversation visible, un contexte de calcul par import.
import { $, number } from "./dom.js";

export function active(state) {
  return state.files.find(f => f.session === state.session);
}

export function remember(state) {
  const file=active(state);
  if(file) Object.assign(file,{sector:state.sector,scenario:state.scenario});
}

export function entry(state, role, content, extra={}) {
  const file=active(state);
  return {role,content,file:file?.id,context:file?.context,source:file?.label,...extra};
}

export function historyFor(state) {
  const file=active(state);
  return state.history.filter(m=>m.file===file?.id && m.context===file?.context && !m.localOnly);
}

export function renderFiles(state) {
  const current=active(state);
  $("file-memory").hidden=!current || state.view==="processing";
  const select=$("active-source");
  select.replaceChildren(...state.files.map(f=>new Option(f.label,String(f.id))));
  select.value=String(current?.id || "");
  const link=$("link-source");
  link.hidden=state.files.length<2;
  link.disabled=state.busy || !!state.attachment;
  link.replaceChildren(new Option("Rapprocher avec…",""),...state.files.filter(f=>f!==current).map(f=>new Option(f.label,String(f.id))));
  link.value="";
  $("compare-files").hidden=state.files.length<2;
  $("source-count").textContent=state.files.length>1?"Fichiers ("+state.files.length+")":"Fichier actif";
  for(const id of ["active-source","add-source","forget-source","compare-files"]) {
    $(id).disabled=state.busy || !!state.attachment;
  }
}

export function compare(reports,files) {
  const lines=reports.map((r,i)=>{
    const scenario=r.scenario==="without"?"sans répétitions suspectes":"données observées";
    const head=files[i].label+" · "+scenario;
    const items=[r.sector_label,number(r.rows)+" lignes analysées sur "+number(r.source_rows),r.period];
    const metric=r.metrics.find(m=>Number.isFinite(m.value));
    if(metric) items.push((metric.display_label||metric.label)+" — "+number(metric.value,metric.unit));
    return head+"\n"+items.join("\n");
  });
  return lines.join("\n\n")+"\n\nChaque fichier garde ses propres filtres. Vérifiez les périodes et les unités avant de rapprocher les chiffres.";
}

const normalize = s => s.normalize("NFD").replace(/[\u0300-\u036f]/g,"").toLowerCase().trim();
export function route(question,files,current) {
  const q=normalize(question).replace(/[?!.]+$/,"").trim();
  const pair=q.match(/^(?:rapproche|rapprocher|croise|croiser|relie) (?:les )?fichiers? (\d+) (?:et|avec) (?:le )?(?:fichier )?(\d+)$/);
  if(pair) return {pair:pair.slice(1).map(id=>files.find(f=>f.id===Number(id)))};
  if(/^(?:rapproche|rapprocher|croise|croiser|relie) (?:les |mes )?(?:deux )?fichiers$/.test(q))
    return files.length===2?{pair:files}:{ambiguous:true};
  if(/^(?:liste|montre|quels sont|quels fichiers|liste des) (?:les |mes |des )?fichiers(?: disponibles| importes)?$/.test(q) ||
     /^(?:quels fichiers|quels fichiers ai je importes)$/.test(q)) return {list:true};
  if(/^(?:compare|comparer|comparaison de) (?:les |mes |des )?(?:deux |2 |ces )?fichiers$/.test(q)) return {comparison:true};
  const each=q.match(/^(.+?) (?:dans|sur|pour) (?:chaque fichier|chacun des fichiers|tous les fichiers|les deux fichiers)$/);
  if(each && !/^(compare|comparer)\b/.test(q)) return {each:each[1]};
  if(/\bfichiers\b/.test(q) && files.length>1) return {ambiguous:true};
  const names=files.filter(f=>{
    const name=normalize(f.name);
    const pos=q.indexOf(name);
    return name && pos>=0 && (pos===0 || /[\s:«"']/.test(q[pos-1])) &&
      (pos+name.length===q.length || /[\s:,»"']/.test(q[pos+name.length]));
  });
  const ref=q.match(/\bfichier\s*(?:n°|numero|#)?\s*(\d+)\b|\b(premier|deuxieme|second|troisieme|dernier|precedent) fichier\b/g)||[];
  if(names.length>1 || ref.length>1 || (names.length && ref.length)) return {ambiguous:true};
  let file=names[0];
  if(ref.length){
    const key=ref[0].split(" ")[0];
    const index={premier:0,deuxieme:1,second:1,troisieme:2,dernier:files.length-1,precedent:files.indexOf(current)-1}[key];
    file=index===undefined?files.find(f=>f.id===Number(ref[0].match(/\d+/)[0])):files[index];
  }
  if(!file && (ref.length || /\.(?:csv|xlsx?)\b/.test(q))) return {ambiguous:true};
  if(!file) return {};
  const target=ref[0]||normalize(file.name);
  const text=q.replace(target,"").replace(/^(?:reviens|retourne|passe|ouvre|utilise|reprends|affiche|selectionne|retour)\s*/,"")
    .replace(/^(?:et )?(?:sur|dans|pour|avec|au|a partir de)?\s*(?:le |la |du )?\s*[:,]?\s*/,"")
    .replace(/\s+(?:sur|dans|pour|avec|du|de)\s*(?:le|la)?\s*$/,"").trim();
  return {file,text:text==="le"||text==="au"||text==="et"?"":text};
}
