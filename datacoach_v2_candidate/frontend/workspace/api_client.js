/** HTTP et WebSocket API; la session HTTP peut venir d’un bearer ou du cookie local HttpOnly. */
export class WorkspaceApiClient {
  constructor({ baseUrl = "", getAccessToken }) {
    if (typeof getAccessToken !== "function") {
      throw new TypeError("Une fonction de session d’authentification est requise.");
    }
    const base = new URL(baseUrl || "/", location.href);
    if (base.origin !== location.origin) {
      throw new Error("L’API workspace doit partager l’origine de l’application.");
    }
    this.baseUrl = base.href.replace(/\/$/, "");
    this.getAccessToken = getAccessToken;
  }

  async request(path, options = {}) {
    const token = await this.getAccessToken();
    const headers = new Headers(options.headers || {});
    if (token) headers.set("Authorization", `Bearer ${token}`);
    const response = await fetch(new URL(path, `${this.baseUrl}/`), {
      ...options, headers, credentials: "same-origin", cache: "no-store",
    });
    if (!response.ok) {
      if (response.status === 401 && typeof window !== "undefined") {
        window.dispatchEvent(new CustomEvent("dc:auth-required", {
          detail: { message: "La session a expiré. Reconnecte-toi pour reprendre l’analyse." },
        }));
      }
      let message = `Erreur API HTTP ${response.status}.`;
      try {
        const body = await response.json();
        if (typeof body.detail === "string") {
          message = body.detail.slice(0, 300);
        } else if (Array.isArray(body.detail) && body.detail.length) {
          const first = body.detail[0];
          const loc = Array.isArray(first?.loc) ? first.loc.filter((p) => p !== "body").join(".") : "";
          const msg = first?.msg || JSON.stringify(first);
          message = `HTTP ${response.status}${loc ? ` (${loc})` : ""} : ${String(msg)}`.slice(0, 300);
        }
      } catch { /* réponse non JSON */ }
      throw new Error(message);
    }
    return response;
  }

  async listProjects() {
    return (await (await this.request("/api/projects")).json()).projects;
  }

  async listConversations() {
    return (await (await this.request("/api/conversations")).json()).conversations || [];
  }

  async createProject(name) {
    return (await this.request("/api/projects", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name }),
    })).json();
  }

  async renameProject(projectId, name) {
    return (await this.request(`/api/projects/${encodeURIComponent(projectId)}`, {
      method: "PATCH", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name }),
    })).json();
  }

  async deleteProject(projectId) {
    return (await this.request(`/api/projects/${encodeURIComponent(projectId)}`, {
      method: "DELETE",
    })).json();
  }

  async getConfigStatus() {
    return (await this.request("/api/config/status")).json();
  }

  async listDatasets(projectId) {
    return (await (await this.request(
      `/api/projects/${encodeURIComponent(projectId)}/datasets`)).json()).datasets;
  }

  async checkDuplicateDataset(projectId, sha256) {
    return (await (await this.request(
      `/api/projects/${encodeURIComponent(projectId)}/datasets/check-duplicate?sha256=${encodeURIComponent(sha256)}`
    )).json());
  }

  async renameDataset(ref, name) {
    const path = `/api/projects/${encodeURIComponent(ref.project_id)}/datasets/` +
      `${encodeURIComponent(ref.dataset_id)}/versions/${encodeURIComponent(ref.version_id)}`;
    return (await this.request(path, {
      method: "PATCH", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name }),
    })).json();
  }

  async deleteDatasetVersion(ref) {
    const path = `/api/projects/${encodeURIComponent(ref.project_id)}/datasets/` +
      `${encodeURIComponent(ref.dataset_id)}/versions/${encodeURIComponent(ref.version_id)}`;
    return (await this.request(path, { method: "DELETE" })).json();
  }

  async previewWorkbook(projectId, file) {
    if (!(file instanceof Blob)) throw new TypeError("Sélectionne un classeur Excel.");
    return (await this.request(
      `/api/projects/${encodeURIComponent(projectId)}/datasets/preview`, {
        method: "POST", headers: { "X-File-Name": file.name || "dataset.xlsx" }, body: file,
      })).json();
  }

  async uploadDataset(projectId, file, { sheetName = "", headerRow = 1 } = {}) {
    if (!(file instanceof Blob)) throw new TypeError("Sélectionne un fichier tabulaire.");
    const headers = { "X-File-Name": file.name || "dataset.csv" };
    if (sheetName) headers["X-Sheet-Name"] = sheetName;
    headers["X-Header-Row"] = String(headerRow);
    return (await this.request(
      `/api/projects/${encodeURIComponent(projectId)}/datasets`, {
        method: "POST", headers, body: file,
      })).json();
  }

  async getDatasetCsv(ref) {
    const url = `/api/projects/${encodeURIComponent(ref.project_id)}/datasets/` +
      `${encodeURIComponent(ref.dataset_id)}/versions/${encodeURIComponent(ref.version_id)}/content`;
    const response = await this.request(url);
    const content = await response.text();
    if (new TextEncoder().encode(content).byteLength > 50 * 1024 * 1024) {
      throw new RangeError("CSV reçu au-dessus de la limite du workspace.");
    }
    return content;
  }

  async getDatasetSource(ref) {
    const path = `/api/projects/${encodeURIComponent(ref.project_id)}/datasets/` +
      `${encodeURIComponent(ref.dataset_id)}/versions/${encodeURIComponent(ref.version_id)}/source`;
    return (await this.request(path)).blob();
  }

  async prepareWebSocketSession() {
    return (await this.request("/api/session/websocket", { method: "POST" })).json();
  }

  async inspectDataset(ref, { includeSamples = false } = {}) {
    return (await this.request("/api/agent/inspect", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ref, include_samples: includeSamples }),
    })).json();
  }

  async getProfile(ref) {
    const path = `/api/projects/${encodeURIComponent(ref.project_id)}/datasets/` +
      `${encodeURIComponent(ref.dataset_id)}/versions/${encodeURIComponent(ref.version_id)}/profile`;
    return (await (await this.request(path)).json());
  }

  async compareDatasetVersions(ref, baseVersionId = "") {
    const query = baseVersionId ? `?base_version_id=${encodeURIComponent(baseVersionId)}` : "";
    const path = `/api/projects/${encodeURIComponent(ref.project_id)}/datasets/` +
      `${encodeURIComponent(ref.dataset_id)}/versions/${encodeURIComponent(ref.version_id)}/compare${query}`;
    return (await (await this.request(path)).json());
  }

  async getSemanticOverrides(ref) {
    const path = `/api/projects/${encodeURIComponent(ref.project_id)}/datasets/` +
      `${encodeURIComponent(ref.dataset_id)}/versions/${encodeURIComponent(ref.version_id)}/semantic`;
    return (await (await this.request(path)).json()).overrides || {};
  }

  async saveSemanticOverride(ref, payload) {
    const path = `/api/projects/${encodeURIComponent(ref.project_id)}/datasets/` +
      `${encodeURIComponent(ref.dataset_id)}/versions/${encodeURIComponent(ref.version_id)}/semantic`;
    return (await this.request(path, {
      method: "PUT", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    })).json();
  }

  async getDatasetSession(ref, threadId = "") {
    const query = threadId ? `?thread_id=${encodeURIComponent(threadId)}` : "";
    const path = `/api/projects/${encodeURIComponent(ref.project_id)}/datasets/` +
      `${encodeURIComponent(ref.dataset_id)}/versions/${encodeURIComponent(ref.version_id)}/session${query}`;
    return (await (await this.request(path)).json());
  }

  async listThreads(ref) {
    const path = `/api/projects/${encodeURIComponent(ref.project_id)}/datasets/` +
      `${encodeURIComponent(ref.dataset_id)}/versions/${encodeURIComponent(ref.version_id)}/threads`;
    return (await (await this.request(path)).json()).threads || [];
  }

  async createThread(ref, title = "Nouvelle conversation") {
    const path = `/api/projects/${encodeURIComponent(ref.project_id)}/datasets/` +
      `${encodeURIComponent(ref.dataset_id)}/versions/${encodeURIComponent(ref.version_id)}/threads`;
    return (await this.request(path, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ title }),
    })).json();
  }

  async getThread(ref, threadId) {
    const path = `/api/projects/${encodeURIComponent(ref.project_id)}/datasets/` +
      `${encodeURIComponent(ref.dataset_id)}/versions/${encodeURIComponent(ref.version_id)}` +
      `/threads/${encodeURIComponent(threadId)}`;
    return (await (await this.request(path)).json());
  }

  async renameThread(ref, threadId, title) {
    const path = `/api/projects/${encodeURIComponent(ref.project_id)}/datasets/` +
      `${encodeURIComponent(ref.dataset_id)}/versions/${encodeURIComponent(ref.version_id)}` +
      `/threads/${encodeURIComponent(threadId)}`;
    return (await this.request(path, {
      method: "PATCH", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ title }),
    })).json();
  }

  async deleteThread(ref, threadId) {
    const path = `/api/projects/${encodeURIComponent(ref.project_id)}/datasets/` +
      `${encodeURIComponent(ref.dataset_id)}/versions/${encodeURIComponent(ref.version_id)}` +
      `/threads/${encodeURIComponent(threadId)}`;
    return (await this.request(path, { method: "DELETE" })).json();
  }

  async getFacets(ref, column, limit = 100) {
    const path = `/api/projects/${encodeURIComponent(ref.project_id)}/datasets/` +
      `${encodeURIComponent(ref.dataset_id)}/versions/${encodeURIComponent(ref.version_id)}/facets` +
      `?column=${encodeURIComponent(column)}&limit=${encodeURIComponent(limit)}`;
    return (await (await this.request(path)).json());
  }

  async prepareDataset(ref, actions) {
    const path = `/api/projects/${encodeURIComponent(ref.project_id)}/datasets/` +
      `${encodeURIComponent(ref.dataset_id)}/versions/${encodeURIComponent(ref.version_id)}/prepare`;
    return (await this.request(path, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ actions }),
    })).json();
  }

  async getCleaningPlan(ref) {
    const path = `/api/projects/${encodeURIComponent(ref.project_id)}/datasets/` +
      `${encodeURIComponent(ref.dataset_id)}/versions/${encodeURIComponent(ref.version_id)}/cleaning-plan`;
    return (await this.request(path)).json();
  }

  async ask(ref, question, threadId = null) {
    const body = { ref, question };
    if (threadId) body.thread_id = threadId;
    return (await this.request("/api/agent/chat", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    })).json();
  }

  async saveLocalExecution(ref, payload) {
    const path = `/api/projects/${encodeURIComponent(ref.project_id)}/datasets/` +
      `${encodeURIComponent(ref.dataset_id)}/versions/${encodeURIComponent(ref.version_id)}/executions`;
    return (await this.request(path, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    })).json();
  }

  async listExecutions(ref, limit = 30) {
    const path = `/api/projects/${encodeURIComponent(ref.project_id)}/datasets/` +
      `${encodeURIComponent(ref.dataset_id)}/versions/${encodeURIComponent(ref.version_id)}/executions` +
      `?limit=${encodeURIComponent(limit)}`;
    return (await (await this.request(path)).json()).executions || [];
  }

  async patchBlock(ref, payload) {
    const path = `/api/projects/${encodeURIComponent(ref.project_id)}/datasets/` +
      `${encodeURIComponent(ref.dataset_id)}/versions/${encodeURIComponent(ref.version_id)}/patch-block`;
    return (await this.request(path, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    })).json();
  }

  async getNotebook(ref) {
    const path = `/api/projects/${encodeURIComponent(ref.project_id)}/datasets/` +
      `${encodeURIComponent(ref.dataset_id)}/versions/${encodeURIComponent(ref.version_id)}/notebook`;
    return (await (await this.request(path)).json()).blocks || [];
  }

  async saveNotebook(ref, blocks) {
    const path = `/api/projects/${encodeURIComponent(ref.project_id)}/datasets/` +
      `${encodeURIComponent(ref.dataset_id)}/versions/${encodeURIComponent(ref.version_id)}/notebook`;
    return (await this.request(path, {
      method: "PUT", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ blocks }),
    })).json();
  }

  _cellsBase(ref) {
    return `/api/projects/${encodeURIComponent(ref.project_id)}/datasets/` +
      `${encodeURIComponent(ref.dataset_id)}/versions/${encodeURIComponent(ref.version_id)}`;
  }

  async listCells(ref) {
    return (await (await this.request(`${this._cellsBase(ref)}/cells`)).json()).cells || [];
  }

  async createCell(ref, payload) {
    return (await (await this.request(`${this._cellsBase(ref)}/cells`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    })).json()).cell;
  }

  async updateCell(ref, cellId, payload) {
    return (await (await this.request(`${this._cellsBase(ref)}/cells/${encodeURIComponent(cellId)}`, {
      method: "PATCH", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    })).json()).cell;
  }

  async deleteCell(ref, cellId) {
    return (await this.request(`${this._cellsBase(ref)}/cells/${encodeURIComponent(cellId)}`, {
      method: "DELETE",
    })).json();
  }

  async listCellRevisions(ref, cellId) {
    return (await (await this.request(`${this._cellsBase(ref)}/cells/${encodeURIComponent(cellId)}/revisions`)).json()).revisions || [];
  }

  async interpretCell(ref, cellId, payload) {
    return (await this.request(`${this._cellsBase(ref)}/cells/${encodeURIComponent(cellId)}/interpret`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    })).json();
  }

  async listCellDependencies(ref) {
    return (await (await this.request(`${this._cellsBase(ref)}/cells/dependencies`)).json()).dependencies || [];
  }

  async addCellDependency(ref, payload) {
    return (await (await this.request(`${this._cellsBase(ref)}/cells/dependencies`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    })).json()).dependency;
  }

  async removeCellDependency(ref, payload) {
    return (await (await this.request(`${this._cellsBase(ref)}/cells/dependencies`, {
      method: "DELETE", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    })).json());
  }

  async getReproducibilityPlan(ref, startCellId = null) {
    const qs = startCellId ? `?start_cell_id=${encodeURIComponent(startCellId)}` : "";
    return (await this.request(`${this._cellsBase(ref)}/cells/reproducibility-plan${qs}`)).json();
  }

  async getReportDraft(ref, format = "json") {
    const qs = `?format=${encodeURIComponent(format)}`;
    const res = await this.request(`${this._cellsBase(ref)}/report-draft${qs}`);
    return format === "markdown" ? res.text() : res.json();
  }

  async sendReportEmail(ref, payload) {
    return (await (await this.request(`${this._cellsBase(ref)}/report-email`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    })).json());
  }

  async listClaims(ref) {
    return (await (await this.request(`${this._cellsBase(ref)}/claims`)).json()).claims || [];
  }

  async createClaim(ref, payload) {
    return (await (await this.request(`${this._cellsBase(ref)}/claims`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    })).json()).claim;
  }

  async updateClaimStatus(ref, claimId, status) {
    return (await (await this.request(`${this._cellsBase(ref)}/claims/${encodeURIComponent(claimId)}`, {
      method: "PATCH", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ status }),
    })).json()).claim;
  }

  async deleteClaim(ref, claimId) {
    return (await this.request(`${this._cellsBase(ref)}/claims/${encodeURIComponent(claimId)}`, {
      method: "DELETE",
    })).json();
  }

  openWorkspace(ref) {
    const scheme = location.protocol === "https:" ? "wss:" : "ws:";
    const query = new URLSearchParams({ project_id: ref.project_id,
      dataset_id: ref.dataset_id, version_id: ref.version_id });
    return new WebSocket(`${scheme}//${location.host}/api/agent/workspace?${query}`);
  }
}
