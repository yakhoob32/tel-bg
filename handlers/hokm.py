"""بازی حکم: انتخاب حکم و بازی کردن کارت از پیوی بازیکن، و پاپ‌آپ «دست من» توی گروه."""
import logging
import re

from aiogram import Bot, F, Router
from aiogram.types import CallbackQuery, Message

from games.base import GameError
from games.cards import Card, Suit
from games.hokm import Hokm, PlayAction, TrumpAction
from handlers.utils import (
    GAME_GONE_TEXT,
    celebrate_chat,
    resolve_session,
    safe_answer,
    safe_edit,
    sync_by_id,
)
from keyboards import CB_HOKM_HAND
from services.game_manager import SessionState, manager
from services.hokm_dm import hokm_dm
from views.hokm import hand_popup_text, suit_text

log = logging.getLogger("ttt_bot.hokm")
router = Router(name="hokm")

_HK_RE = re.compile(r"^hk:(-?\d+):(\d+):([tc]):([A-Z0-9]+)$")


def parse_hk(data: str | None) -> tuple[int, int, str, str] | None:
    """'hk:-100123:55:c:H10' ← (-100123, 55, 'c', 'H10')"""
    m = _HK_RE.match(data or "")
    if m is None:
        return None
    return int(m.group(1)), int(m.group(2)), m.group(3), m.group(4)


@router.callback_query(F.data == CB_HOKM_HAND)
async def cb_hand(callback: CallbackQuery) -> None:
    """«🃏 دست من» توی پیام گروه: پاپ‌آپ خصوصی کارت‌های کلیک‌کننده"""
    resolved = await resolve_session(callback, expired_text=GAME_GONE_TEXT)
    if resolved is None:
        return
    _, session = resolved
    await safe_answer(callback, hand_popup_text(session, callback.from_user.id), alert=True)


@router.callback_query(F.data.func(lambda d: parse_hk(d) is not None))
async def cb_action(callback: CallbackQuery, bot: Bot) -> None:
    parsed = parse_hk(callback.data)
    if parsed is None:
        await safe_answer(callback)
        return
    chat_id, message_id, kind, code = parsed
    user = callback.from_user

    session = manager.get(chat_id, message_id)
    if session is None or session.game_type != "hokm":
        await safe_answer(callback, GAME_GONE_TEXT, alert=True)
        if isinstance(callback.message, Message):  # دکمه‌های مرده‌ی همین پیام رو برمی‌داریم
            await safe_edit(callback.message, "⌛ این بازی دیگه فعال نیست.", None)
        return

    ack: str | None = None
    async with session.lock:
        game = session.game
        if not isinstance(game, Hokm) or user.id not in game.players:
            await safe_answer(callback, "تو بازیکن این بازی نیستی.", alert=True)
            return
        if isinstance(callback.message, Message):
            hokm_dm.remember(session, user.id, callback.message.message_id)  # همین پیامی که کلیک شده

        was_trump_phase_kind = kind == "t"
        try:
            action = Hokm.parse_action(f"{kind}:{code}")
            manager.play(session, user.id, action)
        except GameError as e:
            await safe_answer(callback, str(e))
            return

        if isinstance(action, TrumpAction):
            ack = f"✅ حکم: {suit_text(action.suit)}"
        elif isinstance(action, PlayAction):
            ack = f"✅ {action.card.label}"

        await sync_by_id(bot, session)

        if session.state is SessionState.FINISHED:
            await hokm_dm.close(bot, session)
            await celebrate_chat(bot, session)
        elif was_trump_phase_kind or game.phase.value == "trump":
            # حکم انتخاب شد، یا دست تموم شد و دست بعد پخش شد: ورق‌ها برای همه تازه می‌شه
            failed = await hokm_dm.on_deal(bot, session)
            await hokm_dm.warn_unreachable(bot, session, failed)
        else:
            failed = await hokm_dm.on_move(bot, session, user.id)
            await hokm_dm.warn_unreachable(bot, session, failed)

    await safe_answer(callback, ack)
