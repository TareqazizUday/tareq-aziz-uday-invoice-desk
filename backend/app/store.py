"""Lightweight SQLite persistence for processed invoices, review queue, and metrics."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Optional

from app.models import InvoiceRecord


class InvoiceStore:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS invoice_records (
                    id TEXT PRIMARY KEY,
                    filename TEXT NOT NULL,
                    status TEXT NOT NULL,
                    processed_at TEXT NOT NULL,
                    payload_json TEXT NOT NULL
                )
                """
            )

    def upsert(self, record: InvoiceRecord) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO invoice_records (id, filename, status, processed_at, payload_json)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    filename = excluded.filename,
                    status = excluded.status,
                    processed_at = excluded.processed_at,
                    payload_json = excluded.payload_json
                """,
                (
                    record.id,
                    record.filename,
                    record.status.value,
                    record.processed_at,
                    record.model_dump_json(),
                ),
            )

    def get(self, record_id: str) -> Optional[InvoiceRecord]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT payload_json FROM invoice_records WHERE id = ?", (record_id,)
            ).fetchone()
            if not row:
                return None
            return InvoiceRecord.model_validate_json(row["payload_json"])

    def list_all(self) -> list[InvoiceRecord]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT payload_json FROM invoice_records ORDER BY filename ASC, processed_at DESC"
            ).fetchall()
            return [InvoiceRecord.model_validate_json(r["payload_json"]) for r in rows]

    def clear(self) -> int:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM invoice_records")
            return cur.rowcount
