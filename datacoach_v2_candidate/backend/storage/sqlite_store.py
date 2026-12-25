"""Stockage SQLite local, remplaçable derrière DatasetRepository/MemoryRepository."""

import json
import sqlite3
from contextlib import contextmanager
from dataclasses import asdict
from pathlib import Path
from threading import RLock
from typing import Any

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
        with self._lock, self._db() as db:
            db.execute("INSERT OR REPLACE INTO operations(operation_id,project_id,dataset_id,version_id,user_id,payload) "
                       "VALUES(?,?,?,?,?,?)", (operation["operation_id"], ref.project_id,
                                                ref.dataset_id, ref.version_id, user_id,
                                                json.dumps(operation, ensure_ascii=False, default=str)))

    def list_operations(self, project_id: str, dataset_id: str, version_id: str, limit: int = 30):
        with self._db() as db:
            rows = db.execute(
                "SELECT payload FROM operations WHERE project_id=? AND dataset_id=? AND version_id=? "
                "ORDER BY created_at DESC LIMIT ?",
                (project_id, dataset_id, version_id, max(1, min(limit, 100))),
            ).fetchall()
        return [json.loads(row["payload"]) for row in reversed(rows)]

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

