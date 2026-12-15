"""اتصال SQLite، مهاجرت‌ها (migrations) و تراکنش. فقط stdlib (sqlite3)؛ هیچ وابستگی به تلگرام یا بازی‌ها نداره.

مهاجرت‌ها با «اسم» ثبت می‌شن (نه شماره)، پس هر بازی می‌تونه مهاجرت‌های جدول‌های خودش رو جدا
و بدون دست‌زدن به بقیه اضافه کنه (اسمشون با آیدی بازی شروع می‌شه، مثلاً rps_0001_stats).
"""
from __future__ import annotations

import logging
import sqlite3
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Iterator

log = logging.getLogger("ttt_bot.db")


@dataclass(frozen=True)
class Migration:
    name: str  # یکتا و ثابت؛ هیچ‌وقت عوضش نکن
    sql: str   # یک یا چند دستور SQL


CORE_MIGRATIONS: tuple[Migration, ...] = (
    Migration(
        "core_0001_init",
        """
        -- نشست‌های در جریان (لابی / بازی / نتیجه‌ی اخیر). وضعیت داخلی هر بازی (game_state)
        -- فقط به‌صورت JSON ذخیره می‌شه و خود همون بازی می‌نویسه و می‌خونه‌ش.
        CREATE TABLE sessions (
            chat_id      INTEGER NOT NULL,
            message_id   INTEGER NOT NULL,
            game_type    TEXT    NOT NULL,
            state        TEXT    NOT NULL,
            creator_id   INTEGER NOT NULL,
            creator_name TEXT    NOT NULL,
            players      TEXT    NOT NULL,  -- JSON: [[id, name], ...]
            settings     TEXT    NOT NULL,  -- JSON
            game_version INTEGER,
            game_state   TEXT,              -- JSON (فقط وقتی بازی ساخته شده)
            created_at   REAL    NOT NULL,  -- epoch
            updated_at   REAL    NOT NULL,  -- epoch
            PRIMARY KEY (chat_id, message_id)
        );
        CREATE INDEX idx_sessions_state ON sessions(state);

        -- نتیجه‌ی بازی‌های تموم‌شده؛ منبع امتیازدهی. هر بازی یک بار ثبت می‌شه.
        CREATE TABLE results (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            chat_id     INTEGER NOT NULL,
            message_id  INTEGER NOT NULL,
            game_id     TEXT    NOT NULL,
            outcome     TEXT    NOT NULL CHECK (outcome IN ('win', 'draw')),
            winner_id   INTEGER,
            settings    TEXT    NOT NULL,
            details     TEXT    NOT NULL,
            finished_at REAL    NOT NULL,
            UNIQUE (chat_id, message_id)
        );
        CREATE INDEX idx_results_game ON results(game_id, chat_id);

        CREATE TABLE result_players (
            result_id INTEGER NOT NULL REFERENCES results(id) ON DELETE CASCADE,
            user_id   INTEGER NOT NULL,
            name      TEXT    NOT NULL,
            is_winner INTEGER NOT NULL,
            PRIMARY KEY (result_id, user_id)
        );
        CREATE INDEX idx_result_players_user ON result_players(user_id);
        """,
    ),
    Migration(
        "core_0002_ycoin",
        """
        -- Y-Coin: موجودی هر کاربر (سراسری، برای همه‌ی گروه‌ها)
        CREATE TABLE coin_wallets (
            user_id    INTEGER PRIMARY KEY,
            balance    INTEGER NOT NULL DEFAULT 0 CHECK (balance >= 0),
            updated_at REAL    NOT NULL
        );

        -- دفتر تراکنش‌ها: هر تغییر موجودی یک ردیف (مثبت = دریافت، منفی = خرج برای آینده)
        CREATE TABLE coin_ledger (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id    INTEGER NOT NULL,
            amount     INTEGER NOT NULL,
            kind       TEXT    NOT NULL,            -- مثلاً daily_rank
            period     TEXT    NOT NULL,            -- مثلاً 2026-10-18
            chat_id    INTEGER NOT NULL DEFAULT 0,
            rank       INTEGER,
            note       TEXT,
            created_at REAL    NOT NULL
        );
        CREATE INDEX idx_coin_ledger_user ON coin_ledger(user_id, id);
        -- جایزه‌ی روزانه برای هر (روز، گروه، کاربر) فقط یک بار داده می‌شه (تکرارپذیر و بی‌خطر)
        CREATE UNIQUE INDEX uq_coin_ledger_daily ON coin_ledger(kind, period, chat_id, user_id)
            WHERE kind = 'daily_rank';

        -- مقادیر کوچیک سیستم (مثل آخرین روزی که جایزه‌ش داده شده)
        CREATE TABLE coin_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        """,
    ),
    Migration(
        "core_0003_challenges",
        """
        -- سوال‌های جرئت/حقیقت. norm = متن نرمال‌شده (برای جلوگیری از سوال تکراری)
        CREATE TABLE challenge_questions (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            kind        TEXT    NOT NULL CHECK (kind IN ('truth', 'dare')),
            text        TEXT    NOT NULL,
            norm        TEXT    NOT NULL UNIQUE,
            author_id   INTEGER,
            author_name TEXT,
            active      INTEGER NOT NULL DEFAULT 1,
            created_at  REAL    NOT NULL
        );
        CREATE INDEX idx_challenge_questions_active ON challenge_questions(active, kind);

        -- پیشنهادهای کاربرها؛ فقط مدیر تایید یا رد می‌کنه
        CREATE TABLE challenge_suggestions (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id    INTEGER NOT NULL,
            user_name  TEXT    NOT NULL,
            text       TEXT    NOT NULL,
            norm       TEXT    NOT NULL,
            status     TEXT    NOT NULL DEFAULT 'pending'
                       CHECK (status IN ('pending', 'approved', 'rejected', 'duplicate')),
            kind       TEXT,
            created_at REAL    NOT NULL,
            decided_at REAL
        );
        CREATE INDEX idx_challenge_suggestions_status ON challenge_suggestions(status, id);
        CREATE INDEX idx_challenge_suggestions_user ON challenge_suggestions(user_id, status);
        """,
    ),
)


class MigrationError(RuntimeError):
    pass


class Database:
    """یه اتصال مشترک و thread-safe. تراکنش‌ها تودرتو می‌تونن باشن (فقط بیرونی‌ترین commit می‌کنه)."""

    def __init__(self, path: str, migrations: Iterable[Migration | tuple[str, str]] = ()) -> None:
        self.path = path
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        # isolation_level=None: autocommit؛ تراکنش‌ها رو خودمون صریح BEGIN/COMMIT می‌کنیم
        self._conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self._conn.row_factory = sqlite3.Row
        self._lock = threading.RLock()
        self._depth = 0
        self._conn.execute("PRAGMA foreign_keys = ON")
        self._conn.execute("PRAGMA busy_timeout = 5000")
        if path != ":memory:":
            self._conn.execute("PRAGMA journal_mode = WAL")
            self._conn.execute("PRAGMA synchronous = NORMAL")
        try:
            all_migrations = list(CORE_MIGRATIONS) + [
                m if isinstance(m, Migration) else Migration(*m) for m in migrations
            ]
            self._migrate(all_migrations)
        except BaseException:
            # اگه مهاجرت شکست بخوره، اتصال باز نمی‌مونه (روی ویندوز فایل قفل می‌شد)
            self._conn.close()
            raise

    # ---------- مهاجرت ----------

    def _migrate(self, migrations: list[Migration]) -> None:
        names = [m.name for m in migrations]
        if len(set(names)) != len(names):
            raise MigrationError("اسم مهاجرت‌ها باید یکتا باشه")
        with self._lock:
            self._conn.execute(
                "CREATE TABLE IF NOT EXISTS _migrations (name TEXT PRIMARY KEY, applied_at REAL NOT NULL)"
            )
            applied = {r["name"] for r in self._conn.execute("SELECT name FROM _migrations")}
            unknown = applied - set(names)
            if unknown:
                log.warning("مهاجرت‌های ناشناس توی دیتابیس (نسخه‌ی جدیدتر بات؟): %s", sorted(unknown))
            for m in migrations:
                if m.name in applied:
                    continue
                log.info("اعمال مهاجرت %s", m.name)
                body = m.sql.strip()
                if not body.endswith(";"):
                    body += ";"  # مهاجرتی که آخرش ; نداره هم درست کار کنه
                try:
                    self._conn.executescript(
                        "BEGIN;\n"
                        f"{body}\n"
                        f"INSERT INTO _migrations(name, applied_at) VALUES ('{m.name}', {time.time()});\n"
                        "COMMIT;"
                    )
                except sqlite3.Error as e:
                    if self._conn.in_transaction:
                        self._conn.execute("ROLLBACK")
                    raise MigrationError(f"مهاجرت {m.name} ناموفق بود: {e}") from e

    def applied_migrations(self) -> list[str]:
        return [r["name"] for r in self.query("SELECT name FROM _migrations ORDER BY applied_at, name")]

    # ---------- دسترسی ----------

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            outer = self._depth == 0
            if outer:
                self._conn.execute("BEGIN IMMEDIATE")
            self._depth += 1
            try:
                yield self._conn
            except BaseException:
                self._depth -= 1
                if outer:
                    self._conn.execute("ROLLBACK")
                raise
            else:
                self._depth -= 1
                if outer:
                    self._conn.execute("COMMIT")

    def query(self, sql: str, params: tuple[Any, ...] | list[Any] = ()) -> list[sqlite3.Row]:
        with self._lock:
            return self._conn.execute(sql, params).fetchall()

    def close(self) -> None:
        with self._lock:
            self._conn.close()
