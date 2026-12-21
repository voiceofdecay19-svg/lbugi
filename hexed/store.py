import os
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


class Store:
    def __init__(self, path=None):
        managed_path = path is None
        data_dir = Path(os.environ.get("HEXED_DATA_DIR", Path.home() / ".hexed"))
        self.path = Path(path) if path else data_dir / "hexed.sqlite3"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if os.name != "nt" and managed_path:
            os.chmod(self.path.parent, 0o700)
        with self._connect() as db:
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS tasks (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS memories (
                    id TEXT PRIMARY KEY,
                    content TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS activity (
                    id TEXT PRIMARY KEY,
                    action TEXT NOT NULL,
                    detail TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS messages (
                    id TEXT PRIMARY KEY,
                    role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
                    content TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                """
            )

    @contextmanager
    def _connect(self):
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        if os.name != "nt":
            os.chmod(self.path, 0o600)
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()


    def add_task(self, title):
        title = title.strip()
        if not title or len(title) > 500:
            raise ValueError("Task title must contain 1–500 characters.")
        task = {"id": str(uuid.uuid4()), "title": title, "status": "pending"}
        now = _now()
        with self._connect() as db:
            db.execute(
                "INSERT INTO tasks (id, title, status, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (task["id"], title, task["status"], now, now),
            )
            self._log(db, "task_created", title)
        return task

    def list_tasks(self):
        with self._connect() as db:
            return [dict(row) for row in db.execute(
                "SELECT id, title, status, created_at, updated_at "
                "FROM tasks ORDER BY rowid DESC"
            )]

    def set_task_status(self, task_id, status):
        if status not in {"pending", "in_progress", "done"}:
            raise ValueError("Unsupported task status.")
        with self._connect() as db:
            result = db.execute(
                "UPDATE tasks SET status = ?, updated_at = ? WHERE id = ?",
                (status, _now(), task_id),
            )
            if result.rowcount:
                self._log(db, "task_status_changed", f"Task status set to {status}")
            return result.rowcount > 0

    def add_memory(self, content):
        content = content.strip()
        if not content or len(content) > 4000:
            raise ValueError("Memory must contain 1–4000 characters.")
        memory = {"id": str(uuid.uuid4()), "content": content, "created_at": _now()}
        with self._connect() as db:
            db.execute(
                "INSERT INTO memories (id, content, created_at) VALUES (?, ?, ?)",
                (memory["id"], content, memory["created_at"]),
            )
            self._log(db, "memory_saved", "User-created memory")
        return memory

    def list_memories(self):
        with self._connect() as db:
            return [dict(row) for row in db.execute(
                "SELECT id, content, created_at FROM memories ORDER BY rowid DESC"
            )]

    def delete_memory(self, memory_id):
        with self._connect() as db:
            deleted = db.execute("DELETE FROM memories WHERE id = ?", (memory_id,)).rowcount
            if deleted:
                self._log(db, "memory_deleted", "User deleted a stored memory")
            return deleted > 0

    def add_message(self, role, content):
        with self._connect() as db:
            db.execute(
                "INSERT INTO messages (id, role, content, created_at) VALUES (?, ?, ?, ?)",
                (str(uuid.uuid4()), role, content[:4000], _now()),
            )

    def recent_messages(self):
        with self._connect() as db:
            rows = db.execute(
                "SELECT role, content FROM messages ORDER BY rowid DESC LIMIT 12"
            ).fetchall()
        return [{"role": row["role"], "content": row["content"]} for row in reversed(rows)]

    def list_activity(self, limit=50):
        with self._connect() as db:
            return [dict(row) for row in db.execute(
                "SELECT action, detail, created_at FROM activity "
                "ORDER BY rowid DESC LIMIT ?",
                (limit,),
            )]

    def get_provider(self):
        with self._connect() as db:
            row = db.execute(
                "SELECT value FROM settings WHERE key = 'provider'"
            ).fetchone()
        return row["value"] if row else os.environ.get("HEXED_PROVIDER", "").strip().lower()

    def set_provider(self, provider):
        with self._connect() as db:
            db.execute(
                "INSERT INTO settings (key, value) VALUES ('provider', ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (provider,),
            )
            self._log(db, "provider_selected", provider)

    @staticmethod
    def _log(db, action, detail):
        db.execute(
            "INSERT INTO activity (id, action, detail, created_at) VALUES (?, ?, ?, ?)",
            (str(uuid.uuid4()), action, detail[:500], _now()),
        )
