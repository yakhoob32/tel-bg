"""حرکت‌های بازی‌ها و «بازی دوباره»."""
import logging
import re

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.types import CallbackQuery, Message

from games.base import GameError
from games.registry import GAMES
from handlers.utils import (
    GAME_GONE_TEXT,
    NEEDS_START_TEXT,
    STALE_BUTTON_TEXT,
    EditResult,
    can_dm,
    celebrate,
    delete_quietly,
    resolve_session,
    safe_answer,
    sync_message,
)
from keyboards import CB_AGAIN
from services.game_manager import Player, SessionState, manager

log = logging.getLogger("ttt_bot.play")
router = Router(name="play")

PLACEHOLDER_TEXT = "⏳ در حال ساخت بازی..."
_MOVE_RE = re.compile(r"^([a-z0-9]+):mv:(.+)$")


def parse_move(data: str | None) -> tuple[str, str] | None:
    """'ttt:mv:4' ← ('ttt', '4')؛ برای هر چیز دیگه‌ای None"""
    m = _MOVE_RE.match(data or "")
    if m is None or m.group(1) not in GAMES:
        return None
    return m.group(1), m.group(2)


@router.callback_query(F.data.func(lambda d: parse_move(d) is not None))
async def cb_move(callback: CallbackQuery) -> None:
    parsed = parse_move(callback.data)
    if parsed is None:
        await safe_answer(callback)
        return
    game_id, raw = parsed
    spec = GAMES[game_id]

    resolved = await resolve_session(callback, expired_text=GAME_GONE_TEXT)
    if resolved is None:
        return
    msg, session = resolved

    async with session.lock:
        if session.game_type != game_id:
            await safe_answer(callback, STALE_BUTTON_TEXT)
            return
        try:
            action = spec.parse_action(raw)
            manager.play(session, callback.from_user.id, action)
        except GameError as e:
            # حرکت نامعتبر (نوبت، خونه‌ی پر، تماشاچی، انتخاب تکراری، ...) فقط یه پیام کوتاه
            if session.stale:
                await sync_message(msg, session)  # صفحه‌ی عقب‌مونده رو درست می‌کنیم
            await safe_answer(callback, str(e))
            return
        await sync_message(msg, session)
        if session.state is SessionState.FINISHED:
            await celebrate(msg, session)

    await safe_answer(callback, spec.ack(action))


async def _send_placeholder(msg: Message) -> Message | None:
    """پیام جدید (ریپلای به نتیجه‌ی قبلی تا بچه‌ها بهش دسترسی داشته باشن)"""
    try:
        return await msg.reply(PLACEHOLDER_TEXT)
    except TelegramAPIError as e:
        log.warning("ریپلای ناموفق بود، بدون ریپلای می‌فرستم: %s", e)
    try:
        return await msg.answer(PLACEHOLDER_TEXT)
    except TelegramAPIError as e:
        log.warning("ارسال پیام جدید ناموفق بود: %s", e)
        return None


@router.callback_query(F.data.startswith(CB_AGAIN))
async def cb_again(callback: CallbackQuery, bot: Bot) -> None:
    """بازی دوباره: هر کسی می‌تونه بزنه. یه پیام (لابی) جدید زیر نتیجه‌ی قبلی ساخته می‌شه،
    کلیک‌کننده نفر اول می‌شه و لابی منتظر نفر دوم می‌مونه. نتیجه‌ی قبلی و دکمه‌ش سر جاش می‌مونه
    تا چند گروه مستقل بتونن ازش بازی دوباره بسازن. تنظیمات (مثلاً امتیاز هدف) از خود دکمه
    خونده می‌شه، پس به نشست قبلی نیازی نیست و بعد از ریستارت بات هم کار می‌کنه."""
    parts = (callback.data or "")[len(CB_AGAIN):].split(":")
    spec = GAMES.get(parts[0])
    settings = spec.settings_for(parts[1] if len(parts) > 1 else None) if spec is not None else None
    msg = callback.message
    if spec is None or settings is None or not isinstance(msg, Message):
        await safe_answer(callback, STALE_BUTTON_TEXT, alert=True)
        return

    user = callback.from_user
    player = Player(user.id, user.full_name)
    chat_id = msg.chat.id

    try:
        manager.ensure_can_create(chat_id, user.id)
    except GameError as e:
        await safe_answer(callback, str(e), alert=True)
        return

    if spec.requires_dm and not await can_dm(bot, user.id):
        await safe_answer(callback, NEEDS_START_TEXT, alert=True)
        return

    # اول پیام رو می‌فرستیم تا message_id داشته باشیم، بعد نشست رو می‌سازیم
    # و در آخر دکمه‌ها رو می‌ذاریم تا هیچ کلیکی قبل از ساخته شدن نشست نرسه.
    sent = await _send_placeholder(msg)
    if sent is None:
        await safe_answer(callback, "ساخت بازی جدید ناموفق بود، دوباره امتحان کن.", alert=True)
        return

    try:
        session = manager.create(
            chat_id, sent.message_id, spec.id, player, join_creator=True, settings=settings
        )
    except GameError as e:  # مثلاً دو کلیک هم‌زمان از یه نفر
        await delete_quietly(sent)
        await safe_answer(callback, str(e), alert=True)
        return

    session.chat_title = getattr(msg.chat, "title", None) or ""
    if await sync_message(sent, session) is not EditResult.OK:
        manager.remove(session)
        await delete_quietly(sent)
        await safe_answer(callback, "ساخت بازی جدید ناموفق بود، دوباره امتحان کن.", alert=True)
        return

    log.info("بازی دوباره (%s %s) توسط %s (%s) در چت %s", spec.id, settings, user.full_name, user.id, chat_id)
    await safe_answer(callback, "✅ ثبت شدی؛ منتظر نفر دوم...")
