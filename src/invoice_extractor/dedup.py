"""Duplicate detection.

Two layers:
1. Exact: SHA-256 of the raw upload. Catches the same file uploaded twice
   before any model call is made, so duplicates cost nothing.
2. Semantic: (supplier, invoice number, total) fingerprint. Catches the same
   invoice scanned twice or re-exported as a different file.
"""

from __future__ import annotations

import hashlib
import re
import sqlite3
import threading
from pathlib import Path

from .schema import Invoice


def content_hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def fingerprint(inv: Invoice) -> str:
    supplier = re.sub(r"[^a-z0-9]", "", inv.supplier_name.lower())
    number = re.sub(r"[^a-z0-9]", "", inv.invoice_number.lower())
    return f"{supplier}|{number}|{inv.total.normalize()}"


class DedupStore:
    """Tiny SQLite store. Thread safe enough for a single API worker."""

    def __init__(self, path: str | Path = ":memory:") -> None:
        self._lock = threading.Lock()
        self._db = sqlite3.connect(str(path), check_same_thread=False)
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS seen ( content_hash TEXT PRIMARY KEY, fingerprint TEXT, result_json TEXT)"
        )
        self._db.execute("CREATE INDEX IF NOT EXISTS ix_fp ON seen(fingerprint)")

    def by_hash(self, h: str) -> str | None:
        with self._lock:
            row = self._db.execute("SELECT result_json FROM seen WHERE content_hash = ?", (h,)).fetchone()
        return row[0] if row else None

    def by_fingerprint(self, fp: str, exclude_hash: str) -> str | None:
        with self._lock:
            row = self._db.execute(
                "SELECT content_hash FROM seen WHERE fingerprint = ? AND content_hash != ?",
                (fp, exclude_hash),
            ).fetchone()
        return row[0] if row else None

    def save(self, h: str, fp: str | None, result_json: str) -> None:
        with self._lock:
            self._db.execute(
                "INSERT OR REPLACE INTO seen (content_hash, fingerprint, result_json) VALUES (?, ?, ?)",
                (h, fp, result_json),
            )
            self._db.commit()
