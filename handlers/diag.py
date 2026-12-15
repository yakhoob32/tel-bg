"""/check ← تشخیص وضعیت بات توی گروه (ادمین بودن، دیدن پیام‌ها)."""
import logging

from aiogram import Bot
from aiogram.enums import ChatType
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command
from aiogram import Router
from aiogram.types import Message

log = logging.getLogger("ttt_bot.diag")
router = Router(name="diag")

ADMIN_STATUSES = {"creator", "administrator"}
MEMBER_STATUSES = ADMIN_STATUSES | {"member"}


def _status(member) -> str:
    return str(getattr(member.status, "value", member.status))


def build_report(bot_status: str, can_read_all_group_messages: bool | None) -> str:
    """گزارش فارسی وضعیت بات. تابع خالص؛ جدا از تلگرام قابل تست."""
    lines = ["🔎 <b>وضعیت بات توی این گروه</b>", ""]
    is_admin = bot_status in ADMIN_STATUSES

    if bot_status not in MEMBER_STATUSES:
        lines.append(f"❌ وضعیت بات «{bot_status}» ـه؛ بات نمی‌تونه کار کنه. دوباره اضافه‌ش کن.")
        return "\n".join(lines)

    if is_admin:
        lines.append("✅ بات <b>ادمین</b>ـه؛ همه‌ی پیام‌های گروه رو می‌بینه.")
        lines.append("✅ متن «پنل بازی» و /panel هر دو کار می‌کنن.")
    elif can_read_all_group_messages:
        lines.append("ℹ️ بات ادمین نیست، ولی Privacy Mode خاموشه.")
        lines.append("✅ متن «پنل بازی» و /panel هر دو کار می‌کنن.")
    else:
        lines.append("ℹ️ بات ادمین نیست و Privacy Mode روشنه.")
        lines.append("⚠️ فقط /panel کار می‌کنه و متن «پنل بازی» دیده نمی‌شه.")
        lines.append(
            "راه‌حل: بات رو ادمین کن، یا توی BotFather بزن /setprivacy ← Disable "
            "و بعد بات رو از گروه حذف و دوباره اضافه کن."
        )
    lines.append("")
    lines.append("بازی‌ها فقط به دکمه‌ها نیاز دارن و بدون ادمین بودن هم کامل کار می‌کنن 🎮")
    return "\n".join(lines)


@router.message(Command("check"))
async def cmd_check(message: Message, bot: Bot) -> None:
    if message.chat.type == ChatType.PRIVATE:
        await message.reply("این دستور رو توی گروه بزن.")
        return
    user = message.from_user
    if user is None or message.sender_chat is not None:
        await message.reply("ادمین ناشناس (anonymous) نمی‌تونه از این دستور استفاده کنه.")
        return

    try:
        caller = await bot.get_chat_member(message.chat.id, user.id)
        me = await bot.me()
        mine = await bot.get_chat_member(message.chat.id, me.id)
    except TelegramAPIError as e:
        log.warning("خوندن وضعیت عضویت ناموفق بود: %s", e)
        await message.reply("نتونستم وضعیت رو بخونم؛ چند لحظه بعد دوباره امتحان کن.")
        return

    if _status(caller) not in ADMIN_STATUSES:
        await message.reply("این دستور فقط برای ادمین‌های گروهه.")
        return

    await message.reply(build_report(_status(mine), me.can_read_all_group_messages))
