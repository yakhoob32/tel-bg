"""متن‌های مشترک: پنل، لابی، لغو و انقضا."""
import html

from games.registry import GAMES
from services.game_manager import Player, Session

LINE = "━━━━━━━━━━━━━━"
MEDALS = ("🥇", "🥈", "🥉")
RLM = "\u200f"  # علامت راست‌چین (نامرئی)
_FA_DIGITS = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")


def fa_text(text: str) -> str:
    """رقم‌های یه متن رو فارسی می‌کنه"""
    return text.translate(_FA_DIGITS)


def fa(number: int) -> str:
    """عدد با رقم‌های فارسی"""
    return fa_text(str(number))


def rtl(lines: list[str]) -> str:
    """هر خط با علامت راست‌چین شروع می‌شه تا اسم لاتین جهت خط رو خراب نکنه"""
    return "\n".join(l if not l or l.startswith(RLM) else RLM + l for l in lines)


def mention(player: Player) -> str:
    return f'<a href="tg://user?id={player.id}">{html.escape(player.name)}</a>'


def panel_text(owner: Player) -> str:
    games = "\n".join(f"{spec.title} — {spec.blurb}" for spec in GAMES.values())
    return (
        "🎮✨ <b>پنل بازی</b> ✨🎮\n"
        f"{LINE}\n"
        f"👤 صاحب پنل: {mention(owner)}\n"
        "🔒 فقط صاحب پنل می‌تونه بازی رو انتخاب کنه.\n\n"
        f"{games}\n"
        f"{LINE}\n"
        "یکی رو انتخاب کن و بریم بترکونیم 👇🔥"
    )


def settings_text(spec, owner: Player) -> str:
    return (
        f"<b>{spec.title}</b>\n"
        f"{LINE}\n"
        f"👤 {mention(owner)}\n\n"
        f"⚙️ <b>{spec.option_prompt}</b>\n"
        "یکی رو انتخاب کن تا لابی ساخته بشه 👇"
    )


SLOT_EMOJI = ("1️⃣", "2️⃣", "3️⃣", "4️⃣")


def lobby_text(session: Session) -> str:
    spec = GAMES[session.game_type]
    lines = [f"🎮 <b>{spec.title}</b>", LINE]
    extra = spec.settings_line(session.settings)
    if extra:
        lines += [extra, ""]
    lines.append(f"👥 بازیکن‌ها ({len(session.players)}/{spec.players}):")
    for i in range(spec.players):
        emoji = SLOT_EMOJI[i]
        if i < len(session.players):
            lines.append(f"{emoji} {mention(session.players[i])} ✅")
        else:
            lines.append(f"{emoji} ⏳ منتظر بازیکن...")
    lines.append("")
    if spec.players > 2:
        lines.append(f"هر {spec.players} نفر باید «شرکت می‌کنم» رو بزنن ✋")
        lines.append("🎲 جای نشستن و هم‌تیمی‌ها بعد از کامل شدن، قرعه‌کشی می‌شه.")
    elif session.players:
        lines.append("منتظر نفر دوم هستیم؛ هرکس می‌خواد بازی کنه «شرکت می‌کنم» رو بزنه ✋")
    else:
        lines.append("هر دو نفر باید دکمه‌ی «شرکت می‌کنم» رو بزنن ✋")
    if spec.requires_dm:
        lines.append("🤖 این بازی کارت مخفی داره؛ هر بازیکن باید ربات رو توی پیوی استارت کرده باشه.")
    lines.append(f"🛠 سازنده: {mention(session.creator)}")
    return "\n".join(lines)


def expired_lobby_text(session: Session) -> str:
    return (
        f"⌛ لابی <b>{GAMES[session.game_type].title}</b> به‌خاطر بی‌تحرکی بسته شد.\n"
        "برای ساخت لابی جدید دکمه‌ی زیر رو بزن 👇"
    )


def cancelled_text(session: Session) -> str:
    return f"🚫 لابی <b>{GAMES[session.game_type].title}</b> توسط {mention(session.creator)} لغو شد."
