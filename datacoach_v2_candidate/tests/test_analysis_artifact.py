"""Tests unitaires Étape 1 : analyse réutilisable, empreintes et traçabilité."""

import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

# create_app() expose une instance ASGI à l'import; fournir une identité de test
# synthétique permet de charger le module sans dépendre du .env de la machine.
os.environ.setdefault(
    "DATACOACH_ACCESS_TOKENS_JSON",
    json.dumps([{"token": "unit-test-bootstrap-token-000000000000000000000000", "user_id": "local-owner"}]),
)
os.environ.setdefault("DATACOACH_ALLOWED_ORIGINS", "http://testserver")

from backend.agent.contracts import (
    DatasetRef,
    ExecutionResult,
    compute_code_sha256,
    compute_input_fingerprint,
)
from backend.api.app import create_app
from backend.security.auth import TokenIdentityProvider
from backend.storage.sqlite_store import SQLiteStore


class AnalysisArtifactTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "artifact-test.sqlite3"
        self.store = SQLiteStore(self.db_path)
        self.local_token = "b" * 40
        os.environ["DATACOACH_COOKIE_SECURE"] = "false"
        self.identity = TokenIdentityProvider(
            {self.local_token: "local-owner"},
            {"http://testserver"},
        )
        self.app = create_app(store=self.store, identity=self.identity)
        self.client = TestClient(self.app)

    def tearDown(self):
        self._tmp.cleanup()

    def test_input_fingerprint_is_deterministic_and_sensitive(self):
        code_sha = compute_code_sha256("df['amount'].sum()")
        fp1 = compute_input_fingerprint(
            language="python",
            code_sha256=code_sha,
            dataset_sha256="abc123",
            parameters={"a": 1, "b": 2},
            filters=[{"column": "region", "operator": "eq", "value": "Dakar"}],
        )
        fp2 = compute_input_fingerprint(
            language="python",
            code_sha256=code_sha,
            dataset_sha256="abc123",
            parameters={"b": 2, "a": 1},
            filters=[{"column": "region", "operator": "eq", "value": "Dakar"}],
        )
        self.assertEqual(fp1, fp2)

        fp_diff_data = compute_input_fingerprint(
            language="python",
            code_sha256=code_sha,
            dataset_sha256="def456",
            parameters={"a": 1, "b": 2},
            filters=[{"column": "region", "operator": "eq", "value": "Dakar"}],
        )
        self.assertNotEqual(fp1, fp_diff_data)

    def test_execution_result_backward_compat(self):
        ref = DatasetRef(project_id="p1", dataset_id="d1", version_id="v1")
        code = "result = 42"
        # Ancien format sans les nouveaux champs Étape 1
        parsed = ExecutionResult.model_validate({
            "operation_id": "op_legacy",
            "ref": ref.model_dump(),
            "language": "python",
            "status": "succeeded",
            "code": code,
            "code_sha256": compute_code_sha256(code),
        })
        self.assertIsNone(parsed.thread_id)
        self.assertIsNone(parsed.input_fingerprint)
        self.assertEqual(parsed.source, "agent")

    def test_save_and_fetch_reusable_analysis_artifact(self):
        headers = {"Authorization": f"Bearer {self.local_token}"}
        proj = self.client.post("/api/projects", json={"name": "Projet A"}, headers=headers).json()
        pid = proj["project_id"]

        csv_bytes = b"region,amount\nDakar,100\nThies,50\n"
        ds_sha = hashlib.sha256(csv_bytes).hexdigest()
        ref = DatasetRef(project_id=pid, dataset_id="ds1", version_id="v1")
        self.store.save_dataset(ref, "ventes.csv", ds_sha, csv_bytes)

        save = self.client.post(
            f"/api/projects/{pid}/datasets/ds1/versions/v1/executions",
            headers=headers,
            json={
                "operation_id": "op_001",
                "language": "python",
                "status": "failed",
                "code": "1 / 0",
                "parameters": {"currency": "XOF"},
                "thread_id": "thread_123",
                "message_id": "msg_456",
                "runtime_versions": {"pyodide": "314.0.8", "pandas": "2.2"},
                "error": {
                    "code": "ZeroDivisionError",
                    "message": "division by zero",
                    "traceback": "Traceback (most recent call last):\n  ...",
                },
                "duration_ms": 12,
                "source": "notebook",
            },
        )
        self.assertEqual(save.status_code, 201, save.text)
        saved_meta = save.json()
        self.assertEqual(saved_meta["dataset_sha256"], ds_sha)
        self.assertEqual(len(saved_meta["input_fingerprint"]), 64)

        fetched = self.client.get("/api/operations/op_001", headers=headers)
        self.assertEqual(fetched.status_code, 200, fetched.text)
        op = fetched.json()["operation"]
        self.assertEqual(op["user_id"], "local-owner")
        self.assertEqual(op["thread_id"], "thread_123")
        self.assertEqual(op["message_id"], "msg_456")
        self.assertEqual(op["dataset_sha256"], ds_sha)
        self.assertEqual(op["runtime_versions"]["pyodide"], "314.0.8")
        self.assertEqual(op["error"]["traceback"], "Traceback (most recent call last):\n  ...")

        # Another user cannot read it
        other = self.client.post("/api/auth/register", json={
            "email": "eve@example.com", "password": "Password123!", "display_name": "Eve",
        }).json()
        denied = self.client.get(
            "/api/operations/op_001",
            headers={"Authorization": f"Bearer {other['token']}"},
        )
        self.assertEqual(denied.status_code, 403)


if __name__ == "__main__":
    unittest.main()
