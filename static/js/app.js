import { active, remember, entry, renderFiles, compare, route } from "./memory.js";
import { $, set, renderIcons } from "./dom.js";
import * as api from "./api.js";
import { renderDashboard, showTab } from "./dashboard.js";
import { renderConversation } from "./conversation.js";
import { readCorrections } from "./quality.js";

import { library } from "./archive.js";
import { workspaceViews } from "./views.js";
import { bindSegments } from "./segments.js";
const state = {
  files: [], nextId: 1, session: null, report: null, sector: "auto", scenario: "current",
  attachment: null, history: [], busy: false, view: "chat", mode: "local"
};
const root = $("dc-v3");
const { showView, drawer } = workspaceViews(state, root, refresh);
bindSegments();

function lastQuestion(){
  return state.history.findLast(m=>m.role==="user" && !m.localOnly);
}
$("reuse-question").onclick=()=>{
  const last=lastQuestion();
  if(last) $("home-input").value=last.resolved||last.content;
  $("home-input").focus();
};

function refresh() {
  $("reuse-question").hidden=!state.attachment || !lastQuestion() || state.busy;
  renderFiles(state);
  renderConversation(state, question => {
    if (state.busy) return;
    const target = state.view === "dashboard" ? $("drawer-input") : $("home-input");
    if (state.view === "dashboard") drawer(true);
    target.value = question;
    target.oninput?.();
    target.focus();
  }, (message,option)=>changeSource(async ()=>{
    const {question,kind,selection}=message.clarification;
    await ask(question,{label:option.label,selection:{...selection,[kind]:option.column}});
  }),pinResult);
  for (const id of ["home-send", "drawer-send", "sector", "scenario", "new-chat", "new-top",
    "attach", "import-main", "sample-main", "sample-confirm", "remove-file", "apply-mapping", "export-clean", "print"]) {
    $(id).disabled = state.busy;
  }
  $("mapping-list").querySelectorAll("select").forEach(select => { select.disabled = state.busy; });
  set("mode", state.mode === "ia" ? "IA configurée" : "Mode local");
  renderIcons();
}

function error(message = "") {
  set("error", message);
  $("error").hidden = !message;
}

function attach(attachment) {
  if(attachment && state.view==="dashboard") {
    if(!$("drawer").hidden && !$("home-input").value) { $("home-input").value=$("drawer-input").value; $("drawer-input").value=""; }
    showView("chat");
  }
  state.attachment = attachment;
  $("sample-picker").hidden = true;
  refresh();
}

// La sélection lance immédiatement l’analyse, avec la question déjà saisie si elle existe.
function startImport(attachment) {
  if (state.busy || !attachment) return;
  attach(attachment);
  return send($("home-input"));
}

async function send(input, fromDrawer = false) {
  if (state.busy) return;
  const question = input.value.trim();
  const attachment = fromDrawer ? null : state.attachment;
  if(attachment && state.files.length>=12){
    error("Les 12 emplacements sont utilisés. Détachez la pièce jointe et retirez une analyse avant de continuer.");
    return;
  }
  if (!question && !attachment) return;
  if (question.length > (attachment ? 1000 : 4000)) {
    error("Message trop long pour cette opération.");
    return;
  }
  state.busy = true;
  error();
  input.value = "";
  input.style.height="";
  if (attachment) {
    set("processing-file", attachment.name);
    showView("processing");
    try {
      const response = await api.upload(attachment, question);
      remember(state);
      const id=state.nextId++;
      const file={id,attachment,objective:question,name:response.report.filename,label:id+" · "+response.report.filename,
        session:response.session,sector:"auto",scenario:"current",context:0};
      state.files.push(file);
      activate(file,response.report);
      state.attachment=null;
      const report=response.report;
      const first=report.metrics.find(m=>Number.isFinite(m.value));
      const focus=report.brief.find(s=>s.chart || s.prices) || report.brief[0];
      const headings={commandes:"Suivi des commandes",paiements:"Suivi des règlements",ventes:"Bilan des ventes",
        stock:"État des stocks",clients:"Répartition des clients",botanique:"Observations par espèce",
        audiovisuel:"Votre catalogue",industrie:"Qualité de la production",energie:"Relevés énergétiques"};
      const brief={title:headings[report.sector] || (focus.prices?"Prix et marchés":"Premiers résultats"),
        fact:focus.fact,action:focus.action,value:first?.value,
        unit:first?.unit==="unité source"?"":first?.unit,label:first?.display_label||first?.label};
      if(report.sector==="ventes" && report.brief[0].fact.includes("annulées")){
        brief.fact=report.brief[0].fact;
        brief.action=report.brief[0].action;
      }
      state.history.push(
        entry(state,"user","Analyser "+attachment.name+(question?"\n\n"+question:""),{localOnly:true,attachment:attachment.name,rows:report.source_rows,question}),
        entry(state,"assistant",response.report.summary+"\n\nLe tableau de bord et le rapport sont disponibles.",{mode:"local",brief})
      );
      showTab("overview");
      showView("dashboard");
      if(question || state.mode==="ia"){
        try {
          const request=question || "Présente brièvement les principaux résultats du fichier et la prochaine étape utile.";
          const result=await api.chat({...state,history:[]},request);
          if(result.mode==="ia" || (question && (result.tools.length || result.clarification))){
            state.history.at(-2).localOnly=!question || !!result.clarification;
            state.history.at(-2).analysis=result.analysis;
            state.history.at(-2).resolved=result.resolved_question||request;
            state.history.at(-2).calculation=!!result.tools.length;
            delete state.history.at(-1).brief;
            Object.assign(state.history.at(-1),{content:result.answer,mode:result.mode,availableCharts:result.available_charts,clarification:result.clarification,localOnly:!!result.clarification,charts:result.charts,metrics:result.metrics});
            if(question) drawer(true);
          }
        } catch {
          error("Le fichier est analysé. Le calcul demandé a échoué, vous pouvez reposer la question.");
        }
      }
    } catch (exception) {
      showView("chat");
      error(exception.message);
      input.value = question;
    }
  } else {
    refresh();
    try {
      await ask(question);
    } catch(exception) {
      input.value=question;
      error(exception.message);
    }
  }
  state.busy = false;
  refresh();
}

function activate(file,report) {
  Object.assign(state,{session:file.session,report,sector:file.sector,scenario:file.scenario});
  renderDashboard(state);
}

async function selectFile(file) {
  if(!file) throw new Error("Fichier introuvable dans cette conversation.");
  const report=await api.report(file);
  if(state.report) remember(state);
  activate(file,report);
}

function pinResult(message){
  const file=active(state);
  if(!file || message.file!==file.id || message.context!==file.context) return;
  file.pin={context:file.context,metrics:message.metrics?.slice(0,2),charts:message.charts?.slice(0,2)};
  renderDashboard(state);
  showTab("overview");
  showView("dashboard");
}

async function ask(question,choice) {
  // Une réponse écrite à une clarification utilise le même parcours qu’un bouton.
  if(!choice){
    const file=active(state);
    const last=state.history.findLast(m=>file && m.file===file.id && m.context===file.context);
    const pending=last?.clarification;
    const normalize=value=>String(value).normalize("NFD").replace(/[\u0300-\u036f]/g,"").toLowerCase().trim();
    const answer=normalize(question).replace(/[?!.]+$/,"").trim();
    const option=pending?.options.find(item=>[item.label,item.column].some(value=>normalize(value)===answer));
    if(option){
      return ask(pending.question,{label:option.label,selection:{...pending.selection,[pending.kind]:option.column}});
    }
  }
  if(!choice && /^(?:épingle|epingle|ajoute|affiche) (?:ce |le |cet |cette |la |ça |cela )?(?:dernier |dernière )?(?:graphique|indicateur|résultat|analyse|kpi)?\s*(?:sur|au|dans) (?:le )?(?:dashboard|tableau de bord)[.!]?$/i.test(question)){
    const file=active(state);
    const message=state.history.findLast(m=>file && m.file===file.id && m.context===file.context && (m.charts?.length || m.metrics?.length));
    if(!message) throw new Error("Demandez d’abord un graphique ou un indicateur sur le fichier actif.");
    pinResult(message);
    return;
  }
  const goal=!choice && question.match(/^(?:personnalise|adapte|oriente|configure) (?:le |mon )?(?:dashboard|tableau de bord) (?:pour |sur |selon )(.+)$/i);
  if(goal && active(state)){
    const file=active(state);
    const result=await api.objective(file,goal[1]);
    file.context++;
    file.session=result.session;
    file.objective=goal[1];
    file.focus=true;
    delete file.pin;
    activate(file,result.report);
    state.history.push(entry(state,"user",question),entry(state,"assistant",
      "Objectif du tableau de bord · "+file.objective+"\n\n"+result.report.objective_status,{mode:result.mode}));
    showTab("overview");
    showView("dashboard");
    return;
  }
  const current=active(state);
  const lastReply=state.history.findLast(m=>current && m.file===current.id && m.context===current.context);
  if(state.mode!=="ia" && !choice && lastReply?.availableCharts?.length &&
     /^(?:(?:g[ée]n[èe]res?|montre|envoie|affiche|fais|trace)(?:[ -]moi)?(?:[ -]en)? |et )?(?:un |le )?(?:diagramme|graphique|graphe)(?: de ces r[ée]sultats)?[ ?.]*$/i.test(question)){
    state.history.push(entry(state,"user",question,{localOnly:true}),
      entry(state,"assistant","Voici les résultats du calcul précédent.",{mode:"local",charts:lastReply.availableCharts,localOnly:true}));
    return;
  }
  const previous=state.history.findLast(m=>m.role==="user" && m.calculation &&
    current && m.file===current.id && m.context===current.context);
  const others=!choice && previous && state.files.length>1 &&
    /^(?:et |idem |pareil |même chose )?(?:pour|dans|sur) (?:les autres fichiers|chaque fichier|tous les fichiers)[ ?!.]*$/i.test(question);
  const command=others?{each:previous.resolved||previous.content}:choice?{}:route(question,state.files,current);
  const shared=answer=>{
    state.history.push({role:"user",content:question,localOnly:true,shared:true},
      {role:"assistant",content:answer,localOnly:true,shared:true,mode:"local"});
  };
  if(command.pair){
    const [a,b]=command.pair;
    if(!a || !b || a===b) {shared("Choisissez deux numéros de fichiers différents dans ce fil.");return;}
    const result=await api.reconcile(a,b);
    const label=f=>f.label+(f.scenario==="without"?" · sans répétitions suspectes":" · données observées");
    shared(label(a)+"\n"+label(b)+"\n\n"+result.answer);
    Object.assign(state.history.at(-1),{metrics:result.metrics,charts:result.charts});
    return;
  }
  if(command.each && state.files.length>1){
    const answers=[];
    for(const file of state.files){
      if(others && /les autres fichiers/i.test(question) && file===current) continue;
      const response=await api.chat({...file,files:state.files,history:[]},command.each,true,others?previous.selection:undefined);
      answers.push(file.label+" · "+(file.scenario==="without"?"sans répétitions suspectes":"données observées")+"\n"+response.answer);
    }
    shared(answers.join("\n\n"));
    return;
  }
  if(command.list || command.ambiguous || command.comparison){
    if(command.comparison && state.files.length>1){
      const reports=[];
      for(const file of state.files) reports.push(await api.report(file));
      shared(compare(reports,state.files));
    } else {
      const list=state.files.map(f=>f.label+(f===active(state)?" · actif":"")).join("\n");
      shared((command.ambiguous?"Précisez le numéro du fichier. ":"")+
        (list?"Fichiers de la conversation\n"+list+"\n\nExemple · « Combien de lignes dans le fichier 1 ? »":"Ajoutez un fichier pour commencer."));
    }
    return;
  }
  let request=question;
  let repeat=false;
  let selection=choice?.selection;
  if(command.file){
    const last=state.history.findLast(m=>m.role==="user" && m.calculation &&
      state.files.some(f=>f.id===m.file && f.context===m.context));
    await selectFile(command.file);
    request=command.text;
    if(!request && /^et /i.test(question) && last) {
      request=last.resolved||last.content;
      repeat=true;
      selection=last.selection;
    }
    if(!request){
      state.history.push(entry(state,"user",question,{localOnly:true}),
        entry(state,"assistant","Fichier actif · "+command.file.label+" · "+state.report.rows+" lignes.",{localOnly:true,mode:"local"}));
      return;
    }
  }
  const previousHistory=[...state.history];
  const message=entry(state,"user",choice?.label || question,{resolved:request,localOnly:repeat,shared:repeat});
  state.history.push(message);
  refresh();
  try {
    const response=await api.chat({...state,history:previousHistory},request,repeat,selection);
    if(response.social || response.clarification) message.localOnly=true;
    message.analysis=response.analysis;
    message.selection=response.selection;
    message.resolved=response.resolved_question||request;
    message.calculation=response.tools?.some(t=>["interroger_donnees","analyser_variation","evaluer_kpi"].includes(t));
    state.history.push(entry(state,"assistant",response.answer,{social:response.social,
      availableCharts:response.available_charts,clarification:response.clarification,mode:response.mode,metrics:response.metrics,charts:response.charts,localOnly:!!response.clarification || repeat || response.social,shared:repeat}));
  } catch(exception) {
    state.history=previousHistory;
    throw exception;
  }
}

async function changeSource(action) {
  if(state.busy || state.attachment) return;
  state.busy=true;
  error();
  refresh();
  try { await action(); }
  catch(exception){ error(exception.message); }
  finally { state.busy=false;refresh(); }
}

$("active-source").onchange=()=>{
  const file=state.files.find(f=>String(f.id)===$("active-source").value);
  return changeSource(()=>selectFile(file));
};
$("add-source").onclick=()=>$("file-input").click();
$("link-source").onchange=()=>{
  const id=$("link-source").value;
  if(!id) return;
  return changeSource(async ()=>{
    await ask("Rapproche les fichiers "+active(state).id+" et "+id);
    showView("chat");
  });
};
$("compare-files").onclick=()=>changeSource(async ()=>{
  await ask("Compare les fichiers");
  showView("chat");
});
$("forget-source").onclick=()=>changeSource(async ()=>{
  const file=active(state);
  if(!file || !window.confirm("Retirer "+file.label+" et ses messages, y compris les comparaisons ?")) return;
  await api.remove(file.session);
  state.files=state.files.filter(f=>f!==file);
  state.history=state.history.filter(m=>m.file!==file.id && !m.shared);
  Object.assign(state,{session:null,report:null,sector:"auto",scenario:"current"});
  showView("chat");
  if(state.files.length) {
    const remaining=state.files.at(-1);
    state.session=remaining.session;
    await selectFile(remaining);
  }
});

async function updateReport() {
  if (state.busy) return;
  const oldSector = state.sector;
  const oldScenario = state.scenario;
  state.sector = $("sector").value;
  state.scenario = $("scenario").value;
  state.busy = true;
  refresh();
  error();
  try {
    state.report = await api.report(state);
    renderDashboard(state);
    active(state).context++;
    remember(state);
    state.history.push(entry(state,"assistant", "Analyse actualisée · " + state.report.sector_label +
      " · " + (state.scenario === "without" ? "Sans doublons suspects" : "Données observées") +
      "\n\n" + state.report.summary, {mode:"local"}));
  } catch (exception) {
    state.sector = oldSector;
    state.scenario = oldScenario;
    renderDashboard(state);
    error(exception.message);
  }
  state.busy = false;
  refresh();
}

async function applyMapping() {
  if (state.busy || !state.session) return;
  const previous = state.session;
  state.busy = true;
  refresh();
  error();
  try {
    const corrections=readCorrections();
    const response = await api.remap(previous, corrections);
    active(state).corrections=corrections;
    active(state).session=response.session;
    state.session = response.session;
    state.report = response.report;
    state.sector = "auto";
    state.scenario = "current";
    active(state).context++;
    remember(state);
    state.history.push(entry(state,"assistant","Correspondances actualisées. "+response.report.summary,{mode:"local"}));
    renderDashboard(state);

  } catch (exception) {
    error(exception.message);
  }
  state.busy = false;
  refresh();
}

async function reset() {
  if (state.busy) return;
  if ((state.history.length || state.attachment) && !window.confirm("Commencer une nouvelle conversation ? Ce fil sera effacé. Les copies enregistrées dans Mémoire seront conservées.")) return;
  state.busy = true;
  refresh();
  if (state.files.length) {
    try { await Promise.all(state.files.map(f=>api.remove(f.session))); } catch (exception) {
      error(exception.message);
      state.busy = false;
      refresh();
      return;
    }
  }
  Object.assign(state, { files:[], nextId:1, session: null, report: null, sector: "auto", scenario: "current", attachment: null, history: [], busy: false });
  $("home-input").value = "";
  $("drawer-input").value = "";
  $("sample-picker").hidden = true;
  error();
  showView("chat");
}

$("home-form").onsubmit = event => { event.preventDefault(); send($("home-input")); };
$("drawer-form").onsubmit = event => { event.preventDefault(); send($("drawer-input"), true); };
for (const id of ["attach", "import-main"]) $(id).onclick = () => $("file-input").click();
$("file-input").onchange = event => {
  const file = event.target.files[0];
  event.target.value = "";
  if (file && file.size <= 20 * 1024 * 1024) return startImport({ file, name: file.name });
  if (file) error("Le fichier dépasse 20 Mo.");
};
$("remove-file").onclick = () => attach(null);
$("sample-main").onclick = async () => {
  if (state.busy) return;
  state.busy = true;
  refresh();
  error();
  try {
    const data = await api.examples();
    $("sample-choice").replaceChildren(...data.files.map(name => new Option(name, name)));
    $("sample-picker").hidden = false;
  } catch (exception) { error(exception.message); }
  state.busy = false;
  refresh();
};
$("sample-confirm").onclick = () => {
  if ($("sample-choice").value) return startImport({ name: $("sample-choice").value });
};
$("back-chat").onclick = $("expand-drawer").onclick = () => showView("chat");
$("open-dashboard").onclick = () => showView("dashboard");
$("open-drawer").onclick = () => drawer(true);
$("close-drawer").onclick = () => {
  drawer(false,true,true);
};
$("drawer").onkeydown=event=>{
  if(event.key==="Escape" && !event.isComposing) $("close-drawer").click();
};
$("new-top").onclick = $("new-chat").onclick = $("drawer-new").onclick = reset;
$("history-active").onclick = () => showView("chat");
$("theme").onclick = () => {
  root.dataset.theme = root.dataset.theme === "dark" ? "light" : "dark";
  set("theme-label", root.dataset.theme === "dark" ? "Clair" : "Sombre");
};
$("dashboard-theme").onclick = () => $("theme").click();
document.querySelectorAll("[data-scenario]").forEach(button => {
  button.onclick = () => {
    $("scenario").value = button.dataset.scenario;
    $("scenario").dispatchEvent(new Event("change"));
  };
});
document.querySelectorAll("[data-tab]").forEach(button => button.onclick = () => showTab(button.dataset.tab));
$("report-top").onclick = () => showTab("report");
$("sector").onchange = $("scenario").onchange = updateReport;
$("apply-mapping").onclick = applyMapping;
$("export-clean").onclick = () => { window.location.href = api.exportUrl(state.session, state.scenario); };
$("print").onclick = () => window.print();
for(const id of ["home-input","drawer-input"]){
  $(id).oninput=()=>{
    const field=$(id);
    field.style.height="auto";
    field.style.height=Math.min(130,Math.max(44,field.scrollHeight))+"px";
  };
  $(id).onkeydown=event=>{
    if(event.key==="Enter" && !event.shiftKey && !event.isComposing){
      event.preventDefault();
      if(!event.repeat) send($(id),id==="drawer-input");
    }
  };
}
library(state,activate,showView,refresh,root);
api.status().then(data => { state.mode = data.mode; refresh(); }).catch(exception => error(exception.message));
showView("chat");
