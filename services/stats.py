"""دسترسی هندلرها به آمار و جدول امتیاز (خوندن از دیتابیس، بدون بلاک کردن event loop)."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass

from storage.coins import CoinEntry, CoinStore
from storage.results import PlayerStats, ResultStore
from services.ycoin import YCoinService

TOP_LIMIT = 10


@dataclass(frozen=True)
class Leaderboard:
    rows: list[PlayerStats]
    total_games: int  # بازی‌های ثبت‌شده با همین فیلتر
    reset_in: float | None = None  # ثانیه تا ریست نیمه‌شب (None = جدول کل تاریخچه)


@dataclass(frozen=True)
class UserReport:
    overall: PlayerStats | None            # همه‌ی گروه‌ها و بازی‌ها
    per_game: dict[str, PlayerStats]       # به تفکیک بازی (همه‌ی گروه‌ها)
    in_chat: PlayerStats | None            # فقط همین گروه (None توی پیوی)
    chat_rank: tuple[int, int] | None      # (رتبه، کل بازیکن‌ها) توی همین گروه
    balance: int = 0                       # موجودی Y-Coin
    in_group: bool = False                 # /me توی گروه زده شده؟


@dataclass(frozen=True)
class BestReport:
    top: list[PlayerStats]              # ۳ نفر برتر
    you: PlayerStats | None             # آمار کسی که دکمه رو زده (توی همین گروه و فیلتر)
    rank: tuple[int, int] | None        # (رتبه، کل بازیکن‌ها)


class StatsService:
    def __init__(self) -> None:
        self._results: ResultStore | None = None
        self._ycoin: YCoinService | None = None
        self._coins: CoinStore | None = None

    def bind(
        self,
        results: ResultStore,
        ycoin: YCoinService | None = None,
        coins: CoinStore | None = None,
    ) -> None:
        """با ycoin، جدول‌ها و رتبه‌ها روزانه (از ۰۰:۰۰ امروز) حساب می‌شن؛ بدونش کل تاریخچه."""
        self._results = results
        self._ycoin = ycoin
        self._coins = coins or (ycoin.coins if ycoin else None)

    def _since(self) -> float | None:
        return self._ycoin.today_start() if self._ycoin else None

    @property
    def available(self) -> bool:
        return self._results is not None

    async def top(self, game_id: str | None, chat_id: int, limit: int = TOP_LIMIT) -> Leaderboard:
        results = self._require()

        since = self._since()
        reset_in = self._ycoin.seconds_until_reset() if self._ycoin else None

        def work() -> Leaderboard:
            return Leaderboard(
                rows=results.leaderboard(game_id, chat_id=chat_id, limit=limit, since=since),
                total_games=results.count(game_id, chat_id, since=since),
                reset_in=reset_in,
            )

        return await asyncio.to_thread(work)

    async def report(self, user_id: int, chat_id: int | None) -> UserReport:
        results = self._require()

        since = self._since()
        coins = self._coins

        def work() -> UserReport:
            return UserReport(
                overall=results.user_stats(user_id),
                per_game=results.user_breakdown(user_id),
                in_chat=results.user_stats(user_id, chat_id=chat_id, since=since) if chat_id is not None else None,
                chat_rank=results.user_rank(user_id, chat_id=chat_id, since=since) if chat_id is not None else None,
                balance=coins.balance(user_id) if coins else 0,
                in_group=chat_id is not None,
            )

        return await asyncio.to_thread(work)

    async def best(self, game_id: str | None, chat_id: int, user_id: int) -> BestReport:
        results = self._require()

        since = self._since()

        def work() -> BestReport:
            return BestReport(
                top=results.leaderboard(game_id, chat_id=chat_id, limit=3, since=since),
                you=results.user_stats(user_id, game_id, chat_id, since=since),
                rank=results.user_rank(user_id, game_id, chat_id, since=since),
            )

        return await asyncio.to_thread(work)

    async def wallet(self, user_id: int, limit: int = 5) -> tuple[int, list[CoinEntry]]:
        """(موجودی، آخرین تراکنش‌ها)"""
        self._require()
        coins = self._coins
        if coins is None:
            return 0, []
        return await asyncio.to_thread(lambda: (coins.balance(user_id), coins.history(user_id, limit)))

    def _require(self) -> ResultStore:
        if self._results is None:
            raise RuntimeError("سرویس آمار به دیتابیس وصل نشده")
        return self._results


# نمونه‌ی مشترک؛ main.py موقع راه‌اندازی bind می‌کنه
stats = StatsService()
