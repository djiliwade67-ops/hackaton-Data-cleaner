// Les éléments restent visibles si l’observation ou les animations sont indisponibles.
const observed = new WeakSet();
let observer;

export function revealDashboard() {
  if (typeof IntersectionObserver === "undefined" ||
      window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) return;
  observer ??= new IntersectionObserver(entries => {
    for (const entry of entries) {
      if (!entry.isIntersecting) continue;
      entry.target.classList.remove("motion-pending");
      entry.target.classList.add("motion-enter");
      observer.unobserve(entry.target);
    }
  }, {threshold: .08});
  document.querySelectorAll(
    ".v3-dashboard [data-panel]:not([hidden]) .card, " +
    ".v3-dashboard [data-panel]:not([hidden]) .dc-panel, " +
    ".v3-dashboard [data-panel]:not([hidden]) .review-panel, " +
    ".v3-dashboard [data-panel]:not([hidden]) #quality-kpis"
  ).forEach((element, index) => {
    if (observed.has(element)) return;
    const rect = element.getBoundingClientRect();
    if (!rect.width || !rect.height) return;
    observed.add(element);
    if (rect.bottom < 0 || rect.top > window.innerHeight) {
      element.classList.add("motion-pending");
      observer.observe(element);
    } else {
      element.style.setProperty("--motion-delay", Math.min(index, 4) * 45 + "ms");
      element.classList.add("motion-enter");
    }
  });
}
