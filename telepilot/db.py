from __future__ import annotations

import sqlite3
import threading
from pathlib import Path
from typing import Any


SCHEMA = """
PRAGMA journal_mode=WAL;

CREATE TABLE IF NOT EXISTS inbound_messages (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  telegram_message_id INTEGER NOT NULL,
  sender_id INTEGER NOT NULL,
  sender_name TEXT,
  text TEXT NOT NULL,
  received_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  status TEXT NOT NULL,
  reason TEXT,
  UNIQUE(telegram_message_id, sender_id)
);

CREATE TABLE IF NOT EXISTS drafts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  inbound_message_id INTEGER NOT NULL REFERENCES inbound_messages(id),
  draft_text TEXT NOT NULL,
  status TEXT NOT NULL,
  model TEXT,
  approval_chat_id INTEGER,
  approval_message_id INTEGER,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS decisions (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  draft_id INTEGER NOT NULL REFERENCES drafts(id),
  action TEXT NOT NULL,
  actor_user_id INTEGER NOT NULL,
  note TEXT,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS contact_rules (
  user_id INTEGER PRIMARY KEY,
  rule TEXT NOT NULL,
  reason TEXT,
  updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS chat_memory_events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  chat_id INTEGER NOT NULL,
  role TEXT NOT NULL,
  text TEXT NOT NULL,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_chat_memory_events_chat_id_created
ON chat_memory_events(chat_id, created_at);
"""


class Database:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        with self._lock:
            self._conn.executescript(SCHEMA)
            self._conn.commit()

    def close(self) -> None:
        self._conn.close()

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> sqlite3.Cursor:
        with self._lock:
            cur = self._conn.execute(sql, params)
            self._conn.commit()
            return cur

    def query_one(self, sql: str, params: tuple[Any, ...] = ()) -> sqlite3.Row | None:
        with self._lock:
            return self._conn.execute(sql, params).fetchone()

    def add_inbound(
        self,
        telegram_message_id: int,
        sender_id: int,
        sender_name: str | None,
        text: str,
        status: str,
        reason: str | None = None,
    ) -> int:
        cur = self.execute(
            """
            INSERT OR IGNORE INTO inbound_messages
              (telegram_message_id, sender_id, sender_name, text, status, reason)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (telegram_message_id, sender_id, sender_name, text, status, reason),
        )
        if cur.lastrowid:
            return int(cur.lastrowid)
        row = self.query_one(
            "SELECT id FROM inbound_messages WHERE telegram_message_id = ? AND sender_id = ?",
            (telegram_message_id, sender_id),
        )
        if row is None:
            raise RuntimeError("Failed to persist inbound message")
        return int(row["id"])

    def add_draft(
        self,
        inbound_message_id: int,
        draft_text: str,
        status: str,
        model: str | None,
    ) -> int:
        cur = self.execute(
            """
            INSERT INTO drafts (inbound_message_id, draft_text, status, model)
            VALUES (?, ?, ?, ?)
            """,
            (inbound_message_id, draft_text, status, model),
        )
        return int(cur.lastrowid)

    def set_draft_status(self, draft_id: int, status: str) -> None:
        self.execute(
            "UPDATE drafts SET status = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (status, draft_id),
        )

    def update_draft_text(self, draft_id: int, draft_text: str, status: str = "pending") -> None:
        self.execute(
            """
            UPDATE drafts
            SET draft_text = ?, status = ?, updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (draft_text, status, draft_id),
        )

    def set_approval_message(self, draft_id: int, chat_id: int, message_id: int) -> None:
        self.execute(
            """
            UPDATE drafts
            SET approval_chat_id = ?, approval_message_id = ?, updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (chat_id, message_id, draft_id),
        )

    def add_decision(
        self,
        draft_id: int,
        action: str,
        actor_user_id: int,
        note: str | None = None,
    ) -> None:
        self.execute(
            "INSERT INTO decisions (draft_id, action, actor_user_id, note) VALUES (?, ?, ?, ?)",
            (draft_id, action, actor_user_id, note),
        )

    def set_contact_rule(self, user_id: int, rule: str, reason: str | None = None) -> None:
        self.execute(
            """
            INSERT INTO contact_rules (user_id, rule, reason)
            VALUES (?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
              rule = excluded.rule,
              reason = excluded.reason,
              updated_at = CURRENT_TIMESTAMP
            """,
            (user_id, rule, reason),
        )

    def contact_rule(self, user_id: int) -> str | None:
        row = self.query_one("SELECT rule FROM contact_rules WHERE user_id = ?", (user_id,))
        return str(row["rule"]) if row else None

    def draft_with_inbound(self, draft_id: int) -> sqlite3.Row | None:
        return self.query_one(
            """
            SELECT
              d.id AS draft_id,
              d.draft_text,
              d.status AS draft_status,
              d.approval_chat_id,
              d.approval_message_id,
              i.id AS inbound_id,
              i.sender_id,
              i.sender_name,
              i.text AS inbound_text,
              i.telegram_message_id
            FROM drafts d
            JOIN inbound_messages i ON i.id = d.inbound_message_id
            WHERE d.id = ?
            """,
            (draft_id,),
        )

    def draft_by_approval_message(self, approval_message_id: int) -> sqlite3.Row | None:
        return self.query_one(
            "SELECT * FROM drafts WHERE approval_message_id = ? ORDER BY id DESC LIMIT 1",
            (approval_message_id,),
        )

    def add_memory_event(self, chat_id: int, role: str, text: str) -> None:
        self.execute(
            "INSERT INTO chat_memory_events (chat_id, role, text) VALUES (?, ?, ?)",
            (chat_id, role, text),
        )

    def memory_context(self, chat_id: int, turns: int, max_chars: int) -> str:
        rows = self.query_all(
            """
            SELECT role, text
            FROM chat_memory_events
            WHERE chat_id = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (chat_id, turns * 2),
        )
        lines = [f"{row['role']}: {row['text']}" for row in reversed(rows)]
        context = "\n".join(lines).strip()
        if len(context) <= max_chars:
            return context
        return context[-max_chars:].lstrip()

    def query_all(self, sql: str, params: tuple[Any, ...] = ()) -> list[sqlite3.Row]:
        with self._lock:
            return list(self._conn.execute(sql, params).fetchall())
