"""API du parcours projets, import CSV et inspection des datasets."""

import asyncio
import csv
import hashlib
import io
import ipaddress
import os
import re
from datetime import datetime, timezone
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
from ..agent.contracts import compute_code_sha256, compute_input_fingerprint
from ..agent.memory import AnalyticMemory
from ..agent.model_gateway import GatewayConfig, ModelGatewayError, PROVIDERS, ProviderGateway
from ..agent.orchestrator import Orchestrator
from ..execution.browser_protocol import BrowserExecutionBroker, ExecutionSubmission
from ..security.auth import (
    CompositeIdentityProvider,
    IdentityProvider,
    SESSION_TTL_SECONDS,
    TokenIdentityProvider,
    generate_session_token,
    hash_password,
    hash_session_token,
    session_expiry_iso,
    verify_password,
)
from ..security.privacy import LocalPrivacyFilter
from ..security.rate_limit import LoginFailureTracker, SlidingWindowRateLimiter
from ..security.report_email import report_email_configured, send_report_email as deliver_report_email
from ..reports.pdf_report import build_analytical_report_pdf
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


class LocalExecutionInput(BaseModel):
    operation_id: str = Field(default_factory=lambda: uuid4().hex, min_length=1, max_length=128)
    language: str = Field(default="python", pattern="^(python|sql)$")
    status: str = Field(default="succeeded", pattern="^(succeeded|failed)$")
    code: str = Field(min_length=1, max_length=50000)
    code_sha256: str = Field(default="", max_length=128)
    svg: str = Field(default="", max_length=1500000)
    results: object | None = None
    charts: list[dict] = Field(default_factory=list, max_length=12)
    kpis: list[dict] = Field(default_factory=list, max_length=24)
    filters: list[dict] = Field(default_factory=list, max_length=8)
    exclusions: list[dict] = Field(default_factory=list, max_length=20)
    warnings: list[str] = Field(default_factory=list, max_length=20)
    parameters: dict = Field(default_factory=dict)
    duration_ms: int = Field(default=0, ge=0, le=300000)
    error: dict | None = None
    started_at: str = Field(default="", max_length=64)
    executed_at: str = Field(default="", max_length=64)
    thread_id: str | None = Field(default=None, max_length=128)
    message_id: str | None = Field(default=None, max_length=128)
    dataset_sha256: str = Field(default="", max_length=128)
    runtime_versions: dict[str, str] = Field(default_factory=dict)
    source: str = Field(default="manual_edit", max_length=40)


class BlockPatchInput(BaseModel):
    block_id: str = Field(min_length=1, max_length=120)
    block_kind: str = Field(default="chart", pattern="^(kpi|chart|block)$")
    instruction: str = Field(min_length=2, max_length=2000)
    current_code: str = Field(min_length=1, max_length=50000)
    target: dict = Field(default_factory=dict)
    history: list[dict] = Field(default_factory=list, max_length=16)
    schema_context: dict = Field(default_factory=dict)
    previous_error: str = Field(default="", max_length=1500)


class NotebookBlockInput(BaseModel):
    block_id: str = Field(default_factory=lambda: uuid4().hex, min_length=1, max_length=128)
    block_type: str = Field(pattern="^(markdown|python_chart|kpi_card|table)$")
    title: str = Field(default="", max_length=160)
    payload: dict = Field(default_factory=dict)
    show_code: bool = True


class NotebookCellCreateInput(BaseModel):
    cell_id: str | None = Field(default=None, max_length=128)
    cell_type: str = Field(pattern="^(python|sql|text|result)$")
    title: str = Field(default="", max_length=200)
    source: str = Field(default="", max_length=100000)
    source_operation_id: str | None = Field(default=None, max_length=128)
    parent_cell_id: str | None = Field(default=None, max_length=128)
    position: int | None = Field(default=None, ge=0, le=10000)
    metadata: dict = Field(default_factory=dict)
    input_fingerprint: str | None = Field(default=None, max_length=128)
    summary: str = Field(default="Création initiale", max_length=240)


class NotebookCellUpdateInput(BaseModel):
    title: str | None = Field(default=None, max_length=200)
    source: str | None = Field(default=None, max_length=100000)
    source_operation_id: str | None = Field(default=None, max_length=128)
    position: int | None = Field(default=None, ge=0, le=10000)
    metadata: dict | None = None
    input_fingerprint: str | None = Field(default=None, max_length=128)
    summary: str = Field(default="Mise à jour", max_length=240)


class ReportEmailKpiInput(BaseModel):
    label: str = Field(min_length=1, max_length=120)
    value: str = Field(min_length=1, max_length=160)


class ReportEmailFindingInput(BaseModel):
    kind: str = Field(default="Analyse automatique", max_length=80)
    title: str = Field(min_length=1, max_length=180)
    text: str = Field(default="", max_length=1800)
    fact: str = Field(default="", max_length=1800)
    hypothesis: str = Field(default="", max_length=1800)
    takeaway: str = Field(default="", max_length=1800)
    certainty: str = Field(default="", max_length=240)


class ReportEmailChartInput(BaseModel):
    title: str = Field(default="Graphique", max_length=180)
    chart_type: str = Field(default="bar", max_length=32)
    x_label: str = Field(default="", max_length=80)
    y_label: str = Field(default="", max_length=80)
    points: list[dict] = Field(default_factory=list, max_length=24)


class ReportEmailCleaningInput(BaseModel):
    kind: str = Field(default="Opération", max_length=120)
    rows_before: int | str | None = None
    rows_after: int | str | None = None
    detail: str = Field(default="", max_length=400)
    reason: str = Field(default="", max_length=400)


class ReportEmailProfileColumnInput(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    physical_type: str = Field(default="inconnu", max_length=40)
    missing: int = Field(default=0, ge=0)
    distinct_count: int = Field(default=0, ge=0)


class ReportEmailReportInput(BaseModel):
    project_name: str = Field(default="", max_length=200)
    dataset_name: str = Field(default="Dataset actif", max_length=240)
    version_id: str = Field(default="", max_length=128)
    sha256: str = Field(default="", max_length=128)
    scope: str = Field(default="", max_length=1000)
    kpis: list[ReportEmailKpiInput] = Field(default_factory=list, max_length=8)
    findings: list[ReportEmailFindingInput] = Field(default_factory=list, max_length=8)
    charts: list[ReportEmailChartInput] = Field(default_factory=list, max_length=8)
    summary_text: str = Field(default="", max_length=8000)
    profile_summary: str = Field(default="", max_length=1000)
    profile_columns: list[ReportEmailProfileColumnInput] = Field(default_factory=list, max_length=30)
    warnings: list[str] = Field(default_factory=list, max_length=20)
    cleaning_operations: list[ReportEmailCleaningInput] = Field(default_factory=list, max_length=20)


class ReportEmailInput(BaseModel):
    recipient: str = Field(min_length=5, max_length=254)
    dataset_name: str = Field(min_length=1, max_length=240)
    title: str = Field(min_length=1, max_length=160)
    html: str = Field(min_length=15, max_length=5_000_000)
    report: ReportEmailReportInput

    @field_validator("recipient")
    @classmethod
    def valid_report_recipient(cls, value):
        email = (value or "").strip()
        if not re.fullmatch(r"[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+", email):
            raise ValueError("Adresse e-mail destinataire invalide.")
        return email

    @field_validator("title", "dataset_name")
    @classmethod
    def clean_report_header(cls, value):
        value = (value or "").strip()
        if "\r" in value or "\n" in value:
            raise ValueError("Le titre du rapport contient des caractères invalides.")
        return value

    @field_validator("html")
    @classmethod
    def complete_html_report(cls, value):
        if not value.lstrip().lower().startswith("<!doctype html"):
            raise ValueError("Le rapport HTML complet est manquant.")
        return value


class CellInterpretInput(BaseModel):
    title: str = Field(default="", max_length=200)
    code: str = Field(default="", max_length=50000)
    output_text: str = Field(default="", max_length=12000)
    tables_summary: str = Field(default="", max_length=12000)
    tables: list[dict] = Field(default_factory=list, max_length=6)
    has_chart: bool = False
    chart_summary: dict | None = None
    warnings: list[str] = Field(default_factory=list, max_length=12)
    executed_at: str | None = Field(default=None, max_length=64)
    dataset_name: str = Field(default="", max_length=240)
    row_count: int | None = Field(default=None, ge=0)
    notebook_outline: list[dict] = Field(default_factory=list, max_length=30)


class CellDependencyInput(BaseModel):
    upstream_cell_id: str = Field(min_length=1, max_length=128)
    downstream_cell_id: str = Field(min_length=1, max_length=128)
    link_kind: str = Field(default="data", pattern="^(data|parameter|chart|conclusion)$")


class ClaimCreateInput(BaseModel):
    statement: str = Field(min_length=3, max_length=2000)
    evidence: list[dict] = Field(default_factory=list, max_length=20)
    source_cell_id: str | None = Field(default=None, max_length=128)
    source_operation_id: str | None = Field(default=None, max_length=128)
    status: str = Field(default="verified", pattern="^(verified|needs_review|unsupported)$")


class ClaimStatusUpdateInput(BaseModel):
    status: str = Field(pattern="^(verified|needs_review|unsupported)$")


class NotebookSaveInput(BaseModel):
    blocks: list[NotebookBlockInput] = Field(default_factory=list, max_length=100)


class RegisterInput(BaseModel):
    email: str = Field(min_length=5, max_length=180)
    password: str = Field(min_length=8, max_length=200)
    display_name: str = Field(default="", max_length=120)

    @field_validator("email")
    @classmethod
    def clean_email(cls, value):
        email = (value or "").strip().lower()
        local, sep, domain = email.partition("@")
        if not sep or not local or "." not in domain or " " in email:
            raise ValueError("Adresse e-mail invalide.")
        return email


class LoginInput(BaseModel):
    email: str = Field(min_length=5, max_length=180)
    password: str = Field(min_length=1, max_length=200)

    @field_validator("email")
    @classmethod
    def clean_email(cls, value):
        return (value or "").strip().lower()


class ProjectMemberInput(BaseModel):
    email: str = Field(min_length=5, max_length=180)
    role: str = Field(default="viewer", pattern="^(editor|viewer)$")

    @field_validator("email")
    @classmethod
    def clean_email(cls, value):
        return (value or "").strip().lower()


def create_app(*, store=None, db_path: str | Path | None = None,
               identity: IdentityProvider | None = None,
               inspector: DatasetInspector | None = None, gateway_factory=None):
    app = FastAPI(title="DataCoach V2", version="2.0")

    @app.middleware("http")
    async def security_headers_middleware(request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        response.headers.setdefault(
            "Content-Security-Policy",
            "frame-ancestors 'none'; base-uri 'self'; object-src 'none'",
        )
        if os.getenv("DATACOACH_COOKIE_SECURE", "true").casefold() == "true":
            response.headers.setdefault(
                "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
            )
        return response
    root = Path(__file__).resolve().parents[2]
    if store is not None and db_path is not None:
        raise ValueError("Fournis store ou db_path, pas les deux.")
    store = store or SQLiteStore(db_path or os.getenv(
        "DATACOACH_DATABASE_PATH", str(root / "data" / "datacoach-local.sqlite3")))
    base_identity = identity or TokenIdentityProvider.from_env()
    identity = (base_identity if isinstance(base_identity, CompositeIdentityProvider)
                else CompositeIdentityProvider(store=store, fallback=base_identity))
    inspector = inspector or DatasetInspector(store)
    preparer = DatasetPreparer(store)
    bearer = HTTPBearer(auto_error=False)
    connections = {}
    connection_lock = __import__("asyncio").Lock()
    inspections = {}
    inspection_lock = __import__("asyncio").Lock()
    auth_limiter = SlidingWindowRateLimiter(max_requests=20, window_seconds=60)
    llm_limiter = SlidingWindowRateLimiter(max_requests=30, window_seconds=60)
    upload_limiter = SlidingWindowRateLimiter(max_requests=20, window_seconds=60)
    report_email_limiter = SlidingWindowRateLimiter(max_requests=5, window_seconds=3600)
    login_failures = LoginFailureTracker(max_failures=5, window_seconds=300, lockout_seconds=300)

    def _client_ip(request: Request) -> str:
        return request.client.host if request.client else "unknown"

    def _enforce_rate_limit(limiter: SlidingWindowRateLimiter, key: str, message: str):
        allowed, retry_after = limiter.allow(key)
        if not allowed:
            raise HTTPException(
                status_code=429,
                detail=message,
                headers={"Retry-After": str(retry_after)},
            )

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

    def _set_session_cookie(response: Response, token: str, max_age: int = SESSION_TTL_SECONDS):
        response.set_cookie(
            "datacoach_session", token, httponly=True,
            secure=os.getenv("DATACOACH_COOKIE_SECURE", "true").casefold() == "true",
            samesite="strict", max_age=max_age, path="/",
        )
        response.headers["Cache-Control"] = "no-store"

    def _revoke_request_session(request: Request):
        token = CompositeIdentityProvider.extract_token(request)
        if token and len(token) >= 20:
            store.revoke_auth_session(hash_session_token(token))

    @app.post("/api/auth/register", status_code=201)
    def register_user(payload: RegisterInput, request: Request, response: Response):
        _enforce_rate_limit(auth_limiter, f"register:{_client_ip(request)}",
                            "Trop de tentatives d’inscription; réessaie dans un instant.")
        existing = store.get_user_by_email(payload.email)
        if existing is not None:
            raise HTTPException(status_code=409, detail="Un compte existe déjà avec cette adresse e-mail.")
        user_id = f"usr_{uuid4().hex}"
        try:
            password_hash = hash_password(payload.password)
            user = store.create_user(user_id, payload.email, payload.display_name, password_hash)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        token = generate_session_token()
        expires_at = session_expiry_iso()
        store.create_auth_session(hash_session_token(token), user_id, expires_at)
        _set_session_cookie(response, token)
        return {"user": user, "token": token, "expires_at": expires_at}

    @app.post("/api/auth/login")
    def login_user(payload: LoginInput, request: Request, response: Response):
        ip = _client_ip(request)
        _enforce_rate_limit(auth_limiter, f"login:{ip}",
                            "Trop de tentatives de connexion; réessaie dans un instant.")
        lock_key = f"{ip}:{payload.email}"
        locked, retry_after = login_failures.is_locked(lock_key)
        if locked:
            raise HTTPException(
                status_code=429,
                detail="Compte temporairement verrouillé après plusieurs échecs de connexion.",
                headers={"Retry-After": str(retry_after)},
            )
        record = store.get_user_by_email(payload.email)
        if not record or not record.get("is_active") or not verify_password(payload.password, record["password_hash"]):
            login_failures.record_failure(lock_key)
            raise HTTPException(status_code=401, detail="Identifiants invalides.")
        login_failures.reset(lock_key)
        token = generate_session_token()
        expires_at = session_expiry_iso()
        store.create_auth_session(hash_session_token(token), record["user_id"], expires_at)
        _set_session_cookie(response, token)
        public_user = {k: v for k, v in record.items() if k != "password_hash"}
        return {"user": public_user, "token": token, "expires_at": expires_at}

    @app.post("/api/auth/logout")
    def logout_user(request: Request, response: Response):
        _revoke_request_session(request)
        response.delete_cookie("datacoach_session", path="/", samesite="strict")
        response.headers["Cache-Control"] = "no-store"
        return {"ready": True}

    @app.get("/api/auth/me")
    def auth_me(user_id: str = Depends(current_user)):
        user = store.get_user_by_id(user_id)
        if user is not None:
            return {"user": user, "auth_mode": "account"}
        return {
            "user": {
                "user_id": user_id,
                "email": "",
                "display_name": user_id,
                "is_active": True,
                "created_at": "",
            },
            "auth_mode": "local_token",
        }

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
        token_provider = (identity.fallback if isinstance(identity, CompositeIdentityProvider) else identity)
        if not isinstance(token_provider, TokenIdentityProvider) \
                or token_provider.authenticate_token(token) != "local-owner":
            raise HTTPException(status_code=503, detail="La session locale n’est pas configurée.")
        response = Response(content='{"ready":true}', media_type="application/json")
        _set_session_cookie(response, token, max_age=86400)
        return response

    @app.post("/api/session/logout", include_in_schema=False)
    def logout_session(request: Request):
        _revoke_request_session(request)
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

    @app.get("/api/conversations")
    def list_user_conversations(response: Response, user_id: str = Depends(current_user)):
        response.headers["Cache-Control"] = "private, no-store"
        return {"conversations": store.list_user_threads(user_id)}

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

    @app.get("/api/projects/{project_id}/members")
    def list_project_members(project_id: str, user_id: str = Depends(current_user)):
        require_project(user_id, project_id, write=False)
        return {"members": store.list_project_members(project_id)}

    @app.post("/api/projects/{project_id}/members", status_code=201)
    def add_project_member(project_id: str, payload: ProjectMemberInput,
                           user_id: str = Depends(current_user)):
        projects = store.list_projects(user_id)
        member = next((row for row in projects if row["project_id"] == project_id), None)
        if member is None:
            raise HTTPException(status_code=403, detail="Accès au projet refusé.")
        if member["role"] != "owner":
            raise HTTPException(status_code=403, detail="Seul le propriétaire peut gérer les accès.")
        target = store.get_user_by_email(payload.email)
        if target is None:
            raise HTTPException(status_code=404, detail="Aucun compte trouvé avec cette adresse e-mail.")
        if target["user_id"] == user_id:
            raise HTTPException(status_code=400, detail="Le propriétaire a déjà tous les droits sur ce projet.")
        store.add_member(project_id, target["user_id"], payload.role)
        return {"members": store.list_project_members(project_id)}

    @app.delete("/api/projects/{project_id}/members/{target_user_id}")
    def remove_project_member(project_id: str, target_user_id: str,
                              user_id: str = Depends(current_user)):
        projects = store.list_projects(user_id)
        member = next((row for row in projects if row["project_id"] == project_id), None)
        if member is None:
            raise HTTPException(status_code=403, detail="Accès au projet refusé.")
        if member["role"] != "owner":
            raise HTTPException(status_code=403, detail="Seul le propriétaire peut gérer les accès.")
        if not store.remove_member(project_id, target_user_id):
            raise HTTPException(status_code=404, detail="Membre introuvable ou impossible de retirer le propriétaire.")
        return {"removed": True, "user_id": target_user_id}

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
            "report_email_configured": report_email_configured(),
            "supported_formats": ["CSV", "TSV", "XLSX", "XLS", "JSON", "JSONL", "NDJSON", "PARQUET", "SQLITE", "PDF", "TXT", "PNG", "JPEG", "WEBP"],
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
                  "text/plain": {"schema": {"type": "string"}},
                  "image/png": {"schema": {"type": "string", "format": "binary"}},
                  "image/jpeg": {"schema": {"type": "string", "format": "binary"}},
                  "image/webp": {"schema": {"type": "string", "format": "binary"}},
                  "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": {
                      "schema": {"type": "string", "format": "binary"}},
                  "application/vnd.ms-excel": {
                      "schema": {"type": "string", "format": "binary"}},
                  "application/x-ndjson": {"schema": {"type": "string"}},
                  "application/jsonl": {"schema": {"type": "string"}},
                  "application/vnd.apache.parquet": {"schema": {"type": "string", "format": "binary"}},
                  "application/x-sqlite3": {"schema": {"type": "string", "format": "binary"}},
                  "application/vnd.sqlite3": {"schema": {"type": "string", "format": "binary"}},
                  "application/octet-stream": {"schema": {"type": "string", "format": "binary"}}
              }}})
    async def import_dataset(project_id: str, request: Request,
                             user_id: str = Depends(current_user)):
        require_project(user_id, project_id, write=True)
        _enforce_rate_limit(upload_limiter, f"upload:{user_id}",
                            "Trop d’imports simultanés; patiente quelques secondes.")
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
        raw_header_row = request.headers.get("x-header-row", "1").strip() or "1"
        try:
            header_row = int(raw_header_row)
            if not 1 <= header_row <= 10_000:
                raise ValueError("La ligne d’en-tête doit être comprise entre 1 et 10 000.")
            result = await asyncio.to_thread(
                inspector.import_file,
                project_id,
                name,
                raw,
                sheet_name=request.headers.get("x-sheet-name"),
                header_row=header_row,
            )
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

    @app.get("/api/projects/{project_id}/datasets/{dataset_id}/versions/{version_id}/cleaning-plan")
    async def get_cleaning_plan(project_id: str, dataset_id: str, version_id: str,
                                user_id: str = Depends(current_user)):
        import csv as _csv
        import io as _io
        ref = DatasetRef(project_id=project_id, dataset_id=dataset_id, version_id=version_id)
        if not store.authorize(user_id, ref):
            raise HTTPException(status_code=403, detail="Accès au dataset refusé.")
        try:
            inspection = await cached_inspection(
                InspectRequest(ref=ref, include_samples=False, sample_limit=0), user_id
            )
            dataset = store.get_dataset(ref)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Dataset/version introuvable.") from exc

        profile = inspection.get("profile") or {}
        schema = inspection.get("schema") or []
        issues = inspection.get("quality_issues") or []
        total_rows = 0
        for info in profile.values():
            if isinstance(info, dict):
                total_rows = max(total_rows, int(info.get("row_count") or 0))

        duplicate_rows = 0
        whitespace_cells = 0
        whitespace_cols: dict[str, int] = {}
        col_values: dict[str, list[str]] = {}
        try:
            text = (dataset.get("content") or b"").decode("utf-8-sig")
            reader = _csv.reader(_io.StringIO(text, newline=""))
            header = next(reader, [])
            for h in header:
                col_values[h] = []
            seen = set()
            csv_rows = 0
            for row in reader:
                csv_rows += 1
                key = tuple(row)
                if key in seen:
                    duplicate_rows += 1
                else:
                    seen.add(key)
                for idx, h in enumerate(header):
                    val = row[idx] if idx < len(row) else ""
                    if val != val.strip():
                        whitespace_cells += 1
                        whitespace_cols[h] = whitespace_cols.get(h, 0) + 1
                    col_values[h].append(val)
            if csv_rows > total_rows:
                total_rows = csv_rows
        except Exception:
            pass

        missing_tokens = {"", "na", "n/a", "null", "none", "nan"}

        def _fmt_num(val: float) -> str:
            rounded = round(val, 4)
            return str(int(rounded)) if rounded == int(rounded) else str(rounded)

        def _parse_num(raw: str):
            cleaned = raw.strip().replace(" ", "").replace(",", ".")
            if not cleaned:
                return None
            try:
                return float(cleaned)
            except ValueError:
                return None

        missing_by_col: dict[str, int] = {}
        outliers_by_col: dict[str, int] = {}
        invalid_num_by_col: dict[str, int] = {}
        invalid_date_by_col: dict[str, int] = {}
        for issue in issues:
            cat = issue.get("category")
            col = issue.get("column") or ""
            cnt = int(issue.get("observed_count") or 0)
            if cat == "missing_values" and col:
                missing_by_col[col] = max(missing_by_col.get(col, 0), cnt)
            elif cat == "numeric_outliers" and col:
                outliers_by_col[col] = max(outliers_by_col.get(col, 0), cnt)
            elif cat == "invalid_numeric_values" and col:
                invalid_num_by_col[col] = max(invalid_num_by_col.get(col, 0), cnt)
            elif cat == "invalid_dates" and col:
                invalid_date_by_col[col] = max(invalid_date_by_col.get(col, 0), cnt)

        semantic_map = inspection.get("semantic_map") or {}
        columns_to_review = []
        recommended_actions = []
        total_missing = 0
        total_outliers = 0
        total_invalid_num = 0
        total_invalid_dates = 0

        if whitespace_cells > 0:
            ws_cols_list = sorted(whitespace_cols.keys(), key=lambda k: -whitespace_cols[k])
            ws_breakdown = ", ".join(f"{k} ({whitespace_cols[k]})" for k in ws_cols_list[:6])
            recommended_actions.append({
                "kind": "trim_text",
                "columns": ws_cols_list,
                "label": "Retirer les espaces inutiles",
                "detail": f"{whitespace_cells} cellule(s) répartie(s) dans {len(ws_cols_list)} colonne(s) : {ws_breakdown}.",
                "reason": "Évite que « Dakar » et « Dakar » soient comptés comme deux catégories différentes lors des regroupements et graphiques.",
                "impact": whitespace_cells,
            })

        if duplicate_rows > 0:
            dup_pct = round((duplicate_rows / total_rows) * 100, 1) if total_rows > 0 else 0.0
            recommended_actions.append({
                "kind": "remove_exact_duplicates",
                "columns": [],
                "label": "Supprimer les doublons stricts",
                "detail": f"{duplicate_rows} ligne(s) entièrement identique(s) ({dup_pct} % du dataset).",
                "reason": "Empêche le double comptage dans les totaux, moyennes, pourcentages et graphiques.",
                "impact": duplicate_rows,
            })

        from collections import Counter as _Counter
        import statistics as _statistics

        for col_info in schema:
            col_name = col_info.get("name") or ""
            phys = str(col_info.get("physical_type") or "")
            sem = semantic_map.get(col_name) or {}
            col_prof = profile.get(col_name) or {}
            miss = missing_by_col.get(col_name, int(col_prof.get("null_count") or 0))
            out = outliers_by_col.get(col_name, 0)
            inv_num = invalid_num_by_col.get(col_name, 0)
            inv_date = invalid_date_by_col.get(col_name, 0)
            ws_col = whitespace_cols.get(col_name, 0)

            phys_up = phys.upper()
            sem_type = str(sem.get("semantic_type") or sem.get("role") or "").lower()
            is_numeric = (
                out > 0
                or inv_num > 0
                or any(t in phys_up for t in ("INT", "DOUBLE", "FLOAT", "DECIMAL", "NUMERIC", "BIGINT", "REAL", "NUMBER"))
                or sem_type in ("numeric", "measure", "metric", "currency", "integer", "float")
            )

            total_missing += miss
            total_outliers += out
            total_invalid_num += inv_num
            total_invalid_dates += inv_date

            if miss <= 0 and out <= 0 and inv_num <= 0 and inv_date <= 0 and ws_col <= 0:
                continue

            raw_vals = col_values.get(col_name) or []
            present = [v for v in raw_vals if v.strip().casefold() not in missing_tokens]
            valid_count = max(0, total_rows - miss)

            fill_preview_value = None
            if miss > 0 and present:
                if is_numeric:
                    nums_fill = [n for n in (_parse_num(v) for v in present) if n is not None]
                    if nums_fill:
                        fill_preview_value = _fmt_num(_statistics.median(nums_fill))
                if fill_preview_value is None:
                    counts = _Counter(v.strip() for v in present if v.strip())
                    if counts:
                        fill_preview_value = counts.most_common(1)[0][0]

            outlier_stats = None
            if out > 0 and is_numeric and present:
                nums = sorted(n for n in (_parse_num(v) for v in present) if n is not None)
                if len(nums) >= 4:
                    q1 = nums[len(nums) // 4]
                    q3 = nums[(len(nums) * 3) // 4]
                    iqr = q3 - q1
                    low = q1 - 1.5 * iqr
                    high = q3 + 1.5 * iqr
                    below = [n for n in nums if n < low]
                    above = [n for n in nums if n > high]
                    sample_extremes = []
                    for n in (below[:2] + list(reversed(above[-3:]))):
                        sample_extremes.append(_fmt_num(n))
                    outlier_stats = {
                        "min": _fmt_num(nums[0]),
                        "max": _fmt_num(nums[-1]),
                        "q1": _fmt_num(q1),
                        "q3": _fmt_num(q3),
                        "low": _fmt_num(low),
                        "high": _fmt_num(high),
                        "below_count": len(below),
                        "above_count": len(above),
                        "samples": sample_extremes,
                    }

            pct = round((miss / total_rows) * 100, 1) if total_rows > 0 else 0.0
            out_pct = round((out / total_rows) * 100, 1) if total_rows > 0 else 0.0
            suggested_fill = "median" if is_numeric else "mode"
            risk_warning = None
            if pct >= 50:
                risk_warning = f"{pct}% de valeurs manquantes : imputer risque de biaiser l’analyse, envisagez de laisser vide ou de supprimer la colonne."
            elif pct >= 30:
                risk_warning = f"{pct}% de valeurs manquantes : taux élevé, vérifiez avant d’imputer."
            columns_to_review.append({
                "column": col_name,
                "physical_type": phys or ("numeric" if is_numeric else "text"),
                "is_numeric": is_numeric,
                "valid_count": valid_count,
                "missing_count": miss,
                "missing_pct": pct,
                "fill_preview_value": fill_preview_value,
                "outlier_count": out,
                "outlier_pct": out_pct,
                "outlier_stats": outlier_stats,
                "invalid_numeric_count": inv_num,
                "invalid_date_count": inv_date,
                "whitespace_count": ws_col,
                "suggested_fill": suggested_fill,
                "risk_warning": risk_warning,
            })
            if 0 < miss and pct < 30:
                replacement_note = f" (valeur de remplacement : « {fill_preview_value} »)" if fill_preview_value is not None else ""
                recommended_actions.append({
                    "kind": "fill_missing_values",
                    "columns": [col_name],
                    "fill_strategy": "auto",
                    "label": f"Imputer « {col_name} » ({'médiane' if is_numeric else 'mode'})",
                    "detail": f"{miss} vide(s) ({pct} %) · {valid_count} valide(s){replacement_note}.",
                    "reason": (
                        "La médiane résiste aux valeurs extrêmes et évite de perdre des lignes utiles dans les calculs."
                        if is_numeric
                        else "La valeur la plus fréquente préserve la distribution principale sans supprimer de lignes."
                    ),
                    "impact": miss,
                })

        total_anomalies = (
            total_missing + duplicate_rows + whitespace_cells
            + total_outliers + total_invalid_num + total_invalid_dates
        )

        return {
            "ref": ref.model_dump(),
            "is_clean": total_anomalies == 0,
            "summary": {
                "rows": total_rows,
                "cols": len(schema),
                "total_missing": total_missing,
                "duplicate_rows": duplicate_rows,
                "whitespace_cells": whitespace_cells,
                "whitespace_columns": len(whitespace_cols),
                "outlier_count": total_outliers,
                "invalid_numeric_count": total_invalid_num,
                "invalid_date_count": total_invalid_dates,
                "anomaly_column_count": len(columns_to_review),
                "issue_count": len(issues) + (1 if duplicate_rows > 0 else 0) + (1 if whitespace_cells > 0 else 0),
                "total_anomalies": total_anomalies,
            },
            "recommended_actions": recommended_actions,
            "columns_to_review": columns_to_review,
        }

    @app.post("/api/projects/{project_id}/datasets/{dataset_id}/versions/{version_id}/executions",
              status_code=201)
    def save_local_execution(project_id: str, dataset_id: str, version_id: str,
                             payload: LocalExecutionInput,
                             user_id: str = Depends(current_user)):
        ref = DatasetRef(project_id=project_id, dataset_id=dataset_id, version_id=version_id)
        if not store.authorize(user_id, ref, write=True):
            raise HTTPException(status_code=403, detail="Droits d’écriture sur le dataset requis.")
        computed_sha = compute_code_sha256(payload.code)
        dataset_sha = (payload.dataset_sha256 or "").strip().lower()
        if not dataset_sha:
            try:
                dataset_sha = (store.get_dataset(ref).get("sha256") or "").strip().lower()
            except KeyError:
                dataset_sha = ""
        input_fingerprint = compute_input_fingerprint(
            language=payload.language,
            code_sha256=computed_sha,
            dataset_sha256=dataset_sha,
            parameters=payload.parameters,
            filters=payload.filters,
        )
        executed_at = payload.executed_at or datetime.now(timezone.utc).isoformat()
        started_at = payload.started_at or executed_at
        operation = {
            "operation_id": payload.operation_id,
            "ref": ref.model_dump(),
            "user_id": user_id,
            "thread_id": payload.thread_id,
            "message_id": payload.message_id,
            "language": payload.language,
            "status": payload.status,
            "code": payload.code,
            "code_sha256": computed_sha,
            "dataset_sha256": dataset_sha,
            "input_fingerprint": input_fingerprint,
            "svg": payload.svg,
            "results": payload.results,
            "charts": payload.charts,
            "kpis": payload.kpis,
            "filters": payload.filters,
            "exclusions": payload.exclusions,
            "warnings": payload.warnings,
            "parameters": payload.parameters,
            "runtime_versions": payload.runtime_versions,
            "duration_ms": payload.duration_ms,
            "error": payload.error,
            "started_at": started_at,
            "executed_at": executed_at,
            "source": payload.source,
        }
        try:
            store.save_operation(user_id, operation)
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        return {
            "saved": True,
            "operation_id": operation["operation_id"],
            "code_sha256": computed_sha,
            "dataset_sha256": dataset_sha,
            "input_fingerprint": input_fingerprint,
            "started_at": started_at,
            "executed_at": executed_at,
        }

    @app.get("/api/operations/{operation_id}")
    def get_operation_artifact(operation_id: str, user_id: str = Depends(current_user)):
        operation = store.get_operation(operation_id)
        if not operation:
            raise HTTPException(status_code=404, detail="Analyse introuvable.")
        ref = DatasetRef.model_validate(operation.get("ref"))
        if not store.authorize(user_id, ref):
            raise HTTPException(status_code=403, detail="Accès à cette analyse refusé.")
        return {"operation": operation}

    @app.get("/api/projects/{project_id}/datasets/{dataset_id}/versions/{version_id}/executions")
    def list_local_executions(project_id: str, dataset_id: str, version_id: str,
                              limit: int = Query(default=30, ge=1, le=100),
                              user_id: str = Depends(current_user)):
        ref = DatasetRef(project_id=project_id, dataset_id=dataset_id, version_id=version_id)
        if not store.authorize(user_id, ref):
            raise HTTPException(status_code=403, detail="Accès au dataset refusé.")
        return {"executions": store.list_operations(project_id, dataset_id, version_id, limit=limit)}

    @app.get("/api/projects/{project_id}/datasets/{dataset_id}/versions/{version_id}/executions/{operation_id}")
    def get_scoped_execution(project_id: str, dataset_id: str, version_id: str,
                             operation_id: str, user_id: str = Depends(current_user)):
        ref = DatasetRef(project_id=project_id, dataset_id=dataset_id, version_id=version_id)
        if not store.authorize(user_id, ref):
            raise HTTPException(status_code=403, detail="Accès au dataset refusé.")
        operation = store.get_operation(operation_id)
        if not operation or operation.get("ref") != ref.model_dump():
            raise HTTPException(status_code=404, detail="Analyse introuvable pour cette version de dataset.")
        return {"operation": operation}

    @app.post("/api/projects/{project_id}/datasets/{dataset_id}/versions/{version_id}/patch-block")
    def patch_block(project_id: str, dataset_id: str, version_id: str,
                    payload: BlockPatchInput,
                    user_id: str = Depends(current_user)):
        ref = DatasetRef(project_id=project_id, dataset_id=dataset_id, version_id=version_id)
        if not store.authorize(user_id, ref, write=True):
            raise HTTPException(status_code=403, detail="Droits d’écriture sur le dataset requis.")
        _enforce_rate_limit(llm_limiter, f"llm:{user_id}",
                            "Trop de requêtes IA en peu de temps; patiente quelques secondes.")
        try:
            gateway = (gateway_factory() if gateway_factory else
                       ProviderGateway(GatewayConfig.from_env()))
        except ModelGatewayError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

        import json as _json
        import re as _re
        system_prompt = (
            "Tu es un ingénieur data Python senior spécialisé dans l'exécution locale Pyodide (pandas, numpy, scipy.stats, matplotlib.pyplot, seaborn).\n"
            "Ta tâche est de générer ou corriger le code Python complet d'une cellule de notebook ou d'un graphique en respectant EXACTEMENT la consigne et le schéma du dataset.\n"
            "Garde toujours les variables déjà chargées : `df` (DataFrame pandas), `pd`, `np`, `stats`, `plt`, `sns` (et `result`, `charts`, `kpis` si le bloc les utilise). Les figures matplotlib ouvertes sont exportées automatiquement en SVG.\n"
            "RÈGLES STRICTES DU SANDBOX AST PYODIDE :\n"
            "1. Utilise UNIQUEMENT les noms de colonnes présents dans `schema_context.columns` (ne devine et n'invente jamais une colonne).\n"
            "2. Imports autorisés uniquement : `pandas`, `numpy`, `scipy.stats`, `matplotlib.pyplot`, `seaborn`. Ne fais jamais `pd.read_csv(...)` ni d'accès fichier.\n"
            "3. INTERDITS : `try`/`except`/`finally`, tout nom ou attribut commençant par `_`, `open`, `eval`, `exec`, `compile`, `hasattr`, `getattr`, `setattr`, `delattr`, `globals`, `locals`, `vars`, `dir`, `input`, "
            "`savefig`, `get_figure`, `canvas`, `ax.figure`, `to_csv`, `to_json`, `to_parquet`, `to_sql`, `read_*`, `query`, `pipe`, `plt.show()`, `fig.tight_layout()` (utilise `plt.tight_layout()`).\n"
            "4. AUTORISÉS et recommandés : `plt.figure(figsize=(...))`, `plt.subplots(...)`, `plt.subplots_adjust(...)`, `plt.legend(...)`, `plt.tight_layout()`, "
            "méthodes texte/liste (`split`, `strip`, `replace`, `lower`, `upper`, `startswith`, `endswith`, `join`, `get`, `pop`), "
            "pandas/numpy (`apply`, `explode`, `melt`, `dropna`, `fillna`, `groupby`, `value_counts`, `isin`, `nlargest`, `nsmallest`, `to_numpy`, `rolling`, `argmax`, `argmin`, `astype`, `ones_like`, `zeros_like`, `full_like`, `numeric_only=True`, `set_aspect`, `axis`).\n"
            "5. Pour les graphiques, mets toujours des labels lisibles en français (titre, axes, légende) et évite les libellés qui se chevauchent.\n"
            "6. Pour une matrice de corrélation, utilise `corr.iloc[:8, :8]` avant `sns.heatmap`; ne coupe pas un DataFrame avec `corr[:8, :8]`. Pour des dates hétérogènes, utilise `pd.to_datetime(col, format='mixed', dayfirst=True, errors='coerce')` au lieu d’un format ISO imposé.\n"
            "7. Si `previous_error` est renseigné, identifie la cause exacte (nom de colonne, type mixte, NaN, règle AST Pyodide, dimension) et corrige-la proprement tout en conservant l'intention demandée, sans répéter le même code.\n"
            "8. Tiens compte de l'historique `history` pour enchaîner les retouches précédentes sur le dernier `current_code`.\n"
            "Réponds UNIQUEMENT par un objet JSON valide de la forme :\n"
            '{"patched_code": "<code Python complet propre>", "summary": "<1 phrase courte en français expliquant le changement>"}\n'
            "Sans texte ni markdown autour."
        )
        safe_history = []
        for item in (payload.history or [])[-10:]:
            if isinstance(item, dict) and item.get("role") in {"user", "assistant"} and isinstance(item.get("content"), str):
                safe_history.append({"role": item["role"], "content": item["content"][:500]})
        user_payload = {
            "block_id": payload.block_id,
            "block_kind": payload.block_kind,
            "target": payload.target,
            "instruction": payload.instruction,
            "current_code": payload.current_code,
        }
        if payload.schema_context:
            user_payload["schema_context"] = payload.schema_context
        if safe_history:
            user_payload["history"] = safe_history
        if payload.previous_error:
            user_payload["previous_error"] = payload.previous_error
        user_prompt = _json.dumps(user_payload, ensure_ascii=False)
        try:
            turn = gateway.complete([
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ])
        except ModelGatewayError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

        raw = (turn.content or "").strip()
        # Strip optional markdown code fences around JSON or Python
        fenced = _re.search(r"```(?:json)?\s*([\s\S]*?)```", raw, _re.IGNORECASE)
        candidate = fenced.group(1).strip() if fenced else raw
        patched_code = ""
        summary = "Modification appliquée au bloc ciblé."
        try:
            parsed = _json.loads(candidate)
            if isinstance(parsed, dict):
                raw_code = parsed.get("patched_code") or parsed.get("code")
                if isinstance(raw_code, str) and raw_code.strip():
                    patched_code = raw_code.strip()
                if isinstance(parsed.get("summary"), str) and parsed["summary"].strip():
                    summary = parsed["summary"].strip()[:240]
        except Exception:
            py_fence = _re.search(r"```python\s*([\s\S]*?)```", raw, _re.IGNORECASE)
            if py_fence:
                patched_code = py_fence.group(1).strip()
            else:
                patched_code = candidate
        if not patched_code:
            raise HTTPException(status_code=502, detail="Le modèle n’a renvoyé aucun code modifié.")
        if len(patched_code) > 50000:
            raise HTTPException(status_code=400, detail="Le code patché dépasse la taille maximale autorisée.")
        computed_sha = hashlib.sha256(patched_code.encode("utf-8")).hexdigest()
        return {
            "block_id": payload.block_id,
            "patched_code": patched_code,
            "code_sha256": computed_sha,
            "summary": summary,
            "model": turn.model,
        }

    @app.post("/api/projects/{project_id}/datasets/{dataset_id}/versions/{version_id}/cells/{cell_id}/interpret")
    def interpret_cell(project_id: str, dataset_id: str, version_id: str,
                       cell_id: str, payload: CellInterpretInput,
                       user_id: str = Depends(current_user)):
        ref = DatasetRef(project_id=project_id, dataset_id=dataset_id, version_id=version_id)
        if not store.authorize(user_id, ref, write=True):
            raise HTTPException(status_code=403, detail="Droits d’écriture sur le dataset requis.")
        _enforce_rate_limit(llm_limiter, f"llm:{user_id}",
                            "Trop de requêtes IA en peu de temps; patiente quelques secondes.")
        try:
            gateway = (gateway_factory() if gateway_factory else
                       ProviderGateway(GatewayConfig.from_env()))
        except ModelGatewayError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

        from ..agent.interpret import interpret_cell_with_grounding
        try:
            result = interpret_cell_with_grounding(
                gateway,
                store,
                ref,
                cell_id=cell_id,
                title=payload.title,
                code=payload.code,
                output_text=payload.output_text,
                tables_summary=payload.tables_summary,
                tables=payload.tables,
                has_chart=payload.has_chart,
                chart_summary=payload.chart_summary,
                warnings=payload.warnings,
                executed_at=payload.executed_at,
                dataset_name=payload.dataset_name,
                notebook_outline=payload.notebook_outline,
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Dataset/version introuvable.") from exc
        except ModelGatewayError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        return result

    @app.get("/api/projects/{project_id}/datasets/{dataset_id}/versions/{version_id}/notebook")
    def get_notebook(project_id: str, dataset_id: str, version_id: str,
                     user_id: str = Depends(current_user)):
        ref = DatasetRef(project_id=project_id, dataset_id=dataset_id, version_id=version_id)
        if not store.authorize(user_id, ref):
            raise HTTPException(status_code=403, detail="Accès au dataset refusé.")
        return {"blocks": store.list_notebook_blocks(project_id, dataset_id, version_id)}

    @app.put("/api/projects/{project_id}/datasets/{dataset_id}/versions/{version_id}/notebook")
    def save_notebook(project_id: str, dataset_id: str, version_id: str,
                      payload: NotebookSaveInput,
                      user_id: str = Depends(current_user)):
        ref = DatasetRef(project_id=project_id, dataset_id=dataset_id, version_id=version_id)
        if not store.authorize(user_id, ref, write=True):
            raise HTTPException(status_code=403, detail="Droits d’écriture sur le dataset requis.")
        try:
            saved = store.save_notebook_blocks(
                project_id, dataset_id, version_id,
                [block.model_dump() for block in payload.blocks],
            )
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"saved": True, "blocks": saved}

    # ---------- Persistent analysis cells & revisions (Étape 2) ----------

    @app.get("/api/projects/{project_id}/datasets/{dataset_id}/versions/{version_id}/cells")
    def list_cells(project_id: str, dataset_id: str, version_id: str,
                   user_id: str = Depends(current_user)):
        ref = DatasetRef(project_id=project_id, dataset_id=dataset_id, version_id=version_id)
        if not store.authorize(user_id, ref):
            raise HTTPException(status_code=403, detail="Accès au dataset refusé.")
        return {"cells": store.list_notebook_cells(project_id, dataset_id, version_id)}

    @app.post("/api/projects/{project_id}/datasets/{dataset_id}/versions/{version_id}/cells")
    def create_cell(project_id: str, dataset_id: str, version_id: str,
                    payload: NotebookCellCreateInput,
                    user_id: str = Depends(current_user)):
        ref = DatasetRef(project_id=project_id, dataset_id=dataset_id, version_id=version_id)
        if not store.authorize(user_id, ref, write=True):
            raise HTTPException(status_code=403, detail="Droits d’écriture sur le dataset requis.")
        try:
            cell = store.create_notebook_cell(
                project_id, dataset_id, version_id,
                cell_id=payload.cell_id,
                cell_type=payload.cell_type,
                title=payload.title,
                source=payload.source,
                source_operation_id=payload.source_operation_id,
                parent_cell_id=payload.parent_cell_id,
                position=payload.position,
                metadata=payload.metadata,
                created_by=user_id,
                input_fingerprint=payload.input_fingerprint,
                summary=payload.summary,
            )
        except PermissionError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"cell": cell}

    @app.get("/api/projects/{project_id}/datasets/{dataset_id}/versions/{version_id}/cells/dependencies")
    def list_cell_deps(project_id: str, dataset_id: str, version_id: str,
                       user_id: str = Depends(current_user)):
        ref = DatasetRef(project_id=project_id, dataset_id=dataset_id, version_id=version_id)
        if not store.authorize(user_id, ref):
            raise HTTPException(status_code=403, detail="Accès au dataset refusé.")
        return {"dependencies": store.list_cell_dependencies(project_id, dataset_id, version_id)}

    @app.post("/api/projects/{project_id}/datasets/{dataset_id}/versions/{version_id}/cells/dependencies")
    def add_cell_dep(project_id: str, dataset_id: str, version_id: str,
                     payload: CellDependencyInput,
                     user_id: str = Depends(current_user)):
        ref = DatasetRef(project_id=project_id, dataset_id=dataset_id, version_id=version_id)
        if not store.authorize(user_id, ref, write=True):
            raise HTTPException(status_code=403, detail="Droits d’écriture sur le dataset requis.")
        try:
            dep = store.add_cell_dependency(
                project_id, dataset_id, version_id,
                payload.upstream_cell_id, payload.downstream_cell_id,
                link_kind=payload.link_kind,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"dependency": dep}

    @app.delete("/api/projects/{project_id}/datasets/{dataset_id}/versions/{version_id}/cells/dependencies")
    def remove_cell_dep(project_id: str, dataset_id: str, version_id: str,
                        payload: CellDependencyInput,
                        user_id: str = Depends(current_user)):
        ref = DatasetRef(project_id=project_id, dataset_id=dataset_id, version_id=version_id)
        if not store.authorize(user_id, ref, write=True):
            raise HTTPException(status_code=403, detail="Droits d’écriture sur le dataset requis.")
        return {
            "deleted": store.remove_cell_dependency(
                payload.upstream_cell_id,
                payload.downstream_cell_id,
                project_id=project_id,
                dataset_id=dataset_id,
                version_id=version_id,
            )
        }

    @app.get("/api/projects/{project_id}/datasets/{dataset_id}/versions/{version_id}/cells/reproducibility-plan")
    def get_reproducibility_plan(project_id: str, dataset_id: str, version_id: str,
                                 start_cell_id: str | None = None,
                                 user_id: str = Depends(current_user)):
        ref = DatasetRef(project_id=project_id, dataset_id=dataset_id, version_id=version_id)
        if not store.authorize(user_id, ref):
            raise HTTPException(status_code=403, detail="Accès au dataset refusé.")
        try:
            plan = store.compute_reproducibility_plan(
                project_id, dataset_id, version_id, start_cell_id=start_cell_id,
            )
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return plan

    @app.get("/api/projects/{project_id}/datasets/{dataset_id}/versions/{version_id}/report-draft")
    def get_report_draft(project_id: str, dataset_id: str, version_id: str,
                         format: str = "json",
                         include_code: bool = True,
                         user_id: str = Depends(current_user)):
        ref = DatasetRef(project_id=project_id, dataset_id=dataset_id, version_id=version_id)
        if not store.authorize(user_id, ref):
            raise HTTPException(status_code=403, detail="Accès au dataset refusé.")
        cells = store.list_notebook_cells(project_id, dataset_id, version_id)
        claims = store.list_claims(project_id, dataset_id, version_id)
        plan = store.compute_reproducibility_plan(project_id, dataset_id, version_id)
        ops = store.list_operations(project_id, dataset_id, version_id, limit=100)
        op_by_id = {op.get("operation_id"): op for op in ops if isinstance(op, dict) and op.get("operation_id")}
        cell_by_id = {c["cell_id"]: c for c in cells}
        stale_set = set(plan.get("stale_cell_ids") or [])

        ordered_ids = plan.get("execution_order") or [c["cell_id"] for c in cells]
        sections: list[dict] = []
        md_lines = [
            f"# Rapport d’analyse — {dataset_id} ({version_id[:8]})",
            "",
            f"- **Généré le** : {datetime.now(timezone.utc).isoformat()}",
            f"- **Cellules incluses** : {len(ordered_ids)}",
            f"- **Cellules obsolètes à ré-exécuter** : {len(stale_set)}",
            "",
        ]
        for idx, cid in enumerate(ordered_ids, start=1):
            cell = cell_by_id.get(cid)
            if not cell:
                continue
            linked_op = op_by_id.get(cell.get("source_operation_id"))
            kpis = linked_op.get("kpis", []) if isinstance(linked_op, dict) else []
            charts = linked_op.get("charts", []) if isinstance(linked_op, dict) else []
            is_stale = cid in stale_set
            section = {
                "order": idx,
                "cell_id": cid,
                "cell_type": cell["cell_type"],
                "title": cell["title"] or f"Section {idx}",
                "source": cell["source"],
                "stale": is_stale,
                "operation_id": cell.get("source_operation_id"),
                "status": linked_op.get("status") if isinstance(linked_op, dict) else "unexecuted",
                "code_sha256": linked_op.get("code_sha256") if isinstance(linked_op, dict) else None,
                "input_fingerprint": linked_op.get("input_fingerprint") if isinstance(linked_op, dict) else None,
                "executed_at": linked_op.get("executed_at") if isinstance(linked_op, dict) else None,
                "kpis": kpis,
                "charts": [
                    {
                        "title": ch.get("title", "Graphique"),
                        "chart_type": ch.get("chart_type", ""),
                        "has_svg": bool(ch.get("figure_svg")),
                    }
                    for ch in charts if isinstance(ch, dict)
                ],
            }
            sections.append(section)
            md_lines.append(f"## {idx}. {section['title']}")
            if is_stale:
                md_lines.append("> **À vérifier** : une cellule en amont a été modifiée depuis la dernière mise à jour de cette section.")
            if cell["cell_type"] == "text":
                if cell["source"].strip():
                    md_lines.append("")
                    md_lines.append(cell["source"].strip())
            elif include_code and cell["source"].strip():
                lang = "sql" if cell["cell_type"] == "sql" else "python"
                md_lines.extend(["", f"```{lang}", cell["source"].strip(), "```"])
            if kpis:
                md_lines.append("")
                for kpi in kpis:
                    if isinstance(kpi, dict) and kpi.get("label"):
                        unit = f" {kpi['unit']}" if kpi.get("unit") else ""
                        md_lines.append(f"- **{kpi['label']}** : {kpi.get('value')}{unit}")
            if section["charts"]:
                md_lines.append("")
                for ch in section["charts"]:
                    md_lines.append(f"- Graphique : *{ch['title']}* ({ch['chart_type'] or 'figure'})")
            if section["code_sha256"]:
                md_lines.append(f"\n*Traçabilité* : `sha256:{section['code_sha256'][:12]}`")
            md_lines.append("")

        if claims:
            md_lines.extend(["## Conclusions vérifiables", ""])
            status_labels = {"verified": "Vérifiée", "needs_review": "À vérifier", "unsupported": "Sans preuve"}
            for claim in claims:
                label = status_labels.get(claim.get("status"), "À vérifier")
                md_lines.append(f"- **[{label}]** {claim.get('statement', '')}")
            md_lines.append("")
        is_empty = not sections and not claims
        if is_empty:
            md_lines.extend([
                "## À compléter",
                "",
                "Aucune cellule ni conclusion n’est enregistrée dans le Carnet. Ajoutez une cellule pour construire ce rapport.",
                "",
            ])

        markdown = "\n".join(md_lines).strip() + "\n"
        if format.lower() == "markdown":
            return Response(
                content=markdown,
                media_type="text/markdown; charset=utf-8",
                headers={"Content-Disposition": f'attachment; filename="rapport-{dataset_id}.md"'},
            )
        return {
            "title": f"Rapport d’analyse — {dataset_id}",
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "ref": ref.model_dump(),
            "reproducibility": {
                "total_cells": len(ordered_ids),
                "stale_cell_ids": list(stale_set),
                "execution_order": ordered_ids,
                "dependencies_count": len(plan.get("dependencies") or []),
            },
            "empty": is_empty,
            "sections": sections,
            "claims": claims,
            "markdown": markdown,
        }

    @app.post("/api/projects/{project_id}/datasets/{dataset_id}/versions/{version_id}/report-email")
    def email_dataset_report(project_id: str, dataset_id: str, version_id: str,
                             payload: ReportEmailInput,
                             user_id: str = Depends(current_user)):
        ref = DatasetRef(project_id=project_id, dataset_id=dataset_id, version_id=version_id)
        if not store.authorize(user_id, ref):
            raise HTTPException(status_code=403, detail="Accès au dataset refusé.")
        _enforce_rate_limit(
            report_email_limiter, f"report-email:{user_id}",
            "Limite d’envoi de rapports atteinte. Réessaie plus tard.",
        )
        if not report_email_configured():
            raise HTTPException(status_code=503, detail="L’envoi e-mail n’est pas configuré sur le serveur.")
        subject = f"Data Cleaner AI — {payload.title} · {payload.dataset_name}"
        try:
            pdf_bytes = build_analytical_report_pdf(payload.report.model_dump())
            deliver_report_email(payload.recipient, subject, payload.dataset_name, payload.html, pdf_bytes)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=502, detail="Le serveur SMTP n’a pas accepté l’envoi du rapport.") from exc
        return {"sent": True, "recipient": payload.recipient, "dataset_id": dataset_id}

    # ---------- Verifiable claims linked to evidence (Étape 6) ----------

    @app.get("/api/projects/{project_id}/datasets/{dataset_id}/versions/{version_id}/claims")
    def list_claims(project_id: str, dataset_id: str, version_id: str,
                    user_id: str = Depends(current_user)):
        ref = DatasetRef(project_id=project_id, dataset_id=dataset_id, version_id=version_id)
        if not store.authorize(user_id, ref):
            raise HTTPException(status_code=403, detail="Accès au dataset refusé.")
        return {"claims": store.list_claims(project_id, dataset_id, version_id)}

    @app.post("/api/projects/{project_id}/datasets/{dataset_id}/versions/{version_id}/claims")
    def create_claim(project_id: str, dataset_id: str, version_id: str,
                     payload: ClaimCreateInput,
                     user_id: str = Depends(current_user)):
        ref = DatasetRef(project_id=project_id, dataset_id=dataset_id, version_id=version_id)
        if not store.authorize(user_id, ref, write=True):
            raise HTTPException(status_code=403, detail="Droits d’écriture sur le dataset requis.")
        computed_status = payload.status
        has_valid_cell = False
        has_valid_op = False
        if payload.source_cell_id:
            cell = store.get_notebook_cell(payload.source_cell_id)
            if cell and cell["project_id"] == project_id and cell["dataset_id"] == dataset_id and cell["version_id"] == version_id:
                has_valid_cell = True
        if payload.source_operation_id:
            op = store.get_operation(payload.source_operation_id)
            if op and op.get("ref") == ref.model_dump():
                has_valid_op = op.get("status") == "succeeded"
        # Enforce evidence grounding: "verified" requires a succeeded execution in this exact version
        if computed_status == "verified" and not has_valid_op:
            computed_status = "needs_review" if (has_valid_cell or payload.evidence) else "unsupported"
        claim = store.create_claim(
            project_id, dataset_id, version_id,
            statement=payload.statement,
            status=computed_status,
            evidence=payload.evidence,
            source_cell_id=payload.source_cell_id if has_valid_cell else None,
            source_operation_id=payload.source_operation_id if has_valid_op else None,
            created_by=user_id,
        )
        return {"claim": claim}

    @app.patch("/api/projects/{project_id}/datasets/{dataset_id}/versions/{version_id}/claims/{claim_id}")
    def update_claim_status(project_id: str, dataset_id: str, version_id: str,
                            claim_id: str, payload: ClaimStatusUpdateInput,
                            user_id: str = Depends(current_user)):
        ref = DatasetRef(project_id=project_id, dataset_id=dataset_id, version_id=version_id)
        if not store.authorize(user_id, ref, write=True):
            raise HTTPException(status_code=403, detail="Droits d’écriture sur le dataset requis.")
        existing = store.get_claim(claim_id)
        if not existing or existing["project_id"] != project_id or existing["dataset_id"] != dataset_id or existing["version_id"] != version_id:
            raise HTTPException(status_code=404, detail="Conclusion introuvable pour cette version de dataset.")
        if payload.status == "verified":
            op_id = existing.get("source_operation_id")
            op = store.get_operation(op_id) if op_id else None
            if not op or op.get("ref") != ref.model_dump() or op.get("status") != "succeeded":
                raise HTTPException(
                    status_code=400,
                    detail="Impossible de marquer cette conclusion comme vérifiée sans exécution réussie liée.",
                )
        updated = store.update_claim_status(claim_id, payload.status)
        return {"claim": updated}

    @app.delete("/api/projects/{project_id}/datasets/{dataset_id}/versions/{version_id}/claims/{claim_id}")
    def delete_claim(project_id: str, dataset_id: str, version_id: str,
                     claim_id: str, user_id: str = Depends(current_user)):
        ref = DatasetRef(project_id=project_id, dataset_id=dataset_id, version_id=version_id)
        if not store.authorize(user_id, ref, write=True):
            raise HTTPException(status_code=403, detail="Droits d’écriture sur le dataset requis.")
        existing = store.get_claim(claim_id)
        if not existing or existing["project_id"] != project_id or existing["dataset_id"] != dataset_id or existing["version_id"] != version_id:
            raise HTTPException(status_code=404, detail="Conclusion introuvable pour cette version de dataset.")
        return {"deleted": store.delete_claim(claim_id)}

    @app.patch("/api/projects/{project_id}/datasets/{dataset_id}/versions/{version_id}/cells/{cell_id}")
    def update_cell(project_id: str, dataset_id: str, version_id: str,
                    cell_id: str, payload: NotebookCellUpdateInput,
                    user_id: str = Depends(current_user)):
        ref = DatasetRef(project_id=project_id, dataset_id=dataset_id, version_id=version_id)
        if not store.authorize(user_id, ref, write=True):
            raise HTTPException(status_code=403, detail="Droits d’écriture sur le dataset requis.")
        existing = store.get_notebook_cell(cell_id)
        if not existing or existing["project_id"] != project_id or existing["dataset_id"] != dataset_id or existing["version_id"] != version_id:
            raise HTTPException(status_code=404, detail="Cellule introuvable pour cette version de dataset.")
        updated = store.update_notebook_cell(
            cell_id,
            title=payload.title,
            source=payload.source,
            source_operation_id=payload.source_operation_id,
            position=payload.position,
            metadata=payload.metadata,
            created_by=user_id,
            input_fingerprint=payload.input_fingerprint,
            summary=payload.summary,
        )
        return {"cell": updated}

    @app.delete("/api/projects/{project_id}/datasets/{dataset_id}/versions/{version_id}/cells/{cell_id}")
    def delete_cell(project_id: str, dataset_id: str, version_id: str,
                    cell_id: str, user_id: str = Depends(current_user)):
        ref = DatasetRef(project_id=project_id, dataset_id=dataset_id, version_id=version_id)
        if not store.authorize(user_id, ref, write=True):
            raise HTTPException(status_code=403, detail="Droits d’écriture sur le dataset requis.")
        existing = store.get_notebook_cell(cell_id)
        if not existing or existing["project_id"] != project_id or existing["dataset_id"] != dataset_id or existing["version_id"] != version_id:
            raise HTTPException(status_code=404, detail="Cellule introuvable pour cette version de dataset.")
        return {"deleted": store.delete_notebook_cell(cell_id)}

    @app.get("/api/projects/{project_id}/datasets/{dataset_id}/versions/{version_id}/cells/{cell_id}/revisions")
    def get_cell_revisions(project_id: str, dataset_id: str, version_id: str,
                           cell_id: str, user_id: str = Depends(current_user)):
        ref = DatasetRef(project_id=project_id, dataset_id=dataset_id, version_id=version_id)
        if not store.authorize(user_id, ref):
            raise HTTPException(status_code=403, detail="Accès au dataset refusé.")
        existing = store.get_notebook_cell(cell_id)
        if not existing or existing["project_id"] != project_id or existing["dataset_id"] != dataset_id or existing["version_id"] != version_id:
            raise HTTPException(status_code=404, detail="Cellule introuvable pour cette version de dataset.")
        return {"revisions": store.list_cell_revisions(cell_id)}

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
        _enforce_rate_limit(llm_limiter, f"llm:{user_id}",
                            "Trop de requêtes IA en peu de temps; patiente quelques secondes.")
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
        try:
            dataset_content = store.get_dataset(ref)["content"]
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Dataset/version introuvable.") from exc
        privacy_filter = await asyncio.to_thread(LocalPrivacyFilter.from_csv_bytes, dataset_content)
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
            allow_samples = os.getenv("DATACOACH_ALLOW_LLM_SAMPLES", "false").casefold() == "true"
            if not allow_samples and (request.include_samples or request.sample_limit):
                request = InspectRequest(ref=request.ref, include_samples=False, sample_limit=0)
            if request.ref == ref and not request.include_samples:
                return inspection
            return await cached_inspection(request, user_id)

        async def emit_agent_step(step):
            try:
                await connection["socket"].send_json({"type": "agent.step", "step": step})
            except Exception:
                pass

        async def plan_charts_tool(arguments):
            from ..agent.chart_advisor import advise_charts_for_dataset
            return await asyncio.to_thread(
                advise_charts_for_dataset,
                store,
                ref,
                target_column=arguments.get("target_column") or None,
                question=arguments.get("question") or payload.question,
                max_charts=int(arguments.get("max_charts") or 5),
            )

        capabilities = CapabilitySet(ref, inspect_cached, execute, plan_charts=plan_charts_tool)
        response = await Orchestrator(gateway, capabilities, memory,
                                      privacy_filter=privacy_filter).run(
            payload.question, inspection, on_event=emit_agent_step)
        store.save(memory)
        try:
            active_dataset_sha = (store.get_dataset(ref).get("sha256") or "").strip().lower()
        except KeyError:
            active_dataset_sha = ""
        now_iso = datetime.now(timezone.utc).isoformat()
        assistant_message_id = uuid4().hex
        enriched_ops = []
        for operation in response.operations:
            op = dict(operation)
            op_code = op.get("code") or ""
            op_code_sha = op.get("code_sha256") or compute_code_sha256(op_code)
            op_dataset_sha = (op.get("dataset_sha256") or active_dataset_sha).strip().lower()
            op["user_id"] = user_id
            op["thread_id"] = active_thread["thread_id"]
            op["message_id"] = assistant_message_id
            op["code_sha256"] = op_code_sha
            op["dataset_sha256"] = op_dataset_sha
            op["input_fingerprint"] = compute_input_fingerprint(
                language=op.get("language") or "python",
                code_sha256=op_code_sha,
                dataset_sha256=op_dataset_sha,
                parameters=op.get("parameters"),
                filters=op.get("filters"),
            )
            op.setdefault("executed_at", now_iso)
            op.setdefault("started_at", op["executed_at"])
            op.setdefault("source", "agent")
            store.save_operation(user_id, op)
            enriched_ops.append(op)
        response.operations = enriched_ops

        msg_charts = [
            chart for op in response.operations if op.get("status") == "succeeded"
            for chart in (op.get("charts") or [])
        ][:6]
        msg_kpis = [
            kpi for op in response.operations if op.get("status") == "succeeded"
            for kpi in (op.get("kpis") or [])
        ][:6]
        model_label = " · ".join(response.models_used) if response.models_used else ""
        safe_question = privacy_filter.redact_text(payload.question)
        if active_thread["title"] == "Nouvelle conversation":
            new_title = safe_question.strip().replace("\n", " ")[:58]
            if new_title:
                store.rename_thread(active_thread["thread_id"], new_title)
        user_msg = store.append_thread_message(
            uuid4().hex, active_thread["thread_id"], "user", safe_question,
        )
        assistant_msg = store.append_thread_message(
            assistant_message_id, active_thread["thread_id"], "assistant", response.answer,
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
