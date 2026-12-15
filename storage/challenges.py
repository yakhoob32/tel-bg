"""سوال‌های جرئت/حقیقت و پیشنهادهای کاربرها (SQL خالص)."""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Sequence

from storage.db import Database

TRUTH = "truth"
DARE = "dare"
KINDS = (TRUTH, DARE)


@dataclass(frozen=True)
class Question:
    id: int
    kind: str
    text: str
    author_name: str | None


@dataclass(frozen=True)
class Suggestion:
    id: int
    user_id: int
    user_name: str
    text: str
    status: str
    kind: str | None


class Decision(str, Enum):
    APPROVED = "approved"
    REJECTED = "rejected"
    DUPLICATE = "duplicate"          # همین سوال قبلاً توی لیسته
    ALREADY_DECIDED = "already"      # قبلاً تایید یا رد شده
    NOT_FOUND = "not_found"


class ChallengeStore:
    def __init__(self, db: Database) -> None:
        self._db = db

    # ---------- سوال‌ها ----------

    def add_question(
        self,
        kind: str,
        text: str,
        norm: str,
        *,
        now: float,
        author_id: int | None = None,
        author_name: str | None = None,
    ) -> int | None:
        """سوال رو اضافه می‌کنه. اگه همین سوال (نرمال‌شده) فعال باشه None برمی‌گردونه؛
        اگه قبلاً پاک شده بود دوباره فعالش می‌کنه."""
        if kind not in KINDS:
            raise ValueError(f"نوع سوال نامعتبر: {kind}")
        with self._db.transaction() as conn:
            row = conn.execute("SELECT id, active FROM challenge_questions WHERE norm = ?", (norm,)).fetchone()
            if row is not None:
                if row["active"]:
                    return None
                conn.execute(
                    "UPDATE challenge_questions SET active = 1, kind = ?, text = ?, author_id = ?, author_name = ? "
                    "WHERE id = ?",
                    (kind, text, author_id, author_name, row["id"]),
                )
                return row["id"]
            cur = conn.execute(
                "INSERT INTO challenge_questions (kind, text, norm, author_id, author_name, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (kind, text, norm, author_id, author_name, now),
            )
            return cur.lastrowid

    def has_active_question(self, norm: str) -> bool:
        rows = self._db.query("SELECT 1 FROM challenge_questions WHERE norm = ? AND active = 1", (norm,))
        return bool(rows)

    def deactivate(self, question_id: int) -> bool:
        with self._db.transaction() as conn:
            cur = conn.execute(
                "UPDATE challenge_questions SET active = 0 WHERE id = ? AND active = 1", (question_id,)
            )
            return cur.rowcount > 0

    def count(self, kind: str | None = None) -> int:
        if kind is None:
            return self._db.query("SELECT COUNT(*) AS n FROM challenge_questions WHERE active = 1")[0]["n"]
        return self._db.query(
            "SELECT COUNT(*) AS n FROM challenge_questions WHERE active = 1 AND kind = ?", (kind,)
        )[0]["n"]

    def random_question(self, exclude_ids: Sequence[int] = (), kind: str | None = None) -> Question | None:
        where, params = ["active = 1"], []
        if exclude_ids:
            where.append(f"id NOT IN ({','.join('?' * len(exclude_ids))})")
            params += list(exclude_ids)
        if kind is not None:
            where.append("kind = ?")
            params.append(kind)
        rows = self._db.query(
            f"SELECT id, kind, text, author_name FROM challenge_questions WHERE {' AND '.join(where)} "
            "ORDER BY RANDOM() LIMIT 1",
            params,
        )
        if not rows:
            return None
        r = rows[0]
        return Question(r["id"], r["kind"], r["text"], r["author_name"])

    # ---------- پیشنهادها ----------

    def add_suggestion(self, user_id: int, user_name: str, text: str, norm: str, now: float) -> int:
        with self._db.transaction() as conn:
            cur = conn.execute(
                "INSERT INTO challenge_suggestions (user_id, user_name, text, norm, created_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (user_id, user_name, text, norm, now),
            )
            return cur.lastrowid

    def pending_count(self, user_id: int | None = None) -> int:
        if user_id is None:
            return self._db.query(
                "SELECT COUNT(*) AS n FROM challenge_suggestions WHERE status = 'pending'"
            )[0]["n"]
        return self._db.query(
            "SELECT COUNT(*) AS n FROM challenge_suggestions WHERE status = 'pending' AND user_id = ?",
            (user_id,),
        )[0]["n"]

    def has_pending_norm(self, norm: str) -> bool:
        return bool(self._db.query(
            "SELECT 1 FROM challenge_suggestions WHERE status = 'pending' AND norm = ?", (norm,)
        ))

    @staticmethod
    def _suggestion(r) -> Suggestion:
        return Suggestion(r["id"], r["user_id"], r["user_name"], r["text"], r["status"], r["kind"])

    def get_suggestion(self, suggestion_id: int) -> Suggestion | None:
        rows = self._db.query("SELECT * FROM challenge_suggestions WHERE id = ?", (suggestion_id,))
        return self._suggestion(rows[0]) if rows else None

    def pending(self, limit: int = 10) -> list[Suggestion]:
        rows = self._db.query(
            "SELECT * FROM challenge_suggestions WHERE status = 'pending' ORDER BY id LIMIT ?", (limit,)
        )
        return [self._suggestion(r) for r in rows]

    def decide(self, suggestion_id: int, *, approve: bool, kind: str | None, now: float) -> tuple[Decision, Suggestion | None]:
        """تایید (با نوع حقیقت/جرئت) یا رد یه پیشنهاد؛ اتمی. هر پیشنهاد فقط یک بار تصمیم‌گیری می‌شه."""
        if approve and kind not in KINDS:
            raise ValueError("برای تایید باید نوع سوال مشخص باشه")
        with self._db.transaction() as conn:
            row = conn.execute("SELECT * FROM challenge_suggestions WHERE id = ?", (suggestion_id,)).fetchone()
            if row is None:
                return Decision.NOT_FOUND, None
            suggestion = self._suggestion(row)
            if row["status"] != "pending":
                return Decision.ALREADY_DECIDED, suggestion
            if not approve:
                conn.execute(
                    "UPDATE challenge_suggestions SET status = 'rejected', decided_at = ? WHERE id = ?",
                    (now, suggestion_id),
                )
                return Decision.REJECTED, suggestion
            qid = self.add_question(
                kind, row["text"], row["norm"], now=now, author_id=row["user_id"], author_name=row["user_name"]
            )
            if qid is None:
                conn.execute(
                    "UPDATE challenge_suggestions SET status = 'duplicate', decided_at = ? WHERE id = ?",
                    (now, suggestion_id),
                )
                return Decision.DUPLICATE, suggestion
            conn.execute(
                "UPDATE challenge_suggestions SET status = 'approved', kind = ?, decided_at = ? WHERE id = ?",
                (kind, now, suggestion_id),
            )
            return Decision.APPROVED, suggestion
