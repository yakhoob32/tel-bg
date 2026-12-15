import asyncio
import contextlib
import logging
from logging.handlers import RotatingFileHandler

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramUnauthorizedError
from aiogram.types import BotCommand

from config import DB_PATH, OWNER_IDS, TIMEZONE, load_settings
from games.registry import game_migrations
from handlers import challenges as challenge_handlers
from handlers import diag, errors, fallback, hokm, lobby_game, panel, play, start
from handlers import stats as stats_handlers
from services import runtime
from services.challenges import challenges
from services.janitor import run_janitor
from services.persistence import Persistence
from services.stats import stats
from services.ycoin import YCoinService, load_timezone
from services.ycoin_scheduler import run_ycoin_scheduler
from storage.challenges import ChallengeStore
from storage.coins import CoinStore
from storage.db import Database

log = logging.getLogger("ttt_bot")


def setup_logging() -> None:
    fmt = logging.Formatter("%(asctime)s | %(levelname)s | %(name)s | %(message)s")
    console = logging.StreamHandler()
    console.setFormatter(fmt)
    file = RotatingFileHandler("bot.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    file.setFormatter(fmt)
    logging.basicConfig(level=logging.INFO, handlers=[console, file])


async def run() -> None:
    settings = load_settings()

    session = AiohttpSession(proxy=settings.proxy_url) if settings.proxy_url else None
    bot = Bot(
        token=settings.bot_token,
        session=session,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )

    dp = Dispatcher()
    dp.include_router(challenge_handlers.router)  # اول: متن پیشنهاد سوال توی پیوی نباید گم بشه
    dp.include_router(start.router)
    dp.include_router(diag.router)
    dp.include_router(panel.router)
    dp.include_router(lobby_game.router)
    dp.include_router(play.router)
    dp.include_router(hokm.router)
    dp.include_router(stats_handlers.router)
    dp.include_router(fallback.router)  # باید بعد از همه‌ی هندلرهای callback باشه
    dp.include_router(errors.router)

    janitor: asyncio.Task | None = None
    ycoin_task: asyncio.Task | None = None
    persistence: Persistence | None = None
    db: Database | None = None
    try:
        try:
            me = await bot.get_me()
        except TelegramUnauthorizedError:
            log.error("❌ توکن اشتباهه. توکن رو از BotFather دوباره کپی کن و توی .env بذار.")
            return
        except Exception as e:
            log.error(
                "❌ اتصال به تلگرام برقرار نشد: %s\n"
                "اگه PROXY_URL پر شده، مطمئن شو پورتش درسته و فیلترشکنت روشنه. "
                "اگه بدون فیلترشکن تلگرام باز می‌شه، PROXY_URL رو خالی بذار.",
                e,
            )
            return

        runtime.set_bot_username(me.username)
        log.info("بات بالا اومد: @%s (id=%s)", me.username, me.id)

        # منوی دستورات (دکمه‌ی / توی تلگرام)
        try:
            await bot.set_my_commands(
                [
                    BotCommand(command="panel", description="پنل بازی"),
                    BotCommand(command="top", description="جدول امتیاز گروه"),
                    BotCommand(command="me", description="آمار من"),
                    BotCommand(command="coin", description="کیف پول Y-Coin"),
                    BotCommand(command="challenge", description="سوال جرئت یا حقیقت"),
                    BotCommand(command="suggest", description="پیشنهاد سوال چالشی"),
                    BotCommand(command="start", description="شروع"),
                    BotCommand(command="check", description="بررسی وضعیت بات توی گروه (ادمین)"),
                    BotCommand(command="ping", description="تست زنده بودن بات"),
                ]
            )
        except Exception as e:  # مهم نیست، بات بدون این هم کار می‌کنه
            log.warning("ست کردن منوی دستورات ناموفق بود: %s", e)

        # اگه قبلاً webhook ست شده بود پاکش می‌کنیم؛ کلیک‌های جمع‌شده‌ی زمان خاموشی هم دور ریخته می‌شن
        await bot.delete_webhook(drop_pending_updates=True)

        # دیتابیس: باز کردن، مهاجرت‌ها، برگردوندن لابی‌ها و بازی‌های قبل از ریستارت
        db = Database(DB_PATH, migrations=game_migrations())
        persistence = Persistence(db)
        tz = load_timezone(TIMEZONE)
        ycoin = YCoinService(db, persistence.results, CoinStore(db), tz)
        stats.bind(persistence.results, ycoin=ycoin)
        log.info("Y-Coin فعاله؛ نیمه‌شب به وقت %s", TIMEZONE)
        challenges.bind(ChallengeStore(db))
        if not OWNER_IDS:
            log.warning("OWNER_ID توی .env تنظیم نشده؛ پیشنهاد سوال‌ها برای تایید به کسی نمی‌رسه (با /id آیدی‌ت رو بگیر)")
        report = persistence.restore()
        log.info("دیتابیس %s آماده است؛ %s نشست بازیابی شد، %s نشست خراب حذف شد",
                 DB_PATH, report.restored, report.dropped)
        persistence.attach()
        await persistence.start()

        janitor = asyncio.create_task(run_janitor(bot), name="janitor")
        ycoin_task = asyncio.create_task(run_ycoin_scheduler(bot, ycoin), name="ycoin")
        await dp.start_polling(bot)
    finally:
        for task in (janitor, ycoin_task):
            if task is not None:
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await task
        if persistence is not None:
            await persistence.stop()  # هرچی توی صف مونده نوشته می‌شه
        if db is not None:
            db.close()
        await bot.session.close()


def main() -> None:
    setup_logging()
    try:
        asyncio.run(run())
    except (KeyboardInterrupt, SystemExit):
        log.info("بات متوقف شد.")


if __name__ == "__main__":
    main()
