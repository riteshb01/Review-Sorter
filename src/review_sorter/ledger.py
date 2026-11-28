"""SQLite record of every item placed in Review, so any move can be undone."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from types import TracebackType

from review_sorter.models import Action

SCHEMA_VERSION = 1

_SCHEMA = """
CREATE TABLE IF NOT EXISTS entries (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at    TEXT    NOT NULL,
    updated_at    TEXT    NOT NULL,
    action        TEXT    NOT NULL,
    category      TEXT    NOT NULL,
    is_dir        INTEGER NOT NULL,
    size          INTEGER NOT NULL,
    original_path TEXT    NOT NULL,
    review_path   TEXT    NOT NULL,
    status        TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_entries_status ON entries(status);
"""


class EntryStatus(str, Enum):
    IN_REVIEW = "in_review"
    RESTORED = "restored"
    MISSING = "missing"  # user deleted or moved it out of Review themselves


@dataclass(frozen=True)
class LedgerEntry:
    id: int
    created_at: datetime
    updated_at: datetime
    action: Action
    category: str
    is_dir: bool
    size: int
    original_path: Path
    review_path: Path
    status: EntryStatus


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Ledger:
    def __init__(self, db_path: Path) -> None:
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self.path = db_path
        self._conn = sqlite3.connect(str(db_path), timeout=10)
        self._conn.row_factory = sqlite3.Row
        self._migrate()

    def _migrate(self) -> None:
        version = self._conn.execute("PRAGMA user_version").fetchone()[0]
        if version > SCHEMA_VERSION:
            raise RuntimeError(
                f"Ledger {self.path} was created by a newer version of Review Sorter"
            )
        with self._conn:
            self._conn.executescript(_SCHEMA)
            self._conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> Ledger:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()

    def record(
        self,
        *,
        action: Action,
        category: str,
        is_dir: bool,
        size: int,
        original: Path,
        review: Path,
    ) -> int:
        now = _now()
        with self._conn:
            cur = self._conn.execute(
                "INSERT INTO entries (created_at, updated_at, action, category, is_dir, size,"
                " original_path, review_path, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    now,
                    now,
                    action.value,
                    category,
                    int(is_dir),
                    size,
                    str(original),
                    str(review),
                    EntryStatus.IN_REVIEW.value,
                ),
            )
        return int(cur.lastrowid or 0)

    def entries(self, status: EntryStatus | None = None) -> list[LedgerEntry]:
        if status is None:
            rows = self._conn.execute("SELECT * FROM entries ORDER BY id").fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM entries WHERE status = ? ORDER BY id", (status.value,)
            ).fetchall()
        return [_row_to_entry(r) for r in rows]

    def get(self, entry_id: int) -> LedgerEntry | None:
        row = self._conn.execute("SELECT * FROM entries WHERE id = ?", (entry_id,)).fetchone()
        return _row_to_entry(row) if row else None

    def set_status(self, entry_id: int, status: EntryStatus) -> None:
        with self._conn:
            self._conn.execute(
                "UPDATE entries SET status = ?, updated_at = ? WHERE id = ?",
                (status.value, _now(), entry_id),
            )

    def restored_paths(self) -> list[Path]:
        rows = self._conn.execute(
            "SELECT original_path FROM entries WHERE status = ?", (EntryStatus.RESTORED.value,)
        ).fetchall()
        return [Path(r[0]) for r in rows]


def _row_to_entry(row: sqlite3.Row) -> LedgerEntry:
    return LedgerEntry(
        id=row["id"],
        created_at=datetime.fromisoformat(row["created_at"]),
        updated_at=datetime.fromisoformat(row["updated_at"]),
        action=Action(row["action"]),
        category=row["category"],
        is_dir=bool(row["is_dir"]),
        size=row["size"],
        original_path=Path(row["original_path"]),
        review_path=Path(row["review_path"]),
        status=EntryStatus(row["status"]),
    )
