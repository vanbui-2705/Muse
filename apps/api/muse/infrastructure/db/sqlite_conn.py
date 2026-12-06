from __future__ import annotations

import hashlib
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator


class SqliteDatabase:
    """Manages SQLite WAL connections, short write transactions, migrations, and consistent backups."""

    def __init__(self, db_path: Path, *, busy_timeout_ms: int = 5000) -> None:
        self.db_path = db_path.resolve()
        self.busy_timeout_ms = busy_timeout_ms
        self.db_path.parent.mkdir(parents=True, exist_ok=True)

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(
            str(self.db_path),
            timeout=max(self.busy_timeout_ms / 1000.0, 1.0),
            isolation_level=None,  # Explicit transaction control
            check_same_thread=False,
        )
        conn.row_factory = sqlite3.Row
        conn.execute(f"PRAGMA busy_timeout = {int(self.busy_timeout_ms)};")
        conn.execute("PRAGMA journal_mode = WAL;")
        conn.execute("PRAGMA synchronous = NORMAL;")
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    @contextmanager
    def read_conn(self) -> Iterator[sqlite3.Connection]:
        conn = self.connect()
        try:
            yield conn
        finally:
            conn.close()

    @contextmanager
    def write_tx(self) -> Iterator[sqlite3.Connection]:
        """Opens a short BEGIN IMMEDIATE write transaction on SQLite WAL."""
        conn = self.connect()
        try:
            conn.execute("BEGIN IMMEDIATE;")
            yield conn
            conn.execute("COMMIT;")
        except Exception:
            if conn.in_transaction:
                conn.execute("ROLLBACK;")
            raise
        finally:
            conn.close()

    def apply_migrations(self, migrations_dir: Path) -> list[str]:
        """Applies numbered *.sql migrations idempotently with SHA-256 verification."""
        applied_now: list[str] = []
        sql_files = sorted(migrations_dir.glob("*.sql"))
        with self.write_tx() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    version TEXT PRIMARY KEY,
                    sha256 TEXT NOT NULL,
                    applied_at TEXT NOT NULL
                );
                """
            )
            existing = {
                row["version"]: row["sha256"]
                for row in conn.execute("SELECT version, sha256 FROM schema_migrations").fetchall()
            }

        for sql_file in sql_files:
            version = sql_file.name
            sql_text = sql_file.read_text(encoding="utf-8")
            checksum = hashlib.sha256(sql_text.encode("utf-8")).hexdigest()
            if version in existing:
                if existing[version] != checksum:
                    raise RuntimeError(
                        f"Migration checksum mismatch for {version}: expected {existing[version]}, got {checksum}"
                    )
                continue

            conn = self.connect()
            try:
                conn.executescript(f"BEGIN IMMEDIATE;\n{sql_text}\nCOMMIT;")
                with self.write_tx() as meta_conn:
                    meta_conn.execute(
                        "INSERT INTO schema_migrations (version, sha256, applied_at) VALUES (?, ?, ?)",
                        (version, checksum, datetime.now(timezone.utc).isoformat()),
                    )
                applied_now.append(version)
            finally:
                conn.close()
        return applied_now

    def backup_to(self, target_db_path: Path) -> None:
        """Uses SQLite Online Backup API for consistent snapshot even under WAL activity."""
        target_db_path.parent.mkdir(parents=True, exist_ok=True)
        with self.read_conn() as src:
            dst = sqlite3.connect(str(target_db_path))
            try:
                src.backup(dst)
            finally:
                dst.close()

    def check_health(self) -> bool:
        try:
            with self.read_conn() as conn:
                row = conn.execute("SELECT 1 AS ok").fetchone()
                return bool(row and row["ok"] == 1)
        except sqlite3.Error:
            return False
