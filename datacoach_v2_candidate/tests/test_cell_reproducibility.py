from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from backend.api.app import create_app
from backend.security.auth import TokenIdentityProvider


class CellReproducibilityTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "test.db"
        local_token = "test-local-session-token-000000000000000000000000"
        identity = TokenIdentityProvider({local_token: "local-owner"}, {"http://testserver"})
        self.app = create_app(db_path=self.db_path, identity=identity)
        self.client = TestClient(self.app)
        self.headers = {"Authorization": f"Bearer {local_token}"}
        proj = self.client.post("/api/projects", json={"name": "Projet Repro"}, headers=self.headers).json()
        self.project_id = proj["project_id"]
        upload = self.client.post(
            f"/api/projects/{self.project_id}/datasets",
            content=b"region,amount\nNord,100\nSud,200\n",
            headers={**self.headers, "X-File-Name": "sales.csv", "Content-Type": "text/csv"},
        ).json()
        self.dataset_id = upload["ref"]["dataset_id"]
        self.version_id = upload["ref"]["version_id"]
        self.base = f"/api/projects/{self.project_id}/datasets/{self.dataset_id}/versions/{self.version_id}/cells"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _create_cell(self, title: str, cell_type: str = "python", source: str = "x = 1") -> str:
        res = self.client.post(
            self.base,
            json={"cell_type": cell_type, "title": title, "source": source},
            headers=self.headers,
        )
        self.assertEqual(res.status_code, 200)
        return res.json()["cell"]["cell_id"]

    def test_topological_order_and_cycle_rejection(self) -> None:
        c_a = self._create_cell("Chargement & filtre", "sql", "SELECT * FROM data")
        c_b = self._create_cell("Agrégation", "python", "df.groupby('region')['amount'].sum()")
        c_c = self._create_cell("Graphique final", "result", "sns.barplot(...)")

        # Link A -> B and B -> C
        r1 = self.client.post(
            f"{self.base}/dependencies",
            json={"upstream_cell_id": c_a, "downstream_cell_id": c_b, "link_kind": "data"},
            headers=self.headers,
        )
        r2 = self.client.post(
            f"{self.base}/dependencies",
            json={"upstream_cell_id": c_b, "downstream_cell_id": c_c, "link_kind": "chart"},
            headers=self.headers,
        )
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(r2.status_code, 200)

        # Reject self-link
        self_link = self.client.post(
            f"{self.base}/dependencies",
            json={"upstream_cell_id": c_a, "downstream_cell_id": c_a},
            headers=self.headers,
        )
        self.assertEqual(self_link.status_code, 400)

        # Reject cycle C -> A
        cycle = self.client.post(
            f"{self.base}/dependencies",
            json={"upstream_cell_id": c_c, "downstream_cell_id": c_a},
            headers=self.headers,
        )
        self.assertEqual(cycle.status_code, 400)

        # Full reproducibility plan
        plan = self.client.get(f"{self.base}/reproducibility-plan", headers=self.headers).json()
        self.assertEqual(plan["execution_order"], [c_a, c_b, c_c])

        # Partial re-run plan from B
        partial = self.client.get(
            f"{self.base}/reproducibility-plan",
            params={"start_cell_id": c_b},
            headers=self.headers,
        ).json()
        self.assertEqual(partial["execution_order"], [c_b, c_c])

        # Removing link updates dependencies list
        del_res = self.client.request(
            "DELETE",
            f"{self.base}/dependencies",
            json={"upstream_cell_id": c_b, "downstream_cell_id": c_c},
            headers=self.headers,
        )
        self.assertEqual(del_res.status_code, 200)
        deps = self.client.get(f"{self.base}/dependencies", headers=self.headers).json()["dependencies"]
        self.assertEqual(len(deps), 1)


if __name__ == "__main__":
    unittest.main()
