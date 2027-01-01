from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from backend.api.app import create_app
from backend.security.auth import TokenIdentityProvider


class ReportDraftTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "test.db"
        local_token = "test-local-session-token-000000000000000000000000"
        identity = TokenIdentityProvider({local_token: "local-owner"}, {"http://testserver"})
        self.app = create_app(db_path=self.db_path, identity=identity)
        self.client = TestClient(self.app)
        self.headers = {"Authorization": f"Bearer {local_token}"}
        proj = self.client.post("/api/projects", json={"name": "Projet Rapport"}, headers=self.headers).json()
        self.project_id = proj["project_id"]
        upload = self.client.post(
            f"/api/projects/{self.project_id}/datasets",
            content=b"type,duration\nMovie,90\nTV Show,2\n",
            headers={**self.headers, "X-File-Name": "netflix.csv", "Content-Type": "text/csv"},
        ).json()
        self.dataset_id = upload["ref"]["dataset_id"]
        self.version_id = upload["ref"]["version_id"]
        self.base = f"/api/projects/{self.project_id}/datasets/{self.dataset_id}/versions/{self.version_id}"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_report_draft_json_and_markdown(self) -> None:
        c1 = self.client.post(
            f"{self.base}/cells",
            json={"cell_type": "text", "title": "Contexte", "source": "Analyse exploratoire du catalogue."},
            headers=self.headers,
        ).json()["cell"]["cell_id"]
        c2 = self.client.post(
            f"{self.base}/cells",
            json={"cell_type": "python", "title": "Calcul", "source": "len(df)"},
            headers=self.headers,
        ).json()["cell"]["cell_id"]
        self.client.post(
            f"{self.base}/cells/dependencies",
            json={"upstream_cell_id": c1, "downstream_cell_id": c2, "link_kind": "data"},
            headers=self.headers,
        )
        claim = self.client.post(
            f"{self.base}/claims",
            json={"statement": "Le rapport reprend les conclusions enregistrées.",
                  "source_cell_id": c1, "status": "needs_review"},
            headers=self.headers,
        )
        self.assertEqual(claim.status_code, 200)

        res = self.client.get(f"{self.base}/report-draft", headers=self.headers)
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["reproducibility"]["execution_order"], [c1, c2])
        self.assertEqual(len(data["sections"]), 2)
        self.assertFalse(data["empty"])
        self.assertEqual(len(data["claims"]), 1)
        self.assertIn("Analyse exploratoire du catalogue.", data["markdown"])
        self.assertIn("Le rapport reprend les conclusions enregistrées.", data["markdown"])

        md_res = self.client.get(f"{self.base}/report-draft", params={"format": "markdown"}, headers=self.headers)
        self.assertEqual(md_res.status_code, 200)
        self.assertIn("text/markdown", md_res.headers["content-type"])
        self.assertIn("## 1. Contexte", md_res.text)
        self.assertIn("## 2. Calcul", md_res.text)
        self.assertIn("Conclusions vérifiables", md_res.text)

    def test_empty_report_explains_how_to_add_content(self) -> None:
        response = self.client.get(f"{self.base}/report-draft", headers=self.headers)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data["empty"])
        self.assertEqual(data["sections"], [])
        self.assertEqual(data["claims"], [])
        self.assertIn("Ajoutez une cellule", data["markdown"])

    def test_report_draft_forbidden_for_other_user(self) -> None:
        other = self.client.post("/api/auth/register", json={
            "email": "viewer2@example.com",
            "password": "StrongPassword123!",
            "display_name": "Viewer 2",
        }).json()
        res = self.client.get(
            f"{self.base}/report-draft",
            headers={"Authorization": f"Bearer {other['token']}"},
        )
        self.assertEqual(res.status_code, 403)


if __name__ == "__main__":
    unittest.main()
