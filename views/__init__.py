"""ساخت متن و دکمه‌ی پیام‌ها از روی وضعیت نشست. همه‌ی هندلرها از render() استفاده می‌کنن،
پس شکل پیام همیشه با وضعیت واقعی بازی هماهنگه. نمایش هر بازی توی ماژول خودشه."""
from aiogram.types import InlineKeyboardMarkup

from games.registry import GAMES
from keyboards import again_keyboard, lobby_keyboard
from services import runtime
from services.game_manager import Session, SessionState
from views import c4 as _c4
from views import hokm as _hokm
from views import rps as _rps
from views import ttt as _ttt
from views.common import (
    cancelled_text,
    expired_lobby_text,
    lobby_text,
    mention,
    panel_text,
    settings_text,
)

# نمایش هر بازی؛ برای بازی جدید یه ماژول مثل views/ttt.py بساز و اینجا ثبتش کن
GAME_VIEWS = {"ttt": _ttt, "rps": _rps, "c4": _c4, "hokm": _hokm}

__all__ = ["render", "mention", "panel_text", "settings_text", "lobby_text"]


def render(session: Session) -> tuple[str, InlineKeyboardMarkup | None]:
    """متن و دکمه‌های مناسب وضعیت فعلی نشست"""
    if session.state is SessionState.WAITING:
        dm_url = runtime.start_url() if GAMES[session.game_type].requires_dm else None
        return lobby_text(session), lobby_keyboard(dm_url)
    if session.state in (SessionState.IN_PROGRESS, SessionState.FINISHED):
        return GAME_VIEWS[session.game_type].render(session)
    if session.state is SessionState.EXPIRED:
        if session.game is None:  # لابی‌ای که بازی نشده منقضی شده
            option = next(iter(session.settings.values()), None)
            return expired_lobby_text(session), again_keyboard(
                session.game_type, "🔄 ساخت لابی جدید", option=option
            )
        return GAME_VIEWS[session.game_type].render(session)
    return cancelled_text(session), None
