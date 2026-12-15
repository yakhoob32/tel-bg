"""/top (جدول امتیاز گروه) و /me (آمار شخصی)."""
import logging

from aiogram import F, Router
from aiogram.enums import ChatType
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message

from games.registry import GAMES
from handlers.panel import normalize, trigger_set
from handlers.utils import STALE_BUTTON_TEXT, safe_answer, safe_edit
from keyboards import CB_BEST, CB_TOP, top_keyboard
from services.stats import stats
from views.stats import best_popup_text, leaderboard_text, me_text
from views.ycoin import coin_text

log = logging.getLogger("ttt_bot.stats")
router = Router(name="stats")

# دستورهای متنی فارسی (بدون /)؛ «آ/ا»، نیم‌فاصله و علامت‌های آخر جمله مهم نیستن
TOP_TRIGGERS = trigger_set(
    "جدول امتیاز", "جدول امتیازات", "جدول امتیازها", "جدول امتیاز ها", "رتبه بندی", "رتبه‌بندی"
)
ME_TRIGGERS = trigger_set("آمار من", "آمارم", "آمار خودم", "آمارمن")
COIN_TRIGGERS = trigger_set("وای کوین", "کیف پول", "موجودی من", "سکه من", "y-coin", "ycoin", "y coin")

UNAVAILABLE = "آمار فعلاً در دسترس نیست؛ چند لحظه بعد دوباره امتحان کن."
PRIVATE_TOP = "جدول امتیاز مخصوص گروه‌هاست؛ توی گروه /top بزن. آمار خودت: /me"
NOT_YOUR_TABLE = "این جدول مال شخص دیگه‌ایه. خودت /top بزن."
ANONYMOUS = "ادمین ناشناس (anonymous) نمی‌تونه از این دستور استفاده کنه."


def _is_known_filter(game_id: str) -> bool:
    return game_id == "all" or game_id in GAMES


async def _build_top(game_id: str, chat_id: int, chat_title: str | None, owner_id: int):
    board = await stats.top(None if game_id == "all" else game_id, chat_id)
    return (
        leaderboard_text(None if game_id == "all" else game_id, board, chat_title),
        top_keyboard(game_id, owner_id),
    )


async def send_top(message: Message) -> None:
    if message.chat.type == ChatType.PRIVATE:
        await message.reply(PRIVATE_TOP)
        return
    user = message.from_user
    if user is None or message.sender_chat is not None:
        await message.reply(ANONYMOUS)
        return
    if not stats.available:
        await message.reply(UNAVAILABLE)
        return
    try:
        text, markup = await _build_top("all", message.chat.id, getattr(message.chat, "title", None), user.id)
    except Exception:
        log.exception("ساخت جدول امتیاز ناموفق بود")
        await message.reply(UNAVAILABLE)
        return
    await message.answer(text, reply_markup=markup)


async def send_me(message: Message) -> None:
    # اگه روی پیام کسی ریپلای شده باشه، آمار همون شخص نشون داده می‌شه
    target = message.from_user
    replied = message.reply_to_message
    if replied is not None and replied.from_user is not None and not replied.from_user.is_bot:
        target = replied.from_user
    if target is None or message.sender_chat is not None:
        await message.reply(ANONYMOUS)
        return
    if not stats.available:
        await message.reply(UNAVAILABLE)
        return
    chat_id = None if message.chat.type == ChatType.PRIVATE else message.chat.id
    try:
        report = await stats.report(target.id, chat_id)
    except Exception:
        log.exception("ساخت آمار شخصی ناموفق بود")
        await message.reply(UNAVAILABLE)
        return
    await message.reply(me_text(target.full_name, report))


async def send_coin(message: Message) -> None:
    user = message.from_user
    if user is None or message.sender_chat is not None:
        await message.reply(ANONYMOUS)
        return
    if not stats.available:
        await message.reply(UNAVAILABLE)
        return
    try:
        balance, history = await stats.wallet(user.id)
    except Exception:
        log.exception("خوندن کیف پول ناموفق بود")
        await message.reply(UNAVAILABLE)
        return
    await message.reply(coin_text(user.full_name, balance, history))


@router.message(Command("coin"))
async def cmd_coin(message: Message) -> None:
    await send_coin(message)


@router.message(F.text.func(lambda t: normalize(t) in COIN_TRIGGERS))
async def text_coin(message: Message) -> None:
    await send_coin(message)


@router.message(Command("top"))
async def cmd_top(message: Message) -> None:
    await send_top(message)


@router.message(Command("me"))
async def cmd_me(message: Message) -> None:
    await send_me(message)


@router.message(F.text.func(lambda t: normalize(t) in TOP_TRIGGERS))
async def text_top(message: Message) -> None:
    await send_top(message)


@router.message(F.text.func(lambda t: normalize(t) in ME_TRIGGERS))
async def text_me(message: Message) -> None:
    await send_me(message)


@router.callback_query(F.data.startswith(CB_TOP))
async def cb_top(callback: CallbackQuery) -> None:
    # فرمت: top:<game_id|all>:<owner_id>
    parts = (callback.data or "").split(":")
    try:
        owner_id = int(parts[2]) if len(parts) == 3 else None
    except ValueError:
        owner_id = None
    game_id = parts[1] if len(parts) == 3 else ""
    msg = callback.message
    if owner_id is None or not _is_known_filter(game_id) or not isinstance(msg, Message):
        await safe_answer(callback, STALE_BUTTON_TEXT, alert=True)
        return
    if callback.from_user.id != owner_id:
        await safe_answer(callback, NOT_YOUR_TABLE, alert=True)
        return
    if not stats.available:
        await safe_answer(callback, UNAVAILABLE, alert=True)
        return
    try:
        text, markup = await _build_top(game_id, msg.chat.id, getattr(msg.chat, "title", None), owner_id)
    except Exception:
        log.exception("ساخت جدول امتیاز ناموفق بود")
        await safe_answer(callback, UNAVAILABLE, alert=True)
        return
    await safe_edit(msg, text, markup)
    await safe_answer(callback)


@router.callback_query(F.data.startswith(CB_BEST))
async def cb_best(callback: CallbackQuery) -> None:
    """پاپ‌آپ «برترین‌ها»: ۳ نفر برتر + رتبه‌ی کسی که زده. برای هر کسی بازه و فقط خودش می‌بینه،
    پس پیام مشترک گروه عوض نمی‌شه."""
    game_id = (callback.data or "")[len(CB_BEST):]
    msg = callback.message
    if not _is_known_filter(game_id) or not isinstance(msg, Message):
        await safe_answer(callback, STALE_BUTTON_TEXT, alert=True)
        return
    if not stats.available:
        await safe_answer(callback, UNAVAILABLE, alert=True)
        return
    try:
        report = await stats.best(None if game_id == "all" else game_id, msg.chat.id, callback.from_user.id)
    except Exception:
        log.exception("ساخت پاپ‌آپ برترین‌ها ناموفق بود")
        await safe_answer(callback, UNAVAILABLE, alert=True)
        return
    await safe_answer(
        callback,
        best_popup_text(None if game_id == "all" else game_id, report, callback.from_user.full_name),
        alert=True,
    )
