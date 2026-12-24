import { $ } from "./dom.js";

// Navigation de l’espace de travail. Les données et les calculs restent dans les autres modules.
export function workspaceViews(state, root, refresh) {
  function drawer(open, focus = true) {
    $("drawer").hidden = !open;
    $("open-drawer").hidden = open || state.view !== "dashboard";
    $("open-drawer").setAttribute("aria-expanded", String(open));
    if (open) {
      if (focus) $("drawer-input").focus({preventScroll:true});
      $("drawer-thread").scrollTop = $("drawer-thread").scrollHeight;
    }
  }

  function showView(view) {
    const previous = state.view;
    state.view = view;
    root.dataset.view = view;
    $("chat-screen").hidden = view !== "chat";
    $("processing").hidden = view !== "processing";
    $("dashboard-screen").hidden = view !== "dashboard";
    $("back-chat").hidden = view !== "dashboard";
    if (view !== "dashboard") drawer(false);
    window.scrollTo(0, 0);
    refresh();
    if (view === "dashboard" && previous !== "dashboard") drawer(true, false);
  }

  return { showView, drawer };
}
