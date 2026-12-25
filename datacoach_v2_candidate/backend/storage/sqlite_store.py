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

