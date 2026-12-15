"""ذخیره‌ی نشست‌ها (SQL خالص). تبدیل نشست ↔ ردیف توی services/persistence.py انجام می‌شه."""
from __future__ import annotations

from dataclasses import dataclass

from storage.db import Database


@dataclass(frozen=True)
class SessionRow:
    chat_id: int
    message_id: int
    game_type: str
    state: str
    creator_id: int
    creator_name: str
    players: str            # JSON
    settings: str           # JSON
    game_version: int | None
    game_state: str | None  # JSON، متعلق به خود بازی
    created_at: float       # epoch
    updated_at: float       # epoch


class SessionStore:
    def __init__(self, db: Database) -> None:
        self._db = db

    def upsert(self, row: SessionRow) -> None:
        with self._db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO sessions (chat_id, message_id, game_type, state, creator_id, creator_name,
                                      players, settings, game_version, game_state, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (chat_id, message_id) DO UPDATE SET
                    game_type = excluded.game_type, state = excluded.state,
                    creator_id = excluded.creator_id, creator_name = excluded.creator_name,
                    players = excluded.players, settings = excluded.settings,
                    game_version = excluded.game_version, game_state = excluded.game_state,
                    updated_at = excluded.updated_at
                """,
                (
                    row.chat_id, row.message_id, row.game_type, row.state, row.creator_id,
                    row.creator_name, row.players, row.settings, row.game_version,
                    row.game_state, row.created_at, row.updated_at,
                ),
            )

    def delete(self, chat_id: int, message_id: int) -> None:
        with self._db.transaction() as conn:
            conn.execute("DELETE FROM sessions WHERE chat_id = ? AND message_id = ?", (chat_id, message_id))

    def load_all(self) -> list[SessionRow]:
        rows = self._db.query("SELECT * FROM sessions ORDER BY created_at, chat_id, message_id")
        return [SessionRow(**{k: r[k] for k in r.keys()}) for r in rows]

    def count(self) -> int:
        return self._db.query("SELECT COUNT(*) AS n FROM sessions")[0]["n"]
