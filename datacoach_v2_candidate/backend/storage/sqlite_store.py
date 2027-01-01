"""Stockage SQLite local, remplaçable derrière DatasetRepository/MemoryRepository."""

import json
import sqlite3
from contextlib import contextmanager
from dataclasses import asdict
from pathlib import Path
from threading import RLock
from typing import Any
from uuid import uuid4

from ..data.contracts import DatasetRef
from ..agent.memory import AnalyticMemory, ConversationTurn


class SQLiteStore:
    def __init__(self, path: str | Path):
        self.path = Path(path).resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = RLock()
        with self._db() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS projects (
                    project_id TEXT PRIMARY KEY, owner_id TEXT NOT NULL, name TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
                CREATE TABLE IF NOT EXISTS project_members (
                    project_id TEXT NOT NULL REFERENCES projects(project_id) ON DELETE CASCADE,
                    user_id TEXT NOT NULL, role TEXT NOT NULL CHECK(role IN ('owner','editor','viewer')),
                    PRIMARY KEY(project_id,user_id));
                CREATE TABLE IF NOT EXISTS datasets (
                    project_id TEXT NOT NULL, dataset_id TEXT NOT NULL, version_id TEXT NOT NULL,
                    name TEXT NOT NULL, sha256 TEXT NOT NULL, content BLOB NOT NULL,
                    original_content BLOB,
                    parent_version_id TEXT, version_kind TEXT NOT NULL DEFAULT 'source',
                    operations_json TEXT NOT NULL DEFAULT '[]',
                    source_format TEXT, sheet_name TEXT, header_row INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY(project_id,dataset_id,version_id),
                    FOREIGN KEY(project_id) REFERENCES projects(project_id) ON DELETE CASCADE);
                CREATE TABLE IF NOT EXISTS inspections (
                    project_id TEXT NOT NULL, dataset_id TEXT NOT NULL, version_id TEXT NOT NULL,
                    payload TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY(project_id,dataset_id,version_id),
                    FOREIGN KEY(project_id,dataset_id,version_id)
                        REFERENCES datasets(project_id,dataset_id,version_id) ON DELETE CASCADE);
                CREATE TABLE IF NOT EXISTS memories (
                    project_id TEXT NOT NULL, dataset_id TEXT NOT NULL, payload TEXT NOT NULL,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY(project_id,dataset_id));
                CREATE TABLE IF NOT EXISTS operations (
                    operation_id TEXT PRIMARY KEY, project_id TEXT NOT NULL, dataset_id TEXT NOT NULL,
                    version_id TEXT NOT NULL, user_id TEXT NOT NULL, payload TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
                CREATE INDEX IF NOT EXISTS operations_dataset_idx
                    ON operations(project_id,dataset_id,version_id,created_at);
                CREATE TABLE IF NOT EXISTS threads (
                    thread_id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL,
                    dataset_id TEXT NOT NULL,
                    version_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
                CREATE INDEX IF NOT EXISTS threads_dataset_idx
                    ON threads(project_id,dataset_id,version_id,updated_at DESC);
                CREATE TABLE IF NOT EXISTS thread_messages (
                    message_id TEXT PRIMARY KEY,
                    thread_id TEXT NOT NULL REFERENCES threads(thread_id) ON DELETE CASCADE,
                    role TEXT NOT NULL CHECK(role IN ('user','assistant')),
                    content TEXT NOT NULL,
                    model TEXT NOT NULL DEFAULT '',
                    operations_json TEXT NOT NULL DEFAULT '[]',
                    charts_json TEXT NOT NULL DEFAULT '[]',
                    kpis_json TEXT NOT NULL DEFAULT '[]',
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
                CREATE INDEX IF NOT EXISTS thread_messages_thread_idx
                    ON thread_messages(thread_id,created_at);
                CREATE TABLE IF NOT EXISTS semantic_overrides (
                    project_id TEXT NOT NULL,
                    dataset_id TEXT NOT NULL,
                    version_id TEXT NOT NULL,
                    column_name TEXT NOT NULL,
                    role TEXT,
                    unit TEXT NOT NULL DEFAULT '',
                    description TEXT NOT NULL DEFAULT '',
                    confirmed INTEGER NOT NULL DEFAULT 1,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY(project_id,dataset_id,version_id,column_name));
                CREATE TABLE IF NOT EXISTS notebook_blocks (
                    block_id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL,
                    dataset_id TEXT NOT NULL,
                    version_id TEXT NOT NULL,
                    position INTEGER NOT NULL DEFAULT 0,
                    block_type TEXT NOT NULL CHECK(block_type IN ('markdown','python_chart','kpi_card','table')),
                    title TEXT NOT NULL DEFAULT '',
                    payload TEXT NOT NULL DEFAULT '{}',
                    show_code INTEGER NOT NULL DEFAULT 1,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
                CREATE INDEX IF NOT EXISTS notebook_blocks_dataset_idx
                    ON notebook_blocks(project_id,dataset_id,version_id,position);
                CREATE TABLE IF NOT EXISTS users (
                    user_id TEXT PRIMARY KEY,
                    email TEXT NOT NULL UNIQUE,
                    display_name TEXT NOT NULL DEFAULT '',
                    password_hash TEXT NOT NULL,
                    is_active INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
                CREATE TABLE IF NOT EXISTS auth_sessions (
                    session_id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    expires_at TEXT NOT NULL,
                    revoked_at TEXT);
                CREATE INDEX IF NOT EXISTS auth_sessions_user_idx
                    ON auth_sessions(user_id,revoked_at);
                CREATE TABLE IF NOT EXISTS notebook_cells (
                    cell_id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL,
                    dataset_id TEXT NOT NULL,
                    version_id TEXT NOT NULL,
                    position INTEGER NOT NULL DEFAULT 0,
                    cell_type TEXT NOT NULL CHECK(cell_type IN ('python','sql','text','result')),
                    title TEXT NOT NULL DEFAULT '',
                    source TEXT NOT NULL DEFAULT '',
                    source_operation_id TEXT,
                    parent_cell_id TEXT,
                    metadata_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
                CREATE INDEX IF NOT EXISTS notebook_cells_dataset_idx
                    ON notebook_cells(project_id,dataset_id,version_id,position);
                CREATE TABLE IF NOT EXISTS cell_revisions (
                    revision_id TEXT PRIMARY KEY,
                    cell_id TEXT NOT NULL REFERENCES notebook_cells(cell_id) ON DELETE CASCADE,
                    revision_number INTEGER NOT NULL DEFAULT 1,
                    source TEXT NOT NULL DEFAULT '',
                    source_operation_id TEXT,
                    input_fingerprint TEXT,
                    summary TEXT NOT NULL DEFAULT '',
                    created_by TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
                CREATE INDEX IF NOT EXISTS cell_revisions_cell_idx
                    ON cell_revisions(cell_id,revision_number);
                CREATE TABLE IF NOT EXISTS cell_dependencies (
                    project_id TEXT NOT NULL,
                    dataset_id TEXT NOT NULL,
                    version_id TEXT NOT NULL,
                    upstream_cell_id TEXT NOT NULL REFERENCES notebook_cells(cell_id) ON DELETE CASCADE,
                    downstream_cell_id TEXT NOT NULL REFERENCES notebook_cells(cell_id) ON DELETE CASCADE,
                    link_kind TEXT NOT NULL DEFAULT 'data' CHECK(link_kind IN ('data','parameter','chart','conclusion')),
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY(upstream_cell_id, downstream_cell_id));
                CREATE INDEX IF NOT EXISTS cell_dependencies_scope_idx
                    ON cell_dependencies(project_id,dataset_id,version_id);
                CREATE TABLE IF NOT EXISTS verified_claims (
                    claim_id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL,
                    dataset_id TEXT NOT NULL,
                    version_id TEXT NOT NULL,
                    statement TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'unsupported' CHECK(status IN ('verified','needs_review','unsupported')),
                    evidence_json TEXT NOT NULL DEFAULT '[]',
                    source_cell_id TEXT,
                    source_operation_id TEXT,
                    created_by TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
                CREATE INDEX IF NOT EXISTS verified_claims_scope_idx
                    ON verified_claims(project_id,dataset_id,version_id);
            """)
            columns = {row["name"] for row in db.execute("PRAGMA table_info(datasets)")}
            if "original_content" not in columns:
                db.execute("ALTER TABLE datasets ADD COLUMN original_content BLOB")
            if "parent_version_id" not in columns:
                db.execute("ALTER TABLE datasets ADD COLUMN parent_version_id TEXT")
            if "version_kind" not in columns:
                db.execute("ALTER TABLE datasets ADD COLUMN version_kind TEXT NOT NULL DEFAULT 'source'")
            if "operations_json" not in columns:
                db.execute("ALTER TABLE datasets ADD COLUMN operations_json TEXT NOT NULL DEFAULT '[]'")
            if "source_format" not in columns:
                db.execute("ALTER TABLE datasets ADD COLUMN source_format TEXT")
            if "sheet_name" not in columns:
                db.execute("ALTER TABLE datasets ADD COLUMN sheet_name TEXT")
            if "header_row" not in columns:
                db.execute("ALTER TABLE datasets ADD COLUMN header_row INTEGER NOT NULL DEFAULT 1")
            op_columns = {row["name"] for row in db.execute("PRAGMA table_info(operations)")}
            for col_name in (
                "thread_id", "message_id", "language", "status",
                "code_sha256", "dataset_sha256", "input_fingerprint", "executed_at",
            ):
                if col_name not in op_columns:
                    db.execute(f"ALTER TABLE operations ADD COLUMN {col_name} TEXT")
            db.execute(
                "CREATE INDEX IF NOT EXISTS operations_fingerprint_idx "
                "ON operations(project_id,dataset_id,input_fingerprint)"
            )

    def _connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA busy_timeout=10000")
        return db

    @contextmanager
    def _db(self):
        db = self._connect()
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def create_project(self, project_id: str, owner_id: str, name: str):
        with self._lock, self._db() as db:
            db.execute("INSERT INTO projects(project_id,owner_id,name) VALUES(?,?,?)",
                       (project_id, owner_id, name))
            db.execute("INSERT INTO project_members(project_id,user_id,role) VALUES(?,?,'owner')",
                       (project_id, owner_id))

    def rename_project(self, project_id: str, name: str) -> bool:
        with self._lock, self._db() as db:
            cursor = db.execute("UPDATE projects SET name=? WHERE project_id=?", (name, project_id))
            return cursor.rowcount > 0

    def delete_project(self, project_id: str) -> bool:
        with self._lock, self._db() as db:
            db.execute("DELETE FROM verified_claims WHERE project_id=?", (project_id,))
            db.execute("DELETE FROM cell_dependencies WHERE project_id=?", (project_id,))
            db.execute("DELETE FROM notebook_cells WHERE project_id=?", (project_id,))
            db.execute("DELETE FROM notebook_blocks WHERE project_id=?", (project_id,))
            db.execute("DELETE FROM semantic_overrides WHERE project_id=?", (project_id,))
            db.execute("DELETE FROM threads WHERE project_id=?", (project_id,))
            db.execute("DELETE FROM memories WHERE project_id=?", (project_id,))
            db.execute("DELETE FROM operations WHERE project_id=?", (project_id,))
            cursor = db.execute("DELETE FROM projects WHERE project_id=?", (project_id,))
            return cursor.rowcount > 0

    def add_member(self, project_id: str, user_id: str, role: str):
        if role not in {"editor", "viewer"}:
            raise ValueError("Rôle de membre invalide.")
        with self._lock, self._db() as db:
            db.execute("INSERT INTO project_members(project_id,user_id,role) VALUES(?,?,?) "
                       "ON CONFLICT(project_id,user_id) DO UPDATE SET role=excluded.role",
                       (project_id, user_id, role))

    def list_project_members(self, project_id: str) -> list[dict[str, Any]]:
        with self._db() as db:
            rows = db.execute(
                "SELECT m.project_id, m.user_id, m.role, "
                "COALESCE(u.email, '') AS email, "
                "COALESCE(u.display_name, m.user_id) AS display_name "
                "FROM project_members m "
                "LEFT JOIN users u ON u.user_id = m.user_id "
                "WHERE m.project_id=? "
                "ORDER BY CASE m.role WHEN 'owner' THEN 0 WHEN 'editor' THEN 1 ELSE 2 END, display_name ASC",
                (project_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def remove_member(self, project_id: str, user_id: str) -> bool:
        with self._lock, self._db() as db:
            cursor = db.execute(
                "DELETE FROM project_members WHERE project_id=? AND user_id=? AND role != 'owner'",
                (project_id, user_id),
            )
            return cursor.rowcount > 0

    # ---------- Authentication (users & DB-backed sessions) ----------

    @staticmethod
    def _public_user(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "user_id": row["user_id"],
            "email": row["email"],
            "display_name": row["display_name"],
            "is_active": bool(row["is_active"]),
            "created_at": row["created_at"],
        }

    def create_user(self, user_id: str, email: str, display_name: str,
                    password_hash: str) -> dict[str, Any]:
        clean_email = (email or "").strip().lower()
        clean_name = (display_name or "").strip()[:120] or clean_email.split("@")[0]
        if not clean_email or "@" not in clean_email:
            raise ValueError("Adresse e-mail invalide.")
        with self._lock, self._db() as db:
            db.execute(
                "INSERT INTO users(user_id,email,display_name,password_hash) VALUES(?,?,?,?)",
                (user_id, clean_email, clean_name, password_hash),
            )
            row = db.execute(
                "SELECT user_id,email,display_name,is_active,created_at FROM users WHERE user_id=?",
                (user_id,),
            ).fetchone()
        return self._public_user(row)

    def get_user_by_email(self, email: str) -> dict[str, Any] | None:
        clean_email = (email or "").strip().lower()
        if not clean_email:
            return None
        with self._db() as db:
            row = db.execute(
                "SELECT user_id,email,display_name,password_hash,is_active,created_at "
                "FROM users WHERE email=?",
                (clean_email,),
            ).fetchone()
        if not row:
            return None
        return {
            "user_id": row["user_id"],
            "email": row["email"],
            "display_name": row["display_name"],
            "password_hash": row["password_hash"],
            "is_active": bool(row["is_active"]),
            "created_at": row["created_at"],
        }

    def get_user_by_id(self, user_id: str) -> dict[str, Any] | None:
        if not user_id:
            return None
        with self._db() as db:
            row = db.execute(
                "SELECT user_id,email,display_name,is_active,created_at "
                "FROM users WHERE user_id=?",
                (user_id,),
            ).fetchone()
        return self._public_user(row) if row else None

    def create_auth_session(self, session_id: str, user_id: str, expires_at: str) -> None:
        with self._lock, self._db() as db:
            db.execute(
                "INSERT INTO auth_sessions(session_id,user_id,expires_at) VALUES(?,?,?)",
                (session_id, user_id, expires_at),
            )

    def get_auth_session(self, session_id: str) -> dict[str, Any] | None:
        if not session_id:
            return None
        with self._db() as db:
            row = db.execute(
                "SELECT s.session_id, s.user_id, s.expires_at, s.revoked_at, u.is_active "
                "FROM auth_sessions s "
                "JOIN users u ON u.user_id = s.user_id "
                "WHERE s.session_id=?",
                (session_id,),
            ).fetchone()
        return dict(row) if row else None

    def revoke_auth_session(self, session_id: str) -> bool:
        if not session_id:
            return False
        with self._lock, self._db() as db:
            cursor = db.execute(
                "UPDATE auth_sessions SET revoked_at=CURRENT_TIMESTAMP "
                "WHERE session_id=? AND revoked_at IS NULL",
                (session_id,),
            )
            return cursor.rowcount > 0

    def revoke_user_sessions(self, user_id: str) -> int:
        with self._lock, self._db() as db:
            cursor = db.execute(
                "UPDATE auth_sessions SET revoked_at=CURRENT_TIMESTAMP "
                "WHERE user_id=? AND revoked_at IS NULL",
                (user_id,),
            )
            return cursor.rowcount

    def authorize(self, user_id: str, ref: DatasetRef, write: bool = False):
        with self._db() as db:
            row = db.execute("SELECT role FROM project_members WHERE project_id=? AND user_id=?",
                             (ref.project_id, user_id)).fetchone()
            if not row:
                return False
            if write and row["role"] == "viewer":
                return False
            return True

    def save_dataset(self, ref: DatasetRef, name: str, sha256: str, content: bytes,
                     original_content: bytes | None = None,
                     parent_version_id: str | None = None,
                     version_kind: str = "source",
                     operations: list[dict[str, Any]] | None = None,
                     source_format: str | None = None,
                     sheet_name: str | None = None,
                     header_row: int = 1):
        if version_kind not in {"source", "prepared"}:
            raise ValueError("Type de version invalide.")
        with self._lock, self._db() as db:
            db.execute("INSERT INTO datasets(project_id,dataset_id,version_id,name,sha256,content,original_content,"
                       "parent_version_id,version_kind,operations_json) VALUES(?,?,?,?,?,?,?,?,?,?)",
                       (ref.project_id, ref.dataset_id, ref.version_id, name, sha256,
                        sqlite3.Binary(content),
                        sqlite3.Binary(original_content if original_content is not None else content),
                        parent_version_id, version_kind,
                        json.dumps(operations or [], ensure_ascii=False, separators=(",", ":"))))
            db.execute("UPDATE datasets SET source_format=?,sheet_name=?,header_row=? WHERE project_id=? "
                       "AND dataset_id=? AND version_id=?",
                       (source_format, sheet_name, header_row, ref.project_id,
                        ref.dataset_id, ref.version_id))

    def get_dataset(self, ref: DatasetRef):
        with self._db() as db:
            row = db.execute("SELECT name,sha256,content,original_content,parent_version_id,version_kind,"
                             "operations_json,source_format,sheet_name,header_row,created_at FROM datasets "
                             "WHERE project_id=? AND dataset_id=? AND version_id=?",
                             (ref.project_id, ref.dataset_id, ref.version_id)).fetchone()
        if not row:
            raise KeyError("Dataset/version introuvable.")
        content = bytes(row["content"])
        return {"ref": ref, "name": row["name"], "sha256": row["sha256"],
                "content": content,
                "original_content": bytes(row["original_content"] or content),
                "parent_version_id": row["parent_version_id"],
                "version_kind": row["version_kind"],
                "operations": json.loads(row["operations_json"] or "[]"),
                "source_format": row["source_format"], "sheet_name": row["sheet_name"],
                "header_row": row["header_row"],
                "created_at": row["created_at"]}

    def save_inspection(self, ref: DatasetRef, payload: dict[str, Any]):
        with self._lock, self._db() as db:
            db.execute("INSERT INTO inspections(project_id,dataset_id,version_id,payload) "
                       "VALUES(?,?,?,?) ON CONFLICT(project_id,dataset_id,version_id) "
                       "DO UPDATE SET payload=excluded.payload,created_at=CURRENT_TIMESTAMP",
                       (ref.project_id, ref.dataset_id, ref.version_id,
                        json.dumps(payload, ensure_ascii=False, separators=(",", ":"))))

    def get_inspection(self, ref: DatasetRef):
        with self._db() as db:
            row = db.execute("SELECT payload FROM inspections WHERE project_id=? "
                             "AND dataset_id=? AND version_id=?",
                             (ref.project_id, ref.dataset_id, ref.version_id)).fetchone()
        return json.loads(row["payload"]) if row else None

    def list_projects(self, user_id: str):
        with self._db() as db:
            rows = db.execute("SELECT p.project_id,p.name,m.role,p.created_at "
                              "FROM projects p JOIN project_members m USING(project_id) "
                              "WHERE m.user_id=? ORDER BY p.created_at DESC", (user_id,)).fetchall()
        return [dict(row) for row in rows]

    def list_datasets(self, project_id: str):
        with self._db() as db:
            rows = db.execute("SELECT dataset_id,version_id,name,sha256,parent_version_id,version_kind,"
                              "operations_json,source_format,sheet_name,header_row,created_at FROM datasets "
                              "WHERE project_id=? ORDER BY created_at DESC", (project_id,)).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            item["operations"] = json.loads(item.pop("operations_json") or "[]")
            result.append(item)
        return result

    def find_dataset_by_sha256(self, project_id: str, sha256: str) -> dict[str, Any] | None:
        clean = (sha256 or "").strip().lower()
        if not clean:
            return None
        with self._db() as db:
            row = db.execute(
                "SELECT project_id,dataset_id,version_id,name,sha256,version_kind,source_format,created_at "
                "FROM datasets WHERE project_id=? AND LOWER(sha256)=? "
                "ORDER BY created_at DESC LIMIT 1",
                (project_id, clean),
            ).fetchone()
        return dict(row) if row else None

    def rename_dataset(self, project_id: str, dataset_id: str, name: str) -> int:
        clean_name = (name or "").strip()[:200]
        if not clean_name:
            raise ValueError("Le nom du dataset ne peut pas être vide.")
        with self._lock, self._db() as db:
            cursor = db.execute(
                "UPDATE datasets SET name=? WHERE project_id=? AND dataset_id=?",
                (clean_name, project_id, dataset_id),
            )
            return cursor.rowcount

    def delete_dataset_version(self, project_id: str, dataset_id: str, version_id: str) -> bool:
        with self._lock, self._db() as db:
            db.execute(
                "DELETE FROM verified_claims WHERE project_id=? AND dataset_id=? AND version_id=?",
                (project_id, dataset_id, version_id),
            )
            db.execute(
                "DELETE FROM cell_dependencies WHERE project_id=? AND dataset_id=? AND version_id=?",
                (project_id, dataset_id, version_id),
            )
            db.execute(
                "DELETE FROM notebook_cells WHERE project_id=? AND dataset_id=? AND version_id=?",
                (project_id, dataset_id, version_id),
            )
            db.execute(
                "DELETE FROM notebook_blocks WHERE project_id=? AND dataset_id=? AND version_id=?",
                (project_id, dataset_id, version_id),
            )
            db.execute(
                "DELETE FROM semantic_overrides WHERE project_id=? AND dataset_id=? AND version_id=?",
                (project_id, dataset_id, version_id),
            )
            db.execute(
                "DELETE FROM threads WHERE project_id=? AND dataset_id=? AND version_id=?",
                (project_id, dataset_id, version_id),
            )
            db.execute(
                "DELETE FROM operations WHERE project_id=? AND dataset_id=? AND version_id=?",
                (project_id, dataset_id, version_id),
            )
            cursor = db.execute(
                "DELETE FROM datasets WHERE project_id=? AND dataset_id=? AND version_id=?",
                (project_id, dataset_id, version_id),
            )
            remaining = db.execute(
                "SELECT COUNT(*) FROM datasets WHERE project_id=? AND dataset_id=?",
                (project_id, dataset_id),
            ).fetchone()[0]
            if remaining == 0:
                db.execute(
                    "DELETE FROM memories WHERE project_id=? AND dataset_id=?",
                    (project_id, dataset_id),
                )
            return cursor.rowcount > 0

    def save(self, memory: AnalyticMemory):
        payload = asdict(memory)
        with self._lock, self._db() as db:
            db.execute("INSERT INTO memories(project_id,dataset_id,payload) VALUES(?,?,?) "
                       "ON CONFLICT(project_id,dataset_id) DO UPDATE SET payload=excluded.payload, "
                       "updated_at=CURRENT_TIMESTAMP", (memory.project_id, memory.dataset_id,
                                                        json.dumps(payload, ensure_ascii=False, default=str)))

    def load(self, project_id: str, dataset_id: str | None):
        with self._db() as db:
            row = db.execute("SELECT payload FROM memories WHERE project_id=? AND dataset_id=?",
                             (project_id, dataset_id)).fetchone()
        if not row:
            return None
        data = json.loads(row["payload"])
        data["conversation"] = [ConversationTurn(**turn) for turn in data.get("conversation", [])]
        return AnalyticMemory(**data)

    def save_operation(self, user_id: str, operation: dict[str, Any]):
        ref = DatasetRef.model_validate(operation.get("ref"))
        enriched = dict(operation)
        enriched.setdefault("user_id", user_id)
        op_id = enriched["operation_id"]
        with self._lock, self._db() as db:
            existing = db.execute(
                "SELECT project_id, dataset_id, version_id, user_id FROM operations WHERE operation_id=?",
                (op_id,),
            ).fetchone()
            if existing is not None:
                if (existing["project_id"], existing["dataset_id"], existing["version_id"]) != (
                    ref.project_id, ref.dataset_id, ref.version_id
                ) or existing["user_id"] != user_id:
                    raise PermissionError("Conflit d’identifiant d’opération sur une autre ressource ou utilisateur.")
            db.execute(
                "INSERT INTO operations("
                "operation_id,project_id,dataset_id,version_id,user_id,"
                "thread_id,message_id,language,status,code_sha256,"
                "dataset_sha256,input_fingerprint,executed_at,payload) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?) "
                "ON CONFLICT(operation_id) DO UPDATE SET "
                "thread_id=excluded.thread_id, message_id=excluded.message_id, "
                "language=excluded.language, status=excluded.status, "
                "code_sha256=excluded.code_sha256, dataset_sha256=excluded.dataset_sha256, "
                "input_fingerprint=excluded.input_fingerprint, executed_at=excluded.executed_at, "
                "payload=excluded.payload",
                (
                    op_id, ref.project_id, ref.dataset_id, ref.version_id, user_id,
                    enriched.get("thread_id"), enriched.get("message_id"),
                    enriched.get("language"), enriched.get("status"),
                    enriched.get("code_sha256"), enriched.get("dataset_sha256"),
                    enriched.get("input_fingerprint"), enriched.get("executed_at"),
                    json.dumps(enriched, ensure_ascii=False, default=str),
                ),
            )

    def get_operation(self, operation_id: str) -> dict[str, Any] | None:
        if not operation_id:
            return None
        with self._db() as db:
            row = db.execute(
                "SELECT user_id, thread_id, message_id, created_at, payload "
                "FROM operations WHERE operation_id=?",
                (operation_id,),
            ).fetchone()
        if not row:
            return None
        payload = json.loads(row["payload"])
        payload.setdefault("user_id", row["user_id"])
        if row["thread_id"]:
            payload.setdefault("thread_id", row["thread_id"])
        if row["message_id"]:
            payload.setdefault("message_id", row["message_id"])
        payload.setdefault("created_at", row["created_at"])
        return payload

    def list_operations_by_thread(self, thread_id: str, limit: int = 50) -> list[dict[str, Any]]:
        with self._db() as db:
            rows = db.execute(
                "SELECT payload FROM operations WHERE thread_id=? "
                "ORDER BY created_at ASC LIMIT ?",
                (thread_id, max(1, min(limit, 100))),
            ).fetchall()
        return [json.loads(row["payload"]) for row in rows]

    def list_operations(self, project_id: str, dataset_id: str, version_id: str, limit: int = 30):
        with self._db() as db:
            rows = db.execute(
                "SELECT payload FROM operations WHERE project_id=? AND dataset_id=? AND version_id=? "
                "ORDER BY created_at DESC LIMIT ?",
                (project_id, dataset_id, version_id, max(1, min(limit, 100))),
            ).fetchall()
        return [json.loads(row["payload"]) for row in reversed(rows)]

    # ---------- Modular notebook blocks (Étape 5) ----------

    def list_notebook_blocks(self, project_id: str, dataset_id: str,
                             version_id: str) -> list[dict[str, Any]]:
        with self._db() as db:
            rows = db.execute(
                "SELECT block_id,project_id,dataset_id,version_id,position,block_type,"
                "title,payload,show_code,updated_at "
                "FROM notebook_blocks WHERE project_id=? AND dataset_id=? AND version_id=? "
                "ORDER BY position ASC, updated_at ASC",
                (project_id, dataset_id, version_id),
            ).fetchall()
        blocks = []
        for row in rows:
            try:
                parsed = json.loads(row["payload"] or "{}")
            except (TypeError, ValueError):
                parsed = {}
            blocks.append({
                "block_id": row["block_id"],
                "project_id": row["project_id"],
                "dataset_id": row["dataset_id"],
                "version_id": row["version_id"],
                "position": int(row["position"]),
                "block_type": row["block_type"],
                "title": row["title"],
                "payload": parsed if isinstance(parsed, dict) else {},
                "show_code": bool(row["show_code"]),
                "updated_at": row["updated_at"],
            })
        return blocks

    def save_notebook_blocks(self, project_id: str, dataset_id: str, version_id: str,
                             blocks: list[dict[str, Any]]) -> list[dict[str, Any]]:
        allowed_types = {"markdown", "python_chart", "kpi_card", "table"}
        with self._lock, self._db() as db:
            existing_rows = db.execute(
                "SELECT block_id, project_id, dataset_id, version_id FROM notebook_blocks "
                "WHERE project_id=? AND dataset_id=? AND version_id=?",
                (project_id, dataset_id, version_id),
            ).fetchall()
            db.execute(
                "DELETE FROM notebook_blocks WHERE project_id=? AND dataset_id=? AND version_id=?",
                (project_id, dataset_id, version_id),
            )
            for idx, item in enumerate(blocks[:100]):
                block_type = str(item.get("block_type") or "")
                if block_type not in allowed_types:
                    raise ValueError(f"Type de bloc invalide : {block_type}")
                block_id = str(item.get("block_id") or "").strip()[:128]
                if not block_id:
                    raise ValueError("Identifiant de bloc requis.")
                conflict = db.execute(
                    "SELECT project_id, dataset_id, version_id FROM notebook_blocks WHERE block_id=?",
                    (block_id,),
                ).fetchone()
                if conflict is not None and (
                    conflict["project_id"], conflict["dataset_id"], conflict["version_id"]
                ) != (project_id, dataset_id, version_id):
                    raise PermissionError("Conflit d’identifiant de bloc avec une autre ressource.")
                title = str(item.get("title") or "").strip()[:160]
                payload = item.get("payload") if isinstance(item.get("payload"), dict) else {}
                show_code = 1 if item.get("show_code", True) else 0
                db.execute(
                    "INSERT INTO notebook_blocks("
                    "block_id,project_id,dataset_id,version_id,position,block_type,"
                    "title,payload,show_code,updated_at) "
                    "VALUES(?,?,?,?,?,?,?,?,?,CURRENT_TIMESTAMP)",
                    (block_id, project_id, dataset_id, version_id, idx, block_type,
                     title, json.dumps(payload, ensure_ascii=False, default=str), show_code),
                )
        return self.list_notebook_blocks(project_id, dataset_id, version_id)

    # ---------- Persistent analysis cells & revisions (Étape 2) ----------

    @staticmethod
    def _row_to_cell(row: sqlite3.Row) -> dict[str, Any]:
        try:
            meta = json.loads(row["metadata_json"] or "{}")
        except (TypeError, ValueError):
            meta = {}
        return {
            "cell_id": row["cell_id"],
            "project_id": row["project_id"],
            "dataset_id": row["dataset_id"],
            "version_id": row["version_id"],
            "position": int(row["position"]),
            "cell_type": row["cell_type"],
            "title": row["title"],
            "source": row["source"],
            "source_operation_id": row["source_operation_id"],
            "parent_cell_id": row["parent_cell_id"],
            "metadata": meta if isinstance(meta, dict) else {},
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def list_notebook_cells(self, project_id: str, dataset_id: str,
                            version_id: str) -> list[dict[str, Any]]:
        with self._db() as db:
            rows = db.execute(
                "SELECT cell_id,project_id,dataset_id,version_id,position,cell_type,"
                "title,source,source_operation_id,parent_cell_id,metadata_json,"
                "created_at,updated_at "
                "FROM notebook_cells WHERE project_id=? AND dataset_id=? AND version_id=? "
                "ORDER BY position ASC, created_at ASC",
                (project_id, dataset_id, version_id),
            ).fetchall()
        return [self._row_to_cell(row) for row in rows]

    def get_notebook_cell(self, cell_id: str) -> dict[str, Any] | None:
        with self._db() as db:
            row = db.execute(
                "SELECT cell_id,project_id,dataset_id,version_id,position,cell_type,"
                "title,source,source_operation_id,parent_cell_id,metadata_json,"
                "created_at,updated_at FROM notebook_cells WHERE cell_id=?",
                (cell_id,),
            ).fetchone()
        return self._row_to_cell(row) if row else None

    def create_notebook_cell(
        self,
        project_id: str,
        dataset_id: str,
        version_id: str,
        *,
        cell_id: str | None = None,
        cell_type: str,
        title: str = "",
        source: str = "",
        source_operation_id: str | None = None,
        parent_cell_id: str | None = None,
        position: int | None = None,
        metadata: dict[str, Any] | None = None,
        created_by: str = "",
        input_fingerprint: str | None = None,
        summary: str = "Création initiale",
    ) -> dict[str, Any]:
        allowed = {"python", "sql", "text", "result"}
        if cell_type not in allowed:
            raise ValueError(f"Type de cellule invalide : {cell_type}")
        cid = (cell_id or uuid4().hex).strip()[:128]
        clean_title = str(title or "").strip()[:200]
        clean_source = str(source or "")
        meta = metadata if isinstance(metadata, dict) else {}
        with self._lock, self._db() as db:
            conflict = db.execute(
                "SELECT project_id, dataset_id, version_id FROM notebook_cells WHERE cell_id=?",
                (cid,),
            ).fetchone()
            if conflict is not None:
                raise PermissionError("Identifiant de cellule déjà utilisé.")
            if parent_cell_id:
                parent_ok = db.execute(
                    "SELECT 1 FROM notebook_cells WHERE cell_id=? AND project_id=? AND dataset_id=? AND version_id=?",
                    (parent_cell_id, project_id, dataset_id, version_id),
                ).fetchone()
                if not parent_ok:
                    raise ValueError("Cellule parente introuvable dans cette version de dataset.")
            if source_operation_id:
                op_ok = db.execute(
                    "SELECT 1 FROM operations WHERE operation_id=? AND project_id=? AND dataset_id=? AND version_id=?",
                    (source_operation_id, project_id, dataset_id, version_id),
                ).fetchone()
                if not op_ok:
                    raise ValueError("Opération source introuvable dans cette version de dataset.")
            if position is None:
                row = db.execute(
                    "SELECT COALESCE(MAX(position), -1) + 1 AS next_pos "
                    "FROM notebook_cells WHERE project_id=? AND dataset_id=? AND version_id=?",
                    (project_id, dataset_id, version_id),
                ).fetchone()
                pos = int(row["next_pos"]) if row else 0
            else:
                pos = max(0, int(position))
            db.execute(
                "INSERT INTO notebook_cells("
                "cell_id,project_id,dataset_id,version_id,position,cell_type,"
                "title,source,source_operation_id,parent_cell_id,metadata_json,"
                "created_at,updated_at) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)",
                (
                    cid, project_id, dataset_id, version_id, pos, cell_type,
                    clean_title, clean_source, source_operation_id, parent_cell_id,
                    json.dumps(meta, ensure_ascii=False, default=str),
                ),
            )
            db.execute(
                "INSERT INTO cell_revisions("
                "revision_id,cell_id,revision_number,source,source_operation_id,"
                "input_fingerprint,summary,created_by,created_at) "
                "VALUES(?,?,?,?,?,?,?,?,CURRENT_TIMESTAMP)",
                (
                    uuid4().hex, cid, 1, clean_source, source_operation_id,
                    input_fingerprint, str(summary or "Création initiale")[:240], str(created_by or "")[:128],
                ),
            )
        return self.get_notebook_cell(cid)  # type: ignore[return-value]

    def update_notebook_cell(
        self,
        cell_id: str,
        *,
        title: str | None = None,
        source: str | None = None,
        source_operation_id: str | None = None,
        position: int | None = None,
        metadata: dict[str, Any] | None = None,
        created_by: str = "",
        input_fingerprint: str | None = None,
        summary: str = "Mise à jour",
    ) -> dict[str, Any] | None:
        with self._lock, self._db() as db:
            row = db.execute(
                "SELECT cell_id,title,source,source_operation_id,position,metadata_json "
                "FROM notebook_cells WHERE cell_id=?",
                (cell_id,),
            ).fetchone()
            if not row:
                return None
            new_title = row["title"] if title is None else str(title).strip()[:200]
            new_source = row["source"] if source is None else str(source)
            new_op_id = row["source_operation_id"] if source_operation_id is None else source_operation_id
            new_pos = int(row["position"]) if position is None else max(0, int(position))
            new_meta_json = (
                row["metadata_json"]
                if metadata is None
                else json.dumps(metadata if isinstance(metadata, dict) else {}, ensure_ascii=False, default=str)
            )
            db.execute(
                "UPDATE notebook_cells SET title=?,source=?,source_operation_id=?,"
                "position=?,metadata_json=?,updated_at=CURRENT_TIMESTAMP WHERE cell_id=?",
                (new_title, new_source, new_op_id, new_pos, new_meta_json, cell_id),
            )
            if new_source != row["source"] or new_op_id != row["source_operation_id"]:
                rev_row = db.execute(
                    "SELECT COALESCE(MAX(revision_number), 0) + 1 AS next_rev "
                    "FROM cell_revisions WHERE cell_id=?",
                    (cell_id,),
                ).fetchone()
                next_rev = int(rev_row["next_rev"]) if rev_row else 1
                db.execute(
                    "INSERT INTO cell_revisions("
                    "revision_id,cell_id,revision_number,source,source_operation_id,"
                    "input_fingerprint,summary,created_by,created_at) "
                    "VALUES(?,?,?,?,?,?,?,?,CURRENT_TIMESTAMP)",
                    (
                        uuid4().hex, cell_id, next_rev, new_source, new_op_id,
                        input_fingerprint, str(summary or "Mise à jour")[:240], str(created_by or "")[:128],
                    ),
                )
        return self.get_notebook_cell(cell_id)

    def delete_notebook_cell(self, cell_id: str) -> bool:
        with self._lock, self._db() as db:
            cursor = db.execute("DELETE FROM notebook_cells WHERE cell_id=?", (cell_id,))
            return cursor.rowcount > 0

    def list_cell_revisions(self, cell_id: str) -> list[dict[str, Any]]:
        with self._db() as db:
            rows = db.execute(
                "SELECT revision_id,cell_id,revision_number,source,source_operation_id,"
                "input_fingerprint,summary,created_by,created_at "
                "FROM cell_revisions WHERE cell_id=? ORDER BY revision_number DESC",
                (cell_id,),
            ).fetchall()
        return [
            {
                "revision_id": row["revision_id"],
                "cell_id": row["cell_id"],
                "revision_number": int(row["revision_number"]),
                "source": row["source"],
                "source_operation_id": row["source_operation_id"],
                "input_fingerprint": row["input_fingerprint"],
                "summary": row["summary"],
                "created_by": row["created_by"],
                "created_at": row["created_at"],
            }
            for row in rows
        ]

    # ---------- Cell dependencies & reproducibility DAG (Étape 3) ----------

    def list_cell_dependencies(self, project_id: str, dataset_id: str,
                               version_id: str) -> list[dict[str, Any]]:
        with self._db() as db:
            rows = db.execute(
                "SELECT upstream_cell_id,downstream_cell_id,link_kind,created_at "
                "FROM cell_dependencies "
                "WHERE project_id=? AND dataset_id=? AND version_id=? "
                "ORDER BY created_at ASC",
                (project_id, dataset_id, version_id),
            ).fetchall()
        return [
            {
                "upstream_cell_id": row["upstream_cell_id"],
                "downstream_cell_id": row["downstream_cell_id"],
                "link_kind": row["link_kind"],
                "created_at": row["created_at"],
            }
            for row in rows
        ]

    def add_cell_dependency(
        self,
        project_id: str,
        dataset_id: str,
        version_id: str,
        upstream_cell_id: str,
        downstream_cell_id: str,
        link_kind: str = "data",
    ) -> dict[str, Any]:
        allowed_kinds = {"data", "parameter", "chart", "conclusion"}
        if link_kind not in allowed_kinds:
            raise ValueError(f"Type de lien invalide : {link_kind}")
        if upstream_cell_id == downstream_cell_id:
            raise ValueError("Une cellule ne peut pas dépendre d'elle-même.")
        with self._lock, self._db() as db:
            for cid in (upstream_cell_id, downstream_cell_id):
                row = db.execute(
                    "SELECT 1 FROM notebook_cells "
                    "WHERE cell_id=? AND project_id=? AND dataset_id=? AND version_id=?",
                    (cid, project_id, dataset_id, version_id),
                ).fetchone()
                if not row:
                    raise ValueError(f"Cellule introuvable dans cette version : {cid}")
            existing_rows = db.execute(
                "SELECT upstream_cell_id,downstream_cell_id FROM cell_dependencies "
                "WHERE project_id=? AND dataset_id=? AND version_id=?",
                (project_id, dataset_id, version_id),
            ).fetchall()
            adj: dict[str, list[str]] = {}
            for r in existing_rows:
                adj.setdefault(r["upstream_cell_id"], []).append(r["downstream_cell_id"])
            # Reject cycle: check if upstream is reachable from downstream
            stack = [downstream_cell_id]
            visited: set[str] = set()
            while stack:
                node = stack.pop()
                if node == upstream_cell_id:
                    raise ValueError("Dépendance circulaire détectée : ce lien créerait un cycle.")
                if node in visited:
                    continue
                visited.add(node)
                stack.extend(adj.get(node, []))
            db.execute(
                "INSERT INTO cell_dependencies("
                "project_id,dataset_id,version_id,upstream_cell_id,downstream_cell_id,link_kind,created_at) "
                "VALUES(?,?,?,?,?,?,CURRENT_TIMESTAMP) "
                "ON CONFLICT(upstream_cell_id,downstream_cell_id) DO UPDATE SET link_kind=excluded.link_kind",
                (project_id, dataset_id, version_id, upstream_cell_id, downstream_cell_id, link_kind),
            )
        return {
            "upstream_cell_id": upstream_cell_id,
            "downstream_cell_id": downstream_cell_id,
            "link_kind": link_kind,
        }

    def remove_cell_dependency(
        self,
        upstream_cell_id: str,
        downstream_cell_id: str,
        project_id: str | None = None,
        dataset_id: str | None = None,
        version_id: str | None = None,
    ) -> bool:
        with self._lock, self._db() as db:
            if project_id is not None and dataset_id is not None and version_id is not None:
                cursor = db.execute(
                    "DELETE FROM cell_dependencies "
                    "WHERE project_id=? AND dataset_id=? AND version_id=? "
                    "AND upstream_cell_id=? AND downstream_cell_id=?",
                    (project_id, dataset_id, version_id, upstream_cell_id, downstream_cell_id),
                )
            else:
                cursor = db.execute(
                    "DELETE FROM cell_dependencies WHERE upstream_cell_id=? AND downstream_cell_id=?",
                    (upstream_cell_id, downstream_cell_id),
                )
            return cursor.rowcount > 0

    def compute_reproducibility_plan(
        self,
        project_id: str,
        dataset_id: str,
        version_id: str,
        start_cell_id: str | None = None,
    ) -> dict[str, Any]:
        cells = self.list_notebook_cells(project_id, dataset_id, version_id)
        deps = self.list_cell_dependencies(project_id, dataset_id, version_id)
        cell_map = {c["cell_id"]: c for c in cells}
        pos_map = {c["cell_id"]: c["position"] for c in cells}

        adj: dict[str, set[str]] = {cid: set() for cid in cell_map}
        indegree: dict[str, int] = {cid: 0 for cid in cell_map}
        upstream_map: dict[str, set[str]] = {cid: set() for cid in cell_map}

        for d in deps:
            u, v = d["upstream_cell_id"], d["downstream_cell_id"]
            if u in cell_map and v in cell_map and v not in adj[u]:
                adj[u].add(v)
                upstream_map[v].add(u)
                indegree[v] += 1

        # Include implicit parent_cell_id edges when valid
        for c in cells:
            p = c.get("parent_cell_id")
            cid = c["cell_id"]
            if p and p in cell_map and p != cid and cid not in adj[p]:
                adj[p].add(cid)
                upstream_map[cid].add(p)
                indegree[cid] += 1

        # Optional restriction to start_cell_id + its transitive downstream dependents
        target_set: set[str] | None = None
        if start_cell_id:
            if start_cell_id not in cell_map:
                raise ValueError(f"Cellule de départ introuvable : {start_cell_id}")
            target_set = set()
            stack = [start_cell_id]
            while stack:
                node = stack.pop()
                if node in target_set:
                    continue
                target_set.add(node)
                stack.extend(adj.get(node, ()))

        # Kahn's topological sort, tie-breaking by cell position
        ready = sorted((cid for cid, deg in indegree.items() if deg == 0), key=lambda cid: pos_map.get(cid, 0))
        full_order: list[str] = []
        while ready:
            node = ready.pop(0)
            full_order.append(node)
            for nxt in sorted(adj.get(node, ()), key=lambda cid: pos_map.get(cid, 0)):
                indegree[nxt] -= 1
                if indegree[nxt] == 0:
                    ready.append(nxt)
                    ready.sort(key=lambda cid: pos_map.get(cid, 0))

        execution_order = [cid for cid in full_order if target_set is None or cid in target_set]

        # Stale cell detection: downstream older than any upstream
        stale_cell_ids: list[str] = []
        for cid in execution_order:
            cell_updated = str(cell_map[cid].get("updated_at") or "")
            if any(str(cell_map[u].get("updated_at") or "") > cell_updated for u in upstream_map.get(cid, ())):
                stale_cell_ids.append(cid)

        return {
            "execution_order": execution_order,
            "stale_cell_ids": stale_cell_ids,
            "dependencies": deps,
            "total_cells": len(execution_order),
        }

    # ---------- Verifiable claims linked to evidence (Étape 6) ----------

    @staticmethod
    def _row_to_claim(row: sqlite3.Row) -> dict[str, Any]:
        try:
            evidence = json.loads(row["evidence_json"] or "[]")
        except (TypeError, ValueError):
            evidence = []
        return {
            "claim_id": row["claim_id"],
            "project_id": row["project_id"],
            "dataset_id": row["dataset_id"],
            "version_id": row["version_id"],
            "statement": row["statement"],
            "status": row["status"],
            "evidence": evidence if isinstance(evidence, list) else [],
            "source_cell_id": row["source_cell_id"],
            "source_operation_id": row["source_operation_id"],
            "created_by": row["created_by"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def list_claims(self, project_id: str, dataset_id: str,
                    version_id: str) -> list[dict[str, Any]]:
        with self._db() as db:
            rows = db.execute(
                "SELECT claim_id,project_id,dataset_id,version_id,statement,status,"
                "evidence_json,source_cell_id,source_operation_id,created_by,"
                "created_at,updated_at "
                "FROM verified_claims WHERE project_id=? AND dataset_id=? AND version_id=? "
                "ORDER BY created_at DESC",
                (project_id, dataset_id, version_id),
            ).fetchall()
        return [self._row_to_claim(row) for row in rows]

    def get_claim(self, claim_id: str) -> dict[str, Any] | None:
        with self._db() as db:
            row = db.execute(
                "SELECT claim_id,project_id,dataset_id,version_id,statement,status,"
                "evidence_json,source_cell_id,source_operation_id,created_by,"
                "created_at,updated_at FROM verified_claims WHERE claim_id=?",
                (claim_id,),
            ).fetchone()
        return self._row_to_claim(row) if row else None

    def create_claim(
        self,
        project_id: str,
        dataset_id: str,
        version_id: str,
        *,
        statement: str,
        status: str = "unsupported",
        evidence: list[dict[str, Any]] | None = None,
        source_cell_id: str | None = None,
        source_operation_id: str | None = None,
        created_by: str = "",
    ) -> dict[str, Any]:
        allowed = {"verified", "needs_review", "unsupported"}
        if status not in allowed:
            raise ValueError(f"Statut de conclusion invalide : {status}")
        cid = uuid4().hex
        ev = evidence if isinstance(evidence, list) else []
        with self._lock, self._db() as db:
            db.execute(
                "INSERT INTO verified_claims("
                "claim_id,project_id,dataset_id,version_id,statement,status,"
                "evidence_json,source_cell_id,source_operation_id,created_by,"
                "created_at,updated_at) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)",
                (
                    cid, project_id, dataset_id, version_id,
                    str(statement or "").strip()[:2000], status,
                    json.dumps(ev, ensure_ascii=False, default=str),
                    source_cell_id, source_operation_id, str(created_by or "")[:128],
                ),
            )
        return self.get_claim(cid)  # type: ignore[return-value]

    def update_claim_status(self, claim_id: str, status: str) -> dict[str, Any] | None:
        allowed = {"verified", "needs_review", "unsupported"}
        if status not in allowed:
            raise ValueError(f"Statut de conclusion invalide : {status}")
        with self._lock, self._db() as db:
            cursor = db.execute(
                "UPDATE verified_claims SET status=?, updated_at=CURRENT_TIMESTAMP WHERE claim_id=?",
                (status, claim_id),
            )
            if cursor.rowcount == 0:
                return None
        return self.get_claim(claim_id)

    def delete_claim(self, claim_id: str) -> bool:
        with self._lock, self._db() as db:
            cursor = db.execute("DELETE FROM verified_claims WHERE claim_id=?", (claim_id,))
            return cursor.rowcount > 0

    # ---------- Multi-thread conversation persistence (v2) ----------

    def create_thread(self, thread_id: str, project_id: str, dataset_id: str,
                      version_id: str, title: str = "Nouvelle conversation") -> dict[str, Any]:
        clean_title = (title or "Nouvelle conversation").strip()[:120] or "Nouvelle conversation"
        with self._lock, self._db() as db:
            db.execute(
                "INSERT INTO threads(thread_id,project_id,dataset_id,version_id,title) "
                "VALUES(?,?,?,?,?)",
                (thread_id, project_id, dataset_id, version_id, clean_title),
            )
            row = db.execute(
                "SELECT thread_id,project_id,dataset_id,version_id,title,created_at,updated_at "
                "FROM threads WHERE thread_id=?", (thread_id,),
            ).fetchone()
        return {**dict(row), "message_count": 0}

    def list_threads(self, project_id: str, dataset_id: str, version_id: str) -> list[dict[str, Any]]:
        with self._db() as db:
            rows = db.execute(
                "SELECT t.thread_id,t.project_id,t.dataset_id,t.version_id,t.title,"
                "t.created_at,t.updated_at,COUNT(m.message_id) AS message_count "
                "FROM threads t LEFT JOIN thread_messages m ON m.thread_id=t.thread_id "
                "WHERE t.project_id=? AND t.dataset_id=? AND t.version_id=? "
                "GROUP BY t.thread_id ORDER BY t.updated_at DESC, t.rowid DESC",
                (project_id, dataset_id, version_id),
            ).fetchall()
        return [dict(row) for row in rows]

    def list_user_threads(self, user_id: str, limit: int = 500) -> list[dict[str, Any]]:
        """Liste les discussions de l’utilisateur avec leur contexte projet/dataset."""
        bounded_limit = max(1, min(int(limit), 1000))
        with self._db() as db:
            rows = db.execute(
                "SELECT t.thread_id,t.project_id,p.name AS project_name,t.dataset_id,"
                "d.name AS dataset_name,t.version_id,t.title,t.created_at,t.updated_at,"
                "COUNT(m.message_id) AS message_count,"
                "(SELECT m2.content FROM thread_messages m2 WHERE m2.thread_id=t.thread_id "
                "ORDER BY m2.rowid DESC LIMIT 1) AS last_message "
                "FROM threads t "
                "JOIN project_members pm ON pm.project_id=t.project_id AND pm.user_id=? "
                "JOIN projects p ON p.project_id=t.project_id "
                "JOIN datasets d ON d.project_id=t.project_id AND d.dataset_id=t.dataset_id "
                "AND d.version_id=t.version_id "
                "LEFT JOIN thread_messages m ON m.thread_id=t.thread_id "
                "GROUP BY t.thread_id "
                "ORDER BY t.updated_at DESC,t.rowid DESC LIMIT ?",
                (user_id, bounded_limit),
            ).fetchall()
        return [dict(row) for row in rows]

    def get_thread(self, thread_id: str) -> dict[str, Any] | None:
        with self._db() as db:
            row = db.execute(
                "SELECT thread_id,project_id,dataset_id,version_id,title,created_at,updated_at "
                "FROM threads WHERE thread_id=?", (thread_id,),
            ).fetchone()
        return dict(row) if row else None

    def rename_thread(self, thread_id: str, title: str) -> bool:
        clean_title = (title or "").strip()[:120]
        if not clean_title:
            return False
        with self._lock, self._db() as db:
            cursor = db.execute(
                "UPDATE threads SET title=?, updated_at=CURRENT_TIMESTAMP WHERE thread_id=?",
                (clean_title, thread_id),
            )
            return cursor.rowcount > 0

    def delete_thread(self, thread_id: str) -> bool:
        with self._lock, self._db() as db:
            cursor = db.execute("DELETE FROM threads WHERE thread_id=?", (thread_id,))
            return cursor.rowcount > 0

    def append_thread_message(self, message_id: str, thread_id: str, role: str, content: str,
                              model: str = "", operations: list[dict[str, Any]] | None = None,
                              charts: list[dict[str, Any]] | None = None,
                              kpis: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        if role not in {"user", "assistant"}:
            raise ValueError("Rôle de message invalide.")
        ops_json = json.dumps(operations or [], ensure_ascii=False, default=str)
        charts_json = json.dumps(charts or [], ensure_ascii=False, default=str)
        kpis_json = json.dumps(kpis or [], ensure_ascii=False, default=str)
        with self._lock, self._db() as db:
            db.execute(
                "INSERT INTO thread_messages(message_id,thread_id,role,content,model,"
                "operations_json,charts_json,kpis_json) VALUES(?,?,?,?,?,?,?,?)",
                (message_id, thread_id, role, content[:12000], (model or "")[:120],
                 ops_json, charts_json, kpis_json),
            )
            db.execute("UPDATE threads SET updated_at=CURRENT_TIMESTAMP WHERE thread_id=?", (thread_id,))
            row = db.execute(
                "SELECT message_id,thread_id,role,content,model,created_at FROM thread_messages "
                "WHERE message_id=?", (message_id,),
            ).fetchone()
        return {
            **dict(row),
            "operations": operations or [],
            "charts": charts or [],
            "kpis": kpis or [],
        }

    def list_thread_messages(self, thread_id: str) -> list[dict[str, Any]]:
        with self._db() as db:
            rows = db.execute(
                "SELECT message_id,thread_id,role,content,model,operations_json,"
                "charts_json,kpis_json,created_at FROM thread_messages "
                "WHERE thread_id=? ORDER BY rowid ASC", (thread_id,),
            ).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            item["operations"] = json.loads(item.pop("operations_json") or "[]")
            item["charts"] = json.loads(item.pop("charts_json") or "[]")
            item["kpis"] = json.loads(item.pop("kpis_json") or "[]")
            result.append(item)
        return result

    def ensure_migrated_thread(self, project_id: str, dataset_id: str, version_id: str) -> list[dict[str, Any]]:
        """Migre une ancienne mémoire (table memories) vers un fil dédié si aucun fil n'existe encore."""
        existing = self.list_threads(project_id, dataset_id, version_id)
        if existing:
            return existing
        memory = self.load(project_id, dataset_id)
        if memory is None or memory.version_id != version_id or not memory.conversation:
            return []
        from uuid import uuid4
        first_user = next((t.content for t in memory.conversation if t.role == "user"), "")
        title = (first_user.strip().replace("\n", " ")[:58] or "Conversation initiale")
        thread_id = uuid4().hex
        self.create_thread(thread_id, project_id, dataset_id, version_id, title)
        persisted_ops = self.list_operations(project_id, dataset_id, version_id, limit=30)
        ops = [op for op in (persisted_ops or memory.operations) if isinstance(op, dict)]
        last_assistant_idx = max(
            (i for i, t in enumerate(memory.conversation) if t.role == "assistant"),
            default=-1,
        )
        model_label = " · ".join(memory.models_used) if memory.models_used else ""
        for idx, turn in enumerate(memory.conversation):
            is_last = idx == last_assistant_idx
            turn_ops = ops if is_last else []
            turn_charts = [c for op in turn_ops if op.get("status") == "succeeded" for c in (op.get("charts") or [])][:6]
            turn_kpis = [k for op in turn_ops if op.get("status") == "succeeded" for k in (op.get("kpis") or [])][:6]
            self.append_thread_message(
                uuid4().hex, thread_id, turn.role, turn.content,
                model=model_label if turn.role == "assistant" else "",
                operations=turn_ops, charts=turn_charts, kpis=turn_kpis,
            )
        return self.list_threads(project_id, dataset_id, version_id)

    def load_thread_memory(self, thread_id: str, project_id: str, dataset_id: str, version_id: str) -> AnalyticMemory:
        messages = self.list_thread_messages(thread_id)
        memory = AnalyticMemory(project_id=project_id, dataset_id=dataset_id, version_id=version_id)
        for msg in messages[-200:]:
            memory.conversation.append(ConversationTurn(msg["role"], msg["content"][:6000]))
            for op in msg.get("operations") or []:
                if isinstance(op, dict) and op.get("ref", {}).get("version_id") == version_id:
                    memory.operations.append(op)
                    filters = op.get("filters") or []
                    if filters:
                        memory.filters.extend(filters)
            if msg.get("model"):
                for model_name in str(msg["model"]).split(" · "):
                    model_name = model_name.strip()
                    if model_name and model_name not in memory.models_used:
                        memory.models_used.append(model_name)
        memory.operations = memory.operations[-30:]
        memory.filters = memory.filters[-30:]
        return memory

    # ---------- Semantic Map & Business Dictionary overrides ----------

    def save_semantic_override(self, project_id: str, dataset_id: str, version_id: str,
                               column_name: str, *, role: str | None = None,
                               unit: str = "", description: str = "",
                               confirmed: bool = True) -> dict[str, Any]:
        col = (column_name or "").strip()[:200]
        if not col:
            raise ValueError("Nom de colonne requis.")
        clean_role = role.strip()[:80] if isinstance(role, str) and role.strip() else None
        clean_unit = (unit or "").strip()[:60]
        clean_desc = (description or "").strip()[:400]
        with self._lock, self._db() as db:
            db.execute(
                "INSERT INTO semantic_overrides(project_id,dataset_id,version_id,column_name,"
                "role,unit,description,confirmed,updated_at) VALUES(?,?,?,?,?,?,?,?,CURRENT_TIMESTAMP) "
                "ON CONFLICT(project_id,dataset_id,version_id,column_name) DO UPDATE SET "
                "role=excluded.role, unit=excluded.unit, description=excluded.description, "
                "confirmed=excluded.confirmed, updated_at=CURRENT_TIMESTAMP",
                (project_id, dataset_id, version_id, col, clean_role, clean_unit,
                 clean_desc, 1 if confirmed else 0),
            )
            row = db.execute(
                "SELECT column_name,role,unit,description,confirmed,updated_at "
                "FROM semantic_overrides WHERE project_id=? AND dataset_id=? "
                "AND version_id=? AND column_name=?",
                (project_id, dataset_id, version_id, col),
            ).fetchone()
        item = dict(row)
        item["confirmed"] = bool(item["confirmed"])
        return item

    def list_semantic_overrides(self, project_id: str, dataset_id: str,
                                version_id: str) -> dict[str, dict[str, Any]]:
        with self._db() as db:
            rows = db.execute(
                "SELECT column_name,role,unit,description,confirmed,updated_at "
                "FROM semantic_overrides WHERE project_id=? AND dataset_id=? AND version_id=?",
                (project_id, dataset_id, version_id),
            ).fetchall()
        result: dict[str, dict[str, Any]] = {}
        for row in rows:
            item = dict(row)
            item["confirmed"] = bool(item["confirmed"])
            result[item["column_name"]] = item
        return result

