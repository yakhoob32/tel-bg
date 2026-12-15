"""پاکسازی دوره‌ای لابی‌ها و بازی‌های رهاشده."""
import asyncio
import logging

from aiogram import Bot

from games.registry import GAMES
from handlers.utils import safe_edit_by_id
from services.hokm_dm import hokm_dm
from services.game_manager import GameManager, SessionState, manager
from views import render

log = logging.getLogger("ttt_bot.janitor")

SWEEP_INTERVAL = 30  # ثانیه


async def sweep(bot: Bot, mgr: GameManager = manager, now: float | None = None) -> int:
    """یک دور پاکسازی. تعداد نشست‌های منقضی‌شده رو برمی‌گردونه."""
    count = 0
    for session in mgr.expired_candidates(now):
        async with session.lock:
            previous = mgr.expire(session, now)  # زیر قفل دوباره چک می‌شه
            if previous is None:
                continue
            count += 1
            log.info("نشست منقضی شد (%s) چت %s پیام %s", previous.value, session.chat_id, session.message_id)
            if previous in (SessionState.WAITING, SessionState.IN_PROGRESS):
                text, markup = render(session)
                await safe_edit_by_id(bot, session.chat_id, session.message_id, text, markup)
                if GAMES[session.game_type].requires_dm:
                    await hokm_dm.close(bot, session)  # پیام‌های خصوصی بازیکن‌ها هم بسته می‌شن
    return count


async def run_janitor(bot: Bot, interval: float = SWEEP_INTERVAL) -> None:
    while True:
        await asyncio.sleep(interval)
        try:
            await sweep(bot)
        except Exception:  # هیچ خطایی نباید پاک‌کننده رو بکشه
            log.exception("خطا در پاکسازی")
