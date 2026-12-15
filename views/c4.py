"""نمایش دوز چهارتایی. صفحه به‌صورت متن (ایموجی) و دکمه‌ها فقط انتخاب ستون‌ان."""
from aiogram.types import InlineKeyboardMarkup

from games.connect_four import COLS, RED, ROWS, YELLOW, ConnectFour
from games.registry import GAMES
from keyboards import COLUMN_LABELS, c4_keyboard
from services.game_manager import Session, SessionState
from views.common import LINE, mention

DISC = {RED: "🔴", YELLOW: "🟡"}
WIN_DISC = {RED: "❤️", YELLOW: "💛"}  # مهره‌های چهارتایی برنده
EMPTY = "⚪"


def board_text(game: ConnectFour) -> str:
    win = set(game.winning_cells)
    lines = []
    for r in range(ROWS):
        row = []
        for c in range(COLS):
            mark = game.board[r][c]
            if mark is None:
                row.append(EMPTY)
            elif (r, c) in win:
                row.append(WIN_DISC[mark])
            else:
                row.append(DISC[mark])
        lines.append("".join(row))
    lines.append("".join(COLUMN_LABELS[:COLS]))  # شماره‌ی ستون‌ها زیر صفحه، هم‌راستا با دکمه‌ها
    return "\n".join(lines)


def render(session: Session) -> tuple[str, InlineKeyboardMarkup]:
    game = session.game
    assert isinstance(game, ConnectFour)
    red = session.player_by_id(game.player_red)
    yellow = session.player_by_id(game.player_yellow)
    assert red is not None and yellow is not None

    if session.state is SessionState.EXPIRED and not game.is_finished:
        status_line = "⌛ بازی به‌خاطر بی‌تحرکی بسته شد."
    elif game.winner_mark is not None:
        winner = red if game.winner == red.id else yellow
        status_line = f"🏆 برنده: {DISC[game.winner_mark]} {mention(winner)} 🎉🎊"
    elif game.is_draw:
        status_line = "🤝 مساوی شد! صفحه پر شد، هر دو عالی بودید 👏"
    else:
        current = red if game.current_player == red.id else yellow
        status_line = f"🎯 نوبت: {DISC[game.turn]} {mention(current)}"

    text = (
        f"<b>{GAMES[session.game_type].title}</b>\n"
        f"{LINE}\n"
        f"🔴 {mention(red)}\n"
        f"🟡 {mention(yellow)}\n"
        f"{LINE}\n"
        f"{board_text(game)}\n"
        f"{LINE}\n"
        f"{status_line}"
    )
    finished = session.state is not SessionState.IN_PROGRESS
    return text, c4_keyboard(game, finished=finished)