"""نمایش بازی حکم: میز توی گروه، پاپ‌آپ «دست من» و پیام‌های خصوصی هر بازیکن (کارت‌ها)."""
from __future__ import annotations

import html

from aiogram.types import InlineKeyboardMarkup

from games.cards import SUIT_EMOJI, SUIT_NAME_FA, SUIT_ORDER, Card, Suit
from games.hokm import Hokm, Phase, team_of
from games.registry import GAMES
from keyboards import hokm_hand_keyboard, hokm_table_keyboard, hokm_trump_keyboard
from services.game_manager import Session, SessionState
from views.common import LINE, fa, mention, rtl

TEAM_EMOJI = ("🔵", "🔴")


def suit_text(suit: Suit) -> str:
    return f"{SUIT_EMOJI[suit]} {SUIT_NAME_FA[suit]}"


def _name(session: Session, player_id: int) -> str:
    p = session.player_by_id(player_id)
    return html.escape(p.name) if p else str(player_id)


def _seat_name(session: Session, game: Hokm, seat: int) -> str:
    return _name(session, game.players[seat])


def hand_lines(cards: list[Card]) -> list[str]:
    """کارت‌ها به‌صورت خال به خال: «♠️ A K 7»"""
    lines = []
    for suit in SUIT_ORDER:
        ranks = [c.label[: -len(SUIT_EMOJI[suit])] for c in cards if c.suit == suit]
        if ranks:
            lines.append(f"{SUIT_EMOJI[suit]} {' '.join(ranks)}")
    return lines


# ---------- میز توی گروه ----------

def _team_block(session: Session, game: Hokm, team: int, in_play: bool) -> list[str]:
    a, b = game.team_players(team)
    p = session.player_by_id(a), session.player_by_id(b)
    head = f"{TEAM_EMOJI[team]} <b>تیم {fa(team + 1)}</b>: {mention(p[0])} 🤝 {mention(p[1])}"
    stats = f"🏅 {fa(game.points[team])} امتیاز"
    if in_play:
        stats += f" · 🃏 {fa(game.tricks[team])} دور"
    return [head, f"      {stats}"]


def _last_hand_line(session: Session, game: Hokm) -> str | None:
    lh = game.last_hand
    if lh is None or game.hand_no != lh.hand_no + 1 or game.phase is not Phase.TRUMP:
        return None
    kind = {"normal": "", "kot": " — کوت! 🔥", "hakem_kot": " — حاکم‌کوت! 💥"}[lh.kind]
    return (
        f"📜 دست قبل: تیم {fa(lh.winner_team + 1)} برد "
        f"({fa(lh.tricks[0])}-{fa(lh.tricks[1])}) +{fa(lh.points)} امتیاز{kind}"
    )


def render(session: Session) -> tuple[str, InlineKeyboardMarkup]:
    game = session.game
    assert isinstance(game, Hokm)
    target = game.target_points
    finished = session.state is not SessionState.IN_PROGRESS
    in_play = game.phase is Phase.PLAY

    lines = [f"<b>{GAMES[session.game_type].title}</b>  •  🎯 تا {fa(target)} امتیاز", LINE]
    lines += _team_block(session, game, 0, in_play)
    lines += _team_block(session, game, 1, in_play)
    lines.append(LINE)

    hakem = mention(session.player_by_id(game.hakem_id))
    if game.phase is Phase.TRUMP:
        last = _last_hand_line(session, game)
        if last:
            lines += [last, ""]
        lines.append(f"🎴 دست {fa(game.hand_no)} • 👑 حاکم: {hakem}")
        lines.append("⏳ حاکم داره حکم رو انتخاب می‌کنه (توی پیوی ربات) 📩")
    elif game.phase is Phase.PLAY:
        assert game.trump is not None
        lines.append(f"🎴 دست {fa(game.hand_no)} • 👑 حاکم: {hakem} • حکم: <b>{suit_text(game.trump)}</b>")
        if game.trick:
            lines.append("")
            lines.append("🎴 روی میز:")
            for seat, card in game.trick:
                lines.append(f"      {card.label} ← {_seat_name(session, game, seat)}")
        elif game.last_trick is not None:
            lt = game.last_trick
            plays = " · ".join(f"{card.label} {_seat_name(session, game, seat)}" for seat, card in lt.plays)
            lines += ["", f"🎬 دور قبل: {plays}", f"      🏆 {_seat_name(session, game, lt.winner)} برد"]
        lines.append("")
        lines.append(f"🎯 نوبت: {mention(session.player_by_id(game.current_player))} — کارتت رو توی پیوی ربات بزن 📩")
    else:  # پایان بازی
        win = game.winner_team
        assert win is not None
        a, b = game.team_players(win)
        lines += [
            f"🏆🎉 <b>تیم {fa(win + 1)} برنده شد!</b> 🎉🏆",
            f"{mention(session.player_by_id(a))} 🤝 {mention(session.player_by_id(b))}",
            f"نتیجه: {fa(game.points[0])} - {fa(game.points[1])} در {fa(game.hand_no)} دست",
        ]
    if session.state is SessionState.EXPIRED and not game.is_finished:
        lines.append("⌛ بازی به‌خاطر بی‌تحرکی بسته شد.")
    return rtl(lines), hokm_table_keyboard(finished=finished, target=target)


# ---------- پاپ‌آپ «دست من» (فقط خود کلیک‌کننده می‌بینه؛ حداکثر ۲۰۰ کاراکتر) ----------

def hand_popup_text(session: Session, viewer_id: int) -> str:
    game = session.game
    if not isinstance(game, Hokm) or viewer_id not in game.players:
        return "تو بازیکن این بازی نیستی."
    if game.is_finished:
        return "بازی تموم شده."
    cards = game.visible_hand_of(viewer_id)
    if game.phase is Phase.TRUMP:
        if not cards:
            return rtl(["⏳ حاکم داره حکم رو انتخاب می‌کنه؛", "بعدش کارت‌هات رو اینجا و توی پیوی ربات می‌بینی."])
        head = ["👑 تو حاکمی! ۵ کارت اولت:"]
    else:
        assert game.trump is not None
        head = [f"🃏 دست تو • حکم: {suit_text(game.trump)}"]
    return rtl(head) + "\n" + "\n".join(hand_lines(cards))


# ---------- پیام خصوصی هر بازیکن (توی پیوی بات) ----------

def _title(session: Session) -> str:
    return f" — {html.escape(session.chat_title)}" if session.chat_title else ""


def dm_view(session: Session, user_id: int) -> tuple[str, InlineKeyboardMarkup | None]:
    game = session.game
    assert isinstance(game, Hokm)
    seat = game.seat_of(user_id)
    assert seat is not None
    head = f"🃏 <b>حکم</b>{_title(session)}"
    hakem_name = _name(session, game.hakem_id)

    if game.phase is Phase.TRUMP:
        if seat == game.hakem:
            lines = [
                head, LINE, f"👑 <b>تو حاکمی!</b> ۵ کارت اولت:", *hand_lines(game.visible_hand_of(user_id)),
                "", "حکم (خال برنده) رو انتخاب کن 👇",
            ]
            return rtl(lines), hokm_trump_keyboard(session.chat_id, session.message_id)
        return rtl([head, LINE, f"⏳ حاکم ({hakem_name}) داره حکم رو انتخاب می‌کنه؛", "بعدش کارت‌هات همین‌جا میاد."]), None

    assert game.trump is not None
    team = team_of(seat)
    partner = _name(session, game.partner_of(user_id))
    lines = [
        head,
        LINE,
        f"حکم: <b>{suit_text(game.trump)}</b> • حاکم: {hakem_name}",
        f"🤝 هم‌تیمی: {partner}",
        f"🃏 دورها: تیم تو {fa(game.tricks[team])} - حریف {fa(game.tricks[1 - team])}"
        f" • 🏅 امتیاز: {fa(game.points[team])} - {fa(game.points[1 - team])}",
        LINE,
    ]
    playable: set[Card] | None = None
    if game.current_player == user_id:
        playable = set(game.legal_cards(user_id))
        lines.append("🎯 <b>نوبت توئه!</b>")
        if game.trick:
            table = " · ".join(f"{c.label} ({_seat_name(session, game, s)})" for s, c in game.trick)
            lines.append(f"روی میز: {table}")
            lead = game.lead_suit
            assert lead is not None
            if any(c.suit == lead for c in game.hand_of(user_id)):
                lines.append(f"باید از خال {suit_text(lead)} بازی کنی.")
            else:
                lines.append(f"خال {suit_text(lead)} نداری؛ هر کارتی آزاده.")
        else:
            lines.append("تو شروع می‌کنی؛ هر کارتی آزاده.")
        if len(playable) < len(game.hand_of(user_id)):
            lines.append("▫️ = الان نمی‌تونی بازی کنی")
    else:
        who = game.current_player
        lines.append(f"⏳ منتظر بقیه... (نوبت {_name(session, who)})" if who else "⏳ منتظر بقیه...")

    return rtl(lines), hokm_hand_keyboard(session.chat_id, session.message_id, game.hand_of(user_id), playable)


def dm_closed_text(session: Session) -> str:
    game = session.game
    head = f"🃏 <b>حکم</b>{_title(session)}"
    if isinstance(game, Hokm) and game.is_finished and game.winner_team is not None:
        win = game.winner_team
        a, b = game.team_players(win)
        return rtl([head, LINE, f"🏁 بازی تموم شد؛ تیم {fa(win + 1)} برنده شد 🏆",
                    f"{_name(session, a)} 🤝 {_name(session, b)}",
                    f"نتیجه: {fa(game.points[0])} - {fa(game.points[1])}"])
    return rtl([head, LINE, "⌛ این بازی بسته شد."])
