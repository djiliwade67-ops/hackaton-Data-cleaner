import { $, node } from "./dom.js";

export function renderQuality(report) {
  const target = $("mapping-list");
  target.replaceChildren();
  for (const item of report.schema || []) {
    const row = node("div","live-journal-row");
    const select = document.createElement("select");
    select.dataset.source = item.source;
    select.setAttribute("aria-label","Rôle de " + item.source);
    select.append(new Option("Automatique (" + item.role + ")",""));
    for (const role of report.mapping_roles || []) {
      select.append(new Option(role.replaceAll("_"," "),role));
    }
    // Conserver les rôles déjà appliqués, même après modification du scénario.
    if (item.role !== item.source && (report.mapping_roles || []).includes(item.role)) {
      select.value = item.role;
    }
    row.append(node("strong","",item.source),select);
    target.append(row);
  }
}

export function readCorrections() {
  const corrections = {};
  for (const select of $("mapping-list").querySelectorAll("select")) {
    if (select.value) corrections[select.dataset.source] = select.value;
  }
  return corrections;
}
