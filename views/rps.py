"""نمایش بازی سنگ‌کاغذ‌قیچی."""
from aiogram.types import InlineKeyboardMarkup

from games.registry import GAMES
from games.rps import CHOICE_LABELS, RockPaperScissors
from keyboards import rps_keyboard
from services.game_manager import Player, Session, SessionState
from views.common import LINE, mention


def _bar(score: int, target: int) -> str:
    return "🟩" * score + "⬜" * max(target - score, 0)


def _last_round_text(game: RockPaperScissors, players: dict[int, Player]) -> str | None:
    if game.last_round is None:
        return None
    (p1, c1), (p2, c2) = game.last_round.choices
    e1, e2 = CHOICE_LABELS[c1][0], CHOICE_LABELS[c2][0]
    fight = f"{e1} {mention(players[p1])}  ⚔️  {e2} {mention(players[p2])}"
    if game.last_round.winner is None:
        result = "🤝 مساوی شد! امتیازی نداره"
    else:
        result = f"🎉 {mention(players[game.last_round.winner])} این دور رو برد!"
    return f"🎬 <b>دور {game.rounds_played}</b>\n{fight}\n{result}"


def render(session: Session) -> tuple[str, InlineKeyboardMarkup]:
    game = session.game
    assert isinstance(game, RockPaperScissors)
    a_id, b_id = game.players
    a = session.player_by_id(a_id)
    b = session.player_by_id(b_id)
    assert a is not None and b is not None
    players = {a_id: a, b_id: b}
    target = game.target_wins

    lines = [
        f"<b>{GAMES[session.game_type].title}</b>  •  🎯 تا {target} امتیاز",
        LINE,
        f"🔵 {mention(a)} — <b>{game.scores[a_id]}</b>",
        _bar(game.scores[a_id], target),
        f"🔴 {mention(b)} — <b>{game.scores[b_id]}</b>",
        _bar(game.scores[b_id], target),
        LINE,
    ]

    last = _last_round_text(game, players)
    if last:
        lines += [last, ""]

    if game.is_finished:
        winner = players[game.winner]  # type: ignore[index]
        loser = players[game.opponent_of(game.winner)]  # type: ignore[arg-type]
        lines += [
            f"🏆🎉 <b>برنده‌ی نهایی: {mention(winner)}</b> 🎉🏆",
            f"نتیجه: {game.scores[a_id]} - {game.scores[b_id]} در {game.rounds_played} دور",
            f"{mention(loser)} ناراحت نباش، دور بعد جبران می‌کنی 💪",
        ]
    elif session.state is SessionState.EXPIRED:
        lines.append("⌛ بازی به‌خاطر بی‌تحرکی بسته شد.")
    else:
        lines.append(f"🔥 <b>دور {game.round_no}</b>" if last is None else f"🔥 <b>دور {game.round_no}</b> — انتخابتو بکن!")
        for p in (a, b):
            if game.has_picked(p.id):
                lines.append(f"✅ {mention(p)} انتخابش رو کرد")
            else:
                lines.append(f"⏳ {mention(p)} داره فکر می‌کنه...")

    finished = session.state is not SessionState.IN_PROGRESS
    return "\n".join(lines), rps_keyboard(finished=finished, target=target)
