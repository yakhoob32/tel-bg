"""لابی: ثبت‌نام دو نفر و لغو."""
import logging

from aiogram import Bot, F, Router
from aiogram.types import CallbackQuery

from games.base import GameError
from games.registry import GAMES
from handlers.utils import NEEDS_START_TEXT, can_dm, resolve_session, safe_answer, sync_message
from keyboards import CB_LOBBY_CANCEL, CB_LOBBY_JOIN
from services.game_manager import NotWaiting, Player, SessionState, manager
from services.hokm_dm import hokm_dm

log = logging.getLogger("ttt_bot.lobby")
router = Router(name="lobby_game")


@router.callback_query(F.data == CB_LOBBY_JOIN)
async def cb_join(callback: CallbackQuery, bot: Bot) -> None:
    resolved = await resolve_session(callback)
    if resolved is None:
        return
    msg, session = resolved

    user = callback.from_user
    spec = GAMES[session.game_type]
    async with session.lock:
        if not session.chat_title:
            session.chat_title = getattr(msg.chat, "title", None) or ""
        # بازی‌های کارت مخفی: بازیکن باید بات رو توی پیوی استارت کرده باشه
        if (
            spec.requires_dm
            and session.state is SessionState.WAITING
            and session.player_by_id(user.id) is None
            and not await can_dm(bot, user.id)
        ):
            await safe_answer(callback, NEEDS_START_TEXT, alert=True)
            return
        try:
            started = manager.join(session, Player(user.id, user.full_name))
        except GameError as e:
            await safe_answer(callback, str(e), alert=isinstance(e, NotWaiting))
            return
        if started:
            log.info("بازی شروع شد در چت %s (پیام %s)", msg.chat.id, msg.message_id)
        await sync_message(msg, session)
        if started and spec.requires_dm:
            failed = await hokm_dm.on_deal(bot, session)  # کارت‌ها توی پیوی هر بازیکن
            await hokm_dm.warn_unreachable(bot, session, failed)

    await safe_answer(callback, "🎮 بازی شروع شد!" if started else "✅ ثبت‌نام شدی")


@router.callback_query(F.data == CB_LOBBY_CANCEL)
async def cb_cancel(callback: CallbackQuery) -> None:
    resolved = await resolve_session(callback)
    if resolved is None:
        return
    msg, session = resolved

    async with session.lock:
        try:
            manager.cancel(session, callback.from_user.id)
        except GameError as e:
            await safe_answer(callback, str(e), alert=True)
            return
        await sync_message(msg, session)

    await safe_answer(callback, "لابی لغو شد.")
