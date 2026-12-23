import { $, node, icon, set } from "./dom.js";
import { drawMetrics, drawCharts } from "./charts.js";

import { formatReply, attachmentCard, initialReply } from "./message.js";

const presented = new WeakMap();

function choiceCard(body,message,choose,disabled) {
  const {prompt,options}=message.clarification;
  body.append(node("strong","dc-response-title",prompt));
  if(!choose) return;
  const grid=node("div","dc-choices");
  grid.setAttribute("role","group");
  grid.setAttribute("aria-label",prompt);
  for(const option of options){
    const button=node("button","dc-choice");
    button.type="button";
    button.disabled=disabled;
    const text=node("span","");
    text.append(node("strong","",option.label),node("small","",option.detail));
    if(message.clarification.kind!=="operation" && option.column!==option.label.toLowerCase()) text.append(node("small","dc-field",option.column));
    button.append(text,node("span","dc-arrow","→"));
    button.onclick=()=>choose(message,option);
    grid.append(button);
  }
  body.append(node("small","dc-choice-help","Choisissez une réponse pour lancer le calcul."),grid);
}

function messageRow(message, showSource, choose, disabled, pin) {
  const user=message.role==="user";
  const row=node("div","v5-message-row "+(user?"user":"bot"));
  const content=node("div","v5-message-content");
  const body=node("div","v5-message-body");
  if(!user){
    const avatar=node("span","v5-message-avatar");
    avatar.append(icon("chart-no-axes-combined"));
    row.append(avatar);
    const signature=node("div","v5-message-label");
    signature.append(node("strong","","DataCoach"),
      node("span","dc-origin",message.mode==="ia"?"IA":message.social?"Assistant":"Local"));
    if(showSource && message.source) signature.append(node("small","dc-source",message.source));
    body.append(signature);
    if(message.brief) initialReply(body,message.brief);
    else if(message.clarification) choiceCard(body,message,choose,disabled);
    else formatReply(body,message.content);
  } else if(message.attachment){
    body.append(attachmentCard(message));
    if(message.question) body.append(node("p","live-message",message.question));
  } else {
    if(showSource && message.source) body.append(node("small","dc-source",message.source));
    body.append(node("p","live-message",message.content));
  }
  if (message.metrics?.length) {
    const kpis=node("div","live-chat-kpis");drawMetrics(kpis,message.metrics,true);body.append(kpis);
  }
  if (message.charts?.length) {
    const graphs=node("div","live-chat-charts");drawCharts(graphs,message.charts);body.append(graphs);
  }
  const foot=node("div","dc-message-footer");
  if(!user){
    if(pin && (message.metrics?.length || message.charts?.length)){
      const button=node("button","dc-copy","Épingler au tableau de bord");
      button.disabled=disabled;
      button.onclick=()=>pin(message);
      foot.append(button);
    }
    const copy=node("button","dc-copy","Copier");
    copy.type="button";
    copy.onclick=async ()=>{
      const text=message.brief?Array.from(body.children).filter(el=>!el.classList.contains("dc-message-footer")).map(el=>el.innerText).join("\n\n"):message.content;
      try {
        await navigator.clipboard.writeText(text);
        copy.textContent="Copié";
      } catch { copy.textContent="Copie indisponible"; }
      setTimeout(()=>copy.textContent="Copier",2200);
    };
    foot.append(copy);
  }
  foot.append(node("time","",message.time));
  body.append(foot);
  content.append(body);
  row.append(content);
  return row;
}

function promptLabel(question) {
  const topics=[
    [/doublon/i,"Vérifier les doublons"],[/non finalisées/i,"Opérations à suivre"],
    [/limites de qualité|qualité|couverture/i,"Fiabilité des données"],
    [/concentration|diversifier/i,"Risques de concentration"],[/80 %/,"Part des principaux groupes"],
    [/mois|périodes|écart observé/i,"Comparer les périodes"],[/stock/i,"Examiner les stocks"],
    [/marge/i,"Comprendre la marge"],[/géographique/i,"Comparer les zones"]
  ];
  return topics.find(([pattern])=>pattern.test(question))?.[1] || question;
}

function suggestions(target, questions, onQuestion) {
  target.replaceChildren();
  const labels=new Set();
  for (const item of questions) {
    const label=promptLabel(item.question);
    if(labels.has(label)) continue;
    labels.add(label);
    const button = node("button", "v3-button");
    button.append(node("span","",label));
    button.setAttribute("aria-label",item.question);
    button.type = "button";
    button.prepend(icon("arrow-up-right"));
    button.title = item.question;
    button.onclick = () => onQuestion(item.question);
    target.append(button);
  }
}

export function renderConversation(state, onQuestion, onChoice, onPin) {
  const file=state.files.find(f=>f.session===state.session);
  const lastMessage=state.history.findLast(m=>m.file===file?.id && m.context===file?.context);
  const pending=lastMessage?.clarification && file ? lastMessage : null;
  const hasReport = !!state.report;
  $("home-input").placeholder=state.history.length?"Posez votre question":"Posez une question ou importez un fichier…";
  $("welcome").hidden = state.history.length > 0 || hasReport;
  $("full-thread").hidden = !state.history.length;
  $("chat-context").hidden = !hasReport;
  $("open-dashboard").hidden = !hasReport;
  $("chat-sources").hidden = !hasReport;
  $("history-active").hidden = !state.history.length;
  $("no-history").hidden = state.history.length > 0;
  set("history-name", hasReport ? state.report.filename : "Conversation en cours");
  $("chat-screen").classList.toggle("dc-has-chat",!!state.history.length);
  const files=$("chat-files");
  files.hidden=!state.files.length;
  files.replaceChildren(node("strong","","Fichiers du fil"));
  for(const file of state.files){
    const button=node("button","dc-chat-source");
    button.append(icon("file-spreadsheet"),node("span","",file.label));
    button.disabled=state.busy || !!state.attachment;
    if(file.session===state.session) button.setAttribute("aria-current","true");
    button.onclick=()=>{
      $("active-source").value=String(file.id);
      $("active-source").onchange();
    };
    files.append(button);
  }
  for(const message of state.history){
    message.time ??= new Date().toLocaleTimeString("fr-FR",{hour:"2-digit",minute:"2-digit"});
  }
  for (const id of ["full-thread", "drawer-thread"]) {
    const target = $(id);
    const scroll=target.scrollTop;
    const follow=target.childElementCount!==state.history.length || target.clientHeight===0 ||
      target.scrollHeight-scroll-target.clientHeight<50;
    const seen=presented.get(target) || new WeakSet();
    presented.set(target,seen);
    target.replaceChildren(...state.history.map(m=>{
      const row=messageRow(m,state.files.length>1,m===pending?onChoice:null,
        state.busy || !!state.attachment,file && m.file===file.id && m.context===file.context?onPin:null);
      if(!seen.has(m)) {row.className+=" message-arrive";seen.add(m);}
      return row;
    }));
    if (state.busy && state.view !== "processing") target.append(node("p", "dc-writing", "DataCoach prépare sa réponse…"));
    target.scrollTop = follow?target.scrollHeight:scroll;
    // Pour une longue réponse, ouvrir sur son titre sans faire défiler la page.
    const last=target.lastElementChild;
    if(follow && last && last.offsetHeight>target.clientHeight && target.clientHeight>0){
      target.scrollTop+=last.getBoundingClientRect().top-target.getBoundingClientRect().top-8;
    }
  }
  const questions = hasReport && !pending ? state.report.questions : [];
  $("full-suggestions").hidden = !questions.length;
  suggestions($("full-prompts"), questions, onQuestion);
  suggestions($("drawer-prompts"), questions, onQuestion);
  if (hasReport) {
    const r = state.report;
    set("chat-title", r.sector_label);
    set("chat-subtitle", r.filename + " · " + r.period);
    set("drawer-file", r.filename);
    set("drawer-sector", r.sector_label + " · " + (r.scenario === "without" ? "Sans doublons suspects" : "Données observées"));
  }
  set("drawer-mode", state.mode === "ia" ? "Mode IA configuré" : "Mode local");
  $("attachment").hidden = !state.attachment;
  if (state.attachment) {
    set("attachment-name", state.attachment.name);
    set("attachment-info", state.attachment.file
      ? Math.ceil(state.attachment.file.size / 1024) + " Ko · Prêt à analyser"
      : "Jeu de démonstration · Prêt à analyser");
  }
}
