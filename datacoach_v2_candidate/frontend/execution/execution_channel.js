/** Adaptateur de tâches API vers le dataset local et le worker Pyodide. */
export class BrowserExecutionClient {
  constructor({ transport, runner, sqlRunner, getDatasetCsv }) {
    if (!transport || typeof transport.send !== "function") {
      throw new TypeError("Un transport API bidirectionnel est requis.");
    }
    if (!runner || typeof runner.run !== "function" || !sqlRunner
        || typeof sqlRunner.run !== "function" || typeof getDatasetCsv !== "function") {
      throw new TypeError("Runners Python/SQL et accès contrôlé au dataset requis.");
    }
    this.transport = transport;
    this.runner = runner;
    this.sqlRunner = sqlRunner;
    this.getDatasetCsv = getDatasetCsv;
    this.inFlight = new Set();
    this.onMessage = this.onMessage.bind(this);
  }

  start() {
    this.transport.addEventListener("message", this.onMessage);
    return this;
  }

  stop() {
    this.transport.removeEventListener("message", this.onMessage);
  }

  async onMessage(event) {
    let message;
    try {
      message = typeof event.data === "string" ? JSON.parse(event.data) : event.data;
    } catch {
      return;
    }
    if (message?.type !== "execution.requested" || !message.task) return;
    const { operation_id: operationId, request, code_sha256: expectedHash } = message.task;
    if (!operationId || !request || this.inFlight.has(operationId)) return;
    this.inFlight.add(operationId);
    try {
      const hash = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(request.code || ""));
      const actualHash = [...new Uint8Array(hash)].map((x) => x.toString(16).padStart(2, "0")).join("");
      if (actualHash !== expectedHash) {
        throw new Error("Empreinte du code invalide.");
      }
      const csvText = await this.getDatasetCsv(request.ref);
      const selectedRunner = request.language === "sql" ? this.sqlRunner
        : request.language === "python" ? this.runner : null;
      if (!selectedRunner) throw new Error("Langage d’exécution non pris en charge.");
      const result = await selectedRunner.run({
        operation_id: operationId,
        ref: request.ref,
        language: request.language,
        code: request.code,
        csvText,
        parameters: request.parameters || {},
        filters: request.filters || [],
        timeoutMs: Math.min((request.timeout_seconds || 20) * 1000, 60_000),
      });
      this.sendResult(operationId, result);
    } catch (error) {
      const code = request?.code || "";
      const hash = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(code));
      const codeSha256 = [...new Uint8Array(hash)].map((x) => x.toString(16).padStart(2, "0")).join("");
      this.sendResult(operationId, {
        operation_id: operationId,
        ref: request?.ref,
        language: request?.language,
        status: "failed",
        code,
        code_sha256: codeSha256,
        parameters: request?.parameters || {},
        filters: request?.filters || [],
        units: {},
        exclusions: [],
        results: null,
        charts: [],
        warnings: [],
        duration_ms: 0,
        resources: {},
        error: { code: "client_execution_error", message: String(error?.message || error).slice(0, 300) },
      });
    } finally {
      this.inFlight.delete(operationId);
    }
  }

  sendResult(operationId, result) {
    this.transport.send(JSON.stringify({ type: "execution.completed", operation_id: operationId, result }));
  }
}
