/** Fabrique d’une session DuckDB-WASM éphémère, avec actifs same-origin locaux. */
export class DuckDbWasmSessionFactory {
  constructor({
    moduleUrl = "/vendor/duckdb/1.32.0/duckdb-browser.bundle.mjs",
    mainModuleUrl = "/vendor/duckdb/1.32.0/duckdb-mvp.wasm",
    mainWorkerUrl = "/vendor/duckdb/1.32.0/duckdb-browser-mvp.worker.js",
    pthreadWorkerUrl,
  } = {}) {
    this.moduleUrl = moduleUrl;
    this.mainModuleUrl = mainModuleUrl;
    this.mainWorkerUrl = mainWorkerUrl;
    this.pthreadWorkerUrl = pthreadWorkerUrl;
  }

  async createSession() {
    const localUrl = (value) => {
      const resolved = new URL(value, location.href);
      if (resolved.origin !== location.origin) {
        throw new Error("Les actifs DuckDB doivent être servis depuis la même origine.");
      }
      return resolved.href;
    };
    const duckdb = await import(localUrl(this.moduleUrl));
    const workerUrl = localUrl(this.mainWorkerUrl);
    const worker = new Worker(workerUrl, { name: "datacoach-duckdb" });
    const logger = { log() {} };
    const db = new duckdb.AsyncDuckDB(logger, worker);
    try {
      await db.instantiate(localUrl(this.mainModuleUrl),
                           this.pthreadWorkerUrl
                             ? localUrl(this.pthreadWorkerUrl)
                             : undefined);
      const connection = await db.connect();
      return {
        registerText: (name, content) => db.registerFileText(name, content),
        query: (sql) => connection.query(sql),
        terminate: async () => {
          try { await connection.close(); } finally {
            try { await db.terminate(); } finally { worker.terminate(); }
          }
        },
      };
    } catch (error) {
      try { await db.terminate(); } catch { /* échec de nettoyage */ }
      worker.terminate();
      throw error;
    }
  }
}
