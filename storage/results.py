"""نتیجه‌ی بازی‌های تموم‌شده (SQL خالص) + پرس‌وجوهای آماده برای سیستم امتیازدهی آینده."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from storage.db import Database


@dataclass(frozen=True)
class ResultRow:
    chat_id: int
    message_id: int
    game_id: str
    outcome: str                    # 'win' | 'draw'
    winner_id: int | None
    finished_at: float              # epoch
    players: list[tuple[int, str, bool]]  # (user_id, name, is_winner)
    settings: dict[str, Any] = field(default_factory=dict)
    details: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class PlayerStats:
    user_id: int
    name: str
    played: int
    wins: int
    draws: int

    @property
    def losses(self) -> int:
        return self.played - self.wins - self.draws


def _dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


class ResultStore:
    def __init__(self, db: Database) -> None:
        self._db = db

    def record(self, row: ResultRow) -> bool:
        """نتیجه رو ثبت می‌کنه. اگه همین بازی قبلاً ثبت شده باشه False برمی‌گردونه (بی‌خطر و تکرارپذیر)."""
        with self._db.transaction() as conn:
            cur = conn.execute(
                """
                INSERT OR IGNORE INTO results
                    (chat_id, message_id, game_id, outcome, winner_id, settings, details, finished_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    row.chat_id, row.message_id, row.game_id, row.outcome, row.winner_id,
                    _dumps(row.settings), _dumps(row.details), row.finished_at,
                ),
            )
            if cur.rowcount == 0:
                return False
            conn.executemany(
                "INSERT INTO result_players (result_id, user_id, name, is_winner) VALUES (?, ?, ?, ?)",
                [(cur.lastrowid, uid, name, 1 if won else 0) for uid, name, won in row.players],
            )
            return True

    # ---------- پرس‌وجو (برای جدول امتیاز و آمار) ----------
    # since/until: بازه‌ی زمانی (epoch) روی finished_at؛ since شامل و until غیرشامله.
    # با این بازه «ریست جدول» بدون پاک کردن هیچ داده‌ای انجام می‌شه.

    @staticmethod
    def _where(
        game_id: str | None,
        chat_id: int | None,
        since: float | None = None,
        until: float | None = None,
    ) -> tuple[str, list[Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if game_id is not None:
            clauses.append("r.game_id = ?")
            params.append(game_id)
        if chat_id is not None:
            clauses.append("r.chat_id = ?")
            params.append(chat_id)
        if since is not None:
            clauses.append("r.finished_at >= ?")
            params.append(since)
        if until is not None:
            clauses.append("r.finished_at < ?")
            params.append(until)
        return (" AND ".join(clauses) or "1 = 1"), params

    def count(
        self,
        game_id: str | None = None,
        chat_id: int | None = None,
        since: float | None = None,
        until: float | None = None,
    ) -> int:
        """تعداد بازی‌های ثبت‌شده (همه، یه بازی، و/یا یه گروه، و/یا یه بازه‌ی زمانی)"""
        where, params = self._where(game_id, chat_id, since, until)
        return self._db.query(f"SELECT COUNT(*) AS n FROM results r WHERE {where}", params)[0]["n"]

    def active_chats(self, since: float | None = None, until: float | None = None) -> list[int]:
        """گروه‌هایی که توی بازه بازی ثبت‌شده داشتن"""
        where, params = self._where(None, None, since, until)
        rows = self._db.query(f"SELECT DISTINCT r.chat_id AS chat_id FROM results r WHERE {where} ORDER BY 1", params)
        return [r["chat_id"] for r in rows]

    _LATEST_NAME = """(SELECT x.name FROM result_players x JOIN results y ON y.id = x.result_id
                        WHERE x.user_id = {uid} ORDER BY y.finished_at DESC, y.id DESC LIMIT 1)"""

    def leaderboard(
        self,
        game_id: str | None = None,
        chat_id: int | None = None,
        limit: int = 10,
        since: float | None = None,
        until: float | None = None,
    ) -> list[PlayerStats]:
        """جدول امتیاز؛ game_id=None یعنی همه‌ی بازی‌ها با هم. ترتیب: برد بیشتر، بعد بازی کمتر، بعد آیدی."""
        where, params = self._where(game_id, chat_id, since, until)
        rows = self._db.query(
            f"""
            SELECT rp.user_id AS user_id,
                   {self._LATEST_NAME.format(uid="rp.user_id")} AS name,
                   COUNT(*) AS played,
                   SUM(rp.is_winner) AS wins,
                   SUM(CASE WHEN r.outcome = 'draw' THEN 1 ELSE 0 END) AS draws
              FROM result_players rp JOIN results r ON r.id = rp.result_id
             WHERE {where}
             GROUP BY rp.user_id
             ORDER BY wins DESC, played ASC, rp.user_id ASC
             LIMIT ?
            """,
            [*params, limit],
        )
        return [PlayerStats(r["user_id"], r["name"], r["played"], r["wins"], r["draws"]) for r in rows]

    def user_stats(
        self,
        user_id: int,
        game_id: str | None = None,
        chat_id: int | None = None,
        since: float | None = None,
        until: float | None = None,
    ) -> PlayerStats | None:
        where, params = self._where(game_id, chat_id, since, until)
        rows = self._db.query(
            f"""
            SELECT COUNT(*) AS played, COALESCE(SUM(rp.is_winner), 0) AS wins,
                   COALESCE(SUM(CASE WHEN r.outcome = 'draw' THEN 1 ELSE 0 END), 0) AS draws,
                   {self._LATEST_NAME.format(uid="?")} AS name
              FROM result_players rp JOIN results r ON r.id = rp.result_id
             WHERE rp.user_id = ? AND {where}
            """,
            [user_id, user_id, *params],
        )
        r = rows[0]
        if r["played"] == 0:
            return None
        return PlayerStats(user_id, r["name"], r["played"], r["wins"], r["draws"])

    def user_breakdown(self, user_id: int, chat_id: int | None = None) -> dict[str, PlayerStats]:
        """آمار یه کاربر به تفکیک بازی (کل تاریخچه)"""
        where, params = self._where(None, chat_id)
        rows = self._db.query(
            f"""
            SELECT r.game_id AS game_id, COUNT(*) AS played, SUM(rp.is_winner) AS wins,
                   SUM(CASE WHEN r.outcome = 'draw' THEN 1 ELSE 0 END) AS draws,
                   {self._LATEST_NAME.format(uid="?")} AS name
              FROM result_players rp JOIN results r ON r.id = rp.result_id
             WHERE rp.user_id = ? AND {where}
             GROUP BY r.game_id
            """,
            [user_id, user_id, *params],
        )
        return {r["game_id"]: PlayerStats(user_id, r["name"], r["played"], r["wins"], r["draws"]) for r in rows}

    def user_rank(
        self,
        user_id: int,
        game_id: str | None = None,
        chat_id: int | None = None,
        since: float | None = None,
        until: float | None = None,
    ) -> tuple[int, int] | None:
        """(رتبه، تعداد کل بازیکن‌ها) با همون ترتیب جدول امتیاز؛ None اگه کاربر بازی نکرده."""
        where, params = self._where(game_id, chat_id, since, until)
        rows = self._db.query(
            f"""
            WITH stats AS (
                SELECT rp.user_id AS user_id, COUNT(*) AS played, SUM(rp.is_winner) AS wins
                  FROM result_players rp JOIN results r ON r.id = rp.result_id
                 WHERE {where}
                 GROUP BY rp.user_id)
            SELECT (SELECT COUNT(*) FROM stats o
                     WHERE o.wins > s.wins
                        OR (o.wins = s.wins AND (o.played < s.played
                            OR (o.played = s.played AND o.user_id < s.user_id)))) + 1 AS rank,
                   (SELECT COUNT(*) FROM stats) AS total
              FROM stats s WHERE s.user_id = ?
            """,
            [*params, user_id],
        )
        if not rows:
            return None
        return rows[0]["rank"], rows[0]["total"]
