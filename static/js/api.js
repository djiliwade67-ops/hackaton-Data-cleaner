import { historyFor } from "./memory.js";
// Toutes les communications avec le moteur Python sont centralisées ici.
async function request(url, options = {}) {
  const response = await fetch(url, options);
  let data;
  try { data = await response.json(); }
  catch { throw new Error("Le serveur a renvoyé une réponse invalide (" + response.status + ")."); }
  if (!response.ok) {
    throw new Error(typeof data.detail === "string" ? data.detail : "Requête impossible.");
  }
  return data;
}

export const status = () => request("/api/statut");
export const examples = () => request("/api/exemples");

export function upload(attachment, objective, restore=false) {
  const form = new FormData();
  form.append("objectif", objective);
  if(restore) form.append("restauration","true");
  const url = attachment.file ? "/api/import"
    : "/api/exemple/" + encodeURIComponent(attachment.name);
  if (attachment.file) form.append("fichier", attachment.file);
  return request(url, { method: "POST", body: form });
}

export function report(state) {
  const query = new URLSearchParams({
    session_id: state.session, secteur: state.sector, scenario: state.scenario
  });
  return request("/api/rapport?" + query);
}

export function chat(state, message, localOnly=false, selection) {
  return request("/api/chat", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      session_id: state.session, message, selection, local_only:localOnly,
      historique: historyFor(state).slice(-20).map(({ role, content, resolved, selection, analysis }) => ({ role, selection, analysis, content: (resolved || content).slice(0, 6000) })),
      secteur: state.sector, scenario: state.scenario
    })
  });
}

export const remove = (session) => request("/api/fichier?session_id=" + encodeURIComponent(session), { method: "DELETE" });
export const exportUrl = (session, scenario = "current") => "/api/export?" + new URLSearchParams({ session_id: session, scenario });

export function remap(session, corrections, restauration=false) {
  return request("/api/mapping", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ session_id: session, corrections, restauration, remplacer:true })
  });
}

export function reconcile(a,b) {
  const source=f=>({session_id:f.session,scenario:f.scenario});
  return request("/api/rapprocher",{method:"POST",headers:{"Content-Type":"application/json"},
    body:JSON.stringify({a:source(a),b:source(b)})});
}

export function explore(file,colonne="",valeur=""){
  return request("/api/explorer",{method:"POST",headers:{"Content-Type":"application/json"},
    body:JSON.stringify({session_id:file.session,scenario:file.scenario,secteur:file.sector,colonne,valeur})});
}

export function objective(file,objectif){
  return request("/api/objectif",{method:"POST",headers:{"Content-Type":"application/json"},
    body:JSON.stringify({session_id:file.session,scenario:file.scenario,secteur:file.sector,objectif})});
}
