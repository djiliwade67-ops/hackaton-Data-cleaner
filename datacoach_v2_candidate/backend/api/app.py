"""API du parcours projets, import CSV et inspection des datasets."""

import os
from pathlib import Path
from uuid import uuid4

from fastapi import Depends, FastAPI, HTTPException, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

from ..data.contracts import DatasetRef, InspectRequest
from ..data.inspector import DatasetInspector
from ..data.contracts import PreparationAction
from ..data.preparation import DatasetPreparer
from ..agent.capabilities import CapabilitySet
from ..agent.memory import AnalyticMemory
from ..agent.model_gateway import GatewayConfig, ModelGatewayError, ProviderGateway
from ..agent.orchestrator import Orchestrator
from ..execution.browser_protocol import BrowserExecutionBroker, ExecutionSubmission
from ..security.auth import IdentityProvider, TokenIdentityProvider
from ..storage.sqlite_store import SQLiteStore


class ProjectInput(BaseModel):
    name: str = Field(min_length=1, max_length=120)

    @field_validator("name")
    @classmethod
    def non_empty_name(cls, value):
        if not value.strip():
            raise ValueError("Le nom du projet ne peut pas être vide.")
        return value.strip()


class PreparationInput(BaseModel):
    actions: list[PreparationAction] = Field(min_length=1, max_length=20)


class AgentChatInput(BaseModel):
    ref: DatasetRef
    question: str = Field(min_length=1, max_length=6000)

    @field_validator("question")
    @classmethod
    def non_empty_question(cls, value):
        value = value.strip()
        if not value:
            raise ValueError("Écris une question avant d’envoyer.")
        return value


def create_app(*, store=None, identity: IdentityProvider | None = None,
               inspector: DatasetInspector | None = None, gateway_factory=None):
    app = FastAPI(title="DataCoach V2", version="2.0")
    root = Path(__file__).resolve().parents[2]
    store = store or SQLiteStore(os.getenv("DATACOACH_DATABASE_PATH", str(root / "data" / "datacoach-local.sqlite3")))
    identity = identity or TokenIdentityProvider.from_env()
    inspector = inspector or DatasetInspector(store)
    preparer = DatasetPreparer(store)
    bearer = HTTPBearer(auto_error=False)
    connections = {}
    connection_lock = __import__("asyncio").Lock()

    def current_user(request: Request, credentials: HTTPAuthorizationCredentials | None = Depends(bearer)):
        user_id = identity.authenticate(request)
        if not user_id:
            raise HTTPException(status_code=401, detail="Authentification requise.",
                                headers={"WWW-Authenticate": "Bearer"})
        return user_id

    def require_project(user_id: str, project_id: str, write: bool = False):
        projects = store.list_projects(user_id)
        member = next((row for row in projects if row["project_id"] == project_id), None)
        if member is None:
            raise HTTPException(status_code=403, detail="Accès au projet refusé.")
        if write and member["role"] == "viewer":
            raise HTTPException(status_code=403, detail="Droits d’écriture requis.")

    @app.get("/", include_in_schema=False)
    def root_redirect():
        return RedirectResponse("/workspace")

    @app.get("/workspace", include_in_schema=False)
    def workspace():
        page = root / "frontend" / "workspace" / "index.html"
        if not page.is_file():
            raise HTTPException(status_code=404, detail="Workspace absent.")
        return FileResponse(page)

    vendor = root / "frontend" / "vendor"
    if vendor.is_dir():
        app.mount("/vendor", StaticFiles(directory=vendor), name="vendor")
    frontend = root / "frontend"
    if frontend.is_dir():
        app.mount("/frontend", StaticFiles(directory=frontend), name="frontend")

    @app.get("/api/projects")
    def list_projects(user_id: str = Depends(current_user)):
        return {"projects": store.list_projects(user_id)}

    @app.post("/api/projects", status_code=201)
    def create_project(payload: ProjectInput, user_id: str = Depends(current_user)):
        project_id = uuid4().hex
        store.create_project(project_id, user_id, payload.name.strip())
        return {"project_id": project_id, "name": payload.name.strip()}

    @app.get("/api/projects/{project_id}/datasets")
    def list_datasets(project_id: str, user_id: str = Depends(current_user)):
        require_project(user_id, project_id)
        return {"datasets": store.list_datasets(project_id)}

    @app.post("/api/projects/{project_id}/datasets/preview")
    async def preview_dataset(project_id: str, request: Request,
                              user_id: str = Depends(current_user)):
        require_project(user_id, project_id)
        name = request.headers.get("x-file-name", "").strip()
        if not name:
            raise HTTPException(status_code=400, detail="Nom de fichier manquant.")
        length = request.headers.get("content-length")
        if length and (not length.isdigit() or int(length) > 50 * 1024 * 1024):
            raise HTTPException(status_code=413, detail="Le fichier dépasse la limite de 50 Mo.")
        chunks = []
        received = 0
        async for chunk in request.stream():
            received += len(chunk)
            if received > 50 * 1024 * 1024:
                raise HTTPException(status_code=413, detail="Le fichier dépasse la limite de 50 Mo.")
            chunks.append(chunk)
        try:
            return {"sheets": inspector.preview_sheets(name, b"".join(chunks))}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/projects/{project_id}/datasets", status_code=201,
              openapi_extra={"requestBody": {"required": True, "content": {
                  "text/csv": {"schema": {"type": "string"}},
                  "text/tab-separated-values": {"schema": {"type": "string"}},
                  "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": {
                      "schema": {"type": "string", "format": "binary"}},
                  "application/vnd.ms-excel": {
                      "schema": {"type": "string", "format": "binary"}}
              }}})
    async def import_dataset(project_id: str, request: Request,
                             user_id: str = Depends(current_user)):
        require_project(user_id, project_id, write=True)
        name = request.headers.get("x-file-name", "").strip()
        if not name:
            raise HTTPException(status_code=400, detail="Nom de fichier manquant.")
        length = request.headers.get("content-length")
        if length and (not length.isdigit() or int(length) > 50 * 1024 * 1024):
            raise HTTPException(status_code=413, detail="Le fichier dépasse la limite de 50 Mo.")
        chunks = []
        received = 0
        async for chunk in request.stream():
            received += len(chunk)
            if received > 50 * 1024 * 1024:
                raise HTTPException(status_code=413, detail="Le fichier dépasse la limite de 50 Mo.")
            chunks.append(chunk)
        raw = b"".join(chunks)
        try:
            result = inspector.import_file(project_id, name, raw,
                                           sheet_name=request.headers.get("x-sheet-name"),
                                           header_row=int(request.headers.get("x-header-row", "1")))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return result

    @app.post("/api/agent/inspect")
    async def inspect_dataset(payload: InspectRequest, user_id: str = Depends(current_user)):
        if not store.authorize(user_id, payload.ref):
            raise HTTPException(status_code=403, detail="Accès au dataset refusé.")
        try:
            return await inspector.inspect(payload)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Dataset/version introuvable.") from exc

    @app.get("/api/projects/{project_id}/datasets/{dataset_id}/versions/{version_id}/profile")
    async def get_profile(project_id: str, dataset_id: str, version_id: str,
                          user_id: str = Depends(current_user)):
        ref = DatasetRef(project_id=project_id, dataset_id=dataset_id, version_id=version_id)
        if not store.authorize(user_id, ref):
            raise HTTPException(status_code=403, detail="Accès au dataset refusé.")
        try:
            return await inspector.inspect(InspectRequest(ref=ref))
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Dataset/version introuvable.") from exc

    @app.post("/api/projects/{project_id}/datasets/{dataset_id}/versions/{version_id}/prepare",
              status_code=201)
    def prepare_dataset(project_id: str, dataset_id: str, version_id: str,
                        payload: PreparationInput,
                        user_id: str = Depends(current_user)):
        ref = DatasetRef(project_id=project_id, dataset_id=dataset_id, version_id=version_id)
        if not store.authorize(user_id, ref, write=True):
            raise HTTPException(status_code=403, detail="Droits d’écriture sur le dataset requis.")
        try:
            return preparer.prepare(ref, payload.actions, actor_id=user_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Dataset/version introuvable.") from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/projects/{project_id}/datasets/{dataset_id}/versions/{version_id}/content")
    def dataset_content(project_id: str, dataset_id: str, version_id: str,
                        user_id: str = Depends(current_user)):
        ref = DatasetRef(project_id=project_id, dataset_id=dataset_id, version_id=version_id)
        if not store.authorize(user_id, ref):
            raise HTTPException(status_code=403, detail="Accès au dataset refusé.")
        try:
            content = inspector.csv_content(ref)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Dataset/version introuvable.") from exc
        return Response(content=content, media_type="text/csv; charset=utf-8",
                        headers={"Cache-Control": "private, no-store"})

    @app.get("/api/projects/{project_id}/datasets/{dataset_id}/versions/{version_id}/source")
    def dataset_source(project_id: str, dataset_id: str, version_id: str,
                       user_id: str = Depends(current_user)):
        ref = DatasetRef(project_id=project_id, dataset_id=dataset_id, version_id=version_id)
        if not store.authorize(user_id, ref):
            raise HTTPException(status_code=403, detail="Accès au dataset refusé.")
        try:
            source = store.get_dataset(ref)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Dataset/version introuvable.") from exc
        return Response(content=source["original_content"], media_type="application/octet-stream",
                        headers={"Cache-Control": "private, no-store"})

    @app.post("/api/session/websocket")
    def create_websocket_session(request: Request, user_id: str = Depends(current_user)):
        scheme, _, token = request.headers.get("authorization", "").partition(" ")
        if scheme.casefold() != "bearer" or not token:
            raise HTTPException(status_code=401, detail="Authentification requise.")
        response = Response(content='{"ready":true}', media_type="application/json")
        response.set_cookie("datacoach_session", token.strip(), httponly=True,
                            secure=os.getenv("DATACOACH_COOKIE_SECURE", "true").casefold() == "true",
                            samesite="strict", max_age=900, path="/")
        return response

    @app.websocket("/api/agent/workspace")
    async def agent_workspace(websocket: WebSocket):
        user_id = identity.authenticate_ws(websocket)
        try:
            ref = DatasetRef(project_id=websocket.query_params.get("project_id", ""),
                             dataset_id=websocket.query_params.get("dataset_id", ""),
                             version_id=websocket.query_params.get("version_id", ""))
        except Exception:
            await websocket.close(code=4400, reason="Référence de dataset invalide.")
            return
        if not user_id:
            await websocket.close(code=4401, reason="Session WebSocket invalide.")
            return
        if not store.authorize(user_id, ref):
            await websocket.close(code=4403, reason="Accès au dataset refusé.")
            return
        await websocket.accept()
        key = (user_id, ref.project_id, ref.dataset_id, ref.version_id)

        async def publish(task):
            await websocket.send_json({"type": "execution.requested", "task": task})

        connection = {"socket": websocket, "broker": BrowserExecutionBroker(publish)}
        async with connection_lock:
            previous = connections.get(key)
            connections[key] = connection
        if previous:
            try:
                await previous["socket"].close(code=4001, reason="Nouvelle session de workspace.")
            except Exception:
                pass
        try:
            while True:
                message = await websocket.receive_json()
                if not isinstance(message, dict) or message.get("type") != "execution.completed":
                    await websocket.send_json({"type": "error", "message": "Message WebSocket non pris en charge."})
                    continue
                try:
                    submission = ExecutionSubmission.model_validate({
                        "operation_id": message.get("operation_id", ""),
                        "result": message.get("result")})
                    accepted = await connection["broker"].submit(submission)
                    await websocket.send_json({"type": "execution.accepted", **accepted})
                except (ValueError, KeyError) as exc:
                    await websocket.send_json({"type": "error", "message": str(exc)[:300]})
        except WebSocketDisconnect:
            pass
        finally:
            async with connection_lock:
                if connections.get(key) is connection:
                    connections.pop(key, None)

    @app.post("/api/agent/chat")
    async def agent_chat(payload: AgentChatInput, user_id: str = Depends(current_user)):
        ref = payload.ref
        if not store.authorize(user_id, ref):
            raise HTTPException(status_code=403, detail="Accès au dataset refusé.")
        key = (user_id, ref.project_id, ref.dataset_id, ref.version_id)
        async with connection_lock:
            connection = connections.get(key)
        if connection is None:
            raise HTTPException(status_code=503, detail="Workspace navigateur déconnecté; recharge la page puis réessaie.")
        try:
            gateway = (gateway_factory() if gateway_factory else
                       ProviderGateway(GatewayConfig.from_env()))
        except ModelGatewayError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        try:
            inspection = await inspector.inspect(InspectRequest(ref=ref))
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Dataset/version introuvable.") from exc
        memory = store.load(ref.project_id, ref.dataset_id)
        if memory is None or memory.version_id != ref.version_id:
            memory = AnalyticMemory(project_id=ref.project_id, dataset_id=ref.dataset_id,
                                    version_id=ref.version_id)
        memory.semantic_map = inspection.get("semantic_map", {})

        async def execute(request):
            return await connection["broker"].execute(request)

        capabilities = CapabilitySet(ref, inspector.inspect, execute)
        response = await Orchestrator(gateway, capabilities, memory).run(
            payload.question, inspection)
        store.save(memory)
        for operation in response.operations:
            store.save_operation(user_id, operation)
        return {"answer": response.answer, "status": response.status,
                "evidence": response.evidence, "operations": response.operations,
                "warnings": response.warnings, "model_usage": response.model_usage,
                "models_used": response.models_used}

    app.state.store = store
    app.state.identity = identity
    app.state.inspector = inspector
    app.state.preparer = preparer
    app.state.connections = connections
    return app


app = create_app()
