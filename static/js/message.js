import { node, icon, number } from "./dom.js";

// Les données et les réponses restent du texte, y compris dans les tableaux.
function inline(target,text) {
  for(const part of text.split(/(\*\*[^*\n]+\*\*|\x60[^\x60\n]+\x60)/g)){
    if(!part) continue;
    if(part.startsWith("**") && part.endsWith("**") && part.length>4)
      target.append(node("strong","",part.slice(2,-2)));
    else if(part.startsWith("\x60") && part.endsWith("\x60") && part.length>2)
      target.append(node("code","",part.slice(1,-1)));
    else target.append(part);
  }
  return target;
}

const cells = s=>s.trim().replace(/^\||\|$/g,"").split("|").map(t=>t.trim());
function table(lines,start,body) {
  const headers=cells(lines[start]);
  const wrap=node("div","dc-response-scroll");
  wrap.tabIndex=0;
  const grid=node("table","dc-response-table");
  const head=node("thead"),data=node("tbody"),row=node("tr");
  headers.forEach(h=>row.append(inline(node("th"),h)));
  head.append(row);
  let i=start+2;
  for(;i<lines.length && lines[i].includes("|");i++){
    const values=cells(lines[i]);
    if(values.length!==headers.length) break;
    const tr=node("tr");
    values.forEach(v=>tr.append(inline(node("td"),v)));
    data.append(tr);
  }
  grid.append(head,data);
  wrap.append(grid);
  body.append(wrap);
  return i-1;
}

export function formatReply(body,text){
  const lines=text.replace(/\r/g,"").replace(/&#(?:x20|32);/gi," ")
    .replace(/\\([*|`\-])/g,"$1").split("\n");
  let list=null;
  for(let i=0;i<lines.length;i++){
    const line=lines[i].trim();
    if(!line){ list=null;continue; }
    const bullet=line.match(/^([-*•]|\d+[.)])\s+(.+)$/);
    if(bullet){
      const tag=/^\d/.test(bullet[1])?"ol":"ul";
      if(list?.tagName.toLowerCase()!==tag){
        list=node(tag,"dc-response-list");
        if(tag==="ol") list.start=parseInt(bullet[1],10);
        body.append(list);
      }
      list.append(inline(node("li"),bullet[2]));
      continue;
    }
    list=null;
    if(line.includes("|") && lines[i+1]?.includes("|") &&
        cells(lines[i+1]).length===cells(line).length &&
        cells(lines[i+1]).every(v=>/^:?-{2,}:?$/.test(v))){
      i=table(lines,i,body);continue;
    }
    if(/^#{1,6}\s/.test(line) || /^\*\*[^*]+\*\*$/.test(line)){
      body.append(inline(node("h3","dc-response-title"),line.replace(/^#+\s+/,"")));
    } else if(/^[-–—]{3,}$/.test(line)){
      body.append(node("hr"));
    } else if(/^Source : .*Outil : interroger_donnees\.$/.test(line)){
      const details=node("details","dc-trace");
      details.append(node("summary","","Détail du calcul"),node("p","",line));
      body.append(details);
    } else if(/^[+-]?[\d ., ]+.*\(\d+ observation\(s\) dans ce groupe\)$/.test(line)){
      const pos=line.lastIndexOf(" (");
      const result=node("div","dc-result");
      result.append(node("strong","",line.slice(0,pos)),node("small","",line.slice(pos)));
      body.append(result);
    } else if(/^(\*\*)?(recommandation|conseil|action|à retenir|prochaine étape|décision)s?\b/i.test(line) || line.startsWith("> ")){
      body.append(inline(node("p","dc-advice"),line.replace(/^> /,"")));
    } else body.append(inline(node("p","live-message"),line));
  }
}

export function attachmentCard(message){
  const file=node("div","dc-chat-file");
  const badge=node("span");
  badge.append(icon("file-spreadsheet"));
  const info=node("div");
  info.append(node("strong","",message.attachment),node("small","",number(message.rows)+" lignes importées"));
  file.append(badge,info);
  return file;
}

export function initialReply(body,brief){
  body.append(node("h3","dc-response-title",brief.title));
  if(brief.value!=null) {
    const result=node("div","dc-result");
    result.append(node("strong","",number(brief.value,brief.unit)),node("small","",brief.label));
    body.append(result);
  }
  body.append(node("p","",brief.fact));
  const advice=node("div","dc-advice");
  advice.append(node("strong","","Prochaine étape"),node("p","",brief.action));
  body.append(advice);
}
