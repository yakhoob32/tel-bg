"""کیف پول و دفتر تراکنش Y-Coin (SQL خالص)."""
from __future__ import annotations

from dataclasses import dataclass

from storage.db import Database

KIND_DAILY_RANK = "daily_rank"


@dataclass(frozen=True)
class CoinEntry:
    id: int
    user_id: int
    amount: int
    kind: str
    period: str
    chat_id: int
    rank: int | None
    note: str | None
    created_at: float


class CoinStore:
    def __init__(self, db: Database) -> None:
        self._db = db

    def award(
        self,
        *,
        user_id: int,
        amount: int,
        kind: str,
        period: str,
        chat_id: int,
        now: float,
        rank: int | None = None,
        note: str | None = None,
    ) -> bool:
        """سکه اضافه می‌کنه و تراکنش رو می‌نویسه (اتمی). اگه همین جایزه قبلاً داده شده باشه
        False برمی‌گردونه و هیچ‌چیز عوض نمی‌شه."""
        with self._db.transaction() as conn:
            cur = conn.execute(
                """
                INSERT OR IGNORE INTO coin_ledger (user_id, amount, kind, period, chat_id, rank, note, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (user_id, amount, kind, period, chat_id, rank, note, now),
            )
            if cur.rowcount == 0:
                return False
            # اول به‌روزرسانی موجودی موجود؛ اگه کیف پولی نبود می‌سازیمش. (با upsert، مقدار منفی
            # قبل از رسیدن به ON CONFLICT توسط CHECK رد می‌شد و خرج کردن ممکن نبود.)
            updated = conn.execute(
                "UPDATE coin_wallets SET balance = balance + ?, updated_at = ? WHERE user_id = ?",
                (amount, now, user_id),
            )
            if updated.rowcount == 0:
                conn.execute(
                    "INSERT INTO coin_wallets (user_id, balance, updated_at) VALUES (?, ?, ?)",
                    (user_id, amount, now),
                )
            return True

    def balance(self, user_id: int) -> int:
        rows = self._db.query("SELECT balance FROM coin_wallets WHERE user_id = ?", (user_id,))
        return rows[0]["balance"] if rows else 0

    def history(self, user_id: int, limit: int = 5) -> list[CoinEntry]:
        rows = self._db.query(
            "SELECT * FROM coin_ledger WHERE user_id = ? ORDER BY id DESC LIMIT ?", (user_id, limit)
        )
        return [CoinEntry(**{k: r[k] for k in r.keys()}) for r in rows]

    def total_in_circulation(self) -> int:
        return self._db.query("SELECT COALESCE(SUM(balance), 0) AS n FROM coin_wallets")[0]["n"]

    # ---------- مقادیر کوچیک سیستم ----------

    def get_meta(self, key: str) -> str | None:
        rows = self._db.query("SELECT value FROM coin_meta WHERE key = ?", (key,))
        return rows[0]["value"] if rows else None

    def set_meta(self, key: str, value: str) -> None:
        with self._db.transaction() as conn:
            conn.execute(
                "INSERT INTO coin_meta (key, value) VALUES (?, ?) "
                "ON CONFLICT (key) DO UPDATE SET value = excluded.value",
                (key, value),
            )
