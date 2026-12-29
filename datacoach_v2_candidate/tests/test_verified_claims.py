from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient

from backend.api.app import create_app
from backend.security.auth import TokenIdentityProvider
from backend.storage.sqlite_store import SQLiteStore


class VerifiedClaimsTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "test.db"
        local_token = "test-local-session-token-000000000000000000000000"
        identity = TokenIdentityProvider({local_token: "local-owner"}, {"http://testserver"})
        self.store = SQLiteStore(self.db_path)
        self.app = create_app(store=self.store, identity=identity)
        self.client = TestClient(self.app)
        self.headers = {"Authorization": f"Bearer {local_token}"}
        proj = self.client.post("/api/projects", json={"name": "Projet Claims"}, headers=self.headers).json()
        self.project_id = proj["project_id"]
        upload = self.client.post(
            f"/api/projects/{self.project_id}/datasets",
            content=b"region,amount\nNord,100\nSud,200\n",
            headers={**self.headers, "X-File-Name": "sales.csv", "Content-Type": "text/csv"},
        ).json()
        self.dataset_id = upload["ref"]["dataset_id"]
        self.version_id = upload["ref"]["version_id"]
        self.base = f"/api/projects/{self.project_id}/datasets/{self.dataset_id}/versions/{self.version_id}"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_claim_verification_lifecycle(self) -> None:
        # Claim without any evidence is downgraded to unsupported
        no_ev = self.client.post(
            f"{self.base}/claims",
            json={"statement": "Les ventes ont doublé.", "status": "verified"},
            headers=self.headers,
        )
        self.assertEqual(no_ev.status_code, 200)
        self.assertEqual(no_ev.json()["claim"]["status"], "unsupported")

        # Claim linked to a real cell is verified
        cell = self.client.post(
            f"{self.base}/cells",
            json={"cell_type": "python", "title": "Total ventes", "source": "df['amount'].sum()"},
            headers=self.headers,
        ).json()["cell"]
        operation_id = uuid4().hex
        self.store.save_operation("local-owner", {
            "operation_id": operation_id,
            "ref": {
                "project_id": self.project_id,
                "dataset_id": self.dataset_id,
                "version_id": self.version_id,
            },
            "language": "python",
            "status": "succeeded",
            "code_sha256": "a" * 64,
            "results": {"Sud": 200},
        })
        ev_res = self.client.post(
            f"{self.base}/claims",
            json={
                "statement": "La région Sud totalise 200.",
                "source_cell_id": cell["cell_id"],
                "source_operation_id": operation_id,
                "evidence": [{"kind": "kpi", "label": "Sud", "value": 200}],
                "status": "verified",
            },
            headers=self.headers,
        )
        self.assertEqual(ev_res.status_code, 200)
        claim = ev_res.json()["claim"]
        self.assertEqual(claim["status"], "verified")

        # Update status and delete
        upd = self.client.patch(
            f"{self.base}/claims/{claim['claim_id']}",
            json={"status": "needs_review"},
            headers=self.headers,
        )
        self.assertEqual(upd.status_code, 200)
        self.assertEqual(upd.json()["claim"]["status"], "needs_review")

        items = self.client.get(f"{self.base}/claims", headers=self.headers).json()["claims"]
        self.assertEqual(len(items), 2)

        deleted = self.client.delete(f"{self.base}/claims/{claim['claim_id']}", headers=self.headers)
        self.assertEqual(deleted.status_code, 200)
        self.assertTrue(deleted.json()["deleted"])

    def test_claims_forbidden_for_other_user(self) -> None:
        other = self.client.post("/api/auth/register", json={
            "email": "claimviewer@example.com",
            "password": "StrongPassword123!",
            "display_name": "Viewer",
        }).json()
        res = self.client.get(
            f"{self.base}/claims",
            headers={"Authorization": f"Bearer {other['token']}"},
        )
        self.assertEqual(res.status_code, 403)


if __name__ == "__main__":
    unittest.main()
