"""نمایش بازی دوز (تک‌دست یا چنددوری)."""
from aiogram.types import InlineKeyboardMarkup

from games.registry import GAMES
from games.series import Series
from games.tictactoe import O, X, Status, TicTacToe
from keyboards import board_keyboard
from services.game_manager import Player, Session, SessionState
from views.common import LINE, mention

MARK_EMOJI = {X: "❌", O: "⭕"}


def _bar(score: int, target: int) -> str:
    return "🟩" * score + "⬜" * max(target - score, 0)


def _mini_board(state: dict) -> str:
    """صفحه‌ی آخرین دور به‌صورت متن (خط برنده با ❎ / 🟢)"""
    game = TicTacToe.from_dict(state)
    win = set(game.winning_line or ())
    rows = []
    for r in range(3):
        cells = []
        for c in range(3):
            i = r * 3 + c
            mark = game.board[i]
            if mark is None:
                cells.append("⬜")
            elif i in win:
                cells.append("❎" if mark == X else "🟢")
            else:
                cells.append(MARK_EMOJI[mark])
        rows.append("".join(cells))
    return "\n".join(rows)


def _last_round_text(series: Series, players: dict[int, Player]) -> str | None:
    last = series.last_round
    if last is None:
        return None
    if last.winner is None:
        result = "🤝 مساوی شد! امتیازی نداره"
    else:
        result = f"🎉 {mention(players[last.winner])} این دور رو برد!"
    return f"🎬 <b>دور {series.rounds_played}</b>: {result}\n{_mini_board(last.state)}"


def render(session: Session) -> tuple[str, InlineKeyboardMarkup]:
    series = session.game
    assert isinstance(series, Series)
    rnd = series.round
    assert isinstance(rnd, TicTacToe)
    a_id, b_id = series.players
    a, b = session.player_by_id(a_id), session.player_by_id(b_id)
    assert a is not None and b is not None
    players = {a_id: a, b_id: b}
    px, po = players[rnd.player_x], players[rnd.player_o]
    target = series.target_wins
    multi = target > 1

    title = f"<b>{GAMES[session.game_type].title}</b>"
    if multi:
        title += f"  •  🎯 تا {target} برد"
    lines = [title, LINE]

    if multi:
        lines += [
            f"🔵 {mention(a)} — <b>{series.scores[a_id]}</b>",
            _bar(series.scores[a_id], target),
            f"🔴 {mention(b)} — <b>{series.scores[b_id]}</b>",
            _bar(series.scores[b_id], target),
            LINE,
        ]
        last = _last_round_text(series, players)
        if last and not series.is_finished:
            lines += [last, ""]

    lines += [f"❌ {mention(px)}", f"⭕ {mention(po)}", LINE]

    if session.state is SessionState.EXPIRED and not series.is_finished:
        lines.append("⌛ بازی به‌خاطر بی‌تحرکی بسته شد.")
    elif series.is_finished and series.winner is not None:
        winner = players[series.winner]
        if multi:
            lines += [
                f"🏆🎉 <b>برنده‌ی نهایی: {mention(winner)}</b> 🎉🏆",
                f"نتیجه: {series.scores[a_id]} - {series.scores[b_id]} در {series.rounds_played} دور",
            ]
        else:
            lines.append(f"🏆 برنده: {MARK_EMOJI[rnd.winner_mark]} {mention(winner)} 🎉🎊")
    elif series.is_finished:
        lines.append("🤝 مساوی شد! هر دو عالی بودید 👏")
    else:
        current = px if rnd.current_player == px.id else po
        turn = f"🎯 نوبت: {MARK_EMOJI[rnd.turn]} {mention(current)}"
        lines.append(f"🔥 <b>دور {series.round_no}</b> — {turn[2:].strip()}" if multi else turn)

    finished = session.state is not SessionState.IN_PROGRESS
    return "\n".join(lines), board_keyboard(
        rnd, finished=finished, game_id=session.game_type, option=target
    )
