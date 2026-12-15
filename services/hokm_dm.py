"""پیام‌های خصوصی بازی حکم: کارت‌های هر بازیکن توی پیوی خودش.

سیاست (برای کم بودن تعداد پیام‌ها و ارسال اعلان به‌موقع):
- شروع بازی، انتخاب حکم و هر دست جدید: برای هر ۴ نفر پیام تازه (قبلی پاک می‌شه).
- بعد از بازی کردن یه کارت: پیام خودِ بازیکن ویرایش می‌شه (کارت حذف می‌شه) و برای نفر بعدی
  پیام تازه می‌رسه («نوبت توئه!») تا اعلان بگیره.
- پایان بازی: همه‌ی پیام‌ها بسته می‌شن (دکمه‌ها برداشته می‌شن).
شناسه‌ی پیام‌ها فقط توی حافظه‌ان؛ بعد از ریستارت بات، اولین رویداد پیام تازه می‌فرسته و دکمه‌های قدیمی
همچنان درست کار می‌کنن چون هر کلیک با وضعیت واقعی بازی چک می‌شه.
"""
from __future__ import annotations

import asyncio
import logging

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError, TelegramRetryAfter

from handlers.utils import EditResult, safe_edit_by_id
from services.game_manager import Session
from views.hokm import dm_closed_text, dm_view

log = logging.getLogger("ttt_bot.hokm_dm")


class HokmDm:
    def __init__(self) -> None:
        self._ids: dict[tuple[int, int], dict[int, int]] = {}
        self._warned: set[tuple[tuple[int, int], int]] = set()

    # ---------- شناسه‌ی پیام‌ها ----------

    def remember(self, session: Session, user_id: int, message_id: int) -> None:
        self._ids.setdefault(session.key, {})[user_id] = message_id

    def forget(self, session: Session) -> None:
        self._ids.pop(session.key, None)
        self._warned = {w for w in self._warned if w[0] != session.key}

    def known(self, session: Session, user_id: int) -> int | None:
        return self._ids.get(session.key, {}).get(user_id)

    # ---------- ارسال و ویرایش ----------

    async def _delete(self, bot: Bot, user_id: int, message_id: int) -> None:
        try:
            await bot.delete_message(user_id, message_id)
        except TelegramAPIError as e:
            log.debug("پاک کردن پیام قبلی ممکن نشد: %s", e)

    async def send_fresh(self, bot: Bot, session: Session, user_id: int) -> bool:
        """پیام تازه (اعلان می‌ده) و پاک کردن پیام قبلی. False یعنی نشد (مثلاً بات رو بلاک کرده)."""
        text, markup = dm_view(session, user_id)
        old = self.known(session, user_id)
        sent = None
        for attempt in (1, 2):
            try:
                sent = await bot.send_message(user_id, text, reply_markup=markup)
                break
            except TelegramRetryAfter as e:
                if attempt == 1 and e.retry_after <= 5:
                    await asyncio.sleep(e.retry_after + 0.5)
                    continue
                log.warning("Flood موقع ارسال کارت به %s", user_id)
                return False
            except TelegramAPIError as e:
                log.warning("ارسال کارت به %s ناموفق بود: %s", user_id, e)
                return False
        if sent is None:
            return False
        self.remember(session, user_id, sent.message_id)
        if old is not None:
            await self._delete(bot, user_id, old)
        return True

    async def edit(self, bot: Bot, session: Session, user_id: int) -> bool:
        """ویرایش پیام فعلی بازیکن؛ اگه نشد پیام تازه می‌فرسته"""
        old = self.known(session, user_id)
        if old is None:
            return await self.send_fresh(bot, session, user_id)
        text, markup = dm_view(session, user_id)
        if await safe_edit_by_id(bot, user_id, old, text, markup) is EditResult.OK:
            return True
        return await self.send_fresh(bot, session, user_id)

    # ---------- رویدادها ----------

    async def on_deal(self, bot: Bot, session: Session) -> list[int]:
        """پخش ورق (شروع بازی، حکم انتخاب شد، یا دست جدید): پیام تازه برای هر ۴ نفر. آیدی کسانی که نشد رو برمی‌گردونه."""
        assert session.game is not None
        failed = []
        for uid in session.game.players:
            if not await self.send_fresh(bot, session, uid):
                failed.append(uid)
        return failed

    async def on_move(self, bot: Bot, session: Session, mover_id: int) -> list[int]:
        """بعد از بازی کردن یه کارت: نوبت نفر بعدی (پیام تازه) و به‌روزرسانی پیام خود بازیکن"""
        assert session.game is not None
        failed = []
        nxt = session.game.current_player
        if nxt is not None and nxt != mover_id and not await self.send_fresh(bot, session, nxt):
            failed.append(nxt)
        if not await self.edit(bot, session, mover_id):
            failed.append(mover_id)
        return failed

    async def close(self, bot: Bot, session: Session) -> None:
        """پایان یا انقضای بازی: پیام‌های پیوی بسته می‌شن (دکمه‌ها برداشته می‌شن)"""
        text = dm_closed_text(session)
        for uid, mid in list(self._ids.get(session.key, {}).items()):
            await safe_edit_by_id(bot, uid, mid, text, None)
        self.forget(session)

    # ---------- هشدار توی گروه ----------

    async def warn_unreachable(self, bot: Bot, session: Session, failed: list[int]) -> None:
        """اگه بات نتونه برای کسی پیام بده، یک بار توی گروه خبر می‌ده"""
        fresh = [uid for uid in failed if (session.key, uid) not in self._warned]
        if not fresh:
            return
        names = "، ".join(
            (session.player_by_id(uid).name if session.player_by_id(uid) else str(uid)) for uid in fresh
        )
        self._warned.update((session.key, uid) for uid in fresh)
        try:
            await bot.send_message(
                session.chat_id,
                f"⚠️ نتونستم برای {names} پیام خصوصی بفرستم.\n"
                "باید ربات رو توی پیوی استارت کنن (یا بلاکش نکرده باشن) و بعد «🃏 دست من» رو بزنن.",
            )
        except TelegramAPIError as e:
            log.warning("هشدار توی گروه ارسال نشد: %s", e)


hokm_dm = HokmDm()
