/** Assemble le canal API et les runners navigateur sans clés fournisseur. */
import { BrowserExecutionClient } from "../execution/execution_channel.js?v=20270103-notebook-fixes-v1";
import { DuckDbWasmSessionFactory } from "../execution/duckdb_wasm_session.js?v=20261224-2";
import { PyodideRunner } from "../execution/pyodide_runner.js?v=20261229-agentfix";
import { SqlRunner } from "../execution/sql_runner.js?v=20261224-3";
  import { WorkspaceApiClient } from "./api_client.js?v=20261228-int2";

export async function createWorkspaceRuntime({ api, ref, pyodide = {}, duckdb = {} }) {
  if (!(api instanceof WorkspaceApiClient)
      && (typeof api?.prepareWebSocketSession !== "function"
          || typeof api?.openWorkspace !== "function"
          || typeof api?.getDatasetCsv !== "function")) {
    throw new TypeError("WorkspaceApiClient requis.");
  }
  if (!ref?.project_id || !ref?.dataset_id || !ref?.version_id) {
    throw new TypeError("Référence projet/dataset/version requise.");
  }
  await api.prepareWebSocketSession();
  const socket = api.openWorkspace(ref);
  const runner = new PyodideRunner(pyodide);
  const execution = new BrowserExecutionClient({
    transport: socket,
    runner,
    sqlRunner: new SqlRunner({
      createSession: () => new DuckDbWasmSessionFactory(duckdb).createSession(),
    }),
    getDatasetCsv: (datasetRef) => api.getDatasetCsv(datasetRef),
  });
  execution.start();
  const ready = new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error("Délai de connexion au workspace dépassé.")), 10_000);
    socket.addEventListener("open", () => { clearTimeout(timer); resolve(); }, { once: true });
    socket.addEventListener("error", () => {
      clearTimeout(timer);
      reject(new Error("Connexion au workspace indisponible."));
    }, { once: true });
  });
  return {
    ready,
    socket,
    execution,
    close() {
      execution.stop();
      runner.close();
      socket.close(1000, "Workspace fermé");
    },
  };
}
