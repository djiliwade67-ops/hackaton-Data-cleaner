"""API du parcours projets, import CSV et inspection des datasets."""

import ipaddress
import csv
import io
import os
from pathlib import Path
from uuid import uuid4

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response, WebSocket, WebSocketDisconnect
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
from ..agent.model_gateway import GatewayConfig, ModelGatewayError, PROVIDERS, ProviderGateway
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
    thread_id: str | None = Field(default=None, max_length=64)

    @field_validator("question")
    @classmethod
    def non_empty_question(cls, value):
        value = value.strip()
        if not value:
            raise ValueError("Écris une question avant d’envoyer.")
        return value


class DatasetRenameInput(BaseModel):
    name: str = Field(min_length=1, max_length=200)

    @field_validator("name")
    @classmethod
    def non_empty_name(cls, value):
        value = value.strip()
        if not value:
            raise ValueError("Le nom du dataset ne peut pas être vide.")
        return value


class SemanticOverrideInput(BaseModel):
    column_name: str = Field(min_length=1, max_length=200)
    role: str | None = Field(default=None, max_length=80)
    unit: str = Field(default="", max_length=60)
    description: str = Field(default="", max_length=400)
    confirmed: bool = True


class ThreadInput(BaseModel):
    title: str = Field(default="Nouvelle conversation", max_length=120)

    @field_validator("title")
    @classmethod
    def clean_title(cls, value):
        return (value or "Nouvelle conversation").strip() or "Nouvelle conversation"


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
    inspections = {}
    inspection_lock = __import__("asyncio").Lock()

    async def cached_inspection(payload: InspectRequest, user_id: str):
        ref = payload.ref
        key = (user_id, ref.project_id, ref.dataset_id, ref.version_id,
               payload.include_samples, payload.sample_limit)
        async with inspection_lock:
            value = inspections.get(key)
            if value is None:
                value = await inspector.inspect(payload)
                inspections[key] = value
                while len(inspections) > 128:
                    inspections.pop(next(iter(inspections)))
        overrides = store.list_semantic_overrides(ref.project_id, ref.dataset_id, ref.version_id)
        if not overrides:
            return value
        merged = {**value}
        semantic = {k: dict(v) if isinstance(v, dict) else v for k, v in (value.get("semantic_map") or {}).items()}
        for col_name, ov in overrides.items():
            entry = dict(semantic.get(col_name) or {})
            if ov.get("role"):
                entry["role"] = ov["role"]
            if ov.get("unit"):
                entry["unit"] = ov["unit"]
            if ov.get("description"):
                entry["description"] = ov["description"]
            entry["confirmed"] = bool(ov.get("confirmed", True))
            if entry["confirmed"]:
                entry["confidence"] = 1.0
                entry["reason"] = ov.get("description") or entry.get("reason") or "Validé par l’utilisateur."
            semantic[col_name] = entry
        merged["semantic_map"] = semantic
        return merged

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

    @app.post("/api/session/local", include_in_schema=False)
    def create_local_session(request: Request):
        if os.getenv("DATACOACH_LOCAL_AUTH", "false").casefold() != "true":
            raise HTTPException(status_code=404, detail="Session locale indisponible.")
        peer = request.client.host if request.client else ""
        try:
            is_loopback = ipaddress.ip_address(peer).is_loopback
        except ValueError:
            is_loopback = False
        if not is_loopback:
            raise HTTPException(status_code=403, detail="Session locale réservée à cet ordinateur.")
        origin = request.headers.get("origin", "")
        if origin and origin not in getattr(identity, "allowed_origins", set()):
            raise HTTPException(status_code=403, detail="Origine de session refusée.")
        token = os.getenv("DATACOACH_LOCAL_TOKEN", "")
        if not isinstance(identity, TokenIdentityProvider) \
                or identity.authenticate_token(token) != "local-owner":
            raise HTTPException(status_code=503, detail="La session locale n’est pas configurée.")
        response = Response(content='{"ready":true}', media_type="application/json")
        response.set_cookie("datacoach_session", token, httponly=True,
                            secure=os.getenv("DATACOACH_COOKIE_SECURE", "true").casefold() == "true",
                            samesite="strict", max_age=86400, path="/")
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.post("/api/session/logout", include_in_schema=False)
    def logout_session():
        response = Response(content='{"ready":true}', media_type="application/json")
        response.delete_cookie("datacoach_session", path="/", samesite="strict")
        response.headers["Cache-Control"] = "no-store"
        return response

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

    @app.patch("/api/projects/{project_id}")
    def rename_project(project_id: str, payload: ProjectInput, user_id: str = Depends(current_user)):
        require_project(user_id, project_id, write=True)
        name = payload.name.strip()
        if not store.rename_project(project_id, name):
            raise HTTPException(status_code=404, detail="Projet introuvable.")
        return {"project_id": project_id, "name": name}

    @app.delete("/api/projects/{project_id}")
    def delete_project(project_id: str, user_id: str = Depends(current_user)):
        projects = store.list_projects(user_id)
        member = next((row for row in projects if row["project_id"] == project_id), None)
        if member is None:
            raise HTTPException(status_code=403, detail="Accès au projet refusé.")
        if member["role"] != "owner":
            raise HTTPException(status_code=403, detail="Seul le propriétaire peut supprimer le projet.")
        if not store.delete_project(project_id):
            raise HTTPException(status_code=404, detail="Projet introuvable.")
        keys = [key for key in inspections if key[1] == project_id]
        for key in keys:
            inspections.pop(key, None)
        return {"deleted": True, "project_id": project_id}

    @app.get("/api/config/status")
    def config_status(user_id: str = Depends(current_user)):
        provider = os.getenv("DATACOACH_PROVIDER", "").strip().lower()
        model = os.getenv("DATACOACH_MODEL", "").strip()
        fallback = os.getenv("DATACOACH_FALLBACK_MODEL", "").strip()
        provider_info = PROVIDERS.get(provider)
        key_name = provider_info[1] if provider_info else None
        provider_configured = bool(provider and model and (key_name is None or os.getenv(key_name, "").strip()))
        return {
            "provider": provider or "non configuré",
            "model": model or "",
            "fallback_model": fallback or "",
            "provider_configured": provider_configured,
            "fallback_configured": bool(fallback and provider_configured),
            "local_auth": os.getenv("DATACOACH_LOCAL_AUTH", "false").casefold() == "true",
            "max_upload_mb": 50,
            "supported_formats": ["CSV", "TSV", "XLSX", "XLS", "JSON", "PDF"],
            "user_id": user_id,
        }

    @app.get("/api/projects/{project_id}/datasets")
    def list_datasets(project_id: str, user_id: str = Depends(current_user)):
        require_project(user_id, project_id)
        return {"datasets": store.list_datasets(project_id)}

    @app.get("/api/projects/{project_id}/datasets/check-duplicate")
    def check_duplicate_dataset(project_id: str,
                                sha256: str = Query(min_length=8, max_length=128),
                                user_id: str = Depends(current_user)):
        require_project(user_id, project_id)
        existing = store.find_dataset_by_sha256(project_id, sha256)
        return {"duplicate": existing is not None, "existing": existing}

    @app.patch("/api/projects/{project_id}/datasets/{dataset_id}/versions/{version_id}")
    def rename_dataset(project_id: str, dataset_id: str, version_id: str,
                       payload: DatasetRenameInput, user_id: str = Depends(current_user)):
        ref = DatasetRef(project_id=project_id, dataset_id=dataset_id, version_id=version_id)
        if not store.authorize(user_id, ref, write=True):
            raise HTTPException(status_code=403, detail="Droits d’écriture sur le dataset requis.")
        count = store.rename_dataset(project_id, dataset_id, payload.name)
        if not count:
            raise HTTPException(status_code=404, detail="Dataset introuvable.")
        return {"project_id": project_id, "dataset_id": dataset_id,
                "version_id": version_id, "name": payload.name, "updated_versions": count}

    @app.delete("/api/projects/{project_id}/datasets/{dataset_id}/versions/{version_id}")
    def delete_dataset_version(project_id: str, dataset_id: str, version_id: str,
                               user_id: str = Depends(current_user)):
        ref = DatasetRef(project_id=project_id, dataset_id=dataset_id, version_id=version_id)
        if not store.authorize(user_id, ref, write=True):
            raise HTTPException(status_code=403, detail="Droits d’écriture sur le dataset requis.")
        deleted = store.delete_dataset_version(project_id, dataset_id, version_id)
        if not deleted:
            raise HTTPException(status_code=404, detail="Dataset/version introuvable.")
        keys = [k for k in inspections if k[1:4] == (project_id, dataset_id, version_id)]
        for k in keys:
            inspections.pop(k, None)
        return {"deleted": True, "project_id": project_id,
                "dataset_id": dataset_id, "version_id": version_id}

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
                  "application/json": {"schema": {"type": "string", "format": "binary"}},
                  "application/pdf": {"schema": {"type": "string", "format": "binary"}},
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
            return await cached_inspection(payload, user_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Dataset/version introuvable.") from exc

    @app.get("/api/projects/{project_id}/datasets/{dataset_id}/versions/{version_id}/profile")
    async def get_profile(project_id: str, dataset_id: str, version_id: str,
                          user_id: str = Depends(current_user)):
        ref = DatasetRef(project_id=project_id, dataset_id=dataset_id, version_id=version_id)
        if not store.authorize(user_id, ref):
            raise HTTPException(status_code=403, detail="Accès au dataset refusé.")
        try:
            return await cached_inspection(InspectRequest(ref=ref), user_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Dataset/version introuvable.") from exc

    @app.get("/api/projects/{project_id}/datasets/{dataset_id}/versions/{version_id}/compare")
    async def compare_dataset_versions(project_id: str, dataset_id: str, version_id: str,
                                       base_version_id: str | None = Query(default=None, max_length=64),
                                       user_id: str = Depends(current_user)):
        ref = DatasetRef(project_id=project_id, dataset_id=dataset_id, version_id=version_id)
        if not store.authorize(user_id, ref):
            raise HTTPException(status_code=403, detail="Accès au dataset refusé.")
        try:
            current_ds = store.get_dataset(ref)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Dataset/version introuvable.") from exc
        target_base_id = (base_version_id or current_ds.get("parent_version_id") or "").strip()
        if not target_base_id:
            return {"comparable": False, "reason": "Version source sans version parente."}
        base_ref = DatasetRef(project_id=project_id, dataset_id=dataset_id, version_id=target_base_id)
        try:
            base_ds = store.get_dataset(base_ref)
        except KeyError:
            return {"comparable": False, "reason": "Version parente introuvable ou supprimée."}

        base_insp = await cached_inspection(InspectRequest(ref=base_ref), user_id)
        curr_insp = await cached_inspection(InspectRequest(ref=ref), user_id)

        def _stats(insp: dict):
            prof = insp.get("profile") or {}
            schema = insp.get("schema") or []
            rows = 0
            for item in prof.values():
                if isinstance(item, dict) and isinstance(item.get("rows"), (int, float)):
                    rows = int(item["rows"])
                    break
            if not rows and isinstance(prof.get("row_count"), (int, float)):
                rows = int(prof["row_count"])
            missing = sum(int(item.get("missing") or 0) for item in prof.values() if isinstance(item, dict))
            cells = rows * len(schema)
            completeness = round(max(0.0, (100.0 * (cells - missing)) / cells), 2) if cells else 100.0
            suspects = int(insp.get("suspect_count") or 0)
            return {"rows": rows, "cols": len(schema), "missing": missing,
                    "completeness": completeness, "suspects": suspects}

        b = _stats(base_insp)
        c = _stats(curr_insp)

        def _metric_diff(label: str, before: float, after: float, unit: str = ""):
            delta = round(after - before, 4)
            pct = round((delta / before) * 100.0, 2) if before else None
            return {"label": label, "before": before, "after": after,
                    "delta": delta, "pct": pct, "unit": unit}

        summary = [
            _metric_diff("Lignes", b["rows"], c["rows"]),
            _metric_diff("Cellules manquantes", b["missing"], c["missing"]),
            _metric_diff("Lignes signalées", b["suspects"], c["suspects"]),
            _metric_diff("Complétude", b["completeness"], c["completeness"], "%"),
        ]

        numeric_impacts = []
        base_prof = base_insp.get("profile") or {}
        curr_prof = curr_insp.get("profile") or {}
        curr_sem = curr_insp.get("semantic_map") or {}
        for col in curr_insp.get("schema") or []:
            if col.get("physical_type") not in {"integer", "number"}:
                continue
            name = col.get("name", "")
            bp = base_prof.get(name) or {}
            cp = curr_prof.get(name) or {}
            unit = (curr_sem.get(name) or {}).get("unit", "")
            if isinstance(bp.get("mean"), (int, float)) and isinstance(cp.get("mean"), (int, float)):
                numeric_impacts.append(_metric_diff(f"Moyenne · {name}", round(bp["mean"], 2), round(cp["mean"], 2), unit))
            if isinstance(bp.get("sum"), (int, float)) and isinstance(cp.get("sum"), (int, float)):
                numeric_impacts.append(_metric_diff(f"Somme · {name}", round(bp["sum"], 2), round(cp["sum"], 2), unit))
            if len(numeric_impacts) >= 6:
                break

        return {
            "comparable": True,
            "base": {"version_id": base_ref.version_id, "name": base_ds.get("name"), "version_kind": base_ds.get("version_kind")},
            "current": {"version_id": ref.version_id, "name": current_ds.get("name"), "version_kind": current_ds.get("version_kind")},
            "operations": current_ds.get("operations") or [],
            "summary": summary,
            "numeric_impacts": numeric_impacts,
        }

    @app.get("/api/projects/{project_id}/datasets/{dataset_id}/versions/{version_id}/semantic")
    def get_semantic_overrides(project_id: str, dataset_id: str, version_id: str,
                               response: Response, user_id: str = Depends(current_user)):
        ref = DatasetRef(project_id=project_id, dataset_id=dataset_id, version_id=version_id)
        if not store.authorize(user_id, ref):
            raise HTTPException(status_code=403, detail="Accès au dataset refusé.")
        response.headers["Cache-Control"] = "private, no-store"
        return {"overrides": store.list_semantic_overrides(project_id, dataset_id, version_id)}

    @app.put("/api/projects/{project_id}/datasets/{dataset_id}/versions/{version_id}/semantic")
    def put_semantic_override(project_id: str, dataset_id: str, version_id: str,
                              payload: SemanticOverrideInput,
                              user_id: str = Depends(current_user)):
        ref = DatasetRef(project_id=project_id, dataset_id=dataset_id, version_id=version_id)
        if not store.authorize(user_id, ref, write=True):
            raise HTTPException(status_code=403, detail="Droits d’écriture sur le dataset requis.")
        try:
            store.get_dataset(ref)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Dataset/version introuvable.") from exc
        saved = store.save_semantic_override(
            project_id, dataset_id, version_id, payload.column_name,
            role=payload.role, unit=payload.unit,
            description=payload.description, confirmed=payload.confirmed,
        )
        return saved

    @app.get("/api/projects/{project_id}/datasets/{dataset_id}/versions/{version_id}/threads")
    def list_dataset_threads(project_id: str, dataset_id: str, version_id: str,
                             response: Response, user_id: str = Depends(current_user)):
        ref = DatasetRef(project_id=project_id, dataset_id=dataset_id, version_id=version_id)
        if not store.authorize(user_id, ref):
            raise HTTPException(status_code=403, detail="Accès au dataset refusé.")
        try:
            store.get_dataset(ref)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Dataset/version introuvable.") from exc
        response.headers["Cache-Control"] = "private, no-store"
        threads = store.ensure_migrated_thread(project_id, dataset_id, version_id)
        return {"threads": threads}

    @app.post("/api/projects/{project_id}/datasets/{dataset_id}/versions/{version_id}/threads", status_code=201)
    def create_dataset_thread(project_id: str, dataset_id: str, version_id: str,
                              payload: ThreadInput | None = None,
                              user_id: str = Depends(current_user)):
        ref = DatasetRef(project_id=project_id, dataset_id=dataset_id, version_id=version_id)
        if not store.authorize(user_id, ref, write=True):
            raise HTTPException(status_code=403, detail="Droits d’écriture sur le dataset requis.")
        try:
            store.get_dataset(ref)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Dataset/version introuvable.") from exc
        title = payload.title if payload else "Nouvelle conversation"
        return store.create_thread(uuid4().hex, project_id, dataset_id, version_id, title)

    @app.get("/api/projects/{project_id}/datasets/{dataset_id}/versions/{version_id}/threads/{thread_id}")
    def get_dataset_thread(project_id: str, dataset_id: str, version_id: str, thread_id: str,
                           response: Response, user_id: str = Depends(current_user)):
        ref = DatasetRef(project_id=project_id, dataset_id=dataset_id, version_id=version_id)
        if not store.authorize(user_id, ref):
            raise HTTPException(status_code=403, detail="Accès au dataset refusé.")
        thread = store.get_thread(thread_id)
        if not thread or (thread["project_id"], thread["dataset_id"], thread["version_id"]) != (
            project_id, dataset_id, version_id
        ):
            raise HTTPException(status_code=404, detail="Conversation introuvable.")
        response.headers["Cache-Control"] = "private, no-store"
        messages = store.list_thread_messages(thread_id)
        return {"thread": thread, "messages": messages}

    @app.patch("/api/projects/{project_id}/datasets/{dataset_id}/versions/{version_id}/threads/{thread_id}")
    def rename_dataset_thread(project_id: str, dataset_id: str, version_id: str, thread_id: str,
                              payload: ThreadInput, user_id: str = Depends(current_user)):
        ref = DatasetRef(project_id=project_id, dataset_id=dataset_id, version_id=version_id)
        if not store.authorize(user_id, ref, write=True):
            raise HTTPException(status_code=403, detail="Droits d’écriture sur le dataset requis.")
        thread = store.get_thread(thread_id)
        if not thread or (thread["project_id"], thread["dataset_id"], thread["version_id"]) != (
            project_id, dataset_id, version_id
        ):
            raise HTTPException(status_code=404, detail="Conversation introuvable.")
        store.rename_thread(thread_id, payload.title)
        return store.get_thread(thread_id)

    @app.delete("/api/projects/{project_id}/datasets/{dataset_id}/versions/{version_id}/threads/{thread_id}")
    def delete_dataset_thread(project_id: str, dataset_id: str, version_id: str, thread_id: str,
                              user_id: str = Depends(current_user)):
        ref = DatasetRef(project_id=project_id, dataset_id=dataset_id, version_id=version_id)
        if not store.authorize(user_id, ref, write=True):
            raise HTTPException(status_code=403, detail="Droits d’écriture sur le dataset requis.")
        thread = store.get_thread(thread_id)
        if not thread or (thread["project_id"], thread["dataset_id"], thread["version_id"]) != (
            project_id, dataset_id, version_id
        ):
            raise HTTPException(status_code=404, detail="Conversation introuvable.")
        store.delete_thread(thread_id)
        return {"deleted": True, "thread_id": thread_id}

    @app.get("/api/projects/{project_id}/datasets/{dataset_id}/versions/{version_id}/session")
    def get_dataset_session(project_id: str, dataset_id: str, version_id: str,
                            response: Response,
                            thread_id: str | None = Query(default=None, max_length=64),
                            user_id: str = Depends(current_user)):
        ref = DatasetRef(project_id=project_id, dataset_id=dataset_id, version_id=version_id)
        if not store.authorize(user_id, ref):
            raise HTTPException(status_code=403, detail="Accès au dataset refusé.")
        try:
            store.get_dataset(ref)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Dataset/version introuvable.") from exc
        response.headers["Cache-Control"] = "private, no-store"
        threads = store.ensure_migrated_thread(project_id, dataset_id, version_id)
        active_thread = None
        if thread_id:
            active_thread = next((t for t in threads if t["thread_id"] == thread_id), None)
        if active_thread is None and threads:
            active_thread = threads[0]
        if active_thread is not None:
            messages = store.list_thread_messages(active_thread["thread_id"])
            thread_ops = []
            seen_ids = set()
            models_used = []
            filters = []
            for msg in messages:
                for op in msg.get("operations") or []:
                    op_id = op.get("operation_id")
                    if op_id and op_id in seen_ids:
                        continue
                    if op_id:
                        seen_ids.add(op_id)
                    thread_ops.append(op)
                    if op.get("filters"):
                        filters.extend(op["filters"])
                if msg.get("model"):
                    for m in str(msg["model"]).split(" · "):
                        m = m.strip()
                        if m and m not in models_used:
                            models_used.append(m)
            return {
                "thread_id": active_thread["thread_id"],
                "threads": threads,
                "conversation": messages,
                "operations": thread_ops[-30:],
                "filters": filters[-30:],
                "models_used": models_used,
                "model_usage": {},
            }
        persisted_ops = store.list_operations(project_id, dataset_id, version_id, limit=30)
        return {"thread_id": None, "threads": [], "conversation": [], "operations": persisted_ops,
                "filters": [], "models_used": [], "model_usage": {}}

    @app.get("/api/projects/{project_id}/datasets/{dataset_id}/versions/{version_id}/facets")
    def dataset_facets(project_id: str, dataset_id: str, version_id: str,
                       column: str = Query(min_length=1, max_length=200),
                       limit: int = Query(default=100, ge=1, le=100),
                       user_id: str = Depends(current_user)):
        ref = DatasetRef(project_id=project_id, dataset_id=dataset_id, version_id=version_id)
        if not store.authorize(user_id, ref):
            raise HTTPException(status_code=403, detail="Accès au dataset refusé.")
        try:
            content = store.get_dataset(ref)["content"].decode("utf-8-sig")
            rows = csv.reader(io.StringIO(content, newline=""))
            headers = next(rows)
        except (KeyError, StopIteration, UnicodeDecodeError) as exc:
            raise HTTPException(status_code=404, detail="Dataset/version introuvable ou illisible.") from exc
        if column not in headers:
            raise HTTPException(status_code=400, detail="Colonne absente du dataset.")
        position = headers.index(column)
        counts = {}
        truncated = False
        for row in rows:
            if len(row) <= position:
                continue
            value = row[position]
            if not value.strip():
                continue
            if value in counts:
                counts[value] += 1
            elif len(counts) < limit:
                counts[value] = 1
            else:
                truncated = True
        return {"column": column, "values": [{"value": value, "count": count}
                                                for value, count in counts.items()],
                "truncated": truncated}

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
            token = request.cookies.get("datacoach_session", "")
        if not token:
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
        if not store.authorize(user_id, ref, write=True):
            raise HTTPException(status_code=403, detail="Droits d’écriture sur le dataset requis.")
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
            inspection = await cached_inspection(InspectRequest(ref=ref), user_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Dataset/version introuvable.") from exc
        threads = store.ensure_migrated_thread(ref.project_id, ref.dataset_id, ref.version_id)
        active_thread = None
        if payload.thread_id:
            candidate = store.get_thread(payload.thread_id)
            if candidate and (candidate["project_id"], candidate["dataset_id"], candidate["version_id"]) == (
                ref.project_id, ref.dataset_id, ref.version_id
            ):
                active_thread = candidate
        if active_thread is None:
            active_thread = threads[0] if threads else store.create_thread(
                uuid4().hex, ref.project_id, ref.dataset_id, ref.version_id,
                payload.question.strip().replace("\n", " ")[:58] or "Nouvelle conversation",
            )
        memory = store.load_thread_memory(active_thread["thread_id"],
                                          ref.project_id, ref.dataset_id, ref.version_id)
        memory.semantic_map = inspection.get("semantic_map", {})

        async def execute(request):
            return await connection["broker"].execute(request)

        async def inspect_cached(request):
            if request.ref == ref:
                return inspection
            return await cached_inspection(request, user_id)

        capabilities = CapabilitySet(ref, inspect_cached, execute)
        response = await Orchestrator(gateway, capabilities, memory).run(
            payload.question, inspection)
        store.save(memory)
        for operation in response.operations:
            store.save_operation(user_id, operation)

        msg_charts = [
            chart for op in response.operations if op.get("status") == "succeeded"
            for chart in (op.get("charts") or [])
        ][:6]
        msg_kpis = [
            kpi for op in response.operations if op.get("status") == "succeeded"
            for kpi in (op.get("kpis") or [])
        ][:6]
        model_label = " · ".join(response.models_used) if response.models_used else ""
        if active_thread["title"] == "Nouvelle conversation":
            new_title = payload.question.strip().replace("\n", " ")[:58]
            if new_title:
                store.rename_thread(active_thread["thread_id"], new_title)
        user_msg = store.append_thread_message(
            uuid4().hex, active_thread["thread_id"], "user", payload.question,
        )
        assistant_msg = store.append_thread_message(
            uuid4().hex, active_thread["thread_id"], "assistant", response.answer,
            model=model_label, operations=response.operations,
            charts=msg_charts, kpis=msg_kpis,
        )
        return {
            "answer": response.answer,
            "status": response.status,
            "evidence": response.evidence,
            "operations": response.operations,
            "warnings": response.warnings,
            "model_usage": response.model_usage,
            "models_used": response.models_used,
            "thread_id": active_thread["thread_id"],
            "user_message_id": user_msg["message_id"],
            "assistant_message_id": assistant_msg["message_id"],
            "charts": msg_charts,
            "kpis": msg_kpis,
        }

    app.state.store = store
    app.state.identity = identity
    app.state.inspector = inspector
    app.state.preparer = preparer
    app.state.connections = connections
    app.state.inspections = inspections
    return app


app = create_app()
