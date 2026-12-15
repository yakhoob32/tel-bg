"""اتصال GameManager به دیتابیس.

- هر تغییر نشست (ساخت، ثبت‌نام، حرکت، پاک شدن) از طریق رویداد به این سرویس می‌رسه.
- «عکس» نشست همون لحظه (هم‌زمان) گرفته می‌شه و توی صف می‌ره؛ یه worker پس‌زمینه
  به‌ترتیب و دسته‌ای توی SQLite می‌نویسه. پس هیچ هندلری منتظر دیسک نمی‌مونه.
- هنگام خاموش شدن، صف کامل نوشته می‌شه (flush).
- بعد از ریستارت، نشست‌ها با restore() برمی‌گردن و بازی‌ها ادامه پیدا می‌کنن.
"""
from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import dataclass
from typing import Any

from games.registry import GAMES
from services.game_manager import (
    EVENT_DELETE,
    EVENT_FINISHED,
    EVENT_SAVE,
    GameManager,
    Player,
    Session,
    SessionState,
    manager,
)
from storage.db import Database
from storage.results import ResultRow, ResultStore
from storage.sessions import SessionRow, SessionStore

log = logging.getLogger("ttt_bot.persistence")


class CorruptRow(ValueError):
    """ردیف ذخیره‌شده قابل بازیابی نیست"""


def _dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


# ---------- تبدیل نشست ↔ ردیف (توابع خالص و قابل تست) ----------

def session_to_row(session: Session) -> SessionRow:
    spec = GAMES[session.game_type]
    game_state = game_version = None
    if session.game is not None:
        game_state = _dumps(spec.dump_game(session.game))
        game_version = spec.state_version
    return SessionRow(
        chat_id=session.chat_id,
        message_id=session.message_id,
        game_type=session.game_type,
        state=session.state.value,
        creator_id=session.creator.id,
        creator_name=session.creator.name,
        players=_dumps([[p.id, p.name] for p in session.players]),
        settings=_dumps(session.settings),
        game_version=game_version,
        game_state=game_state,
        created_at=session.created_epoch,
        updated_at=session.updated_epoch,
    )


def session_from_row(row: SessionRow, clock_now: float, wall_now: float) -> Session:
    """ردیف رو به نشست تبدیل می‌کنه. زمان بی‌تحرکی حفظ می‌شه (مدت خاموشی بات هم حساب می‌شه)."""
    spec = GAMES.get(row.game_type)
    if spec is None:
        raise CorruptRow(f"بازی ناشناس: {row.game_type}")
    try:
        state = SessionState(row.state)
        players = [Player(int(pid), str(name)) for pid, name in json.loads(row.players)]
        settings = json.loads(row.settings)
        if not isinstance(settings, dict):
            raise CorruptRow("settings باید dict باشه")
        game = None
        if state in (SessionState.IN_PROGRESS, SessionState.FINISHED, SessionState.EXPIRED):
            if row.game_state is None or row.game_version is None:
                raise CorruptRow("وضعیت بازی ذخیره نشده")
            game = spec.load_game(json.loads(row.game_state), row.game_version)
    except CorruptRow:
        raise
    except Exception as e:  # JSON خراب، کلید گم‌شده، نسخه‌ی ناسازگار، ...
        raise CorruptRow(f"ردیف نامعتبر: {e!r}") from e

    idle = max(0.0, wall_now - row.updated_at)
    age = max(idle, wall_now - row.created_at)
    return Session(
        chat_id=row.chat_id,
        message_id=row.message_id,
        game_type=row.game_type,
        creator=Player(row.creator_id, row.creator_name),
        players=players,
        state=state,
        game=game,
        settings=settings,
        created_at=clock_now - age,
        updated_at=clock_now - idle,
        created_epoch=row.created_at,
        updated_epoch=row.updated_at,
    )


def result_row_from_session(session: Session) -> ResultRow | None:
    if session.game is None:
        return None
    result = session.game.result()
    if result is None:
        return None
    names = {p.id: p.name for p in session.players}
    return ResultRow(
        chat_id=session.chat_id,
        message_id=session.message_id,
        game_id=result.game_id,
        outcome="draw" if result.winner is None else "win",
        winner_id=result.winner,
        finished_at=session.updated_epoch,
        players=[(pid, names.get(pid, str(pid)), pid in result.winner_ids) for pid in result.players],
        settings=dict(session.settings),
        details=dict(result.details),
    )


# ---------- سرویس ----------

@dataclass(frozen=True)
class RestoreReport:
    restored: int
    dropped: int


class Persistence:
    def __init__(self, db: Database, mgr: GameManager = manager) -> None:
        self._db = db
        self._mgr = mgr
        self.sessions = SessionStore(db)
        self.results = ResultStore(db)
        self._queue: asyncio.Queue | None = None
        self._worker: asyncio.Task | None = None

    # ----- بازیابی بعد از ریستارت -----

    def restore(self) -> RestoreReport:
        restored = dropped = 0
        clock_now, wall_now = self._mgr.clock_now(), self._mgr.wall_now()
        for row in self.sessions.load_all():
            try:
                self._mgr.restore(session_from_row(row, clock_now, wall_now))
                restored += 1
            except Exception as e:
                dropped += 1
                log.warning("نشست %s/%s قابل بازیابی نبود و حذف شد: %s", row.chat_id, row.message_id, e)
                self.sessions.delete(row.chat_id, row.message_id)
        return RestoreReport(restored, dropped)

    # ----- چرخه‌ی عمر -----

    def attach(self) -> None:
        self._mgr.add_listener(self._on_event)

    def detach(self) -> None:
        self._mgr.remove_listener(self._on_event)

    async def start(self) -> None:
        self._queue = asyncio.Queue()
        self._worker = asyncio.create_task(self._run(), name="persistence")

    async def stop(self, timeout: float = 10.0) -> None:
        """صف رو کامل می‌نویسه و worker رو می‌بنده."""
        queue, worker = self._queue, self._worker
        self.detach()
        if queue is not None:
            try:
                await asyncio.wait_for(queue.join(), timeout)
            except asyncio.TimeoutError:
                log.error("ذخیره‌ی %s رویداد باقی‌مونده تموم نشد", queue.qsize())
        if worker is not None:
            worker.cancel()
            try:
                await worker
            except asyncio.CancelledError:
                pass
        self._queue = self._worker = None

    # ----- صف -----

    def _on_event(self, event: str, session: Session) -> None:
        if self._queue is None:
            return
        if event == EVENT_SAVE:
            op: tuple[str, Any] = ("save", session_to_row(session))
        elif event == EVENT_DELETE:
            op = ("delete", (session.chat_id, session.message_id))
        elif event == EVENT_FINISHED:
            row = result_row_from_session(session)
            if row is None:
                return
            op = ("result", row)
        else:
            return
        self._queue.put_nowait(op)  # «عکس» همین الان گرفته شد؛ تغییرهای بعدی نشست روش اثر نداره

    async def _run(self) -> None:
        queue = self._queue
        assert queue is not None
        while True:
            batch = [await queue.get()]
            while True:
                try:
                    batch.append(queue.get_nowait())
                except asyncio.QueueEmpty:
                    break
            try:
                for attempt in (1, 2):
                    try:
                        await asyncio.to_thread(self._apply, batch)
                        break
                    except Exception:
                        log.exception("نوشتن %s رویداد در دیتابیس ناموفق بود (تلاش %s)", len(batch), attempt)
                        if attempt == 1:
                            await asyncio.sleep(0.5)
            finally:
                for _ in batch:
                    queue.task_done()

    def _apply(self, batch: list[tuple[str, Any]]) -> None:
        with self._db.transaction():
            for kind, payload in batch:
                if kind == "save":
                    self.sessions.upsert(payload)
                elif kind == "delete":
                    self.sessions.delete(*payload)
                elif kind == "result":
                    self.results.record(payload)
