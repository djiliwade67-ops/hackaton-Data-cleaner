// Étape 9 : améliorations d'interface, sans toucher à la logique d'analyse.
const $ = (id) => document.getElementById(id);

// Accordéons sur les cartes secondaires
document.querySelectorAll("#dc-v3 .dashboard-side-card, #dc-v3 [data-panel='quality'] .v3-review").forEach((card) => {
  const head = card.firstElementChild;
  if (!head) return;
  head.classList.add("dc-acc-head");
  head.tabIndex = 0;
  head.setAttribute("role", "button");
  head.setAttribute("aria-expanded", "true");
  const toggle = () => head.setAttribute("aria-expanded", String(!card.classList.toggle("dc-closed")));
  head.addEventListener("click", toggle);
  head.addEventListener("keydown", (e) => {
    if (e.key === "Enter" || e.key === " ") { e.preventDefault(); toggle(); }
  });
});

// Chat : plein écran et fermeture avec Échap
const drawer = $("drawer"), close = $("close-drawer");
const full = document.createElement("button");
full.type = "button";
full.className = "v3-button v3-ghost dc-full-btn";
full.textContent = "Plein écran";
full.addEventListener("click", () => {
  full.textContent = drawer.classList.toggle("dc-full") ? "Réduire" : "Plein écran";
});
close.before(full);
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && !drawer.hidden && !document.querySelector("dialog[open]")) close.click();
});

// Bandeau d'erreur refermable
const banner = $("error");
new MutationObserver(() => {
  if (banner.hidden || banner.querySelector("button")) return;
  const ok = document.createElement("button");
  ok.type = "button";
  ok.className = "v3-button v3-ghost";
  ok.textContent = "Fermer";
  ok.addEventListener("click", () => { banner.hidden = true; });
  banner.append(ok);
}).observe(banner, { childList: true, attributes: true });
