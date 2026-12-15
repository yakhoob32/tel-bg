import asyncio
import logging
from enum import Enum

from aiogram import Bot
from aiogram.exceptions import (
    TelegramAPIError,
    TelegramBadRequest,
    TelegramForbiddenError,
    TelegramRetryAfter,
)
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

from config import STICKERS
from services.game_manager import Session, SessionState, manager
from views import render

log = logging.getLogger("ttt_bot.utils")

EXPIRED_TEXT = "این پیام قدیمیه (احتمالاً بات ریستارت شده). دوباره /panel بزن."
GAME_GONE_TEXT = "این بازی دیگه فعال نیست. اگه دکمه‌ی «🔄 بازی دوباره» هست بزنش، وگرنه /panel بزن."
STALE_BUTTON_TEXT = "این دکمه دیگه فعال نیست. /panel بزن."

MAX_FLOOD_WAIT = 5  # ثانیه؛ بیشتر از این منتظر نمی‌مونیم

# پیام‌هایی که یعنی پیام یا چت دیگه در دسترس نیست (حذف شده، بات کیک شده، ...)
_GONE_MARKERS = (
    "message to edit not found",
    "message can't be edited",
    "message_id_invalid",
    "chat not found",
)


class EditResult(Enum):
    OK = "ok"
    GONE = "gone"      # پیام حذف شده یا بات دسترسی نداره؛ نشست بی‌معنیه
    FAILED = "failed"  # خطای موقت؛ بعداً دوباره تلاش می‌شه


async def safe_answer(callback: CallbackQuery, text: str | None = None, alert: bool = False) -> None:
    """جواب به callback؛ اگه کلیک خیلی قدیمی باشه خطا نمی‌ده."""
    try:
        await callback.answer(text, show_alert=alert)
    except TelegramAPIError as e:
        log.warning("جواب به callback ناموفق بود: %s", e)


async def _edit(call) -> EditResult:
    for attempt in range(2):
        try:
            await call()
            return EditResult.OK
        except TelegramRetryAfter as e:
            if attempt == 0 and e.retry_after <= MAX_FLOOD_WAIT:
                log.warning("Flood: %s ثانیه صبر می‌کنم و دوباره تلاش می‌کنم", e.retry_after)
                await asyncio.sleep(e.retry_after + 0.5)
                continue
            log.warning("Flood: ویرایش پیام انجام نشد (retry_after=%s)", e.retry_after)
            return EditResult.FAILED
        except TelegramForbiddenError as e:
            log.warning("دسترسی بات به چت قطع شده: %s", e)
            return EditResult.GONE
        except TelegramBadRequest as e:
            text = str(e).lower()
            if "message is not modified" in text:
                return EditResult.OK
            if any(marker in text for marker in _GONE_MARKERS):
                log.warning("پیام دیگه وجود نداره: %s", e)
                return EditResult.GONE
            log.warning("ویرایش پیام ناموفق بود: %s", e)
            return EditResult.FAILED
        except TelegramAPIError as e:
            log.warning("ویرایش پیام ناموفق بود: %s", e)
            return EditResult.FAILED
    return EditResult.FAILED


async def safe_edit(message: Message, text: str, markup: InlineKeyboardMarkup | None = None) -> EditResult:
    return await _edit(lambda: message.edit_text(text, reply_markup=markup))


async def safe_edit_by_id(
    bot: Bot, chat_id: int, message_id: int, text: str, markup: InlineKeyboardMarkup | None = None
) -> EditResult:
    return await _edit(
        lambda: bot.edit_message_text(text, chat_id=chat_id, message_id=message_id, reply_markup=markup)
    )


async def sync_message(message: Message, session: Session) -> EditResult:
    """پیام رو با وضعیت فعلی نشست هماهنگ می‌کنه.

    - اگه پیام دیگه وجود نداشته باشه، نشست از حافظه پاک می‌شه.
    - اگه ویرایش ناموفق باشه، نشست علامت stale می‌خوره تا کلیک بعدی دوباره تلاش کنه.
    """
    text, markup = render(session)
    result = await safe_edit(message, text, markup)
    if result is EditResult.GONE:
        manager.remove(session)
    session.stale = result is EditResult.FAILED
    return result


async def celebrate(message: Message, session: Session) -> None:
    """آخر بازی، اگه استیکر تنظیم شده باشه می‌فرسته (STICKER_WIN / STICKER_DRAW توی .env)."""
    if session.state is not SessionState.FINISHED or session.game is None:
        return
    result = session.game.result()
    event = "draw" if result is None or result.winner is None else "win"
    file_id = STICKERS.get(event)
    if not file_id:
        return
    try:
        await message.answer_sticker(file_id)
    except TelegramAPIError as e:
        log.warning("ارسال استیکر ناموفق بود: %s", e)


async def sync_by_id(bot: Bot, session: Session) -> EditResult:
    """مثل sync_message، ولی وقتی کلیک از جای دیگه‌ای (مثلاً پیوی بازیکن) اومده و خود پیام گروه دستمون نیست."""
    text, markup = render(session)
    result = await safe_edit_by_id(bot, session.chat_id, session.message_id, text, markup)
    if result is EditResult.GONE:
        manager.remove(session)
    session.stale = result is EditResult.FAILED
    return result


async def celebrate_chat(bot: Bot, session: Session) -> None:
    """مثل celebrate، ولی با آیدی چت (برای وقتی پیام گروه دستمون نیست)"""
    if session.state is not SessionState.FINISHED or session.game is None:
        return
    result = session.game.result()
    event = "draw" if result is None or result.winner is None else "win"
    file_id = STICKERS.get(event)
    if not file_id:
        return
    try:
        await bot.send_sticker(session.chat_id, file_id)
    except TelegramAPIError as e:
        log.warning("ارسال استیکر ناموفق بود: %s", e)


async def can_dm(bot: Bot, user_id: int) -> bool:
    """آیا بات می‌تونه توی پیوی به این کاربر پیام بده؟ (کاربر باید بات رو استارت کرده و بلاک نکرده باشه)
    از send_chat_action استفاده می‌کنیم تا پیام مزاحمی نره."""
    try:
        await bot.send_chat_action(user_id, "typing")
        return True
    except (TelegramForbiddenError, TelegramBadRequest):
        return False
    except TelegramAPIError as e:  # خطای موقت یا شبکه: جلوی کاربر رو نمی‌گیریم
        log.warning("بررسی پیوی ناموفق بود (%s)؛ فرض می‌کنیم پیام قابل ارسال است", e)
        return True


NEEDS_START_TEXT = (
    "برای بازی حکم باید ربات رو توی پیوی استارت کنی تا کارت‌هات رو برات بفرسته. "
    "روی دکمه‌ی «🤖 استارت ربات» بزن، Start رو بزن و برگرد."
)


async def delete_quietly(message: Message) -> None:
    try:
        await message.delete()
    except TelegramAPIError as e:
        log.warning("حذف پیام ناموفق بود: %s", e)


async def resolve_session(
    callback: CallbackQuery, expired_text: str = EXPIRED_TEXT
) -> tuple[Message, Session] | None:
    """پیام و نشست مربوط به این کلیک رو پیدا می‌کنه؛ اگه نبود، خودش جواب می‌ده و None برمی‌گردونه."""
    msg = callback.message
    if not isinstance(msg, Message):
        await safe_answer(callback, expired_text, alert=True)
        return None
    session = manager.get(msg.chat.id, msg.message_id)
    if session is None:
        await safe_answer(callback, expired_text, alert=True)
        return None
    return msg, session
