from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from backend.api.app import create_app
from backend.security.auth import TokenIdentityProvider


class NotebookCellsTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "test.db"
        local_token = "test-local-session-token-000000000000000000000000"
        identity = TokenIdentityProvider({local_token: "local-owner"}, {"http://testserver"})
        self.app = create_app(db_path=self.db_path, identity=identity)
        self.client = TestClient(self.app)
        self.headers = {"Authorization": f"Bearer {local_token}"}
        proj = self.client.post("/api/projects", json={"name": "Projet Test"}, headers=self.headers).json()
        self.project_id = proj["project_id"]
        csv_bytes = b"type,duration,rating\nMovie,90,PG-13\nTV Show,2,TV-MA\n"
        upload = self.client.post(
            f"/api/projects/{self.project_id}/datasets",
            content=csv_bytes,
            headers={**self.headers, "X-File-Name": "netflix.csv", "Content-Type": "text/csv"},
        ).json()
        self.dataset_id = upload["ref"]["dataset_id"]
        self.version_id = upload["ref"]["version_id"]
        self.base = f"/api/projects/{self.project_id}/datasets/{self.dataset_id}/versions/{self.version_id}/cells"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_crud_and_revisions(self) -> None:
        create_res = self.client.post(
            self.base,
            json={
                "cell_type": "python",
                "title": "Répartition par type",
                "source": "df['type'].value_counts()",
                "input_fingerprint": "fp-1",
                "summary": "Cellule initiale",
            },
            headers=self.headers,
        )
        self.assertEqual(create_res.status_code, 200)
        cell = create_res.json()["cell"]
        cell_id = cell["cell_id"]
        self.assertEqual(cell["cell_type"], "python")
        self.assertEqual(cell["position"], 0)

        # Second cell (sql) gets position 1
        sql_res = self.client.post(
            self.base,
            json={"cell_type": "sql", "title": "Top ratings", "source": "SELECT rating, COUNT(*) FROM data GROUP BY rating"},
            headers=self.headers,
        )
        self.assertEqual(sql_res.status_code, 200)
        self.assertEqual(sql_res.json()["cell"]["position"], 1)

        # Updating source creates revision #2
        upd = self.client.patch(
            f"{self.base}/{cell_id}",
            json={
                "source": "sns.countplot(data=df, x='type')",
                "input_fingerprint": "fp-2",
                "summary": "Passage en Seaborn",
            },
            headers=self.headers,
        )
        self.assertEqual(upd.status_code, 200)
        revs = self.client.get(f"{self.base}/{cell_id}/revisions", headers=self.headers).json()["revisions"]
        self.assertEqual(len(revs), 2)
        self.assertEqual(revs[0]["revision_number"], 2)
        self.assertEqual(revs[0]["input_fingerprint"], "fp-2")
        self.assertEqual(revs[1]["revision_number"], 1)

        # Listing returns cells ordered by position
        listed = self.client.get(self.base, headers=self.headers).json()["cells"]
        self.assertEqual(len(listed), 2)
        self.assertEqual([c["position"] for c in listed], [0, 1])

        # Deleting cascades revisions and removes cell
        del_res = self.client.delete(f"{self.base}/{cell_id}", headers=self.headers)
        self.assertEqual(del_res.status_code, 200)
        self.assertTrue(del_res.json()["deleted"])
        self.assertEqual(len(self.client.get(self.base, headers=self.headers).json()["cells"]), 1)

    def test_access_control(self) -> None:
        other = self.client.post("/api/auth/register", json={
            "email": "other@example.com",
            "password": "StrongPassword123!",
            "display_name": "Other User",
        }).json()
        other_headers = {"Authorization": f"Bearer {other['token']}"}
        res = self.client.get(self.base, headers=other_headers)
        self.assertEqual(res.status_code, 403)


if __name__ == "__main__":
    unittest.main()
