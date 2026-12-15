import logging

from aiogram import F, Router
from aiogram.enums import ChatType
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message

from games.registry import GAMES, GameSpec
from handlers.utils import EXPIRED_TEXT, EditResult, safe_answer, safe_edit, sync_message
from keyboards import (
    CB_PANEL_BACK,
    CB_PANEL_CLOSE,
    CB_PANEL_GAME,
    CB_PANEL_OPT,
    panel_keyboard,
    settings_keyboard,
)
from services.game_manager import OpenLobbyExists, Player, SessionExists, manager
from services.text import normalize, trigger_set  # noqa: F401  (از همین ماژول هم import می‌شن)
from views import panel_text, settings_text

log = logging.getLogger("ttt_bot.panel")
router = Router(name="panel")

# متن‌هایی که پنل رو باز می‌کنن
PANEL_TRIGGERS = trigger_set("پنل بازی", "پنل‌بازی", "پنل بازی‌ها", "پنل‌بازی‌ها", "پنل")

NOT_YOUR_PANEL = "این پنل مال شخص دیگه‌ایه. خودت «پنل بازی» بنویس یا /panel بزن."
ANONYMOUS_TEXT = "ادمین ناشناس (anonymous) نمی‌تونه پنل باز کنه. حالت ناشناس رو خاموش کن و دوباره امتحان کن."
PRIVATE_TEXT = "بازی دو نفره‌ست. بات رو به یه گروه اضافه کن و اونجا /panel بزن."


def _to_int(raw: str) -> int | None:
    try:
        return int(raw)
    except ValueError:
        return None


async def send_panel(message: Message) -> None:
    user = message.from_user
    if user is None or message.sender_chat is not None:
        await message.answer(ANONYMOUS_TEXT)
        return
    await message.answer(
        panel_text(Player(user.id, user.full_name)),
        reply_markup=panel_keyboard(user.id),
    )


@router.message(Command("panel"))
async def cmd_panel(message: Message) -> None:
    await send_panel(message)


@router.message(F.text.func(lambda t: normalize(t) in PANEL_TRIGGERS))
async def text_panel(message: Message) -> None:
    await send_panel(message)


async def _check_owner_and_message(callback: CallbackQuery, owner_id: int) -> Message | None:
    """کلیک‌کننده باید صاحب پنل باشه و پیام در دسترس؛ وگرنه خودش جواب می‌ده و None برمی‌گردونه."""
    if callback.from_user.id != owner_id:
        await safe_answer(callback, NOT_YOUR_PANEL, alert=True)
        return None
    msg = callback.message
    if not isinstance(msg, Message):
        await safe_answer(callback, EXPIRED_TEXT, alert=True)
        return None
    return msg


async def _open_lobby(callback: CallbackQuery, msg: Message, spec: GameSpec, settings: dict) -> None:
    """پیام پنل رو به لابی بازی تبدیل می‌کنه."""
    user = callback.from_user
    try:
        session = manager.create(
            msg.chat.id, msg.message_id, spec.id, Player(user.id, user.full_name), settings=settings
        )
    except SessionExists:
        await safe_answer(callback, "این پنل قبلاً استفاده شده.")
        return
    except OpenLobbyExists as e:
        await safe_answer(callback, str(e), alert=True)
        return

    session.chat_title = getattr(msg.chat, "title", None) or ""
    log.info("لابی جدید %s %s توسط %s (%s) در چت %s", spec.id, settings, user.full_name, user.id, msg.chat.id)
    if await sync_message(msg, session) is not EditResult.OK:
        manager.remove(session)  # لابی‌ای که پیامش ساخته نشد نباید توی حافظه بمونه
        await safe_answer(callback, "مشکلی پیش اومد، دوباره امتحان کن.", alert=True)
        return
    await safe_answer(callback)


@router.callback_query(F.data.startswith(CB_PANEL_GAME))
async def cb_choose_game(callback: CallbackQuery) -> None:
    # فرمت: panel:game:<game_id>:<owner_id>
    parts = (callback.data or "").split(":")
    owner_id = _to_int(parts[3]) if len(parts) == 4 else None
    spec = GAMES.get(parts[2]) if len(parts) == 4 else None
    if owner_id is None or spec is None:
        await safe_answer(callback, EXPIRED_TEXT, alert=True)
        return

    msg = await _check_owner_and_message(callback, owner_id)
    if msg is None:
        return
    if msg.chat.type == ChatType.PRIVATE:
        await safe_answer(callback, PRIVATE_TEXT, alert=True)
        return
    if manager.get(msg.chat.id, msg.message_id) is not None:
        await safe_answer(callback, "این پنل قبلاً استفاده شده.")
        return

    if spec.has_options:
        # بازی تنظیمات داره (مثلاً امتیاز هدف) ← اول از صاحب پنل می‌پرسیم
        owner = Player(callback.from_user.id, callback.from_user.full_name)
        await safe_edit(msg, settings_text(spec, owner), settings_keyboard(spec, owner_id))
        await safe_answer(callback)
        return

    await _open_lobby(callback, msg, spec, {})


@router.callback_query(F.data.startswith(CB_PANEL_OPT))
async def cb_choose_option(callback: CallbackQuery) -> None:
    # فرمت: panel:opt:<game_id>:<value>:<owner_id>
    parts = (callback.data or "").split(":")
    owner_id = _to_int(parts[4]) if len(parts) == 5 else None
    spec = GAMES.get(parts[2]) if len(parts) == 5 else None
    settings = spec.settings_for(parts[3]) if spec is not None else None
    if owner_id is None or spec is None or settings is None:
        await safe_answer(callback, EXPIRED_TEXT, alert=True)
        return

    msg = await _check_owner_and_message(callback, owner_id)
    if msg is None:
        return
    if msg.chat.type == ChatType.PRIVATE:
        await safe_answer(callback, PRIVATE_TEXT, alert=True)
        return
    await _open_lobby(callback, msg, spec, settings)


@router.callback_query(F.data.startswith(CB_PANEL_BACK))
async def cb_back(callback: CallbackQuery) -> None:
    owner_id = _to_int((callback.data or "")[len(CB_PANEL_BACK):])
    if owner_id is None:
        await safe_answer(callback, EXPIRED_TEXT, alert=True)
        return
    msg = await _check_owner_and_message(callback, owner_id)
    if msg is None:
        return
    if manager.get(msg.chat.id, msg.message_id) is not None:
        await safe_answer(callback, "این پیام الان لابی بازیه.")
        return
    owner = Player(callback.from_user.id, callback.from_user.full_name)
    await safe_edit(msg, panel_text(owner), panel_keyboard(owner_id))
    await safe_answer(callback)


@router.callback_query(F.data.startswith(CB_PANEL_CLOSE))
async def cb_close_panel(callback: CallbackQuery) -> None:
    owner_id = _to_int((callback.data or "")[len(CB_PANEL_CLOSE):])
    if owner_id is None:
        await safe_answer(callback, EXPIRED_TEXT, alert=True)
        return
    msg = await _check_owner_and_message(callback, owner_id)
    if msg is None:
        return
    # اگه این پیام الان لابی باشه، دکمه‌ی بستن نداره؛ اینجا فقط پنل خام بسته می‌شه
    if manager.get(msg.chat.id, msg.message_id) is not None:
        await safe_answer(callback, "این پیام الان لابی بازیه.")
        return
    try:
        await msg.delete()
    except TelegramAPIError:
        await safe_edit(msg, "🎮 پنل بسته شد.", None)
    await safe_answer(callback)
