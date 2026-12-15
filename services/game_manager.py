"""مدیریت نشست‌های بازی (لابی ← بازی ← پایان). هیچ وابستگی به تلگرام نداره.

هر نشست با کلید (chat_id, message_id) شناخته می‌شه، پس توی یه گروه می‌تونه
چند بازی هم‌زمان (روی پیام‌های مختلف) وجود داشته باشه.
"""
from __future__ import annotations

import asyncio
import logging
import random
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable

from games.base import BaseGame, GameError, GameFinished
from games.registry import GAMES

log = logging.getLogger("ttt_bot.manager")

# رویدادهایی که به شنونده‌ها (مثلاً ذخیره‌سازی) اطلاع داده می‌شه
EVENT_SAVE = "save"          # نشست ساخته یا عوض شده
EVENT_DELETE = "delete"      # نشست از حافظه پاک شده
EVENT_FINISHED = "finished"  # بازی با نتیجه تموم شده


class SessionState(str, Enum):
    WAITING = "waiting"          # منتظر بازیکن‌ها
    IN_PROGRESS = "in_progress"  # بازی در جریانه
    FINISHED = "finished"        # تموم شده
    CANCELLED = "cancelled"      # لابی توسط سازنده لغو شده
    EXPIRED = "expired"          # به‌خاطر بی‌تحرکی بسته شده


class SessionExists(GameError):
    """برای این پیام قبلاً نشست ساخته شده"""


class AlreadyJoined(GameError):
    """این بازیکن قبلاً ثبت‌نام کرده"""


class NotWaiting(GameError):
    """لابی دیگه باز نیست (پر شده، شروع شده، لغو یا منقضی شده)"""


class NotCreator(GameError):
    """فقط سازنده‌ی لابی اجازه‌ی این کار رو داره"""


class NotPlaying(GameError):
    """الان بازی‌ای در جریان نیست"""


class OpenLobbyExists(GameError):
    """این کاربر توی همین گروه از قبل یه لابی باز داره"""


@dataclass(frozen=True)
class Player:
    id: int
    name: str


@dataclass(frozen=True)
class Ttl:
    """مدت بی‌تحرکی (ثانیه) تا بسته شدن خودکار هر وضعیت"""
    waiting: float = 10 * 60    # لابی بی‌استفاده
    playing: float = 15 * 60    # بازی‌ای که کسی حرکت نمی‌کنه
    finished: float = 30 * 60   # نتیجه‌ی تموم‌شده (فقط از حافظه پاک می‌شه)


@dataclass
class Session:
    chat_id: int
    message_id: int
    game_type: str
    creator: Player
    players: list[Player] = field(default_factory=list)
    state: SessionState = SessionState.WAITING
    game: BaseGame | None = None
    settings: dict[str, Any] = field(default_factory=dict)  # مثلاً {"target": 5}
    created_at: float = 0.0   # ساعت یکنواخت (برای مهلت‌ها)
    updated_at: float = 0.0
    created_epoch: float = 0.0  # زمان واقعی (برای ذخیره‌سازی)
    updated_epoch: float = 0.0
    chat_title: str = ""  # فقط برای نمایش (توی حافظه؛ ذخیره نمی‌شه)
    # True یعنی آخرین ویرایش پیام ناموفق بوده و صفحه‌ی نمایش‌داده‌شده عقب‌تر از وضعیت واقعیه
    stale: bool = False
    # قفل مخصوص همین بازی؛ کلیک‌های هم‌زمان پشت‌سرهم پردازش می‌شن
    lock: asyncio.Lock = field(default_factory=asyncio.Lock, repr=False)

    @property
    def key(self) -> tuple[int, int]:
        return (self.chat_id, self.message_id)

    def player_by_id(self, user_id: int) -> Player | None:
        for p in self.players:
            if p.id == user_id:
                return p
        return None


class GameManager:
    def __init__(
        self,
        rng: random.Random | None = None,
        clock: Callable[[], float] = time.monotonic,
        ttl: Ttl | None = None,
        wall: Callable[[], float] = time.time,
    ) -> None:
        self._sessions: dict[tuple[int, int], Session] = {}
        self._rng = rng or random.Random()
        self._clock = clock
        self._wall = wall
        self._ttl = ttl or Ttl()
        self._listeners: list[Callable[[str, Session], None]] = []

    def __len__(self) -> int:
        return len(self._sessions)

    def clock_now(self) -> float:
        return self._clock()

    def wall_now(self) -> float:
        return self._wall()

    def _touch(self, session: Session) -> None:
        session.updated_at = self._clock()
        session.updated_epoch = self._wall()

    # ---------- شنونده‌ها (ذخیره‌سازی و ...) ----------

    def add_listener(self, listener: Callable[[str, Session], None]) -> None:
        self._listeners.append(listener)

    def remove_listener(self, listener: Callable[[str, Session], None]) -> None:
        if listener in self._listeners:
            self._listeners.remove(listener)

    def _emit(self, event: str, session: Session) -> None:
        for listener in list(self._listeners):
            try:
                listener(event, session)
            except Exception:  # خطای شنونده هیچ‌وقت نباید بازی رو خراب کنه
                log.exception("خطا در شنونده‌ی رویداد %s", event)

    def restore(self, session: Session) -> None:
        """نشستی که از دیتابیس خونده شده رو بدون ارسال رویداد توی حافظه می‌ذاره."""
        if session.key in self._sessions:
            raise SessionExists("این نشست قبلاً وجود داره.")
        self._sessions[session.key] = session

    # ---------- ساخت و پیدا کردن ----------

    def get(self, chat_id: int, message_id: int) -> Session | None:
        return self._sessions.get((chat_id, message_id))

    def ensure_can_create(self, chat_id: int, user_id: int) -> None:
        """هر کاربر توی هر گروه فقط یه لابی باز (در انتظار) می‌تونه داشته باشه؛
        جلوی اسپم کردن گروه با لابی‌های پشت‌سرهم رو می‌گیره."""
        for s in self._sessions.values():
            if s.chat_id == chat_id and s.state is SessionState.WAITING and s.creator.id == user_id:
                raise OpenLobbyExists("تو توی این گروه یه لابی باز داری؛ اول اون رو تموم یا لغو کن.")

    def create(
        self,
        chat_id: int,
        message_id: int,
        game_type: str,
        creator: Player,
        join_creator: bool = False,
        settings: dict[str, Any] | None = None,
    ) -> Session:
        """لابی جدید. با join_creator=True سازنده همون لحظه نفر اول می‌شه."""
        key = (chat_id, message_id)
        if key in self._sessions:
            raise SessionExists("این پنل قبلاً استفاده شده.")
        self.ensure_can_create(chat_id, creator.id)

        now = self._clock()
        epoch = self._wall()
        session = Session(
            chat_id=chat_id,
            message_id=message_id,
            game_type=game_type,
            creator=creator,
            settings=dict(settings or {}),
            created_at=now,
            updated_at=now,
            created_epoch=epoch,
            updated_epoch=epoch,
        )
        if join_creator:
            session.players.append(creator)
        self._sessions[key] = session
        self._emit(EVENT_SAVE, session)
        return session

    def remove(self, session: Session) -> None:
        if self._sessions.get(session.key) is session:
            del self._sessions[session.key]
            self._emit(EVENT_DELETE, session)

    # ---------- لابی ----------

    def join(self, session: Session, player: Player) -> bool:
        """بازیکن رو ثبت می‌کنه. اگه با این نفر ظرفیت پر شد و بازی شروع شد، True برمی‌گردونه."""
        if session.state is not SessionState.WAITING:
            raise NotWaiting("این لابی دیگه باز نیست.")
        if session.player_by_id(player.id) is not None:
            raise AlreadyJoined("تو قبلاً ثبت‌نام کردی ✅")

        session.players.append(player)
        self._touch(session)
        started = len(session.players) >= GAMES[session.game_type].players
        if started:
            self._start(session)
        self._emit(EVENT_SAVE, session)
        return started

    def cancel(self, session: Session, user_id: int) -> None:
        """لغو لابی؛ فقط سازنده و فقط تا قبل از شروع بازی."""
        if session.state is not SessionState.WAITING:
            raise NotWaiting("بازی شروع شده یا لابی بسته شده؛ دیگه نمی‌شه لغوش کرد.")
        if user_id != session.creator.id:
            raise NotCreator("فقط سازنده‌ی لابی می‌تونه لغوش کنه.")
        session.state = SessionState.CANCELLED
        self.remove(session)

    # ---------- بازی ----------

    def play(self, session: Session, user_id: int, action: Any) -> None:
        """یه حرکت یا انتخاب توی بازی در جریان؛ خطاها همه GameError هستن و پیامشون فارسیه."""
        if session.state is SessionState.FINISHED:
            raise GameFinished("بازی تموم شده. «بازی دوباره» رو بزنید.")
        if session.state is not SessionState.IN_PROGRESS or session.game is None:
            raise NotPlaying("الان بازی‌ای در جریان نیست.")

        session.game.play(user_id, action)
        self._touch(session)
        finished = session.game.is_finished
        if finished:
            session.state = SessionState.FINISHED
        self._emit(EVENT_SAVE, session)
        if finished:
            self._emit(EVENT_FINISHED, session)

    def _start(self, session: Session) -> None:
        order = list(session.players)
        self._rng.shuffle(order)  # قرعه‌کشی (مثلاً توی دوز: نفر اول ❌ و شروع‌کننده‌ست)
        session.game = GAMES[session.game_type].factory([p.id for p in order], session.settings)
        session.state = SessionState.IN_PROGRESS
        self._touch(session)

    # ---------- پاکسازی بازی‌های رها شده ----------

    def _is_expired(self, session: Session, now: float) -> bool:
        limits = {
            SessionState.WAITING: self._ttl.waiting,
            SessionState.IN_PROGRESS: self._ttl.playing,
            SessionState.FINISHED: self._ttl.finished,
        }
        limit = limits.get(session.state)
        return limit is not None and now - session.updated_at >= limit

    def expired_candidates(self, now: float | None = None) -> list[Session]:
        """نشست‌هایی که از مهلتشون گذشته (بدون تغییر دادنشون)"""
        now = self._clock() if now is None else now
        return [s for s in list(self._sessions.values()) if self._is_expired(s, now)]

    def expire(self, session: Session, now: float | None = None) -> SessionState | None:
        """نشست رو (اگه واقعاً منقضی شده) از حافظه پاک می‌کنه و وضعیت قبلیش رو برمی‌گردونه.

        باید زیر قفل خود نشست صدا زده بشه. اگه بین جمع‌آوری و اجرا کسی فعالیت
        کرده باشه، None برمی‌گردونه و دست نمی‌زنه.
        لابی/بازی در جریان به EXPIRED می‌رن تا پیامشون به‌روز بشه؛ نتیجه‌ی تموم‌شده
        فقط از حافظه پاک می‌شه.
        """
        now = self._clock() if now is None else now
        if self._sessions.get(session.key) is not session or not self._is_expired(session, now):
            return None
        previous = session.state
        if previous is not SessionState.FINISHED:
            session.state = SessionState.EXPIRED
        self.remove(session)
        return previous


# نمونه‌ی مشترک که هندلرها ازش استفاده می‌کنن
manager = GameManager()
