"""ساخت متن و دکمه‌ی پیام‌ها از روی وضعیت نشست. همه‌ی هندلرها از render() استفاده می‌کنن،
پس شکل پیام همیشه با وضعیت واقعی بازی هماهنگه."""
import html

from aiogram.types import InlineKeyboardMarkup

from games.registry import GAMES
from games.tictactoe import O, X, Status
from keyboards import again_keyboard, board_keyboard, lobby_keyboard
from services.game_manager import Player, Session, SessionState

MARK_EMOJI = {X: "❌", O: "⭕"}


def mention(player: Player) -> str:
    return f'<a href="tg://user?id={player.id}">{html.escape(player.name)}</a>'


def panel_text(owner: Player) -> str:
    return (
        "🎮 <b>پنل بازی</b>\n\n"
        f"👤 صاحب پنل: {mention(owner)}\n"
        "فقط صاحب پنل می‌تونه بازی رو انتخاب کنه.\n\n"
        "بازی مورد نظر رو انتخاب کن:"
    )


def lobby_text(session: Session) -> str:
    title = GAMES[session.game_type]
    lines = [f"<b>{title}</b>", "", f"👥 بازیکن‌ها ({len(session.players)}/2):"]
    for i, emoji in enumerate(("1️⃣", "2️⃣")):
        if i < len(session.players):
            lines.append(f"{emoji} {mention(session.players[i])}")
        else:
            lines.append(f"{emoji} ⏳ منتظر بازیکن...")
    lines.append("")
    if session.players:
        lines.append("منتظر نفر دوم هستیم؛ هرکس می‌خواد بازی کنه «شرکت می‌کنم» رو بزنه.")
    else:
        lines.append("هر دو نفر باید دکمه‌ی «شرکت می‌کنم» رو بزنن.")
    lines.append(f"🛠 سازنده: {mention(session.creator)}")
    return "\n".join(lines)


def game_text(session: Session) -> str:
    game = session.game
    assert game is not None
    px = session.player_by_id(game.player_x)
    po = session.player_by_id(game.player_o)
    assert px is not None and po is not None

    if session.state is SessionState.EXPIRED and game.status == Status.IN_PROGRESS:
        status_line = "⌛ بازی به‌خاطر بی‌تحرکی بسته شد."
    elif game.status == Status.WON:
        winner = px if game.winner == px.id else po
        status_line = f"🏆 برنده: {MARK_EMOJI[game.winner_mark]} {mention(winner)} 🎉"
    elif game.status == Status.DRAW:
        status_line = "🤝 مساوی شد!"
    else:
        current = px if game.current_player == px.id else po
        status_line = f"🎯 نوبت: {MARK_EMOJI[game.turn]} {mention(current)}"

    return (
        f"<b>{GAMES[session.game_type]}</b>\n\n"
        f"❌ {mention(px)}\n"
        f"⭕ {mention(po)}\n\n"
        f"{status_line}"
    )


def expired_lobby_text(session: Session) -> str:
    return (
        f"⌛ لابی <b>{GAMES[session.game_type]}</b> به‌خاطر بی‌تحرکی بسته شد.\n"
        "برای ساخت لابی جدید دکمه‌ی زیر رو بزن."
    )


def cancelled_text(session: Session) -> str:
    return f"🚫 لابی <b>{GAMES[session.game_type]}</b> توسط {mention(session.creator)} لغو شد."


def render(session: Session) -> tuple[str, InlineKeyboardMarkup | None]:
    """متن و دکمه‌های مناسب وضعیت فعلی نشست"""
    if session.state is SessionState.WAITING:
        return lobby_text(session), lobby_keyboard()
    if session.state is SessionState.IN_PROGRESS:
        assert session.game is not None
        return game_text(session), board_keyboard(session.game, finished=False, game_id=session.game_type)
    if session.state is SessionState.FINISHED:
        assert session.game is not None
        return game_text(session), board_keyboard(session.game, finished=True, game_id=session.game_type)
    if session.state is SessionState.EXPIRED:
        if session.game is None:  # لابی‌ای که بازی نشده منقضی شده
            return expired_lobby_text(session), again_keyboard(session.game_type, "🔄 ساخت لابی جدید")
        return game_text(session), board_keyboard(session.game, finished=True, game_id=session.game_type)
    return cancelled_text(session), None
