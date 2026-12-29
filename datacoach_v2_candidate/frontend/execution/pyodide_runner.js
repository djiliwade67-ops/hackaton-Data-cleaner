/** Exécute une analyse dans un Web Worker Pyodide éphémère. */
export class PyodideRunner {
  constructor({
    workerUrl = new URL("./pyodide_worker.js?v=20261229-agentfix", import.meta.url),
    pyodideBaseUrl = "/vendor/pyodide/314.0.8/full/",
    maxMemoryBytes = 512 * 1024 * 1024,
    timeoutMs = 60_000,
    maxDatasetBytes = 50 * 1024 * 1024,
    maxOutputBytes = 4_000_000,
  } = {}) {
    this.workerUrl = workerUrl;
    this.pyodideBaseUrl = pyodideBaseUrl;
    this.maxMemoryBytes = maxMemoryBytes;
    this.timeoutMs = timeoutMs;
    this.maxDatasetBytes = maxDatasetBytes;
    this.maxOutputBytes = maxOutputBytes;
  }

  spawn() {
    const worker = new Worker(this.workerUrl, { type: "module", name: "datacoach-pyodide" });
    const state = { ready: false };
    worker.addEventListener("message", ({ data }) => { if (data?.type === "ready") state.ready = true; });
    worker.addEventListener("error", () => { if (this.spare?.worker === worker) this.spare = null; });
    worker.postMessage({ type: "init", pyodideBaseUrl: this.pyodideBaseUrl,
                         maxMemoryBytes: this.maxMemoryBytes });
    return { worker, state };
  }

  close() {
    this.closed = true;
    this.spare?.worker.terminate();
    this.spare = null;
  }

  async run({ operation_id, ref, language = "python", code, csvText, parameters = {}, filters = [],
              timeoutMs = this.timeoutMs }) {
    if (!ref || !["project_id", "dataset_id", "version_id"].every((key) =>
      typeof ref[key] === "string" && ref[key].length > 0)) {
      throw new TypeError("La référence projet/dataset/version est requise.");
    }
    if (typeof code !== "string" || !code.trim() || code.length > 50_000) {
      throw new TypeError("Code vide ou trop volumineux.");
    }
    if (language !== "python") {
      throw new TypeError("Le worker Pyodide ne prend en charge que Python.");
    }
    if (!Array.isArray(filters) || filters.length > 8 || !parameters || Array.isArray(parameters) || typeof parameters !== "object") {
      throw new TypeError("Paramètres ou filtres invalides.");
    }
    if (typeof csvText !== "string" || new TextEncoder().encode(csvText).byteLength > this.maxDatasetBytes) {
      throw new RangeError("Dataset trop volumineux pour l’exécution navigateur.");
    }
    // Un worker neuf par calcul, mais préchargé à l’avance.
    const { worker, state } = this.spare || this.spawn();
    this.spare = null;
    const operationId = operation_id || crypto.randomUUID();
    const started = performance.now();
    const codeHash = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(code));
    const codeSha256 = [...new Uint8Array(codeHash)].map((x) => x.toString(16).padStart(2, "0")).join("");
    return new Promise((resolve, reject) => {
      let workerStage = "worker";
      const finish = (callback, value) => {
        clearTimeout(timer);
        worker.terminate();
        if (!this.closed) this.spare = this.spawn();
        callback(value);
      };
      const failure = (errorCode, message) => ({
        operation_id: operationId, ref, language: "python", status: "failed", results: null, charts: [], kpis: [],
        filters, exclusions: [], warnings: [], code, code_sha256: codeSha256,
        parameters, units: {}, duration_ms: Math.max(0, Math.round(performance.now() - started)),
        resources: { wasm_memory_limit_bytes: this.maxMemoryBytes,
                     dataset_input_limit_bytes: this.maxDatasetBytes,
                     output_limit_bytes: this.maxOutputBytes },
        error: { code: errorCode, message },
      });
      const timer = setTimeout(() => finish(resolve, failure("timeout",
        `Délai maximal d’exécution dépassé pendant l’étape ${workerStage}.`)),
                               Math.min(timeoutMs, 60_000));
      worker.onerror = () => finish(resolve, failure("worker_error", "Le worker Python s’est arrêté."));
      worker.onmessage = ({ data }) => {
        if (data?.type === "progress") {
          workerStage = data.stage || workerStage;
          return;
        }
        if (data?.type === "ready") {
          worker.postMessage({ type: "execute", code, csvText, parameters, filters,
                               maxOutputBytes: this.maxOutputBytes });
          return;
        }
        if (data?.type !== "result") return;
        finish(resolve, {
          operation_id: operationId,
          ref,
          language: "python",
          status: data.status,
          results: data.results ?? null,
          charts: data.charts ?? [],
          kpis: data.kpis ?? [],
          filters: data.filters ?? [],
          exclusions: data.exclusions ?? [],
          warnings: data.warnings ?? [],
          code,
          code_sha256: codeSha256,
          parameters,
          units: {},
          duration_ms: Math.max(0, Math.round(performance.now() - started)),
          resources: { wasm_memory_limit_bytes: this.maxMemoryBytes,
                       dataset_input_limit_bytes: this.maxDatasetBytes,
                       output_limit_bytes: this.maxOutputBytes },
          error: data.error ?? null,
        });
      };
      if (state.ready) worker.onmessage({ data: { type: "ready" } });
    });
  }
}
