"""سیستم Y-Coin: هر شب ساعت ۰۰:۰۰ به ۳ نفر برتر هر گروه سکه داده می‌شه و جدول روز بعد از صفر شروع می‌شه.

- «ریست جدول» داده‌ای پاک نمی‌کنه؛ جدول روزانه فقط بازیِ بعد از ۰۰:۰۰ امروز رو می‌شماره.
  پس هیچ نتیجه‌ای از دست نمی‌ره و بعداً می‌شه جدول ماهانه هم ساخت (فقط بازه‌ی زمانی فرق می‌کنه).
- جایزه‌ی هر (روز، گروه، کاربر) فقط یک بار داده می‌شه؛ اگه بات خاموش بوده باشه، بعد از روشن شدن
  روزهای جا‌مونده به‌ترتیب حساب می‌شن (حداکثر ۳۱ روز).
- فقط کسی که حداقل یک برد داشته باشه جایزه می‌گیره.
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import date, datetime, time as dtime, timedelta, tzinfo
from typing import Callable
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from storage.coins import KIND_DAILY_RANK, CoinStore
from storage.db import Database
from storage.results import ResultStore

COIN_NAME = "Y-Coin"
PRIZES: tuple[int, ...] = (150, 100, 50)  # نفر اول، دوم، سوم
MAX_CATCHUP_DAYS = 31
META_LAST_SETTLED = "ycoin.last_settled_day"


@dataclass(frozen=True)
class Award:
    chat_id: int
    rank: int
    user_id: int
    name: str
    amount: int


def load_timezone(name: str) -> tzinfo:
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, OSError):
        raise SystemExit(
            f"❌ منطقه‌ی زمانی «{name}» پیدا نشد.\n"
            "اسمش رو توی .env با BOT_TZ درست کن (مثلاً Asia/Tehran یا Asia/Baku).\n"
            "روی ویندوز اگه اسم درسته، بسته‌ی tzdata لازمه: pip install tzdata"
        ) from None


class YCoinService:
    def __init__(
        self,
        db: Database,
        results: ResultStore,
        coins: CoinStore,
        tz: tzinfo,
        prizes: tuple[int, ...] = PRIZES,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._db = db
        self.results = results
        self.coins = coins
        self.tz = tz
        self.prizes = prizes
        self._clock = clock

    # ---------- زمان ----------

    def today(self) -> date:
        return datetime.fromtimestamp(self._clock(), self.tz).date()

    def day_window(self, day: date) -> tuple[float, float]:
        """(شروع، پایان) روز به‌صورت epoch؛ شروع شامل و پایان غیرشامله."""
        start = datetime.combine(day, dtime.min, tzinfo=self.tz).timestamp()
        end = datetime.combine(day + timedelta(days=1), dtime.min, tzinfo=self.tz).timestamp()
        return start, end

    def today_start(self) -> float:
        return self.day_window(self.today())[0]

    def seconds_until_reset(self) -> float:
        return max(0.0, self.day_window(self.today())[1] - self._clock())

    # ---------- جایزه‌ی روزانه ----------

    def settle_day(self, day: date) -> list[Award]:
        """جایزه‌ی یه روز رو (اتمی و تکرارپذیر) می‌ده؛ فقط جایزه‌هایی که تازه داده شدن برمی‌گرده."""
        start, end = self.day_window(day)
        period = day.isoformat()
        now = self._clock()
        awards: list[Award] = []
        with self._db.transaction():
            for chat_id in self.results.active_chats(start, end):
                board = self.results.leaderboard(None, chat_id, limit=len(self.prizes), since=start, until=end)
                winners = [row for row in board if row.wins >= 1]
                for rank, row in enumerate(winners, start=1):
                    amount = self.prizes[rank - 1]
                    given = self.coins.award(
                        user_id=row.user_id, amount=amount, kind=KIND_DAILY_RANK,
                        period=period, chat_id=chat_id, now=now, rank=rank,
                    )
                    if given:
                        awards.append(Award(chat_id, rank, row.user_id, row.name, amount))
            self.coins.set_meta(META_LAST_SETTLED, period)
        return awards

    def pending_days(self) -> list[date]:
        """روزهای تموم‌شده‌ای که هنوز جایزه‌شون حساب نشده (قدیمی‌ترین اول)"""
        yesterday = self.today() - timedelta(days=1)
        raw = self.coins.get_meta(META_LAST_SETTLED)
        if raw is None:
            # اولین اجرا: از امروز شروع می‌کنیم و برای گذشته جایزه‌ای نمی‌دیم
            self.coins.set_meta(META_LAST_SETTLED, yesterday.isoformat())
            return []
        days: list[date] = []
        day = date.fromisoformat(raw) + timedelta(days=1)
        while day <= yesterday:
            days.append(day)
            day += timedelta(days=1)
        return days[-MAX_CATCHUP_DAYS:]

    def run_due(self) -> list[tuple[date, list[Award]]]:
        """همه‌ی روزهای معوق رو حساب می‌کنه. (برای اجرا توی thread)"""
        return [(day, self.settle_day(day)) for day in self.pending_days()]
