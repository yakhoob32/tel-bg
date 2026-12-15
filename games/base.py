"""رابط مشترک همه‌ی بازی‌ها. هیچ وابستگی به تلگرام نداره.

هر بازی‌ی جدید از BaseGame ارث می‌بره و باید این‌ها رو داشته باشه:
  play(player_id, action)  ← یه حرکت/انتخاب؛ در صورت نامعتبر بودن GameError پرتاب می‌کنه
  result()                 ← نتیجه‌ی استاندارد (برای امتیازدهی سراسری بعداً)
  to_dict()                ← برای ذخیره در دیتابیس (فاز ۶)
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, ClassVar


class GameError(Exception):
    """خطای پایه‌ی همه‌ی حرکت‌های نامعتبر. پیام (str) برای نمایش به کاربر مناسبه."""


class InvalidMove(GameError):
    """حرکت یا انتخاب نامعتبر"""


class NotYourTurn(GameError):
    """بازیکن اجازه‌ی این کار رو نداره (نوبتش نیست یا اصلاً بازیکن این بازی نیست)"""


class GameFinished(GameError):
    """بازی تموم شده و حرکت جدید قبول نمی‌شه"""


@dataclass(frozen=True)
class GameResult:
    """نتیجه‌ی استاندارد یه بازی تموم‌شده؛ سیستم امتیازدهی فقط همین رو می‌خونه."""
    game_id: str
    players: tuple[int, ...]
    winner: int | None  # None یعنی مساوی (توی بازی‌های تیمی یکی از برنده‌ها)
    details: dict[str, Any] = field(default_factory=dict)
    winners: tuple[int, ...] = ()  # بازی‌های تیمی: همه‌ی بازیکن‌های تیم برنده

    @property
    def winner_ids(self) -> tuple[int, ...]:
        """همه‌ی برنده‌ها (برای بازی دو نفره همون winner)"""
        if self.winners:
            return self.winners
        return () if self.winner is None else (self.winner,)


class BaseGame(ABC):
    game_id: ClassVar[str]

    @property
    @abstractmethod
    def players(self) -> tuple[int, ...]:
        """آیدی بازیکن‌ها"""

    @property
    @abstractmethod
    def is_finished(self) -> bool: ...

    @abstractmethod
    def play(self, player_id: int, action: Any) -> None:
        """یه حرکت یا انتخاب. action قبلاً با parse_action همین بازی تبدیل شده."""

    @abstractmethod
    def result(self) -> GameResult | None:
        """نتیجه‌ی استاندارد، یا None اگه بازی هنوز تموم نشده"""

    @abstractmethod
    def to_dict(self) -> dict[str, Any]:
        """برای ذخیره در دیتابیس"""
