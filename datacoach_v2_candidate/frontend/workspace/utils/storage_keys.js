/** Project / dataset / version / thread storage key helpers (strict isolation). */
export function dashboardRefKey(ref) {
  return ref ? [ref.project_id, ref.dataset_id, ref.version_id].join(":") : "";
}

export function dashboardCacheKey(ref) {
  return ref ? `dc-dashboard:${ref.project_id}:${ref.dataset_id}:${ref.version_id}` : "";
}

export function activeDatasetKey(projectId) {
  return `dc-active-dataset:${projectId}`;
}

export function activeThreadKey(ref) {
  return ref ? `dc-active-thread:${ref.project_id}:${ref.dataset_id}:${ref.version_id}` : "";
}

export function saveActiveThreadId(ref, threadId, storage = globalThis.localStorage) {
  if (!ref || !storage) return;
  try {
    if (threadId) storage.setItem(activeThreadKey(ref), threadId);
    else storage.removeItem(activeThreadKey(ref));
  } catch { /* facultatif */ }
}

export function loadActiveThreadId(ref, storage = globalThis.localStorage) {
  if (!ref || !storage) return "";
  try { return storage.getItem(activeThreadKey(ref)) || ""; }
  catch { return ""; }
}
