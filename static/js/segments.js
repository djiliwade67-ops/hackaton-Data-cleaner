// Positionne l’indicateur des commandes segmentées sur le bouton actif.
export function syncSegments() {
  requestAnimationFrame(() => {
    document.querySelectorAll(".seg").forEach(segment => {
      const indicator = segment.querySelector(":scope > i");
      const active = segment.querySelector('[aria-pressed="true"]');
      if (!indicator || !active || !segment.getBoundingClientRect().width) return;
      indicator.style.left = active.offsetLeft + "px";
      indicator.style.width = active.offsetWidth + "px";
    });
  });
}

export function bindSegments() {
  window.addEventListener("resize", syncSegments);
  document.fonts?.ready.then(syncSegments);
  syncSegments();
}
