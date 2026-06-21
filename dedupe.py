import hashlib
import re
import sqlite3
import time
from pathlib import Path
from typing import Any


WORD_RE = re.compile(r"\s+")


class DuplicateStore:
    def __init__(self, db_path: str) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(self.db_path)
        self.connection.execute(
            """
            CREATE TABLE IF NOT EXISTS posted_messages (
                fingerprint TEXT PRIMARY KEY,
                created_at REAL NOT NULL
            )
            """
        )
        self.connection.commit()

    def seen(self, fingerprint: str) -> bool:
        row = self.connection.execute(
            "SELECT 1 FROM posted_messages WHERE fingerprint = ?",
            (fingerprint,),
        ).fetchone()
        return row is not None

    def mark_seen(self, fingerprint: str) -> None:
        self.connection.execute(
            "INSERT OR IGNORE INTO posted_messages (fingerprint, created_at) VALUES (?, ?)",
            (fingerprint, time.time()),
        )
        self.connection.commit()


def message_fingerprint(
    text: str,
    media_kind: str | None = None,
    forwarded_origin: str | None = None,
    extra_parts: list[Any] | None = None,
) -> str:
    normalized_text = WORD_RE.sub(" ", (text or "").strip().lower())
    parts = [
        normalized_text,
        media_kind or "text",
        forwarded_origin or "",
        *(str(part) for part in (extra_parts or [])),
    ]
    raw = "\n".join(parts)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()
