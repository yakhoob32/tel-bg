"""جرئت یا حقیقت: انتخاب سوال برای «چالش»، دریافت پیشنهاد کاربرها و تصمیم مدیر.

منطق اینجاست (بدون وابستگی به تلگرام)؛ هندلرها فقط نتیجه رو نمایش می‌دن.
"""
from __future__ import annotations

import time
from collections import deque
from dataclasses import dataclass
from enum import Enum
from typing import Callable

from services.challenge_seed import SEED_DARES, SEED_TRUTHS
from services.text import normalize
from storage.challenges import DARE, TRUTH, ChallengeStore, Decision, Question, Suggestion

MIN_LEN = 8
MAX_LEN = 300
MAX_PENDING_PER_USER = 3   # هر کاربر حداکثر چند پیشنهاد بررسی‌نشده داشته باشه (جلوی اسپم برای مدیر)
CHAT_COOLDOWN = 3.0        # ثانیه؛ جلوی پشت‌سرهم نوشتن «چالش» توی یه گروه
RECENT_KEEP = 15           # چند سوال آخر هر گروه دوباره تکرار نمی‌شن


class SubmitStatus(str, Enum):
    OK = "ok"
    TOO_SHORT = "too_short"
    TOO_LONG = "too_long"
    DUPLICATE_QUESTION = "duplicate_question"   # همین سوال الان توی لیسته
    DUPLICATE_PENDING = "duplicate_pending"     # همین پیشنهاد منتظر بررسیه
    TOO_MANY_PENDING = "too_many_pending"


@dataclass(frozen=True)
class SubmitResult:
    status: SubmitStatus
    suggestion_id: int | None = None


class PickStatus(str, Enum):
    OK = "ok"
    COOLDOWN = "cooldown"
    EMPTY = "empty"


@dataclass(frozen=True)
class PickResult:
    status: PickStatus
    question: Question | None = None


def clean_text(text: str) -> str:
    """فاصله‌های اضافه رو می‌گیره (خط‌های خالی و فاصله‌ها یکی می‌شن)"""
    return " ".join(text.split())


class ChallengeService:
    def __init__(
        self,
        store: ChallengeStore | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._store = store
        self._clock = clock
        self._recent: dict[int, deque[int]] = {}
        self._last_ask: dict[int, float] = {}

    def bind(self, store: ChallengeStore) -> None:
        self._store = store

    @property
    def available(self) -> bool:
        return self._store is not None

    @property
    def store(self) -> ChallengeStore:
        if self._store is None:
            raise RuntimeError("سرویس چالش به دیتابیس وصل نشده")
        return self._store

    # ---------- «چالش» توی گروه ----------

    def pick(self, chat_id: int) -> PickResult:
        """یه سوال تصادفی برای این گروه؛ سوال‌های اخیر همون گروه تکرار نمی‌شن."""
        now = self._clock()
        last = self._last_ask.get(chat_id)
        if last is not None and now - last < CHAT_COOLDOWN:
            return PickResult(PickStatus.COOLDOWN)
        recent = self._recent.setdefault(chat_id, deque(maxlen=RECENT_KEEP))
        q = self.store.random_question(exclude_ids=list(recent))
        if q is None and recent:           # همه‌ی سوال‌ها اخیراً پرسیده شدن؛ از اول
            recent.clear()
            q = self.store.random_question()
        if q is None:
            return PickResult(PickStatus.EMPTY)
        recent.append(q.id)
        self._last_ask[chat_id] = now
        return PickResult(PickStatus.OK, q)

    # ---------- پیشنهاد کاربر ----------

    def submit(self, user_id: int, user_name: str, text: str) -> SubmitResult:
        text = clean_text(text)
        if len(text) < MIN_LEN:
            return SubmitResult(SubmitStatus.TOO_SHORT)
        if len(text) > MAX_LEN:
            return SubmitResult(SubmitStatus.TOO_LONG)
        norm = normalize(text)
        if self.store.has_active_question(norm):
            return SubmitResult(SubmitStatus.DUPLICATE_QUESTION)
        if self.store.has_pending_norm(norm):
            return SubmitResult(SubmitStatus.DUPLICATE_PENDING)
        if self.store.pending_count(user_id) >= MAX_PENDING_PER_USER:
            return SubmitResult(SubmitStatus.TOO_MANY_PENDING)
        sid = self.store.add_suggestion(user_id, user_name, text, norm, self._clock())
        return SubmitResult(SubmitStatus.OK, sid)

    # ---------- مدیر ----------

    def decide(self, suggestion_id: int, *, approve: bool, kind: str | None) -> tuple[Decision, Suggestion | None]:
        return self.store.decide(suggestion_id, approve=approve, kind=kind, now=self._clock())

    def add_direct(self, kind: str, text: str) -> int | None | str:
        """اضافه کردن مستقیم توسط مدیر. شناسه‌ی سوال، None (تکراری) یا 'short'/'long' برمی‌گردونه."""
        text = clean_text(text)
        if len(text) < MIN_LEN:
            return "short"
        if len(text) > MAX_LEN:
            return "long"
        return self.store.add_question(kind, text, normalize(text), now=self._clock())

    def seed(self) -> tuple[int, int]:
        """سوال‌های شروع رو اضافه می‌کنه (تکراری‌ها نادیده گرفته می‌شن). (تعداد جدید، تعداد تکراری)"""
        added = skipped = 0
        for kind, items in ((TRUTH, SEED_TRUTHS), (DARE, SEED_DARES)):
            for text in items:
                if self.store.add_question(kind, text, normalize(text), now=self._clock()) is None:
                    skipped += 1
                else:
                    added += 1
        return added, skipped

    def remove(self, question_id: int) -> bool:
        return self.store.deactivate(question_id)


# نمونه‌ی مشترک؛ main.py موقع راه‌اندازی bind می‌کنه
challenges = ChallengeService()
