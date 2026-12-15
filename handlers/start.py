from aiogram import F, Router
from aiogram.enums import ChatType
from aiogram.filters import Command, CommandObject
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from keyboards import CB_SUGGEST, panel_keyboard
from services import runtime
from services.game_manager import Player
from views import panel_text

router = Router(name="start")


def start_keyboard(private: bool = False) -> InlineKeyboardMarkup:
    rows = [[InlineKeyboardButton(text="🎮 باز کردن پنل بازی", callback_data="start:panel")]]
    if private:
        rows.append([InlineKeyboardButton(text="💡 پیشنهاد سوال چالشی", callback_data=CB_SUGGEST)])
    else:  # توی گروه پیشنهاد باید توی پیوی باشه؛ لینک به پیوی بات
        url = runtime.start_url("suggest")
        if url:
            rows.append([InlineKeyboardButton(text="💡 پیشنهاد سوال چالشی", url=url)])
    return InlineKeyboardMarkup(inline_keyboard=rows)


@router.message(Command("start"))
async def cmd_start(message: Message, command: CommandObject | None = None) -> None:
    if command is not None and command.args == "hokm":  # لینک «استارت ربات» از لابی حکم
        await message.reply(
            "✅ عالی! حالا کارت‌های بازی حکم رو همین‌جا برات می‌فرستم 🃏\n"
            "برگرد توی گروه و «✋ شرکت می‌کنم» رو بزن."
        )
        return
    if command is not None and command.args == "suggest":  # لینک «پیشنهاد سوال چالشی» از گروه
        from handlers.challenges import start_suggestion
        await start_suggestion(message)
        return
    name = message.from_user.full_name if message.from_user else "دوست من"
    await message.reply(
        f"سلام <b>{name}</b> 👋✨\n"
        "من بات بازی‌های گروهی هستم! 🎉\n\n"
        "🪨📄✂️ سنگ‌کاغذ‌قیچی\n"
        "❌⭕ دوز\n"
        "🔴🟡 دوز چهارتایی\n"
        "🃏 حکم (۴ نفره)\n\n"
        "منو توی گروهت اضافه کن و بنویس <b>پنل بازی</b> تا بازی شروع بشه 🔥\n\n"
        "دستورات:\n"
        "/panel ← پنل بازی\n"
        "/top ← جدول امتیاز گروه 🏆 (یا بنویس: جدول امتیازات)\n"
        "/me ← آمار من 📊 (یا بنویس: آمار من)\n"
        "/coin ← کیف پول Y-Coin 💰 (یا بنویس: وای کوین)\n"
        "🎭 بنویس <b>چالش</b> تا یه سوال جرئت یا حقیقت بپرسم!\n"
        "/ping ← تست زنده بودن بات",
        reply_markup=start_keyboard(private=message.chat.type == ChatType.PRIVATE),
    )


@router.message(Command("ping"))
async def cmd_ping(message: Message) -> None:
    await message.reply("🏓 pong! بات زنده است.")


@router.callback_query(F.data == "start:panel")
async def cb_open_panel(callback: CallbackQuery) -> None:
    await callback.answer()
    if callback.message is not None:
        user = callback.from_user
        await callback.message.answer(
            panel_text(Player(user.id, user.full_name)),
            reply_markup=panel_keyboard(user.id),
        )


@router.message(F.sticker)
async def sticker_file_id(message: Message) -> None:
    """هر استیکری که توی پیوی بات بفرستی، file_id ـش رو برای تنظیم STICKER_WIN و STICKER_DRAW می‌گیری."""
    if message.chat.type != ChatType.PRIVATE or message.sticker is None:
        return
    await message.reply(
        "🆔 file_id این استیکر:\n"
        f"<code>{message.sticker.file_id}</code>\n\n"
        "برای استفاده، توی فایل .env یکی از این خط‌ها رو پر کن و بات رو ریستارت کن:\n"
        "<code>STICKER_WIN=...</code> (وقتی کسی برنده می‌شه)\n"
        "<code>STICKER_DRAW=...</code> (وقتی مساوی می‌شه)"
    )
