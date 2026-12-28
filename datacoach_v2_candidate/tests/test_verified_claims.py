from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from backend.api.app import create_app


class VerifiedClaimsTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "test.db"
        self.app = create_app(db_path=self.db_path)
        self.client = TestClient(self.app)
        session = self.client.post("/api/session/local").json()
        self.headers = {"Authorization": f"Bearer {session['token']}"}
        proj = self.client.post("/api/projects", json={"name": "Projet Claims"}, headers=self.headers).json()
        self.project_id = proj["project_id"]
        upload = self.client.post(
            f"/api/projects/{self.project_id}/datasets",
            files={"file": ("sales.csv", b"region,amount\nNord,100\nSud,200\n", "text/csv")},
            headers=self.headers,
        ).json()
        self.dataset_id = upload["dataset_id"]
        self.version_id = upload["version_id"]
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
        ev_res = self.client.post(
            f"{self.base}/claims",
            json={
                "statement": "La région Sud totalise 200.",
                "source_cell_id": cell["cell_id"],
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
