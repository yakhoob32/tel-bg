"""جرئت یا حقیقت: «چالش» توی گروه، پیشنهاد سوال توی پیوی، و تایید مدیر."""
import asyncio
import logging
import re
import time

from aiogram import Bot, F, Router
from aiogram.enums import ChatType
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command, CommandObject
from aiogram.types import CallbackQuery, Message

import config
from handlers.utils import STALE_BUTTON_TEXT, safe_answer, safe_edit
from keyboards import CB_REVIEW, CB_SUGGEST, review_keyboard, suggest_link_keyboard
from services import runtime
from services.challenges import PickStatus, SubmitStatus, challenges
from services.game_manager import Player
from services.text import normalize, trigger_set
from storage.challenges import DARE, TRUTH, Decision
from views.challenges import (
    KIND_LABEL,
    NO_QUESTIONS,
    SUBMIT_MESSAGES,
    SUGGEST_PROMPT,
    counts_text,
    decided_text,
    question_text,
    review_text,
)

log = logging.getLogger("ttt_bot.challenges")
router = Router(name="challenges")

# دستورهای متنی فارسی (بدون /)
CHALLENGE_TRIGGERS = trigger_set(
    "چالش", "جرئت حقیقت", "جرات حقیقت", "جرئت یا حقیقت", "جرات یا حقیقت", "حقیقت یا جرئت", "حقیقت یا جرات"
)
SUGGEST_TRIGGERS = trigger_set("پیشنهاد سوال چالشی", "پیشنهاد سوال")

UNAVAILABLE = "این بخش فعلاً در دسترس نیست؛ چند لحظه بعد دوباره امتحان کن."
OWNER_ONLY = "این دستور فقط برای مدیر بات است."
GO_PRIVATE = "پیشنهاد سوال رو توی پیوی ربات انجام بده 👇"
PENDING_TTL = 10 * 60  # ثانیه؛ مهلت فرستادن متن بعد از زدن «پیشنهاد سوال چالشی»


def is_owner(user_id: int) -> bool:
    return user_id in config.OWNER_IDS


class PendingInput:
    """کسانی که الان منتظرن متن پیشنهادشون رو بفرستن (توی حافظه؛ با ریستارت پاک می‌شه)"""

    def __init__(self, clock=time.time) -> None:
        self._clock = clock
        self._until: dict[int, float] = {}

    def start(self, user_id: int) -> None:
        self._until[user_id] = self._clock() + PENDING_TTL

    def active(self, user_id: int) -> bool:
        until = self._until.get(user_id)
        if until is None:
            return False
        if self._clock() > until:
            del self._until[user_id]
            return False
        return True

    def clear(self, user_id: int) -> bool:
        return self._until.pop(user_id, None) is not None


pending_input = PendingInput()


async def _reply(message: Message, text: str, **kwargs) -> None:
    """ریپلای؛ اگه پیام اصلی پاک شده بود، پیام معمولی می‌فرسته"""
    try:
        await message.reply(text, **kwargs)
    except TelegramAPIError:
        try:
            await message.answer(text, **kwargs)
        except TelegramAPIError as e:
            log.warning("ارسال پیام ناموفق بود: %s", e)


# ---------- «چالش» توی گروه ----------

async def send_challenge(message: Message) -> None:
    if not challenges.available:
        await _reply(message, UNAVAILABLE)
        return
    try:
        result = await asyncio.to_thread(challenges.pick, message.chat.id)
    except Exception:
        log.exception("انتخاب سوال چالشی ناموفق بود")
        await _reply(message, UNAVAILABLE)
        return
    if result.status is PickStatus.COOLDOWN:
        return  # پشت‌سرهم نوشتن «چالش»؛ ساکت نادیده می‌گیریم
    if result.status is PickStatus.EMPTY or result.question is None:
        url = runtime.start_url("suggest") if message.chat.type != ChatType.PRIVATE else None
        await _reply(message, NO_QUESTIONS, **({"reply_markup": suggest_link_keyboard(url)} if url else {}))
        return

    # اگه روی پیام یه نفر ریپلای شده باشه، سوال برای همون نفره
    target = None
    replied = message.reply_to_message
    sender = message.from_user
    if replied is not None and replied.from_user is not None and not replied.from_user.is_bot:
        if sender is None or replied.from_user.id != sender.id:
            target = Player(replied.from_user.id, replied.from_user.full_name)
    await _reply(message, question_text(result.question, target))


@router.message(Command("challenge"))
async def cmd_challenge(message: Message) -> None:
    await send_challenge(message)


@router.message(F.text.func(lambda t: normalize(t) in CHALLENGE_TRIGGERS))
async def text_challenge(message: Message) -> None:
    await send_challenge(message)


# ---------- پیشنهاد سوال (توی پیوی) ----------

async def start_suggestion(message: Message) -> None:
    """پیوی: شروع دریافت متن. گروه: به پیوی هدایت می‌کنه."""
    if message.chat.type == ChatType.PRIVATE:
        if message.from_user is not None:
            pending_input.start(message.from_user.id)
        await message.answer(SUGGEST_PROMPT)
        return
    url = runtime.start_url("suggest")
    if url:
        await _reply(message, GO_PRIVATE, reply_markup=suggest_link_keyboard(url))
    else:
        await _reply(message, "پیشنهاد سوال رو توی پیوی ربات انجام بده (/suggest).")


@router.message(Command("suggest"))
async def cmd_suggest(message: Message) -> None:
    await start_suggestion(message)


@router.message(F.text.func(lambda t: normalize(t) in SUGGEST_TRIGGERS))
async def text_suggest(message: Message) -> None:
    await start_suggestion(message)


@router.callback_query(F.data == CB_SUGGEST)
async def cb_suggest(callback: CallbackQuery) -> None:
    msg = callback.message
    if isinstance(msg, Message) and msg.chat.type == ChatType.PRIVATE:
        pending_input.start(callback.from_user.id)
        await safe_answer(callback)
        await msg.answer(SUGGEST_PROMPT)
        return
    await safe_answer(callback, "این کار رو توی پیوی ربات انجام بده.", alert=True)


@router.message(Command("cancel"))
async def cmd_cancel(message: Message) -> None:
    if message.from_user is not None and pending_input.clear(message.from_user.id):
        await message.answer("باشه، انصراف داده شد ✅")
    else:
        await message.answer("چیزی برای انصراف نبود 🙂")


def _waiting_for_suggestion(message: Message) -> bool:
    return bool(
        message.chat.type == ChatType.PRIVATE
        and message.text
        and not message.text.startswith("/")
        and message.from_user is not None
        and pending_input.active(message.from_user.id)
    )


@router.message(F.func(_waiting_for_suggestion))
async def on_suggestion_text(message: Message, bot: Bot) -> None:
    user = message.from_user
    assert user is not None and message.text is not None
    if not challenges.available:
        await message.reply(UNAVAILABLE)
        return
    try:
        result = await asyncio.to_thread(challenges.submit, user.id, user.full_name, message.text)
    except Exception:
        log.exception("ثبت پیشنهاد ناموفق بود")
        await message.reply(UNAVAILABLE)
        return
    await message.reply(SUBMIT_MESSAGES[result.status])
    if result.status in (SubmitStatus.OK, SubmitStatus.TOO_MANY_PENDING):
        pending_input.clear(user.id)
    if result.status is SubmitStatus.OK and result.suggestion_id is not None:
        await notify_owners(bot, result.suggestion_id)


async def notify_owners(bot: Bot, suggestion_id: int) -> int:
    """پیشنهاد جدید رو با دکمه‌های تایید/رد برای مدیر(ها) می‌فرسته. تعداد ارسال موفق رو برمی‌گردونه."""
    if not config.OWNER_IDS:
        log.warning("OWNER_ID تنظیم نشده؛ پیشنهاد %s فقط توی دیتابیس موند", suggestion_id)
        return 0
    suggestion = await asyncio.to_thread(challenges.store.get_suggestion, suggestion_id)
    total = await asyncio.to_thread(challenges.store.pending_count)
    if suggestion is None:
        return 0
    sent = 0
    for owner_id in config.OWNER_IDS:
        try:
            await bot.send_message(owner_id, review_text(suggestion, total), reply_markup=review_keyboard(suggestion.id))
            sent += 1
        except TelegramAPIError as e:  # مدیر هنوز بات رو استارت نکرده، ...
            log.warning("ارسال پیشنهاد به مدیر %s ناموفق بود: %s (با /pending می‌تونه ببینه)", owner_id, e)
    return sent


# ---------- تایید یا رد توسط مدیر ----------

_REVIEW_RE = re.compile(r"^chal:(ok|no):(\d+)(?::([td]))?$")


@router.callback_query(F.data.func(lambda d: _REVIEW_RE.match(d or "") is not None))
async def cb_review(callback: CallbackQuery, bot: Bot) -> None:
    m = _REVIEW_RE.match(callback.data or "")
    if m is None:
        await safe_answer(callback, STALE_BUTTON_TEXT)
        return
    action, sid, k = m.group(1), int(m.group(2)), m.group(3)
    if not is_owner(callback.from_user.id):
        await safe_answer(callback, "فقط مدیر بات می‌تونه این کار رو انجام بده.", alert=True)
        return
    approve = action == "ok"
    if approve and k is None:
        await safe_answer(callback, STALE_BUTTON_TEXT, alert=True)
        return
    kind = (TRUTH if k == "t" else DARE) if approve else None
    if not challenges.available:
        await safe_answer(callback, UNAVAILABLE, alert=True)
        return

    decision, suggestion = await asyncio.to_thread(challenges.decide, sid, approve=approve, kind=kind)
    msg = callback.message
    if decision is Decision.NOT_FOUND or suggestion is None:
        await safe_answer(callback, "این پیشنهاد پیدا نشد.", alert=True)
        return
    if decision is Decision.ALREADY_DECIDED:
        await safe_answer(callback, "این پیشنهاد قبلاً بررسی شده.", alert=True)
        if isinstance(msg, Message):
            await safe_edit(msg, decided_text(suggestion, "ℹ️ قبلاً بررسی شده"), None)
        return

    outcome = {
        Decision.APPROVED: f"✅ تایید شد — {KIND_LABEL[kind]}" if kind else "✅ تایید شد",
        Decision.REJECTED: "❌ رد شد",
        Decision.DUPLICATE: "⚠️ تکراری بود؛ همین سوال قبلاً توی لیسته",
    }[decision]
    if isinstance(msg, Message):
        await safe_edit(msg, decided_text(suggestion, outcome), None)
    await safe_answer(callback, outcome)

    notice = {
        Decision.APPROVED: "🎉 سوال چالشی‌ای که پیشنهاد دادی تایید شد و به لیست اضافه شد! ممنون 🙏",
        Decision.REJECTED: "سوالت این بار تایید نشد، ولی ممنون که فرستادی 🙏 می‌تونی سوال دیگه‌ای پیشنهاد بدی.",
        Decision.DUPLICATE: "سوالی که فرستادی قبلاً توی لیست بود؛ ولی ممنون! سوال دیگه‌ای هم بفرست 🙏",
    }[decision]
    try:
        await bot.send_message(suggestion.user_id, notice)
    except TelegramAPIError as e:
        log.info("خبر دادن به %s ممکن نشد: %s", suggestion.user_id, e)


# ---------- دستورهای مدیر ----------

async def _owner_guard(message: Message) -> bool:
    if message.from_user is None or not is_owner(message.from_user.id):
        await _reply(message, OWNER_ONLY)
        return False
    if not challenges.available:
        await _reply(message, UNAVAILABLE)
        return False
    return True


@router.message(Command("pending"))
async def cmd_pending(message: Message) -> None:
    """پیشنهادهای بررسی‌نشده (تا ۱۰ تا) با دکمه‌های تایید/رد"""
    if not await _owner_guard(message):
        return
    items = await asyncio.to_thread(challenges.store.pending, 10)
    total = await asyncio.to_thread(challenges.store.pending_count)
    if not items:
        await message.answer("هیچ پیشنهاد در انتظاری نیست ✅")
        return
    for s in items:
        await message.answer(review_text(s, total), reply_markup=review_keyboard(s.id))


@router.message(Command("qcount"))
async def cmd_qcount(message: Message) -> None:
    if not await _owner_guard(message):
        return
    store = challenges.store
    truths = await asyncio.to_thread(store.count, TRUTH)
    dares = await asyncio.to_thread(store.count, DARE)
    pending = await asyncio.to_thread(store.pending_count)
    await message.answer(counts_text(truths, dares, pending))


async def _add_direct(message: Message, command: CommandObject, kind: str) -> None:
    if not await _owner_guard(message):
        return
    if not command.args:
        usage = "/addtruth متن سوال" if kind == TRUTH else "/adddare متن چالش"
        await message.answer(f"متن سوال رو بعد از دستور بنویس:\n{usage}")
        return
    result = await asyncio.to_thread(challenges.add_direct, kind, command.args)
    if result == "short":
        await message.answer("متن خیلی کوتاهه.")
    elif result == "long":
        await message.answer("متن خیلی طولانیه.")
    elif result is None:
        await message.answer("این سوال قبلاً توی لیست هست.")
    else:
        await message.answer(f"✅ اضافه شد ({KIND_LABEL[kind]}) — شناسه: #{result}")


@router.message(Command("addtruth"))
async def cmd_addtruth(message: Message, command: CommandObject) -> None:
    await _add_direct(message, command, TRUTH)


@router.message(Command("adddare"))
async def cmd_adddare(message: Message, command: CommandObject) -> None:
    await _add_direct(message, command, DARE)


@router.message(Command("delq"))
async def cmd_delq(message: Message, command: CommandObject) -> None:
    """حذف یه سوال با شناسه‌ای که کنارش نوشته شده (#12)"""
    if not await _owner_guard(message):
        return
    arg = (command.args or "").strip().lstrip("#")
    if not arg.isdigit():
        await message.answer("شناسه رو بنویس؛ مثلاً: /delq 12")
        return
    removed = await asyncio.to_thread(challenges.remove, int(arg))
    await message.answer(f"🗑 سوال #{arg} حذف شد." if removed else "سوالی با این شناسه پیدا نشد.")


@router.message(Command("seedq"))
async def cmd_seedq(message: Message) -> None:
    """وارد کردن مجموعه‌ی کوچیک سوال‌های شروع (تکراری‌ها نادیده گرفته می‌شن)"""
    if not await _owner_guard(message):
        return
    added, skipped = await asyncio.to_thread(challenges.seed)
    await message.answer(f"✅ {added} سوال اضافه شد ({skipped} مورد تکراری بود).")


# ---------- آیدی ----------

@router.message(Command("id"))
async def cmd_id(message: Message) -> None:
    """آیدی عددی تو؛ برای تنظیم OWNER_ID توی .env"""
    user = message.from_user
    if user is None:
        return
    extra = "\nاگه مدیر بات هستی، همین عدد رو توی فایل .env بنویس: OWNER_ID=" + str(user.id)
    await message.reply(f"🆔 آیدی عددی تو: <code>{user.id}</code>" + (extra if message.chat.type == ChatType.PRIVATE else ""))
