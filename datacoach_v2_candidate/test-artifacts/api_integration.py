from pathlib import Path
import sys
import os
import json
root = Path(__file__).resolve().parents[1]
artifacts = root / "test-artifacts"
sys.path.insert(0, str(root))
token = "test-token-for-local-api-0123456789-abcdef"
os.environ["DATACOACH_ACCESS_TOKENS_JSON"] = json.dumps([{"token": token, "user_id": "tester"}])
os.environ["DATACOACH_ALLOWED_ORIGINS"] = "http://testserver"
os.environ["DATACOACH_DATABASE_PATH"] = str(artifacts / "app-default-test.sqlite3")
from fastapi.testclient import TestClient
from backend.agent.model_gateway import ModelTurn
from backend.api.app import create_app
from backend.data.inspector import DatasetInspector
from backend.security.auth import TokenIdentityProvider
from backend.storage.sqlite_store import SQLiteStore

class CountingInspector:
    def __init__(self, store):
        self.inner = DatasetInspector(store)
        self.calls = 0
    async def inspect(self, request):
        self.calls += 1
        return await self.inner.inspect(request)
    def import_file(self, *args, **kwargs):
        return self.inner.import_file(*args, **kwargs)
    def csv_content(self, *args, **kwargs):
        return self.inner.csv_content(*args, **kwargs)

class FakeGemini:
    def complete(self, messages, tools=None):
        return ModelTurn("Réponse de test provenant de Gemini.", [], "gemini-3.5-flash-lite", {
            "prompt_tokens": 30, "completion_tokens": 12, "total_tokens": 42})


db = artifacts / "integration-test.sqlite3"
if db.exists(): db.unlink()
store = SQLiteStore(str(db))
identity = TokenIdentityProvider({token: "tester"}, {"http://testserver"})
inspector = CountingInspector(store)
app = create_app(store=store, identity=identity, inspector=inspector, gateway_factory=FakeGemini)
client = TestClient(app)
headers = {"Authorization": f"Bearer {token}"}
project = client.post("/api/projects", headers=headers, json={"name": "UI integration"})
assert project.status_code == 201, project.text
project_id = project.json()["project_id"]
csv = (artifacts / "ventes_test.csv").read_bytes()
upload = client.post(f"/api/projects/{project_id}/datasets", headers={**headers, "X-File-Name": "ventes_test.csv", "X-Header-Row": "1"}, content=csv)
assert upload.status_code == 201, upload.text
ref = upload.json()["ref"]
inspection = client.post("/api/agent/inspect", headers=headers, json={"ref": ref, "include_samples": False})
assert inspection.status_code == 200, inspection.text
payload = inspection.json()
assert payload["profile"]["Region"]["rows"] == 8
facets = client.get(f"/api/projects/{project_id}/datasets/{ref['dataset_id']}/versions/{ref['version_id']}/facets", headers=headers, params={"column": "Canal"})
assert facets.status_code == 200, facets.text
assert {item["value"] for item in facets.json()["values"]} == {"Web", "Magasin", "Partenaire", "Autre"}
assert client.get(f"/api/projects/{project_id}/datasets/{ref['dataset_id']}/versions/{ref['version_id']}/content", headers=headers).status_code == 200
assert inspector.calls == 1, inspector.calls
client.cookies.set("datacoach_session", token)
query = f"project_id={ref['project_id']}&dataset_id={ref['dataset_id']}&version_id={ref['version_id']}"
with client.websocket_connect(f"/api/agent/workspace?{query}", headers={"origin": "http://testserver"}):
    first = client.post("/api/agent/chat", headers=headers, json={"ref": ref, "question": "Présente une première lecture."})
    second = client.post("/api/agent/chat", headers=headers, json={"ref": ref, "question": "Compare les régions."})
    assert first.status_code == second.status_code == 200, (first.text, second.text)
    assert first.json()["models_used"] == ["gemini-3.5-flash-lite"]
    assert second.json()["answer"] == "Réponse de test provenant de Gemini."
    assert inspector.calls == 1, f"Dataset rescanned {inspector.calls} times for profile+2 chat turns"
report = {"project": project_id, "rows": payload["profile"]["Region"]["rows"], "columns": [column["name"] for column in payload["schema"]], "canal_facets": len(facets.json()["values"]), "model_label": first.json()["models_used"][0], "inspection_calls_across_2_chat_turns": inspector.calls, "status": "PASS"}
(artifacts / "integration-report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps(report, ensure_ascii=False))
