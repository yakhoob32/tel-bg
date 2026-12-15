"""زمان‌بند نیمه‌شب Y-Coin: هر ۳۰ ثانیه چک می‌کنه روزی تموم شده یا نه، جایزه‌ها رو می‌ده
و توی هر گروه نتیجه رو اعلام می‌کنه."""
import asyncio
import logging
from collections import defaultdict
from datetime import timedelta

from aiogram import Bot

from services.ycoin import Award, YCoinService
from views.ycoin import announce_text

log = logging.getLogger("ttt_bot.ycoin")

TICK_INTERVAL = 30   # ثانیه
SEND_DELAY = 0.1     # فاصله‌ی بین پیام‌های گروه‌ها (محدودیت سرعت تلگرام)


async def announce(bot: Bot, awards: list[Award], delay: float = SEND_DELAY) -> int:
    """اعلام نتیجه توی هر گروه (بهترین تلاش؛ خطای یه گروه بقیه رو متوقف نمی‌کنه). تعداد پیام موفق رو برمی‌گردونه."""
    by_chat: dict[int, list[Award]] = defaultdict(list)
    for a in awards:
        by_chat[a.chat_id].append(a)
    sent = 0
    for chat_id, items in by_chat.items():
        try:
            await bot.send_message(chat_id, announce_text(sorted(items, key=lambda a: a.rank)))
            sent += 1
        except Exception as e:  # بات از گروه حذف شده، دسترسی نداره، ...
            log.warning("اعلام نتیجه توی چت %s ناموفق بود: %s", chat_id, e)
        await asyncio.sleep(delay)
    return sent


async def tick(bot: Bot, svc: YCoinService, delay: float = SEND_DELAY) -> int:
    """یک دور: روزهای معوق رو حساب می‌کنه و فقط برای «دیروز» اعلام می‌کنه (روزهای قدیمی‌تر بی‌سروصدا)."""
    done = await asyncio.to_thread(svc.run_due)
    yesterday = svc.today() - timedelta(days=1)
    total = 0
    for day, awards in done:
        log.info("جایزه‌ی روز %s داده شد: %s نفر", day, len(awards))
        if day == yesterday and awards:
            await announce(bot, awards, delay)
        total += len(awards)
    return total


async def run_ycoin_scheduler(bot: Bot, svc: YCoinService, interval: float = TICK_INTERVAL) -> None:
    while True:
        try:
            await tick(bot, svc)
        except Exception:  # هیچ خطایی نباید زمان‌بند رو بکشه
            log.exception("خطا در زمان‌بند Y-Coin")
        await asyncio.sleep(interval)
