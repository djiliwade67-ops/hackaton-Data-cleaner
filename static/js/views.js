import { $ } from "./dom.js";
import { syncSegments } from "./segments.js";
import { revealDashboard } from "./motion.js";

// Navigation de l’espace de travail. Les données et les calculs restent dans les autres modules.
export function workspaceViews(state, root, refresh) {
  let closing;
  function drawer(open, focus = true, animate = false) {
    const panel=$("drawer"), trigger=$("open-drawer");
    if (closing) {closing.cancel();closing=null;}
    const finish=()=>{
      panel.hidden = !open;
      trigger.hidden = open || state.view !== "dashboard";
      trigger.setAttribute("aria-expanded", String(open));
      if (open) {
        if (focus) $("drawer-input").focus({preventScroll:true});
        $("drawer-thread").scrollTop = $("drawer-thread").scrollHeight;
      } else if (focus && state.view === "dashboard") trigger.focus({preventScroll:true});
    };
    if (!open && animate && !panel.hidden && typeof panel.animate === "function" &&
        !window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) {
      const animation=panel.animate(
        [{opacity:1,transform:"translateX(0)"},{opacity:0,transform:"translateX(32px)"}],
        {duration:220,easing:"ease-in",fill:"forwards"}
      );
      closing=animation;
      animation.finished.then(()=>{
        if(closing!==animation) return;
        closing=null;finish();animation.cancel();
      }).catch(()=>{});
    } else finish();
  }

  function showView(view) {
    const previous = state.view;
    state.view = view;
    root.dataset.view = view;
    $("chat-screen").hidden = view !== "chat";
    $("processing").hidden = view !== "processing";
    $("dashboard-screen").hidden = view !== "dashboard";
    $("back-chat").hidden = view !== "dashboard";
    const slot = $(view === "dashboard" ? "dash-file-slot" : "chat-file-slot");
    slot.append($("file-memory"));
    $("source-menu").open = false;
    if (view !== "dashboard") drawer(false);
    window.scrollTo(0, 0);
    refresh();
    if (view === "dashboard") {
      syncSegments();
      revealDashboard();
      if (previous !== "dashboard") drawer(false, false);
    }
  }

  return { showView, drawer };
}
