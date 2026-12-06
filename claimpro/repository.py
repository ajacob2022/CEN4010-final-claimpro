"""SQLite persistence. The audit table is append-only, enforced by triggers (NFR-04)."""
from __future__ import annotations

import sqlite3
import threading
from typing import Optional

from .models import AuditEntry, Claim

SCHEMA = """
CREATE TABLE IF NOT EXISTS claims (
    id TEXT PRIMARY KEY,
    status TEXT NOT NULL,
    data TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS files (
    doc_id TEXT PRIMARY KEY,
    claim_id TEXT NOT NULL,
    content BLOB NOT NULL
);
CREATE TABLE IF NOT EXISTS audit (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    claim_id TEXT NOT NULL,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    detail TEXT NOT NULL,
    at TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS audit_no_update BEFORE UPDATE ON audit
BEGIN SELECT RAISE(ABORT, 'audit log is append-only'); END;
CREATE TRIGGER IF NOT EXISTS audit_no_delete BEFORE DELETE ON audit
BEGIN SELECT RAISE(ABORT, 'audit log is append-only'); END;
"""


class Repository:
    def __init__(self, path: str = ":memory:"):
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._lock = threading.Lock()
        self._db.executescript(SCHEMA)

    def save(self, claim: Claim) -> None:
        with self._lock, self._db:
            self._db.execute(
                "INSERT INTO claims(id, status, data) VALUES (?, ?, ?) "
                "ON CONFLICT(id) DO UPDATE SET status=excluded.status, data=excluded.data",
                (claim.id, claim.status.value, claim.model_dump_json()),
            )

    def delete(self, claim_id: str) -> None:  # audit rows are kept
        with self._lock, self._db:
            self._db.execute("DELETE FROM claims WHERE id=?", (claim_id,))
            self._db.execute("DELETE FROM files WHERE claim_id=?", (claim_id,))

    def save_file(self, claim_id: str, doc_id: str, content: bytes) -> None:
        with self._lock, self._db:
            self._db.execute("INSERT INTO files(doc_id, claim_id, content) VALUES (?, ?, ?)",
                             (doc_id, claim_id, content))

    def get_file(self, claim_id: str, doc_id: str) -> Optional[bytes]:
        row = self._db.execute("SELECT content FROM files WHERE doc_id=? AND claim_id=?",
                               (doc_id, claim_id)).fetchone()
        return row[0] if row else None

    def get(self, claim_id: str) -> Optional[Claim]:
        row = self._db.execute("SELECT data FROM claims WHERE id=?", (claim_id,)).fetchone()
        return Claim.model_validate_json(row[0]) if row else None

    def all(self) -> list[Claim]:
        return [Claim.model_validate_json(r[0]) for r in self._db.execute("SELECT data FROM claims")]

    def log(self, entry: AuditEntry) -> None:
        with self._lock, self._db:
            self._db.execute(
                "INSERT INTO audit(claim_id, actor, action, detail, at) VALUES (?, ?, ?, ?, ?)",
                (entry.claim_id, entry.actor, entry.action, entry.detail, entry.at.isoformat()),
            )

    def audit(self, claim_id: str) -> list[AuditEntry]:
        rows = self._db.execute(
            "SELECT claim_id, actor, action, detail, at FROM audit WHERE claim_id=? ORDER BY seq", (claim_id,)
        )
        return [AuditEntry(claim_id=r[0], actor=r[1], action=r[2], detail=r[3], at=r[4]) for r in rows]

    def raw(self) -> sqlite3.Connection:  # used by tests to prove append-only
        return self._db
