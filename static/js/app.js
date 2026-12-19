import { active, remember, entry, renderFiles, compare, route } from "./memory.js";
import { $, set, renderIcons } from "./dom.js";
import * as api from "./api.js";
import { renderDashboard, showTab } from "./dashboard.js";
import { renderConversation } from "./conversation.js";
import { readCorrections } from "./quality.js";
import { t } from "./i18n.js";

const state = {
  files: [], nextId: 1, session: null, report: null, sector: "auto", scenario: "current",
  attachment: null, history: [], busy: false, view: "chat", mode: "local",
  lang: localStorage.getItem("dc-lang") === "en" ? "en" : "fr"
};
const root = $("dc-v3");

function showView(view) {
  state.view = view;
  root.dataset.view = view;
  $("chat-screen").hidden = view !== "chat";
  $("processing").hidden = view !== "processing";
  $("dashboard-screen").hidden = view !== "dashboard";
  $("back-chat").hidden = view !== "dashboard";
  window.scrollTo(0, 0);
  refresh();
}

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
    showView("chat");
    $("home-input").value = question;
    $("home-input").focus();
  });
  for (const id of ["home-send", "sector", "scenario", "new-chat", "new-top",
    "attach", "import-main", "sample-main", "sample-confirm", "remove-file", "apply-mapping", "export-clean", "print"]) {
    $(id).disabled = state.busy;
  }
  $("mapping-list").querySelectorAll("select").forEach(select => { select.disabled = state.busy; });
  applyLang();
  renderIcons();
}

function chip(label, prompt, sendNow) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "gpt-chip";
  button.textContent = label;
  button.onclick = () => {
    if (state.busy) return;
    $("home-input").value = prompt;
    if (sendNow) send($("home-input"));
    else $("home-input").focus();
  };
  return button;
}

function applyLang() {
  const lang = state.lang;
  document.documentElement.lang = lang;
  const labels = {
    "back-chat-label": "backChat",
    "new-chat-label": "newChat",
    "history-group-label": "activeConv",
    "no-history": "noHistory",
    "memory-title": "tabMemoryTitle",
    "memory-sub": "tabMemorySub",
    "chat-status-label": "statusReady",
    "welcome-line1": "welcomeTitleLine1",
    "welcome-line2": "welcomeTitleLine2",
    "welcome-sub": "welcomeSub",
    "starter-import-title": "starterImportTitle",
    "starter-import-sub": "starterImportSub",
    "starter-sample-title": "starterSampleTitle",
    "starter-sample-sub": "starterSampleSub",
    "sample-picker-label": "sampleLabel",
    "suggestions-title": "suggestionsTitle",
    "privacy-note": "privacyNote",
    "go-chat-label": "chatTab",
    "open-dashboard-label": "viewResults"
  };
  for (const [id, key] of Object.entries(labels)) set(id, t(lang, key));
  $("sample-confirm").textContent = t(lang, "sampleJoin");
  $("reuse-question").textContent = t(lang, "reuseQuestion");
  $("home-input").placeholder = t(lang, "askPlaceholder");
  $("home-input").setAttribute("aria-label", t(lang, "sendBtn"));
  $("attach").setAttribute("aria-label", t(lang, "attachBtn"));
  $("home-send").setAttribute("aria-label", t(lang, "sendBtn"));
  $("lang-toggle").textContent = t(lang, "langSwitch");
  $("lang-toggle").setAttribute("aria-label", t(lang, "langAria"));
  set("theme-label", root.dataset.theme === "dark" ? t(lang, "themeLight") : t(lang, "themeDark"));
  set("composer-mode", state.mode === "ia" ? "IA" : "Local");
  set("mode", state.mode === "ia" ? t(lang, "modeIA") : t(lang, "modeLocal"));
  $("welcome-tips").replaceChildren(...t(lang, "welcomeTips").map(item => chip(item.label, item.prompt, false)));
  $("quick-chart-chips").replaceChildren(...t(lang, "quickCharts").map(item => chip(item.label, item.prompt, true)));
}

function error(message = "") {
  set("error", message);
  $("error").hidden = !message;
}

function attach(attachment) {
  if(attachment && state.view==="dashboard") showView("chat");
  state.attachment = attachment;
  $("sample-picker").hidden = true;
  refresh();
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
  input.style.height = "";
  if (attachment) {
    set("processing-file", attachment.name);
    showView("processing");
    try {
      const response = await api.upload(attachment, question);
      remember(state);
      const id=state.nextId++;
      const file={id,name:response.report.filename,label:id+" · "+response.report.filename,
        session:response.session,sector:"auto",scenario:"current",context:0};
      state.files.push(file);
      activate(file,response.report);
      state.attachment=null;
      state.history.push(
        entry(state,"user","Analyser "+attachment.name+(question?"\n\n"+question:""),{localOnly:true}),
        entry(state,"assistant",response.report.summary+"\n\n"+t(state.lang,"dashboardReady"),{mode:"local"})
      );
      showTab("overview");
      showView("dashboard");
      if(question){
        try {
          const result=await api.chat({...state,history:[]},question,true);
          if(result.tools.length){
            state.history.at(-2).localOnly=false;
            state.history.at(-2).resolved=question;
            state.history.at(-2).calculation=true;
            state.history.at(-1).content=result.answer;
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

async function ask(question) {
  const command=route(question,state.files,active(state));
  const shared=answer=>{
    state.history.push({role:"user",content:question,localOnly:true,shared:true},
      {role:"assistant",content:answer,localOnly:true,shared:true,mode:"local"});
  };
  if(command.each && state.files.length>1){
    const answers=[];
    for(const file of state.files){
      const response=await api.chat({...file,files:state.files,history:[]},command.each,true);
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
  if(command.file){
    const last=state.history.findLast(m=>m.role==="user" && m.calculation &&
      state.files.some(f=>f.id===m.file && f.context===m.context));
    await selectFile(command.file);
    request=command.text;
    if(!request && /^et /i.test(question) && last) {
      request=last.resolved||last.content;
      repeat=true;
    }
    if(!request){
      state.history.push(entry(state,"user",question,{localOnly:true}),
        entry(state,"assistant",t(state.lang,"activeFile")+" · "+command.file.label+" · "+state.report.rows+" "+t(state.lang,"rowsWord")+".",{localOnly:true,mode:"local"}));
      return;
    }
  }
  const previousHistory=[...state.history];
  const message=entry(state,"user",question,{resolved:request,localOnly:repeat,shared:repeat});
  state.history.push(message);
  refresh();
  try {
    const response=await api.chat({...state,history:previousHistory},request,repeat);
    message.resolved=response.resolved_question||request;
    message.calculation=response.mode==="local" && response.tools?.includes("interroger_donnees");
    state.history.push(entry(state,"assistant",response.answer,{
      mode:response.mode,metrics:response.metrics,charts:response.charts,localOnly:repeat,shared:repeat}));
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
    state.history.push(entry(state,"assistant", t(state.lang,"analysisUpdated")+" · " + state.report.sector_label +
      " · " + (state.scenario === "without" ? t(state.lang,"scenarioWithout") : t(state.lang,"scenarioCurrent")) +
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
    const response = await api.remap(previous, readCorrections());
    active(state).session=response.session;
    state.session = response.session;
    state.report = response.report;
    state.sector = "auto";
    state.scenario = "current";
    active(state).context++;
    remember(state);
    state.history.push(entry(state,"assistant",t(state.lang,"mappingsUpdated")+" "+response.report.summary,{mode:"local"}));
    renderDashboard(state);

  } catch (exception) {
    error(exception.message);
  }
  state.busy = false;
  refresh();
}

async function reset() {
  if (state.busy) return;
  if ((state.history.length || state.attachment) && !window.confirm("Commencer une nouvelle conversation ? Tous les fichiers et messages de ce fil seront effacés.")) return;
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
  $("home-input").style.height = "";
  $("sample-picker").hidden = true;
  error();
  showView("chat");
}

$("home-form").onsubmit = event => { event.preventDefault(); send($("home-input")); };
$("home-input").addEventListener("keydown", event => {
  if (event.key === "Enter" && !event.shiftKey) {
    event.preventDefault();
    $("home-form").requestSubmit();
  }
});
$("home-input").addEventListener("input", () => {
  $("home-input").style.height = "auto";
  $("home-input").style.height = Math.min($("home-input").scrollHeight, 180) + "px";
});
for (const id of ["attach", "import-main"]) $(id).onclick = () => $("file-input").click();
$("file-input").onchange = event => {
  const file = event.target.files[0];
  if (file && file.size <= 20 * 1024 * 1024) attach({ file, name: file.name });
  else if (file) error("Le fichier dépasse 20 Mo.");
  event.target.value = "";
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
$("sample-confirm").onclick = () => { if ($("sample-choice").value) attach({ name: $("sample-choice").value }); };
$("back-chat").onclick = $("go-chat").onclick = () => showView("chat");
$("open-dashboard").onclick = () => showView("dashboard");
$("new-top").onclick = $("new-chat").onclick = reset;
$("history-active").onclick = () => showView("chat");
$("theme").onclick = () => {
  root.dataset.theme = root.dataset.theme === "dark" ? "light" : "dark";
  applyLang();
};
$("lang-toggle").onclick = () => {
  state.lang = state.lang === "fr" ? "en" : "fr";
  localStorage.setItem("dc-lang", state.lang);
  refresh();
};
document.querySelectorAll("[data-tab]").forEach(button => button.onclick = () => showTab(button.dataset.tab));
$("report-top").onclick = () => showTab("report");
$("sector").onchange = $("scenario").onchange = updateReport;
$("apply-mapping").onclick = applyMapping;
$("export-clean").onclick = () => { window.location.href = api.exportUrl(state.session, state.scenario); };
$("print").onclick = () => window.print();
api.status().then(data => { state.mode = data.mode; refresh(); }).catch(exception => error(exception.message));
showView("chat");
