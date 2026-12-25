"""Smoke tests API locale: import, inspection, autorisation et WebSocket."""

import os
import json
import hashlib
import sqlite3
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

TOKEN = "smoke-token-not-a-real-secret-000000000000000000000000"
OTHER_TOKEN = "smoke-token-other-user-000000000000000000000000000"
ORIGIN = "http://testserver"
_import_database = Path(__file__).resolve().parent / f".import-smoke-{uuid4().hex}.sqlite3"
os.environ["DATACOACH_DATABASE_PATH"] = str(_import_database)
os.environ["DATACOACH_ACCESS_TOKENS_JSON"] = json.dumps([
    {"token": TOKEN, "user_id": "owner-1"}, {"token": OTHER_TOKEN, "user_id": "other-1"}])
os.environ["DATACOACH_ALLOWED_ORIGINS"] = ORIGIN
os.environ["DATACOACH_COOKIE_SECURE"] = "false"

from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from backend.agent.memory import AnalyticMemory
from backend.agent.model_gateway import ModelTurn
from backend.api.app import create_app
from backend.security.auth import TokenIdentityProvider
from backend.storage.sqlite_store import SQLiteStore


class FakeGateway:
    def __init__(self):
        self.turns = 0

    def complete(self, messages, tools=None):
        self.turns += 1
        if self.turns == 1:
            code = "result = {'mean': 15}"
            arguments = json.dumps({"language": "python", "code": code})
            call = {"id": "call-1", "type": "function", "function": {
                "name": "execute_analysis", "arguments": arguments}}
            return ModelTurn(None, [call], "fake-model",
                {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15})
        return ModelTurn("La moyenne calculée est 15.", [], "fake-model",
                         {"prompt_tokens": 15, "completion_tokens": 8, "total_tokens": 23})


class ApiSmokeTests(unittest.TestCase):
    def setUp(self):
        self.database = Path(__file__).resolve().parent / f".test-smoke-{uuid4().hex}.sqlite3"
        self.store = SQLiteStore(self.database)
        identity = TokenIdentityProvider({TOKEN: "owner-1", OTHER_TOKEN: "other-1"}, {ORIGIN})
        self.client = TestClient(create_app(store=self.store, identity=identity))
        self.headers = {"Authorization": f"Bearer {TOKEN}"}

    def tearDown(self):
        self.client.close()
        for path in (self.database, Path(str(self.database) + "-wal"),
                     Path(str(self.database) + "-shm")):
            path.unlink(missing_ok=True)

    def create_dataset(self):
        project = self.client.post("/api/projects", headers=self.headers,
                                   json={"name": "Smoke"})
        self.assertEqual(project.status_code, 201, project.text)
        project_id = project.json()["project_id"]
        uploaded = self.client.post(
            f"/api/projects/{project_id}/datasets", headers={**self.headers,
                "X-File-Name": "ventes.csv", "Content-Type": "text/csv"},
            content="region;ventes\nNord;10\nSud;20\n".encode("utf-8"))
        self.assertEqual(uploaded.status_code, 201, uploaded.text)
        return project_id, uploaded.json()["ref"]

    def test_root_redirects_to_docs_and_openapi_exposes_bearer(self):
        root = self.client.get("/", follow_redirects=False)
        self.assertEqual(root.status_code, 307)
        self.assertEqual(root.headers["location"], "/workspace")
        spec = self.client.get("/openapi.json").json()
        self.assertIn("HTTPBearer", spec["components"]["securitySchemes"])
        self.assertEqual(spec["paths"]["/api/projects"]["get"]["security"],
                         [{"HTTPBearer": []}])
        upload = spec["paths"]["/api/projects/{project_id}/datasets"]["post"]
        self.assertEqual(upload["requestBody"]["content"]["text/csv"]["schema"]["type"],
                         "string")
        self.assertIn("application/json", upload["requestBody"]["content"])
        self.assertIn("application/pdf", upload["requestBody"]["content"])
        pyodide_asset = self.client.head("/vendor/pyodide/314.0.8/full/pyodide.mjs")
        duckdb_worker = self.client.head(
            "/vendor/duckdb/1.32.0/duckdb-browser-mvp.worker.js")
        self.assertEqual(pyodide_asset.status_code, 200)
        self.assertEqual(duckdb_worker.status_code, 200)

    def test_import_inspect_and_download(self):
        project_id, ref = self.create_dataset()
        inspection = self.client.post("/api/agent/inspect", headers=self.headers,
                                      json={"ref": ref})
        self.assertEqual(inspection.status_code, 200, inspection.text)
        body = inspection.json()
        self.assertEqual(body["profile"]["ventes"]["mean"], 15.0)
        self.assertEqual(body["samples"], [])

        sample = self.client.post("/api/agent/inspect", headers=self.headers,
                                  json={"ref": ref, "include_samples": True, "sample_limit": 1})
        self.assertEqual(len(sample.json()["samples"]), 1)

        content = self.client.get(
            f"/api/projects/{project_id}/datasets/{ref['dataset_id']}/versions/"
            f"{ref['version_id']}/content", headers=self.headers)
        self.assertEqual(content.status_code, 200, content.text)
        self.assertIn("region,ventes", content.text)
        self.assertEqual(content.headers["cache-control"], "private, no-store")

    def test_json_ventas_envelope_import_and_inspection(self):
        project = self.client.post("/api/projects", headers=self.headers,
                                   json={"name": "JSON smoke"})
        project_id = project.json()["project_id"]
        uploaded = self.client.post(
            f"/api/projects/{project_id}/datasets", headers={**self.headers,
                "X-File-Name": "ventes.json", "Content-Type": "application/json"},
            content='{"nom_fichier":"ventes_test","devise":"FCFA","ventes":'
                    '[{"region":"Nord","total":10},{"region":"Sud","total":20}]}'.encode())
        self.assertEqual(uploaded.status_code, 201, uploaded.text)
        self.assertEqual(uploaded.json()["row_count"], 2)
        inspected = self.client.post("/api/agent/inspect", headers=self.headers,
                                     json={"ref": uploaded.json()["ref"]})
        self.assertEqual(inspected.status_code, 200, inspected.text)
        self.assertEqual(inspected.json()["profile"]["total"]["mean"], 15.0)

    def test_project_access_is_enforced(self):
        project_id, _ = self.create_dataset()
        denied = self.client.get(f"/api/projects/{project_id}/datasets",
                                 headers={"Authorization": f"Bearer {OTHER_TOKEN}"})
        self.assertEqual(denied.status_code, 403)

    def test_project_rename_delete_and_config_status(self):
        project_id, _ = self.create_dataset()
        status = self.client.get("/api/config/status", headers=self.headers)
        self.assertEqual(status.status_code, 200, status.text)
        body = status.json()
        self.assertIn("provider", body)
        self.assertIn("provider_configured", body)
        self.assertNotIn("api_key", json.dumps(body).lower())
        renamed = self.client.patch(f"/api/projects/{project_id}", headers=self.headers,
                                    json={"name": "Smoke Renamed"})
        self.assertEqual(renamed.status_code, 200, renamed.text)
        self.assertEqual(renamed.json()["name"], "Smoke Renamed")
        denied_del = self.client.delete(f"/api/projects/{project_id}",
                                        headers={"Authorization": f"Bearer {OTHER_TOKEN}"})
        self.assertEqual(denied_del.status_code, 403)
        deleted = self.client.delete(f"/api/projects/{project_id}", headers=self.headers)
        self.assertEqual(deleted.status_code, 200, deleted.text)
        self.assertTrue(deleted.json()["deleted"])
        projects = self.client.get("/api/projects", headers=self.headers).json()["projects"]
        self.assertFalse(any(p["project_id"] == project_id for p in projects))

    def test_memory_is_persisted(self):
        memory = AnalyticMemory(project_id="p1", dataset_id="d1", version_id="v1")
        memory.append_turn("user", "Quelle est la moyenne ?")
        self.store.save(memory)
        restored = self.store.load("p1", "d1")
        self.assertEqual(restored.version_id, "v1")
        self.assertEqual(restored.conversation[0].content, "Quelle est la moyenne ?")

    def test_cookie_session_and_same_origin_websocket(self):
        project_id, ref = self.create_dataset()
        session = self.client.post("/api/session/websocket", headers=self.headers)
        self.assertEqual(session.status_code, 200, session.text)
        cookie_header = session.headers.get("set-cookie", "")
        self.assertIn("HttpOnly", cookie_header)
        path = (f"/api/agent/workspace?project_id={project_id}&dataset_id={ref['dataset_id']}"
                f"&version_id={ref['version_id']}")
        with self.client.websocket_connect(path, headers={"origin": ORIGIN}) as socket:
            socket.send_json({"type": "unknown"})
            response = socket.receive_json()
            self.assertEqual(response["type"], "error")
        with self.assertRaises(WebSocketDisconnect):
            with self.client.websocket_connect(path, headers={"origin": "https://attacker.invalid"}):
                pass

    def test_agent_execution_evidence_and_operation_persistence(self):
        project_id, ref = self.create_dataset()
        gateway = FakeGateway()
        app = create_app(store=self.store,
                         identity=TokenIdentityProvider({TOKEN: "owner-1"}, {ORIGIN}),
                         gateway_factory=lambda: gateway)
        path = (f"/api/agent/workspace?project_id={project_id}&dataset_id={ref['dataset_id']}"
                f"&version_id={ref['version_id']}")
        with TestClient(app) as client:
            session = client.post("/api/session/websocket", headers=self.headers)
            self.assertEqual(session.status_code, 200)
            with client.websocket_connect(path, headers={"origin": ORIGIN}) as socket:
                with ThreadPoolExecutor(max_workers=1) as pool:
                    answer_future = pool.submit(client.post, "/api/agent/chat",
                        headers=self.headers, json={"ref": ref,
                            "question": "Quelle est la moyenne des ventes ?"})
                    message = socket.receive_json()
                    self.assertEqual(message["type"], "execution.requested")
                    task = message["task"]
                    code = task["request"]["code"]
                    result = {"operation_id": task["operation_id"], "ref": ref,
                        "language": "python", "status": "succeeded", "code": code,
                        "code_sha256": hashlib.sha256(code.encode("utf-8")).hexdigest(),
                        "parameters": {}, "filters": [], "units": {},
                        "exclusions": [{"rows_before": 2, "rows_after": 2,
                                        "rows_excluded": 0}],
                        "results": {"mean": 15}, "charts": [], "warnings": [],
                        "duration_ms": 1, "resources": {"test_worker": True},
                        "error": None}
                    socket.send_json({"type": "execution.completed",
                        "operation_id": task["operation_id"], "result": result})
                    accepted = socket.receive_json()
                    self.assertEqual(accepted["type"], "execution.accepted")
                    response = answer_future.result(timeout=10)
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["status"], "succeeded")
        self.assertEqual(body["answer"], "La moyenne calculée est 15.")
        self.assertEqual(body["models_used"], ["fake-model"])
        self.assertEqual(len(body["operations"]), 1)
        saved_session = self.client.get(
            f"/api/projects/{project_id}/datasets/{ref['dataset_id']}/versions/"
            f"{ref['version_id']}/session", headers=self.headers)
        self.assertEqual(saved_session.status_code, 200, saved_session.text)
        self.assertEqual(saved_session.headers["cache-control"], "private, no-store")
        self.assertEqual(saved_session.json()["conversation"][-1]["content"],
                         "La moyenne calculée est 15.")
        self.assertEqual(len(saved_session.json()["operations"]), 1)
        db = sqlite3.connect(self.database)
        try:
            persisted = db.execute("SELECT COUNT(*) FROM operations "
                "WHERE project_id=? AND dataset_id=?",
                (project_id, ref["dataset_id"])).fetchone()[0]
        finally:
            db.close()
        self.assertEqual(persisted, 1)


def tearDownModule():
    for path in (_import_database, Path(str(_import_database) + "-wal"),
                 Path(str(_import_database) + "-shm")):
        path.unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main()
